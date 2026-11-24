// Citation panel: the exact cited passage, the source title and a link to the source page.
// Props: t, citation = { number, title, url, passage }, onClose().
// Text is shown as plain text (React escapes it). The link opens in a new tab.
import { REFERENCE_KEY, safeLink } from "./chatApi.js";
import { primaryButton, secondaryButton } from "./LoginPage.jsx";

export default function CitationPanel({ t, citation, onClose }) {
  if (!citation) {
    return null;
  }
  const link = safeLink(citation.url);
  return (
    <aside
      role="dialog"
      aria-label={t("chat.citation_title")}
      className="fixed inset-x-0 bottom-0 z-20 max-h-[70vh] overflow-y-auto rounded-t-2xl border border-line bg-surface p-5 shadow-2xl sm:inset-x-auto sm:right-6 sm:bottom-6 sm:w-[26rem] sm:rounded-2xl"
    >
      {/* Opening motion: only the panel's content moves in. The panel box itself and the
          reference-only line below are outside this element, so the safety text never moves.
          The key restarts the motion when another citation is opened. */}
      <div key={citation.number + "|" + citation.title} className="origin-top motion-safe:animate-panel-open">
        <div className="mb-3 flex items-start justify-between gap-3">
          <h3 className="text-base font-semibold">
            {t("chat.citation_title")} {"[" + citation.number + "]"}
          </h3>
          <button
            type="button"
            className={secondaryButton}
            onClick={onClose}
          >
            {t("chat.citation_close")}
          </button>
        </div>
        <p className="mb-1 text-xs font-medium text-muted">{t("chat.citation_passage")}</p>
        <blockquote className="mb-3 whitespace-pre-wrap break-words rounded-r-lg border-l-4 border-accent bg-raised p-3 text-sm leading-relaxed">
          {citation.passage}
        </blockquote>
        <p className="mb-3 break-words text-sm font-medium">{citation.title}</p>
        {link && (
          <a
            href={link}
            target="_blank"
            rel="noopener noreferrer"
            className={primaryButton}
          >
            {t("chat.citation_link")}
          </a>
        )}
      </div>
      {/* The panel can cover the bottom of the chat on a phone, so it repeats the fixed reference-only line
          (a safety text: marked, fixed style, never moves). */}
      <p
        data-safety-text
        className="mx-auto mt-4 w-fit max-w-full rounded-full border border-safety-line bg-safety px-3 py-1 text-center text-xs font-medium text-safety-fg"
      >
        {t(REFERENCE_KEY)}
      </p>
    </aside>
  );
}
