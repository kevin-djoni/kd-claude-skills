# id-hr-regulation-tracker Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a skill that detects new Indonesian central-government regulations affecting Core HR, Payroll, Tax, and Time & Attendance for private-sector employers, and reports them as a bilingual (Bahasa Indonesia / English) digest.

**Architecture:** A deterministic Python collector (`scripts/collect.py`) fetches, parses, diffs and persists. It decides *what is new*. Claude decides *what matters* by reading the collector's JSON plus a small number of government portals, then composes a bilingual digest. Judgment never leaks into the collector; fetching never leaks into the prompt.

**Tech Stack:** Python 3.12 (standard library only — `urllib`, `re`, `html`, `json`, `dataclasses`, `concurrent.futures`, `unittest`), `surf` CLI for the web sweep, Claude Code skills framework.

## Post-review amendments

The final whole-branch review raised findings that the task plan above does not
contain. They were applied after the plan was executed, in this order:

- **Detail-page parse failure was silent.** `fetch_detail` returning all-None
  dates must raise a `parse_error`, not leave every effective date null while
  `sources_ok` stayed true. (`6a1f901`)
- **`due_soon` entries were too thin to publish.** They now carry `url`,
  `number`, `year`, `abstract`, `status` and `domain_hint`, and `category` /
  `status_reg` are surfaced rather than discarded. (`9064ce9`)
- **Composite citations were truncated.** `Nomor 168/PMK.05/2015` yielded
  `168/PMK`; the number group now allows dots and takes the year from the
  number's last segment. (`a2b0576`)
- **A newly found rule was reported twice**, in both `new` and `due_soon`.
  `main` now drops `due_soon` entries that are already in `new`. (`34e3fe3`)
- **`empty_result` was all-or-nothing.** A per-query row-count baseline in
  state now detects a filter that stopped returning rows. (`cafac88`)
- **State stores a derived status and a timestamped `last_run`.** (`0f59aaa`)
- **`SKILL.md` was corrected** on `due_soon` keys, the non-durable cron, the
  working directory, Indonesian trigger terms, the P2/P3 failure rule, the
  `domain_hint` mapping and the cross-section dedupe rule. (`db85a2f`)
- **The reported error list is capped** with the true total in `error_count`.

---

## Global Constraints

- **Python 3.12, standard library only.** No `pip install`. `requests`, `bs4`, `lxml`, `pytest` are forbidden — `urllib` + `re` is sufficient and the regexes below are written against the real markup.
- **Windows / Git Bash.** Forward slashes, `/dev/null`, `cmd //c` for `cmd` builtins.
- **Tests must never touch the network.** Every test runs against saved HTML fixtures under `scripts/fixtures/`.
- **Scope is private-sector central government only.** Regional rules (Perda/Pergub/Perbup/Perwali/Qanun), ASN rules, and sector-specific rules are excluded.
- **Output is bilingual.** Bahasa Indonesia first, English alongside.
- **Never fabricate.** An item is either verified against an official source or it is quarantined in the "unconfirmed signals" section.
- **`state/` is gitignored.** Runtime bookkeeping never enters the repo history. `reports/` IS committed.
- **BPK filter IDs live in `collect.py`** (executable source of truth). `references/sources.md` documents them and states where the executable copy lives.

## Source Markup Reference (verified 2026-12-09)

Every regex below was written against the live BPK markup. Do not change them without re-capturing a fixture.

**Search page** — `https://peraturan.bpk.go.id/Search?jenis=<id>&tahun=<yy>`
One result per `<div class="card-body p-xl-10 p-8 d-flex">` block:

```html
<div class="col-lg-8 fw-semibold fs-5">
  <a class="text-gray-600 text-decoration-none" href="/Details/353711/permenaker-no-12-tahun-2026">
    Peraturan Menteri Ketenagakerjaan Nomor 12 Tahun 2026
  </a>
</div>
<div class="col-lg-4"><div class="text-end">
  <span class="text-muted">&#x2022; Berlaku mulai 3 bulan yang lalu</span>
</div></div>
<div class="col-lg-10 fs-2 fw-bold pe-4">
  <a href="/Details/353711/permenaker-no-12-tahun-2026">
    Perubahan Ketiga atas Peraturan Menteri Ketenagakerjaan Nomor 8 Tahun 2025 tentang …
  </a>
</div>
<span class="badge badge-light-primary mb-2">Standar / Pedoman</span>
<div class="fw-bold bg-light-primary text-primary px-4 py-2">Mengubah</div>
```

The abstract lives in a per-result modal inside the same card:
`<div class="modal fade" id="abstrak-353711">` → `<ul class="dash"><li>…</li></ul>`.

**Details page** — `https://peraturan.bpk.go.id/Details/<id>/<slug>`

```html
<div class="col-lg-3 fw-bold">Tanggal Penetapan</div>
<div class="col-lg-9"><span>24 Agustus 2026</span></div>
```

Same shape for `Tanggal Pengundangan` and `Tanggal Berlaku`. Month names are Indonesian: Januari, Februari, Maret, April, Mei, Juni, Juli, Agustus, September, Oktober, November, Desember.

---

### Task 1: Scaffold the skill and parse BPK search results

**Files:**
- Create: `id-hr-regulation-tracker/scripts/collect.py`
- Create: `id-hr-regulation-tracker/scripts/test_collect.py`
- Create: `id-hr-regulation-tracker/scripts/fixtures/bpk_list_page.html`
- Create: `id-hr-regulation-tracker/.gitignore`

**Interfaces:**
- Consumes: nothing (first task)
- Produces:
  - `parse_list_page(doc: str) -> list[Reg]`
  - `parse_kind_number_year(text: str) -> tuple[str, str | None, str | None]`
  - `dedupe(regs: list[Reg]) -> list[Reg]`
  - dataclasses `Reg`, `Query`, `DetailDates`, `FetchError`
  - module constants `BPK_BASE`, `BPK_SEARCH`, `BPK_DETAIL`, `USER_AGENT`, `HTTP_TIMEOUT`, `MAX_WORKERS`, `COUNTDOWN_WINDOWS`, `JENIS_QUERIES`, `TEMA_QUERIES`

- [ ] **Step 1: Create the directory layout and gitignore**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills"
mkdir -p id-hr-regulation-tracker/scripts/fixtures id-hr-regulation-tracker/references id-hr-regulation-tracker/reports
printf 'state/\n' > id-hr-regulation-tracker/.gitignore
```

Expected: `id-hr-regulation-tracker/.gitignore` contains `state/`.

- [ ] **Step 2: Capture the BPK search-page fixture**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills/id-hr-regulation-tracker"
curl -sL -m 60 -A "Mozilla/5.0" \
  "https://peraturan.bpk.go.id/Search?jenis=105&tahun=2026" \
  -o scripts/fixtures/bpk_list_page.html
wc -c scripts/fixtures/bpk_list_page.html
```

Expected: roughly 190 000–220 000 bytes. Under 5 000 bytes means the request was blocked — re-run with the URL quoted exactly as above.

- [ ] **Step 3: Confirm the fixture contains what the parser expects**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills/id-hr-regulation-tracker"
grep -c 'class="card-body p-xl-10 p-8 d-flex"' scripts/fixtures/bpk_list_page.html
grep -c 'id="abstrak-' scripts/fixtures/bpk_list_page.html
grep -c 'class="col-lg-8 fw-semibold fs-5"' scripts/fixtures/bpk_list_page.html
```

Expected: all three counts equal (the number of regulations on the page, ~10). **If they differ, the page layout changed — stop and re-inspect the live markup before writing the parser.**

- [ ] **Step 4: Write the failing test**

Create `id-hr-regulation-tracker/scripts/test_collect.py`:

```python
"""Offline tests for collect.py. Never touches the network."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from collect import dedupe, parse_kind_number_year, parse_list_page  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"


class TestKindNumberYear(unittest.TestCase):
    def test_parses_nomor_tahun_form(self):
        kind, number, year = parse_kind_number_year(
            "Peraturan Menteri Ketenagakerjaan Nomor 12 Tahun 2026"
        )
        self.assertEqual(kind, "Peraturan Menteri Ketenagakerjaan")
        self.assertEqual(number, "12")
        self.assertEqual(year, "2026")

    def test_parses_no_dot_citation_form(self):
        kind, number, year = parse_kind_number_year(
            "Peraturan Menteri Ketenagakerjaan NO. 12, BN 2026 (598); 4 hlm"
        )
        self.assertEqual(kind, "Peraturan Menteri Ketenagakerjaan")
        self.assertEqual(number, "12")
        self.assertEqual(year, "2026")

    def test_unparseable_text_is_returned_verbatim(self):
        kind, number, year = parse_kind_number_year("Peraturan Khusus")
        self.assertEqual(kind, "Peraturan Khusus")
        self.assertIsNone(number)
        self.assertIsNone(year)


class TestParseListPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        doc = (FIXTURES / "bpk_list_page.html").read_text(encoding="utf-8", errors="replace")
        cls.regs = parse_list_page(doc)

    def test_finds_every_result_row(self):
        self.assertGreaterEqual(len(self.regs), 5)

    def test_row_fields_are_populated(self):
        reg = self.regs[0]
        self.assertTrue(reg.bpk_id.isdigit())
        self.assertTrue(reg.url.startswith("https://peraturan.bpk.go.id/Details/"))
        self.assertIn("Tenaga Kerja", reg.kind)
        self.assertEqual(reg.number, "12")
        self.assertEqual(reg.year, "2026")
        self.assertTrue(len(reg.title) > 20)
        self.assertTrue(reg.abstract)

    def test_status_text_is_captured_without_the_bullet(self):
        reg = self.regs[0]
        self.assertFalse(reg.status_text.startswith("•"))
        self.assertTrue(reg.status_text)

    def test_abstract_is_read_from_the_modal(self):
        abstracts = [r.abstract for r in self.regs if r.abstract]
        self.assertGreaterEqual(len(abstracts), 1)
        self.assertTrue(any(len(a) > 80 for a in abstracts))

    def test_dedupe_keeps_one_entry_per_bpk_id(self):
        self.assertEqual(len(dedupe(self.regs + self.regs)), len(self.regs))


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 5: Run the test to verify it fails**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills/id-hr-regulation-tracker"
python scripts/test_collect.py -v
```

Expected: `ModuleNotFoundError: No module named 'collect'`.

- [ ] **Step 6: Create `collect.py` with the types and the list parser**

Create `id-hr-regulation-tracker/scripts/collect.py`:

```python
"""Collect Indonesian HR / payroll / attendance regulation updates from BPK.

This module is the deterministic half of the `id-hr-regulation-tracker` skill.
It decides *what is new*. It never decides *what matters* - materiality,
summary and product impact are Claude's job (see SKILL.md phase P1).
"""
from __future__ import annotations

import html as html_lib
import re
from dataclasses import dataclass

BPK_BASE = "https://peraturan.bpk.go.id"
BPK_SEARCH = f"{BPK_BASE}/Search"
BPK_DETAIL = f"{BPK_BASE}/Details"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) kd-claude-skills/1.0"
HTTP_TIMEOUT = 30
MAX_WORKERS = 8
MAX_PAGES_PER_QUERY = 120
REQUEST_DELAY = 0.05
COUNTDOWN_WINDOWS = (90, 30, 7)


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
    status_text: str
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
```


Continue `collect.py` with the parsing helpers and the two parser functions:

```python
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
_KIND_NUM_YEAR = re.compile(
    r"^(?P<kind>[^\n]+?)\s+(?:Nomor|No\.)\s*(?P<number>[0-9]+(?:/[A-Za-z0-9]+)*)"
    r"(?P<rest>.*?)\b(?P<year>(?:19|20)\d{2})\b",
    re.IGNORECASE | re.DOTALL,
)


def _text(fragment: str) -> str:
    """Strip tags, decode entities, collapse whitespace.

    Tags are stripped *before* entities are decoded so an escaped
    ``&lt;p&gt;`` in the source is not mistaken for a real tag.
    """
    return _WS_RE.sub(" ", html_lib.unescape(_TAG_RE.sub(" ", fragment))).strip()


def _first_group(pattern: re.Pattern[str], text: str) -> str:
    match = pattern.search(text)
    return match.group(1) if match else ""


def parse_kind_number_year(text: str) -> tuple[str, str | None, str | None]:
    """Split 'Peraturan Menteri Ketenagakerjaan Nomor 12 Tahun 2026' into parts."""
    match = _KIND_NUM_YEAR.match(text.strip())
    if not match:
        return (text.strip(), None, None)
    kind = match.group("kind").strip(" -–—,")
    return (kind, match.group("number"), match.group("year"))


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
```

- [ ] **Step 7: Run the test to verify it passes**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills/id-hr-regulation-tracker"
python scripts/test_collect.py -v
```

Expected: all tests report `ok`. If `test_row_fields_are_populated` fails on `reg.number` or `reg.year`, the fixture's first row is not Permenaker 12/2026 — read the actual values from the failure message and correct the two assertions to match.

- [ ] **Step 8: Commit**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills"
git add id-hr-regulation-tracker/.gitignore id-hr-regulation-tracker/scripts/collect.py id-hr-regulation-tracker/scripts/test_collect.py id-hr-regulation-tracker/scripts/fixtures/bpk_list_page.html
git commit -m "feat(regulation-tracker): parse BPK search results

Extract kind/number/year, title, status, category and the inline
abstract modal for each regulation on a BPK search page."
```

---

### Task 2: Parse BPK detail pages for absolute dates

**Files:**
- Modify: `id-hr-regulation-tracker/scripts/collect.py`
- Modify: `id-hr-regulation-tracker/scripts/test_collect.py`
- Create: `id-hr-regulation-tracker/scripts/fixtures/bpk_detail_page.html`

**Interfaces:**
- Consumes: `Reg`, `DetailDates` (Task 1)
- Produces: `parse_detail_page(doc: str) -> DetailDates`, `parse_indonesian_date(text: str) -> str | None`

- [ ] **Step 1: Capture the BPK detail-page fixture**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills/id-hr-regulation-tracker"
curl -sL -m 60 -A "Mozilla/5.0" \
  "https://peraturan.bpk.go.id/Details/353711/permenaker-no-12-tahun-2026" \
  -o scripts/fixtures/bpk_detail_page.html
wc -c scripts/fixtures/bpk_detail_page.html
grep -c 'Tanggal Berlaku' scripts/fixtures/bpk_detail_page.html
```

Expected: roughly 40 000–50 000 bytes, and at least one `Tanggal Berlaku` occurrence. If the page is a 404 shell, pick any `/Details/<id>/<slug>` link out of the Task 1 fixture and use that instead.

- [ ] **Step 2: Write the failing test**

Append to `id-hr-regulation-tracker/scripts/test_collect.py`:

```python
from collect import parse_detail_page, parse_indonesian_date  # noqa: E402


class TestIndonesianDate(unittest.TestCase):
    def test_parses_full_month_name(self):
        self.assertEqual(parse_indonesian_date("27 Agustus 2026"), "2026-08-27")

    def test_parses_short_month_names(self):
        self.assertEqual(parse_indonesian_date("3 Mei 2026"), "2026-05-03")

    def test_returns_none_for_unparseable_text(self):
        self.assertIsNone(parse_indonesian_date("tidak ada tanggal"))


class TestParseDetailPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        doc = (FIXTURES / "bpk_detail_page.html").read_text(encoding="utf-8", errors="replace")
        cls.dates = parse_detail_page(doc)

    def test_extracts_all_three_dates(self):
        self.assertIsNotNone(self.dates.enacted)
        self.assertIsNotNone(self.dates.promulgated)
        self.assertIsNotNone(self.dates.effective)

    def test_dates_are_iso_formatted(self):
        for value in (self.dates.enacted, self.dates.promulgated, self.dates.effective):
            self.assertRegex(value, r"^\d{4}-\d{2}-\d{2}$")

    def test_maps_each_label_to_its_own_date(self):
        self.assertEqual(self.dates.enacted, "2026-08-24")
        self.assertEqual(self.dates.promulgated, "2026-08-27")
        self.assertEqual(self.dates.effective, "2026-08-27")

    def test_rejects_impossible_calendar_dates(self):
        self.assertIsNone(parse_indonesian_date("45 Agustus 2026"))
        self.assertIsNone(parse_indonesian_date("31 Februari 2026"))

    def test_missing_date_is_none_not_an_exception(self):
        self.assertIsNone(parse_detail_page("<html><body>nothing here</body></html>").effective)
```

- [ ] **Step 3: Run the test to verify it fails**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills/id-hr-regulation-tracker"
python scripts/test_collect.py -v
```

Expected: `ImportError: cannot import name 'parse_detail_page'`.

- [ ] **Step 4: Implement the detail parser**

First, extend the import block in `id-hr-regulation-tracker/scripts/collect.py` to:

```python
from __future__ import annotations

import html as html_lib
import re
from dataclasses import dataclass
from datetime import date
```

Then append the implementation:

```python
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
```

- [ ] **Step 5: Run the test to verify it passes**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills/id-hr-regulation-tracker"
python scripts/test_collect.py -v
```

Expected: all tests report `ok`. If `test_extracts_all_three_dates` fails, print the parsed `DetailDates` to see which label was not found - the BPK label text must match the keys `tanggal penetapan`, `tanggal pengundangan`, `tanggal berlaku` exactly. (The live BPK label is "Tanggal Penetapan", lowercased to `tanggal penetapan`.)

- [ ] **Step 6: Commit**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills"
git add id-hr-regulation-tracker/scripts/collect.py id-hr-regulation-tracker/scripts/test_collect.py id-hr-regulation-tracker/scripts/fixtures/bpk_detail_page.html
git commit -m "feat(regulation-tracker): parse BPK detail pages for absolute dates

The search page reports effective dates relatively ('3 bulan yang lalu').
Only the detail page carries exact enactment, promulgation and
effective dates, and the countdown needs exact dates."
```

---

### Task 3: Apply the private-sector scope filter

**Files:**
- Modify: `id-hr-regulation-tracker/scripts/collect.py`
- Modify: `id-hr-regulation-tracker/scripts/test_collect.py`

**Interfaces:**
- Consumes: `Reg` (Task 1)
- Produces: `in_scope(reg: Reg) -> bool`, `OUT_OF_SCOPE_PATTERNS` (tuple of regex strings)

- [ ] **Step 1: Write the failing test**

Append to `id-hr-regulation-tracker/scripts/test_collect.py`:

```python
from collect import Reg, in_scope  # noqa: E402


def _reg(kind: str) -> Reg:
    return Reg(
        bpk_id="1", url="https://example.test/1", kind=kind, number="1", year="2026",
        title="t", abstract="", status_text="", category="", status_reg="",
    )


class TestScopeFilter(unittest.TestCase):
    def test_central_private_sector_rules_are_in_scope(self):
        self.assertTrue(in_scope(_reg("Peraturan Menteri Ketenagakerjaan")))
        self.assertTrue(in_scope(_reg("Peraturan Menteri Keuangan")))
        self.assertTrue(in_scope(_reg("Peraturan Pemerintah (PP)")))
        self.assertTrue(in_scope(_reg("Peraturan BPJS Ketenagakerjaan")))

    def test_regional_rules_are_out_of_scope(self):
        self.assertFalse(in_scope(_reg("Peraturan Daerah (Perda)")))
        self.assertFalse(in_scope(_reg("Peraturan Gubernur (Pergub)")))
        self.assertFalse(in_scope(_reg("Peraturan Bupati (Perbup)")))
        self.assertFalse(in_scope(_reg("Peraturan Walikota (Perwali)")))

    def test_asn_rules_are_out_of_scope(self):
        self.assertFalse(in_scope(_reg("Peraturan Badan Kepegawaian Negara")))
        self.assertFalse(in_scope(_reg("Keputusan Badan Kepegawaian Negara")))

    def test_regional_legislation_category_is_out_of_scope(self):
        self.assertFalse(in_scope(_reg("Peraturan Perundang-undangan Daerah")))

    def test_central_rule_sharing_a_regional_prefix_is_in_scope(self):
        self.assertTrue(in_scope(_reg("Peraturan Gubernur Lembaga Ketahanan Nasional")))
```

- [ ] **Step 2: Capture a regional fixture and add a fixture-backed test**

Regional rules reach the collector through the `tema` queries, so the filter
needs a real regional page to be tested against.

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills/id-hr-regulation-tracker"
curl -sL -m 60 -A "Mozilla/5.0"   "https://peraturan.bpk.go.id/Search?jenis=19&tahun=2026"   -o scripts/fixtures/bpk_regional_page.html
wc -c scripts/fixtures/bpk_regional_page.html
```

Expected: a page with at least one result row. `jenis=19` is "Peraturan Daerah (Perda)".

Then append to `id-hr-regulation-tracker/scripts/test_collect.py`:

```python
from collect import parse_list_page  # noqa: E402


class TestScopeFilterAgainstRealMarkup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        doc = (FIXTURES / "bpk_regional_page.html").read_text(encoding="utf-8", errors="replace")
        cls.regs = parse_list_page(doc)

    def test_regional_rows_are_parsed_and_all_out_of_scope(self):
        self.assertGreaterEqual(len(self.regs), 1)
        for reg in self.regs:
            self.assertFalse(in_scope(reg), f"{reg.kind} should be out of scope")
```

`parse_list_page` is already imported at the top of the test file, so do not add a second import for it - only add `in_scope` if it is not already imported at module level.

- [ ] **Step 3: Run the test to verify it fails**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills/id-hr-regulation-tracker"
python scripts/test_collect.py -v
```

Expected: `ImportError: cannot import name 'in_scope'`.

- [ ] **Step 4: Implement the scope filter**

Append to `id-hr-regulation-tracker/scripts/collect.py`:

```python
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
    """True when the regulation can bind a private-sector employer."""
    return not any(
        re.search(pattern, reg.kind, re.IGNORECASE)
        for pattern in OUT_OF_SCOPE_PATTERNS
    )
```

- [ ] **Step 5: Run the test to verify it passes**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills/id-hr-regulation-tracker"
python scripts/test_collect.py -v
```

Expected: all tests report `ok`.

- [ ] **Step 6: Commit**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills"
git add id-hr-regulation-tracker/scripts/fixtures/bpk_regional_page.html
git commit -m "feat(regulation-tracker): filter to private-sector central rules

Regional instruments and ASN rules do not bind the customer's workforce,
so they are dropped before triage."
```

---

### Task 4: Fetch layer with concurrency and error classification

**Files:**
- Modify: `id-hr-regulation-tracker/scripts/collect.py`
- Modify: `id-hr-regulation-tracker/scripts/test_collect.py`

**Interfaces:**
- Consumes: `Query`, `Reg`, `FetchError`, `DetailDates`, `parse_list_page`, `parse_detail_page`, `JENIS_QUERIES`, `TEMA_QUERIES` (Tasks 1-2)
- Produces:
  - `build_queries(years: list[int]) -> list[Query]`
  - `fetch_all(queries: list[Query], fetch=None) -> tuple[list[Reg], list[FetchError]]`
  - `fetch_detail(url: str, fetch=None) -> DetailDates`
  - `http_get(url: str) -> str`

- [ ] **Step 1: Extend the import block**

In `id-hr-regulation-tracker/scripts/collect.py`, replace the import block with:

```python
from __future__ import annotations

import html as html_lib
import re
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
```

- [ ] **Step 2: Write the failing test**

Append to `id-hr-regulation-tracker/scripts/test_collect.py`:

```python
from collect import (  # noqa: E402
    JENIS_QUERIES,
    TEMA_QUERIES,
    Query,
    build_queries,
    fetch_all,
)


class TestBuildQueries(unittest.TestCase):
    def test_covers_every_filter_for_every_year(self):
        queries = build_queries([2025, 2026])
        self.assertEqual(len(queries), 2 * (len(JENIS_QUERIES) + len(TEMA_QUERIES)))

    def test_tema_queries_carry_a_domain_hint(self):
        queries = build_queries([2026])
        tema = [q for q in queries if q.filter == "tema"]
        self.assertTrue(tema)
        self.assertTrue(all(q.domain_hint for q in tema))


class TestFetchAll(unittest.TestCase):
    def test_unreachable_source_is_reported_not_raised(self):
        def boom(url):
            raise OSError("connection reset")

        results, errors = fetch_all([Query(filter="jenis", filter_id=105, year=2026)], fetch=boom)
        self.assertEqual(results, [])
        self.assertTrue(any(e.reason == "unreachable" for e in errors))

    def test_all_empty_is_flagged_as_empty_result(self):
        def blank(url):
            return "<html><body></body></html>"

        results, errors = fetch_all([Query(filter="jenis", filter_id=105, year=2026)], fetch=blank)
        self.assertEqual(results, [])
        self.assertTrue(any(e.reason == "empty_result" for e in errors))

    def test_successful_fetch_parses_rows(self):
        doc = (FIXTURES / "bpk_list_page.html").read_text(encoding="utf-8", errors="replace")
        results, errors = fetch_all(
            [Query(filter="jenis", filter_id=105, year=2026)], fetch=lambda url: doc
        )
        self.assertGreaterEqual(len(results), 5)
        self.assertEqual(errors, [])

    def test_follows_pagination_to_the_last_page(self):
        doc = (FIXTURES / "bpk_list_page.html").read_text(encoding="utf-8", errors="replace")
        requested = []

        def fake_fetch(url):
            requested.append(url)
            return doc

        fetch_all([Query(filter="jenis", filter_id=105, year=2026)], fetch=fake_fetch)
        self.assertEqual(len(requested), 2)
        self.assertTrue(any("p=2" in url for url in requested))

    def test_a_failing_page_keeps_the_rows_already_parsed(self):
        page_one = (FIXTURES / "bpk_list_page.html").read_text(encoding="utf-8", errors="replace")

        def fake_fetch(url):
            if "p=2" in url:
                raise OSError("connection reset")
            return page_one

        results, errors = fetch_all(
            [Query(filter="jenis", filter_id=105, year=2026)], fetch=fake_fetch
        )
        page_one_ids = {r.bpk_id for r in parse_list_page(page_one)}
        self.assertTrue(page_one_ids & {r.bpk_id for r in results})
        self.assertTrue(any(e.reason == "unreachable" and "p=2" in e.source for e in errors))

    def test_a_result_set_deeper_than_the_cap_is_reported_as_truncated(self):
        page_one = (FIXTURES / "bpk_list_page.html").read_text(encoding="utf-8", errors="replace")
        deep = page_one.replace("&amp;p=2", "&amp;p=63")

        _, errors = fetch_all(
            [Query(filter="jenis", filter_id=105, year=2026)],
            fetch=lambda url: deep,
        )
        self.assertTrue(any(e.reason == "truncated" for e in errors))

    def test_accumulates_rows_across_pages(self):
        page_one = (FIXTURES / "bpk_list_page.html").read_text(encoding="utf-8", errors="replace")
        page_two = (FIXTURES / "bpk_regional_page.html").read_text(encoding="utf-8", errors="replace")

        def fake_fetch(url):
            return page_two if "p=2" in url else page_one

        results, _ = fetch_all(
            [Query(filter="jenis", filter_id=105, year=2026)], fetch=fake_fetch
        )
        page_one_ids = {r.bpk_id for r in parse_list_page(page_one)}
        page_two_ids = {r.bpk_id for r in parse_list_page(page_two)}
        self.assertTrue(page_one_ids & {r.bpk_id for r in results})
        self.assertTrue(page_two_ids & {r.bpk_id for r in results})

    def test_unreachable_is_not_also_reported_as_empty_result(self):
        def boom(url):
            raise OSError("connection reset")

        _, errors = fetch_all([Query(filter="jenis", filter_id=105, year=2026)], fetch=boom)
        self.assertFalse(any(e.reason == "empty_result" for e in errors))
```

- [ ] **Step 3: Run the test to verify it fails**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills/id-hr-regulation-tracker"
python scripts/test_collect.py -v
```

Expected: `ImportError: cannot import name 'build_queries'`.

- [ ] **Step 4: Implement the fetch layer**

Append to `id-hr-regulation-tracker/scripts/collect.py`:

```python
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


def http_get(url: str) -> str:
    _throttle()
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept-Language": "id-ID,id;q=0.9"},
    )
    with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT) as response:
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status}")
        return response.read().decode("utf-8", errors="replace")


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


def fetch_all(queries: list[Query], fetch=None) -> tuple[list[Reg], list[FetchError]]:
    """Run every query concurrently. Returns (regs, errors). Never raises."""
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


def fetch_detail(url: str, fetch=None) -> DetailDates:
    """Fetch and parse one detail page.

    A BPK template change makes every date come back None rather than
    raising, so the caller must treat an all-None result as a parse
    failure, not as data.
    """
    fetch = fetch or http_get
    return parse_detail_page(fetch(url))
```

- [ ] **Step 5: Run the test to verify it passes**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills/id-hr-regulation-tracker"
python scripts/test_collect.py -v
```

Expected: all tests report `ok`.

- [ ] **Step 6: Commit**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills"
git add id-hr-regulation-tracker/scripts/collect.py id-hr-regulation-tracker/scripts/test_collect.py
git commit -m "feat(regulation-tracker): concurrent BPK fetch with error classification

A source that is down and a source that returned nothing are reported
separately, so 'no new regulations' is never confused with 'the source
was unreachable'."
```

---

### Task 5: State, diff and the deadline countdown

**Files:**
- Modify: `id-hr-regulation-tracker/scripts/collect.py`
- Modify: `id-hr-regulation-tracker/scripts/test_collect.py`

**Interfaces:**
- Consumes: `Reg`, `COUNTDOWN_WINDOWS` (Tasks 1, 3)
- Produces:
  - `load_state(path) -> dict`
  - `save_state(path, state) -> None`
  - `days_until(effective: str | None, today: date) -> int | None`
  - `due_windows(days: int | None, notified: set[str]) -> list[str]`
  - `diff(results: list[Reg], state: dict, today: date) -> tuple[list[Reg], list[dict]]`
  - `apply_state(state: dict, results: list[Reg], due_soon: list[dict], today: date) -> None`

- [ ] **Step 1: Write the failing test**

Append to `id-hr-regulation-tracker/scripts/test_collect.py`:

```python
from datetime import date  # noqa: E402

from collect import apply_state, days_until, diff, due_windows  # noqa: E402


def _make_reg(bpk_id: str, effective: str | None = None) -> Reg:
    return Reg(
        bpk_id=bpk_id, url="https://example.test/x", kind="Peraturan Menteri Ketenagakerjaan",
        number="1", year="2026", title="t", abstract="", status_text="",
        category="", status_reg="", effective_date=effective,
    )


class TestCountdown(unittest.TestCase):
    def test_far_future_item_has_no_window(self):
        self.assertEqual(due_windows(120, set()), [])

    def test_ninety_day_window_fires_at_ninety(self):
        self.assertEqual(due_windows(90, set()), ["90"])

    def test_twenty_eight_days_fires_the_thirty_day_window(self):
        self.assertEqual(due_windows(28, set())[-1], "30")

    def test_already_notified_window_does_not_fire_again(self):
        self.assertEqual(due_windows(28, {"30"}), ["90"])

    def test_past_effective_date_never_fires(self):
        self.assertEqual(due_windows(-5, set()), [])

    def test_days_until_handles_missing_and_invalid_dates(self):
        self.assertIsNone(days_until(None, date(2026, 12, 9)))
        self.assertIsNone(days_until("not-a-date", date(2026, 12, 9)))
        self.assertEqual(days_until("2026-12-19", date(2026, 12, 9)), 10)


class TestDiff(unittest.TestCase):
    def test_new_item_is_reported_once_then_remembered(self):
        state = {"version": 1, "last_run": None, "seen": {}}
        results = [_make_reg("111")]
        new_items, due = diff(results, state, date(2026, 12, 9))
        self.assertEqual(len(new_items), 1)
        apply_state(state, results, due, date(2026, 12, 9))
        new_items_again, _ = diff(results, state, date(2026, 12, 10))
        self.assertEqual(new_items_again, [])

    def test_countdown_fires_once_then_goes_quiet(self):
        state = {"version": 1, "last_run": None, "seen": {}}
        results = [_make_reg("222", effective="2026-10-07")]
        _, due = diff(results, state, date(2026, 9, 10))
        self.assertTrue(due)
        apply_state(state, results, due, date(2026, 9, 10))
        _, due_again = diff(results, state, date(2026, 9, 11))
        self.assertEqual(due_again, [])

    def test_a_revised_effective_date_is_persisted(self):
        state = {
            "version": 1, "last_run": None,
            "seen": {"1": {"title": "t", "kind": "k", "status": "",
                           "effective_date": "2026-04-06", "notified_windows": []}},
        }
        apply_state(state, [_make_reg("1", effective="2026-05-16")], [], date(2026, 2, 20))
        self.assertEqual(state["seen"]["1"]["effective_date"], "2026-05-16")
        self.assertEqual(state["seen"]["1"]["notified_windows"], [])

    def test_known_item_absent_from_results_still_gets_its_countdown(self):
        state = {
            "version": 1,
            "last_run": None,
            "seen": {
                "333": {
                    "title": "t", "kind": "k", "status": "",
                    "effective_date": "2026-10-07", "notified_windows": [],
                }
            },
        }
        _, due = diff([], state, date(2026, 9, 10))
        self.assertEqual(len(due), 1)
        self.assertEqual(due[0]["bpk_id"], "333")
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills/id-hr-regulation-tracker"
python scripts/test_collect.py -v
```

Expected: `ImportError: cannot import name 'apply_state'`.

- [ ] **Step 3: Implement state, diff and the countdown**

First, extend the import block in `id-hr-regulation-tracker/scripts/collect.py` to:

```python
from __future__ import annotations

import html as html_lib
import json
import re
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date
from pathlib import Path
```

Then append the implementation:

```python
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


def due_windows(days: int | None, notified: set[str]) -> list[str]:
    """Countdown windows that apply now and have not fired before.

    Ordered widest first (90, 30, 7). The last entry is the most urgent
    window and is the one reported.
    """
    if days is None or days < 0:
        return []
    return [
        str(window)
        for window in COUNTDOWN_WINDOWS
        if days <= window and str(window) not in notified
    ]


def diff(results: list[Reg], state: dict, today: date):
    """Split results into (newly seen, due soon). Pure - does not mutate state."""
    seen = state.get("seen", {})
    new_items = [reg for reg in results if reg.bpk_id not in seen]

    effective: dict[str, str | None] = {
        bpk_id: meta.get("effective_date") for bpk_id, meta in seen.items()
    }
    titles: dict[str, str] = {
        bpk_id: meta.get("title", "") for bpk_id, meta in seen.items()
    }
    kinds: dict[str, str] = {
        bpk_id: meta.get("kind", "") for bpk_id, meta in seen.items()
    }
    for reg in results:
        if reg.effective_date:
            effective[reg.bpk_id] = reg.effective_date
        titles.setdefault(reg.bpk_id, reg.title)
        kinds.setdefault(reg.bpk_id, reg.kind)

    due_soon: list[dict] = []
    for bpk_id, effective_date in effective.items():
        # A rule that is not in `seen` yet still counts down: it may have been
        # discovered too late for the 90-day window.
        meta = seen.get(bpk_id, {})
        remaining = days_until(effective_date, today)
        fired = due_windows(remaining, set(meta.get("notified_windows", [])))
        if not fired:
            continue
        due_soon.append(
            {
                "bpk_id": bpk_id,
                "title": titles.get(bpk_id, ""),
                "kind": kinds.get(bpk_id, ""),
                "effective_date": effective_date,
                "days_until": remaining,
                "window": fired[-1],
                "windows_fired": fired,
            }
        )
    return new_items, due_soon


def apply_state(state: dict, results: list[Reg], due_soon: list[dict], today: date) -> None:
    """Record newly seen items and mark fired countdown windows. Additive only."""
    seen = state.setdefault("seen", {})
    for reg in results:
        meta = seen.setdefault(
            reg.bpk_id,
            {
                "first_seen": today.isoformat(),
                "title": reg.title,
                "kind": reg.kind,
                "status": reg.status_text,
                "effective_date": reg.effective_date,
                "notified_windows": [],
            },
        )
        if reg.effective_date:
            meta["effective_date"] = reg.effective_date
    for item in due_soon:
        meta = seen.get(item["bpk_id"])
        if not meta:
            continue
        merged = set(meta.get("notified_windows", [])) | set(item["windows_fired"])
        meta["notified_windows"] = sorted(merged, key=int)
    state["last_run"] = today.isoformat()
```

- [ ] **Step 4: Add the state-persistence tests**

Append to `id-hr-regulation-tracker/scripts/test_collect.py`:

```python
class TestStatePersistence(unittest.TestCase):
    def test_missing_file_yields_an_empty_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = load_state(Path(tmp) / "nope.json")
        self.assertEqual(state["seen"], {})

    def test_corrupt_file_is_quarantined_not_deleted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "seen.json"
            path.write_bytes(b"ÿþ not json")
            state = load_state(path)
            self.assertEqual(state["seen"], {})
            self.assertFalse(path.exists())
            self.assertTrue(path.with_name("seen.json.corrupt").exists())

    def test_a_shape_wrong_seen_is_replaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "seen.json"
            path.write_text(json.dumps({"version": 1, "seen": []}), encoding="utf-8")
            state = load_state(path)
        self.assertEqual(state["seen"], {})

    def test_save_then_load_round_trips(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "seen.json"
            state = {"version": 1, "last_run": None, "seen": {"1": {"title": "t"}}}
            save_state(path, state)
            self.assertEqual(load_state(path), state)

    def test_save_state_leaves_no_temp_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "seen.json"
            save_state(path, {"version": 1, "last_run": None, "seen": {}})
            self.assertFalse(path.with_name("seen.json.tmp").exists())
```

The test file needs `import json`, `import tempfile`, and `load_state` / `save_state` imported
from `collect`. Add them following the file's existing import style.

- [ ] **Step 5: Run the test to verify it passes**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills/id-hr-regulation-tracker"
python scripts/test_collect.py -v
```

Expected: all tests report `ok`.

- [ ] **Step 6: Commit**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills"
git commit -m "feat(regulation-tracker): add state, diff and deadline countdown

A rule is reported once when first seen, then re-surfaced at 90, 30 and
7 days before its effective date. State is additive and written
atomically; only collect.py writes it."
```

---

### Task 6: Assemble the CLI and emit the documented payload

**Files:**
- Modify: `id-hr-regulation-tracker/scripts/collect.py`
- Modify: `id-hr-regulation-tracker/scripts/test_collect.py`

**Interfaces:**
- Consumes: everything from Tasks 1-5
- Produces:
  - `reg_payload(reg: Reg, today: date) -> dict`
  - `main(argv=None, fetch=None, detail_fetch=None) -> int`

- [ ] **Step 1: Write the failing test**

Append to `id-hr-regulation-tracker/scripts/test_collect.py`:

```python
import contextlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402

from collect import main  # noqa: E402


class TestEndToEnd(unittest.TestCase):
    def test_emits_the_documented_payload(self):
        list_doc = (FIXTURES / "bpk_list_page.html").read_text(encoding="utf-8", errors="replace")
        detail_doc = (FIXTURES / "bpk_detail_page.html").read_text(encoding="utf-8", errors="replace")

        def fake_fetch(url):
            return detail_doc if "/Details/" in url else list_doc

        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "seen.json"
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                code = main(["--state", str(state_path)], fetch=fake_fetch, detail_fetch=fake_fetch)
            self.assertEqual(code, 0)
            payload = json.loads(buffer.getvalue())
            self.assertTrue(state_path.exists())

        self.assertIn("run_date", payload)
        self.assertIn("sources_ok", payload)
        self.assertIn("errors", payload)
        self.assertIn("new", payload)
        self.assertIn("due_soon", payload)
        self.assertIn("stats", payload)
        self.assertGreater(payload["stats"]["in_scope"], 0)
        self.assertGreater(len(payload["new"]), 0)

    def test_second_run_reports_nothing_new(self):
        list_doc = (FIXTURES / "bpk_list_page.html").read_text(encoding="utf-8", errors="replace")
        detail_doc = (FIXTURES / "bpk_detail_page.html").read_text(encoding="utf-8", errors="replace")

        def fake_fetch(url):
            return detail_doc if "/Details/" in url else list_doc

        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "seen.json"
            with contextlib.redirect_stdout(io.StringIO()):
                main(["--state", str(state_path)], fetch=fake_fetch, detail_fetch=fake_fetch)
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                main(["--state", str(state_path)], fetch=fake_fetch, detail_fetch=fake_fetch)
            payload = json.loads(buffer.getvalue())

        self.assertEqual(len(payload["new"]), 0)
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills/id-hr-regulation-tracker"
python scripts/test_collect.py -v
```

Expected: `ImportError: cannot import name 'main'`.

- [ ] **Step 3: Implement the CLI**

First, extend the import block in `id-hr-regulation-tracker/scripts/collect.py` to:

```python
from __future__ import annotations

import argparse
import html as html_lib
import json
import re
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
```

Then append the implementation:

```python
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
    if reg.effective_date is None:
        status = "unknown"
    elif reg.effective_date > today.isoformat():
        status = "belum_berlaku"
    else:
        status = "berlaku"
    return {
        "bpk_id": reg.bpk_id,
        "url": reg.url,
        "kind": reg.kind,
        "number": reg.number,
        "year": reg.year,
        "title": reg.title,
        "abstract": reg.abstract,
        "status_text": reg.status_text,
        "status": status,
        "effective_date": reg.effective_date,
        "promulgated_date": reg.promulgated_date,
        "enacted_date": reg.enacted_date,
        "domain_hint": reg.domain_hint,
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
    raw_results, errors = fetch_all(queries, fetch=fetch)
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
                    reg.enacted_date = dates.enacted
                    reg.promulgated_date = dates.promulgated
                    reg.effective_date = dates.effective

    new_items, due_soon = diff(scoped, state, today)
    apply_state(state, scoped, due_soon, today)

    payload = {
        "run_date": today.isoformat(),
        "first_run": first_run,
        "sources_ok": not errors,
        "errors": [asdict(error) for error in errors],
        "new": [reg_payload(reg, today) for reg in new_items],
        "due_soon": due_soon,
        "stats": {
            "queries": len(queries),
            "raw_rows": len(raw_results),
            "unique": len(unique_results),
            "in_scope": len(scoped),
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
```

> **Correction applied while building this task (2026-12-09).** The snippet
> above differs from the plan's first draft in two places, both required for
> it to work:
>
> 1. `detail_fetch` is a **fetch callable returning page HTML**, the same
>    seam as `fetch` - not a callable returning `DetailDates`. The plan's own
>    test injects `detail_fetch=fake_fetch`, which returns the detail page
>    HTML, so `main` parses it through the existing `fetch_detail(url,
>    fetch=...)` helper. This also makes the end-to-end test exercise the
>    real detail parser instead of skipping it.
> 2. stdout is forced to UTF-8 before printing. A redirected Windows stdout
>    uses the ANSI code page, which mangles the Indonesian text; without this
>    the payload cannot be read back as UTF-8.
>
> The two `TestEndToEnd` cases and every other name in this task are
> unchanged.

- [ ] **Step 5: Run the test to verify it passes**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills/id-hr-regulation-tracker"
python scripts/test_collect.py -v
```

Expected: all tests report `ok`, including both `TestEndToEnd` cases.

- [ ] **Step 5: Run the collector against the live site**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills/id-hr-regulation-tracker"
python scripts/collect.py --state /tmp/probe-state.json --years 2026 > /tmp/probe.json
python -c "import json;d=json.load(open('/tmp/probe.json',encoding='utf-8'));print('sources_ok',d['sources_ok']);print('stats',d['stats']);print('new',len(d['new']));print('errors',d['errors'][:2]);print(json.dumps(d['new'][0],ensure_ascii=False,indent=2)[:900] if d['new'] else 'no new items')"
```

Expected: `sources_ok True`, `stats.raw_rows` in the hundreds, `errors` empty, and a first `new` entry showing `kind`, `title`, `effective_date` and `status`. If `sources_ok` is `False`, the `errors` list names the reason.

- [ ] **Step 6: Commit**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills"
git add id-hr-regulation-tracker/scripts/collect.py id-hr-regulation-tracker/scripts/test_collect.py
git commit -m "feat(regulation-tracker): assemble the collector CLI

Emits the documented JSON payload: new items, items due soon, source
errors and run stats. Status is derived from the effective date, not
from the search page's relative status text."
```

---

### Task 7: Write the reference documents

**Files:**
- Create: `id-hr-regulation-tracker/references/sources.md`
- Create: `id-hr-regulation-tracker/references/scope.md`

**Interfaces:**
- Consumes: nothing (documentation only)
- Produces: two Markdown reference files consumed by `SKILL.md` phases P1-P3

- [ ] **Step 1: Create `references/sources.md`**

Create `id-hr-regulation-tracker/references/sources.md`:

```markdown
# Sources

Three tiers. Tier 1 is parsed by `scripts/collect.py`; tiers 2 and 3 are read
by Claude during the skill run.

## Tier 1 - BPK (parsed deterministically)

`https://peraturan.bpk.go.id` is the Indonesian legal database of record.
Search endpoint: `https://peraturan.bpk.go.id/Search?jenis=<id>&tahun=<yy>`

**The filter parameters submit numeric ids, not labels.** Passing a label
silently ignores the filter and returns generic results - every filter
combination returns the same count. The executable copy of these ids lives in
`scripts/collect.py` (`JENIS_QUERIES`, `TEMA_QUERIES`); that file is the
source of truth.

### jenis (regulation type)

| id | BPK label |
|---|---|
| 105 | Peraturan Menteri Ketenagakerjaan |
| 217 | Keputusan Menteri Ketenagakerjaan |
| 42 | Peraturan Menteri Keuangan |
| 103 | Peraturan Menteri Sosial |
| 10 | Peraturan Pemerintah (PP) |
| 145 | Surat Edaran |
| 142 | Peraturan Dirjen/Ka.Badan/Irjen |
| 144 | Keputusan Dirjen/Ka.Badan/Irjen |
| 196 | Peraturan BPJS Ketenagakerjaan |
| 267 | Peraturan Badan Penyelenggara Jaminan Sosial Ketenagakerjaan |
| 195 | Peraturan Badan Penyelenggara Jaminan Sosial Kesehatan |
| 268 | Peraturan Direksi Badan Penyelenggara Jaminan Sosial Kesehatan |

### tema (subject)

| id | BPK label | domain hint |
|---|---|---|
| 24 | Ketenagakerjaan | `core-hr` |
| 14 | Honorarium, Gaji, Penghasilan, Tunjangan | `payroll-tax` |
| 64 | Perpajakan | `payroll-tax` |

### Verifying the ids still work

```bash
curl -sL -m 30 -A "Mozilla/5.0" "https://peraturan.bpk.go.id/Search?jenis=105&tahun=2026" \
  | grep -c 'class="card-body p-xl-10 p-8 d-flex"'
```

A count of zero means the markup or the ids changed. Re-extract the current
label-to-id mapping from the search page's `<select name="jenis">` options -
the `value` attribute is the id, the option text is the label.

## Tier 2 - ministry portals (read by Claude)

These announce faster than BPK indexes. Read the listings; do not write a
parser against them - government sites are redesigned without notice, and a
parser that silently returns nothing is worse than no parser.

| Portal | URL | Covers |
|---|---|---|
| Kemnaker JDIH | `https://jdih.kemnaker.go.id/` | Manpower ministry regulations |
| DJP / Kemenkeu | `https://www.pajak.go.id/id` | Tax rulings, SE DJP, Perdirjen Pajak |
| BPJS Ketenagakerjaan | `https://www.bpjsketenagakerjaan.go.id/` | Contribution rates, JHT / JKK / JKM / JP / JKP |
| BPJS Kesehatan | `https://www.bpjs-kesehatan.go.id/` | Health insurance rates |

> The manpower ministry domain is `kemnaker.go.id`. The older `kemenaker.go.id`
> does not resolve.

Anything found here that is not in the BPK output must be confirmed against
its official detail page before it enters the digest, and labelled with the
source it actually came from.

## Tier 3 - web sweep (early signal, unconfirmed)

```bash
surf aimode --timeout 300 "peraturan baru ketenagakerjaan 2026"
surf aimode --timeout 300 "Permenaker baru 2026 upah lembur"
surf aimode --timeout 300 "PPh 21 tarif baru 2026 peraturan"
surf aimode --timeout 300 "BPJS Ketenagakerjaan iuran baru 2026"
surf aimode --timeout 300 "peraturan THR 2026"
```

`surf aimode` is Google AI Mode - no login needed, and it handles Indonesian
queries well. Do **not** use the built-in `WebSearch` tool: it is flagged as
unreliable in this library.

BPK lags publication by days to weeks, so this tier exists to catch rules
that have been announced but not yet indexed. Everything found here goes into
the **unconfirmed signals** section of the digest and never into the
actionable sections.

Suggested queries, one per domain:

- `peraturan baru ketenagakerjaan 2026`
- `Permenaker baru 2026 upah lembur`
- `PPh 21 tarif baru 2026 peraturan`
- `BPJS Ketenagakerjaan iuran baru 2026`
- `peraturan THR 2026`
- `perubahan PHK 2026`
```

> The last query fragment above must be exactly `perubahan PHK 2026`. Write
> the six query strings as:

```bash
surf aimode --timeout 300 "peraturan baru ketenagakerjaan 2026"
surf aimode --timeout 300 "Permenaker baru 2026 upah lembur"
surf aimode --timeout 300 "PPh 21 tarif baru 2026 peraturan"
surf aimode --timeout 300 "BPJS Ketenagakerjaan iuran baru 2026"
surf aimode --timeout 300 "peraturan THR 2026"
surf aimode --timeout 300 "perubahan PHK 2026"
```

- [ ] **Step 2: Create `references/scope.md`**

Create `id-hr-regulation-tracker/references/scope.md`:

```markdown
# Scope and triage

Two different kinds of filtering live here. Do not conflate them.

## 1. Mechanical exclusions - applied by `collect.py`

`collect.py` drops a regulation before triage when its type cannot bind a
private-sector employer. The executable copy of this list is
`OUT_OF_SCOPE_PATTERNS` in `scripts/collect.py`.

| Pattern | Why it is excluded |
|---|---|
| `Peraturan Daerah` | Regional (Perda) - not binding nationally |
| `Peraturan Gubernur` | Regional (Pergub) |
| `Peraturan Bupati` | Regional (Perbup) |
| `Peraturan Walikota` | Regional (Perwali) |
| `Peraturan Daerah Khusus`, `Peraturan Daerah Istimewa` | Regional special regimes |
| `Qanun` | Aceh regional |
| `Badan Kepegawaian Negara` | ASN / civil service only |

If a rule needs interpretation to decide whether it applies, it is **not** a
mechanical exclusion - it belongs in phase P1 triage below.

## 2. Materiality rubric - applied by Claude in phase P1

The question is not "is this about HR" but "does this change anything we
calculate, enforce, or report".

### Verdicts

| Verdict | Meaning | Alert |
|---|---|---|
| MATERIAL - not yet in force | Changes a calculation, threshold, eligibility, deadline, or an enforced obligation, and takes effect in the future | Yes - needs a product work item |
| MATERIAL - in force | The same, already effective | Yes - fix now |
| INFORMATIONAL | Procedural or administrative; no calculation or obligation changes | No |

### Domain taxonomy

| Tag | Covers |
|---|---|
| `Core HR` | Employment relationship, contract type (PKWT/PKW), outsourcing, termination, industrial relations, unions, minimum wage structure, religious holidays, leave |
| `Payroll & Tax` | PPh 21 / 23 / 24 / 26 withholding, THR and its taxation, NPWP, e-filing, salary and allowance structures, income tax year-end |
| `Time & Attendance` | Working hours, overtime (lembur), attendance capture, leave and absence, shift patterns, work-time recording obligations |
| `BPJS & Social` | BPJS Kesehatan and BPJS Ketenagakerjaan contributions, JHT / JKK / JKM / JP / JKP, retirement age, termination entitlements |

### What makes a rule material

Ask: does this change **a number we compute**, **an eligibility rule we
apply**, **a deadline we must meet**, or **a record we must keep or report**?

Material examples:

- A new minimum wage formula, or a change to the wage structure
- A change to overtime rates, caps, or what counts as a working hour
- A change to the PPh 21 withholding table or its implementation
- A new or revised BPJS contribution rate or base
- A change to THR entitlement, calculation, or payment deadline
- A new termination or severance calculation
- A new mandatory record, register, or reporting submission

Informational examples:

- A change to a form's layout or numbering
- A clarification that restates an existing rule without changing it
- A research, study, or annual report from a ministry
- A rule that applies only to the public sector

### Effective-date handling

`status` comes from the effective date, not from the search page:

- `effective_date > today` -> `belum_berlaku` (not yet in force)
- `effective_date <= today` -> `berlaku` (in force)
- no date available -> `unknown`

The search page's status text is relative ("Berlaku mulai 3 bulan yang lalu")
and cannot be compared against a date.
```

- [ ] **Step 3: Verify the docs are internally consistent with the code**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills/id-hr-regulation-tracker"
python -c "
import sys; sys.path.insert(0,'scripts')
from collect import JENIS_QUERIES, TEMA_QUERIES, OUT_OF_SCOPE_PATTERNS
src = open('references/sources.md',encoding='utf-8').read()
missing = [i for i,_ in JENIS_QUERIES if str(i) not in src]
missing += [i for i,_ in TEMA_QUERIES if str(i) not in src]
print('filter ids missing from sources.md:', missing or 'none')
scope = open('references/scope.md',encoding='utf-8').read()
print('scope patterns missing from scope.md:', [p for p in OUT_OF_SCOPE_PATTERNS if p not in scope] or 'none')
"
```

Expected: `filter ids missing from sources.md: none` and `scope patterns missing from scope.md: none`. Fix any missing entry before continuing.

- [ ] **Step 4: Commit**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills"
git add id-hr-regulation-tracker/references/sources.md id-hr-regulation-tracker/references/scope.md
git commit -m "docs(regulation-tracker): add source and scope references

Documents the three source tiers, the executable BPK filter ids, and
the materiality rubric used to triage regulations."
```

---

### Task 8: Write SKILL.md

**Files:**
- Create: `id-hr-regulation-tracker/SKILL.md`

**Interfaces:**
- Consumes: `references/sources.md`, `references/scope.md` (Task 7), `scripts/collect.py` (Tasks 1-6)
- Produces: the invocable skill

- [ ] **Step 1: Create SKILL.md**

Create `id-hr-regulation-tracker/SKILL.md`:

```markdown
---
name: id-hr-regulation-tracker
description: Monitor and analyse new Indonesian central-government regulations that affect Core HR, Payroll, Tax, Time & Attendance and BPJS for private-sector employers. Polls the authoritative BPK legal database, cross-checks the ministry portals, and produces a bilingual Bahasa Indonesia / English digest with materiality verdicts and effective-date countdowns. Use whenever the user asks about Indonesian labour law or payroll and attendance rule changes, new Permenaker / Permenkeu / BPJS regulations, THR, PPh 21, minimum wage, JHT / JKK / JKM, BPJS contribution rates, overtime, working hours, leave, or termination rules - and whenever they ask to "check for new regulations", "track Indonesian HR compliance", "apakah ada peraturan baru", or "cek perubahan regulasi". Always run this skill before answering questions about Indonesian HR compliance deadlines or product impact, because the answer depends on regulations published after any training cutoff.
---

# Indonesian HR Regulation Tracker

Answers one question: **which Indonesian government rules changed recently in a
way that affects our product?**

The collector (`scripts/collect.py`) decides *what is new*. You decide *what
matters* and *what it means for the product*. Do not re-derive newness by
reading regulations yourself - run the collector and work from its output.

## When to trigger

Run this skill whenever the user mentions any of:

- "peraturan baru", "regulasi baru", "cek regulasi", Indonesian labour or
  payroll law
- Permenaker, Permenkeu, PP, Perpres, Surat Edaran, BPJS
- THR, PPh 21, UMP / minimum wage, JHT, JKK, JKM, JP, JKP, BPJS Kesehatan
- overtime / lembur, working hours / jam kerja, attendance / presensi,
  leave / cuti, termination / PHK, outsourcing / alih daya
- "is there anything new I need to implement", "deadline compliance"

## Inputs

| Input | Source | Required? |
|---|---|---|
| Scope | Fixed: private-sector, central government | No |
| Time range | Collector defaults to current + prior year | No |

There is nothing else to ask for. Do not request a username, a company, or a
list of clients - the scope is fixed by `references/scope.md`.

## Workflow

### P0 - Collect

```bash
python scripts/collect.py
```

Read the JSON it prints. Keys: `run_date`, `first_run`, `sources_ok`, `errors`,
`new`, `due_soon`, `stats`.

**If `sources_ok` is false**, read `errors` and state plainly in the digest
which source failed and why. Never present "the source was down" as "no new
regulations".

### P1 - Triage

For every entry in `new` and `due_soon`:

1. Classify the domain (`Core HR`, `Payroll & Tax`, `Time & Attendance`,
   `BPJS & Social`).
2. Classify applicability using the mechanical exclusions already applied by
   the collector, plus your judgement - some rules that look central still
   bind only one sector or only the civil service.
3. Assign a materiality verdict using the rubric in `references/scope.md`.
4. Write a 2-3 line summary in Bahasa Indonesia, then 2-3 lines in English.

If an entry's abstract is too thin to classify, fetch its BPK detail page
(the `url` in the payload) and read the full text. Do not guess.

### P2 - Portal sweep

Read the tier-2 listings in `references/sources.md`. Look for regulations the
collector did not report. For each candidate:

1. Confirm it against its official detail page.
2. If it is genuinely new and material, include it, labelled with the portal
   it came from.
3. If it is already in the BPK output, skip it.

### P3 - Web sweep

Run the tier-3 `surf aimode` queries in `references/sources.md`. This catches
rules announced but not yet indexed by BPK.

Anything you find here goes **only** into the unconfirmed signals section. It
is not actionable until verified against an official source.

### P4 - Compose the digest

```
📋 Indonesian HR Regulation Digest — <tanggal>
📋 Ringkasan Regulasi SDM Indonesia

🔴 BELUM BERLAKU — perlu tindakan / NOT YET IN FORCE — action required
   <jenis> <nomor>/<tahun> · "<judul>"
   Berlaku <tanggal> (<n> hari lagi) · <domain> · MATERIAL
   Effective <date> (<n> days left) · <domain> · MATERIAL
   Ringkasan: <2-3 baris>
   Summary: <2-3 lines>
   Dampak: <apa yang berubah di produk>
   <link>

🟠 30–90 hari / 30–90 days
⚪ Informasi saja / Informational only

🔎 Sinyal belum dikonfirmasi / Unconfirmed signals
   <item> — <source> — belum diverifikasi / not yet verified
```

Sections in order: not yet in force, then 30-90 days, then informational,
then unconfirmed signals.

`due_soon` entries carry `days_until` and `window` - put `window: "90"`
entries in the 30-90 section, and call out `window: "30"` and `window: "7"`
entries explicitly as urgent.

**If `first_run` is true**, this is the initial backfill: every regulation
ever published is "new", which is hundreds of items and useless as a digest.
Report only the entries whose `status` is `belum_berlaku` (not yet in force),
under a "perluDipantau / worth watching" heading, and say plainly that this
was the initial backfill so the reader knows the rest was seeded silently.

If there is genuinely nothing new, say so plainly in one line - and still
state the run date and that the sources were reachable.

### P5 - Notify and record

1. Write the full digest to `reports/YYYY-MM-DD.md` (Indonesian section
   first, then English). Create `reports/` if needed.
2. Commit the report so the digest history lives in the public repo:

   ```bash
   git add id-hr-regulation-tracker/reports/YYYY-MM-DD.md
   git commit -m "docs(regulation-tracker): digest YYYY-MM-DD"
   ```

   The repo is the audit trail of what was tracked and when. Without this
   commit the daily run leaves the working tree dirty and the history is
   lost on the next clone.
3. If **any** entry is MATERIAL, send a `PushNotification` with one line
   naming the count and the most urgent deadline. Keep it under 200
   characters.
4. If nothing is material, do not notify. Still write and commit the report.

## Schedule

A durable daily run is installed at 06:07 local time:

```
CronCreate(cron="7 6 * * *", recurring=true, durable=true,
            prompt="Run the id-hr-regulation-tracker skill: collect new
                    Indonesian HR regulations, triage, and notify only on
                    material items.")
```

Re-create it with `CronCreate` if the skill is reinstalled or moved to another
machine. Note that a Claude cron only fires while Claude Code is running -
it is not a background daemon.

## Rules

- Never report a regulation you have not seen in an official source.
- Never invent a number, a date, or a deadline. If a date is unknown, say
  "tanggal belum diketahui / date unknown".
- Keep the Indonesian and English summaries equivalent - not a literal
  translation of each other, but the same facts.
- Quote regulation titles verbatim as published. Do not translate a legal
  title inside quotation marks.
- If the collector and the portals disagree about what exists, the BPK
  record wins for anything already published; the portal is the earlier
  signal for something not yet indexed.
```

- [ ] **Step 2: Verify the frontmatter parses and the description is trigger-rich**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills/id-hr-regulation-tracker"
python -c "
import re
t = open('SKILL.md',encoding='utf-8').read()
m = re.match(r'^---\n(.*?)\n---\n', t, re.S)
print('frontmatter found:', bool(m))
fm = m.group(1)
for field in ['name:', 'description:']:
    print(field, 'present' if field in fm else 'MISSING')
print('description length:', len(re.search(r'description: (.*)', fm).group(1)))
"
```

Expected: `frontmatter found: True`, both fields present, description length above 300 characters (the skill framework matches on this text).

- [ ] **Step 3: Commit**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills"
git add id-hr-regulation-tracker/SKILL.md
git commit -m "feat(regulation-tracker): add SKILL.md workflow

Collect, triage, portal sweep, web sweep, compose a bilingual digest,
notify on material items only."
```

---

### Task 9: Install the skill and verify it end to end

**Files:**
- Create: `id-hr-regulation-tracker/reports/.gitkeep`

**Interfaces:**
- Consumes: everything from Tasks 1-8
- Produces: an installed, invocable skill

- [ ] **Step 1: Run the full test suite one more time**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills/id-hr-regulation-tracker"
python scripts/test_collect.py -v
```

Expected: every test reports `ok`, zero failures, zero errors.

- [ ] **Step 2: Do a live run with a scratch state file**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills/id-hr-regulation-tracker"
python scripts/collect.py --state /tmp/smoke-state.json > /tmp/smoke.json
python -c "
import json
d = json.load(open('/tmp/smoke.json', encoding='utf-8'))
print('sources_ok:', d['sources_ok'])
print('stats:', d['stats'])
print('new:', len(d['new']), ' due_soon:', len(d['due_soon']))
print('errors:', d['errors'])
for item in d['new'][:2]:
    print(' -', item['kind'], item['number'], item['year'], '|', item['status'], '|', item['effective_date'])
"
```

Expected: `sources_ok: True`, a non-zero `new` count, and each printed item showing a kind, a status of `berlaku` or `belum_berlaku`, and an effective date.

- [ ] **Step 3: Install the skill with a Windows junction**

```bash
cd "$HOME/.claude/skills"
cmd //c mklink /J "id-hr-regulation-tracker" "D:\Kevin\Claude Skills\kd-claude-skills\id-hr-regulation-tracker"
head -3 "$HOME/.claude/skills/id-hr-regulation-tracker/SKILL.md"
```

Expected: the first three lines of `SKILL.md` print through the junction. If `mklink` reports the target already exists, remove the stale directory first and re-run.

- [ ] **Step 4: Install the daily schedule**

Call `CronCreate` with:

```
cron: "7 6 * * *"
recurring: true
durable: true
prompt: "Run the id-hr-regulation-tracker skill: collect new Indonesian HR regulations, triage them, write the bilingual digest to reports/YYYY-MM-DD.md, and notify only if a material item was found."
```

Confirm with `CronList`.

**Known limitation, verified 2026-12-09:** passing `durable: true` does **not**
persist the job in this build - `CronList` reports `[session-only]` and
`~/.claude/scheduled_tasks.json` is never written. The job therefore dies when
Claude Code exits and auto-expires after 7 days. Re-create it each session,
or use Windows Task Scheduler for a genuinely unattended daily run.

**Windows Task Scheduler alternative** (fires with Claude Code closed):

```bash
# Create a daily 06:07 task that runs the collector and writes the raw payload.
schtasks /Create /TN "kd-regulation-tracker" /SC DAILY /ST 06:07   /TR "cmd /c cd /d \"D:\Kevin\Claude Skills\kd-claude-skills\id-hr-regulation-tracker\" && python scripts\collect.py > state\last-run.json" /F
```

That covers collection only - the digest and the notification still need a
Claude session. Treat it as the v2 upgrade, not part of v1.

- [ ] **Step 5: Keep the reports directory in the tree**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills"
touch id-hr-regulation-tracker/reports/.gitkeep
git add id-hr-regulation-tracker/reports/.gitkeep
git commit -m "chore(regulation-tracker): keep the reports directory in the tree"
```

- [ ] **Step 6: Final commit check**

```bash
cd "D:/Kevin/Claude Skills/kd-claude-skills"
git status --short
git log --oneline --stat | head -40
```

Expected: a clean working tree and the full task history.

---

## Verification Checklist

Run before declaring the skill done:

- [ ] `python scripts/test_collect.py -v` - all tests pass, no network access
- [ ] `python scripts/collect.py --state /tmp/x.json` - `sources_ok: true`, non-zero `new`
- [ ] Running twice against the same state file - the second run reports `new: 0`
- [ ] `~/.claude/skills/id-hr-regulation-tracker/SKILL.md` is readable through the junction
- [ ] `CronList` shows the daily job
- [ ] `git status --short` is clean
- [ ] A digest written to `reports/YYYY-MM-DD.md` contains both an Indonesian and an English section

## Notes for the implementer

- **Do not add a dependency.** Everything is standard library. `requests` and
  `bs4` are not needed and not permitted.
- **Do not rewrite the regexes.** They were written against real BPK markup
  captured on 2026-12-09 and verified by the fixtures. If a test fails
  because the *fixture* is stale, re-capture it - do not relax the parser.
- **Do not add a database, a config file, or a plugin system.** The state
  file is the whole persistence layer.
- **Do not let Claude compute newness.** That is the collector's job. If you
  find yourself reading BPK pages to work out what is new, run the collector
  instead.
