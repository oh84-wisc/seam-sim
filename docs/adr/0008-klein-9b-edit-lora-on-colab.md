---
status: paused (2026-11-20)
---

# Improve illustrations with FLUX.2 klein 9B and edit LoRAs on Colab, time-boxed to 5 days

After tuning round 1 (1 yes out of 18 on face-05) the instructor gave three directions (2026-11-19): stop once illustrations are at least not distorted and present the effort; fall back to ChatGPT for image editing if the local results are too weak; or rent a big GPU (Google Colab Pro+) and fine-tune, naming "Qwen3.8-27B with QLoRA" and about 30-40 hours of compute. We decided to rent Colab Pro+ and train edit LoRAs for **FLUX.2 klein 9B**, with a **FLUX.2 klein 4B** LoRA trained on the Mac alongside, within **at most 5 working days**, because it gives real image-model work to present while keeping the agent features on schedule. Model size is tested directly: 4B vs 9B, as-is vs LoRA.

**Paused 2026-11-20** while chat agent v1 is built. The 5-working-day clock has not started, and Colab Pro+ is not bought until work resumes. It resumes once the owner has reviewed the chat agent v1 report. Until then the demo uses placeholder illustrations (ADR 0011).

## What the instructor's suggestion was taken to mean
Research on 2026-11-19/20 (sources in `docs/direction-brief-2026-11-19.md` and below) found that Qwen3.8-27B takes text, images and video in but outputs **text only**, so it cannot edit a face; QLoRA is a technique for language models, while image-editing models are tuned with plain LoRA; and an edit LoRA typically needs 50-200 pairs and about 1-4 GPU-hours, not 30-40. The suggestion is read as "fine-tune a bigger image-editing model with LoRA on a cloud GPU". The owner sends the instructor a one-line check, but the work does not wait for the reply.

## Plan and limits
- **Day 1:** run klein 9B as it is on face-05 (both views, whole-photo editing per ADR 0007) as a blind tuning round. Changes rated no get an edit LoRA: **at most 2** (if more fail, the owner picks the ones most wanted in the demo). If every change passes as-is, one LoRA is still trained, on the owner's lowest-confidence change, for the comparison.
- **Days 2-4:** make training pairs (ADR 0003), train, tune. The 9B LoRA trains on Colab. The 4B LoRA trains on the Mac with mflux after a ~30-minute speed test; if one run would take longer than one night, it trains on Colab instead and still generates on the Mac. **Hard cut at the end of day 4:** a LoRA cell not frozen by then is dropped from the final round; its tuning results still go in the presentation.
- **Day 5:** the final round and the write-up only; no new training.
- **Where 9B illustrations are made:** one memory test on the Mac (peak memory, swap). If it fits, 9B cells run locally; otherwise they run on Colab and the images are downloaded. Illustrations are pre-made, so the demo never calls Colab live.
- **Cost:** Google Colab Pro+, about USD 49.99 for one month (500-600 compute units, expiring after 90 days; third-party figures, to be confirmed on Google's page at sign-up), approved by the owner on 2026-11-20. Estimated use: about 75-150 units (10-20 A100 hours). The owner subscribes and cancels; the spend is logged in `SPEND.md`. A100/H100 are not guaranteed; fallback order A100, H100, L4.
- **Later, only if time is left:** more fine-tuning, other models, or the deferred local no-mask round on the existing methods.

## Considered options
- **Fine-tune Qwen3.8-27B with QLoRA as named.** Rejected: it outputs text only, so it cannot produce an illustration.
- **ChatGPT as the simulator's editor.** Rejected: it worked well in an earlier check, but it would reduce the image work to "tried local models, then used an external model". ChatGPT is still used to make training pairs (ADR 0003).
- **Stop at "not distorted" with the current local methods.** Kept only as the fallback outcome: whatever the LoRAs do not fix stays at its best local result.
- **Qwen-Image-Edit-2511 (about 20B) or Qwen-Image-2.1 on Colab.** Not chosen: 2511 can only train and generate on Colab and is the heaviest to train; Qwen-Image-2.1 is already run locally. klein 9B shares its family, pair format and tools with the Mac's 4B, has the best-documented edit-LoRA training (Black Forest Labs' own guide), and might run on the Mac afterwards. Screening all three as-is was offered and turned down to save time, on the instructor's advice to pick one model.
- **FLUX 3 Image Klein (5.6B) as the trained model.** Not chosen: the owner's reading found it about on par with or worse than klein 4B, and mflux cannot train it.

## Consequences
- Three new methods become new cells and follow ADR 0001 unchanged: klein 9B as it is, klein 9B with an edit LoRA, klein 4B with an edit LoRA. A LoRA's strength is frozen together with the cell's edit prompts.
- Licenses for klein 9B and klein-base 4B/9B are read and recorded in `sim/model_register.json` before download, as for every model (klein 9B is likely non-commercial; unverified).
- **klein 9B runs locally (measured 2026-11-20).** The ready-made build `mflux-community/flux2-klein-9b-mflux-q4` (rev `fcbc7528d6b4193cca919390a2a8b5b59e601f65`, 9.54 GB, 4-bit text encoder, transformer and VAE; a community build like QWEN21 and FLUX3K, chosen by the owner over downloading the official weights and quantizing locally) was tested on face-05 front, 1024, 4 steps, guidance 1.0, 1 GB MLX cache limit. Plain mode: 133 s, MLX peak 10.7 GB, swap +2.7 GB (over the 2 GB limit). Low-RAM mode (mflux `MemorySaver`, as QWEN21 uses): 133.6 s, MLX peak 7.6 GB, swap +0 MB, confirmed after a restart; same pixels as plain mode for the same seed. So the 9B methods run on the Mac in low-RAM mode, and Colab is needed only for training. Two consistency LoRAs were also downloaded and hash-checked as candidates (`dx8152/Flux2-Klein-9B-Consistency` V2 and `lrzjason/Consistance_Edit_Lora` 4B file, both Apache-2.0); whether to use them is not decided yet.
- Unverified until tested: mflux-train speed on the Mac, whether a LoRA trained on klein-base works on the distilled klein used for generating, and the file format mflux needs for a LoRA trained with other tools.

Sources (read 2026-11-20): [Qwen/Qwen3.8-27B model card](https://huggingface.co/Qwen/Qwen3.8-27B), [BFL: training FLUX.2 klein LoRAs](https://huggingface.co/blog/black-forest-labs/flux-2-klein-lora), [ostris ai-toolkit](https://github.com/ostris/ai-toolkit), [mflux](https://github.com/filipstrand/mflux), [Colab FAQ](https://research.google.com/colaboratory/faq.html), [Colab GPU unit rates (third-party)](https://mccormickml.com/2024/04/23/colab-gpus-features-and-pricing/).
