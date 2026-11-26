// Slider hint: every time the split slider shows a newly loaded illustration (opening the
// 나눠 보기 mode, picking a treatment, switching the view), the line glides
// 50 -> 15 -> 85 -> 50 (about 1.5 s, eased) to show that it can be dragged, then stays at 50.
// The owner asked on 2026-11-26 for the hint every time, not only once per page load.
// Plain module with setTimeout and requestAnimationFrame: no React hook.

// The waiting timer before the glide starts (0 = none), and the running animation frame id (0 = none).
let delayId = 0;
let frameId = 0;

// The path: each leg goes from one stop to the next. 3 legs x 500 ms = 1.5 s.
const STOPS = [50, 15, 85, 50];
const LEG_MS = 500;
// 시술을 고르면 화면이 상자 쪽으로 스크롤된다. 스크롤이 끝난 뒤 힌트가 보이도록 잠깐 기다린다.
const DELAY_MS = 600;

// Ease-in-out: slow start, slow end, so each turn feels smooth.
function easeInOut(x) {
  return x < 0.5 ? 2 * x * x : 1 - Math.pow(-2 * x + 2, 2) / 2;
}

// Start the hint. setPos moves the slider line (the slider's own position state).
// Does nothing when the slider is locked, or when the system asks for reduced motion right now.
// A hint that is still running (from the previous slider) is stopped first.
export function startHint(setPos, isLocked) {
  cancelHint();
  if (isLocked) {
    return;
  }
  if (typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    return;
  }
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

  // 잠깐 기다렸다가 움직이기 시작한다.
  delayId = window.setTimeout(() => {
    delayId = 0;
    frameId = window.requestAnimationFrame(step);
  }, DELAY_MS);
}

// Stop the hint at once (also a hint that is still waiting to start). Called on any pointer-down
// or keyboard/range input on the slider, before the user's value is applied: the hint must never
// fight the user's hand, so the position stays where the user puts it.
export function cancelHint() {
  if (delayId) {
    window.clearTimeout(delayId);
    delayId = 0;
  }
  if (frameId) {
    window.cancelAnimationFrame(frameId);
    frameId = 0;
  }
}
