# Report: real faces, upload check and rename (2026-11-27)

Plan: `docs/real-faces-and-rename-plan.json` · Spec: `docs/real-faces-and-rename-spec.md` · ADRs 0017, 0018.

All ten build units passed an independent critic. T5 needed a second pass, and every other unit passed on the first. T11 (integration and this report) was done by the orchestrator.

## Final checks

- **Full suite:** `.venv/bin/python -W ignore -m unittest discover -s sim/tests` ran 1625 tests, OK (skipped=3). The baseline was 1451 OK (skipped=3).
  - The suite was run in full twice: after Part A (1529 OK), and at the end. Per the owner's decision (2026-11-26), units in between ran targeted tests only.
- **Web build:** `npm run build` in `web/` succeeds.
- **Committed files hold nothing real:**
  - `sim/simulator_config.json` has `show_real_faces: false` and `real_run_minutes: null`.
  - `sim/face_registry.json` has no role `real` entry.
- **`git status`:**
  - It shows only source, tests, `README.md`, `web/public/favicon.svg` and the plan status.
  - There are no logs, ratings, databases, `.env` files or real photos.
  - Screenshots are under the git-ignored `sim/data/screens/real-faces/`.
  - The planning docs were committed by the owner during the run (`933eeb8`).

## Units

| Unit | Main files | What the critic verified | Result |
|---|---|---|---|
| T1 strings | `sim/strings.json`, `test_real_faces_strings.py` | 21 keys in ko/en match the ADR 0017 wording, hand-compared and mutation-tested. No banned words. No 봉합/stitch in any UI string. | PASS |
| T2 registry | `registry.py`, `test_registry_real.py` | Front-only faces and the `real` role work. A real face in the committed template is refused on load and save, including relative paths, symlinks and archived entries. `approved_rated_faces` never returns a real face. | PASS |
| T3 register/intake | `commands.py`, `COMMANDS.md`, `test_intake_front_only.py` | AC-1 holds for rated and real front-only faces. A two-view face gives byte-identical output and files to HEAD. No path writes a real face into the template. | PASS |
| T4 real-batch | `manifest.py`, `runner.py`, `labels.py`, `commands.py`, `test_real_batch.py` | `run_locally is True` gates both paths. Dispatch is local only. The summary and chosen methods stay identical with real records added. The real original carries the `label.real_original` strip. | PASS |
| T5 real round | `ratings.py`, `backend.py` (review), `sim/viewer/*`, `test_real_round.py` | AC-6 and AC-14 hold. Cross-round save tricks get 400. The old two-round ratings file loads and is not rewritten. The front-only item shows one pair. Pass 2 fixed AI-face wording on the real round. | PASS (2nd) |
| T6 /api/sim | `config.py`, `simulator_config.json`, `backend.py`, `placeholders.py`, `test_real_faces_sim_api.py` | A 24-case live script covered: switch off gives 404, the safety path gives 403, and the listing order is right. AC-10 availability holds, overrides work, and front-only profile requests give 404. `open_target` excludes real faces, and no other route reaches real images. | PASS |
| T7 photo-check | `face_input.py`, `backend.py`, `commands.py`, `test_photo_check.py` | A 92-check live script passed. The data root, accounts DB and TMPDIR were unchanged. Nothing was logged and there was no non-loopback traffic. Decompression bombs are refused before decoding. The lazy MediaPipe path was checked in a real `serve`. | PASS |
| T8 web picker | `FacePicker.jsx`, `ViewSwitcher.jsx`, `SimulatorTab.jsx`, `TreatmentView.jsx`, `ComparisonBox.jsx`, `test_web_real_faces_static.py` | Checked in the browser in light, dark and 375px, and by keyboard. The badge is at full strength. 측면 is disabled with its note. All three modes work, including a real drag of the split slider. No "AI 생성 얼굴" appears on a real face. | PASS |
| T9 upload panel | `UploadPanel.jsx`, `camera.js`, `FacePicker.jsx`, `SimulatorTab.jsx`, `api.js`, `test_web_upload_placeholder_static.py` | The card comes last. The hints and the pass line show, and `minutes=null` renders cleanly. With a fake stream, the camera stops on capture, close, Escape, tab leave and a late grant. The photo goes only to `/api/sim/photo-check`. Nothing is put in storage. | PASS |
| T10 rename | `Logo.jsx`, `App.jsx`, `main.jsx`, `index.html`, `public/favicon.svg`, `README.md`, `test_rename_static.py` | 26 mutations were caught. The agent files never use the name. Nothing was renamed. The tab title is exact and the favicon serves as `image/svg+xml`. Header checked in light, dark and 375px. | PASS |
| T11 integration | this report | The orchestrator ran the full suite and its own browser pass (below). | done |

## Changed existing tests (all approved by the owner)

| File and line | Change | Why | Approval |
|---|---|---|---|
| `sim/tests/test_registry_v2.py:201, 204` | `"both views"` → `"every present view"` | New approval message: profile is optional | ADR 0017, plan note |
| `sim/tests/test_registry_v2.py:217-218` | missing-view check moved from profile to front | A missing profile is now valid | ADR 0017, plan note |
| `sim/tests/test_registry_v2.py:260` | `ROLES == ("rated", "real")` | `ROLES` gained `real` | Owner in chat (2026-11-27) |
| `sim/tests/test_web_static.py` (`test_no_file_input`) | skip `web/src/UploadPanel.jsx` only | The upload slots need a file input | Owner in chat: "Exempt UploadPanel only" |

No other existing test was edited or deleted.

## Strings added beyond T1 (owner-approved in chat)

- `round.real`: 실제 인물 라운드 / Real-person round (T5)
- `view.review_title_real`: 예시 그림 평가(실제 사진) / Rate illustrations (real photo) (T5)
- `rating.hint_views` (ko only): 예 = 있는 방향 중 한쪽 이상에서 1배로 보임 · 있는 방향 모두 부위·방향 맞음·밖은 그대로·자연스러움 (T5)
- `upload.camera_unavailable`: 카메라를 쓸 수 없어요. 사진 파일을 골라 주세요. / The camera is not available. Choose a photo file. (T9)
- `app.title`: 심심 (Seam-Sim) / Seam-Sim (T10, ADR 0018)

**For owner review:** the worker wrote these texts itself; they are not in the ADR.
- ko: `label.real_original` (원본(실제 사진)), `upload.slot.*`, `upload.button.*`, `upload.checking`, and the reworded `tab.no_upload`.
- All English texts for the new keys.

## User stories → evidence

| Stories | Unit | Evidence |
|---|---|---|
| 1-10 (register, approve, intake for a front-only face) | T2, T3 | `test_registry_real.py`, `test_intake_front_only.py`; critics' own scripts |
| 11-16 (`real-batch`, local only, timing, `kind real`) | T4 | `test_real_batch.py` (incl. subprocess import guard); critic read the dispatch |
| 17-21 (real round, one pair, summary ignores it) | T5 | `test_real_round.py`; critic screenshots `t5-critic*.jpg` |
| 22-23 (never to APIs / LoRA / builder) | T4, T6, T7 | Import guards, `run_locally is True`, `approved_rated_faces` only in batch/tune/training; no other route serves real images |
| 24 (sample face unchanged) | T3, T4, T8 | HEAD-vs-now byte comparison (T3); sample-face screenshots (T8) |
| 25-28, 31, 32, 35, 38-40 (switch, listing, labels, availability, 404/403, chat offer) | T6, T8 | `test_real_faces_sim_api.py`; T6 live script; T8 screenshots |
| 29, 30, 33, 34, 36, 37 (badge, disabled 측면, modes, safety path) | T8 | `test_web_real_faces_static.py`; `t8-*.jpg`, `t8-critic-*.jpg` |
| 41-46, 51-54 (upload card and panel) | T1, T9 | `test_web_upload_placeholder_static.py`; `t9-*.jpg`, `t9-critic-*.jpg` |
| 47-50 (photo-check endpoint) | T7 | `test_photo_check.py`; T7 critic live script |
| 55-62 (rename, logo, favicon, README, agent untouched) | T10 | `test_rename_static.py`; `t10-*.jpg`, `t10-critic-*.jpg` |

## Acceptance criteria → evidence

| AC | Unit | Evidence |
|---|---|---|
| AC-1 | T3 | `test_intake_front_only.py`, plus the critic's own script |
| AC-2 | T2 | `test_registry_real.py` (template vs working path) |
| AC-3 | T4 | `test_real_batch.py` |
| AC-4 | T4 | `test_real_batch.py` |
| AC-5 | T4 | `test_real_batch.py` |
| AC-6 | T5 | `test_real_round.py`, plus the critic's adversarial script |
| AC-7 | T3, T4 | Existing v2 tests pass; full suite passes |
| AC-8 | T6 | `test_real_faces_sim_api.py`, plus the critic's live script |
| AC-9 | T6 | Same as AC-8 |
| AC-10 | T6 | Same as AC-8 |
| AC-11 | T6 | Same as AC-8 |
| AC-12 | T6 | Same as AC-8 |
| AC-13 | T7 | `test_photo_check.py`, plus the critic's 92-check script |
| AC-14 | T5 | `test_real_round.py`; review screenshots |
| AC-15 | T1, T10 | `test_real_faces_strings.py`, `test_rename_static.py` |
| AC-16 | T8, T9 | Static tests (`data-safety-text`) |
| AC-17 | T8, T9 | Static tests; fake-stream camera check in the browser |
| AC-18 | T1, T10 | Static tests |
| AC-19 | T10 | `test_rename_static.py` |
| AC-20 | T8 | Screenshots `t8-*`, `t8-critic-*`, `final/01-03` |
| AC-21 | T9 | Screenshots `t9-*`, `t9-critic-*`, `final/04` |
| AC-22 | T10 | Screenshots `t10-*`, `t10-critic-*` |
| AC-23 | T8, T9 | Screenshots `t8-critic-12`, `t9-critic-09`, `final/05` |

## What the orchestrator checked itself

- Both full-suite runs, the `git status` and diff of `sim/tests/`, and that the committed config and registry hold nothing real.
- The T7 regression fix: `test_photo_check.py` no longer imports `anthropic`/`openai`.
  - T10's worker caught it: the T7 test broke `test_only_model_client_imports_anthropic`.
  - The T7 worker fixed it with string patch targets, and the fix is confirmed by the final suite run.
- An end-to-end pass in the built-in browser.
  - Setup: a fictional harness (front-only fictional `real-01`, fake detector, a localhost test account, no API keys).
  - Flow:
    1. Log in.
    2. Check the AI 예시 그림 tab: three sample faces, then 실제 인물 1 with its badge, then the upload card.
    3. Open the real face's lip treatment. 측면 is disabled with its note, the split view is shown, the slider end and line read 원본(실제 사진), and the AI-generated caption is at full strength.
    4. Open the upload panel and check a light fictional image. The pass line shows 약 12분, and only `POST /api/sim/photo-check?view=front` was sent.
    5. Press Escape. The panel closes and focus returns to the card.
    6. Enter the safety path. Only the three sample faces show: no real face and no upload card.
  - Screenshots, in `sim/data/screens/real-faces/final/` (git-ignored):
    - `01-picker-dark.jpg`
    - `02-real-face-front-only-split-dark.jpg`
    - `03-real-original-label-and-ai-caption-dark.jpg`
    - `04-upload-panel-pass-12min-dark.jpg`
    - `05-safety-path-no-real-no-upload-dark.jpg`
  - Earlier per-unit screenshots are in `sim/data/screens/real-faces/` (67 files).

## Owner's steps tonight (from `sim/COMMANDS.md`)

1. **Register and approve each real face.**
   - Save the photo as `sim/data/faces/real-NN.png`.
   - Add a role `real` entry with id `real-NN` to the **working** registry `sim/data/face_registry.json` only. It has the front view only, `face_prompt: ""`, `follow_ups: []` and `owner_checks: {"adult_looking": null}`.
   - Run `register`, then `intake --check`. The profile shows as "not present", which is expected.
   - Confirm the traits and `adult_looking` by hand, then approve.
   - Run `intake`.
2. **Make the illustrations.** Run `real-batch real-NN` (add `--cells ...` for extra frozen cells). Note the `= N min` value on the per-face `total` line.
3. **Rate them.** Run the review server and rate the 실제 인물 라운드 (`review.html?round=real`).
4. **Switch the real faces on.** In the working config `sim/data/config/simulator_config.json`:
   - set `real_run_minutes` to the rounded-up largest per-face minutes;
   - set `show_real_faces` to `true`. It must be exactly `true`: a quoted `"true"` or `1` makes every simulator route return 500.
5. **After the course:**
   - delete the photos, face inputs, illustrations and records;
   - turn the switch off.

## Known limitations and non-blocking nits

**Worth a look before the presentation**
- A wrong-typed `show_real_faces` in the working config takes every `/api/sim` route down with a 500. It fails closed.
- Phone multi-picture JPEGs (MPO) are refused by the backend. The web panel re-encodes every file through a canvas first, so this only matters for direct API use.
- The size limit applies to the *re-encoded* upload: a 16.6 MB PNG is sent as a 4.2 MB JPEG.
- On the safety path, the line `tab.no_upload` ("내 사진은 알맞은지만 확인하고…") still shows although no upload card is shown (visible in `final/05`).
- After a mid-panel 403, the real-face card stays in the picker until reload.
- Default `real-batch` *skips* (exit 0) a chosen cell that is unfrozen or not local, rather than refusing. Nothing runs in that case.

**Small**
- Registry:
  - `_REAL_ID_RE` with `.match` accepts a trailing newline or Unicode digits; `fullmatch` with `[0-9]` would be stricter.
  - Rated ids like `real-1` are allowed.
- Archived entries still need both views, so **archiving a front-only real face after the course will be refused**. This needs a small follow-up before cleanup.
- `cmd_register` refuses a real face in the template only at save time: it prints "recorded…" first.
- `trait_sheet.make_trait_sheet` still lists a front-only face's profile as missing; only the command output filters it.
- `placeholders` and `/api/sim`:
  - `number` follows the position among *approved* real faces, so rejecting `real-01` renumbers `real-02`.
  - When several current ok real records exist for one cell, the last wins.
  - With the switch off and the safety path on, routes return mixed 404/403.
- Photo check:
  - A client disconnect mid-upload prints a traceback (no image data).
  - A 49M-pixel image costs about 0.9 GB peak.
  - The 413 uses a generic error key.
- Upload panel:
  - The re-encode race lets an older slow pick win.
  - A failed decode keeps the previous blob in state.
  - `camera.start` returns true if `stop()` runs during `play()`.
- Web:
  - The disabled 측면 is skipped by Tab, so its note is not announced from the button (the note is visible text).
  - 원본(실제 사진) appears twice in 나눠 보기.
  - The `<title>` in `index.html` is empty until strings load.
  - The favicon teal is about 2.5:1 on a white tab bar.
- **`web/public/favicon.svg` is an image file that is not ignored.** It is intended to be committed, but CLAUDE.md says never commit images, so commit it knowingly.
- Fictional temp roots were left in `/var/folders/.../T/sim-t8-*` and `sim-t9-*` because a hook blocks deletes.

## Not verified

- Real MediaPipe on real photos. Glasses (P-01) and the front-only P-06 change are left to the owner's rating.
- A live webcam (fake stream only), and a real phone MPO/HEIC file.
- The favicon in a real browser tab bar.
- Browser `fetch` behaviour on an early 413.
- Reduced-motion mode in the browser.
- The owner's real ratings file. Compatibility was shown with a same-shape fixture only.
- PIPA status of face photos and landmarks (ADR 0017, not legal advice).

## Run diagram

```mermaid
flowchart LR
  B[Baseline 1451 OK] --> T1[T1 strings PASS]
  T1 --> T2[T2 registry PASS<br/>owner OK: ROLES test line]
  T2 --> T3[T3 intake PASS]
  T3 --> T4[T4 real-batch PASS]
  T4 --> T5a[T5 FAIL: AI wording on real round]
  T5a --> T5[T5 PASS<br/>owner OK: 3 strings]
  T5 --> S1[Full suite 1529 OK<br/>Part A ready]
  S1 --> T6[T6 /api/sim PASS]
  T6 --> T7[T7 photo-check PASS]
  T7 --> T8[T8 web picker PASS]
  T8 --> T9[T9 upload panel PASS<br/>owner OK: file-input test, camera string]
  T9 --> T10[T10 rename PASS]
  T10 -. caught .-> FX[T7 test import fix]
  FX --> S2[Full suite 1625 OK]
  T10 --> S2
  S2 --> BR[Orchestrator browser pass] --> R[Report]
```
