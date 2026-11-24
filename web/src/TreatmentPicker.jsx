// Treatment picker: one button per treatment the backend lists for the face.
// "available" opens the illustration; the other states are greyed and show their neutral reason on tap.
// The buttons come in one after another when the list loads (stagger, only with motion allowed).
export default function TreatmentPicker({ t, treatments, selected, reasonFor, view, locked, onPick }) {
  return (
    <section className="mb-4">
      <h2 className="mb-3 font-semibold tracking-tight">{t("tab.treatment_picker")}</h2>
      <div className="flex flex-wrap gap-2">
        {treatments.map((item, index) => {
          const available = item.state === "available";
          const picked = available && item.treatment === selected;
          return (
            <button
              key={item.treatment}
              type="button"
              disabled={locked}
              onClick={() => onPick(item)}
              aria-pressed={picked || item.treatment === reasonFor}
              style={{ "--stagger-i": index }}
              className={
                "rounded-full border px-3 py-1.5 text-sm disabled:cursor-not-allowed disabled:opacity-40 motion-safe:animate-stagger-item " +
                (available
                  ? picked
                    ? "border-accent bg-accent font-semibold text-on-accent shadow-sm"
                    : "border-accent bg-surface text-accent shadow-sm hover:bg-accent-soft"
                  : "border-line bg-raised text-muted")
              }
            >
              {t(item.treatment_key)}
              <span className="ml-1 text-xs">({t(available ? item.state_key : "tab.unavailable")})</span>
            </button>
          );
        })}
      </div>
      <ReasonLine t={t} treatments={treatments} reasonFor={reasonFor} view={view} />
      <p className="mt-2 text-xs text-muted">
        {treatments.some((x) => x.state !== "available") ? t("tab.tap_for_reason") : ""}
      </p>
    </section>
  );
}

// The neutral reason for the tapped unavailable treatment, for the chosen view
// (falls back to the treatment-level reason when the view has none).
function ReasonLine({ t, treatments, reasonFor, view }) {
  const item = treatments.find((x) => x.treatment === reasonFor);
  if (!item || item.state === "available") {
    return null;
  }
  const perView = item.views && item.views[view] ? item.views[view] : null;
  const reasonKey = (perView && perView.reason_key) || item.reason_key || "fit.reason.no_example";
  return (
    <p className="mt-3 rounded-xl bg-raised p-3 text-sm text-fg" role="status">
      <span className="font-medium">{t(item.treatment_key)}</span>
      {" · "}
      {t(item.state_key)}
      {": "}
      {t(reasonKey)}
    </p>
  );
}
