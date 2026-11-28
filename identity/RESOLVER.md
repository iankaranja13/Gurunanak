# The resolver — how Kamilisha spots records that may be the same person

Owner: Ian. Code: `identity/resolver.py`. Contract for other screens: `identity/RESOLVER_CONTRACT.md`.

## What it does
When reception registers someone, and when the review queue is built, the resolver compares two patient records and
gives a score from 0 to 100 with reasons in plain words ("same phone", "name order swapped"). It **flags, it never
merges**: records are never edited or deleted, and staff decide every case (Link / Keep separate / Not sure).
Links are stored separately in `PersonLink`.

It is plain arithmetic in Python. No AI model, no internet, the same answer every time. Comparing two records never
reads or writes the database.

## How a score is built
| Field | Max points | Full points | Partial / zero |
|---|---|---|---|
| Name | 40 | same name, spelling variant (Otieno/Otiyeno), order swapped, middle initial | below 60% similar = 0; possible married-name change = half |
| National ID | 20 | same ID | one character different = half; different = 0 **and the band is capped at needs review** |
| Date of birth | 20 | same date | day/month swapped = half; same year = quarter; estimated/placeholder dates are worth at most 8 |
| Phone | 15 | same number in any format | a number on 3+ records (family phone) is worth at most 5 |
| Sex | 5 | same | different = minus 5 |

**Missing means unknown, not different.** A field missing on either record is left out completely:
score = points earned ÷ points available × 100.

**Caps and floors** (each one is shown on screen when it applies):
- Name alone (or name + estimated birth year + sex) can never reach *likely same*. That needs a matching national ID,
  phone or exact real birth date.
- Different national IDs: *needs review* at most.
- Same national ID: at least *likely same*, unless the names are very different, then *needs review*.

## Bands (Setting table, editable by admin)
| Band | Score | Meaning on screen |
|---|---|---|
| Likely same person | ≥ 85 (`resolver.band_likely`) | "may already exist, please verify"; registering anyway needs a tick and a reason |
| Needs review | 60–84 (`resolver.band_review`) | shown as a possible match; goes to the review queue |
| Different people | < 60 | not shown |

## Names
- Lower-cased; accents, punctuation and titles (Mr, Mrs, Dr, Pastor…) removed. Word order doesn't matter.
- Middle names are optional; an initial ("Mary W. Kamau") matches the full name ("Mary Wanjiru Kamau").
- Spelling similarity uses Jaro-Winkler (rapidfuzz). Sound-alike codes (jellyfish) give only a small nudge, because
  they were built for English names.
- **The variants file is the authority:** `identity/data/name_variants.csv` (owner: Delton).
  Add one row per spelling: `canonical,variant,note`, e.g. `mohammed,muhammad,`. Lines starting with `#` are ignored.
  To mark two names that must **never** match, add a row with note `distinct`, e.g. `achieng,akinyi,distinct`.
  Built in as different names: Achieng/Akinyi, Atieno/Achieng, Wanjiru/Wanjiku, Njeri/Njoki.
- A name part only earns points if it is the same, a listed variant, a matching initial, or at least 85% similar in
  spelling. Different names that happen to look alike (Erick/Patrick, about 76%) earn nothing. Please have someone who knows the names check the file.
- Same first name + same birth date or phone, but a different surname: "possible married-name change", half the name
  points, never full credit.

## Phones
`0712 345 678`, `712345678`, `+254 712-345-678`, `254712345678`, and `01xx` numbers are all read as `2547…`/`2541…`.
Anything else is treated as unknown, never as a mismatch.

## Accuracy
`python manage.py resolver_accuracy` (or `identity.accuracy.evaluate()` for the accuracy page) compares the
resolver with the planted duplicates written by the seed (`identity/data/planted_duplicates.csv`). It reports precision,
recall and F1 two ways: **strict** (only *likely same* counts) and **lenient** (*needs review* or above), plus a fixed
hold-out of 1 in 5 planted pairs that was never looked at while setting the rules, and every miss and false alarm with
its reasons. The thresholds were **not** tuned to make these numbers look good.

**Results on the demo seed (120 patients, 25 planted duplicates, 6 held out):**

| View | Precision | Recall | Hold-out recall |
|---|---|---|---|
| Strict (likely same only) | 1.00 | 1.00 (25/25) | 6/6 |
| Lenient (needs review or above) | 1.00 | 1.00 (25/25) | 6/6 |

Read these honestly:
- The seed and the resolver were written by the same team from the same rules, so the planted mistakes are the kinds
  the resolver was built to catch. Real registration errors will be messier; expect lower numbers on real data.
- One rule was changed after looking at the seed results. The first run had 2 false alarms in the lenient view
  ("Erick Ochieng" vs "Patrick Ochieng"). The cause was a bug: different names that look alike still earned name
  points. The fix (the 85% rule above) changed no weights or bands. Before the fix: strict 1.00 / 1.00,
  lenient precision 0.93.

## Assumptions (all editable in one place: `ASSUMPTIONS` in `identity/resolver.py`; bands in Settings)
- The weights (name 40, ID 20, birth date 20, phone 15, sex 5) are a reasoned starting point, not measured.
- 1 January dates, 1900-era dates and dates marked "estimated" are placeholders.
- A phone on 3 or more records is a shared family phone.
- Bands 85 / 60.
- 3-letter name prefixes, phone, national ID and exact birth date are used to pick which records to compare. Two
  records that share none of these are never compared.

## Known limits
- Pairs that share nothing above (e.g. new phone, no ID, nickname instead of name) are missed.
- Nicknames and baptismal vs. traditional names (e.g. "Wanjiru" vs "Shiru") are only caught if added to the variants file.
- A married-name change with no matching birth date or phone usually scores *different*.
- A distinct name can still partly match another name part, e.g. "Atieno Ochieng" vs "Achieng Ochieng" (Achieng ≈
  Ochieng) can reach *needs review*. Staff decide.
- Twins with the same phone and surname can reach *likely same*: that's why staff decide, and why the warning says "please verify".

## Data Protection Act 2019 note (for the README)
The resolver uses only identity fields (name, birth date, sex, phone, national ID); it never reads diagnoses or
results. Reception sees only patient ID, name, birth year, sex and the last 3 digits of the phone in match
lists. Every registration choice and review decision is recorded in the audit log. Data stays on the hospital's own
network, and the demo uses synthetic people only.

## Demo moment
1. Log in as `reception`, open **Register patient**.
2. Type `Mary W.` / `Kamau` and the phone in a different format from the stored one.
   The seed stores her phone as `0722 431 908`; type it as `+254 722-431-908`.
3. Before anything is saved, the panel shows: **"Mary Wanjiru Kamau may already exist as GNH-2026-0097, 100% · same
   name, middle initial matches, same phone, same sex"** (phone shown only as …908) with *Open existing record* /
   *please verify*.
4. Press *Register as new patient*: it is refused until you tick "this is a different person" and give a reason;
   either choice lands in the audit log.
(After `make reset`, the seed prints Mary's ID and phone. They stay the same because the seed is deterministic.)
