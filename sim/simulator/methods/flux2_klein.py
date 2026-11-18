"""방법 FLUX2K4: FLUX.2 [klein] 4B 4-bit (mlx-community 빌드), mflux 0.24.0 의 편집(edit) 기능, 로컬 폴더에서만.

이 파일에는 mflux 편집 방법들이 함께 쓰는 MfluxEditMethod 도 있다 (qwen_image.py, flux3_klein.py 가 쓴다).

- 모델 폴더: sim/models/flux2-klein-4b-4bit (이미 4-bit 로 저장된 빌드라서 quantize=None).
- 마스크를 받지 않는다 (native_mask false): 부위 밖은 러너의 합성이 원본으로 되돌린다.
- mflux 는 로컬 경로가 있으면 그 경로를 그대로 쓴다 (mflux/models/common/resolution/path_resolution.py,
  "exists_locally" 규칙). 폴더 확인을 먼저 하고, 절대 경로만 넘기며, 오프라인 스위치도 켜므로 내려받지 않는다.
- mflux / mlx 는 prepare() 안에서만 import 한다.
"""
import gc
import shutil
import tempfile
from pathlib import Path

import numpy as np

from simulator.measure import LocalModelMethod
from simulator.methods.base import MethodError

# MLX 는 다 쓴 GPU 메모리를 바로 돌려주지 않고 "캐시"로 쥐고 있다가 다시 쓴다. 한도가 없으면 이 캐시가
# 커져서 macOS 가 다른 것을 swap 으로 밀어낸다 (2026-11-18 측정: FLUX3K 768 에서 swap +4.8 GB).
# mflux 명령의 --low-ram 과 같은 값(1 GB)으로 캐시를 묶는다. 쓰는 중인 메모리는 이 한도와 상관없다.
MLX_CACHE_LIMIT_BYTES = 1000 ** 3


class MfluxEditMethod(LocalModelMethod):
    """mflux 편집 모델의 공통 부분. 하위 클래스는 아래 세 값을 정하고 run() 을 고친다."""

    mflux_module = None        # 예: "mflux.models.flux2.variants"
    mflux_class = None         # 예: "Flux2KleinEdit"
    model_config_name = None   # ModelConfig 의 함수 이름, 예: "flux2_klein_4b"
    # True 면 mflux 명령의 --low-ram 과 같은 메모리 절약을 쓴다 (mflux 의 MemorySaver 를 그대로 붙인다):
    # 프롬프트를 읽은 뒤 텍스트 인코더를 메모리에서 내리고, 마지막 디코딩을 타일로 나눠 한다.
    # 텍스트 인코더가 내려가므로 다음 그림 전에 모델을 다시 올린다 (2026-11-18, QWEN21 peak 18.7 GB 때문에).
    low_ram = False

    def load(self, model_path):
        import importlib
        import mlx.core as mx
        from mflux.models.common.config import ModelConfig
        self.mx = mx
        # 캐시 한도를 모델을 올리기 전에 정한다 (올리는 동안 생긴 캐시도 묶이도록)
        mx.set_cache_limit(MLX_CACHE_LIMIT_BYTES)
        try:
            cls = getattr(importlib.import_module(self.mflux_module), self.mflux_class)
            model_config = getattr(ModelConfig, self.model_config_name)()
        except (ImportError, AttributeError) as e:
            raise MethodError("the installed mflux has no %s.%s: %s" % (self.mflux_module, self.mflux_class, e)) from e
        # quantize=None: 폴더에 저장된 양자화를 그대로 쓴다. small_text_encoder 는 제3자 가중치라서 쓰지 않는다
        self.model = cls(quantize=None, model_path=str(model_path), model_config=model_config,
                         **self.extra_init_args())
        self.peak_recorder = None
        if self.low_ram:
            self._attach_memory_saver()
        # 모델을 올리며 생긴 캐시를 비운다
        self._free_cache()
        return {"runner": "mflux %s" % self.mflux_class, "model_config": self.model_config_name,
                "quantization": self.entry.get("quantization"), "gpu_counter": "mlx_peak",
                "mlx_cache_limit_bytes": MLX_CACHE_LIMIT_BYTES, "low_ram": self.low_ram}

    def _attach_memory_saver(self):
        """mflux 의 MemorySaver 를 --low-ram 과 같은 값으로 붙인다 (그림 한 장 = 시드 하나)."""
        from mflux.callbacks.instances.memory_saver import MemorySaver
        # 먼저 붙인 기록기가 "디노이징 시작 전까지의 최대 메모리"를 적는다 (텍스트 인코더가 내려가기 전)
        self.peak_recorder = PeakBeforeLoop(self.mx)
        self.model.callbacks.register(self.peak_recorder)
        self.model.callbacks.register(MemorySaver(model=self.model, keep_transformer=True,
                                                  cache_limit_bytes=MLX_CACHE_LIMIT_BYTES, num_seeds=1))

    def _reload_if_released(self):
        """MemorySaver 가 텍스트 인코더를 내렸으면 모델을 다시 올린다 -> 다시 올렸는지 (True/False)."""
        if not self.low_ram or getattr(self.model, "text_encoder", None) is not None:
            return False
        self.model = None
        self._free_cache()
        self.load(self.model_path)
        return True

    def _free_cache(self):
        """다 쓴 파이썬 객체를 치우고 MLX 캐시를 비운다 (mflux MemorySaver 와 같은 순서)."""
        gc.collect()
        self.mx.clear_cache()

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
        reloaded = self._reload_if_released()
        if self.peak_recorder is not None:
            self.peak_recorder.peak_mb = None
        # mflux 는 이미지 "경로"를 받는다: 저장소 밖 임시 폴더에 PNG 로 쓰고, 끝나면 지운다
        tmp = Path(tempfile.mkdtemp(prefix="sim-mflux-"))
        try:
            src = tmp / "source.png"
            Image.fromarray(image).save(src)
            out = self.run(src, mask, prompt, seed, image.shape[0])
            raw = self.to_input_shape(out.image, face_input)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
            # 그림 한 장이 끝나면 캐시를 비운다: 배치에서 여러 장을 이어 그려도 메모리가 쌓이지 않게
            out = None
            self._free_cache()
        self.last_notes = {"steps": self.entry.get("steps"), "guidance": self.entry.get("guidance"), "seed": seed,
                           "native_mask": bool(self.entry.get("native_mask")), "mask_px": int(mask.sum())}
        if self.low_ram:
            self.last_notes.update(low_ram=True, reloaded=reloaded,
                                   peak_before_loop_mb=self.peak_recorder.peak_mb if self.peak_recorder else None)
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


class PeakBeforeLoop:
    """mflux 콜백: 디노이징이 시작되기 직전의 MLX 최대 메모리(MB)를 적어 둔다 (어디서 메모리가 가장 큰지 보려고)."""

    def __init__(self, mx):
        self.mx = mx
        self.peak_mb = None

    def call_before_loop(self, seed, prompt, latents, config, canny_image=None, depth_image=None,
                         control_images=None):
        self.peak_mb = self.mx.get_peak_memory() / (1024 * 1024)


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
