// Shown when the chosen face has no treatment to show.
export default function EmptyState({ t }) {
  return (
    <section className="mb-4 rounded-lg border border-dashed border-slate-600 p-6 text-center text-slate-400">
      {t("tab.empty")}
    </section>
  );
}
