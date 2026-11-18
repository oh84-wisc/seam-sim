// Adult self-check. Every other control stays disabled until this box is checked.
export default function AdultGate({ t, checked, onChange }) {
  return (
    <section className="mb-4 rounded-lg border border-amber-600 bg-amber-950/40 p-3">
      <label className="flex items-center gap-2 text-base font-medium">
        <input
          type="checkbox"
          className="h-5 w-5"
          checked={checked}
          onChange={(e) => onChange(e.target.checked)}
        />
        {t("tab.adult_gate")}
      </label>
      <p className="mt-1 text-sm text-slate-400">{checked ? "" : t("tab.adult_gate_hint")}</p>
    </section>
  );
}
