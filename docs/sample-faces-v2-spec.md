# Sample faces v2: archive the old face-05 and face-06 and register the remade ones

Written 2026-11-24 from the `/grill-with-docs` session of the same day. Vocabulary follows `GLOSSARY.md`. It respects ADR 0013 (remake face-05 and face-06, keep face-02, archive the old faces), ADR 0001 (rating; P-01/P-03 side-effect clarification), ADR 0002 (face input = image + landmarks), ADR 0006 (two views), ADR 0008 (edit LoRAs) and ADR 0011 (placeholder illustrations). The new face prompts are in `docs/sample-face-prompts-v2.md`.

## Problem Statement

The owner is about to start tuning the P-01 and P-03 edit LoRAs on the tuning face, face-05. The LoRAs were trained on training faces made with short, free prompts in everyday scenes. The rated faces, however, were made with a structured studio template. The owner decided to remake face-05 and face-06 with the same short, free prompts (ADR 0013), keeping their ids. face-02 stays.

The simulator cannot take this change today:
- **The data records which face id, not which image.** All 44 illustration records in the working data are tuning runs on the old face-05, 3 of them klein 9B + LoRA. Once the new face-05 is registered under the same id:
  - the tuning results would show old-face records as the latest for every cell not yet re-run;
  - the blind tuning round could mix old-face items with new ones;
  - the LoRA tune sweep would skip a strength/checkpoint as "already done" because the old face had it.
- **The P-03 placeholder** is an illustration of the old face-05. The simulator tab would show it next to the new face-05 original.
- **Registering fails on purpose.** `register` refuses a changed image of an approved face, and the stored face inputs and intake overlays are still the old face's.
- **There is no record of the old faces.** Nothing says how the old faces are kept, so their prompts, hashes and tuning story could be lost.
- **The committed registry and its tests follow the old template.** They check every face prompt against `docs/face-prompt-template.md`, which no longer describes face-05 and face-06.

## Solution

1. **A new `archive-face` command** retires one sample face's current images without losing anything:
   - it moves the images, face inputs and intake overlays to a dated archive folder in the data root;
   - it records the old entry (prompts, follow-ups, hashes, traits, checks, date) in an "archived faces" list in the registry;
   - it resets the live entry so the remade images can be registered;
   - it marks every illustration record made on that face as an archived-face record.
2. **Archived-face records are history only.** Every part that picks records leaves them out: blind rounds, tuning results, the sweep's skip, placeholders and the final batch's skip. The records, their files and their tuning ratings stay where they are for the write-up.
3. **The committed registry template** pre-fills face-05 and face-06 from the v2 prompts. The registry tests check face-02 against the old template and face-05/06 against the v2 doc.
4. **`COMMANDS.md`** gets the owner's steps: archive, make the faces with the v2 prompts, register, confirm, `intake --check`, `intake`, re-pick the P-03 placeholder, then tune.

The faces themselves are made by the owner in ChatGPT. This spec builds what is needed to take them in.

## User Stories

### Archiving a face
1. As the owner, I want one command that archives a sample face's current images, so that I can register a remade face under the same id.
2. As the owner, I want the archive to keep the old front and profile images (moved, not deleted), so that I can still show the old faces in the presentation.
3. As the owner, I want the archive to keep the old face inputs and intake overlays, so that the old region outlines remain viewable.
4. As the owner, I want the old registry entry recorded in full (face prompts, follow-ups, dates, hashes, traits, owner checks, status), so that I know exactly how the old face was made.
5. As the owner, I want each archive to carry the date it was archived, so that a face remade twice keeps both histories apart.
6. As the owner, I want the live entry reset after archiving (no hashes, no dates, status not set, traits unconfirmed, owner checks empty, prompts pre-filled from the v2 template), so that registering the new images follows the normal flow.
7. As the owner, I want the command to refuse when the face has any final-round illustration or rating, so that evidence that counts toward the pass line is never archived by accident.
8. As the owner, I want the command to refuse an unknown face id, so that a typo cannot reset a face.
9. As the owner, I want the command to refuse when the archive folder for that face and date already exists, so that a second run cannot overwrite the first archive.
10. As the owner, I want the command to print every file it moved and every record it marked, so that I can check what happened.
11. As the owner, I want a `--check` mode that prints what would happen without changing anything, so that I can look before I archive.
12. As the owner, I want the command to work when one view is missing (e.g. no profile image yet), so that a half-made face can also be archived.
13. As the owner, I want archiving to be all-or-nothing as far as the files allow, so that a failure halfway does not leave the registry saying "archived" while the images are still in place.
14. As the owner, I want the command to tell me when a placeholder points at an archived-face illustration and which line to remove, so that I can re-pick it.
15. As the owner, I want archiving one face to leave every other face untouched (face-02 in particular), so that kept faces keep their inputs and records.

### Archived-face records (history)
16. As the owner, I want every illustration record made on an archived face to be marked with that archive, so that the tools can tell old-face work from new-face work under the same id.
17. As the owner, I want archived-face records left out of the blind tuning round, so that I never rate an old-face item as if it were on the new face.
18. As the owner, I want archived-face records left out of the tuning results, so that each cell's latest result is on the new face-05 or shows nothing.
19. As the owner, I want the tuning run count per cell to count only new-face runs, so that the numbers match what I see.
20. As the owner, I want the LoRA sweep's "same setting already done" skip to ignore archived-face records, so that every setting is tried again on the new face-05.
21. As the owner, I want the final batch's "already done" skip to ignore archived-face records, so that a final illustration is always made on the current face.
22. As the owner, I want a placeholder that points at an archived-face record to be ignored, with a console warning, so that the simulator never shows an old-face illustration beside a new face.
23. As the owner, I want the existing tuning ratings (31 on the old face-05) kept unchanged in the ratings file, so that the tuning story stays available for the write-up.
24. As the owner, I want the old illustration files kept where they are, so that the records still point at real files.
25. As the owner, I want cells to keep their latest edit prompts, versions, LoRA settings and frozen state after archiving, so that tuning continues from the improved wording.

### Registering the remade faces
26. As the owner, I want `register` to accept the new images of an archived-and-reset face, so that I can record their hashes.
27. As the owner, I want `register` to keep refusing a changed image of an approved face that was not archived, so that the existing guard stays.
28. As the owner, I want `intake --check` to run detection, the view check and the region checks on the new images, so that I know before approving whether landmarks are found in both views.
29. As the owner, I want `intake` to write fresh face inputs and overlays for the new face, so that the runner never uses the old face's landmarks.
30. As the owner, I want the runner to refuse to use a face input whose stored image hash differs from the face's registered hash, so that stale inputs can never be used for a new face.
31. As the owner, I want the fit report to use the new face's confirmed traits, so that fit follows the new images.
32. As the owner, I want the trait sheet to show the new faces, so that I can confirm traits from the images.
33. As the owner, I want face-05 to remain the tuning face without any setting change, so that `tune` and `measure` work as before once it is approved.
34. As the owner, I want `tune` to refuse (as today) when the tuning face is not approved or has no face input, so that tuning cannot start on a half-registered face.

### Committed registry and docs
35. As the owner, I want the committed registry template to pre-fill face-05's and face-06's prompts from the v2 doc (front and profile, filled), so that the template matches what I will paste into ChatGPT.
36. As the owner, I want face-02's committed entry unchanged, so that it still matches the old template.
37. As the owner, I want the committed registry to start with an empty archived-faces list, so that archives exist only in my working copy.
38. As the owner, I want the registry rules to validate archived entries as strictly as live ones (text only, no image data, valid hashes and dates), so that a broken archive is caught.
39. As the owner, I want `COMMANDS.md` to list the remake steps in order (back up, archive, make faces, register, confirm, intake check, intake, re-pick placeholder, tune), so that I can follow them without this conversation.
40. As the owner, I want the "Faces to make first" section to point at the v2 prompts for face-05 and face-06, so that I don't use the old template by mistake.
41. As the owner, I want the archive folder and archived images git-ignored like every image, so that no face image is ever committed.

### Safety and limits
42. As the owner, I want no code path to delete an image, record or rating as part of this work, so that nothing is lost.
43. As the owner, I want the pre-consult adult never to see an archived-face image, so that the simulator always shows one face consistently.
44. As the owner, I want the v2 doc parsed by tests (front and profile prompts, trait phrases, face rows), so that the registry and the doc cannot drift apart.
45. As the owner, I want no change to user-facing strings in this work, so that it does not collide with the UI-polish session's edits to the strings file.

## Implementation Decisions

- **New `archive-face <face id>` command** in the simulator command line, using the same data root and registry options as the other commands. `--check` prints the plan and writes nothing. The steps:
  1. Validate everything and refuse if:
     - the face id is unknown;
     - the face has any final-kind illustration record or final-round rating;
     - the dated archive folder exists;
     - the registry is invalid.
     Each refusal prints an English owner message and exits with 2.
  2. Move the face's view images, its face-input folders (both views) and its intake overlays into a dated archive folder in the data root, e.g. `archive/<face id>-<YYYY-MM-DD>/`, keeping the same subfolder names.
  3. Mark the manifest records with that face id.
  4. Write the registry: add the archived entry, then reset the live entry.

  The registry and manifest writes use the existing atomic write. If moving files fails, the command moves back what it moved and exits 1 without touching the registry or manifest. Console text is English in code, as for every command, so no strings-file change is needed.
- **Registry format:** a new top-level `archived_faces` list. Each item has:
  - `archive_id` (`<face id>@<date>`), `face_id` and `archived_on`;
  - `folder`, relative to the data root;
  - `entry`: a full copy of the face entry as it was, with views, prompts, follow-ups, hashes, traits, owner checks, status and note.

  Validation checks archive ids are unique, the date format, and each copied entry with the same rules as a live entry (except role and status values, which are kept as recorded). The committed template has an empty list. A registry without the key is read as an empty list, so the format version does not change.
- **Reset of the live entry:**
  - hashes, generation dates and status become null;
  - owner checks become null;
  - each trait becomes `confirmed: false`, with its planned value from the v2 face row;
  - follow-ups are emptied;
  - the front face prompt becomes the v2 front prompt filled for that face, and the profile face prompt the v2 profile prompt filled. A face with no v2 row (face-02) is refused by the reset, so face-02 can only be archived after a v2 row is added to the doc.
- **Manifest record field:** an optional `archived_face` field holding the archive id. It is added to the record field list as optional; records without it are current. The manifest format version stays 2. Only `archive-face` writes it, and nothing removes it.
- **One rule for "current records":** a single helper decides whether a record is current (no `archived_face`). The following use it and leave archived-face records out:
  - the blind round items, both rounds;
  - the tuning results (latest record and run count per cell);
  - the sweep's same-setting skip;
  - the batch's done-skip;
  - placeholder validity, which logs a warning naming the archive id.
- **Ratings** are not changed. Ratings of archived-face records stay in the ratings file. Because those records drop out of the blind items, they are not shown for re-rating.
- **Face-input hash check:** loading a face input for a run compares its stored image hash with the registered hash for that face and view. On a mismatch, the run refuses that face with the existing "no face input" style skip, plus a message naming the face and view. This prevents stale inputs whatever order the owner runs the steps in.
- **The `register` guard is unchanged:** a changed image of an approved face is still refused. After `archive-face`, the face's status is null, so the new images register normally.
- **Placeholders:** the command does not edit the committed placeholder list. It prints a reminder naming each placeholder that points at a marked record. The guard above makes such a placeholder inert immediately.
- **Committed registry template:** face-05 and face-06 entries are re-filled from `docs/sample-face-prompts-v2.md`, front and profile, with planned traits from the v2 face rows. face-02 is unchanged. `archived_faces` is empty.
- **`COMMANDS.md`:**
  - add the `archive-face` section and a "Remake a face" sequence, starting with a backup copy of the working config, registry, manifest and ratings;
  - point "Faces to make first" at the v2 prompts.
- **Git:** the data root is already git-ignored. Check that the new archive folder falls under it and add an ignore rule only if it does not.

## Testing Decisions

- **A good test** checks behaviour seen from outside: what a command prints, its exit code and the files it leaves; what an HTTP endpoint returns; whether the committed registry matches the docs. It does not call private helpers or check internal data shapes beyond the documented file formats. All test data is fictional: synthetic drawn images on a temporary data root, as in the existing fixtures. No real or AI face image is read.
- **Seam 1, the command line on a fictional data root** (prior art: `test_commands_v2`, `test_training_pack`). Through `archive-face`, `register`, `intake --check`, `tune` / sweep and `batch`:
  - files moved (not deleted), the registry archived entry and reset entry, records marked;
  - every refusal case: unknown id, final record, final rating, existing archive, half-made face;
  - `--check` writes nothing;
  - rollback on a forced move failure;
  - face-02 untouched;
  - new images register after archiving;
  - a stale face input is refused;
  - the sweep re-runs a setting that only an archived-face record had.
- **Seam 2, the review backend's HTTP API** (prior art: `test_backend_v2`, `test_lora_review`, `test_agent_placeholders`):
  - archived-face records are absent from blind items in both rounds and from the tuning results, and run counts exclude them;
  - the old ratings are still in the ratings file;
  - a placeholder pointing at an archived-face record makes the treatment not illustratable, with a warning;
  - no response contains an archived-face image.
- **Seam 3, the committed registry and doc checks** (prior art: `test_registry_v2`, `test_registry_fit`):
  - face-02 matches the old template;
  - face-05 and face-06 match the v2 doc's prompts filled with their rows (front and profile) and planned traits;
  - `archived_faces` is empty;
  - the validation rules for archived entries hold.
- **Existing tests the owner allows to change** (protected path; workers may change only these, and only as described):
  - `test_registry_v2.py` and `test_registry_fit.py`: read the v2 doc for face-05 and face-06 and the old doc for face-02. Expected face prompts, planned traits and spot checks follow the face's own template. The rest is unchanged.
  - Any existing test that builds a manifest record field list exactly and fails only because of the new optional `archived_face` field: it may add that field to its expected list, nothing else.

  No other existing test may change. New tests go in new files.
- **Full suite** passes at the end with the project's test command, apart from the known skips.

## Out of Scope

- Making the new face-05 and face-06 images in ChatGPT, confirming their traits and approving them. The owner does this after the build, following `COMMANDS.md`.
- Re-picking the P-03 placeholder (owner's choice, after new tuning illustrations exist).
- Showing archived-face history in the review viewer or the summary page. It would need new strings, and the strings file is being edited by the UI-polish session. The history stays in the files for the write-up; a viewer section can be specced later.
- Adding more rated faces (open question, before the final round).
- Remaking or archiving face-02.
- Any change to tuning, freezing, the pass line, the chosen-method rule, the LoRA training notebook or Colab.
- Any change to `web/`, the chat agent or the strings file.

## Further Notes

- **Order for the owner:** back up → `archive-face face-05` → `archive-face face-06` → make the four images with the v2 prompts → `register` → confirm traits and checks by hand → `intake --check` → approve → `intake` → tune. If detection fails on a view after about three tries, make that face's scene plainer and record it in the v2 doc and the registry (ADR 0013).
- **UNVERIFIED:**
  - that no part of the runner or backend other than those listed picks manifest records by face id. The worker should search for every reader of the manifest and list them in the report.
  - whether `intake`'s profile limit (`profile_limit_frac`, still a draft) accepts everyday-scene profiles. The owner learns this from `intake --check` on the new images.
- **Interaction with the UI-polish session (Orchestrator 5):** this work touches neither `web/` nor the strings file. If a worker finds a user-visible string is needed, it stops and reports instead of editing the strings file.
- **Interaction with the LoRA session:** the Colab training session is unaffected. LoRA tuning on the Mac waits until the new face-05 is approved and has face inputs.
