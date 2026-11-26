# Spec: real faces, optional profile view, upload placeholder, and the 심심 rename

Decisions: ADR 0017 (consented real faces, optional profile view, upload placeholder), ADR 0018 (심심 (Seam-Sim) rename and logo), amendments to ADR 0001, 0003, 0006, 0014 and 0016 (2026-11-26). Vocabulary: `GLOSSARY.md` (Real face, View, Upload placeholder, Rating, Safety text).

**Deadline:** the presentation is on 2026-11-27. The work is split into four parts, in priority order. Part A must be done first, because the owner runs the real faces tonight. Parts B to D follow, and the owner may stop after any part.

## Problem Statement

The owner presents the project tomorrow in about 4 minutes. Every face in the simulator is AI-generated, so the audience never sees an illustration on a real face. The instructor has agreed to the use of his face, and the owner wants to use their own face too. The pipeline cannot take these photos today:

- Every face must have a front and a profile view, but the instructor's photo is front-only, with glasses.
- Nothing marks a face as a real person or stops it from reaching an API, training or git.
- Every face is labelled "AI로 생성한 얼굴".

The planned own-photo upload is not visible anywhere, so the audience can't see where the project is going. The app's name, 성형 정보 도우미, is hard to remember in a short talk.

## Solution

**Part A (tonight's run)**
- A face may have a front view only.
- A new kind of face, the real face, goes through the existing owner steps:
  - register
  - intake
  - a real-face batch that runs only each fitting visible change's chosen method on this Mac and reports how long it took
  - the owner's yes/no rating in a separate "real" round of the review page
- Real faces never touch an API, training, git or an account.
- Their ratings never count toward the pass line or the choice of chosen method.

**Part B (simulator)**
- A git-ignored local switch shows real faces in the face picker after the sample faces.
- In the picker they appear as "실제 인물 1", "실제 인물 2", with the badge "실제 사진 · 본인 동의".
- Their original carries a real-photo label instead of "AI로 생성한 얼굴".
- On a front-only face, 측면 is disabled with a short note.
- Only yes-rated illustrations are shown.

**Part C (upload placeholder)**
- The last card in the face picker, "내 사진으로 보기 [준비 중]", opens a panel with a 정면 slot (required) and a 측면 slot (optional).
- Each slot takes an uploaded file or a camera photo.
- The photo is checked on this Mac with the existing face-input check, held in memory only, and the panel shows either a retake hint or "the photo is fine, but making illustrations (about {minutes} min) is not built yet".

**Part D (rename)**
- The app becomes "심심 (Seam-Sim)" with the subtitle "성형 정보 도우미".
- Logo J (two crossing lines, one solid, one dashed) appears in the header and as the favicon.
- The README carries the new title and explains the name.

## User Stories

Part A: owner pipeline

1. As the owner, I want to register a face with only a front image, so that the instructor's front-only photo can enter the pipeline.
2. As the owner, I want to mark a registry face as a real face (role `real`, id `real-NN`), so that every rule for real faces applies to it automatically.
3. As the owner, I want the register command to record hashes only for the views a face has, so that a missing profile is not an error.
4. As the owner, I want real faces to live only in the git-ignored working registry, so that no real face ever appears in a committed file.
5. As the owner, I want the registry check to refuse a real face in the committed registry template, so that a slip is caught before a commit.
6. As the owner, I want a real face to need only the front hash to be approved, so that front-only faces can be approved.
7. As the owner, I want to confirm a real face's traits by hand, as for sample faces, so that fit works the same way.
8. As the owner, I want `intake --check` to report a missing profile as "not present" rather than a failure, so that I can see the front check result for a front-only face.
9. As the owner, I want intake to make the face input and region overlays for every view the face has, so that I can look at the front overlays of a real face.
10. As the owner, I want intake to keep refusing a face with no front view, so that every face has the view the simulator opens in.
11. As the owner, I want a real-face batch command that runs only each fitting visible change's chosen method on a real face, so that tonight's run is as short as possible.
12. As the owner, I want to name other frozen cells for one real face and visible change in that command, so that I can ask for more runs if a result is not what I expected.
13. As the owner, I want the real-face batch to make only the views the face has, so that a front-only face gets front illustrations only.
14. As the owner, I want the real-face batch to refuse any method that does not run on this Mac, so that a real photo is never sent anywhere.
15. As the owner, I want the real-face batch to print the wall time per face and per illustration, so that I can fill the {minutes} figure with a measured number.
16. As the owner, I want real-face records to be a kind of their own in the manifest, so that they never mix with tuning or final records.
17. As the owner, I want a "real" round in the review page, blind and shuffled like the others, so that I can rate real-face illustrations with the same question.
18. As the owner, I want the review page to show one pair for a front-only face, so that I am not shown an empty profile slot.
19. As the owner, I want "yes" on a front-only face to mean the change is visible at 1x in the front and conditions 2 to 4 hold in the front, so that the rating meaning stays fixed (ADR 0001 as amended).
20. As the owner, I want real-round ratings ignored by the summary's pass line and chosen-method choice, so that the sample-face evidence (e.g. 2/3) does not move.
21. As the owner, I want the summary page to show real-round counts separately, if at all, so that real faces are never mixed into the sample-face counts.
22. As the owner, I want real faces never passed to the face builder, the Haiku judge, GPT Image or Colab code paths, so that ADR 0017's "never sent to any API" holds by construction.
23. As the owner, I want real faces never to appear in training-face or LoRA pack tools, so that ADR 0003 holds.
24. As the owner, I want a sample face that has both views to behave exactly as before, so that nothing already rated changes.

Part B: simulator display

25. As the owner, I want a local switch, off by default, that shows real faces in the simulator, so that they appear only when I turn them on for the presentation.
26. As the owner, I want the committed config to have the switch off, so that a fresh checkout never shows real faces.
27. As a pre-consult adult, I want real faces listed after the sample faces and before the built face, so that the picker order stays familiar.
28. As a pre-consult adult, I want a real face named "실제 인물 1" or "실제 인물 2" and never by a person's name, so that no name is shown in the app.
29. As a pre-consult adult, I want the badge "실제 사진 · 본인 동의" on a real face, so that I know it is a real person who agreed.
30. As the owner, I want that badge treated as a safety text (full strength, never animated or dimmed), so that it is always readable.
31. As a pre-consult adult, I want the original of a real face labelled as a real photo, not "AI로 생성한 얼굴", so that the label is true.
32. As a pre-consult adult, I want every illustration on a real face labelled "AI-generated illustration, not a prediction", so that it is not read as a prediction.
33. As a pre-consult adult, I want 측면 disabled with the note "이 얼굴은 정면 사진만 있어요" on a front-only face, so that I understand why there is no side view.
34. As a pre-consult adult, I want the view switcher to look the same on every face, so that the layout does not jump.
35. As a pre-consult adult, I want a visible change on a real face shown only when its real-round rating is yes, and otherwise shown as unavailable with the usual neutral reason, so that no failed image reaches me.
36. As a pre-consult adult, I want the comparison modes (나눠 보기, 겹쳐 보기, 번갈아 보기) to work the same on a real face, so that the experience is consistent.
37. As a pre-consult adult on the safety path, I want no real face anywhere, so that the safety path stays free of illustrations.
38. As the owner, I want the API to refuse a real face's images when the switch is off or on the safety path, so that hiding them in the list is not the only protection.
39. As the owner, I want a request for a profile image of a front-only face to return not found, so that no empty image is served.
40. As the owner, I want the chat agent's illustration offer never to pick a real face by itself, so that a real face is only seen when the user chooses it.

Part C: upload placeholder

41. As a pre-consult adult, I want a last card in the face picker, "내 사진으로 보기", with a "준비 중" badge, so that I can see the planned feature.
42. As a pre-consult adult, I want the card to open a panel with "사진이 알맞은지만 확인해요. 저장·전송하지 않아요.", so that I know what happens to my photo.
43. As a pre-consult adult, I want a 정면 slot (required) and a 측면 slot (optional), so that I know the side photo is optional.
44. As a pre-consult adult, I want to upload a photo or take one with the camera in each slot, so that I can try it either way.
45. As a pre-consult adult, I want a retake hint when the check fails, so that I know how to take a better photo:
    - no face: "얼굴이 보이지 않아요. 얼굴 전체가 보이게 찍어 주세요."
    - several faces: "얼굴이 하나만 보이게 찍어 주세요."
    - not facing front: "카메라를 정면으로 바라봐 주세요."
    - not a side view: "고개를 옆으로 돌려 옆모습이 보이게 찍어 주세요."
    - facing the wrong way: "얼굴이 사진 오른쪽을 향하도록 찍어 주세요."
46. As a pre-consult adult, I want "알맞은 사진이에요. 예시 그림 만들기(약 {minutes}분)는 준비 중이에요." when the photo passes, so that I know illustrations are not made yet and roughly why.
47. As the owner, I want {minutes} to come from one config value I fill from tonight's measured run, so that the number is real.
48. As the owner, I want the photo held in memory only, never written to disk, logs or any account, and never sent to any API, so that ADR 0017 holds.
49. As the owner, I want the check endpoint to need a signed-in account and to refuse the safety path, so that it follows the simulator's rules.
50. As the owner, I want the check endpoint to accept only PNG or JPEG under a size limit, so that bad input fails cleanly.
51. As a pre-consult adult, I want the card hidden on the safety path, so that the safety path shows no photo features.
52. As a pre-consult adult, I want the panel to make no illustration and offer no next step, so that it is clearly not built yet.
53. As a pre-consult adult using only the keyboard, I want to open the card, use both slots and read the result, so that the panel is accessible.
54. As a pre-consult adult, I want the camera to stop as soon as I take the photo or close the panel, so that it is not left running.

Part D: rename

55. As a pre-consult adult, I want the header to show logo J, "심심 (Seam-Sim)" and the subtitle "성형 정보 도우미", so that I know the app's name and what it is.
56. As a pre-consult adult, I want the browser tab titled "심심 (Seam-Sim) · 성형 정보 도우미" with the logo as the favicon, so that I can find the tab.
57. As a pre-consult adult, I want the login and sign-up pages to show the same name and subtitle, so that the app looks the same from the start.
58. As a pre-consult adult in dark mode, I want the logo drawn in theme colours, so that it stays visible.
59. As the owner, I want the README titled 심심 (Seam-Sim) with the two meanings explained (the stitch line of a procedure, and the 이음선 dragged in 나눠 보기; sim is the simulator), so that the name is explained once.
60. As the owner, I want the stitch meaning kept out of the app's UI text, so that the app never suggests surgery for every treatment or "improving" a face.
61. As the owner, I want the chat agent's prompt left without the name, so that agent answers do not change.
62. As the owner, I want the repo, code names and earlier docs left as they are, so that nothing breaks the night before the presentation.

## Implementation Decisions

**Registry and face kinds (Part A)**
- The registry's `role` gains the value `real` next to `rated`. A real face's id matches `real-NN`.
- A face's `views` must contain `front`. `profile` is optional for any face. When the profile is present, its existing rules (hash, made_from, generated_on) still apply.
- Approval needs a hash for every view present. The rule "a face can be approved only when both views have a hash" becomes "only when every present view has a hash".
- A real face's owner checks are `adult_looking` only. `not_real_person` does not apply to it. Consent is not recorded (ADR 0017).
- The committed registry template must contain no `real` role. The registry loader refuses a template that does.
- Sample faces, archived faces and the archive-face command are unchanged.
- A helper gives "the views this face has", in front-then-profile order. Every place that loops over both views (manifest, runner, commands, summary, backend, review) uses it for per-face work. Fixed two-view loops stay only where no face is involved.

**Manifest, real-face batch and timing (Part A)**
- A new manifest kind, `real`, holds one record per real face × cell version. Its `views` hold only the face's views.
- Manifest validation accepts a record with a front view only when the record's face has no profile.
- New owner command `real-batch FACE`:
  - By default it runs each fitting visible change's current chosen method (taken from the summary's chosen-method choice) on that face.
  - `--cells` names other frozen cells instead.
  - It refuses any method that does not run on this Mac, and refuses a face that is not role `real`.
  - It keeps the existing one-illustration-per-face-view-cell, saved-seed rules.
  - It prints the wall time per illustration and the total per face, and stores them in the records like batch records.
  - It never runs on a sample face. The existing `batch` never runs on a real face.
- The batch's existing "approved rated faces" selection excludes role `real`, and so does tuning.

**Ratings, review and summary (Part A)**
- Ratings gain the round `real`. The review page lists it with the same question, blind order and saved shuffle seed.
- For a front-only face the review page shows one pair: front original and front illustration.
- The summary keeps counting only `final` for the pass line and chosen method. This rule already exists; real-round entries are never counted there.

**Which real-face illustration is shown (Part B)**
- For each fitting visible change on a real face, the shown cell is that change's current chosen method, unless the local config names an override cell for that face and change.
- The illustration is available only when a current `real` record of that cell, on that face, has status ok, has all its files, and has a real-round rating of yes. Otherwise the change shows as unavailable with the existing neutral reason.
- Placeholder illustrations are never used on a real face.

**Local switch and settings (Part B, C)**
- Two new settings go in the simulator config:
  - `show_real_faces`: committed `false`. Only the git-ignored working copy is turned on.
  - `real_run_minutes`: the measured minutes per face, committed as a number once measured. It is not personal data.
- Override cells for real faces also live only in the working copy.

**/api/sim (Part B, C)**
- The face list adds real faces after the sample faces and before the built face, but only when `show_real_faces` is on and the session is not on the safety path. Each real-face item carries:
  - `kind: "real"`
  - a `name_key` that takes `{number}`
  - the badge key for "실제 사진 · 본인 동의"
  - the original-label key for a real photo
  - the face's `views` list
- Every image, thumb and treatment route for a real face returns 404 when the switch is off, and 403 on the safety path, as the built-face routes do.
- A treatment item's `views` contains only the views the face has. Asking for a missing view's image returns 404.
- The label strip baked into a real face's original uses the real-photo label, not `label.original`. Illustrations keep `label.result`.
- Photo check: `POST /api/sim/photo-check` takes `view` (front | profile) and one PNG or JPEG body under a size limit (10 MB). It needs a signed-in session and returns 403 on the safety path. It decodes the image in memory and runs the existing face-input check for that view (one face, frontal offset, profile direction). It returns `{ok, reason_key, minutes}`, with `minutes` from `real_run_minutes`. It writes no file, adds nothing to any database or log beyond the request line, and calls no model API.
- The chat agent's illustration offer never chooses a real face.

**Web (Part B, C, D)**
- The face picker:
  - shows real faces with their name and the badge, marked as safety text
  - keeps the built-face button
  - ends with the upload placeholder card
- The view switcher takes the face's views. When `profile` is missing, 측면 is disabled with the note.
- Upload panel:
  - Two slots, each with a file picker (PNG/JPEG) and a camera button. The camera takes one frame from the device camera into a canvas.
  - The camera stream is stopped on capture, on close and on leaving the tab.
  - Results are read from the check endpoint. The panel never shows an illustration or a next step.
- Header: logo J as one small inline SVG in theme colours, then "심심 (Seam-Sim)", then the subtitle line. The same header appears on the login and sign-up pages.
- The page title is "심심 (Seam-Sim) · 성형 정보 도우미". The favicon is the same SVG.
- No effect hooks (project rule). Camera start and stop happen in event handlers.

**Strings**
- All new UI text goes in the strings file in `ko` and `en`:
  - real-face name and badge
  - real-photo original label
  - disabled-profile note
  - upload card, badge, intro, slot labels, buttons, pass line and five retake hints
  - app title and subtitle
- `app.title` becomes "심심 (Seam-Sim)". A new `app.subtitle` holds "성형 정보 도우미". The English pair is "Seam-Sim" and "Cosmetic treatment information".
- The old text "이 화면에서는 사진을 올릴 수 없습니다" is reworded or removed, since the card now takes a photo for checking.
- The new badge joins the safety-text set.

**README (Part D)**
- The title becomes 심심 (Seam-Sim) · 성형 정보 도우미, followed by a short explanation of the name's two meanings.

## Testing Decisions

- **What a good test checks:** behaviour the owner or user can observe, such as:
  - what a command writes and prints
  - what the API returns or refuses
  - which strings exist and are marked as safety text
  - what the running app shows

  Internal helper names and pixel values are not pinned. All test data is synthetic (fictional faces and fake models). No test uses a real photo.
- **Seam 1: owner-command tests with fake models** (prior art: `test_commands_v2.py`, `test_registry_v2.py`, `test_face_input_views.py`, `sim_support.py`).
  - AC-1: register a front-only face.
    - A registry face with a front view only, role `rated` or `real`, registers, approves with one hash, and passes `intake --check`, which prints the profile as not present.
    - intake makes only `front` face-input and overlay folders.
    - A face with no front view is refused.
  - AC-2: a role `real` entry in the committed template is refused by the loader. The same entry in the working registry loads.
  - AC-3: `real-batch` on a front-only real face.
    - It makes one `real` record per fitting visible change, with the chosen method's current cell, front view only, status ok.
    - It prints a per-illustration and per-face time.
    - It writes nothing for unfitting changes.
  - AC-4: `real-batch --cells` makes records for the named frozen cells only. It refuses an unfrozen cell, a cell whose method does not run on this Mac, and a face that is not role `real`.
  - AC-5: `batch` and `tune` never select a role `real` face. `real-batch` refuses a sample face.
  - AC-6: real-round ratings do not change the pass-line counts or the chosen method. With the same final ratings, the summary is equal with or without added real-round entries.
  - AC-7: a two-view sample face gets the same register, intake, batch and summary results as before (the existing v2 tests still pass, apart from the changed tests listed below).
- **Seam 2: /api/sim and review server tests** (prior art: `test_backend_v2.py`, `test_builder_sim_api.py`, `test_comparison_modes_backend.py`).
  - AC-8: switch off means no real face in the list, and every real-face route returns 404. Switch on means real faces are listed after the sample faces and before the built face, with `kind: "real"`, the name key, the badge key and `views: ["front"]` for a front-only face.
  - AC-9: on the safety path, no real face is listed and every real-face route returns 403.
  - AC-10: a real face's treatment is `available` only for a current ok `real` record with a real-round yes. A no, a not sure, a missing rating, an archived record or a final-kind record leaves it unavailable with the neutral reason. An override cell in the working config is used instead of the chosen method.
  - AC-11: the profile image of a front-only face returns 404. Its treatment items list only `front`.
  - AC-12: a real face's original image carries the real-photo label strip (its bytes differ from the `label.original` version on the same fixture). Its illustration carries `label.result`.
  - AC-13: photo check.
    - With a fake detector: one face facing front gives `ok: true` and `minutes` from config. No face, several faces, not frontal, not profile and wrong direction each give their reason key.
    - Non-PNG/JPEG input and an oversized body are refused.
    - Not signed in gives 401/403, and the safety path gives 403.
    - The data root's file list (paths, sizes) is identical before and after every call, and no model-API client is called.
  - AC-14: the review page lists the `real` round and shows a front-only record as one pair.
- **Seam 3: static web tests** reading the web sources and strings from Python (prior art: `test_web_compare_static.py`, `test_web_polish_static.py`).
  - AC-15: every new key exists in `ko` and `en`, and `app.title` and `app.subtitle` have the approved text.
  - AC-16: the real-face badge, the real-photo label and the "준비 중" badge are marked as safety text.
  - AC-17: no effect hook in the changed web files. The camera stream stop is called from the capture, close and tab-leave handlers.
  - AC-18: the new strings contain none of the banned words (need / suitable / recommend / improve / 필요 / 추천 / 적합 / 개선), and the app's UI strings do not contain 봉합 or "stitch".
  - AC-19: `index.html` has the new page title and an SVG favicon. The chat agent's prompt and config do not contain 심심 or Seam-Sim.
- **Seam 4: agent browser check in the running app**, done by the worker and repeated by the critic, with results and screenshots listed in the report. Screenshots are saved in a git-ignored folder and use fictional fixture faces only, never the real photos.
  - AC-20: with the switch on and a front-only fixture face of kind real, the picker shows "실제 인물 1" with the badge, and 측면 is disabled with the note. 나눠 보기, 겹쳐 보기 and 번갈아 보기 work on its front view.
  - AC-21: the upload card opens the panel. A fixture photo with no face shows the no-face hint. A good frontal fixture photo shows the pass line with the minutes. No illustration is shown.
  - AC-22: header, login page and tab title show logo J, "심심 (Seam-Sim)" and the subtitle, in light and dark mode.
  - AC-23: on the safety path, neither real faces nor the upload card are shown.
- **Changed existing tests (owner-approved, ADR 0017).** Only the lines that require a profile view on every face are changed. Expected: `test_registry_v2.py` ("both views" approval and "missing view" checks), and any `test_commands_v2.py` / `test_face_input_views.py` lines that refuse a face without a profile. The report lists each changed test and why. No other existing test is edited or deleted.
- **Regression:** the full suite `.venv/bin/python -W ignore -m unittest discover -s sim/tests` passes.

## Out of Scope

- A working own-photo upload that makes illustrations, linking a photo to an account at sign-up, and chat-agent use of a photo (roadmap).
- A "face area clear" check for hands, hair or objects over the face (roadmap; MediaPipe cannot tell this reliably).
- Real faces in tuning, the final round, the pass line, chosen-method choice, LoRA training, the face builder, or any API.
- Recording consent (owner's word only, ADR 0017).
- Making new profile views for existing faces, or dropping profile views from sample, training or built faces.
- Renaming the repo, packages, files or earlier docs, and any name in the chat agent's prompt.
- The presentation slides themselves.

## Further Notes

- The owner registers, intakes, runs and rates the real photos by hand tonight. Workers and critics never open, copy or screenshot the real photos. They use fictional fixtures only.
- UNVERIFIED: how well the chosen methods handle glasses (P-01) and a front-only nose-bridge change (P-06). The rating decides (ADR 0017).
- UNVERIFIED (not legal advice): PIPA status of face photos and landmarks (ADR 0017).
- `{minutes}` stays a placeholder in `docs/roadmap.md` until tonight's run gives the number.
- After the course, the owner deletes the real photos, face inputs, illustrations and records, and turns the switch off.
