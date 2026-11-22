// Chat calls and small chat helpers.
// Every call goes through requestJson (api.js), so it never throws and a 401 returns to the login page.
// Result shape of every call: { ok: true, status, data } or { ok: false, status, error, ... }.
import { requestJson } from "./api.js";

// The crisis message key: always shown first and word for word from the strings file.
export const CRISIS_KEY = "crisis.message";
// The fixed line under the input (ADR 0009).
export const REFERENCE_KEY = "notice.reference_only";
// Fallback texts when the server key is unknown or the server cannot be reached.
const FALLBACK_ERROR_KEY = "error.E_MODEL_API";
const NETWORK_ERROR_KEY = "error.E_NETWORK";
const DEFAULT_CLINICIAN_REPLY = "handoff.clinician.reply.other";

// --- Requests (call these only from click / submit handlers) -------------------

// One chat message. data = turn answer { route, blocks, offers, notices, safety_path, ... }
// or, during an open handoff, { handoff: "open", reply_key, label_key, notices, ... }.
export function sendChatMessage(text) {
  return requestJson("/api/chat/message", { method: "POST", body: { text } });
}

// Yes / no for one offer. data depends on the offer kind:
//   illustration yes -> { open: { face_id, treatment } }, no -> {}
//   handoff yes -> same as startHandoff, no -> { handoff: "none", notices: [] }
//   consult_notes yes -> same as makeConsultNotes, no -> {}
export function answerOffer(offerId, answer) {
  return requestJson("/api/chat/offer", { method: "POST", body: { offer_id: offerId, answer } });
}

// Session chat state: { safety_path, handoff, offers, notices, chat_error, handoff_summary?, label_key? }.
export function loadChatState() {
  return requestJson("/api/chat/state");
}

// Handoff button (the press is the approval). data = { handoff: "summary", summary: { text, citations }, ... }
// or, when the draft failed, { handoff: <previous>, error_key, notices: [error_key] }.
export function startHandoff() {
  return requestJson("/api/chat/handoff/start", { method: "POST", body: {} });
}

// Send the (maybe edited) summary. data = { handoff: "open", notices: ["handoff.start"], label_key, summary: { text } }.
export function sendHandoffSummary(summary) {
  return requestJson("/api/chat/handoff/send", { method: "POST", body: { summary } });
}

// Do not connect after all. data = { handoff: "none", notices: [] }.
export function cancelHandoff() {
  return requestJson("/api/chat/handoff/cancel", { method: "POST", body: {} });
}

// End button. data = { handoff: "none", notices: ["handoff.end"], label_key }.
export function endHandoff() {
  return requestJson("/api/chat/handoff/end", { method: "POST", body: {} });
}

// Consult-notes button (the press is the approval).
// data = { note: { id, created, markdown, source_ids } | null, notices: [...], error_key }.
export function makeConsultNotes() {
  return requestJson("/api/chat/notes", { method: "POST", body: {} });
}

// --- Helpers -----------------------------------------------------------------------

// Does the strings file have this key (Korean map)?
export function knownKey(strings, key) {
  return typeof key === "string" && !!strings && !!strings.ko && strings.ko[key] !== undefined;
}

// The calm message key for a failed request. Never the raw error text.
export function calmErrorKey(strings, res) {
  if (!res || res.status === 0) {
    return NETWORK_ERROR_KEY;
  }
  if (knownKey(strings, res.error)) {
    return res.error;
  }
  return FALLBACK_ERROR_KEY;
}

// A notice key the screen can show: known keys as they are, anything else becomes the calm error.
export function shownNoticeKey(strings, key) {
  return knownKey(strings, key) ? key : FALLBACK_ERROR_KEY;
}

// A clinician reply key the screen can show (unknown -> the general reply).
export function shownReplyKey(strings, key) {
  return knownKey(strings, key) ? key : DEFAULT_CLINICIAN_REPLY;
}

// How a notice looks: "crisis" (prominent), "system" (handoff start / end), "error" (calm), "info".
export function noticeTone(key) {
  if (key === CRISIS_KEY) return "crisis";
  if (key === "handoff.start" || key === "handoff.end") return "system";
  if (typeof key === "string" && key.indexOf("error.") === 0) return "error";
  return "info";
}

// Number the citations of one agent answer: the same passage of the same source keeps one number.
// Returns { citations: [{ number, source_id, title, url, passage }], markers: [[number, ...] per block] }.
export function numberCitations(blocks) {
  const citations = [];
  const markers = [];
  for (const block of blocks || []) {
    const mine = [];
    for (const c of block.citations || []) {
      let found = null;
      for (const known of citations) {
        if (known.source_id === c.source_id && known.passage === c.passage) {
          found = known;
        }
      }
      if (!found) {
        found = { number: citations.length + 1, source_id: c.source_id, title: c.title, url: c.url, passage: c.passage };
        citations.push(found);
      }
      if (mine.indexOf(found.number) === -1) {
        mine.push(found.number);
      }
    }
    markers.push(mine);
  }
  return { citations, markers };
}

// Only plain web links may be opened from the citation panel.
export function safeLink(url) {
  return typeof url === "string" && /^https?:\/\//i.test(url) ? url : null;
}
