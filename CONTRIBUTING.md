# Contributing — tonight's workflow

The proposal (`docs/Kamilisha-Team-Solution-Proposal.pdf`) is the source of truth. To change scope, data model or cut list: tell Nelson, update the proposal, then build.

## Ownership map — only edit files you own

| Person | Branch | Owns (files) | Screens (`app:url_name`) |
|---|---|---|---|
| Nelson | `nelson/core` | `core/**`, `templates/**`, `static/**`, `kamilisha/**`, every `models.py`, `identity/services.py` (numbering), `frontdesk/**`, `core/timers.py` | `frontdesk:bookings` (4), `clinical:lab_status` (6) |
| Ian | `ian/resolver` | `identity/resolver.py`, `identity/accuracy.py`, `identity/forms.py`, registration views/templates in `identity/` | `identity:register` |
| Delton | `delton/data` | `core/management/commands/seed_demo.py`, `identity/data/**`, review-queue views/templates in `identity/`, `clinical/notes.py` | `identity:review_queue`, `clinical:visit_notes` (9) |
| Mike | `mike/ward-chart` | `clinical/terms.py`, ward board + chart views/templates in `clinical/` | `clinical:ward_board`, `clinical:chart_search` (+ chart detail) |
| Arthur | `arthur/staffing` | `staffing/**` (except models), `pharmacy/**` (except models) | `staffing:roster`, `staffing:leave` (8), `pharmacy:medicine_requests` (7) |
| Rich | `rich/outreach` | `outreach/**` (except models), accuracy view/template in `identity/`, `README.md` | `outreach:camps` (5), `outreach:follow_ups` (2), `identity:accuracy` |

Shared app, several owners (`identity`, `clinical`)? Keep your views in their own module to avoid merge conflicts:
`identity/views.py` imports from `identity/views_register.py` (Ian), `views_review.py` (Delton), `views_accuracy.py` (Rich);
`clinical/views.py` imports from `views_ward.py` / `views_chart.py` (Mike), `views_lab.py` (Nelson), `views_notes.py` (Delton).
Each new view: add it to the app's `urls.py` and, if it's in the menu, to `nav.py`.

`urls.py` and `nav.py` are shared: each owner edits **only their own lines**, on their own branch.
A menu entry's `roles` must match its view's `@role_required(...)` exactly — `make test` fails if they differ.
Who may use a screen comes from the PRD permission matrix (`docs/GNH_Hospital_Management_System_PRD.pdf`, §3.2); ask Nelson before widening it.

## Branches and commits
- One branch per person off `main` (names above). Pull `main` often: `git pull origin main`.
- Commit messages: `feat(identity): live duplicate search`, `fix(staffing): exclude staff on leave`. Types: feat, fix, refactor, test, docs, chore.
- Never commit `db.sqlite3`, `.venv/`, `media/` (already in `.gitignore`).
- Never commit migrations. Models are Nelson's; he regenerates migrations on `main`.

## Definition of done (from the roles page)
Someone else can use it with seed data, without asking you:
- [ ] Works after `make reset` as the right roles; blocked (403) for the wrong ones
- [ ] State changes write an audit entry
- [ ] Reception sees no diagnosis/result anywhere on your screen
- [ ] `make test` passes (the smoke test checks role access for every screen)

## Timeline
| Time | Checkpoint |
|---|---|
| 00:45 | Models frozen, seed data loads, scoring contract (`identity/resolver.py`) published |
| 01:45 | Every Tier 1 screen works with seed data |
| 02:45 | Branches frozen; Nelson merges |
| 03:30 | Nothing new; broken Tier 2 screens hidden (`enabled=False` in `nav.py`) |
| 04:15 | Recording starts |
| 05:00 | Repo and video submitted |

Stuck for 15 minutes? Say so in the team chat.
