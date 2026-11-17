"""방법 FLUX2K4: FLUX.2 [klein] 4B 4-bit (mlx-community 빌드), mflux 0.24.0 의 편집(edit) 기능, 로컬 폴더에서만.

이 파일에는 mflux 편집 방법들이 함께 쓰는 MfluxEditMethod 도 있다 (qwen_image.py, flux3_klein.py 가 쓴다).

- 모델 폴더: sim/models/flux2-klein-4b-4bit (이미 4-bit 로 저장된 빌드라서 quantize=None).
- 마스크를 받지 않는다 (native_mask false): 부위 밖은 러너의 합성이 원본으로 되돌린다.
- mflux 는 로컬 경로가 있으면 그 경로를 그대로 쓴다 (mflux/models/common/resolution/path_resolution.py,
  "exists_locally" 규칙). 폴더 확인을 먼저 하고, 절대 경로만 넘기며, 오프라인 스위치도 켜므로 내려받지 않는다.
- mflux / mlx 는 prepare() 안에서만 import 한다.
"""
import shutil
import tempfile
from pathlib import Path

import numpy as np

from simulator.measure import LocalModelMethod
from simulator.methods.base import MethodError


class MfluxEditMethod(LocalModelMethod):
    """mflux 편집 모델의 공통 부분. 하위 클래스는 아래 세 값을 정하고 run() 을 고친다."""

    mflux_module = None        # 예: "mflux.models.flux2.variants"
    mflux_class = None         # 예: "Flux2KleinEdit"
    model_config_name = None   # ModelConfig 의 함수 이름, 예: "flux2_klein_4b"

    def load(self, model_path):
        import importlib
        import mlx.core as mx
        from mflux.models.common.config import ModelConfig
        self.mx = mx
        try:
            cls = getattr(importlib.import_module(self.mflux_module), self.mflux_class)
            model_config = getattr(ModelConfig, self.model_config_name)()
        except (ImportError, AttributeError) as e:
            raise MethodError("the installed mflux has no %s.%s: %s" % (self.mflux_module, self.mflux_class, e)) from e
        # quantize=None: 폴더에 저장된 양자화를 그대로 쓴다. small_text_encoder 는 제3자 가중치라서 쓰지 않는다
        self.model = cls(quantize=None, model_path=str(model_path), model_config=model_config,
                         **self.extra_init_args())
        return {"runner": "mflux %s" % self.mflux_class, "model_config": self.model_config_name,
                "quantization": self.entry.get("quantization"), "gpu_counter": "mlx_peak"}

    def extra_init_args(self):
        return {}

    def run(self, source_path, mask, prompt, seed, size):
        """하위 클래스: mflux 를 한 번 돌려 GeneratedImage 를 돌려준다."""
        raise NotImplementedError

    def generate(self, face_input, visible_change_id, visible_change, edit_prompt, seed):
        from PIL import Image
        self._check_ready()
        prompt = self._prompt(edit_prompt)
        seed = self._seed(seed)
        image = np.asarray(face_input["image"], dtype=np.uint8)
        mask = self.region_mask(face_input, visible_change)
        # mflux 는 이미지 "경로"를 받는다: 저장소 밖 임시 폴더에 PNG 로 쓰고, 끝나면 지운다
        tmp = Path(tempfile.mkdtemp(prefix="sim-mflux-"))
        try:
            src = tmp / "source.png"
            Image.fromarray(image).save(src)
            out = self.run(src, mask, prompt, seed, image.shape[0])
            raw = self.to_input_shape(out.image, face_input)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        self.last_notes = {"steps": self.entry.get("steps"), "guidance": self.entry.get("guidance"), "seed": seed,
                           "native_mask": bool(self.entry.get("native_mask")), "mask_px": int(mask.sum())}
        return raw

    # GPU 메모리: MLX 의 최대값 카운터
    def memory_begin(self):
        if self.prepared:
            self.mx.reset_peak_memory()

    def memory_end(self):
        if not self.prepared:
            return None
        return self.mx.get_peak_memory() / (1024 * 1024)

    def close(self):
        self.model = None


class Flux2Klein4B(MfluxEditMethod):
    """FLUX2K4: mflux Flux2KleinEdit, 원본 한 장을 참조 이미지로 준다."""

    mflux_module = "mflux.models.flux2.variants"
    mflux_class = "Flux2KleinEdit"
    model_config_name = "flux2_klein_4b"

    def extra_init_args(self):
        return {"small_text_encoder": False, "small_decoder": False}

    def run(self, source_path, mask, prompt, seed, size):
        return self.model.generate_image(
            seed=seed, prompt=prompt, num_inference_steps=int(self.entry["steps"]), height=size, width=size,
            guidance=float(self.entry["guidance"]), image_paths=[str(source_path)])


METHOD_CLASS = Flux2Klein4B
