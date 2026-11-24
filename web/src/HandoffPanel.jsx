// Handoff view (ADR 0005).
//   mode "summary": the editable handoff summary (pre-filled with the agent's draft), send and cancel buttons.
//   mode "open":    the placeholder clinician panel, always with its fictional label, the note that it is
//                   a demo with pre-written replies, the summary that was sent, and the end button.
// Props: t, mode, draft, onDraftChange(text), sentSummary, busy, onSend(), onCancel(), onEnd().
// Summary text is plain text (a textarea or a preformatted block), never rendered as HTML.
import { inputClass, primaryButton, secondaryButton } from "./LoginPage.jsx";

// The placeholder clinician label is a safety text: marked, fixed amber style, never moves.
function ClinicianLabel({ t }) {
  return (
    <span
      data-safety-text
      className="inline-block rounded-full border border-safety-line bg-safety-strong px-3 py-0.5 text-xs font-semibold text-on-safety-strong"
    >
      {t("handoff.clinician_label")}
    </span>
  );
}

// Opening motion for a panel body. Only the body moves in: the header row with the
// clinician label stays outside it, so that safety text never moves (no animated ancestor).
const panelBody = "origin-top motion-safe:animate-panel-open";

export default function HandoffPanel({ t, mode, draft, onDraftChange, sentSummary, busy, onSend, onCancel, onEnd }) {
  if (mode === "summary") {
    return (
      <section className="my-4 rounded-2xl border border-line bg-surface p-4 shadow-card">
        <div className="mb-2 flex flex-wrap items-center gap-2">
          <h3 className="text-base font-semibold tracking-tight">{t("handoff.summary_title")}</h3>
          <ClinicianLabel t={t} />
        </div>
        <div key="summary" className={panelBody}>
          <p className="mb-3 text-sm text-muted">{t("handoff.summary_hint")}</p>
          <textarea
            className={inputClass + " mb-3 leading-relaxed"}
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
              className={secondaryButton}
              disabled={busy}
              onClick={onCancel}
            >
              {t("handoff.summary_cancel")}
            </button>
          </div>
        </div>
      </section>
    );
  }
  if (mode === "open") {
    return (
      <section className="my-4 rounded-2xl border border-line bg-surface p-4 shadow-card">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <ClinicianLabel t={t} />
          <button
            type="button"
            className={secondaryButton}
            disabled={busy}
            onClick={onEnd}
          >
            {t("handoff.end_button")}
          </button>
        </div>
        <div key="open" className={panelBody}>
          <p className="mb-2 text-sm text-muted">{t("handoff.clinician_note")}</p>
          {sentSummary && (
            <details className="text-sm">
              <summary className="cursor-pointer rounded text-muted hover:text-fg">{t("handoff.summary_title")}</summary>
              <pre className="mt-2 whitespace-pre-wrap break-words rounded-lg bg-raised p-3 font-sans text-sm leading-relaxed">
                {sentSummary}
              </pre>
            </details>
          )}
        </div>
      </section>
    );
  }
  return null;
}
