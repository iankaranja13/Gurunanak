# PRD: Ward Board with Same-Name Alert

| | |
|---|---|
| Owner | Mike Nickson |
| Problem | 1: right patient, right record (ward misidentification) |
| Tier | 1 (must be excellent; never cut) |
| Screen | `clinical:ward_board` at `/clinical/wards/` |
| Done when | Both Ahmeds show the banner on Ward B |

## 1. Problem

Patients with nearly identical names (Mohammed Ahmed and Mohamed Ahmed) can be admitted to the same ward. Medicines, samples and procedures go to the wrong person when staff match on the name alone. Today nothing on the ward warns them. The risk only shows up after a near miss.

## 2. Goal

The ward board makes a look-alike name on the same ward **impossible to miss**. It also gives every nurse, doctor and receptionist one place to see who is in which bed and who is on shift.

Non-goals: bed management (admit, transfer, discharge), handover notes, vital signs, and editing anything. The board is read-only.

## 3. Users and permissions

| Role | Sees | Never sees |
|---|---|---|
| Receptionist, Pharmacist, Supervisor, Admin | Bed, name, Patient ID, age, sex, doctor, ward, admitted date, alerts, safety score, staff on shift | Diagnosis, results, link to the chart |
| Nurse, Doctor, Lab (clinical) | All of the above plus diagnosis and "Open chart" | — |

Enforced on the server. `build_board(shows_clinical=False)` never loads a diagnosis into the result, so a template mistake can't leak one. The board, its HTMX fragment and the banners all follow the same rule.

## 4. Functional requirements

| ID | Requirement |
|---|---|
| WB-1 | Ward tabs list every ward with occupancy (`7/10`) and a red badge showing the number of same-name pairs. Switching ward uses HTMX and pushes the URL (`?ward=<id>`), so a link opens the same ward. |
| WB-2 | Each occupied bed shows bed label, patient name, Patient ID (GNH-YYYY-XXXX), age (or "about N y" when the DOB is estimated), sex, assigned doctor, ward and admitted time. |
| WB-3 | Free beds are listed in a compact strip, so the bed numbering is still complete. |
| WB-4 | **Board-level alert:** when two patients on the ward have look-alike names, a red, striped, `role="alert"` banner appears at the top. It shows each pair side by side with name, Patient ID, age, sex, bed and doctor, plus the reason ("Same name, different spelling · 96% name similarity"). |
| WB-5 | **Card-level alert on BOTH records:** each card in the pair gets a red "Same-name alert" header naming the *other* patient: name, ID, age, bed and doctor. Each card has a thick red border. |
| WB-6 | A look-alike name on *another* ward shows an amber "Similar name on Ward X" header. It doesn't count as a same-ward pair. |
| WB-7 | Every card has a **Patient Safety Score** (Green, Amber or Red) with a "Why this score" panel listing every point and the band thresholds. |
| WB-8 | An "On shift now" panel lists staff whose shift on this ward covers the current time. An uncovered shift is shown as "Uncovered shift" with "No one recorded on this shift, please verify". |
| WB-9 | Clinical roles get an "Open chart" link on each card. |
| WB-10 | Discharged patients drop off the board. |
| WB-11 | The board works with no wards ("No wards set up yet") and with empty wards. |

## 5. Patient Safety Score

The score is deterministic and explainable. No AI is involved. Points are added for each factor found:

| Factor | Default points | Setting key |
|---|---|---|
| Look-alike name on **this ward** | 60 | `ward.points_same_ward_lookalike` |
| Look-alike name on **another ward** | 25 | `ward.points_other_ward_lookalike` |
| Possible duplicate record awaiting review (likely/review band, no active decision) | 20 | `ward.points_pending_review` |
| Identity marked "Not sure" (latest active decision) | 25 | `ward.points_unsure_decision` |
| Estimated date of birth (age can't tell patients apart) | 10 | `ward.points_estimated_dob` |

| Band | Label | Threshold | Icon |
|---|---|---|---|
| Green | Low risk | below `ward.score_amber` (20) | shield-check |
| Amber | Review recommended | at least `ward.score_amber` (20) | triangle-alert |
| Red | Immediate attention | at least `ward.score_red` (60) | octagon-alert |

A single same-ward look-alike is enough for Red by design. Every number is a setting (CLAUDE.md rule 9) and labelled as an assumption for the hospital panel.

## 6. Look-alike name rules

These are applied in order. The first rule that matches is the reason shown.

1. **Identical:** the same first and last names after spelling variants from `identity/data/name_variants.csv` are mapped (Mohammed = Mohamed, Otieno = Otiyeno), in either order. The reason reads "Identical names", "Same name, different spelling" or "Same names in a different order".
2. **Sound-alike:** the first and last names each sound the same (metaphone) *and* are spelled similarly (Jaro-Winkler ≥ 0.80), or are near-identical spellings (≥ 0.94). Example: Fatuma and Fatma Hassan.
3. **Similar:** whole-name similarity (rapidfuzz `token_sort_ratio`) is at least `ward.similar_name_threshold` (85).

Must NOT alert: Achieng and Akinyi (different names); John and Jane Kamau (they share consonants, but the spellings differ).

## 7. UX principles

- **Never rely on colour alone.** Red alerts also use a diagonal stripe pattern, an octagon icon and the words "Same-name alert" and "Immediate attention". Amber uses a triangle icon, Green a shield icon. This works for colour-blind users and for greyscale printouts.
- **The alert names the other patient.** A nurse standing at bed B-04 needs to know *who* the confusion risk is (B-07, Dr Wekesa, 42 y). A generic warning isn't enough.
- **The wording is an action, not an accusation:** "Check name **and** Patient ID on the wristband before every medicine, sample or procedure."
- Sized for a ward station screen across a room: 3xl ward title, xl patient names, bed chip in heavy type.
- Accessibility: landmarks and `aria-labelledby` on each bed card, `aria-current` on the active tab, visible focus rings, `prefers-reduced-motion` respected (the alert icon pulse stops), and native `<details>` for the explanation (works without JavaScript).

## 8. Success metrics (demo and pilot)

- In the demo dataset, all 3 planted same-ward pairs are flagged and 0 control pairs (John/Jane Kamau, Mary Achieng/Akinyi) are flagged.
- A reception login shows no diagnosis anywhere on the board (automated test).
- Pilot: wrong-patient near misses reported on the pilot wards, before and after.

## 9. Open questions for the hospital panel

- Should a same-ward pair be moved apart where possible? (Out of scope; the board could suggest it later.)
- Is a 60-point Red for any same-ward look-alike too strict for very common names?
- Do wards use wristband colour codes for name alerts that the board should match?
