# Simulator v2 report: integrated verification (unit T12)

Feature: simulator v2 (new face set, profile view, tuning rounds, all-faces-yes pass line). Spec: `docs/simulator-v2-spec.md`. Plan: `docs/simulator-v2-plan.json`. Date of this check: 2026-11-19.

This report says what was built and checked, how, and what still waits for you (the owner). It is about software checks only. Nothing here is medical advice.

## 1. In short

- The suite runs 493 tests: 489 pass, 3 are skipped, and 1 fails. The one failure is `test_viewer_v2_static.ViewerV2StaticTest.test_tuning_page_replaces_practice`. It fails only because `sim/viewer/practice.html` still exists. A repo hook blocks agents from deleting files, so you need to delete it by hand (section 14, step 1). Nothing references the file. Once it is gone the suite should be fully green.
- The profile check limit is now measured. With the local MediaPipe detector, the three profiles measured 0.731 (face-02), 0.755 (face-05) and 0.731 (face-06). `profile_limit_frac` stays at 0.6, but it is now a measured value with a recorded margin instead of a draft (section 4).
- On the three real faces, all 15 face x change pairs are in bounds in both views (section 4.4).
- New screenshots were taken from a fresh fictional fixture at 1280 and 375 px: 20 files named `sim/data/screens/v2_final_*.png` (section 5).
- No image, rating, log, model or `.env` file is staged or untracked outside ignored folders (section 3).
- Nothing is committed. No AI model was run, nothing was downloaded, and no paid API was called.

## 2. Tests

| Check | Command | Result |
|---|---|---|
| Baseline at the start of T12 | `.venv/bin/python -W ignore -m unittest discover -s sim/tests` | `Ran 493 tests in 128.230s` / `FAILED (failures=1, skipped=3)`; the only failure is `test_tuning_page_replaces_practice` (practice.html still present) |
| After setting the profile limit note | same | `Ran 493 tests in 127.358s` / `FAILED (failures=1, skipped=3)`; the same single failure |

The suite started at 281 tests (OK, 3 skipped) before T1. No test hard-codes `profile_limit_frac`. `test_face_input_views.py` reads it from the settings, and `test_config_v2.Settings.test_v2_settings` only checks that it lies in (0, 1] and that its note mentions T12.

## 3. Git safety

| Check | Result |
|---|---|
| `git status --porcelain -uall` (59 paths) against the hook patterns (png/jpg/jpeg/webp/heic/gif, safetensors/gguf/ckpt/pt/bin/task, `*.log`, `.env*`, `ratings*.json`, `logs/`, `conversations/`, `uploads/`, `photos/`, `faces/`) | 0 matches |
| `git diff --cached --name-only` | nothing staged |
| `git check-ignore -v sim/data/screens/v2_final_summary_1280.png` | ignored by `.gitignore:25:sim/data/` |
| Files under `sim/data/` newer than the T12 start, other than `sim/data/screens/` | none (the 20 new files are all screenshots) |
| mtimes of `sim/data/faces/*` before and after the measurement | unchanged |

Untracked files are the 11 new test files, `sim/viewer/tuning.html` and `web/src/ViewSwitcher.jsx`. They are all source files.

## 4. Profile check limit on the three real profiles (story 10)

### 4.1 How it was measured

- A throwaway script in the scratchpad used the real local detector (`face_input.make_mediapipe_detector`, model `sim/models/mediapipe/face_landmarker.task`, no network).
- Each image was read only, then normalised exactly as intake does it (`face_input.square_image`: centre square, then 1024 x 1024). Then `face_input.check_landmarks` was called with the current settings. Nothing was written. Intake was not run.
- Profiles: `face_input.profile_offset_frac` (signed nose-tip offset / span of all 478 landmarks). Fronts: `frontal_offset_frac_W` (|offset| / W with W = |x454 - x234|).
- Cost of the run: 1.1 s wall time for six images, peak RSS 197 MB. Swap was 41.62 MB used before and after (growth 0 MB). vm_stat swapouts were 20536 before and after.

### 4.2 Measured values

| Face | Front offset / W | Front check | Profile offset / span | Profile check (limit 0.6) | x234 / x454 / nose x on the profile | Profile span W | Front W |
|---|---|---|---|---|---|---|---|
| face-02 | 0.64% | ok | **0.731** | ok | 451 / 614 / 772 | 327 px | 419 px |
| face-05 | 0.59% | ok | **0.755** | ok | 429 / 588 / 771 | 348 px | 452 px |
| face-06 | 0.74% | ok | **0.731** | ok | 446 / 627 / 793 | 352 px | 439 px |

Each image had exactly one face. All three fronts are well under the 3% frontal limit.

To check that the limit still rejects a three-quarter view, the same detector also read, read only, the two older face-02 tries in `sim/data/faces/side-test/` (AI-generated sample faces):
- `face-02-45.webp` (three-quarter): **0.267**, which is not_profile at 0.6.
- `face-02-90.webp` (an earlier profile try): **0.686**, which passes.
- `face-02-90-v2.webp`: 0.734 (the same picture as face-02-90.png).

### 4.3 The chosen limit and its margin

- `profile_limit_frac` = **0.6** (the value is unchanged, but it is now measured).
- Margin: about 0.13 (about 18%) below the smallest measured profile (0.731). This follows the frontal limit's note. That note sets the limit about twice the worst measured value, to leave room for a regenerated image. For a lower bound, a margin of 0.13 still accepts a slightly less turned profile (the earlier 0.686 try passes). It rejects a three-quarter view by a wide margin (0.267). A limit closer to 0.73 would reject regenerated profiles that look fine.
- The note `_profile_limit_note` in `sim/simulator_config.json` now gives the three values, the date 2026-11-19, the margin and the two side-test values. No other line of that file changed.

### 4.4 Regions on the real faces (information only, nothing written)

`regions.check_face_views` with the current settings (`profile_widen_frac_of_W` 0.06) gave `ok` for every face x change in both views:

| Change | face-02 front / profile area % | face-05 | face-06 | Bounds front / profile |
|---|---|---|---|---|
| P-01 crease | 1.07 / 0.53 | 1.13 / 0.57 | 1.06 / 0.56 | 0.3-1.8 / 0.1-1.0 |
| P-03 lips | 0.50 / 0.24 | 0.45 / 0.25 | 0.46 / 0.23 | 0.2-1.3 / 0.1-1.0 |
| P-06 nose bridge | 0.23 / 0.24 | 0.24 / 0.25 | **0.22** / 0.24 | 0.2-1.5 / 0.1-1.2 |
| P-07 jaw | 2.73 / 1.55 | 3.21 / 1.78 | 3.05 / 1.80 | 0.8-5.0 / 0.4-4.0 |
| P-08 skin | 5.20 / 3.41 | 5.92 / 3.77 | 5.49 / 3.78 | 2.0-15.0 / 1.0-10.0 |

P-06 on the front of face-06 (0.217%) is close to its 0.2% minimum. It still passes. Watch it if face-06 is regenerated.

Two findings about the T3 profile width choice:
- On these profiles, landmarks 234 and 454 do **not** nearly overlap (they are 159-181 px apart). The T3 reason for using the full landmark span is therefore not quite right. The span is still well defined and stable (327-352 px), so the definition works, but the `_profile_W_note` text is inaccurate. Only `profile_limit_frac` and its note were in scope, so that note was left as it is.
- Whether the profile region landmark lists actually sit on the visible side and the silhouette is only visible on overlays. That stays with you (sections 11 and 14).

## 5. Screenshots

All of these are in `sim/data/screens/` (git-ignored) and use fictional fixture data (`python -m simulator.fixture <tmp> --scenario full`), never a sample face. Setup: backend `serve --review --port 8795` on the fixture root, plus the Vite dev server on port 5195 with `SIM_BACKEND_PORT=8795`. Both were stopped afterwards. The browser tool returns 1280 px views scaled to 800 px wide, so the saved 1280 files are 800 x 562 images of a 1280 x 900 viewport. The 375 files are 750 x 1624 (2x).

### 5.1 T12 final set (20 files)

| AC | File | What it shows |
|---|---|---|
| S1 tuning | `v2_final_review_tuning_1280_profile_blink_zoom3.png` | Round bar with 조정 라운드, front and profile panels side by side, profile Compare at opacity 50% with Blink on and zoom 3x, labels on both |
| S1 tuning | `v2_final_review_tuning_1280_hint_rating_note_saved.png` | Question, new two-view hint (`rating.hint_views`), answer 아니오 with a note, "saved" line |
| S1 tuning | `v2_final_review_tuning_1280_rating_note_after_reload.png` | After a reload: the saved answer and note come back (the ratings file was checked too: round tuning, changes 1) |
| S1 tuning | `v2_final_review_tuning_375_profile_blink_zoom3_hint_note.png` | 375 px: profile panel at 3x with Blink, hint, saved answer and note |
| S1 final | `v2_final_review_final_1280_profile_blink_zoom3.png` | 최종 라운드, both views, profile at opacity 50%, Blink, 3x |
| S1 final | `v2_final_review_final_1280_rating_note_after_reload.png` | Final-round answer 예 with a note, shown again after a reload |
| S1 final | `v2_final_review_final_375_round_name.png` | 375 px: round name and progress (19/19), front panel |
| S2 | `v2_final_tuning_results_1280.png` | Tuning results: cell, method, front and profile prompts, latest answer, note, both views |
| S2 | `v2_final_tuning_results_1280_new_answer_and_note.png` | The answer and note just given in the tuning round show on P-01.FLUX2K4 |
| S2 | `v2_final_tuning_results_375.png` | 375 px tuning results |
| Summary | `v2_final_summary_1280.png` | 최종 라운드, pass line "all tried faces yes", tuning face face-05 and its note, chosen methods with yes/tried, full table |
| Summary | `v2_final_summary_375.png` | 375 px summary; tables scroll inside their box, the page does not scroll sideways |
| S3 | `v2_final_tab_1280_front_default_nose.png` | 코 성형 on face-02: 정면 selected by default, outline and slider |
| S3 | `v2_final_tab_1280_profile_same_treatment_nose.png` | Same treatment after 측면: profile outline, profile illustration, slider back at 50 |
| S3 | `v2_final_tab_1280_profile_kept_after_treatment_change.png` | 입술 필러 picked: 측면 is still selected |
| S3 | `v2_final_tab_1280_does_not_fit_profile.png` | 안면윤곽 does_not_fit with its neutral reason while 측면 is selected |
| S3 | `v2_final_tab_375_front_default_nose.png` | 375 px, 정면 default |
| S3 | `v2_final_tab_375_profile_illustration_label.png` | 375 px profile illustration with the slider and the "AI-generated illustration, not a prediction" label |
| S3 | `v2_final_tab_375_profile_kept_after_treatment_change.png` | 375 px, view kept after the treatment change, profile outline on the lips |
| S3 | `v2_final_tab_375_does_not_fit_profile.png` | 375 px does_not_fit reason in the profile view, adult check and neutral note visible |

Checks done in the page while shooting: no method name, seed or prompt text on the review page (searched for FLUX, QWEN, method, seed). `scrollWidth` was 375 at 375 px on every page. The view buttons' `aria-pressed` matched the screenshots.

### 5.2 Earlier units' screenshots (kept)

- T10 (`v2_review_*`): `v2_review_tuning_1280_profile_zoom3_blink.png`, `v2_review_tuning_1280_rating_note_after_reload.png`, `v2_review_tuning_375_profile_zoom3_blink.png`, `v2_review_tuning_375_rating_note.png`, `v2_review_tuning_375_top.png`, `v2_review_final_1280_profile_side_by_side.png`, `v2_review_final_1280_profile_zoom3_blink.png`, `v2_review_tuning_results_1280.png`, `v2_review_tuning_results_375.png`, `v2_review_summary_1280_incomplete.png`, `v2_review_summary_375_incomplete.png`, `v2_review_summary_375_top.png`.
- T11 (`v2_tab_*`): `v2_tab_1280_front_default.png`, `v2_tab_1280_profile_same_treatment.png`, `v2_tab_1280_profile_kept_after_treatment_change.png`, `v2_tab_1280_does_not_fit_profile.png`, `v2_tab_375_gate_and_note.png`, `v2_tab_375_profile_buttons.png`, `v2_tab_375_profile_label.png`.
- Also present from the spec session: `v2_faces_check.png`.

Side-by-side mode in the review viewer was shot by T10 (`v2_review_final_1280_profile_side_by_side.png`), not again in T12.

## 6. Units

| Unit | Result files | What the critic verified | Result |
|---|---|---|---|
| T1 config and strings | `visible_changes.json`, `cells.json`, `methods.json`, `simulator_config.json`, `strings.json`, `simulator/config.py`, `tests/sim_support.py`, `tests/test_config_v2.py` | Only allowed files changed (sim_support append-only); 320 tests OK; 30 broken profile_region cases raise ConfigError; only B2 cells dropped; front prompts byte-equal to d10f85d; profile_warp for P-03/06/07; settings and 27 new ko/en keys, no need/필요/추천 | PASS |
| T2 two-view registry | `face_registry.json`, `simulator/registry.py`, `commands.py`, `fixture.py`, `measure.py`, `runner.py`, `tests/test_registry_v2.py` + listed test edits | 330 OK; AC-A1 rejections with the field named; template = face-02/05/06 with the template prompts verbatim; register records and guards both hashes; sim/data untouched; every test hunk listed or owner-approved | PASS |
| T3 face input per view | `paths.py`, `face_input.py`, `regions.py`, `trait_sheet.py`, `commands.py`, `fixture.py`, `tests/test_face_input_views.py` | 359 OK; AC-A2 on own stubs; AC-A3 two 1024 inputs per face; AC-A4 widened union past the local silhouette; AC-A5 profile-only out of bounds isolated; lookup by view; nothing written | PASS |
| T4 methods on profiles | `methods/base.py`, `method_a.py`, `fake.py`, `tests/test_methods_profile.py` (`compose.py` unchanged) | 374 OK; AC-A13 zero pixels changed beyond D on 5 stub variants, warps move the right way; AC-A14 incl. ring cut by the image edge; profile mask = view_mask; FakeDriftOnView only on profile; no model modules loaded | PASS |
| T5 cells, manifest, runner | `cells.py`, `manifest.py`, `runner.py`, `commands.py`, `tests/test_runner_v2.py` + test edits | 401 run, 13 red-window failures all in test_backend.py; AC-A7..A12 and A15 on own fake scenarios; labels in both views; v1 manifest rejected; test_runner.py edits are pure format adaptations | PASS |
| T6 measure | `measure.py`, `worker.py`, `tests/test_measure_views.py` + test edits | 423 run, only the 13 red-window failures; measure on settings.tuning_face, front then profile in one worker session with per-view seconds, memory and swap; slow view alone gives run_locally false; carried fixes (AI runners inherit the view-aware mask; worker carries view) | PASS |
| T7 ratings, summary | `ratings.py`, `summary.py`, `tests/test_pass_line_v2.py` + test edits | **2 critic passes**: the first was FAIL because a P-06 assertion had been removed; it was restored byte-identical and the second pass was PASS. AC-B3 full table; AC-B4; AC-B5; AC-B2 16 bad inputs leave bytes unchanged; format-1 refused; seed per round | PASS |
| T8 backend, fixture | `backend.py`, `fixture.py`, `manifest.py`/`ratings.py` (shim removal), `tests/test_backend_v2.py` + test edits | Suite green 467 OK (red window closed); AC-B1 19 final / 5 tuning items, blind, stable; AC-B2 23 bad requests; AC-B6; AC-B7 no method/prompt/round/seed; AC-B8; AC-B9 54 keys; AC-B10; loopback only, Host check, path traversal 404; legacy shims removed | PASS |
| T9 commands | `commands.py`, `__main__.py`, `COMMANDS.md`, `tests/test_commands_v2.py` + test edits | 480 OK; help lists exactly 7 commands; practice rejected; FullRunTest drives register to summary through the CLI and real uvicorn; COMMANDS.md in spec order with a safe step 0 | PASS |
| T10 review viewer | `viewer/review.html`, `tuning.html`, `summary.html`, `viewer.js`, `viewer.css`, `tests/test_viewer_v2_static.py`, screenshots | 487 run, only failure = practice.html awaiting owner deletion; browser: round names, two panels, opacity 50 / Blink 250 ms / 3x / side-by-side, hint, save and reload, no method text; tuning and summary pages; 375 px no sideways scroll | PASS |
| T11 simulator tab | `web/src/*` (incl. new `ViewSwitcher.jsx`), `tests/test_web_v2_static.py`, screenshots | test_web_static unchanged and passing; 정면 default, 측면 swaps all three images, slider resets to 50, view kept across treatments, reasons in both views, face change resets to 정면; no effect hooks, no Hangul, no external URLs; build ok; blob leaks and 5 race cases checked | PASS |
| T12 integrated check | `docs/simulator-v2-report.md`, `simulator_config.json` (`_profile_limit_note` only), `sim/data/screens/v2_final_*` | (this report) | pending critic |

## 7. User stories 1 to 75

"Screen" means a file in section 5. "Manual" means a check only you can do (section 14). Test names are `file Class.test` with `test_` files shortened.

| # | Story (short) | Unit | Test / screen |
|---|---|---|---|
| 1 | Exactly three rated faces | T2 | registry_v2 CommittedTemplateTest.test_exactly_three_faces_two_views_unset |
| 2 | Old faces leave the registry, files stay | T2 | registry_v2 CommittedTemplateTest.test_old_faces_left_the_registry, RegisterTest.test_sample_face_images_untouched |
| 3 | Per-view hash, prompt, follow-ups, date | T2 | registry_v2 RejectTest.test_view_fields_checked, test_valid_two_view_registry |
| 4 | register records both hashes | T2 | registry_v2 RegisterTest.test_records_both_views, test_changed_view_of_approved_face_is_refused |
| 5 | Approved only with both views | T2 | registry_v2 RejectTest.test_ac_a1_approved_with_only_front_view |
| 6 | Profile prompt = template + front file | T2 | registry_v2 RejectTest.test_made_from_must_be_the_front_file, CommittedTemplateTest.test_prompts_are_the_template_text_verbatim |
| 7 | intake makes one input per view | T3 | face_input_views IntakeViewsTest.test_intake_writes_two_face_inputs_overlays_and_sheet, FaceInputPerViewTest.test_make_both_views |
| 8 | Front checked frontal, profile checked as right-facing side | T3 | face_input_views ViewCheckTest (all 8 tests); real faces: section 4 |
| 9 | not_profile / wrong_direction reasons | T3 | face_input_views ViewCheckTest.test_profile_turned_too_little_is_not_profile, test_mirrored_profile_is_wrong_direction, IntakeRejectViewsTest.test_wrong_direction_profile_is_reported_and_not_written |
| 10 | Profile limit measured and recorded | T12 | Section 4 (real MediaPipe on the three profiles), config_v2 Settings.test_v2_settings |
| 11 | Intake overlays on both views | T3 | face_input_views IntakeViewsTest.test_profile_overlay_shows_widened_region; **Manual**: you check the real overlays |
| 12 | Trait sheet shows both views | T3 | face_input TraitSheetTest.test_sheet_from_approved_face_inputs; face_input_views IntakeViewsTest.test_intake_writes_two_face_inputs_overlays_and_sheet |
| 13 | Fit per face, not per view | T3 | face_input_views IntakeViewsTest.test_fit_is_per_face_not_per_view |
| 14 | Out of bounds in one view marks the pair | T3, T5, T7 | face_input_views TwoViewBoundsTest.test_out_of_bounds_only_in_profile_marks_that_change; runner_v2 BatchTest.test_region_out_of_bounds_in_profile_only_skips_that_change; pass_line_v2 TestProfileOnlyOutOfBounds.test_profile_only_out_of_bounds |
| 15 | Profile region from visible-side landmarks | T1, T3 | config_v2 ProfileRegions.test_every_visible_change_has_profile_region_and_bounds; face_input_views ProfileRegionTest.test_region_for_picks_view; placement on real faces: **Manual** (UNVERIFIED, section 11) |
| 16 | Widened toward the background | T3 | face_input_views ProfileRegionTest.test_widened_toward_right_edge_by_configured_fraction, test_nose_region_extends_past_its_outline, test_clipped_to_image |
| 17 | Profile regions marked draft | T1 | config_v2 ProfileRegions.test_profile_draft_must_be_bool, test_every_visible_change_has_profile_region_and_bounds |
| 18 | Same neutral region wording | T1 | config_v2 ProfileRegions.test_no_need_words_in_region_notes, StringsV2.test_no_forbidden_words_in_reason_region_or_new_keys |
| 19 | Front and profile edit prompt per cell | T1 | config_v2 Cells.test_ai_cells_have_both_prompts_a_cells_none |
| 20 | Both prompts frozen and versioned together | T5 | runner_v2 VersionTest.test_ac_a10_changing_either_prompt_of_frozen_cell_makes_next_version, CommandTest.test_tune_freeze_batch_print_per_view_results |
| 21 | Either prompt change on a frozen cell = new version | T5 | runner_v2 VersionTest.test_ac_a10_changing_either_prompt_of_frozen_cell_makes_next_version; runner FreezeAndPracticeTest.test_ac_a7_new_version_keeps_old_records |
| 22 | Method A front and profile warp | T1, T4 | config_v2 ProfileWarp.test_method_a_has_profile_warp_per_shape_change; methods_profile MethodAProfileTest (4 tests); natural look: UNVERIFIED |
| 23 | Four AI cells back | T1 | config_v2 Cells.test_cells_back_in_list_and_not_dropped |
| 24 | B2 out of every run | T1, T5 | config_v2 Cells.test_b2_dropped_and_nothing_else; runner_v2 TuneTest.test_ac_a8_tune_refuses_frozen_and_dropped_cells, BatchTest.test_ac_a9_batch_refuses_unfrozen_and_dropped |
| 25 | P-06 named Nose bridge higher | T1 | config_v2 StringsV2.test_p06_restored |
| 26 | Every run makes both views | T5, T9 | runner_v2 TuneTest.test_ac_a7_tune_runs_on_tuning_face_in_both_views_and_keeps_old_records, BatchTest.test_ac_a9_one_final_record_per_fitting_face_and_frozen_cell_with_both_views; commands_v2 FullRunTest.test_register_to_summary_through_the_cli |
| 27 | Own seed and own retry per view | T5 | runner_v2 SeedAndFailureTest.test_ac_a11_each_view_has_its_own_seed, test_ac_a11_profile_drift_retries_only_profile_with_next_seed |
| 28 | Either view fails = pair failed | T5 | runner_v2 SeedAndFailureTest.test_ac_a12_profile_failure_fails_the_pair_and_keeps_no_file, test_ac_a12_profile_exception_fails_the_pair, test_ac_a12_front_failure_does_not_run_profile |
| 29 | Colour match and composite on profiles | T4 | methods_profile CompositeProfileTest.test_colour_match_and_composite_keep_outside, test_ring_clipped_by_image_edge_still_works; ring on real background: UNVERIFIED |
| 30 | measure on the tuning face | T6, T9 | measure_views TuningFaceTest.test_measures_tuning_face_in_both_views, test_tuning_face_comes_from_settings_not_code; real models: **Manual** |
| 31 | measure records both views | T6, T9 | measure_views TuningFaceTest.test_measures_tuning_face_in_both_views, JudgeViewsTest (5 tests); commands_v2 MeasureV2Test.test_measure_prints_and_records_both_views_on_tuning_face |
| 32 | tune runs named / all unfrozen cells on face-05 | T5 | runner_v2 TuneTest.test_ac_a7_tune_runs_on_tuning_face_in_both_views_and_keeps_old_records, test_tune_without_cells_runs_every_unfrozen_not_dropped_cell |
| 33 | tune respects fit | T5 | runner_v2 TuneTest.test_ac_a8_tune_skips_cell_that_does_not_fit_tuning_face |
| 34 | tune refuses a frozen cell | T5 | runner_v2 TuneTest.test_ac_a8_tune_refuses_frozen_and_dropped_cells |
| 35 | Tuning record keeps both prompts | T5 | runner_v2 TuneTest.test_ac_a7_tune_runs_on_tuning_face_in_both_views_and_keeps_old_records |
| 36 | Re-run adds a tuning record | T5 | runner_v2 TuneTest.test_ac_a7_..., ManifestV2Test.test_tuning_records_are_appended_final_records_replaced |
| 37 | Tuning items blind and shuffled | T8, T10 | backend_v2 RoundItemsTest.test_ac_b1_items_have_both_views_and_hide_method, test_ac_b1_order_follows_round_seed_and_survives_restart; screen v2_final_review_tuning_* |
| 38 | Viewer shows the round | T10 | viewer_v2_static ViewerV2StaticTest.test_round_bar_and_round_requests; screens v2_final_review_tuning_1280_profile_blink_zoom3, v2_final_review_final_375_round_name |
| 39 | Note box explains the answer | T7, T8, T10 | backend_v2 SaveRatingRoundTest.test_ac_b2_three_answers_with_notes_go_under_their_round; screens *_rating_note_after_reload |
| 40 | Tuning results page | T8, T10 | backend_v2 TuningResultsTest.test_ac_b6_lists_each_tuned_cell_with_method_prompts_answer_and_note; screens v2_final_tuning_results_* |
| 41 | Agent helps with wording, owner alone freezes | T9, T12 | commands_v2 CommandsMdTest.test_tuning_never_counts_and_owner_alone_freezes; commands RunTest.test_freeze_needs_typed_cell_id; turning notes into wording is a **manual** working step with the agent |
| 42 | Tuning ratings never count | T7, T8 | pass_line_v2 TestAcB4TuningNeverCounts.test_adding_tuning_ratings_changes_nothing; backend_v2 SummaryFinalOnlyTest.test_tuning_answers_never_change_the_summary; summary_ratings TestPassLine.test_tuning_records_never_count |
| 43 | Freeze with date | T5 | runner_v2 CommandTest.test_tune_freeze_batch_print_per_view_results; VersionTest.test_ac_a10_... |
| 44 | Batch refuses unfrozen | T5 | runner_v2 BatchTest.test_ac_a9_batch_refuses_unfrozen_and_dropped |
| 45 | Batch on every fitting face incl. face-05, both views | T5 | runner_v2 BatchTest.test_ac_a9_one_final_record_per_fitting_face_and_frozen_cell_with_both_views |
| 46 | Stopped batch resumes | T5 | runner_v2 BatchTest.test_rerun_skips_ok_pairs_and_makes_no_duplicates |
| 47 | Final round blind, shuffled, saved seed | T7, T8 | backend_v2 RoundItemsTest.test_ac_b1_order_follows_round_seed_and_survives_restart, test_ac_b1_round_seed_comes_from_the_file; pass_line_v2 TestRatingsFileV2.test_shuffle_seed_per_round_written_when_first_rated |
| 48 | Final round rates face-05 again | T5 | runner_v2 BatchTest.test_ac_a9_one_final_record_per_fitting_face_and_frozen_cell_with_both_views |
| 49 | One item shows both pairs | T10 | viewer_v2_static ViewerV2StaticTest.test_two_view_panels_with_compare_and_side; screens v2_final_review_* |
| 50 | Compare and Side-by-side per view | T10 | viewer_v2_static test_two_view_panels_with_compare_and_side; viewer_static test_opacity_default_50, test_blink_interval_250; screens *_blink_zoom3, v2_review_final_1280_profile_side_by_side |
| 51 | Two-view hint | T1, T10 | config_v2 StringsV2.test_every_new_key_in_ko_and_en; viewer_static test_keys_found; screen v2_final_review_tuning_1280_hint_rating_note_saved |
| 52 | Latest answer wins | T7, T8 | backend_v2 SaveRatingRoundTest.test_ac_b2_second_save_replaces_and_counts; pass_line_v2 TestRatingsFileV2.test_second_save_replaces_and_counts |
| 53 | Failed view never rated, counts not yes | T7, T8 | backend_v2 RoundItemsTest.test_ac_b1_rounds_never_mix_and_failed_or_old_records_are_left_out; pass_line_v2 TestAcB3Table.test_every_row |
| 54 | Label on every illustration, both views | T5, T10 | runner_v2 LabelsAndIdsTest.test_every_saved_illustration_and_original_has_label_strip_in_both_views; screens |
| 55 | Proven only when every face yes | T7 | pass_line_v2 TestAcB3Table.test_every_row |
| 56 | Not sure / failed / missing block; incomplete | T7 | pass_line_v2 TestAcB3Table.test_every_row, test_tuning_yes_without_final_is_incomplete |
| 57 | Face count 3/3 shown | T7, T8, T10 | backend_v2 SummaryFinalOnlyTest.test_summary_counts_final_only_with_yes_tried_and_tuning_face; viewer_v2_static test_summary_uses_v2_keys; screens v2_final_summary_* |
| 58 | Summary names the tuning face | T7, T8 | pass_line_v2 TestSummaryPage.test_tuning_face_shown; screen v2_final_summary_1280 |
| 59 | Chosen: most faces, then faster | T7 | pass_line_v2 TestAcB5Chosen (5 tests) |
| 60 | Unfrozen and dropped left out | T7 | pass_line_v2 TestSummaryPage.test_never_frozen_and_dropped_left_out |
| 61 | Skin trial at most 1/1 | T7 | pass_line_v2 TestSummaryPage.test_p08_at_most_1_of_1_when_only_face05_fits, TestAcB3Table.test_trial_flag_and_keys |
| 62 | Pick one of three faces | T8, T11 | backend_v2 SimulatorViewsTest.test_ac_b7_face_list_is_exactly_the_three_rated_faces; screens v2_final_tab_* |
| 63 | 정면 / 측면 buttons | T11 | web_v2_static WebViewSwitcherTest.test_view_switcher_exists_with_keys; screens v2_final_tab_*_profile_* |
| 64 | View kept on treatment change | T11 | web_v2_static test_treatment_handler_keeps_view; screens *_profile_kept_after_treatment_change |
| 65 | Outline, original, illustration match the view | T8, T11 | backend_v2 SimulatorViewsTest.test_ac_b7_one_face_treatment_has_both_views, test_profile_outline_uses_the_widened_profile_region; web_v2_static test_treatment_view_uses_chosen_view_links |
| 66 | Slider works the same in both views | T11 | Screen only (v2_final_tab_*_profile_*, slider at 50 after switching; T11 critic dragged it in the browser). No unit test. |
| 67 | does_not_fit with neutral reason, both views | T8, T11 | backend_v2 test_ac_b8_does_not_fit_has_its_reason_in_both_views; screens *_does_not_fit_profile |
| 68 | Only passed illustrations | T8 | backend_v2 test_ac_b8_final_no_or_not_sure_is_no_example_and_never_served |
| 69 | Label on every image, both views | T5, T11 | runner_v2 LabelsAndIdsTest.test_every_saved_illustration_and_original_has_label_strip_in_both_views; screen v2_final_tab_375_profile_illustration_label |
| 70 | Front first | T11 | web_v2_static test_face_handler_resets_view_to_front; screens *_front_default_nose |
| 71 | Adult check and neutral note stay | T11 | web_static tests unchanged and passing; screens v2_final_tab_375_does_not_fit_profile, v2_tab_375_gate_and_note |
| 72 | No method, seed, version, tuning detail in tab responses | T8, T11 | backend_v2 test_ac_b7_no_method_prompt_round_seed_or_practice_in_simulator_responses; web_v2_static test_no_method_prompt_or_round_text |
| 73 | New text in the strings file, ko and en | T1, T10, T11 | config_v2 StringsV2.test_every_new_key_in_ko_and_en; viewer_v2_static test_no_hangul_in_sources; web_static test_no_hangul |
| 74 | Local only, no outbound calls | T8 | backend_v2 LocalOnlyTest.test_backend_imports_no_http_client_and_binds_loopback |
| 75 | Profile files and ratings git-ignored | T8 | backend_v2 LocalOnlyTest.test_ac_b10_ratings_and_view_folders_are_git_ignored; section 3 |

Covered only by a manual check or screen: 66 (screen only), the real-face part of 11 and 15, the real-model part of 30, and the agent-help part of 41.

## 8. Acceptance criteria to test names

All names were taken from the test files with grep.

| AC | Tests |
|---|---|
| A1 | registry_v2 RejectTest.test_ac_a1_practice_role_is_rejected, test_ac_a1_approved_with_only_front_view, test_old_one_view_shape_is_rejected |
| A2 | face_input_views ViewCheckTest.test_front_stub_passes_front_check, test_profile_with_nose_far_right_passes, test_profile_turned_too_little_is_not_profile, test_mirrored_profile_is_wrong_direction, test_frontal_face_given_as_profile_is_not_profile |
| A3 | face_input_views FaceInputPerViewTest.test_make_both_views, IntakeViewsTest.test_intake_writes_two_face_inputs_overlays_and_sheet |
| A4 | face_input_views ProfileRegionTest.test_widened_toward_right_edge_by_configured_fraction, test_nose_region_extends_past_its_outline, test_clipped_to_image |
| A5 | face_input_views TwoViewBoundsTest.test_out_of_bounds_only_in_profile_marks_that_change, IntakeBoundsTest.test_intake_fit_report_marks_profile_out_of_bounds; runner_v2 BatchTest.test_region_out_of_bounds_in_profile_only_skips_that_change; pass_line_v2 TestProfileOnlyOutOfBounds.test_profile_only_out_of_bounds |
| A6 | face_input_views IntakeViewsTest.test_fit_is_per_face_not_per_view; config_strings test_no_forbidden_words_in_new_strings; config_v2 StringsV2.test_no_forbidden_words_in_reason_region_or_new_keys |
| A7 | runner_v2 TuneTest.test_ac_a7_tune_runs_on_tuning_face_in_both_views_and_keeps_old_records |
| A8 | runner_v2 TuneTest.test_ac_a8_tune_refuses_frozen_and_dropped_cells, test_ac_a8_tune_skips_cell_that_does_not_fit_tuning_face |
| A9 | runner_v2 BatchTest.test_ac_a9_batch_refuses_unfrozen_and_dropped, test_ac_a9_one_final_record_per_fitting_face_and_frozen_cell_with_both_views |
| A10 | runner_v2 VersionTest.test_ac_a10_changing_either_prompt_of_frozen_cell_makes_next_version; runner FreezeAndPracticeTest.test_ac_a7_new_version_keeps_old_records |
| A11 | runner_v2 SeedAndFailureTest.test_ac_a11_each_view_has_its_own_seed, test_ac_a11_profile_drift_retries_only_profile_with_next_seed; methods_profile FakeDriftOnViewTest.test_profile_drift_only_on_profile |
| A12 | runner_v2 SeedAndFailureTest.test_ac_a12_profile_failure_fails_the_pair_and_keeps_no_file, test_ac_a12_profile_exception_fails_the_pair, test_ac_a12_front_failure_does_not_run_profile |
| A13 | methods_profile MethodAProfileTest.test_profile_warps_stay_inside_dilated_region, test_profile_warp_directions |
| A14 | methods_profile CompositeProfileTest.test_colour_match_and_composite_keep_outside, test_ring_clipped_by_image_edge_still_works |
| A15 | runner_v2 LabelsAndIdsTest.test_ac_a15_ids_hide_method_version_seed_and_view_across_200_ids |
| A16 | measure_views TuningFaceTest.test_measures_tuning_face_in_both_views; commands_v2 MeasureV2Test.test_measure_prints_and_records_both_views_on_tuning_face; commands MeasureCommandTest.test_measure_on_tuning_face_records_both_views |
| B1 | backend_v2 RoundItemsTest.test_ac_b1_items_have_both_views_and_hide_method, test_ac_b1_rounds_never_mix_and_failed_or_old_records_are_left_out, test_ac_b1_order_follows_round_seed_and_survives_restart, test_ac_b1_round_seed_comes_from_the_file; backend BlindItemsTest.test_ac_b1_blind_items_hide_method_and_follow_saved_seed, test_ac_b1_order_survives_restart_after_first_save_and_follows_file_seed |
| B2 | backend_v2 SaveRatingRoundTest.test_ac_b2_three_answers_with_notes_go_under_their_round, test_ac_b2_other_answers_wrong_round_and_bad_ids_change_nothing, test_ac_b2_second_save_replaces_and_counts; backend SaveRatingTest (3 test_ac_b2_* tests); pass_line_v2 TestRatingsFileV2.test_bad_input_leaves_file_byte_for_byte |
| B3 | pass_line_v2 TestAcB3Table.test_every_row, test_tuning_yes_without_final_is_incomplete; summary_ratings TestPassLine.test_ac_b3_table; backend SummaryTest.test_ac_b3_rows_match_pass_line_table |
| B4 | pass_line_v2 TestAcB4TuningNeverCounts.test_adding_tuning_ratings_changes_nothing; backend_v2 SummaryFinalOnlyTest.test_tuning_answers_never_change_the_summary; summary_ratings TestPassLine.test_tuning_records_never_count |
| B5 | pass_line_v2 TestAcB5Chosen.test_more_faces_tried_wins, test_faster_front_plus_profile_wins, test_no_proven_cell_no_chosen; summary_ratings TestChosenMethod.test_ac_b4_rules; backend SummaryTest.test_ac_b4_chosen_method_per_visible_change |
| B6 | backend_v2 TuningResultsTest.test_ac_b6_lists_each_tuned_cell_with_method_prompts_answer_and_note, test_ac_b6_not_available_outside_review_mode; backend ReviewModeTest.test_ac_b7_tuning_results_include_method_and_edit_prompts |
| B7 | backend_v2 SimulatorViewsTest.test_ac_b7_face_list_is_exactly_the_three_rated_faces, test_ac_b7_one_face_treatment_has_both_views, test_ac_b7_no_method_prompt_round_seed_or_practice_in_simulator_responses |
| B8 | backend_v2 SimulatorViewsTest.test_ac_b8_final_no_or_not_sure_is_no_example_and_never_served, test_ac_b8_does_not_fit_has_its_reason_in_both_views |
| B9 | backend_v2 StringKeysV2Test.test_ac_b9_every_returned_key_exists_in_ko_and_en; backend StringKeysTest.test_ac_b9_every_returned_key_exists_in_ko_and_en; config_v2 StringsV2.test_every_new_key_in_ko_and_en |
| B10 | backend_v2 LocalOnlyTest.test_ac_b10_ratings_and_view_folders_are_git_ignored |
| S1 | Screens v2_final_review_* (section 5.1) |
| S2 | Screens v2_final_tuning_results_* |
| S3 | Screens v2_final_tab_* |
| S4 | viewer_v2_static ViewerV2StaticTest.test_no_hangul_in_sources; viewer_static ViewerStaticTest.test_no_hangul_anywhere; web_static test_no_hangul; commands_v2 NoKoreanOutputTest.test_no_korean_string_literal_outside_docstrings |

## 9. Existing tests changed or retired

This matches `git diff HEAD -- sim/tests/` for existing files only (11 files, 734 insertions, 539 deletions). The functions were compared with Python's `ast` against HEAD. Groups: 1 practice, 2 measure on the practice face, 3 committed six-face template, 4 frontal-only check, 5 rating per illustration / 80% table, 6 highest-yes-rate step, 7 format changes (manifest record, ratings file, route responses, fixture and face-input layout, fictional inputs in the new two-view format; approved by you on 2026-11-18). "Owner-approved" marks edits that were outside a unit's list and that you approved during the run.

**Retired (removed)**

| Test | Group | Unit | Reason / replacement |
|---|---|---|---|
| registry_fit ValidationTest.test_two_approved_practice_faces | 1 | T2 | No practice role; replaced by AC-A1 tests |
| registry_fit ValidationTest.test_two_practice_faces_one_approved_is_ok | 1 | T2 | No practice role |
| runner FreezeAndPracticeTest.test_practice_rerun_replaces_its_record | 1 | T2 | Practice removed; tune tests in runner_v2 |
| runner FreezeAndPracticeTest.test_practice_needs_a_practice_face | 1 | T2 | Practice removed (helper Env.practice also removed) |
| commands RunTest.test_practice_then_freeze_then_batch | 1 | T2 | Practice removed; tune/freeze/batch in runner_v2 CommandTest |
| commands RunTest.test_practice_unknown_cell | 1 | T2 | Practice removed |
| commands MeasureCommandTest.test_measure_uses_practice_face_and_writes_measurement | 2 | T2 | Re-added in T9 as test_measure_on_tuning_face_records_both_views |
| model_runners MeasureTest.test_practice_face_from_registry | 2 | T2 | Replaced by measure_views TuningFaceTest |
| summary_ratings TestPassLine.test_practice_records_never_count | 1 | T7 | Became test_tuning_records_never_count |
| backend ReviewModeTest.test_ac_b7_practice_items_include_method_and_edit_prompt | 1 | T8 | Became test_ac_b7_tuning_results_include_method_and_edit_prompts |

**Changed**

| File | Tests / helpers | Group | Unit | Reason |
|---|---|---|---|---|
| registry_fit | CommittedRegistryTest.test_six_entries_match_template_files, test_spot_checks_from_brief, test_everything_unconfirmed_and_unset; ValidationTest.test_valid_fictional_registry; helper fictional_face | 1, 3, 7 | T2 | Three faces with two views; two-view fictional input |
| registry_fit | CommittedRegistryTest.test_face_prompt_is_template_filled_with_row_lines; ValidationTest.test_approved_needs_hash_and_owner_checks, test_bad_hash_date_and_file_path, test_duplicate_file_and_hash, test_image_data_rejected; helper parse_template | 3, 7 | T2 | Field paths moved under views / new template table (owner-approved 2026-11-18, part of the 8 field-path edits) |
| commands | RegisterTest.test_records_hashes_only, test_refuses_symlink_pointing_outside | 7 | T2 | Hash now per view (owner-approved 2026-11-18, part of the 8 edits) |
| commands | Root.__init__, detector_one | 7 | T2, T3 | Two-view registry and profile stub input |
| commands | IntakeTest.test_intake_writes_inputs_overlays_sheet_and_fit_report | 7 | T3 | Intake writes both views |
| commands | IntakeTest.test_check_reads_every_file_and_writes_nothing | 7 | T3 | Count 4 -> 8 (both views; owner-approved 2026-11-18) |
| config_strings | DataPathsIgnored.test_root_override | 7 | T3 | Path now face_inputs/face-01/front (owner-approved 2026-11-18) |
| face_input | fictional_face; FaceInputOkTest.test_square_input_becomes_face_input | 7 | T2, T3 | Two-view input; layout per view |
| face_input | TraitSheetTest.test_sheet_from_approved_face_inputs, test_no_face_inputs_writes_nothing | 3, 7 | T3 | Sheet shows both views |
| model_runners | MeasureTest.run_measure, test_method_a_and_unknown_are_refused, test_missing_model_start_failure_is_not_judged; new helper fictional_views | 2, 7 | T6 | Tuning face, per-view record |
| runner | fictional_face, write_face_input, geometry_for (helpers) | 7 | T2, T5 | Two-view inputs, per-view geometry |
| runner | FreezeAndPracticeTest.test_ac_a6_batch_refuses_unfrozen_cell_practice_runs_it | 1 | T2, T5 | Keeps only the batch-refuses part |
| runner | FreezeAndPracticeTest.test_ac_a7_new_version_keeps_old_records | 1, 7 | T5 | Kinds tuning/final, views |
| runner | ManifestTest.test_atomic_save_load_and_one_record_per_pair | 1, 7 | T5 | Record v2 |
| runner | BatchOnceTest.test_ac_a14_ids_are_method_blind; DriftAndErrorTest.test_ac_a11_injected_drift_seeded_retries_once, test_ac_a11_unseeded_method_gets_no_retry | 7 | T5 | Seed and files per view |
| runner | BatchOnceTest.test_ac_a10_label_strips_and_same_size, test_ac_a13_rerun_skips_ok_pairs, test_ac_a13_two_methods_each_prepared_once_and_grouped, test_ac_a5_only_fitting_approved_rated_faces_one_per_pair, test_ac_a9_whole_image_fake_unchanged_beyond_dilated_region, test_every_record_has_all_fields_and_files_stay_under_root; DriftAndErrorTest.assert_no_showable_image(_for), test_ac_a12_raising_method_fails_and_batch_goes_on, test_ac_a12_worker_exit_fails_pair_then_restarts, test_worker_not_started_when_swap_high_other_methods_go_on; new helper image_files | 7 | T5 | Pure format adaptations to the v2 record (file paths per view, kind final); the T5 critic checked every assertion still holds |
| summary_ratings | Scene.record, Scene.summarize, fictional_face; new helpers fictional_manifest, TestRatingsFile.save | 7 | T2, T7 | Input data only (T2's 2 input-only edits were owner-approved 2026-11-18) |
| summary_ratings | TestPassLine.test_ac_b3_table, test_pass_line_is_exact_integer, test_unrated_gives_incomplete | 5 | T7 | 80% table -> all-faces-yes |
| summary_ratings | TestChosenMethod.test_ac_b4_rules, test_end_to_end_chosen_and_not_proven | 6 | T7 | Highest-yes-rate step -> faces then speed |
| summary_ratings | TestFacesTried.test_faces_tried_definition; TestSummarizeFromRoot.test_from_root_reads_only | 7 | T7 | Both views, record v2 |
| summary_ratings | TestRatingsFile (8 tests: test_ac_b2_* x3, test_bad_answer_on_missing_file_creates_nothing, test_bad_file_is_reported_not_overwritten, test_illustration_id_validation_is_injectable, test_ratings_doc_feeds_summary, test_shuffle_seed_from_config_when_created) | 5, 7 | T7 | Per-illustration entries -> per item with rounds |
| summary_never_frozen | NeverFrozenCellsTest.scene | 7 | T7 | Input data only; test_default_still_lists_every_cell keeps its assertion |
| backend | expected_blind_ids; BlindItemsTest.test_ac_b1_blind_items_hide_method_and_follow_saved_seed, test_ac_b1_order_survives_restart_after_first_save_and_follows_file_seed | 7 | T2, T8 | Items carry two views and a round; practice ids removed |
| backend | SaveRatingTest.setUp, test_ac_b2_* (3 tests) | 5, 7 | T2, T8 | Ratings v2 with round |
| backend | build_b3_root; SummaryTest.test_ac_b3_rows_match_pass_line_table, test_ac_b4_chosen_method_per_visible_change | 5, 6 | T8 | All-yes pass line, faces-then-speed |
| backend | SimulatorRoutesTest.test_ac_b5_no_proven_cell_gives_empty_list, test_ac_b5_only_yes_rated_illustrations_are_returned, test_ac_b5_states_for_fixture_face, test_ac_b5_unconfirmed_trait_is_no_example, test_ac_b6_no_practice_face_and_no_method_in_simulator_responses; ImageIdAndImportTest.test_unknown_image_ids_and_paths_are_404 | 1, 7 | T2, T8 | Per-view image routes; practice parts removed |
| backend | ReviewModeTest.test_ac_b7_review_routes_are_404_without_review_mode | 1, 7 | T2, T8 | Practice route -> tuning results route |
| backend | FixtureTest.test_fixture_is_fictional_and_layout_matches; StringKeysTest.collect, test_ac_b9_every_returned_key_exists_in_ko_and_en | 7 | T2, T3, T8 | Fixture layout per view and new keys |
| viewer_static | PAGES constant (used by test_files_exist), referenced_keys, test_keys_found, test_opacity_default_50, test_review_page_has_no_method_fields | 1 | T10 | practice.html -> tuning.html, per-view opacity sliders, rating.hint_views |
| sim_support | added stub_profile_landmarks, _stub_front_3d (append only) | - | T1 | New helper, nothing existing changed |

## 10. Owner decisions during the run

From the approvals log:
- 2026-11-18 (T2): 8 field-path / template-table test edits in test_registry_fit.py and test_commands.py, and 2 input-only edits in test_summary_ratings.py (groups 3 and 7).
- 2026-11-18 (T3): test_config_strings.py test_root_override path -> face_inputs/face-01/front; test_commands.py test_check_reads_every_file_and_writes_nothing count 4 -> 8.
- 2026-11-18, standing: you said "from now on automatically approve with your recommendation option until T12 is finished". Under it the orchestrator decided:
  - T5 may add a minimal `tune` section to `sim/COMMANDS.md` and drop the practice section, so the existing COMMANDS.md test passes; T9 rewrote the file anyway.
  - The worker.py gap (WorkerClient did not send the view, so AI methods in a worker would get the front mask on a profile) was given to T6, with `sim/simulator/worker.py` added to T6's files.
  - 2026-11-19: T8 may edit `manifest.py` and `ratings.py` only to remove the legacy shims left by T5 and T7.

Please confirm these three decisions when you read this.

## 11. UNVERIFIED items

- **Method A profile warps** (bridge outward, lips outward, jaw angle in): the tests show they stay inside the dilated region and move the right way on stubs. Whether they look natural on a real profile is unknown until tuning.
- **Colour ring on background**: on a profile the colour-match ring lies partly on the background. Whether the gain/offset fit still holds is unknown until tuning. Look for a patch edge or a colour shift on the face next to the nose or lips.
- **AI outline against background**: whether the AI methods keep the outline clean against the background. A changed background next to the nose would be a no.
- **Profile limit**: now measured (section 4). Not UNVERIFIED any more, but it is based on three faces plus one three-quarter try.
- **Profile region landmark indices (T1 draft) and the AC-A4 reading**: the profile regions use draft landmark lists, chosen for the subject's right side. They are widened by round(0.06 x W) past each region's **own** right edge, not past the outermost landmark. The real-face area check passed (section 4.4), but whether each region sits on the visible side and the silhouette can only be seen on the intake overlays. `profile_widen_frac_of_W` 0.06 is also still a draft.
- **Profile W definition**: works on the real profiles, but its stated reason (234 and 454 nearly overlap) is not true on these faces (section 4.4).

## 12. Face-05 bias

All edit prompts are tuned on face-05, so face-05's final ratings may be a little optimistic. The pass line still needs face-02 and face-06 to be yes wherever the cell fits them. The summary page shows the tuning face and this note (`summary.tuning_face_note`).

## 13. Known limitations and non-blocking nits

Main points:
- **Fixture inconsistency**: in the fictional fixture, face-06 has P-03 final records although its profile is out of bounds for P-03. So the review shows 19 items while the summary counts only tried faces. This is fixture data only; the real runner skips such pairs.
- **English comments in viewer and tab code**: the no-Hangul tests (AC-S4, test_web_static) ban Hangul in every byte, so comments in `sim/viewer/` and `web/src/` are English. This conflicts with the Korean-comment rule. Python code has Korean comments.
- **rating.hint vs rating.hint_views**: an existing test pins `rating.hint`, so the new two-view hint is a new key `rating.hint_views`. The viewer uses the new key. The old one stays unused in the strings file.
- **Old serve process on 8765**: PID 1566 (`serve --review`, started 2026-11-18 15:22) still listens on port 8765. Stop it before you serve again.
- **Stray scratch files** the delete hook kept: `/tmp/x.jpg` (a fictional screenshot copy from T11) and scratchpad fixtures. They are outside the repo. Delete them if you like.
- 1280 px screenshots in this run are saved at 800 px width (browser tool scaling).

Nits by unit (from the plan):
- T1: three test_config_v2 tests skip silently if commit d10f85d is unreachable; test_front_prompts_equal_pre_v2_values skips cells whose prompt_source changed (on purpose); profile_warp validated only when present; _validate_profile_settings is order-sensitive on base_seed; rating.hint_views shortens "real photo" to natural / 자연스러움.
- T2: test_six_entries_match_template_files name is stale (checks three); test_sample_face_images_untouched is weak (mtimes within its own run); fixture RATED ids were face-01..05 (fixed in T8 to face-02/05/06).
- T3: paths.face_input_dir positional shim remains (a root named exactly "front"/"profile" would be read as a view); fit report says "no face input" when only the profile is rejected; _intake_check repeats detection instead of calling check_face_input.
- T4: base.py repeats the FRONT/PROFILE/VIEWS constants; jaw_angle_in uses the landmark centroid as the face centre (draft); FakeDriftOnView("profile") overloads method_id as the view name; the ring-clip test only cuts the ring.
- T5: if the front view fails the profile is not run (accepted); stale comment in test_ac_a12_worker_exit; a face-p assertion in test_runner.py is now vacuous.
- T6: an empty profile prompt silently falls back to the front prompt (only possible with old-shape cells.json); top-level gen_seconds = slower view, totals.gen_seconds = sum; worker_main accepts any view string; tuning_face_inputs trusts a dict registry as validated.
- T7: summary._answer_map ignores entries without a round (by design); UnknownIllustrationError and illustration_id keep the old word; row dicts still carry pct / yes_rate (display only); both rounds take their seed from the single settings shuffle_seed (saved per round).
- T8: no test covers a failed latest tuning record (checked by hand); simulator 404 body for a non-available treatment includes state and reason_key (harmless).
- T9: re-added MeasureCommandTest checks printed text, not record bytes (the byte check is in test_model_runners.py); measure printout shifts columns for a failed status and prints the judged line on a failed front; commands.py help examples still say B2; `serve --port 0` prints the requested port; COMMANDS.md step 0 could say "if it exists" and re-running the backup copy would overwrite the v1 backup.
- T10: the fixed label caption covers about 6% of the image top in Compare; the burned-in label is about 4 px tall in Side-by-side at 1280; a note typed on an unrated item is lost if you move on without answering; the summary column header still says 예 비율 over yes/tried values.
- T11: an unavailable-treatment click keeps up to 6 blob URLs until the next load or face change (bounded); blobs are not released on tab unmount; the switcher renders below the reason line when unavailable (cosmetic); the baked label strip on the illustration is hidden left of the slider line (the full caption sits under the slider).

## 14. Your manual steps, in order

Each real-run step: write down seconds, peak memory and swap growth (`sysctl vm.swapusage` before and after).

1. Delete `sim/viewer/practice.html`. Then run the suite: `.venv/bin/python -W ignore -m unittest discover -s sim/tests` should end with `OK (skipped=3)`.
2. Faces: face-06 front and profile and face-05 profile already exist in `sim/data/faces/` (made 2026-11-18, measured in section 4). If you regenerate any, use `docs/face-prompt-template.md` and re-measure.
3. `sim/COMMANDS.md` step 0: move the old working copies aside (config, registry, manifest, ratings) and re-copy the templates, as the step says.
4. `register` (records both views' hashes), confirm traits and approve the three faces.
5. `intake` on both views. Open every overlay in `overlays/intake/<face>/<view>/` and check that each profile region sits on the visible side and reaches into the background. This settles the draft profile regions and the widening.
6. `measure` each AI method on face-05 (both views).
7. One end-to-end `tune` run per method on face-05, then rate it in the tuning round. Look closely at the UNVERIFIED items in section 11.
8. Then tune, freeze, batch, final round and summary, as in COMMANDS.md.
9. Stop the old serve process on port 8765 first (PID 1566).
10. Commit after reading this report (no images, ratings or logs).

## Orchestrator summary (filled in by the orchestrator)

Run of `/orchestrate-plan docs/simulator-v2-plan.json`, 2026-11-18 to 2026-11-19. Sequential mode: each unit had a worker and an independent critic, and the next unit started only after a critic PASS.

### Result per unit

| Unit | Result | Critic passes | Critic verified (short) |
|---|---|---|---|
| T1 config and strings | PASS | 1 | 30 broken profile regions rejected; B2-only dropped; front prompts byte-equal; 27 new ko/en keys |
| T2 two-view registry | PASS | 1 | practice role / old shape / one-view approval rejected; template prompts verbatim; both hashes registered |
| T3 face input per view | PASS | 1 | view check on stub turns; two 1024 inputs per face; widened profile region reaches past the silhouette |
| T4 methods on profiles | PASS | 1 | method A profile warps leave pixels beyond D unchanged; compositing on profiles; drift fake per view |
| T5 cells, manifest, runner | PASS | 1 | tune / freeze / batch in both views; per-view seeds and retry; either-view failure leaves no file |
| T6 measure on face-05 | PASS | 1 | both views in one worker session; slower view judged; AI runners now get the profile mask |
| T7 ratings and pass line | PASS | 2 | all-faces-yes table; tuning never counts; bad ratings leave the file byte-identical |
| T8 backend and fixture | PASS | 1 | blind items per round; no method/prompt/round in simulator responses; red window closed |
| T9 commands, COMMANDS.md | PASS | 1 | exactly 7 commands; full CLI run; safe step 0 |
| T10 review viewer | PASS | 1 | two view panels, Blink 250 ms, zoom 3x, rating restored after reload, label visible |
| T11 simulator tab | PASS | 1 | 정면 default, 측면 swaps all three images, view kept across treatments, no race or leak |
| T12 limit and report | PASS | 1 | MediaPipe re-measure matches; 198 cited test names exist; retired tests match the diff |

T7's first critic pass failed because an existing assertion (P-06 `face_ids`) had been removed. The worker restored it unchanged and the second pass passed. No unit was blocked.

### What the orchestrator checked itself

- **Baseline before T1:** 281 tests, OK (3 skipped); `git status` clean.
- **Suite at the end** (quiet run, `.venv/bin/python -W ignore -m unittest discover -s sim/tests`): 493 tests, OK (3 skipped), after you deleted `sim/viewer/practice.html` on 2026-11-19 (a repo hook blocks agents from deleting files). Before that deletion the only failure was `test_viewer_v2_static.test_tuning_page_replaces_practice`. Quiet runs after T8 and after T9 were fully green (467 and 480 OK).
- **Stop-hook failures:** the stop hook often showed one extra failure while a worker was still editing files. Each time, a quiet run did not reproduce it.
- **`git status`:** 46 modified and 14 untracked source and doc files, nothing staged. No image, rating, log, model or `.env` file is tracked; screenshots are under the git-ignored `sim/data/screens/`. One extra untracked file, `.claude/launch.json`, comes from my browser check (see below). You can leave it out of the commit.
- **Browser run-through** (fresh fixture, `serve --review` on port 8796 started from `.claude/launch.json`, built pane):
  - The final-round review shows its round name, both view panels and the new two-view hint.
  - Profile Compare at 3x with Blink on works.
  - The page text has no method, seed or prompt, and there is no horizontal scroll.
  - The simulator tab at `/app/` opens with 정면 pressed; 측면 shows the profile outline on the side nose.
  - 측면 stays selected after switching to lip filler.
  - Contouring shows its neutral does_not_fit reason in the profile view.
  - The label "AI-generated illustration, not a prediction" is present, and the tab text has no method, seed, prompt or round.
  - Screenshots: `sim/data/screens/orch_review_final_front.png`, `orch_review_final_profile_zoom3_blink.png`, `orch_tab_profile_nose.png`, `orch_tab_does_not_fit_profile.png`.

### Changes to the plan made during the run

These were your approvals or the orchestrator's decisions under your standing approval (section 10 has the full list):
- T6 also got `sim/simulator/worker.py`, to pass the view to the worker process.
- T8 also got `manifest.py` and `ratings.py`, only to remove the temporary old-format shims.
- T5 added a minimal `tune` section to `sim/COMMANDS.md` early; T9 then rewrote the file.

### Follow-ups worth doing (not done in this run)

1. ~~Delete `sim/viewer/practice.html`~~ done by you on 2026-11-19; suite then 493 OK.
2. ~~Reword `_profile_W_note` in `sim/simulator_config.json` and the matching text in `face_input.py`. On real profiles, landmarks 234 and 454 are 159-181 px apart, not "nearly overlapping"; the span definition itself works.~~ Done 2026-11-26: the config note was already reworded; the Korean comment in `face_input.py` now says the same.
3. ~~The fixture writes face-06 P-03 final records although face-06 is out of bounds for P-03 on the profile. Drop them or comment why they are there.~~ Done 2026-11-26: kept on purpose and commented in `fixture.py` (they check that records of a face that is not tried are never counted or shown).
4. ~~The no-Hangul tests for `sim/viewer/` and `web/src/` ban Hangul in comments too. That conflicts with the "comment key code in Korean" rule, so those files have English comments. The fix would be to let the tests skip comments; you decide.~~ Done 2026-11-26 (owner OK): the three no-Hangul tests strip comments first (`sim/tests/source_comments.py`, tested in `test_source_comments.py`); Hangul in code and strings is still caught.
5. Stray files the delete hook kept: `/tmp/x.jpg` (a copy of a fictional screenshot) and the critics' scratch fixtures in the session scratchpad.

### Run diagram

```mermaid
flowchart TD
  B[Baseline: 281 OK] --> T1[T1 config + strings]
  T1 --> T2[T2 two-view registry]
  T2 -->|owner OK: 8+2 test edits| T3[T3 face input per view]
  T3 -->|owner OK: 2 test edits + standing approval| T4[T4 methods on profiles]
  T4 --> T5[T5 cells / manifest v2 / runner]
  T5 -->|red window opens: 13 backend tests| T6[T6 measure on face-05 + worker view + AI mask fix]
  T6 --> T7a[T7 ratings + pass line]
  T7a -->|critic FAIL: removed assertion| T7b[T7 fix]
  T7b -->|critic PASS; summary tests green| T8[T8 backend + fixture + shim removal]
  T8 -->|red window closed: 467 OK| T9[T9 commands + COMMANDS.md]
  T9 --> T10[T10 review viewer]
  T10 -->|practice.html delete blocked by hook| T11[T11 simulator tab view switcher]
  T11 --> T12[T12 profile limit + screenshots + report]
  T12 --> F[Final: owner deleted practice.html; 493 OK; orchestrator browser check]
```
