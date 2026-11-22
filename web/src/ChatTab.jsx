// Chat tab: cited answers, citation panel, offers, handoff view, consult-notes button, notice line.
// Contract from App: onOpenIllustration(faceId, treatment) switches to the simulator tab with that
// face and treatment chosen (used by the illustration offer's "yes").
//
// Rules kept here:
//   - plain state only; every request is made inside a click / submit handler (no effect hooks).
//   - the session state (handoff mode) is read lazily, once, at the first click of this tab
//     (the tab may reopen in the middle of a handoff).
//   - all visible text comes from string keys; failed requests show calm error keys, never raw errors.
//   - model text, summary text and notes are plain text (React escapes them; nothing is rendered as HTML).
//   - while a request is pending, every button is disabled (no double notes, no double sends).
import { useState } from "react";
import CitationPanel from "./CitationPanel.jsx";
import OfferButtons from "./OfferButtons.jsx";
import HandoffPanel from "./HandoffPanel.jsx";
import { inputClass, primaryButton } from "./LoginPage.jsx";
import {
  CRISIS_KEY,
  REFERENCE_KEY,
  answerOffer,
  calmErrorKey,
  cancelHandoff,
  endHandoff,
  loadChatState,
  makeConsultNotes,
  noticeTone,
  numberCitations,
  sendChatMessage,
  sendHandoffSummary,
  shownNoticeKey,
  shownReplyKey,
  startHandoff,
} from "./chatApi.js";

// Simple increasing ids for the transcript items (React list keys).
let lastItemId = 0;
function itemId() {
  lastItemId += 1;
  return lastItemId;
}

// Server handoff state -> what this tab shows ("suggested" looks like "none": the offer buttons ask).
function viewMode(handoff) {
  return handoff === "summary" || handoff === "open" ? handoff : "none";
}

export default function ChatTab({ strings, t, onOpenIllustration }) {
  // Transcript items:
  //   { kind: "user", text } | { kind: "agent", blocks } | { kind: "notice", key }
  //   { kind: "offers", offers } | { kind: "clinician", key, labelKey } | { kind: "note", markdown }
  const [items, setItems] = useState([]);
  const [input, setInput] = useState("");
  // null, "thinking" or "notes" while a request is pending.
  const [busy, setBusy] = useState(null);
  // Handoff view: "none", "summary" (editing the summary) or "open" (placeholder clinician).
  const [mode, setMode] = useState("none");
  const [draft, setDraft] = useState("");
  const [sentSummary, setSentSummary] = useState("");
  // Offer id -> "yes" | "no" | "done" (answered or no longer valid).
  const [offerAnswers, setOfferAnswers] = useState({});
  // The citation shown in the panel, or null.
  const [citation, setCitation] = useState(null);
  // Has this tab read the session's chat state yet?
  const [synced, setSynced] = useState(false);

  // --- Building transcript items (pure helpers on a local list) ---------------

  function pushNotice(list, key) {
    list.push({ id: itemId(), kind: "notice", key: shownNoticeKey(strings, key) });
  }

  // Notices in the order the server sent them, but the crisis message always first.
  function pushNotices(list, notices, skipCrisis) {
    for (const key of notices || []) {
      if (key === CRISIS_KEY && skipCrisis) continue;
      pushNotice(list, key);
    }
  }

  // One chat answer -> transcript items.
  // Order: crisis message, agent answer (blocks), other notices, offers.
  function pushTurn(list, data) {
    const notices = (data && data.notices) || [];
    if (data && data.reply_key) {
      // Open handoff: a pre-written reply from the placeholder clinician.
      list.push({ id: itemId(), kind: "clinician", key: shownReplyKey(strings, data.reply_key) });
      pushNotices(list, notices, false);
      return;
    }
    if (notices.indexOf(CRISIS_KEY) !== -1) {
      pushNotice(list, CRISIS_KEY);
    }
    const blocks = (data && data.blocks) || [];
    if (blocks.length > 0) {
      list.push({ id: itemId(), kind: "agent", blocks });
    }
    pushNotices(list, notices, true);
    const offers = (data && data.offers) || [];
    if (offers.length > 0) {
      list.push({ id: itemId(), kind: "offers", offers });
    }
  }

  // Handoff start answer (button or offer yes) -> mode, draft, notices.
  // base = the offer answers to build on (the caller may have just answered one).
  function applyHandoffStart(list, res, base) {
    if (!res.ok) {
      pushNotice(list, calmErrorKey(strings, res));
      return;
    }
    const data = res.data || {};
    if (data.handoff === "summary") {
      setMode("summary");
      setDraft(data.summary && typeof data.summary.text === "string" ? data.summary.text : "");
      closeHandoffOffers(list, base || offerAnswers);
    }
    pushNotices(list, data.notices, false);
  }

  // Consult notes answer (button or offer yes) -> the saved note and its notice.
  function applyNotes(list, res) {
    if (!res.ok) {
      pushNotice(list, calmErrorKey(strings, res));
      return;
    }
    const data = res.data || {};
    if (data.note && typeof data.note.markdown === "string") {
      list.push({ id: itemId(), kind: "note", markdown: data.note.markdown });
    }
    pushNotices(list, data.notices, false);
  }

  // Once a handoff started, older handoff offers can no longer be answered.
  function closeHandoffOffers(list, base) {
    const next = { ...base };
    for (const item of list) {
      if (item.kind !== "offers") continue;
      for (const o of item.offers) {
        if (o.kind === "handoff" && !next[o.id]) next[o.id] = "done";
      }
    }
    setOfferAnswers(next);
  }

  // Read the session's handoff state once (first click in this tab). Returns the mode now shown.
  async function syncOnce() {
    if (synced) {
      return mode;
    }
    setSynced(true);
    const res = await loadChatState();
    if (!res.ok || !res.data) {
      return mode;
    }
    const found = viewMode(res.data.handoff);
    const summary = res.data.handoff_summary && typeof res.data.handoff_summary.text === "string"
      ? res.data.handoff_summary.text
      : "";
    if (found === "summary") {
      setDraft(summary);
    } else if (found === "open") {
      setSentSummary(summary);
    }
    setMode(found);
    return found;
  }

  // After a "wrong handoff state" answer, read the state again so the view matches the server.
  async function resyncMode() {
    const res = await loadChatState();
    if (res.ok && res.data) {
      setMode(viewMode(res.data.handoff));
    }
  }

  // --- Handlers ---------------------------------------------------------------

  // Send button / Enter: a message to the agent, or to the placeholder clinician during a handoff.
  async function onSend(e) {
    e.preventDefault();
    const text = input.trim();
    if (!text || busy) return;
    setBusy("thinking");
    const found = await syncOnce();
    if (found === "summary") {
      // The summary is waiting for the user's decision; keep the typed text.
      setBusy(null);
      return;
    }
    let list = items.concat([{ id: itemId(), kind: "user", text }]);
    setItems(list);
    setInput("");
    const res = await sendChatMessage(text);
    list = list.slice();
    if (res.ok) {
      const data = res.data || {};
      pushTurn(list, data);
      if (typeof data.handoff === "string") {
        setMode(viewMode(data.handoff));
      }
    } else {
      pushNotice(list, calmErrorKey(strings, res));
      if (res.error === "error.E_HANDOFF_STATE") await resyncMode();
    }
    setItems(list);
    setBusy(null);
  }

  // Handoff button (always shown when no handoff is going on). The press is the approval.
  async function onHandoffClick() {
    if (busy) return;
    setBusy("thinking");
    const found = await syncOnce();
    if (found !== "none") {
      setBusy(null);
      return;
    }
    const list = items.slice();
    applyHandoffStart(list, await startHandoff());
    setItems(list);
    setBusy(null);
  }

  // Summary send: the (maybe edited) summary goes to the placeholder clinician; the start is announced.
  async function onSummarySend() {
    if (busy || !draft.trim()) return;
    setBusy("thinking");
    const res = await sendHandoffSummary(draft);
    const list = items.slice();
    if (res.ok && res.data && res.data.handoff === "open") {
      setMode("open");
      setSentSummary(res.data.summary && typeof res.data.summary.text === "string" ? res.data.summary.text : draft);
      pushNotices(list, res.data.notices, false);
    } else {
      pushNotice(list, calmErrorKey(strings, res));
      if (res.error === "error.E_HANDOFF_STATE") await resyncMode();
    }
    setItems(list);
    setBusy(null);
  }

  // Summary cancel: no handoff; the chat stays as it was.
  async function onSummaryCancel() {
    if (busy) return;
    setBusy("thinking");
    const res = await cancelHandoff();
    const list = items.slice();
    if (res.ok) {
      setMode("none");
      setDraft("");
      pushNotices(list, res.data && res.data.notices, false);
    } else {
      pushNotice(list, calmErrorKey(strings, res));
      if (res.error === "error.E_HANDOFF_STATE") await resyncMode();
    }
    setItems(list);
    setBusy(null);
  }

  // End button: the end is announced and the agent answers again.
  async function onHandoffEnd() {
    if (busy) return;
    setBusy("thinking");
    const res = await endHandoff();
    const list = items.slice();
    if (res.ok) {
      setMode("none");
      setSentSummary("");
      pushNotices(list, res.data && res.data.notices, false);
    } else {
      pushNotice(list, calmErrorKey(strings, res));
      if (res.error === "error.E_HANDOFF_STATE") await resyncMode();
    }
    setItems(list);
    setBusy(null);
  }

  // Consult-notes button (the press is the approval).
  async function onNotesClick() {
    if (busy) return;
    setBusy("notes");
    await syncOnce();
    const list = items.slice();
    applyNotes(list, await makeConsultNotes());
    setItems(list);
    setBusy(null);
  }

  // Yes / no on one offer.
  async function onOffer(offer, answer) {
    if (busy || offerAnswers[offer.id]) return;
    setBusy(offer.kind === "consult_notes" && answer === "yes" ? "notes" : "thinking");
    const res = await answerOffer(offer.id, answer);
    const list = items.slice();
    // Answered (or no longer valid on the server): the buttons stay disabled.
    const answers = { ...offerAnswers, [offer.id]: res.ok ? answer : "done" };
    setOfferAnswers(answers);
    if (!res.ok) {
      pushNotice(list, calmErrorKey(strings, res));
      setItems(list);
      setBusy(null);
      return;
    }
    const data = res.data || {};
    if (answer === "no") {
      pushNotices(list, data.notices, false);
      pushNotice(list, "offer.declined");
    } else if (offer.kind === "illustration") {
      if (data.open && data.open.face_id && data.open.treatment) {
        setItems(list);
        setBusy(null);
        // Switch to the simulator tab with this face and treatment.
        onOpenIllustration(data.open.face_id, data.open.treatment);
        return;
      }
      pushNotice(list, "error.E_NO_OFFER");
    } else if (offer.kind === "handoff") {
      applyHandoffStart(list, res, answers);
    } else if (offer.kind === "consult_notes") {
      applyNotes(list, res);
    }
    setItems(list);
    setBusy(null);
  }

  // --- Rendering --------------------------------------------------------------

  function renderNotice(item) {
    const tone = noticeTone(item.key);
    if (tone === "crisis") {
      // The fixed crisis message, word for word, prominent and first.
      return (
        <div
          role="alert"
          className="whitespace-pre-line rounded-lg border-2 border-rose-300 bg-rose-950 p-4 text-base leading-relaxed text-rose-50"
        >
          {t(item.key)}
        </div>
      );
    }
    if (tone === "system") {
      return (
        <p className="mx-auto max-w-[95%] rounded-full border border-amber-300/60 bg-slate-900 px-4 py-1.5 text-center text-xs font-medium text-amber-100">
          {t(item.key)}
        </p>
      );
    }
    if (tone === "error") {
      return (
        <p role="status" className="max-w-[85%] rounded-lg border border-amber-400/40 bg-slate-800 p-3 text-sm text-amber-100">
          {t(item.key)}
        </p>
      );
    }
    return (
      <p className="max-w-[85%] rounded-lg bg-slate-800 p-3 text-sm leading-relaxed text-slate-200">{t(item.key)}</p>
    );
  }

  function renderAgent(item) {
    const { citations, markers } = numberCitations(item.blocks);
    return (
      <div className="max-w-[85%] rounded-lg bg-slate-800 p-3 text-sm leading-relaxed">
        <p className="mb-1 text-xs font-medium text-slate-400">{t("chat.agent")}</p>
        <p className="whitespace-pre-wrap break-words">
          {item.blocks.map((block, i) => (
            <span key={i}>
              {block.text}
              {markers[i].map((n) => (
                <button
                  key={n}
                  type="button"
                  className="mx-0.5 rounded bg-sky-900 px-1 align-super text-xs font-semibold text-sky-200 underline-offset-2 hover:underline"
                  aria-label={t("chat.citation_open") + " " + n}
                  onClick={() => setCitation(citations[n - 1])}
                >
                  {"[" + n + "]"}
                </button>
              ))}
            </span>
          ))}
        </p>
      </div>
    );
  }

  function renderItem(item) {
    if (item.kind === "user") {
      return (
        <div className="ml-auto max-w-[85%] rounded-lg bg-sky-800 p-3 text-sm leading-relaxed">
          <p className="mb-1 text-xs font-medium text-sky-200">{t("chat.you")}</p>
          <p className="whitespace-pre-wrap break-words">{item.text}</p>
        </div>
      );
    }
    if (item.kind === "agent") {
      return renderAgent(item);
    }
    if (item.kind === "notice") {
      return renderNotice(item);
    }
    if (item.kind === "offers") {
      return (
        <div className="space-y-2">
          {item.offers.map((offer) => (
            <OfferButtons
              key={offer.id}
              t={t}
              offer={offer}
              answer={offerAnswers[offer.id] || (offer.kind === "handoff" && mode !== "none" ? "done" : undefined)}
              disabled={!!busy}
              onAnswer={onOffer}
            />
          ))}
        </div>
      );
    }
    if (item.kind === "clinician") {
      return (
        <div className="max-w-[85%] rounded-lg border border-amber-300/60 bg-slate-800 p-3 text-sm leading-relaxed">
          <p className="mb-1">
            <span className="rounded-full bg-amber-200 px-2 py-0.5 text-xs font-semibold text-slate-900">
              {t("handoff.clinician_label")}
            </span>
          </p>
          <p className="whitespace-pre-wrap break-words">{t(item.key)}</p>
        </div>
      );
    }
    if (item.kind === "note") {
      return (
        <div className="rounded-lg border border-slate-600 bg-slate-800 p-3 text-sm">
          <p className="mb-2 font-semibold">{t("notes.title")}</p>
          <pre className="max-h-96 overflow-y-auto whitespace-pre-wrap break-words rounded bg-slate-900 p-3 font-mono text-xs leading-relaxed">
            {item.markdown}
          </pre>
        </div>
      );
    }
    return null;
  }

  return (
    <section className="pb-4">
      <h2 className="mb-3 text-lg font-semibold">{t("chat.title")}</h2>
      <p className="mb-3 rounded-lg bg-slate-800 p-3 text-sm leading-relaxed">{t("chat.welcome")}</p>

      <ol className="mb-3 flex flex-col gap-3" aria-live="polite">
        {items.map((item) => (
          <li key={item.id} className="flex flex-col">
            {renderItem(item)}
          </li>
        ))}
      </ol>

      {busy && (
        <p role="status" className="mb-3 text-sm text-slate-400">
          {t(busy === "notes" ? "notes.writing" : "chat.thinking")}
        </p>
      )}

      <HandoffPanel
        t={t}
        mode={mode}
        draft={draft}
        onDraftChange={setDraft}
        sentSummary={sentSummary}
        busy={!!busy}
        onSend={onSummarySend}
        onCancel={onSummaryCancel}
        onEnd={onHandoffEnd}
      />

      <div className="mb-2 flex flex-wrap gap-2">
        {mode === "none" && (
          <button
            type="button"
            className="rounded border border-amber-300/70 px-3 py-1.5 text-sm disabled:opacity-50"
            disabled={!!busy}
            onClick={onHandoffClick}
          >
            {t("chat.handoff_button")}
          </button>
        )}
        {mode !== "summary" && (
          <button
            type="button"
            className="rounded border border-slate-500 px-3 py-1.5 text-sm disabled:opacity-50"
            disabled={!!busy}
            onClick={onNotesClick}
          >
            {t("chat.consult_notes_button")}
          </button>
        )}
      </div>

      {mode !== "summary" && (
        <form onSubmit={onSend} className="flex gap-2">
          <input
            type="text"
            className={inputClass}
            placeholder={t(mode === "open" ? "handoff.input_placeholder" : "chat.input_placeholder")}
            aria-label={t(mode === "open" ? "handoff.input_placeholder" : "chat.input_placeholder")}
            value={input}
            onChange={(e) => setInput(e.target.value)}
          />
          <button type="submit" className={primaryButton + " shrink-0"} disabled={!!busy || !input.trim()}>
            {t("chat.send")}
          </button>
        </form>
      )}
      {/* The fixed reference-only line, always visible under the input. */}
      <p className="mt-2 text-center text-xs text-slate-400">{t(REFERENCE_KEY)}</p>

      <CitationPanel t={t} citation={citation} onClose={() => setCitation(null)} />
    </section>
  );
}
