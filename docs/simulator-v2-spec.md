# Spec: Simulator v2 — new face set, profile view, tuning rounds and an all-faces-yes pass line

This spec changes the built simulator (`docs/simulator-spec.md`, built 2026-11-17, report in `docs/simulator-report.md`). Anything this spec does not mention stays as in that spec. It is written from the `/grill-with-docs` session of 2026-11-18 on the instructor's feedback. Vocabulary follows `GLOSSARY.md`. It respects ADR-0001 and ADR-0002 (both amended 2026-11-18), ADR-0003 and ADR-0006 (two fixed views, not 3D). The decisions are the owner's current best choices and may change.

## Problem Statement

The owner built a simulator that illustrates one visible change on prepared sample faces, tuned prompts on a practice face, and was about to run the batch and rate. On 2026-11-18 the instructor gave feedback that changes the plan before any rating counts:
- **The faces don't match the audience.** Women are the main audience, with men in their 20s increasingly interested. The six faces (men in their 30s and 50s, a woman in her 30s, a practice man in his 30s) spread effort over faces that matter less.
- **A front photo can't show a nose change.** "Nose bridge higher" had to be renamed "nose bridge more defined" because height doesn't show from the front. A pre-consult adult who asks about rhinoplasty mostly cares about the side view.
- **3D was considered and is too much.** A real 3D face is research-level work, looks less like a photo and is too heavy for an 18 GB Mac. The pre-consult adult still needs some way to look at the face from the side.
- **80% is the wrong bar for three faces.** With only a few faces per change, "at least 80%" already means every face, and anything below it should not reach users.
- **The practice step is extra work with little benefit.** Tuning on a face that is never rated adds a face to make, register and measure, and practice results are judged differently from real ratings.

## Solution

The same four parts as before (faces and illustrations, prompt tuning and freezing, review viewer, simulator tab), changed like this:

1. **New face set, two views per face.**
   - Three rated sample faces: face-02 (woman, early 20s), face-05 (woman, mid 40s) and a new face-06 (man, early-to-mid 20s). face-01, face-03, face-04 and the practice face leave the registry.
   - Every face has a front image and a 90-degree profile image (facing the right edge), both made with ChatGPT from `docs/face-prompt-template.md`. The profile is made from the front image.
   - Each view becomes its own face input (image plus landmarks). The face check checks the expected view.
2. **Every visible change in both views.**
   - Each cell (visible change × method) makes a front and a profile illustration on every face it fits, with its own front and profile edit prompts. Method A is tried on profiles too.
   - P-06 goes back to its first name, "콧대가 높아짐 / Nose bridge higher".
   - Profile regions are built from the landmarks found on the visible side, widened toward the background so a change in the face's outline stays inside the region.
3. **Tuning rounds replace practice.**
   - The owner tunes every cell on face-05 (all five treatments fit it) in blind tuning rounds, writing why in the note box. The agent turns the notes into new edit prompts.
   - When a cell's tuning results are good enough, the owner freezes it. The batch runs frozen cells on all three faces, and a fresh final round rates them. Only final-round ratings count.
4. **One rating per face and cell, and a stricter pass line.**
   - The review viewer shows the front and profile illustrations of one face and cell together, each next to its own original, with the same single question.
   - Yes means: the change can be seen at 1x in at least one view, and in every view it is in the right region and direction, nothing else changed, and the image looks like a real photo.
   - A cell is proven only when every rated face it fits is yes.
5. **View switcher on the simulator tab.**
   - Two buttons, 정면 / 측면, switch the face, region outline and illustration between the two views. No 3D, no angle slider.

**Treatments and visible changes in this feature** (only the nose row changes):

| Treatment | Visible change | Region (both views) | Face trait it starts from | Rated faces it fits |
|---|---|---|---|---|
| 쌍꺼풀 수술 | 쌍꺼풀 라인 생김 (upper-eyelid crease appears) | upper eyelid(s) | monolid | 02, 05, 06 |
| 코 성형 | 콧대가 높아짐 (nose bridge higher) | nose bridge; tip and nostrils unchanged | low nose bridge | 02, 05, 06 |
| 안면윤곽 | 턱선이 갸름해짐 (jaw angles narrower) | lower face and jaw | wide jaw angles | 05, 06 |
| 울쎄라·써마지, **trial** | 피부결이 매끄러워짐 (skin texture smoother) | skin of cheek(s) and forehead | visible skin texture or fine lines | 05 |
| 입술 필러 | 입술이 도톰해짐 (lips fuller) | lips; mouth corners unchanged | thin lips | 02, 05, 06 |

## User Stories

**Owner: faces and views**
1. As the owner, I want the registry to hold exactly three rated faces (face-02, face-05, face-06), so that effort goes to the faces that match the audience.
2. As the owner, I want face-01, face-03, face-04 and the practice face removed from the registry while their image files stay where they are, so that nothing old is rated by accident and nothing is deleted.
3. As the owner, I want each registry face to have a front image and a profile image, each with its own hash, face prompt, follow-up messages and date, so that both views are traceable.
4. As the owner, I want `register` to record the hashes of both views, so that a changed image is noticed.
5. As the owner, I want a face approved only when both its views are present, so that no face ends up with one view on the tab.
6. As the owner, I want the profile image's face prompt recorded as the profile template plus the front image it was made from, so that I can redo it.
7. As the owner, I want `intake` to make one face input per view, so that the simulator works the same way on both images.
8. As the owner, I want the front image checked as frontal and the profile image checked as a side view facing the right edge, so that a wrong or mirrored image is caught.
9. As the owner, I want a profile that isn't turned far enough, or faces the wrong way, rejected with its own reason, so that I know to regenerate it.
10. As the owner, I want the profile check's limit set from the measured faces and recorded, so that the check isn't a guess.
11. As the owner, I want intake overlays of every region on both views, so that I can see where each profile region lands.
12. As the owner, I want the trait sheet to show both views, so that I judge the noses from the side too.
13. As the owner, I want fit to stay a property of the face, not of the view, so that a treatment is either available in both views or in neither.
14. As the owner, I want a region outside its area bounds in one view to mark that face × change as out of bounds, so that a half-working pair never reaches rating.

**Owner: profile regions**
15. As the owner, I want each visible change to have a profile region built from the landmarks MediaPipe finds on the visible side, so that it works on any profile without hand-drawing.
16. As the owner, I want each profile region widened toward the background on the facing side, so that a higher nose bridge or fuller lips stays inside the region.
17. As the owner, I want the profile regions and their area bounds marked as drafts until I have checked the overlays, so that I know which values are guesses.
18. As the owner, I want the profile region wording to be the same "areas where people commonly ask about this procedure" wording, so that no view says someone needs a change.

**Owner: cells and edit prompts**
19. As the owner, I want each cell to have a front edit prompt and a profile edit prompt, so that each view gets wording that suits it.
20. As the owner, I want both prompts frozen and versioned together, so that one rating always belongs to one pair of prompts.
21. As the owner, I want a change to either prompt of a frozen cell to make a new cell version, so that old ratings never count for new prompts.
22. As the owner, I want method A to have a front warp and a profile warp per shape change, so that it can be tried on profiles.
23. As the owner, I want P-03.QWEN21, P-06.QWEN21, P-07.FLUX2K4 and P-07.QWEN21 back in the cell list, so that every AI cell except B2 gets a chance on the new faces and views.
24. As the owner, I want B2 to stay out of every run, so that time isn't spent on a method that failed everything.
25. As the owner, I want P-06 named "콧대가 높아짐 / Nose bridge higher" again, with its description saying the profile shows the height, so that the name matches what the profile can show.

**Owner: running and measuring**
26. As the owner, I want every run to make both views of a face × cell, so that a rating always has both images.
27. As the owner, I want each view to have its own saved seed and its own one retry after a drift failure, so that one bad view doesn't change how the other was made.
28. As the owner, I want a face × cell to count as failed when either view fails, so that a half-made pair never reaches rating.
29. As the owner, I want colour matching and compositing to work on profile views as on front views, so that edits don't show as patches.
30. As the owner, I want `measure` to run on the tuning face (face-05), so that speed and memory are measured without a practice face.
31. As the owner, I want `measure` to record both views' seconds and memory, so that I know how long a round really takes.

**Owner: tuning rounds**
32. As the owner, I want a `tune` command that runs the named cells (or all unfrozen cells) on face-05 in both views, so that I can try new prompts.
33. As the owner, I want tuning to respect fit, so that tuning never runs a change on a face that already has the trait.
34. As the owner, I want tuning to refuse a frozen cell, so that a frozen cell isn't tuned by accident.
35. As the owner, I want each tuning run to keep the exact front and profile prompts it used, so that each tuning rating belongs to the prompts that made it.
36. As the owner, I want a re-run of the same cell to add a new tuning record rather than overwrite the old one, so that I can compare rounds.
37. As the owner, I want tuning items in the review viewer to be blind and shuffled like final items, so that I rate them the same way.
38. As the owner, I want the review viewer to tell me whether I'm in a tuning round or the final round, so that I don't mix them up.
39. As the owner, I want to explain my answer in the note box, so that the agent can turn my reasons into better prompts.
40. As the owner, I want a tuning results page that shows, after rating, each cell with its method, both prompts, my latest tuning answer and note, so that I can decide what to freeze or change.
41. As the owner, I want the agent's help to turn my notes into new prompt wording, while the decision to freeze stays mine, so that the judgment stays mine.
42. As the owner, I want tuning ratings never to count in the summary, so that tuning doesn't inflate the results.

**Owner: freeze, batch and final round**
43. As the owner, I want to freeze a cell when I'm happy with its tuning results, with the freeze date recorded, so that the final round uses fixed prompts.
44. As the owner, I want the batch to refuse an unfrozen cell, so that I can't put an untuned prompt in the final round.
45. As the owner, I want the batch to run every frozen cell on every rated face it fits, face-05 included, in both views, so that the final round is complete.
46. As the owner, I want a stopped batch to resume without redoing finished pairs, so that a crash costs little.
47. As the owner, I want the final round to be blind and shuffled with a saved seed, so that I don't know which method made which images.
48. As the owner, I want the final round to rate face-05 again, even if its image looks like the one from tuning, so that every face is rated under the same rule.

**Owner: rating both views at once**
49. As the owner, I want one rating item per face × cell showing the front pair and the profile pair together, so that I judge what the user will see.
50. As the owner, I want Compare (opacity, Blink, zoom) and Side-by-side to work for each view, so that I can check each image closely.
51. As the owner, I want the hint line to say the change only has to show in one view but every view must be clean, so that I apply the rule the same way each time.
52. As the owner, I want my answer and note saved per face × cell, with the latest answer winning, so that I can change my mind.
53. As the owner, I want an item with a failed view never shown for rating and counted as not yes, so that failures aren't hidden.
54. As the owner, I want the "AI-generated illustration, not a prediction" label visible on every illustration in both views, so that no unlabeled image appears.

**Owner: summary and pass line**
55. As the owner, I want a cell proven only when every rated face it fits has a final yes, so that only cells that worked everywhere reach users.
56. As the owner, I want not sure, failed and missing ratings to keep a cell from passing, with missing shown as "incomplete", so that the summary is honest.
57. As the owner, I want the summary to show the face count (e.g. 3/3, 1/1) for each cell, so that I see how much evidence each result has.
58. As the owner, I want the summary to say which face the prompts were tuned on, so that the report can say face-05's result may be a little optimistic.
59. As the owner, I want the chosen method per visible change to be the proven cell with the most faces, then the faster one, so that ties are settled the same way every time.
60. As the owner, I want unfrozen and dropped cells left out of the summary page, so that it shows only what went to the final round.
61. As the owner, I want the summary to show the skin smoother trial as 1/1 at most, so that I remember it rests on one face.

**Pre-consult adult: simulator tab**
62. As a pre-consult adult, I want to pick one of three AI-generated faces, so that I can look at an example close to me.
63. As a pre-consult adult, I want two buttons, 정면 and 측면, to switch between the front and side view, so that I can see changes like nose height from the side.
64. As a pre-consult adult, I want the view I picked to stay when I choose another treatment, so that I don't have to switch back each time.
65. As a pre-consult adult, I want the region outline, the original and the labeled illustration to match the view I'm looking at, so that I'm never comparing different angles.
66. As a pre-consult adult, I want the before/after drag slider to work the same in both views, so that I learn one control.
67. As a pre-consult adult, I want treatments that don't fit this face shown as unavailable with a neutral reason in both views, so that I understand why without being told I need anything.
68. As a pre-consult adult, I want to see only illustrations that passed, so that I'm not shown broken images.
69. As a pre-consult adult, I want every image clearly labeled "AI-generated illustration, not a prediction", in both views, so that I don't take it as my result.
70. As a pre-consult adult, I want the front view shown first when I open a face, so that I start from the familiar angle.
71. As a pre-consult adult, I want the adult self-check and the "areas where people commonly ask" note to stay, so that the tab stays neutral.

**Agent-side and safety**
72. As the owner, I want no method name, seed, version or tuning detail in anything the tab returns, so that users only see the illustration.
73. As the owner, I want all new visible text (정면, 측면, round names, hint line, profile reasons) in the strings file in Korean and English, so that no Korean is hard-coded in pages.
74. As the owner, I want the backend to stay local-only with no outbound calls, so that nothing leaves the Mac.
75. As the owner, I want profile images, illustrations and ratings to stay git-ignored like the front ones, so that no image or rating is committed.

## Implementation Decisions

**Face registry**
- The registry lists face-02, face-05 and face-06 only. There is no `practice` role any more; a registry that still contains one is rejected with a clear message.
- Each face has one entry per view (`front`, `profile`), each with file, image hash, face prompt, follow-up messages and date. Traits, owner checks and status stay per face.
- A face can be approved only when both views are registered.
- The committed registry stays an unfilled template, now of the three faces with both views and their planned traits from `docs/face-prompt-template.md`.
- File naming follows the template: `<face>.png` for the front, `<face>-90.png` for the profile.

**Face input and view check (ADR-0002, amended)**
- Each view of a face becomes its own face input, with the same normalisation (1024×1024 square, MediaPipe landmarks) as today.
- The front check is today's frontal check (`not_frontal`).
- The profile check uses the same nose-tip offset from the midpoint of the two face-side landmarks, but requires it to be large and toward the right edge. Reasons: `not_profile` (not turned far enough) and `wrong_direction` (facing left). The limit is set from the three measured profiles and recorded, as the frontal limit was.
- Detection, `no_face`, `multiple_faces`, `not_registered` and region bounds work the same for both views.
- A face × change with a region out of bounds in either view is `region_out_of_bounds` as a whole.

**Visible changes and regions**
- Each visible change keeps one id, one treatment, one starting trait and one set of display keys. It gains a profile region and profile area bounds next to its front region.
- Profile regions are built from landmark groups on the visible side, then widened toward the facing side (the right edge) by a configured fraction of the face width so the outline can move into the background. They are drafts until the owner checks the overlays on the three faces.
- P-06's display name and description change back to "콧대가 높아짐 / Nose bridge higher". The id stays P-06, because no rating exists yet. Its description says the side view shows the height.
- Fit is unchanged and stays per face.

**Cells and edit prompts**
- A cell is still one visible change × one method × one version. Each cell has a front edit prompt and a profile edit prompt, with their sources. Version and freeze cover both.
- Method A gets a profile warp per shape change (nose bridge pushed outward along its outline, lips pushed outward, jaw angle drawn in), applied to profile landmarks. Whether these look right is unknown until tuning.
- The cell list brings back P-03.QWEN21, P-06.QWEN21, P-07.FLUX2K4 and P-07.QWEN21. B2 cells stay in configuration only as dropped (never run, never frozen, never shown).
- The current tuned front prompts carry over as the front prompts. Profile prompts start as drafts.

**Runner**
- Every generation produces both views of a face × cell: two calls, each with its own seed (the base seed for the front, a recorded offset for the profile), its own drift check and one retry.
- Colour matching, compositing, labels and the drift check are unchanged and run per view. The colour-match ring on a profile lies partly on the background; whether the fit still holds is checked during tuning (see Further Notes).
- A face × cell record holds both views. If either view fails, the record is `failed` with that view's reason, and no showable image is kept for that face × cell.
- The batch stays grouped by method (one model loaded at a time) and skips face × cells that already have an `ok` record.

**Tuning (replaces practice)**
- `tune [cells...]` runs the given cells, or all unfrozen and not dropped cells, on face-05 in both views. Face-05 is the tuning face in configuration, not hard-coded.
- Tuning respects fit and refuses frozen cells with a clear error.
- Each tuning run adds a new record of kind `tuning` that stores the exact front and profile prompts used. Earlier tuning records stay.
- The practice command, practice records, the Practice view and the practice face are removed. `measure` uses the tuning face.
- Cell versions change only when a frozen cell is edited (as today). Tuning records tie each tuning rating to the prompts it used instead.

**Freeze and batch**
- `freeze <cell>` works as today, freezing both prompts with the date.
- `batch` runs only frozen cells, on every approved rated face the cell fits, in both views. Records are of kind `final`.

**Manifest and ratings file**
- A record is per face × cell version × kind (`tuning` / `final`), with a random, method-blind item id, and holds both views: per view the file references, seed, drift numbers, seconds and peak memory, plus the shared status and reason.
- The ratings file gets a new format version: one entry per item id with the answer, note, time of the last change and number of changes, plus the round (`tuning` / `final`) and the shuffle seed per round. The latest answer wins and writes are atomic.

**Summary, pass line and chosen method (ADR-0001, amended)**
- Faces tried for a cell version = the approved rated faces the cell fits, with both face inputs and in-bounds regions in both views.
- A cell is **proven** when every face tried has a final record rated yes. Not sure, no and failed count as not yes. A missing record or rating makes the cell "incomplete", never proven.
- The summary shows yes / faces tried (e.g. 3/3) and the tuning face, and leaves out never-frozen and dropped cells.
- Chosen method per visible change: among its proven cells, the one with more faces tried, then the lower mean generation time (both views together).
- Proven status and the chosen method are still computed when asked, never stored.

**Local backend (seam B)**
- Review mode:
  - blind items per round: item id, the front original and illustration links, the profile original and illustration links, and the visible change's display text; never method, seed, version, prompt or file names;
  - save a rating for an item id in a round;
  - tuning results (after rating): per cell the method, both prompts, the latest tuning answer and note;
  - summary (final round only), with method names.
- Simulator routes:
  - the three rated faces, with front thumbnails;
  - for one face, each treatment with a chosen method and its state (`available`, `does_not_fit` with reason key, `no_example`); unchanged rules, using final ratings only;
  - for one face × treatment, the labeled original, region outline and labeled illustration for each view.
- Everything else (localhost only, Host check, no outbound calls, strings route) is unchanged.

**Review viewer**
- The rating page shows the current round's name, then one item at a time: the front view and the profile view, each with Compare (opacity, Blink, zoom) and Side-by-side, and below them one question, the hint, the three buttons and the note box.
- The hint changes to say the change must show at 1x in at least one view and every view must be clean (strings file).
- The Practice view is replaced by the tuning results page.
- Plain JavaScript, no framework, as today.

**Simulator tab**
- Face picker with three faces.
- View switcher: two buttons, 정면 / 측면, above the image. Front is the default when a face opens. The chosen view stays while the user changes treatment, and resets to front when the face changes.
- Switching view swaps the original, region outline and illustration, and keeps the slider position at its default. Images for both views are loaded from the click handlers, never from `useEffect`.
- Everything else (adult gate, neutral note, unavailable reasons, empty state, labels) is unchanged.

**Visible text**
- New keys in Korean and English: the two view buttons, the two round names, the new hint line, the profile check reasons, P-06's restored name and description, and the tuning results page.
- Practice-only keys become unused.

**Commands**
- `register`, `intake --check`, `intake`, `measure`, `tune`, `freeze`, `batch`, `serve [--review]`. `practice` is removed. `sim/COMMANDS.md` is updated to the new order: register → confirm faces → intake → measure → tune and rate (repeat) → freeze → batch → final rating → summary.

## Testing Decisions

**What makes a good test.** A good test checks behaviour you can see from outside a seam: inputs in, then results, files and HTTP responses out. It does not check internal helpers.

**Rules for every test** (unchanged):
- Synthetic images and stub landmarks, labeled fictional. Never a real face or a sample face, no model download or load.
- A fake method in place of real models.
- Passes with `.venv/bin/python -W ignore -m unittest discover -s sim/tests`.

**Existing tests (owner's permission, 2026-11-18).** Workers may change or retire existing tests only in these groups, and only as far as this spec changes the behaviour they check:
- tests that need a practice face, a practice role, practice runs, practice records or the Practice view;
- tests that `measure` uses the practice face;
- tests that check the committed registry template is the six old faces;
- tests that the face check is frontal-only for every image (the frontal check itself stays for front images);
- tests of rating per illustration and of the 80% pass line table;
- tests of the chosen method's "highest yes rate" step.
Every changed or retired test is listed in the plan and named in the report with the reason. All other existing tests must keep passing unchanged.

**Seam A: simulator core (registry, fit, face input, regions, runner, commands)**
- AC-A1: A registry with a `practice` role, or a face approved with only one view, is rejected with a clear message.
- AC-A2: A stub front face passes the front check; a stub profile with the nose tip far to the right passes the profile check; a stub profile turned too little gives `not_profile`; a mirrored stub profile gives `wrong_direction`; a stub frontal face given as a profile gives `not_profile`.
- AC-A3: Intake on a registry face makes two face inputs (front and profile), each 1024×1024 with landmarks.
- AC-A4: A profile region on a stub profile extends past the face outline toward the right edge by the configured fraction, and lies inside the image.
- AC-A5: A region out of bounds in only the profile view marks that face × change `region_out_of_bounds`; other changes on the face stay usable.
- AC-A6: Fit is the same for both views, and no fit text contains "need", "필요" or "추천" (unchanged rule).
- AC-A7: `tune` runs a cell on the tuning face only, in both views, adds a `tuning` record with both prompts stored, and keeps the earlier tuning record of the same cell.
- AC-A8: `tune` refuses a frozen cell and skips a cell whose treatment doesn't fit the tuning face.
- AC-A9: `batch` refuses an unfrozen cell, never runs a dropped cell, and makes exactly one `final` record per fitting face × frozen cell, with both views.
- AC-A10: Changing either prompt of a frozen cell makes the next version; old records keep the old version.
- AC-A11: Each view gets its own seed; a fake method that drifts only on the profile is retried once on the profile with the next seed, and the front is not re-run.
- AC-A12: A failure in either view gives a `failed` record for the face × cell with that view's reason, and no showable image.
- AC-A13: Method A on a stub profile gives an image the same size as the input with every pixel beyond the dilated profile region unchanged.
- AC-A14: Compositing and colour matching on a stub profile leave every pixel beyond the dilated region unchanged.
- AC-A15: Item ids contain neither the method, version, seed nor view.
- AC-A16: `measure` runs on the tuning face and records seconds and peak memory for both views.

**Seam B: local backend HTTP API** (temporary folder, fake manifest and registry, tiny synthetic images)
- AC-B1: Blind items of each round contain front and profile image links and no method, seed, version, prompt or file names. The order differs from manifest order, stays the same for the round's saved seed, and leaves out failed records. Tuning and final items never appear in each other's round.
- AC-B2: Saving `yes`, `no` or `not_sure` with a note for an item updates the ratings file under its round; any other answer is rejected; a second save replaces the first and raises the change count.
- AC-B3: The pass line (not sure, failed and missing count as not yes):

  | Faces tried | Final ratings | Result |
  |---|---|---|
  | 3 | 3 yes | proven, shown as 3/3 |
  | 2 | 2 yes | proven, 2/2 |
  | 1 | 1 yes | proven, 1/1 |
  | 3 | 2 yes + 1 no | not proven |
  | 3 | 2 yes + 1 not sure | not proven |
  | 3 | 2 yes + 1 failed | not proven |
  | 3 | 2 yes + 1 unrated | incomplete |
  | 3 | 3 tuning yes, no final | incomplete |

- AC-B4: Tuning ratings never change proven status or the chosen method.
- AC-B5: Chosen method: between proven cells at 3/3 and 2/2, the 3/3 one; between two proven 3/3 cells, the faster one; with no proven cell, none.
- AC-B6: The tuning results route lists each tuned cell with its method, both prompts, latest tuning answer and note, and is unavailable outside review mode.
- AC-B7: The simulator face list has exactly the three rated faces. For one face × treatment the illustration route returns front and profile originals, outlines and illustrations, and no simulator response contains a method name, prompt or round.
- AC-B8: A face × treatment whose final rating is no or not sure is `no_example`, never returned as an illustration.
- AC-B9: Every new string key exists in Korean and English in the strings response.
- AC-B10: The ratings file and the profile images' folders are ignored by git.

**Screens (browser screenshots, saved locally and git-ignored)**
- AC-S1: The review viewer in a tuning round and in the final round: the round name, both views side by side for one item, Compare at opacity 50 with Blink and at zoom 3x on the profile, the new hint, and a rating with a note saved and shown again after a reload. No method name is visible.
- AC-S2: The tuning results page with method, both prompts, answer and note.
- AC-S3: The simulator tab with fixture data: 정면 selected (default), then 측면 for the same treatment with the profile outline, illustration and label; the chosen view kept after changing treatment; a `does_not_fit` treatment with its reason in the profile view.
- AC-S4: No hard-coded Korean in the page sources.

**Manual checks (not unit tests), each with seconds, peak memory and swap growth:**
- The real MediaPipe intake on all three faces in both views: one face each, the right view, regions in bounds, overlays checked by the owner.
- One measured run of each AI method on face-05 in both views.
- One end-to-end tuning run of one cell per method on face-05 through the real runner.

**Prior art:** the current seam A and B tests (stub landmarks, fake methods, temporary data roots, the backend test client) and their support helpers. A stub profile helper is added next to the existing stub-landmark helper.

## Out of Scope
- 3D faces, free rotation, an angle slider, three-quarter views.
- Mixing methods across views (one method for the front, another for the profile). The owner will explain this idea after seeing front and profile results.
- Fine-tuning or reviving B2; LoRA; cloud GPU runs.
- Faces beyond the three; a second face for the skin smoother trial.
- The face builder and own-photo upload (they will need to produce a profile view too; decided in their own sessions).
- The chat agent, knowledge base, consult notes and handoff.
- Generating illustrations from the tab.
- Changing the treatments or visible changes beyond P-06's name.

## Further Notes
- **Faces to make before tuning:** face-06 front and profile, and face-05's profile, with `docs/face-prompt-template.md` (a new ChatGPT chat per image). face-02's profile from the 2026-11-18 test may be used if it passes the profile check; it is in the side-test folder.
- **Run time doubles.** Each round makes two images per face × cell. Rough cost of one tuning round on face-05 with all AI cells back: about 1 h 55 min (FLUX3K and QWEN21 about 5 min per image, FLUX2K4 about 1 min). The final batch on three faces is roughly two to three times that, depending on fit.
- **UNVERIFIED:**
  - whether method A's profile warps look natural;
  - whether colour matching holds when its ring is partly background;
  - whether the AI methods keep the outline against the background clean (a changed background next to the nose would be a no);
  - the profile check's limit, until all three profiles are measured.
- **Face-05 bias.** All prompts are tuned on face-05, so its final ratings may be a little optimistic. The pass line still needs face-02 and face-06 to be yes where they fit; the report says this.
- **Pass line may be revisited** by the owner after the final round.
- **Decisions made while writing this spec (confirmed by the owner, 2026-11-18):**
  - `measure` uses the tuning face (face-05). In the grill the practice-code answer said face-02; the tuning face changed to face-05 afterwards, and measuring on it reuses the same images.
  - Tuning re-runs don't bump cell versions; each tuning record stores the exact prompts instead, so a tuning rating still belongs to the prompts that made it. Versions bump only when a frozen cell is edited, as today.
  - The term stays "freeze" (the code already uses it), and the switcher is called the view switcher.
  - The profile seed is a recorded offset from the front seed, so both views are reproducible.
- No paid API is used by this feature.
