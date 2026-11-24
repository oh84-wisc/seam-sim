// One-time slider hint: after the first illustration loads, the compare-slider line glides
// 50 -> 30 -> 70 -> 50 (about 1.5 s, eased) to show that it can be dragged, then stays at 50.
// Plain module with requestAnimationFrame: no React hook.

// Module-level flag, not component state: the slider is created again for every view and every
// treatment (it has key={view}), so state inside it would reset and the hint would replay.
// A module variable lives until the page is reloaded, so the hint plays once per page load.
let hintPlayed = false;
// The running animation frame id (0 = no hint running).
let frameId = 0;

// The path: each leg goes from one stop to the next. 3 legs x 500 ms = 1.5 s.
const STOPS = [50, 30, 70, 50];
const LEG_MS = 500;

// Ease-in-out: slow start, slow end, so each turn feels smooth.
function easeInOut(x) {
  return x < 0.5 ? 2 * x * x : 1 - Math.pow(-2 * x + 2, 2) / 2;
}

// Start the hint. setPos moves the slider line (the slider's own position state).
// Does nothing when it already played this page load, when the slider is locked, or when
// the system asks for reduced motion right now.
export function startHint(setPos, isLocked) {
  if (hintPlayed || isLocked) {
    return;
  }
  if (typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    return;
  }
  // Set the flag at the start: even a hint that the user stops halfway never comes back.
  hintPlayed = true;
  const total = LEG_MS * (STOPS.length - 1);
  let startTime = null;

  function step(now) {
    if (startTime === null) {
      startTime = now;
    }
    const elapsed = now - startTime;
    if (elapsed >= total) {
      // End exactly at 50.
      frameId = 0;
      setPos(STOPS[STOPS.length - 1]);
      return;
    }
    const leg = Math.floor(elapsed / LEG_MS);
    const part = easeInOut((elapsed - leg * LEG_MS) / LEG_MS);
    const from = STOPS[leg];
    const to = STOPS[leg + 1];
    setPos(from + (to - from) * part);
    frameId = window.requestAnimationFrame(step);
  }

  frameId = window.requestAnimationFrame(step);
}

// Stop the hint at once. Called on any pointer-down or keyboard/range input on the slider,
// before the user's value is applied: the hint must never fight the user's hand, so the
// position stays where the user puts it.
export function cancelHint() {
  if (frameId) {
    window.cancelAnimationFrame(frameId);
    frameId = 0;
  }
}
