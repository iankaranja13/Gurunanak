# Kamilisha

*"Complete it."* A small, standalone hospital system for Guru Nanak Hospital: right patient, right record, on every screen.
Django + HTMX + Alpine + Tailwind on SQLite. Runs on the hospital's own network — nothing loads from the internet.

> README owner: Rich. Still to add: what's simulated, assumptions, Data Protection Act 2019 note, demo video link.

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

Team workflow: see [CONTRIBUTING.md](CONTRIBUTING.md). Rules for AI sessions: [CLAUDE.md](CLAUDE.md).
