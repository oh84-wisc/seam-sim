"""학습 얼굴 (ADR 0003, 0008): LoRA 학습 쌍을 만들 가상 얼굴 목록과 파일 검사.

학습 얼굴은 평가하지 않고 사용자에게 보여 주지도 않는다. 그래서 샘플 얼굴 등록부(face_registry.json)와
따로 sim/training_faces.json 에 둔다.
주인이 내려받기 전에 모든 그림을 직접 확인한다 (2026-11-22): 폴더에 있는 파일은 승인된 것이다.
그래서 얼굴 찾기(MediaPipe) 는 하지 않고, 파일만 검사한다 (아무것도 쓰지 않는다):
  .venv/bin/python sim/simulator/training_faces.py check
  - 얼굴마다 6장 (정면, 측면, 그리고 P-01/P-03 의 정면/측면 "후" 그림) 이 있는지
  - 손대지 않은 PNG 인지, OpenAI 의 C2PA 기록(caBX 청크) 이 남아 있는지
  - 목록에 적힌 해시와 같은지
복사 페이지 (프롬프트를 버튼 하나로 복사, git 에 안 들어가는 폴더에 쓴다):
  .venv/bin/python sim/simulator/training_faces.py page
학습 묶음 (check 를 먼저 하고, 문제가 없을 때만 <data root>/lora-pack/lora-pack.zip 하나를 쓴다, lora_pack.py):
  .venv/bin/python sim/simulator/training_faces.py pack [--data-root DIR]
"""
import json
import struct
import sys
from pathlib import Path

if __package__ in (None, ""):
    # 스크립트로 직접 실행할 때: sim/ 을 경로에 넣는다
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from simulator import config, paths, registry

LIST_PATH = paths.SIM_DIR / "training_faces.json"
TRAINED_CHANGES = ("P-01", "P-03")          # LoRA 를 학습할 보이는 변화
STATUSES = ("to_make", "made", "rejected")
VIEWS = config.VIEWS
AFTER_FOLDER = "after"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class TrainingListError(ValueError):
    pass


def load_list(path=None):
    """목록을 읽고 모양을 확인한다. -> dict (faces 는 순서 있는 리스트)."""
    p = Path(path) if path is not None else LIST_PATH
    doc = json.loads(p.read_text(encoding="utf-8"))
    seen = set()
    for f in doc.get("faces", []):
        fid = f.get("id")
        if not isinstance(fid, str) or not fid.startswith("tf-") or fid in seen:
            raise TrainingListError("bad or repeated id %r" % (fid,))
        seen.add(fid)
        if f.get("status") not in STATUSES:
            raise TrainingListError("%s: status must be one of %s" % (fid, STATUSES))
        for v in VIEWS:
            ve = f.get("views", {}).get(v)
            if not ve or not ve.get("file") or not str(ve.get("face_prompt", "")).strip():
                raise TrainingListError("%s: %s view needs a file and a face prompt" % (fid, v))
            if not isinstance(ve.get("follow_ups"), list):
                raise TrainingListError("%s: %s follow_ups must be a list" % (fid, v))
    if not doc.get("folder"):
        raise TrainingListError("folder missing")
    return doc


def after_file(before_file, vc):
    """'tf-01-90.png' + 'P-03' -> 'tf-01-90.P-03.png' (after 폴더 안의 이름)."""
    return before_file[:-len(".png")] + "." + vc + ".png"


def png_info(path):
    """PNG 를 읽기만 한다. -> {"png": bool, "size": (w, h) | None, "c2pa": bool}

    C2PA 기록은 PNG 의 caBX 청크에 있다. 화면 캡처나 다른 형식으로 바꾸면 사라진다.
    """
    b = Path(path).read_bytes()
    if b[:8] != PNG_SIGNATURE:
        return {"png": False, "size": None, "c2pa": False}
    w, h = struct.unpack(">II", b[16:24])
    i, c2pa = 8, False
    while i + 8 <= len(b):
        n, t = struct.unpack(">I4s", b[i:i + 8])
        if t == b"caBX" and b"c2pa" in b[i + 8:i + 8 + n]:
            c2pa = True
        i += 12 + n
        if t == b"IEND":
            break
    return {"png": True, "size": (w, h), "c2pa": c2pa}


def face_files(face):
    """얼굴 하나의 6개 파일. -> [(이름표, 폴더 기준 상대 경로, 해시를 적는 view 항목 또는 None)]"""
    out = []
    for v in VIEWS:
        ve = face["views"][v]
        out.append(("%s %s" % (face["id"], v), ve["file"], ve))
    for vc in TRAINED_CHANGES:
        for v in VIEWS:
            out.append(("%s %s %s" % (face["id"], v, vc), AFTER_FOLDER + "/" + after_file(face["views"][v]["file"], vc),
                        None))
    return out


def check_all(doc, folder, say=print):
    """모든 학습 얼굴 파일을 검사한다. 만들기 전(to_make) 얼굴의 빈 파일은 문제가 아니다. -> 문제 수."""
    folder = Path(folder)
    problems, checked, missing = 0, 0, 0
    for f in doc["faces"]:
        if f["status"] == "rejected":
            continue
        for label, rel, ve in face_files(f):
            fp = folder / rel
            if not fp.is_file():
                missing += 1
                if f["status"] == "made":
                    problems += 1
                    say("%-24s MISSING  %s" % (label, rel))
                continue
            checked += 1
            info = png_info(fp)
            bad = []
            if not info["png"]:
                bad.append("not a PNG")
            elif not info["c2pa"]:
                bad.append("no C2PA record (screenshot or converted?)")
            if ve is not None and ve["image_sha256"] is not None and ve["image_sha256"] != registry.sha256_of_file(fp):
                bad.append("HASH DIFFERS from list")
            if bad:
                problems += 1
                say("%-24s %s" % (label, "; ".join(bad)))
            else:
                say("%-24s ok, %dx%d, C2PA" % (label, info["size"][0], info["size"][1]))
    say("")
    say("checked %d file(s), %d not made yet, %d problem(s)" % (checked, missing, problems))
    return problems


# ---------------- 복사 페이지 ----------------
PAGE_FILE = "copy-page.html"
# 고치기 메시지: 측면은 docs/face-prompt-template.md 의 "How to generate" 에서 가져온다 ("gray" 만 뺐다).
# 정면은 짧은 학습 얼굴 프롬프트에 맞춰 새로 썼다 (쌍꺼풀 없음, 얇은 입술, 가리지 않음).
# 학습 쌍의 "후" 이미지 프롬프트 (주인 승인 2026-11-22, docs/training-face-prompts.md). 정면과 측면이 같다.
# P-03 은 2026-11-22 에 주인이 바꿨다 ("입술 필러" 만으로는 결과가 약했다)
AFTER_PROMPTS = {"P-01": "쌍꺼풀 수술", "P-03": "입술 필러 후 모습으로, 입술을 자연스럽게 조금 더 도톰하게"}

FIXES = {
    "front": [
        ("A crease appeared", "Same photo, but the eyes must have smooth single eyelids (monolids) with no crease."),
        ("Lips not thin", "Same photo, but the lips must be thin."),
        ("Eyes or lips covered", "Same photo, but nothing may cover the eyes or lips: no glasses, no hair over the "
         "eyes, no hand or object near the mouth."),
    ],
    "profile": [
        ("Not turned enough", "Same image and same person, but turn the head further into a true 90-degree side "
         "profile, like a standard clinical lateral photo: the camera sees only the right side of the face, the nose "
         "tip, lips and chin stick out against the background, and the cheek does not cover any part of the nose."),
        ("A crease appeared", "Same image, but keep the single eyelid (monolid) with no crease, exactly like the "
         "uploaded front photo."),
        ("Facing the wrong way", "Same image, but the face must point to the right edge of the image."),
        ("Different person", "This looks like a different person. Keep the face exactly the same as in the uploaded "
         "front photo; only the head angle should change."),
    ],
}

PAGE_HTML = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Training face prompts</title>
<style>
:root{--bg:#f6f6f4;--card:#fff;--ink:#1d1d1b;--mute:#6b6b66;--line:#deded8;--acc:#2f5d8a;--ok:#2e7d4f}
@media (prefers-color-scheme:dark){:root{--bg:#161615;--card:#20201f;--ink:#ececE8;--mute:#9d9d97;--line:#363633;--acc:#7fb0e0;--ok:#6cc08f}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.45 system-ui,sans-serif}
header{position:sticky;top:0;background:var(--bg);border-bottom:1px solid var(--line);padding:12px 16px;z-index:2}
h1{font-size:18px;margin:0 0 4px}.sub{color:var(--mute);font-size:13px}
.bar{display:flex;gap:12px;align-items:center;margin-top:8px;flex-wrap:wrap}
main{max-width:980px;margin:0 auto;padding:16px}
.face{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px;margin-bottom:12px}
.face.done{opacity:.55}.top{display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap}
.id{font-weight:700;font-size:16px}.all{font-weight:600;color:var(--ok)}.person{color:var(--mute)}
.picks{font-size:13px;color:var(--mute);margin:4px 0 10px}
.view{border-top:1px solid var(--line);padding-top:10px;margin-top:10px}
.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
button{font:inherit;border:1px solid var(--acc);color:var(--acc);background:transparent;border-radius:7px;padding:5px 11px;cursor:pointer}
button.main{background:var(--acc);color:var(--card);min-width:170px}button.copied{border-color:var(--ok);background:var(--ok);color:var(--card)}
code{font-size:13px;background:var(--bg);padding:2px 6px;border-radius:5px;border:1px solid var(--line)}
label{display:inline-flex;gap:6px;align-items:center;cursor:pointer}
details{margin-top:8px}summary{cursor:pointer;color:var(--mute);font-size:13px}
.fixes{display:flex;gap:6px;flex-wrap:wrap;margin-top:6px}.fixes button{font-size:13px;padding:3px 9px}
.hint{font-size:13px;color:var(--mute)}.row.after{margin-top:6px}
.tag{font-size:13px;font-weight:600;min-width:96px}#edits{display:inline-flex;gap:8px;flex-wrap:wrap}pre{white-space:pre-wrap;font-size:12px;background:var(--bg);padding:8px;border-radius:6px;border:1px solid var(--line)}
</style></head><body>
<header><h1>Training face prompts</h1>
<div class="sub">FICTIONAL training faces for the P-01 / P-03 edit LoRAs (ADR 0003, 0008). Never rated or shown to users. Prompts from <code>docs/training-face-prompts.md</code>, approved 2026-11-22.</div>
<div class="bar"><span id="count"></span><label><input type="checkbox" id="hide"> Hide finished faces</label></div>
<div class="bar"><span class="hint">Edit prompts (new chat, upload the original):</span><span id="edits"></span></div></header>
<main id="list"></main>
<script>
// 데이터는 만들 때 이 파일 안에 들어간다 (sim/training_faces.json 의 사본). 아무 곳에도 보내지 않는다.
const DATA = __DATA__;
const FIXES = __FIXES__;
const AFTER = __AFTER__;
const KEY = "tf-copy-page-done";

// 체크 상태는 이 브라우저에만 저장한다 (막혀 있으면 저장 없이 동작)
function loadDone(){ try { return JSON.parse(localStorage.getItem(KEY) || "{}"); } catch(e){ return {}; } }
function saveDone(d){ try { localStorage.setItem(KEY, JSON.stringify(d)); } catch(e){} }
let done = loadDone();

// 클립보드 복사: 기본 API, 안 되면 숨긴 글상자로 복사
async function copyText(text, btn){
  let ok = false;
  try { await navigator.clipboard.writeText(text); ok = true; } catch(e){
    const t = document.createElement("textarea"); t.value = text; document.body.appendChild(t); t.select();
    try { ok = document.execCommand("copy"); } catch(e2){} t.remove();
  }
  const old = btn.textContent; btn.textContent = ok ? "Copied" : "Copy failed"; btn.classList.add("copied");
  setTimeout(function(){ btn.textContent = old; btn.classList.remove("copied"); }, 1400);
}

function el(tag, attrs, kids){
  const e = document.createElement(tag);
  for (const k in (attrs || {})) { if (k === "text") e.textContent = attrs[k]; else e.setAttribute(k, attrs[k]); }
  (kids || []).forEach(function(c){ e.appendChild(c); });
  return e;
}

function copyButton(label, text, cls){
  const b = el("button", {text: label, class: cls || ""});
  b.addEventListener("click", function(){ copyText(text, b); });
  return b;
}

function viewBlock(face, view){
  const v = face.views[view];
  const id = face.id + ":" + view;
  const box = el("input", {type: "checkbox"}); box.checked = !!done[id];
  box.addEventListener("change", function(){ done[id] = box.checked; saveDone(done); render(); });
  const step = view === "front"
    ? "New ChatGPT chat → paste → download the PNG (not a screenshot)."
    : "New chat → upload " + face.views.front.file + " → paste → download the PNG.";
  const fixes = el("div", {class: "fixes"}, FIXES[view].map(function(f){ return copyButton(f[0], f[1]); }));
  const pre = el("pre", {text: v.face_prompt});
  return el("div", {class: "view"}, [
    el("div", {class: "row"}, [
      copyButton("Copy " + view + " prompt", v.face_prompt, "main"),
      el("span", {class: "hint", text: "save as"}), el("code", {text: "sim/data/training-faces/" + v.file}),
      el("label", {}, [box, el("span", {text: "saved"})]),
    ]),
    el("div", {class: "hint", text: step}),
    el("details", {}, [el("summary", {text: "Fix-up messages (send in the same chat)"}), fixes]),
    el("details", {}, [el("summary", {text: "Show prompt"}), pre]),
  ]);
}

function afterBlock(face){
  const rows = [];
  Object.keys(AFTER).forEach(function(vc){
    ["front", "profile"].forEach(function(view){
      const src = face.views[view].file;
      const file = src.replace(".png", "." + vc + ".png");
      const id = face.id + ":after:" + vc + ":" + view;
      const box = el("input", {type: "checkbox"}); box.checked = !!done[id];
      box.addEventListener("change", function(){ done[id] = box.checked; saveDone(done); render(); });
      rows.push(el("div", {class: "row after"}, [
        el("span", {class: "tag", text: vc + " " + view}),
        copyButton("Copy " + vc + " prompt", AFTER[vc], "main"),
        el("span", {class: "hint", text: "upload " + src + ", save as"}),
        el("code", {text: "sim/data/training-faces/after/" + file}),
        el("label", {}, [box, el("span", {text: "saved"})]),
      ]));
    });
  });
  return el("div", {class: "view"}, [
    el("div", {class: "hint", text: "After edits: a new chat for each, starting from the original before image."}),
  ].concat(rows));
}

function faceIds(face){
  const ids = [face.id + ":front", face.id + ":profile"];
  Object.keys(AFTER).forEach(function(vc){ ["front", "profile"].forEach(function(v){
    ids.push(face.id + ":after:" + vc + ":" + v); }); });
  return ids;
}

// 얼굴 카드 위쪽의 "6장 모두 저장" 체크: 한 번에 6개를 켜거나 끈다
function allBox(face){
  const ids = faceIds(face);
  const box = el("input", {type: "checkbox"});
  box.checked = ids.every(function(id){ return done[id]; });
  box.addEventListener("change", function(){
    ids.forEach(function(id){ done[id] = box.checked; }); saveDone(done); render();
  });
  return el("label", {class: "all"}, [box, el("span", {text: "all " + ids.length + " saved"})]);
}

function render(){
  const list = document.getElementById("list"); list.textContent = "";
  const hide = document.getElementById("hide").checked;
  let n = 0, a = 0;
  DATA.faces.forEach(function(f){
    const finished = faceIds(f).every(function(id){ return done[id]; });
    if (done[f.id + ":front"]) n++; if (done[f.id + ":profile"]) n++;
    Object.keys(AFTER).forEach(function(vc){ ["front", "profile"].forEach(function(v){
      if (done[f.id + ":after:" + vc + ":" + v]) a++; }); });
    if (hide && finished) return;
    const p = f.picks;
    const card = el("section", {class: "face" + (finished ? " done" : ""), id: f.id}, [
      el("div", {class: "top"}, [el("span", {class: "id", text: f.id}), allBox(f),
        el("span", {class: "person", text: f.person})]),
      el("div", {class: "picks", text: "Scene: " + p.scene}),
      viewBlock(f, "front"), viewBlock(f, "profile"), afterBlock(f),
    ]);
    list.appendChild(card);
  });
  document.getElementById("count").textContent = n + " / " + (DATA.faces.length * 2) + " before images, " +
    a + " / " + (DATA.faces.length * 2 * Object.keys(AFTER).length) + " after images saved";
}
// 위쪽 막대: 변화마다 복사 버튼 하나
Object.keys(AFTER).forEach(function(vc){
  document.getElementById("edits").appendChild(copyButton(vc + ": " + AFTER[vc], AFTER[vc], "main"));
});
document.getElementById("hide").addEventListener("change", render);
render();
</script></body></html>
"""


def build_page(doc):
    """복사 페이지 HTML 한 장 (데이터를 안에 넣는다). 스크립트 안에서 끊기지 않게 '</' 를 바꿔 넣는다."""
    data = {"faces": [{"id": f["id"], "person": f["person"], "picks": f["picks"],
                       "views": {v: {"file": f["views"][v]["file"], "face_prompt": f["views"][v]["face_prompt"]}
                                 for v in VIEWS}} for f in doc["faces"]]}
    def js(x):
        return json.dumps(x, ensure_ascii=False).replace("</", "<\\/")
    return PAGE_HTML.replace("__DATA__", js(data)).replace("__FIXES__", js(FIXES)).replace("__AFTER__", js(AFTER_PROMPTS))


def main(argv=None, say=print, list_path=None, folder=None):
    """명령 실행. list_path, folder 는 테스트가 가상 목록과 임시 폴더를 넣을 때만 쓴다."""
    argv = list(sys.argv[1:] if argv is None else argv)
    data_root = None
    experiment = None
    # pack 뒤의 선택 인자: --data-root DIR, --experiment NAME (순서 상관없이, 각각 한 번씩)
    if argv[:1] == ["pack"]:
        rest, ok = argv[1:], True
        while rest and ok:
            if rest[0] == "--data-root" and len(rest) >= 2 and data_root is None:
                data_root, rest = rest[1], rest[2:]
            elif rest[0] == "--experiment" and len(rest) >= 2 and experiment is None:
                experiment, rest = rest[1], rest[2:]
            else:
                ok = False
        argv = ["pack"] if ok else argv
    if argv not in (["check"], ["page"], ["pack"]):
        say("usage: training_faces.py check | page | pack [--data-root DIR] [--experiment NAME]\n"
            "  check: checks the files in sim/data/training-faces against sim/training_faces.json (writes nothing)\n"
            "  page:  writes the copy page to sim/data/training-faces/" + PAGE_FILE + "\n"
            "  pack:  runs check, then (only if there is no problem) writes <data root>/lora-pack/lora-pack.zip\n"
            "         with the P-01 and P-03 datasets, the ai-toolkit configs and a manifest (data root: sim/data)\n"
            "         --experiment NAME: a separate pack in <data root>/lora-pack-NAME/ where only that\n"
            "         experiment's LoRA config differs (experiments are listed in sim/lora_config.json)")
        return 2
    doc = load_list(list_path)
    faces = Path(folder) if folder is not None else paths.REPO_ROOT / doc["folder"]
    if argv[0] == "page":
        out = faces / PAGE_FILE
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(build_page(doc), encoding="utf-8")
        say("wrote %s" % out)
        return 0
    if argv[0] == "pack":
        # 여기서만 불러온다 (lora_pack 이 이 모듈을 불러오므로 서로 맞물리지 않게)
        from simulator import lora_pack
        try:
            lora_pack.build_pack(doc, faces, data_root=data_root, say=say, experiment=experiment)
        except lora_pack.PackError as e:
            say("pack refused: %s" % e)
            return 1
        return 0
    return 1 if check_all(doc, faces, say) else 0


if __name__ == "__main__":
    sys.exit(main())
