"""학습 얼굴 (ADR 0003, 0008): LoRA 학습 쌍을 만들 가상 얼굴 목록과 검사.

학습 얼굴은 평가하지 않고 사용자에게 보여 주지도 않는다. 그래서 샘플 얼굴 등록부(face_registry.json)와
따로 sim/training_faces.json 에 둔다. 이 모듈은 검사만 한다 (파일을 쓰지 않는다):
  .venv/bin/python sim/simulator/training_faces.py check
복사 페이지 (프롬프트를 버튼 하나로 복사, git 에 안 들어가는 폴더에 쓴다):
  .venv/bin/python sim/simulator/training_faces.py page
샘플 얼굴과 같은 길 (가운데 정사각형 -> 얼굴 찾기 -> 장면 검사 -> 부위 면적) 을 쓰되, 부위는 학습할
보이는 변화(P-01, P-03)만 본다. 학습 얼굴은 일부러 몇 도 돌아가 있을 수 있어서, 정면 기준을 넘으면
"참고" 로만 알리고 문제로 세지 않는다.
"""
import json
import sys
import time
from pathlib import Path

if __package__ in (None, ""):
    # 스크립트로 직접 실행할 때: sim/ 을 경로에 넣는다
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np

from simulator import config, face_input, paths, regions, registry

LIST_PATH = paths.SIM_DIR / "training_faces.json"
TRAINED_CHANGES = ("P-01", "P-03")          # LoRA 를 학습할 보이는 변화
STATUSES = ("to_make", "made", "rejected")
VIEWS = config.VIEWS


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


def trained_changes(visible_changes):
    """보이는 변화 설정에서 학습할 것만 고른다."""
    return {k: visible_changes[k] for k in TRAINED_CHANGES}


def check_one(image_path, view, detector, settings, vcs):
    """그림 한 장 검사. -> {"problem": 문자열|None, "note": 문자열|None, "landmarks": 배열|None, "secs": 초}"""
    size = int(settings["face_input_size"])
    t0 = time.perf_counter()
    sq = face_input.square_image(face_input.read_rgb(image_path), size)
    found = [np.asarray(a, dtype=np.float64).reshape(-1, 2) for a in (detector(sq) or [])]
    secs = time.perf_counter() - t0
    if len(found) != 1:
        why = face_input.NO_FACE if not found else face_input.MULTIPLE_FACES
        return {"problem": "%s (%d faces found)" % (why, len(found)), "note": None, "landmarks": None, "secs": secs}
    chk = face_input.check_landmarks(found[0], view, settings, vcs)
    off = chk["offset_frac"]
    if chk["reason"] is not None:
        if view == registry.FRONT and chk["reason"] == face_input.NOT_FRONTAL:
            # 학습 얼굴은 몇 도 돌아가도 된다: 부위는 그대로 재고, 참고로만 알린다
            chk = face_input.check_landmarks(found[0], view, dict(settings, frontal_limit_frac_W=1.0), vcs)
            note = "turned beyond the sample-face limit (offset %.2f%% of W, limit %.2f%%); fine if only a few " \
                   "degrees" % (100 * off, 100 * float(settings["frontal_limit_frac_W"]))
        else:
            # 측면은 샘플 얼굴과 같은 기준 (진짜 측면, 오른쪽을 봄)
            return {"problem": "%s (offset %.2f%% of span)" % (chk["reason"], 100 * off), "note": None,
                    "landmarks": None, "secs": secs}
    else:
        note = None
    bad = [k for k, v in chk["regions"].items() if v["status"] != regions.OK]
    if bad:
        return {"problem": "regions out of bounds: " + ", ".join(bad), "note": note, "landmarks": found[0],
                "secs": secs}
    return {"problem": None, "note": note, "landmarks": found[0], "secs": secs}


def check_all(doc, folder, detector, settings, visible_changes, say=print):
    """목록의 모든 학습 얼굴 그림을 검사한다. 없는 파일은 '아직 없음' 으로 센다. -> 문제 수."""
    vcs = trained_changes(visible_changes)
    folder = Path(folder)
    problems, checked, missing = 0, 0, 0
    for f in doc["faces"]:
        for v in VIEWS:
            ve = f["views"][v]
            label = f["id"] if v == registry.FRONT else "%s (profile)" % f["id"]
            fp = folder / ve["file"]
            if not fp.is_file():
                missing += 1
                if f["status"] == "made":
                    problems += 1
                    say("%-16s MISSING  status is made but %s is not in %s" % (label, ve["file"], folder))
                continue
            checked += 1
            sha = registry.sha256_of_file(fp)
            if ve["image_sha256"] is None:
                sha_text = "hash not recorded"
            elif ve["image_sha256"] == sha:
                sha_text = "hash matches"
            else:
                problems += 1
                sha_text = "HASH DIFFERS from list"
            r = check_one(fp, v, detector, settings, vcs)
            head = "%-16s %s, %.1f s" % (label, sha_text, r["secs"])
            if r["problem"]:
                problems += 1
                say("%s: %s" % (head, r["problem"]))
            else:
                say("%s: one face, %s and %s in bounds" % (head, v, " and ".join(TRAINED_CHANGES)))
            if r["note"]:
                say("%-16s note: %s" % ("", r["note"]))
    say("")
    say("checked %d image(s), %d not made yet, %d problem(s)" % (checked, missing, problems))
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
.id{font-weight:700;font-size:16px}.person{color:var(--mute)}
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

function render(){
  const list = document.getElementById("list"); list.textContent = "";
  const hide = document.getElementById("hide").checked;
  let n = 0, a = 0;
  DATA.faces.forEach(function(f){
    const finished = done[f.id + ":front"] && done[f.id + ":profile"];
    if (done[f.id + ":front"]) n++; if (done[f.id + ":profile"]) n++;
    Object.keys(AFTER).forEach(function(vc){ ["front", "profile"].forEach(function(v){
      if (done[f.id + ":after:" + vc + ":" + v]) a++; }); });
    if (hide && finished) return;
    const p = f.picks;
    const card = el("section", {class: "face" + (finished ? " done" : ""), id: f.id}, [
      el("div", {class: "top"}, [el("span", {class: "id", text: f.id}), el("span", {class: "person", text: f.person})]),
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


def main(argv=None, detector=None, say=print):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] not in (["check"], ["page"]):
        say("usage: training_faces.py check | page\n"
            "  check: checks sim/data/training-faces against sim/training_faces.json (writes nothing)\n"
            "  page:  writes the copy page to sim/data/training-faces/" + PAGE_FILE)
        return 2
    doc = load_list()
    if argv[0] == "page":
        out = paths.REPO_ROOT / doc["folder"] / PAGE_FILE
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(build_page(doc), encoding="utf-8")
        say("wrote %s" % out)
        return 0
    settings = config.load_settings(config.config_path("settings"))
    vcs = config.load_visible_changes(config.config_path("visible_changes"))
    if detector is None:
        detector = face_input.make_mediapipe_detector(settings)
    folder = paths.REPO_ROOT / doc["folder"]
    return 1 if check_all(doc, folder, detector, settings, vcs, say) else 0


if __name__ == "__main__":
    sys.exit(main())
