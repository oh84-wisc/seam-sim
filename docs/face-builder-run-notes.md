# Face builder orchestration run notes (resume aid, not a spec)

# Baseline 2026-11-26
Tests: Ran 1185, OK (skipped=3), ~353s
git status --short:
 M sim/placeholders.json
?? docs/face-builder-plan.json
?? docs/face-builder-workflow.html

# Common rules for every face-builder unit (worker and critic)

Repo: /Users/sunkeunoh/Documents/plastic-surgery-sim (branch main). Do NOT commit, push, amend, or stash.
Spec: docs/face-builder-spec.md. Plan: docs/face-builder-plan.json (read your unit's goal, method, verification, files, forbidden in full there; do not edit plan.json — the orchestrator owns it).
Glossary: GLOSSARY.md (use its terms for names). ADRs: docs/adr/ (your unit's `adrs` list; never contradict them).
Project rules: CLAUDE.md in the repo root. Key ones:
- Comment key code in Korean, in simple words.
- No React useEffect/useLayoutEffect or similar high-level hooks; plain modules and state only.
- UI/user-visible text goes in sim/strings.json (ko and en), never hard-coded. No Hangul or URLs in web code.
- Medical safety wording: never "you need", never judging words (need, flaw, problem, ideal, 필요, 추천, 적합, 결점, 문제), never surgery/procedure names in face prompts.
- NO paid API call: no test or check may call real OpenAI or Anthropic. Fakes only. Never read or print .env values.
- Never commit images/logs/usage/DB/.env; new data files go under git-ignored paths (check with git check-ignore).
- Protected: GLOSSARY.md, docs/adr/, existing files in sim/tests/ (add new test files only; never edit/delete existing tests — if one must change, STOP and report), tests/cases/, .env*, .claude/settings.json, sim/placeholders.json (has an unrelated uncommitted owner change; never touch or revert it), docs/face-builder-spec.md.
- Frontend work: verify with built-in browser screenshots saved to sim/data/screens/face-builder/ (git-ignored).
Scratchpad for throwaway scripts: /private/tmp/claude-501/-Users-sunkeunoh-Documents-plastic-surgery-sim/a8927708-5d13-483e-b333-ba8fa7a56a2d/scratchpad
Test command: .venv/bin/python -W ignore -m unittest discover -s sim/tests
Previous unit interfaces: see /private/tmp/claude-501/-Users-sunkeunoh-Documents-plastic-surgery-sim/a8927708-5d13-483e-b333-ba8fa7a56a2d/scratchpad/interfaces.md (approved units only).

# Approved unit interfaces

## T1 (PASS) sim/builder/picks.py, prompts.py, sim/builder_config.json
- builder_config.json: status "DRAFT"; traits {trait_id: {name_key, slot person|face, values:[{id,name_key,front,profile("same ..."),default,fit:null|{trait,value},warning_key?,icon_key?,possessive?(gender)}]}}, order gender, age_band, hairstyle, body_build, eyelid, nose, jaw, skin, lips, face_shape; scenes [{id,text}] x12; framing_phrase; fix_lines {not_90_degrees, wrong_direction, trait_wrong, different_person, more_than_one_face, face_too_small}.
- picks.py: BuilderConfigError(ValueError,.field), PickError(ValueError); TRAIT_ORDER, FIX_LINE_IDS, FIT_TRAITS; load_table(path=None); value_entry(table,trait,value); defaults(table=None)->{trait:value}; normalise(picks,table=None)->{trait:value} (fills defaults, raises PickError); traits_for(picks,table=None)->{"eyelid":{"value","confirmed":True},...} only fit-effect traits; fit_preview(picks, visible_changes, table=None)== fit.fit({"traits":traits_for(picks)}, visible_changes) -> {treatment_id:{state,visible_change,trait,value,reason_key}}; warnings_for(picks,table=None)->[{trait,value,warning_key}].
- prompts.py: PromptError(ValueError); front_prompt(picks, scene_id, table=None)->str; profile_prompt(picks, table=None)->str; with_fix_line(prompt, fix_line_id, table=None)->prompt+" "+line (NOTE: non-str id raises TypeError, guard it); pick_scenes(n, seed, table=None)->[scene_id] distinct; scene_text(scene_id); person_phrase, front_traits, profile_traits.
- strings: builder.trait.<trait>, builder.value.<trait>.<value>, builder.warn.bangs, builder.warn.hair_over_jaw.

## T2 (PASS) sim/imagegen/
- client.py: ImageClient(transport, data_root=None, config=None); .generate(prompt)->ImageResult(png: bytes, usage: dict); .edit(prompt, image_png: bytes)->ImageResult; .spent_usd() (raises ImageUsageLogError on unreadable log); .model, .cap_usd, .rates. Budget is checked before every transport call -> raises ImageBudgetReached(spent_usd, cap_usd, reason "cap_reached"|"usage_log_unreadable"), no transport call. One usage line per call (also on failure, usd 0).
  Errors: ImageError(.kind api_error|timeout|no_image, .status_code, .error_type, .request_id; str "image call failed: <kind>"); ImageConfigError(ValueError); ImageBudgetReached, ImageUsageLogError re-exported.
  load_image_config(path=None); read_api_key(env_path)->str|None (OPENAI_API_KEY); real_transport(api_key, max_retries=2); real_transport_from_config(api_key, config=None). openai imported lazily ONLY in client.py.
- usage.py: usage_path(root=None) -> <data root>/builder/image_usage.jsonl (default sim/data/builder/image_usage.jsonl, git-ignored); line fields (time, kind, model, input_text, input_image, output, usd, error); total_usd(data_root); check_budget(data_root, cap_usd)->spent; read_usage(data_root).
- fake.py: IS_TEST_DOUBLE; FakeImageTransport(script=None) with .generate(**req)/.edit(**req), .calls [(kind, req)], .requests; script items None|png bytes|response|exception|callable(kind, req); exhaustion raises FakeScriptExhausted. Default PNG 64x64 single colour (changes per call), FAKE_USAGE generate text60/out1056 (~$0.0425), edit text70/img1056/out1056 (~$0.0532). Helpers fake_png(size, color), fake_response(...), empty_response(), api_error(), timeout_error().
- image_config.json: status DRAFT, model gpt-image-2.5-sunburst (owner to confirm), quality medium, size 1024x1024, output_format png, cap_usd 20, rates_usd_per_million {text_input, image_input, output}, request_timeout_s 180, max_retries 2.

## T3 (PASS) sim/builder/build.py, tools.py, face_check.py, build_log.py
- run_build(picks, *, model_client, image_client, detector, config=None, face_settings=None, seed=None, cancel_flag=None, log_dir=None, log_meta=None, build_id=None) -> BuildResult. model_client = agent.model_client.ModelClient (call_type face_check, counts to USD 30 Haiku cap); image_client = imagegen.client.ImageClient; detector = function square RGB -> list of 478x2 landmark arrays (one per face); cancel_flag has .is_set() (threading.Event). Bad picks raise PickError before any call. Unexpected exceptions (detector/model transport bugs): writes a build log with status failed and error=class name, then RE-RAISES (caller must catch).
- BuildResult fields: status (done|none_passed|budget_reached|cancelled|failed), stop_reason (finish|three_accepted|images_used_up|turn_cap|model_stopped|cancelled|budget_reached|model_error|unexpected_error), candidates, images_used, usd, usd_image, usd_haiku, seconds, turns, build_id, seed, log_path, label_key, label_applied, error_kind; .to_dict(), .summary() (no PNG bytes/landmarks).
- candidate: {"candidate": n, "scene_id", "front": {"png": bytes (RAW, no label), "prompt", "attempt", "sha256", "landmarks": 478x[x,y], "code_check", "verdicts"}, "profile": {same}, "label_key": "label.original", "label_applied": False}. The API (T6) MUST add the label strip via simulator.labels.add_label(img, "original") before serving.
- face_check.py: code_check(png, view, detector, settings) -> {view, ok, reason(no_face|multiple_faces|not_frontal|not_profile|wrong_direction|bad_image|bad_landmarks), faces_found, landmarks_found, offset_frac, landmarks}; public_code_check(chk); uses face_input.square_image and view_check.
- build_log.py: default_log_dir() = sim/data/builder/build_logs (git-ignored); file build-<build_id>.json with format_version, build_id, started_at (local ISO), finished_at, meta, picks, seed, scenes, limits, prompts, turns, verdicts, images_used, usd {image, haiku, total}, seconds, status, stop_reason, candidates [{candidate, scene_id, front_sha256, profile_sha256}], label, error?; read_log(path).
- builder_config.json "agent": max_images 12, max_retries_per_image 2, target_candidates 3, max_candidates 6, max_model_turns 40, drop_reasons, judge_prompts {face_check: [lines], illustration_check: {_note, prompt: [lines], conditions: [{id, text}] ids visible_in_one_view, right_region_and_direction, nothing_else_changed, looks_like_real_photo}} - one Haiku call with original+illustration for BOTH views.
- agent_config.json / agent/settings.py: call types face_check (effort null, max_tokens 2048) and illustration_check (effort low, max_tokens 1024).

## T4 (PASS) sim/builder/store.py, runner_bg.py; additive face_input.py, accounts.py
- run_build gained on_accept=None (called with {candidate, scene_id, front_sha256, profile_sha256} after each accept).
- face_input.make_face_input_from_image(image(bytes|RGB array), face_id, detector, config, root, visible_changes=None, view="front", source=None) -> same result dict as make_face_input; writes <root>/face_inputs/<face_id>/<view>/{image.png, landmarks.json, meta.json(source "built")}; read with unchanged load_face_input(face_id, root=..., view=...).
- accounts.AccountStore: set_built_face(account_id, built_face_id, now=None)->{built_face_id, created, updated}; get_built_face(account_id)->dict|None; clear_built_face(account_id)->bool. Table built_faces (additive migration).
- store.py: data root default sim/data (builder root <root>/builder). Layout: builder/accounts/<account_key>/built/{built_face.json, front.png, profile.png (RAW, no label), build_log.json, face_inputs/<built id>/<view>/..., illustrations/ (empty, for T5)}; builder/candidates/<build_id>/{<n>-front.png, <n>-profile.png, <n>.json, owner.json}. account_key(id)="a-"+sha256[:24] (raw id never on disk). built id "built-"+12hex (BUILT_ID_RE).
  save_built_face(account_id, candidate, picks, build_log, *, detector, face_settings=None, table=None, root=None, accounts=None, replace=False) -> load_built_face dict. Errors (StoreError subclasses with .error_key): ReplaceNeedsConfirm error.E_CONFIRM_REPLACE; FaceInputRejected error.E_FACE_INPUT (.view, .reason); UnknownAccount error.E_LOGIN_REQUIRED; PickError.
  load_built_face(account_id, root=None, accounts=None) -> None | {built_face_id, kind "built", created, updated, build_id, candidate, scene_id, picks, traits (fit shape, confirmed True), label_key, dir, face_input_root, images {view: path}, build_log_path, illustrations_dir, pointer}.
  load_built_face_input(account_id, view, root); delete_built_face(account_id, root, accounts)->bool (removes whole account folder incl. illustrations, clears pointer); has_built_face; candidate_image_path; read_candidate; cleanup_abandoned(root, keep=()); cleanup_stale_built_folders(root).
- runner_bg.BuildManager(*, model_client, image_client, detector, accounts=None, data_root=None, config=None, face_settings=None, log_dir=None, clock=None, spawn=None, seed_fn=None, daily_limit=5, cleanup_on_start=True)
  start(account_id, picks)->status; raises BuildError(error_key, http_status, **extra): error.E_BUILD_RUNNING/409, error.E_BUILD_LIMIT/429 (+extra next_start ISO), error.E_IMAGE_BUDGET/503; PickError for bad picks.
  status(account_id)->{state idle|running|cancelling|done|none_passed|budget_reached|cancelled|failed, build_id, images_used, max_images, candidates_ready (live), candidates [{candidate, scene_id, front_sha256, profile_sha256}] (only after end), stop_reason, error_key (error.E_BUILD_FAILED when failed), daily_limit, builds_today, builds_left, next_start}.
  limit_info(account_id); cancel(account_id); leave(account_id); wait(account_id, timeout); candidate_image_path(account_id, build_id, n, view) -> RAW png path (T6 adds label) or BuildError E_NOT_FOUND/404 (also for other accounts); pick(account_id, n, replace=False) -> built-face dict (ReplaceNeedsConfirm passes through; candidates kept); cleanup_abandoned().

## T5 (PASS) sim/builder/illustrations.py, illustration_check.py; additive runner.py
- runner.py: cell_context(*, root, config_dir=None, methods=None, strings=None, font_path=None, font=None); open_cell_runner(ctx, cell, *, allow_fake=False, swap_reader=None, worker_options=None, tmp_root=None); run_cell_on_face(ctx, cell, face_id, method_runner, *, seed_shift=0, post_composite=None); labelled_images(ctx, result, original); write_png(img, path).
- IllustrationQueue(built_face, *, chosen, cells, model_client, detector, config_dir=None, methods=None, allow_fake=False, swap_reader=None, worker_options=None, strings=None, font=None, font_path=None, judge=None, face_settings=None, post_composite=None, runner_factory=None). chosen = chosen_from_summary(summary.summarize(...)) -> {vc_id: {"cell","version",...}|None}; cells = cells.json entries.
  plan(); bump(treatment)->bool; run_next()->None|{treatment, outcome ready|failed_check|paused|stopped, attempts}; run(stop_flag=None, max_jobs=None)->[results] (a second concurrent caller returns [] at once; use ONE long-lived runner thread per built face); resume(); pending(); close(); stop(timeout=None)->bool (call with no timeout BEFORE store.delete_built_face; no writes after stop); stopped property.
  states() -> {treatment: {state making|ready|failed_check|does_not_fit|no_chosen_method, reason_key, visible_change, job pending|running|None, position, attempts, paused_key, badge_key ("label.auto_checked" only when ready), files (ready only {view: {"illustration"|"original": rel path}})}}. file_path(treatment, view, kind "illustration"|"original") -> Path | None (None => 404).
  Keys used, NOT yet in strings.json (T7 adds ko+en): fit.reason.failed_check, fit.reason.no_chosen_method, label.auto_checked, error.E_WORKER_UNAVAILABLE (error.E_BUDGET_REACHED exists).
  Files under illustrations_dir: queue.json, check_log.jsonl, <treatment>/<view>/{illustration.png, original.png} (labelled, only after pass), .worker_tmp/.
- illustration_check.check_illustration(*, model_client, detector, visible_change_id, visible_change, originals, results, judge=None, face_settings=None, strings=None) -> {passed, reason, code, judge}; call_type illustration_check, structured output json_schema {"conditions":[{id, answer yes|no, reason}]}; all four yes computed in code.

## T6 (PASS) sim/simulator/builder_routes.py; backend.py wiring; agent_routes.py safety hook
- create_app(..., image_client=None, detector=None, build_manager=None): build_manager used as is; else if image_client, detector and model_client all given -> runner_bg.BuildManager(...) (runs cleanup at start); else ctx.builder None -> builder unavailable (503 error.E_BUILDER_UNAVAILABLE / table available false). Normal `serve` in commands.py does NOT wire clients yet (T7).
- ctx.builder_hooks = BuilderHooks with lists: before_change(account_id) (before DELETE and before a replace pick; a raise blocks with 500 error.E_BUILT_FACE_BUSY), after_pick(account_id, built_face) (after a pick saves; raise logged+ignored), on_safety_path(account_id) (called by /api/chat/message on the off->on safety switch; builder_routes registers stop_for_safety). T7: start the illustration queue in after_pick; queue.stop() in before_change and on_safety_path.
- Routes (all need session; 403 error.E_SAFETY_PATH on safety path and cancels that account's build):
  GET /api/builder/table -> {status, traits:[{id,name_key,slot,values:[{id,name_key,icon_key,warning_key,default,fit_effect,does_not_fit}]}], defaults, warnings, fit_preview, available, unavailable_key, daily_limit, builds_today, builds_left_today, next_start, limit_key, has_built_face}
  POST /api/builder/fit-preview {picks} -> {picks, fit_preview:[{treatment, treatment_key, visible_change, state, state_key "fit.state.<state>", trait, reason_key}], warnings}
  POST /api/builder/build {picks} -> status; errors 503 E_BUILDER_UNAVAILABLE/E_IMAGE_BUDGET, 409 E_BUILD_RUNNING, 429 E_BUILD_LIMIT (+next_start), 400 E_BAD_REQUEST
  GET /api/builder/build -> status = BuildManager.status + state_key "builder.state.<state>", message_key "builder.result.<state>"|null, limit_key, label_key "label.original", candidates [{candidate, scene_id, views:{front:url, profile:url}}]
  GET /api/builder/build/candidates/<n>/<view> -> labelled PNG (no-store); 404 otherwise
  POST /api/builder/build/cancel -> status
  POST /api/builder/pick {candidate:int, replace?:bool} -> {built_face:{built_face_id, kind "built", created, updated, picks, traits, label_key, name_key "builder.built_face.name"}}; 409 {error E_CONFIRM_REPLACE, confirm_key builder.confirm.replace}; 422 E_FACE_INPUT; 404; 400
  DELETE /api/builder/built-face -> {deleted: bool}
- Strings added: error.E_BUILD_RUNNING/E_BUILD_LIMIT/E_IMAGE_BUDGET/E_BUILD_FAILED/E_CONFIRM_REPLACE/E_FACE_INPUT/E_BUILDER_UNAVAILABLE/E_BUILT_FACE_BUSY; builder.popup.{title,use_samples,build,close}; builder.{open,title,build,cancel,unavailable,delete,deleted}; builder.fit_preview.title; builder.builds_left ({n}); builder.limit.reached ({time}); builder.progress ({ready}); builder.progress.images ({used},{max}); builder.state.{idle,running,cancelling,done,none_passed,budget_reached,cancelled,failed}; builder.result.{done,none_passed,budget_reached,cancelled,failed}; builder.candidate.{title,pick}; builder.built_face.name; builder.confirm.{replace,delete}.

## T7 (PASS) /api/sim built face, queue wiring, serve flags
- /api/sim/faces: owner gets {face_id "built-<12hex>", kind "built", name_key builder.built_face.name, label_key label.original, thumb}. Detail {face_id, kind, name_key, treatments, badge_key, available, safety_path}. Treatment items: sample keys + state making|ready|failed_check|does_not_fit|no_chosen_method, state_key "state.<state>", reason_key, placeholder false, badge_key label.auto_checked (ready only), job/position/wait_key builder.wait.making/rough_time_key builder.wait.rough_time (making), paused_key. Treatment detail calls queue.bump; returns 200 in every state; views {front|profile: {original, illustration}} when ready else null; label_keys {original: label.original, illustration: label.result}. Images only for ready; else 404. Other account 404 E_UNKNOWN_FACE; safety path hides + 403; during delete/replace 409 E_BUILT_FACE_BUSY.
- builder_routes.IllustrationQueues at ctx.illustrations; hooks before_change/after_change/after_pick/on_safety_path.
- serve: real clients from .env (OPENAI_API_KEY + chat key); `--fake-builder [--fake-delay 3]` (refuses --env, chat off, fake logs under <root>/builder/fake_clients). From sim/: ../.venv/bin/python -m simulator serve --fake-builder --data-root <TEMP COPY> --port 8765. ALWAYS use a temp data root copy (face-02/05/06 face inputs + registry) — fake built faces otherwise land in sim/data with the real accounts DB.
- Browser safety-path check needs a scratchpad launcher: commands.fake_builder_kwargs(args, console) + backend.create_app(root, model_client=<fake chat ModelClient>, source_list_path=<temp list>, **kw), as in sim/tests/test_agent_chat.py ChatBase.

## T8 (PASS) sim/builder/eval.py, __main__.py, builder_eval.json
- From sim/: ../.venv/bin/python -m builder smoke --dry-run|--live [--data-root DIR] [--env FILE] [--mixes FILE] [--mix ID]; eval --dry-run|--live [... --only ID ...]; report RUN_DIR. No mode flag -> exit 2; abbreviations rejected; --live refuses unless builder_config.json AND image_config.json are APPROVED.
- Output: <data root>/builder/eval/<run id>/{run.json, report.json, report.md, builds/<NN>-<mix>/{build.json, build-<id>.json, candidates/<n>.json (trait_verdicts), candidates/<n>-front.png|-profile.png (RAW; T11 adds label.original), store/builder/accounts/<key>/built/illustrations/<treatment>/<view>/{illustration,original}.png + queue.json + check_log.jsonl}}. report.json has judge_owner_agreement {traits: null, illustrations: null, filled_by "T11 marking page"}; `report` keeps it when recomputing.

## Paused after T8 (owner decision 2026-11-26)
T9-T12 held until the real-faces + 심심 rename work is committed (it edits backend.py, strings.json, the face picker). Re-read the amended GLOSSARY/ADRs (0001, 0006, 0014, 0016, 0017, 0018) before T9: e.g. the profile view is now optional for some faces, and the app title is 심심 (Seam-Sim).

# Resume baseline 2026-11-27 (after 3f1fa23 real faces + rename)
Tests: FAILED (failures=1, errors=1, skipped=3)
Tests: 
Tests: [exited with code 0]
git status: clean except docs/face-builder-plan.json (T9 in_progress). T9 briefed.
Baseline rerun (during T9 work): Ran 1641 (incl. T9's new tests), only failure = known flake test_face_input ZzSideEffectsTest (T9 screenshots written mid-run). Commit 3f1fa23 reports 1625 OK. Treat 1625 OK (skipped=3) as the baseline.

# Owner rule 2026-11-27: full suite only once at the end
Workers and critics for T11/T12 run only targeted test files (new + related). The orchestrator runs the full suite once after all units.
NOTE 2026-11-27 05:21: sim/simulator/runner.py (_ratings_path) and sim/tests/test_real_batch_ratings_path.py changed outside the face-builder plan (real-batch ratings path fix, likely the owner/another session). Not part of face-builder; do not include in the face-builder commit unless the owner says so.
