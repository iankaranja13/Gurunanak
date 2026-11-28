# Technical design: Ward Board and Patient Chart (Mike)

## 1. Constraints honoured

| Rule (CLAUDE.md) | How |
|---|---|
| Models frozen | No `models.py` or migration changes. Everything reads existing tables. |
| Stay in your app | Only `clinical/terms.py`, ward and chart views, templates, engines, tests and a demo command in `clinical/`, plus `clinical/urls.py` and `clinical/views.py` (one-line route and import additions). |
| Server-side permissions | `@role_required` on every view; diagnoses are never loaded for non-clinical viewers. |
| Flag, never merge | Read-only. Linked records come from `identity.services.linked_records()`. |
| Audit | Chart and source views log access (`clinical.chart_viewed`, `clinical.source_viewed`). No other state changes. |
| Wording | Open items render through `partials/please_verify.html`. |
| Tunable rules | All thresholds and points come from `core.settings_store.get()`, with a local fallback (see §6). |
| Stack | Django + HTMX + Tailwind (browser build) + Lucide. No new dependencies (rapidfuzz and jellyfish only). |

## 2. Module map

```
clinical/
  terms.py         engine  alias lookup: StandardTerm, TermIndex, standard_name(), term_for_order(), group_terms()
  safety.py        engine  look_alike(), name_tokens(), safety_score(); SafetyFactor/SafetyScore; setting()
  ward.py          service build_board() → WardBoard; identity_flags(), linked_counts(), on_shift(), age_text()
  chart.py         service build_chart() → Chart; search_patients(); Source/TimelineEntry/OpenItem
  views_ward.py    view    ward_board                 (all 7 roles)
  views_chart.py   views   chart_search, chart_detail, chart_source  (nurse, doctor, lab)
  urls.py          + chart/<gnh_id>/, chart/source/<kind>/<pk>/
  templates/clinical/
    ward_board.html, _ward_board.html (HTMX fragment), _bed_card.html, _alert_patient.html, _score_badge.html
    chart_search.html, _chart_results.html (HTMX fragment), chart_detail.html, chart_source.html
  management/commands/seed_ward_chart.py   demo fixture (idempotent)
  tests/  factories.py, test_safety.py, test_terms.py, test_ward_board.py, test_chart.py
```

Engines (`terms.py`, `safety.py`) are pure apart from the lookup tables and settings. Services gather data and return **frozen dataclasses**. Views stay thin.

## 3. Data flow: ward board

```
GET /clinical/wards/?ward=<id>          (HX-Request → _ward_board.html fragment)
  └─ build_board(ward, shows_clinical=can_see_clinical(user))
       1. active admissions hospital-wide (discharged_at IS NULL), select_related patient, bed__ward, doctor
       2. O(n²) look_alike() over active admissions   (n ≈ 60 inpatients → ~1,800 comparisons, milliseconds)
       3. identity_flags(ids)  → pending reviews / 'not sure' per patient   (1 query + prefetch)
       4. linked_counts(ids)   → other records sharing the person key        (2 queries)
       5. per admission: alerts (other patient summary), SafetyFactors → safety_score()
       6. all beds on the ward (empty beds kept), same-ward pairs deduplicated
       7. on_shift(ward, now): Shift.start <= now < Shift.end, uncovered shown
```

The query count is constant per request (about 8). There is no N+1.

**Pending review** means a `MatchCandidate` touching the patient, band not `different`, and no `MatchDecision` with `reversed_at IS NULL` (an `Exists` subquery). **Not sure** means the newest active decision is `unsure`. Reversed decisions don't count, which matches Delton's "reversible" rule.

## 4. Data flow: chart

```
GET /clinical/chart/<gnh_id>/
  └─ build_chart(patient)
       0. reload patient with person_link (a cached PersonLink can't point at an old key)
       1. records = linked_records(patient)   (primary first, then by created_at)
       2. Admission, Visit, ClinicalNote, LabOrder (+events prefetch) filtered by patient_id IN records
       3. TimelineEntry per item, each with Source(kind, pk, record_gnh_id)
       4. OpenItems: unsigned notes, ready-without-reviewed results, identity flags
       5. sort by (when, kind rank, pk) descending   (discharge before admission on ties)
       6. group_terms() over lab orders → Tests panel
  └─ audit log: clinical.chart_viewed {records: [...]}
```

`Source.url` reverses `clinical:chart_source` with the kind slugs `admission | visit | note | lab-order`. The source view validates the kind (404 otherwise) and renders the stored fields unchanged.

## 5. Name matching details (`safety.py`)

```
name_tokens(): NFKD → ASCII → casefold → letters only → variant map from identity/data/name_variants.csv
look_alike(a, b):
  identical   sorted(first+last tokens) equal              → reason by spelling/order
  sound_alike (first≈first and last≈last) or swapped      ≈ = equal | metaphone equal & JW ≥ .80 | JW ≥ .94
  similar     token_sort_ratio(all tokens) ≥ threshold
  similarity shown = ratio on the names as written (Mohammed/Mohamed = 96%, not 100%)
```

I chose a ward-local engine rather than `identity.resolver.score_pair()` because:
1. The resolver scores *same person?* (DOB, phone, ID). The ward asks *easy to confuse?*, and two different people with the same name are exactly the danger case.
2. `score_pair()` was still a stub when this was built. The ward board can't depend on it.

Both engines read the same variant CSV, so they agree on spelling variants.

## 6. Settings

`clinical.safety.setting(key)` calls `core.settings_store.get(key)`. That looks up a `Setting` row first, then core `DEFAULTS`. If the key is unknown to core (a `KeyError`), it falls back to `WARD_DEFAULTS`. **Action for Nelson:** add the eight `ward.*` keys to `core.settings_store.DEFAULTS` so they appear with the other assumptions. Nothing breaks before then.

## 7. Security and privacy

- Diagnosis is set to `None` in `BedCard` for non-clinical viewers *in Python*, not just hidden in the template.
- Chart, source and search (including the HTMX fragment) are limited to nurse, doctor and lab. Reception gets 403.
- The look-alike banners carry identity data only (name, ID, age, bed, doctor). That is allowed for reception per the proposal.
- Opening a chart or source record is audited.
- No outbound calls. All assets are local.

## 8. Front-end

- Tailwind utility classes. Page-local CSS in `{% block head %}` only for the stripe patterns, tabular numbers and the reduced-motion-aware pulse (no edits to Nelson's `static/`).
- HTMX: the ward tabs use `hx-get` + `hx-push-url`; chart search uses `hx-trigger="input changed delay:250ms"`. Both fall back to full page loads without JavaScript.
- Lucide icons re-render after swaps through the existing `static/js/app.js`.

## 9. Known limitations

- No patient medication model, so the chart states this instead of listing medicines.
- `ClinicalNote.created_at` is `auto_now_add`. The timeline uses it as the note time; the demo seed back-dates it with a queryset update.
- The base layout's sidebar has a fixed width (Nelson's `base.html`). Below about 700px the page is cramped; the cards themselves reflow.
