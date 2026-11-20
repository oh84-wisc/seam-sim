"""방법 FLUX2K9: FLUX.2 [klein] 9B 4-bit (mflux-community 빌드), mflux 0.24.0 의 편집 기능, 로컬 폴더에서만 (ADR 0008).

- 모델 폴더: sim/models/flux2-klein-9b-4bit (이미 4-bit 로 저장된 빌드라서 quantize=None).
- 사진 전체를 편집한다 (methods.json whole_photo true, ADR 0007): 마스크를 주지 않는다.
- 18 GB 맥에서 그냥 돌리면 swap 이 2.7 GB 늘었다. low-RAM 모드(mflux MemorySaver)로는 MLX 최대 7.6 GB,
  swap 증가 0 이었다 (2026-11-20, 재시동 뒤 측정). 그래서 low_ram 을 켠다.
"""
from simulator.methods.flux2_klein import Flux2Klein4B


class Flux2Klein9B(Flux2Klein4B):
    """FLUX2K9: 4B 와 같은 mflux Flux2KleinEdit 호출, 모델 설정만 9B 이고 메모리 절약을 켠다."""

    model_config_name = "flux2_klein_9b"
    low_ram = True


METHOD_CLASS = Flux2Klein9B
