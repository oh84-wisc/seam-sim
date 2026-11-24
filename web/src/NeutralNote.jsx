// Neutral note: the tab shows areas people commonly ask about, not what anyone should change.
export default function NeutralNote({ t }) {
  return (
    <section className="mb-5 rounded-2xl border border-line bg-surface p-4 text-sm leading-relaxed shadow-card">
      <p>{t("tab.note")}</p>
      <p className="mt-1 text-muted">{t("tab.no_upload")}</p>
    </section>
  );
}
