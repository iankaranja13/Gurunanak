# Implementation plan: Mike (ward board + patient chart)

Branch: `mike/ward-board-chart` (CONTRIBUTING.md lists `mike/ward-chart`; this branch name was requested explicitly).

## Phases and status

| # | Step | Files | Status |
|---|---|---|---|
| 1 | Read models, permissions, roles, settings, resolver contract, seed state | — | Done |
| 2 | Alias engine: normalise, TermIndex, lookup order, grouping | `clinical/terms.py` | Done |
| 3 | Safety engine: name tokens and variants, look-alike rules, explainable score, settings fallback | `clinical/safety.py` | Done |
| 4 | Ward service: board, tabs, pairs, identity flags, linked counts, on-shift | `clinical/ward.py` | Done |
| 5 | Chart service: linked aggregation, provenance, open items, tests panel, search | `clinical/chart.py` | Done |
| 6 | Views and routes (`chart_detail`, `chart_source` added) | `views_ward.py`, `views_chart.py`, `views.py`, `urls.py` | Done |
| 7 | Templates: board, bed card, alert pair, score badge; chart search, detail, source | `clinical/templates/clinical/*` | Done |
| 8 | Demo fixture until Delton's seed covers wards, labs and aliases | `clinical/management/commands/seed_ward_chart.py` | Done (superseded by `seed_demo` after merge) |
| 9 | Tests (50) | `clinical/tests/*` | Done; 61/61 pass with the existing suite |
| 10 | Visual QA at 1440px and 900px, screenshots | `docs/mike/screenshots/` | Done |
| 11 | Docs | `docs/mike/*.md` | Done |

## Hand-offs to teammates

| To | Ask |
|---|---|
| Nelson | Add the `ward.*` keys (see TECHNICAL_DESIGN §6) to `core.settings_store.DEFAULTS`. Consider a patient-level medication model if the chart should list medicines. `base.html` sidebar: collapse below `md` for tablets on wards. |
| Delton | Done: `seed_demo` (merged in PR #1) loads all three ward pairs, aliases, labs and shifts, so `seed_ward_chart` is now a no-op after `make reset`. |
| Ian | None blocking. The ward board uses its own look-alike rules (TECHNICAL_DESIGN §5) and reads the same `name_variants.csv`. |
| Nelson (lab status, problem 6) | `clinical.terms.term_for_order()` and `TermIndex` are ready to show standard test names on "Where's my result?". |

## Demo steps (2-minute script, sections 3 and 4)

1. `make reset` (Windows: `.venv\Scripts\python manage.py reset_demo`)
2. Log in as `doctor`, open Ward board → Ward B: the red banner pairs Mohammed Ahmed (B-03) and Mohamed Ahmed (B-04) with age, bed, doctor and ID. Both cards are red. Ward A (John Kamau ×2) and Ward C (Brian Otieno/Otiyeno) show their pairs too.
3. Log in as `reception`: same banner, no diagnoses, no chart links.
4. Review queue → Peter Otieno Ouma / Peter Otiyeno Ouma → Link. Then Patient chart → GNH-2026-0050: 2 linked records, and the Tests panel shows "Full Blood Count ×2, as FBC, CBC".

Screenshots in `screenshots/` were taken with the `seed_ward_chart` fixture before Delton's seed merged, so bed numbers differ slightly from `make reset`.

## Merge checklist (PR template)

- [x] Only touched files I own (plus route and import lines in `clinical/urls.py` and `clinical/views.py`)
- [x] No changes to `models.py` or migrations
- [x] Every view has `@role_required`; wrong roles get 403
- [x] Reception sees no diagnosis or result
- [x] State changes call `core.audit.log()` (access to charts and sources is logged; the screens change no data)
- [x] Works after reset + `seed_ward_chart`; `manage.py test` passes
