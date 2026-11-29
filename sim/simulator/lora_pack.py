"""학습 묶음 (training pack, 스펙 "Training pack", ADR 0003, 0008).

학습 얼굴의 학습 쌍을 ai-toolkit 이 읽는 데이터셋으로 묶어 압축 파일 하나로 쓴다:
  .venv/bin/python sim/simulator/training_faces.py pack [--data-root DIR]
먼저 training_faces.check_all 로 모든 파일을 검사하고, 문제가 하나라도 있으면 아무것도 쓰지 않는다.
읽는 것: 학습 얼굴 목록(sim/training_faces.json), LoRA 설정(sim/lora_config.json), 학습 얼굴 그림.
샘플 얼굴 등록부(sim/face_registry.json)는 id 만 읽는다: 평가용 얼굴 id 가 묶음에 섞이지 않게 막는 데만 쓴다.

압축 파일 안의 모양 (<data root>/lora-pack/lora-pack.zip):
  P-01/control/tf-01-front.png     "전" 그림 (control)
  P-01/target/tf-01-front.png      "후" 그림 (target)
  P-01/target/tf-01-front.txt      캡션 (lora_config 의 그 변화, 그 방향 캡션)
  ... (만든 얼굴마다 front, profile 두 쌍. P-03 도 같다)
  configs/P-01-4B.json, P-01-9B.json, P-03-4B.json, P-03-9B.json   LoRA 마다 학습 설정
  configs/pipeline-check.json                                         9B, P-01, 짧은 단계 수
  manifest.json                    위 모든 파일의 크기와 SHA-256 (manifest 자신은 빼고)

설정 형식 (2026-11-22 에 고정 커밋 73c84b091dd0f5647fc6a4b59122a2efc1c8147b 에서 읽음):
- JSON 으로 쓴다. ai-toolkit 의 toolkit/config.py get_config 가 '.json' 을 json.loads 로 읽는다 (확인함:
  https://raw.githubusercontent.com/ostris/ai-toolkit/73c84b091dd0f5647fc6a4b59122a2efc1c8147b/toolkit/config.py).
  같은 파일이 '${이름}' 을 환경 변수로 바꾼다. 그래서 데이터셋 경로는 '${LORA_PACK_DIR}/P-01/target' 처럼 쓴다.
  노트북이 압축을 푼 폴더를 LORA_PACK_DIR 에 넣어야 한다 (없으면 ai-toolkit 이 오류를 낸다).
- 모양은 그 커밋의 edit 예시 config/examples/train_lora_flux_kontext_24gb.yaml 와
  train_lora_qwen_image_edit_32gb.yaml 를 따른다: job "extension", process type "sd_trainer",
  datasets[].folder_path (target, 캡션 포함) + control_path (control), caption_ext "txt",
  model.name_or_path + model.arch, train.noise_scheduler "flowmatch", optimizer "adamw8bit", dtype "bf16".
  그 커밋에는 klein edit 예시가 없다 (T1). klein arch 이름(flux2_klein_4b / flux2_klein_9b)은
  extensions_built_in/diffusion_models/flux2/flux2_klein_model.py 에서 읽었다.
- 쌍 맞추기: BFL 가이드 https://huggingface.co/blog/black-forest-labs/flux-2-klein-lora 는
  "reference/<id> 와 target/<id> 를 파일 이름(확장자 뺀 부분)으로 짝짓고, 캡션은 target 폴더에 둔다" 고 한다.
  우리는 계획대로 'control' 폴더 이름을 쓴다 (이름은 control_path 가 가리키므로 상관없다).
- network 는 linear/linear_alpha/conv/conv_alpha (config_modules.py NetworkConfig 의 키, 확인함).

UNVERIFIED (확인할 곳을 함께 적는다):
- UNVERIFIED: ai-toolkit ModelConfig 에는 리비전(revision) 키가 없다 (그 커밋의 toolkit/config_modules.py 에
  'revision' 글자가 없음). 그래서 base_revision 은 meta 에만 적는다. 노트북(T5)이 그 리비전으로 내려받고
  name_or_path 를 받은 폴더로 바꿔야 고정이 지켜진다. 확인:
  https://github.com/ostris/ai-toolkit/blob/73c84b091dd0f5647fc6a4b59122a2efc1c8147b/toolkit/config_modules.py
- UNVERIFIED: klein-base 에 control 그림을 쓰는 edit 학습이 'sd_trainer' + control_path 로 그대로 되는지는
  예시가 없어 읽지 못했다 (BFL 문서 https://docs.bfl.ai/flux_2/flux2_klein_training_example 는
  'diffusion_trainer' 로 스타일 학습만 보여 준다). 파이프라인 확인 실행에서 본다.
- UNVERIFIED: model.quantize true, train.timestep_type "weighted", caption_dropout_rate 0.05,
  gradient_checkpointing true 는 kontext/qwen edit 예시 값이다. klein 에서 맞는지는 위 BFL 가이드로 확인한다.
- 학습 중 샘플 그림은 끈다 (train.disable_sampling true): 샘플에는 control 그림 경로가 필요하고,
  확인은 Mac 에서 mflux 로 한다. 켜려면 그 커밋의 qwen edit 예시 sample.samples[].ctrl_img 를 본다.
"""
import hashlib
import json
import os
import tempfile
import zipfile
from pathlib import Path

from simulator import lora_config, paths, training_faces as tf

PACK_FOLDER = "lora-pack"
PACK_FILE = "lora-pack.zip"
MANIFEST = "manifest.json"
CONFIG_FOLDER = "configs"
CONFIG_EXT = ".json"
PIPELINE_CHECK = "pipeline-check"
# 파이프라인 확인 실행: 9B 의 P-01 하나만 짧게 (스펙 story 7)
PIPELINE_CHECK_CHANGE = "P-01"
PIPELINE_CHECK_MODEL = "9B"
PACK_DIR_VAR = "LORA_PACK_DIR"     # 노트북이 압축을 푼 폴더 (ai-toolkit 이 ${...} 를 바꿔 준다)
REGISTRY_PATH = paths.SIM_DIR / "face_registry.json"
NOTE = ("FICTIONAL training pairs (AI-generated faces, never rated, never shown; ADR 0003, 0008). "
        "Local and Colab only; never pushed to a hub.")


class PackError(ValueError):
    """묶음을 만들 수 없을 때. 메시지에 문제를 적는다. 이때 아무 파일도 쓰지 않는다."""


def pair_base(face_id, view):
    """쌍의 기본 이름: ('tf-01', 'front') -> 'tf-01-front'. control, target, 캡션이 이 이름을 함께 쓴다."""
    return "%s-%s" % (face_id, view)


def config_name(vc, model):
    """설정 파일 이름 (확장자 뺌): ('P-01', '9B') -> 'P-01-9B'."""
    return "%s-%s" % (vc, model)


def registry_ids(path=None):
    """평가용 샘플 얼굴 id 들. 등록부는 id 만 읽고 다른 값은 쓰지 않는다."""
    p = Path(path) if path is not None else REGISTRY_PATH
    doc = json.loads(p.read_text(encoding="utf-8"))
    return sorted(e["id"] for e in doc.get("faces", []))


def _sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def training_config(cfg, vc, model, steps=None, name=None, experiment=None):
    """ai-toolkit 학습 설정 dict 하나. LoRA 4개는 모델(repo, 리비전, arch), 데이터셋, 이름만 다르다.

    experiment: None 이거나 실험 이름 (cfg["experiments"] 의 키). 실험이면 그 실험의 설정 값으로 바꾸고
    meta 에 실험 이름과 바꾼 값을 적는다. None 이면 예전과 글자 하나 다르지 않은 설정을 만든다.
    """
    lo = cfg["loras"][lora_config.lora_id(vc, model)]
    s = cfg["settings"]
    changed = None
    if experiment is not None:
        exp = cfg["experiments"][experiment]
        if exp["lora"] != lora_config.lora_id(vc, model):
            raise PackError("experiment %s is for %s, not %s" % (experiment, exp["lora"], lora_config.lora_id(vc, model)))
        # 공통 설정을 복사한 뒤 실험 값만 바꾼다 (공통 설정 원본은 그대로)
        changed = dict(exp["settings"])
        s = dict(s)
        s.update(changed)
    steps = s["steps"] if steps is None else steps
    # 저장 간격은 전체 단계 수보다 클 수 없다 (짧은 확인 실행이면 끝에서 한 번 저장)
    save_every = min(s["checkpoint_interval"], steps)
    out = {
        "job": "extension",
        "config": {
            "name": name or lora_config.lora_id(vc, model),
            "process": [{
                "type": "sd_trainer",
                "training_folder": "output",
                "device": "cuda:0",
                "network": {"type": "lora", "linear": s["rank"], "linear_alpha": s["rank_alpha"],
                            "conv": s["conv_rank"], "conv_alpha": s["conv_alpha"]},
                "save": {"dtype": "bf16", "save_every": save_every,
                         # 중간 저장을 모두 남긴다: 튜닝이 체크포인트를 고른다 (story 14)
                         "max_step_saves_to_keep": max(1, steps // save_every),
                         "push_to_hub": False},
                "datasets": [{
                    "folder_path": "${%s}/%s/target" % (PACK_DIR_VAR, vc),
                    "control_path": "${%s}/%s/control" % (PACK_DIR_VAR, vc),
                    "caption_ext": "txt",
                    "caption_dropout_rate": 0.05,
                    "cache_latents_to_disk": True,
                    "resolution": [s["resolution"]],
                }],
                "train": {"batch_size": s["batch_size"], "steps": steps, "lr": s["learning_rate"],
                          "gradient_accumulation_steps": 1, "train_unet": True, "train_text_encoder": False,
                          "gradient_checkpointing": True, "noise_scheduler": "flowmatch",
                          "optimizer": "adamw8bit", "timestep_type": "weighted", "dtype": "bf16",
                          "disable_sampling": True},
                "model": {"name_or_path": lo["base_repo"], "arch": lo["ai_toolkit_arch"], "quantize": True},
            }],
        },
        "meta": {"name": "[name]", "version": "1.0", "base_revision": lo["base_revision"],
                 "ai_toolkit_commit": cfg["ai_toolkit_commit"], "note": NOTE},
    }
    if changed is not None:
        # 나중에 설정 파일만 봐도 어떤 실험인지 알 수 있게 적어 둔다
        out["meta"]["experiment"] = experiment
        out["meta"]["experiment_settings"] = changed
    return out


def _json_bytes(x):
    return (json.dumps(x, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def plan_members(doc, folder, cfg, experiment=None):
    """압축 파일에 넣을 것들. -> [(압축 안 이름, 디스크 경로 Path 또는 bytes)] (manifest 는 빼고).

    experiment 가 있으면 그 실험의 LoRA 설정 파일만 실험 값으로 만든다 (다른 설정과 그림은 같다).
    """
    exp_lora = cfg["experiments"][experiment]["lora"] if experiment is not None else None
    folder = Path(folder)
    made = [f for f in doc["faces"] if f["status"] == "made"]
    members = []
    for vc in tf.TRAINED_CHANGES:
        for f in made:
            for v in tf.VIEWS:
                before = f["views"][v]["file"]
                base = pair_base(f["id"], v)
                # control = 전, target = 후, 캡션은 target 옆에 같은 이름으로
                members.append(("%s/control/%s.png" % (vc, base), folder / before))
                members.append(("%s/target/%s.png" % (vc, base), folder / tf.AFTER_FOLDER / tf.after_file(before, vc)))
                members.append(("%s/target/%s.txt" % (vc, base),
                                lora_config.caption_for(vc, v, cfg).encode("utf-8")))
    for vc in lora_config.LORA_CHANGES:
        for model in sorted(lora_config.MODEL_BASE_METHODS):
            use = experiment if lora_config.lora_id(vc, model) == exp_lora else None
            members.append(("%s/%s%s" % (CONFIG_FOLDER, config_name(vc, model), CONFIG_EXT),
                            _json_bytes(training_config(cfg, vc, model, experiment=use))))
    pc = training_config(cfg, PIPELINE_CHECK_CHANGE, PIPELINE_CHECK_MODEL, steps=cfg["settings"]["pipeline_check_steps"],
                         name="%s-%s" % (PIPELINE_CHECK, lora_config.lora_id(PIPELINE_CHECK_CHANGE, PIPELINE_CHECK_MODEL)))
    members.append(("%s/%s%s" % (CONFIG_FOLDER, PIPELINE_CHECK, CONFIG_EXT), _json_bytes(pc)))
    return members


def _read(src):
    return src if isinstance(src, bytes) else Path(src).read_bytes()


def _guard_registry(doc, members, ids):
    """평가용 얼굴 id 가 얼굴 목록, 파일 이름, 글 파일 안에 있으면 거절한다 (held-out 시험을 지킨다)."""
    for f in doc["faces"]:
        if f["id"] in ids:
            raise PackError("refused: %s is a rated sample face id" % f["id"])
        for v in tf.VIEWS:
            name = f["views"][v]["file"]
            hit = [i for i in ids if i in name]
            if hit:
                raise PackError("refused: file %s names rated sample face %s" % (name, hit[0]))
    for arc, src in members:
        text = arc + ("\n" + src.decode("utf-8") if isinstance(src, bytes) else "")
        hit = [i for i in ids if i in text]
        if hit:
            raise PackError("refused: %s holds rated sample face id %s" % (arc, hit[0]))


def pack_folder(experiment=None):
    """묶음 폴더 이름: 보통은 lora-pack, 실험이면 lora-pack-<실험 이름> (보통 묶음을 덮어쓰지 않게)."""
    return PACK_FOLDER if experiment is None else "%s-%s" % (PACK_FOLDER, experiment)


def build_pack(doc, folder, data_root=None, cfg=None, registry_path=None, say=print, experiment=None):
    """검사 후 묶음을 쓴다.

    doc: training_faces.load_list() 결과. folder: 학습 얼굴 그림 폴더. data_root: 기본 sim/data.
    experiment: 실험 이름 (lora_config.json 의 experiments). 주면 <data root>/lora-pack-<이름>/lora-pack.zip 에 쓰고,
    그 실험의 LoRA 설정 파일만 다르다. 압축 파일 이름은 같아서 노트북은 그대로 쓴다.
    -> {"archive": Path, "pairs": {"P-01": n, "P-03": n}, "faces": [made id], "files": n (manifest 포함),
        "manifest": dict}
    문제가 있으면 PackError (아무 파일도 쓰지 않음). 실패하면 임시 파일을 지운다.
    """
    problems = tf.check_all(doc, folder, say)
    if problems:
        raise PackError("check reported %d problem(s); nothing was written" % problems)
    made = [f["id"] for f in doc["faces"] if f["status"] == "made"]
    if not made:
        raise PackError("no made training faces; nothing was written")
    cfg = lora_config.load_lora_config() if cfg is None else cfg
    if experiment is not None and experiment not in cfg["experiments"]:
        raise PackError("unknown experiment %r; known: %s" % (experiment, sorted(cfg["experiments"]) or "none"))
    members = plan_members(doc, folder, cfg, experiment)
    _guard_registry(doc, members, registry_ids(registry_path))

    # manifest: 모든 파일의 크기와 SHA-256 (그림은 한 번씩 읽어 해시를 잰다)
    files = []
    for arc, src in members:
        b = _read(src)
        files.append({"path": arc, "size": len(b), "sha256": _sha256_bytes(b)})
    manifest = {"_note": NOTE, "ai_toolkit_commit": cfg["ai_toolkit_commit"], "faces": made,
                "pairs": {vc: len(made) * len(tf.VIEWS) for vc in tf.TRAINED_CHANGES}, "files": files}
    if experiment is not None:
        # 실험 묶음이라는 표시 (보통 묶음의 manifest 는 예전 그대로)
        manifest["experiment"] = {"name": experiment, **cfg["experiments"][experiment]}

    # 임시 파일에 다 쓴 뒤 이름을 바꾼다: 중간에 실패하면 묶음이 남지 않는다
    out_dir = paths.data_root(data_root) / pack_folder(experiment)
    made_dir = not out_dir.exists()
    out_dir.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".lora-pack-", suffix=".tmp", dir=str(out_dir))
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp, "w") as z:
            for arc, src in members:
                # PNG 는 이미 압축돼 있어 그대로 넣고, 글 파일만 줄인다
                kind = zipfile.ZIP_STORED if arc.endswith(".png") else zipfile.ZIP_DEFLATED
                z.writestr(arc, _read(src), compress_type=kind)
            z.writestr(MANIFEST, _json_bytes(manifest), compress_type=zipfile.ZIP_DEFLATED)
        archive = out_dir / PACK_FILE
        os.replace(tmp, archive)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        if made_dir and not any(out_dir.iterdir()):
            out_dir.rmdir()
        raise
    say("wrote %s (%d faces, %d pairs per change, %d files)" % (archive, len(made), len(made) * len(tf.VIEWS),
                                                                len(members) + 1))
    if experiment is not None:
        say("experiment %s: only %s's config differs (%s)" % (experiment, cfg["experiments"][experiment]["lora"],
                                                             cfg["experiments"][experiment]["settings"]))
    return {"archive": archive, "pairs": manifest["pairs"], "faces": made, "files": len(members) + 1,
            "manifest": manifest}
