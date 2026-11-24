// Shown when the chosen face has no treatment to show.
export default function EmptyState({ t }) {
  return (
    <section className="mb-4 rounded-xl border border-dashed border-line-strong bg-surface p-6 text-center text-muted">
      {t("tab.empty")}
    </section>
  );
}
