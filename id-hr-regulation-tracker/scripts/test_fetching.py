"""Offline tests for fetching.py. Never touches the network."""
from __future__ import annotations

import contextlib
import re
import sys
import unittest
import unittest.mock
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import collect  # noqa: E402
import fetching  # noqa: E402


class TestAllowedUrls(unittest.TestCase):
    def test_the_bpk_host_is_allowed(self):
        self.assertTrue(fetching.is_allowed_url("https://peraturan.bpk.go.id/Search?jenis=105"))

    def test_the_www_alias_is_allowed(self):
        """A defensive allowance: it is kept even though it does not resolve."""
        self.assertTrue(fetching.is_allowed_url("https://www.peraturan.bpk.go.id/Search"))

    def test_plain_http_is_refused(self):
        self.assertFalse(fetching.is_allowed_url("http://peraturan.bpk.go.id/Search"))

    def test_another_host_is_refused(self):
        self.assertFalse(fetching.is_allowed_url("https://evil.test/Search"))

    def test_a_look_alike_host_is_refused(self):
        """A suffix match would let this through."""
        self.assertFalse(fetching.is_allowed_url("https://peraturan.bpk.go.id.evil.test/Search"))

    def test_the_cloud_metadata_address_is_refused(self):
        self.assertFalse(fetching.is_allowed_url("https://169.254.169.254/latest/meta-data/"))

    def test_a_non_standard_port_is_refused(self):
        self.assertFalse(fetching.is_allowed_url("https://peraturan.bpk.go.id:8443/Search"))

    def test_the_default_https_port_is_allowed(self):
        self.assertTrue(fetching.is_allowed_url("https://peraturan.bpk.go.id:443/Search"))

    def test_a_malformed_port_is_refused(self):
        self.assertFalse(fetching.is_allowed_url("https://peraturan.bpk.go.id:not-a-port/Search"))

    def test_a_url_carrying_credentials_is_refused(self):
        """The host is still the BPK's, but the credentials are not.

        `https://user:pass@peraturan.bpk.go.id/` parses with the
        allow-listed host, so a check that only looked at the hostname
        would let it through.  It is safe today only because the
        credentials are not the BPK's and the request would fail - safety
        by accident, not by the allow-list.
        """
        self.assertFalse(
            fetching.is_allowed_url("https://user:pass@peraturan.bpk.go.id/Search")
        )

    def test_a_url_carrying_an_empty_userinfo_is_refused(self):
        """Empty userinfo parses to an empty string, which is falsy.

        A truthiness check would let this through; the rule is "a URL
        that carries userinfo", and this one does.
        """
        self.assertFalse(fetching.is_allowed_url("https://@peraturan.bpk.go.id/Search"))


class TestUserAgent(unittest.TestCase):
    def test_the_user_agent_names_the_real_platform(self):
        with unittest.mock.patch.object(fetching.platform, "system", lambda: "Darwin"):
            agent = fetching.user_agent()
        self.assertNotIn("Windows", agent)
        self.assertIn("kd-claude-skills", agent)

    def test_windows_still_names_windows(self):
        with unittest.mock.patch.object(fetching.platform, "system", lambda: "Windows"):
            self.assertIn("Windows NT", fetching.user_agent())


class TestRedirectConfinement(unittest.TestCase):
    """A redirect must never reach a host that is not allow-listed."""

    @contextlib.contextmanager
    def _redirect_pair(self):
        """Start a redirector and the internal target it points at.

        The redirector answers `302` with a `Location` pointing at the
        internal server, which records every request it receives.  Yields
        (redirector_port, internal_port, hits).
        """
        import http.server
        import socketserver
        import threading

        hits = []

        class Internal(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                hits.append(self.path)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"INTERNAL-SECRET")

            def log_message(self, *args):
                pass

        class Redirector(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(302)
                self.send_header("Location", f"http://127.0.0.1:{iport}/latest/meta-data/")
                self.end_headers()

            def log_message(self, *args):
                pass

        with socketserver.TCPServer(("127.0.0.1", 0), Internal) as internal:
            iport = internal.server_address[1]
            threading.Thread(target=internal.serve_forever, daemon=True).start()

            with socketserver.TCPServer(("127.0.0.1", 0), Redirector) as public:
                pport = public.server_address[1]
                threading.Thread(target=public.serve_forever, daemon=True).start()
                try:
                    yield pport, iport, hits
                finally:
                    public.shutdown()
                    internal.shutdown()

    def test_a_redirect_to_an_internal_service_is_refused(self):
        with self._redirect_pair() as (pport, iport, hits):
            opener = urllib.request.build_opener(fetching.ConfinedRedirectHandler())
            with self.assertRaises(urllib.error.HTTPError):
                opener.open(f"http://127.0.0.1:{pport}/Search", timeout=5)
            self.assertEqual(hits, [], "the internal service was reached")

    def test_http_get_refuses_a_redirect_to_an_internal_service(self):
        """`http_get` must fetch through the confined opener.

        The redirect target sits on the same host but a different port, so
        it is outside the allow-list while the redirector is inside it.
        """
        with self._redirect_pair() as (pport, iport, hits):
            with unittest.mock.patch.multiple(
                fetching,
                ALLOWED_HOSTS=frozenset({"127.0.0.1"}),
                ALLOWED_SCHEMES=frozenset({"http", "https"}),
                ALLOWED_PORTS=frozenset({None, pport}),
            ):
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    fetching.http_get(f"http://127.0.0.1:{pport}/Search")
            self.assertIn("redirect refused", str(caught.exception))
            self.assertEqual(hits, [], "the internal service was reached")

    def test_the_refused_redirect_is_a_usable_response(self):
        """The refusal hands back a closed response, not a half-built one."""
        with self._redirect_pair() as (pport, iport, hits):
            with unittest.mock.patch.multiple(
                fetching,
                ALLOWED_HOSTS=frozenset({"127.0.0.1"}),
                ALLOWED_SCHEMES=frozenset({"http", "https"}),
                ALLOWED_PORTS=frozenset({None, pport}),
            ):
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    fetching.http_get(f"http://127.0.0.1:{pport}/Search")
            error = caught.exception
        self.assertEqual(error.read(), b"")
        self.assertEqual(error.geturl(), f"http://127.0.0.1:{pport}/Search")
        error.close()

    def test_a_redirect_to_an_allow_listed_target_is_followed(self):
        """A redirect inside the allow-list must still be followed.

        The refusal tests above would still pass if the handler refused
        every redirect, which would stop collection silently. This pins
        the other half: when the redirect target is on the allow-list, it
        is fetched and its body comes back.
        """
        with self._redirect_pair() as (pport, iport, hits):
            with unittest.mock.patch.multiple(
                fetching,
                ALLOWED_HOSTS=frozenset({"127.0.0.1"}),
                ALLOWED_SCHEMES=frozenset({"http", "https"}),
                ALLOWED_PORTS=frozenset({None, pport, iport}),
            ):
                body = fetching.http_get(f"http://127.0.0.1:{pport}/Search")
        self.assertIn("INTERNAL-SECRET", body)
        self.assertEqual(len(hits), 1, "the allow-listed target was not fetched")


class TestTextResponses(unittest.TestCase):
    """The rejection list: an unexpected but harmless type must not stop us."""

    def test_an_unusual_but_harmless_type_is_accepted(self):
        self.assertTrue(fetching.is_text_response("application/xhtml+xml"))

    def test_case_and_whitespace_are_ignored(self):
        self.assertTrue(fetching.is_text_response("TEXT/HTML ; charset=utf-8"))


class TestResponseLimits(unittest.TestCase):
    def _serve(self, body: bytes, content_type: str):
        import http.server
        import socketserver
        import threading

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = socketserver.TCPServer(("127.0.0.1", 0), Handler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server, f"http://127.0.0.1:{port}/x", port

    def _allow_loopback(self, port: int):
        """Let the collector talk to the loopback server for this test only."""
        return unittest.mock.patch.multiple(
            fetching,
            ALLOWED_HOSTS=frozenset({"127.0.0.1"}),
            ALLOWED_SCHEMES=frozenset({"http", "https"}),
            ALLOWED_PORTS=frozenset({None, port}),
        )

    def test_a_body_over_the_cap_is_refused(self):
        server, url, port = self._serve(b"x" * 5000, "text/html")
        try:
            with self._allow_loopback(port), \
                 unittest.mock.patch.object(fetching, "MAX_RESPONSE_BYTES", 1000):
                with self.assertRaises(Exception) as caught:
                    fetching.http_get(url)
            self.assertIn("exceeds", str(caught.exception))
        finally:
            server.shutdown()
            server.server_close()

    def test_a_binary_content_type_is_refused(self):
        server, url, port = self._serve(b"%PDF-1.4", "application/pdf")
        try:
            with self._allow_loopback(port):
                with self.assertRaises(Exception) as caught:
                    fetching.http_get(url)
            self.assertIn("content type", str(caught.exception))
        finally:
            server.shutdown()
            server.server_close()

    def test_a_text_response_is_accepted(self):
        server, url, port = self._serve(b"<html>ok</html>", "text/html; charset=utf-8")
        try:
            with self._allow_loopback(port):
                body = fetching.http_get(url)
            self.assertEqual(body, "<html>ok</html>")
        finally:
            server.shutdown()
            server.server_close()

    def test_a_url_outside_the_allow_list_is_refused(self):
        with self.assertRaises(ValueError):
            fetching.http_get("http://127.0.0.1:1/x")


class TestHostAllowList(unittest.TestCase):
    """The host note in `references/sources.md` must agree with the code.

    The note is what tells an agent which hosts it may fetch; the
    collector's `ALLOWED_HOSTS` is what the code actually enforces. When
    the two drift apart, the skill reasons from a list the code does not
    honour - which is how a host the collector will not touch ends up
    looking allowed.

    The tier hosts are read out of the tier sections of `sources.md`
    rather than listed here, so a host added to a tier table has to reach
    the note without this file being edited.
    """

    NOTE_MARKER = "**These are the only hosts this skill may fetch.**"
    HOST_LINE = re.compile(r"^> *- `([A-Za-z0-9][A-Za-z0-9.-]*\.[A-Za-z]{2,})`")
    URL_HOST = re.compile(r"https?://([A-Za-z0-9][A-Za-z0-9.-]*\.[A-Za-z]{2,})")
    EXCLUSION = re.compile(
        r"`([A-Za-z0-9][A-Za-z0-9.-]*\.[A-Za-z]{2,})` is "
        r"(?:\*\*not\*\* on this list|not on the allow-list)"
    )
    TIER_START = "## Tier 1"
    TIER_END = "## Tier 3"

    # The constants `fetching.http_get` reads at call time. They belong to
    # `fetching` alone; `collect` must not carry them. `MAX_TEXT_LENGTH` is
    # not here on purpose - it bounds parsed text, not fetched bytes, so it
    # stays in `collect`.
    FETCH_CONSTANTS = (
        "ALLOWED_HOSTS",
        "ALLOWED_SCHEMES",
        "ALLOWED_PORTS",
        "MAX_RESPONSE_BYTES",
    )

    def _assert_the_constants_live_only_in_fetching(self):
        """`collect` must not carry the fetch constants.

        `http_get` reads these constants at call time from `fetching`'s
        own globals, and the tests patch them by module path. If `collect`
        held a copy - say `from fetching import ALLOWED_HOSTS` - then
        `patch.object(collect, "ALLOWED_HOSTS", ...)` would rebind the copy
        in `collect`'s namespace while `fetching.http_get` read the
        original. The patch would reach the copy and not the code under
        test, so the test would pass while testing nothing.
        """
        for name in self.FETCH_CONSTANTS:
            self.assertFalse(
                hasattr(collect, name),
                f"collect.py must not carry {name}: it belongs to fetching.py. "
                f"A copy in collect's namespace would take the patched value "
                f"while fetching.http_get reads the original, so the patch "
                f"would reach the copy and test nothing.",
            )
        self.assertIs(
            collect.http_get,
            fetching.http_get,
            "collect.http_get must be fetching.http_get itself, not a copy: "
            "patching collect.http_get must reach the code that runs.",
        )

    def _sources_text(self):
        path = Path(__file__).parent.parent / "references" / "sources.md"
        return path.read_text(encoding="utf-8")

    def _note_hosts(self):
        """The hosts the note enumerates, read out of the note itself.

        The note is the run of blockquote lines that starts at the marker,
        so a host named anywhere else in the file is not mistaken for one
        the note lists.
        """
        lines = self._sources_text().splitlines()
        hosts = []
        for index, line in enumerate(lines):
            if self.NOTE_MARKER not in line:
                continue
            for follow in lines[index:]:
                if not follow.startswith(">"):
                    break
                match = self.HOST_LINE.match(follow)
                if match:
                    hosts.append(match.group(1))
            break
        return hosts

    def _tier_section(self):
        """The text of the tier sections - tier 1, tier 2 and tier 2b.

        These are the sections that name fetch targets. Tier 3 is the web
        sweep, which is a search tool and not a source of pages.
        """
        text = self._sources_text()
        start = text.find(self.TIER_START)
        end = text.find(self.TIER_END)
        self.assertNotEqual(start, -1, f"sources.md has no {self.TIER_START} section")
        self.assertNotEqual(end, -1, f"sources.md has no {self.TIER_END} section")
        return text[start:end]

    def _excluded_hosts(self):
        """The hosts the file says it does not fetch.

        A host the file excludes is not a fetch target, even when a URL
        for it appears in a tier section - that is the WhatsApp channel
        link, which the file names as excluded in two places.
        """
        return set(self.EXCLUSION.findall(self._sources_text()))

    def _tier_hosts(self):
        """The hosts the tier sections name as fetch targets.

        A fetch target is a URL the tier sections give. Three kinds of
        mention are not fetch targets, and each is left out for the
        reason the file itself gives:

        - the spelling warning names a domain, not a URL, so it carries
          no scheme - `kemenkeu.go.id` and `jdih.kemnakeu.go.id` are not
          fetched;
        - a URL in a blockquote is a note - the DJSN note names a path
          that redirects to a login, not a listing to read;
        - a host the file excludes is excluded on purpose.
        """
        hosts = set()
        for line in self._tier_section().splitlines():
            if line.startswith(">"):
                continue
            hosts.update(self.URL_HOST.findall(line))
        return hosts - self._excluded_hosts()

    def test_the_note_lists_exactly_the_hosts_the_skill_fetches(self):
        self._assert_the_constants_live_only_in_fetching()
        hosts = self._note_hosts()
        self.assertTrue(
            hosts,
            "the note enumerates no hosts - it does not list one host per "
            "line, so the allow-list cannot be read off it",
        )
        for host in sorted(fetching.ALLOWED_HOSTS):
            self.assertIn(
                host,
                hosts,
                f"{host} is in the collector's ALLOWED_HOSTS but the note does "
                f"not list it as a host this skill may fetch",
            )
        self.assertIn(
            "whatsapp.com",
            self._sources_text(),
            "the note does not name whatsapp.com at all - it has to be "
            "named as excluded, not left unmentioned",
        )
        self.assertIn(
            "whatsapp.com",
            self._excluded_hosts(),
            "the file no longer says it does not fetch whatsapp.com - the "
            "exclusion has to be stated, not implied",
        )
        self.assertNotIn(
            "whatsapp.com",
            hosts,
            "whatsapp.com is listed as fetchable, but it is a channel link "
            "the skill does not fetch",
        )
        known = set(fetching.ALLOWED_HOSTS) | self._tier_hosts()
        for host in hosts:
            self.assertIn(
                host,
                known,
                f"{host} is listed as fetchable, but neither the collector "
                f"nor the tier sections fetch it",
            )

    def test_the_note_lists_every_host_the_tier_sections_fetch(self):
        hosts = self._note_hosts()
        for host in sorted(self._tier_hosts()):
            self.assertIn(
                host,
                hosts,
                f"{host} is a host the tier sections fetch but the note does "
                f"not list it as a host this skill may fetch",
            )


if __name__ == "__main__":
    unittest.main()
