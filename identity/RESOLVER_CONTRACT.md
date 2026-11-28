# Resolver contract (identity/resolver.py) — owner: Ian

Plain Python arithmetic. No LLM, no network, deterministic. `score_pair` and `name_similarity` never touch the DB.
Flag, never merge: nothing here edits or deletes a Patient.

```python
from identity.resolver import score_pair, find_candidates, generate_candidates, name_similarity, normalise_phone
from identity.models import Band  # Band.LIKELY "likely" | Band.REVIEW "review" | Band.DIFFERENT "different"
```

| Function | Input | Output |
|---|---|---|
| `score_pair(a, b)` | each a `Patient`, `PersonFields` or `dict` | `MatchResult` |
| `find_candidates(query, limit=5, min_band=Band.REVIEW)` | `Patient` / `PersonFields` / `dict` (unsaved form input OK) | `[(patient, MatchResult), ...]` best first; a Patient never matches itself |
| `generate_candidates(patient=None)` | one Patient, or None = whole table | int rows created/updated in `MatchCandidate` (idempotent; `patient_a` = lower pk) |
| `name_similarity(a, b)` | two name strings (or Patients/dicts) | float 0..1 (Mohammed Ahmed vs Mohamed Ahmed ≈ 0.97) |
| `normalise_phone(raw)` | any Kenyan format | `"2547xxxxxxxx"` / `"2541xxxxxxxx"` or `""` |
| `band_for(score)` | 0-100 | `Band` (thresholds from Setting `resolver.band_likely`=85, `resolver.band_review`=60) |

Dict keys: `first_name, middle_name, last_name` (or one `name` string), `date_of_birth` (date, `YYYY-MM-DD`,
`DD/MM/YYYY` or `YYYY` = year only/estimated), `dob_is_estimated`, `phone`, `national_id`, `sex` (`F`/`M`/`U`).

```python
MatchResult(
    score=100,
    band=Band.LIKELY,
    reasons={  # field -> FieldScore(points, note, max_points); max_points 0 = unknown, left out of the score
        "name": FieldScore(40, "same name, middle initial matches", 40),
        "dob": FieldScore(0, "date of birth missing on one record", 0),
        "phone": FieldScore(15, "same phone", 15),
        "national_id": FieldScore(0, "national ID missing on one record", 0),
        "sex": FieldScore(5, "same sex", 5),
    },
    caps=(),  # plain-words notes when a cap/floor changed the score
)
result.summary  # "same name, middle initial matches, same phone, same sex"
result.band_label  # "Likely same person"
result.reasons_json()  # what is stored in MatchCandidate.reasons: {"phone": {"points": 15, "max_points": 15, "note": "same phone"}, ...}
```

Command: `python manage.py build_match_candidates` (after seeding) fills the review queue.
Accuracy: `identity.accuracy.evaluate()` → JSON-friendly dict; `python manage.py resolver_accuracy`.
Wording for screens: "may already exist as GNH-2026-0142 (86%, same phone), please verify". Never "duplicate" or "care was missed".
