# Spec: Edit LoRAs for P-01 and P-03 on FLUX.2 klein 4B and 9B

Decided in `/grill-with-docs` on 2026-11-22. Decisions: ADR 0008 (resumed, revised 2026-11-22) and ADR 0003 (pairs section revised 2026-11-22). Terms: `GLOSSARY.md`. Training images and prompts: `docs/training-face-prompts.md`, `sim/training_faces.json`.

## Problem Statement

The owner wants the simulator to show two visible changes clearly that the local methods can't yet show cleanly. On face-05, klein 9B as it is thickens the eyebrows when it adds an upper-eyelid crease (P-01), and it overshoots when it makes the lips fuller (P-03). Rewording the edit prompts didn't fix either. Until a change has a chosen method, the demo shows a placeholder illustration (ADR 0011).

The owner has 100 approved training pairs (25 fictional training faces × front and profile × P-01 and P-03), made in ChatGPT. Nothing yet turns them into edit LoRAs or uses a LoRA in the simulator. There is also no record of how a LoRA was trained or what it cost, and nothing that compares 4B and 9B, with and without a LoRA, on equal terms.

## Solution

The owner trains four edit LoRAs on Google Colab Pro+, one per visible change and model: P-01 and P-03, each on klein 4B and klein 9B. Training uses ostris ai-toolkit on the undistilled klein-base weights and all 50 pairs of a change. The work runs in four stages, with no day slots:

1. **Setup and pipeline check.** The owner subscribes to Colab Pro+. A command on the Mac packs the training pairs and their captions into a dataset and training configs for ai-toolkit. A committed Colab notebook trains a tiny 9B LoRA from that pack. The owner downloads it, and the simulator uses it on face-05 through mflux. If mflux can't load it, or it has no effect or a bad effect on the 4-bit distilled build, one file conversion is tried (about 1 hour). If that also fails, generating on Colab becomes a follow-up spec (see Out of Scope).
2. **Train.** The four LoRAs train on Colab. Each run saves a few checkpoints. The owner downloads them into the git-ignored models folder, and they are recorded with their hashes. Each run's settings, GPU and compute units are written to a committed training record.
3. **Tune and freeze.** Each LoRA becomes a cell of a new method (klein 4B + edit LoRA, klein 9B + edit LoRA). Blind tuning rounds on face-05 pick the checkpoint and the LoRA strength. The edit prompts are exactly the training captions. If every checkpoint fails, one retrain per LoRA is allowed. Freezing a LoRA cell fixes its checkpoint, strength and both prompts together.
4. **Final round.** There is one final round for the whole simulator. It covers the LoRA cells plus every other cell the owner freezes before it starts (ADR 0001).

**Stop rule:** training stops once Colab use reaches about 400 units, or earlier if the owner calls the freeze. A LoRA cell that isn't frozen by then stays out of the final round. Nothing is trained once the final round starts.

Nothing changes for the pre-consult adult except that P-01 and P-03 may get a chosen method that replaces their placeholder illustrations. Every illustration keeps the "AI-generated illustration, not a prediction" label.

## User Stories

**Packing the training data**
1. As the owner, I want one command that turns the approved training pairs into an ai-toolkit dataset, so that I don't copy 100 pairs to Colab by hand.
2. As the owner, I want the pack to run the existing file check first and refuse to pack if any file is missing, changed or not an untouched ChatGPT PNG, so that only owner-approved images are trained on.
3. As the owner, I want one dataset per visible change, with front and profile pairs together, so that each LoRA learns its change in both views.
4. As the owner, I want each pair stored as the before image (the control), the after image (the target) and a caption, matched by name, so that ai-toolkit pairs them correctly.
5. As the owner, I want each caption to be the short English instruction for that change and view, so that the LoRA learns to follow the same words the simulator will send.
6. As the owner, I want the pack to also write one ai-toolkit training config per LoRA (P-01 × 4B, P-01 × 9B, P-03 × 4B, P-03 × 9B) from committed settings, so that 4B and 9B train with the same tool, data and settings apart from the model.
7. As the owner, I want a tiny pipeline-check config written next to the full ones, so that the first Colab run is short and cheap.
8. As the owner, I want the pack written under the git-ignored data folder as one archive, so that I can upload one file to Colab and no image ever reaches git.
9. As the owner, I want the pack to list its contents and a hash for each file in a manifest, so that the notebook can confirm the upload arrived complete.
10. As the owner, I want rated sample faces (face-02, face-05, face-06) to be impossible to include in a pack, so that the held-out test stays held out.

**Training on Colab**
11. As the owner, I want a committed Colab notebook, saved without outputs, that installs a pinned ai-toolkit version, checks the uploaded pack against its manifest, downloads klein-base at a pinned revision and trains one chosen config, so that every run is repeatable.
12. As the owner, I want the notebook to stop with a clear message if no GPU, or the wrong GPU, is attached, so that I don't spend units on a CPU session.
13. As the owner, I want the notebook to show which GPU it got, so that I can follow the fallback order A100, H100, L4.
14. As the owner, I want the notebook to save checkpoints at fixed steps, plus the final one, so that tuning can pick a checkpoint without retraining.
15. As the owner, I want the notebook to write a small run summary (config name, tool version, base model and revision, steps, GPU, start and end time, checkpoint files and hashes), so that I can download it next to the LoRA files.
16. As the owner, I want the notebook to remind me to note the compute units before and after the run, so that the 400-unit stop rule can be checked.
17. As the owner, I want the notebook never to upload anything anywhere except my own Colab session and Drive, so that the LoRAs and pairs stay private (ADR 0003).

**Recording LoRAs and cost**
18. As the owner, I want each downloaded LoRA folder (one per change and model) recorded in the model register with its base model, source (trained by the owner), license, checkpoint files and SHA-256 hashes, so that it's treated like every other model.
19. As the owner, I want the register check to report a checkpoint whose file is missing or whose hash doesn't match, so that a cell never runs with the wrong file.
20. As the owner, I want a committed training record with one entry per Colab run: which LoRA, pipeline check or full run, retrain or not, settings, GPU, units before and after, and the checkpoints it made, so that the presentation can show what was done and what it cost.
21. As the owner, I want a summary of total units used next to the 400-unit cap, so that I know when to stop training.
22. As the owner, I want the training record to refuse a second retrain of the same LoRA, so that the "at most one retrain" rule holds.
23. As the owner, I want `SPEND.md` updated when I subscribe and when I cancel, so that the paid service is logged.
24. As the owner, I want the klein-base 4B and 9B licenses read and recorded before the notebook downloads them, so that every model's terms are on file.

**Using a LoRA in the simulator**
25. As the owner, I want two new methods, klein 4B + edit LoRA and klein 9B + edit LoRA, each counted as its own method, so that "same model with and without a LoRA" stays two methods (glossary).
26. As the owner, I want four new cells (P-01 and P-03 × each new method), so that LoRA cells are tuned, frozen, batched and rated like any other cell.
27. As the owner, I want a LoRA cell to name its LoRA checkpoint and its strength, so that what the cell used is explicit.
28. As the owner, I want a LoRA cell's front and profile edit prompts to start out exactly equal to the training captions, so that the LoRA hears the words it was trained on.
29. As the owner, I want the LoRA methods to use the same settings as their base methods (steps, guidance, working size, whole-photo editing, colour matching, low-RAM mode for 9B), so that "as-is vs LoRA" is a fair comparison.
30. As the owner, I want a LoRA method to refuse to start with a clear message when its checkpoint isn't registered, is missing or has the wrong hash, so that I never rate an illustration made from the wrong file.
31. As the owner, I want a LoRA method that is given a visible change other than its LoRA's to refuse it, so that a P-01 LoRA is never used on lips.
32. As the owner, I want `measure` to work on a LoRA method, so that the pipeline check and the speed and memory numbers use the normal tools.
33. As the owner, I want the method to note in each record that a LoRA was used, which checkpoint and at what strength, so that the record says how the image was made.

**Tuning and freezing LoRA cells**
34. As the owner, I want to change a LoRA cell's checkpoint or strength in place while it's unfrozen, just like its prompts, so that tuning stays one workflow.
35. As the owner, I want `tune` to accept several strengths and checkpoints for one LoRA cell in one call, each becoming its own tuning item, so that I can compare them in one blind round without retyping the command.
36. As the owner, I want every tuning record of a LoRA cell to store the checkpoint and strength it used, so that the note I write is tied to the exact setting.
37. As the owner, I want the tuning round to stay blind, with no checkpoint, strength, method or file name visible in the review viewer, so that I can't tell settings apart.
38. As the owner, I want freezing a LoRA cell to fix its checkpoint, strength and both prompts together, so that the final round uses exactly what I approved.
39. As the owner, I want changing the checkpoint or strength of a frozen LoRA cell to make a new cell version, like a prompt change does, so that old ratings keep their old version.
40. As the owner, I want `freeze` to refuse a LoRA cell that has no checkpoint or no strength set, so that nothing half-set reaches the final round.

**Final round and results**
41. As the owner, I want `batch` to run frozen LoRA cells on every rated face they fit, both views, like any cell, so that the final round covers them.
42. As the owner, I want the summary to show passing faces per cell for P-01 and P-03 across as-is 4B, as-is 9B, 4B + LoRA and 9B + LoRA, so that I can present the model-size and LoRA comparison.
43. As the owner, I want the chosen-method rule to apply to LoRA cells unchanged (most passing faces, ties to the faster one), so that a LoRA wins only if it rates better.
44. As the owner, I want a P-01 or P-03 placeholder illustration to disappear only when that change has a chosen method, so that ADR 0011 is unchanged.
45. As the owner, I want the tuning results of a LoRA cell that missed the freeze kept and shown in the summary as not frozen, so that they can still go into the presentation.

**Safety and data**
46. As the owner, I want every training face, pair, pack, LoRA file and run summary image to stay git-ignored, so that no image or weight is ever committed.
47. As the pre-consult adult, I want illustrations made by a LoRA cell to carry the same "AI-generated illustration, not a prediction" label as every other illustration, so that I'm never misled about what I'm seeing.
48. As the pre-consult adult, I want LoRA illustrations to appear only for a chosen method that passed the final round, so that I only see illustrations the owner rated yes.
49. As the owner, I want new user-visible text (method names in the review viewer and summary) to go in the strings file, so that no text is written in code.

## Implementation Decisions

**Training pack (extends the training-faces command)**
- The training-faces module gets a `pack` subcommand next to `check` and `page`. It runs `check` first and refuses on any problem. It reads the training list, so it can't read the rated face registry.
- Output goes under the data root (git-ignored): one archive holding a folder per visible change with control (before), target (after) and caption files for each pair, matched by base name. It also holds one ai-toolkit config per LoRA, a pipeline-check config and a manifest with every file's SHA-256.
- Captions are kept in one committed config, per visible change and view. The pack writes the front caption for front pairs and the profile caption for profile pairs. Draft captions, for the owner to approve while reading this spec:
  - P-01 front: "Add a natural upper-eyelid crease on both eyes."
  - P-01 profile: "In this side view, add a natural upper-eyelid crease on the visible eye."
  - P-03 front: "Make the lips naturally a little fuller."
  - P-03 profile: "In this side view, make the lips naturally a little fuller."
- Training settings are kept in the same committed config: base model repo and revision per model, rank, learning rate, steps, checkpoint interval, resolution, batch size and the pipeline-check step count. Starting values come from Black Forest Labs' klein LoRA guide and ai-toolkit's klein edit example, and stay marked UNVERIFIED until the worker has read them there. 4B and 9B share every setting except the model.
- The same settings and captions also fill the LoRA cells' starting prompts. A test keeps them equal (see Testing).

**Colab notebook**
- A committed notebook, saved without outputs and run by the owner on Colab Pro+. The steps run in order: GPU check (stop if none, show its name), install a pinned ai-toolkit commit, mount Drive or upload the pack, check the manifest hashes, download klein-base at the pinned revision (the owner accepts gated terms on Hugging Face first if needed; the token is typed into Colab's own secret box and never saved in the notebook), train one chosen config, then write a run summary JSON next to the checkpoints.
- It contacts nothing outside Colab, Drive, Hugging Face (model download) and the ai-toolkit and pip sources. The pack and LoRAs are never pushed to a hub.
- Comments in the notebook are in Korean, in simple words (project rule).

**Model register and LoRA folders**
- Each trained LoRA is one folder in the git-ignored models folder, for example one for P-01 × 9B. The owner copies in the downloaded checkpoints and run summary.
- The model register gets an entry kind for edit LoRAs: base model folder, visible change, source "trained by the owner on Colab", license (follows the base model; recorded from the klein-base model card, UNVERIFIED until read), and checkpoint files with sizes and SHA-256 hashes. The register check covers them like the other models. Registering is a hash-and-write step that only the owner starts.
- klein-base 4B and 9B are recorded in the register with source, revision and license, with status "Colab only" (never downloaded to the Mac).

**Training record**
- A committed JSON record of Colab runs, with no images. One entry per run: LoRA (change × model) or pipeline check, full run or retrain, config hash, ai-toolkit commit, base revision, GPU, start and end, units before and after (typed by the owner from Colab's page, because Colab doesn't report units to the notebook; UNVERIFIED that no API exists), and the checkpoints made, with hashes.
- A small command prints units used against the 400-unit cap and refuses to record a second retrain for the same LoRA.

**Methods and cells**
- Two new methods in the methods config, klein 4B + edit LoRA and klein 9B + edit LoRA, each with the same model folder and settings as its base method and a flag saying it uses an edit LoRA. Their runners extend the existing klein runners and pass the LoRA file and strength to mflux's klein edit class through its LoRA arguments (mflux 0.24.0 takes LoRA paths and scales). For 9B, low-RAM mode stays on.
- Four new cells: P-01 and P-03 for each new method. A LoRA cell carries two new fields, the LoRA checkpoint (folder and file) and the LoRA strength. Config validation requires both on LoRA-method cells (they may be null only while unfrozen) and forbids them on other cells.
- The cells module treats checkpoint and strength like the two prompts. They are changed in place while the cell is unfrozen and fixed by freeze; changing them on a frozen cell adds version n+1. Freeze refuses a LoRA cell with a null checkpoint or strength.
- At prepare time, a LoRA method checks that the checkpoint is in the register for that change and base model, that the file exists and that its hash matches. Otherwise it fails with a clear message, and the worker reports `prepare_failed`. Asked for a different visible change, it raises the usual "not supported".
- Each record's notes hold the checkpoint and strength. Blind review items never show them, the same rule as for method, seed and version.

**Tune**
- `tune` gets options to sweep strength values and checkpoints for one named LoRA cell. Each combination is a separate tuning item, and its record stores the setting used. Without the options, the cell's current setting is used. Seeds follow the existing per-view rule.

**Unchanged**
- Rating, pass line, chosen method, placeholder illustrations, labels, the review viewer's blind rules, the simulator tab and the chat agent.

## Testing Decisions

**What makes a good test.** A good test checks behaviour you can see from outside a seam: commands and inputs go in, then files, records and messages come out. It doesn't check internal helpers.

**Rules for every test** (unchanged):
- Synthetic images labeled fictional, with fake C2PA chunks as in the existing training-face tests. Never a real face, a sample face or a real training face.
- No model download or load: mflux is faked.
- Temporary folders only. The committed lists, register and config are read, never written.
- Passes with `.venv/bin/python -W ignore -m unittest discover -s sim/tests`.
- Existing tests are not edited or deleted (CLAUDE.md). If an existing test pins a committed list that this feature extends (for example the AI-method list or the on-disk register entries), the plan names it and the owner decides first.

**Seam 1: training pack** (prior art: the training-faces tests)
- AC-1.1: With all 6 fictional files per made face in a temp folder, `pack` writes one archive with a P-01 and a P-03 dataset. Each has 2 pairs per made face (front and profile), each pair with control, target and caption matched by base name.
- AC-1.2: Every front pair's caption equals the committed front caption for its change, and every profile pair's caption equals the profile caption.
- AC-1.3: If `check` would report any problem (missing file, hash mismatch, no C2PA record), `pack` writes nothing and exits non-zero, naming the problem.
- AC-1.4: The manifest lists every file in the archive with a SHA-256 that matches the file.
- AC-1.5: The archive has four training configs, one per change × model, plus one pipeline-check config. The four differ only in model repo and revision, dataset and output name. The pipeline-check config has the committed short step count.
- AC-1.6: No rated sample face id appears anywhere in the archive.
- AC-1.7: Nothing is written outside the given data root.

**Seam 2: config, cells and the method runner** (prior art: the model-runner, v2 config and runner tests)
- AC-2.1: The committed methods config has both LoRA methods with the same steps, guidance, working size, whole-photo and colour-match settings as their base methods.
- AC-2.2: The committed cells have exactly four LoRA cells (P-01 and P-03 × each LoRA method), unfrozen, with front and profile prompts equal to the committed captions.
- AC-2.3: Validation rejects a LoRA-method cell without the LoRA fields, a non-LoRA cell with them, and a strength that isn't a positive number.
- AC-2.4: `freeze` refuses a LoRA cell whose checkpoint or strength is null. Freezing fixes both, and changing either on a frozen cell adds version n+1 with the old entry unchanged.
- AC-2.5: With a faked mflux and a registered fictional checkpoint, `prepare` then `generate` passes exactly that file path and strength to the klein edit class, and the 9B LoRA method keeps low-RAM mode on.
- AC-2.6: `prepare` fails with a clear message, and the worker reports `prepare_failed`, when the checkpoint is not registered, the file is missing, or its hash doesn't match.
- AC-2.7: A P-01 LoRA method asked for P-03 raises "not supported".
- AC-2.8: `tune` with two strengths and two checkpoints on one LoRA cell makes four tuning items with both views. Each record stores its checkpoint and strength.
- AC-2.9: Blind review items for LoRA cells contain no checkpoint, strength, LoRA file name or method.
- AC-2.10: The runner modules still import no model package at import time.
- AC-2.11: Every new user-visible string is in the strings file in Korean and English, and none contains "need", "필요" or "추천".

**Seam 3: model register and training record** (prior art: the register tests in the model-runner tests)
- AC-3.1: A fictional LoRA register entry with matching files passes the register check. A missing checkpoint file and a wrong hash are each reported.
- AC-3.2: An edit-LoRA register entry must name its base model folder, visible change, license and at least one checkpoint with size and hash.
- AC-3.3: The training-record command sums units used and shows them against the 400-unit cap. Recording a second retrain for the same LoRA is refused.
- AC-3.4: The training record and register contain no image data and no file outside the models folder.

**Not unit-tested (checked by hand)**
- The Colab notebook: checked by the pipeline check (a tiny 9B run loaded on the Mac and used on face-05) and by the first full run's summary.
- Whether a klein-base LoRA works on the 4-bit distilled builds: the pipeline check answers this. The result goes into the report and ADR 0008.
- Illustration quality: the owner's tuning and final rounds.

**Screenshots** (frontend rule): the review viewer during a LoRA-cell tuning round, showing no setting names, and the summary with the P-01/P-03 comparison, saved for the owner.

## Out of Scope

- **Generating LoRA illustrations on Colab** (the fallback if the pipeline check fails). It gets its own short follow-up spec, which brings Colab-made raw images through the same compositing, drift check and records. The owner may start that spec only after the pipeline check has failed.
- The two consistency LoRAs (dx8152, lrzjason): kept as a "later, if time" option (ADR 0008).
- LoRAs for P-06, P-07 or P-08. The training faces fit only P-01 and P-03.
- Training on the Mac with mflux.
- Separate front and profile LoRAs, held-out training faces, or captions in Korean.
- Publishing any LoRA, pack or pair anywhere (ADR 0003).
- Changes to rating, the pass line, the simulator tab or the chat agent.

## Further Notes

- **Stage order and owner steps:** subscribe to Colab Pro+ (and log it in `SPEND.md`), read and record the klein-base licenses, `pack`, pipeline-check run, register the tiny LoRA, `measure` + `tune` on face-05, then the four full runs, then tuning, freeze, `batch` and the final round. The plan should make the pipeline check a gate: no full training config is run before the owner has looked at the pipeline-check result.
- **Unverified until tested:** the Colab unit rate (about 7-13 units per A100 hour, third-party), BFL's suggested settings, whether mflux loads ai-toolkit's LoRA files, and whether a base-trained LoRA works on the 4-bit distilled builds.
- **OpenAI terms grey zone (ADR 0003):** the owner reads the live terms and tells the instructor. The LoRAs stay on the owner's machine and Colab.
- **The caption wording** above is a draft. The owner approves or changes it while reading this spec. After that, the captions and the LoRA cells' starting prompts are the same text.
- Runs alongside chat agent v1. No shared files except the strings file, which only gains keys.
