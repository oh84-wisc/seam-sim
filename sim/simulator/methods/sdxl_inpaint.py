"""방법 B2: SDXL 인페인팅 (diffusers/stable-diffusion-xl-1.0-inpainting-0.1), 로컬 폴더에서만, 오프라인.

F0 sim/scripts/m_b2.py 의 생각을 옮겨 왔다 (import 하지 않음). 다른 점: 합성(composite)과 드리프트 검사는
러너가 하므로, 여기서는 모델이 그린 "날 것(raw)" 이미지만 돌려준다.

- 모델 폴더: sim/models/<methods.json 의 model_folder> (sdxl-inpaint). 없으면 ModelMissing (내려받지 않음).
- 설정: methods.json 의 steps, guidance, strength (모델 카드 값 20 / 8.0 / 0.99).
  선택 키 memory_options (기본 ["attention_slicing", "vae_tiling"], F0 와 같음).
- 모델 입력 마스크 = 부위 마스크 그대로 (늘리지 않음), 흰색 = 다시 그림.
- torch / diffusers 는 prepare() 안에서만 import 한다. 이 파일을 import 해도 모델 패키지는 안 불린다.
"""
import threading

import numpy as np

from simulator.measure import LocalModelMethod
from simulator.methods.base import MethodError

DEFAULT_MEMORY_OPTIONS = ("attention_slicing", "vae_tiling")
MPS_SAMPLE_INTERVAL_S = 1.0


class SdxlInpaint(LocalModelMethod):
    """B2: 마스크를 받는 SDXL 인페인팅."""

    def load(self, model_path):
        import torch
        from diffusers import StableDiffusionXLInpaintPipeline
        self.torch = torch
        if not torch.backends.mps.is_available():
            raise MethodError("PyTorch MPS is not available on this machine")
        # 로컬 폴더만, safetensors 만, 내려받기 금지 (local_files_only)
        self.pipe = StableDiffusionXLInpaintPipeline.from_pretrained(
            str(model_path), torch_dtype=torch.float16, variant="fp16", use_safetensors=True,
            local_files_only=True)
        self.pipe.to("mps")
        applied = []
        for o in self.entry.get("memory_options", DEFAULT_MEMORY_OPTIONS):
            if o == "attention_slicing":
                self.pipe.enable_attention_slicing()
            elif o == "vae_slicing":
                self.pipe.vae.enable_slicing()
            elif o == "vae_tiling":
                self.pipe.vae.enable_tiling()
            else:
                raise MethodError("unknown memory option %r" % o)
            applied.append(o)
        self.pipe.set_progress_bar_config(disable=True)
        return {"runner": "diffusers StableDiffusionXLInpaintPipeline", "device": "mps",
                "quantization": self.entry.get("quantization"), "memory_options": applied,
                "gpu_counter": "mps_driver_sampled"}

    def generate(self, face_input, visible_change_id, visible_change, edit_prompt, seed):
        from PIL import Image
        self._check_ready()
        torch = self.torch
        prompt = self._prompt(edit_prompt)
        seed = self._seed(seed)
        image = np.asarray(face_input["image"], dtype=np.uint8)
        h, w = image.shape[:2]
        mask = self.region_mask(face_input, visible_change)
        mask_img = Image.fromarray((mask * 255).astype(np.uint8))
        gen = torch.Generator("cpu").manual_seed(seed)
        steps, guidance = int(self.entry["steps"]), float(self.entry["guidance"])
        strength = float(self.entry.get("strength", 0.99))
        out = self.pipe(prompt=prompt, image=Image.fromarray(image), mask_image=mask_img, height=h, width=w,
                        num_inference_steps=steps, guidance_scale=guidance, strength=strength, generator=gen)
        torch.mps.synchronize()
        self.last_notes = {"steps": steps, "guidance": guidance, "strength": strength, "seed": seed,
                           "native_mask": True, "mask_px": int(mask.sum())}
        return self.to_input_shape(out.images[0], face_input)

    # GPU 메모리: MPS 에는 최대값 카운터가 없어서 1 초마다 읽은 값 중 최대 (F0 MpsSampledCounter)
    def _mps_mb(self):
        return self.torch.mps.driver_allocated_memory() / (1024 * 1024)

    def memory_begin(self):
        if not self.prepared:
            return
        self._peak = self._mps_mb()
        self._stop = threading.Event()

        def loop():
            while not self._stop.wait(MPS_SAMPLE_INTERVAL_S):
                self._peak = max(self._peak, self._mps_mb())
        self._sampler = threading.Thread(target=loop, daemon=True)
        self._sampler.start()

    def memory_end(self):
        if not self.prepared or getattr(self, "_sampler", None) is None:
            return None
        self._stop.set()
        self._sampler.join()
        self._sampler = None
        return max(self._peak, self._mps_mb())

    def close(self):
        self.pipe = None


METHOD_CLASS = SdxlInpaint
