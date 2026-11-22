// Citation panel: the exact cited passage, the source title and a link to the source page.
// Props: t, citation = { number, title, url, passage }, onClose().
// Text is shown as plain text (React escapes it). The link opens in a new tab.
import { REFERENCE_KEY, safeLink } from "./chatApi.js";

export default function CitationPanel({ t, citation, onClose }) {
  if (!citation) {
    return null;
  }
  const link = safeLink(citation.url);
  return (
    <aside
      role="dialog"
      aria-label={t("chat.citation_title")}
      className="fixed inset-x-0 bottom-0 z-20 max-h-[70vh] overflow-y-auto rounded-t-xl border border-slate-600 bg-slate-900 p-4 shadow-2xl sm:inset-x-auto sm:right-6 sm:bottom-6 sm:w-[26rem] sm:rounded-xl"
    >
      <div className="mb-3 flex items-start justify-between gap-3">
        <h3 className="text-base font-semibold">
          {t("chat.citation_title")} {"[" + citation.number + "]"}
        </h3>
        <button
          type="button"
          className="rounded border border-slate-500 px-3 py-1 text-sm"
          onClick={onClose}
        >
          {t("chat.citation_close")}
        </button>
      </div>
      <p className="mb-1 text-xs font-medium text-slate-400">{t("chat.citation_passage")}</p>
      <blockquote className="mb-3 whitespace-pre-wrap break-words border-l-4 border-sky-400 bg-slate-800 p-3 text-sm leading-relaxed">
        {citation.passage}
      </blockquote>
      <p className="mb-3 break-words text-sm font-medium">{citation.title}</p>
      {link && (
        <a
          href={link}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-block rounded bg-slate-100 px-4 py-2 text-sm font-semibold text-slate-900"
        >
          {t("chat.citation_link")}
        </a>
      )}
      {/* The panel can cover the bottom of the chat on a phone, so it repeats the fixed reference-only line. */}
      <p className="mt-3 text-center text-xs text-slate-400">{t(REFERENCE_KEY)}</p>
    </aside>
  );
}
