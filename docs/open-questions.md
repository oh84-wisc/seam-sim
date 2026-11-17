# Open questions

Not decided. Nothing here is in scope until the owner decides it in a `/grill-with-docs` session.

## Feature ideas (order agreed 2026-11-16: 1 → 2 → 3)
1. **Simulator on prepared sample faces, plus the review viewer and the simulator tab.** This is the base and the only feature being specced now. Its input is the face input (ADR-0002). Decisions from 2026-11-17 are in `docs/proposal.md` section 9.
2. **Face builder** (own spec, after feature 1). It records the chosen traits as face traits, so the fit rule applies to it unchanged. A start pop-up where the user picks traits with icons or example images: gender; age 20s/30s/40s/50s/60s/70+; face fullness; traits such as double eyelid, aquiline nose, facial asymmetry. An agent turns the choices into a prompt, calls an image generator, checks the result (one frontal face, landmarks found), shows one or several candidates for the user to pick, then hands over to the simulator.
   - Open: which image API. The ChatGPT app has no API, so likely OpenAI's paid image API. Ask the owner with provider, purpose and rough cost before any call.
   - Open: how reliably traits can be controlled, and the check/retry step.
   - Fit to the instructor's agent criteria: **best of the ideas**. It has a real judge-and-retry loop over 3+ tools, and it is measurable (check pass rate, trait match).
3. **Own-photo upload** (procedure buttons applied to the user's photo), only if time allows.
   - Open: privacy (local only, no external API, not stored after the session); the FLUX.1 Kontext license bans "biometric processing"; F0 never tested real faces.
   - Fit: low. Same pipeline as (1), so no added judgment, and the highest risk.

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
- ChatGPT sample faces (6: 5 rated + 1 practice), saved in `sim/data/faces/`: when they are ready, and their checks (adult-looking, no resemblance to a real person, prompt and date recorded, OpenAI terms noted).
- `CLAUDE.md` needs a stated exception to "avoid high-level abstractions" for the agent loop (SDK Tool Runner); not for the UI.

## From the simulator grill (2026-11-17)
- **Ultherapy/Thermage is a trial.** If no method makes a usable "skin texture smoother" illustration, it is dropped and four treatments remain.
- **Treatment picker layout is a placeholder.** "One button per treatment, under the face" is not final; only "unfit treatments shown as unavailable with a neutral reason" is decided.
- **Qwen-Image-Edit-2511 on 18 GB:** unlikely to fit. In F0, FLUX.1 Kontext (12B) at 4-bit already peaked at 18.5 GB, swapped 6.8 GB and took 18 min per image (`docs/F0-findings.md`); 2511 is 20B. Owner to decide: skip the local try and include it only in a cloud spot check, or still measure it locally.
- **Qwen-Image-2.1 on 18 GB is also uncertain.** F0 did not run it because its documented memory need was too large; mflux's 4-bit with the small text encoder may change that. Measure on the practice face first.
- **Raising the GPU memory ceiling** (`sudo sysctl iogpu.wired_limit_mb=14336`, owner runs it, resets on restart): only if a measured model is just over the limit.
- **SDXL inpainting (B2) is back in the test** as an old baseline (on disk). The instructor noted that LoRA on SDXL is not worthless, but hard to diagnose; same LoRA rule applies.
- **Face-builder face prompts: template or LLM?** Decide in the face-builder grill. Leaning: a fill-in template from the chosen traits (free, repeatable, testable); the agent's judgment goes in checking the generated face and retrying, not in writing the prompt.
- **Licenses (UNVERIFIED legal reading):** Qwen-Image-2.1 is research/non-commercial and FLUX 3 Image Klein is free under $5M revenue; both look fine for a non-commercial course project. Confirm with the instructor.
- **LoRA, only if needed:** for "close but failed" visible changes, synthetic pairs only, pipeline check first. Whether mflux's paired (before/after) training works for FLUX.2 klein 4B is UNVERIFIED.
