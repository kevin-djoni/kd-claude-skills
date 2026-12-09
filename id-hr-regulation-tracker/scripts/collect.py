"""Collect Indonesian HR / payroll / attendance regulation updates from BPK.

This module is the deterministic half of the `id-hr-regulation-tracker` skill.
It decides *what is new*. It never decides *what matters* - materiality,
summary and product impact are Claude's job (see SKILL.md phase P1).
"""
from __future__ import annotations

import argparse
import calendar
import html as html_lib
import json
import platform
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path

BPK_BASE = "https://peraturan.bpk.go.id"
BPK_SEARCH = f"{BPK_BASE}/Search"
BPK_DETAIL = f"{BPK_BASE}/Details"

# The collector talks to the BPK over https and to nothing else. Every fetch,
# and every redirect a fetch is offered, is checked against this allow-list:
# a response that points somewhere else is refused, not followed. The caps
# keep one response - or one field in one response - from filling memory.
ALLOWED_HOSTS = frozenset({"peraturan.bpk.go.id", "www.peraturan.bpk.go.id"})
ALLOWED_SCHEMES = frozenset({"https"})
ALLOWED_PORTS = frozenset({None, 443})
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
MAX_TEXT_LENGTH = 20_000

HTTP_TIMEOUT = 30
MAX_WORKERS = 8
MAX_PAGES_PER_QUERY = 120
REQUEST_DELAY = 0.05
MAX_ERRORS_REPORTED = 20
COUNTDOWN_WINDOWS = (180, 90, 30, 7)

# The reporting window. A regulation is reported when it takes effect between
# one month before and six months after the run date: recent enough to act
# on, close enough to plan for. A rule outside the window is remembered but
# not offered, so it is reported when it enters the window.
#
# The countdown ladder reaches 180 days so that it tiles the reporting
# window: the widest band covers the rules that take effect three to six
# months out, the far end of the window.
WINDOW_BACK_MONTHS = 1
WINDOW_FORWARD_MONTHS = 6

# BPK's own subject categories. The tracker reports only regulations that
# concern employment, pay, income tax or social security. Anything else -
# customs, transport tariffs, village funds, state apparatus - is out of
# scope for an HCM product, whatever its ministry.
SCOPE_CATEGORIES = (
    "Ketenagakerjaan",
    "Honorarium, Gaji, Penghasilan, Uang Kehormatan, Tunjangan, Penghargaan, Hak Lainnya",
    "Asuransi",
    "Hak Asasi Manusia",
    "Kesehatan",
)

# Some payroll rules are filed by BPK under aid or guidance categories - the
# wage-subsidy guidelines for the graduate internship programme among them -
# and income tax rules are filed under several. The subject catches them; the
# category alone would lose them.
SCOPE_SUBJECT_RE = re.compile(
    r"subsidi gaji|subsidi upah|pemberian bantuan pemerintah|"
    r"pajak penghasilan|jaminan sosial|"
    r"jaminan kecelakaan kerja|jaminan kematian|iuran jaminan|"
    r"\bjam kerja\b|\blembur\b|\bcuti\b|\bphk\b|\bpkwt\b|"
    r"upah minimum|uang kerja|tunjangan hari raya|gaji ketiga belas|"
    r"alih daya|pekerja migran|\bpensiun\b",
    re.IGNORECASE,
)

# Income tax on capital gains - crypto assets and gold - is not employment
# tax, but those titles carry "Pajak Penghasilan" too.
SCOPE_SUBJECT_EXCLUDE_RE = re.compile(
    r"aset kripto|emas perhiasan|emas batangan|usaha bulion", re.IGNORECASE
)

# Rules about the state's own employees - performance allowances, leadership
# entitlements, teaching appointments - bind civil servants, not private
# employers. BPK files them under the same payroll categories as the rules
# that do bind, so the title is what tells them apart.
STATE_APPARATUS_RE = re.compile(
    r"tunjangan kinerja|hak keuangan|fasilitas lainnya|aparatur|"
    r"\bpegawai\b|\bguru\b|\bdosen\b|\bhakim\b|polisi|\btni\b|"
    r"administrasi negara|badan kepegawaian|deputi|kepla badan",
    re.IGNORECASE,
)


# --------------------------------------------------------------------------
# types
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Query:
    filter: str            # "jenis" | "tema"
    filter_id: int
    year: int
    domain_hint: str | None = None


@dataclass
class Reg:
    bpk_id: str
    url: str
    kind: str
    number: str | None
    year: str | None
    title: str
    abstract: str
    status_text: str  # relative prose from the list page ("3 bulan yang lalu") - not a date
    category: str
    status_reg: str
    effective_date: str | None = None
    promulgated_date: str | None = None
    enacted_date: str | None = None
    domain_hint: str | None = None
    source: str = "bpk"


@dataclass
class DetailDates:
    enacted: str | None = None
    promulgated: str | None = None
    effective: str | None = None


@dataclass
class FetchError:
    source: str
    reason: str            # "unreachable" | "empty_result" | "parse_error" | "truncated"
                          # | "detail_unreachable"
    detail: str


# --------------------------------------------------------------------------
# BPK filter ids - the executable source of truth.
# references/sources.md documents these; keep the two in step.
# --------------------------------------------------------------------------

JENIS_QUERIES = (
    (105, None),   # Peraturan Menteri Ketenagakerjaan
    (217, None),   # Keputusan Menteri Ketenagakerjaan
    (42, None),    # Peraturan Menteri Keuangan
    (103, None),   # Peraturan Menteri Sosial
    (10, None),    # Peraturan Pemerintah (PP)
    (145, None),   # Surat Edaran
    (142, None),   # Peraturan Dirjen / Ka.Badan / Irjen
    (144, None),   # Keputusan Dirjen / Ka.Badan / Irjen
    (196, None),   # Peraturan BPJS Ketenagakerjaan
    (267, None),   # Peraturan Badan Penyelenggara Jaminan Sosial Ketenagakerjaan
    (195, None),   # Peraturan Badan Penyelenggara Jaminan Sosial Kesehatan
    (268, None),   # Peraturan Direksi Badan Penyelenggara Jaminan Sosial Kesehatan
)

TEMA_QUERIES = (
    (24, "core-hr"),       # Ketenagakerjaan
    (14, "payroll-tax"),   # Honorarium, Gaji, Penghasilan, Tunjangan
    (64, "payroll-tax"),   # Perpajakan
)


# --------------------------------------------------------------------------
# parsing helpers
# --------------------------------------------------------------------------

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")

_ROW_SPLIT = re.compile(r'<div class="card-body')
_DETAIL_HREF = re.compile(r'href="/Details/(\d+)/([^"]*)"')
_KIND_RE = re.compile(r'<div class="col-lg-8 fw-semibold fs-5">(.*?)</div>', re.S)
_TITLE_RE = re.compile(r'<div class="col-lg-10 fs-2 fw-bold pe-4">(.*?)</div>', re.S)
_STATUS_RE = re.compile(r'<div class="text-end">\s*<span class="text-muted">(.*?)</span>', re.S)
_CATEGORY_RE = re.compile(r'<span class="badge badge-light-primary mb-2">(.*?)</span>', re.S)
_STATUS_REG_RE = re.compile(
    r'<div class="fw-bold bg-light-primary text-primary px-4 py-2">(.*?)</div>', re.S
)
_MODAL_START = re.compile(r'<div class="modal fade" id="abstrak-(\d+)"')
_LI_RE = re.compile(r"<li>(.*?)</li>", re.S)
# A composite citation ("168/PMK.05/2015") keeps its dot-separated segments and
# takes its year from the last segment of the number; the "Nomor 12 Tahun 2026"
# form keeps taking its year from the trailing text.
_KIND_NUM_YEAR = re.compile(
    r"^(?P<kind>[^\n]+?)\s+(?:Nomor|No\.)\s*"
    r"(?P<number>[0-9]+(?:/[A-Za-z0-9]+(?:\.[A-Za-z0-9]+)*)*)"
    r"(?P<rest>.*)$",
    re.IGNORECASE | re.DOTALL,
)
_YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")


def _text(fragment: str) -> str:
    """Strip tags, decode entities, collapse whitespace, cap the length.

    Tags are stripped *before* entities are decoded so an escaped
    ``&lt;p&gt;`` in the source is not mistaken for a real tag. The result is
    truncated so that one oversized field cannot dominate the state file.
    """
    text = _WS_RE.sub(" ", html_lib.unescape(_TAG_RE.sub(" ", fragment))).strip()
    return text[:MAX_TEXT_LENGTH]


def _first_group(pattern: re.Pattern[str], text: str) -> str:
    match = pattern.search(text)
    return match.group(1) if match else ""


def parse_kind_number_year(text: str) -> tuple[str, str | None, str | None]:
    """Split 'Peraturan Menteri Ketenagakerjaan Nomor 12 Tahun 2026' into parts."""
    match = _KIND_NUM_YEAR.match(text.strip())
    if not match:
        return (text.strip(), None, None)
    kind = match.group("kind").strip(" -–—,")
    number = match.group("number")
    parts = number.split("/")
    year = None
    if len(parts) > 1 and _YEAR_RE.fullmatch(parts[-1]):
        year = parts[-1]
        number = "/".join(parts[:-1])
    else:
        found = _YEAR_RE.search(match.group("rest"))
        if found:
            year = found.group(0)
    if year is None:
        return (text.strip(), None, None)
    return (kind, number, year)


def _abstracts(doc: str) -> dict[str, str]:
    """Map bpk_id -> abstract text, read from each result's inline modal."""
    out: dict[str, str] = {}
    starts = [(m.start(), m.group(1)) for m in _MODAL_START.finditer(doc)]
    for index, (pos, bpk_id) in enumerate(starts):
        ends = [doc.find("</table>", pos)]
        if index + 1 < len(starts):
            ends.append(starts[index + 1][0])
        ends.append(len(doc))
        end = min(e for e in ends if e > pos)
        region = doc[pos:end]
        items = [_text(li) for li in _LI_RE.findall(region)]
        items = [i for i in items if i]
        if items:
            out[bpk_id] = " ".join(items)
    return out


def parse_list_page(doc: str) -> list[Reg]:
    """Parse a BPK search results page into Reg objects."""
    abstracts = _abstracts(doc)
    regs: list[Reg] = []
    for chunk in _ROW_SPLIT.split(doc):
        match = _DETAIL_HREF.search(chunk)
        if not match:
            continue
        bpk_id, slug = match.group(1), match.group(2)
        kind_line = _text(_first_group(_KIND_RE, chunk))
        kind, number, year = parse_kind_number_year(kind_line)
        regs.append(
            Reg(
                bpk_id=bpk_id,
                url=f"{BPK_BASE}/Details/{bpk_id}/{slug}",
                kind=kind,
                number=number,
                year=year,
                title=_text(_first_group(_TITLE_RE, chunk)),
                abstract=abstracts.get(bpk_id, ""),
                status_text=_text(_first_group(_STATUS_RE, chunk)).lstrip("• ").strip(),
                category=_text(_first_group(_CATEGORY_RE, chunk)),
                status_reg=_text(_first_group(_STATUS_REG_RE, chunk)),
            )
        )
    return regs


def dedupe(regs: list[Reg]) -> list[Reg]:
    """One entry per bpk_id; a tema-derived domain_hint wins over a jenis one."""
    out: dict[str, Reg] = {}
    for reg in regs:
        previous = out.get(reg.bpk_id)
        if previous is None:
            out[reg.bpk_id] = reg
        elif previous.domain_hint is None and reg.domain_hint is not None:
            out[reg.bpk_id] = reg
    return list(out.values())


# --------------------------------------------------------------------------
# detail page parsing
# --------------------------------------------------------------------------

_DETAIL_FIELD = re.compile(
    r'<div class="col-lg-3 fw-bold">(?P<label>[^<]+)</div>\s*'
    r'<div class="col-lg-9">\s*<span>\s*(?P<value>[^<]+?)\s*</span>',
    re.S,
)

_MONTHS_ID = {
    "januari": 1, "februari": 2, "maret": 3, "april": 4, "mei": 5, "juni": 6,
    "juli": 7, "agustus": 8, "september": 9, "oktober": 10, "november": 11,
    "desember": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "agu": 8,
    "agt": 8, "sep": 9, "okt": 10, "nov": 11, "des": 12,
}

_DATE_ID = re.compile(r"(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})")


def parse_indonesian_date(text: str) -> str | None:
    """Convert '27 Agustus 2026' to '2026-08-27'. Returns None if unparseable."""
    match = _DATE_ID.search(text or "")
    if not match:
        return None
    day, month_name, year = match.groups()
    month = _MONTHS_ID.get(month_name.lower())
    if not month:
        return None
    try:
        return date(int(year), month, int(day)).isoformat()
    except ValueError:
        return None


def parse_detail_page(doc: str) -> DetailDates:
    """Extract the enacted / promulgated / effective dates from a BPK detail page."""
    fields: dict[str, str] = {}
    for match in _DETAIL_FIELD.finditer(doc):
        label = match.group("label").strip().lower()
        fields[label] = match.group("value")
    return DetailDates(
        enacted=parse_indonesian_date(fields.get("tanggal penetapan", "")),
        promulgated=parse_indonesian_date(fields.get("tanggal pengundangan", "")),
        effective=parse_indonesian_date(fields.get("tanggal berlaku", "")),
    )


# --------------------------------------------------------------------------
# scope - private-sector, central government only
# --------------------------------------------------------------------------

OUT_OF_SCOPE_PATTERNS = (
    r"Peraturan Daerah",
    r"Peraturan Perundang-undangan Daerah",
    r"Peraturan Gubernur (?!Lembaga)",
    r"Peraturan Bupati",
    r"Peraturan Walikota",
    r"Peraturan Daerah Khusus",
    r"Peraturan Daerah Istimewa",
    r"Qanun",
    r"Badan Kepegawaian Negara",
)


def in_scope(reg: Reg) -> bool:
    """True when the regulation concerns a private-sector employer's people.

    Two tests. The instrument must be a central-government one, and it must
    sit in a subject category that concerns employment, pay, tax or social
    security. Customs, transport tariffs, village funds and the rest are not
    the business of an HCM product.

    A regulation with no category is kept. It is not known to be off-topic,
    and a rule that cannot be placed is the rule most likely to matter.
    """
    if any(
        re.search(pattern, reg.kind, re.IGNORECASE)
        for pattern in OUT_OF_SCOPE_PATTERNS
    ):
        return False
    title = reg.title or ""
    if STATE_APPARATUS_RE.search(title):
        return False
    if reg.category and reg.category in SCOPE_CATEGORIES:
        return True
    if SCOPE_SUBJECT_RE.search(title) and not SCOPE_SUBJECT_EXCLUDE_RE.search(title):
        return True
    # A regulation with no category is kept: it is not known to be off-topic.
    return not reg.category


# --------------------------------------------------------------------------
# fetching
# --------------------------------------------------------------------------


def build_queries(years: list[int]) -> list[Query]:
    """Every jenis and tema filter, for every requested year."""
    queries: list[Query] = []
    for year in years:
        for filter_id, _domain in JENIS_QUERIES:
            queries.append(Query(filter="jenis", filter_id=filter_id, year=year))
        for filter_id, domain in TEMA_QUERIES:
            queries.append(
                Query(filter="tema", filter_id=filter_id, year=year, domain_hint=domain)
            )
    return queries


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
    refused rather than guessed at.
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


def _query_label(query: Query) -> str:
    return f"{query.filter}={query.filter_id}&tahun={query.year}"


def parse_last_page(doc: str) -> int:
    """Highest page number in the BPK pagination links. 1 when there is none.

    BPK paginates with `p` (`&p=2`); `page` is a different parameter and does
    not control page size. Without following `p` the collector silently sees
    only the first 10 results of each filter.
    """
    pages = [int(number) for number in re.findall(r"(?:\?|&amp;|&)p=(\d+)", doc)]
    return max(pages) if pages else 1


def _run_query(query: Query, fetch) -> tuple[list[Reg], list[FetchError]]:
    """Fetch every page of one query. Returns (rows, errors).

    A page that fails does not discard the rows already parsed: the query is
    reported as incomplete with the failing page named, and truncation at the
    page cap is reported rather than silently returning a short list.
    """
    regs: list[Reg] = []
    errors: list[FetchError] = []
    last_page = 1
    pages_fetched = 0
    for page in range(1, MAX_PAGES_PER_QUERY + 1):
        url = f"{BPK_SEARCH}?" + urllib.parse.urlencode(
            {query.filter: query.filter_id, "tahun": query.year, "p": page}
        )
        try:
            doc = fetch(url)
        except Exception as exc:
            errors.append(
                FetchError(
                    source=f"{_query_label(query)} p={page}",
                    reason="unreachable",
                    detail=f"{type(exc).__name__}: {exc}",
                )
            )
            break
        try:
            page_regs = parse_list_page(doc)
        except Exception as exc:
            errors.append(
                FetchError(
                    source=f"{_query_label(query)} p={page}",
                    reason="parse_error",
                    detail=f"{type(exc).__name__}: {exc}",
                )
            )
            break
        for reg in page_regs:
            if reg.domain_hint is None:
                reg.domain_hint = query.domain_hint
        regs.extend(page_regs)
        pages_fetched = page
        last_page = max(last_page, parse_last_page(doc))
        if page >= last_page:
            break
    if last_page > MAX_PAGES_PER_QUERY:
        errors.append(
            FetchError(
                source=_query_label(query),
                reason="truncated",
                detail=(
                    f"result set has {last_page} pages; only the first "
                    f"{pages_fetched} were read"
                ),
            )
        )
    return regs, errors


def fetch_all(
    queries: list[Query],
    fetch=None,
    counts: dict[str, int] | None = None,
) -> tuple[list[Reg], list[FetchError]]:
    """Run every query concurrently. Returns (regs, errors). Never raises.

    `counts`, when given, receives the row count of each query label; the
    caller uses it to notice a filter that stopped returning rows.
    """
    fetch = fetch or http_get
    results: list[Reg] = []
    errors: list[FetchError] = []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(_run_query, query, fetch): query for query in queries}
        for future in as_completed(futures):
            query = futures[future]
            try:
                page_regs, page_errors = future.result()
            except Exception as exc:
                errors.append(
                    FetchError(
                        source=_query_label(query),
                        reason="unreachable",
                        detail=f"{type(exc).__name__}: {exc}",
                    )
                )
                continue
            results.extend(page_regs)
            errors.extend(page_errors)
            if counts is not None:
                counts[_query_label(query)] = len(page_regs)
    if queries and not results and not any(
        error.reason in ("unreachable", "parse_error") for error in errors
    ):
        errors.append(
            FetchError(
                source="bpk",
                reason="empty_result",
                detail=(
                    f"all {len(queries)} queries returned zero rows - the search "
                    "page markup may have changed"
                ),
            )
        )
    return results, errors


def check_query_rows(
    counts: dict[str, int],
    state: dict,
    errors: list[FetchError],
) -> None:
    """Report a filter that stopped returning rows, and store the new counts.

    Eight jenis filters legitimately return zero rows, so a zero-row result
    is only an error when the same filter returned rows last time. A query
    never seen before has no baseline to contradict.
    """
    stored = state.get("query_rows")
    if not isinstance(stored, dict):
        stored = {}
    for label, count in counts.items():
        previous = stored.get(label)
        if count == 0 and isinstance(previous, int) and previous > 0:
            errors.append(
                FetchError(
                    source=label,
                    reason="empty_result",
                    detail=(
                        f"{previous} rows last time, 0 now - the search markup "
                        "may have changed"
                    ),
                )
            )
    state["query_rows"] = {**stored, **counts}


def fetch_detail(url: str, fetch=None) -> DetailDates:
    """Fetch and parse one detail page.

    A BPK template change makes every date come back None rather than
    raising, so the caller must treat an all-None result as a parse
    failure, not as data.
    """
    fetch = fetch or http_get
    return parse_detail_page(fetch(url))


# --------------------------------------------------------------------------
# state, diff and countdown
# --------------------------------------------------------------------------


def _quarantine(file_path: Path) -> None:
    """Move an unusable state file aside, never overwriting an earlier one."""
    target = file_path.with_name(file_path.name + ".corrupt")
    index = 1
    while target.exists():
        target = file_path.with_name(f"{file_path.name}.corrupt.{index}")
        index += 1
    try:
        file_path.replace(target)
    except OSError:
        pass


def load_state(path) -> dict:
    """Read state; a missing or unusable file yields a fresh empty state.

    An unusable file is renamed aside rather than deleted, so the next save
    cannot silently destroy the history it held.
    """
    file_path = Path(path)
    empty = {"version": 1, "last_run": None, "seen": {}}
    if not file_path.exists():
        return empty
    try:
        data = json.loads(file_path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        _quarantine(file_path)
        return empty
    if not isinstance(data, dict):
        _quarantine(file_path)
        return empty
    data.setdefault("version", 1)
    data.setdefault("last_run", None)
    seen = data.get("seen")
    if not isinstance(seen, dict):
        _quarantine(file_path)
        return empty
    data["seen"] = {
        bpk_id: meta for bpk_id, meta in seen.items() if isinstance(meta, dict)
    }
    return data


def save_state(path, state) -> None:
    """Write state atomically so a crash cannot truncate the file."""
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = file_path.with_name(file_path.name + ".tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(file_path)


def days_until(effective: str | None, today: date) -> int | None:
    if not effective:
        return None
    try:
        target = date.fromisoformat(effective)
    except (ValueError, TypeError):
        return None
    return (target - today).days


def _shift_month(day: date, months: int) -> date:
    """Shift a date by whole months, clamping the day to the target month."""
    total = day.year * 12 + (day.month - 1) + months
    year, month = divmod(total, 12)
    month += 1
    last = calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last))


def report_window(
    today: date,
    back: int = WINDOW_BACK_MONTHS,
    forward: int = WINDOW_FORWARD_MONTHS,
) -> tuple[date, date]:
    """The reporting window: first day of the month before, last of the month after."""
    start = _shift_month(today, -back).replace(day=1)
    end = _shift_month(today, forward)
    last = calendar.monthrange(end.year, end.month)[1]
    return start, date(end.year, end.month, last)


def in_report_window(
    effective: str | None,
    promulgated: str | None,
    start: date,
    end: date,
) -> bool:
    """True when the regulation takes effect inside the reporting window.

    A regulation with no effective date is placed by its promulgation date. One
    with neither date is kept: an undated rule cannot be shown to fall outside
    the window, and dropping it would hide the rule that most needs watching.
    """
    iso = effective or promulgated
    if not iso:
        return True
    try:
        when = date.fromisoformat(iso)
    except (ValueError, TypeError):
        return True
    return start <= when <= end


def due_windows(days: int | None, notified: set[str]) -> list[str]:
    """Countdown windows that apply now and have not fired before.

    Ordered widest first (180, 90, 30, 7). The last entry is the most urgent
    window and is the one reported.
    """
    if days is None or days < 0:
        return []
    return [
        str(window)
        for window in COUNTDOWN_WINDOWS
        if days <= window and str(window) not in notified
    ]


def derive_status(effective_date: str | None, today: date) -> str:
    """'belum_berlaku' before the effective date, 'berlaku' once it has
    passed, 'unknown' when there is no date.

    The list page's status text is relative ('3 bulan yang lalu') and cannot
    be compared against a date, so the effective date is the only source.
    """
    if not effective_date:
        return "unknown"
    return "belum_berlaku" if effective_date > today.isoformat() else "berlaku"


def diff(results: list[Reg], state: dict, today: date):
    """Split results into (not yet offered, due soon). Pure - does not mutate state.

    "Not yet offered" is not the same as "not yet seen": a rule that fell
    outside the reporting window is remembered but never offered, so it is
    still reported once it enters the window.
    """
    seen = state.get("seen", {})
    new_items = []
    for reg in results:
        meta = seen.get(reg.bpk_id)
        # A rule missing from the state is new. A rule already in it is new
        # only if it was held back by the reporting window. A rule in a state
        # written before the window existed counts as reported.
        if meta is None or not meta.get("offered", True):
            new_items.append(reg)

    effective: dict[str, str | None] = {
        bpk_id: meta.get("effective_date") for bpk_id, meta in seen.items()
    }
    titles: dict[str, str] = {
        bpk_id: meta.get("title", "") for bpk_id, meta in seen.items()
    }
    kinds: dict[str, str] = {
        bpk_id: meta.get("kind", "") for bpk_id, meta in seen.items()
    }
    by_id = {reg.bpk_id: reg for reg in results}
    for reg in results:
        if reg.effective_date:
            effective[reg.bpk_id] = reg.effective_date
        titles.setdefault(reg.bpk_id, reg.title)
        kinds.setdefault(reg.bpk_id, reg.kind)

    due_soon: list[dict] = []
    for bpk_id, effective_date in effective.items():
        # A rule that is not in `seen` yet still counts down: it may have been
        # discovered too late for the widest countdown window.
        meta = seen.get(bpk_id, {})
        remaining = days_until(effective_date, today)
        fired = due_windows(remaining, set(meta.get("notified_windows", [])))
        if not fired:
            continue
        # A rule still in the results carries its full citation; one that has
        # dropped out of them keeps only what the state holds.
        reg = by_id.get(bpk_id)
        due_soon.append(
            {
                "bpk_id": bpk_id,
                "url": reg.url if reg else None,
                "kind": kinds.get(bpk_id, ""),
                "number": reg.number if reg else None,
                "year": reg.year if reg else None,
                "title": titles.get(bpk_id, ""),
                "abstract": reg.abstract if reg else None,
                "status": derive_status(effective_date, today),
                "effective_date": effective_date,
                "days_until": remaining,
                "window": fired[-1],
                "windows_fired": fired,
                "domain_hint": reg.domain_hint if reg else None,
                "category": reg.category if reg else None,
                "status_reg": reg.status_reg if reg else None,
            }
        )
    return new_items, due_soon


def apply_state(
    state: dict,
    results: list[Reg],
    due_soon: list[dict],
    today: date,
    offered_ids: set[str] | None = None,
) -> None:
    """Record newly seen items and mark fired countdown windows. Additive only.

    `offered_ids` names the rules actually handed to the digest. A rule outside
    it stays un-offered, so it is reported when it enters the reporting window.
    """
    seen = state.setdefault("seen", {})
    for reg in results:
        meta = seen.setdefault(
            reg.bpk_id,
            {
                "first_seen": today.isoformat(),
                "title": reg.title,
                "kind": reg.kind,
                "status": derive_status(reg.effective_date, today),
                "effective_date": reg.effective_date,
                "notified_windows": [],
            },
        )
        if reg.effective_date:
            meta["effective_date"] = reg.effective_date
        # The stored status is the derived one; the list page's relative prose
        # ("Berlaku mulai 3 bulan yang lalu") means nothing once read back.
        meta["status"] = derive_status(meta.get("effective_date"), today)
        if offered_ids is None:
            meta["offered"] = True
        else:
            meta["offered"] = reg.bpk_id in offered_ids
    for item in due_soon:
        meta = seen.get(item["bpk_id"])
        if not meta:
            continue
        merged = set(meta.get("notified_windows", [])) | set(item["windows_fired"])
        meta["notified_windows"] = sorted(merged, key=int)
    state["last_run"] = datetime.now().astimezone().isoformat(timespec="seconds")


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

DEFAULT_STATE = Path(__file__).resolve().parent.parent / "state" / "seen.json"


def reg_payload(reg: Reg, today: date) -> dict:
    """Serialise a Reg for the collector's JSON output.

    `status` is derived from the effective date rather than the search
    page, whose status text is relative ('3 bulan yang lalu') and cannot
    be compared against today's date.
    """
    return {
        "bpk_id": reg.bpk_id,
        "url": reg.url,
        "kind": reg.kind,
        "number": reg.number,
        "year": reg.year,
        "title": reg.title,
        "abstract": reg.abstract,
        "status_text": reg.status_text,
        "status": derive_status(reg.effective_date, today),
        "effective_date": reg.effective_date,
        "promulgated_date": reg.promulgated_date,
        "enacted_date": reg.enacted_date,
        "domain_hint": reg.domain_hint,
        "category": reg.category,
        "status_reg": reg.status_reg,
        "source": reg.source,
    }


def main(argv=None, fetch=None, detail_fetch=None) -> int:
    """Run the collector and print the JSON payload.

    `fetch` and `detail_fetch` are fetch callables returning page HTML, the
    same seam `fetch_all` and `fetch_detail` use, so a test can drive the
    whole pipeline without the network.
    """
    parser = argparse.ArgumentParser(
        description="Collect Indonesian HR / payroll / attendance regulation updates."
    )
    parser.add_argument("--state", default=str(DEFAULT_STATE))
    parser.add_argument("--years", default="")
    parser.add_argument("--no-detail", action="store_true")
    args = parser.parse_args(argv)

    today = date.today()
    years = []
    for part in args.years.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            years.append(int(part))
        except ValueError:
            parser.error(f"--years expects comma-separated integers, got {part!r}")
    if not years:
        years = [today.year, today.year - 1]

    state = load_state(args.state)
    first_run = not state.get("seen")
    queries = build_queries(years)
    counts: dict[str, int] = {}
    raw_results, errors = fetch_all(queries, fetch=fetch, counts=counts)
    check_query_rows(counts, state, errors)
    unique_results = dedupe(raw_results)
    scoped = [reg for reg in unique_results if in_scope(reg)]

    known_ids = set(state.get("seen", {}))
    new_ids = {reg.bpk_id for reg in scoped} - known_ids
    if not args.no_detail:
        pending = [
            reg for reg in scoped
            if reg.bpk_id in new_ids
            or not state["seen"].get(reg.bpk_id, {}).get("effective_date")
        ]
        if pending:
            with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
                futures = {
                    pool.submit(fetch_detail, reg.url, detail_fetch): reg
                    for reg in pending
                }
                for future in as_completed(futures):
                    reg = futures[future]
                    try:
                        dates = future.result()
                    except Exception as exc:
                        errors.append(
                            FetchError(
                                source=reg.url,
                                reason="detail_unreachable",
                                detail=f"{type(exc).__name__}: {exc}",
                            )
                        )
                        continue
                    if not any((dates.enacted, dates.promulgated, dates.effective)):
                        errors.append(
                            FetchError(
                                source=reg.url,
                                reason="parse_error",
                                detail=(
                                    "detail page carried no date field - the BPK "
                                    "template may have changed"
                                ),
                            )
                        )
                        continue
                    reg.enacted_date = dates.enacted
                    reg.promulgated_date = dates.promulgated
                    reg.effective_date = dates.effective

    new_items, due_soon = diff(scoped, state, today)
    window_start, window_end = report_window(today)
    candidates = len(new_items)
    new_items = [
        reg
        for reg in new_items
        if in_report_window(
            reg.effective_date, reg.promulgated_date, window_start, window_end
        )
    ]
    due_candidates = len(due_soon)
    due_soon = [
        item
        for item in due_soon
        if in_report_window(item.get("effective_date"), None, window_start, window_end)
    ]
    apply_state(
        state,
        scoped,
        due_soon,
        today,
        offered_ids={reg.bpk_id for reg in new_items}
        | {item["bpk_id"] for item in due_soon},
    )
    # A newly discovered rule is reported once, under "not yet in force",
    # which already shows its countdown. apply_state has consumed its
    # countdown window, so dropping it here does not make it re-fire.
    new_bpk_ids = {reg.bpk_id for reg in new_items}
    due_soon = [item for item in due_soon if item["bpk_id"] not in new_bpk_ids]

    payload = {
        "run_date": today.isoformat(),
        "first_run": first_run,
        "sources_ok": not errors,
        "errors": [asdict(error) for error in errors[:MAX_ERRORS_REPORTED]],
        "error_count": len(errors),
        "new": [reg_payload(reg, today) for reg in new_items],
        "due_soon": due_soon,
        "stats": {
            "queries": len(queries),
            "raw_rows": len(raw_results),
            "unique": len(unique_results),
            "in_scope": len(scoped),
            "out_of_topic": len(unique_results) - len(scoped),
            "uncategorised": sum(1 for reg in unique_results if not reg.category),
            "window_start": window_start.isoformat(),
            "window_end": window_end.isoformat(),
            "excluded_by_window": candidates - len(new_items) + due_candidates - len(due_soon),
        },
    }
    # A redirected Windows stdout uses the ANSI code page, which mangles the
    # Indonesian text; force UTF-8 so the payload survives a redirect.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    # Commit state only after the payload has been emitted: a print-time
    # failure must not leave the run's findings recorded as already reported.
    save_state(args.state, state)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
