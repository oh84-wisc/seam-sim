# Edit-LoRA report: integrated verification (unit T11)

Feature: edit LoRAs for P-01 and P-03 on FLUX.2 klein 4B and 9B. Spec: `docs/lora-training-spec.md`. Plan: `docs/lora-training-plan.json`. ADRs: 0001, 0003, 0007, 0008, 0011. Date of this check: 2026-11-23.

This report is a draft; the orchestrator adds a final section. It says what was built and checked, how, and what still waits for you (the owner). It covers software checks only. Nothing here is medical advice.

## 1. In short

- The code side is done: pack, notebook, register, training record, the two LoRA methods and four LoRA cells, the tune sweep, freeze, batch, blind review and the summary comparison.
- The full suite passes: `Ran 1036 tests`, `OK (skipped=3)`.
- An end-to-end run on a fictional temp root went through every step with faked mflux: 45 of 45 checks pass, and nothing was written outside the temp root (section 3).
- That run found one bug: `freeze` crashed on a LoRA cell with no checkpoint or strength. It is fixed (T9 reopened, critic PASS) and the re-run passes (section 3.3).
- Your working copy `sim/data/config/` does not have the LoRA methods and cells yet. Add them once with the tested merge command in `sim/COMMANDS.md` (found by the T11 critic, section 3.2).
- No real training has happened. Everything that needs Colab, a real LoRA or your ratings is still yours to do (section 10).
- No paid call was made and nothing was downloaded. `SPEND.md`, `GLOSSARY.md` and `docs/adr/` are unchanged. Nothing is committed.

## 2. Tests

| Check | Command | Result |
|---|---|---|
| Start of T11 | `.venv/bin/python -W ignore -m unittest discover -s sim/tests` | `Ran 1032 tests in 322.160s` / `OK (skipped=3)` |
| After the freeze fix (T9 reopened) and the T11 doc edits | same | `Ran 1036 tests in 316.320s` / `OK (skipped=3)` |

After the working-copy merge step was added to the docs, the final run gave `Ran 1036 tests in 315.476s` / `OK (skipped=3)`.

A run made while `sim/COMMANDS.md` was being edited failed once in `test_face_input.ZzSideEffectsTest.test_nothing_written_in_repo`. That test compares the modification times of files under `sim/`, so the doc edit itself tripped it. The re-run with no edits in progress passed.

The suite was at 802 tests before T1. The new test files are `test_lora_config.py`, `test_training_pack.py`, `test_lora_register.py`, `test_lora_runs.py`, `test_colab_notebook.py`, `test_lora_cells.py`, `test_lora_method.py`, `test_lora_live.py`, `test_lora_tune.py`, `test_lora_review.py` and `test_lora_freeze_cmd.py`.

## 3. End-to-end run on a fictional data root

The driver script is in the session scratchpad (`T11/e2e_driver.py`), not in the repo. It made a temp root with fictional training faces, a temp data root, a temp models folder, and temp copies of the register, the training record, the config folder and the face registry. Every image is a synthetic test pattern labelled fictional.

### 3.1 Steps and results

| Step | How | Result |
|---|---|---|
| pack | `training_faces.main(["pack", "--data-root", ...])`, 3 fictional faces | archive written; 4 full configs + pipeline-check config; manifest hashes match; 12 pairs; no rated face id; pipeline check 100 steps |
| record the pipeline check | `python -m simulator.lora_runs add ... --record <temp>` | ok, 2.5 units used |
| gate | `lora_runs add --kind full` before review | refused ("needs a pipeline_check run marked reviewed first") |
| wrong units | after (480) > before (470) | refused |
| review-check | `lora_runs review-check --note ...` | ok |
| full run | `lora_runs add --kind full` (497.5 -> 470) | ok; `status` shows `units used: 30 / 400 units` |
| register | `lora_register add` for `pipeline-check-P-01x9B` and `P-03x9B` (2 checkpoints), `--register`/`--models-root` temp | ok; `check` clean |
| changed file | one byte of a checkpoint flipped, then `check` | exit 1, 1 problem naming that file |
| set the cell | `cells.change_lora('P-03.FLUX2K9L', ...)` on the temp cells copy | changed in place, version 1 |
| measure | `measure.measure('FLUX2K9L', visible_change_id='P-03', ...)` | ok, both views; mflux got the registered absolute path and strength 1.0; notes name the LoRA |
| tune sweep | `commands.main(["tune", "P-03.FLUX2K9L", 2 x --lora-strength, 2 x --lora-checkpoint, ...])` | 4 ok items, setting in both views' notes, 4 mflux loads, `cells.json` unchanged |
| bad checkpoint | sweep with an unregistered file | only that item fails, `error.E_LORA_NOT_REGISTERED` |
| same sweep again | | skipped as `done` |
| blind review | real backend `/api/review/items?round=tuning` (test client) | no LoRA folder, file, strength, method id or method name in the response |
| freeze a null cell | `freeze P-01.FLUX2K9L` | exit 2, `[error.E_LORA_NOT_SET]`, cells unchanged (after the fix) |
| freeze the set cell | `freeze P-03.FLUX2K9L` | frozen with `P-03x9B/P-03x9B.safetensors`, strength 1.0 |
| batch | `batch P-03.FLUX2K9L` | final records for both fictional rated faces, both views ok, files on disk, notes carry the frozen setting |
| rate + summary | `ratings.save_rating(..., "yes")`, then `summary.summarize_from_root` | comparison has 8 rows; P-03.FLUX2K9L frozen 2/2 with its setting; P-01.FLUX2K9L "not frozen" |
| change a frozen cell | `cells.change_lora(..., strength=0.8)` | version 2 added, version 1 byte-identical |
| nothing outside | mtimes and sizes of `sim/data`, `sim/models`, `sim/results`; hashes of `sim/*.json`, `SPEND.md`, `GLOSSARY.md`, `docs/adr/*`, spec, plan, `COMMANDS.md` | all unchanged; `git status --short` identical before and after |

### 3.2 Limits of this run

- mflux and mlx were faked (stand-in modules). The fake model returns its input image. No real LoRA was loaded.
- The real worker subprocess always reads `sim/model_register.json` and `sim/models/`. To use the temp register, the run replaced `worker.WorkerClient` with an in-process client that follows the same steps as the worker (load config, add `entry["lora"]`, find the method, `prepare`, `run_generate`). The real `Flux2Klein9BLora` class ran. The subprocess path with LoRA flags is covered by `test_lora_method.py` and `test_lora_live.py`.
- `measure.require_model_folder` was patched to return a temp stand-in folder, as the T7 tests do. The base-model folder check was not part of this run.
- `pack` was driven through its Python function. The CLI only takes `--data-root`, so it cannot point at another training list or faces folder.
- The fictional faces use P-03 because the stub landmarks put P-01 out of bounds. P-01 runs the same code.
- The run used a copy of the committed config templates (`sim/*.json`). It did not use your working copy `sim/data/config/`, which the commands read when it has a `cells.json`. The T11 critic found that this working copy (dated 2026-11-20) has no `FLUX2K4L` / `FLUX2K9L` methods and no LoRA cells. On your machine, `measure FLUX2K9L` would say `unknown method id` (exit 2), and `cells.change_lora` and `freeze P-01.FLUX2K9L` would say `unknown cell`. Fix: a one-time merge step, now in `sim/COMMANDS.md` ("Add the LoRA methods and cells to the working copy") and in section 10, step 7. It adds only the 2 methods and 4 cells, checks them with the project's loaders, writes atomically, and refuses if they are already there. It does not re-copy the methods template, which would reset your measured `FLUX2K9` `run_locally: true`.
- That merge command was tested only on scratch copies of `sim/data/config/`, never on the real folder. On a copy: it added the 2 methods and 4 cells and left every existing method and cell unchanged (`FLUX2K9` still `run_locally: true`). A second run refused. A copy with a changed `FLUX2K9` setting was refused with nothing written. After the merge, the `change_lora` one-liner worked, `freeze P-01.FLUX2K9L` refused with exit 2 and `E_LORA_NOT_SET`, `measure FLUX2K9L --visible-change P-01` got past the method lookup (it stopped at the tuning face, because the scratch data root has no faces), and `measure.set_run_locally` still works on the rewritten `methods.json`. On an unmerged copy, `measure FLUX2K9L` gives `unknown method id 'FLUX2K9L'`, as the critic said.

### 3.3 Bug found and fixed

- Found: `python -m simulator freeze P-01.FLUX2K9L` on a LoRA cell with a null checkpoint and strength crashed with a traceback (`LoraNotSetError`, exit 1) after you typed the cell id. `cells.json` was not changed.
- Cause: `cmd_freeze` in `commands.py` did not catch the new `cells.LoraNotSetError`.
- Fix (T9 reopened, critic PASS): `freeze` now refuses before asking, with exit 2 and `[error.E_LORA_NOT_SET]` naming the missing fields. It also catches the error around `cells.freeze` as a safety net. The confirmation screen now shows `LoRA checkpoint: folder/file` and `LoRA strength: n` (story 38). New tests: `sim/tests/test_lora_freeze_cmd.py`.
- Re-run: the e2e driver passes all 45 checks.

## 4. Git safety (story 46)

- `git status --short --untracked-files=all` lists no image, zip, safetensors, log or run summary.
- `git check-ignore -v`:
  - `sim/data/lora-pack/lora-pack.zip` -> `.gitignore:25 sim/data/`
  - `sim/models/P-01x9B/P-01x9B.safetensors` -> `.gitignore:29 sim/models/`
  - `sim/models/P-01x9B/run-summary.json` -> `.gitignore:29 sim/models/`
  - `sim/results/screenshots/x.jpg` -> `.gitignore:26 sim/results/`
- The committed `sim/lora_training_runs.json` and `sim/model_register.json` hold hashes and names only. Their loaders refuse image names, data URIs and long blobs.

## 5. Screenshots (from T10)

- `sim/results/screenshots/t10-review-lora-tuning-blind.jpg`: the rating page during a LoRA tuning round, with no setting names.
- `sim/results/screenshots/t10-summary-lora-comparison.jpg`: the summary with the P-01 / P-03 comparison (cropped at the bottom, T10 nit).

Both are git-ignored.

## 6. Units

| Unit | Main files | What the critic verified | Result |
|---|---|---|---|
| T1 | `sim/lora_config.json`, `simulator/lora_config.py`, strings keys | config loader rejects ~60 bad configs; strings additions only; pinned HF revisions and ai-toolkit commit spot-checked | PASS |
| T2 | `training_faces.py pack`, `simulator/lora_pack.py` | AC-1.1 to 1.7 with own synthetic faces; failures leave nothing; ai-toolkit JSON and `${VAR}` loading confirmed at the pinned commit | PASS |
| T3 | `sim/model_register.json` (2 new sections), `simulator/lora_register.py` | AC-3.1, 3.2, 3.4 with adversarial registers; atomic write; licences checked on live model cards | PASS |
| T4 | `sim/lora_training_runs.json`, `simulator/lora_runs.py` | AC-3.3, 3.4, gate, retrain limit, ~100 bad cases; re-checked after "units = balance left" | PASS |
| T5 | `sim/colab/train_lora.ipynb` | all 22 cells read; cell code run with stubs (gate, token isolation, summary); printed Mac commands accepted by the real CLIs | PASS |
| T6 | `config.py`, `cells.py` | method and cell rules, freeze refusal, change_lora in place vs version n+1 | PASS |
| T7 | `methods/flux2_klein_lora.py`, `methods/flux2_klein_9b_lora.py`, `worker.py` | mflux 0.24.0 `lora_paths`/`lora_scales` confirmed in source; real worker subprocess gives `prepare_failed` with the right keys | PASS |
| T8 | `methods.json`, `cells.json`, `runner.py`, `measure.py` | committed LoRA methods equal their base; 4 cells with caption prompts; null cells skipped; one worker per setting | PASS |
| T9 | `commands.py`, `runner.py` | sweep refusals, AC-2.8, same seeds, done-skip for sweeps; reopened for the freeze fix (1036 OK) | PASS |
| T10 | `summary.py`, `sim/viewer/*` | backend review endpoints leak nothing; comparison block correct; chosen rule unchanged; screenshots | PASS |
| T11 | `docs/lora-training-report.md`, `sim/COMMANDS.md` | this report | (orchestrator) |

## 7. Existing tests changed

Owner approved 2026-11-22 ("Yes, approve them"). These pin committed lists that the feature extends. Only these lines changed:

- `sim/tests/test_config_strings.py:12`: `EXPECTED_METHODS` += `FLUX2K4L`, `FLUX2K9L`.
- `sim/tests/test_config_strings.py:59-60`: cell count `5 * 5 + 3` -> `5 * 5 + 3 + 4`, comment updated.
- `sim/tests/test_config_v2.py:18`: `AI_METHODS` += `FLUX2K4L`, `FLUX2K9L`.
- `sim/tests/test_colour_match.py:98` and `sim/tests/test_whole_photo.py:136`: sorted lists += `FLUX2K4L`, `FLUX2K9L`.
- `sim/tests/test_runner.py:273` and `sim/tests/test_summary_ratings.py:489`: 28 -> 32.

Owner approved 2026-11-23 ("Yes, approve both"). Setup only, no assertion changed:

- `sim/tests/test_lora_cells.py` (a T6 test) setup drops the copied `FLUX2K9L` cells before adding its fictional `P-01.FLUX2K9L`.
- `sim/tests/test_config_v2.py` `test_old_format_cells_still_load` (new lines 213-216) gives LoRA cells a fictional checkpoint and strength 1.0 before freezing every cell.

No other existing test was edited or deleted.

## 8. User stories 1 to 49

"Owner/manual" means it can only be shown on Colab, with a real LoRA, or by your ratings. Those stories are not claimed as verified.

| # | Story (short) | How it was verified | Status |
|---|---|---|---|
| 1 | one pack command | `test_training_pack` AC-1.1; e2e | verified |
| 2 | check first, refuse on any problem | `test_training_pack` AC-1.3 (missing, hash, no C2PA), nothing written | verified |
| 3 | one dataset per change, both views | AC-1.1; e2e | verified |
| 4 | control, target, caption matched by name | AC-1.1 (byte-compared) | verified |
| 5 | caption = short English instruction per view | AC-1.2; `test_lora_config` | verified |
| 6 | four configs from committed settings | AC-1.5 (differ only in allowed fields) | verified (settings themselves UNVERIFIED, section 11) |
| 7 | tiny pipeline-check config | AC-1.5; e2e (100 steps) | verified |
| 8 | one archive under the git-ignored data folder | AC-1.7; section 4 | verified |
| 9 | manifest with hashes | AC-1.4; e2e; notebook check run with stubs (T5) | verified |
| 10 | rated sample faces never in a pack | AC-1.6; e2e | verified |
| 11 | committed notebook, no outputs, pinned installs, manifest check, pinned klein-base, one config | `test_colab_notebook` (static: no outputs, pins equal `lora_config.json`; cells run with stubs) | owner/manual (real Colab run) |
| 12 | stop with no GPU or wrong GPU | `test_colab_notebook` (`gpu_problem`) | owner/manual |
| 13 | show the GPU | notebook cell (static) | owner/manual |
| 14 | checkpoints at fixed steps plus final | config `save_every` (T2); notebook expected names (T5) | owner/manual |
| 15 | small run summary | `test_colab_notebook` (summary shape accepted by `lora_runs`); e2e used the same fields | owner/manual |
| 16 | reminder to note units before and after | notebook cells `UNITS_BEFORE` / `UNITS_AFTER` (static) | owner/manual |
| 17 | never upload anywhere but Colab and Drive | T5 critic read every cell; no hub push | owner/manual |
| 18 | LoRA folder recorded in the register | `test_lora_register` AC-3.1, 3.2; e2e | verified |
| 19 | register check reports missing or wrong hash | `test_lora_register`; e2e (byte flip) | verified |
| 20 | committed training record per run | `test_lora_runs`; e2e | verified |
| 21 | units used against the 400 cap | `test_lora_runs` AC-3.3; e2e (`30 / 400`) | verified |
| 22 | second retrain refused | `test_lora_runs` AC-3.3 | verified |
| 23 | `SPEND.md` on subscribe and cancel | none (no unit edits `SPEND.md`) | owner/manual |
| 24 | klein-base licences read and recorded | T3 recorded both in `colab_only` from the live model cards | owner/manual (you read them; see section 11, 9B clause) |
| 25 | two new methods | `test_lora_live` AC-2.1; `test_config_strings` | verified |
| 26 | four new cells | `test_lora_live` AC-2.2 | verified |
| 27 | cell names its checkpoint and strength | `test_lora_cells` AC-2.3 | verified |
| 28 | prompts start equal to captions | `test_lora_live` AC-2.2 | verified |
| 29 | same settings as the base, low RAM for 9B | AC-2.1; `test_lora_method` (9B MemorySaver) | verified |
| 30 | refuse not registered, missing, wrong hash | `test_lora_method` AC-2.6 (incl. real worker subprocess); e2e | verified |
| 31 | other visible change refused | `test_lora_method` AC-2.7 | verified |
| 32 | `measure` works on a LoRA method | `test_lora_live`; e2e | verified (faked mflux) |
| 33 | record notes say which LoRA and strength | `test_lora_method`, `test_lora_live`; e2e | verified |
| 34 | change checkpoint or strength in place | `test_lora_cells`; e2e | verified |
| 35 | `tune` sweeps several settings | `test_lora_tune` AC-2.8; e2e | verified |
| 36 | tuning records store the setting | `test_lora_tune`; e2e | verified |
| 37 | tuning round stays blind | `test_lora_review` AC-2.9; e2e (real backend); T10 screenshot | verified |
| 38 | freeze fixes checkpoint, strength, both prompts | `test_lora_cells`; `test_lora_freeze_cmd`; e2e | verified |
| 39 | frozen change makes a new version | `test_lora_cells` AC-2.4; e2e | verified |
| 40 | freeze refuses a half-set cell | `test_lora_cells`; `test_lora_freeze_cmd` (after the fix); e2e | verified |
| 41 | `batch` runs frozen LoRA cells, both views | `test_lora_live`; e2e | verified (faked mflux) |
| 42 | summary compares 4B, 9B, 4B + LoRA, 9B + LoRA | `test_lora_review`; e2e; T10 screenshot | verified (real numbers need your final round) |
| 43 | chosen-method rule unchanged | `test_lora_review` (story 43 tests); T10 critic compared `pick_chosen` with HEAD | verified |
| 44 | placeholder goes only with a chosen method | `test_lora_review` story 44; placeholder logic unchanged (`test_agent_placeholders`) | verified (no code change) |
| 45 | missed-freeze tuning results kept as "not frozen" | `test_lora_review` story 45; e2e | verified |
| 46 | no image or weight committed | section 4 | verified |
| 47 | LoRA illustrations carry the "not a prediction" label | LoRA records go through the same runner, viewer and app path as every cell; no LoRA-specific change there | verified by unchanged path only; look at it in your final round |
| 48 | adult sees LoRA illustrations only for a chosen method that passed | unchanged chosen-method and placeholder path (stories 43, 44) | owner/manual (needs your final ratings) |
| 49 | new user-visible text in the strings file | `test_lora_config` AC-2.11; `test_config_strings` | verified |

## 9. Owner decisions during this run

- 2026-11-23: units are the Colab **balance left**. Used = before - after, and after > before is refused (T4). The plan text said after - before.
- 2026-11-23: the two T8 setup-only test edits (section 7), approved in chat.
- Plain `tune` (no sweep options) still always adds a new record. The `done` skip applies to sweeps only (T9, orchestrator decision under your "go with the recommended option").

## 10. Your steps, in order

1. Subscribe to Colab Pro+. Add the line to `SPEND.md` (provider, purpose, cost).
2. Read the klein-base licences on Hugging Face: 4B (Apache-2.0) and 9B (FLUX Non-Commercial License v2.1). Read the 9B biometric clause (section 11). Accept the gated 9B terms.
3. Run `pack`: `.venv/bin/python sim/simulator/training_faces.py pack`.
4. Upload `sim/data/lora-pack/lora-pack.zip` to Drive (`MyDrive/lora-pack/`).
5. In `sim/colab/train_lora.ipynb`, run `CONFIG_NAME = "pipeline-check"`. Note the balance before and after. Download the run folder to `sim/models/pipeline-check-P-01x9B/`.
6. From `sim/`: `lora_runs add models/pipeline-check-P-01x9B/run-summary.json --units-before ... --units-after ...`, then `lora_register add pipeline-check-P-01x9B --change P-01 --base FLUX2K9`.
7. Once, from `sim/`: add the two LoRA methods and four LoRA cells to your working copy `sim/data/config/` with the merge command in `sim/COMMANDS.md` ("Add the LoRA methods and cells to the working copy"). Do not re-copy the methods template.
8. Set `P-01.FLUX2K9L` to the tiny LoRA with `cells.change_lora` (see `sim/COMMANDS.md`). Run `measure FLUX2K9L --visible-change P-01` and `tune P-01.FLUX2K9L` (with a few `--lora-strength` values) on face-05. Look at the result. If mflux cannot load it or it does nothing or harm, try the one file conversion; if that fails too, the Colab-generation follow-up spec applies.
9. `lora_runs review-check --note "what you saw"`. This is the gate.
10. Set `PIPELINE_CHECK_REVIEWED = True` and run the four full configs, one at a time. Record each: download to `sim/models/<lora id>/`, `lora_register add`, `lora_runs add --kind full`, `lora_runs status`. Stop at about 400 units.
11. Tuning rounds on face-05 with sweeps over checkpoints and strengths. Rate them blind and write notes. At most one retrain per LoRA if every checkpoint fails.
12. Set the approved setting with `cells.change_lora`, then `freeze` each LoRA cell you approve.
13. `batch`.
14. Final round in `serve --review`, then the summary.
15. Cancel Colab Pro+ and log it in `SPEND.md`.
16. Write the pipeline-check outcome (does a base-trained LoRA work on the 4-bit builds?) into this report and ADR 0008 in a `/grill-with-docs` session.

## 11. UNVERIFIED items

- **BFL starting settings** (rank, learning rate, steps, checkpoint interval, batch size), including **resolution 1024** and **pipeline_check_steps 100**. Check: Black Forest Labs' klein LoRA guide and `sim/lora_config.json` `settings_detail`. Resolution 1024 may run out of memory on a 24 GB GPU (T2 nit).
- **ai-toolkit edit config format**: `sd_trainer` with `control_path` on klein-base. The pinned commit has no klein edit example. Check: https://github.com/ostris/ai-toolkit/tree/73c84b091dd0f5647fc6a4b59122a2efc1c8147b/config/examples. The pipeline check answers it.
- **mflux LoRA loading** of ai-toolkit files, and `bake_lora=True` on the 4-bit distilled builds. The argument names are confirmed in mflux 0.24.0. Whether it loads and works is answered only by the pipeline check.
- **Unpinned downloads by ai-toolkit**: the text encoder (`Qwen/Qwen3-4B` / `Qwen/Qwen3-8B`) and the VAE (`ai-toolkit/flux2_vae`) are fetched without a pinned revision. Check: `extensions_built_in/diffusion_models/flux2/flux2_klein_model.py` at the pinned commit.
- **Colab torch vs the README torch**: the notebook uses Colab's torch; the README's torch 2.13 cu130 install line is not run (it needs your OK, it contacts the PyTorch package server).
- **Colab unit rate** (about 7-13 units per A100 hour, third-party figure) and **whether no API reports units**. You type the balance by hand.
- **klein-base 9B licence**: FLUX Non-Commercial License v2.1 lists biometric processing among prohibited uses. A face-editing LoRA may touch this. You read it before training (story 24). Check: https://huggingface.co/black-forest-labs/FLUX.2-klein-base-9B. The licence entries in the register are marked "UNVERIFIED legal reading".

## 12. ADR 0008 wording

ADR 0008 Consequences says "Four new methods become new cells". The spec and the glossary make it **two** methods (klein 4B + edit LoRA, klein 9B + edit LoRA) with **four** cells; the LoRA is chosen per cell. The code follows the spec. You may want to align the ADR wording in a `/grill-with-docs` session. No unit edited it.

## 13. Non-blocking nits, by unit

- T1: `HEX40` with `.match` accepts a trailing newline; Infinity accepted for `learning_rate`; a missing config raises `FileNotFoundError`; steps 2000 marked verified though picked from a range; `summary.not_frozen` duplicates `practice.not_frozen`; procedure-word check is substring-based.
- T2: memory on real-size images not marked UNVERIFIED in the docstring; pack reads `sim/face_registry.json` ids for its guard; doubled "pack refused: refused:"; non-`PackError` failures show a traceback; a backslash or quote in `LORA_PACK_DIR` would break the JSON; a list entry like `../x.png` could read outside the faces folder (owner-committed list).
- T3: symlinked checkpoints are followed (still hash-checked); `_NAME_RE` accepts a trailing newline; image-data check is heuristic; `check_lora` trusts a validated register; `lora_register add` does not cross-check `--base` (and `--change`) against the run summary's `base_repo` / `config_name` (it only checks that the summary file exists).
- T4: module docstring example still shows `--units-before 12.5 --units-after 20.1` (now refused); image-extension check is a substring test.
- T5: summary is named `run-summary.json` (matches the register default) not `run_summary.json`; README torch not installed; the gate trusts the run config's `config.name`; a non-string name gives a raw traceback (still stops).
- T6: `_plain_name` accepts NUL; guidance `1` vs `1.0` counts as equal; `change_prompt` makes a shallow copy on a frozen cell; `is_lora_cell` detects by field presence.
- T7: a dangling LoRA flag is treated as no LoRA (fails closed); LoRA flags to a non-LoRA method are ignored; an unreadable register reports `E_LORA_NOT_REGISTERED`; the hash is checked once at prepare, not on the 9B low-RAM reload.
- T8: inner variable `key` shadows the outer loop key in `runner._execute`; the `lora_not_set` skip line has no field names.
- T9: sweep lines print after per-record lines; not-fit skips in a sweep lack the setting; `sweep_settings` computed twice; a sweep's done-skip also matches an earlier plain tune with the same setting; "Sweep" is not a glossary term; no test for the safety-net `LoraNotSetError` branch in `cmd_freeze`; the refusal says "set them with change_lora first", which is a Python call, not a command.
- T10: `/api/review/summary` is reachable during a round (pre-existing); an old frozen version hides a newer unfrozen one in the comparison row; `error.E_LORA_*` keys are not in the viewer's key list yet; the summary screenshot is cropped; viewer comments are in English because a static test forbids Hangul in `sim/viewer`.
- T11: `pack` has no CLI option for another training list or faces folder; the worker subprocess cannot be pointed at another register or models folder; the working-copy merge is a documented script, not a command; the `freeze` refusal says "set them with change_lora first" without saying it is a Python call (see `sim/COMMANDS.md`).

## 14. Orchestrator's final check (2026-11-23)

Run mode: sequential, one worker and one independent critic per unit. T5's fix ran next to T6 (no shared files) after T5 had its PASS.

**What I checked myself**
- Baseline at the start: 802 tests, OK (skipped=3), git clean at `eec1a71`.
- Full suite at the end: `.venv/bin/python -W ignore -m unittest discover -s sim/tests` gives **1036 tests, OK (skipped=3)**. That is 234 new tests, with no failures.
- `git status`: only code, config, docs and test files. No image, archive, weight, log or run summary. Nothing is committed.
- `SPEND.md`, `GLOSSARY.md`, `docs/adr/` and the spec have no diff. No paid call and no model download were made.
- Browser check of the review viewer and summary, on a fictional data root (synthetic drawn shapes, built by `test_lora_review.build_lora_root`), served by the new `sim-review-lora-fictional` entry in `.claude/launch.json` on port 8799:
  - Tuning round with 5 LoRA tuning items. The page text and `/api/review/items?round=tuning` contain no checkpoint, file, strength, "lora", "flux" or "klein". The illustration label is shown on both views.
  - Summary: the P-01 / P-03 comparison has 8 rows. The setting is shown only for frozen LoRA cells. The unfrozen 4B + LoRA cell is marked "고정 전" (not frozen) with its tuning list. The chosen methods follow the existing rule.
  - No console errors.

**Screenshots** (git-ignored, `sim/results/screenshots/`)
- `final-review-tuning-lora-blind.jpg`: tuning round, LoRA item, no setting names.
- `final-summary-comparison-top.jpg` and `final-summary-comparison-bottom.jpg`: the comparison block and the main summary table.
- From T10: `t10-review-lora-tuning-blind.jpg` and `t10-summary-lora-comparison.jpg`.

**Things to know before your first real step**
- Run the merge step in `sim/COMMANDS.md` ("Add the LoRA methods and cells to the working copy") before any LoRA cell step. Your working copy `sim/data/config/` does not have the LoRA methods and cells yet. Make a backup first.
- The klein-base 9B licence (FLUX Non-Commercial License v2.1) lists "biometric processing" as a prohibited use. Read it before the notebook downloads the model (story 24).
- `.claude/launch.json` gained one entry (`sim-review-lora-fictional`) that points at a scratchpad folder. Remove it before committing if you don't want it.

**How the run went**

```mermaid
flowchart TD
  B[Baseline 802 OK] --> T1[T1 config + strings: PASS]
  T1 --> T2[T2 pack: PASS]
  T2 --> T3[T3 register: PASS]
  T3 --> T4[T4 training record: PASS]
  T4 -->|owner: units = balance left| T4b[T4 re-check: PASS]
  T4b --> T5[T5 notebook: PASS]
  T5 -->|gate hole fixed| T5b[T5 re-check: PASS]
  T5 --> T6[T6 cell rules: PASS]
  T6 --> T7[T7 runners: PASS]
  T7 --> T8[T8 go live: STOP]
  T8 -->|owner approved 2 test setup edits| T8b[T8: PASS]
  T8b --> T9[T9 tune sweep: PASS]
  T9 --> T10[T10 review + summary: PASS]
  T10 -->|ids dropped from summary| T10b[T10 re-check: PASS]
  T10b --> T11[T11 e2e: STOP, freeze crash]
  T11 -->|T9 reopened, fixed| T9b[T9 re-check: PASS]
  T9b --> T11b[T11 docs: FAIL, live config lacked LoRA cells]
  T11b -->|merge step added| T11c[T11: PASS]
  T11c --> F[Final: 1036 OK, screenshots]
```

## 15. Pipeline check on Colab and the Mac (2026-11-23)

Done by the owner and Claude after the build. Result: **passed** (`lora_runs review-check`, run-01, owner agreed).

- **Colab run.** `pipeline-check` (9B, P-01, 100 steps) on an A100 80GB: 11 min 20 s, 4.11 units (600 -> 595.89). Checkpoint 663 MB, hash checked on the Mac, registered as `pipeline-check-P-01x9B`.
- **Notebook fix.** Colab now runs Python 3.13; ai-toolkit pins `scipy==1.12.0`, which has no 3.13 wheel. Section 3 installs `requirements.txt` without that line and keeps Colab's scipy (1.16.3); command output now shows in the cell.
- **Loading on the Mac.** mflux loads the ai-toolkit file (224/224 keys). Baked into the 4-bit build (`bake_lora=True`) only 52% of the LoRA survived and memory rose to 14.6 GB with 13 GB swap growth (`not_run_locally`). Unbaked (`bake_lora=False`, now the LoRA methods' setting, `test_lora_unbaked.py`): 8.6 GB peak, 0 swap, 143 s per view. No file conversion was needed.
- **Effect on face-05.** A visible change that grows with strength (0.5 / 1.0 / 1.5); eyebrows stay natural (unlike FLUX2K9 as-is), but the change is mostly darker lashes so far.
- **Lashes in the training pairs.** About half of the P-01 "after" images also darken or define the lashes. The owner accepted this (2026-11-24): it is subtle next to the eyebrow problem, and real "after" photos often show makeup. To weigh in tuning: prefer the setting with the least lash change that still shows the crease; mention it in the write-up.
- **LoRA alpha.** The config says `linear_alpha: 64`, but ai-toolkit trained with alpha 128 (log) and stored no alpha in the file, so loaders apply it at full scale; training and loading agree.
- **Resume option.** Section 6 has `RESUME_FOLDER` to continue a cut-off run from its last saved checkpoint (`test_colab_resume.py`). UNVERIFIED on Colab: that ai-toolkit continues at the right step (read from its code only).
- **Tests changed (owner-approved 2026-11-23).** `test_lora_runs.py` and `test_lora_register.py` start from an empty copy of the record and register, and check that the committed files are valid instead of empty, because real runs are now recorded there.
- **For ADR 0008** (next `/grill-with-docs`): the pipeline-check outcome, unbaked loading, and the lash and lip-tint decisions.

## 16. Full training runs (from 2026-11-24)

- **run-02, P-01x9B.** 2000 steps on an A100 40GB, 3 h 11 min, 24.21 units (595.15 -> 570.94). 8 checkpoints (steps 250-1750 and final), hashes match the run summary; in `sim/models/P-01x9B/`, registered. `optimizer.pt` was not kept on the Mac (only needed to resume). Units used so far: 28.32 / 400.
- **Lip tint in the P-03 training pairs.** Checked before training P-03 (`sim/results/screenshots/p03-training-pairs-mouth.jpg`, git-ignored): hair, eyes and background do not change and lips get fuller, but about 4 of 25 front "after" images (tf-09, 12, 16, 18) also have pinker or glossier lips, and 3 (tf-16, 18, 23) slightly warmer skin. The owner accepted this (2026-11-24), the same way as the lashes. To weigh in tuning: prefer the setting with the least colour change that still shows fuller lips; mention it in the write-up.
- **run-03, P-03x9B.** 2000 steps on an A100 80GB, 3 h 3 min, 27.38 units (569.4 -> 542.02). 8 checkpoints, hashes match; in `sim/models/P-03x9B/`, registered. Units used so far: 55.7 / 400.
- **run-04, P-01x4B.** 2000 steps on an A100 80GB, 1 h 42 min, 17.02 units (541.28 -> 524.26). 8 checkpoints of 352.5 MB, hashes match; in `sim/models/P-01x4B/`, registered. The owner closed the laptop during training; Colab kept running and the queued section 8 wrote the summary (Pro+ background execution works).
- **run-05, P-03x4B.** 2000 steps on an A100 40GB, 1 h 46 min, 12.89 units (523.72 -> 510.83). 8 checkpoints, hashes match; in `sim/models/P-03x4B/`, registered. All four LoRAs are now trained: 85.61 / 400 units used in total (pipeline check included).

## 17. Tuning and freeze (2026-11-25)

- **Measure.** `FLUX2K4L` on the new face-05: 7.3 GB peak, 143 s for both views; passed with 0 swap after a restart (a first try with other apps open grew swap 4 GB and was marked not_run_locally). `FLUX2K9L` was measured in the pipeline check.
- **Sweep 1.** Each LoRA cell at steps 1000, 1500 and final x strength 0.8 and 1.0 (24 items, 0 failed, 1 h 25 min). Blind ratings: P-01 on 4B and 9B and P-03 on 9B were yes on all six settings; P-03 on 4B was no on all six ("only the tone changed").
- **Sweep 2, P-03 on 4B.** Steps 1500 and final x strength 1.25 and 1.5: not sure on three, no on one. Final at 1.5 was closest ("front good enough, side almost good enough"); the owner accepted it, following the rule that a subtle but correct side view counts.
- **Picking among passing settings.** The owner found all six passing settings usable. Rule used: strength 0.8, then the most change inside the region and the least drift outside (manifest `change_inside_mean` / `drift_outside_mean`). Rough pixel measures from one face, used only as a tie-breaker.
- **Frozen by the owner:** P-01.FLUX2K4L step 1000 @ 0.8; P-01.FLUX2K9L final @ 0.8; P-03.FLUX2K9L step 1000 @ 0.8; P-03.FLUX2K4L final @ 1.5.
- **Batch.** The four cells on face-02, face-05 and face-06, both views: 12 of 12 ok. Not rated yet: the final round waits until the owner has frozen every other cell wanted in the final version (one final round, ADR 0001).

## 18. Re-tune, final round and summary (2026-11-25 to 2026-11-26)

- **Re-tune.** All 23 unfrozen cells (A, QWEN21, FLUX3K, FLUX2K4, FLUX2K9) on the new face-05: 23 of 23 ok. Blind ratings: 9 yes, 2 not sure, 12 no. Most "no" notes describe method limits (A warps the side view; FLUX3K mostly shifts the tone), so no prompts were changed.
- **Plain vs LoRA (presentation).** Same face, same seeds, tuning ratings. P-01: plain 4B no (wrinkles, one eye in side view), plain 9B not sure (thicker eyebrows), both LoRAs yes. P-03: plain 4B no, LoRA 4B not sure; plain 9B and LoRA 9B both yes. Sheets: `sim/results/screenshots/plain-vs-lora-P-01.jpg` and `-P-03.jpg` (git-ignored). The plain P-01/P-03 FLUX2K cells stay unfrozen on the owner's choice.
- **Frozen by the owner (2026-11-26):** P-03.QWEN21, P-06.FLUX2K9, P-07.FLUX3K, P-07.FLUX2K4, P-07.FLUX2K9, P-08.FLUX3K, P-08.FLUX2K4, P-08.FLUX2K9.
- **Batch.** Those 8 cells: 15 of 15 ok (P-07 and P-08 do not fit face-02; P-08 does not fit face-06).
- **Final round.** 27 items (these 15 plus the 12 LoRA items), all rated by the owner.

| Visible change | Cell | face-02 | face-05 | face-06 | Yes |
|---|---|---|---|---|---|
| P-01 | FLUX2K4L | not sure | yes | not sure | 1/3 |
| P-01 | FLUX2K9L | yes | yes | not sure | 2/3 |
| P-03 | FLUX2K4L | yes | not sure | yes | 2/3 |
| P-03 | FLUX2K9L | yes | yes | yes | 3/3 |
| P-03 | QWEN21 | yes | yes | no | 2/3 |
| P-06 | FLUX2K9 | yes | yes | no | 2/3 |
| P-07 | FLUX2K4 | - | yes | no | 1/2 |
| P-07 | FLUX2K9 | - | yes | yes | 2/2 |
| P-07 | FLUX3K | - | yes | not sure | 1/2 |
| P-08 | FLUX2K4 | - | yes | - | 1/1 |
| P-08 | FLUX2K9 | - | yes | - | 1/1 |
| P-08 | FLUX3K | - | yes | - | 1/1 |

- **Summary code brought in line with ADR 0001 (2026-11-26, owner-approved).** `sim/simulator/summary.py` still applied the older "every face tried is yes" pass line (as amended 2026-11-18), so P-01 and P-06 had no chosen method. It now follows the 2026-11-20 per-face rule: the chosen method is the current cell with the most yes faces (then the shorter mean generation time, then the cell list order), among cells that are fully rated, not dropped and have at least one yes. A cell's own verdict still shows whether every face is yes; the labels now read "모든 얼굴 예" / "예 아닌 얼굴 있음". The simulator tab code was already per face (only yes illustrations of the chosen cell are shown) and is unchanged. Existing tests that asserted the old rule were changed with the owner's OK: `test_backend.py`, `test_backend_v2.py`, `test_summary_ratings.py` and `test_pass_line_v2.py` (pass-line key, the chosen-method expectations, and the "no proven cell" cases, now split into "most yes faces is still chosen" and "no yes face means no chosen method").
- **Chosen methods (final):**

| Visible change | Chosen method | Yes faces | What users see |
|---|---|---|---|
| P-01 eyelid | klein 9B + edit LoRA | 2/3 | face-02, face-05; face-06 "no example" |
| P-03 lips | klein 9B + edit LoRA | 3/3 | all three faces |
| P-06 nose bridge | klein 9B | 2/3 | face-02, face-05; face-06 "no example" |
| P-07 jawline | klein 9B | 2/2 | face-05, face-06 (does not fit face-02) |
| P-08 skin (trial) | klein 4B | 1/1 | face-05 only (a three-way 1/1 tie broken by the shorter generation time) |

  The simulator states above were checked by calling the backend's `face_treatments` on the real data. Screenshots: `sim/results/screenshots/final-summary.jpg` (before) and `final-summary-per-face.jpg` (after), both git-ignored.
- **Caveat.** Prompts were tuned on face-05, so its final ratings may be a little optimistic. P-08 rests on face-05 alone.
