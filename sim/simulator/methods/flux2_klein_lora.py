"""방법 FLUX2K4L: FLUX.2 [klein] 4B + 주인이 Colab 에서 학습한 편집(edit) LoRA (ADR 0008, docs/lora-training-spec.md).

FLUX2K4 (flux2_klein.py) 와 모든 설정이 같고, LoRA 체크포인트 하나를 더 얹는 것만 다르다.

- 어떤 LoRA 를 쓸지는 부르는 쪽(러너/worker)이 방법 항목에 넣어 준다:
  entry["lora"] = {"folder": "P-01x4B", "file": "P-01x4B.safetensors", "strength": 1.0, "visible_change": "P-01"}
- prepare() 순서: (1) LoRA 확인 = 모델 등록부(edit_loras)에 이 보이는 변화와 기본 방법으로 등록됨 + 파일 있음 +
  해시 같음 (lora_register.require_lora). (2) 보통의 모델 폴더 확인. (3) load() 가 mflux 에 LoRA 를 넘긴다.
- mflux 0.24.0 Flux2KleinEdit.__init__ 의 LoRA 인자 이름 (2026-11-23, .venv 의
  mflux/models/flux2/variants/edit/flux2_klein_edit.py 에서 읽음):
  lora_paths: list[str] | None, lora_scales: list[float] | None, bake_lora: bool = True.
  bake_lora 는 False 로 넘긴다 (파이프라인 확인 2026-11-23): 4-bit 모델에 구워 넣으면(bake) LoRA 변화의 52% 만
  남고(나머지는 4-bit 반올림 단계보다 작아 사라짐), mflux 가 144 개 층을 8-bit 로 다시 양자화해서 메모리가
  14.6 GB 까지 늘었다 (swap +13 GB). 굽지 않으면 모델은 4-bit 그대로, LoRA 는 실행할 때 전부 더해진다.
- LoRA 는 보이는 변화 하나 전용이다: 다른 보이는 변화를 부탁하면 NotSupported.
- mflux / mlx 는 load() 안에서만 import 한다 (이 파일을 읽어도 무거운 패키지는 import 되지 않는다).
"""
from simulator import config, lora_register, measure
from simulator.methods.base import MethodError, NotSupported
from simulator.methods.flux2_klein import Flux2Klein4B

LORA_KEYS = ("folder", "file", "strength", "visible_change")
LORA_BAKE = False   # mflux bake_lora 값 (False = 실행할 때 LoRA 를 전부 더한다)


class LoraPrepareError(MethodError):
    """LoRA 체크포인트를 쓸 수 없어서 prepare 를 못 했다.

    error_key / params 로 strings.json 문장을 고른다 (예: error.E_LORA_MISSING + {"file": ...}).
    worker 는 이 두 값을 prepare_failed 메시지에 그대로 실어 보낸다.
    """

    def __init__(self, message, error_key=None, params=None, problem=None, folder=None, file=None):
        super().__init__(message)
        self.error_key = error_key
        self.params = dict(params or {})
        self.problem = problem
        self.folder = folder
        self.file = file


class LoraMethodMixin:
    """klein 방법에 편집 LoRA 를 얹는 공통 부분. 하위 클래스는 base_method_id 만 정한다."""

    base_method_id = None   # 이 LoRA 를 학습한 기본 방법 (methods.json 의 base_method 가 있으면 그것을 쓴다)

    def __init__(self, method_id, entry, settings):
        super().__init__(method_id, entry, settings)
        self.lora = None        # 확인이 끝난 LoRA 설정 dict
        self.lora_path = None   # 확인이 끝난 체크포인트의 절대 경로 (Path)

    # LoRA 설정 읽기 ------------------------------------------------------
    def _lora_setting(self):
        """entry["lora"] 를 읽고 모양을 확인한다 -> dict. 없거나 틀리면 LoraPrepareError."""
        lora = self.entry.get("lora")
        if not isinstance(lora, dict) or any(k not in lora for k in LORA_KEYS):
            raise LoraPrepareError("method %s needs a LoRA setting {%s}; none was given"
                                   % (self.method_id, ", ".join(LORA_KEYS)))
        problem = (config.lora_checkpoint_problem({"folder": lora["folder"], "file": lora["file"]})
                   or config.lora_strength_problem(lora["strength"]))
        if problem or lora["strength"] is None:
            raise LoraPrepareError("method %s: bad LoRA setting %r (%s)"
                                   % (self.method_id, lora, problem or "strength must be a positive number"))
        if not isinstance(lora["visible_change"], str) or not lora["visible_change"]:
            raise LoraPrepareError("method %s: the LoRA setting needs a visible_change" % self.method_id)
        return dict((k, lora[k]) for k in LORA_KEYS)

    def _base_method(self):
        return self.entry.get("base_method") or self.base_method_id

    # prepare ---------------------------------------------------------------
    def prepare(self):
        """LoRA 를 먼저 확인하고, 그다음 보통의 prepare (모델 폴더 확인 -> load)."""
        measure.go_offline()
        lora = self._lora_setting()
        try:
            # 등록부는 models_root / register_path 로 바꿀 수 있다 (테스트는 임시 폴더를 넣는다)
            register = lora_register.load_lora_register(self.register_path)
        except (OSError, config.ConfigError) as e:
            raise LoraPrepareError("method %s: cannot read the model register: %s" % (self.method_id, e),
                                   error_key=lora_register.KEY_NOT_REGISTERED, problem="not_registered",
                                   folder=lora["folder"], file=lora["file"]) from e
        try:
            path = lora_register.require_lora(register, lora["visible_change"], self._base_method(),
                                              lora["folder"], lora["file"], self.models_root)
        except lora_register.LoraCheckError as e:
            # 등록 안 됨 / 다른 변화 / 파일 없음 / 해시 다름: strings.json 키와 값을 그대로 넘긴다
            raise LoraPrepareError("method %s cannot use LoRA %s/%s: %s"
                                   % (self.method_id, lora["folder"], lora["file"], e),
                                   error_key=e.error_key, params=e.params, problem=e.problem,
                                   folder=lora["folder"], file=lora["file"]) from e
        self.lora, self.lora_path = lora, path
        info = super().prepare()
        info.update(lora_folder=lora["folder"], lora_file=lora["file"], lora_strength=float(lora["strength"]),
                    lora_visible_change=lora["visible_change"], lora_path=str(path))
        return info

    # mflux 에 넘길 값 -------------------------------------------------------
    def extra_init_args(self):
        """기본 방법의 인자 + LoRA 경로와 강도 (mflux 0.24.0 의 lora_paths / lora_scales)."""
        args = dict(super().extra_init_args())
        if self.lora_path is None:
            raise MethodError("method %s: the LoRA was not checked before loading" % self.method_id)
        # 굽지 않는다: 4-bit 모델에 구우면 LoRA 가 반쯤 사라지고 메모리가 크게 는다 (위 설명)
        args.update(lora_paths=[str(self.lora_path)], lora_scales=[float(self.lora["strength"])],
                    bake_lora=LORA_BAKE)
        return args

    # generate --------------------------------------------------------------
    def generate(self, face_input, visible_change_id, visible_change, edit_prompt, seed):
        """LoRA 의 보이는 변화만 만든다. 다른 변화면 NotSupported."""
        want = (self.lora or self.entry.get("lora") or {}).get("visible_change")
        if visible_change_id != want:
            raise NotSupported("method %s uses a LoRA for %s; %s is not supported"
                               % (self.method_id, want, visible_change_id))
        raw = super().generate(face_input, visible_change_id, visible_change, edit_prompt, seed)
        # 어떤 체크포인트와 강도로 그렸는지 메모에 남긴다 (스토리 33)
        self.last_notes.update(lora_folder=self.lora["folder"], lora_file=self.lora["file"],
                               lora_strength=float(self.lora["strength"]))
        return raw


class Flux2Klein4BLora(LoraMethodMixin, Flux2Klein4B):
    """FLUX2K4L: FLUX2K4 (mflux Flux2KleinEdit, 4B) + 편집 LoRA."""

    base_method_id = "FLUX2K4"


METHOD_CLASS = Flux2Klein4BLora
