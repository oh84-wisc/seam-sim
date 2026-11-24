// The chosen treatment: the view switcher above the images, then the original with the region outline
// and its wording, next to the labelled illustration with a drag slider.
// All three images always come from the SAME view (front or profile), so angles are never mixed.
// A placeholder illustration (detail.placeholder true) also shows the badge label.placeholder next
// to the usual label (label.result); the caption is the same in both views.
// The caption and the badge are safety texts: data-safety-text marks them, their amber style is
// fixed per theme, and they never get motion or opacity classes.
import CompareSlider from "./CompareSlider.jsx";
import ViewSwitcher from "./ViewSwitcher.jsx";
import { lines } from "./strings.js";

export default function TreatmentView({ strings, t, detail, view, onView }) {
  const resultLines = lines(strings, detail.label_keys.illustration);
  // Links for the view the user picked (front when the face was opened).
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
      <div className="grid max-w-3xl grid-cols-1 gap-4 md:grid-cols-2">
        <figure>
          <img
            src={links.outline}
            alt={t("region.outline_alt")}
            className="block w-full rounded-xl border border-line shadow-card"
            draggable="false"
          />
          <figcaption className="mt-2 text-sm">
            <span className="font-medium">{t(detail.region_caption_key)}</span>
            <span className="block text-muted">
              {t(detail.region_note_key)}: {t(detail.region_key)}
            </span>
          </figcaption>
        </figure>
        <figure>
          {/* key = view: a new view starts a fresh slider at its default position. */}
          <CompareSlider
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
      </div>
    </section>
  );
}
