---
status: accepted (resumed 2026-11-22; paused 2026-11-20 to 2026-11-22)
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
1. **Setup and pipeline check.** Buy Colab Pro+, set up ostris ai-toolkit, download klein-base 4B and 9B on Colab only (licenses read and recorded first). Train a tiny 9B run, load it with mflux on the Mac and edit face-05. If mflux cannot load it or it has no or a bad effect on the 4-bit distilled build, try one file conversion, time-boxed to about 1 hour; if that fails, **LoRA cells generate on Colab** with the full-precision model and the images are downloaded and rated as usual.
2. **Train.** Both models train on Colab with the same tool and the same pairs (generation stays on the Mac where the pipeline check passed). One LoRA per change and model, trained on all 50 pairs of that change, front and profile together. The rated faces are never in training, so they are the held-out test. Each pair's caption is one short English instruction per change and view (the profile one names the side view); the LoRA cell's edit prompts are exactly these captions.
3. **Tune and freeze.** Blind tuning rounds on face-05, as for every cell. Each run saves a few checkpoints; tuning picks the checkpoint and the LoRA strength. If every checkpoint fails, one retrain per LoRA with changed settings is allowed. A frozen LoRA cell fixes the checkpoint, the strength and the edit prompts together.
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
- Four new methods become new cells and follow ADR 0001 unchanged: klein 9B with the P-01 or P-03 edit LoRA, and the same for klein 4B. klein 9B as it is (FLUX2K9) already has its cells.
- Licenses for klein-base 4B/9B are read and recorded in `sim/model_register.json` before download, as for every model (klein 9B is likely non-commercial; unverified). If the download is gated, the owner accepts the terms on Hugging Face.
- **klein 9B runs locally (measured 2026-11-20).** The ready-made build `mflux-community/flux2-klein-9b-mflux-q4` (rev `fcbc7528d6b4193cca919390a2a8b5b59e601f65`, 9.54 GB, 4-bit text encoder, transformer and VAE; a community build like QWEN21 and FLUX3K, chosen by the owner over downloading the official weights and quantizing locally) was tested on face-05 front, 1024, 4 steps, guidance 1.0, 1 GB MLX cache limit. Plain mode: 133 s, MLX peak 10.7 GB, swap +2.7 GB (over the 2 GB limit). Low-RAM mode (mflux `MemorySaver`, as QWEN21 uses): 133.6 s, MLX peak 7.6 GB, swap +0 MB, confirmed after a restart; same pixels as plain mode for the same seed. So the 9B methods run on the Mac in low-RAM mode, and Colab is needed only for training (unless the pipeline check fails).
- Unverified until the pipeline check: whether a LoRA trained on klein-base works on the 4-bit distilled builds the Mac runs, and whether mflux loads ai-toolkit's LoRA files.
- The training faces fit only P-01 and P-03, so a LoRA for another change needs new pairs (ADR 0003).

Sources (read 2026-11-20): [Qwen/Qwen3.8-27B model card](https://huggingface.co/Qwen/Qwen3.8-27B), [BFL: training FLUX.2 klein LoRAs](https://huggingface.co/blog/black-forest-labs/flux-2-klein-lora), [ostris ai-toolkit](https://github.com/ostris/ai-toolkit), [mflux](https://github.com/filipstrand/mflux), [Colab FAQ](https://research.google.com/colaboratory/faq.html), [Colab GPU unit rates (third-party)](https://mccormickml.com/2024/04/23/colab-gpus-features-and-pricing/).
