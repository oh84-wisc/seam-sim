# Comparison modes on the simulator tab - spec

Decided with the owner on 2026-11-26 in a `/grill-with-docs` session. Glossary terms: **Comparison mode**, **Split (나눠 보기)**, **Overlay (겹쳐 보기)**, **Blink (번갈아 보기)**, **View switcher**, **Safety text**. Decision record: ADR 0014 (comparison modes replace the region outline picture).

## Problem Statement

When a pre-consult adult opens a treatment on the simulator tab, they see two pictures side by side: the original with the region outline drawn on it, and the drag slider comparing the original with the illustration. The original is shown twice, the comparison box gets only half the width, and the outline draws the eye to a marked "spot" on the face. Small visible changes, such as an upper-eyelid crease or a slightly fuller lip, are hard to see with only one way of comparing.

## Solution

The outline picture leaves the simulator tab. One wide comparison box takes its place, with three comparison modes picked by tabs: 나눠 보기 (the existing drag split, where every page starts), 겹쳐 보기 (the illustration blended over the original with a slider, starting from the original alone) and 번갈아 보기 (the two pictures take turns every 500 ms, with a pause button). The illustration label caption stays under the box at full strength in every mode. The region is still named in text, in the "areas where people commonly ask about this procedure" wording.

## User Stories

1. As a pre-consult adult, I want one large comparison box instead of two half-width pictures, so that I can see a small visible change clearly.
2. As a pre-consult adult, I want three tabs above the box (나눠 보기, 겹쳐 보기, 번갈아 보기), so that I can pick the way of comparing that works for me.
3. As a pre-consult adult, I want the page to open in 나눠 보기, so that I start with the comparison I already know.
4. As a pre-consult adult, I want the one-time slider hint to play as it does today when the first illustration loads in 나눠 보기, so that I learn the line can be dragged.
5. As a pre-consult adult, I want the mode I picked to stay when I switch 정면/측면, so that I keep comparing the same way.
6. As a pre-consult adult, I want the mode I picked to stay when I pick another treatment or face, so that I don't have to pick it again each time.
7. As a pre-consult adult, I want each mode to start over (the line at 50, the overlay at 0, blink swapping from the original) when I switch view, treatment or face, so that every new picture starts from the same point.
8. As a pre-consult adult, I want 겹쳐 보기 to start with the original alone, so that I start from the face as it is.
9. As a pre-consult adult, I want to drag the 겹쳐 보기 slider from 원본 to 예시 그림, so that I can watch the change fade in and out.
10. As a pre-consult adult, I want a note by the 겹쳐 보기 slider saying the blend is not a treatment amount, so that I don't think a higher slider means a bigger treatment.
11. As a pre-consult adult, I want the 겹쳐 보기 slider ends to read 원본 and 예시 그림 with no percentage, so that nothing looks like a dose or a strength.
12. As a pre-consult adult, I want 번갈아 보기 to start swapping the two pictures every 500 ms as soon as I pick it, so that the difference jumps out at me.
13. As a pre-consult adult, I want a pause button (멈추기 / 다시 보기) in 번갈아 보기, so that I can stop the swapping and look at one picture.
14. As a pre-consult adult who asked my system for reduced motion, I want 번갈아 보기 to start paused, with a 바꾸기 button that swaps once per tap, so that nothing moves unless I ask.
15. As a pre-consult adult, I want the swapping to stop when I leave 번갈아 보기, switch view, pick another treatment or face, or leave the simulator tab, so that nothing keeps flashing behind my back.
16. As a pre-consult adult, I want the "AI-generated illustration, not a prediction" caption (and the 개발용 임시 예시 badge on a placeholder illustration) under the box at full strength in every mode, so that the label is always readable even while the images blend or swap.
17. As a pre-consult adult, I want one line under the box naming the region ("이 시술에 대해 사람들이 흔히 문의하는 부위: 눈꺼풀"), so that I know where people commonly ask about this change without a marked spot on the face.
18. As a pre-consult adult, I don't want any text that says "표시된 곳" (the marked area), since nothing is marked any more.
19. As a keyboard user, I want to reach the mode tabs, the sliders and the blink buttons with Tab and use them with the keyboard, so that every mode works without a mouse.
20. As a screen-reader user, I want the tabs to say which mode is chosen and the buttons to say what they do, so that I know where I am.
21. As a pre-consult adult, I want the mode tabs and their controls disabled while the tab is loading (locked), as the slider is today, so that I can't act on a half-loaded picture.
22. As a pre-consult adult on the safety path, I want no comparison box, tabs or illustration at all, as today, so that the safety-path rules don't change.
23. As a pre-consult adult using the light or the dark theme, I want the tabs, sliders and buttons to be readable in both, so that the new controls match the rest of the app.
24. As a pre-consult adult on a narrow window, I want the tabs and the box to fit the width, so that the comparison still works.
25. As a pre-consult adult who came from an illustration offer in the chat, I want the simulator to open the offered treatment in 나눠 보기 as before, so that the offer flow is unchanged.
26. As the owner, I want the outline images to keep being made by the pipeline and served on the review route, so that I can still check region placement myself.
27. As the owner, I want the /api/sim treatment response to stop listing an outline link and the /api/sim outline route to be gone, so that the user-facing API matches what the user sees.
28. As the owner, I want all new visible text in the strings file in Korean and English (Korean as a draft for me to read), so that the wording stays editable and checkable.
29. As the owner, I want the existing tests that pinned the outline on the simulator tab and in /api/sim changed only where they pin the outline, so that no other protection is weakened.
30. As the owner, I want screenshots of every mode in both themes, so that I can check the result without running it.

## Implementation Decisions

- **Layout.** The treatment view becomes one column: heading and description, view switcher, mode tabs, the comparison box (about two thirds of the page width at most), the label caption (with the placeholder badge when it applies), then the region line. The outline figure and its caption are removed.
- **Comparison box component.** The existing drag-slider component grows into a comparison component with the three modes. It takes the original link, the illustration link and the locked flag, as today, and draws one of three bodies in the same box size:
  - **Split:** exactly today's behaviour (line at 50, pointer drag and range input, the loading shimmer, the one-time hint from the existing hint module).
  - **Overlay:** the original underneath, the illustration on top with its opacity set by a 0-100 range input that starts at 0. End labels 원본 / 예시 그림, no number shown, plus the "not a treatment amount" note.
  - **Blink:** the original and the illustration shown in turns in the same place. It starts on the original. With normal motion it swaps every 500 ms and shows a 멈추기 / 다시 보기 toggle. Under reduced motion (checked when the mode starts, like the hint), it starts paused and shows a 바꾸기 button that swaps once per press.
- **Mode memory.** The chosen mode is kept in a plain module-level variable (like the hint's "played" flag), so it survives the component being made again for each view and treatment, and resets on page reload. It starts as split. No effect hook.
- **Position reset.** The component keeps its `key = view` reset, and a new treatment or face makes a new component too, so the split line goes back to 50, the overlay goes back to 0 and blink starts again from the original.
- **Blink timer without an effect hook.** The blink interval id is held in a module, in the same way as the hint's frame id. It is stopped by an exported stop function, called from every handler that changes the mode, view, treatment or face, from leaving the simulator tab, and when the safety path switches on. The interval callback also checks that its box is still on the page and stops itself if not, so a missed stop call can't leave a timer running.
- **Hint.** The hint plays only in split, under the existing rules (once per page load, stopped by any pointer or key input, off under reduced motion). If the first illustration of the page loads while another mode is showing, no hint plays then. It plays on the next first load in split, still at most once per page load.
- **Tabs.** Three buttons in one group, with the chosen one marked (`aria-pressed` or the tab role, the worker's choice) and visibly distinct in both themes. All three, and every control inside a mode, are disabled while locked.
- **Safety texts.** The label caption and the placeholder badge keep the safety-text marker and get no motion, opacity or fade classes. Only the two images inside the box may change opacity or swap. The label strips baked into the images may blend or swap (ADR 0014). The blink swap must not change the opacity of anything outside the box.
- **Region line.** One line: the region note text, a colon, then the region name. It uses the existing `region.note` and region keys. The "표시된 곳은…" caption key and the outline alt-text key are removed from the strings file, and the backend stops sending the caption key.
- **Backend (/api/sim only).** The treatment detail response lists only `original` and `illustration` per view, and its label keys only `original` and `illustration`. The /api/sim outline image route returns 404 like any unknown kind. Placeholder illustrations follow the same rule. The image preloading in the web app asks only for those two kinds. Nothing changes in the pipeline that draws overlay images, in the placeholder-list file checks, in the review routes, or in `label.overlay` (still used by the pipeline's overlay strip).
- **Strings.** New keys under one prefix (e.g. `compare.`): the tab group label, the three mode names, the overlay slider label, its two end labels, the overlay note, 멈추기, 다시 보기 and 바꾸기. All in `ko` and `en`. Korean drafts: 나눠 보기, 겹쳐 보기, 번갈아 보기, "투명도는 두 그림을 섞어 보는 정도일 뿐, 시술의 정도가 아닙니다". No new text says need / suitable / recommend / 필요 / 추천 / 적합, or 더 / 덜 about the face.
- **No new packages.** React state and plain modules only, no effect hooks, no URLs and no Hangul in code (existing static tests).

## Testing Decisions

- **Good tests check what the user or the owner can observe:** which links the API gives, which strings exist, that safety texts are marked and never animated, and how each mode behaves in the running app. Class names and exact pixel values are not checked unless they carry a rule.
- **Seam 1: /api/sim server tests** (prior art: `test_backend_v2.py` with its local `Server` harness).
  - AC-1: for every available treatment on every rated face, and for a placeholder illustration, each view lists exactly `original` and `illustration`, both serving the same PNG bytes as before, and the label keys are exactly `original` and `illustration`.
  - AC-2: `/api/sim/faces/<face>/treatments/<treatment>/<view>/outline` returns 404 for an available treatment. The review image route still serves `outline` (the existing review tests stay unchanged).
  - AC-3: the treatment response no longer has a region caption key, and still has the region note key and the region key.
- **Seam 2: one new static web test file** in `sim/tests` that reads the web sources from Python (prior art: `test_web_polish_static.py`, `test_web_v2_static.py`).
  - AC-4: every `compare.` key used in the sources exists in both `ko` and `en`, and `region.caption` and `region.outline_alt` are no longer used anywhere in the web sources, the backend or the strings file.
  - AC-5: the treatment view no longer refers to an outline link, and the image preloading asks only for `original` and `illustration`.
  - AC-6: the label caption and the placeholder badge still carry the safety-text marker (the AC-2/AC-3 checks in the existing polish test still pass unchanged).
  - AC-7: no effect hook, and the blink module exports a stop function that the simulator tab's mode, view, treatment, face and tab-leave handlers call.
  - AC-8: the new strings contain none of the banned words (need / suitable / recommend / 필요 / 추천 / 적합).
- **Seam 3: agent browser check in the running app**, done by the worker and repeated by the critic, with the results written into the feature report.
  - AC-9: a treatment opens in 나눠 보기 with the line at 50, the hint plays once on the first illustration of the page, and no outline picture or "표시된 곳" text is on the page.
  - AC-10: in 겹쳐 보기 the illustration's computed opacity is 0 at the start and 1 at the end of the slider, the end labels and the note are shown, and no percentage is shown.
  - AC-11: in 번갈아 보기 with normal motion the shown picture changes about every 500 ms (measured over 3 s: 5-7 swaps). 멈추기 stops it and 다시 보기 starts it again. Under emulated reduced motion it does not swap by itself, and 바꾸기 swaps once per press.
  - AC-12: after picking 겹쳐 보기, switching 정면→측면, picking another treatment and picking another face each keep 겹쳐 보기 and reset it to 0. The same holds for split (back to 50) and blink (back to swapping from the original). A reload opens in 나눠 보기 again.
  - AC-13: after leaving blink by each route (another mode, another view, another treatment, another face, the chat tab), no interval keeps running: the picture stays still for 2 s and no swap happens.
  - AC-14: in every mode, in light and dark, every `[data-safety-text]` element has computed opacity 1 on itself and its ancestors and `animation-name: none`, including in the middle of a blink swap.
  - AC-15: while locked, the three tabs and every control in the box are disabled. On the safety path, no tabs and no box are shown.
  - AC-16: the tabs, sliders and buttons can be reached and used with the keyboard alone, and the chosen tab is announced as chosen.
  - AC-17: screenshots of each of the three modes in light and dark (blink caught on each picture once), a placeholder illustration with its badge, and a narrow-window view. They are saved in a git-ignored folder and listed in the report.
- **Changed existing tests (owner-approved, ADR 0014).** Only the lines that pin the outline on the simulator tab or in /api/sim are changed: `test_backend.py`, `test_backend_v2.py` (the treatment-detail test, the profile-outline test, the no-example 404 loop and the host-check path, which moves to another /api/sim image), `test_agent_placeholders.py`, `test_agent_safety_path.py`, `test_web_static.py` (the backend key list) and `test_web_v2_static.py` (the preload and view-link tests). The report lists each changed test and why. No other existing test is edited or deleted.
- **Regression:** the full suite `.venv/bin/python -W ignore -m unittest discover -s sim/tests` passes.

## Out of Scope

- Removing outlines anywhere outside the simulator tab and /api/sim: pipeline overlay drawing, intake overlays, archive handling, the review route, `label.overlay`, and the placeholder-list file checks all stay.
- Zoom, side-by-side or any other compare mode from the review viewer beyond the three named here.
- Changes to the review viewer pages.
- A "now showing" indicator in blink, or a number on the overlay slider.
- Keeping the mode or slider positions across reloads or per account.
- Changes to illustrations, their baked label strips, edit prompts, methods or ratings.
- Changes to the chat agent, the illustration offer, the safety path rules or the project title (성형 정보 도우미; ToMe stays in `docs/roadmap.md`).
- A JS test runner or any new npm package.

## Further Notes

- **Uncertain until checked in the browser:** whether a 500 ms swap is comfortable to look at on the real faces. 2 swaps a second or fewer stays well under the WCAG 2.3.1 limit of three flashes a second, and the swap is between two nearly identical pictures, not a bright flash. AC-11 measures the rate. The owner judges comfort from the run.
- **Korean wording is a draft** for the owner to read, as with earlier strings.
- **Unrelated working-tree changes:** `sim/placeholders.json` (and earlier `sim/measurements.json`) were already modified before this session. This feature must not touch or commit them.
- **Face builder** is a separate future feature with its own `/grill-with-docs` session; nothing here prepares for it.
