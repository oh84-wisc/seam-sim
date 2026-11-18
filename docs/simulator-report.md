# Simulator report: integrated verification (unit T14)

Feature: simulator on sample faces, with review viewer and simulator tab. Spec: `docs/simulator-spec.md`. Plan: `docs/simulator-plan.json`. Date of this check: 2026-11-17.

This report says what was checked on the finished build, how, and what is still waiting for you (the owner). Nothing here is medical advice; it is about software checks only.

## 1. In short

- All 261 automated tests pass. The simulator tab builds.
- No image, log, ratings file, weight file or `.env` is staged or showing up as a new file for git. Every data folder and the ratings file is git-ignored.
- The real MediaPipe face check ran on all six sample faces: each has exactly one face, all are frontal, and all 30 regions (6 faces x 5 visible changes) are inside their area bounds. Nothing was written.
- All screens were shot again from the integrated build with fictional fixture data (20 screenshots, `sim/data/screens/final_*.png`).
- What is **not** done yet needs you: confirm traits and approve faces, run `register` and `intake`, approve the two model downloads, measure the models, practice, freeze, run the batch, rate and read the summary. No AI model was run and nothing was downloaded during this check.
- **Status 2026-11-18:** faces registered and approved, downloads verified, all four AI methods measured and running locally, two practice rounds done, B2 dropped, colour matching and other fixes added (section 9, steps 3 to 7). Then the instructor asked for a new face set, a side view for the nose and no practice step; these are listed in `docs/open-questions.md` for the next `/grill-with-docs` session. Batch, rating and summary are on hold until then.

## 2. Tests and build

| Check | Command | Result |
|---|---|---|
| Test suite | `.venv/bin/python -W ignore -m unittest discover -s sim/tests` | `Ran 261 tests in 43.395s` / `OK` (same count as the baseline) |
| Tab build | `cd web && npm run build` | vite v8.3.5, 29 modules, `dist/index.html` 0.41 kB, CSS 10.77 kB, JS 229.66 kB, `built in 76ms`. `node_modules` was already present, so `npm ci` was not needed. |

## 3. Git safety

Forbidden patterns are taken from `.claude/hooks/block-sensitive-git.mjs` (read only): images (png, jpg, jpeg, webp, heic, gif), weights (safetensors, gguf, ckpt, pt, bin, task), `*.log`, `.env*`, `ratings*.json`, and anything under `logs/`, `conversations/`, `uploads/`, `photos/`, `faces/`.

| Check | Result |
|---|---|
| `git status --porcelain -uall` (79 paths) matched against the hook patterns | 0 matches |
| `git diff --cached --name-only` (staged files) | none staged |
| `git ls-files` (43 tracked files) matched against the hook patterns | 0 matches |
| `git check-ignore` on every path from `paths.default_data_paths()`: `sim/data`, `sim/data/faces`, `face_inputs`, `illustrations`, `originals`, `overlays`, `manifest.json`, `screens`, `trait_sheet.png` | all ignored (rule `.gitignore:25 sim/data/`) |
| `git check-ignore sim/results/ratings.json` | ignored (rule `.gitignore:26 sim/results/`) |
| `git check-ignore web/dist`, `web/node_modules` | both ignored |
| `git check-ignore sim/models`, `sim/models/mediapipe/face_landmarker.task`, `.env` | all ignored (`.env` does not exist) |
| `git check-ignore sim/data/screens/final_tab_01_gate_unchecked_locked.png` | ignored |

Nothing was committed.

## 4. Manual intake check on the six real sample faces

Command (from `sim/`): `/usr/bin/time -l ../.venv/bin/python -m simulator intake --check`

- Real MediaPipe Face Landmarker from the local file `sim/models/mediapipe/face_landmarker.task`. No download. The faces are your AI-generated ChatGPT sample faces in `sim/data/faces/`; everything stayed on this machine.
- `--check` writes nothing. Confirmed: the `git status --porcelain -uall` listing had the same checksum before and after, and `sim/data/` still holds only `faces/` and `screens/`.
- Exit code 0.
- Hash line: "hash not recorded (run register)" for every face. This is expected, because the registry hashes are still `null`.
- Status is `None` for every face, because you have not approved any face yet.

Whole run (one process, all six faces):

| Measure | Value |
|---|---|
| Wall time | 1.82 s (includes Python start-up and model load) |
| Seconds per face (detection, as printed) | 0.0 s each, which means under 0.05 s |
| Peak memory | 204.7 MB maximum resident set size (214,663,168 bytes); 142.8 MB peak memory footprint |
| Swap growth | 0.0 MB (psutil swap used 1171.9 MB before and 1171.9 MB after; the command itself also printed 1172 MB at start and end) |

Per face. Area is the region's share of the 1024 x 1024 face input, in %. The allowed bounds are P-01 0.3 to 1.8, P-03 0.2 to 1.3, P-06 0.2 to 1.5, P-07 0.8 to 5.0, and P-08 2.0 to 15.0. The frontal limit is 3% of face width.

| Face | Faces found | Frontal offset (% of W) | P-01 eyelid | P-03 lips | P-06 nose bridge | P-07 jaw | P-08 skin | Regions in bounds |
|---|---|---|---|---|---|---|---|---|
| face-01 | 1 | 1.40 | 1.09 | 0.42 | 0.24 | 3.34 | 5.95 | 5 / 5 |
| face-02 | 1 | 0.64 | 1.07 | 0.50 | 0.23 | 2.73 | 5.20 | 5 / 5 |
| face-03 | 1 | 0.26 | 1.15 | 0.65 | 0.25 | 3.40 | 6.32 | 5 / 5 |
| face-04 | 1 | 0.71 | 1.08 | 0.47 | 0.24 | 3.21 | 5.98 | 5 / 5 |
| face-05 | 1 | 0.59 | 1.13 | 0.45 | 0.24 | 3.21 | 5.92 | 5 / 5 |
| face-practice | 1 | 0.21 | 1.13 | 0.41 | 0.23 | 3.10 | 5.81 | 5 / 5 |

Observations:
- P-06 (nose bridge) sits at 0.23 to 0.25% on every face, just above its 0.2% minimum. This matches the earlier critic finding (0.231% on the practice face). It is in bounds, but the margin is small.
- face-01 has the largest frontal offset (1.40%). It is still well under the 3% limit, and it matches the "at most 1.4%" in the spec.

**PENDING (owner):** the fit report now says `unconfirmed` for every face and treatment, because no trait is confirmed. Running the full `intake` (which writes face inputs, overlays and the trait sheet) and comparing its fit report with your traits can only happen after you confirm traits, set the owner checks and status, and run `register`. Neither `register` nor `intake` without `--check` was run here, because both write files.

## 5. Screenshots (all re-shot from the integrated build)

Fictional fixture data: `python -m simulator.fixture <scratch dir> --scenario full|empty` in the session scratchpad. Backend: `python -m simulator.backend`, using port 18741 (review mode, full), 18742 (no review mode, full) and 18743 (no review mode, empty). All three servers were stopped afterwards. The pages were driven in the built-in browser, and the JPG screenshots were converted to PNG with `sips`. Every file below exists and is git-ignored.

| File (`sim/data/screens/`) | Shows |
|---|---|
| `final_review_01_compare_opacity50.png` | Review viewer opens on Compare, opacity 50%, label strip visible, question, hint and 3 buttons |
| `final_review_02_compare_blink_on.png` | Blink on (button shows 깜빡이기 켬) |
| `final_review_03_compare_zoom3x_blink.png` | Zoom 3x (with Blink on), label strip visible |
| `final_review_04_side_by_side_1x.png` | Side-by-side at 1x, original and illustration each with their label strip, progress 6 / 27 and 26 / 27 rated |
| `final_review_05a_rating_note_saved.png` | Answer 예 and a note saved (저장됨 - 예), progress 27 / 27 |
| `final_review_05b_rating_note_after_navigate.png` | Same item after navigating to it again |
| `final_review_05c_rating_note_after_reload.png` | After a real browser reload (checked `performance` navigation type = `reload`): answer and note shown again; the page reopens on Compare |
| `final_review_06_375px.png` | Review page at 375 px width (no horizontal page scroll: scrollWidth 375) |
| `final_practice_01_method_prompt_no_rating.png` | Practice view: method "SDXL 인페인팅(합성) (B2)", edit prompt, cell, version, status; buttons are only views, zoom, previous and next, with no rating buttons |
| `final_summary_01_chosen_methods_narrow.png` | Summary: chosen method per visible change, with method names; treatments with no proven cell (안면윤곽, 울쎄라·써마지) |
| `final_summary_02_rows_face_counts_wide.png` | Summary rows: method, version, faces tried, yes / no / not sure / failed / unrated, yes rate with face count (e.g. 4/5 (80%)), pass / fail / incomplete |
| `final_tab_01_gate_unchecked_locked.png` | Simulator tab, adult gate unchecked: face buttons disabled (checked in the page: `disabled = true` on all 5) |
| `final_tab_02_gate_checked.png` | Gate checked: face buttons enabled; thumbnails labelled AI로 생성한 얼굴; neutral note and "no upload" line |
| `final_tab_03_empty_no_proven_cells.png` | Empty scenario: "아직 보여드릴 수 있는 예시 그림이 없습니다" |
| `final_tab_04a_face01_treatment_list.png` | face-01 treatment list: 입술 필러 available; 쌍꺼풀 수술 and 코 성형 greyed |
| `final_tab_04b_face01_available_lip_filler_region_slider_label.png` | Available treatment: region outline with the "areas where people commonly ask about this procedure" wording, labelled illustration, drag slider |
| `final_tab_05_does_not_fit_reason.png` | does_not_fit: "코 성형 · 예시 그림 없음: 이 얼굴은 이미 콧대가 높아 예시 그림이 없습니다" |
| `final_tab_06_no_example_reason.png` | no_example: "쌍꺼풀 수술 · 예시 그림 준비 전: 이 얼굴에는 아직 예시 그림이 없습니다" |
| `final_tab_07_375px_region_outline_wording.png` | Tab at 375 px: region outline and wording (scrollWidth 375) |
| `final_tab_08_375px_slider_label.png` | Tab at 375 px: slider and always-visible label caption |

Extra checks done in the page (not saved as images):
- The review page HTML contains none of `B2`, `QWEN`, `Qwen`, `FLUX`, `SDXL`, `method` or `seed`.
- The tab HTML contains none of `B2`, `Qwen`, `QWEN`, `FLUX`, `SDXL`, `워핑`, `practice` or `face-practice`.
- `GET /api/review/items` on the non-review server answers 404 `error.E_REVIEW_MODE_OFF`.
- The saved rating is in the fixture's `ratings.json`, with the note and `changes: 2`. That file is in the scratchpad, not the repo.

The older screenshots from units T12/T13 (`review_*.png`, `tab_*.png`, `critic_*.jpg`) are still in the same folder. The `final_*` set replaces them as evidence.

## 6. Acceptance criteria

Test names are `file::test`, with all files in `sim/tests/`. Each name was checked with grep, and each screenshot with `ls`.

| AC | Evidence |
|---|---|
| AC-A1 | `test_face_input.py::test_square_input_becomes_face_input`, `test_face_input.py::test_wide_input_is_centre_cropped_then_resized`, `test_face_input.py::test_tall_input_is_centre_cropped` |
| AC-A2 | `test_face_input.py::test_no_face`, `test_face_input.py::test_multiple_faces`, `test_face_input.py::test_not_frontal`, `test_face_input.py::test_not_registered_hash_absent`, `test_face_input.py::test_not_registered_when_not_approved` |
| AC-A3 | `test_face_input.py::test_bounds_mark_only_that_change`, `test_face_input.py::test_face_input_ok_with_one_change_out_of_bounds` |
| AC-A4 | `test_registry_fit.py::test_ac_a4`, `test_registry_fit.py::test_reason_keys_exist_in_strings_and_are_neutral` |
| AC-A5 | `test_runner.py::test_ac_a5_only_fitting_approved_rated_faces_one_per_pair` |
| AC-A6 | `test_runner.py::test_ac_a6_batch_refuses_unfrozen_cell_practice_runs_it`, `test_commands.py::test_batch_with_unfrozen_named_cell_exits_nonzero` |
| AC-A7 | `test_runner.py::test_ac_a7_new_version_keeps_old_records`, `test_runner.py::test_changing_frozen_prompt_adds_next_version` |
| AC-A8 | `test_methods_worker.py::test_ac_a8_same_size_and_outside_unchanged` |
| AC-A9 | `test_labels_compose.py::test_ac_a9_whole_image_change_outside_exact`, `test_runner.py::test_ac_a9_whole_image_fake_unchanged_beyond_dilated_region` |
| AC-A10 | `test_runner.py::test_ac_a10_label_strips_and_same_size`, `test_labels_compose.py::test_result_strip_keeps_rows_and_text`, `test_labels_compose.py::test_original_same_final_size` |
| AC-A11 | `test_runner.py::test_ac_a11_injected_drift_seeded_retries_once`, `test_runner.py::test_ac_a11_unseeded_method_gets_no_retry` |
| AC-A12 | `test_runner.py::test_ac_a12_raising_method_fails_and_batch_goes_on`, `test_runner.py::test_ac_a12_worker_exit_fails_pair_then_restarts` |
| AC-A13 | `test_runner.py::test_ac_a13_rerun_skips_ok_pairs`, `test_runner.py::test_ac_a13_two_methods_each_prepared_once_and_grouped` |
| AC-A14 | `test_runner.py::test_ac_a14_ids_are_method_blind` |
| AC-B1 | `test_backend.py::test_ac_b1_blind_items_hide_method_and_follow_saved_seed`, `test_backend.py::test_ac_b1_order_survives_restart_after_first_save_and_follows_file_seed` |
| AC-B2 | `test_backend.py::test_ac_b2_three_answers_with_notes_update_the_file`, `test_backend.py::test_ac_b2_other_answers_and_bad_requests_change_nothing`, `test_backend.py::test_ac_b2_second_save_replaces_and_counts`, `test_summary_ratings.py::test_ac_b2_save_answers_with_note`, `test_summary_ratings.py::test_ac_b2_bad_answer_rejected_bytes_unchanged` |
| AC-B3 | `test_summary_ratings.py::test_ac_b3_table`, `test_summary_ratings.py::test_unrated_gives_incomplete`, `test_backend.py::test_ac_b3_rows_match_pass_line_table`; screen `final_summary_02_rows_face_counts_wide.png` |
| AC-B4 | `test_summary_ratings.py::test_ac_b4_rules`, `test_summary_ratings.py::test_no_proven_cell_means_no_chosen_method`, `test_backend.py::test_ac_b4_chosen_method_per_visible_change`. Note from the T9 critic: the "4/4 vs 4/5" case cannot happen within one visible change, because faces tried is per visible change, so it is tested at the level of the chooser function. |
| AC-B5 | `test_backend.py::test_ac_b5_states_for_fixture_face`, `test_backend.py::test_ac_b5_only_yes_rated_illustrations_are_returned`, `test_backend.py::test_ac_b5_unconfirmed_trait_is_no_example`, `test_backend.py::test_ac_b5_no_proven_cell_gives_empty_list` |
| AC-B6 | `test_backend.py::test_ac_b6_no_practice_face_and_no_method_in_simulator_responses` |
| AC-B7 | `test_backend.py::test_ac_b7_review_routes_are_404_without_review_mode`, `test_backend.py::test_ac_b7_practice_items_include_method_and_edit_prompt` |
| AC-B8 | `test_backend.py::test_ac_b8_non_localhost_host_is_rejected`, `test_backend.py::test_ac_b8_listens_on_127_0_0_1_only`, `test_commands.py::test_serve_binds_loopback_only` |
| AC-B9 | `test_backend.py::test_ac_b9_every_returned_key_exists_in_ko_and_en`, `test_viewer_static.py::test_every_key_in_ko_and_en`, `test_web_static.py::test_string_keys_exist` |
| AC-B10 | `test_summary_ratings.py::test_ratings_path_is_ignored`; also section 3 above |
| AC-S1 | `final_review_01_compare_opacity50.png`, `final_review_02_compare_blink_on.png`, `final_review_03_compare_zoom3x_blink.png`, `final_review_04_side_by_side_1x.png`, `final_review_05a_rating_note_saved.png`, `final_review_05c_rating_note_after_reload.png`; tests `test_viewer_static.py::test_opacity_default_50`, `test_viewer_static.py::test_blink_interval_250`, `test_viewer_static.py::test_review_page_has_no_method_fields` |
| AC-S2 | `final_practice_01_method_prompt_no_rating.png`; `test_backend.py::test_ac_b7_practice_items_include_method_and_edit_prompt` |
| AC-S3 | `final_tab_01_gate_unchecked_locked.png`, `final_tab_02_gate_checked.png`, `final_tab_03_empty_no_proven_cells.png`, `final_tab_04b_face01_available_lip_filler_region_slider_label.png`, `final_tab_05_does_not_fit_reason.png`, `final_tab_06_no_example_reason.png` |
| AC-S4 | `test_viewer_static.py::test_no_hangul_anywhere`, `test_web_static.py::test_no_hangul`, `test_viewer_static.py::test_keys_found` |

## 7. User stories 1 to 75

"Owner step" means the story's software part is built and tested, but the real-data part waits for you.

| # | Story (short) | Unit(s) | Evidence |
|---|---|---|---|
| 1 | Register each sample face with origin and checks | T3, T11 | `test_registry_fit.py::test_six_entries_match_template_files`, `test_registry_fit.py::test_face_prompt_is_template_filled_with_row_lines`, `test_registry_fit.py::test_valid_fictional_registry`, `test_commands.py::test_records_hashes_only`. PENDING owner step: run `register`, then fill `owner_checks` |
| 2 | Traits pre-filled, then confirmed by owner | T3 | `test_registry_fit.py::test_planned_traits_match_template_rows`, `test_registry_fit.py::test_everything_unconfirmed_and_unset`, `test_registry_fit.py::test_unconfirmed_trait_never_fits`. PENDING owner step: confirm or correct every trait |
| 3 | Approve or reject a face | T3, T4, T11 | `test_registry_fit.py::test_approved_needs_hash_and_owner_checks`, `test_face_input.py::test_not_registered_when_not_approved`, `test_commands.py::test_rejected_face_writes_nothing_for_it`. PENDING owner step: set `status` |
| 4 | Exactly one practice face, never rated or shown | T3, T7, T9, T10 | `test_registry_fit.py::test_two_approved_practice_faces`, `test_runner.py::test_ac_a5_only_fitting_approved_rated_faces_one_per_pair`, `test_summary_ratings.py::test_practice_records_never_count`, AC-B6 |
| 5 | Approved face becomes a face input | T4, T11 | AC-A1; `test_commands.py::test_intake_writes_inputs_overlays_sheet_and_fit_report`; manual intake check: one face each (section 4). PENDING owner step: full `intake` |
| 6 | Clear rejection reasons | T4 | AC-A2 |
| 7 | Region area bounds checked per face | T4 | AC-A3; manual intake check: 30 of 30 regions in bounds |
| 8 | Fit rule decides treatments | T3, T7 | AC-A4, AC-A5 |
| 9 | Per-face fit report with reasons | T3, T11 | `test_commands.py::test_intake_writes_inputs_overlays_sheet_and_fit_report`; manual intake check printed the report (all `unconfirmed`). PENDING owner step: compare the report with confirmed traits |
| 10 | Refuse images not in the registry | T4, T11 | AC-A2 (`test_face_input.py::test_not_registered_hash_absent`), `test_commands.py::test_refuses_file_outside_faces_folder`, `test_commands.py::test_refuses_symlink_pointing_outside` |
| 11 | Face images and outputs git-ignored | T2, T3 | `test_config_strings.py::test_default_paths_are_git_ignored`, `test_registry_fit.py::test_faces_folder_is_git_ignored_default`, `test_registry_fit.py::test_text_only`; section 3 |
| 12 | One method interface | T6, T8 | `test_methods_worker.py::test_runner_name_finds_method_a`, `test_methods_worker.py::test_method_registered_only_in_a_config_dict_is_found`, `test_model_runners.py::test_methods_json_runners_find_these_classes` |
| 13 | Each model in its own worker process | T6, T7 | `test_methods_worker.py::test_fake_returns_image_through_worker`, `test_methods_worker.py::test_exit_gives_error_and_a_new_worker_can_start`, AC-A12 |
| 14 | Worker starts only when swap is low | T6, T7 | `test_methods_worker.py::test_gate_rule`, `test_methods_worker.py::test_swap_gate_refuses_at_1024_and_allows_at_500`, `test_runner.py::test_worker_not_started_when_swap_high_other_methods_go_on` |
| 15 | Working size and settings from configuration | T2, T6 | `test_config_strings.py::test_load_all_four_files`, `test_config_strings.py::test_settings_values`, `test_methods_worker.py::test_other_input_size`, `test_labels_compose.py::test_resize_round_trip` |
| 16 | Output kept only inside the region mask | T5, T6, T7 | AC-A9; `test_methods_worker.py::test_outside_drift_raw_is_removed_by_composite` |
| 17 | Local weights only, offline | T6, T8 | `test_methods_worker.py::test_worker_environment_is_offline_and_has_no_model_packages`, `test_model_runners.py::test_each_method_names_the_model_and_asks_for_approval` (network guard), `test_model_runners.py::test_runner_modules_do_not_import_model_packages`; T8 source reading (section 8). Real model loads UNVERIFIED |
| 18 | Downloads wait for owner approval | T8 | `test_model_runners.py::test_awaiting_entries`, `test_model_runners.py::test_awaiting_models_are_missing_in_the_real_models_folder`. PENDING owner step: approve Qwen-Image-2.1 and FLUX 3 Image Klein |
| 19 | Model source, revision, size and hashes recorded | T8 | `test_model_runners.py::test_on_disk_entries_are_complete`, `test_model_runners.py::test_sdxl_hashes_match_the_sha256sums_file`, `test_model_runners.py::test_files_on_disk_have_the_registered_sizes`, `test_model_runners.py::test_verify_hashes_reads_and_compares` |
| 20 | Measured run of each model on the practice face | T8, T11 | `test_model_runners.py::test_within_limits_writes_numbers_and_sets_true`, `test_commands.py::test_measure_uses_practice_face_and_writes_measurement`. PENDING owner step: `measure` each AI method (`sim/measurements.json` is empty) |
| 21 | Too big or slow model marked "not run locally" | T7, T8 | `test_model_runners.py::test_slow_result_sets_false`, `test_model_runners.py::test_swap_growth_sets_false`, `test_model_runners.py::test_worker_exit_sets_false`, `test_runner.py::test_run_locally_false_is_skipped`. PENDING owner step: real measurements |
| 22 | Practice run on the practice face | T7, T11 | AC-A6; `test_runner.py::test_practice_rerun_replaces_its_record`, `test_commands.py::test_practice_then_freeze_then_batch`. PENDING owner step: practice with real models |
| 23 | Practice view shows method and edit prompt | T10, T12 | AC-B7, AC-S2 (`final_practice_01_method_prompt_no_rating.png`) |
| 24 | Freeze with date | T7, T11 | `test_runner.py::test_freeze_records_date_and_keeps_version`, `test_commands.py::test_freeze_needs_typed_cell_id` |
| 25 | Batch refuses unfrozen cells | T7, T11 | AC-A6 |
| 26 | Changed frozen prompt = new version, rated fresh | T7, T9 | AC-A7; `test_summary_ratings.py::test_old_version_ratings_do_not_count` |
| 27 | Agent may help with wording; freezing is the owner's | T7, T11 | `test_commands.py::test_freeze_needs_typed_cell_id` (only the typed exact cell id freezes; `freeze` is the only freezing path, per the T11 critic). PENDING owner step: tune and freeze prompts |
| 28 | One batch command for all fitting face x frozen cell pairs | T7, T11 | AC-A5; `test_commands.py::test_practice_then_freeze_then_batch`. PENDING owner step: run `batch` |
| 29 | Exactly one illustration per face per cell, saved seed | T7 | AC-A5; `test_runner.py::test_every_record_has_all_fields_and_files_stay_under_root` |
| 30 | Drift check on every illustration | T5, T7 | AC-A11; `test_labels_compose.py::test_drift_check_flags_outside_change` |
| 31 | One retry with the next seed, then failed | T7 | AC-A11; `test_runner.py::test_rerun_keeps_drift_failures_and_retries_only_errors` |
| 32 | Crash recorded, batch continues | T6, T7 | AC-A12 |
| 33 | Label strip on every illustration | T5, T7 | AC-A10; label visible in every `final_review_*` screenshot |
| 34 | Original with its own strip at the same size | T5, T7 | AC-A10 (`test_labels_compose.py::test_original_same_final_size`) |
| 35 | Each illustration fully recorded | T7 | `test_runner.py::test_every_record_has_all_fields_and_files_stay_under_root` |
| 36 | Method-blind ids | T7 | AC-A14 |
| 37 | Batch grouped by method | T7 | AC-A13 (`test_runner.py::test_ac_a13_two_methods_each_prepared_once_and_grouped`) |
| 38 | Stopped batch resumes | T7 | AC-A13 (`test_runner.py::test_ac_a13_rerun_skips_ok_pairs`) |
| 39 | Viewer opens on Compare | T12 | `final_review_01_compare_opacity50.png`, `final_review_05c_rating_note_after_reload.png` (Compare again after reload) |
| 40 | Opacity slider starts at 50 | T12 | `test_viewer_static.py::test_opacity_default_50`; `final_review_01_compare_opacity50.png` |
| 41 | Blink every 250 ms | T12 | `test_viewer_static.py::test_blink_interval_250`; `final_review_02_compare_blink_on.png` |
| 42 | Zoom 1x, 2x, 3x | T12 | `final_review_03_compare_zoom3x_blink.png` |
| 43 | Side-by-side at 1x | T12 | `final_review_04_side_by_side_1x.png` |
| 44 | One question, three buttons, one-line hint | T2, T12 | `test_config_strings.py::test_key_texts`; `final_review_01_compare_opacity50.png` |
| 45 | Optional note | T9, T10, T12 | AC-B2; `final_review_05a_rating_note_saved.png`, `final_review_05c_rating_note_after_reload.png` |
| 46 | Label visible on every illustration in the viewer | T5, T12 | all `final_review_*.png` and `final_practice_01_method_prompt_no_rating.png` |
| 47 | Method, seed, version and file names hidden while rating | T10, T12 | AC-B1; `test_viewer_static.py::test_review_page_has_no_method_fields`; page HTML check in section 5 |
| 48 | Order shuffled with a saved seed | T9, T10 | AC-B1 (`test_backend.py::test_ac_b1_order_survives_restart_after_first_save_and_follows_file_seed`) |
| 49 | Answers saved right after each click | T9, T10, T12 | AC-B2; `final_review_05c_rating_note_after_reload.png` |
| 50 | Change an answer later, latest kept | T9, T10 | `test_backend.py::test_ac_b2_second_save_replaces_and_counts`, `test_summary_ratings.py::test_ac_b2_second_save_replaces_and_counts` |
| 51 | Progress count | T12 | `final_review_04_side_by_side_1x.png` (6 / 27, 26 / 27 rated), `final_review_05a_rating_note_saved.png` (27 / 27) |
| 52 | Failed generations out of the queue but counted | T9, T10 | AC-B1 (leaves out failed and practice), AC-B3 (`test_summary_ratings.py::test_ac_b3_table` counts failed as not yes) |
| 53 | Summary per cell with method names and face count | T9, T10, T12 | AC-B3; `final_summary_02_rows_face_counts_wide.png` |
| 54 | Not sure and failed count as not yes | T9 | `test_summary_ratings.py::test_not_sure_is_own_count_and_not_yes`, `test_summary_ratings.py::test_ac_b3_table` |
| 55 | Pass line applied exactly | T9 | `test_summary_ratings.py::test_pass_line_is_exact_integer`, `test_summary_ratings.py::test_ac_b3_table` |
| 56 | One chosen method per visible change | T9, T10, T12 | AC-B4; `final_summary_01_chosen_methods_narrow.png` |
| 57 | Treatment with no proven cell marked not proven | T9, T12 | `test_summary_ratings.py::test_end_to_end_chosen_and_not_proven`; `final_summary_01_chosen_methods_narrow.png` |
| 58 | Ratings file git-ignored and blocked by the hook | T9 | AC-B10; hook pattern `ratings[^/]*\.json` (section 3) |
| 59 | No network calls, localhost only | T10, T12, T13 | AC-B8; `test_backend.py::test_backend_imports_no_http_client`, `test_viewer_static.py::test_no_url_to_other_host`, `test_web_static.py::test_no_external_urls` |
| 60 | Simulator in its own tab | T13 | `test_web_static.py::test_sources_exist`; `final_tab_02_gate_checked.png` (tab 예시 그림 보기) |
| 61 | Adult gate before any control works | T13 | `final_tab_01_gate_unchecked_locked.png`, `final_tab_02_gate_checked.png` (buttons disabled, then enabled; checked in the page) |
| 62 | Neutral note, talk to someone trusted or a professional | T2, T13 | `final_tab_01_gate_unchecked_locked.png` (note text) |
| 63 | Thumbnails labelled as AI-generated faces | T10, T13 | `final_tab_02_gate_checked.png` |
| 64 | Only treatments with a proven illustration | T10, T13 | AC-B5; `final_tab_04a_face01_treatment_list.png` (contouring and Thermage, which have no proven cell, are not listed) |
| 65 | Does-not-fit shown with a neutral reason | T3, T10, T13 | `test_registry_fit.py::test_reason_keys_exist_in_strings_and_are_neutral`; `final_tab_05_does_not_fit_reason.png` |
| 66 | Fits but no example yet: neutral reason | T10, T13 | `test_backend.py::test_ac_b5_states_for_fixture_face`; `final_tab_06_no_example_reason.png` |
| 67 | Clear message when nothing is available | T10, T13 | `test_backend.py::test_ac_b5_no_proven_cell_gives_empty_list`; `final_tab_03_empty_no_proven_cells.png` |
| 68 | Region outline with "areas where people commonly ask" | T4, T10, T13 | `final_tab_04b_face01_available_lip_filler_region_slider_label.png`, `final_tab_07_375px_region_outline_wording.png` |
| 69 | Original and illustration with a drag slider | T13 | `final_tab_04b_face01_available_lip_filler_region_slider_label.png`, `final_tab_08_375px_slider_label.png` |
| 70 | Label always visible on the illustration | T5, T13 | `final_tab_08_375px_slider_label.png` (caption under the slider) |
| 71 | Only yes-rated illustrations | T10 | `test_backend.py::test_ac_b5_only_yes_rated_illustrations_are_returned` |
| 72 | All text in Korean | T2, T12, T13 | AC-S4, AC-B9; all `final_tab_*.png` |
| 73 | Works without uploading anything | T13 | `test_web_static.py::test_no_file_input`; `final_tab_02_gate_checked.png` (이 화면에서는 사진을 올릴 수 없습니다) |
| 74 | Never the practice face or a method name | T10, T13 | AC-B6; tab HTML check in section 5 |
| 75 | Screenshots saved locally | T12, T13, T14 | section 5: 20 `final_*.png` files in `sim/data/screens/` (git-ignored) |

## 8. What T8 found about the model runners (mflux and diffusers)

VERIFIED by reading source code, without loading any model:
- Qwen-Image-2.1 accepts a mask natively in mflux 0.24.0 (the installed, locked version).
- FLUX 3 Image Klein supports image editing in mflux 0.24.0.
- Every load path takes a local folder and never downloads. Offline switches are forced, and with a missing folder all four AI methods raise `ModelMissing` with zero network attempts (`test_model_runners.py::test_each_method_names_the_model_and_asks_for_approval`).
- The on-disk weights (SDXL inpaint, FLUX.2 klein 4B 4-bit) were re-hashed, and the hashes match the register.

UNVERIFIED (needs the models, or a check on Hugging Face):
- Real model loads, real outputs, generation time and peak memory for B2, QWEN21, FLUX3K and FLUX2K4. No AI model was run in T14.
- FLUX 3 Image Klein: the revision and license in `sim/model_register.json` come from the mflux pin and README, not from the Hugging Face page.
- The Qwen-Image-2.1 4-bit build format. The folder must be an official checkpoint, or an mflux `save_model` export with `config.json` and `processor/`.
- Whether the 768 px working size suits Qwen's vision-processor area range.
- License readings (Qwen research and non-commercial; FLUX 3 under $5M; SDXL OpenRAIL++ "no medical advice") are legal readings to confirm with the instructor.

## 9. Your next steps, in order

Updated 2026-11-17 (after the build). Steps 1 to 3 are done; the rest is still open.

1. **Register (done 2026-11-17).** The owner's filled registry lives in `sim/data/face_registry.json` (git-ignored). The committed `sim/face_registry.json` stays the unfilled template, because `test_registry_fit.py` checks that it is. Every command reads the copy in `sim/data/` when it exists (see `sim/COMMANDS.md`, step 0). `register` recorded the six image hashes there.
2. **Confirm the faces (done 2026-11-17).** All 30 traits confirmed, owner checks set and all six faces approved, in `sim/data/face_registry.json`. `intake --check` and `intake` passed: one frontal face in each image, all regions in bounds. Each visible change fits 4 rated faces. Results are in `sim/data/overlays/intake/` and `sim/data/trait_sheet.png`.
3. **Downloads (approved and done 2026-11-17).** The owner approved four mflux-community builds as community-build exceptions. All four were downloaded at their pinned revisions without a token. Every file's SHA-256 matches the Hugging Face LFS hash, and every safetensors header checks out (no extra data after the tensors). Results are in each folder's `SHA256SUMS` and `verify.json`. Only `.gitattributes` was skipped.
   - main: `flux3-image-klein-4bit` (q4, 5.3 GB, 12 files) and `qwen-image-2.1-4bit` (q4, 10.6 GB, 20 files);
   - backups, not wired to any method: `flux3-image-klein-8bit` (q8, 9.9 GB, 14 files) and `qwen-image-2.1-turbo-4bit` (Turbo q4, 10.0 GB, 20 files).

   Source, revision, approval and license readings are in `sim/model_register.json`. Both entries keep `status: awaiting_approval` and an empty `files` list, because `test_model_runners.py` checks that state. Changing them to `on_disk` with their file lists needs the owner's OK to update that test. Licenses (2026-11-18): the owner reports the instructor confirmed both the FLUX 3 and the Qwen license are OK for this course project.
4. **Check the draft regions** for P-06, P-07 and P-08. Method A practice (2026-11-17) shows:
   - P-06: hard to see any change in the nose bridge at 1x; a flat warp cannot add height;
   - P-07: the jaw angles are narrower, and the chin looks mostly unchanged even though the band covers it;
   - P-08 is a trial (no method A).

   Overlays: `sim/data/overlays/intake/face-practice/`. Before/after crops: `sim/data/screens/practice_methodA_compare.png`.
5. **Step counts (decided 2026-11-18).** The owner chose mflux's recommended values in `sim/methods.json`:
   - FLUX3K: 16 steps (was 4); guidance has no effect on the distilled model;
   - QWEN21: 40 steps and guidance 1.0, no CFG (was 20 steps and guidance 4.0). Working size 768 is still a draft.
6. **Measure each AI method** on the practice face: `../.venv/bin/python -m simulator measure B2 --visible-change P-03` (then QWEN21, FLUX3K, FLUX2K4). Workers start only when swap is below 1 GB; restart the Mac first if it is higher. It writes `run_locally` into `sim/data/config/methods.json` (the working copy). If a model is just over the memory limit, raising the GPU limit is the fallback (`sudo sysctl iogpu.wired_limit_mb=14336`, which you run yourself; a restart resets it).
   - Working config (2026-11-18): the commands now use copies of the four config files in `sim/data/config/` (git-ignored), like the registry. The first B2 measure wrote `run_locally` into the committed `sim/methods.json`, which broke `test_model_runners.py::SetRunLocallyTest` (it expects every committed `run_locally` to be null, and `test_config_strings.py` expects every committed cell unfrozen). The committed files are back to null and unfrozen; `measure` and `freeze` now write into `sim/data/config/`. See `sim/COMMANDS.md`, step 0.
   - B2 first measure (2026-11-18 10:29): 59 s, peak 9.6 GB, swap +6.1 GB, so it was marked not run locally. Swap growth was probably other apps (Whale, VS Code) pushed out of memory, since the speed matched F0 (57 s, no swap growth). UNVERIFIED until it is measured again with other apps closed.
   - B2 second measure after a restart (11:06): 59 s, swap +1.94 GB, runs locally (just under the 2 GB limit).
   - FLUX3K (16 steps): at 1024, 324 s and swap +5.6 GB; at 768 (working copy only), 162 s and swap +4.8 GB from a clean start. Both marked not run locally. The likely cause was the runner, not the model: it called mflux from Python without mflux's MemorySaver, so MLX kept freed GPU memory in an unlimited cache (not counted in the reported peak). The shared mflux runner (`sim/simulator/methods/flux2_klein.py`, used by FLUX3K, QWEN21 and FLUX2K4) now sets a 1 GB MLX cache limit before loading, as mflux's `--low-ram` does, and clears the cache after each image (`sim/tests/test_mflux_cache.py`). Confirmed 2026-11-18: with the limit, FLUX3K at 768 took 162 s and at 1024 took 313 s (19.3 s per step, about the same as before the fix), both with swap +0 MB, both run locally. The working copy keeps 1024 until practice shows whether 768 is good enough.
   - QWEN21 (768, 40 steps, guidance 1.0; 11:57): 327 s (7.9 s per step), but MLX peak 18.7 GB on the 18 GB Mac and swap +4.9 GB, so not run locally. Unlike FLUX3K this is memory in use, not cache. QWEN21 now uses mflux's own low-RAM `MemorySaver` (as `--low-ram` does): it releases the text encoder (5.1 GB) once the prompt is encoded, tiles the final decode and caps the cache at 1 GB. Because the encoder is released, the runner reloads the model before the next image (about 3 s). The measurement notes record `peak_before_loop_mb` to show whether the peak is in prompt encoding (which this does not help) or later. Confirmed 2026-11-18 12:10 after a restart: 324 s, MLX peak 9.75 GB (was 18.7 GB), peak before denoising 7.5 GB, swap +0 MB, run locally.
   - FLUX2K4 (1024, 4 steps; 2026-11-18): 69 s, MLX peak 6.8 GB, swap +0 MB, run locally (F0 B1 with this model: about 66 s).
   - All four AI methods are measured and run locally (in `sim/data/config/methods.json`): B2 59 s, FLUX3K 313 s at 1024, QWEN21 324 s at 768, FLUX2K4 69 s.
7. **Practice and freeze.** Run `practice <cell>...`, look at the results in `serve --review` (Practice view), then `freeze <cell>` for each prompt you approve. Caption-style FLUX 3 prompt drafts are in `docs/flux3-prompt-drafts.md`.
   - First practice round (2026-11-18): all 20 AI cells ran (FLUX2K4 about 64 s, FLUX3K about 304 s, QWEN21 about 315 s per image; B2 last because it leaves swap). The owner reviewed all 23 practice items. Good: P-03.A and P-07.FLUX3K; P-08.QWEN21 is good enough (a little more change would be nicer). Owner notes on the rest led to the changes below.
   - **B2 dropped** (owner, 2026-11-18): it failed on all five changes (eyes made bigger instead of a crease, strange lips, nose highlight removed, unnatural skin tone, red spots). B2 cells are never frozen, so `batch` skips them. Fine-tuning B2 stays an open option only if time allows.
   - **Colour matching before compositing.** The owner saw that edited areas looked like patches with a different skin tone. Measured: FLUX output was brighter over the whole photo (Lab L +5 to +11, FLUX3K also warmer). FLUX gets no mask and repaints the whole photo; compositing keeps its output only inside the region, so the region showed as a patch. Turning compositing off would make the whole face brighter, which ADR 0001 rates as no (whole-face tone) and the drift check rejects. Instead the runner now fits a per-channel gain and offset on a ring just outside the dilated region (width 0.05 W) and removes that shift from the model output before compositing (`compose.match_colour`, `colour_match: true` for FLUX2K4, FLUX3K and QWEN21, `colour_ring_frac_of_W` in `simulator_config.json`, tests in `sim/tests/test_colour_match.py`). Each record's notes keep the fitted values. Checked on P-08.FLUX2K4: the shift around the region went from +3.6/+6.0/+3.7 (RGB) to about +0.2; brightness inside the region went from +9.1 to +3.3 (part of what is left is the smoothing itself). Screenshot: `sim/data/screens/colour_fix_P08_FLUX2K4.png`.
   - **P-06 renamed** (owner, 2026-11-18): "콧대가 높아짐 / Nose bridge higher" became "콧대가 또렷해짐 / Nose bridge more defined", with one line in the description saying a front-facing photo shows a clearer bridge line rather than the height itself. Reason: a front view cannot show height. Fit, region and prompts are unchanged; with the new name, P-06.FLUX2K4's highlight-and-shading result counts as the right direction. Side or three-quarter views are future work. Spec footnote added under the treatment table.
   - **New prompts** (in place, still version 1, in both `sim/cells.json` and the working copy): P-01.FLUX2K4 (too strong: now a subtle crease, keep eye size, shape and brows), P-03.FLUX2K4 (mouth corners dropped: now keep the corners and the neutral expression), P-01.QWEN21 (crease barely visible: now a clearly visible fold just above the lash line).
   - **Method A**: P-06 amount 0.05 to 0.2 (too slight; still subtle at 1x, because a warp cannot add the highlight that makes a bridge look defined). P-07 warp now fades in over the top 60% of the jaw band (`top_taper_frac_of_region_height`), so the earlobe and sideburn ends are no longer pulled inward. Both were re-run on the practice face (`sim/data/screens/practice_methodA_zoom_after2.png`).
   - **Summary page**: cells that were never frozen (dropped B2, cells that failed practice) are left out of the summary page, so they do not show as "incomplete 0/5". The summary function keeps listing every cell by default (a protected test checks that); only the server's summary uses `skip_never_frozen=True` (`sim/tests/test_summary_never_frozen.py`).
   - Dropped after practice (not to be frozen): all B2 cells, P-03.QWEN21, P-06.QWEN21, P-07.FLUX2K4, P-07.QWEN21.
8. **Run the batch:** `batch`.
9. **Rate:** `serve --review`, then open `/review/review.html`. Finish rating before you open the summary (the lesson from F0).
10. **Read the summary** (`/review/summary.html`): proven cells, the chosen method per visible change, and treatments not proven (for example, decide whether to drop the Thermage trial).
11. Then the end-to-end manual check from the spec: one illustration per frozen cell on the practice face through the real runner, with seconds, peak memory and swap growth.

## Orchestration summary

(added by the orchestrator)

The feature was built by `/orchestrate-plan docs/simulator-plan.json`, sequential mode, on 2026-11-17. Every unit had its own worker and an independent critic. Each critic re-ran the checks itself, and nothing was taken on the worker's word. The critic line and the full nits list for every unit are stored in `docs/simulator-plan.json`.

### Units

| Unit | Main files | What the critic verified | Result |
|---|---|---|---|
| T1 Environment | `sim/requirements.in`, `.lock` | 2 exact pins added (fastapi 0.163.1, uvicorn 0.54.0); no existing pin or hash changed; hash-locked sync dry-run is clean; uvicorn smoke test on 127.0.0.1 | PASS |
| T2 Scaffold, config, strings | `sim/simulator/{paths,config}.py`, 4 config JSONs, `sim/strings.json` | about 50 broken configs rejected, each naming the field; visible changes and traits match the spec; 184 new ko/en keys with no need/필요/추천; old keys unchanged; data paths git-ignored | PASS |
| T3 Registry and fit | `sim/face_registry.json`, `registry.py`, `fit.py` | all 30 planned traits and 6 face prompts match the template; an unconfirmed trait never fits; AC-A4 reproduced | PASS |
| T4 Face input and regions | `face_input.py`, `regions.py`, `trait_sheet.py` | region masks equal F0 pixel for pixel; AC-A1–A3; real detector on the practice face: 1 face, frontal, 5/5 regions in bounds | PASS |
| T5 Labels, compose, drift | `labels.py`, `compose.py` | 288 random composites bit-exact beyond D; drift units identical to F0 (0..255, tolerance 0.01) | PASS |
| T6 Methods and worker | `methods/{base,method_a,fake}.py`, `worker.py` | AC-A8 at 3 sizes; worker survives raise, exit, hang, kill -9 and SIGSTOP without hanging; swap gate; offline variables; F0 jaw-warp sign bug found and fixed | PASS |
| T7 Cells, manifest, runner | `cells.py`, `manifest.py`, `runner.py` | AC-A5–A14. **1st pass FAIL**: a later batch re-ran drift-failed pairs (against ADR-0001). Fixed; 2nd pass PASS | PASS (after 1 fix) |
| T8 AI runners, register, measure | `methods/{sdxl_inpaint,flux2_klein,qwen_image,flux3_klein}.py`, `measure.py`, `model_register.json` | no model import on load; `ModelMissing` with zero network attempts; every weight re-hashed; the mflux findings confirmed in source; `sim/models` unchanged | PASS |
| T9 Ratings and summary | `ratings.py`, `summary.py` | AC-B3 table and AC-B4 rebuilt through `summarize()`; 13 kinds of bad answer rejected with file bytes unchanged; unrated or missing faces give incomplete, never proven | PASS |
| T10 Backend and fixture | `backend.py`, `fixture.py` | over real HTTP: blind items; 28 bad rating requests rejected; 934 simulator responses with no method leak; about 20 Host tricks get 403; listens on 127.0.0.1 only; path traversal gets 404 | PASS |
| T11 Owner commands | `__main__.py`, `commands.py`, `sim/COMMANDS.md` | 7 subcommands; `register` writes only the hash; `freeze` needs the typed id; `batch` refuses unfrozen cells; `serve` on 127.0.0.1 only | PASS |
| T12 Review viewer | `sim/viewer/*` | AC-S1/S2 screens opened; rate, reload and change answer reproduced; 27 items with no method leak; 375 px | PASS |
| T13 Simulator tab | `web/*` | `npm ci` and build OK (6 exact pins, audit 0); no `useEffect`; real-click run: gate locks every control (also when unchecked mid-flow); no method or practice-face leak; 375 px | PASS |
| T14 Integration and report | this file | 261 tests; git safety; intake `--check` re-run with identical numbers; every story and AC citation exists | PASS |

### What the orchestrator checked itself

- **Baseline.** At the start: HEAD `23da3d1`, clean tree, no `.venv`, so the baseline test command could not run. At the end: `.venv/bin/python -W ignore -m unittest discover -s sim/tests` gives `Ran 261 tests in 42.2s OK`. That is the 5 original F0 tests plus 256 new ones.
- **Git status.**
  - Modified tracked files: `docs/simulator-plan.json` (statuses), `sim/requirements.in`, `sim/requirements.lock` and `sim/strings.json`.
  - Everything else is new and untracked: `sim/simulator/`, `sim/viewer/`, `web/`, the configs, the tests, `sim/COMMANDS.md` and this report.
  - No image, log, ratings file or weight file appears. Nothing is staged or committed.
- **Main flow in the built-in browser**, on a fresh fictional fixture:
  1. Tab with the gate unchecked: every control is locked.
  2. Gate checked, face 1 picked: three treatments shown (one available, two greyed).
  3. Lip filler opened: region outline with "사람들이 흔히 문의하는 부위" wording, drag slider, and the "AI-generated illustration, not a prediction" caption.
  4. Review page: the Compare view and the one-question rating area.
  - A page-text scan found no method or practice name on either page.
  - Screenshots: `sim/data/screens/orch_01_tab_gate_locked.png`, `orch_02_tab_gate_checked_face01.png`, `orch_03_tab_lip_filler_region_slider_label.png`, `orch_04_review_compare_question.png` (all git-ignored).
- **One test-isolation fix after T7 passed.** `test_runner.py::test_ac_a12_worker_exit_fails_pair_then_restarts` started failing once this Mac's real swap rose above 1 GB (1172 MB), because the test used the real psutil swap reader. The T7 worker made the test helper inject a 0 MB reader by default; the swap-gate test still injects a high one. No assertion was weakened, and no product code changed.
- **Two false alarms from the stop hook.** These were timing collisions, not bugs. The hook's test run overlapped with a worker editing `runner.py` (T7 fix) and with screenshots being saved into `sim/data/screens/` (T13). Two tests snapshot that folder. Clean re-runs passed.

### Decisions made during the run (for you to confirm)

- **The batch skips unfrozen cells when you don't name any.** Naming an unfrozen cell is refused with `error.E_UNFROZEN_CELL`.
- **Seeds:** every pair uses `base_seed`, and the drift retry uses `base_seed + 1`.
- **A drift-failed record is permanent for its cell version** (ADR-0001). To regenerate, make a new version. Only crash, error and swap failures are re-run.
- **Practice ignores fit**, so every cell can be tuned on the one practice face.
- **A cell with any unrated or missing face is "incomplete"** and is never proven.
- **On the simulator tab, an unconfirmed trait shows as `no_example`** with a "features not confirmed yet" reason.
- **The rating API accepts only current-version blind items.**
- **English comments in `sim/viewer/` and `web/src/`.** Your rule asks for Korean comments on key code, but AC-S4 forbids any Hangul in page sources. The test files have Korean comments.

### Known limitations and main non-blocking nits

Everything here is listed per unit in `docs/simulator-plan.json` (`nits`).

- **Real-data and model steps are pending** (section 9). Unverified so far: real model runs, timings and memory; the FLUX 3 revision and license; the Qwen 4-bit format; all license readings.
- **Region drafts:**
  - P-06's minimum bound is tight (0.23–0.25% against 0.2%).
  - P-07's band covers the chin.
  - Method A's `bridge_raise` and `jaw_inward` warps have not been judged by eye.
- **methods.json:** the FLUX3K and QWEN21 step counts were set to mflux's recommended values on 2026-11-18 (see step 5); the QWEN21 working size is still a draft.
- **Robustness gaps:**
  - The worker's stdin write has no deadline for very large messages.
  - A malformed `manifest.json` gives a plain 500.
  - `_png_response` would serve any data-root file named in a tampered manifest.
  - `intake --check` prints `HASH DIFFERS` without failing.
  - A missing registry gives a raw traceback.
  - A note with a lone surrogate is safe over HTTP, but `ratings.py` alone raises.
- **UI:**
  - Side-by-side has only the small baked label strip, with no caption.
  - A note typed before an answer is lost if you move on.
  - Unchecking the gate mid-flow leaves the opened illustration visible, with all controls disabled.
  - The `/review/` static pages load without review mode; their API calls still return 404.
- **Report:** the path count in section 3 is 79 (80 with this report), and the memory figures in section 4 are MiB.

### Run diagram

```mermaid
flowchart LR
  S[Setup: plan, spec, ADRs, baseline] --> T1[T1 env] --> T2[T2 config + strings] --> T3[T3 registry + fit] --> T4[T4 face input + regions] --> T5[T5 labels + compose] --> T6[T6 methods + worker] --> T7a[T7 runner]
  T7a -- critic FAIL: drift re-run --> T7b[T7 fix] -- critic PASS --> T8[T8 AI runners + register]
  T8 --> T9[T9 ratings + summary] --> T10[T10 backend + fixture]
  T10 -. worker hit auth error, resumed .-> T10
  T10 --> T11[T11 commands] --> T12[T12 review viewer] --> T13[T13 simulator tab]
  T13 -. swap-dependent test isolated .-> T7b
  T13 --> T14[T14 integration + report] --> F[Orchestrator: tests, git, browser check, this summary]
```
