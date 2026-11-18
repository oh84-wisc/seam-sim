# Spec: Simulator on sample faces, with review viewer and simulator tab

Feature 1 of 3 (order: this, then the face builder, then own-photo upload). This spec replaces the 2026-11-16 draft. It is written from the `/grill-with-docs` sessions of 2026-11-15 to 2026-11-17, including the instructor's feedback. Vocabulary follows `GLOSSARY.md`. It respects ADR-0001 (rating, as amended 2026-11-16/17), ADR-0002 (face input) and ADR-0003 (no real patient photos). The decisions are the owner's current best choices and may change.

## Problem Statement

The owner wants a simulator that shows a pre-consult adult what one visible change looks like on a face, for five common Korean cosmetic treatments. Every image carries the label "AI-generated illustration, not a prediction". Today:
- F0's methods mostly failed, and the instructor rated SDXL as old. Several newer open image-editing models might do better, but nobody knows which ones fit an 18 GB Mac or which ones work for which change.
- The owner has no fast, consistent way to judge illustrations. F0's three scales drifted between sessions.
- Some faces already have a trait (for example double eyelids). An illustration of that change on such a face is wasted work and likely broken.
- The pre-consult adult has nowhere to see the illustrations that are good enough.

## Solution

Four connected parts, all local on the owner's Mac, with no network calls at run time.

1. **Owner side: faces and illustrations.**
   - The owner registers the six ChatGPT sample faces (five rated faces and one practice face) with their face prompt and the face traits the owner sees.
   - Each face is turned into a face input (image plus landmarks), or rejected with a reason.
   - The fit rule decides which treatments fit each face. Illustrations are made only for faces that fit.
   - Five methods are compared on the Mac:
     - A: landmark warp, no AI model.
     - B2: SDXL inpainting, the old baseline.
     - Qwen-Image-2.1 with a mask.
     - FLUX 3 Image Klein, with the masked area pasted back.
     - FLUX.2 klein 4B, with the masked area pasted back.
2. **Owner side: practice and freezing.**
   - Each method's edit prompt for each visible change is tuned on the practice face.
   - The owner looks at the practice results with the method shown, then freezes the prompt.
   - Only frozen cells can run on the rated faces.
3. **Owner side: review viewer.**
   - A small local page where the owner rates each illustration blind, with one question: "'{변화}' 예시로 쓸 수 있나요?" (예 / 아니오 / 잘 모르겠음, plus an optional note).
   - It has a Compare view (opacity, Blink, zoom) and a Side-by-side view.
   - A summary applies the pass line, shows the face count, and picks one method per visible change.
4. **User side: simulator tab.**
   - A pre-consult adult confirms they are an adult and picks one of the five rated sample faces.
   - They then see the treatments that have a proven cell. On this face, a treatment either opens an illustration or is shown as unavailable with a neutral reason.
   - The original is shown next to the labeled illustration.

**Treatments and visible changes in this feature.** Each treatment is shown through exactly one visible change:

| Treatment | Visible change | Region | Face trait it starts from |
|---|---|---|---|
| 쌍꺼풀 수술 (double eyelid surgery) | 쌍꺼풀 라인 생김 (upper-eyelid crease appears) | both upper eyelids | monolid |
| 코 성형 (rhinoplasty) | 콧대가 또렷해짐 (nose bridge more defined)¹ | nose bridge; tip and nostrils unchanged | low nose bridge |
| 안면윤곽 (facial contouring) | 턱선이 갸름해짐 (jaw angles narrower) | lower face and jaw; cheekbones unchanged | wide jaw angles |
| 울쎄라·써마지 (Ultherapy/Thermage), **trial** | 피부결이 매끄러워짐 (skin texture smoother, fine lines softer) | skin of cheeks and forehead; shape and features unchanged | visible skin texture or fine lines |
| 입술 필러 (lip augmentation) | 입술이 도톰해짐 (lips fuller) | lips; mouth corners unchanged | thin lips |

¹ Renamed on 2026-11-18 by the owner, after the practice run: it was "콧대가 높아짐 (nose bridge higher)". A front-facing photo cannot show height; a higher bridge shows mostly as a clearer, straighter bridge line with shading along the sides. The description says this in one line, so users know what they are looking at. Side or three-quarter views are left as future work (they need new sample faces and region detection on side views).

## User Stories

**Owner: sample faces, traits and fit**
1. As the owner, I want to register each ChatGPT sample face, so that every face's origin is recorded. Each entry holds its file, its role (rated or practice), the source "ChatGPT, AI-generated", the generation date, the exact face prompt with any follow-up messages, and my checks (adult-looking, not resembling a real person).
2. As the owner, I want each face's face traits pre-filled from its planned row in the face prompt template and then confirmed or corrected by me, from what I see in the image, so that the fit rule uses the real face, not what the prompt asked for. The traits are: eyelid monolid/double; nose bridge low/high; jaw angles wide/narrow; skin lines visible/smooth; lips thin/full.
3. As the owner, I want to mark a face as approved or rejected, so that only faces I accepted are used.
4. As the owner, I want exactly one practice face, never rated and never shown to users, so that prompt tuning can't bias the ratings.
5. As the owner, I want each approved face turned into a face input (a square image plus its landmarks), so that every method gets the same kind of input.
6. As the owner, I want a face rejected with a clear reason when no face, more than one face, or a non-frontal face is found, so that bad inputs never reach a method.
7. As the owner, I want each visible change's region checked against its area bounds for every face, so that an empty or runaway region is caught before generation.
8. As the owner, I want the fit rule to decide which treatments fit each face, so that no illustration is made for a change the face already has.
9. As the owner, I want to see, per face, which treatments fit and which don't (and why), so that I can check the fit before any generation.
10. As the owner, I want the intake to refuse any image that is not a registered AI-generated sample face, so that a real photo cannot slip in.
11. As the owner, I want sample-face images, face inputs and illustrations kept in git-ignored local folders, so that no face image is ever committed.

**Owner: methods and models**
12. As the owner, I want all methods behind one method interface, so that adding or dropping a model means a configuration change, not a new code path.
13. As the owner, I want each model to run in its own worker process, one model at a time, so that memory stays isolated and a crash doesn't take down the batch.
14. As the owner, I want a model worker to start only when swap use is low, as in F0, so that the Mac does not thrash.
15. As the owner, I want each method's working size and settings (steps, guidance, quantization, mask feathering) read from configuration, so that I can lower the size if memory is tight without code changes.
16. As the owner, I want AI methods' output kept only inside the region mask and pasted onto the original, so that nothing outside the region can change, even for models with no mask support.
17. As the owner, I want models loaded only from local weights with offline mode on, so that nothing is downloaded or sent at run time.
18. As the owner, I want every new model download to wait for my approval, with its size, source and license, so that I control what lands on my Mac.
19. As the owner, I want each downloaded model's source, revision, size and hashes recorded, so that I can verify or re-download it.
20. As the owner, I want a measured run of each model on the practice face (seconds, peak memory, swap growth), so that I know which models really fit before the batch.
21. As the owner, I want a model that doesn't fit, or is far too slow, marked "not run locally" with its numbers, so that it moves to the cloud question instead of blocking the batch.

**Owner: practice and edit-prompt freeze**
22. As the owner, I want a practice run that makes illustrations of the practice face for chosen cells, so that I can tune edit prompts before rating.
23. As the owner, I want the practice view to show the method name and the edit prompt next to each result, so that I can judge each prompt (practice is not blind).
24. As the owner, I want to freeze a cell's edit prompt once I approve its practice result, with the freeze date recorded, so that the rating uses a fixed prompt.
25. As the owner, I want the batch to refuse to run a cell on rated faces until that cell's edit prompt is frozen, so that I can't rate an unfinished prompt by accident.
26. As the owner, I want a change to a frozen prompt to create a new cell version that is rated fresh, so that old ratings never count for a new prompt.
27. As the owner, I want help from the agent with prompt wording, while the decision to freeze stays mine, so that the image judgment is always the owner's.

**Owner: making illustrations**
28. As the owner, I want one command that makes one illustration for every rated face × frozen cell where the treatment fits, so that I don't run cells by hand.
29. As the owner, I want exactly one illustration per face per cell from a saved seed, so that the yes rate reflects what users would get, with no best-of-N picking.
30. As the owner, I want every illustration checked for changes outside the region, so that an image that changes other features is never shown.
31. As the owner, I want a seeded method retried once with the next seed when the drift check fails, then recorded as failed, so that one bad sample doesn't sink a face, but failures stay visible.
32. As the owner, I want a method error or crash recorded as a failure while the batch continues, so that one crash doesn't stop the whole run.
33. As the owner, I want every saved illustration to carry the label strip "AI가 생성한 예시 이미지이며, 결과를 예측하지 않습니다 / AI-generated illustration, not a prediction", so that the label is part of the image itself.
34. As the owner, I want each original saved with its own "AI-generated face" strip at the same size, so that original and illustration can be overlaid exactly.
35. As the owner, I want each illustration recorded with face, visible change, method, cell version, seed, status, drift numbers and generation time, so that I can trace any image.
36. As the owner, I want illustration ids that reveal nothing about the method, so that blind rating stays blind.
37. As the owner, I want the batch grouped by method, so that each model loads once.
38. As the owner, I want a batch I stopped to resume without redoing finished illustrations, so that long model runs are not wasted.

**Owner: review viewer and summary**
39. As the owner, I want the viewer to open on the Compare view, so that I start with the most precise check.
40. As the owner, I want an opacity slider in Compare that starts at 50, so that I can fade between original and illustration.
41. As the owner, I want a Blink toggle that switches between original and illustration every 250 ms, so that small changes jump out.
42. As the owner, I want zoom at 1x, 2x and 3x, so that I can inspect details such as skin texture and eyelid creases.
43. As the owner, I want a Side-by-side view at 1x, so that I can apply rule 1 ("visible at 1x side by side").
44. As the owner, I want one question with three buttons (예 / 아니오 / 잘 모르겠음) and a one-line hint restating the rule, so that rating is fast and means the same thing every time.
45. As the owner, I want an optional note box per illustration, so that I can record why.
46. As the owner, I want the label visible on every illustration in the viewer, so that the rule holds on every screen.
47. As the owner, I want method names, seeds, cell versions and file names hidden while rating, so that I can't favour a method.
48. As the owner, I want the order shuffled with a saved seed, so that the order is random but the same each time I reopen.
49. As the owner, I want my answers saved to a local file right after each click, so that I lose nothing if I close the page.
50. As the owner, I want to change an answer later, with the latest answer kept, so that I can fix a mis-click.
51. As the owner, I want to see how many illustrations I have rated out of the total, so that I know how far along I am.
52. As the owner, I want failed generations left out of the rating queue but counted in the summary, so that I don't rate a missing image, yet the cell still pays for it.
53. As the owner, I want a summary per cell with method names shown, so that I know which cells are proven. It shows faces tried, yes, no, not sure, failed, unrated, the yes rate, the face count next to it (e.g. "4/4") and pass, fail or incomplete.
54. As the owner, I want "not sure" and failed generations to count as not yes, so that only clearly good cells pass.
55. As the owner, I want the pass line applied exactly (at least 80% yes over the faces tried, no minimum number of faces), so that "proven" is never a judgment call.
56. As the owner, I want the summary to name one chosen method per visible change, so that the tab never has to choose. The rule: highest yes rate among its proven cells, then more faces tried, then the faster method.
57. As the owner, I want a treatment with no proven cell (for example the Thermage trial if it fails everywhere) marked as not proven in the summary, so that I can decide to drop it.
58. As the owner, I want the ratings file to be git-ignored and blocked by the git hook, so that ratings are never committed.
59. As the owner, I want the viewer and the backend to make no network calls and answer only on localhost, so that nothing leaves my machine.

**Pre-consult adult: simulator tab**
60. As a pre-consult adult, I want the simulator in its own tab, so that I can find it apart from the chat.
61. As a pre-consult adult, I want to confirm "저는 성인입니다" before any controls work, so that the simulator is for adults only.
62. As a pre-consult adult, I want a short note that the tab shows areas where people commonly ask about a procedure, not what I need, and that I can talk to someone I trust or a professional first, so that I am not pushed toward a procedure.
63. As a pre-consult adult, I want to pick a sample face from thumbnails labeled as AI-generated faces, so that I know these are not real people.
64. As a pre-consult adult, I want to see only treatments that have a proven illustration, so that nothing unreviewed is offered.
65. As a pre-consult adult, I want treatments that don't fit the chosen face shown as unavailable, with a neutral reason, so that I understand why without being told what anyone needs. Example: "이 얼굴은 이미 쌍꺼풀이 있어 예시 그림이 없습니다".
66. As a pre-consult adult, I want a treatment that fits but has no approved illustration for this face shown as unavailable with a neutral "no example yet" reason, so that a missing image doesn't look like an error.
67. As a pre-consult adult, I want a clear message when no treatment is available at all, so that an empty tab doesn't look broken.
68. As a pre-consult adult, I want the region outlined on the original with the wording "areas where people commonly ask about this procedure", so that I see where the change happens without being told I need it.
69. As a pre-consult adult, I want the original and the illustration side by side, with a drag slider between them, so that I can compare easily.
70. As a pre-consult adult, I want the label "AI-generated illustration, not a prediction" always visible on the illustration, so that I never take it as my own result.
71. As a pre-consult adult, I want only illustrations the owner rated yes, so that a rejected image is never shown to me even inside a proven cell.
72. As a pre-consult adult, I want all text in Korean, so that I can read it easily.
73. As a pre-consult adult, I want the tab to work without uploading anything, so that none of my data is involved.
74. As a pre-consult adult, I never want to see the practice face or any method name, so that what I see is only the reviewed examples.

**Owner: verification**
75. As the owner, I want browser screenshots of the practice view, the review viewer and the simulator tab saved locally, so that I can see that the screens are right without running them myself.

## Implementation Decisions

**Face registry (replaces the F0 face list for this feature)**
- Text only, committed; images stay in the git-ignored local faces folder.
- Each entry holds:
  - id, file name, role (`rated` / `practice`), source, generation date;
  - the face prompt and follow-up messages;
  - the owner's checks, status (`approved` / `rejected`) and note;
  - the five face traits.
- Trait values:
  - eyelid: `monolid` / `double`
  - nose bridge: `low` / `high`
  - jaw angles: `wide` / `narrow`
  - skin: `lines` / `smooth`
  - lips: `thin` / `full`
- The current six faces and their planned traits are in `docs/face-prompt-template.md`. The registry starts with those planned traits, each marked unconfirmed. The owner confirms or corrects every trait from the images, and the fit rule uses only confirmed traits. The intake also saves a trait sheet: the eyes, noses, lips and jaws of all approved faces cropped side by side, so the owner judges them with one standard.
- Exactly one approved face may have the role `practice`.

**Visible changes and the fit rule**
- Each visible change has: an id, its treatment, display keys, a region (built from landmark groups), area bounds, and the trait value it starts from.
- Ids are internal only: they appear in configuration, files and the owner's summary, never in the simulator tab or the rating question, which show the Korean names. Ids keep a stable meaning:
  - P-01 (eyelid crease) and P-03 (lips fuller) keep their ids.
  - The changed or new visible changes get new ids: P-06 nose bridge more defined (first named "nose bridge higher"), P-07 jaw angles narrower, P-08 skin texture smoother.
  - P-02 (nose narrower), P-04 (forehead lines) and P-05 (jaw more defined) are retired and left unused.
- Fit: a treatment fits a face when the face's trait equals its visible change's starting trait. The fit result for a face lists, per treatment, `fits` or `does_not_fit` with the trait that blocked it. It never contains words like "needs" or "recommended".
- The skin region (cheeks and forehead skin, excluding eyes, brows, nose and lips) and the new nose-bridge and jaw regions need new landmark groups and area bounds. Their defaults are set on the practice face and recorded.

**Face input (ADR-0002)**
- One module makes a face input from a registered, approved face. It normalises the image to a 1024×1024 square (centre crop, then resize), finds landmarks with the MediaPipe Face Landmarker, and stores image and landmarks under the face id.
- The detector reports up to two faces, so "more than one face" can be detected and rejected.
- Rejection reasons: `no_face`, `multiple_faces`, `not_frontal`, `not_registered`. The frontal check is a landmark-symmetry test with a configurable limit. The six current faces measured nose offsets of at most 1.4% of face width, so the default limit is set above that and recorded.
- A region outside its area bounds marks only that face × change as `region_out_of_bounds`.
- The detector is injected, so tests run with stub landmarks and no model.

**Methods and cells**
- A cell is one visible change × one method × one edit-prompt version.
- The cell list comes from configuration: which methods apply to which visible changes, each with its edit prompt, version and frozen flag. Method A applies only to shape changes (nose bridge, jaw, lips), not to the eyelid crease or skin.
- One method interface for all: prepare once, then "generate(face input, visible change, edit prompt, seed) → raw image".
- A runs in-process, is deterministic, and gets no retry.
- Each AI method runs in a separate worker process, extending the F0 worker protocol:
  - one model at a time;
  - the batch is grouped by method;
  - a worker starts only when swap use is below the F0 limit (1 GB).
- Every AI method works at its configured working size. The runner resizes the face input for it, resizes the result back, and composites only inside the feathered region mask onto the original. Models without native masks (both FLUX klein models) rely on this composite. Qwen-Image-2.1 also gets the mask natively.
- Models are loaded from local folders with offline switches on. Each model is registered (source, revision, size, hashes, license) after an approved download. Prefer a ready-made quantized build that the runner can load directly. Community builds need the owner's approval as an exception, as for FLUX.2 klein 4B 4-bit.

**Edit prompts, practice and freeze**
- A practice run makes illustrations of the practice face for the chosen cells, using the same runner, drift check and labels. Its records are marked `practice` and never enter the rating queue, the summary or the tab.
- Freezing a cell records the freeze date and the edit prompt version. The batch on rated faces refuses any unfrozen cell, with a clear error.
- Editing a frozen prompt is only possible by creating the next version of the cell. Ratings and summary rows are tied to the cell version.

**Drift check and labels**
- After compositing, pixels beyond the dilated region (D = 0.05 × W) must be unchanged within the F0 tolerance. Otherwise the result fails with reason `drift`.
- A seeded method gets one retry with the next seed. Then the result is recorded as failed, and no showable image is kept.
- Every saved illustration gets the label strip (`label.result`, Korean and English) appended below. Each original gets the `label.original` strip, so both files are the same size. A region-outline version of the original uses `label.overlay`.

**Illustration manifest**
- Each record holds:
  - illustration id (random, method-blind), face id, visible change id, method, cell version, seed;
  - kind (`rated` / `practice`), status (`ok` / `failed`) with reason, drift numbers;
  - generation seconds, peak memory where measured, creation time, file references.
- A batch skips face × cell pairs that already have an `ok` record, so a stopped batch can be resumed.

**Ratings file**
- Local and git-ignored. The existing hook already blocks `ratings*.json` from commits.
- It holds: a format version, the shuffle seed, the rating-question string key, and one entry per illustration id. Each entry has the answer (`yes` / `no` / `not_sure`), note, time of the last change and number of changes.
- Writes are atomic. The latest answer wins.

**Summary, pass line and chosen method (ADR-0001)**
- Per cell version, faces tried = the approved rated faces that fit the treatment, have a face input, and have an in-bounds region.
  - yes = illustrations rated yes;
  - everything else (no, not sure, failed generation) is not yes.
- A cell is **proven** when yes ÷ faces tried ≥ 0.80 and faces tried ≥ 1. There is no other minimum. The face count is always shown next to the rate.
- A cell with unrated illustrations is shown as "incomplete" rather than failed.
- Chosen method per visible change: among its proven cells, the highest yes rate; then more faces tried; then lower mean generation time.
- Proven status and the chosen method are computed when asked, from the manifest and the ratings, never stored separately.

**Local backend (seam B)**
- One Python backend (FastAPI and uvicorn, added to the hash-locked requirements). It binds to 127.0.0.1, rejects requests whose Host is not localhost, and makes no outbound network calls.
- **Review mode** (on only when started in review mode):
  - Blind items: illustration id, original and illustration image links, the visible change's display text. Never method, seed, version or file names.
  - Save rating.
  - Practice items, which do include the method and edit prompt.
  - Summary, with method names and the chosen method per visible change.
- **Simulator routes:**
  - The rated sample faces (never the practice face) with thumbnails.
  - For one face, every treatment that has a chosen method, each with a state:
    - `available`: fits, and has a yes-rated illustration in the chosen cell;
    - `does_not_fit`: with the reason key for the blocking trait;
    - `no_example`: fits, but no yes-rated illustration for this face.
  - The labeled original, region outline and labeled illustration for one face × treatment.
- A strings route serves the visible text.

**Review viewer and practice view**
- Small plain-JavaScript pages (no framework, no `useEffect`-style abstractions). The archived F0 viewer is reference only.
- Compare view is the default: illustration over original, an opacity slider 0–100 starting at 50, a Blink toggle at 250 ms, and zoom 1x/2x/3x. Side-by-side view at 1x.
- Rating area:
  - the question `'{변화}' 예시로 쓸 수 있나요?`
  - the hint `예 = 1배에서 보임·부위·방향 맞음·밖은 그대로·자연스러움`
  - the buttons 예 / 아니오 / 잘 모르겠음
  - a note box, previous/next and a progress count
- The practice view reuses Compare and Side-by-side, shows the method and edit prompt, and has no rating buttons.
- The label is visible on every illustration.
- Excluded: Grid view, "show unrated only", used_compare tracking, flags, multiple scales, reveal gates.

**Simulator tab**
- React (Vite) + Tailwind, as one tab of the app. Data loads from event handlers (tab open, clicks), never from `useEffect`.
- Adult self-check gate: the controls stay locked until it is checked.
- A note that the tab shows areas where people commonly ask about a procedure, not a need, with a suggestion to talk to someone they trust or a professional.
- Flow:
  1. Face picker: five thumbnails labeled as AI-generated faces.
  2. Treatment picker: one control per treatment that has a chosen method. `available` works; `does_not_fit` and `no_example` are greyed out, with their neutral reason on tap.
  3. Original with region outline next to the labeled illustration, with a drag slider.
- The exact control style and position ("buttons under the face") is a placeholder, not a decision.
- Treatments with no proven cell are not listed at all. An empty state shows when none is available.
- Only pre-generated, yes-rated illustrations are shown. There is no generation from the tab.

**Visible text**
- All visible text (viewer, practice view, tab, labels, unavailable reasons, errors) lives in the strings file in Korean and English. The UI shows Korean. Pages fetch strings from the backend and contain no hard-coded Korean.
- New keys cover:
  - the five treatments and visible changes
  - one neutral reason per blocking trait, plus "no example yet"
  - the rating question and hint
  - the buttons and views
  - the tab texts and the empty state
- Old F0 scale and flag keys stay unused.

**Commands**
- Short, documented owner commands:
  - register and intake faces (with a per-face fit report);
  - measure a model on the practice face;
  - practice run;
  - freeze a cell;
  - run the batch;
  - start the backend (review mode on or off).

**Environment**
- The project environment is created first.
- FastAPI and uvicorn are added and the hash-locked requirements are re-generated.
- New model runners use the already-locked mflux, diffusers and torch where possible. Any new package needs the owner's approval like a download.

## Testing Decisions

**What makes a good test.** A good test checks behaviour you can see from outside a seam: inputs in, then results, files and HTTP responses out. It does not check internal helpers.

**Rules for every test:**
- Use synthetic images and stub landmarks, labeled fictional. Never a real face, never a sample face, and no model download or model load.
- Use a fake method in place of real models.
- Pass with the project command `.venv/bin/python -W ignore -m unittest discover -s sim/tests`, alongside the existing tests.
- Existing tests must not be edited.

**Seam A: simulator core (registry, fit, face input, runner)**
- AC-A1: A synthetic image with one injected face becomes a 1024×1024 face input with 478 landmarks. A non-square input is centre-cropped first.
- AC-A2: Injected results are rejected with these reasons:
  - no face → `no_face`;
  - two faces → `multiple_faces`;
  - an asymmetric stub beyond the limit → `not_frontal`;
  - an image not in the registry → `not_registered`.
- AC-A3: A region outside its area bounds marks only that face × change as `region_out_of_bounds`. Other changes on the same face stay usable.
- AC-A4: Fit rule, for a registry face with traits monolid / high / narrow / smooth / thin:
  - eyelid crease fits;
  - lips fuller fits;
  - nose bridge, jaw and skin are `does_not_fit`, each naming its blocking trait;
  - no result text contains "need", "필요" or "추천".
- AC-A5: The batch makes illustrations only for fitting rated faces × frozen cells, never for the practice face, and exactly one per pair.
- AC-A6: The batch refuses an unfrozen cell on rated faces with a clear error. A practice run of the same cell works, and its records are marked `practice`.
- AC-A7: Changing a frozen cell's edit prompt creates the next cell version. Records of the old version keep the old version number.
- AC-A8: Method A on a stub face gives an image the same size as the input, with every pixel beyond the dilated region unchanged.
- AC-A9: A fake AI method that changes the whole image is composited so that every pixel beyond the dilated region is unchanged.
- AC-A10: A saved illustration has the label strip appended, and the strip text equals `label.result` (Korean and English). The original has the `label.original` strip at the same size.
- AC-A11: A fake method that changes pixels outside the region after compositing (injected drift) gives `failed` / `drift`. A seeded fake method is called at most twice, and no showable image is kept.
- AC-A12: A fake method that raises, or a worker that exits, gives `failed` / `error`, and the batch goes on to the next pair.
- AC-A13: Re-running a batch skips pairs that already have an `ok` record. With two fake methods, each is prepared once (batch grouped by method).
- AC-A14: Illustration ids contain neither the method name, the cell version nor the seed.

**Seam B: local backend HTTP API** (started on a temporary folder with a fake manifest, fake registry and tiny synthetic images)
- AC-B1: Blind items contain no method, seed, version or file names. The order:
  - differs from manifest order;
  - stays the same for the saved seed;
  - leaves out failed generations and practice records.
- AC-B2: Saving `yes`, `no` or `not_sure` with a note updates the ratings file. Any other answer is rejected and changes nothing. A second save for the same id replaces the first and raises the change count.
- AC-B3: The pass line, with not sure and failed counted as not yes:

  | Faces tried | Result | Proven? |
  |---|---|---|
  | 5 | 4 yes | yes |
  | 4 | 4 yes | yes |
  | 1 | 1 yes | yes |
  | 9 | 7 yes | no |
  | 5 | 4 yes + 1 not sure | yes |
  | 5 | 3 yes + 1 not sure + 1 failed | no |
  | 4 | 3 yes | no |

  The summary shows the face count with each rate and includes method names. Unrated illustrations mark the cell "incomplete".
- AC-B4: The chosen method per visible change:
  - with proven cells at 4/4 and 4/5, the 4/4 one is chosen;
  - at equal rates (4/4 and 5/5), the one with more faces tried is chosen;
  - when still tied, the faster one is chosen;
  - a visible change with no proven cell has no chosen method.
- AC-B5: For a face, the simulator routes list only treatments that have a chosen method:
  - the state is `available`, `does_not_fit` with its reason key, or `no_example`;
  - an illustration rated no or not sure is never returned;
  - with no proven cell anywhere, the list is empty, not an error.
- AC-B6: The simulator face list never includes the practice face, and no simulator response contains a method name.
- AC-B7: Review and practice routes are unavailable when the backend is not in review mode. Practice items do include the method and the edit prompt.
- AC-B8: A request with a non-localhost Host header is rejected. The backend listens on 127.0.0.1 only.
- AC-B9: Every string key the pages need exists in both Korean and English in the strings response.
- AC-B10: The ratings file path is ignored by git (`git check-ignore` succeeds).

**Screens (browser screenshots, saved locally and git-ignored)**
- AC-S1: The review viewer:
  - Compare at opacity 50, with Blink on, and at zoom 3x;
  - Side-by-side at 1x;
  - a rating and a note saved, then shown again after a reload.

  The label is visible in every shot, and no method name is visible.
- AC-S2: The practice view shows the method and edit prompt, and has no rating buttons.
- AC-S3: The simulator tab:
  - the adult gate unchecked (controls locked), then checked;
  - the empty state with no proven cells;
  - with fixture data: one face showing an `available` treatment (region outline with its wording, labeled illustration, slider), a `does_not_fit` treatment with its neutral reason, and a `no_example` treatment.
- AC-S4: No hard-coded Korean in the page sources; all text comes from the strings response.

**Manual checks (not unit tests), each recorded with seconds, peak memory and swap growth:**
- The real MediaPipe intake on all six faces: one face each, frontal, regions in bounds, fit report matching the owner's traits.
- One measured run of each AI method on the practice face.
- One end-to-end illustration per frozen cell on the practice face through the real runner.

**Prior art:** `sim/tests/s3_support.py` (stub landmarks) and `sim/tests/test_t1.py` (small unittest checks on dummy data). The archived F0 viewer server is reference only (localhost Host check, atomic writes); don't copy it.

## Out of Scope
- The chat agent, its offer to show an illustration, the knowledge base, kb_search, consult notes and handoff.
- Qwen-Image-Edit-2511 (decided 2026-11-17: no local try; checked on a cloud GPU only if the local methods prove disappointing).
- Cloud GPU runs (RunPod) and LoRA training. Both follow the rules in `docs/proposal.md` section 9 and need separate approval with provider, purpose and cost. They plug in later as new methods or cell versions.
- FLUX.1 Kontext (does not fit: 18.5 GB peak in F0), FLUX.2 dev, OmniGen2 and other models not in the method list.
- The face builder (its face prompts, template vs LLM, and check-and-retry loop) and own-photo upload.
- Generating illustrations from the tab on demand.
- Extra visible changes (nose tip, cheekbones, mouth-corner lift).
- Review-viewer extras the owner excluded: Grid view, "show unrated only", used_compare, flags, multiple scales, reveal gates.
- The answer-review tab, English UI, and the other prototype tabs.
- New harness hooks (protected paths, strings-file check, spend cap) and the safety-reviewer and run-eval roles.

## Further Notes
- **Faces are ready.** The six ChatGPT faces are in the git-ignored faces folder. A landmark check on 2026-11-17 found one frontal face in each, with consistent framing. The owner still records the traits and checks in the registry; judge the noses of all six side by side.
- **Downloads waiting for approval:** Qwen-Image-2.1 (4-bit build) and FLUX 3 Image Klein (4-bit build). Sizes and sources are confirmed at approval time.
- **Cloud is optional.** RunPod is used only if a local model can't run, a full-size comparison is needed, LoRA training is chosen, or the local methods disappoint and Qwen-Image-Edit-2511 is worth checking. Each use needs the owner's approval ($30 cap, `SPEND.md`).
- **Memory is the main risk.** F0 never ran Qwen-Image-2.1 because of memory, and SDXL inpainting ran at about 57 s per image with no swap growth. Each model's practice-face measurement decides its working size. Raising the GPU memory ceiling (`sudo sysctl iogpu.wired_limit_mb=14336`, run by the owner, reset by a restart) is a fallback for a model that is just over the limit.
- **Licenses (UNVERIFIED legal reading):**
  - Qwen-Image-2.1 is research and non-commercial.
  - FLUX 3 Image Klein is free under $5M revenue.
  - FLUX.2 klein 4B is Apache 2.0.
  - SDXL inpainting (OpenRAIL++) forbids use "to provide medical advice".

  The project is a non-commercial course project, and labeled illustrations are not medical advice. Confirm with the instructor.
- **The Thermage trial** may produce no proven cell. Then it is simply not listed in the tab, and the owner decides whether to drop it from the treatment list.
- **The strict pass line stands:** failed generations count as not yes, the denominator is faces tried, and the summary has no reveal gate. F0's lesson suggests opening the summary only after rating is finished.
- No paid API is used by this feature.
