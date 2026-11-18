// Drag slider: the original sits underneath, the illustration on top is cut at the slider position.
// Left of the line = original, right of the line = illustration.
import { useState } from "react";

export default function CompareSlider({ t, originalSrc, illustrationSrc, locked }) {
  const [pos, setPos] = useState(50);

  // Move the line to where the pointer is (only while a button is pressed).
  function moveTo(e) {
    if (locked) {
      return;
    }
    const box = e.currentTarget.getBoundingClientRect();
    const pct = ((e.clientX - box.left) / box.width) * 100;
    setPos(Math.max(0, Math.min(100, Math.round(pct))));
  }

  return (
    <div>
      <div
        className="relative w-full touch-none select-none overflow-hidden rounded-lg border border-slate-700 bg-slate-900"
        onPointerDown={(e) => {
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
          style={{ clipPath: "inset(0 0 0 " + pos + "%)" }}
          draggable="false"
        />
        <div className="pointer-events-none absolute inset-y-0 w-0.5 bg-sky-500" style={{ left: pos + "%" }} />
      </div>
      <label className="mt-2 block text-sm">
        <span className="font-medium">{t("tab.slider")}</span>
        <input
          type="range"
          min="0"
          max="100"
          value={pos}
          disabled={locked}
          onChange={(e) => setPos(Number(e.target.value))}
          className="mt-1 block w-full disabled:opacity-40"
        />
      </label>
      <p className="text-xs text-slate-400">{t("tab.slider_hint")}</p>
      <div className="mt-1 flex justify-between text-xs text-slate-400">
        <span>{t("tab.original")}</span>
        <span>{t("tab.illustration")}</span>
      </div>
    </div>
  );
}
