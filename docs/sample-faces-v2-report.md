# Sample faces v2: feature report

Written 2026-11-25 by plan unit T7 (integrated verification). Spec: `docs/sample-faces-v2-spec.md`. Plan: `docs/sample-faces-v2-plan.json`. ADRs: 0001, 0002, 0006, 0008, 0011, 0013.

## Summary

- All units passed: T1, T2, T3, T3b, T4, T5, T6. T5 and T6 each failed their first critic pass and passed after a fix.
- Full suite: `Ran 1162 tests in 354.536s`, `OK (skipped=3)` (the known skips). No rerun was needed.
- End-to-end run on a fictional scratchpad data root: **41 of 41 checks passed**. The run followed the owner's remake steps in `sim/COMMANDS.md`: backup, `archive-face face-05 --check`, `archive-face face-05`, `archive-face face-06`, new images, `register`, confirm by hand, `intake --check`, approve, `intake`, `tune`. Then the review backend was checked over HTTP.
- The data root mimicked the owner's: 44 old face-05 tuning records (3 of them klein 9B + LoRA), 31 tuning ratings, a P-03 placeholder on an old face-05 record, and face-02 kept.
- `git status` shows no image, log, ratings or manifest file. `sim/strings.json` and `web/` are unchanged (story 45). `SPEND.md` is unchanged. No paid call was made. `sim/data/` was not touched (mtime listing of its 923 files identical before and after this unit).
- The owner's real data has **not** been archived. The owner runs the remake steps (see "Next steps").

## Units

| Unit | Files | What the critic verified | Result |
|---|---|---|---|
| T1 | `sim/simulator/registry.py`, `sim/simulator/face_prompts_v2.py` (new), `sim/tests/test_registry_archive.py` (new) | Suite 1108 OK. `archived_faces` rules, each rejection names the field. `fill()` prompts hand-checked against the v2 doc. Live-entry validation identical to HEAD on 28 cases. | PASS |
| T2 | `sim/face_registry.json`, `sim/tests/test_registry_v2.py`, `sim/tests/test_registry_fit.py` (allowed edits), `sim/tests/test_registry_template_v2.py` (new) | Suite 1113 OK. face-02 entry identical to HEAD. Only face-05/06 prompts and notes, `archived_faces`, `_note`/`_fields` changed. 3 removed test lines all re-scoped, no face-02 check lost. 13 mutations (prompts, traits, archived_faces, doc drift) each fail a test. Fit: face-05 all five, face-06 four. | PASS |
| T3 | `sim/simulator/manifest.py`, `backend.py`, `runner.py`, `placeholders.py`, `commands.py` (freeze display), `sim/tests/test_archived_records.py` (new) | Suite 1125 OK. Blind items (both rounds), tuning latest record and run count, sweep and batch skips, placeholder warning and 404, freeze display all leave out archived records. `ratings.py` untouched; archived ratings byte-identical. Each filter reverted in a scratch copy fails a test. `put()` keeps archived finals. Escalated: `summary.py` still listed archived tuning runs. | PASS |
| T3b | `sim/simulator/summary.py`, `sim/tests/test_summary_archived.py` (new) | Added by the orchestrator with the owner's approval (see "Owner decisions"). Suite 1140 OK. Both summary record loops use `current_records`. Live HTTP `/api/review/summary` on a fictional root: archived tuning entries and ids absent; an archived final drops out of the pass-line count. Each filter reverted fails a test. No change when nothing is archived. | PASS |
| T4 | `sim/simulator/face_input.py`, `runner.py`, `measure.py`, `sim/tests/test_face_input_stale.py` (new), fixture helper in `test_runner_v2.py`, `test_runner.py`, `test_measure_views.py` (owner-approved) | Suite 1134 OK. The three fixture diffs touch only `write_face_input` (owner-approved). Stale skip and message, restore, missing hash, `tune` exit 2 tested. Junk meta never crashes. Front and profile not mixed. 5 of 6 mutations caught. T3 runner edits intact. | PASS |
| T5 | `sim/simulator/archive.py` (new), `commands.py`, `paths.py`, `sim/tests/test_archive_face.py` (new) | **1st pass FAIL:** the ratings file path ignored the backend's default-root rule, so the final-rating refusal could be skipped. Fixed: the path now uses `backend.resolve_paths`. 2nd pass: suite 1162 OK. All refusals exit 2 with the tree unchanged (incl. junk ids, registry, manifest, ratings). Moves keep inode and hash. Archived entry is a deep copy; live entry reset per spec. Only face-05 records marked; face-02 byte-identical. Rollback on moves 1/3/18, on manifest and registry save failures and double failures. Second dated archive. Faces folder outside the root. Default registry = data-root registry. | PASS (2nd pass) |
| T6 | `sim/COMMANDS.md` | **1st pass FAIL:** COMMANDS.md said `tune` skips right after archiving, but it exits 2 `E_NO_TUNING_FACE`. Fixed. 2nd pass: suite 1162 OK. Every documented command and flag runs on a temp root. 11 remake steps in story-39 order, backup first. The `cp` line covers config, registry, manifest and ratings at the real paths. "Faces to make first" points face-05/06 at the v2 doc and face-02 at the old template. Tune-after-archive text matches live runs. | PASS (2nd pass) |
| T7 | `docs/sample-faces-v2-report.md` (this file) | Integrated run, full suite, git and `sim/data` checks (below). No source file changed. | see "Orchestrator checks" |

## Stories 1-45: how each was verified

"Test" = an automated test in the suite. "E2E" = the scratchpad end-to-end run in this unit. "Code reading" = checked only by reading code (marked **code reading only**).

| # | Story (short) | How verified |
|---|---|---|
| 1 | One command archives a face | Test `test_archive_face.ArchiveTest.test_moves_marks_resets_and_reports`; E2E (face-05 and face-06 archived, exit 0) |
| 2 | Old front and profile images moved, not deleted | Test (same hash in archive, old place empty); `ScopeTest.test_archive_module_never_deletes`; E2E (all 18 face-05 files in `archive/face-05-2026-11-25/` with the same hashes) |
| 3 | Old face inputs and intake overlays kept | Test `test_moves_marks_resets_and_reports`; E2E (`face_inputs/...` and `overlays/intake/...` lines in the move list) |
| 4 | Old registry entry recorded in full | Test (archived entry equals the old entry, deep copy); T1 tests on `archived_faces` fields; E2E (`archived_faces` has face-05 and face-06) |
| 5 | Each archive carries its date | Test `RefusalTest.test_second_run_same_day_is_refused`, T5 critic ran a second dated archive; E2E (`face-05@2026-11-25`) |
| 6 | Live entry reset (no hashes, dates, status; traits unconfirmed; checks empty; v2 prompts) | Test `test_moves_marks_resets_and_reports` with `expected_reset`; E2E (`reset ...` line; `register` then records new hashes) |
| 7 | Refuse when the face has a final record or final rating | Tests `test_face_with_final_record`, `test_face_with_final_round_rating`, `DefaultRootFilesTest` (the T5 1st-pass fix) |
| 8 | Refuse an unknown face id | Test `test_unknown_face_id` |
| 9 | Refuse when the dated archive folder exists | Tests `test_existing_archive_folder`, `test_second_run_same_day_is_refused` |
| 10 | Print every file moved and record marked | Test (one `moved` line per file); E2E (18 `moved` lines, 44 `mark` lines incl. the 3 LoRA records) |
| 11 | `--check` prints the plan and writes nothing | Test `test_check_prints_same_plan_and_writes_nothing`; E2E (file tree hashes identical after `--check`) |
| 12 | Works when one view is missing | Test `test_half_made_face_lists_missing_files_as_not_present` |
| 13 | All-or-nothing as far as files allow | Tests `RollbackTest` (3rd move, registry save, manifest save failures); T5 critic also forced failures on moves 1 and 18 and double failures. Ctrl-C mid-archive is **not verified** (see "UNVERIFIED") |
| 14 | Tell the owner when a placeholder points at an archived record | Test `test_moves_marks_resets_and_reports`; E2E (`placeholder for P-03 points at archived record 46c8e062c827da69: ...`) |
| 15 | Other faces untouched (face-02) | Test `test_face_02_is_byte_identical`; E2E (face-02 files byte-identical, registry entry unchanged) |
| 16 | Records of the archived face marked | Test; E2E (all 44 records carry `archived_face=face-05@2026-11-25`) |
| 17 | Archived records left out of the blind tuning round | Test `test_archived_records.ReviewTest.test_blind_items_leave_out_archived_records_in_both_rounds`; E2E (44 tuning items before, only the 1 new item after) |
| 18 | Archived records left out of the tuning results | Test `test_tuning_results_show_latest_current_record_and_count_current_runs`, `test_summary_archived`; E2E (9 cells before, only `P-03.FW` after) |
| 19 | Run count counts only new-face runs | Same tests; E2E (`P-03.FW` runs = 1) |
| 20 | LoRA sweep's same-setting skip ignores archived records | Test `SweepSkipTest.test_archived_same_setting_runs_again_current_one_is_skipped` (fake LoRA worker). Not run in E2E (no LoRA worker in the scratchpad run) |
| 21 | Final batch's done-skip ignores archived records | Test `BatchSkipTest.test_archived_final_does_not_block_a_new_final` |
| 22 | Placeholder on an archived record ignored, with a warning | Test `PlaceholderTest`; E2E (control before archive: `lip_filler` available with placeholder; after: not listed, 404, warning `P-03: illustration 46c8e062c827da69 is on archived face face-05@2026-11-25, entry ignored`) |
| 23 | 31 old tuning ratings kept unchanged | Test `test_old_ratings_stay_byte_identical_and_cannot_be_rerated`; E2E (ratings file byte-identical after both archives and after serving; after a new rating all 31 old entries equal, archived record re-rate refused with 400) |
| 24 | Old illustration files kept where they are | Test `BatchSkipTest`; E2E (all 264 old illustration/original/overlay files in place, same hashes) |
| 25 | Cells keep prompts, versions, LoRA settings, frozen state | `config/cells.json` byte-identical to the backup after archive, register, intake and tune: checked by hand (cmp) on the E2E root, not asserted by the script. `archive.py` never opens `cells.json`: **code reading** |
| 26 | `register` accepts new images after archiving | Test `AfterArchiveTest.test_register_accepts_new_images_but_still_guards_approved_faces`; E2E (`recorded face-05 front ...`, exit 0) |
| 27 | `register` still refuses a changed image of an approved face | Same test; existing `test_registry_v2.test_changed_view_of_approved_face_is_refused` |
| 28 | `intake --check` runs detection, view check and region checks on new images | Test `test_end_to_end_archive_register_intake_tune`; E2E (fixture detector, not MediaPipe: see "UNVERIFIED") |
| 29 | `intake` writes fresh face inputs and overlays | Test; E2E (new face-05 front `meta.json` carries the new image hash) |
| 30 | Runner refuses a face input whose hash differs | Tests `test_face_input_stale.StaleTuneTest`, `StaleMeasureTest` |
| 31 | Fit report uses the new confirmed traits | E2E console's printed fit lines from `intake --check` and `intake` after confirming the v2 traits (face-05 fits all five, face-06 four): **printed output, not asserted** |
| 32 | Trait sheet shows the new faces | E2E (`trait sheet: ... (rows: face-02 front, ..., face-06 profile)`). The image itself was not looked at: **printed line only** |
| 33 | face-05 stays the tuning face, no setting change | E2E (`tuning_face` is face-05; `tune P-03.FW` ran on the new face-05); `git diff` shows no change to `sim/simulator_config.json` |
| 34 | `tune` refuses when the tuning face is not approved or has no input | Test `StatusNullTest.test_tune_with_status_null_exits_2`, `test_no_face_input_is_plain_skip_without_stale`; E2E (`tune` right after archiving: exit 2 `E_NO_TUNING_FACE`) |
| 35 | Committed template pre-fills face-05/06 from the v2 doc | Tests `test_registry_v2.test_v2_faces_are_the_v2_doc_text_verbatim`, `test_registry_fit.test_v2_face_prompt_is_v2_template_filled_with_row_phrases` |
| 36 | face-02's committed entry unchanged | Tests `test_prompts_are_the_template_text_verbatim`, `test_face_prompt_is_template_filled_with_row_lines`; T2 critic diffed against HEAD |
| 37 | Committed registry starts with an empty archived list | Test `test_registry_template_v2.test_archived_faces_is_an_empty_list` |
| 38 | Archived entries validated as strictly as live ones | Tests `test_registry_archive.ArchivedFacesTest` (21 tests) |
| 39 | `COMMANDS.md` lists the remake steps in order | T6 critic ran every documented command on a temp root; E2E followed the steps. Wording: **code (doc) reading** |
| 40 | "Faces to make first" points at the v2 prompts | **Doc reading only** (T6 critic and this unit) |
| 41 | Archive folder and images git-ignored | Test `ScopeTest.test_archive_folder_is_git_ignored`; `git check-ignore` on `sim/data/archive/face-05-2026-11-25/faces/face-05.png` -> `.gitignore:25:sim/data/` |
| 42 | No code path deletes an image, record or rating | Test `test_archive_module_never_deletes` (scans `archive.py`); E2E (all files present after the run). Other edited modules: **code reading only** (T3, T3b, T4 add filters, no delete calls) |
| 43 | Pre-consult adult never sees an archived-face image | Test `PlaceholderTest` (no response contains the record id or file names); E2E (`/api/sim/faces/face-05` lists no `lip_filler`, its image routes 404). Face thumbnails serve the current registered file: **code reading only** |
| 44 | v2 doc parsed by tests | Tests `test_registry_archive.FacePromptsV2Test`, `test_registry_v2`, `test_registry_fit` (v2 rows); T2 critic's doc-drift mutations failed tests |
| 45 | No change to user-facing strings | `git diff sim/strings.json web/` empty |

## Manifest-reader and face-input-loader audit

Manifest readers (T3 + T3b):
- **Filtered (leave out archived records):**
  - `backend._blind_records`: both rounds, the rating valid-ids, and review image access;
  - `backend` tuning results (and their image access);
  - `backend` `face_treatments` (`is_current` guard);
  - `placeholders.valid_records` (logs a warning naming the archive id);
  - `runner._same_setting_done` (sweep skip);
  - `runner._execute`: `find_pair(current_only=True)`, and `manifest.put` never replaces an archived final;
  - `commands` freeze display;
  - `summary._tuning_results` and the summary's final-record loop (T3b).
- **Not filtered, on purpose:** `ratings.rateable_ids`, so old ratings stay valid in the ratings file.
- **Test builder only:** `fixture.py`.
- **Read no manifest records:** `measure`, `lora_*`, `agent_routes`, `worker`, `cells`, `training_faces`, `compose`, `paths`, `lora_pack`, `sim/agent`.

Face-input loaders (T4):
- **Hash-checked:** `runner._plan` / `_has_both_inputs` and `measure.tuning_face_inputs`.
- **Display only, not hash-checked (out of scope):** `backend.py:411` (`load_face_input`), `summary.py:498` (`load_face_input`), `trait_sheet.py:104` (`load_face_input`). `backend.py:642` and `summary.py:493` only call `face_input_exists` (no load).
- **Intake's own loads (harmless):** `commands.py:285` and `commands.py:341` load the face input that `intake` has just written.
- For the display-only loads: `archive-face` moves the old inputs away, so only a hand-edited registry could reach a stale input there.

## End-to-end run (scratchpad, fictional)

Script: the scratchpad `t7_e2e.py` (throwaway, not in the repo). Full console: the scratchpad `t7-e2e-console.txt`. Commands ran in-process through `commands.main` with the fixture detector (drawn shapes, no MediaPipe), like the tests. Every command got `--data-root`, `--config-dir` and `--registry` on the scratchpad. The placeholder list was a temp file (same patching as the tests); `sim/placeholders.json` was not edited. The review backend ran as a real uvicorn server on `127.0.0.1`. Paths below are shortened to `<root>`. Quoted command lines drop the console's `[--data-root/--config-dir/--registry = scratchpad]` suffix, and `...` marks left-out lines.

Before archiving (control):
```
GET /api/review/items?round=tuning -> 200, 44 item(s)
GET /api/review/tuning -> 200, 9 cell(s): {'P-01.QWEN21': 6, 'P-03.QWEN21': 8, 'P-03.FLUX3K': 6, 'P-03.FLUX2K4': 5, 'P-06.A': 5, 'P-06.QWEN21': 6, 'P-07.QWEN21': 5, 'P-01.FLUX2K9L': 1, 'P-03.FLUX2K9L': 2}
GET /api/sim/faces/face-05 -> 200, treatments: {'lip_filler': ('available', True)}
```

Backup and archive:
```
$ mkdir -p backup-$(date +%F); cp -R config face_registry.json manifest.json ratings.json backup-$(date +%F)/
  config
  face_registry.json
  manifest.json
  ratings.json
CHECK ok   backup copy exit 0
$ python -m simulator archive-face face-05 --check
  check only: nothing is written
  move        front image              faces/face-05.png -> archive/face-05-2026-11-25/faces/face-05.png
  ...
  mark        record 15e03a792587f910 (tuning P-01.FLUX2K9L v1, ok) archived_face=face-05@2026-11-25
  mark        record 487ae834d45bb7a7 (tuning P-03.FLUX2K9L v1, ok) archived_face=face-05@2026-11-25
  mark        record 3d1a468958ae9f3a (tuning P-03.FLUX2K9L v1, ok) archived_face=face-05@2026-11-25
  placeholder for P-03 points at archived record 46c8e062c827da69: remove that line from placeholders.json and re-pick later
  reset       face-05 in face_registry.json: hashes, dates, status and owner checks to null; traits to the v2 planned values (unconfirmed); face prompts from the v2 doc; follow-ups emptied; old entry kept in archived_faces as face-05@2026-11-25
  check only: 18 file(s) would move, 44 record(s) would be marked; nothing was written
  -> exit 0
$ python -m simulator archive-face face-05
  ...
  archived face-05 as face-05@2026-11-25: moved 18 file(s) to <root>/archive/face-05-2026-11-25, marked 44 record(s), registry saved to <root>/face_registry.json
  next: make the new images with the v2 prompts, put them in the faces folder, then run register
  -> exit 0
$ python -m simulator archive-face face-06
  archived face-06 as face-06@2026-11-25: moved 18 file(s) to <root>/archive/face-06-2026-11-25, marked 0 record(s), registry saved to <root>/face_registry.json
  -> exit 0
$ python -m simulator tune P-03.FW
  error: tuning face 'face-05' (simulator_config.json tuning_face) is not an approved rated face in the registry [error.E_NO_TUNING_FACE]
  -> exit 2
```

Register, intake check, intake, tune (new drawn images placed first):
```
$ python -m simulator register
  same     face-02 front          face-02.png ee322d276336
  same     face-02 profile        face-02-90.png 8458655b9870
  recorded face-05 front          face-05.png cf8f7487c74a
  recorded face-05 profile        face-05-90.png a702a79c0722
  recorded face-06 front          face-06.png daa399b9800b
  recorded face-06 profile        face-06-90.png 80a56ebe8be2
  saved 4 hash(es) to <root>/face_registry.json
  -> exit 0
$ python -m simulator intake --check
  face-05        status=None, hash matches, 0.0 s: one face, frontal (offset 0.00% of W), regions all in bounds
  face-05 (profile) status=None, hash matches, 0.0 s: one face, profile facing the right edge (offset 100.00% of span), regions all in bounds
  face-05        lip_filler           P-03   fits          lips=thin                        ok front 0.51%, profile 0.32%
  ...
  checked 6 file(s) (front and profile); swap used at end: 0 MB
  -> exit 0
$ python -m simulator intake
  face-05        ok       front view, frontal offset 0.00% of W, 0.0 s, face input <root>/face_inputs/face-05/front, 5 overlays in ...
  face-05        ok       profile view, profile offset 100.00% of span, facing the right edge, 0.0 s, ...
  trait sheet: <root>/trait_sheet.png (rows: face-02 front, face-02 profile, face-05 front, face-05 profile, face-06 front, face-06 profile)
  -> exit 0
$ python -m simulator tune P-03.FW
  tuning face-05 P-03.FW v1: ok
  tuning: planned 1, ran 1, ok 1, failed 0
  -> exit 0
```

Review backend after the remake:
```
GET /api/review/items?round=tuning -> 200, 1 item(s): ['2361100260cf41eb']
GET /api/review/items?round=final -> 200, 0 item(s): []
GET /api/review/tuning -> 200, cells: {'P-03.FW': ('2361100260cf41eb', 1)}
GET /api/review/summary -> 200, 5296 bytes, archived ids present: 0
GET /api/review/images/<archived id>/front/illustration -> [404]
POST rating on archived record -> 400 {'error': 'error.E_UNKNOWN_ILLUSTRATION'}
POST rating on new record -> 200
GET /api/sim/faces/face-05 -> 200, treatments: {}
GET /api/sim/faces/face-05/treatments/lip_filler/front/illustration -> 404
log WARNING: placeholder list placeholders.json: P-03: illustration 46c8e062c827da69 is on archived face face-05@2026-11-25, entry ignored
E2E RESULT: ALL CHECKS PASSED
```

Other checks in the same run: face-02 files and registry entry byte-identical; ratings file byte-identical after both archives and after serving; all 264 old illustration, original and overlay files in place with the same hashes; `config/cells.json` byte-identical to the backup (checked by hand with cmp, not by the script); after a new rating, all 31 old entries unchanged (32 in all).

## Owner decisions taken during the run

- **T3b added.** The T3 critic found that `summary.py` still listed archived tuning runs on the summary page (`lora_comparison`) and would count archived finals. The orchestrator added T3b, with the owner's approval, to filter both.
- **Fixture-only edit in three existing tests (T4).** The owner approved a change to `sim/tests/test_runner_v2.py`, `test_runner.py` and `test_measure_views.py`: only `write_face_input` now writes an `image_sha256` that matches the fixture registry hash. No assertion changed.
- During the run, another owner session committed LoRA run records (`78ca3ba` P-03x9B, `7a1139b` P-01x4B). They are unrelated to this feature.

## Known limitations and non-blocking nits

From the critics (`plan.json` "nits"):
- T1:
  - archived `role`/`status` are not text-checked (a `data:` URL is accepted there);
  - the folder rule accepts `.`, `./x`, `~/x` and a trailing slash;
  - `_DATE_RE` uses `$`, so a trailing newline passes (pre-existing);
  - `fill` relies on `TRAIT_VALUES` order (`fits`, `has`);
  - a short face row raises `IndexError`, not `ConfigError`;
  - an archived hash may not equal any live hash, and `entry.id` must equal `face_id` (rules beyond the brief).
- T2:
  - `md_table`/`parse_v2`/`V2_TRAIT` are duplicated in two test files;
  - the old-template loops in `test_registry_fit` would pass vacuously if the face-02 row vanished (pre-existing);
  - `_note` was reworded beyond the brief (accepted: the old wording had become false).
- T3:
  - no test for the backend `face_treatments` `is_current` guard;
  - the freeze display builds an ad-hoc `{records: ...}` dict to reuse a query;
  - `OPTIONAL_RECORD_FIELDS` is declared but unused;
  - `manifest.put()` now appends instead of replacing when only an archived final shares the pair key (beyond the brief, accepted).
  - The escalated `summary.py` gap was fixed in T3b.
- T3b: the new test covers the summary builder, not the HTTP endpoint (the critic checked HTTP by hand; this unit's E2E also checked it).
- T4:
  - the null-registered-hash guard (`face_input.py:284`) is not pinned by a test (a mutation survives);
  - display-only loaders read face inputs without the hash check (see the audit);
  - with one view missing and the other stale, the stale view is not named;
  - `_has_both_inputs` is now an unused wrapper;
  - the stale message is duplicated in `runner.py` and `measure.py`;
  - there is no CLI batch stale test and no both-views-stale test (checked by hand).
- T5:
  - `archive-face` imports `backend` (needs fastapi, about 0.5 s); the rule could move to `paths.py` later;
  - `Env.cmd` patches `placeholders.default_path` for every command in the test file;
  - with no `face_registry.json` in the data root, it would rewrite the committed `sim/face_registry.json` (same as `register`);
  - rollback catches `Exception` only, so Ctrl-C mid-move leaves files moved;
  - empty source folders remain after archiving;
  - the `commands.py` docstring says eight commands while `COMMANDS` lists seven (`archive-face` is in `EXTRA_COMMANDS`);
  - the committed `sim/placeholders.json` points P-03 at `de56da8f5aba987b`. If that is an old face-05 record, the owner's real run prints the reminder.
- T6:
  - the "Faces to make first" closing line still says to record each view's exact prompt (archive already fills it);
  - the backup `cp` prints an error if any of the four files is missing.

## UNVERIFIED

- **`profile_limit_frac` on everyday-scene profiles.** The owner learns this only from `intake --check` on the real new images.
- **Real ChatGPT images.** All images here were drawn shapes.
- **Real MediaPipe detection.** The E2E run and the tests use the fixture detector. Whether landmarks are found in both views of the new faces is unknown until the owner's `intake --check`.
- **Cross-device moves.** The T5 critic tried a faces folder outside the data root, but on the same disk. A faces folder on another volume than the data root (a move across devices) was not tried.
- **Ctrl-C mid-archive.** Rollback catches `Exception` only. An interrupt between moves would leave some files moved and the registry and manifest unchanged. Undo by moving the listed files back by hand, or restore from the backup.
- The LoRA sweep re-run on the new face-05 was checked only by the test with a fake LoRA worker, not by a real klein run.

## Next steps for the owner

Follow `sim/COMMANDS.md`, "Remake a face (archive-face)", "Remake steps, in order". Run from `sim/` on the real data root. You run these, not an agent:

1. Back up:
   ```
   mkdir -p data/backup-$(date +%F)
   cp -R data/config data/face_registry.json data/manifest.json results/ratings.json data/backup-$(date +%F)/
   ```
2. `../.venv/bin/python -m simulator archive-face face-05 --check`. Read the plan: expect 44 `mark` lines and possibly the P-03 placeholder reminder. Then run `archive-face face-05`.
3. `archive-face face-06 --check`, then `archive-face face-06`.
4. Make the four images with `docs/sample-face-prompts-v2.md` and save them in `sim/data/faces/`. Add follow-ups and dates in the registry.
5. `register`.
6. Confirm traits and owner checks by hand. Leave `status` empty.
7. `intake --check`. This is where `profile_limit_frac` and real detection get checked.
8. Approve (`status: approved`).
9. `intake`. Look at the overlays.
10. Later, re-pick the P-03 placeholder (remove the line `archive-face` names from `sim/placeholders.json`).
11. `tune` on the new face-05.

After the run, read this report and commit the feature (the owner commits; agents do not).

## Orchestrator checks

Run by the orchestrator itself on 2026-11-25, after every unit passed:

- **Full suite:** `.venv/bin/python -W ignore -m unittest discover -s sim/tests` gave `Ran 1162 tests in 353.409s`, `OK (skipped=3)`. The baseline before this feature was 1082 OK (skipped=3): 80 tests were added, with no failure and no new skip.
- **git status:** 17 files are modified (580 insertions, 61 deletions). The new files are `archive.py`, `face_prompts_v2.py`, 7 test files and the 4 feature docs. There is no PNG/JPG, log, ratings or manifest data file. HEAD is `7a1139b`; the two LoRA commits (`78ca3ba`, `7a1139b`) came from another session.
- **Protected files:** `git diff HEAD` is empty for `sim/strings.json`, `web/`, `SPEND.md`, `GLOSSARY.md`, `docs/adr/`, `sim/placeholders.json` and `sim/cells.json`.
- **Existing tests:** `git diff --stat sim/tests` shows only the five files the owner allowed. `test_registry_v2.py` and `test_registry_fit.py` are the spec's allowed edit (T2). `test_runner_v2.py`, `test_runner.py` and `test_measure_views.py` have 5 lines each, the fixture-only edit approved during T4.
- **Real data:** the file listing of `sim/data/` (923 files, mtimes) is identical before and after T7. During T4 the orchestrator listed the keys of `sim/data/face_inputs/*/meta.json` without changing anything: every real face input stores `image_sha256`, so the new stale check does not lock out the owner's current inputs. No unit ran a command against `sim/data/` or wrote to the committed registry. One read-only `--check` during T6 fell back to the committed registry; that file's mtime is still the T2 edit time.
- **Command:** `python -m simulator archive-face --help` (from `sim/`) shows `FACE`, `--check`, `--data-root`, `--config-dir` and `--registry`. The top-level `--help` lists `archive-face`.
- **No browser screenshot:** this feature changes no web page or strings. The review API behaviour (blind items, tuning results, summary, placeholder 404) was checked over HTTP by the T3, T3b and T7 critics on fictional data roots.

### Run diagram

```mermaid
flowchart LR
  B[Baseline 1082 OK] --> T1[T1 registry archive + v2 reader: PASS]
  T1 --> T2[T2 registry template v2: PASS]
  T2 --> T3[T3 current-record rule: PASS]
  T3 -->|critic found summary.py gap| D1{{Owner: add T3b}}
  T3 --> P[[Pause 18:43, lid closed]]
  P --> T4w[T4 worker stops: 3 fixtures lack hash]
  T4w --> D2{{Owner: fixture-only edit}}
  D2 --> T4[T4 stale face-input guard: PASS]
  D1 --> T3b[T3b summary filter: PASS]
  T4 --> T3b
  T3b --> T5a[T5 archive-face: FAIL ratings path]
  T5a --> T5[T5 fixed: PASS]
  T5 --> T6a[T6 COMMANDS.md: FAIL tune sentence]
  T6a --> T6[T6 fixed: PASS]
  T6 --> T7a[T7 report: FAIL stale id]
  T7a --> T7[T7 fixed: PASS]
  T7 --> F[Final suite 1162 OK]
```
