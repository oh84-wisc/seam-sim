# Owner commands

Run every command from `sim/`:

```
cd sim
../.venv/bin/python -m simulator <command> [options]
../.venv/bin/python -m simulator <command> --help
```

Exit codes: `0` done, `1` finished but something was refused, failed or cancelled, `2` did not start (config error, unfrozen cell, unknown cell, missing face input, ...).

Common options:
- `--data-root DIR`: data root, default `sim/data` (git-ignored).
- `--config-dir DIR`: config folder. Default: `<data-root>/config` if it has `cells.json`, else `sim/` (same rule as the backend).
- `--registry FILE`: face registry. Default: `<data-root>/face_registry.json` if present, else `sim/face_registry.json`.
- `--cells FILE` (practice, freeze, batch): cells file, default the `cells.json` in the config folder.

All output folders below are under the data root, which is git-ignored (`sim/data/`). Images are never committed.

## Owner steps, in order

0. Copy `sim/face_registry.json` to `sim/data/face_registry.json`, and `sim/visible_changes.json`, `sim/methods.json`, `sim/cells.json` and `sim/simulator_config.json` to `sim/data/config/` (all git-ignored). The committed files stay the unfilled templates: the tests check that every committed `run_locally` is null and every committed cell is unfrozen. Every command and the backend use the copies in the data root when they exist, so `measure` writes `run_locally` and `freeze` writes `frozen` into `sim/data/config/`. A setting you want to keep for good (for example step counts) goes into both files.
1. `register`: record the image hashes.
2. Edit `sim/data/face_registry.json` by hand for each face: confirm or correct each trait (`confirmed: true`), fill `owner_checks` (adult-looking, not a real person), set `status` to `approved` or `rejected`. The commands never change these fields.
3. `intake --check`, then `intake`: face inputs, fit report, region overlays, trait sheet. Look at the overlays and the trait sheet; correct traits in the registry by hand and run `intake` again when one is wrong.
4. `measure` each AI method on the practice face.
5. `practice` the cells; look at the results in `serve --review` (Practice view).
6. `freeze` each cell whose practice result you approve.
7. `batch`.
8. `serve --review`: rate the illustrations, then read the summary.

## register

Records the SHA-256 of each sample-face file in the registry's `faces_folder` (`sim/data/faces`). Only `image_sha256` is written; status, traits and owner checks stay as you set them. Refuses files outside the faces folder (also symlinks that point outside), files with no registry entry, and a changed image of an already approved face (set its `status` to `null` by hand first). Files in the folder that are not in the registry are listed but not registered.

```
../.venv/bin/python -m simulator register                   # every registry entry
../.venv/bin/python -m simulator register data/faces/face-01.png
```

Writes: the registry file only (atomic write).

## intake

For every approved face (rated and practice): makes the face input (1024 square image + MediaPipe landmarks; rejects `not_registered`, `no_face`, `multiple_faces`, `not_frontal`), draws each visible change's region outline with the `label.overlay` strip, prints the fit report, and saves the trait sheet. The fit report has one line per face and treatment: `fits`, `does_not_fit` with the blocking face trait, or `unconfirmed`, plus the region area check.

`--check` checks every file in the registry (approved or not): hash against the registry, detection, frontal check and region bounds, with seconds per face and swap use at start and end. It writes nothing. Use it before approving faces.

```
../.venv/bin/python -m simulator intake --check
../.venv/bin/python -m simulator intake
```

Writes (`intake` only):
- `<data-root>/face_inputs/<face id>/` (image.png, landmarks.json, meta.json)
- `<data-root>/overlays/intake/<face id>/<visible change>.png`
- `<data-root>/trait_sheet.png`

Uses the MediaPipe model in `sim/models/mediapipe/` (local, no download).

## measure

Runs one AI method once on the practice face in its own worker (offline, local weights only) and records seconds, peak memory and swap growth. A method that does not fit or is far too slow is marked `run_locally: false`.

```
../.venv/bin/python -m simulator measure B2 --visible-change P-03
../.venv/bin/python -m simulator measure QWEN21 --no-write-methods
```

Options: `--visible-change P-0x` (default: the method's first cell), `--no-write-methods` (do not write `run_locally` into `methods.json`), `--measurements FILE` (default `sim/measurements.json`).

Writes: a record in `sim/measurements.json`, and `run_locally` in the config folder's `methods.json` unless `--no-write-methods`.

## practice

Makes illustrations of the practice face for the given cells (frozen or not), so you can tune edit prompts. Always regenerates. Fit is not used for practice.

```
../.venv/bin/python -m simulator practice P-03.B2 P-01.QWEN21
```

Writes: `<data-root>/illustrations/`, `originals/`, `overlays/` (`<id>.png`) and records (kind `practice`) in `<data-root>/manifest.json`. See them with `serve --review`, Practice view.

## freeze

Shows the cell, its current version, method, edit prompt and practice results, then asks you to type the cell id. Only the exact cell id freezes it (records the date); anything else, or an empty line, leaves `cells.json` unchanged. No other command freezes a cell. To change a frozen prompt, a new cell version is made (rated fresh).

```
../.venv/bin/python -m simulator freeze P-03.B2
```

Writes: the cell's `frozen` and `frozen_at` in `cells.json`.

## batch

Makes one illustration for every approved rated face x frozen cell (current version) where the treatment fits, the face input exists, the region is in bounds and the method runs locally. Grouped by method; resumes without redoing finished illustrations. Naming a cell that is not frozen stops with `error.E_UNFROZEN_CELL` (exit 2) and makes nothing. Without cell names, unfrozen cells are skipped and listed.

```
../.venv/bin/python -m simulator batch
../.venv/bin/python -m simulator batch P-03.B2 P-06.FLUX3K
```

Writes: `<data-root>/illustrations/`, `originals/`, `overlays/` (`<id>.png`) and records (kind `rated`) in `<data-root>/manifest.json`.

## serve

Starts the local backend on `127.0.0.1` only (default port 8765; `--port 0` picks a free port). `--review` turns on review mode: blind rating (`/review/`), practice view and summary. Without it, the review routes answer `error.E_REVIEW_MODE_OFF` and only the simulator tab (`/app/`) is usable. Stop with Ctrl+C.

```
../.venv/bin/python -m simulator serve --review
../.venv/bin/python -m simulator serve --port 8800
```

Writes (review mode, when you rate): ratings in `sim/results/ratings.json` for the default data root, else `<data-root>/ratings.json` (both git-ignored).

The summary page lists only cells that were frozen at least once; cells never frozen (dropped methods such as B2, cells that failed practice) are left out.
