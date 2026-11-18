// Face picker: thumbnails of AI-generated sample faces (each thumbnail has a baked label strip).
export default function FacePicker({ t, faces, selectedId, locked, onPick }) {
  return (
    <section className="mb-4">
      <h2 className="mb-2 font-semibold">
        {t("tab.face_picker")}{" "}
        <span className="text-sm font-normal text-slate-400">{t("tab.face_count", { count: faces.length })}</span>
      </h2>
      <div className="grid grid-cols-3 gap-2 sm:grid-cols-5">
        {faces.map((face) => {
          const picked = face.face_id === selectedId;
          return (
            <button
              key={face.face_id}
              type="button"
              disabled={locked}
              onClick={() => onPick(face.face_id)}
              aria-pressed={picked}
              className={
                "rounded-lg border-2 bg-slate-900 p-1 text-xs disabled:cursor-not-allowed disabled:opacity-40 " +
                (picked ? "border-sky-400" : "border-slate-700")
              }
            >
              <img
                src={face.thumb}
                alt={t("tab.face_alt", { number: face.number })}
                className="w-full rounded"
                draggable="false"
              />
              <span className="mt-1 block text-slate-400">{t("tab.face_thumb_label")}</span>
            </button>
          );
        })}
      </div>
    </section>
  );
}
