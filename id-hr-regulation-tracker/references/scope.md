# Scope and triage

Two different kinds of filtering live here. Do not conflate them.

## 1. Mechanical exclusions - applied by `collect.py`

`collect.py` drops a regulation before triage when its type cannot bind a
private-sector employer. The executable copy of this list is
`OUT_OF_SCOPE_PATTERNS` in `scripts/collect.py`.

Each entry is a regular expression, matched case-insensitively against the
regulation's type field.

| Pattern | Why it is excluded |
|---|---|
| `Peraturan Daerah` | Regional (Perda) - not binding nationally |
| `Peraturan Perundang-undangan Daerah` | Regional legislation category |
| `Peraturan Gubernur (?!Lembaga)` | Regional (Pergub); the lookahead keeps `Peraturan Gubernur Lembaga ...` in scope |
| `Peraturan Bupati` | Regional (Perbup) |
| `Peraturan Walikota` | Regional (Perwali) |
| `Peraturan Daerah Khusus` | Regional special regime |
| `Peraturan Daerah Istimewa` | Regional special regime |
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

### Payload hint to taxonomy tag

The collector's `domain_hint` is a machine hint, not the digest's `<domain>`
slot. Render the taxonomy tag in the digest:

| `domain_hint` | Taxonomy tag |
|---|---|
| `core-hr` | `Core HR` |
| `payroll-tax` | `Payroll & Tax` |
| `null` | no hint - classify the entry into one of the four tags yourself |

`Time & Attendance` and `BPJS & Social` have no hint: no `tema` filter maps
to them, so those rules arrive with `domain_hint: null` and are classified
at P1.

A rule that touches none of the four domains - a customs tariff, a village
fund rule - renders its domain as `—`. It still needs a materiality verdict,
and it still belongs in a section; the dash says "no HR domain", not
"unknown".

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
