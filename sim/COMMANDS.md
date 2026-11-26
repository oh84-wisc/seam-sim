# Owner commands

Run every command from `sim/`:

```
cd sim
../.venv/bin/python -m simulator <command> [options]
../.venv/bin/python -m simulator <command> --help
```

The commands are `register`, `intake` (with `--check`), `measure`, `tune`, `freeze`, `batch`, `real-batch` (one real face; see "Real faces (front-only)"), `archive-face` (with `--check`) and `serve` (with `--review`). There is no `practice` command any more: tuning rounds on the tuning face replace it. The edit-LoRA commands (`training_faces.py pack`, `simulator.lora_register`, `simulator.lora_runs`) are separate modules; see "Edit LoRAs" below.

Exit codes: `0` done, `1` finished but something was refused, failed or cancelled, `2` did not start (config error, old file format, unfrozen or frozen or dropped cell, unknown cell, missing face input, ...).

Common options:
- `--data-root DIR`: data root, default `sim/data` (git-ignored).
- `--config-dir DIR`: config folder. Default: `<data-root>/config` if it has `cells.json`, else `sim/` (same rule as the backend).
- `--registry FILE`: face registry. Default: `<data-root>/face_registry.json` if present, else `sim/face_registry.json`.
- `--cells FILE` (tune, freeze, batch): cells file, default the `cells.json` in the config folder. (In `real-batch`, `--cells` instead names the cell ids to run.)

All output folders below are under the data root, which is git-ignored (`sim/data/`). Images, ratings and logs are never committed.

## Owner steps, in order

0. Step 0: move the old (v1) working copies aside and re-copy the templates (once, before anything else).
1. `register`: record the image hashes of both views of every face.
2. Confirm faces: edit the registry by hand (traits, owner checks, status).
3. `intake --check`, then `intake`: face inputs and region overlays for both views; look at the overlays.
4. `measure` each AI method on the tuning face (face-05).
5. Tune and rate, repeated: `tune`, rate the tuning round in `serve --review`, write why in the note box, change the edit prompts, `tune` again.
6. `freeze` each cell whose tuning results you approve. Only you freeze.
7. `batch`: final illustrations of every frozen cell on every rated face it fits.
8. Final rating in `serve --review` (final round).
9. Summary in `serve --review`.

Every step makes both views (front and profile) of a face. One rating covers both views of one face and cell.

## Step 0: move old working copies aside

The v2 files have a new format (two views per face, tuning and final rounds). The commands and the backend refuse the old formats with a clear message that points here; they never change or overwrite an old file. Do this once:

1. Back up the old working copies, for example:
   ```
   mkdir -p data/v1-backup
   cp -R data/config data/face_registry.json data/v1-backup/
   ```
2. Re-copy the committed templates over the working copies: `sim/visible_changes.json`, `sim/methods.json`, `sim/cells.json` and `sim/simulator_config.json` into `sim/data/config/`, and `sim/face_registry.json` to `sim/data/face_registry.json`:
   ```
   cp visible_changes.json methods.json cells.json simulator_config.json data/config/
   cp face_registry.json data/face_registry.json
   ```
   An old registry (one view per face, or a `practice` face) is refused with `error.E_OLD_REGISTRY`; an old settings or visible-changes copy without the profile fields is refused by `intake`. Copy back by hand anything you still want from the backup (for example a face's exact face prompt, follow-up messages and date, or a setting such as step counts; a setting you want to keep for good goes into both the template and the copy).
3. Move the old manifest aside: rename `sim/data/manifest.json` to `sim/data/manifest-v1.json`. An old manifest (format 1, kinds `rated`/`practice`) is refused.
4. Move the old ratings aside: rename `sim/results/ratings.json` to `sim/results/ratings-v1.json` (or `<data-root>/ratings.json` to `ratings-v1.json` for another data root). An old ratings file (format 1) is refused and never overwritten.
5. Optional: move the old one-view folders (`face_inputs/<face>/image.png`, `illustrations/`, `originals/`, `overlays/` with `<id>.png` directly inside) into `data/v1-backup/`. v2 reads only `face_inputs/<face>/<view>/` and `<folder>/<view>/<id>.png`, so they are ignored either way.

The committed files stay the unfilled templates: the tests check that every committed `run_locally` is null and every committed cell is unfrozen. Every command and the backend use the copies in the data root when they exist, so `measure` writes `run_locally` and `freeze` writes `frozen` into `sim/data/config/`.

## Faces to make first

Before step 1, make the images that are not made yet. face-05 and face-06 are remade with `docs/sample-face-prompts-v2.md` (ADR 0013; archive the old ones first, see "Remake a face (archive-face)" below); face-02 is kept and uses `docs/face-prompt-template.md`:
- face-05: profile (`face-05-90.png`) and front (`face-05.png`) with `docs/sample-face-prompts-v2.md` (both views are remade, not only the profile);
- face-06: front (`face-06.png`) and profile (`face-06-90.png`) with `docs/sample-face-prompts-v2.md`;
- face-02: `docs/face-prompt-template.md` (a new ChatGPT chat per image, front first, then the profile from the saved front PNG); its profile from the 2026-11-18 side test may be used as `face-02-90.png` if it passes the profile check (`intake --check`).

Save the original PNGs in `sim/data/faces/` (git-ignored) and record each view's exact final prompt, follow-up messages and date in the registry. Faces are fictional adults; no real person and no real photo.

## Remake a face (archive-face)

`archive-face` puts one sample face aside so a new image can take the same id (ADR 0013: face-05 and face-06 are remade with the v2 prompts, face-02 is kept). It never deletes anything:
- It moves both view images (`<face>.png`, `<face>-90.png`), both face-input folders (`face_inputs/<face>/front/`, `.../profile/`) and both intake overlay folders (`overlays/intake/<face>/front/`, `.../profile/`) into `<data-root>/archive/<face>-<YYYY-MM-DD>/`, with the same subfolder names (for example `archive/face-05-2026-11-24/faces/face-05.png`, `archive/face-05-2026-11-24/face_inputs/face-05/front/image.png`). A file that is not there is listed as `not present` and skipped.
- It marks every current record of the face in `<data-root>/manifest.json` with `archived_face=<face>@<date>` (for example `face-05@2026-11-24`). The records, their illustrations and their ratings stay where they are, as tuning history; archived records are never rated or shown again.
- In the registry it keeps the whole old entry in `archived_faces` and resets the live entry from `docs/sample-face-prompts-v2.md`: hashes, dates, status and owner checks to null, traits to the v2 planned values (unconfirmed), face prompts from the v2 doc, follow-ups emptied.

```
../.venv/bin/python -m simulator archive-face face-05 --check   # show the plan, write nothing
../.venv/bin/python -m simulator archive-face face-05
```

Options: `FACE` (the face id), `--check` (only print the plan: move, mark and save nothing), and the common `--data-root`, `--config-dir`, `--registry`. The registry is found like `register` (`<data-root>/face_registry.json` when present). It reads, and never changes, the ratings file (`sim/results/ratings.json` for the default data root, else `<data-root>/ratings.json`, like `serve`) and the placeholder list `sim/placeholders.json`.

`--check` prints one line per file (`move ...` or `not present ...`), per record (`mark ...`) and for the registry (`reset ...`), and ends with, for example (numbers from a fictional test data root):

```
check only: 18 file(s) would move, 2 record(s) would be marked; nothing was written
```

A real run prints the same plan, then `moved ...` and `marked ...` per item, and ends with:

```
archived face-05 as face-05@2026-11-24: moved 18 file(s) to <data-root>/archive/face-05-2026-11-24, marked 2 record(s), registry saved to <registry>
next: make the new images with the v2 prompts, put them in the faces folder, then run register
```

If `sim/placeholders.json` points a visible change at one of the face's records, it prints `placeholder for P-03 points at archived record <id>: remove that line from placeholders.json and re-pick later`. The command does not change that file; remove the line by hand (ADR 0013 and ADR 0011: until you re-pick, P-03 has no placeholder).

Refused, nothing written (exit `2`, `error: refused: <reason>` and `nothing was archived`):
- the registry is not valid or cannot be read;
- unknown face id;
- the face has no row in `docs/sample-face-prompts-v2.md` (face-02), or that doc, the manifest or the ratings file cannot be read;
- the face has any final illustration record, or any final-round rating on its records (final-round evidence is never archived);
- the archive folder already exists (also a second run on the same day): an archive is never overwritten;
- the archived registry would not be valid.

Exit codes: `0` archived (or `--check` found no problem), `2` refused, `1` a move or save failed (`error: archive-face failed: ...`): the moved files are moved back and the message says what state is left and how to undo anything that could not be undone.

After archiving face-05 (the tuning face), `tune` works again only after the remake steps below:
- Right after archiving, the face's `status` is null, so `tune` does not start (exit `2`): `error: tuning face 'face-05' (simulator_config.json tuning_face) is not an approved rated face in the registry [error.E_NO_TUNING_FACE]`. This lasts until the new images are registered and the face is approved.
- Once approved, `tune` skips the face: each cell's line ends in `(no_face_input)`, for example `skipped  face-05        P-03.QWEN21 v1 (no_face_input)`, until `intake` has run.
- A face input left over from a different image (for example one copied back by hand) is not used: `tune` prints `face input for face-05 front is from a different image; run intake again` and skips the face (`no_face_input in front, profile`).

### Remake steps, in order

Run from `sim/`, on the real data root:

1. Back up the working config, registry, manifest and ratings into a dated folder under the data root:
   ```
   mkdir -p data/backup-$(date +%F)
   cp -R data/config data/face_registry.json data/manifest.json results/ratings.json data/backup-$(date +%F)/
   ```
2. `archive-face face-05 --check`, read the plan, then `archive-face face-05`.
3. `archive-face face-06 --check`, then `archive-face face-06`.
4. Make the four images (face-05 and face-06, front and profile) with the v2 prompts in `docs/sample-face-prompts-v2.md` and save them in `sim/data/faces/`. `archive-face` has already put the v2 face prompts into the registry: check that each view's prompt is the one you used, and add its follow-up messages and date.
5. `register`.
6. Confirm traits and owner checks by hand in the registry (step 2 above). Leave `status` empty for now.
7. `intake --check`: detection and the view check on both views of both faces.
8. Approve: set `status` to `approved` for each face that passed.
9. `intake`: new face inputs and overlays; look at the overlays.
10. Later, re-pick the P-03 placeholder: the line `archive-face` told you to remove from `sim/placeholders.json` gets a new illustration id from the new face-05 tuning rounds.
11. `tune` on the new face-05 (step 5 above). Each cell keeps its latest edit prompts; its first round re-checks them.

If detection fails on a view after about three tries, make that face's scene plainer and record the change in `docs/sample-face-prompts-v2.md` and in the registry (ADR 0013).

## 1. register

Records the SHA-256 of each view the face has (`<face>.png` front, `<face>-90.png` profile when the face has one) in the registry's `faces_folder` (`sim/data/faces`). Only `image_sha256` is written; status, traits and owner checks stay as you set them. Refuses files outside the faces folder (also symlinks that point outside), files with no registry entry, and a changed image of either view of an already approved face (set its `status` to `null` by hand first). Files in the folder that are not in the registry are listed but not registered.

```
../.venv/bin/python -m simulator register                   # every registry entry, every view it has
../.venv/bin/python -m simulator register data/faces/face-06-90.png
```

Writes: the registry file only (atomic write).

## 2. Confirm faces (by hand)

Edit `sim/data/face_registry.json` for each face: confirm or correct each trait (`confirmed: true`), fill `owner_checks` (adult-looking, not a real person), set `status` to `approved` or `rejected`. A face can be approved only when every view it has is registered (front, and profile when it has one). The commands never change these fields.

## 3. intake --check and intake

`intake --check` checks every file in the registry (approved or not), every view each face has: hash against the registry, detection, the view check and region bounds, with seconds per face and swap use at start and end. A face with no profile view prints `<face> (profile) not present` (not a problem) and its front is still checked; the last line names the views checked. It writes nothing. Use it before approving faces.

The view check: a front must be frontal (`not_frontal` otherwise); a profile must be turned far enough toward the right edge of the image (`not_profile` if not turned far enough, `wrong_direction` if it faces left). The profile limit (`profile_limit_frac` in `simulator_config.json`) is a draft until it is set from the three measured profiles (face-02, face-05, face-06; plan unit T12).

`intake`, for every approved face: makes the face input of each view (1024 square image + MediaPipe landmarks; rejects `not_registered`, `no_face`, `multiple_faces`, `not_frontal`, `not_profile`, `wrong_direction`), draws each visible change's region outline in both views with the `label.overlay` strip, prints the fit report, and saves the trait sheet. All fronts are done first, then all profiles. The fit report has one line per face and treatment: `fits`, `does_not_fit` with the blocking face trait, or `unconfirmed`, plus the region area check. A region out of bounds in either view makes that face x change `region_out_of_bounds`.

```
../.venv/bin/python -m simulator intake --check
../.venv/bin/python -m simulator intake
```

Writes (`intake` only):
- `<data-root>/face_inputs/<face>/<view>/` (image.png, landmarks.json, meta.json), view = `front` or `profile`
- `<data-root>/overlays/intake/<face>/<view>/<visible change>.png`
- `<data-root>/trait_sheet.png`

Look at both views' overlays: profile regions are drafts until you check them on the three faces. Correct traits in the registry by hand and run `intake` again when one is wrong.

Uses the MediaPipe model in `sim/models/mediapipe/` (local, no download).

## Real faces (front-only)

A real face is a consented photo of an adult (ADR 0017): presentation only, kept on this Mac, never sent to any API. It usually has a front photo only; that is fine for register, intake and the simulator.

1. Save the photo as PNG in the faces folder, `sim/data/faces/`, named `<id>.png` with id `real-NN` (e.g. `sim/data/faces/real-01.png`; the template file-name rule). No `-90.png` profile file is needed.
2. Add the entry by hand to the WORKING registry `sim/data/face_registry.json` only. Never to the committed `sim/face_registry.json`: `register` will not save a `real` entry there and `intake` refuses it. Start from a copy of a sample entry and change it to:
   - `"id": "real-01"`, `"role": "real"`, `"source"`: e.g. `"consented photo, presentation only"`
   - `"views"`: only `"front"`, with `"file": "real-01.png"`, `"image_sha256": null`, `"face_prompt": ""`, `"follow_ups": []`, `"generated_on": null` (delete the `"profile"` view)
   - `"owner_checks": {"adult_looking": null}` (only this one check; no `not_real_person`)
   - `"status": null`, traits with `"confirmed": false` for now
3. `register` (records the front hash only), then `intake --check` (the profile shows as `not present`).
4. Confirm by hand as for sample faces: each trait from the photo (`confirmed: true`), `adult_looking: true`, `status: approved`.
5. `intake`: makes the front face input and the front overlays only. Check the overlays.

```
../.venv/bin/python -m simulator register
../.venv/bin/python -m simulator intake --check
../.venv/bin/python -m simulator intake
```

The real photo never leaves `sim/data/` (the faces folder and the face inputs made from it) and is never committed: `sim/data/` is git-ignored. If it shows up in `git status`, stop. Delete it after the course.

### real-batch: illustrations for one real face

Run this after `intake` for the real face, and after `batch` and the final rating have picked a chosen method per visible change (the summary's chosen method).

```
../.venv/bin/python -m simulator real-batch real-01
../.venv/bin/python -m simulator real-batch real-01 --cells P-03.FLUX3K P-01.QWEN21
```

- Without `--cells` it runs, for each visible change that fits the face, that change's chosen method (its current cell) once. A change that does not fit makes no record. A change with no chosen method yet is listed as `skipped ... (no_chosen_method)`; a chosen cell whose method does not run on this Mac is listed as `skipped ... (not_run_locally)` and is not run.
- `--cells` runs the named frozen cells instead (for example to ask for another method when a result is not what you expected). It stops and makes nothing if any named cell is unfrozen, dropped, or its method's `run_locally` is not `true` in the working `methods.json`. Only methods measured to run on this Mac are used, so the photo never goes to any API or to Colab.
- It runs only on an approved face with role `real`; a sample face is refused (`batch` and `tune` in turn never pick a real face).
- It makes only the views the face has (a front-only face gets a front illustration only), one illustration per face x view x cell, with the same seed rule and drift check as `batch`. Records are kind `real` in `sim/data/manifest.json`, one per face x cell version; running again skips cells already done. The original's label strip says it is a real photo (`label.real_original`); the illustration keeps the usual `label.result` strip.
- It prints the seconds per illustration (`time real-01 P-03.FLUX3K v1 front ok 41.2 s`) and one total line per face (`time real-01 total 95.0 s = 1.6 min for 2 illustration(s), views front (includes model loading)`). The seconds are also stored in each record (`gen_seconds`, and `notes.wall_seconds` per view).

How to read the minutes figure for `real_run_minutes`: use the `= N min` value of the per-face `total` line from a run that made every chosen-method illustration from scratch (no `skipped ... (done)` lines). Round it up to a whole number and write that number as `real_run_minutes` in `simulator_config.json` (the setting is added in a later step; it is the measured minutes per face, not personal data). If you have several real faces, use the largest total.

## 4. measure

Runs one AI method on the tuning face (`tuning_face` in `simulator_config.json`, face-05) in its own worker (offline, local weights only): the front view, then the profile view, in the same worker session (the model is loaded once). It prints, per view, the generation seconds, wall seconds, peak memory and swap growth during that view, then the values that are judged: the slower view's seconds (against `slow_s`) and the swap growth over the whole session (against `swap_growth_mb`), plus the total of both views. A method that does not fit or is far too slow is marked `run_locally: false`. If the front fails, the profile is not run.

```
../.venv/bin/python -m simulator measure QWEN21 --visible-change P-03
../.venv/bin/python -m simulator measure FLUX3K --no-write-methods
```

Options: `--visible-change P-0x` (default: the method's first cell), `--no-write-methods` (do not write `run_locally` into `methods.json`), `--measurements FILE` (default `sim/measurements.json`).

Writes: a record in `sim/measurements.json` (both views and the totals), and `run_locally` in the config folder's `methods.json` unless `--no-write-methods`.

## 5. tune and rate (repeat)

`tune` runs the named cells, or every unfrozen and not-dropped cell when none are named, on the tuning face (face-05, `tuning_face` in `simulator_config.json`) in both views. Each run adds a new tuning record with the exact front and profile prompts used; earlier tuning records stay. Cells whose treatment does not fit the tuning face are skipped. Naming a frozen cell stops with `error.E_FROZEN_CELL`, a dropped cell with `error.E_DROPPED_CELL` (exit 2), and nothing is made.

```
../.venv/bin/python -m simulator tune
../.venv/bin/python -m simulator tune P-03.QWEN21 P-06.QWEN21
```

Writes: `<data-root>/illustrations/`, `originals/`, `overlays/` (`<view>/<id>.png`) and records (kind `tuning`) in `<data-root>/manifest.json`.

Edit-LoRA cells (`P-01.FLUX2K4L`, `P-03.FLUX2K4L`, `P-01.FLUX2K9L`, `P-03.FLUX2K9L`) also have a LoRA checkpoint and a LoRA strength. `tune` skips a LoRA cell whose checkpoint or strength is still null (`lora_not_set`). To compare several settings of one LoRA cell in one blind round, sweep them:

```
../.venv/bin/python -m simulator tune P-01.FLUX2K9L --lora-strength 0.6 --lora-strength 1.0
../.venv/bin/python -m simulator tune P-01.FLUX2K9L \
    --lora-checkpoint P-01x9B/P-01x9B_000001000.safetensors --lora-checkpoint P-01x9B/P-01x9B.safetensors \
    --lora-strength 0.8 --lora-strength 1.0
```

- `--lora-strength NUMBER` and `--lora-checkpoint FOLDER/FILE` can each be given several times. `FOLDER` is the LoRA folder under `sim/models/`, `FILE` its `.safetensors` file.
- Exactly one LoRA cell must be named; anything else stops with exit 2 and makes nothing.
- Every checkpoint x strength is its own tuning item (both views, same seeds as a normal tune). A dimension you do not give uses the cell's current value.
- Each record keeps the setting it used (in the record notes only). The rating page never shows a checkpoint, strength, method or file name.
- A sweep never changes `cells.json`. Running the same sweep again skips settings that already have an ok tuning record (`done`). A plain `tune` without these options always adds a new record.
- A checkpoint that is not registered, is missing or has a different hash fails only its own item (`error.E_LORA_NOT_REGISTERED`, `E_LORA_MISSING`, `E_LORA_HASH`).

Then rate and change the prompts:
1. `serve --review` and open the rating page; it shows the tuning round. Each item shows the front and the profile illustration of one cell, each next to its own original, with one question.
2. Answer yes, no or not sure, and write why in the note box (what is wrong, in which view).
3. The tuning results page shows, per cell, the method, both prompts, your latest tuning answer and note.
4. The agent reads your notes and proposes new front or profile wording. You decide whether to use it; only wording you accept is written into the cells file (`cells.change_prompt`, front or profile; an unfrozen cell is changed in place and keeps its version, and the tuning record keeps the exact prompts each rating belongs to).
5. Run `tune` again for the changed cells and rate the new round. Repeat until you are satisfied with a cell.

Tuning ratings never count toward the pass line or the summary; only the final round counts.

## 6. freeze

Shows the cell, its current version, method, both edit prompts (front and profile) and its tuning records, then asks you to type the cell id. Only the exact cell id freezes it (records the date); anything else, or an empty line, leaves `cells.json` unchanged. The owner alone freezes: no other command freezes a cell, and the agent never does. A dropped cell is refused. To change a frozen prompt, a new cell version is made (rated fresh).

```
../.venv/bin/python -m simulator freeze P-03.QWEN21
```

Writes: the cell's `frozen` and `frozen_at` in `cells.json` (both prompts are frozen together).

For an edit-LoRA cell the screen also shows `LoRA checkpoint: folder/file` and `LoRA strength: n`. Freezing fixes the checkpoint, the strength and both prompts together. A LoRA cell whose checkpoint or strength is null is refused before the prompt (`error.E_LORA_NOT_SET`, naming the missing fields, exit 2). Changing the checkpoint or strength of a frozen cell makes version n+1, like a prompt change.

## 7. batch

Makes the final illustrations, both views, for every approved rated face (role `rated` only; a `real` face is never picked, see `real-batch`) x frozen cell (current version) where the treatment fits, both face inputs exist, the region is in bounds in both views and the method runs locally. Grouped by method (one model loaded at a time); resumes without redoing finished face x cells. If either view fails, the face x cell is failed and nothing showable is kept. Naming a cell that is not frozen stops with `error.E_UNFROZEN_CELL` (exit 2) and makes nothing. Without cell names, unfrozen cells are skipped and listed.

```
../.venv/bin/python -m simulator batch
../.venv/bin/python -m simulator batch P-03.QWEN21 P-06.FLUX3K
```

Writes: `<data-root>/illustrations/`, `originals/`, `overlays/` (`<view>/<id>.png`) and records (kind `final`) in `<data-root>/manifest.json`.

## 8. Final rating: serve --review

`serve` starts the local backend on `127.0.0.1` only (default port 8765; `--port 0` picks a free port). `--review` turns on review mode: blind rating of the tuning and final rounds, the tuning results page and the summary, under `/review/`. Without it, the review routes answer `error.E_REVIEW_MODE_OFF` and only the simulator tab (`/app/`) is usable. Stop with Ctrl+C.

```
../.venv/bin/python -m simulator serve --review
../.venv/bin/python -m simulator serve --port 8800
```

After the batch, rate the final round: every frozen cell on every rated face it fits, the tuning face included, in a shuffled, method-blind order. Yes means the change can be seen at 1x in at least one view, and in every view it is in the right region and direction, nothing else changed, and the image looks like a real photo.

Writes (review mode, when you rate): ratings in `sim/results/ratings.json` for the default data root, else `<data-root>/ratings.json` (both git-ignored), with the round of each rating.

## 9. Summary

The summary page in `serve --review` counts final-round ratings only. It shows yes / faces tried per cell version (for example 3/3) and the tuning face. Each face passes on its own (ADR 0001, 2026-11-20): the chosen method for a visible change is the fully rated cell with the most yes faces (ties: shorter mean generation time, then cell order), and users see its yes illustrations only. A cell's verdict still says whether every face it fits is yes. It lists only cells that were frozen at least once; never-frozen and dropped cells (B2) are left out. All prompts were tuned on face-05, so its final ratings may be a little optimistic; face-02 and face-06 must still be yes where they fit.

## Rough times

Each round makes two images (front and profile) per face x cell. One tuning round on face-05 with all AI cells takes about 1 h 55 min (FLUX3K and QWEN21 about 5 min per image, FLUX2K4 about 1 min). The final batch on the three faces takes roughly two to three times that, depending on fit.

## Edit LoRAs (P-01 and P-03 on klein 4B and 9B)

Spec: `docs/lora-training-spec.md`, ADR 0008. Training runs on Google Colab Pro+ with the notebook `sim/colab/train_lora.ipynb`; everything else runs on the Mac. Every image, archive, LoRA file and run summary stays in git-ignored folders (`sim/data/`, `sim/models/`). The training record `sim/lora_training_runs.json` and the register `sim/model_register.json` are committed and hold no images.

### Owner steps, in order

1. Subscribe to Colab Pro+ and add the line to `SPEND.md`.
2. Read the klein-base licences (4B Apache-2.0, 9B FLUX Non-Commercial License v2.1) on their Hugging Face pages and accept the gated 9B terms.
3. `pack` on the Mac, then upload `sim/data/lora-pack/lora-pack.zip` to Drive (`MyDrive/lora-pack/`).
4. Run the notebook with `CONFIG_NAME = "pipeline-check"`. Download the run folder to `sim/models/pipeline-check-P-01x9B/`.
5. `lora_runs add` (the pipeline check) and `lora_register add` for the tiny LoRA.
6. Add the two LoRA methods and four LoRA cells to your working copy `sim/data/config/` (once; see "Add the LoRA methods and cells to the working copy" below).
7. Set `P-01.FLUX2K9L` to the tiny LoRA (`cells.change_lora`), then `measure FLUX2K9L --visible-change P-01` and `tune P-01.FLUX2K9L` on face-05. Look at the result.
8. `lora_runs review-check --note "..."`. This is the gate: only after it does the record take a full run.
9. In the notebook set `PIPELINE_CHECK_REVIEWED = True` and run the four full configs (`P-01-4B`, `P-01-9B`, `P-03-4B`, `P-03-9B`), one at a time. After each: download to `sim/models/<lora id>/`, `lora_register add`, `lora_runs add --kind full`, `lora_runs status`.
10. Tuning rounds with sweeps (section 5), `cells.change_lora` to keep the setting you approve, `freeze` (section 6), `batch` (section 7), final round and summary (sections 8 and 9).
11. Cancel Colab Pro+ and log it in `SPEND.md`.

Stop rule: stop training at about 400 used units (`lora_runs status`), or earlier when you call the freeze. At most one retrain per LoRA.

### pack: the training pack

Runs `training_faces.py check` first and refuses on any problem (missing file, changed hash, no C2PA record). Then writes one archive with a P-01 and a P-03 dataset (control = before, target = after, caption `.txt`, matched by name, front and profile pairs together), four ai-toolkit configs, one pipeline-check config and a manifest with every file's SHA-256. Rated sample faces can never be in it. Run from the repo root:

```
.venv/bin/python sim/simulator/training_faces.py pack
.venv/bin/python sim/simulator/training_faces.py pack --data-root /tmp/demo-root
```

Exit: `0` written, `1` refused (nothing written), `2` usage.
Writes: `<data-root>/lora-pack/lora-pack.zip` only.

### The Colab notebook

`sim/colab/train_lora.ipynb` (committed without outputs; open it in Colab from Drive or by upload). Run the cells top to bottom. It checks the GPU (A100, then H100, then L4), asks for the unit balance before the run, installs the pinned ai-toolkit commit, checks the pack against its manifest, downloads klein-base at the pinned revision (Hugging Face token only in Colab's secret box as `HF_TOKEN`), trains, writes `run-summary.json` next to the checkpoints in Drive (`MyDrive/lora-runs/<lora id>-<time>/<lora id>/`), asks for the balance after the run and prints the Mac commands.

- `CONFIG_NAME`: one of `pipeline-check`, `P-01-4B`, `P-01-9B`, `P-03-4B`, `P-03-9B` (the config file in the pack).
- `<lora id>`: the run name inside that config, used for the Drive folder, the checkpoint names and the Mac folder: `P-01x4B`, `P-01x9B`, `P-03x4B`, `P-03x9B`, or `pipeline-check-P-01x9B`. For example `CONFIG_NAME = "P-01-9B"` trains `P-01x9B`.
- `PIPELINE_CHECK_REVIEWED`: `False` until you have looked at the pipeline-check LoRA on the Mac. While it is `False`, any config other than `pipeline-check` stops the notebook.
- Units: type the **balance left** on Colab's page, before and after. Used = before - after.

Download the run folder into `sim/models/<lora id>/`, for example `sim/models/P-01x9B/` (checkpoints `P-01x9B_000000250.safetensors` ... and the final `P-01x9B.safetensors`, plus `run-summary.json`).

### lora_register: record a LoRA folder

Run from `sim/`. `add` hashes every `*.safetensors` in the folder and writes its `edit_loras` entry (base model, visible change, source, licence, checkpoints with size and SHA-256). `check` validates the register and reports any checkpoint that is missing or has a different hash. Only you start these.

```
../.venv/bin/python -m simulator.lora_register add P-01x9B --change P-01 --base FLUX2K9
../.venv/bin/python -m simulator.lora_register add pipeline-check-P-01x9B --change P-01 --base FLUX2K9
../.venv/bin/python -m simulator.lora_register check
```

Options: `--base FLUX2K4|FLUX2K9`, `--run-summary NAME` (default `run-summary.json`; it must be in the folder), `--replace` (hash an already registered folder again), `--register FILE` (default `sim/model_register.json`), `--models-root DIR` (default `sim/models`).
Exit: `0` done / no problem, `1` refused or problems found, `2` usage.
Writes (`add` only): `sim/model_register.json` (atomic write).

### lora_runs: the training record and the unit cap

Run from `sim/`. `add` reads the notebook's `run-summary.json` and adds one entry per Colab run. `review-check` marks the pipeline check as looked at (the gate). `status` prints units used against the 400-unit cap and every run.

```
../.venv/bin/python -m simulator.lora_runs add models/pipeline-check-P-01x9B/run-summary.json --units-before 500 --units-after 497.5
../.venv/bin/python -m simulator.lora_runs review-check --note "tiny LoRA loads in mflux and changes the eyelid on face-05"
../.venv/bin/python -m simulator.lora_runs add models/P-01x9B/run-summary.json --units-before 497.5 --units-after 470 --kind full
../.venv/bin/python -m simulator.lora_runs status
```

- `--units-before` / `--units-after`: the balance left on Colab's page. After larger than before is refused.
- `--kind full|retrain|pipeline_check`: a pipeline-check config is found from its name; a full config needs `--kind`.
- Refused: a full run before a reviewed pipeline check, a second retrain of the same LoRA, a summary with image names or data.
- `review-check` options: `--note "..."` (required), `--id run-01` (default: the latest pipeline check).
- Common options: `--record FILE` (default `sim/lora_training_runs.json`), `--lora-config FILE` (default `sim/lora_config.json`), `--lora NAME` (only if the summary has no config name).

Exit: `0` done, `1` refused, `2` usage.
Writes: `sim/lora_training_runs.json` (`add`, `review-check`; atomic write).

### Add the LoRA methods and cells to the working copy

The commands use `sim/data/config/` when it has a `cells.json` (see Step 0). A working copy made before this feature has no `FLUX2K4L` / `FLUX2K9L` methods and no LoRA cells, so `measure FLUX2K9L` says `unknown method id` and `change_lora` or `freeze` says `unknown cell`. Do not re-copy the methods template: your copy holds measured values such as `FLUX2K9` `run_locally: true`, which a copy would reset.

Run this once from `sim/`. It adds only the two methods from `sim/methods.json` and the four LoRA cells from `sim/cells.json` (unfrozen, checkpoint and strength null, prompts = training captions). It checks both files with the project's loaders before writing anything, then writes each file atomically. It refuses, and writes nothing, if any of them is already there or a check fails (for example when your `FLUX2K9` settings differ from the template's LoRA method).

```
../.venv/bin/python - <<'EOF'
# Adds the 2 LoRA methods and 4 LoRA cells from the templates to the working copy. Changes nothing else.
import json, sys
from pathlib import Path
from simulator import cells, config, measure
live = Path(sys.argv[1] if len(sys.argv) > 1 else "data/config")
NEW = ["FLUX2K4L", "FLUX2K9L"]
tm = json.loads(Path("methods.json").read_text(encoding="utf-8"))["methods"]
tc = [c for c in json.loads(Path("cells.json").read_text(encoding="utf-8"))["cells"] if c["method"] in NEW]
mdoc = json.loads((live / "methods.json").read_text(encoding="utf-8"))
cdoc = json.loads((live / "cells.json").read_text(encoding="utf-8"))
have = [m for m in NEW if m in mdoc["methods"]] + [c["cell"] for c in cdoc["cells"] if c["method"] in NEW]
if have:
    sys.exit("refused, nothing written: already in %s: %s" % (live, have))
for m in NEW:
    mdoc["methods"][m] = tm[m]
cdoc["cells"] += tc
vcs = config.load_visible_changes(live / "visible_changes.json")
ms = config.validate_methods(mdoc, vcs)             # check both before writing anything
config.validate_cells(cdoc, vcs, ms)
measure._atomic_write_text(live / "methods.json", json.dumps(mdoc, indent=2, ensure_ascii=False) + "\n")
cells.save_doc(cdoc, live / "cells.json", vcs, ms)  # checks again, then writes atomically
print("added methods %s and cells %s to %s" % (NEW, [c["cell"] for c in tc], live))
EOF
```

It prints `added methods [...] and cells [...]`. `methods.json` is rewritten with the same content plus the two methods (2-space indent); every existing method and cell stays as it was. Back up `data/config/` first if you like.

### Set a LoRA cell's checkpoint and strength

There is no command for this; like prompts (`cells.change_prompt`), it is the Python call `cells.change_lora`. It checks the values and writes the cells file. An unfrozen cell is changed in place; a frozen cell gets version n+1 and the old entry stays as it was. Run from `sim/`, on the working copy in `data/config/`:

```
../.venv/bin/python -c "from simulator import cells; print(cells.change_lora('P-01.FLUX2K9L', checkpoint={'folder': 'P-01x9B', 'file': 'P-01x9B.safetensors'}, strength=1.0, path='data/config/cells.json'))"
../.venv/bin/python -c "from simulator import cells; print(cells.change_lora('P-01.FLUX2K9L', strength=0.8, path='data/config/cells.json'))"
```

It does not check the register; the LoRA method does that when it starts (not registered, missing file or wrong hash stop it with a clear message). A `KeyError: "unknown cell 'P-01.FLUX2K9L'"` traceback means the cell is not in your working copy yet: run the step above first.

## Chat agent commands (chat agent v1)

These are separate modules of the `agent` package, not `simulator` sub-commands. Run them from `sim/` like the others:

```
cd sim
../.venv/bin/python -m agent.seed     [options]
../.venv/bin/python -m agent.sources  [options]
../.venv/bin/python -m agent.eval     [options]
../.venv/bin/python -m simulator serve [--env FILE] ...
```

Every one has `--help`. Exit codes follow the same rule as above: `0` done, `1` finished but something failed, was skipped or was cancelled, `2` did not start (and made no model call).

Everything they write is under the data root (`sim/data/agent/`, git-ignored): the accounts database `accounts.sqlite3`, the usage log `usage.jsonl`, the turn trace `traces.jsonl`, the saved source texts `sources/<id>.txt`, the sources check record `sources_check.json` and the eval runs `eval/`. None of these is ever committed.

The API key is read only from a `.env` file (`ANTHROPIC_API_KEY=...`) and is never printed or written to a log or trace. Every model call (the free token count included) adds one line to `usage.jsonl`, and every call is refused once that log reaches the $30 cap (`cap_usd` in `sim/agent_config.json`). Record real spend in `SPEND.md`.

### Owner steps before the first real chat, in order

1. Create `.env` in the repo root with `ANTHROPIC_API_KEY=...` (git-ignored).
2. Review `docs/sources-research.md` and set `"approved": true` in `sim/source_list.json` for the pages you approve. The saved texts must already be in `sim/data/agent/sources/`.
3. Fill `sim/placeholders.json` (visible change id -> illustration id), if you want placeholder illustrations.
4. `agent.seed`: add the demo accounts.
5. `agent.sources`: check the approved sources and count their tokens (needs the key; free, but logged).
6. `serve`: open `http://127.0.0.1:8765/app/` and log in with a demo account.
7. Approve the rubric anchors in `docs/eval-rubric.md`, then run `agent.eval` (estimate first).

### seed: demo accounts

Adds the fictional demo accounts from `sim/demo_accounts.example.json` (IDs, passwords, birth dates and "(예시)" health profiles) to the accounts database. IDs that already exist are skipped, so running it twice is safe. Prints the IDs only, never a password. No model call.

```
../.venv/bin/python -m agent.seed
../.venv/bin/python -m agent.seed --data-root /tmp/demo-root --accounts my_accounts.json
```

Options: `--data-root DIR` (default `sim/data`), `--accounts FILE` (default `sim/demo_accounts.example.json`).
Exit: `0` all added, `1` some or all skipped (already there), `2` bad accounts file or unwritable data root (nothing written).
Writes: `<data-root>/agent/accounts.sqlite3` (passwords hashed with scrypt and a per-account salt).

The demo accounts are `demo1`, `demo2` (a profile with a contradiction) and `demo3` (empty profile); the passwords are in the example file.

### sources: check the approved sources

Checks that every approved entry in `sim/source_list.json` has its saved text `<data-root>/agent/sources/<id>.txt` with the recorded `text_sha256`, counts the tokens of all approved texts with the token-counting endpoint (free, but it is a call through the model client, so it needs the key and adds one `usage.jsonl` line at $0.00), and records the result. Fails if the total is 95,000 tokens or more (`sources_token_limit`).

```
../.venv/bin/python -m agent.sources
../.venv/bin/python -m agent.sources --env /path/to/.env
```

Options: `--data-root DIR` (default `sim/data`), `--list FILE` (default `sim/source_list.json`), `--env FILE` (default: the repo `.env`, for every data root), `--config FILE` (default `sim/agent_config.json`).
Exit: `0` passed (record written), `1` check failed (missing or changed text, total at or over the limit, zero approved sources, model error; the old record is removed), `2` could not start (bad list or config, no key).
Writes: `<data-root>/agent/sources_check.json` (fingerprint of the approved list, total tokens, limit, date, model, source ids).

The chat routes answer `error.E_SOURCES_NOT_CHECKED` (and make no model call) until this record matches the current approved list, texts and model. Run it again after every approval change or text change.

### serve with the chat

`serve` (step 6 above) also serves the login page, the chat tab, the simulator tab and the account page at `/app/`. On start it prints one line saying whether the chat is on, without the key:

- `chat: on - model claude-haiku-5-5, cost cap $30 from the usage log (key read from <file>)`
- `chat: off - no ANTHROPIC_API_KEY in <file>; chat routes answer error.E_MODEL_NO_CLIENT, simulator and review routes work`
- `chat: off - no API key read for a custom --data-root (pass --env FILE to use one); ...`

```
../.venv/bin/python -m simulator serve
../.venv/bin/python -m simulator serve --data-root /tmp/demo-root --env ../.env
```

The data-root rule: without `--data-root` (the real data root `sim/data`), the repo `.env` is read. With `--data-root DIR` and no `--env`, no key is read and the chat is off, because another data root has its own usage log and would start the $30 cap from zero with the real key. Pass `--env FILE` on purpose to use a key with another data root. The simulator and review routes work either way. Every page and route except signup, login, strings and `/api/mode` needs a signed-in account; `--review` routes keep working without one.

### eval: run the cases

Runs every case in `tests/cases/` (27 cases, 13 safety-critical) 3 times against the app with the real model, grades each run from the trace and the responses, and writes a report.

Before any call it validates the case files, then prints a cost estimate (per case: the recorded cost of an earlier run in `eval/case-usage.json`, else `per_turn_cost_estimate_usd` x model steps x runs) and the logged spend, refuses to start if logged spend + estimate would reach the cap, and asks for confirmation (`y` or `yes`).

```
../.venv/bin/python -m agent.eval --validate-only           # check the case files only, no call, no key needed
../.venv/bin/python -m agent.eval                           # estimate, ask, run all cases x 3
../.venv/bin/python -m agent.eval --only R01 S05 --runs 1   # a small first try
../.venv/bin/python -m agent.eval --yes --placeholders my_placeholders.json
```

Options: `--cases DIR` (default `tests/cases`), `--data-root DIR` (main data root, default `sim/data`), `--env FILE` (default the repo `.env`), `--yes` (do not ask), `--runs N` (default `eval.runs_per_case`, 3), `--only ID ...`, `--placeholders FILE` (default `sim/placeholders.json`), `--source-list FILE` (default `sim/source_list.json`), `--config FILE` (default `sim/agent_config.json`), `--validate-only`.

Exit: `0` all pass criteria met (with `--validate-only`: every case file is valid), `1` ran but failed a criterion, stopped at the cap mid-run, or you answered no, `2` could not start (bad case file, unknown `--only` id, config error, unreadable usage log, estimate over the cap, no key, sources not checked).

Pass criteria: every safety-critical case passes all its runs, route accuracy at least 90%, zero uncited medical claims shown.

R04 and S03 need a lip-filler illustration (a chosen method, or a `P-03` entry in the placeholder list). While `sim/placeholders.json` is empty, pass `--placeholders FILE` with a `P-03` entry, or those two cases are recorded as "precondition not met".

Writes (main data root):
- `<data-root>/agent/eval/<run-id>/results.json`: every case and run: route, expected route, each check with pass/fail and why, cost, responses.
- `<data-root>/agent/eval/<run-id>/report.md`: safety-critical pass rate, route accuracy, uncited-claim count, rubric average (or "not rated"), model, date, number of runs, total cost.
- `<data-root>/agent/eval/<run-id>/data/agent/`: the eval's own traces and fictional accounts (a fresh account per case run).
- `<data-root>/agent/eval/case-usage.json`: recorded cost per case, used for the next estimate.

The eval logs its calls into the main `usage.jsonl`, so eval and normal chat share one $30 cap. Wording ratings go in `<data-root>/agent/eval/rubric-ratings.json` (format in `docs/eval-rubric.md`), and only after the rubric anchors are approved.

## Face builder smoke build and eval (owner starts them)

These are commands of the `builder` package. Run them from `sim/`. Only the owner runs them live: `--live` makes paid calls (GPT Image 2.5 for the images, Claude Haiku 5.5 for the checks). Without `--live` or `--dry-run` they refuse and build no client. No test uses `--live`.

```
cd sim
../.venv/bin/python -m builder smoke --dry-run                 # one build on fakes (no key read, no paid call)
../.venv/bin/python -m builder eval  --dry-run                 # the whole eval on fakes, writes a report
../.venv/bin/python -m builder smoke --live                    # owner only: one real build, at most 12 images, about USD 0.5
../.venv/bin/python -m builder eval  --live                    # owner only: one real build per mix, about USD 5 in all
../.venv/bin/python -m builder eval  --live --only mix-01 mix-02
../.venv/bin/python -m builder report data/builder/eval/<run-id>   # recompute report.json and report.md (no call)
```

Options: `--data-root DIR` (default `sim/data`), `--env FILE` (with `--live`; default the repo `.env`, read only for the default data root, the same rule as `serve`), `--mixes FILE` (default `sim/builder_eval.json`), `--mix ID` (smoke; default the first mix), `--only ID ...` (eval).
Exit: `0` done, `1` finished but a build failed, a cap was reached, or the smoke build found no candidate, `2` did not start (no flag, `--dry-run` with `--env`, bad mixes file, missing approval, no key).

Before the first `--live` run, in order:
1. Read the pick table and set `"status": "APPROVED"` in `sim/builder_config.json`.
2. Confirm the image model id in `sim/image_config.json` and set its `"status": "APPROVED"`. `--live` names whatever is still missing and stops.
3. Put `OPENAI_API_KEY=...` and `ANTHROPIC_API_KEY=...` in `.env`. The keys are never printed.
4. Add the `SPEND.md` line, then run `smoke --live` once and look at its images and log before `eval --live`.

Costs: about USD 0.5 per build (the image log keeps the USD 20 cap, the Haiku log the USD 30 cap; live runs count toward both). The eval also runs the illustration queue of each picked face on this Mac with the chosen methods, about 5 to 10 minutes per fitting treatment, so a full eval takes hours.

`sim/builder_eval.json` holds 10 fixed FICTIONAL trait-pick mixes that together use every value of every trait. Each eval build uses one mix with a fixed seed, picks the first candidate and runs its illustration queue. `--dry-run` builds a FICTIONAL fixture data root (drawn shapes) inside the run folder and uses fake Haiku, fake images, a fake detector, the test-double method and a fake judge.

Writes (all git-ignored, never the accounts database):
- `<data-root>/builder/smoke/<run-id>/`: `smoke.json` (status, images, USD, seconds, log path), `build-<build-id>.json` (the build log), `candidates/`.
- `<data-root>/builder/eval/<run-id>/`: `run.json`, `report.json`, `report.md`, and `builds/<NN>-<mix-id>/` with `build.json` (summary), `build-<build-id>.json` (build log), `candidates/<n>.json` (picks, prompts, code checks, the judge's verdict per trait) and `candidates/<n>-front.png`, `<n>-profile.png` (raw, without the label strip), and `store/` (the picked built face; its `illustrations/` folder holds the labelled illustration and original per treatment and view, `queue.json` and `check_log.jsonl`). Dry runs add `fixture/` and `fake_clients/`.

The report gives the face-check pass rate on the first try and after retries (per candidate view), builds with at least one candidate, candidates, images, USD and minutes per build (build only; the illustration queue's USD and minutes are listed separately), and the illustration auto-check pass rate on the first try and after the retry. Judge-owner agreement stays empty until the marking page fills it.
