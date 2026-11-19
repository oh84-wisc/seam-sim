// View switcher: two buttons (front / profile). Only one is pressed at a time.
// The labels come from the strings file (view.front / view.profile).
const VIEW_KEYS = { front: "view.front", profile: "view.profile" };
export const VIEWS = ["front", "profile"];

export default function ViewSwitcher({ t, view, locked, onPick }) {
  return (
    <div role="group" aria-label={t("view.switcher")} className="mb-3 flex gap-2">
      {VIEWS.map((name) => {
        const pressed = name === view;
        return (
          <button
            key={name}
            type="button"
            disabled={locked}
            aria-pressed={pressed}
            onClick={() => onPick(name)}
            className={
              "min-w-20 rounded-md border px-4 py-1.5 text-sm disabled:cursor-not-allowed disabled:opacity-40 " +
              (pressed ? "border-sky-700 bg-sky-700 text-white" : "border-slate-600 bg-slate-900 text-slate-200")
            }
          >
            {t(VIEW_KEYS[name])}
          </button>
        );
      })}
    </div>
  );
}
