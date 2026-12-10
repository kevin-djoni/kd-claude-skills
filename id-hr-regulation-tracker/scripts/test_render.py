"""Offline tests for render_pdf.py. Never touches the network or a browser."""
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import render_pdf  # noqa: E402
from render_pdf import (  # noqa: E402
    browser_args,
    browser_candidates,
    digest_to_html,
    find_browser,
    is_browser_binary,
    write_digest_html,
)


def _the_executable_bit_cannot_be_observed(path):
    """True when this process cannot tell an executable file from a plain one.

    Root bypasses POSIX permission checks, so `os.access(path, os.X_OK)` is
    true for a `0644` file: `is_browser_binary` cannot reject it, and the
    behaviour under test does not exist for that user. `os.geteuid` exists
    on POSIX only; Windows has no equivalent, and the executable-bit test is
    skipped there anyway.
    """
    geteuid = getattr(os, "geteuid", None)
    if geteuid is not None and geteuid() == 0:
        return True
    return os.access(str(path), os.X_OK)


DIGEST = """🔖 ENGLISH VERSION

📋 Indonesian HR Regulation Digest — 9 Dec 2026

⚠️ This is the initial backfill. Every regulation ever published counts as
new — 381 in scope, of which one is not yet in force.

🔴 NOT YET IN FORCE — action required
   Peraturan Menteri Keuangan 81/2026 · "Perubahan atas PMK 190/PMK.04/2022"
   Effective 17 Dec 2026 (8 days left) · — · INFORMATIONAL
   Summary: Amends PMK 190/PMK.04/2022.
   Impact: No payroll impact.
   Link: https://peraturan.bpk.go.id/Details/361051/pmk-no-81-tahun-2026

⚪ Informational only
   Peraturan Menteri Ketenagakerjaan 13/2026 · "Pedoman Penyaluran Bantuan"

🔖 VERSI BAHASA INDONESIA

📋 Ringkasan Regulasi SDM Indonesia — 9 Des 2026

🔴 BELUM BERLAKU — perlu tindakan
   Peraturan Menteri Keuangan 81/2026 · "Perubahan atas PMK 190/PMK.04/2022"
   Berlaku 17 Des 2026 (8 hari lagi) · — · INFORMATIONAL
   Ringkasan: Mengubah PMK 190/PMK.04/2022.
   Dampak: Tidak ada dampak pada payroll.
   Link: https://peraturan.bpk.go.id/Details/361051/pmk-no-81-tahun-2026

⚪ Informasi saja
   Peraturan Menteri Ketenagakerjaan 13/2026 · "Pedoman Penyaluran Bantuan"
"""


class TestDigestToHtml(unittest.TestCase):
    def test_english_section_header_becomes_a_heading(self):
        html = digest_to_html(DIGEST)
        self.assertIn('<h2 class="action">🔴 NOT YET IN FORCE', html)

    def test_bahasa_section_header_becomes_a_heading(self):
        html = digest_to_html(DIGEST)
        self.assertIn('<h2 class="action">🔴 BELUM BERLAKU', html)

    def test_both_language_sections_are_present(self):
        html = digest_to_html(DIGEST)
        self.assertIn('<h1 class="title">📋 Indonesian HR Regulation Digest', html)
        self.assertIn('<h1 class="title">📋 Ringkasan Regulasi SDM Indonesia', html)

    def test_a_language_cover_takes_a_page_of_its_own(self):
        html = digest_to_html(DIGEST)
        self.assertIn('<div class="cover"><h1>ENGLISH VERSION</h1>', html)
        self.assertIn('<div class="cover"><h1>VERSI BAHASA INDONESIA</h1>', html)

    def test_the_two_sections_are_not_interleaved(self):
        """No entry carries both an English and an Indonesian summary."""
        html = digest_to_html(DIGEST)
        self.assertNotIn("Summary:", html.split("BELUM BERLAKU")[1])

    def test_prose_starting_with_a_marker_stays_prose(self):
        """The backfill note opens with an emoji but is not a section."""
        html = digest_to_html(DIGEST)
        self.assertNotIn("<h2", html.split("initial backfill")[0])
        self.assertIn("initial backfill", html)

    def test_informational_section_gets_its_own_class(self):
        html = digest_to_html(DIGEST)
        self.assertIn('<h2 class="info">⚪ Informational only', html)
        self.assertIn('<h2 class="info">⚪ Informasi saja', html)

    def test_url_chunk_becomes_a_link(self):
        html = digest_to_html(DIGEST)
        self.assertIn('<a class="pdf-link" href="https://peraturan.bpk.go.id', html)

    def test_the_link_carries_its_label(self):
        html = digest_to_html(DIGEST)
        self.assertIn('<span class="link-label">Link: </span>', html)

    def test_every_band_gets_its_own_heading(self):
        """The one-month band carries a variation selector on its marker."""
        html = digest_to_html(DIGEST + "\n⚠️ ≤ 1 month\n   No entries.\n")
        self.assertIn('<h2 class="action">⚠️ ≤ 1 month</h2>', html)

    def test_the_widest_band_covers_the_end_of_the_reporting_window(self):
        html = digest_to_html("🟡 3–6 months (0)\n   No entries.\n")
        self.assertIn('<h2 class="action">🟡 3–6 months (0)</h2>', html)

    def test_a_band_heading_keeps_its_count(self):
        html = digest_to_html("🔴 ALREADY IN FORCE — action required (2)\n   No entries.\n")
        self.assertIn(
            '<h2 class="action">🔴 ALREADY IN FORCE — action required (2)</h2>', html
        )

    def test_a_numbered_entry_keeps_its_number(self):
        html = digest_to_html(
            "🔴 ALREADY IN FORCE — action required (1)\n"
            '   1. Peraturan Menteri Ketenagakerjaan 18/2026 · "X"\n'
            "   In force since 04 Dec 2026 · Payroll & Tax · MATERIAL\n"
        )
        self.assertIn(
            '<div class="blk lead">1. Peraturan Menteri Ketenagakerjaan 18/2026', html
        )

    def test_entry_body_is_kept_verbatim(self):
        html = digest_to_html(DIGEST)
        self.assertIn("Effective 17 Dec 2026 (8 days left) · — · INFORMATIONAL", html)
        self.assertIn("Berlaku 17 Des 2026 (8 hari lagi) · — · INFORMATIONAL", html)

    def test_hard_wrapped_text_is_reflowed_to_fill_the_width(self):
        """The source wraps at 75 characters; the rendering must not keep the
        breaks, or the page ends short of the margin."""
        html = digest_to_html(DIGEST)
        self.assertIn('<div class="blk lead">Summary: Amends PMK 190/PMK.04/2022.', html)
        self.assertNotIn('<pre class="body">', html)

    def test_entry_lines_are_indented_by_a_hanging_indent(self):
        html = digest_to_html(DIGEST)
        self.assertIn('<div class="blk lead">Peraturan Menteri Keuangan 81/2026', html)

    def test_html_in_the_source_is_escaped(self):
        html = digest_to_html("Summary: <script>alert(1)</script>\n")
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_crlf_input_renders_the_same(self):
        self.assertEqual(
            digest_to_html(DIGEST.replace("\n", "\r\n")),
            digest_to_html(DIGEST),
        )


class TestMarkdownNotes(unittest.TestCase):
    def test_markdown_headings_are_rendered(self):
        html = digest_to_html("# Title\n\n## Section\n")
        self.assertIn("<h1>Title</h1>", html)
        self.assertIn('<h2 class="title">Section</h2>', html)

    def test_fenced_code_becomes_a_code_block(self):
        html = digest_to_html('```bash\nsurf aimode --timeout 300 "x"\n```\n')
        self.assertIn('<pre class="code">', html)
        self.assertIn("surf aimode", html)

    def test_horizontal_rule_is_rendered(self):
        self.assertIn("<hr>", digest_to_html("a\n\n---\n\nb\n"))


class TestBrowser(unittest.TestCase):
    def test_a_browser_is_available_on_this_machine(self):
        self.assertIsNotNone(find_browser())


class TestBrowserCandidates(unittest.TestCase):
    def test_macos_locations_are_covered(self):
        self.assertIn(
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            browser_candidates(),
        )

    def test_linux_locations_are_covered(self):
        self.assertIn("/usr/bin/google-chrome", browser_candidates())

    def test_windows_locations_are_covered(self):
        self.assertIn(
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            browser_candidates(),
        )


class TestIsBrowserBinary(unittest.TestCase):
    def test_a_known_browser_name_is_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "chrome"
            path.write_text("#!/bin/sh\n", encoding="utf-8")
            path.chmod(0o755)
            self.assertTrue(is_browser_binary(str(path)))

    def test_an_unrelated_name_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "notabrowser"
            path.write_text("#!/bin/sh\n", encoding="utf-8")
            path.chmod(0o755)
            self.assertFalse(is_browser_binary(str(path)))

    @unittest.skipIf(os.name == "nt", "POSIX permissions")
    def test_a_browser_name_without_the_executable_bit_is_rejected(self):
        """A browser's name without the executable bit is rejected.

        The check is only observable for a user the permission bits bind.
        Root is not bound by them, so the test skips rather than assert
        what cannot hold for that user.
        """
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "chrome"
            path.write_text("#!/bin/sh\n", encoding="utf-8")
            path.chmod(0o644)
            if _the_executable_bit_cannot_be_observed(path):
                self.skipTest(
                    "running as root: the executable check cannot be observed"
                )
            self.assertFalse(is_browser_binary(str(path)))

    def test_a_directory_named_like_a_browser_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "chrome"
            path.mkdir()
            self.assertFalse(is_browser_binary(str(path)))


class TestBrowserArgs(unittest.TestCase):
    def _args(self):
        return browser_args(
            Path("/tmp/out.pdf"), "file:///tmp/digest.html", Path("/tmp/profile")
        )

    def test_the_sandbox_stays_on_by_default(self):
        self.assertNotIn("--no-sandbox", self._args())

    def test_the_render_uses_its_own_profile(self):
        self.assertIn("--user-data-dir=/tmp/profile", self._args())

    def test_the_render_does_not_reach_the_users_extensions_or_the_network(self):
        args = self._args()
        self.assertIn("--disable-extensions", args)
        self.assertIn("--disable-background-networking", args)
        self.assertIn("--no-first-run", args)

    def test_the_command_line_is_exactly_the_agreed_one(self):
        out = Path("/tmp/out.pdf")
        profile = Path("/tmp/profile")
        self.assertEqual(
            browser_args(out, "file:///tmp/digest.html", profile),
            [
                "--headless",
                "--disable-gpu",
                "--no-pdf-header-footer",
                "--virtual-time-budget=8000",
                "--disable-extensions",
                "--disable-background-networking",
                "--disable-sync",
                "--no-first-run",
                "--no-default-browser-check",
                "--user-data-dir=" + str(profile),
                "--print-to-pdf=" + str(out),
                "file:///tmp/digest.html",
            ],
        )


class TestHtmlEscaping(unittest.TestCase):
    def test_a_title_carrying_html_produces_no_live_tag(self):
        html = digest_to_html('   1. X · "</pre></div><script>alert(1)</script>"\n')
        self.assertNotIn("<script>", html)
        self.assertNotIn("</pre></div><script>", html)

    def test_an_event_handler_in_body_text_stays_text(self):
        html = digest_to_html("   Summary: <img src=x onerror=alert(1)>\n")
        self.assertNotIn("<img", html)

    def test_a_quote_laden_url_cannot_break_out_of_the_href(self):
        html = digest_to_html('   Link: https://x.test/"onmouseover="alert(1)\n')
        self.assertIn('href="https://x.test/&quot;onmouseover=&quot;alert(1)"', html)


@unittest.skipIf(os.name == "nt", "POSIX permissions")
class TestWriteDigestHtml(unittest.TestCase):
    def test_the_html_file_is_readable_only_by_its_owner(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_digest_html(Path(tmp), "<html></html>")
            self.assertEqual(path.stat().st_mode & 0o077, 0)

    def test_the_html_is_written_as_utf8(self):
        html = "<html><body>Regulasi &amp; 低谷</body></html>"
        with tempfile.TemporaryDirectory() as tmp:
            path = write_digest_html(Path(tmp), html)
            self.assertEqual(path.read_bytes(), html.encode("utf-8"))
            self.assertEqual(path.read_text(encoding="utf-8"), html)


class TestNoBrowser(unittest.TestCase):
    def test_a_machine_without_a_browser_is_told_so_plainly(self):
        with unittest.mock.patch.object(render_pdf, "find_browser", lambda: None):
            with self.assertRaises(SystemExit) as caught:
                render_pdf.render("nowhere.md", "nowhere.pdf")
        self.assertIn("No Chromium-family browser found", str(caught.exception))


class TestSandboxRetry(unittest.TestCase):
    """The retry chain of `render()`.

    A render that fails is tried once more without the Chrome sandbox -
    containers without user namespaces cannot start it - and a second
    failure is reported to the user. No browser is launched here:
    `subprocess.run` is patched out and stands in for the browser.
    """

    def _render_with(self, run):
        """Render a one-line digest, with `run` standing in for the browser."""
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "digest.md"
            source.write_text("# Digest\n", encoding="utf-8")
            pdf = Path(tmp) / "digest.pdf"
            with unittest.mock.patch.object(
                render_pdf, "find_browser", lambda: "/fake/chrome"
            ):
                with unittest.mock.patch.object(render_pdf.subprocess, "run", run):
                    render_pdf.render(str(source), str(pdf))

    @staticmethod
    def _fail_once_then_succeed(calls):
        """A stand-in browser that fails once, then writes the PDF."""

        def run(argv, **kwargs):
            calls.append(list(argv))
            if len(calls) == 1:
                raise subprocess.CalledProcessError(1, argv, stderr=b"boom")
            target = next(a for a in argv if a.startswith("--print-to-pdf="))
            Path(target.split("=", 1)[1]).write_bytes(b"%PDF-1.4\n")
            return subprocess.CompletedProcess(argv, 0)

        return run

    @staticmethod
    def _profile_of(argv):
        for arg in argv:
            if arg.startswith("--user-data-dir="):
                return arg.split("=", 1)[1]
        return None

    def test_a_failed_sandboxed_render_is_retried_without_the_sandbox(self):
        calls = []
        self._render_with(self._fail_once_then_succeed(calls))
        self.assertEqual(len(calls), 2)
        self.assertNotIn("--no-sandbox", calls[0])
        self.assertEqual(calls[1][-1], "--no-sandbox")

    def test_the_retry_uses_a_profile_of_its_own(self):
        calls = []
        self._render_with(self._fail_once_then_succeed(calls))
        first = self._profile_of(calls[0])
        second = self._profile_of(calls[1])
        self.assertIsNotNone(first)
        self.assertIsNotNone(second)
        self.assertNotEqual(first, second)

    def test_a_failed_retry_is_reported_with_the_browsers_own_words(self):
        calls = []

        def run(argv, **kwargs):
            calls.append(list(argv))
            raise subprocess.CalledProcessError(1, argv, stderr=b"the browser exploded")

        with self.assertRaises(SystemExit) as caught:
            self._render_with(run)
        self.assertEqual(len(calls), 2)
        self.assertIn("the browser exploded", str(caught.exception))

    def test_stderr_captured_as_text_is_read_too(self):
        def run(argv, **kwargs):
            raise subprocess.CalledProcessError(1, argv, stderr="the browser exploded")

        with self.assertRaises(SystemExit) as caught:
            self._render_with(run)
        self.assertIn("the browser exploded", str(caught.exception))

    def test_a_browser_that_cannot_be_run_is_reported_the_same_way(self):
        def run(argv, **kwargs):
            raise PermissionError("Permission denied")

        with self.assertRaises(SystemExit) as caught:
            self._render_with(run)
        self.assertIn("The browser could not render the digest", str(caught.exception))
        self.assertIn("Permission denied", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
