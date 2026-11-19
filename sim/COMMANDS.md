# Owner commands

Run every command from `sim/`:

```
cd sim
../.venv/bin/python -m simulator <command> [options]
../.venv/bin/python -m simulator <command> --help
```

The commands are `register`, `intake` (with `--check`), `measure`, `tune`, `freeze`, `batch` and `serve` (with `--review`). There is no `practice` command any more: tuning rounds on the tuning face replace it.

Exit codes: `0` done, `1` finished but something was refused, failed or cancelled, `2` did not start (config error, old file format, unfrozen or frozen or dropped cell, unknown cell, missing face input, ...).

Common options:
- `--data-root DIR`: data root, default `sim/data` (git-ignored).
- `--config-dir DIR`: config folder. Default: `<data-root>/config` if it has `cells.json`, else `sim/` (same rule as the backend).
- `--registry FILE`: face registry. Default: `<data-root>/face_registry.json` if present, else `sim/face_registry.json`.
- `--cells FILE` (tune, freeze, batch): cells file, default the `cells.json` in the config folder.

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

Before step 1, make these images with `docs/face-prompt-template.md` (a new ChatGPT chat per image, front first, then the profile from the saved front PNG), unless they are already made:
- face-06: front (`face-06.png`) and profile (`face-06-90.png`);
- face-05: profile (`face-05-90.png`);
- face-02's profile from the 2026-11-18 side test may be used as `face-02-90.png` if it passes the profile check (`intake --check`).

Save the original PNGs in `sim/data/faces/` (git-ignored) and record each view's exact final prompt, follow-up messages and date in the registry. Faces are fictional adults; no real person and no real photo.

## 1. register

Records the SHA-256 of each view's file (`<face>.png` front, `<face>-90.png` profile) in the registry's `faces_folder` (`sim/data/faces`). Only `image_sha256` is written; status, traits and owner checks stay as you set them. Refuses files outside the faces folder (also symlinks that point outside), files with no registry entry, and a changed image of either view of an already approved face (set its `status` to `null` by hand first). Files in the folder that are not in the registry are listed but not registered.

```
../.venv/bin/python -m simulator register                   # every registry entry, both views
../.venv/bin/python -m simulator register data/faces/face-06-90.png
```

Writes: the registry file only (atomic write).

## 2. Confirm faces (by hand)

Edit `sim/data/face_registry.json` for each face: confirm or correct each trait (`confirmed: true`), fill `owner_checks` (adult-looking, not a real person), set `status` to `approved` or `rejected`. A face can be approved only when both views are registered. The commands never change these fields.

## 3. intake --check and intake

`intake --check` checks every file in the registry (approved or not), both views: hash against the registry, detection, the view check and region bounds, with seconds per face and swap use at start and end. It writes nothing. Use it before approving faces.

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

## 7. batch

Makes the final illustrations, both views, for every approved rated face x frozen cell (current version) where the treatment fits, both face inputs exist, the region is in bounds in both views and the method runs locally. Grouped by method (one model loaded at a time); resumes without redoing finished face x cells. If either view fails, the face x cell is failed and nothing showable is kept. Naming a cell that is not frozen stops with `error.E_UNFROZEN_CELL` (exit 2) and makes nothing. Without cell names, unfrozen cells are skipped and listed.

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

The summary page in `serve --review` counts final-round ratings only. It shows yes / faces tried per cell version (for example 3/3) and the tuning face. A cell is proven only when every rated face it fits is yes. It lists only cells that were frozen at least once; never-frozen and dropped cells (B2) are left out. All prompts were tuned on face-05, so its final ratings may be a little optimistic; face-02 and face-06 must still be yes where they fit.

## Rough times

Each round makes two images (front and profile) per face x cell. One tuning round on face-05 with all AI cells takes about 1 h 55 min (FLUX3K and QWEN21 about 5 min per image, FLUX2K4 about 1 min). The final batch on the three faces takes roughly two to three times that, depending on fit.
