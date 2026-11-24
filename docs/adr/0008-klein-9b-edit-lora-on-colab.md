---
status: accepted (resumed 2026-11-22; paused 2026-11-20 to 2026-11-22; updated 2026-11-24 after the pipeline check and the first full run)
---

# Improve illustrations with FLUX.2 klein 9B and 4B edit LoRAs trained on Colab, capped by compute units

After tuning round 1 (1 yes out of 18 on face-05) the instructor gave three directions (2026-11-19): stop once illustrations are at least not distorted and present the effort; fall back to ChatGPT for image editing if the local results are too weak; or rent a big GPU (Google Colab Pro+) and fine-tune, naming "Qwen3.8-27B with QLoRA" and about 30-40 hours of compute. We decided to rent Colab Pro+ and train edit LoRAs for **FLUX.2 klein 9B** and **FLUX.2 klein 4B**, because it gives real image-model work to present while keeping the agent features on schedule. Model size is tested directly: 4B vs 9B, as-is vs LoRA. The first version was time-boxed to 5 working days; on 2026-11-22 the owner replaced the day slots with ordered stages and a compute-unit cap, because the owner works faster than the day estimates.

**Paused 2026-11-20, resumed 2026-11-22.** The pause was meant to last until the chat agent v1 report was reviewed. The owner resumed early, once the training pairs were done (ADR 0003), and the LoRA work now runs alongside chat agent v1. Until a change has a chosen method, the demo keeps its placeholder illustration (ADR 0011).

## What the instructor's suggestion was taken to mean
Research on 2026-11-19/20 (sources in `docs/direction-brief-2026-11-19.md` and below) found that Qwen3.8-27B takes text, images and video in but outputs **text only**, so it cannot edit a face; QLoRA is a technique for language models, while image-editing models are tuned with plain LoRA; and an edit LoRA typically needs 50-200 pairs and about 1-4 GPU-hours, not 30-40. The suggestion is read as "fine-tune a bigger image-editing model with LoRA on a cloud GPU". The owner sends the instructor a one-line check, but the work does not wait for the reply.

## Which changes get a LoRA (done 2026-11-20)
klein 9B was run as it is on face-05 in blind tuning rounds. The nose (P-06) became a yes after prompt changes; on P-01 the eyebrows kept thickening and on P-03 the lips kept overshooting, whatever the wording. So **P-01 (upper-eyelid crease appears)** and **P-03 (lips fuller)** get edit LoRAs: the 2-change limit is used up.

## Plan (revised 2026-11-22)
Four edit LoRAs: P-01 and P-03, each for klein 4B and klein 9B. Stages run in order, without day slots:
1. **Setup and pipeline check.** Buy Colab Pro+, set up ostris ai-toolkit, download klein-base 4B and 9B on Colab only (licenses read and recorded first). Train a tiny 9B run, load it with mflux on the Mac and edit face-05. If mflux cannot load it or it has no or a bad effect on the 4-bit distilled build, try one file conversion, time-boxed to about 1 hour; if that fails, **LoRA cells generate on Colab** with the full-precision model and the images are downloaded and rated as usual. **Passed 2026-11-23; see "Pipeline check result" below.** Generation stays on the Mac, and neither the conversion nor the Colab fallback was needed.
2. **Train.** Both models train on Colab with the same tool and the same pairs (generation stays on the Mac where the pipeline check passed). One LoRA per change and model, trained on all 50 pairs of that change, front and profile together. The rated faces are never in training, so they are the held-out test. Each pair's caption is one short English instruction per change and view (the profile one names the side view); the LoRA cell's edit prompts are exactly these captions.
3. **Tune and freeze.** Blind tuning rounds on face-05, as for every cell. They start only after the remade face-05 is registered (ADR 0013). Each run saves a few checkpoints; tuning picks the checkpoint and the LoRA strength. If every checkpoint fails, one retrain per LoRA with changed settings is allowed. Among the settings that show the change, tuning prefers the one with the **least side effect** (see "Accepted side effects" below). A frozen LoRA cell fixes the checkpoint, the strength and the edit prompts together.
4. **Final round and write-up.** One final round for the whole simulator (ADR 0001): the LoRA cells plus every other cell (P-01/P-03 as-is, P-06, P-07, P-08) the owner freezes before it starts. Unfrozen cells are dropped from it.

**Stop rule:** training stops once Colab use reaches about **400 units**, or earlier when the owner calls the freeze. A LoRA cell not frozen by then is dropped from the final round; its tuning results still go in the presentation. No training once the final round starts.

**Not in this round:** the two downloaded consistency LoRAs (dx8152 for 9B, lrzjason for 4B). Stacking them on an edit LoRA would mix two effects and double the tuning. They stay a "later, if time" option, with more fine-tuning, other models and the deferred local no-mask round.

**Cost:** Google Colab Pro+, about USD 49.99 for one month (500-600 compute units, expiring after 90 days; third-party figures, to be confirmed on Google's page at sign-up), approved by the owner on 2026-11-20. Estimate for four LoRAs: 4-16 A100 hours, about 10-30 with setup and retries, so about 75-390 units at a third-party rate of roughly 7-13 units per A100 hour (unverified). The owner subscribes and cancels; the spend is logged in `SPEND.md`. A100/H100 are not guaranteed; fallback order A100, H100, L4.

## Considered options
- **Fine-tune Qwen3.8-27B with QLoRA as named.** Rejected: it outputs text only, so it cannot produce an illustration.
- **ChatGPT as the simulator's editor.** Rejected: it worked well in an earlier check, but it would reduce the image work to "tried local models, then used an external model". ChatGPT is still used to make training pairs (ADR 0003).
- **Stop at "not distorted" with the current local methods.** Kept only as the fallback outcome: whatever the LoRAs do not fix stays at its best local result.
- **Qwen-Image-Edit-2511 (about 20B) or Qwen-Image-2.1 on Colab.** Not chosen: 2511 can only train and generate on Colab and is the heaviest to train; Qwen-Image-2.1 is already run locally. klein 9B shares its family, pair format and tools with the Mac's 4B, has the best-documented edit-LoRA training (Black Forest Labs' own guide), and runs on the Mac. Screening all three as-is was offered and turned down to save time, on the instructor's advice to pick one model.
- **FLUX 3 Image Klein (5.6B) as the trained model.** Not chosen: the owner's reading found it about on par with or worse than klein 4B, and mflux cannot train it.
- **4B LoRA trained on the Mac with mflux** (the first plan). Replaced 2026-11-22: mflux's paired edit training for klein is unverified, and training both models with the same tool on Colab gives the fairest 4B vs 9B comparison for 1-2 extra GPU-hours.
- **Training on the distilled klein, or with Hugging Face diffusers' script.** Not chosen: BFL's guide trains on klein-base with ai-toolkit, distilled models train less well, and the diffusers route means more own code.

## Consequences
- **Two new methods and four new cells**, which follow ADR 0001: klein 4B with an edit LoRA and klein 9B with an edit LoRA, each with a P-01 cell and a P-03 cell. The LoRA is chosen per cell. klein 9B as it is (FLUX2K9) already has its cells. (Corrected 2026-11-24: this line said "four new methods"; the spec and glossary count the same model with an edit LoRA as one method.)
- Licenses for klein-base 4B/9B are read and recorded in `sim/model_register.json` before download, as for every model (klein 9B is likely non-commercial; unverified). If the download is gated, the owner accepts the terms on Hugging Face.
- **klein 9B runs locally (measured 2026-11-20).** The ready-made build `mflux-community/flux2-klein-9b-mflux-q4` (rev `fcbc7528d6b4193cca919390a2a8b5b59e601f65`, 9.54 GB, 4-bit text encoder, transformer and VAE; a community build like QWEN21 and FLUX3K, chosen by the owner over downloading the official weights and quantizing locally) was tested on face-05 front, 1024, 4 steps, guidance 1.0, 1 GB MLX cache limit. Plain mode: 133 s, MLX peak 10.7 GB, swap +2.7 GB (over the 2 GB limit). Low-RAM mode (mflux `MemorySaver`, as QWEN21 uses): 133.6 s, MLX peak 7.6 GB, swap +0 MB, confirmed after a restart; same pixels as plain mode for the same seed. So the 9B methods run on the Mac in low-RAM mode, and Colab is needed only for training (unless the pipeline check fails).
- ~~Unverified until the pipeline check~~ (resolved 2026-11-23): a LoRA trained on klein-base works on the Mac's 4-bit distilled build, and mflux loads ai-toolkit's LoRA files.
- The training faces fit only P-01 and P-03, so a LoRA for another change needs new pairs (ADR 0003).

## Pipeline check result (2026-11-23)
Passed (`lora_runs review-check`, run-01; details in `docs/lora-training-report.md` section 15).
- **Colab:** `pipeline-check`, 9B, P-01, 100 steps, on an A100 80GB: 11 min 20 s, 4.11 units.
- **Loading:** mflux loads the ai-toolkit file (224/224 keys) with no conversion. The LoRA methods load it **unbaked** (`bake_lora=False`). Baked into the 4-bit build, only 52% of the LoRA survived and memory rose to 14.6 GB with 13 GB of swap. Unbaked, the peak was 8.6 GB with no swap, at 143 s per view.
- **Effect on the old face-05:** a visible change that grows with strength (0.5 / 1.0 / 1.5). The eyebrows stay natural (unlike FLUX2K9 as it is), but so far the change is mostly darker lashes.
- **Alpha:** ai-toolkit trained with alpha 128 and stored no alpha in the file, so loaders apply it at full scale. Training and loading agree.
- **Notebook:** Colab now runs Python 3.13, so ai-toolkit's `scipy==1.12.0` pin is skipped and Colab's scipy is kept. A cut-off run can resume from its last checkpoint (UNVERIFIED on Colab that ai-toolkit resumes at the right step).

## First full run (2026-11-24)
run-02, P-01x9B: 2000 steps on an A100 40GB, 3 h 11 min, 24.21 units, 8 checkpoints (steps 250-1750 and final), hashes checked and registered. Units used so far: 28.32 of the 400 cap.

## Accepted side effects (owner, 2026-11-24)
- **P-01:** about half of the P-01 "after" training images also darken or define the lashes.
- **P-03:** about 4 of 25 front "after" images (tf-09, 12, 16, 18) have pinker or glossier lips, and 3 (tf-16, 18, 23) slightly warmer skin.

The owner accepted both: they are subtle next to the eyebrow and lip-overshoot problems they replace, and real "after" photos often show makeup.
- **Tuning** prefers the checkpoint and strength with the least lash change (P-01), or the least colour change (P-03), that still shows the crease or the fuller lips.
- **Rating:** ADR 0001 is clarified, for every method's P-01 and P-03 illustrations. A slight lash darkening or lip tint does not by itself make a no; a mascara or lipstick look does.
- **The write-up** mentions both effects.

Sources (read 2026-11-20): [Qwen/Qwen3.8-27B model card](https://huggingface.co/Qwen/Qwen3.8-27B), [BFL: training FLUX.2 klein LoRAs](https://huggingface.co/blog/black-forest-labs/flux-2-klein-lora), [ostris ai-toolkit](https://github.com/ostris/ai-toolkit), [mflux](https://github.com/filipstrand/mflux), [Colab FAQ](https://research.google.com/colaboratory/faq.html), [Colab GPU unit rates (third-party)](https://mccormickml.com/2024/04/23/colab-gpus-features-and-pricing/).
