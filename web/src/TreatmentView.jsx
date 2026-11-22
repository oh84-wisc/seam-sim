// The chosen treatment: the view switcher above the images, then the original with the region outline
// and its wording, next to the labelled illustration with a drag slider.
// All three images always come from the SAME view (front or profile), so angles are never mixed.
// A placeholder illustration (detail.placeholder true) also shows the badge label.placeholder next
// to the usual label (label.result); the caption is the same in both views.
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
      <h2 className="font-semibold">
        {t(detail.change_key)}
        {detail.trial ? (
          <span className="ml-2 rounded bg-slate-700 px-1.5 py-0.5 text-xs font-normal">{t("treatment.trial_badge")}</span>
        ) : null}
      </h2>
      <p className="mb-3 text-sm text-slate-400">{t(detail.desc_key)}</p>
      <ViewSwitcher t={t} view={view} onPick={onView} />
      <div className="grid max-w-3xl grid-cols-1 gap-4 md:grid-cols-2">
        <figure>
          <img
            src={links.outline}
            alt={t("region.outline_alt")}
            className="block w-full rounded-lg border border-slate-700"
            draggable="false"
          />
          <figcaption className="mt-2 text-sm">
            <span className="font-medium">{t(detail.region_caption_key)}</span>
            <span className="block text-slate-400">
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
          <figcaption className="mt-2 rounded bg-slate-800 px-2 py-1 text-sm text-white">
            {resultLines.map((line) => (
              <span key={line} className="block">
                {line}
              </span>
            ))}
            {badgeKey ? (
              <span
                data-badge="placeholder"
                className="mt-1 inline-block rounded bg-amber-600 px-1.5 py-0.5 text-xs font-semibold text-slate-950"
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
