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

The payload is written as UTF-8. On Windows, read it with
`python scripts/collect.py > payload.json` and then
`json.load(open("payload.json", encoding="utf-8"))` rather than piping it
through the console, which would otherwise decode it as cp1252.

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
