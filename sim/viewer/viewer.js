// Review viewer, practice view and summary page (plain JavaScript, no framework, no build step).
// All visible text comes from GET /api/strings (Korean map). This file holds no Korean text.
// Note: the project asks for Korean code comments, but these sources must stay Hangul-free (AC-S4),
// so the comments here are short, simple English.

"use strict";

// Fixed numbers from the spec: opacity starts at 50, Blink switches every 250 ms.
var OPACITY_DEFAULT = 50;
var BLINK_INTERVAL_MS = 250;
var ZOOM_LEVELS = [1, 2, 3];

// Every string key the pages use. The static test reads this list (and data-key attributes)
// and checks that each key exists in both "ko" and "en".
var KEYS = [
  "view.review_title", "view.practice_title", "view.summary_title",
  "view.nav_review", "view.nav_practice", "view.nav_summary",
  "view.compare", "view.side_by_side", "view.opacity", "view.opacity_value",
  "view.blink", "view.blink_on", "view.blink_off",
  "view.zoom", "view.zoom_1x", "view.zoom_2x", "view.zoom_3x",
  "view.original", "view.illustration", "view.visible_change",
  "view.previous", "view.next", "view.progress", "view.item_position", "view.jump",
  "view.loading", "view.load_error", "view.empty", "view.review_off",
  "label.result",
  "rating.question", "rating.hint",
  "rating.answer.yes", "rating.answer.no", "rating.answer.not_sure",
  "rating.note", "rating.note_placeholder",
  "rating.saved", "rating.saving", "rating.save_failed", "rating.unrated",
  "rating.current_answer", "rating.done",
  "practice.method", "practice.edit_prompt", "practice.cell", "practice.version",
  "practice.status", "practice.gen_seconds", "practice.no_rating", "practice.empty",
  "summary.col.visible_change", "summary.col.treatment", "summary.col.method",
  "summary.col.version", "summary.col.faces_tried", "summary.col.yes", "summary.col.no",
  "summary.col.not_sure", "summary.col.failed", "summary.col.unrated", "summary.col.yes_rate",
  "summary.col.state", "summary.col.mean_seconds",
  "summary.state.pass", "summary.state.fail", "summary.state.incomplete",
  "summary.chosen_method", "summary.no_chosen_method", "summary.not_proven_treatments",
  "summary.rate_format", "summary.pass_line", "summary.empty",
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

// Turn a backend error body {"error": "error.E_..."} into text.
function errorText(body, fallbackKey) {
  if (body && typeof body.error === "string" && STR[body.error] !== undefined) {
    return t(body.error);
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

// Start: load strings first, then the page's own data.
function start() {
  fetch("/api/strings", { cache: "no-store" }).then(function (resp) {
    return resp.json();
  }).then(function (body) {
    STR = body.ko || {};
    fillStaticText();
    var page = document.body.getAttribute("data-page");
    document.title = t("view." + page + "_title");
    if (page === "review") {
      startReview();
    } else if (page === "practice") {
      startPractice();
    } else if (page === "summary") {
      startSummary();
    }
  }, function () {
    // Strings are missing, so no Korean text is available: show the key.
    showMessage("error.E_NETWORK", true);
  });
}

// ---------- shared image viewer (Compare and Side by side) ----------

// Viewer state. One object, changed only by the event handlers below.
var view = {
  mode: "compare",     // "compare" (default) or "side"
  opacity: OPACITY_DEFAULT,
  blinkTimer: null,    // setInterval id while Blink is on
  blinkShowIll: true,  // during Blink: true = illustration shown, false = original shown
  zoom: 1,
  hasImages: true      // false for a failed practice record (no images to show)
};

// Put the illustration's opacity on screen (Blink overrides the slider while on).
function paintOpacity() {
  var ill = el("cmp-illustration");
  if (view.blinkTimer !== null) {
    ill.style.opacity = view.blinkShowIll ? "1" : "0";
  } else {
    ill.style.opacity = String(view.opacity / 100);
  }
  el("opacity-value").textContent = t("view.opacity_value", { value: view.opacity });
}

// Turn Blink off and clear its timer.
function stopBlink() {
  if (view.blinkTimer !== null) {
    clearInterval(view.blinkTimer);
    view.blinkTimer = null;
  }
  view.blinkShowIll = true;
  el("blink").setAttribute("aria-pressed", "false");
  el("blink").textContent = t("view.blink_off");
  paintOpacity();
}

// Turn Blink on: switch between original and illustration every 250 ms.
function startBlink() {
  stopBlink();
  view.blinkShowIll = true;
  view.blinkTimer = setInterval(function () {
    view.blinkShowIll = !view.blinkShowIll;
    paintOpacity();
  }, BLINK_INTERVAL_MS);
  el("blink").setAttribute("aria-pressed", "true");
  el("blink").textContent = t("view.blink_on");
  paintOpacity();
}

// Set zoom (1x / 2x / 3x) and centre the view.
function setZoom(level) {
  view.zoom = level;
  el("zoomer").style.width = (level * 100) + "%";
  for (var i = 0; i < ZOOM_LEVELS.length; i++) {
    var z = ZOOM_LEVELS[i];
    el("zoom-" + z).setAttribute("aria-pressed", z === level ? "true" : "false");
  }
  centreStage();
}

// Scroll the zoomed image so its middle is in view.
function centreStage() {
  var stage = el("stage");
  stage.scrollLeft = Math.max(0, (stage.scrollWidth - stage.clientWidth) / 2);
  stage.scrollTop = Math.max(0, (stage.scrollHeight - stage.clientHeight) / 2);
}

// Switch between Compare and Side by side. Side by side is always 1x.
function setMode(mode) {
  view.mode = mode;
  el("mode-compare").setAttribute("aria-pressed", mode === "compare" ? "true" : "false");
  el("mode-side").setAttribute("aria-pressed", mode === "side" ? "true" : "false");
  show(el("compare-view"), view.hasImages && mode === "compare");
  show(el("compare-tools"), mode === "compare");
  show(el("side-view"), view.hasImages && mode === "side");
  if (mode === "side") {
    stopBlink();
  }
}

// Load one pair of images into both views.
function setImages(originalUrl, illustrationUrl) {
  el("cmp-original").src = originalUrl;
  el("cmp-illustration").src = illustrationUrl;
  el("side-original").src = originalUrl;
  el("side-illustration").src = illustrationUrl;
  el("cmp-original").alt = t("view.original");
  el("side-original").alt = t("view.original");
  el("cmp-illustration").alt = t("view.illustration");
  el("side-illustration").alt = t("view.illustration");
}

// Wire up the view controls once.
function setupViewControls() {
  // Fixed label caption over the image area: visible at every zoom level.
  var caption = el("label-caption");
  caption.textContent = "";
  var lines = labelLines("label.result");
  for (var i = 0; i < lines.length; i++) {
    var span = document.createElement("span");
    span.textContent = lines[i];
    caption.appendChild(span);
  }

  var slider = el("opacity");
  slider.value = String(OPACITY_DEFAULT);
  slider.addEventListener("input", function () {
    view.opacity = Number(slider.value);
    paintOpacity();
  });
  el("blink").addEventListener("click", function () {
    if (view.blinkTimer !== null) {
      stopBlink();
    } else {
      startBlink();
    }
  });
  for (var j = 0; j < ZOOM_LEVELS.length; j++) {
    (function (level) {
      el("zoom-" + level).addEventListener("click", function () {
        setZoom(level);
      });
    })(ZOOM_LEVELS[j]);
  }
  // Re-centre after the image loads (its height is known only then).
  el("cmp-original").addEventListener("load", function () {
    centreStage();
  });
  el("mode-compare").addEventListener("click", function () {
    setMode("compare");
  });
  el("mode-side").addEventListener("click", function () {
    setMode("side");
  });
  view.opacity = OPACITY_DEFAULT;
  paintOpacity();
  setZoom(1);
  setMode("compare");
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

// ---------- review page (blind rating) ----------

var review = {
  items: [],
  index: 0,
  questionKey: "rating.question",
  hintKey: "rating.hint",
  noteSaved: ""   // note text as last saved for the current item
};

function startReview() {
  getJson("/api/review/items", function (data) {
    review.items = data.items || [];
    review.questionKey = data.question_key || "rating.question";
    review.hintKey = data.hint_key || "rating.hint";
    if (review.items.length === 0) {
      showMessage(t("view.empty"), false);
      return;
    }
    show(el("message"), false);
    show(el("viewer"), true);
    setupViewControls();
    setupRating();
    fillJump(review.items, reviewOptionText);
    setupPager(review.items.length, function () {
      return review.index;
    }, showReviewItem, saveNoteIfChanged);
    // Open at the item in the address, else the first unrated item, else the first item.
    var start = indexFromHash(review.items.length);
    if (start < 0) {
      start = 0;
      for (var i = 0; i < review.items.length; i++) {
        if (!review.items[i].answer) {
          start = i;
          break;
        }
      }
    }
    showReviewItem(start);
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
  var answers = ["yes", "no", "not_sure"];
  for (var i = 0; i < answers.length; i++) {
    el("answer-" + answers[i]).setAttribute("aria-pressed", item.answer === answers[i] ? "true" : "false");
  }
}

function setSaveState(text, isError) {
  var box = el("save-state");
  box.textContent = text;
  box.className = isError ? "save-state error" : "save-state";
}

// Show item number i. Only the visible change name is shown: no method, seed, cell or file name.
function showReviewItem(i) {
  stopBlink();
  review.index = i;
  var item = review.items[i];
  history.replaceState(null, "", "#" + (i + 1));
  setImages(item.images.original, item.images.illustration);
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
  centreStage();
}

// Save one answer (and the note) right away through the backend.
function saveRating(item, answer) {
  var note = el("note").value;
  setSaveState(t("rating.saving"), false);
  postJson("/api/review/ratings", { id: item.id, answer: answer, note: note }, function (body) {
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
  var answers = ["yes", "no", "not_sure"];
  for (var i = 0; i < answers.length; i++) {
    (function (answer) {
      el("answer-" + answer).addEventListener("click", function () {
        saveRating(review.items[review.index], answer);
      });
    })(answers[i]);
  }
  el("note").addEventListener("blur", function () {
    saveNoteIfChanged();
  });
}

// ---------- practice page (not blind, no rating) ----------

var practice = { items: [], index: 0 };

function startPractice() {
  getJson("/api/review/practice", function (data) {
    practice.items = data.items || [];
    if (practice.items.length === 0) {
      showMessage(t("practice.empty"), false);
      return;
    }
    show(el("message"), false);
    show(el("viewer"), true);
    setupViewControls();
    fillJump(practice.items, practiceOptionText);
    setupPager(practice.items.length, function () {
      return practice.index;
    }, showPracticeItem, null);
    var start = indexFromHash(practice.items.length);
    showPracticeItem(start < 0 ? 0 : start);
  }, function (text) {
    showMessage(text, true);
  });
}

// Dropdown text for a practice item: "3 / 25 - change name - method (cell version)".
function practiceOptionText(item, i) {
  return t("view.item_position", { index: i + 1, total: practice.items.length }) + " - " +
    t(item.change_key) + " - " + item.method + " v" + item.version;
}

// Show practice item i with its method, edit prompt, cell, version and status.
function showPracticeItem(i) {
  stopBlink();
  practice.index = i;
  var item = practice.items[i];
  history.replaceState(null, "", "#" + (i + 1));

  // A failed record has no images: hide the viewer and say why.
  var hasImages = !!item.images;
  view.hasImages = hasImages;
  show(el("no-image"), !hasImages);
  setMode(view.mode);
  if (hasImages) {
    setImages(item.images.original, item.images.illustration);
  } else {
    el("no-image").textContent = t(item.status_key) + (item.reason_key ? " - " + t(item.reason_key) : "");
  }

  el("p-change").textContent = t(item.change_key);
  el("p-method").textContent = t(item.method_name_key) + " (" + item.method + ")";
  el("p-prompt").textContent = item.edit_prompt ? item.edit_prompt : "-";
  el("p-cell").textContent = item.cell;
  el("p-version").textContent = String(item.version);
  var status = t(item.status_key);
  if (item.reason_key) {
    status += " - " + t(item.reason_key);
  }
  el("p-status").textContent = status;
  el("p-seconds").textContent = item.gen_seconds === null || item.gen_seconds === undefined ? "-" : String(item.gen_seconds);
  paintPager(i, practice.items.length);
}

// ---------- summary page (method names shown) ----------

// "4/5 (80%)": yes rate with the face count next to it.
function rateText(yes, tried, pct) {
  return t("summary.rate_format", { yes: yes, tried: tried, pct: pct === null || pct === undefined ? "-" : pct });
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

function startSummary() {
  getJson("/api/review/summary", function (data) {
    show(el("message"), false);
    show(el("summary"), true);
    var vcs = data.visible_changes || {};

    // Chosen method per visible change.
    var chosenBody = el("chosen-body");
    var vcIds = Object.keys(vcs).sort();
    for (var i = 0; i < vcIds.length; i++) {
      var vc = vcs[vcIds[i]];
      var tr = document.createElement("tr");
      addCell(tr, t(vc.name_key));
      addCell(tr, t(vc.treatment_key));
      if (vc.chosen) {
        addCell(tr, t(vc.chosen.method_name_key));
        addCell(tr, rateText(vc.chosen.yes, vc.chosen.faces_tried, vc.chosen.pct), "num");
      } else {
        addCell(tr, t("summary.no_chosen_method"));
        addCell(tr, "-", "num");
      }
      chosenBody.appendChild(tr);
    }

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

    // One row per cell version.
    var body = el("cells-body");
    var cells = data.cells || [];
    if (cells.length === 0) {
      var empty = document.createElement("tr");
      var td = addCell(empty, t("summary.empty"));
      td.colSpan = 12;
      body.appendChild(empty);
    }
    for (var k = 0; k < cells.length; k++) {
      var c = cells[k];
      var row = document.createElement("tr");
      var vcEntry = vcs[c.visible_change];
      addCell(row, vcEntry ? t(vcEntry.name_key) : c.visible_change);
      addCell(row, t(c.method_name_key));
      addCell(row, String(c.version), "num");
      addCell(row, String(c.faces_tried), "num");
      addCell(row, String(c.yes), "num");
      addCell(row, String(c.no), "num");
      addCell(row, String(c.not_sure), "num");
      addCell(row, String(c.failed), "num");
      // Faces with no illustration record yet ("missing") are also not rated, so they count here.
      addCell(row, String((c.unrated || 0) + (c.missing || 0)), "num");
      var rate = c.yes_rate || [c.yes, c.faces_tried];
      addCell(row, rateText(rate[0], rate[1], c.pct), "num");
      addCell(row, t("summary.state." + c.state), "state-" + c.state);
      addCell(row, c.mean_gen_seconds === null || c.mean_gen_seconds === undefined ? "-" : String(c.mean_gen_seconds), "num");
      body.appendChild(row);
    }
  }, function (text) {
    showMessage(text, true);
  });
}

start();
