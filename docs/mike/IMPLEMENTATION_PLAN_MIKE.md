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
| 8 | Demo fixture until Delton's seed covers wards, labs and aliases | `clinical/management/commands/seed_ward_chart.py` | Done |
| 9 | Tests (50) | `clinical/tests/*` | Done; 61/61 pass with the existing suite |
| 10 | Visual QA at 1440px and 900px, screenshots | `docs/mike/screenshots/` | Done |
| 11 | Docs | `docs/mike/*.md` | Done |

## Hand-offs to teammates

| To | Ask |
|---|---|
| Nelson | Add the `ward.*` keys (see TECHNICAL_DESIGN §6) to `core.settings_store.DEFAULTS`. Consider a patient-level medication model if the chart should list medicines. `base.html` sidebar: collapse below `md` for tablets on wards. |
| Delton | Seed the same shapes `seed_ward_chart` creates: both Ahmeds on Ward B, 3 same-ward pairs, CBC/FBC/Full Haemogram aliases, a linked patient with CBC on one record and FBC on the other, a ready-not-reviewed result and a draft note. Then `seed_ward_chart` becomes a no-op (it skips when the Ahmeds exist). Or call it from `seed_demo`. |
| Ian | None blocking. The ward board uses its own look-alike rules (TECHNICAL_DESIGN §5) and reads the same `name_variants.csv`. |
| Nelson (lab status, problem 6) | `clinical.terms.term_for_order()` and `TermIndex` are ready to show standard test names on "Where's my result?". |

## Demo steps (2-minute script, sections 3 and 4)

1. `python manage.py reset_demo && python manage.py seed_ward_chart`
2. Log in as `doctor`, open Ward board → Ward B: the red banner shows Mohammed Ahmed (B-04, 47 y, Dr Ochieng) ≠ Mohamed Ahmed (B-07, 42 y, Dr Wekesa). Both cards are red.
3. Log in as `reception`: same banner, no diagnoses, no chart links.
4. Doctor → Patient chart → "Mary Kamau": 2 linked records; the Tests panel shows "Full Blood Count ×3, as FBC, Full Haemogram, CBC"; the open item reads "Result ready, no review recorded, please verify".

## Merge checklist (PR template)

- [x] Only touched files I own (plus route and import lines in `clinical/urls.py` and `clinical/views.py`)
- [x] No changes to `models.py` or migrations
- [x] Every view has `@role_required`; wrong roles get 403
- [x] Reception sees no diagnosis or result
- [x] State changes call `core.audit.log()` (access to charts and sources is logged; the screens change no data)
- [x] Works after reset + `seed_ward_chart`; `manage.py test` passes
