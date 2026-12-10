"""Getting bytes from the Indonesian legal database, and nothing else.

This is the fetch boundary of the `id-hr-regulation-tracker` skill: the
host allow-list, the redirect confinement, the response cap, the
content-type check and the opener all live here, and this is the only
part of the collector that touches the network. Parsing lives in
`collect.py`.
"""
from __future__ import annotations

import platform
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

# The collector talks to the BPK over https and to nothing else. Every fetch,
# and every redirect a fetch is offered, is checked against this allow-list:
# a response that points somewhere else is refused, not followed. The cap
# keeps one response from filling memory.
ALLOWED_HOSTS = frozenset({"peraturan.bpk.go.id", "www.peraturan.bpk.go.id"})
ALLOWED_SCHEMES = frozenset({"https"})
ALLOWED_PORTS = frozenset({None, 443})
MAX_RESPONSE_BYTES = 8 * 1024 * 1024

HTTP_TIMEOUT = 30
REQUEST_DELAY = 0.05

_REQUEST_LOCK = threading.Lock()
_LAST_REQUEST_AT = 0.0


def _throttle() -> None:
    """Keep a global minimum interval between requests to the government site."""
    global _LAST_REQUEST_AT
    with _REQUEST_LOCK:
        wait = REQUEST_DELAY - (time.monotonic() - _LAST_REQUEST_AT)
        if wait > 0:
            time.sleep(wait)
        _LAST_REQUEST_AT = time.monotonic()


def is_allowed_url(url: str) -> bool:
    """True only for the BPK host, over https, on the default port.

    The host is matched exactly, so a look-alike such as
    ``peraturan.bpk.go.id.evil.test`` is refused; a malformed port is
    refused rather than guessed at. A URL that carries userinfo - it
    names the host after the "@" - is refused too, because the
    credentials in it are not the BPK's.
    """
    try:
        parsed = urllib.parse.urlparse(url)
        port = parsed.port
    except ValueError:
        return False
    if parsed.scheme not in ALLOWED_SCHEMES:
        return False
    if port not in ALLOWED_PORTS:
        return False
    if parsed.username is not None or parsed.password is not None:
        # A URL carrying userinfo names the host after the "@", so the
        # allow-list would still match it - but the credentials are not
        # the BPK's, and a URL that needs a password to be fetched has
        # no business here.  The test is `is not None` rather than
        # truthiness: an empty userinfo (`https://@host/`) parses to an
        # empty string, which is falsy but still a URL that carries
        # userinfo, and it is not a URL anyone means to fetch.
        return False
    host = parsed.hostname
    return host is not None and host in ALLOWED_HOSTS


# Content types that name binary content. This is a rejection list, not an
# allow-list: an unexpected but harmless type must not stop collection,
# while a large binary must not be buffered.
BINARY_CONTENT_TYPES = frozenset({
    "application/pdf",
    "application/zip",
    "application/octet-stream",
    "application/gzip",
    "application/x-msdownload",
})
BINARY_CONTENT_PREFIXES = ("image/", "video/", "audio/", "font/")


def is_text_response(content_type: str) -> bool:
    """False when the content type names binary content."""
    kind = (content_type or "").split(";", 1)[0].strip().lower()
    if not kind:
        return True
    if kind.startswith(BINARY_CONTENT_PREFIXES):
        return False
    return kind not in BINARY_CONTENT_TYPES


def user_agent() -> str:
    """A browser-shaped User-Agent that names the platform we run on."""
    system = platform.system()
    if system == "Windows":
        platform_string = "Windows NT 10.0; Win64; x64"
    elif system == "Darwin":
        platform_string = "Macintosh; Intel Mac OS X 10_15_7"
    else:
        platform_string = "X11; Linux x86_64"
    return f"Mozilla/5.0 ({platform_string}) kd-claude-skills/1.0"


class ConfinedRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Follow a redirect only when its target is on the allow-list.

    A compromised or intercepted response can answer with a `302` that
    points at an internal service; the default handler would follow it and
    the collector would read that service's answer as regulation text.
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not is_allowed_url(newurl):
            # urllib closes the response only after a redirect it accepts,
            # so the refused one is closed here: a refusal must not leave
            # the socket open.  The closed response is handed to the error
            # rather than None, so the error is a usable response object -
            # `read()`, `geturl()` and `close()` work on it instead of
            # raising KeyError on a half-built one.
            fp.close()
            raise urllib.error.HTTPError(
                req.full_url, code, "redirect refused: " + newurl, headers, fp
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def http_get(url: str) -> str:
    """Fetch one page - from the BPK, over https, and nothing else.

    A URL outside the allow-list is refused before a byte is sent. The
    response is capped and must look like text: a page that is neither is
    refused rather than parsed.
    """
    if not is_allowed_url(url):
        raise ValueError(f"refusing a fetch outside the allow-list: {url}")
    _throttle()
    request = urllib.request.Request(
        url,
        headers={"User-Agent": user_agent(), "Accept-Language": "id-ID,id;q=0.9"},
    )
    opener = urllib.request.build_opener(ConfinedRedirectHandler())
    with opener.open(request, timeout=HTTP_TIMEOUT) as response:
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status}")
        content_type = response.headers.get("Content-Type", "")
        if not is_text_response(content_type):
            raise ValueError(f"refusing a binary content type: {content_type}")
        body = response.read(MAX_RESPONSE_BYTES + 1)
        if len(body) > MAX_RESPONSE_BYTES:
            raise ValueError(
                f"the response body exceeds the {MAX_RESPONSE_BYTES} byte cap"
            )
        return body.decode("utf-8", errors="replace")
