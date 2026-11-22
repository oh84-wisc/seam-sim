// One offer from the agent with yes / no buttons.
// Props: t, offer = { id, kind, data }, answer ("yes" | "no" | "done" | undefined), disabled, onAnswer(offer, answer).
// The text comes only from fixed string keys. The offer's data is never shown as text
// (for an illustration only the treatment id is used, to look up the treatment name).

// Offer kind -> its question key.
const OFFER_KEYS = {
  illustration: "offer.illustration",
  handoff: "offer.handoff",
  consult_notes: "offer.consult_notes",
};

export default function OfferButtons({ t, offer, answer, disabled, onAnswer }) {
  const key = OFFER_KEYS[offer.kind];
  if (!key) {
    return null;
  }
  let question;
  if (offer.kind === "illustration") {
    // Treatment name from the strings file (treatment.<id>.name).
    const treatment = offer.data && typeof offer.data.treatment === "string" ? offer.data.treatment : "";
    const nameKey = "treatment." + treatment + ".name";
    const name = t(nameKey);
    // t() gives back the key itself when the strings file has no such key.
    // An unknown treatment is not shown at all, so a raw key never reaches the screen.
    if (!treatment || name === nameKey) {
      return null;
    }
    question = t(key, { treatment: name });
  } else {
    question = t(key);
  }
  const answered = !!answer;
  return (
    <div className="max-w-[85%] rounded-lg border border-slate-600 bg-slate-800 p-3 text-sm">
      <p className="mb-2 leading-relaxed">{question}</p>
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          disabled={disabled || answered}
          aria-pressed={answer === "yes"}
          className={
            "rounded px-4 py-1.5 font-semibold disabled:opacity-50 " +
            (answer === "yes" ? "bg-sky-300 text-slate-900" : "bg-slate-100 text-slate-900")
          }
          onClick={() => onAnswer(offer, "yes")}
        >
          {t("offer.yes")}
        </button>
        <button
          type="button"
          disabled={disabled || answered}
          aria-pressed={answer === "no"}
          className={
            "rounded border px-4 py-1.5 disabled:opacity-50 " +
            (answer === "no" ? "border-sky-300 text-sky-200" : "border-slate-500")
          }
          onClick={() => onAnswer(offer, "no")}
        >
          {t("offer.no")}
        </button>
      </div>
    </div>
  );
}
