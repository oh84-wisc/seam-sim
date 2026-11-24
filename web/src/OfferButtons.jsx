// One offer from the agent with yes / no buttons.
// Props: t, offer = { id, kind, data }, answer ("yes" | "no" | "done" | undefined), disabled, onAnswer(offer, answer).
// The text comes only from fixed string keys. The offer's data is never shown as text
// (for an illustration only the treatment id is used, to look up the treatment name).
import { primaryButton, secondaryButton } from "./LoginPage.jsx";

// The chosen answer stays marked in teal after the buttons are disabled.
const chosenButton =
  "inline-flex items-center justify-center rounded-lg border border-accent bg-accent-soft px-4 py-2 text-sm " +
  "font-semibold text-accent-soft-fg ring-2 ring-accent/40 disabled:cursor-not-allowed";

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
    <div className="max-w-[85%] rounded-2xl border border-line bg-surface p-4 text-sm shadow-card">
      <p className="mb-3 leading-relaxed">{question}</p>
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          disabled={disabled || answered}
          aria-pressed={answer === "yes"}
          className={answer === "yes" ? chosenButton : primaryButton}
          onClick={() => onAnswer(offer, "yes")}
        >
          {t("offer.yes")}
        </button>
        <button
          type="button"
          disabled={disabled || answered}
          aria-pressed={answer === "no"}
          className={answer === "no" ? chosenButton : secondaryButton}
          onClick={() => onAnswer(offer, "no")}
        >
          {t("offer.no")}
        </button>
      </div>
    </div>
  );
}
