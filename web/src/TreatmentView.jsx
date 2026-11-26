// The chosen treatment, in one column: heading and description, the view switcher, the comparison
// box (split / overlay / blink, see ComparisonBox.jsx), the illustration label caption, then one
// region line "region.note: <region>". There is no outline picture (ADR 0014).
// Both pictures always come from the SAME view (front or profile), so angles are never mixed.
// A placeholder illustration (detail.placeholder true) also shows the badge label.placeholder next
// to the usual label (label.result); the caption is the same in both views.
// The caption and the badge are safety texts: data-safety-text marks them, their amber style is
// fixed per theme, and they never get motion or opacity classes. They sit OUTSIDE the box, so
// they never blend, fade or swap with the pictures.
import ComparisonBox from "./ComparisonBox.jsx";
import ViewSwitcher from "./ViewSwitcher.jsx";
import { lines } from "./strings.js";

export default function TreatmentView({ strings, t, detail, view, onView }) {
  const resultLines = lines(strings, detail.label_keys.illustration);
  // 사용자가 고른 보기(정면/측면)의 그림 링크. 얼굴을 처음 열면 정면이다.
  const links = detail.views[view] || detail.views.front;
  // Badge key from the backend (label.placeholder) when this is a placeholder illustration.
  const badgeKey = detail.placeholder ? detail.badge_key || "label.placeholder" : null;
  return (
    <section className="mb-4">
      <h2 className="font-semibold tracking-tight">
        {t(detail.change_key)}
        {detail.trial ? (
          <span className="ml-2 rounded-md border border-line bg-raised px-1.5 py-0.5 text-xs font-normal">{t("treatment.trial_badge")}</span>
        ) : null}
      </h2>
      <p className="mb-3 text-sm text-muted">{t(detail.desc_key)}</p>
      <ViewSwitcher t={t} view={view} onPick={onView} />
      {/* 상자는 페이지 너비의 약 2/3 까지만 넓어진다. */}
      <div className="max-w-2xl">
        <figure>
          {/* key = view: 보기를 바꾸면 상자를 새로 만든다 (고른 방식은 남고, 위치는 처음 값으로). */}
          <ComparisonBox
            key={view}
            t={t}
            originalSrc={links.original}
            illustrationSrc={links.illustration}
          />
          {/* The illustration label stays visible as a caption too (besides the baked strip), in both views. */}
          <figcaption
            data-safety-text
            className="mt-2 rounded-lg border border-safety-line bg-safety px-3 py-2 text-sm font-medium text-safety-fg"
          >
            {resultLines.map((line) => (
              <span key={line} className="block">
                {line}
              </span>
            ))}
            {badgeKey ? (
              <span
                data-badge="placeholder"
                data-safety-text
                className="mt-1 inline-block rounded bg-safety-strong px-1.5 py-0.5 text-xs font-semibold text-on-safety-strong"
              >
                {t(badgeKey)}
              </span>
            ) : null}
          </figcaption>
        </figure>
        {/* 부위 한 줄: "이 시술에 대해 사람들이 흔히 문의하는 부위: <부위>" */}
        <p className="mt-2 text-sm text-muted">
          {t(detail.region_note_key)}: {t(detail.region_key)}
        </p>
      </div>
    </section>
  );
}
