// Review viewer, tuning results page and summary page (plain JavaScript, no framework, no build step).
// All visible text comes from GET /api/strings (Korean map). This file holds no Korean text.
// Note: the project asks for Korean code comments, but the AC-S4 test (test_viewer_static.py,
// test_no_hangul_anywhere) checks every byte of every viewer file, comments included,
// so the comments here are short, simple English.

"use strict";

// Fixed numbers from the spec: opacity starts at 50, Blink switches every 250 ms.
var OPACITY_DEFAULT = 50;
var BLINK_INTERVAL_MS = 250;
var ZOOM_LEVELS = [1, 2, 3];
// The two fixed views, in screen order (front first).
var VIEWS = ["front", "profile"];
// The rounds. The review page opens the round named in ?round=, else tuning.
// "real" = real-person round (ADR 0017): rated the same way, never counted in the summary.
var ROUNDS = ["tuning", "final", "real"];
var ANSWERS = ["yes", "no", "not_sure"];

// Every string key the pages use. The static tests read this list (and data-key attributes)
// and check that each key exists in both "ko" and "en".
var KEYS = [
  "view.review_title", "view.review_title_real", "view.summary_title", "tuning.title",
  "view.nav_review", "view.nav_tuning", "view.nav_summary",
  "view.front", "view.profile",
  "round.label", "round.tuning", "round.final", "round.real",
  "view.compare", "view.side_by_side", "view.opacity", "view.opacity_value",
  "view.blink", "view.blink_on", "view.blink_off",
  "view.zoom", "view.zoom_1x", "view.zoom_2x", "view.zoom_3x",
  "view.original", "label.real_original", "view.illustration", "view.visible_change",
  "view.previous", "view.next", "view.progress", "view.item_position", "view.jump",
  "view.loading", "view.load_error", "view.empty", "view.review_off",
  "label.result",
  "rating.question", "rating.hint_views",
  "rating.answer.yes", "rating.answer.no", "rating.answer.not_sure",
  "rating.note", "rating.note_placeholder",
  "rating.saved", "rating.saving", "rating.save_failed", "rating.unrated",
  "rating.current_answer", "rating.done",
  "tuning.cell", "tuning.method", "tuning.front_prompt", "tuning.profile_prompt",
  "tuning.answer", "tuning.note", "tuning.no_answer", "tuning.empty",
  "summary.col.visible_change", "summary.col.treatment", "summary.col.method",
  "summary.col.version", "summary.col.yes", "summary.col.no",
  "summary.col.not_sure", "summary.col.failed", "summary.col.unrated", "summary.col.yes_rate",
  "summary.col.state", "summary.col.mean_seconds",
  "summary.state.pass", "summary.state.fail", "summary.state.incomplete",
  "summary.chosen_method", "summary.no_chosen_method", "summary.not_proven_treatments",
  "summary.faces_format", "summary.pass_line_all", "summary.pass_line_per_face", "summary.tuning_face",
  "summary.tuning_face_note", "summary.empty", "treatment.trial_badge",
  "summary.lora_comparison", "summary.not_frozen", "status.ok", "status.failed",
  "error.E_NETWORK", "error.E_BAD_REQUEST", "error.E_REVIEW_MODE_OFF"
];

// ---------- strings ----------

var STR = {}; // Korean strings map, filled once at page start

// Look up a key; fill {name} slots from vars. Unknown key -> show the key itself (easy to spot).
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

// Two-line label (label.result is [first line, second line]).
function labelLines(key) {
  var value = STR[key];
  if (Array.isArray(value)) {
    return value;
  }
  return [t(key)];
}

// Fill every element that has data-key with its text.
function fillStaticText() {
  var nodes = document.querySelectorAll("[data-key]");
  for (var i = 0; i < nodes.length; i++) {
    nodes[i].textContent = t(nodes[i].getAttribute("data-key"));
  }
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

// Show a page-level message (loading, empty, error).
function showMessage(text, isError) {
  var box = el("message");
  box.textContent = text;
  box.className = isError ? "message error" : "message";
  show(box, true);
}

// Turn a backend error body {"error": "error.E_...", "params": {...}} into text.
// Some keys have {name} slots (for example {file}); fill them from params when given.
function errorText(body, fallbackKey) {
  if (body && typeof body.error === "string" && STR[body.error] !== undefined) {
    var params = (body.params && typeof body.params === "object") ? body.params : null;
    return t(body.error, params);
  }
  return t(fallbackKey);
}

// ---------- fetch helpers (relative URLs only: same localhost server) ----------

// GET JSON. Calls done(data) on success, fail(text) on error.
function getJson(url, done, fail) {
  fetch(url, { cache: "no-store" }).then(function (resp) {
    return resp.json().then(function (body) {
      if (resp.ok) {
        done(body);
      } else {
        fail(errorText(body, "view.load_error"));
      }
    }, function () {
      fail(t("view.load_error"));
    });
  }, function () {
    fail(t("error.E_NETWORK"));
  });
}

// POST JSON. Same callbacks.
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

// Page title key per page.
var TITLE_KEYS = {
  review: "view.review_title",
  tuning: "tuning.title",
  summary: "view.summary_title"
};

// Start: load strings first, then the page's own data.
function start() {
  fetch("/api/strings", { cache: "no-store" }).then(function (resp) {
    return resp.json();
  }).then(function (body) {
    STR = body.ko || {};
    fillStaticText();
    var page = document.body.getAttribute("data-page");
    document.title = t(TITLE_KEYS[page] || "view.review_title");
    if (page === "review") {
      startReview();
    } else if (page === "tuning") {
      startTuning();
    } else if (page === "summary") {
      startSummary();
    }
  }, function () {
    // Strings are missing, so no Korean text is available: show the key.
    showMessage("error.E_NETWORK", true);
  });
}

// ---------- image viewer per view panel (Compare and Side by side) ----------

// One state object per view panel. Changed only by the event handlers below.
function newPanelState() {
  return {
    mode: "compare",     // "compare" (default) or "side"
    opacity: OPACITY_DEFAULT,
    blinkTimer: null,    // setInterval id while Blink is on
    blinkShowIll: true,  // during Blink: true = illustration shown, false = original shown
    zoom: 1
  };
}

var panels = {
  front: newPanelState(),
  profile: newPanelState()
};

// Element of one panel: pel("profile", "opacity") -> #profile-opacity.
function pel(v, name) {
  return el(v + "-" + name);
}

// Put the illustration's opacity on screen (Blink overrides the slider while on).
function paintOpacity(v) {
  var p = panels[v];
  var ill = pel(v, "cmp-illustration");
  if (p.blinkTimer !== null) {
    ill.style.opacity = p.blinkShowIll ? "1" : "0";
  } else {
    ill.style.opacity = String(p.opacity / 100);
  }
  pel(v, "opacity-value").textContent = t("view.opacity_value", { value: p.opacity });
}

// Turn Blink off and clear its timer.
function stopBlink(v) {
  var p = panels[v];
  if (p.blinkTimer !== null) {
    clearInterval(p.blinkTimer);
    p.blinkTimer = null;
  }
  p.blinkShowIll = true;
  pel(v, "blink").setAttribute("aria-pressed", "false");
  pel(v, "blink").textContent = t("view.blink_off");
  paintOpacity(v);
}

// Turn Blink on: switch between original and illustration every 250 ms.
function startBlink(v) {
  var p = panels[v];
  stopBlink(v);
  p.blinkShowIll = true;
  p.blinkTimer = setInterval(function () {
    p.blinkShowIll = !p.blinkShowIll;
    paintOpacity(v);
  }, BLINK_INTERVAL_MS);
  pel(v, "blink").setAttribute("aria-pressed", "true");
  pel(v, "blink").textContent = t("view.blink_on");
  paintOpacity(v);
}

function stopAllBlinks() {
  for (var i = 0; i < VIEWS.length; i++) {
    stopBlink(VIEWS[i]);
  }
}

// Set zoom (1x / 2x / 3x) and centre the view.
function setZoom(v, level) {
  panels[v].zoom = level;
  pel(v, "zoomer").style.width = (level * 100) + "%";
  for (var i = 0; i < ZOOM_LEVELS.length; i++) {
    var z = ZOOM_LEVELS[i];
    pel(v, "zoom-" + z).setAttribute("aria-pressed", z === level ? "true" : "false");
  }
  centreStage(v);
}

// Scroll the zoomed image so its middle is in view.
function centreStage(v) {
  var stage = pel(v, "stage");
  stage.scrollLeft = Math.max(0, (stage.scrollWidth - stage.clientWidth) / 2);
  stage.scrollTop = Math.max(0, (stage.scrollHeight - stage.clientHeight) / 2);
}

// Switch one panel between Compare and Side by side. Side by side is always 1x.
function setMode(v, mode) {
  panels[v].mode = mode;
  pel(v, "mode-compare").setAttribute("aria-pressed", mode === "compare" ? "true" : "false");
  pel(v, "mode-side").setAttribute("aria-pressed", mode === "side" ? "true" : "false");
  show(pel(v, "compare-view"), mode === "compare");
  show(pel(v, "compare-tools"), mode === "compare");
  show(pel(v, "side-view"), mode === "side");
  if (mode === "side") {
    stopBlink(v);
  }
}

// Load one view's pair of images into its Compare and Side by side areas.
// Name of the original image. The real round shows a real photo, so it never says
// "AI-generated face" there (ADR 0017 section 6): it uses label.real_original instead.
function originalKey() {
  return review.round === "real" ? "label.real_original" : "view.original";
}

function setImages(v, originalUrl, illustrationUrl) {
  pel(v, "cmp-original").src = originalUrl;
  pel(v, "cmp-illustration").src = illustrationUrl;
  pel(v, "side-original").src = originalUrl;
  pel(v, "side-illustration").src = illustrationUrl;
  var viewName = t("view." + v);
  pel(v, "cmp-original").alt = viewName + " - " + t(originalKey());
  pel(v, "side-original").alt = viewName + " - " + t(originalKey());
  pel(v, "cmp-illustration").alt = viewName + " - " + t("view.illustration");
  pel(v, "side-illustration").alt = viewName + " - " + t("view.illustration");
}

// Wire up one panel's controls once.
function setupPanel(v) {
  // Fixed label caption over the image area: visible at every zoom level.
  // (The label is also burned into every PNG, so it shows in Side by side too.)
  var caption = pel(v, "label-caption");
  caption.textContent = "";
  var lines = labelLines("label.result");
  for (var i = 0; i < lines.length; i++) {
    var span = document.createElement("span");
    span.textContent = lines[i];
    caption.appendChild(span);
  }

  var slider = pel(v, "opacity");
  slider.value = String(OPACITY_DEFAULT);
  slider.addEventListener("input", function () {
    panels[v].opacity = Number(slider.value);
    paintOpacity(v);
  });
  pel(v, "blink").addEventListener("click", function () {
    if (panels[v].blinkTimer !== null) {
      stopBlink(v);
    } else {
      startBlink(v);
    }
  });
  for (var j = 0; j < ZOOM_LEVELS.length; j++) {
    (function (level) {
      pel(v, "zoom-" + level).addEventListener("click", function () {
        setZoom(v, level);
      });
    })(ZOOM_LEVELS[j]);
  }
  // Re-centre after the image loads (its height is known only then).
  pel(v, "cmp-original").addEventListener("load", function () {
    centreStage(v);
  });
  pel(v, "mode-compare").addEventListener("click", function () {
    setMode(v, "compare");
  });
  pel(v, "mode-side").addEventListener("click", function () {
    setMode(v, "side");
  });
  panels[v].opacity = OPACITY_DEFAULT;
  paintOpacity(v);
  setZoom(v, 1);
  setMode(v, "compare");
}

// Index from the address (#3 -> item 3), or -1 when missing.
function indexFromHash(total) {
  var n = parseInt(String(location.hash).replace("#", ""), 10);
  if (isNaN(n) || n < 1 || n > total) {
    return -1;
  }
  return n - 1;
}

// ---------- pager (Previous / dropdown / Next, fixed bar above the images) ----------

// Fill the dropdown: one option per item. labelOf(item, i) gives the option text.
function fillJump(items, labelOf) {
  var box = el("jump");
  box.textContent = "";
  box.setAttribute("aria-label", t("view.jump"));
  for (var i = 0; i < items.length; i++) {
    var opt = document.createElement("option");
    opt.value = String(i);
    opt.textContent = labelOf(items[i], i);
    box.appendChild(opt);
  }
}

// Wire Previous, Next, the dropdown and the Left/Right arrow keys.
// current() gives the shown index; go(i) shows item i; beforeLeave() runs first (may be null).
function setupPager(count, current, go, beforeLeave) {
  function move(i) {
    if (i < 0 || i >= count || i === current()) {
      return;
    }
    if (beforeLeave) {
      beforeLeave();
    }
    go(i);
  }
  el("prev").addEventListener("click", function () {
    move(current() - 1);
  });
  el("next").addEventListener("click", function () {
    move(current() + 1);
  });
  el("jump").addEventListener("change", function () {
    move(Number(el("jump").value));
  });
  // Arrow keys move too, except while typing a note or using the dropdown or slider.
  document.addEventListener("keydown", function (event) {
    var tag = event.target && event.target.tagName;
    if (tag === "TEXTAREA" || tag === "SELECT" || tag === "INPUT") {
      return;
    }
    if (event.key === "ArrowLeft") {
      move(current() - 1);
    } else if (event.key === "ArrowRight") {
      move(current() + 1);
    }
  });
}

// Show which item is open: dropdown value and the Previous/Next buttons.
function paintPager(i, count) {
  el("jump").value = String(i);
  el("prev").disabled = i === 0;
  el("next").disabled = i === count - 1;
}

// ---------- review page (blind rating, one round at a time) ----------

var review = {
  round: "tuning",
  items: [],
  index: 0,
  questionKey: "rating.question",
  hintKey: "rating.hint_views",
  noteSaved: ""   // note text as last saved for the current item
};

// Round from the address (?round=final), else tuning.
function roundFromAddress() {
  var match = /[?&]round=([a-z_]+)/.exec(String(location.search));
  if (match && ROUNDS.indexOf(match[1]) >= 0) {
    return match[1];
  }
  return "tuning";
}

// Round buttons: the open round is pressed; the other reloads the page with its ?round=.
// A round with no button on the page is skipped (it still opens from ?round=).
function setupRoundBar(round) {
  for (var i = 0; i < ROUNDS.length; i++) {
    (function (r) {
      var button = el("round-" + r);
      if (!button) {
        return;
      }
      button.setAttribute("aria-pressed", r === round ? "true" : "false");
      button.addEventListener("click", function () {
        if (r === review.round) {
          return;
        }
        saveNoteIfChanged();
        location.href = "review.html?round=" + r;
      });
    })(ROUNDS[i]);
  }
  el("round-name").textContent = t("round." + round);
}

function startReview() {
  review.round = roundFromAddress();
  setupRoundBar(review.round);
  // Side-by-side captions under the original: real photo wording in the real round.
  for (var c = 0; c < VIEWS.length; c++) {
    el(VIEWS[c] + "-original-caption").textContent = t(originalKey());
  }
  // Page heading and tab title: the real round never says "AI-generated faces".
  if (review.round === "real") {
    el("page-title").textContent = t("view.review_title_real");
    document.title = t("view.review_title_real");
  }
  getJson("/api/review/items?round=" + review.round, function (data) {
    review.items = data.items || [];
    review.questionKey = data.question_key || "rating.question";
    review.hintKey = data.hint_key || "rating.hint_views";
    // The backend names the round it served; show that name.
    if (data.round_key) {
      el("round-name").textContent = t(data.round_key);
    }
    if (review.items.length === 0) {
      showMessage(t("view.empty"), false);
      return;
    }
    show(el("message"), false);
    show(el("viewer"), true);
    for (var v = 0; v < VIEWS.length; v++) {
      setupPanel(VIEWS[v]);
    }
    setupRating();
    fillJump(review.items, reviewOptionText);
    setupPager(review.items.length, function () {
      return review.index;
    }, showReviewItem, saveNoteIfChanged);
    // Open at the item in the address, else the first unrated item, else the first item.
    var first = indexFromHash(review.items.length);
    if (first < 0) {
      first = 0;
      for (var i = 0; i < review.items.length; i++) {
        if (!review.items[i].answer) {
          first = i;
          break;
        }
      }
    }
    showReviewItem(first);
  }, function (text) {
    showMessage(text, true);
  });
}

// Dropdown text for a review item: "3 / 40", plus the saved answer once rated.
// Nothing about the method is shown, so the rating stays blind.
function reviewOptionText(item, i) {
  var text = t("view.item_position", { index: i + 1, total: review.items.length });
  if (item.answer) {
    text += " - " + t("rating.answer." + item.answer);
  }
  return text;
}

// Count rated items on the page (each item carries its saved answer).
function ratedCount() {
  var done = 0;
  for (var i = 0; i < review.items.length; i++) {
    if (review.items[i].answer) {
      done += 1;
    }
  }
  return done;
}

function paintProgress() {
  var done = ratedCount();
  var total = review.items.length;
  var text = t("view.progress", { done: done, total: total });
  if (done === total) {
    text += " - " + t("rating.done");
  }
  el("progress").textContent = text;
}

// Show the saved answer as a pressed button.
function paintAnswer(item) {
  for (var i = 0; i < ANSWERS.length; i++) {
    el("answer-" + ANSWERS[i]).setAttribute("aria-pressed", item.answer === ANSWERS[i] ? "true" : "false");
  }
}

function setSaveState(text, isError) {
  var box = el("save-state");
  box.textContent = text;
  box.className = isError ? "save-state error" : "save-state";
}

// Show item number i: every view the item has (front and profile, or front only).
// A view the item does not have is hidden, so a front-only item shows one pair and no empty slot.
// Only the visible change name is shown: no method, seed, cell, version, prompt or file name.
function showReviewItem(i) {
  stopAllBlinks();
  review.index = i;
  var item = review.items[i];
  history.replaceState(null, "", "?round=" + review.round + "#" + (i + 1));
  var views = item.views || {};
  for (var v = 0; v < VIEWS.length; v++) {
    var pair = views[VIEWS[v]];
    show(el("panel-" + VIEWS[v]), !!pair);
    if (!pair) {
      // No such view on this item: hide the panel and clear its images.
      setImages(VIEWS[v], "", "");
      continue;
    }
    setImages(VIEWS[v], pair.original || "", pair.illustration || "");
    centreStage(VIEWS[v]);
  }
  el("question").textContent = t(review.questionKey, { change: t(item.change_key) });
  el("hint").textContent = t(review.hintKey);
  el("note").value = item.note || "";
  review.noteSaved = item.note || "";
  paintAnswer(item);
  if (item.answer) {
    setSaveState(t("rating.current_answer") + ": " + t("rating.answer." + item.answer), false);
  } else {
    setSaveState(t("rating.unrated"), false);
  }
  paintPager(i, review.items.length);
  paintProgress();
}

// Save one answer (and the note) right away through the backend, for the open round.
function saveRating(item, answer) {
  var note = el("note").value;
  setSaveState(t("rating.saving"), false);
  var payload = { id: item.id, round: review.round, answer: answer, note: note };
  postJson("/api/review/ratings", payload, function (body) {
    var entry = body.entry || {};
    item.answer = entry.answer || answer;
    item.note = entry.note !== undefined ? entry.note : note;
    if (review.items[review.index] === item) {
      review.noteSaved = item.note;
      paintAnswer(item);
      setSaveState(t("rating.saved") + " - " + t("rating.answer." + item.answer), false);
    }
    // Update this item's dropdown text with the new answer
    var idx = review.items.indexOf(item);
    el("jump").options[idx].textContent = reviewOptionText(item, idx);
    paintProgress();
  }, function (text) {
    if (review.items[review.index] === item) {
      setSaveState(text, true);
    }
  });
}

// Note changed and left the box: save it with the current answer.
// Without an answer the backend cannot save, so the note goes with the next answer click.
function saveNoteIfChanged() {
  var item = review.items[review.index];
  if (!item) {
    return;
  }
  var note = el("note").value;
  if (note === review.noteSaved) {
    return;
  }
  item.note = note;
  if (item.answer) {
    saveRating(item, item.answer);
  }
}

function setupRating() {
  el("note").placeholder = t("rating.note_placeholder");
  for (var i = 0; i < ANSWERS.length; i++) {
    (function (answer) {
      el("answer-" + answer).addEventListener("click", function () {
        saveRating(review.items[review.index], answer);
      });
    })(ANSWERS[i]);
  }
  el("note").addEventListener("blur", function () {
    saveNoteIfChanged();
  });
}

// ---------- tuning results page (not blind, no rating) ----------

// Small helper: make an element with a class and text.
function make(tag, className, text) {
  var node = document.createElement(tag);
  if (className) {
    node.className = className;
  }
  if (text !== undefined && text !== null) {
    node.textContent = text;
  }
  return node;
}

// One "label: value" row in a card's list.
function addRow(dl, labelKey, value, className) {
  dl.appendChild(make("dt", null, t(labelKey)));
  var dd = make("dd", className || null, value);
  dl.appendChild(dd);
  return dd;
}

// One card per cell: change name, method, both prompts, latest answer and note, two thumbnails.
function tuningCard(c) {
  var card = make("article", "card");
  var title = t(c.change_key) + " - " + c.cell + " v" + c.version;
  card.appendChild(make("h2", "card-title", title));

  var dl = make("dl", "card-info");
  addRow(dl, "tuning.cell", c.cell + " v" + c.version);
  addRow(dl, "tuning.method", t(c.method_name_key) + " (" + c.method + ")");
  var prompts = c.prompts || {};
  addRow(dl, "tuning.front_prompt", prompts.front ? prompts.front : "-", "prompt");
  addRow(dl, "tuning.profile_prompt", prompts.profile ? prompts.profile : "-", "prompt");
  var answer = t(c.answer_key || "tuning.no_answer");
  addRow(dl, "tuning.answer", answer, c.answer ? "answer answer-" + c.answer : "answer");
  addRow(dl, "tuning.note", c.note ? c.note : "-", "note-text");
  card.appendChild(dl);

  // A failed run has no images: say why instead.
  if (!c.views) {
    var why = t(c.status_key || "status.failed");
    if (c.reason_key) {
      why += " - " + t(c.reason_key);
    }
    card.appendChild(make("p", "message error", why));
    return card;
  }
  var thumbs = make("div", "thumbs");
  for (var i = 0; i < VIEWS.length; i++) {
    var v = VIEWS[i];
    var pair = c.views[v];
    if (!pair) {
      continue;
    }
    var fig = make("figure", "thumb");
    var link = make("a");
    link.href = pair.illustration;
    var img = make("img");
    img.src = pair.illustration;
    img.alt = t("view." + v) + " - " + t("view.illustration");
    link.appendChild(img);
    fig.appendChild(link);
    fig.appendChild(make("figcaption", null, t("view." + v)));
    thumbs.appendChild(fig);
  }
  card.appendChild(thumbs);
  return card;
}

function startTuning() {
  getJson("/api/review/tuning", function (data) {
    if (data.title_key) {
      document.title = t(data.title_key);
    }
    var cells = data.cells || [];
    if (cells.length === 0) {
      showMessage(t(data.empty_key || "tuning.empty"), false);
      return;
    }
    show(el("message"), false);
    show(el("tuning"), true);
    el("tuning-round").textContent = t(data.round_key || "round.tuning");
    el("tuning-face").textContent = t("summary.tuning_face", { face: data.tuning_face || "-" });
    var box = el("tuning-cards");
    box.textContent = "";
    for (var i = 0; i < cells.length; i++) {
      box.appendChild(tuningCard(cells[i]));
    }
  }, function (text) {
    showMessage(text, true);
  });
}

// ---------- summary page (final round only, method names shown) ----------

// "3/3": yes count over faces tried, from the backend's format key.
function facesText(formatKey, yes, tried) {
  return t(formatKey || "summary.faces_format", { yes: yes, tried: tried });
}

function addCell(row, text, className) {
  var td = document.createElement("td");
  td.textContent = text;
  if (className) {
    td.className = className;
  }
  row.appendChild(td);
  return td;
}

// LoRA setting as plain data: "folder/file" and the strength number (no words, so no strings key).
function loraSettingText(folder, file, strength) {
  var parts = [];
  if (folder || file) {
    parts.push((folder || "-") + "/" + (file || "-"));
  }
  if (strength !== null && strength !== undefined) {
    parts.push(String(strength));
  }
  return parts.join(" \u00b7 ");
}

// One row of the P-01 / P-03 comparison, plus a second row with the tuning results
// when the cell missed the freeze (story 45).
function addComparisonRow(body, r, vcs, fmt, notFrozenKey) {
  var tr = document.createElement("tr");
  var vcEntry = vcs[r.visible_change];
  addCell(tr, vcEntry ? t(vcEntry.name_key) : t(r.change_key || r.visible_change));

  // Method name; a frozen LoRA cell also shows its frozen checkpoint and strength.
  var methodTd = addCell(tr, t(r.method_name_key || r.method));
  if (r.lora_setting) {
    var setting = document.createElement("div");
    setting.className = "lora-setting";
    setting.textContent = loraSettingText(r.lora_setting.folder, r.lora_setting.file, r.lora_setting.strength);
    methodTd.appendChild(setting);
  }

  addCell(tr, r.version === null || r.version === undefined ? "-" : String(r.version), "num");
  if (r.frozen_state === "frozen") {
    addCell(tr, facesText(fmt, r.yes, r.tried), "num");
    var text = t("summary.state." + r.state);
    if (r.chosen) {
      text += " \u00b7 " + t("summary.chosen_method");
    }
    addCell(tr, text, "state-" + r.state);
  } else if (r.frozen_state === "not_frozen") {
    addCell(tr, "-", "num");
    addCell(tr, t(r.not_frozen_key || notFrozenKey || "summary.not_frozen"), "state-not-frozen");
  } else {
    addCell(tr, "-", "num");
    addCell(tr, "-");
  }
  body.appendChild(tr);

  var tuning = r.tuning || [];
  if (r.frozen_state !== "not_frozen" || tuning.length === 0) {
    return;
  }
  // Tuning results of the not-frozen cell: setting, answer and note per tuning record.
  var sub = document.createElement("tr");
  sub.className = "tuning-sub";
  var td = document.createElement("td");
  td.colSpan = 5;
  var head = document.createElement("div");
  head.className = "tuning-sub-title";
  head.textContent = t("tuning.title");
  td.appendChild(head);
  var list = document.createElement("ul");
  list.className = "plain tuning-sub-list";
  for (var i = 0; i < tuning.length; i++) {
    var x = tuning[i];
    var li = document.createElement("li");
    var line = [];
    var setting = loraSettingText(x.lora_folder, x.lora_file, x.lora_strength);
    if (setting) {
      line.push(setting);
    }
    if (x.status === "ok") {
      line.push(t(x.answer_key || "tuning.no_answer"));
    } else {
      line.push(t(x.status_key || "status.failed"));
    }
    if (x.note) {
      line.push(x.note);
    }
    li.textContent = line.join(" \u00b7 ");
    list.appendChild(li);
  }
  td.appendChild(list);
  sub.appendChild(td);
  body.appendChild(sub);
}

// The P-01 / P-03 comparison block (hidden when the backend sends no rows).
function paintComparison(data, vcs, fmt) {
  var block = data.lora_comparison;
  var rows = (block && block.rows) || [];
  show(el("lora-comparison"), rows.length > 0);
  if (rows.length === 0) {
    return;
  }
  var body = el("lora-body");
  body.textContent = "";
  for (var i = 0; i < rows.length; i++) {
    addComparisonRow(body, rows[i], vcs, block.faces_format_key || fmt, block.not_frozen_key);
  }
}

function startSummary() {
  getJson("/api/review/summary", function (data) {
    show(el("message"), false);
    show(el("summary"), true);
    var vcs = data.visible_changes || {};
    var fmt = data.faces_format_key || "summary.faces_format";

    // Round name, the all-faces pass line and the tuning face line.
    el("summary-round").textContent = t(data.round_key || "round.final");
    var passLine = data.pass_line || {};
    el("pass-line").textContent = t(passLine.key || "summary.pass_line_per_face");
    el("tuning-face-line").textContent = t(data.tuning_face_key || "summary.tuning_face", { face: data.tuning_face || "-" });
    el("tuning-face-note").textContent = t(data.tuning_face_note_key || "summary.tuning_face_note");

    // Chosen method per visible change.
    var chosenBody = el("chosen-body");
    var vcIds = Object.keys(vcs).sort();
    for (var i = 0; i < vcIds.length; i++) {
      var vc = vcs[vcIds[i]];
      var tr = document.createElement("tr");
      var name = t(vc.name_key);
      if (vc.trial) {
        name += " (" + t("treatment.trial_badge") + ")";
      }
      addCell(tr, name);
      addCell(tr, t(vc.treatment_key));
      if (vc.chosen) {
        addCell(tr, t(vc.chosen.method_name_key));
        addCell(tr, facesText(fmt, vc.chosen.yes, vc.chosen.tried), "num");
      } else {
        addCell(tr, t("summary.no_chosen_method"));
        addCell(tr, "-", "num");
      }
      chosenBody.appendChild(tr);
    }

    // P-01 / P-03 comparison across klein 4B, 9B, 4B + edit LoRA and 9B + edit LoRA.
    paintComparison(data, vcs, fmt);

    // Treatments with no proven cell.
    var list = el("not-proven");
    var notProven = data.not_proven || [];
    for (var j = 0; j < notProven.length; j++) {
      var li = document.createElement("li");
      li.textContent = t("treatment." + notProven[j] + ".name");
      list.appendChild(li);
    }
    if (notProven.length === 0) {
      var none = document.createElement("li");
      none.textContent = "-";
      list.appendChild(none);
    }

    // One row per cell version (frozen, not dropped: the backend leaves the rest out).
    var body = el("cells-body");
    var cells = data.cells || [];
    if (cells.length === 0) {
      var empty = document.createElement("tr");
      var td = addCell(empty, t("summary.empty"));
      td.colSpan = 11;
      body.appendChild(empty);
    }
    for (var k = 0; k < cells.length; k++) {
      var c = cells[k];
      var row = document.createElement("tr");
      var vcEntry = vcs[c.visible_change];
      var vcName = vcEntry ? t(vcEntry.name_key) : c.visible_change;
      if (c.trial) {
        vcName += " (" + t("treatment.trial_badge") + ")";
      }
      addCell(row, vcName);
      addCell(row, t(c.method_name_key));
      addCell(row, String(c.version), "num");
      addCell(row, facesText(fmt, c.yes, c.tried), "num");
      addCell(row, String(c.yes), "num");
      addCell(row, String(c.no), "num");
      addCell(row, String(c.not_sure), "num");
      addCell(row, String(c.failed), "num");
      // Faces with no illustration record yet ("missing") are also not rated, so they count here.
      addCell(row, String((c.unrated || 0) + (c.missing || 0)), "num");
      addCell(row, t("summary.state." + c.state), "state-" + c.state);
      addCell(row, c.mean_gen_seconds === null || c.mean_gen_seconds === undefined ? "-" : String(c.mean_gen_seconds), "num");
      body.appendChild(row);
    }
  }, function (text) {
    showMessage(text, true);
  });
}

start();
