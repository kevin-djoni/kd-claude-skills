# kd-claude-skills

Claude Code skills published by [Kevin Djoni](https://github.com/kevin-djoni).

A skill is a directory holding a `SKILL.md` — the file Claude loads when the
skill is relevant — plus the scripts, reference material and reports it needs.
Install one by copying its directory into your own skills folder:

```
~/.claude/skills/<skill-name>/
```

## Skills

| Skill | Purpose |
|---|---|
| [`id-hr-regulation-tracker`](id-hr-regulation-tracker/) | Watches the Indonesian legal database for new regulations that change payroll, HR, time and attendance or BPJS, and writes a bilingual digest with materiality verdicts and effective-date countdowns. |

## id-hr-regulation-tracker

### The question it answers

*Which Indonesian government rules changed recently in a way that affects our
product?*

The collector (`scripts/collect.py`) decides what is new. Claude decides what
matters and what it means for the product — a rule is material when it changes
a number the payroll computes, an eligibility rule it applies, a deadline it
must meet, or a record it must keep.

### Scope

Private-sector employers, central government. Only rules about payroll, human
resources, time and attendance, or social security are reported: customs,
transport tariffs, village funds and rules about the state's own employees are
dropped by a subject filter in the collector.

A rule is reported when it takes effect between one month before and six
months after the run date. A rule outside that window is recorded but held
back, and is reported when it enters it — so a rule is reported once, when it
starts to matter.

### Running it

There is no automatic run. Collection happens when you ask for it:

```bash
cd id-hr-regulation-tracker
./run.sh                 # collect the current and prior year
./run.sh --years 2026    # collect a specific year
```

`run.sh` writes the payload to `state/last-run.json` and prints a summary.
Then invoke the skill — Claude triages the payload, writes
`reports/YYYY-MM-DD.md`, renders the PDF beside it, and notifies you when
something is material.

A monthly review can be scheduled to ask what changed since the last one. It
is a Claude cron, not a background daemon: it fires only while Claude Code is
running and idle.

### What a digest looks like

Two sections — English first, Bahasa Indonesia second — each with its own
cover page, so the document can be handed to a reader who speaks either
language alone. Within each section, rules are grouped by urgency:

| Band | Meaning |
|---|---|
| Not yet in force | Effective later. Action required. |
| Already in force | Effective and material. The product may already be non-compliant. |
| 3–6 months / 1–3 months / ≤ 1 month / ≤ 1 week | Countdown bands, nearest deadline first. They tile the reporting window, so a rule that takes effect four months out has its own band. |
| Informational only | Recorded, no action. |
| Unconfirmed signals | Found by the web sweep, not yet verified against an official source. |

Every band heading carries its count and every entry is numbered within its
band, so the size of the digest is visible from the headings alone. Each entry
carries the instrument, its effective date, the taxonomy tag, the materiality
verdict, a summary, the impact on the product, and a link to the official
record. Rules found on a ministry portal but not yet indexed by BPK are
labelled with the portal they came from.

`references/sample-digest.md` is a full worked example with every band
populated or explicitly empty. `reports/` holds the published digests.

### Layout

```
id-hr-regulation-tracker/
├── SKILL.md                  # the workflow Claude follows
├── run.sh                    # manual collection
├── scripts/
│   ├── collect.py            # the deterministic collector
│   ├── render_pdf.py         # Markdown -> PDF, via headless Chrome or Edge
│   ├── fixtures/             # saved BPK pages, so the tests need no network
│   ├── test_collect.py
│   └── test_render.py
├── references/
│   ├── scope.md              # taxonomy, materiality rubric, subject filter
│   ├── sources.md            # the source list, and how each one is read
│   └── sample-digest.md      # the format specimen
└── reports/                  # published digests, Markdown and PDF
```

### Requirements

- Python 3.9 or newer. The scripts use the standard library only — no
  dependencies to install.
- Network access to the Indonesian government sites for collection.
- Chrome or Edge for the PDF render. There is nothing to install and no LaTeX;
  if neither browser is present the renderer says so and the Markdown still
  stands on its own.

### Tests

The suite is offline — no network, no browser — and covers the collector's
parsing, the scope and window filters, and the PDF rendering:

```bash
python -m unittest discover -s id-hr-regulation-tracker/scripts -p "test_*.py"
```

## Adding a skill

Give it its own directory, a `SKILL.md` whose front matter carries a `name`
and a `description` written for the trigger rather than for the reader, and
add a row to the table above. Each skill stands on its own: its scripts, its
references, its reports, its tests.
