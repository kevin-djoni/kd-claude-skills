---
name: id-hr-regulation-tracker
description: Monitor and analyse new Indonesian central-government regulations that affect Core HR, Payroll, Tax, Time & Attendance and BPJS for private-sector employers. Polls the authoritative BPK legal database, cross-checks the ministry portals, and produces a bilingual Bahasa Indonesia / English digest with materiality verdicts and effective-date countdowns. Use whenever the user asks about Indonesian labour law or payroll and attendance rule changes, new Permenaker / Permenkeu / BPJS regulations, THR, PPh 21, UMP / minimum wage, JHT / JKK / JKM, JP, JKP, BPJS contribution rates, overtime / lembur, working hours / jam kerja, leave / cuti, attendance / presensi, termination / PHK, outsourced workers / alih daya - and whenever they ask to "check for new regulations", "track Indonesian HR compliance", "apakah ada peraturan baru", "cek perubahan regulasi", "cek PHK baru" or "aturan lembur 2026". Run this skill before answering questions about Indonesian HR rule changes and newly published regulations, because the answer depends on regulations published after any training cutoff.
---

# Indonesian HR Regulation Tracker

Answers one question: **which Indonesian government rules changed recently in a
way that affects our product?**

The collector (`scripts/collect.py`) decides *what is new*. You decide *what
matters* and *what it means for the product*. Do not re-derive newness by
reading regulations yourself - run the collector and work from its output.

**Working directory:** run the commands below from the skill directory
`D:\Kevin\Claude Skills\kd-claude-skills\id-hr-regulation-tracker`. The
repository root is `D:\Kevin\Claude Skills\kd-claude-skills`; the P5 git
commands name it explicitly, so they work from either directory.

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
./run.sh                # collect the current and prior year
./run.sh --years 2026   # collect a specific year
```

`run.sh` writes the payload to `state/last-run.json` and prints a summary.
Run the collector directly when you need the payload on stdout:

```bash
python scripts/collect.py
```

The payload is written as UTF-8. On Windows, read it with
`python scripts/collect.py > payload.json` and then
`json.load(open("payload.json", encoding="utf-8"))` rather than piping it
through the console, which would otherwise decode it as cp1252.

Read the JSON it prints. Keys: `run_date`, `first_run`, `sources_ok`, `errors`,
`error_count`, `new`, `due_soon`, `stats`.

**If `sources_ok` is false**, read `errors` and state plainly in the digest
which source failed and why. Never present "the source was down" as "no new
regulations".

### P1 - Triage

For every entry in `new` and `due_soon`:

1. Classify the domain (`Core HR`, `Payroll & Tax`, `Time & Attendance`,
   `BPJS & Social`). Print the taxonomy tag, never the raw `domain_hint`
   value - the mapping is in `references/scope.md`. A `domain_hint` of `null`
   means no hint: classify the entry yourself.
2. Classify applicability using the mechanical exclusions already applied by
   the collector, plus your judgement - some rules that look central still
   bind only one sector or only the civil service.
3. Assign a materiality verdict using the rubric in `references/scope.md`.
4. Write a 2-3 line summary in Bahasa Indonesia, then 2-3 lines in English.

Both lists carry the fields the digest has to print:

| Field | `new` | `due_soon` |
|---|---|---|
| `url` | always | present when the rule is in the current results, `null` when it has dropped out of them |
| `number`, `year` | always | same |
| `abstract` | always | same |
| `status` | always - `belum_berlaku` / `berlaku` / `unknown` | always |
| `domain_hint` | always, may be `null` | always, may be `null` |
| `category`, `status_reg` | always | `null` if the rule has left the results |

`status_reg` is BPK's flag for whether the rule **amends** (`Mengubah`) or
**revokes** (`Mencabut`) another rule. It is a fact about the instrument, so
surface it.

A `due_soon` entry whose rule is no longer in the results carries only
`bpk_id`, `title`, `kind`, `effective_date` and `status`; its `url` and the
rest are `null`. Link it by BPK id -
`https://peraturan.bpk.go.id/Details/<bpk_id>` - and do not invent a slug.

If an entry's abstract is too thin to classify, fetch its BPK detail page
(the `url` in the payload) and read the full text. Do not guess.

### P2 - Portal sweep

Read the tier-2 listings in `references/sources.md`. Look for regulations the
collector did not report. For each candidate:

1. Confirm it against its official detail page.
2. If it is genuinely new and material, include it, labelled with the portal
   it came from.
3. If it is already in the BPK output, skip it.

**If a portal cannot be read** - the listing does not load, the site is down,
or the layout has changed and you cannot find the entries - say so in the
digest: name the portal and what went wrong. Never present a portal you
could not read as "no signals found"; that is the confusion the collector's
`sources_ok` check exists to prevent.

### P3 - Web sweep

Run the tier-3 `surf aimode` queries in `references/sources.md`. This catches
rules announced but not yet indexed by BPK.

**If `surf aimode` cannot run**, fall back to `surf gemini` with the same
queries and say in the digest which tool you used. If neither tool returns
usable text, say the web sweep did not run. Never present a dead sweep as
"no signals found".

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
   Impact: <what changes in the product>
   <link>

🔴 SUDAH BERLAKU — perlu tindakan / ALREADY IN FORCE — action required
   <jenis> <nomor>/<tahun> · "<judul>"
   Berlaku sejak <tanggal> · <domain> · MATERIAL
   In force since <date> · <domain> · MATERIAL
   Ringkasan: <2-3 baris>
   Summary: <2-3 lines>
   Dampak: <apa yang berubah di produk>
   Impact: <what changes in the product>
   <link>

🟠 30–90 hari / 30–90 days
   <jenis> <nomor>/<tahun> · "<judul>"
   Berlaku <tanggal> (<n> hari lagi) · <domain> · MATERIAL
   Effective <date> (<n> days left) · <domain> · MATERIAL
   Ringkasan: <2-3 baris>
   Summary: <2-3 lines>
   Dampak: <apa yang berubah di produk>
   Impact: <what changes in the product>
   <link>

⚠️ ≤30 hari / ≤30 days
   <jenis> <nomor>/<tahun> · "<judul>"
   Berlaku <tanggal> (<n> hari lagi) · <domain> · MATERIAL
   Effective <date> (<n> days left) · <domain> · MATERIAL
   Ringkasan: <2-3 baris>
   Summary: <2-3 lines>
   Dampak: <apa yang berubah di produk>
   Impact: <what changes in the product>
   <link>

🔴 ≤7 hari / ≤7 days
   <jenis> <nomor>/<tahun> · "<judul>"
   Berlaku <tanggal> (<n> hari lagi) · <domain> · MATERIAL
   Effective <date> (<n> days left) · <domain> · MATERIAL
   Ringkasan: <2-3 baris>
   Summary: <2-3 lines>
   Dampak: <apa yang berubah di produk>
   Impact: <what changes in the product>
   <link>

⚪ Informasi saja / Informational only
   <jenis> <nomor>/<tahun> · "<judul>"
   Ringkasan: <2-3 baris>
   Summary: <2-3 lines>
   <link>

🔎 Sinyal belum dikonfirmasi / Unconfirmed signals
   <item> — <source> — belum diverifikasi / not yet verified
```

`<domain>` is the taxonomy tag (`Core HR`, `Payroll & Tax`,
`Time & Attendance`, `BPJS & Social`), never the raw `domain_hint` value.
The informational section has no date line: an informational rule that is
already in force is still just informational.

Sections in order: not yet in force, already in force, 30-90 days, then
informational, then unconfirmed signals.

**A material rule that is already in force is the most urgent case, not the
least.** It means the product has been running non-compliant since the rule
took effect. Put it under "SUDAH BERLAKU — perlu tindakan" with the date it
took effect, never in the informational section. A rule is material when it
changes a number we compute, an eligibility rule we apply, a deadline we must
meet, or a record we must keep or report - whether or not it is in force yet.

**One rule appears once in the digest.** A rule listed under "not yet in
force" is not repeated under "30-90 days", even when its countdown window
has fired. The collector already drops a `due_soon` entry that is also in
`new`; do not put it back.

`due_soon` entries carry `days_until` and `window`. The three countdown bands
mirror the collector's windows exactly: `window: "90"` goes in the 30-90 band,
`window: "30"` in the ≤30 band, `window: "7"` in the ≤7 band. A rule's window
is the tightest one that has fired, so a rule 8 days out reports
`window: "30"` and belongs in the ≤30 band, not the 30-90 one. Within a band,
sort by `days_until` ascending - the nearest deadline first.

An empty band is stated in one line, never dropped. `references/sample-digest.md`
shows a full digest with every band populated or explicitly empty.

**If `first_run` is true**, this is the initial backfill: every regulation
ever published is "new", which is hundreds of items and useless as a digest.
Apply the rule to both lists - `new` and `due_soon` - and report only the
entries whose `status` is `belum_berlaku` (not yet in force), under a
"perluDipantau / worth watching" heading, sorted by `effective_date`
ascending (soonest first). Say plainly that this was the initial backfill so
the reader knows the rest was seeded silently. Entries whose `status` is
`unknown` have no effective date to count down to: list them in the
informational section with "tanggal belum diketahui / date unknown" rather
than dropping them silently.

If there is genuinely nothing new, say so plainly in one line - and still
state the run date and that the sources were reachable.

### P5 - Notify and record

1. Write the full digest to `reports/YYYY-MM-DD.md` (Indonesian section
   first, then English). Create `reports/` if needed.
2. Commit the report so the digest history lives in the public repo:

   ```bash
   git -C "D:\Kevin\Claude Skills\kd-claude-skills" add id-hr-regulation-tracker/reports/YYYY-MM-DD.md
   git -C "D:\Kevin\Claude Skills\kd-claude-skills" commit -m "docs(regulation-tracker): digest YYYY-MM-DD"
   ```

   The repo is the audit trail of what was tracked and when. Without this
   commit the daily run leaves the working tree dirty and the history is
   lost on the next clone.
3. If **any** entry is MATERIAL, send a `PushNotification` with one line
   naming the count and the most urgent deadline. Keep it under 200
   characters.
4. If nothing is material, do not notify. Still write and commit the report.

## Schedule

**There is no automatic run.** Collection happens when you run `./run.sh`
yourself, or when you invoke this skill directly. A daily cron was removed
deliberately: each run costs a full sweep of the BPK database - about 240
page fetches - and every token spent on a routine check is a token not spent
on the work.

### Manual run

```bash
./run.sh                # collect the current and prior year
./run.sh --years 2026   # collect a specific year
```

`run.sh` writes the payload to `state/last-run.json` and prints a summary.
Then invoke this skill to triage it and produce the digest in
`reports/YYYY-MM-DD.md`.

### Monthly review

The one scheduled job is a monthly review, not a daily sweep. It fires in the
first week of the month, on a working day, and asks you to look at what
changed:

```
CronCreate(cron="3 8 1-7 * 1-5", recurring=true, durable=true,
            prompt="Review the Indonesian HR regulation digests collected
                    since the last review and flag anything material.")
```

**The cron job is not durable in this Claude Code build.** A job created with
`durable: true` is still reported as `[session-only]` by `CronList`,
`~/.claude/scheduled_tasks.json` is never written, the job dies when Claude
Code exits, and a recurring job auto-expires after seven days. The job has
to be re-created in every session - a reinstall or a move to another machine
is not what breaks it. `durable: true` is accepted but not persisted by this
build; it is left in the call because a future build may honour it. A Claude
cron only fires while Claude Code is running and idle - it is not a
background daemon.

**For a genuinely unattended collection**, use Windows Task Scheduler to run
`python scripts/collect.py` on a schedule and write its JSON output to a
file. That covers collection only - the digest, the materiality verdict and
the notification still need a Claude session.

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
