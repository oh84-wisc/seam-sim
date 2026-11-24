# Report: UI polish (plan `docs/ui-polish-plan.json`, units T1-T4)

Written 2026-11-24 at the end of `/orchestrate-plan docs/ui-polish-plan.json` (unit T4). Read this before committing. Nothing in this run is committed.

**Short version**
- T1, T2 and T3 passed their critics. T2 failed its first critic pass and passed after a fix. T1 and T3 got small follow-up fixes after their PASS.
- Full suite: `Ran 1082 tests ... FAILED (errors=1, skipped=3)`. The one error is the known, unrelated `test_colab_notebook.SummaryTest.test_t4_accepts_full_run_summary` (`RunRefused: P-01x9B already has a full run (run-02)`), caused by another session's LoRA run record. It is still there. Every other test passes, including the new `test_web_polish_static.py` (10 tests). The baseline before T1 was 1072 tests, OK, skipped=3.
- `npm --prefix web run build` succeeds. `git diff web/package.json web/package-lock.json` is empty.
- T4 re-ran AC-7 to AC-12 in one pass in the running app, light and dark. All passed. Every safety text has contrast of at least 8.71:1 in light and 11.51:1 in dark. No safety text or any of its ancestors was ever animated or below opacity 1, in any sampled frame, from the moment it was inserted.
- Reduced motion (AC-8) was **simulated**, not emulated. The built-in browser cannot switch the real `prefers-reduced-motion` setting. Please check it once with macOS "Reduce motion" on (your steps, at the end).
- 29 screenshots are in `sim/data/screens/ui-polish/` (git-ignored).
- No paid call. No `.env` read. `SPEND.md` unchanged. Everything ran with the fake model client on fictional data.

## 1. How the run went

```mermaid
flowchart LR
  T1[T1 theme base, toggle, safety-text marker] -- "critic: PASS" --> T1f[T1 small follow-up fixes]
  T1f --> T2[T2 motion system, chat and shell motion]
  T2 -- "critic 1: FAIL (consult-note card faded in with the disclaimer)" --> T2fix[T2 fix: note items excluded]
  T2fix -- "critic 2: PASS" --> T3[T3 simulator motion, slider hint]
  T3 -- "critic: PASS" --> T3f[T3 follow-up fixes: onError, one loading label, Tab key]
  T3f --> T4[T4 integrated browser check, screenshots, report]
```

The order was strictly T1 -> T2 -> T3 -> T4. No units ran in parallel.

## 2. Unit results

| Unit | Result files | What the critic checked (from plan.json) | Result | Follow-up |
|---|---|---|---|---|
| T1 Calm clinic theme, toggle, safety-text marker | `web/src/index.css`, `web/index.html` (inline theme script), `web/src/main.jsx`, `web/src/theme.js` (new), `web/src/ThemeToggle.jsx` (new), `web/src/App.jsx`, `web/src/LoginPage.jsx` (shared classes), all other `web/src/*.jsx` restyled, `sim/strings.json` (4 `theme.*` keys), `sim/tests/test_web_polish_static.py` (new) | Suite 1082 (only the known colab error). Build OK. Only 4 theme keys added. AC-2/3/4 proven by mutation, including the tightened checks (`!important`, alpha, `invisible`, `={false}`). AC-9 toggle, reload and live system follow. No theme flash. AC-7 contrast >= 8.7 light, >= 11.5 dark. Focus ring in both themes. No motion classes. No forbidden path | PASS | Static test tightened after the critic (listed in the critic line) |
| T2 Motion system, chat and shell motion | `web/src/index.css`, `web/src/LoginPage.jsx`, `App.jsx`, `TabBar.jsx`, `ChatTab.jsx`, `CitationPanel.jsx`, `HandoffPanel.jsx`, `OfferButtons.jsx`, `StatusLine.jsx` | 1st pass FAIL: the consult-note card (its first line is the disclaimer wording) faded in. Fixed by excluding note items from the entry animation. 2nd pass: suite 1082 (only colab error), build OK, motion only behind `motion-safe:`, AC-7 per-frame sampling with 0 violations on all safety texts including the note card in light and dark, AC-11 no replay, AC-12 dots only while pending, hover/press/disabled and tab marker OK at desktop and 375 px. AC-8 only simulated | PASS (2nd) | Fix above |
| T3 Simulator motion, one-time slider hint | `web/src/FacePicker.jsx`, `TreatmentPicker.jsx`, `TreatmentView.jsx`, `CompareSlider.jsx`, `SimulatorTab.jsx`, `web/src/sliderHint.js` (new) | Suite 1082 (only colab error). Build OK. AC-10 hint 50 -> 30 -> 70 -> 50 in about 1.46 s, once. Cancel on pointer-down and slider keys keeps the user's value. No replay on treatment, view or face change, or after an unmount mid-hint. AC-12 shimmer only while loading. AC-7 caption, placeholder badge and safety-path notice still in light and dark. Hover tilt changes only translate/rotate | PASS | Image `onError` removes the shimmer; one loading label; Tab key no longer cancels the hint. Checked by the orchestrator with web static tests and build; the full suite was re-run in T4 (above) |
| T4 Integrated check, screenshots, report | `docs/ui-polish-report.md` (this file), screenshots in `sim/data/screens/ui-polish/` | No separate critic: T4 is itself the check unit. The orchestrator re-ran the suite and build, checked git hygiene and drove the main flow in the browser (see "Orchestrator checks") | PASS (orchestrator) | Two small nits added below |

## 3. Acceptance checks AC-1 to AC-13 (T4 values)

How T4 measured: a throwaway backend (copy of T3's fictional data root, with the P-07 ratings removed so face 2 contouring is a placeholder with the badge) and the fake model client with a 1.5 s reply delay, on port 8765. The `web-dev` Vite server on 5173. Viewport 1024x720. Small JavaScript probes in the page: `getComputedStyle`, `getAnimations()`, and per-frame sampling with `requestAnimationFrame`, started by a `MutationObserver` at the moment each safety text is inserted, for 600 ms (74-81 frames each). Contrast is WCAG, text color against the composited background of all ancestors. "min" is the lowest ratio of any text inside the element.

| AC | What | Result | Measured |
|---|---|---|---|
| AC-1 | Every `theme.` key exists in ko and en | PASS | `test_theme_keys_exist_in_both_languages` ok |
| AC-2 | All seven safety texts carry `data-safety-text` | PASS | `test_every_safety_text_is_marked` ok; in the browser 9 marked elements seen (disclaimer in chat and citation panel, crisis, handoff start, handoff end, clinician label in panel and in chat, caption, badge, safety-path notice) |
| AC-3 | No motion/opacity class on a marked element | PASS | `test_marked_elements_have_no_motion_or_opacity` ok |
| AC-4 | Motion only behind `motion-safe:`; reduced-motion rule exists | PASS | `test_motion_classes_only_behind_motion_safe`, `test_stylesheet_has_reduced_motion_rule` ok |
| AC-5 | No effect hook, package, URL, Hangul | PASS | `test_theme_files_are_plain` and the existing `test_web_static` tests ok; package diff empty |
| AC-6 | Same tokens light and dark; `dark:` follows choice then system | PASS | `test_light_and_dark_define_the_same_tokens`, `test_dark_variant_follows_choice_then_system` ok |
| AC-7 | Safety texts: animation none, opacity 1 from the first frame, contrast >= 4.5:1 | PASS | Contrast table and frame table below. 0 violations in all sampled frames |
| AC-8 | Reduced motion: nothing moves, no hint, still loading label | PASS, **SIMULATED** | See AC-8 below |
| AC-9 | Toggle light/dark/system survives reload; system follows OS | PASS (OS change **emulated**) | See AC-9 below |
| AC-10 | Slider hint once, stops on grab, no replay | PASS | See AC-10 below |
| AC-11 | Back from simulator: no replay, no lost messages | PASS | 8 transcript items before and after; 99 frames after the switch with 0 running animations in the chat section |
| AC-12 | No running infinite animation when idle | PASS | While a reply is pending: exactly 3 `typing-dot` infinite animations. After the reply: 0. Shimmer seen from 3 ms to 480 ms after a treatment click, then gone. Idle on chat, simulator, account, login: 0 running animations |
| AC-13 | Screenshot set, light and dark | PASS | 29 files, section 5 |

### AC-7 contrast per safety text (self / min)

| Safety text | Light | Dark |
|---|---|---|
| Disclaimer, under the chat | 8.75 / 8.75 | 13.5 / 13.5 |
| Disclaimer, in the citation panel | 8.75 / 8.75 | 13.5 / 13.5 |
| Crisis message | 8.71 / 8.71 | 14.23 / 14.23 |
| Handoff start notice | 8.75 / 8.75 | 13.5 / 13.5 |
| Handoff end notice | 8.75 / 8.75 | 13.5 / 13.5 |
| Clinician label, in the handoff panel | 12.03 / 12.03 | 11.51 / 11.51 |
| Clinician label, on a reply in the chat | 12.03 / 12.03 | 11.51 / 11.51 |
| Illustration label caption | 8.75 / 8.75 | 13.5 / 11.51 (badge inside) |
| Placeholder badge "개발용 임시 예시" | 12.03 / 12.03 | 11.51 / 11.51 |
| Simulator safety-path notice | 8.75 / 8.75 | 13.5 / 13.5 |

Note: when the badge sits inside the caption, the caption's "min" is the badge's ratio (light 12.03 is higher than 8.75, so the light min stays 8.75; dark min 11.51). The opacity product of every safety text and all its ancestors was 1 in both themes.

Other text (not safety texts, for stories 44/45): body heading 16.3 light; muted text 7.58 light, 6.96 dark; primary button 5.1 (chat) and 5.47 (signup) light, 7.77 dark; error line 6.47 light, 9.41 dark; signup demo notice 8.75 light, 13.5 dark; consult-note text 17.06 light, 13.35 dark.

### AC-7 per-frame samples from insertion (600 ms each, animation-name and opacity on the element and every ancestor, plus running animations)

| Safety text | Light frames | Dark frames | Violations |
|---|---|---|---|
| Disclaimer under the chat (on login) | 78 | 77 | 0 |
| Disclaimer in the citation panel (panel content itself runs `panel-open`; the disclaimer is outside it) | 76 | 76 | 0 |
| Crisis message | 74 | 77 | 0 |
| Handoff start notice | 77 | 76 | 0 |
| Clinician label, panel | 75 | 77 | 0 |
| Clinician label, chat reply | 76 | 76, 74 | 0 |
| Handoff end notice | 75 | 78 | 0 |
| Consult-note card (`pre` starting with the disclaimer wording, and its ancestors) | 81 | 78 | 0 |
| Illustration label caption | 78 | 80 | 0 |
| Placeholder badge | 78 | 79 | 0 |
| Safety-path notice | 79 | 74 | 0 |

One dark handoff pass first gave only 2-7 frames because the Browser pane had been hidden (rAF throttled). T4 showed the pane again and repeated it; the numbers above are from the visible pane.

### AC-8 reduced motion (SIMULATED)

How: after load, `window.matchMedia` was stubbed so `(prefers-reduced-motion: reduce)` is true, and the stylesheet's media rules were flipped in the CSSOM (1 `no-preference` rule set to `not all`, 2 `reduce` rules set to `all`). This is what the real setting would switch, but it is not the real setting.
- Elements with a transition or animation duration above 1 ms: 0 (checked on 45, 55, 75 and 114 elements across chat, tab switch, face pick, treatment pick).
- While a reply was pending: the dots element is in the DOM but hidden; the still label "답을 준비하고 있어요" shows (screenshot).
- Simulator: the slider line had one value, 50, across 692 frames (no hint). Shimmer animation seen in 0 frames. The loading label "불러오는 중…" was visible.
- Only the safety-net rule's 0.01 ms transitions (tab text color, tab marker, selected card borders) appeared, one frame each. No animation ran.

### AC-9 theme toggle

- Light clicked: `ui-theme=light`, `data-theme=light`, body `rgb(241,245,249)`, `color-scheme: light`, "밝은 화면" pressed. After reload: same.
- Dark clicked, reload: `ui-theme=dark`, `data-theme=dark`, body `rgb(2,6,23)`, "어두운 화면" pressed.
- System clicked: the key is removed, no `data-theme`. With the OS **emulated** dark, the body went dark (`color-scheme: dark`) with no reload; emulated light, it went light again. After reload "시스템 설정 따르기" is pressed and no key exists.
- No flash: with dark saved and the OS emulated light, the page loads dark. The served HTML has the theme script before the `#root` element and before `/src/main.jsx`.
- The toggle has `role=group` named "화면 테마", and each button has a spoken name and `aria-pressed`.

### AC-10 slider hint

- First illustration after a page load: the line moved from 505 ms to 1998 ms after the click (about 1.49 s), through min 30.003 and max 69.997, and ended at exactly 50 (192 moving frames).
- Contouring (placeholder) then profile view then back to front, double eyelid: 2122 frames, 0 moving. No replay.
- After a reload it plays again once (min 30.0002, max 69.9998, ends at 50).
- Grab mid-hint (pointer-down on the image area at value 60.2, user position 20): the value stayed at 20 for the next 188 frames.
- Arrow key on the range mid-hint (at value 35.9): it stayed at 35.9 for the next 186 frames.
- Both cancels were synthetic events dispatched by script (same React handlers a real hand uses), not a real mouse.

### Other checks done in T4

- Stagger: 3 face cards finished their entry by 335 ms; 4 treatment buttons by 454 ms (under 0.5 s).
- Face-card hover: the hovered card had `translate: 0px -4px` and `rotate: -1deg`; its image `src` was unchanged; other cards had none.
- Primary button hover: `translate: 0px -2px` with a soft shadow. Disabled send button: `translate: none`, `cursor: not-allowed`.
- Focus: buttons get a 2 px solid teal outline (`rgb(15,118,110)` light, `rgb(45,212,191)` dark); the text input gets a teal border and a 2 px teal ring at 30 %.
- Amber only for safety texts: on the chat page with disclaimer, crisis, handoff notices and a consult note, 0 non-safety elements used the disclaimer's amber text, background or border colors, in both themes. (The signup page was not scanned this way; there the demo notice is meant to be amber.)

## 4. Story -> verification (all 53 + 36a)

"Static" = protected static test. "Browser" = measured by T4 in the running app (T1-T3 critics also checked most of these). "Emulated" = OS color scheme emulated by the browser pane. "Simulated" = reduced motion simulated (section 3). "By eye" = screenshot only.

| # | Story (short) | How verified |
|---|---|---|
| 1 | Looks finished and calm | By eye (screenshots, both themes) |
| 2 | Light when the Mac is light | Browser, emulated (AC-9) |
| 3 | Dark when the Mac is dark | Browser, emulated (AC-9) |
| 4 | Header toggle light/dark | Browser (AC-9) |
| 5 | "System" choice | Browser, emulated (AC-9) |
| 6 | Choice kept after reload | Browser (AC-9) |
| 7 | Toggle on login and signup | Browser + screenshots (login, signup) |
| 8 | Right theme from the first frame | Static (`test_theme_applied_before_first_render`) + browser: script order in served HTML, dark saved + OS light loads dark. First painted frame not captured directly |
| 9 | Toggle shows the active choice | Browser (`aria-pressed` after each click and reload) |
| 10 | Spoken names on toggle buttons | Browser (accessible names + group label). No real screen reader used |
| 11 | Buttons lift and press | Browser (hover lift measured); press measured by the T2 critic |
| 12 | Soft teal ring on focused fields | Browser (focus border + ring) |
| 13 | Visible focus ring in both themes | Browser (outline on buttons and toggle, ring on input, both themes) |
| 14 | Disabled buttons look disabled | Browser (no lift, not-allowed cursor) + by eye |
| 15 | Messages slide in | T2 critic (browser); T4 saw the entry animation only indirectly (items with no safety text run `message-enter`) |
| 16 | Typing dots while thinking | Browser (3 `typing-dot` animations while pending) |
| 17 | Dots gone when the answer arrives | Browser (dots removed, 0 infinite animations) |
| 18 | Disclaimer always fully visible | Browser (AC-7 contrast + frames, chat and citation panel, both themes) + static |
| 19 | Handoff start/end at full strength | Browser (AC-7, both themes) + static |
| 20 | Crisis message instant, full contrast | Browser (AC-7, both themes) + static |
| 21 | Citation and handoff panels open gently | Browser (`panel-open` found on the citation panel content); handoff panel by the T2 critic |
| 22 | Offer buttons respond like others | T2 critic (shared classes); not re-measured in T4 |
| 23 | Tab marker slides | T2 critic; T4 saw a transform transition on the marker under the simulated reduced motion (0.01 ms) only |
| 24 | Tab content fades in | T2 critic; not re-measured in T4 |
| 25 | Chat unchanged after the simulator | Browser (AC-11) |
| 26 | Faces come in one after another | Browser (stagger, 335 ms) |
| 27 | Face card tilts on hover | Browser (translate + rotate, image unchanged) |
| 28 | Chosen face/treatment/view in teal | By eye (screenshots) + `aria-pressed` on the chosen face |
| 29 | Treatments come in one after another | Browser (stagger, 454 ms) |
| 30 | Shimmer while an illustration loads | Browser (shimmer 3-480 ms, then removed) |
| 31 | Slider glides once | Browser (AC-10) |
| 32 | Hint stops when I touch it | Browser, by synthetic pointer-down and key events (AC-10) |
| 33 | Hint does not repeat | Browser (AC-10, 2122 frames) |
| 34 | Illustration label fully visible | Browser (AC-7) + static |
| 35 | Placeholder badge fully visible | Browser (AC-7) + static |
| 36 | Safety-path notice instant, full contrast | Browser (AC-7) + static |
| 36a | Clinician label fully visible | Browser (AC-7, panel and chat) + static |
| 37 | All animation off with Reduce motion | Simulated (AC-8) + static (reduced-motion rule) |
| 38 | Slider hint skipped with Reduce motion | Simulated (AC-8); T3 also checked in Node |
| 39 | Still label in place of dots/shimmer | Simulated (AC-8, screenshots) |
| 40 | Login/signup use the shared look | By eye (screenshots) |
| 41 | Demo notice amber in both themes | Browser (contrast 8.75 / 13.5) + by eye |
| 42 | Health-profile form readable | Browser (legend 17.85, muted 7.58 light) + by eye |
| 43 | Account page and notes use the shared look | By eye (screenshots) + note text contrast |
| 44 | Error and loading lines readable | Browser (error 6.47 light / 9.41 dark); loading label by eye |
| 45 | Normal reading contrast everywhere | Browser for the texts listed in section 3; not every text on every screen |
| 46 | Amber only for safety texts | Browser (chat page scan, both themes) |
| 47 | No idle motion, no animated background | Browser (AC-12) |
| 48 | No new package, font or URL | Static + package diff empty + build |
| 49 | No Hangul in web sources | Static (`test_no_hangul`) |
| 50 | Toggle text in the strings file, both languages | Static (AC-1) |
| 51 | Screenshots of every screen, both themes | Section 5 |
| 52 | Written record of safety checks | This report, section 3 |
| 53 | Existing tests untouched and passing | Full suite (only the known unrelated colab error); `git status` shows only the new test file under `sim/tests` |

## 5. Screens (T4, viewport 1024x720, fake client, fictional data)

All in `sim/data/screens/ui-polish/` (git-ignored, checked with `git check-ignore`). The browser pane scales the viewport down, so each image is 584x410 px. Older T1-T3 screenshots are in the same folder.

| Screen | Light | Dark |
|---|---|---|
| Login | `T4_login_light.png` | `T4_login_dark.png` |
| Signup with demo notice | `T4_signup-demo-notice_light.png` | `T4_signup-demo-notice_dark.png` |
| Signup health-profile step | `T4_signup-profile-step_light.png` | `T4_signup-profile-step_dark.png` |
| Chat: disclaimer and a cited answer | `T4_chat-cited-answer_light.png` | `T4_chat-cited-answer_dark.png` |
| Chat with open citation panel | `T4_chat-citation-panel_light.png` | `T4_chat-citation-panel_dark.png` |
| Chat with open handoff (start notice, clinician label in chat and panel) | `T4_chat-handoff-open_light.png` | `T4_chat-handoff-open_dark.png` |
| Chat after handoff end, consult note starting | - | `T4_chat-handoff-ended-notes_dark.png` |
| Chat crisis message | `T4_chat-crisis_light.png` | `T4_chat-crisis_dark.png` |
| Simulator face list | `T4_sim-face-list_light.png` | `T4_sim-face-list_dark.png` |
| Simulator illustration with label | `T4_sim-illustration-label_light.png` | `T4_sim-illustration-label_dark.png` |
| Placeholder badge | `T4_sim-placeholder-badge_light.png` | `T4_sim-placeholder-badge_dark.png` |
| Safety-path notice | `T4_sim-safety-path_light.png` | `T4_sim-safety-path_dark.png` |
| Account with saved notes (note open) | `T4_account-notes_light.png` | `T4_account-notes_dark.png` |
| Reduced motion SIMULATED: chat while pending (still label) | `T4_reduced-motion-SIMULATED_chat-pending_light.png` | `T4_reduced-motion-SIMULATED_chat-pending_dark.png` |
| Reduced motion SIMULATED: simulator | `T4_reduced-motion-SIMULATED_sim_light.png` | `T4_reduced-motion-SIMULATED_sim_dark.png` |

The fictional consult note shows the fixture link `https://example.org/fict-a`; that is test data, not a real source.

## 6. Non-blocking nits (from plan.json, plus T4)

T1
- The inline theme `<script>` in `web/index.html` head was not in the plan. Accepted: same key and whitelist as `theme.js`, and it prevents a wrong-theme flash in the build.
- AC-3 checks only the marked tag, not its ancestors. Ancestors are a browser check (AC-7), done in T2, T3 and T4.
- T1 measured the placeholder badge on a probe element (no placeholder in its fixture). T4 measured the real badge.
- `SignupPage` `fieldClass` uses `inputClass.replace('border-line-strong','border-danger')`. It silently does nothing if `inputClass` is reworded.
- The connect-to-clinician button lost its amber border (now secondary). Consistent with amber only for safety texts.
- The minimum-count guard of marked elements has no slack (9 == 9).

T2
- AC-8 not verified with real reduced-motion emulation (same in T4).
- `App.jsx` `fadingTab` is cleared only on `animationstart`. If the fade never starts, the class stays and could play later. Cosmetic.
- A reply that arrives while the chat is hidden plays its entry animation once on return. Turning reduced motion off mid-session plays unplayed entries once.
- The consult-note `<pre>` (ChatTab, NotesList) shows the disclaimer wording unmarked. Only `holdsSafetyText` protects it in chat, not the CSS guard. (T4 sampled it: 0 violations in both themes, and no animated ancestor on the account page.)
- `notice.safety_path_chat` is also excluded from the entry animation (an extra, not a glossary safety text); its key is a hard-coded literal in ChatTab.
- CSS guards: `[data-safety-text]{animation/transition none; opacity 1 !important}` and `:where(*):has([data-safety-text]){animation:none !important}`. The `:has` guard covers animations, not opacity classes or transitions on ancestors.
- Tailwind v4 moves buttons with `translate`/`scale`, so `transform` stays `none`; checks must read `translate`/`scale`.
- The info notice about not discussing procedures animates in. It is not one of the seven safety texts.

T3
- AC-8 simulated only (stubbed `matchMedia` and flipped media rules).
- The locked-slider skip is tested only in Node; no UI path passes `locked` today.
- SimulatorTab has a tab-level loading box (fixed `h-64 max-w-sm`) with the shimmer, because images are fetched as blobs before TreatmentView mounts. Content jumps a little when loading ends.
- The whole face card, including the thumbnail's baked label strip, tilts 1 degree on hover, as the spec says.
- The full suite was not re-run after T3's three follow-up fixes. T4 re-ran it: same result as before (1082, only the colab error).

T4 (new)
- The range input itself has no pointer-down handler. Pressing the slider thumb without moving it does not stop the hint until the value changes (the first move fires `input`, which does cancel). Pressing anywhere on the image area cancels at once. Not tried with a real mouse. Small; it matches the plan's wording ("pointer-down on the slider", "range input").
- Screenshots are small (584x410) because the pane scales a 1024x720 viewport down.

No real bug found in T4.

## 7. UNVERIFIED

- **Real macOS "Reduce motion".** AC-8 was simulated by stubbing `matchMedia` and flipping the CSS media rules. The real setting was never switched.
- **Live Mac appearance change.** "System" following a light/dark change was shown with the browser pane's color-scheme emulation, not by flipping the Mac setting.
- **First painted frame.** No wrong-theme flash was inferred from the script order and the loaded state; no frame-by-frame paint capture was done.
- **Locked slider skip.** Only a Node test (T3), because no UI path sets `locked`.
- **Real hand on the slider.** Hint cancel was shown with dispatched pointer and key events, not a real drag.
- **Screen reader.** Toggle names were read from the accessibility tree, not spoken by VoiceOver.
- **Look on a real display.** Colors, shadows and spacing were judged from small scaled screenshots, not on your screen. "Calm and finished" (story 1) is your call.
- **Contrast everywhere.** Contrast was measured for the safety texts and the main text roles, not for every text on every screen.
- **Mobile width.** T2's critic checked 375 px; T4 did not.

## 8. Run hygiene

- `git status --short` is the same before and after T4 except for this report. It shows only the T1-T3 source changes, `docs/ui-polish-plan.json`, and the new files `sim/tests/test_web_polish_static.py`, `web/src/ThemeToggle.jsx`, `web/src/sliderHint.js`, `web/src/theme.js`. No image, log, database, trace, saved source text or `.env`.
- Screenshots are under `sim/data/` (git-ignored).
- `SPEND.md` md5 before and after: `35fa3e618a797621407ad1c532e17d05` (unchanged). No paid call; the fake model client only. `.env` was not read.
- The throwaway backend and its fictional data root, accounts DB and logs live only in the session scratchpad. The backend (8765) and the `web-dev` server (5173) were stopped. Your saved theme `ui-theme=dark` was restored.

## 9. Your steps

1. Read this report and skim the screenshots in `sim/data/screens/ui-polish/` (start with the `T4_` files).
2. Turn on macOS System Settings > Accessibility > Display > Reduce motion. Open the app, send a chat message, switch tabs, open a face and a treatment. Nothing should move; you should see "답을 준비하고 있어요" while waiting and no slider glide. Turn it off again.
3. Set the toggle to "system" (monitor icon), then switch the Mac between Light and Dark in System Settings > Appearance. The app should follow at once without a reload.
4. Drag the slider during its first glide with a real mouse; it should stop and stay under your hand.
5. If all looks right, commit (after `git status`; screenshots must not appear).

## Orchestrator checks

Done by the orchestrator after T4, 2026-11-24.

- **Full suite:** `Ran 1082 tests in 328.555s` / `FAILED (errors=1, skipped=3)`. The one error is `test_colab_notebook.SummaryTest.test_t4_accepts_full_run_summary` (`P-01x9B already has a full run`). It comes from the LoRA run record that another session committed in `f143c62` during this run, so it now fails on `main` too. It does not touch any UI-polish file. It needs its own fix in the LoRA work, not here.
- **Baseline comparison:** before T1, 1072 tests OK (skipped=3). Now 1082: the 10 new tests in `test_web_polish_static.py`, plus that one error. No existing test file changed (`git status` shows no change under `sim/tests` except the new file).
- **Build:** `npm --prefix web run build` OK. `web/package.json`, `web/package-lock.json` and `SPEND.md` have no diff.
- **git status:** 27 modified files (the plan, `sim/strings.json`, `web/index.html` and 24 files in `web/src`) and 5 new ones (this report, the static test, `ThemeToggle.jsx`, `sliderHint.js`, `theme.js`). No image, log, database, trace or `.env`. The 104 screenshots are in `sim/data/screens/ui-polish/` (git-ignored).
- **Browser, own pass** (fictional backend, fake client, `web-dev`):
  - Login and chat in dark (your saved choice).
  - Sending a question: while pending, one `role=status` and 3 running infinite `typing-dot` animations. After the answer: 0 running animations, and the disclaimer had `animation-name: none` and opacity 1.
  - Toggle to light: buttons, input and cards settle to white with dark text; the disabled send button is grey.
  - Simulator: staggered face list, teal ring on the chosen face. On face 2 contouring (placeholder in this fictional data) the slider line went 50 -> 30.0 -> 70.0 -> 50 between 863 and 2338 ms and ended at exactly 50. Switching to the side view: 387 frames, all 50 (no replay). The caption, the placeholder badge and the disclaimer had `animation-name: none` and opacity 1.
  - Your saved theme was set back to dark. Both servers were stopped; ports 8765 and 5173 are free.
- **Nits seen by the orchestrator:**
  - When the theme is switched, buttons and the chat input fade their colours for about 150-200 ms (their hover/focus `motion-safe:transition` also covers colour). A screenshot taken in that moment shows them dark grey with faint text. It settles at once and is off under reduced motion. Safety texts are not affected (they have `transition: none`).
  - My first slider sample read min 50 / max 70; that was my probe starting late, not the app. A clean re-run gave the numbers above.

