# Design: `id-hr-regulation-tracker`

**Date:** 2026-12-09
**Status:** Approved
**Skill name:** `id-hr-regulation-tracker`
**Repository:** `kevin-djoni/kd-claude-skills`

---

## 1. Problem

An OPEX (HR Operations) at an Indonesian HCM SaaS company must know **as soon as possible** when the Indonesian government issues or changes rules affecting **Core HR, Payroll, Tax, and Time & Attendance**. Missing a change means shipping non-compliant payroll, attendance, or BPJS calculations to customers.

Current behaviour: manual searching across government portals, discovered days-to-weeks late, inconsistently checked.

**Goal:** a skill that polls the authoritative regulatory record on demand and on a daily schedule, reports only what materially affects the product, and distinguishes verified regulation from rumour.

---

## 2. Users & context

| | |
|---|---|
| **Primary user** | OPEX, Indonesian HCM SaaS company |
| **Applies to** | Private-sector employers in Indonesia, nationally |
| **Languages** | Digest is bilingual (Bahasa Indonesia + English) |
| **Environment** | Windows, Claude Code, Python 3.12 available, `surf` CLI on PATH |
| **Authority** | Indonesian central government only (not regional, not sector-specific) |

---

## 3. Scope

### In scope

- Regulations binding **private-sector employers** in Indonesia
- Domains: `Core HR`, `Payroll & Tax`, `Time & Attendance`, `BPJS & Social`
- Central government instruments: UU, PP, Perpres, Permen, Kepmen, Surat Edaran, Perdirjen/Ka.Badan, BPJS regulations

### Out of scope

- Regional: Perda, Pergub, Perbup, Perwali, Qanun, Perdasus
- ASN / civil-service specific (BKN, SKBKN)
- Sector-specific (OJK banking, mining, plantation, forestry)
- Mahkamah Agung decisions — court rulings on disputes are not instruments you implement, and they arrive with no "effective date" for a countdown. Revisit only if the user asks for dispute-risk tracking.
- Rumoured or unpublished changes — quarantined into an "unconfirmed signals" section, never presented as fact

---

## 4. Key decisions

| # | Decision | Rationale |
|---|---|---|
| D1 | **Deterministic collector + Claude analysis** ("Standard" archetype) | The mechanical half (fetch, parse, dedupe, deadline math, state) must be exact and testable. The judgment half (summary, materiality, impact) is where a model earns its keep. Mirrors the existing `implementation-review-gate` pattern: the script produces the verdict, Claude interprets it. |
| D2 | **BPK gets a parser; ministry portals get read** | `peraturan.bpk.go.id` is structured, stable, and citable — parse it deterministically. Government portals get redesigned without notice; a hand-written parser against them becomes a silent-failure source (returns 0 rows, read as "no new regulations"). Instead Claude *reads* those listings and confirms hits against BPK. |
| D3 | **Scope filter = private-sector general rules** | Highest signal-to-noise for this user. Regional/ASN/sector rules are excluded before triage. |
| D4 | **Bilingual digest** | Bahasa Indonesia for the working audience, English alongside for regional head office. |
| D5 | **New + deadline countdown** | A rule reported once is easily forgotten. Re-surfacing at 90/30/7 days before its effective date is what actually protects the implementation window. |
| D6 | **On-demand + durable daily cron** | Covers "I want it now" and "don't let me miss it". |
| D7 | **State in the skill dir, gitignored** | Keeps runtime bookkeeping out of the public repo's history. The audit trail of *what was tracked and when* comes from the committed `reports/` directory instead, not from the state file. |
| D8 | **Windows directory junction as the install mechanism** | `mklink /J` → one copy, no sync step, no admin needed. Edits in the repo are live instantly. |

---

## 5. Architecture

```
kd-claude-skills/
└── id-hr-regulation-tracker/
    ├── SKILL.md                  # workflow, triage rules, digest template
    ├── scripts/
    │   ├── collect.py            # fetch → parse → diff → state → JSON
    │   └── test_collect.py       # offline self-check (stdlib unittest)
    ├── references/
    │   ├── sources.md            # BPK filter IDs, portal URLs, sweep queries
    │   └── scope.md              # in/out-of-scope taxonomy + materiality rules
    ├── reports/                  # committed digest history (audit trail)
    │   └── YYYY-MM-DD.md
    ├── state/seen.json           # runtime state — gitignored
    └── .gitignore                # state/
```

**Division of labour:** `collect.py` decides *what is new*; Claude decides *what matters* and *what it means*. Neither does the other's job.

---

## 6. Data sources

### 6.1 BPK (primary — structured, parsed)

`https://peraturan.bpk.go.id/Search` is server-rendered and filterable. **The `<select>` filters submit numeric IDs, not labels** — passing a label silently ignores the filter and returns generic results.

| Filter | ID | Meaning |
|---|---|---|
| `jenis` | 105 | Peraturan Menteri Ketenagakerjaan |
| `jenis` | 217 | Keputusan Menteri Ketenagakerjaan |
| `jenis` | 42 | Peraturan Menteri Keuangan |
| `jenis` | 103 | Peraturan Menteri Sosial |
| `jenis` | 10 | Peraturan Pemerintah (PP) |
| `jenis` | 145 | Surat Edaran |
| `jenis` | 142 | Peraturan Dirjen / Ka.Badan / Irjen (covers DJP) |
| `jenis` | 144 | Keputusan Dirjen / Ka.Badan / Irjen |
| `jenis` | 196 | Peraturan BPJS Ketenagakerjaan |
| `jenis` | 267 | Peraturan Badan Penyelenggara Jaminan Sosial Ketenagakerjaan |
| `jenis` | 195 | Peraturan Badan Penyelenggara Jaminan Sosial Kesehatan |
| `jenis` | 268 | Peraturan Direksi Badan Penyelenggara Jaminan Sosial Kesehatan |
| `tema` | 24 | Ketenagakerjaan |
| `tema` | 14 | Honorarium, Gaji, Penghasilan, Tunjangan |
| `tema` | 64 | Perpajakan |

> **Note:** ID values above were read from the live BPK search form on 2026-12-09. `references/sources.md` must record them with the extraction method so a future form change is detectable, not silently fatal.

Query shape: `?jenis=<id>&tahun=<yy>` (and `?tema=<id>&tahun=<yy>`). Query **current year and prior year** — a rule promulgated in December and effective in January spans the boundary.

Search terms must be real regulation language; BPK's `keywords` index covers titles/numbers, not ministry names.

**List page fields extracted per row:** `bpk_id` (from `/Details/<id>/`), `url`, `kind`, `number`, `year`, `title`, `status` ("Berlaku" / "Belum Berlaku"), `abstract`.

**Details page** (`/Details/<id>/<slug>`) exposes three absolute dates:

| Field | Meaning | Example |
|---|---|---|
| `Tanggal Penetapan` | signed / enacted | 24 Agustus 2026 |
| `Tanggal Pengundangan` | promulgated | 27 Agustus 2026 |
| `Tanggal Berlaku` | effective | 27 Agustus 2026 |

The list page's "Berlaku mulai 3 bulan yang lalu" is **relative and imprecise** — Details must be fetched for absolute dates.

### 6.2 Ministry portals (secondary — read by Claude)

| Portal | URL | Notes |
|---|---|---|
| Kemnaker JDIH | `https://jdih.kemnaker.go.id/` | Manpower ministry. **Note: `kemenaker.go.id` does not exist** — the ministry was renamed and the domain is `kemnaker.go.id` |
| DJP / Kemenkeu | `https://www.pajak.go.id/id` | Tax; Perdirjen Pajak, SE DJP |
| BPJS Ketenagakerjaan | `https://www.bpjsketenagakerjaan.go.id/` | Contribution rates, JHT/JKK/JKM/JP/JKP |
| BPJS Kesehatan | `https://www.bpjs-kesehatan.go.id/` | Health insurance rates |

Claude reads these listings pages and extracts candidate items. **Any item found here that is not in the BPK output must be confirmed against its official detail page** before it enters the digest, and is labelled with its true source.

### 6.3 Web / news sweep (tertiary — early signal)

`surf aimode` (Google AI Mode, no login) with Indonesian queries. Purpose: catch rules announced but not yet indexed by BPK — BPK lags publication by days-to-weeks.

Everything from this source lands in a separate **"unconfirmed signals"** section. It never appears in the actionable sections.

> `s0-research` in this library flags the built-in `WebSearch` tool as unreliable and mandates `surf aimode`. Follow that precedent.

---

## 7. `collect.py` — component contract

**Single responsibility:** given the configured sources and prior state, emit the JSON list of regulations to report on.

### 7.1 Module API

```python
parse_list_page(html: str) -> list[Reg]      # BPK search result rows
parse_detail_page(html: str) -> DetailDates  # enacted/promulgated/effective
fetch_all(queries: list[Query]) -> (list[Reg], list[FetchError])
load_state(path) -> State
save_state(path, state)
diff(results, state, today) -> (new_items, due_soon)
main() -> int   # prints JSON to stdout
```

Types, all small dataclasses:

- `Reg` — `bpk_id`, `url`, `kind`, `number`, `year`, `title`, `abstract`, `status`
- `DetailDates` — `enacted`, `promulgated`, `effective` (ISO `YYYY-MM-DD`, nullable)
- `Query` — `filter` (`jenis` | `tema`), `filter_id` (int), `year` (int)
- `State` — `version`, `last_run`, `seen` (dict keyed by `bpk_id`)
- `FetchError` — `source`, `reason` (`unreachable` | `empty_result` | `parse_error`), `detail`

### 7.2 Pipeline

| Step | Behaviour |
|---|---|
| 1. Load state | Missing file → empty state; first run reports everything |
| 2. Fetch | ~12 BPK queries × 2 years, via stdlib `concurrent.futures.ThreadPoolExecutor`, 8 workers → ~10s wall vs ~60s serial |
| 3. Parse | Rows → `Reg` |
| 4. Scope filter | Drop regional / ASN rules — by matching `Reg.kind` against an exclusion list held as a constant in `collect.py`. Sector-specific rules are **not** filtered here: whether one binds a given customer needs interpretation, so it is a P1 judgement |
| 5. Diff | `new` = unseen `bpk_id`; `due_soon` = effective date inside a 90/30/7-day window **and that window not yet fired for this item** |
| 6. Enrich | For `new` items only, fetch Details → absolute `effective_date`, `promulgated_date`, `enacted_date` |
| 7. Persist | Write `state/seen.json` — **additive only** |
| 8. Emit | JSON to stdout |

Enrichment is bounded: Details pages are fetched for new items, never for the full historical set.

**Where the scope rules live.** The *mechanical* exclusions (this `kind` is a Perda → drop) are a constant in `collect.py`, applied at step 4, and are testable. `references/scope.md` documents that same list in prose so a human can audit it, and additionally holds the *judgment* rubric (materiality, applicability) that only Claude applies at P1. The two must not be conflated: if a rule requires interpretation, it belongs in P1, not in the step-4 filter.

### 7.3 Output JSON

```json
{
  "run_date": "2026-12-09",
  "sources_ok": true,
  "errors": [],
  "new": [ { "bpk_id": "353711", "url": "...", "kind": "Peraturan Menteri Ketenagakerjaan",
             "number": "12", "year": "2026", "title": "...", "abstract": "...",
             "status": "berlaku", "effective_date": "2026-08-27",
             "promulgated_date": "2026-08-27", "enacted_date": "2026-08-24",
             "domain_hint": "core-hr", "source": "bpk" } ],
  "due_soon": [ { "bpk_id": "353722", "effective_date": "2026-10-07",
                  "days_until": 10, "window": "30", "...": "..." } ],
  "stats": { "requests": 24, "raw_rows": 140, "unique": 61, "in_scope": 34 }
}
```

`domain_hint` is populated **only** for items surfaced by a `tema` query, where the theme itself determines the domain (`Ketenagakerjaan` → `core-hr`, `Gaji/Penghasilan` → `payroll-tax`, `Perpajakan` → `payroll-tax`). Items found via a `jenis` query carry `domain_hint: null` and are classified by Claude at P1. The hint is a hint, not a verdict — an item surfaced by both a `jenis` and a `tema` query keeps the `tema` hint.

### 7.4 State schema — `state/seen.json`

```json
{
  "version": 1,
  "last_run": "2026-12-09T06:07:00+07:00",
  "seen": {
    "353711": {
      "first_seen": "2026-12-09",
      "title": "...",
      "effective_date": "2026-08-27",
      "status": "berlaku",
      "notified_windows": ["90"]
    }
  }
}
```

**Only `collect.py` writes state.** It stores only what it can know for certain — no triage verdict, no domain label, no materiality. Claude's P1 judgment is *not* persisted in v1: it is recomputed from the abstract on each run, which is cheap because only a handful of items are ever due. This removes any possibility of the script and the model disagreeing about the same field.

`notified_windows` records which countdown windows have already fired for an item — so the 30-day reminder appears exactly once, not on every subsequent run. A window is marked fired at the moment `collect.py` emits the item, not when the notification is actually delivered; if a run dies between emit and delivery that reminder is lost, but the 90/30/7 ladder self-heals because the next window still fires.

**State is never wiped on error.** A failed source contributes no new items and does not advance state for what it would have produced.

---

## 8. Error handling

Three failure modes, each with an explicit detection and response — the goal is that "no new regulations" is never confused with "the source was down."

| Failure | Detection | Behaviour |
|---|---|---|
| Source unreachable | HTTP error / timeout | Recorded as `fetch_error` (`unreachable`); state not advanced for that source; surfaced prominently in the digest |
| Site redesigned — parser silently returns 0 rows | HTTP 200 but 0 rows where rows are expected | Treated as `fetch_error` (`empty_result`), **not** as "no new regulations" |
| Field-level parse breakage | Field validation | Item retained with the affected field nulled; never silently dropped |
| Result set deeper than the page cap | `parse_last_page` reports more pages than were read | Recorded as `fetch_error` (`truncated`); the filter is not reported as "no new regulations" |
| One page of a multi-page query fails | The fetch raises for that page | Pages already parsed are kept; the failure is reported with the failing page named |

Additional rules:

- State writes are atomic (write temp, rename) — a crash mid-write cannot corrupt `seen.json`.
- `sources_ok: false` in the output suppresses the "nothing new" framing and forces an explicit caveat line in the digest.
- The collector never exits non-zero for a partial failure; it reports. Exit code is reserved for "the collector itself could not run."

---

## 9. `SKILL.md` — workflow

| Phase | Action |
|---|---|
| **P0** | Run `scripts/collect.py`; read its JSON |
| **P1** | **Triage** — for each candidate: classify domain, materiality, applicability, per the judgment rubric in `references/scope.md`. `collect.py` has already fetched Details for new items, so absolute dates are available; fetch Details again only for a `due_soon` item whose abstract is too thin to triage |
| **P2** | **Portal sweep** — Claude *reads* the ministry portal listings (Kemnaker JDIH, DJP, BPJS). Extract items not in the BPK output; confirm each against its official detail page; label with its true source |
| **P3** | **Web sweep** — `surf aimode` for early signals. Anything unconfirmed goes to the quarantine section only |
| **P4** | **Compose** the bilingual digest (§10) |
| **P5** | **Notify** — `PushNotification` if ≥1 material item; write `reports/YYYY-MM-DD.md` |

### P1 materiality verdicts

| Verdict | Meaning | Alert |
|---|---|---|
| 🔴 **Material + future date** | Changes a calculation, threshold, eligibility, deadline, or enforced obligation — and is not yet in force | Yes — needs a product work item |
| 🟠 **Material, in force** | Same, already effective | Yes — fix now |
| ⚪ **Informational** | Procedural/administrative; no calculation or obligation change | No |
| ❓ **Unconfirmed** | From the web sweep only, not verified against an official source | Quarantined section only |

### Domain taxonomy

`Core HR` · `Payroll & Tax` · `Time & Attendance` · `BPJS & Social`

---

## 10. Digest format

```
📋 Indonesian HR Regulation Digest — 9 Des 2026
📋 Ringkasan Regulasi SDM Indonesia

🔴 BELUM BERLAKU — perlu tindakan / NOT YET IN FORCE — action required
   Permenaker 27/2026 · "Pemberian Bantuan ... Lulusan PT"
   Berlaku 6 Jan 2027 (28 hari lagi) · Core HR · MATERIAL
   Effective 6 Jan 2027 (28 days left) · Core HR · MATERIAL
   Ringkasan: …  /  Summary: …

🟠 30–90 hari / 30–90 days
⚪ Informasi saja / Informational only

🔎 Sinyal belum dikonfirmasi / Unconfirmed signals
   (clearly separated — not actionable)
```

Per item: type/number · title · effective date + countdown · domain tag · materiality · 2–3 line summary (ID + EN) · link · product-impact hint.

Full report is written to `reports/YYYY-MM-DD.md` (ID section then EN section).

---

## 11. Scheduling & notification

| | |
|---|---|
| **On-demand** | `/id-hr-regulation-tracker` — full run, digest to terminal |
| **Daily** | Durable cron at **06:07** (deliberately off the :00/:30 marks) |
| **Notification** | `PushNotification` fires only when ≥1 item is 🔴 or 🟠. Desktop always; phone if Remote Control is connected. Informational-only runs write the report but stay silent. |
| **Schedule install** | `SKILL.md` documents the exact `CronCreate` invocation (`durable: true`, cron `7 6 * * *`) so the schedule can be re-created after a reinstall or on another machine. |

> **Honest limitation.** A Claude cron fires only while Claude Code is running and idle. It is **not** a true background daemon — jobs are session-scoped unless `durable: true` persists them to `.claude/scheduled_tasks.json`, and even then the CLI must be running to fire. Genuinely unattended operation requires Windows Task Scheduler, which is **out of scope for v1**.

---

## 12. Install & distribution

```bash
cmd //c mklink /J "%USERPROFILE%\.claude\skills\id-hr-regulation-tracker" \
                "D:\Kevin\Claude Skills\kd-claude-skills\id-hr-regulation-tracker"
```

`mklink` is a `cmd` builtin, so it must be invoked as `cmd //c` from Git Bash (`//c` escapes MSYS path mangling). Windows directory junction — no admin required, transparent to the filesystem. One copy: the repo is the source of truth and the installed skill.

`state/` is gitignored, so runtime artifacts never enter the public repo's history. `reports/` is committed — the digest history is the audit trail of what the tracker has seen and when.

---

## 13. Testing

`scripts/test_collect.py` — stdlib `unittest`, **no network**, driven by saved HTML fixtures:

| # | Test | Asserts |
|---|---|---|
| 1 | List-page parsing | Fixture → expected count, and `kind`/`number`/`year`/`title`/`bpk_id` correct |
| 2 | Details-page parsing | Absolute `enacted`/`promulgated`/`effective` dates extracted |
| 3 | Dedupe | Same `bpk_id` from two queries → one entry |
| 4 | Scope filter | A Perda is dropped; a Permenaker is kept |
| 5 | Countdown fires once | 90-day window fires on the first qualifying run and **not** on the next |
| 6 | State survives failure | Simulated fetch error leaves prior `seen` intact |
| 7 | Empty-result detection | HTTP 200 with 0 rows raises `empty_result`, not "no new items" |

---

## 14. Non-goals (v1)

- Windows Task Scheduler integration for true unattended operation
- Semantic / embedding-based near-duplicate detection (BPK IDs are exact — not a bottleneck)
- Historical backfill of past regulations
- Email or Slack delivery of digests
- Migrating the user's existing 10 skills from `~/.claude/skills` into this repo

---

## 15. Open items

None. All design questions were resolved during brainstorming on 2026-12-09.
