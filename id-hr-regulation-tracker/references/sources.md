# Sources

Four tiers. Tier 1 is parsed by `scripts/collect.py`; tiers 2, 2b and 3 are
read by Claude during the skill run.

> **These are the only hosts this skill may fetch.** The list is closed. The
> collector fetches only the two BPK hosts, and it keeps them in
> `ALLOWED_HOSTS` (`scripts/fetching.py`); the rest are the portal hosts the
> skill reads for itself:
>
> - `peraturan.bpk.go.id` - tier 1, and the status record in tier 2b
> - `www.peraturan.bpk.go.id` - the alias the collector's redirect handler
>   follows
> - `jdih.kemnaker.go.id` - tier 2
> - `jdih.kemenkeu.go.id` - tier 2
> - `www.pajak.go.id` - tier 2
> - `jdih.djsn.go.id` - tier 2
> - `www.bpjsketenagakerjaan.go.id` - tier 2
> - `peraturan.go.id` - tier 2b
>
> `whatsapp.com` is **not** on this list. The WhatsApp channel link in the
> Kemenkeu section is a channel link, not a page this skill fetches, and
> channel content is user-generated and sits outside every government
> domain.
>
> A host named in a tier section without a URL is prose, not a fetch target:
> the Kemenkeu spelling warning names `kemenkeu.go.id` and
> `jdih.kemnakeu.go.id`, and the tier-2 reachability note names
> `bpjsketenagakerjaan.go.id`. Fetch the URL the tier section gives, on the
> host this list names.
>
> The tier-3 sweep is a search tool, not a fetch from a listed host. Its
> results are unconfirmed signals and go nowhere else. A link it returns is
> fetched only when its host is on the list above, and then only as the single
> quoted URL argument to that fetch.
>
> A rule found on a host outside this list is not fetched. It goes into the
> unconfirmed signals section with the host named, and nothing more.

## Tier 1 - BPK (parsed deterministically)

`https://peraturan.bpk.go.id` is the Indonesian legal database of record.
Search endpoint:
`https://peraturan.bpk.go.id/Search?jenis=<id>&tahun=<yy>&p=<page>`

`p` is the page parameter (`page` is a different parameter and does not
control the page size). Without it the collector sees only the first 10
results of each filter.

The collector labels a query `jenis=<id>&tahun=<yy>` - the same label is the
`source` of a query-level error and the key of the `query_rows` baseline in
the state file.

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
curl -sL -m 30 -A "Mozilla/5.0" "https://peraturan.bpk.go.id/Search?jenis=105&tahun=2026&p=1" \
  | grep -c '<div class="card-body'
```

A count of zero means the markup or the ids changed. Grep for the same marker
the parser splits on (`<div class="card-body`); the full class list changes
more often than the tag does, so grepping a longer class string raises a
false alarm when the styling moved but the rows are still there.

Re-extract the current label-to-id mapping from the search page's
`<select name="jenis">` options - the `value` attribute is the id, the option
text is the label.

## Tier 2 - ministry portals (read by Claude)

These announce faster than BPK indexes. Read the listings; do not write a
parser against them - government sites are redesigned without notice, and a
parser that silently returns nothing is worse than no parser.

Each portal below was reachable on 2026-12-09; the paths are the listing
pages, not the home pages, so the reader lands on regulations directly.

**Checked on 2026-12-09.** All six portals answered, except that
`bpjsketenagakerjaan.go.id` returned HTTP 502 on the second of two requests.
JDIH Kemnaker was ahead of the BPK index by one rule: Permenaker 18/2026 was
published on the ministry's own site and had not been indexed by BPK. The
newest entries on the other portals were out of scope or out of window - see
`references/sample-digest.md` for a worked example.

### JDIH Kementerian Ketenagakerjaan

`https://jdih.kemnaker.go.id/peraturan`

Covers jam kerja dan lembur, pengupahan, PKWT/PKW, PHK, and cuti. The
ministry's article feed (`https://jdih.kemnaker.go.id/artikel`) publishes
interpretation and news ahead of the regulation being indexed.

The listing is rendered by JavaScript, so a plain fetch returns the shell
without the rows. The rule itself is still reachable - the document lives at
`https://jdih.kemnaker.go.id/asset/data_puu/<year>pmnaker<number>.pdf`, and
`https://jdih.kemnaker.go.id/peraturan/detail/<id>/<slug>` carries the title,
the date and the ministry's own summary.

### JDIH Kementerian Keuangan

`https://jdih.kemenkeu.go.id/peraturan`

Covers PMK and KMK: PPh 21, tarif dan mekanisme pengpotongan, TER, PTKP, DTP.

The portal runs an official WhatsApp channel that announces new regulations
faster than the site itself:

`https://whatsapp.com/channel/0029Vaix37eLSmbdYZ1Vme1c`

That channel is not a source this skill fetches - `whatsapp.com` is not on
the allow-list at the top of this file.

> The domain is `kemenkeu.go.id`, with the "e". `jdih.kemnakeu.go.id` does not
> resolve.

### DJP - Peraturan Perpajakan

`https://www.pajak.go.id/id/peraturan`

Technical rules: PER DJP, Surat Edaran DJP, Coretax, and bukti potong
procedures. This is where the operational detail lives that a PMK only points
at.

### JDIH DJSN and BPJS Ketenagakerjaan

| Portal | URL | Covers |
|---|---|---|
| JDIH DJSN | `https://jdih.djsn.go.id/` | Social security norm setting: JKK, JKM, JP, JHT, JKP |
| BPJS Ketenagakerjaan | `https://www.bpjsketenagakerjaan.go.id/peraturan.html` | Contribution rates and membership rules |

> `https://jdih.djsn.go.id/peraturan` redirects to a login page. Read the home
> page, which links the regulations as PDFs, plus `/beritajdih` for news.

Anything found in tier 2 that is not in the BPK output must be confirmed
against its official detail page before it enters the digest, and labelled
with the source it actually came from.

## Tier 2b - status validation (read by Claude)

Used when a rule's current status is in doubt: still in force, amended
(`Mengubah`), or revoked (`Mencabut`).

| Portal | URL | Use |
|---|---|---|
| BPK | `https://peraturan.bpk.go.id` | Also tier 1. The record of a rule's status, its `status_reg` flag, and the instrument it amends or revokes. |
| Ditjen PP | `https://peraturan.go.id/id` | Cross-ministry database ("Database Peraturan"): traces UU / PP / Perpres and their status, including the instruments a rule has revoked. |

A rule that appears in one ministry's feed and not in another's is usually
not a contradiction: the ministry publishes a *draft* or an implementing
instrument. Check tier 2b before reporting a disagreement, and report the
disagreement plainly if it survives the check.

## Tier 3 - web sweep (early signal, unconfirmed)

```bash
surf aimode --timeout 300 "peraturan baru ketenagakerjaan 2026"
surf aimode --timeout 300 "Permenaker baru 2026 upah lembur"
surf aimode --timeout 300 "PPh 21 tarif baru 2026 peraturan"
surf aimode --timeout 300 "BPJS Ketenagakerjaan iuran baru 2026"
surf aimode --timeout 300 "peraturan THR 2026"
surf aimode --timeout 300 "perubahan PHK 2026"
```

One query per domain:

- `peraturan baru ketenagakerjaan 2026`
- `Permenaker baru 2026 upah lembur`
- `PPh 21 tarif baru 2026 peraturan`
- `BPJS Ketenagakerjaan iuran baru 2026`
- `peraturan THR 2026`
- `perubahan PHK 2026`

`surf aimode` is Google AI Mode - no login needed, and it handles Indonesian
queries well. It is the preferred tool; the built-in `WebSearch` is the
last resort.

> **Broken on this machine (checked 2026-12-09).** `surf aimode --timeout 60
> "..."` fails with
> `Error: Failed to create tab: Unknown message type: AIMODE_NEW_TAB`.
> `surf doctor` still reports every check as PASS - the installed Chrome
> extension build simply lacks the AIMODE message, so doctor cannot see it.
> Fall back to `surf gemini` with the same queries:
>
> ```bash
> surf gemini --timeout 300 "peraturan baru ketenagakerjaan 2026"
> ```
>
> `surf gemini` runs without erroring, but it can hand back an empty body -
> check that there is text before you use it, and say in the digest which
> tool you used. On 2026-12-09 it returned an empty body for every query, so
> the built-in `WebSearch` ran the six queries instead. It surfaced the same
> ministry rule the portal sweep had found, and no rule the portals and the
> BPK index did not already carry.

BPK lags publication by days to weeks, so this tier exists to catch rules
that have been announced but not yet indexed. Everything found here goes into
the **unconfirmed signals** section of the digest and never into the
actionable sections.
