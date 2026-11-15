"""Method B2: SDXL inpainting (diffusers/stable-diffusion-xl-1.0-inpainting-0.1) from a LOCAL path, offline.

Throwaway spike code; faces are AI-generated. Prompt, mask, seed, W and D arrive in `job` from the harness (AC-R3);
steps, guidance, strength and memory options arrive in the worker config (recorded per run and per row).

The model input mask is the frozen region mask (no dilation). The RATED image is composited: model output inside
the dilated region, the ORIGINAL pixels from distance D outward, linear feather of width F = b2_feather_frac_of_W x W
(at most D) ending exactly at D. The raw (uncomposited) inpainting output goes to `extra_image` (spec 6, 7.3).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import cv2
import numpy as np
from PIL import Image

from h_worker import Method, worker_main

MODEL_DIR = Path(__file__).resolve().parents[1] / "models" / "sdxl-inpaint"
# Settings the frozen files do not define. Source: the model card (README.md at the pinned revision), see DECISIONS.md.
# Memory options are D42/A3 options (never touch anything frozen).
B2_CFG = dict(model_dir=str(MODEL_DIR), model_id="diffusers/stable-diffusion-xl-1.0-inpainting-0.1",
              revision="115134f363124c53c7d878647567d04daf26e41e",
              model_sha256="per-file values in MODELS.md and models/sdxl-inpaint/SHA256SUMS",
              quantization="fp16 (no quantization)", steps=20, guidance=8.0, strength=0.99,
              gpu_counter="mps", memory_options=["attention_slicing", "vae_tiling"])


def go_offline():
    os.environ["HF_HUB_OFFLINE"] = "1"          # nothing is fetched at run time (spec AC-R5a)
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["HF_DATASETS_OFFLINE"] = "1"


def apply_memory_options(pipe, options):
    """Apply the recognised D42 options; return the list actually applied. Unknown keys are an error."""
    applied = []
    for o in options:
        if o == "attention_slicing":
            pipe.enable_attention_slicing()
        elif o == "vae_slicing":
            pipe.vae.enable_slicing()
        elif o == "vae_tiling":
            pipe.vae.enable_tiling()
        else:
            raise ValueError("unknown memory option key: " + o)
        applied.append(o)
    return applied


def feather_alpha(dist, D, feather):
    """Weight of the MODEL output: 1 up to distance D - feather, linear down to 0 at distance D, 0 beyond.
    feather must be in (0, D]. alpha is exactly 0.0 for dist >= D."""
    if not (0 < feather <= D):
        raise ValueError("feather %.3f must be in (0, D=%.3f]" % (feather, D))
    return np.clip((D - dist) / feather, 0.0, 1.0).astype(np.float32)


def composite(original, model_out, dist, D, feather):
    """uint8 HxWx3 arrays -> composited uint8. Where alpha == 0 the ORIGINAL pixels are copied bit for bit."""
    a = feather_alpha(dist, D, feather)
    mixed = original.astype(np.float32) + a[..., None] * (model_out.astype(np.float32) - original.astype(np.float32))
    out = np.clip(np.rint(mixed), 0, 255).astype(np.uint8)
    out[a == 0.0] = original[a == 0.0]
    return out


class MethodB2(Method):
    def load(self, cfg):
        go_offline()
        import torch
        from diffusers import StableDiffusionXLInpaintPipeline
        self.cfg = cfg
        self.torch = torch
        self.pipe = StableDiffusionXLInpaintPipeline.from_pretrained(
            cfg["model_dir"], torch_dtype=torch.float16, variant="fp16", use_safetensors=True, local_files_only=True)
        self.pipe.to("mps")
        applied = apply_memory_options(self.pipe, cfg.get("memory_options", []))
        self.pipe.set_progress_bar_config(disable=True)
        return {"model_id": cfg["model_id"], "revision": cfg["revision"], "model_sha256": cfg.get("model_sha256", "see MODELS.md"),
                "quantization": cfg.get("quantization", "fp16"), "memory_options": applied}

    def generate(self, job):
        torch, c = self.torch, self.cfg
        orig_img = Image.open(job["input_path"]).convert("RGB")
        mask_arr = np.asarray(Image.open(job["mask_path"]).convert("L")) > 0
        mask_img = Image.fromarray((mask_arr * 255).astype(np.uint8))
        gen = torch.Generator("cpu").manual_seed(int(job["edit_seed"]))
        res = self.pipe(prompt=job["procedure"]["b2_prompt"], image=orig_img, mask_image=mask_img,
                        height=1024, width=1024, num_inference_steps=int(c["steps"]),
                        guidance_scale=float(c["guidance"]), strength=float(c["strength"]), generator=gen)
        torch.mps.synchronize()
        raw = np.asarray(res.images[0].convert("RGB"))
        original = np.asarray(orig_img)
        D = float(job["D_px"])
        feather = float(job["procedure"]["b2_feather_frac_of_W"]) * float(job["W"])
        dist = cv2.distanceTransform((~mask_arr).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
        out = composite(original, raw, dist, D, feather)
        return {"image": out, "extra_image": raw, "steps": int(c["steps"]), "guidance": float(c["guidance"]),
                "notes": "sdxl inpaint, composited, strength=%s, feather_px=%.1f, D_px=%.1f" % (c["strength"], feather, D)}

    def unload(self):
        self.pipe = None


if __name__ == "__main__":
    go_offline()
    worker_main(MethodB2)
