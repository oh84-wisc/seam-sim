// Safety path notice for the simulator tab.
// When the session is on the safety path, this notice takes the place of every illustration
// and treatment detail. The text is a fixed string key (default notice.safety_path_sim).
// It is a safety text: data-safety-text marks it, its style is fixed per theme and it never moves.
export default function SafetyPathNotice({ t, noticeKey }) {
  return (
    <section
      role="status"
      data-safety-text
      className="mb-4 rounded-xl border border-safety-line bg-safety p-4 text-sm font-medium leading-relaxed text-safety-fg"
    >
      {t(noticeKey || "notice.safety_path_sim")}
    </section>
  );
}
