// Safety path notice for the simulator tab.
// When the session is on the safety path, this notice takes the place of every illustration
// and treatment detail. The text is a fixed string key (default notice.safety_path_sim).
export default function SafetyPathNotice({ t, noticeKey }) {
  return (
    <section role="status" className="mb-4 rounded-lg border border-sky-700 bg-sky-950/40 p-4 text-sm leading-relaxed">
      {t(noticeKey || "notice.safety_path_sim")}
    </section>
  );
}
