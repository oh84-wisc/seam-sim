"""방법 FLUX3K: FLUX 3 Image Klein 편집, mflux 0.24.0, 로컬 폴더에서만.

mflux 0.24.0 확인 (설치된 소스를 읽음): mflux/models/flux3/variants/edit/flux3_klein_edit.py 에
Flux3KleinEdit 이 있다 (참조 이미지 1~10 장, generate_image(seed, prompt, image_paths, num_inference_steps,
height, width, guidance)). 마스크 인자는 없다: 부위 밖은 러너의 합성이 원본으로 되돌린다 (native_mask false).
증류(distilled) 모델은 guidance 를 쓰지 않는다 (mflux 가 None 으로 바꾼다); mflux 기본 단계 수는 16 이다.

모델 폴더(flux3-image-klein-4bit)는 아직 없다: 내려받기는 주인의 승인을 기다린다 (등록부 awaiting_approval).
그래서 지금 prepare() 는 ModelMissing 을 낸다. mflux / mlx 는 prepare() 안에서만 import 한다.
"""
from simulator.methods.flux2_klein import MfluxEditMethod


class Flux3ImageKlein(MfluxEditMethod):
    """FLUX3K: mflux Flux3KleinEdit, 원본 한 장을 참조 이미지로 준다."""

    mflux_module = "mflux.models.flux3.variants"
    mflux_class = "Flux3KleinEdit"
    model_config_name = "flux3_image_klein"

    def run(self, source_path, mask, prompt, seed, size):
        return self.model.generate_image(
            seed=seed, prompt=prompt, image_paths=[str(source_path)], num_inference_steps=int(self.entry["steps"]),
            height=size, width=size, guidance=float(self.entry["guidance"]))


METHOD_CLASS = Flux3ImageKlein
