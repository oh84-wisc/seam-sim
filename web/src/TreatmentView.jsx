// The chosen treatment: the original with the region outline and its wording,
// next to the labelled illustration with a drag slider.
import CompareSlider from "./CompareSlider.jsx";
import { lines } from "./strings.js";

export default function TreatmentView({ strings, t, detail, locked }) {
  const resultLines = lines(strings, detail.label_keys.illustration);
  return (
    <section className="mb-4">
      <h2 className="font-semibold">
        {t(detail.change_key)}
        {detail.trial ? (
          <span className="ml-2 rounded bg-slate-200 px-1.5 py-0.5 text-xs font-normal">{t("treatment.trial_badge")}</span>
        ) : null}
      </h2>
      <p className="mb-3 text-sm text-slate-600">{t(detail.desc_key)}</p>
      <div className="grid max-w-3xl grid-cols-1 gap-4 md:grid-cols-2">
        <figure>
          <img
            src={detail.images.overlay}
            alt={t("region.outline_alt")}
            className="block w-full rounded-lg border border-slate-200"
            draggable="false"
          />
          <figcaption className="mt-2 text-sm">
            <span className="font-medium">{t(detail.region_caption_key)}</span>
            <span className="block text-slate-600">
              {t(detail.region_note_key)}: {t(detail.region_key)}
            </span>
          </figcaption>
        </figure>
        <figure>
          <CompareSlider
            t={t}
            originalSrc={detail.images.original}
            illustrationSrc={detail.images.illustration}
            locked={locked}
          />
          {/* The illustration label stays visible as a caption too (besides the baked strip). */}
          <figcaption className="mt-2 rounded bg-slate-800 px-2 py-1 text-sm text-white">
            {resultLines.map((line) => (
              <span key={line} className="block">
                {line}
              </span>
            ))}
          </figcaption>
        </figure>
      </div>
    </section>
  );
}
