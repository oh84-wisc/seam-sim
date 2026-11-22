// Handoff view (ADR 0005).
//   mode "summary": the editable handoff summary (pre-filled with the agent's draft), send and cancel buttons.
//   mode "open":    the placeholder clinician panel, always with its fictional label, the note that it is
//                   a demo with pre-written replies, the summary that was sent, and the end button.
// Props: t, mode, draft, onDraftChange(text), sentSummary, busy, onSend(), onCancel(), onEnd().
// Summary text is plain text (a textarea or a preformatted block), never rendered as HTML.
import { primaryButton } from "./LoginPage.jsx";

function ClinicianLabel({ t }) {
  return (
    <span className="inline-block rounded-full border border-amber-300 bg-amber-200 px-3 py-0.5 text-xs font-semibold text-slate-900">
      {t("handoff.clinician_label")}
    </span>
  );
}

export default function HandoffPanel({ t, mode, draft, onDraftChange, sentSummary, busy, onSend, onCancel, onEnd }) {
  if (mode === "summary") {
    return (
      <section className="my-3 rounded-lg border border-amber-300/60 bg-slate-800 p-3">
        <div className="mb-2 flex flex-wrap items-center gap-2">
          <h3 className="text-base font-semibold">{t("handoff.summary_title")}</h3>
          <ClinicianLabel t={t} />
        </div>
        <p className="mb-2 text-sm text-slate-300">{t("handoff.summary_hint")}</p>
        <textarea
          className="mb-3 w-full rounded border border-slate-600 bg-slate-900 p-2 text-sm leading-relaxed"
          rows={8}
          aria-label={t("handoff.summary_title")}
          value={draft}
          disabled={busy}
          onChange={(e) => onDraftChange(e.target.value)}
        />
        <div className="flex flex-wrap gap-2">
          <button type="button" className={primaryButton} disabled={busy || !draft.trim()} onClick={onSend}>
            {t("handoff.summary_send")}
          </button>
          <button
            type="button"
            className="rounded border border-slate-500 px-4 py-2 text-sm disabled:opacity-50"
            disabled={busy}
            onClick={onCancel}
          >
            {t("handoff.summary_cancel")}
          </button>
        </div>
      </section>
    );
  }
  if (mode === "open") {
    return (
      <section className="my-3 rounded-lg border border-amber-300/60 bg-slate-800 p-3">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <ClinicianLabel t={t} />
          <button
            type="button"
            className="rounded border border-slate-400 px-3 py-1.5 text-sm disabled:opacity-50"
            disabled={busy}
            onClick={onEnd}
          >
            {t("handoff.end_button")}
          </button>
        </div>
        <p className="mb-2 text-sm text-slate-300">{t("handoff.clinician_note")}</p>
        {sentSummary && (
          <details className="text-sm">
            <summary className="cursor-pointer text-slate-300">{t("handoff.summary_title")}</summary>
            <pre className="mt-2 whitespace-pre-wrap break-words rounded bg-slate-900 p-2 font-sans text-sm leading-relaxed">
              {sentSummary}
            </pre>
          </details>
        )}
      </section>
    );
  }
  return null;
}
