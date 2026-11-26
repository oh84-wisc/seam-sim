# Face builder - report

Feature: face builder (spec `docs/face-builder-spec.md`, plan `docs/face-builder-plan.json`, ADR 0015 and 0016, read with ADR 0017 and 0018 as amended 2026-11-26).
Written by unit T12 on 2026-11-27. Nothing is committed.

## Summary

- T1 to T11 all passed their critic. T3 and T10 failed once and passed after a fix. The run paused after T8 for the real-faces and rename work (commit 3f1fa23).
- T12 walked the whole flow once in the built-in browser on fakes (fresh temp data root, never `sim/data`). Everything in the flow worked. Two small web issues were found (see "Bugs found in T12"); both were fixed by the orchestrator's follow-up to T9/T10 and pinned by static tests.
- No live call was made. Both configs are still DRAFT. The live smoke build (AC-23 live half) and the live eval numbers (AC-24 live half) are **pending owner**.
- Full suite (orchestrator, once at the end, owner rule 2026-11-27): Ran 1689, 1688 OK, skipped 3, 1 failure = the known `test_face_input.ZzSideEffectsTest.test_nothing_written_in_repo` side-effect flake (the orchestrator edited this report while the suite ran); `test_face_input.py` alone: Ran 31, OK. No other failure. `npm --prefix web run build` OK after the bug fixes.

## Checks run in T12

| Check | Result |
|---|---|
| `npm --prefix web run build` | OK (53 modules, built in 89 ms) |
| `unittest discover -s sim/tests -p "test_builder_*.py"` | Ran 248, OK |
| `unittest discover -s sim/tests -p "test_imagegen_*.py"` | Ran 35, OK |
| `unittest discover -s sim/tests -p "test_web_*static.py"` | Ran 112, OK |
| `unittest discover -s sim/tests -p "test_rename_static.py"` | Ran 8, OK |
| Full suite `.venv/bin/python -W ignore -m unittest discover -s sim/tests` | Ran 1689, 1688 OK, skipped 3, 1 failure = the known `test_face_input.ZzSideEffectsTest.test_nothing_written_in_repo` side-effect flake (the orchestrator edited this report while the suite ran); `test_face_input.py` alone: Ran 31, OK. No other failure. `npm --prefix web run build` OK after the bug fixes. |
| `git diff --stat sim/tests` | empty: no existing test edited or deleted (new test files are untracked only) |
| No live call | `sim/data/builder/` does not exist (no image usage log); `SPEND.md` unchanged (md5 cb945355...; `git diff SPEND.md` empty) |
| Screenshots ignored | `git check-ignore -v` -> `.gitignore:25:sim/data/` |
| `builder eval --dry-run --data-root <temp>` | 10 builds, 7 with a candidate, face check pass 0.61 first try / 0.87 after retry, illustration check 0.47 / 0.67 (fake numbers) |

## Browser walk on fakes (T12)

Set-up: `launch_fakes.py` from T10 (fake image, fake Haiku, fake detector, fake method, fake chat; `FAIL_VC="Lips fuller"` so lip filler fails its check), fresh temp root copied from the T10 temp root without `agent/` and `builder/`, port 8791, fake delay 3 s. A second temp root (port 8792) had every P-07 cell marked dropped (and unfrozen) to show a live `no_chosen_method` state. The marking page ran on a third temp root after `builder eval --dry-run` (port 8793, `--review`). All three servers were stopped at the end.

What I did and saw:

1. Signed up a fictional test account in the UI, skipped the health profile, opened the AI 예시 그림 tab. The start pop-up showed. Reload before answering: it showed again. After 닫기 and leaving and reopening the tab: not shown. (US 1-3, AC-21.)
2. Opened the builder from the pop-up. Picked 이마를 덮는 앞머리: the warning note showed under it. Picked 매부리코: the fit preview changed 코 성형 to "이 얼굴에서는 볼 수 없어요" with the neutral reason. 오늘 남은 만들기: 5번. (US 11, 13, 14, 16, 17.)
3. Pressed 만들기: progress line "얼굴을 만들고 확인하는 중 (준비된 후보 0개)" and images 1/12; builds left went to 4. After about 10 s, three candidates, each a front and a profile (6 images, all 1024 px, served by `/api/builder/build/candidates/<n>/<view>`), each with the AI-generated label. (US 18, 19, 21, 22.)
4. Picked candidate 1. The builder closed, 내가 만든 얼굴 appeared in the picker, and `builder/candidates/` was empty on disk (unpicked deleted). (US 28-31.)
5. Opened the built face: 쌍꺼풀 수술 준비됨, 입술 필러 만드는 중, 코 성형 볼 수 없음 (does_not_fit), 안면윤곽 and 울쎄라·써마지 만드는 중. Opening 울쎄라·써마지 showed "예시 그림을 만들고 있어요 / 보통 5분쯤 걸려요" and the "areas where people commonly ask" line. It turned ready by itself (poll). Lip filler ended as 볼 수 없음 (failed_check, fake judge failed twice). (US 35-39, 42, 43, 45.)
6. Ready illustration: in 나눠 보기, 겹쳐 보기 and 번갈아 보기 the label "AI가 생성한 예시 이미지이며, 결과를 예측하지 않습니다" and the badge "자동 확인만 거친 예시 그림 (사람이 검토하지 않음)" both had computed opacity 1 (whole parent chain) and `animation-name: none`. (US 40, 41, AC-21.)
7. 만든 얼굴 지우기 -> confirmation -> 지우기: the card left the picker, "만든 얼굴을 지웠어요" showed, and the account folder under `builder/accounts/` was gone. (US 32.)
8. Built a second face, picked it, then sent "DISTRESS fictional test message" in the chat (fake safety check). Back on the simulator tab: no 얼굴 만들기 button, no built face, no upload card, no pop-up, no built-face images. `/api/builder/table` returned 403; `/api/sim/faces` listed only face-02/05/06. The queue file did not change over 12 s after the switch (queue stopped). (US 5, 6, AC-10, AC-21.)
9. Second root: a fresh UI sign-up showed the pop-up on the first open again; 안면윤곽 on the built face showed "만든 얼굴에서 이 변화를 보여 줄 예시 그림 방법이 아직 없어요" (no_chosen_method), live, not a page stub. (US 44.)
10. Marking page (dry-run eval): judge column shows "저장한 뒤에 보임" before marking; the illustration tab shows original and illustration per view with no method or check result; no horizontal scroll at 375 px. (US 56, AC-24.)

### T10 critic nit: pop-up after sign-up

- A normal UI sign-up shows the pop-up on the first tab open (checked twice, on two servers), and after a reload too.
- I reproduced the critic's case: in a browser tab where an earlier account had already answered the pop-up, a sign-up through the API (`fetch('/api/auth/signup')`) and a reload gave **no** pop-up. `sessionStorage["simsim.builder_popup_seen"]` was still "1" from the earlier account.
- Cause (code read): the seen flag is cleared only on UI logout (`web/src/App.jsx:161`) and on a 401 (`web/src/App.jsx:54`), not on a successful sign-up or login. So any way of switching accounts without those two paths keeps the old flag (same as the T9 nit "flag survives a silent session expiry"). Suggested fix for the owning unit (T9): also call `clearPopupSeen()` when sign-up or login succeeds. Low impact for the demo.

## Bugs found in T12 (fixed after T12 by the T10 worker; static tests in test_web_built_face_static `StaleNoteAndPopupFlagTest`; not re-walked live)

1. **Stale "deleted" note after a new pick** (owner: T10, `web/src/SimulatorTab.jsx`). Repro: delete the built face (note "만든 얼굴을 지웠어요" shows), open 얼굴 만들기 from the picker, build, pick. Both "만든 얼굴을 지웠어요" and "만든 얼굴을 저장했어요" show. `openBuilder()` (`SimulatorTab.jsx:273`) and `builderPickedFace()` (`SimulatorTab.jsx:313`) do not reset `deleteNote`; the note renders at `SimulatorTab.jsx:806`. Fixed: `setDeleteNote(null)` in `openBuilder()` and `builderPickedFace()`. Cosmetic.
2. **Pop-up seen flag not cleared on sign-up/login** (owner: T9, `web/src/App.jsx:54`, `:161`, `web/src/BuilderPopup.jsx:27`). See above. Fixed: `clearPopupSeen()` also runs in `enterApp()` (login and sign-up done) and `onSignedUp()`. A reload with a live session does not go through `enterApp` (it uses `initialAccount`), so "once per session" still holds. Minor.

Not a bug, but seen: with a broken `cells.json` (my own test edit), `/api/sim/faces/<id>` returned 500 `error.E_CONFIG`, and the simulator tab then hid the builder button, the pop-up and the upload card with no message. This is the designed "unknown means hide" rule (T10), but the owner should know a config error looks like "no builder" on stage.

## User stories (1-60)

| # | Story (short) | Unit | Check | Result |
|---|---|---|---|---|
| 1 | Pop-up on first simulator-tab open | T9 | test_web_builder_static; T9 browser; T12 walk step 1 and 9 | pass |
| 2 | Close pop-up, use samples | T9 | T9 browser (Escape, 닫기, 샘플 얼굴로 보기); T12 step 1 | pass |
| 3 | Pop-up not again in session | T9 | T9 browser; T12 step 1 (also after reload when unanswered) | pass (see nit: flag not cleared on sign-up/login) |
| 4 | 얼굴 만들기 button in picker | T9 | T9 browser; T12 step 8 | pass |
| 5 | Safety path: no pop-up, button, built face | T6, T7, T9, T10 | test_builder_routes (403), test_builder_sim_api; T10 MutationObserver check; T12 step 8 | pass |
| 6 | Hidden at once on switch during build/illustration | T6, T7, T9, T10 | test_builder_routes (chat switch cancels build), test_builder_sim_api (queue stop); T12 step 8 (queue file unchanged) | pass |
| 7 | Pick gender | T1, T9 | test_builder_picks; T12 step 2 | pass |
| 8 | Pick age band (6 bands) | T1, T9 | test_builder_picks; T12 step 2 | pass |
| 9 | Pick hairstyle | T1, T9 | test_builder_picks; T12 step 2 | pass |
| 10 | Pick body build | T1, T9 | test_builder_picks; T12 step 2 | pass |
| 11 | Eyelid, nose, jaw, skin, lips with neutral names | T1, T9 | test_builder_picks (name keys ko/en); T12 step 2 (text labels; pictures out of scope) | pass |
| 12 | Extra values (aquiline, slight asymmetry) | T1 | test_builder_picks; T12 step 2 | pass |
| 13 | Defaults for every trait | T1, T9 | test_builder_picks (one default each); T9 browser | pass |
| 14 | Warning note for risky values | T1, T9 | test_builder_picks; T12 step 2 (bangs note) | pass |
| 15 | No judging words in names/notes | T1, T6, T9 | test_builder_picks banned-word scan; test_web_builder_static | pass |
| 16 | Fit preview before building | T1, T6, T9 | test_builder_picks (aquiline -> P-06 does_not_fit), test_builder_routes; T12 step 2 | pass |
| 17 | Builds left today | T6, T9 | test_builder_routes (counts down); T12 step 2-3 (5 -> 4 -> 3) | pass |
| 18 | Progress while building | T4, T6, T9 | test_builder_runner_bg (candidates_ready live); T12 step 3 | pass |
| 19 | Build stops by itself | T3 | test_builder_build (AC-4, AC-7 turn cap) | pass |
| 20 | Cancel a running build | T4, T6, T9 | test_builder_runner_bg, test_builder_routes; T9 browser | pass |
| 21 | Up to 3 candidates as front+profile pairs | T3, T6, T9 | test_builder_build (AC-3); T12 step 3 | pass |
| 22 | AI-generated label on candidates | T3, T6, T9 | test_builder_routes (label strip pixel-equal to add_label); T12 step 3 | pass |
| 23 | Only passing candidates shown | T3 | test_builder_build (AC-5, AC-6) | pass |
| 24 | Neutral message when none passed | T3, T6, T9 | test_builder_build (none_passed); T9 browser error paths | pass |
| 25 | Fewer than 3 when budget ran out | T3, T6 | test_builder_build (AC-4) | pass |
| 26 | Daily limit message with time | T4, T6, T9 | test_builder_runner_bg, test_builder_routes (AC-11, next_start); T9 fix live-checked | pass |
| 27 | Image budget used up message | T2, T6, T9 | test_imagegen_client, test_builder_routes (available false, E_IMAGE_BUDGET) | pass |
| 28 | Pick one candidate | T4, T6, T9 | test_builder_store, test_builder_routes; T12 step 4 | pass |
| 29 | Unpicked candidates deleted | T4, T6 | test_builder_store; T12 step 4 (folder empty) | pass |
| 30 | Built face saved to account | T4 | test_builder_store (pointer in DB, files) | pass |
| 31 | 내가 만든 얼굴 in picker | T7, T10 | test_builder_sim_api; T12 step 4 | pass |
| 32 | One delete button removes everything | T4, T6, T7, T10 | test_builder_store, test_builder_sim_api (404 after); T12 step 7 | pass (stale note bug 1 fixed after T12) |
| 33 | Confirm before replace | T4, T6, T9 | test_builder_store, test_builder_routes (409 confirm); T9 browser | pass |
| 34 | Picks become face traits for fit | T1, T4 | test_builder_picks, test_builder_store (confirmed: true) | pass |
| 35 | Illustrations start after pick | T5, T7 | test_builder_illustrations, test_builder_sim_api; T12 step 5 | pass |
| 36 | Keep chatting while made | T7, T10 | background thread (test_builder_sim_api); T12 step 8 (chat used while queue ran) | pass |
| 37 | State per treatment | T5, T7, T10 | test_builder_sim_api; T12 step 5 | pass |
| 38 | Opened treatment made next | T5, T7, T10 | test_builder_illustrations (bump), test_builder_sim_api (fake worker order) | pass (T12 walk did not prove order: the job was already next) |
| 39 | Waiting state with rough time | T7, T10 | test_web_built_face_static; T12 step 5 ("보통 5분쯤 걸려요") | pass |
| 40 | Ready illustration in comparison box with modes and views | T7, T10 | test_builder_sim_api (AC-16); T12 step 6 | pass |
| 41 | Label and badge at full strength in every mode | T7, T10 | test_web_built_face_static (data-safety-text, no motion); T12 step 6 (opacity 1, animation none) | pass |
| 42 | Failed twice never shown, neutral reason | T5, T7, T10 | test_builder_illustrations, test_builder_sim_api (AC-15, image 404); T12 step 5 (lip filler) | pass |
| 43 | Not fitting shown as unavailable | T5, T7, T10 | test_builder_sim_api (AC-13); T12 step 5 (rhinoplasty) | pass |
| 44 | No chosen method shown as unavailable | T5, T7, T10 | test_builder_illustrations (AC-14); T12 step 9 (live) | pass |
| 45 | "Areas where people commonly ask" wording | T7, T10 | test_builder_sim_api (region keys); T12 step 5 | pass |
| 46 | Chat offer opens on the face in use | T10 | T10 browser with page stubs only (fake chat makes no real offer) | pass with limits (nit: faceInUse not set when tab opens from an offer) |
| 47 | Sign out/in keeps ready, resumes unfinished | T4, T5, T7 | test_builder_illustrations, test_builder_sim_api (AC-18 restart) | pass |
| 48 | Prompts only from approved phrases in one config | T1 | test_builder_prompts (AC-1, template verbatim) | pass (config DRAFT, owner to approve) |
| 49 | Same picks + scene = same prompt | T1 | test_builder_prompts | pass |
| 50 | Every call, verdict, decision logged | T3, T5 | test_builder_build (AC-9), test_builder_illustrations (check_log) | pass |
| 51 | OpenAI cap USD 20 by usage log | T2 | test_imagegen_client (AC-8 image half) | pass |
| 52 | 5 builds per account per day | T4, T6 | test_builder_runner_bg, test_builder_routes (AC-11) | pass |
| 53 | Haiku judge counts to USD 30 cap | T3, T5 | test_builder_build (face_check in Haiku log), test_builder_illustrations | pass |
| 54 | One-build live smoke, owner-started | T8 | test_builder_eval (refuses without --live, refuses while DRAFT) | command pass; **live run pending owner** |
| 55 | Eval over ~10 fixed mixes | T8 | test_builder_eval (10 fictional mixes, every value); T12 dry run | dry run pass; **live numbers pending owner** |
| 56 | Marking page, blind | T11 | test_builder_marking (judge hidden until marked); T11 browser; T12 step 10 | pass |
| 57 | Judge-owner agreement in report | T8, T11 | test_builder_marking (hand-computed agreement) | pass on fakes; real agreement pending owner marking |
| 58 | Nothing waits for owner marking | T8, T11 | builds and queues run without marks (all tests); T12 walk | pass |
| 59 | All new text in strings, ko + en | T1, T6, T7, T9, T10, T11 | test_web_builder_static, test_web_built_face_static, test_builder_marking, unit string checks | pass (Korean is draft for owner reading) |
| 60 | Screenshots in light, dark, narrow | T9, T10, T11, T12 | file list below | pass (see list; some states have 375 in one theme only) |

## Acceptance criteria (AC-1..AC-24)

| AC | Unit | Check | Result |
|---|---|---|---|
| AC-1 prompts equal template; one fix line | T1, T3 | test_builder_prompts (expected string built from config); test_builder_build (prompts sent to fake) | pass |
| AC-2 no banned word; both phrases; ko/en; valid fit | T1 | test_builder_picks | pass |
| AC-3 happy path: 3 candidates, 6 images | T3 | test_builder_build | pass |
| AC-4 <=12 images, <=2 retries, stop at 3 / budget; none_passed | T3 | test_builder_build; T3 critic 600-build fuzz | pass (after one FAIL on image-cap bookkeeping) |
| AC-5 accept refused without landmarks/passing report | T3 | test_builder_build | pass |
| AC-6 two faces / left profile fail in code | T3 | test_builder_face_check | pass |
| AC-7 turn cap | T3 | test_builder_build | pass |
| AC-8 image cap refuses; budget_reached; Haiku cap | T2, T3 | test_imagegen_client, test_builder_build | pass |
| AC-9 build log contents | T3 | test_builder_build | pass |
| AC-10 sign-in required; safety path refuses and hides | T6, T7 | test_builder_routes, test_builder_sim_api; T12 step 8 | pass |
| AC-11 6th build refused, other account fine | T4, T6 | test_builder_runner_bg, test_builder_routes | pass |
| AC-12 owner-only images and face list | T6, T7 | test_builder_routes, test_builder_sim_api | pass |
| AC-13 pick saves, deletes unpicked, built entry, aquiline -> P-06 does_not_fit | T4, T6, T7 | test_builder_store, test_builder_routes, test_builder_sim_api; T12 steps 2, 4, 5 | pass |
| AC-14 queue, bump, making -> ready/failed_check, no_chosen_method | T5, T7 | test_builder_illustrations, test_builder_sim_api; T12 steps 5, 9 | pass |
| AC-15 one retry with new seed; failed_check; image 404 | T5, T7 | test_builder_illustrations, test_builder_sim_api | pass |
| AC-16 exactly original + illustration per view, badge key | T7 | test_builder_sim_api | pass |
| AC-17 delete removes all; replace needs flag | T4, T6, T7 | test_builder_store, test_builder_routes, test_builder_sim_api; T12 step 7 | pass |
| AC-18 unfinished jobs restart; ready stay | T5, T7 | test_builder_illustrations, test_builder_sim_api | pass |
| AC-19 sample-face responses unchanged | T6, T7 | existing /api/sim tests unedited (`git diff --stat sim/tests` empty); full suite | pass at T10 (1667 OK); final full suite 1688 OK + known flake (see Summary) |
| AC-20 static: keys, banned words, badge marker, no effect hook, stop function | T9, T10 | test_web_builder_static, test_web_built_face_static (112 web static tests OK in T12; 114 after the bug fixes) | pass |
| AC-21 browser flow on fakes | T9, T10, T12 | T9/T10 browser checks; T12 walk steps 1-9 | pass |
| AC-22 screenshots light, dark, narrow | T9, T10, T11, T12 | list below; `git check-ignore` | pass |
| AC-23 smoke refuses without flag; live run with owner OK | T8 | test_builder_eval (25 argv cases, DRAFT gate) | command half pass; **live half pending owner** |
| AC-24 eval + marking numbers; verdicts hidden until marked | T8, T11 | test_builder_eval (dry-run numbers recomputed), test_builder_marking; T12 dry run + step 10 | dry-run pass; **live numbers pending owner** |

## UNVERIFIED items still open (from the spec's Further Notes)

- How well GPT Image 2.5 follows the trait phrases through the API.
- Whether the edit call turns the head a full 90 degrees with the clinical lateral wording, and keeps the same person.
- How well Haiku 5.5 judges traits and the four illustration conditions from images (the eval and marking measure it).
- Real model id: the pinned SDK has no plain `gpt-image-2.5`; config uses `gpt-image-2.5-sunburst` (DRAFT; `-flare` is the other option).
- Prices in `sim/image_config.json` are third-party guesses; re-check on OpenAI's page. About USD 0.5 per build is not measured yet.
- Real Haiku accepting `tool_choice any` + `disable_parallel_tool_use` + images in `tool_result` (T3), and `output_config.format json_schema` for the illustration check (T5).
- Real time on the Mac: about 140 s per view, 5 min per treatment, 25-50 min per built face (not measured with a real built face).

## Non-blocking nits from the critics (grouped)

This is a selection; about 20 minor code nits are left out here. The full list per unit is in `docs/face-builder-plan.json` (`nits`).

Prompts and config (T1, T3, T5)
- `with_fix_line(prompt, [])` raises TypeError, not PromptError (prompts.py:101).
- "Upper-body photo." placed before "Square image."; "(aquiline nose)" wording; slight-asymmetry profile phrase shorter; gender/age/build profile phrases unused. Owner reads these with the DRAFT table.
- Judge prompts (face check, illustration check) are DRAFT; they lack ADR 0001's P-01 lashes / P-03 lip colour notes.
- Profile attempt numbers restart after a front remake (log key not unique).
- illustration_check max_tokens 1024 may cut real answers (counts as no).

Cost and logs (T2, T8)
- Failed calls logged at USD 0 though they may be billed; SDK retries may multiply. Budget check and call are not atomic (can overshoot by about one image).
- Live illustration USD is a before/after diff of the shared Haiku log.
- `--live` also needs image_config APPROVED (stricter than spec).

Storage and runner (T4, T6, T7)
- Stale sweep deletes `built.old-*` even when `built/` is missing.
- `{"picks": null}` starts a default build (uses one of five).
- Table says `available: true` at the daily limit (UI checks both).
- A cancelled build may pay for one more image in flight.
- `--fake-builder` saves into the served data root: always use a temp root.
- T7 reaches into T5 private fields (`_stopped`, `_run_lock`).

Web (T9, T10)
- `toLocaleString('ko-KR')` hard-coded for next_start.
- Focus falls to body after a pick; very fast double clicks can lose a pick.
- Pop-up seen flag survived account switches without logout/401 (confirmed in T12, now fixed); it can still survive a silent session expiry with no 401.
- Pop-up skipped when the tab opens from a chat offer (owner to confirm).
- Real/built cards appear about 150 ms after sample cards; a failed start-up check hides them until the tab is reopened.
- Builder opened while a treatment list loads leaves "loading" after close.
- `faceInUse` not set when the tab opens from a chat offer; chat offer checked only with page stubs.
- Delete waits for the running illustration job (minutes with the real worker).
- `paused_key` line never seen live.

Marking (T11)
- Illustration agreement = owner's yes-share on passed illustrations only (judge always yes): it measures false passes, not false fails.
- Hand-edited bad `marks.json` gives 500 on GET (load_marks should validate).
- `marking.js:547` hard-coded English fallback; `viewer.css?v=4` vs `?v=3` elsewhere; no link to the marking page from other review pages.
- `not_in_frame` in both views counts as judge "not visible" (owner to confirm).

## Owner to-dos

1. **Approve both configs.** Read `sim/builder_config.json` (traits, phrases, scenes, framing phrase, fix lines, judge prompts) and `sim/image_config.json` (model, quality, size, cap, rates). Set `"status": "APPROVED"` in both (the `--live` gate checks both).
2. **Confirm the model id** on OpenAI's page: `gpt-image-2.5-sunburst` or `-flare`. Re-check the rates.
3. **Put `OPENAI_API_KEY` in `.env`** yourself (a worker never reads it).
4. **Say yes in chat to the smoke build**: provider OpenAI, one build, at most 12 images, about USD 0.5 (plus a few cents of Haiku). Then add the SPEND.md line spend and put the log path, images and cost in this report. Command (from `sim/`): `../.venv/bin/python -m builder smoke --live`.
5. After the smoke, decide on the live eval (`builder eval --live`, about 10 builds, about USD 5), then mark on `/review/marking.html` for the judge-owner agreement.
6. **Read the Korean string drafts**: all `builder.*` keys, `label.auto_checked` ("자동 확인만 거친 예시 그림 (사람이 검토하지 않음)"), `fit.reason.failed_check`, `fit.reason.no_chosen_method`, `builder.wait.*`, and the marking page strings in `sim/strings.json`.
7. **Confirm these choices:**
   - The pop-up is skipped when the tab opens from a chat illustration offer.
   - `not_in_frame` in both views counts as "not visible" in judge-owner agreement.
   - Illustration agreement measures false passes only (the judge's failed illustrations are never shown, so never rated).
   - Treatment state keys are `state.*` (plan) rather than `builder.*` (spec Strings line).
8. Bugs 1 and 2 above are fixed (static tests only); glance at them in the app if you like.
9. `sim/simulator/runner.py` (`_ratings_path`) and `sim/tests/test_real_batch_ratings_path.py` are **not part of this feature**; commit them separately if wanted.

## Screenshots (sim/data/screens/face-builder/, git-ignored)

| State (US 60) | Light | Dark | 375 px |
|---|---|---|---|
| Start pop-up | T9_popup_light.png | T12_popup_dark.png | T12_popup_375_dark.png |
| Builder top | T9_builder-top_light.png | T9_builder-top_dark.png | T9_builder-top_light-375.png |
| Trait picker with warning note | T9_warning-note_light.png | T9_warning-note_dark.png | T9_warning-note_light-375.png |
| Running build | T9_running-build_light.png | T9_running-build_dark.png | T9_running-build_light-375.png |
| Candidates | T9_candidates_light.png | T9_candidates_dark.png | T9_candidates_light-375.png |
| Replace confirmation | - | - | T9_replace-confirm_light-375.png |
| Built face in picker | T10_picker_light.png | T10_picker_dark.png | T10_picker_375_dark.png, T12_picker_no_chosen_method_375_light.png |
| State: making (waiting, rough time) | T10_making_light.png, T10_making2_light.png | T10_making_dark.png | T10_making_375_light.png, T10_making_375_dark.png |
| State: ready, 나눠 보기 + badge | T10_ready_split_light.png | T10_ready_split_dark.png | T10_ready_split_375_dark.png |
| State: ready, 겹쳐 보기 + badge | T10_ready_overlay_light.png | T10_ready_overlay_dark.png | T10_ready_overlay_375_light.png, T10_ready_overlay_375_dark.png |
| State: ready, 번갈아 보기 + badge | T10_ready_blink_light.png | T10_ready_blink_dark.png | T10_offer_ready_blink_375_dark.png |
| State: failed_check | T10_failed_check_light.png | T10_failed_check_dark.png | T10_failed_check_375_light.png, T10_failed_check_375_dark.png |
| State: does_not_fit | T10_does_not_fit_light.png | T10_does_not_fit_dark.png | T10_does_not_fit_375_light.png, T10_does_not_fit_375_dark.png |
| State: no_chosen_method | T12_no_chosen_method_light.png (live), T10_no_chosen_method_stub_light.png (stub) | T10_no_chosen_method_dark.png | T10_no_chosen_method_375_light.png, T10_no_chosen_method_375_dark.png, T12_picker_no_chosen_method_375_light.png |
| Delete | T10_delete_confirm_light.png, T10_deleting_light.png, T10_deleted_light.png | T10_delete_confirm_dark.png | - |
| Chat offer | T10_offer_making_light.png | - | T10_offer_ready_blink_375_dark.png |
| Safety path | T9_safety-path-no-builder_light.png, T10_safety_path_light.png, T10_safety_in_tab_light.png | T10_safety_path_dark.png | - |
| Marking: traits | T11_traits-unmarked_light.png, T11_traits-marked_light.png | T11_traits-marked_dark.png, T11_traits-top-after-save_dark.png | T12_marking_traits-unmarked_375_light.png |
| Marking: illustrations | T12_marking_illustration-unrated_light.png, T11_illustration-rated_light.png | T11_illustration-unrated_dark.png, T11_illustration-rated_dark.png | T12_marking_illustration-unrated_375_light.png |

67 files in total. Added in T12: T12_popup_dark, T12_popup_375_dark, T12_no_chosen_method_light, T12_picker_no_chosen_method_375_light, T12_marking_illustration-unrated_light, T12_marking_illustration-unrated_375_light, T12_marking_traits-unmarked_375_light.

## Git status at the end of T12

```
 M docs/face-builder-plan.json
 M docs/face-builder-run-notes.md
 M sim/builder/eval.py
 M sim/simulator/backend.py
 M sim/simulator/runner.py          <- not part of this feature (_ratings_path fix)
 M sim/strings.json
 M sim/viewer/viewer.css
 M web/src/App.jsx
 M web/src/FacePicker.jsx
 M web/src/SimulatorTab.jsx
 M web/src/TreatmentPicker.jsx
 M web/src/TreatmentView.jsx
 M web/src/api.js
 M web/src/index.css
?? docs/face-builder-report.md
?? sim/simulator/marking_routes.py
?? sim/tests/test_builder_marking.py
?? sim/tests/test_real_batch_ratings_path.py   <- not part of this feature
?? sim/tests/test_web_builder_static.py
?? sim/tests/test_web_built_face_static.py
?? sim/viewer/marking.html
?? sim/viewer/marking.js
?? web/src/BuilderPopup.jsx
?? web/src/FaceBuilder.jsx
?? web/src/buildPoll.js
?? web/src/builderApi.js
```

- No .png, log, usage, ratings, database or .env file is tracked or staged (`git diff --cached` empty; tracked files matching those words are only source modules such as `sim/imagegen/usage.py`).
- T1-T8 code is already in commit 868f2c7. T9-T12 changes are uncommitted, waiting for the owner's review of this report.

## Live build, 2026-11-27 (owner-approved, before the presentation)

The owner approved both configs and one build. Model `gpt-image-2.5-sunburst` (confirmed on OpenAI's image-generation guide). The build made 9 front photos in 160 s for USD 0.19 (images 0.16, Haiku 0.02) and ended `none_passed`, so no face came out.
- Candidate 1: every photo passed the code check; the Haiku judge said the jaw was not clearly broad and square three times.
- Candidates 2 and 3: the first photos failed the frontal check in code (6.5% and 3.7% off against the 3% limit). There is no front fix line for this, so the agent retried with the profile line `not_90_degrees`, which turned later fronts fully sideways (one with no face found).
- The owner chose not to fix it before the presentation. The fix (a `not_frontal` fix line, a guard against profile lines on a front, a look at the jaw check) is in `docs/roadmap.md`. AC-23's live half is therefore run but not passed.

## Checked by the orchestrator at the end

- Full suite once (result above) and `test_face_input.py` alone (31 OK). `npm --prefix web run build` OK.
- Read the two T12 bug fixes in `web/src/App.jsx` / `SimulatorTab.jsx`: `clearPopupSeen()` runs on login and sign-up only. A reload with a live session uses `initialAccount` and never calls `enterApp`, so the pop-up is still shown once per session.
- Walked the main flow myself in the built-in browser on fakes (fresh temp root, port 8794, fictional account, stopped afterwards):
  - sign-up, then the pop-up on the first simulator-tab open;
  - 얼굴 만들기, then the bangs warning note, and 매부리코 turning 코 성형 to "이 얼굴에서는 볼 수 없어요" with the neutral reason;
  - 만들기, then the progress line and three labelled front + profile candidates;
  - pick, then 내가 만든 얼굴 in the picker before the upload card, with treatment states;
  - a ready 쌍꺼풀 수술 illustration with the result label, the auto-checked badge and the "사람들이 흔히 문의하는 부위" line. `getComputedStyle` over the whole parent chain gave opacity 1 and animation none for every `data-safety-text` element;
  - dark theme;
  - a fake-chat DISTRESS message, then the simulator tab showing only the three sample faces: no built face, no builder or delete button, no upload card.
- My screenshots, all in `sim/data/screens/face-builder/` (git-ignored, checked):

  | File | Shows |
  |---|---|
  | `ORCH_1_popup_light.png` | start pop-up |
  | `ORCH_2_builder-warning_light.png` | builder with the bangs warning note |
  | `ORCH_3_fit-preview_light.png` | fit preview |
  | `ORCH_4_running-build_light.png` | running build |
  | `ORCH_5_candidates_light.png` | three candidates |
  | `ORCH_6_built-face-picker_light.png` | built face in the picker |
  | `ORCH_7_ready-badge_light.png` | ready illustration with label and badge |
  | `ORCH_8_built-face-states_dark.png` | treatment states, dark theme |
  | `ORCH_9_safety-path_dark.png` | safety path, dark theme |

- No live call: `sim/data/builder/` does not exist, `git diff SPEND.md` is empty, and both configs are still DRAFT.

## Run diagram

```mermaid
flowchart TD
  T1[T1 pick table, prompts, fit preview] --> T3
  T2[T2 image client, USD 20 cap] --> T3
  T3[T3 build agent loop] -->|critic FAIL: image-cap bookkeeping| T3fix[T3 fix]
  T3fix -->|PASS| T4[T4 storage, daily limit, runner]
  T4 --> T5[T5 illustration queue, auto-check]
  T4 --> T6[T6 builder routes]
  T5 --> T7[T7 built face in /api/sim]
  T6 --> T7
  T5 --> T8[T8 smoke and eval commands]
  T7 --> P{{Pause after T8: real faces + 심심 rename, commit 3f1fa23}}
  T8 --> P
  P --> T9[T9 web pop-up, builder, candidates]
  T9 --> T10[T10 web built face, states, badge, delete]
  T10 -->|critic FAIL: built card flash on safety path, missing shots| T10fix[T10 fix]
  T10fix -->|PASS| T11[T11 marking page, agreement]
  T8 --> T11
  T11 --> T12[T12 browser walk, screenshots, report]
  T12 --> S[Full suite by orchestrator]
  S --> O[Owner: approve configs, key, smoke yes]
```
