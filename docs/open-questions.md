# Open questions

Not decided. Nothing here is in scope until the owner decides it in a `/grill-with-docs` session.

## Feature ideas (order agreed 2026-11-16: 1 → 2 → 3)
1. **Simulator on prepared sample faces, plus the review viewer and the simulator tab.** This is the base and the only feature being specced now. Its input is the face input (ADR-0002). Decisions from 2026-11-17 are in `docs/proposal.md` section 9.
2. **Face builder** (own spec, after feature 1). It records the chosen traits as face traits, so the fit rule applies to it unchanged. A start pop-up where the user picks traits with icons or example images: gender; age 20s/30s/40s/50s/60s/70+; face fullness; traits such as double eyelid, aquiline nose, facial asymmetry. An agent turns the choices into a prompt, calls an image generator, checks the result (one frontal face, landmarks found), shows one or several candidates for the user to pick, then hands over to the simulator.
   - **Resolved 2026-11-26** in the face-builder grill (ADR 0015, ADR 0016, `GLOSSARY.md` "Face builder"): OpenAI GPT Image 2.5 (cap USD 20), prompts filled by code from approved phrases, Haiku 5.5 vision judges and retries, the profile is an edit of each passing front, auto-checked illustrations with their own badge on built faces. How reliably traits are followed stays UNVERIFIED until the smoke test and the eval.
   - Fit to the instructor's agent criteria: **best of the ideas**. It has a real judge-and-retry loop over 3+ tools, and it is measurable (check pass rate, trait match).
3. **Own-photo upload** (procedure buttons applied to the user's photo), only if time allows.
   - Open: privacy (local only, no external API, not stored after the session); the FLUX.1 Kontext license bans "biometric processing"; F0 never tested real faces.
   - Fit: low. Same pipeline as (1), so no added judgment, and the highest risk.
   - (2026-11-26) The owner has a photo of the instructor, who agreed to have it used as a real example. It belongs here, not in the face builder. Before it is used anywhere outside the machine (e.g. sent to OpenAI), ask the owner (CLAUDE.md data rules); the licence and privacy questions above still apply.

## Prototype items (`docs/prototype/index.html`)
The prototype is a rough day-one mock-up for the instructor, not a template. Owner's answers (2026-11-16):
- **Clinic finder tab: research, else drop.** The owner will look for a public API with a map of plastic-surgery clinic locations. If none exists, the idea is dropped.
  - Candidate (UNVERIFIED): HIRA's hospital-information open API on data.go.kr (건강보험심사평가원 병원정보서비스), which may allow filtering by 성형외과. Check its terms and fields.
  - Even with real data, this conflicts with the current rule "never name or rank clinics" (CLAUDE.md medical safety, and consult notes). Keeping it needs a written rule change: e.g. neutral listing from a public registry only, no ranking, no recommendation, sorted by distance only. Medical-advertising law (의료법 제56조) is uncertain here; verify with the instructor.
- **Popular-procedures tab: research.** The owner will look for real public statistics, and the tab will state that the list is not encouragement.
  - Caution (UNVERIFIED): most cosmetic treatments are not covered by national insurance, so HIRA claim statistics probably do not include them. International surveys (e.g. ISAPS) may have Korea figures; check their license before use.
- **Illustration label: decided.** Every illustration carries the "AI-generated" wording ("AI-generated illustration, not a prediction"; `label.result` in `sim/strings.json`).
- **Handoff: decided.** Either side can start it, but the user always confirms:
  - The user can press a handoff button at any time, and pressing it counts as approval.
  - The agent may suggest a handoff (e.g. after "I don't know" or a personal question), but it starts only when the user clicks yes.
  - The start and the end are always announced, and the other side is the placeholder clinician (not "상담사").
  - Built with the chat agent, not in feature 1.
- **Answer review tab: dropped.** It is probably not in the final version, so there is no conflict with the 1-5 rubric for now.
- **General/expert modes, evidence-strength dots, recovery-timeline and compare/cost-factor tabs: after the face simulator feature.**
- **Simulator tab ↔ chat: direction agreed.** The simulator keeps its own tab. When a chat message is about a visible change (e.g. "how does a face look after a narrower-nose procedure?"), the chat agent answers from the knowledge base *and* offers to show an illustration. The agent decides whether to offer (proven cell exists, not the safety path, adult confirmed). This judgment step is what keeps the simulator part of the agent. It gets built with the chat agent, not in feature 1.
- **Adult self-check gate: keep.** Not a conflict; a prototype item worth carrying into the simulator tab.

## From the proposal interview (2026-11-15)
- The owner's own versions of the scenarios (section 5) and the tool list (section 4).
- kb_search method (keyword/BM25, local embeddings or an API). Decide after the simulator feature.
- ChatGPT sample faces (6: 5 rated + 1 practice), saved in `sim/data/faces/`: when they are ready, and their checks (adult-looking, no resemblance to a real person, prompt and date recorded, OpenAI terms noted). Done 2026-11-17; a new face set is proposed below (instructor feedback, 2026-11-18).
- `CLAUDE.md` needs a stated exception to "avoid high-level abstractions" for the agent loop (SDK Tool Runner); not for the UI.

## From the simulator grill (2026-11-17)
- **Ultherapy/Thermage is a trial.** If no method makes a usable "skin texture smoother" illustration, it is dropped and four treatments remain.
- **Treatment picker layout is a placeholder.** "One button per treatment, under the face" is not final; only "unfit treatments shown as unavailable with a neutral reason" is decided.
- **Qwen-Image-Edit-2511: decided 2026-11-17.** No local try (Kontext 12B at 4-bit already peaked at 18.5 GB in F0; 2511 is 20B). Checked on a cloud GPU only if the local methods prove disappointing.
- **Qwen-Image-2.1 on 18 GB: resolved 2026-11-18.** It runs locally at 768 with mflux's low-RAM mode (peak 9.75 GB, no swap growth); see `docs/simulator-report.md` section 9, step 6.
- **Raising the GPU memory ceiling** (`sudo sysctl iogpu.wired_limit_mb=14336`, owner runs it, resets on restart): only if a measured model is just over the limit.
- **SDXL inpainting (B2) was back in the test** as an old baseline (on disk). The instructor noted that LoRA on SDXL is not worthless, but hard to diagnose; same LoRA rule applies. **Dropped 2026-11-18** by the owner after it failed all five changes in practice; fine-tuning it stays an option only if time allows.
- **Face-builder face prompts: template or LLM?** Resolved 2026-11-26 (ADR 0016): code fills approved phrases into the short training-style prompt. Earlier leaning: a fill-in template from the chosen traits (free, repeatable, testable); the agent's judgment goes in checking the generated face and retrying, not in writing the prompt.
- **Licenses:** Qwen-Image-2.1 is research/non-commercial and FLUX 3 Image Klein is free under $5M revenue. Confirmed OK for this course project by the instructor on 2026-11-18 (recorded in `sim/model_register.json`).
- **LoRA, only if needed:** for "close but failed" visible changes, synthetic pairs only, pipeline check first. Whether mflux's paired (before/after) training works for FLUX.2 klein 4B is UNVERIFIED.

## From the instructor's feedback (2026-11-18): decided in `/grill-with-docs` the same day
Recorded in `GLOSSARY.md`, ADR 0001 and 0002 (amended) and ADR 0006. In short:
- **Face set:** face-02 (woman, early 20s), face-05 (woman, mid 40s) and a new face-06 (man, early-to-mid 20s), as in `docs/face-prompt-template.md`. face-01, face-03, face-04 and the practice face are dropped. Skin smoother stays a 1-face trial (face-05).
- **Views:** every visible change is illustrated in both the front and the 90-degree profile view, method A included. P-06 goes back to its original name "콧대가 높아짐 / Nose bridge higher" (same id; no ratings exist yet). Profile regions come from profile landmarks, widened toward the background.
- **View switcher:** two buttons, 정면 / 측면. No 3D, no angle slider.
- **Rating:** one rating per face and cell, covering both views; yes needs the change visible in at least one view and every view clean. The note says why.
- **Pass line:** every rated face the cell fits is yes (was 80%). The owner may revisit this.
- **Tuning replaces practice:** blind tuning rounds on face-05 (fits all five), then freeze, batch and a fresh final round on all faces; tuning ratings never count. The practice code is reworked into tuning; the spec lists the practice tests the owner allows to change. Each cell has two edit prompts (front, profile), versioned together.
- **Cells:** P-03.QWEN21, P-06.QWEN21, P-07.FLUX2K4 and P-07.QWEN21 come back for tuning. B2 stays dropped.
- **Target users:** women are the main audience, with men in their 20s increasingly interested. For the report and face choice only, not for wording the user sees.

Still open:
- **Mixing methods across views** (e.g. one method for the front and another for the profile). The owner will explain what they mean once front and profile results from the methods differ.
- **Face builder and own-photo upload** must also produce a profile view (ADR 0002 and 0006); how is for their own grill sessions. Face builder resolved 2026-11-26: the profile is an edit of each passing front (ADR 0016).
- **Colour matching on profiles:** the ring just outside a profile region lies partly on the background; whether the fit still works is UNVERIFIED.

## Resolved in the chat-agent grill (2026-11-20)
Recorded in ADR 0009-0012 and `GLOSSARY.md`.
- **kb_search method:** gone. Approved source pages go into the prompt with API citations; no search, no RAG (ADR 0009).
- **CLAUDE.md exception for the Tool Runner:** not needed. Each turn is a hand-written loop (ADR 0012, supersedes ADR 0004).
- **Adult self-check gate:** replaced by the birth date at signup (ADR 0010).
- **Test-case outline:** to be rewritten for the new design in the chat-agent spec (ADR 0012).

Still open:
- What the instructor meant by "개인 건강 프로필에 대한 검증". Our reading (check the profile, never judge it) is in ADR 0010; the owner checks it with the instructor.
- The crisis numbers (109, 112/119) are re-checked on the official site before they go into the strings file.

## From the sample-face and ADR 0008 grill (2026-11-24)
- **More rated faces?** The set stays at three (face-02, face-05, face-06). Decide before the final round starts whether to add faces: more faces give more evidence per cell (contouring has 2 fitting faces, skin smoother 1), but each one adds a face to make and register and more final-round rating. Only the tuning face (face-05) is needed before then. If faces are added, they use `docs/sample-face-prompts-v2.md`.
