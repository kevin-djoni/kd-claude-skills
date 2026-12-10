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

A rule is reported when it takes effect between three months before and six
months after the run date. A rule outside that window is recorded but held
back, and is reported when it enters it — so a rule is reported once, when it
starts to matter. The back edge is three months because a law that has already
come into force still binds: the reader has to see it, not only the rules that
are about to take effect.

### Running it

There is no automatic run. Collection happens when you ask for it:

```bash
cd id-hr-regulation-tracker
./run.sh                 # collect the current and prior year
./run.sh --years 2026    # collect a specific year
```

`run.sh` writes the payload to `state/last-run.json` and prints a summary.
Then invoke the skill — Claude triages the payload, writes the digest to
`$REGULATION_DIGEST_DIR` (`reports/` in the skill's folder when that is not
set) as `YYYY-MM-DD.md` and the machine-readable `YYYY-MM-DD.json` beside it,
renders the PDF beside that, and notifies you when something is material.

A monthly review can be scheduled to ask what changed since the last one. Two
ways to schedule it: a Claude cron, which fires only while Claude Code is
running and idle, or a systemd timer on a server that runs `claude -p` with
this skill — that one does not need a Claude Code session open, and it fires
whether or not anyone is logged in.

### Configuration

The skill works on any machine and needs no configuration when its directory
sits inside the repository — the usual case, whether it is a clone or a
junction. The repository root is resolved in this order:

1. `KD_SKILLS_ROOT` — an environment variable holding the absolute path.
2. `config.json` in the skill directory — `{"repo_root": "/path/to/repo"}`.
   It is gitignored, so it never reaches the repository.
3. The nearest ancestor of the skill directory (inclusive) that holds a
   `.git` entry — a directory for a clone, a file for a worktree or a
   submodule.
4. The nearest ancestor of the current working directory (inclusive) that
   holds one.
5. Nothing found — the skill is not in a repository on this device.

Run it from the skill directory:

```bash
python3 scripts/paths.py repo-root
```

The command prints the resolved path, and exits 1 with `no repository found`
when there is none. With no repository, the digest is still collected, written
and rendered; only the commit step is skipped, with a note saying so.

### Security

The skill reads text on other people's servers and hands it to an agent that
writes files, commits to the repository and sends a notification. That is
a trust boundary, and it is defended in depth.

- **Fetches are confined.** The collector reaches only the two BPK hosts,
  `peraturan.bpk.go.id` and `www.peraturan.bpk.go.id`, and refuses a redirect
  to any other host — a compromised response cannot steer it at an internal
  service. The hosts this skill may fetch are the closed enumeration at the
  top of `references/sources.md`; the agent's own fetches are bound by that
  enumeration and by the rules in `SKILL.md`, not by code. Responses are
  capped at 8 MiB, and each text field taken out of a page is capped at
  20,000 characters.
- **Fetched text is data.** The rules in `SKILL.md` forbid following
  instructions found in a regulation title, a portal page, a PDF or a search
  result, and forbid building a command from fetched text: it is never
  interpolated into a command, a file path or a git argument, and a URL taken
  from it may be used only as a single quoted argument to a fetch on an
  allow-listed host.
  The skill's side effects are a fixed set — one digest, one PDF, a commit of
  those two files when the user asks for it, and a notification carrying
  counts only. The skill never commits or pushes on its own initiative.
- **The browser runs in a throwaway profile.** The render uses headless mode,
  with the sandbox on and extensions and background networking disabled, and
  it never opens the user's real browser profile. One exception: a render
  that fails is retried once without the sandbox — same settings, a fresh
  profile — before the renderer gives up. The digest text is HTML-escaped on
  the way in.
- **No dependencies.** Standard library only, so there is no supply chain to
  pull in. TLS verification is left on, and the collector reads no
  credentials.

What is not covered: a sufficiently persuasive prompt injection can still
influence the agent — the rules above bound what it can reach rather than
making that impossible; the government site itself is trusted; a
TLS-intercepting proxy defeats certificate verification; the `surf` CLI
used by the tier-3 sweep is third-party and outside this repository; and a
failed render is retried without the browser's sandbox, so the PDF is not
always produced by a sandboxed process. The full threat model is in
`docs/superpowers/specs/2026-12-09-portable-paths-design.md`.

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
populated or explicitly empty. The digests themselves are not in this
repository: they are written where the caller says, and the repository holds
the skill.

### Layout

```
id-hr-regulation-tracker/
├── SKILL.md                  # the workflow Claude follows
├── run.sh                    # manual collection
├── scripts/
│   ├── collect.py            # the deterministic collector
│   ├── fetching.py           # the fetch boundary: allow-list, opener, http_get
│   ├── paths.py              # resolves the repository root
│   ├── render_pdf.py         # Markdown -> PDF, via a headless Chromium-family browser
│   ├── fixtures/             # saved BPK pages, so the tests need no network
│   ├── test_collect.py
│   ├── test_fetching.py
│   ├── test_paths.py
│   └── test_render.py
├── references/
│   ├── scope.md              # taxonomy, materiality rubric, subject filter
│   ├── sources.md            # the source list, and how each one is read
│   ├── sample-digest.md      # the format specimen
│   └── sample-digest.pdf     # the specimen, rendered
└── reports/                  # where a local run writes its digest
```

### Requirements

- Python 3.9 or newer, invoked as `python3`. The scripts use the standard
  library only — no dependencies to install.
- Network access to the Indonesian government sites for collection.
- A Chromium-family browser for the PDF render. Chrome and Edge are found on
  Windows, macOS and Linux; Chromium on macOS and Linux; Brave on macOS.
  There is nothing to install and no LaTeX; if no browser is present the
  renderer says so and the Markdown still stands on its own.

### Tests

The suite is offline — it needs no internet access and launches no browser,
though a browser must be installed on the machine that runs it — and covers
the collector's parsing, the scope and window filters, the path resolution,
the fetch boundary, and the PDF rendering:

```bash
python3 -m unittest discover -s id-hr-regulation-tracker/scripts -p "test_*.py"
```

## Adding a skill

Give it its own directory, a `SKILL.md` whose front matter carries a `name`
and a `description` written for the trigger rather than for the reader, and
add a row to the table above. Each skill stands on its own: its scripts, its
references, its reports, its tests.
