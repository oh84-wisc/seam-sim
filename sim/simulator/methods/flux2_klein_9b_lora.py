"""방법 FLUX2K9L: FLUX.2 [klein] 9B + 주인이 Colab 에서 학습한 편집 LoRA (ADR 0008).

FLUX2K9 (flux2_klein_9b.py) 와 같다: 모델 설정 9B, low-RAM 모드 켬 (mflux MemorySaver 를 기본 방법과 똑같이 붙인다).
LoRA 확인, mflux 의 lora_paths / lora_scales, 다른 보이는 변화 거절은 flux2_klein_lora.py 의 공통 부분을 쓴다.
mflux / mlx 는 load() 안에서만 import 한다.
"""
from simulator.methods.flux2_klein_9b import Flux2Klein9B
from simulator.methods.flux2_klein_lora import LoraMethodMixin


class Flux2Klein9BLora(LoraMethodMixin, Flux2Klein9B):
    """FLUX2K9L: FLUX2K9 + 편집 LoRA. LoRA 를 얹어도 메모리 절약(low_ram)은 그대로 켠다."""

    base_method_id = "FLUX2K9"
    low_ram = True


METHOD_CLASS = Flux2Klein9BLora
