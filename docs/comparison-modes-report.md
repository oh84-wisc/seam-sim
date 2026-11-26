# Comparison modes - feature report

Feature: three comparison modes (나눠 보기 / 겹쳐 보기 / 번갈아 보기) replace the region outline picture on the simulator tab.
Spec: `docs/comparison-modes-spec.md`. Plan: `docs/comparison-modes-plan.json`. Decision record: ADR 0014 (also ADR 0011 placeholders, ADR 0006 two fixed views).
Date of the integrated check (T4): 2026-11-26. Nothing is committed yet.

## How the run went

```mermaid
flowchart LR
  T1["T1 backend /api/sim<br/>original + illustration only"] -->|critic PASS| T2
  T2["T2 ComparisonBox<br/>split / overlay / blink"] -->|critic PASS| T3
  T3["T3 wire-up + strings<br/>+ static tests"] -->|critic PASS| T4
  T3 -.->|follow-up 1: orchestrator-approved<br/>assertNotIn region.caption line| T3
  T4["T4 integrated browser check<br/>+ screenshots + this report"] -.->|bug: re-click on chosen blink tab| F["T3 follow-up 2<br/>early return in pick()"]
  F -->|T4 critic PASS| Done["Orchestrator final checks"]
```

## Unit results

| Unit | Result | What the critic (or T4) found |
|---|---|---|
| T1 backend | PASS | AC-1..AC-3 by own probe on 10 real details + a placeholder; `outline` and 10 odd kinds give 404; review route still gives the outline (overlay bytes); safety path still 403 first; mutations broke 4 of 5 new tests; only outline pins changed in existing tests (`label.overlay` must-list removal judged legitimate); 1174 tests OK. |
| T2 ComparisonBox | PASS | All 9 rules checked (own vite build, greps, strings diff 22 adds / 0 deletes, 1174 OK). Harness: 6 swaps / 3 s, at most 1 live interval after remounts, lock toggles and a 20-click stress, self-stop 1 tick after the box left the page, reduced motion (matchMedia stub) gives no timer and a 바꾸기 button, hint only in split, keyboard OK, 320 px fits, both themes readable. |
| T3 wire-up | PASS | 11 static tests OK, 8 of 8 mutations caught; only approved test lines changed (plus 1 orchestrator-approved `assertNotIn`); greps clean; browser AC-9..AC-16 including at most 1 live interval under fast switching and 0 after every leave route; box 672 x 724 in every mode (67.7 % width); placeholder badge full strength in every mode; dark and 375 px OK; build OK; 1185 tests OK. |
| T4 integrated check | PASS | Suite 1185 OK (skipped=3) and build OK; AC-9..AC-16 re-run in light and dark, AC-11/AC-14 also with reduced motion (stubbed); AC-17 screenshot set taken. Found one small bug (open point 1), fixed in T3 follow-up 2. Critic reproduced AC-10/11/12/13/14/15 numbers (AC-14: 0 failures over 118-177 checks per case) and verified the fix. |

## Test run (T4)

- `.venv/bin/python -W ignore -m unittest discover -s sim/tests`: **Ran 1185 tests, OK (skipped=3)** (second run; see note).
  - Note: the first run reported `FAILED (errors=1)`: `tearDownModule (test_runner_v2)` complained that files changed inside `sim/` during the run. Those were my own T4 screenshots being saved into `sim/data/screens/` while the suite was running, not a code problem. The second run, with nothing writing into `sim/`, is the result above.
- `npm --prefix web run build`: OK (`dist/assets/index-*.js` 275.89 kB).
- Baseline before the feature: 1169 OK (skipped=3). +16 tests = 5 in `test_comparison_modes_backend.py` + 11 in `test_web_compare_static.py`.

## How the browser check was set up

- Local backend on port 8766 from a scratchpad launcher (no model client, so no paid calls). Data root: a scratchpad copy of the AI-generated sample faces (from T3), a fictional account `fict-tester`, a scratchpad placeholder list `{P-08: ...}` and a ratings copy without P-08, so face-05 울쎄라·써마지 shows a placeholder illustration with its badge. The real `sim/placeholders.json` was not used or changed.
- Web: the `web-dev-alt` preview (Vite on 5174, `SIM_BACKEND_PORT=8766`) in the built-in browser. Desktop checks at a 1024 x 1180 viewport, narrow check at 375 x 812.
- Probes (page JavaScript, inspection only): a `setInterval`/`clearInterval` wrapper that counts live 500 ms intervals; sampling which blink `<img>` is visible every 50 ms (and every 10 ms for the gap timing); `getComputedStyle` on every `[data-safety-text]` element and every ancestor (opacity and animation-name) plus `getAnimations()`; the split line's `style.left` every 50 ms for the hint.
- Reduced motion: **stubbed** by replacing `window.matchMedia` for the `prefers-reduced-motion: reduce` query only. The browser tool has no real reduced-motion emulation. Not checked with the real OS setting.
- Safety path: switched on with a scratchpad-only route added in the launcher (`POST /api/t4-scratch/safety`, sets the logged-in session's safety flag), so no model call was needed. The repo backend was not changed.
- Story 25 (illustration offer): `/api/chat/message` and `/api/chat/offer` were stubbed in the page with a fictional offer for 입술 필러, so no model call was made. The app's real offer handler then ran.

## Acceptance criteria

| AC | How checked | Result and numbers |
|---|---|---|
| AC-1 | `test_comparison_modes_backend.test_ac1_ac3_every_available_treatment_on_every_rated_face`, `test_ac1_ac3_placeholder_detail`; T1 critic probe on 10 real details + a placeholder | PASS (suite OK) |
| AC-2 | `test_ac2_outline_is_not_found_on_the_sim_route`, `test_ac2_review_route_still_serves_outline`, `test_ac2_placeholder_outline_is_not_found` | PASS (suite OK) |
| AC-3 | same two `test_ac1_ac3_*` tests (no `region_caption_key`, `region_note_key == 'region.note'`, `region_key` present) | PASS (suite OK) |
| AC-4 | `test_web_compare_static.test_compare_keys_exist_in_both_languages`, `test_region_caption_and_outline_alt_are_gone` | PASS |
| AC-5 | `test_treatment_view_has_no_outline`, `test_preload_asks_only_original_and_illustration`; browser: 0 requests whose URL contains `outline` after opening 3 treatments | PASS |
| AC-6 | `test_caption_and_badge_keep_the_safety_marker`; `test_web_polish_static` (`test_every_safety_text_is_marked`, `test_marked_elements_have_no_motion_or_opacity`) unchanged and passing | PASS |
| AC-7 | `test_no_effect_hooks`, `test_blink_module_exports_stop`, `test_simulator_handlers_stop_blink_first`, `test_app_stops_blink_when_leaving_the_simulator`, `test_mode_tab_handler_stops_blink` (also requires the same-mode early return) | PASS |
| AC-8 | `test_compare_strings_have_no_banned_words` | PASS |
| AC-9 | Browser, light, first treatment of the page (face-02 쌍꺼풀): tab 나눠 보기 pressed, others not; split range value 50. Hint trace: 69 samples over 3.5 s, line moved between 30.1 % and 69.9 %, ended at 50 %. Next treatment (입술 필러): line stayed at 50 % for 2.5 s (hint not replayed). 0 outline `<img>`, no "표시된 곳" text. Region line: "이 시술에 대해 사람들이 흔히 문의하는 부위: 양쪽 윗눈꺼풀". Dark after reload: opens in 나눠 보기, hint plays again (new page load), line ends at 50. | PASS |
| AC-10 | Browser, light and dark: overlay illustration computed opacity 0 at start (value 0), 1 at value 100, 0.5 at 50; end labels 원본 / 예시 그림 and the note shown; no "%" anywhere in the box | PASS |
| AC-11 | Normal motion, light: 5 swaps in 3 s (58 samples), starts on the original. Gap timing (10 ms sampling): gaps 497, 495, 500, 497, 503, 500 ms, mean 498.7 ms (7 swaps in 3.2 s). 멈추기: 0 swaps in 2 s, 0 live intervals. 다시 보기: 5 swaps in 3 s, 1 live interval. Dark: 5 swaps in 3 s, paused 0 in 2 s, resumed 5 in 3 s. Reduced motion (stubbed), light and dark: 0 swaps by itself in 3 s, 0 intervals started, only a 바꾸기 button; 3 presses gave exactly 3 single swaps (original -> illustration -> original -> illustration). | PASS (5 is inside 5-7) |
| AC-12 | Browser, light and dark, for each mode: set a non-start position, then 정면->측면, another treatment (코 성형), another face (face-06, first available). Overlay: 80 -> 0 / 0 / 0, mode kept. Split: 20 -> 50 / 50 / 50, mode kept. Blink: kept, each new box starts on the original with 1 live interval. Reload opens in 나눠 보기. | PASS |
| AC-13 | Browser, light (dark the same): leave blink by another mode: 0 live, 1 cleared, overlay picture unchanged for 2 s. By another view / treatment (blink mode is kept, so the new box runs its own timer): old interval cleared (1), old box detached, exactly 1 live interval. By another face (no treatment chosen yet): 0 live, 1 cleared, no box. By the chat tab: 0 live, 1 cleared, no box. | PASS |
| AC-14 | Every `[data-safety-text]` element (the page disclaimer + the label caption; + the badge on the placeholder) and all its ancestors: computed opacity 1, animation-name none, 0 `getAnimations()`. Split and overlay at 50: 0 failures, light and dark. Blink, normal motion: 116 checks over 3 s (58 samples x 2 elements) with 0 failures, light and dark. Blink, reduced motion: 116 checks, 0 failures, light and dark. Placeholder (face-05 울쎄라·써마지): 3 elements, 0 failures in each mode. 375 px overlay: 0 failures. Dark caption colour rgb(253,230,138) on rgb(42,26,6). | PASS |
| AC-15 | Locked: `locked` is never passed by the app (see open point 5), so it cannot be shown in the running app. Checked statically (T2 rule: every button and input has `disabled={locked}`) and in T2's harness (critic screenshot `T2critic_blink_locked_dark.png`, `T2critic_overlay_locked_en_light.png`). Safety path (browser): after switching it on while blink ran, picking a treatment shows the safety notice only: no mode group, 0 mode buttons, 0 range inputs, 0 box images, blink interval 1 -> 0 (1 cleared). Backend on that session: detail, original, illustration and outline (front and profile) all 403 `error.E_SAFETY_PATH`. | PASS for the safety path; locked NOT verifiable in the app |
| AC-16 | Real key presses, light: from 측면, Tab -> 나눠 보기, Tab -> 겹쳐 보기, Space selects it (aria-pressed true), Tab Tab -> overlay range, ArrowRight x5 -> value 5, opacity 0.05; Shift+Tab -> 번갈아 보기, Enter selects it (1 live interval); Tab -> 멈추기, Enter -> label 다시 보기, 0 live. Dark + reduced motion: Tab x3, Space selects 번갈아 보기, Tab -> 바꾸기, Enter swaps once. The group is `role=group` with label 비교 방식; the chosen tab has `aria-pressed="true"`. | PASS (not checked with a real screen reader) |
| AC-17 | Screenshot set below; every file exists; folder is git-ignored (`.gitignore:25:sim/data/`) | PASS |

## User stories

| # | Story (short) | How checked |
|---|---|---|
| 1 | One large box, not two half pictures | Browser: one box, 672 px wide at a 1024 px viewport; screenshots `T4_split_*`; AC-5/AC-9 (no outline image) |
| 2 | Three tabs above the box | Browser: group 비교 방식 with 나눠 보기 / 겹쳐 보기 / 번갈아 보기; all T4 screenshots |
| 3 | Opens in 나눠 보기 | AC-9 (light), reload in dark (AC-12) |
| 4 | Hint once on the first illustration in split | AC-9 hint trace (30.1-69.9 %, then no replay) |
| 5 | Mode stays on 정면/측면 | AC-12 |
| 6 | Mode stays on another treatment or face | AC-12 |
| 7 | Each mode starts over (50 / 0 / original) | AC-12 |
| 8 | Overlay starts from the original | AC-10 (value 0, opacity 0) |
| 9 | Drag overlay from 원본 to 예시 그림 | AC-10 (0 -> 0.5 -> 1), AC-16 (keys) |
| 10 | Note that the blend is not a treatment amount | AC-10; screenshot `T4_overlay50_*` |
| 11 | Ends read 원본 / 예시 그림, no percentage | AC-10 (no "%") |
| 12 | Blink swaps every 500 ms at once | AC-11 (mean gap 498.7 ms, 5 swaps / 3 s) |
| 13 | 멈추기 / 다시 보기 | AC-11; re-clicking the chosen 번갈아 보기 tab no longer freezes it (open point 1, fixed) |
| 14 | Reduced motion: starts paused, 바꾸기 once per tap | AC-11 reduced (stubbed); screenshot `T4_blink_reduced_swap_focus_dark.png` |
| 15 | Swapping stops on every leave route | AC-13; AC-7 static; safety path (AC-15) |
| 16 | Caption and badge full strength in every mode | AC-14; screenshots `T4_placeholder_badge_split_light.png`, `T4_narrow375_overlay50_placeholder_light.png` |
| 17 | One region line | AC-9 (region line text) |
| 18 | No "표시된 곳" text | AC-9; AC-4 static |
| 19 | Keyboard reaches and uses every control | AC-16 |
| 20 | Screen reader hears the chosen mode and button purpose | AC-16 (aria-pressed, group label, button text); not tested with a real screen reader |
| 21 | Disabled while locked | Static + T2 harness only; not reachable in the app (open point 5) |
| 22 | Safety path shows no box, tabs or illustration | AC-15 safety path; screenshot `T4_safety_path_light.png` |
| 23 | Readable in light and dark | Screenshots in both themes; dark tab colours: chosen rgb(4,47,46) on rgb(45,212,191), others rgb(241,245,249) on rgb(15,23,42) |
| 24 | Fits a narrow window | 375 px: tabs 16-302 px, box 16-359 px, page scroll width 375 (no sideways scroll); `T4_narrow375_overlay50_placeholder_light.png` |
| 25 | Chat offer opens in 나눠 보기 as before | Browser with stubbed chat: offer "'입술 필러' AI 예시 그림을 시뮬레이터에서 볼까요?" -> 예 opened face-02 입술 필러, **in 겹쳐 보기** (the mode picked earlier on this page load). Differs from the story's wording; see open point 3 |
| 26 | Outline images still made and served on the review route | AC-2 `test_ac2_review_route_still_serves_outline`; `test_backend_v2.test_profile_outline_uses_the_plain_profile_region` now reads the outline from the review route; pipeline code unchanged (T1 critic) |
| 27 | /api/sim lists no outline and the outline route is gone | AC-1, AC-2 |
| 28 | New text in strings, ko and en | AC-4, AC-8; list in open point 2 |
| 29 | Existing tests changed only where they pin the outline | Changed-tests list below; `git diff --stat sim/tests` |
| 30 | Screenshots of every mode in both themes | AC-17 list below |

## Changed existing tests

`git diff --stat sim/tests` (tracked files) shows exactly these six files, 32 insertions and 19 deletions. No other existing test file changed. The two new files (`test_comparison_modes_backend.py`, `test_web_compare_static.py`) are untracked additions.

| File | Test | Change | Why |
|---|---|---|---|
| `test_backend.py` | `SimulatorRoutesTest.test_ac_b5_only_yes_rated_illustrations_are_returned` | view link set `{original, outline, illustration}` -> `{original, illustration}` | /api/sim no longer lists the outline (ADR 0014, AC-1) |
| `test_backend.py` | `StringKeysTest.test_ac_b9_every_returned_key_exists_in_ko_and_en` | `label.overlay` removed from the must-be-returned key list | /api/sim was the only route that returned `label.overlay`; the string itself stays in the strings file (T1, critic judged legitimate) |
| `test_backend_v2.py` | `SimulatorViewsTest.test_ac_b7_one_face_treatment_has_both_views` | label keys without `outline`; per-view link set and the front-vs-profile byte check use only original and illustration | same as above (AC-1) |
| `test_backend_v2.py` | `SimulatorViewsTest.test_profile_outline_uses_the_plain_profile_region` | reads the same record's profile outline from the review image route (`/api/review/images/<id>/profile/outline`, review-mode server) instead of /api/sim | /api/sim outline is now 404; the plain-profile-region check is kept, moved to the route that still serves outlines (story 26) |
| `test_backend_v2.py` | `SimulatorViewsTest.test_ac_b8_final_no_or_not_sure_is_no_example_and_never_served` | the "never served" loop checks original and illustration only | `outline` is 404 everywhere on /api/sim now, so it no longer tells the no-example rule apart |
| `test_backend_v2.py` | `StringKeysV2Test.test_ac_b9_every_returned_key_exists_in_ko_and_en` | `label.overlay` removed from the must-be-returned list | same reason as in `test_backend.py` (T1) |
| `test_backend_v2.py` | `LocalOnlyTest.test_backend_imports_no_http_client_and_binds_loopback` | host-check path `.../lip_filler/profile/outline` -> `.../lip_filler/profile/illustration` | the host check needs a sim image path that exists; the outline path is now 404 |
| `test_agent_placeholders.py` | module `KINDS`, `FILE_KIND` (used by `test_no_example_on_other_fitting_faces` and `test_treatment_routes_serve_the_placeholder_images_with_normal_labels`) | `outline` removed | placeholder illustrations follow the same /api/sim rule (AC-1) |
| `test_agent_placeholders.py` | `PlaceholderShownTest.test_treatment_routes_serve_the_placeholder_images_with_normal_labels` | label keys without `outline` | AC-1 |
| `test_agent_placeholders.py` | `test_region_wording_keys_unchanged` | asserts `region_caption_key` is absent (orchestrator-approved `assertNotIn` line), keeps the `region_key` / `region_note_key` check and the `region.note` wording check; the `region.caption` wording assertion became `assertNotIn("region.caption", ...)` for en and ko | AC-3; `region.caption` was removed from the strings file (T3) |
| `test_agent_safety_path.py` | module `KINDS` (used by `test_ac_c15_only_the_flagged_session_loses_illustrations`) | `outline` removed | the outline route is 404 now; the safety path still answers 403 first for it (checked by hand, see AC-15) |
| `test_web_static.py` | `WebStaticTest.test_backend_keys_exist` | `region.caption`, `region.outline_alt` removed from the backend key list | both keys were removed from the strings file (T3, AC-4) |
| `test_web_v2_static.py` | `WebViewSwitcherTest.test_treatment_handler_preloads_both_views` | preload kinds -> original, illustration | preload asks only for those two (AC-5) |
| `test_web_v2_static.py` | `WebViewSwitcherTest.test_treatment_view_uses_chosen_view_links` | `links.outline` dropped; `links.original`, `links.illustration`, `key={view}` and the label key checks kept | the treatment view has no outline (AC-5) |

## Screenshots (AC-17)

Folder: `sim/data/screens/comparison-modes/` (git-ignored by `.gitignore:25:sim/data/`). Taken with the built-in browser's screenshot tool (it saves JPEG); each was converted to PNG with `sips` without changes. Face-02 쌍꺼풀 수술 unless noted; desktop shots at a 1024 x 1180 viewport, shown at 752 px wide.

| File | Shows |
|---|---|
| `T4_split_light.png` | 나눠 보기, line at 50, light |
| `T4_split_dark.png` | 나눠 보기, dark |
| `T4_overlay50_light.png` | 겹쳐 보기 at mid-blend (50), light |
| `T4_overlay50_dark.png` | 겹쳐 보기 at mid-blend (50), dark |
| `T4_blink_original_light.png` | 번갈아 보기 caught (paused) on the original, light |
| `T4_blink_illustration_light.png` | 번갈아 보기 caught (paused) on the illustration, light |
| `T4_blink_original_dark.png` | 번갈아 보기 on the original, dark |
| `T4_blink_illustration_dark.png` | 번갈아 보기 on the illustration, dark |
| `T4_placeholder_badge_split_light.png` | face-05 울쎄라·써마지 placeholder illustration with the 개발용 임시 예시 badge (scratch placeholder list) |
| `T4_narrow375_overlay50_placeholder_light.png` | 375 px wide, 겹쳐 보기 at 50, placeholder badge |
| `T4_safety_path_light.png` | simulator tab on the safety path: face list and the notice only |
| `T4_blink_reduced_swap_focus_dark.png` | extra: reduced motion (stubbed), 바꾸기 button with keyboard focus ring, dark |

The blink shots were taken while paused on that picture (pause pressed by script exactly when that picture was showing), so they show a still frame; the running swap itself is measured in AC-11.

## Open points for the owner

1. **Fixed: clicking the already-chosen 번갈아 보기 tab froze the swapping.** Found in T4: the tab handler called `stopBlink()` but the mode did not change, so nothing restarted the timer (0 live intervals while the button read 멈추기). Fix (T3 follow-up 2): `ComparisonBox.pick` returns early when `name === mode`; `test_mode_tab_handler_stops_blink` now also requires that early return. T4 critic: re-click keeps 1 live interval and 6 swaps / 3 s; paused stays paused; split line and overlay value kept; a real mode change still gives 0 intervals; 4 of 4 mutations caught.
2. **Korean wording is a draft.** Please read these `compare.*` values (ko): 비교 방식 (group label), 나눠 보기, 겹쳐 보기, 번갈아 보기, 원본과 예시 그림 섞어 보기 (overlay slider label), 원본, 예시 그림, "투명도는 두 그림을 섞어 보는 정도일 뿐, 시술의 정도가 아닙니다", 멈추기, 다시 보기, 바꾸기. English: Comparison mode, Split, Overlay, Blink, Blend the original and the illustration, Original, Illustration, "The blend only mixes the two pictures; it is not an amount of treatment", Pause, Play again, Swap.
3. **Story 25 vs mode memory.** The chat's illustration offer opens the offered treatment in the mode last picked on this page load (measured: it opened in 겹쳐 보기), not always in 나눠 보기. This follows the spec's "Mode memory" decision (one module variable for the page load), but the story says "in 나눠 보기 as before". Please decide which wins. If 나눠 보기 should win, `onOpenIllustration` could reset the mode to split.
4. **Swap comfort (500 ms).** Measured mean gap 498.7 ms (2 swaps a second, under the WCAG 2.3.1 limit of 3 flashes a second, and the two pictures are nearly the same). Whether it is comfortable to watch on the real faces is your call from the running app.
5. **Overlay mid-blend garbles the baked label strips.** At 50 the two baked strips (AI로 생성한 얼굴 / AI가 생성한 예시 이미지...) blend into unreadable text inside the picture (visible in `T4_overlay50_*`). This is by design (ADR 0014: only the caption outside the box must stay readable, and it is full strength, AC-14). If it looks wrong to you, it needs an ADR change, not a code fix.
6. **`locked` cannot be reached in the app.** `TreatmentView` does not pass `locked` to `ComparisonBox` (same as before this feature for the slider), so story 21 / AC-15 "locked" is only checked statically and in T2's harness.
7. **Reduced motion was only stubbed** (`window.matchMedia` replaced in the page). To verify for real: turn on macOS System Settings > Accessibility > Display > Reduce motion, reload, open 번갈아 보기, and check that it starts paused with 바꾸기.
8. **Screen reader not tried.** The tabs use `aria-pressed` inside a labelled group; how VoiceOver reads them was not listened to. To verify: VoiceOver (Cmd+F5) on the tabs.
9. **Collected nits from the plan (not fixed):**
   - T1: `test_backend_v2.py:462` dead `outline -> overlay` file-kind mapping; no test pins "/api/sim outline on the safety path is 403" (checked by hand in T1 and again in T4: 403); `backend.py:704` comment still lists 윤곽선 among sim kinds; `backend.py:91-92` comment says `label.overlay` is kept for review, but only the pipeline overlay strip uses it; `test_comparison_modes_backend.py` uses `assertGreaterEqual(checked, 8)` while 10 are checked.
   - T2: overlay range has no `aria-valuetext` (a screen reader reads a bare 0-100); overlay and blink bodies use `min-h-64` while loading rather than the final size; pause/resume button has no `aria-pressed` (the label changes instead); BlinkBody's ref callback relies on `key={locked}`; toggling `locked` in blink loses focus and resets to the original; the disabled blink button reads 다시 보기 while locked.
   - T3: `locked` not passed (open point 6); story 25 (open point 3); after an `isConnected` self-stop `running` stays true (only reachable by removing the box by hand); overlay mid-blend label strips (open point 5); reduced motion only via a stub (open point 7).

## What was not verified

- The `locked` state in the running app (unreachable; static and T2 harness only).
- Real OS reduced-motion setting (stubbed only).
- A real screen reader.
- The safety path was switched on by a scratchpad-only route, not by a real chat safety check (that needs a paid model call). The real 403 answers from the backend were checked.
- The chat offer used stubbed `/api/chat/*` answers; the app's own offer handler and the simulator opening were real.
- Comfort of the 500 ms swap (owner's judgement).

## Orchestrator checks

Run by the orchestrator after every unit had a critic PASS (2026-11-26):

- Full suite `.venv/bin/python -W ignore -m unittest discover -s sim/tests`: **Ran 1185 tests, OK (skipped=3)** (baseline before the feature: 1169 OK, skipped=3). `npm --prefix web run build`: OK.
- `git status` compared with the session start: new changes are only this feature's files (backend.py, strings.json, 6 approved test files, 2 new test files, 4 changed and 3 new web files, this report, the plan's status fields). `sim/placeholders.json` still has only the owner's change. `GLOSSARY.md` (confirmed by the owner), `docs/adr/0001-…`, `docs/open-questions.md` and the new ADRs 0015 and 0016 come from the owner's separate Face builder session; they are not part of this feature and should not go into its commit. No images, logs or `.env` show up.
- Own browser run (scratch local backend on 8766 with the AI-generated sample face copy and the fictional account, `web-dev-alt` on 5174, no model client, so no paid calls):
  - face-02 쌍꺼풀 수술 opens in 나눠 보기 (`aria-pressed` true on 나눠 보기 only), range at 50, one visible safety caption, region line "이 시술에 대해 사람들이 흔히 문의하는 부위: 양쪽 윗눈꺼풀", no "표시된 곳", 0 outline requests.
  - 겹쳐 보기 at 50: end labels 원본 / 예시 그림, the note, caption at full strength under the box, region line last.
  - 번갈아 보기: 6 swaps in 3 s; after clicking the already-chosen 번갈아 보기 tab again, still 6 swaps in 3 s and the button still reads 멈추기 (the T4 bug stays fixed); 0 safety-text opacity/animation violations mid-blink.
  - Dark theme, paused on the illustration: tabs, button, caption and region line readable.
- Screenshots (git-ignored): `orch_split_light.png`, `orch_overlay50_light.png`, `orch_blink_paused_dark.png` in `sim/data/screens/comparison-modes/`.
- Cleanup: servers stopped, theme back to "follow system", fictional session logged out, viewport reset.
