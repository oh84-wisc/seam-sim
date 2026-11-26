# Face builder - spec

Decided with the owner on 2026-11-26 in a `/grill-with-docs` session. Glossary terms: **Face builder**, **Built face**, **Trait pick**, **Candidate**, **Face check**, **Auto-checked illustration**, **Face trait**, **Fit**, **Face prompt**, **Chosen method**, **Safety text**, **Safety path**. Decision records: ADR 0015 (auto-checked illustrations on built faces, narrows ADR 0001) and ADR 0016 (code-filled prompts, GPT Image 2.5, an agent that judges and retries). Related: ADR 0002 (face input), ADR 0006 (two views), ADR 0012 (hand-written agent turn), ADR 0014 (comparison modes).

## Problem Statement

A pre-consult adult can only see illustrations on three sample faces. None may look like them: a man in his 50s, a woman in her 60s, or someone with double eyelids and a high nose bridge sees a face that is not theirs, and some treatments show as unavailable on every face that is close to them. They cannot choose the traits of the face they look at. Uploading their own photo is not offered (privacy, licences, untested), and many would not want to anyway.

## Solution

A start pop-up on the simulator tab lets the user build a face from trait picks: gender, age band (20s to 70+), hairstyle, body build, eyelid, nose, jaw, skin and lips, with room for more face traits later. Code turns the picks into a short, loose face prompt from owner-approved phrases. OpenAI GPT Image 2.5 makes a front image and then edits it into a 90-degree profile. An agent (Claude Haiku 5.5 with vision, in a hand-written loop) checks every image, picks the next step (retry with a fix line, remake the profile, drop, show) and stops within a fixed budget. Up to three candidates (front and profile pairs) are shown; the user picks one, and it is saved to their account as their built face. The simulator then makes illustrations for every treatment that fits it, one at a time in the background, with each visible change's chosen method. An illustration is shown only when the agent's automatic check passes, with an extra "auto-checked, not rated" badge on top of the usual label.

## User Stories

### Starting
1. As a pre-consult adult opening the simulator tab for the first time, I want a pop-up offering 샘플 얼굴로 보기 or 얼굴 만들기, so that I can choose to build a face or go straight to the sample faces.
2. As a pre-consult adult, I want to close the pop-up and use the sample faces, so that building a face is never required.
3. As a pre-consult adult, I want the pop-up not to come back once I have answered it in this session, so that it does not get in my way.
4. As a pre-consult adult, I want a 얼굴 만들기 button in the face picker, so that I can open the builder later.
5. As a pre-consult adult on the safety path, I want no builder pop-up, no builder button and no built face, so that the safety-path rules hold everywhere.
6. As a pre-consult adult whose session switches to the safety path while a build or an illustration is running, I want the builder and its pictures hidden at once, so that nothing appears afterwards.

### Picking traits
7. As a pre-consult adult, I want to pick gender (여성 / 남성), so that the face matches what I have in mind.
8. As a pre-consult adult, I want to pick an age band (20대, 30대, 40대, 50대, 60대, 70대 이상), so that the face is about the age I want.
9. As a pre-consult adult, I want to pick a hairstyle from a list, so that the face looks the way I choose.
10. As a pre-consult adult, I want to pick a body build (마른 편, 보통, 통통한 편, 근육질), so that the photo shows the build I choose.
11. As a pre-consult adult, I want to pick the eyelid, nose, jaw, skin and lips, each from a short list with an icon or a small example picture and a neutral name, so that I know what each choice means.
12. As a pre-consult adult, I want values beyond the five starting traits (e.g. 매부리코, a slight natural asymmetry), so that I can describe more kinds of faces.
13. As a pre-consult adult, I want every trait to start on a default value, so that I can build a face with only the picks I care about.
14. As a pre-consult adult, I want a short note when I pick a value that may spoil some illustrations (e.g. bangs over the forehead, hair over the jaw), so that I know before I build.
15. As a pre-consult adult, I want no trait name or note to call any value a flaw, a problem or something to fix, so that the builder does not judge faces.
16. As a pre-consult adult, I want to see, before building, which treatments will be shown on a face with these picks and which will not (with the neutral reason), so that I know what to expect.
17. As a pre-consult adult, I want to see how many builds I have left today, so that I am not surprised by the limit.

### Building
18. As a pre-consult adult, I want to press 만들기 and see progress (e.g. "얼굴을 만들고 확인하는 중" with how many candidates are ready), so that I know the app is working.
19. As a pre-consult adult, I want the build to stop by itself, so that I never wait without an end.
20. As a pre-consult adult, I want to cancel a running build, so that I can change my picks.
21. As a pre-consult adult, I want up to three candidates, each shown as a front and a profile image side by side, so that I can choose from full pairs.
22. As a pre-consult adult, I want every candidate to carry the "AI-generated" label, so that I never mistake it for a real person.
23. As a pre-consult adult, I want only candidates that passed the face check shown, so that I never pick a broken face.
24. As a pre-consult adult, I want a neutral message and a suggestion to change a pick when no candidate passed, so that I know what to do next.
25. As a pre-consult adult, I want fewer than three candidates shown when the budget ran out, so that I still get what passed.
26. As a pre-consult adult who reached today's build limit, I want a neutral message saying when I can build again, so that I understand why the button is off.
27. As a pre-consult adult, when the project's image budget is used up, I want a neutral message that the builder is not available now, so that the app does not fail silently.

### Picking a candidate and the built face
28. As a pre-consult adult, I want to pick one candidate, so that it becomes my built face.
29. As a pre-consult adult, I want the unpicked candidates deleted when I pick, so that nothing I did not choose is kept.
30. As a pre-consult adult, I want my built face saved to my account, so that I can come back to it without building again.
31. As a pre-consult adult, I want my built face shown in the face picker next to the sample faces, with a name like 내가 만든 얼굴, so that I can switch between them.
32. As a pre-consult adult, I want one button that deletes my built face and its illustrations, so that I can remove it at any time.
33. As a pre-consult adult who already has a built face, I want a confirmation before a new pick replaces it, so that I don't lose it by accident.
34. As a pre-consult adult, I want my built face to keep the traits I picked as its face traits, so that fit works on it as on sample faces.

### Illustrations on a built face
35. As a pre-consult adult, I want the simulator to start making illustrations for every fitting treatment as soon as I pick a candidate, so that most are ready when I look.
36. As a pre-consult adult, I want to keep chatting or browsing while illustrations are made, so that I don't have to wait on one screen.
37. As a pre-consult adult, I want each treatment on my built face to show its state (만드는 중, 준비됨, 이 얼굴에서는 보여 드릴 수 없어요), so that I know what is happening.
38. As a pre-consult adult, I want the treatment I open to be made next, so that I wait less for the one I care about.
39. As a pre-consult adult, I want a treatment that is being made to show a waiting state with a rough time (about 5 minutes), not an empty box, so that I know it is coming.
40. As a pre-consult adult, I want a ready illustration to appear in the comparison box with the comparison modes and the view switcher, as on sample faces, so that it works the same way.
41. As a pre-consult adult, I want an auto-checked illustration to carry both the "AI-generated illustration, not a prediction" label and an "auto-checked, not rated" badge, at full strength in every comparison mode, so that I know it was never reviewed by a person.
42. As a pre-consult adult, I want an illustration that failed the automatic check twice never to be shown, and that treatment marked unavailable on this face with a neutral reason, so that I never see a broken picture.
43. As a pre-consult adult, I want treatments that do not fit my built face shown as unavailable with the usual neutral reason, so that it works as on sample faces.
44. As a pre-consult adult, I want a treatment whose visible change has no chosen method shown as unavailable on built faces, so that only proven methods are used.
45. As a pre-consult adult, I want the region named in the "areas where people commonly ask about this procedure" wording on built faces too, so that the wording never says I need anything.
46. As a pre-consult adult who came from an illustration offer in the chat, I want the offered treatment opened on the face I am currently using, with its state if it is not ready, so that the offer flow still works.
47. As a pre-consult adult who signs out and back in, I want my built face's ready illustrations kept and unfinished ones to continue, so that I don't lose work.

### Owner
48. As the owner, I want every face prompt built only from approved phrases, scenes and fix lines kept in one config file, so that I can read and approve every word.
49. As the owner, I want the same picks and the same scene to give the same prompt, so that prompts can be tested.
50. As the owner, I want every image call, judge call and agent decision logged locally (git-ignored), so that I can explain each build and compute the eval numbers.
51. As the owner, I want the OpenAI spending capped at USD 20 by a local usage log, so that no call is made once the cap is reached.
52. As the owner, I want each account limited to 5 builds a day, so that one user cannot use up the budget.
53. As the owner, I want the Haiku judge calls counted toward the existing USD 30 Haiku cap, so that there is one Haiku budget.
54. As the owner, I want a one-build live smoke test that runs only when I start it, so that I see real GPT Image 2.5 output before the full eval.
55. As the owner, I want an eval command that runs about 10 fixed trait-pick mixes, so that I get check pass rates, candidates per build, images, cost and time per build.
56. As the owner, I want a marking page where I mark each eval candidate's picks as visible or not without seeing the judge's answer, and blind-rate the eval's auto-checked illustrations, so that judge-owner agreement can be reported.
57. As the owner, I want the eval report to show judge-owner agreement for traits and for illustrations, so that I can present how far the judge can be trusted.
58. As the owner, I want nothing in normal use or the demo to wait for my marking, so that the builder runs on its own.
59. As the owner, I want all new visible text in the strings file in Korean and English (Korean as a draft for me to read), so that the wording stays editable.
60. As the owner, I want screenshots of the pop-up, the trait picker with a warning note, a running build, the candidates, a built face in the picker, each treatment state and an auto-checked illustration with its badge, in light and dark, so that I can check the result without running it.

## Implementation Decisions

### Trait picks and fit
- **Pick table (config, owner-approved).** One config file lists every trait and its values. Each value has: an id, a strings key for its Korean/English name, an optional icon/example-picture key, the front phrase, the profile phrase ("same ..." form), an optional warning key, and its effect on fit: either a face-trait value (`eyelid`, `nose_bridge`, `jaw`, `skin`, `lips`, the same names and values as the face registry) or "no fit effect". Example: 매부리코 sets `nose_bridge` to `high`, so P-06 does not fit, with the usual neutral reason. Values are DRAFT until the owner approves the table; the live smoke test needs the approved table.
- **Draft values** (the worker writes the phrases; the owner approves):
  - gender: woman, man;
  - age band: 20s, 30s, 40s, 50s, 60s, 70s or older;
  - hairstyle: short, tied back, long and loose, buzz cut, bangs (warning), long hair over the jaw (warning);
  - body build: slim, average, full, muscular;
  - eyelid: monolid, double;
  - nose: low and flat, high and straight, aquiline (high);
  - jaw: broad and square, slim V-shaped;
  - skin: lines and pores, smooth;
  - lips: thin, full;
  - face shape: even (default), slight natural asymmetry (no fit effect).
- **Fit is unchanged.** A built face carries `traits` in the same shape as a registry face, with `confirmed: true` for every trait set by a pick (the user chose it and the face check confirmed it). The existing fit module decides fit for built faces with no change. Before building, the pop-up shows the fit that the picks would give.
- **Defaults:** each trait has one default value, marked in the table.

### Face prompt (code, no LLM)
- **Front:** the training-face front prompt (`docs/training-face-prompts.md`), with `{PERSON}` built from gender, age band and body build, `{SCENE}` from an approved list of everyday scenes, and the face-trait and hair phrases joined in a fixed order (eyelid, nose, jaw, skin, lips, other face traits, hair) as in `docs/sample-face-prompts-v2.md`. One added framing phrase ("upper-body photo") lets the body build show; it is part of the owner-approved table, not free text.
- **Profile:** the training-face profile prompt, with the same phrases in "same ..." form, sent with the passing front image to the GPT Image 2.5 edit call.
- **Scenes:** each candidate in a build gets a different scene, chosen with a seed saved in the build log, so a build can be repeated.
- **Fix lines:** an approved list keyed by failure (e.g. not turned to 90 degrees, facing the wrong way, a trait wrong, looks like a different person, more than one face, face too small). A retry appends one fix line. The agent chooses which fix line; it never writes prompt text.
- **Banned words:** the table, the scenes and the fix lines contain no surgery or procedure names and none of the judging words (need, flaw, problem, ideal, 필요, 추천, 적합, 결점, 문제). A test checks this.

### Image generator
- **OpenAI GPT Image 2.5 at medium quality, square 1024**, through one small image client with two calls (generate, edit). It has a real transport (the OpenAI SDK or plain HTTPS, the worker's choice; key from `.env`) and a fake transport for tests that returns fixed PNGs and fixed usage, as the chat agent's fake client does.
- **Image usage log and cap:** every call writes one line (time, call kind, tokens, estimated USD from the rates in config) to its own local, git-ignored usage file. The client refuses to call once the logged total reaches the cap (USD 20). Rates in config are marked to re-check on OpenAI's page.
- **No user data** in any prompt: only approved phrases. The account id never goes to OpenAI.

### The build agent (hand-written loop)
- **One build** is a plain loop over `messages.create` (ADR 0012 style, Claude Haiku 5.5 with vision, the existing model client and its cap). The model gets the picks, the budget left and the latest tool result (with the image and the landmark result), and calls one tool at a time:
  - `generate_front(candidate, fix_line_id?)`
  - `make_profile(candidate, fix_line_id?)`
  - `report_check(candidate, view, verdicts)`: one verdict per face-check item and per trait pick (visible yes/no, with a short reason)
  - `drop_candidate(candidate, reason_id)`
  - `accept_candidate(candidate)`
  - `finish()`
- **Code enforces the rules, not the model:**
  - at most 12 images per build;
  - at most 2 retries per image (front or profile) of a candidate;
  - aim for 3 accepted candidates and stop at 3 or when the budget is out;
  - `accept_candidate` is refused unless both views have a passing check report and code-side landmarks found in both views (the frontal or profile view check from the existing face-input checks);
  - a cap on model turns per build;
  - a tool call over budget returns a refusal the model sees.
- **Face check (per image):** exactly one face (detector count), landmarks found and the view check passed (code), plus the agent's verdicts: an adult look, every trait pick visible, and for the profile a true 90-degree view facing the right edge, of the same person with the same traits. Body build and hair are checked only where they can be seen in the frame.
- **Background run:** a build runs in a background thread of the local server, one build at a time per account. The web app polls the build status with a timer held in a plain module (like the blink timer), never an effect hook. Cancel stops the loop after the current call.
- **Build log:** picks, prompts, scenes and seed, every tool call and result, every verdict, images used, cost and time. Local and git-ignored, kept with the built face, or with the eval run.
- **Face input:** an accepted candidate's front and profile go through the existing face-input step (ADR 0002) under a built-face id, so the simulator sees the same face input form as for sample faces.

### Built face storage
- **One built face per account**, stored under the git-ignored data folder: both views, the face inputs, the picks and traits, the build log, the illustrations and their check results. The account database holds a pointer and timestamps. Delete removes all of it. A new pick replaces the old built face after a confirmation.
- **Unpicked candidates** are deleted when the user picks, cancels, or leaves the builder; a build left without a pick is cleaned up when the next build starts or the server starts.
- **Daily limit:** 5 started builds per account per local calendar day, counted from the build logs.

### Illustrations on a built face (ADR 0015)
- **Queue:** after a pick, one job per fitting treatment whose visible change has a chosen method, run one at a time through the existing worker client with the chosen cell's frozen settings (edit prompts, seed rule, LoRA and strength), both views. Opening a treatment moves its job to the front. The queue state is saved with the built face, and unfinished jobs restart on server start.
- **Auto-check:** after both views are made, one Haiku vision call gets the original and the illustration for each view and answers the four ADR 0001 conditions as structured yes/no with short reasons. Code also checks that landmarks are found on each output. All yes means shown; otherwise one retry with a new seed; a second fail marks the treatment unavailable on this face with a neutral reason key. Each result is logged.
- **States per treatment** (API keys, no sentences): `making`, `ready`, `failed_check`, plus the existing `does_not_fit` and a `no_chosen_method` state.
- **Never shown:** an illustration that failed the check, any built-face image on the safety path, any placeholder illustration on a built face.

### API
- **Builder routes** (signed-in only, refused on the safety path like the existing simulator refusals):
  - the pick table for the UI (ids, string keys, warnings, defaults, and the fit each value gives);
  - start a build from picks (refused at the daily limit or the cap, with an error key);
  - build status (running, done, cancelled, failed; candidates ready; images used);
  - candidate images (front, profile), served only to the account that owns the build;
  - cancel;
  - pick a candidate;
  - delete the built face.
- **/api/sim:** the face list includes the account's built face, with its kind (`built`), next to the sample faces; other accounts never see it. Its treatments response gives each treatment's state, and for a ready one the same `original` / `illustration` links per view as ADR 0014, plus the badge key. Images are served only to the owner account.
- **Strings:** new keys under a `builder.` prefix (pop-up, trait names and values, warnings, progress, empty and limit messages, the replace and delete confirmations, treatment states), and the badge under the label keys (Korean draft: "자동 확인만 거친 예시 그림 (사람이 검토하지 않음)"). All in `ko` and `en`. The badge is a safety text: marked like the others, full strength, no motion.

### Web app
- **Pop-up** on the first simulator-tab open in a session, two buttons, closable; then the face picker's 얼굴 만들기 button.
- **Builder view:** trait groups with icons or example pictures where available (text labels are enough for this feature), the warning note under a risky value, the fit preview, builds left today, 만들기, progress and cancel, then the candidates as front and profile pairs with the AI-generated label, and a pick button on each.
- **Built face in the simulator:** a picker entry, treatment states, a waiting state with a rough time, the comparison box (ADR 0014) for ready illustrations, the label caption plus the auto-checked badge, and a delete button with a confirmation.
- React state and plain modules only, no effect hooks, no new npm packages, no Hangul or URLs in code (existing static tests).

### Eval and owner marking
- **Eval command:** runs the fixed list of about 10 trait-pick mixes (in config, fictional, covering every value at least once), one build each, picks the first candidate, and runs its illustration queue. Report: first-try and after-retry face-check pass rates, builds with at least one candidate, candidates per build, images, USD and minutes per build, and illustration auto-check pass rates.
- **Marking page** on the review side (owner only, like the review viewer): for each eval candidate, each pick as visible yes/no, with the judge's verdict hidden; then a blind yes/no/not sure rating of each eval auto-checked illustration under ADR 0001's rule. The report gives judge-owner agreement for traits and for illustrations (not sure counted on its own).
- **Live runs need the owner:** the smoke build and the eval are separate commands that refuse to run without an explicit flag, and nothing in the test suite calls the real OpenAI or Anthropic API.

## Testing Decisions

- **Good tests check what a user or the owner can observe**: which prompts go out, which candidates come back, which API responses and images exist for whom, which strings exist, and how the running app behaves. They use fake image, fake Haiku and fake landmark-detector transports, so no test makes a paid call. Internal helper names are not pinned.
- **Seam 1: the build loop** (prior art: `test_agent_turn.py`, `test_agent_turn_fixes.py` with the fake client; `test_face_input_views.py` for the view check).
  - AC-1: for a fixed set of picks and scene seed, the front and profile prompts equal the approved template filled with the table's phrases, in the fixed order; a retry appends exactly one approved fix line.
  - AC-2: the pick table, scenes and fix lines contain no banned word, and every value has both phrases, a strings key in `ko` and `en`, and a valid fit effect.
  - AC-3: with a fake judge that passes everything, a build returns 3 candidates using 6 images.
  - AC-4: with fakes that fail, a build never uses more than 12 images or more than 2 retries per image, and stops at 3 accepted candidates or when the budget is out; when nothing passes it returns no candidates and the "none passed" result.
  - AC-5: `accept_candidate` is refused when a view's landmarks were not found or a check report is missing or failing, even if the model calls it.
  - AC-6: an image with two faces, or a profile facing left, fails the face check in code.
  - AC-7: the turn cap stops a model that never calls `finish`.
  - AC-8: the image client refuses to call once the image usage log reaches the cap, and the build returns the "budget reached" result; Haiku calls count toward the existing Haiku cap.
  - AC-9: the build log records the picks, prompts, scene seed, every tool call, every verdict, images used, cost and time.
- **Seam 2: the HTTP API** with the local server harness (prior art: `test_backend_v2.py`, `test_comparison_modes_backend.py`, `test_agent_auth.py`, `test_agent_safety_path.py`).
  - AC-10: the builder routes need a signed-in account and refuse on the safety path; a running build stops showing anything once the session switches to the safety path.
  - AC-11: the sixth build of a day for one account is refused with the limit key; another account can still build.
  - AC-12: candidate images, the built face and its illustrations are served only to the owning account; another account gets 404 and does not see the built face in its face list.
  - AC-13: picking a candidate saves the built face, deletes the unpicked ones, adds a `built` entry to that account's face list, and gives traits that the existing fit module reads (e.g. 매부리코 gives P-06 `does_not_fit` with the usual reason key).
  - AC-14: after a pick, every fitting treatment with a chosen method is queued; opening one moves it to the front; states go `making` to `ready` or `failed_check`; a visible change with no chosen method shows `no_chosen_method`.
  - AC-15: with a fake judge failing once, the illustration is retried once with a new seed; failing twice gives `failed_check` and no illustration link; a failed illustration's image route returns 404.
  - AC-16: a ready illustration lists exactly `original` and `illustration` per view (ADR 0014) and the auto-checked badge key.
  - AC-17: delete removes the built face, its files and its illustrations, and the face list no longer lists it; replacing asks for confirmation (an explicit flag) and then replaces.
  - AC-18: unfinished queue jobs restart after a server restart; ready illustrations stay.
  - AC-19: sample-face responses are unchanged: the existing `/api/sim` tests pass as they are.
- **Seam 3: static web tests plus the agent's browser check** (prior art: `test_web_polish_static.py`, `test_web_compare_static.py`; the comparison-modes browser checks).
  - AC-20: every `builder.` key and the badge key used in the web sources exist in `ko` and `en`; no new string has a banned word; the badge carries the safety-text marker; no effect hook; the build-status timer has an exported stop function called when the builder closes, the tab is left, or the safety path switches on.
  - AC-21 (browser, with the fake transports): the pop-up shows on the first simulator-tab open and not again in the session; the 얼굴 만들기 button opens the builder; a risky value shows its note; the fit preview matches the picks; a build shows progress and three candidate pairs with the label; picking adds 내가 만든 얼굴 to the picker; treatment states and the waiting state show; a ready illustration shows in each comparison mode with the label and the badge at computed opacity 1 and `animation-name: none`; the safety path hides the pop-up, the button and the built face.
  - AC-22: screenshots of every state listed in user story 60, in light and dark and at a narrow width, saved in a git-ignored folder and listed in the report.
- **Seam 4: live runs, owner-started only.**
  - AC-23: the smoke-build command refuses without its explicit flag and is never run by a test. Run once with the owner's OK after the pick table is approved: one build, at most 12 images (about USD 0.5); its log, images and cost go in the report.
  - AC-24: the eval command and the marking page produce the report numbers listed under "Eval and owner marking"; the marking page hides the judge's verdicts until marking is saved.
- **Existing tests:** none is edited or deleted. If one has to change, the worker stops and asks the owner. **Regression:** the full suite `.venv/bin/python -W ignore -m unittest discover -s sim/tests` passes.

## Out of Scope

- Own-photo upload, and any use of the instructor's photo (feature 3, `docs/open-questions.md`).
- Owner rating of built-face illustrations in normal use; built faces never enter the final round, the pass line or the chosen-method choice.
- New visible changes or treatments; the pick table only leaves room for them.
- Placeholder illustrations on built faces.
- More than one built face per account, or sharing built faces between accounts.
- Real icons or example pictures for every value (text labels are enough; pictures may come later).
- Other image providers, local generation for the builder, or high quality mode.
- An automatic check that a built face does not resemble a real person.
- Changes to the sample faces, their ratings, edit prompts, methods, comparison modes, the chat agent's answers, or the safety-path rules.

## Further Notes

- **Cost (owner-approved 2026-11-26):** OpenAI GPT Image 2.5, cap USD 20, about USD 0.5 per build at most (third-party prices; re-check on OpenAI's page when the key is made). A new `SPEND.md` line is added before the first live call. The owner makes the OpenAI key and puts it in `.env`; a worker never handles the key value.
- **UNVERIFIED until the smoke test:** how well GPT Image 2.5 follows the trait phrases through the API, whether the edit call turns the head a full 90 degrees with the clinical lateral wording as ChatGPT did, and whether the profile keeps the same person. Also how well Haiku 5.5 judges traits and illustration conditions from images; the eval measures it.
- **Time on the Mac:** about 140 s per view with the chosen methods, so about 5 minutes per treatment (up to 10 with the retry) and 25-50 minutes for all fitting treatments of one built face. For the 4-minute presentation, a built face made beforehand can be shown alongside a live build.
- **Deprecations:** gpt-image-1.5 and mini retire on 2026-12-01 (third-party tracker), so only 2.5 is used.
- **Face fullness** from the first idea is covered by body build; it can become its own trait later through the pick table.
- **Korean wording is a draft** for the owner to read, as with earlier strings.
- **Unrelated working-tree changes** (comparison-modes work in `sim/simulator/backend.py`, `web/src/*`, some tests) were in progress in another session at spec time; this feature builds on ADR 0014 being done and must not commit those changes.
