#!/usr/bin/env python
"""Render a digest to PDF with a headless browser.

    python scripts/render_pdf.py reports/2026-12-09.md reports/2026-12-09.pdf

Stdlib only. Uses whichever of Chrome, Edge, Chromium or Brave is installed;
there is nothing to install and no LaTeX.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

# Where a browser may live, per platform. These are tried before the PATH:
# on macOS Chrome is an application bundle and is not on the PATH at all.
WINDOWS_BROWSERS = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
)

MACOS_BROWSERS = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
)

LINUX_BROWSERS = (
    "/usr/bin/google-chrome",
    "/usr/bin/google-chrome-stable",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    "/usr/bin/microsoft-edge",
    "/snap/bin/chromium",
)

# The names a browser may carry on the PATH, and the file names that count
# as a browser when one is found there.
PATH_BROWSER_NAMES = ("chrome", "msedge", "google-chrome", "chromium", "microsoft-edge")

BROWSER_FILE_NAMES = frozenset(
    {
        "chrome",
        "chrome.exe",
        "msedge",
        "msedge.exe",
        "google-chrome",
        "google-chrome-stable",
        "chromium",
        "chromium-browser",
        "microsoft-edge",
        "brave browser",
    }
)

# The digest's section headers, in both languages. A marker line that is not
# one of these is prose that happens to start with an emoji, and stays prose.
HEADER_LABELS = (
    "BELUM BERLAKU",
    "SUDAH BERLAKU",
    "NOT YET IN FORCE",
    "ALREADY IN FORCE",
    "3–6 bulan",
    "3–6 months",
    "1–3 bulan",
    "1–3 months",
    "≤ 1 bulan",
    "≤ 1 month",
    "≤ 1 minggu",
    "≤ 1 week",
    "Informasi saja",
    "Informational only",
    "Sinyal belum dikonfirmasi",
    "Unconfirmed signals",
    "Indonesian HR Regulation Digest",
    "Ringkasan Regulasi SDM Indonesia",
)

HEADER_RE = re.compile(
    r"^(?P<marker>📋|🔴|🟠|🟡|⚠️?|⚪|🔎)\s*(?P<label>%s)\b"
    % "|".join(re.escape(label) for label in HEADER_LABELS)
)

# A language section cover: it takes a page of its own.
COVER_RE = re.compile(r"^🔖\s*(?P<label>.+?)\s*$")

MARKER_CLASS = {
    "📋": "title",
    "🔴": "action",
    "🟠": "action",
    "🟡": "action",
    "⚠": "action",
    "⚪": "info",
    "🔎": "signal",
}

URL_RE = re.compile(r"^(https?://\S+)$")

# The source is hard-wrapped, so the renderer re-flows it. A block starts at a
# structural line - the instrument, the date and domain, a labelled summary or
# impact, a list item - and absorbs the continuation lines that follow it.
BLOCK_START_RE = re.compile(
    r"^\s{3}(?:(?:Summary|Impact|Ringkasan|Dampak):|.*·)|^\s{0,3}-\s"
)
INDENT_RE = re.compile(r"^\s{3}\S")
LINK_PREFIX = "Link: "

CSS = """
@page { size: A4; margin: 16mm 14mm; }
* { box-sizing: border-box; }
body {
  font-family: "Segoe UI", "Helvetica Neue", Arial, sans-serif;
  color: #0f172a; font-size: 10pt; line-height: 1.45;
}
h1 { font-size: 16pt; margin: 0 0 2mm; }
h2 {
  font-size: 11pt; margin: 6mm 0 2mm; padding: 1.5mm 2.5mm;
  border-left: 3px solid #94a3b8; background: #f1f5f9;
  font-family: "Segoe UI", "Segoe UI Emoji", Arial, sans-serif;
}
h2.title { border-left-color: #0f172a; background: #e2e8f0; }
h2.action { border-left-color: #b91c1c; background: #fef2f2; }
h2.info { border-left-color: #64748b; background: #f8fafc; }
h2.signal { border-left-color: #1d4ed8; background: #eff6ff; }
div.blk {
  font-family: Consolas, "Cascadia Mono", "Courier New", monospace;
  font-size: 9pt; line-height: 1.45; margin: 0 0 1.3mm 0;
  overflow-wrap: anywhere;
}
div.blk.lead { padding-left: 5mm; text-indent: -5mm; }
pre.code {
  font-family: Consolas, "Cascadia Mono", "Courier New", monospace;
  font-size: 8pt; background: #f8fafc; border: 1px solid #e2e8f0;
  padding: 2mm; white-space: pre-wrap; overflow-wrap: anywhere;
  margin: 0 0 3mm 0;
}
div.chunk { break-inside: avoid; page-break-inside: avoid; }
span.link-label {
  font-family: Consolas, "Cascadia Mono", "Courier New", monospace;
  font-size: 9pt; color: #475569;
}
div.cover {
  break-before: page; break-after: page;
  page-break-before: always; page-break-after: always;
  height: 250mm; display: flex; flex-direction: column;
  align-items: center; justify-content: center;
}
div.cover h1 {
  font-size: 30pt; letter-spacing: 3px; text-align: center;
  margin: 0; padding: 0; border: none; background: none;
}
div.cover .cover-rule {
  width: 55mm; border-top: 2px solid #94a3b8; margin: 7mm 0 0 0;
}
a.pdf-link {
  font-family: Consolas, "Cascadia Mono", monospace; font-size: 7.6pt;
  color: #1d4ed8; word-break: break-all;
}
hr { border: none; border-top: 1px solid #cbd5e1; margin: 4mm 0; }
"""


def _esc(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _chunk_html(lines: list[str]) -> str:
    """One blank-line-separated chunk of the digest.

    The source is hard-wrapped, so the text is re-flowed: a block starts at a
    structural line - the instrument, the date and domain, a labelled summary
    or impact, a list item - and absorbs the continuation lines that follow it.
    The result fills the width of the page instead of stopping at the wrap
    column of the source.

    The source link is the last line of an entry, so it is split out of the
    chunk and rendered as a link rather than as body text.
    """
    url = None
    if lines:
        last = lines[-1].strip()
        if last.startswith(LINK_PREFIX):
            last = last[len(LINK_PREFIX):].strip()
        if URL_RE.match(last):
            url = last
            lines = lines[:-1]

    blocks: list[list[str]] = []
    for line in lines:
        if not blocks or BLOCK_START_RE.match(line):
            blocks.append([line])
        else:
            blocks[-1].append(line)

    parts = []
    for block in blocks:
        text = " ".join(part.strip() for part in block)
        cls = "blk lead" if INDENT_RE.match(block[0]) else "blk"
        parts.append('<div class="%s">%s</div>' % (cls, _esc(text)))
    if url:
        parts.append(
            '<div class="chunk"><span class="link-label">%s</span>'
            '<a class="pdf-link" href="%s">%s</a></div>'
            % (LINK_PREFIX, _esc(url), _esc(url))
        )
    return "\n".join(parts)


def digest_to_html(text: str) -> str:
    """Turn a digest (or any Markdown note) into a printable HTML page."""
    lines = text.replace("\r\n", "\n").split("\n")
    body: list[str] = []
    chunk: list[str] = []
    in_code = False
    code: list[str] = []

    def flush() -> None:
        if chunk:
            body.append(_chunk_html(chunk))
            chunk.clear()

    for line in lines:
        if line.startswith("```"):
            if in_code:
                body.append(
                    '<div class="chunk"><pre class="code">%s</pre></div>'
                    % _esc("\n".join(code))
                )
                code.clear()
            else:
                flush()
            in_code = not in_code
            continue
        if in_code:
            code.append(line)
            continue

        cover = COVER_RE.match(line)
        if cover:
            flush()
            body.append(
                '<div class="cover"><h1>%s</h1><div class="cover-rule"></div></div>'
                % _esc(cover.group("label"))
            )
            continue

        header = HEADER_RE.match(line)
        if header:
            flush()
            marker = header.group("marker").replace("️", "")
            css = MARKER_CLASS.get(marker, "action")
            tag = "h1" if css == "title" else "h2"
            body.append('<%s class="%s">%s</%s>' % (tag, css, _esc(line.strip()), tag))
            continue

        if line.startswith("# "):
            flush()
            body.append("<h1>%s</h1>" % _esc(line[2:].strip()))
            continue
        if line.startswith("## "):
            flush()
            body.append('<h2 class="title">%s</h2>' % _esc(line[3:].strip()))
            continue
        if line.startswith("### "):
            flush()
            body.append("<h3>%s</h3>" % _esc(line[4:].strip()))
            continue
        if line.strip() == "---":
            flush()
            body.append("<hr>")
            continue
        if not line.strip():
            flush()
            continue

        chunk.append(line)

    flush()
    if in_code and code:
        body.append(
            '<div class="chunk"><pre class="code">%s</pre></div>' % _esc("\n".join(code))
        )

    return (
        "<!DOCTYPE html>\n<html lang='id'><head><meta charset='utf-8'>"
        "<title>Digest</title><style>%s</style></head><body>%s</body></html>"
        % (CSS, "\n".join(body))
    )


def browser_candidates() -> list[str]:
    """Every path a browser may live at, in the order they are tried."""
    return list(WINDOWS_BROWSERS + MACOS_BROWSERS + LINUX_BROWSERS)


def is_browser_binary(path: str) -> bool:
    """True when `path` is an executable file named like a browser.

    The check is a name check plus an executable check, so what it rejects
    is a *misnamed* binary: an unrelated executable, a directory that
    carries a browser's name, or a file this user cannot run. It is not a
    check on the program's contents - a program installed under a browser's
    name passes it. That residual risk belongs to whoever installs
    software on the machine, not to the name check.
    """
    if os.path.basename(path).lower() not in BROWSER_FILE_NAMES:
        return False
    if not os.path.isfile(path):
        return False
    return os.access(path, os.X_OK)


def find_browser() -> str | None:
    """The browser to render with, or None when this machine has none."""
    for candidate in browser_candidates():
        if os.path.exists(candidate):
            return candidate
    for name in PATH_BROWSER_NAMES:
        found = shutil_which(name)
        if found and is_browser_binary(found):
            return found
    return None


def shutil_which(name: str) -> str | None:
    from shutil import which

    return which(name)


def browser_args(out: Path, html_uri: str, profile_dir: Path) -> list[str]:
    """The headless command line for a print-to-PDF render.

    The sandbox stays on. The browser is given a throwaway profile of its
    own, so the render never opens the user's real profile, their
    extensions or their background network traffic - only the digest page
    is loaded.
    """
    return [
        "--headless",
        "--disable-gpu",
        "--no-pdf-header-footer",
        "--virtual-time-budget=8000",
        "--disable-extensions",
        "--disable-background-networking",
        "--disable-sync",
        "--no-first-run",
        "--no-default-browser-check",
        "--user-data-dir=" + str(profile_dir),
        "--print-to-pdf=" + str(out),
        html_uri,
    ]


def write_digest_html(directory: Path, html: str) -> Path:
    """Write the digest's HTML into `directory` and return the path.

    The file is created readable by its owner only, so a digest on a shared
    machine is not world-readable.
    """
    path = Path(directory) / "digest.html"
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(html)
    try:
        os.chmod(str(path), 0o600)
    except OSError:
        # Windows has no POSIX mode to set, and the file is already the
        # user's own.
        pass
    return path


def _stderr_text(failure: BaseException) -> str:
    """What the browser said, as text.

    A failed run is reported as a `CalledProcessError` carrying the
    captured stderr; an `OSError` - a browser that cannot be run at all -
    carries no output. The captured output is bytes unless the run asked
    for text, so both are handled.
    """
    stderr = getattr(failure, "stderr", None)
    if not stderr:
        return ""
    if isinstance(stderr, bytes):
        return stderr.decode("utf-8", "replace")
    return str(stderr)


def render(markdown_path: str, pdf_path: str) -> str:
    """Write the PDF. Returns the browser that produced it."""
    browser = find_browser()
    if not browser:
        raise SystemExit(
            "No Chromium-family browser found. Install one, or open the .md "
            "and print it to PDF from the browser."
        )

    text = Path(markdown_path).read_text(encoding="utf-8")
    page = digest_to_html(text)
    out = Path(pdf_path).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        html_path = write_digest_html(directory, page)
        profile_dir = directory / "profile"
        profile_dir.mkdir()
        args = browser_args(out, html_path.as_uri(), profile_dir)
        try:
            subprocess.run(
                [browser] + args,
                check=True,
                capture_output=True,
            )
        except (subprocess.CalledProcessError, OSError) as failure:
            # A container without user namespaces cannot start the Chrome
            # sandbox. Try once more without it, and only then give up.
            # The retry gets a profile of its own: a crashed first attempt
            # can leave a stale singleton lock behind in the first one.
            retry_profile = directory / "profile-retry"
            retry_profile.mkdir()
            retry_args = browser_args(out, html_path.as_uri(), retry_profile)
            try:
                subprocess.run(
                    [browser] + retry_args + ["--no-sandbox"],
                    check=True,
                    capture_output=True,
                )
            except (subprocess.CalledProcessError, OSError) as retry_failure:
                stderr = _stderr_text(retry_failure) or _stderr_text(failure)
                detail = stderr[-500:] or str(retry_failure) or str(failure)
                raise SystemExit(
                    "The browser could not render the digest.\n%s" % detail
                )

    if not out.exists():
        raise SystemExit("The browser produced no PDF at %s" % out)
    return browser


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("usage: render_pdf.py <digest.md> [digest.pdf]", file=sys.stderr)
        return 2
    source = argv[1]
    target = argv[2] if len(argv) > 2 else str(Path(source).with_suffix(".pdf"))
    browser = render(source, target)
    size = Path(target).stat().st_size
    print("%s  (%s bytes, via %s)" % (target, format(size, ","), Path(browser).name))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
