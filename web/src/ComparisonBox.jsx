// Comparison box: three comparison-mode tabs (split / overlay / blink) above one box.
// Split is the existing drag slider (CompareSlider), overlay blends the illustration over the
// original, blink swaps the two pictures. All visible text comes from the strings file (compare.*).
// The label caption and the placeholder badge are NOT drawn here: the treatment view puts them
// under this box, so they never blend, fade or swap.
// originalLabelKey (a real face only): the original's name in the box (the slider end label and the
// image alt texts) comes from this key instead of tab.original, which says "AI-generated face".
import { useRef, useState } from "react";
import CompareSlider, { LoadingCover } from "./CompareSlider.jsx";
import { MODES, getMode, setMode } from "./comparisonMode.js";
import { startBlink, stopBlink } from "./blinkTimer.js";
import { cancelHint } from "./sliderHint.js";

const MODE_KEYS = { split: "compare.split", overlay: "compare.overlay", blink: "compare.blink" };

// The same box look as the split slider, so every mode has the same box size
// (the original image with block w-full sets the height in every mode).
const BOX_CLASS = "relative w-full select-none overflow-hidden rounded-xl border border-line bg-raised shadow-card";

// 원본 그림이 아직 안 왔을 때: 나눠 보기와 같은 최소 높이를 주어 상자가 0 높이로 접히지 않게 한다.
function boxClass(loaded) {
  return BOX_CLASS + (loaded ? "" : " min-h-64");
}

// 시스템이 "움직임 줄이기"를 원하는지 지금 확인한다 (슬라이더 힌트와 같은 방법).
// 번갈아 보기가 시작될 때 한 번만 본다.
function prefersReducedMotion() {
  return typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

export default function ComparisonBox({ t: baseT, originalSrc, illustrationSrc, locked, originalLabelKey }) {
  // 실제 인물 얼굴이면 "원본(AI 생성 얼굴)" 대신 그 얼굴의 원본 라벨 키를 쓴다.
  // 그래서 아래의 세 방식(나눠 보기 슬라이더 포함)이 모두 같은 원본 이름을 보인다.
  const t = originalLabelKey
    ? (key, vars) => baseT(key === "tab.original" ? originalLabelKey : key, vars)
    : baseT;
  // 처음 값은 모듈 변수에서 가져온다: 보기나 시술이 바뀌어 새로 만들어져도 고른 방식이 남는다.
  const [mode, setModeState] = useState(getMode);

  // 탭을 누르면: 번갈아 보기 타이머와 슬라이더 힌트를 먼저 멈추고, 모듈 변수와 화면 상태를 같이 바꾼다.
  function pick(name) {
    // 이미 고른 방식이면 아무것도 하지 않는다 — 깜빡임이 멈추지 않게.
    if (name === mode) return;
    stopBlink();
    cancelHint();
    setMode(name);
    setModeState(name);
  }

  let body;
  if (mode === "overlay") {
    body = <OverlayBody t={t} originalSrc={originalSrc} illustrationSrc={illustrationSrc} locked={locked} />;
  } else if (mode === "blink") {
    // key 에 locked 를 넣어서, 잠금이 바뀌면 새로 만들어지게 한다
    // (잠겨 있으면 타이머를 시작하지 않고, 풀리면 원본부터 다시 시작한다).
    body = (
      <BlinkBody
        key={locked ? "locked" : "open"}
        t={t}
        originalSrc={originalSrc}
        illustrationSrc={illustrationSrc}
        locked={locked}
      />
    );
  } else {
    // Split: the drag slider (line at 50, drag, range input, shimmer, hint each time it opens).
    // Only this body starts the slider hint, so no hint plays in the other modes.
    body = <CompareSlider t={t} originalSrc={originalSrc} illustrationSrc={illustrationSrc} locked={locked} />;
  }

  return (
    <div>
      <div role="group" aria-label={t("compare.group")} className="mb-3 flex flex-wrap gap-2">
        {MODES.map((name) => {
          const pressed = name === mode;
          return (
            <button
              key={name}
              type="button"
              disabled={locked}
              aria-pressed={pressed}
              onClick={() => pick(name)}
              className={
                "min-w-20 rounded-lg border px-4 py-1.5 text-sm shadow-sm disabled:cursor-not-allowed disabled:opacity-40 " +
                (pressed
                  ? "border-accent bg-accent font-semibold text-on-accent"
                  : "border-line-strong bg-surface text-fg hover:bg-raised")
              }
            >
              {t(MODE_KEYS[name])}
            </button>
          );
        })}
      </div>
      {body}
    </div>
  );
}

// Overlay: the original underneath, the illustration on top. The range input sets only the
// illustration's opacity (0 = only the original, 100 = only the illustration). No number is shown.
function OverlayBody({ t, originalSrc, illustrationSrc, locked }) {
  // 겹쳐 보기는 언제나 0(원본만 보임)에서 시작한다.
  const [blend, setBlend] = useState(0);
  // 원본 그림이 도착했는지 (도착 전에는 로딩 표시를 덮는다). 실패해도 표시는 치운다.
  const [loaded, setLoaded] = useState(false);

  return (
    <div>
      <div className={boxClass(loaded)}>
        <img
          src={originalSrc}
          alt={t("tab.original")}
          className="block w-full"
          draggable="false"
          onLoad={() => setLoaded(true)}
          onError={() => setLoaded(true)}
        />
        <img
          src={illustrationSrc}
          alt={t("tab.illustration")}
          className="absolute inset-0 block h-full w-full"
          // 상자 안의 예시 그림만 투명도가 바뀐다 (상자 밖의 글은 그대로).
          style={{ opacity: blend / 100 }}
          draggable="false"
        />
        {loaded ? null : <LoadingCover t={t} />}
      </div>
      {/* 막대와 글은 상자 가운데에 맞춘다 (나눠 보기와 같게). */}
      <label className="mt-2 block text-center text-sm">
        <span className="font-medium">{t("compare.overlay_slider")}</span>
        <input
          type="range"
          min="0"
          max="100"
          value={blend}
          disabled={locked}
          onChange={(e) => setBlend(Number(e.target.value))}
          // 짧은 막대: 나눠 보기와 같은 너비 (트랙패드로 밀기 쉽게).
          className="mx-auto mt-1 block w-full max-w-xs accent-accent disabled:cursor-not-allowed disabled:opacity-40"
        />
      </label>
      <div className="mx-auto mt-1 flex max-w-xs justify-between text-xs text-muted">
        <span>{t("compare.overlay_from")}</span>
        <span>{t("compare.overlay_to")}</span>
      </div>
      <p className="mt-1 text-center text-xs text-muted">{t("compare.overlay_note")}</p>
    </div>
  );
}

// Blink: both pictures stacked in the same place, only the inactive one hidden (so no reload
// flicker). Starts on the original. Normal motion: swaps every 500 ms with a pause / play-again
// toggle. Reduced motion: starts paused with a swap button (one swap per press).
function BlinkBody({ t, originalSrc, illustrationSrc, locked }) {
  // 움직임 줄이기는 이 방식이 시작될 때 한 번 확인한다.
  const [reduced] = useState(prefersReducedMotion);
  // false = 원본이 보임, true = 예시 그림이 보임. 언제나 원본에서 시작한다.
  const [showIllustration, setShowIllustration] = useState(false);
  // 원본 그림이 도착했는지 (도착 전에는 로딩 표시를 덮는다). 실패해도 표시는 치운다.
  const [loaded, setLoaded] = useState(false);
  // 타이머가 도는 중인지 (움직임 줄이기거나 잠겨 있으면 처음부터 멈춤).
  const [running, setRunning] = useState(!reduced && !locked);
  const boxRef = useRef(null);

  // 그림을 한 번 바꾼다.
  function swapOnce() {
    setShowIllustration((shown) => !shown);
  }

  // ref 콜백: effect 훅 대신, 상자가 화면에 붙는 순간 타이머를 시작한다.
  // 함수를 한 번만 만들어 두어야(useState 의 처음 값) 다시 그릴 때마다 타이머가 새로 시작되지 않는다.
  // 상자가 떨어지면(null) 타이머를 멈춘다. 잠겨 있거나 움직임 줄이기면 시작하지 않는다.
  const [attachBox] = useState(() => (element) => {
    boxRef.current = element;
    if (element === null) {
      stopBlink();
      return;
    }
    if (!reduced && !locked) {
      startBlink(element, swapOnce);
    }
  });

  // 멈추기 / 다시 보기 버튼.
  function toggleRunning() {
    if (locked) return;
    if (running) {
      stopBlink();
      setRunning(false);
    } else if (boxRef.current) {
      startBlink(boxRef.current, swapOnce);
      setRunning(true);
    }
  }

  return (
    <div>
      <div ref={attachBox} className={boxClass(loaded)}>
        <img
          src={originalSrc}
          alt={t("tab.original")}
          className="block w-full"
          // 상자 안의 두 그림만 보이기/숨기기가 바뀐다.
          style={{ visibility: showIllustration ? "hidden" : "visible" }}
          draggable="false"
          onLoad={() => setLoaded(true)}
          onError={() => setLoaded(true)}
        />
        <img
          src={illustrationSrc}
          alt={t("tab.illustration")}
          className="absolute inset-0 block h-full w-full"
          style={{ visibility: showIllustration ? "visible" : "hidden" }}
          draggable="false"
        />
        {loaded ? null : <LoadingCover t={t} />}
      </div>
      <div className="mt-2 flex gap-2">
        {reduced ? (
          <button
            type="button"
            disabled={locked}
            onClick={swapOnce}
            className="rounded-lg border border-line-strong bg-surface px-4 py-1.5 text-sm text-fg shadow-sm hover:bg-raised disabled:cursor-not-allowed disabled:opacity-40"
          >
            {t("compare.swap")}
          </button>
        ) : (
          <button
            type="button"
            disabled={locked}
            onClick={toggleRunning}
            className="rounded-lg border border-line-strong bg-surface px-4 py-1.5 text-sm text-fg shadow-sm hover:bg-raised disabled:cursor-not-allowed disabled:opacity-40"
          >
            {running ? t("compare.pause") : t("compare.resume")}
          </button>
        )}
      </div>
    </div>
  );
}
