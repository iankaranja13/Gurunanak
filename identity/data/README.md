# identity/data

Owner: Delton.

- `name_variants.csv` — spelling variants the resolver treats as the same name.
  One row per variant: `canonical,variant,note`. Lower case. Lines starting with `#` are ignored.
  Achieng and Akinyi are different names; never list them. Have someone who knows the names check every row.
- `planted_duplicates.csv` — written by `manage.py seed_demo`. The known answers the accuracy page scores against.
  Columns: `gnh_id_a,gnh_id_b,what_changed`. Every row is one real person registered twice;
  `what_changed` says how the second record differs (e.g. `spelling variant Otieno/Otiyeno`).
  Pairs that are *not* listed are different people — including the deliberate look-alikes
  (the two Ahmeds on Ward B, two John Kamaus, Brian Otieno/Otiyeno, sisters Achieng and Akinyi on one phone).
  Mary Wanjiru Kamau (phone 0712 345 678) is an original with no planted copy: she is the registration demo.
  Read it with:

  ```python
  import csv
  from pathlib import Path

  rows = csv.DictReader((Path("identity/data/planted_duplicates.csv")).open())
  true_pairs = {frozenset((r["gnh_id_a"], r["gnh_id_b"])) for r in rows}
  ```
