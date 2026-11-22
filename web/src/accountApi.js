// Account page helpers: the consult-notes list and the download link.
// Profile load / save live in api.js (loadProfile, saveProfile); they are re-exported here
// so the account page has one place to import from.
import { requestJson, loadProfile, saveProfile } from "./api.js";

export { loadProfile, saveProfile };

// Saved consult notes, newest first (the server sorts them).
// -> requestJson answer; on success data = { notes: [{ id, created, markdown, source_ids }] }.
export function loadNotes() {
  return requestJson("/api/account/notes");
}

// Download link of one note. A plain same-origin GET: the browser sends the session cookie
// and the server answers with a .md attachment (text/markdown; charset=utf-8).
export function noteDownloadPath(noteId) {
  return "/api/account/notes/" + encodeURIComponent(String(noteId)) + "/download";
}

// Profile and notes together (the account page's start-up load). Never throws.
// -> { profile: {..}|null, profileError: key|null, notes: [..]|null, notesError: key|null, unauthorized: bool }
//    (an error key is null on success; "tab.load_error" when the server sent no key).
export async function loadAccountData() {
  const [profileRes, notesRes] = await Promise.all([loadProfile(), loadNotes()]);
  const out = { profile: null, profileError: null, notes: null, notesError: null, unauthorized: false };
  if (profileRes.ok) {
    out.profile = (profileRes.data && profileRes.data.profile) || {};
  } else {
    out.profileError = profileRes.error || "tab.load_error";
  }
  if (notesRes.ok) {
    const list = notesRes.data && Array.isArray(notesRes.data.notes) ? notesRes.data.notes : [];
    out.notes = list;
  } else {
    out.notesError = notesRes.error || "tab.load_error";
  }
  // A lost session: the app already went back to the login page (api.js 401 hook).
  out.unauthorized = profileRes.status === 401 || notesRes.status === 401;
  return out;
}

// "2026-11-22T10:15:30+09:00" -> "2026-11-22 10:15:30" (the server's local time, as saved).
// Anything that does not look like that is shown as it is.
export function noteDate(created) {
  const text = String(created || "");
  const m = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2}:\d{2})/.exec(text);
  return m ? m[1] + " " + m[2] : text;
}
