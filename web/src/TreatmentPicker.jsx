// Treatment picker: one button per treatment the backend lists for the face.
// "available" opens the illustration; the other states are greyed and show their neutral reason on tap.
// The buttons come in one after another when the list loads (stagger, only with motion allowed).
// Built face (ADR 0015): its items have their own states. "ready" opens the illustration like
// "available"; "making" opens a waiting state (the tab asks for it, which moves it to the front of
// the queue); failed_check, does_not_fit and no_chosen_method are unavailable with a neutral reason.
// The chip shows the state's own text (state_key) for ready and making, "not available" otherwise.

// 그림을 바로 보여 줄 수 있는 상태 (샘플 얼굴 available, 만든 얼굴 ready).
export function canShow(state) {
  return state === "available" || state === "ready";
}

// 누르면 열리는 상태: 보여 줄 수 있거나, 만드는 중 (기다림 화면).
export function canOpen(state) {
  return canShow(state) || state === "making";
}

export default function TreatmentPicker({ t, treatments, selected, reasonFor, view, locked, onPick }) {
  return (
    <section className="mb-4">
      <h2 className="mb-3 font-semibold tracking-tight">{t("tab.treatment_picker")}</h2>
      <div className="flex flex-wrap gap-2">
        {treatments.map((item, index) => {
          // 만드는 중도 누를 수 있는 단추로 그린다 (열면 기다림 화면).
          const available = canOpen(item.state);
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
        {treatments.some((x) => !canOpen(x.state)) ? t("tab.tap_for_reason") : ""}
      </p>
    </section>
  );
}

// The neutral reason for the tapped unavailable treatment, for the chosen view
// (falls back to the treatment-level reason when the view has none).
function ReasonLine({ t, treatments, reasonFor, view }) {
  const item = treatments.find((x) => x.treatment === reasonFor);
  if (!item || canOpen(item.state)) {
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
