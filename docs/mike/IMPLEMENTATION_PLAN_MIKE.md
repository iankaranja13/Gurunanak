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

## Demo steps (2-minute script, sections 3 and 4): rehearsed

Rehearsed end to end in a browser on Delton's seed (`make reset`, combined with Nelson's lab status). 15/15 on-screen checks passed. Screenshots `01`–`07` are from that run.

**Before recording:** run `make reset` (Windows: `.venv\Scripts\python manage.py reset_demo`) so the Link in step 3 hasn't been clicked yet. Password for every user is `kamilisha`.

| Time | Do | Say | On screen |
|---|---|---|---|
| 0:35 | Log in as `doctor` → Ward board → **Ward B** | "Two patients with almost the same name on one ward." | Red banner: Mohammed Ahmed (B-03, 55 y, Dr Ochieng) ≠ Mohamed Ahmed (B-04, 32 y, Dr Wanyama). Both cards red with "Same-name alert" (`01`) |
| 0:40 | Open "Why this score" on B-03 | "Every point is explained, no AI." | Similar name on this ward +60 → Immediate attention |
| 0:43 | Sign out → log in as `reception` → Ward B | "Reception sees the same warning, but no diagnosis." | Same banner; diagnoses and chart links gone (`02`) |
| 0:48 | Log in as `doctor` (or `supervisor`) → Review queue → **Peter Otieno Ouma / Peter Otiyeno Ouma** → **Link** | "Staff decide every link, and it's logged." | Points per field, then audit entry (`07`) |
| 0:55 | Patient chart → search "Peter Otieno" → GNH-2026-0050 | "One chart across both records." | "This chart combines 2 linked records" |
| 1:00 | Point at the Tests panel | "CBC and FBC are one test." | **Full Blood Count ×2, as FBC, CBC** (`04`) |
| 1:05 | Point at Open items | "Nothing is marked done for you." | "Result ready, no review recorded, please verify" |
| 1:08 | Click "Lab order #2" source chip | "Every line goes back to its source." | Read-only lab order with name as ordered and step history (`06`) |

Fallbacks: if Ward B's tab isn't selected, use `/clinical/wards/?ward=2`. If the Link was already clicked, the chart still shows both records (fine to continue), or `make reset` takes about 15 seconds.

## Merge checklist (PR template)

- [x] Only touched files I own (plus route and import lines in `clinical/urls.py` and `clinical/views.py`)
- [x] No changes to `models.py` or migrations
- [x] Every view has `@role_required`; wrong roles get 403
- [x] Reception sees no diagnosis or result
- [x] State changes call `core.audit.log()` (access to charts and sources is logged; the screens change no data)
- [x] Works after `make reset`; `manage.py test` passes
