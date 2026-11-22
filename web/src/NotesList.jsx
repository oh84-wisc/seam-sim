// Saved consult notes on the account page, newest first (the server's order is kept).
// Each note shows its date, a "view" button that opens the note as plain preformatted text
// (React escapes it; nothing is rendered as HTML), and a plain download link
// (same-origin GET with the session cookie; the server sends a .md file).
import { useState } from "react";
import { noteDate, noteDownloadPath } from "./accountApi.js";

// Props: t, notes ([{ id, created, markdown, source_ids }] or null while loading), error (string key or null).
export default function NotesList({ t, notes, error }) {
  // Id of the note now opened (only one at a time), or null.
  const [openId, setOpenId] = useState(null);

  let body;
  if (error) {
    body = <p className="text-sm text-slate-400">{t(error)}</p>;
  } else if (notes === null || notes === undefined) {
    body = <p className="text-sm text-slate-400">{t("tab.loading")}</p>;
  } else if (notes.length === 0) {
    body = <p className="text-sm text-slate-400">{t("account.notes_empty")}</p>;
  } else {
    body = (
      <ul className="space-y-2">
        {notes.map((note) => {
          const opened = openId === note.id;
          return (
            <li key={note.id} className="rounded-lg border border-slate-700 p-3 text-sm">
              <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                <span>{t("account.note_created", { date: noteDate(note.created) })}</span>
                <div className="flex flex-wrap gap-2">
                  {/* Same button opens and closes the note. */}
                  <button
                    type="button"
                    aria-expanded={opened}
                    className="rounded border border-slate-500 px-3 py-1.5"
                    onClick={() => setOpenId(opened ? null : note.id)}
                  >
                    {t("account.note_open")}
                  </button>
                  <a
                    href={noteDownloadPath(note.id)}
                    download
                    className="rounded border border-slate-500 px-3 py-1.5 underline-offset-2 hover:underline"
                  >
                    {t("account.note_download")}
                  </a>
                </div>
              </div>
              {opened && (
                <pre className="mt-3 max-h-96 overflow-y-auto whitespace-pre-wrap break-words rounded bg-slate-900 p-3 font-mono text-xs leading-relaxed">
                  {note.markdown}
                </pre>
              )}
            </li>
          );
        })}
      </ul>
    );
  }

  return (
    <section className="mb-6">
      <h3 className="mb-2 text-base font-semibold">{t("account.notes_title")}</h3>
      {body}
    </section>
  );
}
