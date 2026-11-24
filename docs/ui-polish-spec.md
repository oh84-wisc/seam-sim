# UI polish spec

Feature: a polish pass on the web app (login, signup, chat, simulator, account) so it looks modern and responds to the user, while staying calm and trustworthy. Decided with the owner in the `/grill-with-docs` session of 2026-11-24. The mood reference `docs/prototype/style-demo.html` gives only the general feel; none of its colors, layout, gradients, blobs or effects are reused.

## Problem Statement

The app works, but it looks flat and unfinished: plain slate grays, hard 1-px borders, no depth, and nothing moves or answers the user's hand. Buttons give no feedback on hover or click. A new chat message just appears. Tab content swaps with no motion. When the agent is thinking, the only sign is a static line of text. The app is dark only, so on a Mac set to light mode it feels out of place. For an app that asks people to trust its information, the owner wants it to feel finished, modern and alive. It must not become a showpiece or start to look like a clinic's before/after advert. Every safety text must stay as clear as it is today.

## Solution

One shared visual base, the **Calm clinic** look, used on every screen:

- **Colors.** Cool slate neutrals, one muted teal accent for buttons, the active tab, focus rings and the slider line. Amber is used only for safety texts (the crisis message keeps its own strong rose style). No other accent colors.
- **Depth.** Raised cards with soft shadows and rounded corners in place of hard borders, more breathing room, a tuned type scale on the system font stack (Apple SD Gothic Neo for Korean). No font files, no external URLs.
- **Light and dark.** The app first follows the Mac's light/dark setting. A small three-way toggle in the header (system / light / dark, shown as sun / moon / monitor symbols) lets the user override it. The choice is saved in the browser and used again after a reload. Choosing "system" clears the saved choice.
- **Lively motion, only on interaction.** New chat messages spring in. The active-tab marker slides. Tab content fades in. Face and treatment lists come in one after another (staggered). Face cards tilt slightly on hover. Buttons lift on hover and press down on click. Inputs get a soft focus ring. A typing-dots indicator and a loading shimmer appear only while something is loading. When nothing is loading and the user is not acting, the screen is still. There is no animated background.
- **One slider hint.** The first time an illustration loads after a page load, the compare-slider line glides smoothly 50 → 30 → 70 → 50 (about 1.5 s, eased) to show it can be dragged, then stays. It stops at once if the user grabs the slider or uses its keyboard control. It never plays again until the page is reloaded.
- **Safety texts never move.** Every safety text (see GLOSSARY) is at full strength from its first frame. It is never animated, faded, dimmed or slid in, even when the message or panel around it animates. It keeps a fixed, high-contrast style in both themes.
- **Reduced motion.** When the system asks for reduced motion, every animation and transition is off, the slider hint does not play, and typing dots and shimmer become a static label.

## User Stories

1. As a pre-consult adult, I want the app to look finished and calm, so that I trust the information it shows.
2. As a pre-consult adult, I want the app to open in light mode when my Mac is in light mode, so that it matches my other apps.
3. As a pre-consult adult, I want the app to open in dark mode when my Mac is in dark mode, so that it is easy on my eyes.
4. As a pre-consult adult, I want a toggle in the header to choose light or dark myself, so that I can read in the theme I like.
5. As a pre-consult adult, I want a "system" choice on the toggle, so that I can go back to following my Mac.
6. As a pre-consult adult, I want my theme choice kept after a reload, so that I do not have to switch again.
7. As a pre-consult adult, I want the theme toggle on the login and signup pages too, so that the app looks right before I sign in.
8. As a pre-consult adult, I want the correct theme from the very first frame, so that the screen does not flash the wrong colors on load.
9. As a pre-consult adult, I want the toggle to show which choice is active, so that I know what it is set to.
10. As a pre-consult adult using a screen reader, I want the toggle buttons to have spoken names, so that I can use them without seeing the symbols.
11. As a pre-consult adult, I want buttons to lift on hover and press down when I click, so that I can tell they respond.
12. As a pre-consult adult, I want text fields to show a soft teal ring when focused, so that I can see where I am typing.
13. As a keyboard user, I want a clearly visible focus ring on every control in both themes, so that I can move around without a mouse.
14. As a pre-consult adult, I want disabled buttons to look clearly disabled, so that I do not click them while a request is pending.
15. As a pre-consult adult, I want my sent message and the agent's answer to slide in smoothly, so that the chat feels alive.
16. As a pre-consult adult, I want typing dots while the agent is thinking, so that I know an answer is coming.
17. As a pre-consult adult, I want the dots to disappear when the answer arrives, so that the screen is still while I read.
18. As a pre-consult adult, I want the "참고용 정보이며 공식 의료 자문이 아닙니다" notice to stay fully visible at all times, never faded in or out, so that I always know this is not medical advice.
19. As a pre-consult adult, I want the handoff start and end notices to appear at full strength immediately, so that I clearly know when a consultation starts and ends.
20. As a pre-consult adult who may be in distress, I want the crisis message to appear instantly and at full contrast, so that I can read the help numbers right away.
21. As a pre-consult adult, I want citation panels and the handoff panel to open with a gentle motion, so that new content is easy to follow.
22. As a pre-consult adult, I want offer buttons (illustration offer, consult notes) to respond like the other buttons, so that the app feels consistent.
23. As a pre-consult adult, I want the tab marker to slide to the tab I chose, so that I see where I moved.
24. As a pre-consult adult, I want tab content to fade in when I switch tabs, so that the change feels smooth.
25. As a pre-consult adult, I want my chat transcript to stay exactly as it was when I come back from the simulator, so that motion never replays old messages or loses them.
26. As a pre-consult adult, I want sample faces to come in one after another when the list loads, so that the simulator feels alive.
27. As a pre-consult adult, I want a face card to tilt slightly when I hover it, so that I can see which one I am about to pick.
28. As a pre-consult adult, I want the chosen face, treatment and view to be clearly marked in teal, so that I know what I selected.
29. As a pre-consult adult, I want treatments to come in one after another when a face is picked, so that the new list is easy to scan.
30. As a pre-consult adult, I want a shimmer placeholder while an illustration loads, so that I know it is coming.
31. As a pre-consult adult, I want the slider line to glide once to show it can be dragged, so that I discover the before/after comparison.
32. As a pre-consult adult, I want the slider hint to stop as soon as I touch the slider, so that it never fights my hand.
33. As a pre-consult adult, I want the slider hint not to repeat on every treatment or view change, so that it does not feel like an advert.
34. As a pre-consult adult, I want the "AI-generated illustration, not a prediction" label to be fully visible from the first frame, so that I never mistake the image for a prediction.
35. As the owner, I want the "개발용 임시 예시" badge to stay fully visible and never move, so that a placeholder illustration is never mistaken for a tested one.
36. As a pre-consult adult on the safety path, I want the simulator's safety-path notice to appear instantly and at full contrast, never animated, so that the screen feels calm and supportive.
36a. As a pre-consult adult in a handoff, I want the placeholder clinician label to be fully visible and never move, so that I never mistake the stand-in for a real professional.
37. As a pre-consult adult who set "reduce motion" on my Mac, I want all animation off, so that the app does not make me uncomfortable.
38. As a pre-consult adult who set "reduce motion", I want the slider hint skipped, so that nothing moves by itself.
39. As a pre-consult adult who set "reduce motion", I want loading to show a still label in place of dots or shimmer, so that I still know something is happening.
40. As a pre-consult adult, I want the login and signup forms to use the same cards, inputs and buttons as the rest of the app, so that the app feels like one product.
41. As a pre-consult adult, I want the demo notice on signup to keep its clear amber style in both themes, so that I know the data is fictional.
42. As a pre-consult adult, I want the health-profile form to be easy to read in both themes, so that I can fill it in comfortably.
43. As a pre-consult adult, I want the account page and its saved consult notes to use the shared look, so that nothing looks old next to the new screens.
44. As a pre-consult adult, I want error and loading lines to be readable in both themes, so that I can understand what went wrong.
45. As a pre-consult adult, I want every text to meet normal reading contrast in both themes, so that I can read without straining.
46. As the owner, I want amber used only for safety texts, so that they always stand out from ordinary UI.
47. As the owner, I want no idle motion and no animated background, so that the app reads as calm and medical, not as a showpiece.
48. As the owner, I want no new npm package, external font or URL, so that the app stays local and the existing checks still pass.
49. As the owner, I want no Hangul anywhere in the web sources, comments included, so that the protected test still passes.
50. As the owner, I want all new visible text (toggle names) in the strings file in both languages, so that the text rules stay intact.
51. As the owner, I want screenshots of every screen in both themes saved for me, so that I can review the look without running the app.
52. As the owner, I want a written record that safety texts have no animation and pass contrast in both themes, so that I can trust the safety rule was checked, not assumed.
53. As the owner, I want the existing protected tests untouched and still passing, so that the polish breaks nothing.

## Implementation Decisions

- **Scope: three plan units, in this order.** (1) Theme base: color tokens for both themes, theme switching, the header toggle, shared card/button/input/focus styles, applied to every screen. (2) Motion system and chat/shell motion: the shared motion classes (all behind reduced-motion), button and input feedback, tab marker and tab fade, chat message entry, typing dots, panel open. (3) Simulator motion: staggered face/treatment lists, face-card hover tilt, illustration shimmer, the one-time slider hint; then the full screenshot and browser-check pass. Units 2 and 3 depend on unit 1.
- **Theme model.** Three choices: `system` (default), `light`, `dark`. `light` or `dark` is saved in the browser's localStorage. `system` removes the saved value. The choice is set as an attribute on the root element. The CSS decides the theme like this: an explicit attribute wins; with no attribute, the OS `prefers-color-scheme` setting decides. So "system" follows a live change of the Mac setting with no JavaScript listener. Tailwind's `dark:` variant is redefined to match this rule.
- **No wrong-theme flash.** The saved choice is read and applied at the very top of the entry module, before strings load and before the first render (plain code, no hook). The page's hard-coded dark background on `<body>` is replaced by the theme token. The `color-scheme` property follows the active theme, so built-in inputs (checkbox, range, scrollbars) match.
- **Toggle component.** A small three-button segmented control in the app header, visible on login, signup and the signed-in tabs. Symbols are inline SVG (no icon package). Each button has an accessible name and a pressed state. Labels come from new strings keys under a new `theme.` prefix (system, light, dark, and a group label), in both `ko` and `en`. When strings failed to load, the toggle is not shown (only the existing reload button).
- **Color tokens.** Neutrals are cool slate. The accent is muted teal (about teal-600 in light, teal-400 in dark). Amber is reserved for safety texts and the signup demo notice. The crisis message keeps its rose style. Error lines use a red that passes contrast in both themes. Tokens are CSS variables exposed to Tailwind, so components use token names rather than raw palette classes. That keeps both themes in one place.
- **Shared styles.** One shared set of class strings (or a small helper) for primary button, secondary button, card, input and focus ring, used by every screen. The existing shared primary-button export is kept and restyled, so imports do not change.
- **Typography.** System font stack led by `-apple-system`, `Apple SD Gothic Neo`, `system-ui`. A tighter scale and weights, comfortable Korean line height. No font files.
- **Motion system.** A small set of named animations defined once in the stylesheet (message enter, fade in, stagger item, shimmer, typing dots, press/lift transitions). Each is used only through Tailwind's `motion-safe:` variant. A global `prefers-reduced-motion: reduce` rule also sets animation and transition durations to near zero as a safety net. "Lively" means spring-like easing (a small overshoot curve) and short stagger delays (about 40-60 ms per item, capped so a long list finishes in under about 0.5 s). Durations stay roughly 150-400 ms. Only `transform` and `opacity` are animated on ordinary content; layout properties are not.
- **No idle motion.** Infinite animations (typing dots, shimmer) exist only while their loading state is on. They are removed from the page when it ends. No background animation anywhere.
- **Chat stays mounted.** The chat tab is hidden, not unmounted, on other tabs. Entry animation runs only when a message element is first created, so returning to the chat never replays it.
- **Safety-text marking.** Every rendered safety text carries one shared marker attribute (for example `data-safety-text`) on its outermost element: the disclaimer, the crisis message, the handoff start/end notices, the illustration label caption, the placeholder badge, the simulator's safety-path notice and the placeholder clinician label. Marked elements and their ancestors inside the animated message get no motion or opacity classes. A message that contains a safety text is not given the entry animation at all, so nothing animates around it either. Their style is fixed per theme and checked for at least 4.5:1 contrast.
- **Slider hint.** Started from the illustration image's load event (no hook). A module-level flag makes it run once per page load, even though the slider remounts per view. It moves the existing position state with `requestAnimationFrame` along 50 → 30 → 70 → 50 with ease-in-out, about 1.5 s total. Any pointer-down or keyboard/range input on the slider cancels it and keeps the user's position. Skipped when reduced motion is set (checked with `matchMedia` at that moment) and when the slider is locked. The illustration label is outside the moving part and never changes.
- **Face card tilt.** Small rotate and lift on hover, transform only, through `motion-safe:`. The image content and labels are never changed.
- **No new packages, no URLs.** Only React, Tailwind and plain CSS/JS. `package.json` and the lock file stay unchanged.
- **Comments in English only** inside the web sources (Hangul is not allowed there). Key code still gets simple comments.

## Testing Decisions

- **Good tests check what the owner and the user can observe**: the right text keys exist, safety texts are marked and never animated, motion is turned off under reduced-motion, the theme choice survives a reload. Exact class names, colors or durations are not checked unless they carry a rule (such as "no motion class on a safety text").
- **Seam 1: one new static test file** in `sim/tests` that reads the web sources from Python, like the existing static web tests (prior art: `test_web_static.py` and `test_web_agent_static.py`). It checks:
  - AC-1: every `theme.` key used in the sources exists in both `ko` and `en`.
  - AC-2: every component that renders a safety text (disclaimer, crisis message, handoff start/end notices, illustration label, placeholder badge, safety-path notice, placeholder clinician label) puts the safety-text marker on it.
  - AC-3: no element with the safety-text marker has an animation, transition, opacity or fade class.
  - AC-4: every animation class used in the sources is used only behind `motion-safe:`, and the stylesheet has a `prefers-reduced-motion: reduce` rule.
  - AC-5: no effect hook, no new npm package, no external URL, no Hangul (the existing protected tests keep covering these; the new file must not duplicate or weaken them).
  - AC-6: the stylesheet defines both a light and a dark set of the color tokens, and the `dark:` variant follows the explicit-choice-then-system rule.
- **Seam 2: agent browser check in the running app**, done by the worker and repeated by the critic, with results written into the feature report:
  - AC-7: in both light and dark, every `[data-safety-text]` element has computed `animation-name: none`, opacity 1 on itself and its ancestors from the first frame, and a text/background contrast of at least 4.5:1.
  - AC-8: with reduced motion emulated, no element has a running animation or a non-zero transition, the slider hint does not play, and loading shows a still label.
  - AC-9: with the toggle set to light, then dark, then system, a reload keeps the choice, and "system" follows the emulated OS color scheme.
  - AC-10: the slider hint plays once after the first illustration loads, stops when the slider is grabbed mid-hint, and does not play again on another treatment or view until reload.
  - AC-11: returning from the simulator to the chat does not replay entry animations or lose messages.
  - AC-12: when nothing is loading, there are no running infinite animations on the page.
  - AC-13: screenshots of login, signup (with demo notice and profile step), chat (disclaimer, a cited answer, an open handoff), simulator (face list, illustration with label, a placeholder badge if one exists) and account (with notes), each in light and dark, saved in a git-ignored folder and listed in the report.
- **Regression:** the full suite `.venv/bin/python -W ignore -m unittest discover -s sim/tests` passes with no existing test edited or deleted.

## Out of Scope

- A redesign of layout, navigation or screen flow; new screens or features.
- Any change to backend behavior, agent logic, strings wording, or the safety-path rules.
- Saving the theme per account on the server.
- Bundled font files, icon packages, animation libraries, a JS test runner.
- Animated or ambient backgrounds, parallax, glass blur effects, gradient text, or anything taken from the style demo.
- Any self-moving motion on illustrations other than the single slider hint, and any change to the illustration images or their baked label strip.
- Mobile-specific layouts beyond what the current responsive classes already do.

## Further Notes

- **Wait for the running eval.** The session "Orchestrator 3" is running the full eval and asked that nothing under `sim/` change meanwhile. This feature adds keys to `sim/strings.json` and a test file in `sim/tests`, so `/plan-workflow` may run now, but `/orchestrate-plan` must wait until that eval has finished.
- **Dark-only reversed.** The owner chose dark only on 2026-11-18 (noted in the stylesheet, not in an ADR). This spec replaces that with light + dark + system. No ADR was written, because the choice is easy to reverse.
- **Safety-text list extended (owner, 2026-11-24).** After the interview the owner added two more notices to the safety texts: the simulator's safety-path notice and the placeholder clinician label in the handoff panel. The glossary entry "Safety text" lists all seven, and AC-2, AC-3 and AC-7 cover all seven.
- **Uncertain until checked in the browser:** the exact teal and amber shades that reach 4.5:1 in both themes. The worker picks them, and AC-7 proves them.
- Screenshots are images and stay git-ignored; never commit them.
