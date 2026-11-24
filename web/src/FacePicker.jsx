// Face picker: thumbnails of AI-generated sample faces (each thumbnail has a baked label strip).
// Motion (only with motion allowed): the cards come in one after another (stagger, index in
// --stagger-i) and a card tilts and lifts a little on hover. Only the card's translate/rotate
// change; the image and its label stay exactly the same.
export default function FacePicker({ t, faces, selectedId, locked, onPick }) {
  return (
    <section className="mb-4">
      <h2 className="mb-3 font-semibold tracking-tight">
        {t("tab.face_picker")}{" "}
        <span className="text-sm font-normal text-muted">{t("tab.face_count", { count: faces.length })}</span>
      </h2>
      <div className="grid grid-cols-3 gap-3 sm:grid-cols-5">
        {faces.map((face, index) => {
          const picked = face.face_id === selectedId;
          return (
            <button
              key={face.face_id}
              type="button"
              disabled={locked}
              onClick={() => onPick(face.face_id)}
              aria-pressed={picked}
              style={{ "--stagger-i": index }}
              className={
                "rounded-xl border-2 bg-surface p-1.5 text-xs shadow-card disabled:cursor-not-allowed disabled:opacity-40 " +
                "motion-safe:animate-stagger-item motion-safe:transition-transform motion-safe:duration-200 " +
                "motion-safe:hover:-translate-y-1 motion-safe:hover:-rotate-1 motion-safe:disabled:hover:translate-y-0 motion-safe:disabled:hover:rotate-0 " +
                (picked ? "border-accent ring-2 ring-accent/30" : "border-transparent hover:border-line-strong")
              }
            >
              <img
                src={face.thumb}
                alt={t("tab.face_alt", { number: face.number })}
                className="w-full rounded-lg"
                draggable="false"
              />
              <span className="mt-1 block text-muted">{t("tab.face_thumb_label")}</span>
            </button>
          );
        })}
      </div>
    </section>
  );
}
