// Saved consult notes on the account page, newest first (the server's order is kept).
// Each note shows its date, a "view" button that opens the note as plain preformatted text
// (React escapes it; nothing is rendered as HTML), and a plain download link
// (same-origin GET with the session cookie; the server sends a .md file).
import { useState } from "react";
import { noteDate, noteDownloadPath } from "./accountApi.js";
import { card, secondaryButton } from "./LoginPage.jsx";

// Props: t, notes ([{ id, created, markdown, source_ids }] or null while loading), error (string key or null).
export default function NotesList({ t, notes, error }) {
  // Id of the note now opened (only one at a time), or null.
  const [openId, setOpenId] = useState(null);

  let body;
  if (error) {
    body = <p className="text-sm text-muted">{t(error)}</p>;
  } else if (notes === null || notes === undefined) {
    body = <p className="text-sm text-muted">{t("tab.loading")}</p>;
  } else if (notes.length === 0) {
    body = <p className="text-sm text-muted">{t("account.notes_empty")}</p>;
  } else {
    body = (
      <ul className="space-y-2">
        {notes.map((note) => {
          const opened = openId === note.id;
          return (
            <li key={note.id} className="rounded-xl border border-line bg-raised p-4 text-sm">
              <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                <span>{t("account.note_created", { date: noteDate(note.created) })}</span>
                <div className="flex flex-wrap gap-2">
                  {/* Same button opens and closes the note. */}
                  <button
                    type="button"
                    aria-expanded={opened}
                    className={secondaryButton}
                    onClick={() => setOpenId(opened ? null : note.id)}
                  >
                    {t("account.note_open")}
                  </button>
                  <a
                    href={noteDownloadPath(note.id)}
                    download
                    className={secondaryButton}
                  >
                    {t("account.note_download")}
                  </a>
                </div>
              </div>
              {opened && (
                <pre className="mt-3 max-h-96 overflow-y-auto whitespace-pre-wrap break-words rounded-lg border border-line bg-surface p-3 font-mono text-xs leading-relaxed">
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
    <section className={card + " mb-6"}>
      <h3 className="mb-3 text-base font-semibold tracking-tight">{t("account.notes_title")}</h3>
      {body}
    </section>
  );
}
