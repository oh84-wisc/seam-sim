"""방법 QWEN21: Qwen-Image-2.1 편집, mflux 0.24.0, 로컬 폴더에서만.
2026-11-20 (ADR 0007): methods.json 의 native_mask 가 false 라서 마스크를 주지 않고 사진 전체를 편집한다.

mflux 0.24.0 확인 (설치된 소스를 읽음):
- mflux/models/qwen21/variants/edit/qwen_image_21_edit.py 의 QwenImage21Edit.generate_image 는
  mask_image 를 받는다 (흰색 = 다시 그림, 검정 = 그대로). 매 단계 잠재(latent)를 섞고 마지막에 픽셀 합성도 한다.
- guidance 는 1 이상이어야 하고, 1 보다 크면 negative_prompt 가 꼭 있어야 한다 (빈 문자열 가능).
- 너비/높이는 32 의 배수 (methods.json working_size 768 은 맞다).
- small_text_encoder 는 제3자(AiArtLab) 가중치를 쓰므로 끈다 (docs/MODELS.md).

모델 폴더(qwen-image-2.1-4bit)는 아직 없다: 내려받기는 주인의 승인을 기다린다 (등록부 awaiting_approval).
그래서 지금 prepare() 는 ModelMissing 을 낸다. mflux / mlx 는 prepare() 안에서만 import 한다.
"""
import numpy as np

from simulator.methods.flux2_klein import MfluxEditMethod


class QwenImage21(MfluxEditMethod):
    """QWEN21: mflux QwenImage21Edit + mask_image."""

    mflux_module = "mflux.models.qwen21.variants.edit.qwen_image_21_edit"
    mflux_class = "QwenImage21Edit"
    model_config_name = "qwen_image_21"
    # 18 GB Mac 에서 peak 18.7 GB 였다 (2026-11-18 측정): mflux --low-ram 과 같은 메모리 절약을 쓴다
    low_ram = True

    def extra_init_args(self):
        return {"small_text_encoder": False}

    def run(self, source_path, mask, prompt, seed, size):
        from PIL import Image
        guidance = float(self.entry["guidance"])
        # ADR 0007: native_mask 가 꺼져 있으면 마스크를 주지 않는다 (사진 전체를 편집)
        mask_img = None
        if self.entry.get("native_mask"):
            mask_img = Image.fromarray((np.asarray(mask) * 255).astype(np.uint8))   # 흰색 = 다시 그림
        return self.model.generate_image(
            seed=seed, prompt=prompt, num_inference_steps=int(self.entry["steps"]), height=size, width=size,
            guidance=guidance, negative_prompt="" if guidance > 1 else None, image_paths=[str(source_path)],
            output_resolution=size, mask_image=mask_img)


METHOD_CLASS = QwenImage21
