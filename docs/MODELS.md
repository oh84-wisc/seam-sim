> **Reference only (archived from F0).** This is the old F0 model register, kept for the pinned revisions and SHA-256 hashes needed to re-download a model. Much of it is outdated: it describes the F0 plan, approval steps (D-numbers, S-steps) and models we no longer use. Currently used: M-0 MediaPipe landmarker, the Noto Sans KR font, and M-2 SDXL inpainting (B2). R&D candidates for weeks 1-2 (see `docs/proposal.md`): M-3 FLUX.2 klein (on disk), FLUX.1 Kontext and Qwen-Image (not on disk; each needs a 4-bit build and the owner's approval before download). Not used: M-1 SDXL base (deleted; faces now come from ChatGPT). Weights live in `sim/models/` (git-ignored).

# MODELS.md - F0 model and package register (step S1)

Last updated 2026-11-11 (S5e). **Downloaded so far: Python packages, the MediaPipe landmark model, the Noto Sans KR font and the SDXL base checkpoint (M-1). No other image-model weights have been downloaded.** Weight hashes below are the SHA-256 values the Hugging Face (HF) server reports (LFS `oid`), read from public metadata on 2026-11-10; they are **expected** values. After each approved download a local SHA-256 is computed and compared, and the "verified" line is filled in. Anything marked UNVERIFIED is a guess or hearsay and says how to check.

Rules (spec 7, 11 S1, D30, amended by D35/A1): safetensors only (one exception: `face_landmarker.task`), original publisher only (two owner-approved exceptions: M-2 and M-3), no `trust_remote_code`, offline mode after download, owner approval per download. HF login is done by the owner in their own terminal; the agent never reads the token (none was read or needed so far: all calls were anonymous).

## 1. Python packages
Environment: uv-managed CPython 3.12.15 in `.venv` (system Python 3.14 not used). All versions pinned in `f0/requirements.lock` (hash-pinned since S2: `uv pip compile --generate-hashes`, 72 packages, 1,594 hashes covering all platform wheels; inputs in `f0/requirements.in`; `uv pip sync --require-hashes --dry-run` reports no changes; closes Q23).

| Package | Version | License | Source | Retrieved | Approval |
|---|---|---|---|---|---|
| mediapipe | 1.2.2 | Apache-2.0 (wheel metadata) | PyPI | 2026-11-10 | task instruction |
| mflux | 0.24.0 | MIT | PyPI | 2026-11-10 | D36 |
| diffusers | 0.42.1 | Apache-2.0 | PyPI | 2026-11-10 | D36 |
| psutil | 7.2.2 | BSD-3-Clause | PyPI | 2026-11-10 | D36 |
| mlx 0.32.4, torch 2.15.0, transformers 5.22.2, huggingface-hub 1.33.0, safetensors 0.8.0, numpy 2.5.4, opencv (contrib 5.0.0.93 and python 5.0.0.93), pillow 13.0.0, others | see lock | various | PyPI | 2026-11-10 | dependencies of the above |

Findings:
- **MediaPipe 1.2.2 has only the Tasks API** (`FaceLandmarker`); `mp.solutions.face_mesh` is gone. The wheel has no model, hence M-0. Landmark index groups in `REGIONS_PROPOSAL.md` come from the package's `FaceLandmarksConnections`.
- **No `trust_remote_code` anywhere in mflux** (grep of the installed package: 0 hits). mflux contains `torch.load(..., weights_only=False)` (a pickle-capable path) in `weight_loader.py`, but only the `torch_checkpoint` loading mode reaches it, and only the depth_pro model uses that mode (grep). It is **not** reachable for FLUX.2, Kontext or Qwen-Image-2.1 (safetensors). Two other `torch.load` calls (hed, openpose) are for ControlNet helpers we do not use. Recheck after any mflux upgrade.
- mflux **downloads weights itself on first use** from HF unless given a local path. Plan: download a pinned revision to `f0/models/` (after approval), pass the local path with `--model` and `--base-model`, and run with offline switches on, so nothing is fetched at run time.
- mflux has its own revision pins for built-in repos; they match what is recorded here: `black-forest-labs/FLUX.2-klein-4B` `e7b7dc27...`, `black-forest-labs/FLUX.1-Kontext-dev` `24e9dedc...`, `Qwen/Qwen-Image-2.1` `d26bb612...`. The community repo `mlx-community/FLUX.2-Klein-4B-4bit` is **not** pinned by mflux; our local copy is.
- Some mflux options pull in **third-party** weights (`--small-text-encoder` uses `AiArtLab/*` adapters and an HTTP range request). They are **not used** in F0 (base publishers only).

## 2. Models

### M-0 MediaPipe Face Landmarker - DOWNLOADED (approved D35c/D36)
- Source: `https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task` (Google, original). Retrieved 2026-11-10 to `f0/models/mediapipe/face_landmarker.task`.
- Size 3,758,596 bytes. **SHA-256 (local) `64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff`.** The server's MD5/ETag `b0e7274907a1644404fef66b28dd6d85` matches the local MD5, so the file is the one Google serves (Google publishes no SHA-256; this is the pinned value from now on). Last modified at source 2023-05-03.
- Format: zip bundle of `face_detector.tflite`, `face_landmarks_detector.tflite`, `face_blendshapes.tflite`, `geometry_pipeline_metadata_landmarks.binarypb`. Not safetensors (owner exception D35c). TFLite is a flat-buffer format, not pickle, but it is not "safetensors-verified" either.
- License: Apache-2.0 per the MediaPipe package/model card (the model card page itself was not read; verify when needed). Runs on CPU locally; no network.

### M-1 SDXL text-to-image (faces) - DOWNLOADED 2026-11-10 (approved D37)
- Source: `https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0` (Stability AI, original). **Revision `462165984030d82259a11f4367a4eed129e94a7b`** (2023-10-30). Downloaded anonymously (`token=False`; no token read or used) to `f0/models/sdxl-base/`.
- File `sd_xl_base_1.0.safetensors` (fp16 single file), 6,938,078,334 bytes. **SHA-256 (local) `31e35c80fc4829d14f90153f4c74cd59c90b779f6afe05a74cd6120b893f7e5b` = expected value, match.** Safetensors header checked: 2,515 tensors, all F16, data offsets consistent with file size (no trailing payload), opens with the `safetensors` library; embedded metadata names it "Stable Diffusion XL 1.0 Base", StabilityAI, license CreativeML Open RAIL++-M.
- Also downloaded (small, same revision, needed to load a single-file checkpoint offline because it carries no tokenizer or configs; about 3 MB): `model_index.json`, `scheduler/scheduler_config.json`, `tokenizer*/{merges.txt,vocab.json,special_tokens_map.json,tokenizer_config.json}`, `text_encoder*/config.json`, `unet/config.json`, `vae/config.json`, `LICENSE.md`. Their SHA-256 values are in `f0/models/sdxl-base/SHA256SUMS_configs.txt`. No code files, no weights. This is a small addition beyond the approved file; I disclosed it in chat.
- License: CreativeML Open RAIL++-M. Attachment A forbids use **"to provide medical advice and medical results interpretation"** and exploiting or harming minors. F0 does neither (labeled illustrations of AI adult faces), but the product later shows procedure images; raise with owner/instructor. Not legal advice.
- Use: text-to-image. Runner: `diffusers` 0.42.1 `StableDiffusionXLPipeline.from_single_file(..., config=<local dir>, local_files_only=True)` on PyTorch MPS, float16, offline switches on (`HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`). Loads in about 70 s; one 1024 x 1024 image at 30 steps takes about 80-200 s on this Mac (S2 measurements, `f0/faces.json` `generation_seconds`). It did not crash, but memory is tight: during six S2 generations the MPS driver counter reached about 18 GB (all RAM) and swap grew 1.3-4.6 GB per image (see `results/S2_GATE.md`, Q27); this bears on B2 (same architecture).

### M-2 SDXL inpainting (B2) - DOWNLOADED 2026-11-11 (approved D51), verified
- Source: `https://huggingface.co/diffusers/stable-diffusion-xl-1.0-inpainting-0.1`, Hugging Face `diffusers` org. Revision `115134f363124c53c7d878647567d04daf26e41e` (2023-09-03). Ungated.
- **Departure from "original publisher" (owner exception D35b):** it is a fine-tune of Stability's SDXL base (tags: `base_model:finetune:stabilityai/stable-diffusion-xl-base-1.0`) made by the diffusers team, not by Stability. I found no official Stability SDXL inpainting repo (checked the base repo's file list and the HF model search for that name only; absence elsewhere is UNVERIFIED). Risk: weights were produced by a third party; mitigated by safetensors-only, pinned revision/hashes, no remote code (repo has no `.py` files), offline runs.
- Files to take (fp16 variant, safetensors only, verified by header and SHA-256 at download): `unet/diffusion_pytorch_model.fp16.safetensors` 5.135 GB (expected `6470840731e98cc16713ddf3ac7ee458c9fdbcb881a98c6727cd4a938f227d3f`) plus `text_encoder`, `text_encoder_2`, `vae` fp16 files and configs/tokenizers (about 2 GB more; per-file hashes will be written to a `SHA256SUMS` file at download). Total about **7 GB**. The full-precision UNet (10.3 GB, `df858870...2d327`) is not needed.
- **Verified 2026-11-11 (S5d, `scripts/s5d_download_b2.py`):** anonymous download (`token=False`; no token used) of the pinned revision into `f0/models/sdxl-inpaint/` (6.94 GB on disk). Files: the 4 fp16 safetensors (`text_encoder` 246,144,867 B `fc83cf40...ca9cd0`; `text_encoder_2` 1,389,382,884 B `a8622bd4...4d1fd3`; `unet` 5,135,178,560 B `6470840731e9...f227d3f` = the pin above; `vae` 167,335,338 B `4ad62825...d65b3`) plus 14 small files (README.md = model card, model_index.json, scheduler and 3 component configs, 2 x 4 tokenizer files). The expected values for the other three weights were read from the HF LFS metadata for this revision on the day of download (they were not pinned here before); all sizes and all SHA-256 values match; all four safetensors headers parse with payload equal to the tensor offsets. No `.py`, `.bin`, `.pt`, `.pkl`. Full per-file hashes: `f0/models/sdxl-inpaint/SHA256SUMS`. The README was added to the approved list (4.9 KB) to read the recommended settings.
- Settings from the model card (README example): `num_inference_steps=20` ("between 15 and 30 work well"), `guidance_scale=8.0`, `strength=0.99` ("use strength below 1.0"). The card warns that images look less sharp at strength 1.0. Used as is (DECISIONS D55).
- License: OpenRAIL++ (same restrictions as M-1). Use: mask-based inpainting. Runner: `diffusers` `StableDiffusionXLInpaintPipeline`, PyTorch MPS.

### M-3 FLUX.2 [klein] 4B, 4-bit MLX (B1) - DOWNLOADED 2026-11-11 (D48), verified
- Source (owner exception D35a): `https://huggingface.co/mlx-community/FLUX.2-Klein-4B-4bit`. **Pinned revision `1cebb9b45c21ece14a42615b16bf5fa4de9b56da`** (created/updated 2026-05-29). Ungated. Base model recorded as `black-forest-labs/FLUX.2-klein-4B`. License Apache-2.0 (card).
- Size **4.62 GB** (matches the earlier estimate). Files and expected SHA-256 (HF LFS oid):
  - `text_encoder/0.safetensors` 2,135,435,091 B `4e6e8808772e8d2451fb956521d11150521e2dbe26387512c906ec7cca5543af`
  - `text_encoder/1.safetensors` 127,582,109 B `b4290e224bfc0aedce3ff3f500e1dcbf9b7ec6232e755daa1b469d92accaf1f2`
  - `transformer/0.safetensors` 2,145,323,701 B `0834a7f4c1c933b1abbdbad67ece489b60f308d478ffd2c14c73950bb2a43a54`
  - `transformer/1.safetensors` 34,727,730 B `cc06d157e656857a47d429b1869314ccb136b986d43d92792674c3319f6ea560`
  - `vae/0.safetensors` 165,107,912 B `8e83c0cd6c9f697a5966f198ab59470f9db51906ae82adae314f3580792d1cb1`
  - `tokenizer/tokenizer.json` 11,422,650 B `be75606093db2094d7cd20f3c2f385c212750648bd6ea4fb2bf507a6a4c55506`
  - small non-LFS files (index jsons, `tokenizer_config.json`, `chat_template.jinja`, README; `.DS_Store` is skipped)
- Contents check from the file list: only `.safetensors` and JSON/Jinja/text files; **no `.py`, `.pt`, `.bin`, `.pkl`**. Safetensors headers are verified at download (parse header, confirm no non-tensor payload).
- **Community-conversion risk (D35):** an unaffiliated account (`mlx-community`) produced these weights; they are not byte-checkable against Black Forest Labs' files, because quantization changes every tensor. Quality, correctness and honesty of the conversion rest on trust, and the repo could be changed later (hence the pinned revision and local copy). A similarly named repo `mlx-community/flux2-klein-4b-4bit` has **different** hashes for all weight files, so "4-bit klein" builds are not interchangeable; do not mix them. The conversion's quantization settings (bits, group size) must be read from the safetensors metadata/index at download and recorded here; **UNVERIFIED until then**. The repo ships a stray `.DS_Store` (sign of a hand upload).
- **Q11 answered:** yes, a 4-bit MLX build exists (the one above); mflux 0.24.0 supports FLUX.2 klein with editing (`mflux-generate-flux2-edit`, `--model <repo or local path>`, `--base-model`), and its README says community repos such as `mlx-community/flux2-klein-9b-8bit` load by family inference. That the 4B 4-bit repo loads and edits correctly in mflux is **not tested** (needs the download). The official `black-forest-labs/FLUX.2-klein-4B` (bf16, about 16 GB needed, revision `e7b7dc27f91deacad38e78976d1f2b499d76a294`, Apache-2.0) remains the fallback source if the community build fails.
- **Verified 2026-11-11 (S5a, `scripts/s5a_verify_klein.py`):** anonymous download of the pinned revision into `f0/models/flux2-klein-4b-4bit/` (4.3 GB on disk; only `.safetensors`, JSON, one Jinja template and README were fetched; `.DS_Store` skipped). All 6 expected SHA-256 values match. All 5 safetensors headers parse, with payload size equal to the tensor offsets (no extra bytes); dtypes BF16/U32/F32; file metadata `quantization_level: 4`, `mflux_version: 0.17.5` (the conversion was made with an older mflux). Quantization therefore confirmed as 4-bit (group size not read from metadata; mflux infers it from stored shapes at load). No token used.
- Runner: `mflux` 0.24.0. Pre-quantized repo, so no `-q` flag.

### M-4 FLUX.1 Kontext [dev] (B3) - DOWNLOADED 2026-11-11 (approved D59), verified
- Source: `https://huggingface.co/black-forest-labs/FLUX.1-Kontext-dev` (Black Forest Labs). Revision `24e9dedc4ef646698dc8eb4e18ae2cec3c9fea0d` (2026-01-01; same revision mflux pins). **Gated (auto)**: owner accepts terms and logs in themselves; file hashes are hidden until then, so SHA-256 stays empty until after download (then computed locally).
- License: FLUX.1 [dev] Non-Commercial License v1.1.1 (read in full from BFL's GitHub). Non-commercial only; "use in direct interactions with or that has impact on end users" is **not** a non-commercial purpose; prohibited uses include **"biometric processing"** and rights-of-publicity / digital-replica violations; outputs need AI disclosure and may not train competing models. Fine for AI faces in this spike; **S7 (the owner's real photo) and any user-facing use need a check against "biometric processing"**. Not legal advice.
- Use: image editing by instruction. Size about **34 GB** (mflux README also says about 34 GB). Transformer alone is 23.8 GB bf16, above 18 GB RAM: runs only quantized and likely swaps; rule 2 or 3 likely. Runner: `mflux-generate-kontext` with local path and `-q 8` or `-q 4` (quantization done locally by mflux from official weights; exact memory UNVERIFIED).

- **DOWNLOADED and verified 2026-11-11 (S5e, D59/D60, `scripts/s5e_download_b3.py`).** Pinned revision above, into `f0/models/flux1-kontext-dev/` (31 GB on disk; 24 files, 33.75 GB). Done with the owner's own Hugging Face login; the agent never saw the token. **These SHA-256 values are the first pins (they were hidden before access); size and SHA-256 of every file match the server's LFS metadata for this revision**, and every safetensors header parses with payload equal to the tensor offsets (dtype BF16). Full per-file list: `f0/models/flux1-kontext-dev/SHA256SUMS`. Weights:
  - `text_encoder/model.safetensors` 246144352 B `893d67a23f4693ed42cdab4cbad7fe3e727cf59609c40da28a46b5470f9ed082`
  - `text_encoder_2/model-00001-of-00002.safetensors` 4994582224 B `ec87bffd1923e8b2774a6d240c922a41f6143081d52cf83b8fe39e9d838c893e`
  - `text_encoder_2/model-00002-of-00002.safetensors` 4530066360 B `a5640855b301fcdbceddfa90ae8066cd9414aff020552a201a255ecf2059da00`
  - `transformer/diffusion_pytorch_model-00001-of-00003.safetensors` 9983040304 B `5414f9ba3d3945512769b1b5ecd41122c8bcfebb7ec906a3ac60daf371d38946`
  - `transformer/diffusion_pytorch_model-00002-of-00003.safetensors` 9949328904 B `a6fa67a12833c30040f794365a187cac8eef2e467152b84319034ae2828d9d03`
  - `transformer/diffusion_pytorch_model-00003-of-00003.safetensors` 3870584832 B `464f5343b6b06a2337d8c34b72ebec38219ebbfb7aafecbc9b342dc031417e7a`
  - `vae/diffusion_pytorch_model.safetensors` 167666902 B `f5b59a26851551b67ae1fe58d32e76486e1e812def4696a4bea97f16604d40a3`
- Not downloaded on purpose: the root single-file copies `flux1-kontext-dev.safetensors` and `ae.safetensors` (duplicates). `LICENSE.md` was fetched; README/model card was not, so the recommended steps/guidance are not read from the card (D62). No `.py`, `.bin`, `.pt`, `.pkl` files.
- **Local 4-bit copy (D61):** `f0/models/flux1-kontext-dev-q4/`, made by `scripts/s5e_quantize.py` (mflux 0.24.0, offline, from the files above). 9.0 GB; all component files carry metadata `quantization_level: 4`; hashes in its own `SHA256SUMS`. This is the copy the worker loads. mflux also quantized the text encoders and (it appears) parts of the VAE.
- Runner: `mflux` 0.24.0 `Flux1Kontext` (Python API, `quantize=None` on the saved copy), local path, offline (`HF_HUB_OFFLINE=1`).

### M-5 Qwen-Image-2.1 7B (B4) - NOT downloaded, approval pending
- Source: `https://huggingface.co/Qwen/Qwen-Image-2.1` (Qwen). Revision `d26bb61231c349cf6b7896fa83353113880e1ba3` (2026-09-30; mflux pins the same). Ungated. Distilled `Qwen/Qwen-Image-2.1-Turbo` (`fc13ba19...`) exists; not proposed.
- **Q9 answered:** the model card describes "a unified text-to-image generation and image editing model", "7B parameters in its visual generation component", editing from reference images and masks; mflux 0.24.0 has `mflux-generate-qwen-2.1-edit`. So B4 **can edit** an existing photo; no `not_applicable` on that ground.
- License: Qwen Research License Agreement (2026-09-20, read in full): **non-commercial, "research or evaluation purposes only"**; commercial use needs a separate license. A school project shown on the owner's machine fits "evaluation"; a public product would not.
- Size (bf16): transformer 14.2 GB (9.968 + 4.262 GB; expected `9e6bc2d6...6b4b`, `3aaf234d...ebaa`), text encoder 17.5 GB (4 shards), VAE 1.35 GB = **about 33 GB**.
- **Fit on this Mac (18 GB): very unlikely.** mflux's own README for this model reports peak memory about **46 GB unquantized** and about **27 GB with `-q 8` at 1024 x 1024** on a 64 GB machine, and says the 17.5 GB text-encoder is not quantized in the text-to-image path and stays resident. Expect rule 3 (swap) or rule 2 (time) to end this method, i.e. "doesn't fit" (a valid F0 finding). The README's `--small-text-encoder` workaround uses third-party `AiArtLab` weights, so it is **excluded**. Runner: `mflux-generate-qwen-2.1-edit` with a local path.

## 3. Runners and confirmed facts (tested 2026-11-10)

| Need | Result |
|---|---|
| Runner for B1, B3, B4 | `mflux` 0.24.0 (MIT, MLX); CLIs present: `mflux-generate-flux2-edit`, `mflux-generate-kontext`, `mflux-generate-qwen-2.1-edit`. Edits by model confirmed from the package's own README; none run yet. |
| Runner for SDXL | `diffusers` 0.42.1 + `torch` 2.15.0 (MPS available: **True**). |
| **HF offline switches - TESTED** | With `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`, `HF_DATASETS_OFFLINE=1` (and `HF_HOME` in a scratch folder): (1) `hf_hub_download` of an uncached file raised `LocalEntryNotFoundError` and wrote **0 files**; (2) control run without the switches succeeded (downloaded a ~1 KB public `model_index.json` into the scratch cache, so the test can fail); (3) with the switches on, the cached file was served; (4) an offline attempt for another file left no ESTABLISHED socket (weak check: the process exits fast). `huggingface_hub.constants.HF_HUB_OFFLINE` reads `True` when set. Note: the control step made one tiny anonymous download of a config file; no weights, no token. The per-method network-monitor check (AC-R5b) is the real proof. Not tested: `TRANSFORMERS_OFFLINE` and `HF_DATASETS_OFFLINE` themselves (nothing in F0 loads through transformers by repo id or datasets once local paths are used; the worker also passes local paths). |
| **Network monitor - TESTED** | `lsof -nP -a -p <pid> -i` shows a live ESTABLISHED TCP connection; `nettop -P -L 1 -p <pid> -J bytes_in,bytes_out` shows byte counters. Plan: sample both at 1 s for one image per method into `f0/data/logs/`. A non-F0 `python3.14` listens on 127.0.0.1:8765 on this Mac; per-pid filtering handles it. |
| **GPU-memory counters - TESTED** | **MLX** (`mx.get_peak_memory()`, `mx.get_active_memory()`, `mx.reset_peak_memory()`, `mx.get_cache_memory()`): allocating and evaluating two 1 GiB arrays gave peak **2048 MB** while process RSS stayed at **36 MB** (RSS under-reports GPU memory, as spec 7.2 says); peak stays after freeing, cache holds 2048 MB until cleared. **PyTorch MPS**: `torch.mps.current_allocated_memory()` went 0 to **1024 MB** and `driver_allocated_memory()` 2049 to 3073 MB for a 1 GiB tensor; **no peak counter exists** (only `recommended_max_memory`), so MPS needs the 1 s sampler (peak = max of samples). Both counters are usable for AC-M3b (MLX for B1/B3/B4, MPS sampling for B2). |
| `memory_pressure` | `/usr/bin/memory_pressure` prints `System-wide memory free percentage: NN%` (53% at test time); `vm_stat` and `sysctl vm.swapusage` also work. |
| Swap baseline | Swap used **2.6-2.7 GB of 4 GB** at idle on 2026-11-10 with many apps open. Rule 3 is relative to the run baseline, but a 4 GB swap file leaves only about 1.4 GB headroom before macOS must grow it; close apps before runs (quiet-machine checklist). |
| Thermal / power | `pmset -g therm` works (no warnings recorded); `pmset -g batt` shows AC power. `powermetrics` needs sudo; not used. |

## 4. Label font (Q15) - DOWNLOADED: Noto Sans KR (approved D36)
- File `f0/models/fonts_dl/NotoSansKR[wght].ttf` (variable weight), from `https://raw.githubusercontent.com/google/fonts/b38c5c93af322c45f633e17ac440ec1e6c94d489/ofl/notosanskr/` (google/fonts commit `b38c5c93af322c45f633e17ac440ec1e6c94d489`, 2026-03-25), retrieved 2026-11-10. Size 10,414,588 B. **SHA-256 `194018e6b2b293a7964f037b25c0249ce1418bc9ab3c971060a03aa57861e252`.** Git blob SHA-1 computed locally equals GitHub's (`b386890ba945e1f39448a6b59f20c5d194f58808`), so it is the file at that commit.
- License: SIL Open Font License 1.1 (copyright 2014-2021 Adobe; `OFL.txt` saved beside it, SHA-256 `1c05c68c34f9708415aada51f17e1b0092d2cea709bf4a94cd38114f9e73d7d9`). Keep OFL.txt with the font; the font's name table also carries the OFL text.
- Coverage check done: all **11,172 Hangul syllables** and the basic Latin of the label text are in the font's cmap; the formal per-string check (AC-M7) runs in S3 against `strings.json`.
- Not used: NanumGothic from `~/Library/Fonts` (unknown provenance).

## 5. Approval log
| Item | Approval | Date |
|---|---|---|
| venv, mediapipe 1.2.2 | task instruction | 2026-11-10 |
| mflux, diffusers, psutil (pinned in `f0/requirements.lock`) | owner, D36 | 2026-11-10 |
| `face_landmarker.task` (3.76 MB) | owner, D35c/D36 | 2026-11-10 |
| Noto Sans KR (10.4 MB) | owner, D36 | 2026-11-10 |
| B1 community build (owner exception) / B2 inpainting checkpoint (exception) | exceptions approved (D35a/b); B1 downloaded (D48), B2 downloaded 2026-11-11 (D51) | |
| M-1 SDXL base (6.94 GB, rev 46216598...) | owner, D37 | 2026-11-10 |
| M-4 FLUX.1 Kontext (33.75 GB, rev 24e9dedc...) | owner, D59; downloaded 2026-11-11 | 2026-11-11 |
| M-5 weights | **pending, asked in its own session** | |
