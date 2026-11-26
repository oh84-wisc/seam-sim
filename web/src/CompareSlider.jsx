// Drag slider: the original sits underneath, the illustration on top is cut at the slider position.
// Left of the line = illustration, right of the line = original, so dragging the line to the right
// shows more of the illustration (0 = only the original, 100 = only the illustration).
// While the illustration has not loaded yet, a shimmer placeholder covers the image area
// (a still loading label under reduced motion); it is removed from the page once the image loads.
// Every illustration load starts the slider hint (see sliderHint.js).
import { useState } from "react";
import { startHint, cancelHint } from "./sliderHint.js";

// Keys that change a range input's value.
const SLIDER_KEYS = ["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End", "PageUp", "PageDown"];

export default function CompareSlider({ t, originalSrc, illustrationSrc, locked }) {
  const [pos, setPos] = useState(50);
  // false until the illustration image fires its load event.
  const [loaded, setLoaded] = useState(false);

  // Move the line to where the pointer is (only while a button is pressed).
  function moveTo(e) {
    if (locked) {
      return;
    }
    const box = e.currentTarget.getBoundingClientRect();
    const pct = ((e.clientX - box.left) / box.width) * 100;
    setPos(Math.max(0, Math.min(100, Math.round(pct))));
  }

  // The illustration is ready: drop the shimmer and play the hint (every time a new slider loads).
  function onIllustrationLoad() {
    setLoaded(true);
    startHint(setPos, locked);
  }

  // The illustration failed: still drop the shimmer, so no endless animation stays on the page.
  // No hint here (there is nothing to compare).
  function onIllustrationError() {
    setLoaded(true);
  }

  // Only keys that move the range input stop the hint (Tab only moves focus, so the hint goes on).
  function onSliderKey(e) {
    if (SLIDER_KEYS.includes(e.key)) {
      cancelHint();
    }
  }

  return (
    <div>
      <div
        className={
          "relative w-full touch-none select-none overflow-hidden rounded-xl border border-line bg-raised shadow-card " +
          (loaded ? "" : "min-h-64")
        }
        onPointerDown={(e) => {
          // The user grabs the slider: stop the hint first, then use the user's position.
          cancelHint();
          if (locked) return;
          e.currentTarget.setPointerCapture(e.pointerId);
          moveTo(e);
        }}
        onPointerMove={(e) => {
          if (e.buttons === 1) moveTo(e);
        }}
      >
        <img src={originalSrc} alt={t("tab.original")} className="block w-full" draggable="false" />
        <img
          src={illustrationSrc}
          alt={t("tab.illustration")}
          className="absolute inset-0 block h-full w-full"
          // Keep only the part left of the line: a bigger value shows more illustration.
          style={{ clipPath: "inset(0 " + (100 - pos) + "% 0 0)" }}
          draggable="false"
          onLoad={onIllustrationLoad}
          onError={onIllustrationError}
        />
        {/* The slider line uses the teal accent. */}
        <div className="pointer-events-none absolute inset-y-0 w-0.5 bg-accent" style={{ left: pos + "%" }} />
        {loaded ? null : <LoadingCover t={t} />}
      </div>
      {/* 막대와 글은 상자 가운데에 맞춘다. */}
      <label className="mt-2 block text-center text-sm">
        <span className="font-medium">{t("tab.slider")}</span>
        <input
          type="range"
          min="0"
          max="100"
          value={Math.round(pos)}
          disabled={locked}
          // Any keyboard or range input stops the hint before the user's value is applied.
          onKeyDown={onSliderKey}
          onInput={cancelHint}
          onChange={(e) => {
            cancelHint();
            setPos(Number(e.target.value));
          }}
          // 짧은 막대: 트랙패드로 끝에서 끝까지 밀기 쉽도록 너비를 줄인다 (그림 상자는 그대로).
          className="mx-auto mt-1 block w-full max-w-xs accent-accent disabled:cursor-not-allowed disabled:opacity-40"
        />
      </label>
      <p className="text-center text-xs text-muted">{t("tab.slider_hint")}</p>
      {/* 양 끝 이름도 짧은 막대의 끝에 맞춘다. */}
      <div className="mx-auto mt-1 flex max-w-xs justify-between text-xs text-muted">
        <span>{t("tab.original")}</span>
        <span>{t("tab.illustration")}</span>
      </div>
    </div>
  );
}

// The placeholder over the image area while the illustration loads.
// Normal motion: a moving light band (shimmer). Reduced motion: the band is hidden and the
// still loading label shows instead. Exported so the tab can show the same cover while it
// still downloads the images; there withLabel is false, because the loading line above the
// box already says it (so screen readers hear it only once).
export function LoadingCover({ t, withLabel = true }) {
  return (
    <div className="absolute inset-0 bg-raised" role={withLabel ? "status" : undefined} aria-hidden={withLabel ? undefined : "true"}>
      <div
        aria-hidden="true"
        className="absolute inset-0 hidden bg-linear-to-r from-raised via-line to-raised bg-size-[200%_100%] motion-safe:block motion-safe:animate-shimmer"
      />
      {withLabel ? (
        <p className="absolute inset-x-0 top-1/2 -translate-y-1/2 text-center text-sm text-muted motion-safe:sr-only">
          {t("tab.loading")}
        </p>
      ) : null}
    </div>
  );
}
