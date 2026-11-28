# Kamilisha

*"Complete it."* A small, standalone hospital system for Guru Nanak Hospital: right patient, right record, on every screen.
Django + HTMX + Alpine + Tailwind on SQLite. Runs on the hospital's own network — nothing loads from the internet.

> Demo video: _link added at hand-in_.

## Run it
```bash
make setup   # first time only (Python 3.12+)
make run     # http://127.0.0.1:8000
```
Reset the demo at any time with `make reset`.

## Demo accounts
All synthetic. Password for each: `kamilisha` (override with `KAMILISHA_DEMO_PASSWORD`).

| Username | Role |
|---|---|
| reception | Receptionist |
| nurse | Nurse |
| doctor | Doctor |
| lab | Lab |
| pharmacist | Pharmacist |
| supervisor | Supervisor |
| admin | Admin (also `/office/`) |

## Layout
| App | Covers |
|---|---|
| `core` | Users and roles, audit log, settings, navigation, shell |
| `identity` | Patients, resolver, registration with duplicate check, review queue, accuracy |
| `clinical` | Wards, beds, admissions, chart, test-name aliases, lab status, visit notes |
| `frontdesk` | Clinics, slots, booking requests (English/Kiswahili) |
| `outreach` | Health camps, discharge follow-up |
| `pharmacy` | Medicine requests |
| `staffing` | Roster, leave, cover ranking and offers |

## How matching works (right patient, right record)
The resolver compares two records and gives a score from 0 to 100 with reasons in plain words ("same phone", "name order swapped"). It is plain arithmetic in Python: no AI model, no internet, the same answer every time. It **flags, it never merges**. Staff decide every case, and links are stored separately so records are never edited or deleted.

| Field | Max points | Notes |
|---|---|---|
| Name | 40 | Word order ignored; "Mary W." matches "Mary Wanjiru"; spelling variants (Otieno/Otiyeno, Mohamed/Mohammed) from an editable list; Achieng/Akinyi, Atieno/Achieng, Wanjiru/Wanjiku and Njeri/Njoki never match |
| National ID | 20 | Different IDs cap the result at "needs review" |
| Date of birth | 20 | Placeholder or estimated dates (1 January, 1900s) count for less |
| Phone | 15 | Any format (07…, +254…, 254…); a family phone shared by 3+ records counts for less |
| Sex | 5 | |

A field missing on either record counts as **unknown, not different**. A name alone can never reach "likely same person"; that needs a matching ID, phone or exact birth date. Full rules, limits and the variants file: [identity/RESOLVER.md](identity/RESOLVER.md).

### Accuracy
`python manage.py resolver_accuracy`, or the **Accuracy** page, compares the resolver with 25 duplicates planted in the 120 synthetic patients. 6 of the pairs are a fixed hold-out that nobody looked at while setting the rules. The thresholds were not tuned to these answers.

| View | Precision | Recall | Hold-out |
|---|---|---|---|
| Strict ("likely same person" only) | 1.00 | 1.00 (25/25) | 6/6 |
| Lenient ("needs review" or above) | 1.00 | 1.00 (25/25) | 6/6 |

**Read these honestly.** The seed data and the resolver were written by the same team from the same rules, so the planted mistakes are the kinds the resolver was built to catch. The perfect scores mainly show the rules are wired up correctly; expect lower numbers on real hospital data. One rule was fixed after the first run, which had 2 false alarms in the lenient view (Erick vs Patrick Ochieng): a bug let different names that look alike earn name points. No weights or bands were changed.

## What's simulated
- **All data is synthetic** and labelled on every page. No real patients, staff or phone numbers.
- **Phone calls are logged by staff, not placed.** Follow-up and camp call lists record what happened on the call. Nothing sends real SMS or WhatsApp.
- **Booking requests are typed in by staff.** Kamilisha doesn't receive live phone or web traffic.
- **Claude is off by default.** Every screen works without it, and no patient data leaves the server unless the hospital turns it on.
- **No other hospital system is connected.** Data is shaped like FHIR so it can be exported later.

## Assumptions (questions for the hospital)
These are settings, labelled as assumptions in the app, not hospital policy:

| Rule | Value | Setting |
|---|---|---|
| "Likely same person" band | score ≥ 85 | `resolver.band_likely` |
| "Needs review" band | score ≥ 60 | `resolver.band_review` |
| Matching weights | name 40, ID 20, birth date 20, phone 15, sex 5 | `ASSUMPTIONS` in `identity/resolver.py` |
| Shared family phone | on 3+ records | `ASSUMPTIONS` in `identity/resolver.py` |
| Placeholder birth dates | 1 January, 1900s, or marked estimated | `ASSUMPTIONS` in `identity/resolver.py` |
| Minimum rest between shifts | 11 hours | `staffing.rest_hours` |
| Weekly hours cap | 52 | `staffing.weekly_cap_hours` |
| Lab step "stale" if no turnaround set | 24 hours | `lab.default_stale_hours` |
| Unanswered calls before escalation / "unreachable" | 2 | `followup.max_attempts` |
| First follow-up call after discharge | 7 days | (constant for now) |

The required fields on medicine requests, and the expected turnaround for each lab test, are also our guesses.

## Privacy and the Data Protection Act, 2019
Health data is *sensitive personal data* under Kenya's Data Protection Act, 2019. Kamilisha is built around that:
- **Stays on the hospital network.** One server, no internet calls, every script and font served locally.
- **Least privilege.** Roles are checked on the server for every page. Reception and other non-clinical roles never see diagnoses, results or referral reasons, including in search results and alerts.
- **Minimal fields.** We store only what each screen needs. National ID is optional. The resolver reads only identity fields (name, birth date, sex, phone, national ID), never diagnoses or results. In match lists, reception sees only the patient ID, name, birth year, sex and the last 3 digits of the phone.
- **Accountability.** Every registration choice, record link, status change, call and cover assignment is written to an append-only audit log.
- **No automatic merging.** The resolver only suggests matches. Staff confirm every link, links can be undone, and source records are never edited or deleted.
- **Not yet covered (production work):** encryption at rest, retention and deletion schedules, data-subject access requests, and registration with the Office of the Data Protection Commissioner.

Team workflow: see [CONTRIBUTING.md](CONTRIBUTING.md). Rules for AI sessions: [CLAUDE.md](CLAUDE.md).
