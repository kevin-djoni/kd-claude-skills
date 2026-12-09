# Sources

Three tiers. Tier 1 is parsed by `scripts/collect.py`; tiers 2 and 3 are read
by Claude during the skill run.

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
surf aimode --timeout 300 "perubahan PHK 2026"
```

`surf aimode` is Google AI Mode - no login needed, and it handles Indonesian
queries well. Do **not** use the built-in `WebSearch` tool: it is flagged as
unreliable in this library.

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
> tool you used.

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
