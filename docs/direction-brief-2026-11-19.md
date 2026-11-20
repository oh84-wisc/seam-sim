# Direction brief: simulator after the first tuning round (2026-11-19)

Hand-off note from the orchestrator session to the next `/grill-with-docs` session. It records where the illustration simulator stands, the instructor's feedback, and the facts that still need checking. It is not a decision record; decisions go into ADRs.

## Where the simulator stands
- Simulator v2 is built and committed (`cadac3f`; report: `docs/simulator-v2-report.md`). Two views (front, profile), face-05 is the tuning face, face-02 and face-06 are registered and approved.
- Tuning round 1 (all 18 unfrozen cells on face-05, front and profile) ran on 2026-11-19. The owner rated it: **1 yes (P-08 skin, FLUX3K), 17 no**. Notes are in `sim/results/ratings.json` (git-ignored).
- What the notes showed:
  - **Seams and overlapping outlines** (most common): the AI output was pasted back only inside a tight region, so a moved outline (nose bridge, jaw) was cut off at the region edge and the old outline stayed outside it.
  - **Too weak or colour only:** QWEN21 especially (4 of 5 cells showed almost nothing).
  - **Wrong direction or side effects:** method A cannot make a nose higher from the front; FLUX2K4 did not narrow the jaw from the front; brown pupils, a changed mouth position.
  - **Overdone side views:** method A's side-view lips (amount 0.15), FLUX2K4 lips.
- **Comparison test** (FLUX2K4, face-05, nose and jaw, both views; scratch only, not in the manifest): today's mask vs no mask vs a loose mask, with today's prompts, procedure-name prompts and anatomy-word prompts.
  - A loose or bigger, softer mask removed the seams. No mask also gave whole, natural outlines, but enlarged the nose tip and slightly changed skin texture and tone.
  - Procedure-name prompts gave the biggest nose change but exaggerated it (longer nose, bigger tip). Anatomy words were about the same as today's prompts.
  - No version made the front jaw clearly narrower with FLUX2K4.
- **Owner decisions from the paused no-mask interview** (not yet written into ADRs):
  1. ADR 0001 condition 3 becomes: small whole-photo differences (tone, lighting, skin texture) are fine, as in real before-and-after photos; another feature visibly changing shape, size or colour is a no. Prompt wording will also be tried to reduce side effects.
  2. All AI methods (FLUX3K, FLUX2K4, QWEN21) edit the whole photo, with no paste-back; QWEN21 no longer gets the mask as input. Method A is unchanged.
  3. For AI methods, the change outside the region is measured and recorded but never fails or retries; method A keeps the strict check. AI methods therefore get one attempt per view.
  4. Colour matching stays, measured on everything outside the region and applied to the whole output.
  5. F0 decision D73 stays: no surgery or procedure names in edit prompts; any other wording is allowed.
  - Open: how to record it (proposed: amend ADR 0001 and add ADR 0007) and the code change. This is being finished in the orchestrator session.
- Owner rulings on 2026-11-19: a side view where the change is subtle but correct counts as yes. The owner accepts local-model limits and decides when tuning is enough.

## Instructor feedback (owner's account, 2026-11-19)
- Stop tuning once illustrations are at least **not distorted or strange**, and present the effort made to improve the local models. On a MacBook Pro with about 18 GB, with few local model candidates, stopping at that point is reasonable. If even that point is hard to reach, show the near-best results and move on.
- If the local results are too weak, the project is hard to use as a portfolio piece. The fallback would be editing images with ChatGPT, which worked easily in an earlier check, but then two weeks of local-model work would reduce to "tried, gave up, used an external model", and the portfolio focus would shift entirely to the agent features.
- Model size and model choice matter. The instructor recommended **Google Colab Pro+** (A100 or H100) and trying **fine-tuning with QLoRA on Qwen3.8-27B**, which he named as a much better option for the image work (not for the chat agent), estimating about 30-40 hours of the plan's compute. He suggested treating Colab as a kind of backend for the project. If Qwen3.8-27B could run on the Mac (for example quantized), it would also count as a local model.
- The owner wants to try this: it gives more substantial portfolio work and more to present than the ChatGPT fallback.

## Facts checked so far (quick web search, 2026-11-19; re-check before deciding)
- **Qwen3.8-27B exists** (released August 2026, Apache 2.0 by most sources, official weights at `Qwen/Qwen3.8-27B` on Hugging Face). It is a **vision-language model: it takes text, images and video as input and outputs text only.** It cannot produce an edited image. So "QLoRA on Qwen3.8-27B" cannot directly improve image editing. Possible uses in the image pipeline would be judging illustrations (spotting distortion), writing or refining edit prompts, or checking fit; image editing itself needs an image-editing model (for example Qwen-Image-Edit or a FLUX editing model), which would be fine-tuned with LoRA rather than QLoRA. **Confirm with the instructor what he meant.**
- **Colab pricing (third-party sources, they disagree):** Pro+ about USD 49.99/month with 500 (one source says 600) compute units; an A100 uses about 5.4 units/hour (40 GB) to 7.5 units/hour (80 GB), so roughly 65-110 A100 hours per month; no published unit rate for H100; Pro+ sessions run up to 24 hours. **Check Google's live pricing page while logged in.**
- Sources: [NVIDIA NGC catalog](https://catalog.ngc.nvidia.com/orgs/nim/qwen/models/qwen3.8-27b/), [Featherless](https://featherless.ai/models/Qwen/Qwen3.8-27B), [Hugging Face Qwen/Qwen3.8-27B](https://huggingface.co/Qwen/Qwen3.8-27B), [Unsloth](https://www.unsloth.ai/models/qwen3.8-27b), [McCormick ML: Colab GPUs features and pricing](https://mccormickml.com/2024/04/23/colab-gpus-features-and-pricing/), [Google Workspace update on Colab Pro/Pro+](https://workspaceupdates.googleblog.com/2024/06/google-workspace-colab-pro-and-colab-pro-plus.html).

## Constraints the next session must respect
- **ADR 0003:** no real patient photos, including before-and-after photos posted online; any fine-tuning uses synthetic pairs only (AI-generated faces, labeled fictional).
- **Paid services** (Colab Pro+) need the owner's approval with provider, purpose and rough cost first, and the spend recorded in `SPEND.md` (not created yet).
- Training-data source: if synthetic pairs are made with ChatGPT edits, check OpenAI's terms on using outputs to train other models.
- Medical-safety and data rules in `CLAUDE.md` apply unchanged (labels, wording, no predictions, logs local).

## Questions for the next session
1. What did the instructor mean by Qwen3.8-27B for "the image stuff", given it outputs text only?
2. Which image-editing model would be fine-tuned, how (LoRA on Colab), with how many synthetic pairs per visible change, made how?
3. Where does the fine-tuned model run: Colab as a backend during generation only (the simulator tab shows pre-made illustrations, so a live demo does not need Colab), or on the Mac (does mflux load such a LoRA for the models we run)?
4. Is the cost and time worth it against the ChatGPT fallback and against stopping at "not distorted"? What is the stopping rule for the fine-tuning attempt?
