// Neutral note: the tab shows areas people commonly ask about, not what anyone should change.
export default function NeutralNote({ t }) {
  return (
    <section className="mb-4 rounded-lg bg-slate-800 p-3 text-sm leading-relaxed">
      <p>{t("tab.note")}</p>
      <p className="mt-1 text-slate-400">{t("tab.no_upload")}</p>
    </section>
  );
}
