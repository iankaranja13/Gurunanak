# Test plan: ward board and patient chart

Run: `python manage.py test clinical` (Windows: `.venv\Scripts\python manage.py test clinical`).
Result at hand-off: **61 tests in the whole suite, all passing** (50 new in `clinical/tests/`). After merging `main` (Delton's seed, review queue, visit notes): **86 tests, all passing**.

Checked against Delton's 120-patient seed: exactly the 3 planted same-ward pairs alert, with 0 false positives. Linking Peter Otieno Ouma / Peter Otiyeno Ouma through `identity.review.decide()` makes the chart show "Full Blood Count ×2, as FBC, CBC".

## Automated tests

### `test_safety.py`: look-alike engine and score
| Test | Verifies |
|---|---|
| `test_mohammed_and_mohamed_ahmed_are_the_same_name` | Mohammed/Mohamed Ahmed → IDENTICAL, "Same name, different spelling", similarity 90–99 |
| `test_names_in_a_different_order_are_caught` | Ahmed Mohammed vs Mohammed Ahmed |
| `test_sound_alike_names` | Fatuma/Fatma Hassan → SOUND_ALIKE |
| `test_achieng_and_akinyi_are_different_names` | Proposal rule: never flagged |
| `test_short_names_that_only_share_consonants_do_not_alert` | John/Jane Kamau not flagged |
| `test_unrelated_names_do_not_alert` | No false positives |
| `test_variants_come_from_the_data_file` | CSV-driven variants |
| `test_bands_follow_the_points` | Green, Amber and Red labels and thresholds |
| `test_every_point_is_explained` | Total, ordering and plain-English explanation |
| `test_thresholds_are_settings_not_code` | A `Setting` row changes the band |

### `test_terms.py`: alias engine
| Test | Verifies |
|---|---|
| `test_case_spaces_and_punctuation` | `F.B.C` → `fbc` |
| `test_cbc_fbc_and_full_haemogram_all_show_as_full_blood_count` | Alias conversion; the original is kept |
| `test_standard_name_and_code_are_recognised` | Code and full-name lookup |
| `test_unmatched_names_come_back_unchanged` | Nothing guessed |
| `test_other_languages_fall_back_to_english_aliases` | Kiswahili alias and English fallback |
| `test_a_new_alias_needs_a_data_change_only` | Adding a row is enough |
| `test_index_is_reusable_for_many_lookups` | Zero queries after `TermIndex.load()` |
| `test_original_is_shown_only_when_it_differs` | Display rule |
| `test_cbc_and_fbc_group_as_one_test` | Grouping |

### `test_ward_board.py`: board and permissions
| Test | Verifies |
|---|---|
| `test_both_ahmeds_carry_an_alert_naming_the_other` | **Done criterion**: both cards, the other patient's ID, bed, doctor and age |
| `test_ahmeds_score_red_and_others_green` | Safety score on the board |
| `test_empty_beds_are_listed` | Bed completeness |
| `test_ward_tab_shows_alert_count` | Tab badges |
| `test_look_alike_on_another_ward_is_amber_not_red` | Cross-ward rule |
| `test_discharged_patients_leave_the_board` | Active admissions only |
| `test_pending_review_and_unsure_decision_raise_the_score` | Identity flags, including resolution by a later decision |
| `test_different_band_candidates_are_not_flags` | Band filter |
| `test_diagnosis_is_never_loaded_for_non_clinical_viewers` | Server-side redaction |
| `test_staff_on_shift_now_including_uncovered` | Shift window and uncovered shifts |
| `test_banner_on_both_cards_for_every_role` | All 7 roles see exactly 2 card banners plus the board banner |
| `test_reception_never_sees_diagnoses_in_page_or_fragment` | Full page **and** HTMX fragment; no chart links |
| `test_non_clinical_roles_see_no_diagnosis` | Pharmacist, supervisor, admin |
| `test_clinical_roles_see_diagnosis_and_chart_link` | Clinical view |
| `test_htmx_returns_the_fragment_only` | HTMX convention |
| `test_unknown_ward_is_404` / `test_board_without_wards_still_renders` / `test_age_wording` | Edge cases |

### `test_chart.py`: aggregation, provenance, open items
| Test | Verifies |
|---|---|
| `test_chart_covers_both_linked_records_and_nothing_else` | Linked aggregation; no data from unrelated patients; same chart from either record |
| `test_cbc_fbc_and_full_haemogram_show_as_one_test` | **Done criterion** |
| `test_timeline_is_newest_first` | Ordering |
| `test_every_entry_has_a_working_source_link` | Every source URL returns 200; labels like "Lab order #N" |
| `test_open_items_are_listed_not_resolved` | Ready-not-reviewed and draft note flagged; reviewed items not flagged; nothing mutated |
| `test_result_text_alone_does_not_count_as_reviewed` | Never infer completion |
| `test_unreviewed_duplicate_is_an_open_item` | Unresolved links |
| `test_chart_page_shows_standard_names_originals_and_please_verify` | Rendered wording; never "care was missed" |
| `test_opening_a_chart_is_audited` | Audit entry |
| `test_source_page_shows_the_record_as_typed` / `test_unknown_source_kind_is_404` | Source page |
| `test_chart_screens_are_clinical_only` | All 7 roles × 4 URLs: 200 for nurse, doctor and lab, 403 for the rest |
| `test_search_by_name_id_and_phone` | Search, including `0711 222 333` → `254711222333` |

The existing `clinical/tests/test_smoke.py` still passes for `ward_board` and `chart_search`.

## Manual QA checklist (done for hand-off)

- [x] 1440px: board banner, red cards, amber card, free-bed strip, shift panel (`screenshots/01`, `02`)
- [x] 900px tablet: cards reflow, names don't wrap letter by letter (`03`)
- [x] Chart: linked-record chips, open items, timeline, tests panel (`04`)
- [x] Search and source record pages (`05`, `06`)
- [x] Ward tab switching through HTMX updates the URL; the back button works
- [x] "Why this score" opens with the keyboard (Enter/Space on `<summary>`)
- [x] Alerts readable in greyscale (stripes, icons and words, not colour alone)

## Not covered (risks)

- No browser-automated a11y audit (axe). Recommend one pass before the pilot.
- Look-alike precision and recall on a large real-name list hasn't been measured; the demo has 3 positive and 2 negative planted pairs.
