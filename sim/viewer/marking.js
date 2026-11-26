// 주인 표시 페이지 (얼굴 만들기 평가 T11). 프레임워크 없이 그냥 자바스크립트.
// 보이는 글은 모두 GET /api/strings (한국어 표) 에서 온다. 이 파일 코드에는 한글이 없다.
// 가리기: 서버가 표시하지 않은 후보와 평가하지 않은 예시 그림에는 판정을 보내지 않는다.
// 이 페이지도 저장한 뒤에 받은 판정만 그린다.

"use strict";

var API = "/api/review/marking";
var ANSWERS = ["yes", "no", "not_sure"];
var TRAIT_MARKS = ["yes", "no"];

// 이 페이지가 쓰는 문자열 키 (테스트가 ko 와 en 에 모두 있는지 본다)
var KEYS = [
  "view.marking_title", "view.marking_nav", "view.marking_run", "view.marking_fictional",
  "view.marking_no_runs", "view.marking_tab_traits", "view.marking_tab_illustrations",
  "view.marking_candidate", "view.marking_progress", "view.marking_no_candidates",
  "view.marking_no_illustrations", "view.marking_trait_question", "view.marking_trait_hint",
  "view.marking_col_trait", "view.marking_col_pick", "view.marking_col_mark", "view.marking_col_judge",
  "view.marking_visible_yes", "view.marking_visible_no", "view.marking_judge_hidden",
  "view.marking_judge_value", "view.marking_verdict_yes", "view.marking_verdict_no",
  "view.marking_verdict_not_in_frame", "view.marking_verdict_none", "view.marking_same",
  "view.marking_different", "view.marking_save", "view.marking_incomplete", "view.marking_check_hidden",
  "view.marking_check_result", "view.marking_check_passed", "view.marking_check_failed",
  "view.marking_agreement_title", "view.marking_agreement_traits", "view.marking_agreement_illustrations",
  "view.marking_agreement_none",
  "view.nav_review", "view.nav_tuning", "view.nav_summary", "view.front", "view.profile",
  "view.original", "view.illustration", "view.previous", "view.next", "view.progress",
  "view.item_position", "view.loading", "view.load_error", "view.review_off",
  "rating.question", "rating.hint_views", "rating.answer.yes", "rating.answer.no", "rating.answer.not_sure",
  "rating.note", "rating.saved", "rating.saving", "rating.save_failed", "rating.unrated",
  "label.original", "error.E_NETWORK", "error.E_REVIEW_MODE_OFF"
];

// ---------- 문자열 ----------
var STR = {};

// 키 하나를 글로. {이름} 칸은 vars 로 채운다. 모르는 키는 키 그대로 (눈에 잘 띄게).
function t(key, vars) {
  var value = STR[key];
  if (value === undefined || value === null) {
    return key;
  }
  if (Array.isArray(value)) {
    value = value.join(" / ");
  }
  var text = String(value);
  if (vars) {
    for (var name in vars) {
      text = text.split("{" + name + "}").join(String(vars[name]));
    }
  }
  return text;
}

function el(id) {
  return document.getElementById(id);
}

function show(node, visible) {
  if (visible) {
    node.classList.remove("hidden");
  } else {
    node.classList.add("hidden");
  }
}

function fillStaticText() {
  var nodes = document.querySelectorAll("[data-key]");
  for (var i = 0; i < nodes.length; i++) {
    nodes[i].textContent = t(nodes[i].getAttribute("data-key"));
  }
}

function showMessage(text, isError) {
  var box = el("message");
  box.textContent = text;
  box.className = isError ? "message error" : "message";
  show(box, true);
}

function errorText(body, fallbackKey) {
  if (body && typeof body.error === "string" && STR[body.error] !== undefined) {
    return t(body.error);
  }
  return t(fallbackKey);
}

// ---------- 서버 호출 (같은 로컬 서버의 상대 주소만) ----------
function getJson(url, done, fail) {
  fetch(url, { cache: "no-store" }).then(function (resp) {
    return resp.json().then(function (body) {
      if (resp.ok) {
        done(body);
      } else {
        fail(errorText(body, "view.load_error"), body);
      }
    }, function () {
      fail(t("view.load_error"), null);
    });
  }, function () {
    fail(t("error.E_NETWORK"), null);
  });
}

function postJson(url, payload, done, fail) {
  fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload)
  }).then(function (resp) {
    return resp.json().then(function (body) {
      if (resp.ok) {
        done(body);
      } else {
        fail(errorText(body, "rating.save_failed"));
      }
    }, function () {
      fail(t("rating.save_failed"));
    });
  }, function () {
    fail(t("error.E_NETWORK"));
  });
}

// ---------- 페이지 상태 (그냥 변수 하나) ----------
var state = {
  runs: [],
  runId: null,
  tab: "traits",
  traits: null,       // GET candidates 응답
  tIndex: 0,
  draft: {},          // 지금 후보에서 고르는 중인 표시 {특징: yes|no}
  ills: null,         // GET illustrations 응답
  iIndex: 0
};

// 주소의 ?run=&tab= 를 읽는다 (다시 열어도 같은 자리)
function readQuery() {
  var q = new URLSearchParams(window.location.search);
  return { run: q.get("run"), tab: q.get("tab") === "illustrations" ? "illustrations" : "traits" };
}

function writeQuery() {
  var q = new URLSearchParams();
  if (state.runId) {
    q.set("run", state.runId);
  }
  q.set("tab", state.tab);
  window.history.replaceState(null, "", "marking.html?" + q.toString());
}

function runUrl(rest) {
  return API + "/runs/" + encodeURIComponent(state.runId) + rest;
}

// ---------- 판정-주인 일치 (보고서 숫자) ----------
function rateText(rate) {
  return rate === null || rate === undefined ? "-" : (Math.round(rate * 1000) / 10) + "%";
}

function agreementLine(key, a, tabKey) {
  // 아직 표시가 없으면 그 단계 이름 + "아직 표시하지 않았습니다"
  if (!a) {
    return t(tabKey) + ": " + t("view.marking_agreement_none");
  }
  return t(key, { agree: a.agree, disagree: a.disagree, not_sure: a.not_sure,
    rate: rateText(a.agreement_rate), marked: a.marked, total: a.total });
}

function renderAgreement(agreement) {
  var a = agreement || {};
  el("agreement-traits").textContent = agreementLine("view.marking_agreement_traits", a.traits,
    "view.marking_tab_traits");
  el("agreement-illustrations").textContent = agreementLine("view.marking_agreement_illustrations", a.illustrations,
    "view.marking_tab_illustrations");
}

// ---------- 실행 고르기 ----------
function renderRunBar() {
  var sel = el("run-select");
  sel.innerHTML = "";
  for (var i = 0; i < state.runs.length; i++) {
    var opt = document.createElement("option");
    opt.value = state.runs[i].run_id;
    opt.textContent = state.runs[i].run_id;
    sel.appendChild(opt);
  }
  sel.value = state.runId;
  var run = currentRun();
  show(el("run-fictional"), !!(run && run.fictional));
  el("tab-traits").setAttribute("aria-pressed", state.tab === "traits" ? "true" : "false");
  el("tab-illustrations").setAttribute("aria-pressed", state.tab === "illustrations" ? "true" : "false");
  renderAgreement(run ? run.agreement : null);
}

function currentRun() {
  for (var i = 0; i < state.runs.length; i++) {
    if (state.runs[i].run_id === state.runId) {
      return state.runs[i];
    }
  }
  return null;
}

function setAgreement(agreement) {
  var run = currentRun();
  if (run) {
    run.agreement = agreement;
  }
  renderAgreement(agreement);
}

// ---------- 1단계: 특징 표시 ----------
function verdictText(v) {
  if (v === "yes" || v === "no" || v === "not_in_frame") {
    return t("view.marking_verdict_" + v);
  }
  return t("view.marking_verdict_none");
}

function loadTraits() {
  getJson(runUrl("/candidates"), function (data) {
    state.traits = data;
    if (state.tIndex >= data.items.length) {
      state.tIndex = 0;
    }
    renderTraits();
  }, function (text) {
    showMessage(text, true);
  });
}

function renderTraits() {
  var data = state.traits;
  show(el("ill-section"), false);
  if (!data || data.items.length === 0) {
    show(el("traits-section"), false);
    showMessage(t("view.marking_no_candidates"), false);
    return;
  }
  show(el("message"), false);
  show(el("traits-section"), true);
  var item = data.items[state.tIndex];
  // 이미 저장한 표시가 있으면 그것에서 시작, 아니면 빈 표시
  state.draft = {};
  if (item.marks) {
    for (var k in item.marks) {
      state.draft[k] = item.marks[k];
    }
  }
  el("t-progress").textContent = t("view.marking_progress", { done: data.done, total: data.total });
  var jump = el("t-jump");
  jump.innerHTML = "";
  for (var i = 0; i < data.items.length; i++) {
    var opt = document.createElement("option");
    opt.value = String(i);
    opt.textContent = t("view.item_position", { index: i + 1, total: data.items.length }) + "  " +
      t("view.marking_candidate", { build: data.items[i].index, candidate: data.items[i].candidate }) +
      (data.items[i].marks ? "  ✓" : "");
    jump.appendChild(opt);
  }
  jump.value = String(state.tIndex);
  el("t-prev").disabled = state.tIndex === 0;
  el("t-next").disabled = state.tIndex === data.items.length - 1;
  el("t-title").textContent = t("view.marking_candidate", { build: item.index, candidate: item.candidate });
  // 후보 그림 (서버가 AI 생성 라벨 띠를 붙여 보낸다)
  el("t-front").src = item.views.front;
  el("t-profile").src = item.views.profile;
  el("t-front").alt = t("label.original");
  el("t-profile").alt = t("label.original");
  renderTraitRows(item);
  el("t-state").textContent = "";
  el("t-state").className = "save-state";
}

function renderTraitRows(item) {
  var body = el("t-rows");
  body.innerHTML = "";
  for (var i = 0; i < item.picks.length; i++) {
    var p = item.picks[i];
    var tr = document.createElement("tr");
    var c1 = document.createElement("td");
    c1.textContent = t(p.trait_key);
    var c2 = document.createElement("td");
    c2.textContent = t(p.value_key);
    var c3 = document.createElement("td");
    for (var j = 0; j < TRAIT_MARKS.length; j++) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = "marking-mark";
      b.setAttribute("data-trait", p.trait);
      b.setAttribute("data-mark", TRAIT_MARKS[j]);
      b.setAttribute("aria-pressed", state.draft[p.trait] === TRAIT_MARKS[j] ? "true" : "false");
      b.textContent = t("view.marking_visible_" + TRAIT_MARKS[j]);
      b.addEventListener("click", onMarkClick);
      c3.appendChild(b);
    }
    var c4 = document.createElement("td");
    // 판정 에이전트의 답: 이 후보의 표시를 저장한 뒤에만 서버가 보낸다
    if (item.judge && item.judge[p.trait]) {
      var j2 = item.judge[p.trait];
      var same = item.marks && item.marks[p.trait] === j2.visible;
      c4.textContent = t("view.marking_judge_value", { front: verdictText(j2.front), profile: verdictText(j2.profile) }) +
        "  (" + t(same ? "view.marking_same" : "view.marking_different") + ")";
      c4.className = same ? "marking-same" : "marking-different";
    } else {
      c4.textContent = t("view.marking_judge_hidden");
      c4.className = "marking-hidden";
    }
    tr.appendChild(c1);
    tr.appendChild(c2);
    tr.appendChild(c3);
    tr.appendChild(c4);
    body.appendChild(tr);
  }
}

function onMarkClick(ev) {
  var b = ev.currentTarget;
  state.draft[b.getAttribute("data-trait")] = b.getAttribute("data-mark");
  // 같은 줄의 두 단추 눌림 표시만 바꾼다
  var row = b.parentNode.querySelectorAll("button");
  for (var i = 0; i < row.length; i++) {
    row[i].setAttribute("aria-pressed", row[i] === b ? "true" : "false");
  }
}

function saveTraits() {
  var item = state.traits.items[state.tIndex];
  var marks = {};
  for (var i = 0; i < item.picks.length; i++) {
    var tid = item.picks[i].trait;
    if (TRAIT_MARKS.indexOf(state.draft[tid]) < 0) {
      el("t-state").textContent = t("view.marking_incomplete");
      el("t-state").className = "save-state error";
      return;
    }
    marks[tid] = state.draft[tid];
  }
  el("t-state").textContent = t("rating.saving");
  el("t-state").className = "save-state";
  postJson(runUrl("/candidates"), { id: item.id, marks: marks }, function (body) {
    // 저장한 뒤에야 판정이 담긴 항목을 받는다
    if (!item.marks) {
      state.traits.done += 1;
    }
    state.traits.items[state.tIndex] = body.item;
    setAgreement(body.agreement);
    renderTraits();
    el("t-state").textContent = t("rating.saved");
  }, function (text) {
    el("t-state").textContent = text;
    el("t-state").className = "save-state error";
  });
}

// ---------- 2단계: 예시 그림 평가 (가려진 평가) ----------
function loadIllustrations() {
  getJson(runUrl("/illustrations"), function (data) {
    state.ills = data;
    if (state.iIndex >= data.items.length) {
      state.iIndex = 0;
    }
    renderIllustrations();
  }, function (text) {
    showMessage(text, true);
  });
}

function setImage(id, url) {
  var img = el(id);
  if (url) {
    img.src = url;
  } else {
    img.removeAttribute("src");
  }
}

function renderIllustrations() {
  var data = state.ills;
  show(el("traits-section"), false);
  if (!data || data.items.length === 0) {
    show(el("ill-section"), false);
    showMessage(t("view.marking_no_illustrations"), false);
    return;
  }
  show(el("message"), false);
  show(el("ill-section"), true);
  var item = data.items[state.iIndex];
  el("i-progress").textContent = t("view.progress", { done: data.done, total: data.total });
  var jump = el("i-jump");
  jump.innerHTML = "";
  for (var i = 0; i < data.items.length; i++) {
    var opt = document.createElement("option");
    opt.value = String(i);
    opt.textContent = t("view.item_position", { index: i + 1, total: data.items.length }) + "  " +
      t(data.items[i].change_key) + (data.items[i].answer ? "  ✓" : "");
    jump.appendChild(opt);
  }
  jump.value = String(state.iIndex);
  el("i-prev").disabled = state.iIndex === 0;
  el("i-next").disabled = state.iIndex === data.items.length - 1;
  // 그림 파일에는 이미 라벨 띠가 있다 (원본: AI 생성 얼굴, 예시 그림: 예측이 아님)
  var front = item.views.front || {};
  var profile = item.views.profile || null;
  setImage("i-front-original", front.original);
  setImage("i-front-illustration", front.illustration);
  show(el("i-profile-panel"), !!profile);
  setImage("i-profile-original", profile ? profile.original : null);
  setImage("i-profile-illustration", profile ? profile.illustration : null);
  el("i-question").textContent = t(data.question_key, { change: t(item.change_key) });
  el("i-hint").textContent = t(data.hint_key);
  for (var a = 0; a < ANSWERS.length; a++) {
    el("i-answer-" + ANSWERS[a]).setAttribute("aria-pressed", item.answer === ANSWERS[a] ? "true" : "false");
  }
  el("i-note").value = item.note || "";
  el("i-state").textContent = item.answer ? "" : t("rating.unrated");
  el("i-state").className = "save-state";
  renderCheck(item.judge);
}

// 자동 확인 결과: 평가를 저장한 항목에만 있다
function renderCheck(judge) {
  if (!judge) {
    el("i-check").textContent = t("view.marking_check_hidden");
    el("i-check").className = "marking-check marking-hidden";
    return;
  }
  el("i-check").textContent = t("view.marking_check_result", {
    result: t(judge.passed ? "view.marking_check_passed" : "view.marking_check_failed"),
    attempts: (judge.attempts || []).length
  });
  el("i-check").className = "marking-check";
}

function saveIllustration(answer) {
  var item = state.ills.items[state.iIndex];
  el("i-state").textContent = t("rating.saving");
  el("i-state").className = "save-state";
  postJson(runUrl("/illustrations"), { id: item.id, answer: answer, note: el("i-note").value },
    function (body) {
      if (!item.answer) {
        state.ills.done += 1;
      }
      item.answer = body.entry.answer;
      item.note = body.entry.note;
      item.changes = body.entry.changes;
      item.judge = body.judge;
      setAgreement(body.agreement);
      renderIllustrations();
      el("i-state").textContent = t("rating.saved");
    }, function (text) {
      el("i-state").textContent = text;
      el("i-state").className = "save-state error";
    });
}

// ---------- 화면 바꾸기 ----------
function openTab() {
  writeQuery();
  renderRunBar();
  if (state.tab === "traits") {
    loadTraits();
  } else {
    loadIllustrations();
  }
}

function wireEvents() {
  el("run-select").addEventListener("change", function () {
    state.runId = el("run-select").value;
    state.tIndex = 0;
    state.iIndex = 0;
    openTab();
  });
  el("tab-traits").addEventListener("click", function () {
    state.tab = "traits";
    openTab();
  });
  el("tab-illustrations").addEventListener("click", function () {
    state.tab = "illustrations";
    openTab();
  });
  el("t-prev").addEventListener("click", function () {
    state.tIndex = Math.max(0, state.tIndex - 1);
    renderTraits();
  });
  el("t-next").addEventListener("click", function () {
    state.tIndex = Math.min(state.traits.items.length - 1, state.tIndex + 1);
    renderTraits();
  });
  el("t-jump").addEventListener("change", function () {
    state.tIndex = parseInt(el("t-jump").value, 10) || 0;
    renderTraits();
  });
  el("t-save").addEventListener("click", saveTraits);
  el("i-prev").addEventListener("click", function () {
    state.iIndex = Math.max(0, state.iIndex - 1);
    renderIllustrations();
  });
  el("i-next").addEventListener("click", function () {
    state.iIndex = Math.min(state.ills.items.length - 1, state.iIndex + 1);
    renderIllustrations();
  });
  el("i-jump").addEventListener("change", function () {
    state.iIndex = parseInt(el("i-jump").value, 10) || 0;
    renderIllustrations();
  });
  for (var a = 0; a < ANSWERS.length; a++) {
    el("i-answer-" + ANSWERS[a]).addEventListener("click", function (ev) {
      saveIllustration(ev.currentTarget.getAttribute("data-answer"));
    });
  }
}

// ---------- 시작 ----------
function start() {
  getJson("/api/strings", function (data) {
    STR = data.ko || {};
    fillStaticText();
    document.title = t("view.marking_title");
    wireEvents();
    getJson(API + "/runs", function (body) {
      state.runs = body.runs || [];
      if (state.runs.length === 0) {
        showMessage(t("view.marking_no_runs"), false);
        return;
      }
      var q = readQuery();
      state.tab = q.tab;
      state.runId = state.runs[0].run_id;
      for (var i = 0; i < state.runs.length; i++) {
        if (state.runs[i].run_id === q.run) {
          state.runId = q.run;
        }
      }
      openTab();
    }, function (text, body) {
      // 검토 모드가 꺼져 있으면 404 error.E_REVIEW_MODE_OFF
      if (body && body.error === "error.E_REVIEW_MODE_OFF") {
        showMessage(t("view.review_off"), true);
      } else {
        showMessage(text, true);
      }
    });
  }, function () {
    showMessage("Could not load strings", true);
  });
}

start();
