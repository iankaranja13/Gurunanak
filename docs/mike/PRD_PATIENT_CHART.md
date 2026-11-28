# PRD: Patient Chart with Test-Name Aliases

| | |
|---|---|
| Owner | Mike Nickson |
| Problems | 1 (right record) and 3 (test names that mean the same thing) |
| Tier | 1 |
| Screens | `clinical:chart_search` `/clinical/chart/`, `clinical:chart_detail` `/clinical/chart/<GNH-ID>/`, `clinical:chart_source` `/clinical/chart/source/<kind>/<pk>/` |
| Done when | A linked patient's chart shows CBC and FBC as one test |

## 1. Problem

One person often has several records: registered twice, or under a different spelling. Their history is split across them. The same test is also ordered under different names (CBC, FBC, Full Haemogram), so a clinician scanning the history can't tell that the test was already done. Results that are ready but never reviewed, and notes that were never signed, get lost.

## 2. Goal

One page tells the whole story of one person across every linked record. Every line shows where it came from, test names are standardised without hiding what was typed, and every open item is surfaced for a human to check.

Non-goals: editing records, ordering tests, signing notes or reviewing results (those belong to other screens and owners).

## 3. Users and permissions

Nurse, Doctor and Lab roles only (`CHART_ROLES`). Every other role gets 403 on the search, the chart, the source pages and the HTMX search fragment. Opening a chart or a source record is written to the audit log (`clinical.chart_viewed`, `clinical.source_viewed`), because health data is sensitive personal data under the Data Protection Act 2019.

## 4. Functional requirements

### Search
| ID | Requirement |
|---|---|
| PC-1 | Live HTMX search by name tokens (any order, any part), Patient ID or phone in any Kenyan format (normalised with `identity.resolver.normalise_phone`). Two characters minimum. |
| PC-2 | Shows name, ID, date of birth (with "estimated" flag) and sex, plus a list of current inpatients for one-click access. |

### Chart
| ID | Requirement |
|---|---|
| PC-3 | **Identity header:** name, Patient ID, age, sex, DOB (estimated flag), phone, and the current admission (ward, bed, doctor) linking back to that bed on the ward board. |
| PC-4 | **Linked-record indicator:** "This chart combines N linked records" with a chip per GNH ID. Records are linked through `identity.PersonLink`, never merged. The same chart opens from any linked record. |
| PC-5 | **Timeline**, newest first, grouped by day, aggregating admissions, discharges, visits, clinical notes (with sections), lab orders and lab results. |
| PC-6 | **Provenance on every line:** a source chip ("Lab order #104", "Admission #22", "Visit #17", "Clinical note #3") linking to a read-only source page, plus a chip showing which linked record (GNH ID) the line came from. A note also links its parent visit. |
| PC-7 | **Standard test names:** each lab line shows the standard name (Full Blood Count) with "as ordered: “FBC”" underneath when the original differs. A Tests panel groups orders by standard test: "Full Blood Count ×3, as FBC, Full Haemogram, CBC". |
| PC-8 | **Open items**, in a panel at the top and inline on the timeline entry, always worded "…, please verify": <br>• "Result ready, no review recorded, please verify": a ready step or result text exists and no `reviewed` status event <br>• "Note not signed, please verify": the note status is not `signed` <br>• "GNH-…: N possible duplicates not yet reviewed, please verify": an open MatchCandidate (likely/review band, no active decision) <br>• "GNH-…: identity marked 'Not sure', please verify" |
| PC-9 | **Never infer completion.** Result text doesn't mean reviewed, and a signer doesn't mean signed. Nothing is resolved from this page. |
| PC-10 | **Medicines:** Kamilisha has no patient-level medication record yet (`pharmacy.MedicineRequest` is a formulary request, not a prescription). The chart says so instead of showing an empty or invented list. |

### Source page
| ID | Requirement |
|---|---|
| PC-11 | Shows the record exactly as stored: lab order with standard name, code, **name as ordered**, result and full status history with desks; note raw text as typed; admission and visit fields. It is labelled "Read-only, as recorded". |

## 5. Alias standardisation engine (`clinical/terms.py`)

- Aliases live in `ServiceAlias` (alias, language → `ServiceCatalogue`). **A new alias is a data change only:** add a row in `/office/` or the seed.
- Lookup normalises case, spacing, accents and punctuation (`F.B.C` → `fbc`). Order: alias in the requested language → English alias → catalogue code → catalogue standard name. **An unmatched name comes back unchanged with `code=None`. Nothing is guessed.**
- `TermIndex.load()` loads the tables once, so mapping many names costs one query.
- On the chart, the order's own `service` foreign key is the source of truth (`term_for_order`), and `original_name` is shown as typed. The source record is never rewritten.
- `group_terms()` groups by catalogue code, so CBC, FBC and Full Haemogram count as one test.

## 6. UX principles

- Hospital-grade hierarchy: identity first, then open items, then the timeline, with reference panels on the side.
- Status badges always pair an icon with words: Draft, Signed, Processing, Ready, Awaiting review, Reviewed.
- Open items use the shared `partials/please_verify.html` component. Never "care was missed".
- Timeline anchors (`#lab-result-6`) let the open-items panel jump to the exact line.

## 7. Success metrics

- The demo linked patient shows 3 Full Blood Count orders grouped as one test with all 3 originals.
- 100% of timeline lines have a working source link (automated test).
- 0 chart screens reachable by non-clinical roles (automated test).
