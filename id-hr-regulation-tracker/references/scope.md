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

### Subject filter - also applied by `collect.py`

A rule can be central, current, and still be about something this tracker does
not care about - customs duties, transport tariffs, village funds. The subject
filter drops those before triage. It is three tests, in this order:

1. **The state's own employees.** A rule about performance allowances, the
   apparatus, teaching appointments or leadership entitlements binds civil
   servants, not private employers. BPK files these under the same payroll
   categories as the rules that do bind, so the title is what tells them
   apart - `STATE_APPARATUS_RE` in `scripts/collect.py`.
2. **The subject category.** In scope: `Ketenagakerjaan`, `Honorarium, Gaji,
   Penghasilan, Uang Kehormatan, Tunjangan, Penghargaan, Hak Lainnya`,
   `Asuransi` (the JKK / JKM / JHT contribution rules live there),
   `Hak Asasi Manusia` (disability quotas) and `Kesehatan` (occupational
   safety). Everything else is out unless the subject test below catches it.
3. **The subject keyword.** Some payroll rules are filed under aid or guidance
   categories - the wage-subsidy guidelines for the graduate internship
   programme among them - and income tax rules are filed under several
   categories. `SCOPE_SUBJECT_RE` catches them by title.

Two notes on the subject keyword. Income tax on capital gains - crypto
assets and gold - is not employment tax, but those titles also carry "Pajak
Penghasilan", so `SCOPE_SUBJECT_EXCLUDE_RE` removes them. And a rule with no
category at all is kept: it is not known to be off-topic, and a rule that
cannot be placed is the rule most likely to matter.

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

The four tags are controlled vocabulary: they read the same in the English
section and the Bahasa Indonesia one, so the two sections stay comparable
line for line. The materiality verdict (`MATERIAL`, `INFORMATIONAL`) is
controlled vocabulary for the same reason. Everything else - summaries,
impacts, section headings - is written in the language of its section.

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

## 3. What changes - the deltas

A delta is one number the product computes that moves: the label it is known
by, the value before, the value after. The PMO dashboard reads the deltas
instead of prose, so a reader sees *which figure* moved without reading a
paragraph.

| Field | What it holds |
|---|---|
| `label` | What the product calls it - "Wage subsidy amount", not "Pasal 6 ayat (1)" |
| `from` | The value before, as the rule states it |
| `to` | The value after, as the rule states it |

Rules for writing them:

- One delta per number. A rule that moves four figures has four deltas.
- Keep the unit in the value: `Rp600,000.00`, `6%`, `Rp3,500,000.00`,
  `01/07/2027`. The unit is what makes the number readable.
- A value that did not exist before is `from` of `—`; a value that is gone
  is `to` of `—`.
- A deadline that moves is a delta like any other: `from` the old date,
  `to` the new one.
- A rule that is material but moves no number - a new eligibility screen, a
  new register to keep - has no deltas. The impact text carries it.

The deltas are recorded in English. The label names what the product calls
the figure, and the product's own vocabulary is English.
