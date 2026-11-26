// The chosen treatment, in one column: heading and description, the view switcher, the comparison
// box (split / overlay / blink, see ComparisonBox.jsx), the illustration label caption, then one
// region line "region.note: <region>". There is no outline picture (ADR 0014).
// Both pictures always come from the SAME view (front or profile), so angles are never mixed.
// A placeholder illustration (detail.placeholder true) also shows the badge label.placeholder next
// to the usual label (label.result); the caption is the same in both views.
// The caption and the badge are safety texts: data-safety-text marks them, their amber style is
// fixed per theme, and they never get motion or opacity classes. They sit OUTSIDE the box, so
// they never blend, fade or swap with the pictures.
// A real face (detail.kind "real", ADR 0017) also has the real-photo label for its original
// (detail.label_keys.original, e.g. label.real_original): it is shown as its own marked line above
// the caption, and the box uses it instead of tab.original, so no text says a real photo is
// AI-generated. The label.result caption is the same for every face.
// Built face (ADR 0015): a ready illustration (detail.state "ready") also shows the auto-checked
// badge (detail.badge_key, label.auto_checked) next to the label caption: a safety text, marked,
// full strength, no motion, outside the box, so it stays the same in every comparison mode.
// A treatment that is still being made has no pictures yet: WaitingView (below) shows the waiting
// state with a rough time instead of the box.
// When a treatment opens (picked in the list or from the chat's offer), the page scrolls down until
// the bottom of this section (box, caption and region line) meets the bottom of the window, so the
// whole face (and the slider hint) can be seen.
import { useState } from "react";
import ComparisonBox from "./ComparisonBox.jsx";
import ViewSwitcher from "./ViewSwitcher.jsx";
import { lines } from "./strings.js";

// 자동 확인 배지 키 (만든 얼굴의 준비된 예시 그림). 백엔드가 badge_key 로 같은 키를 보낸다.
const AUTO_CHECKED_KEY = "label.auto_checked";
// 배지 모양: 안전 문구라서 색은 테마마다 고정, 움직임/흐림 클래스는 절대 붙이지 않는다.
const BADGE_CLASS = "mt-1 inline-block rounded bg-safety-strong px-1.5 py-0.5 text-xs font-semibold text-on-safety-strong";

// 준비된 만든 얼굴 예시 그림이면 자동 확인 배지 키, 아니면 null (샘플 얼굴 화면은 예전과 같다).
function autoCheckedKey(detail) {
  if (detail.state !== "ready" || detail.placeholder) return null;
  return detail.badge_key || AUTO_CHECKED_KEY;
}

export default function TreatmentView({ strings, t, detail, view, views, onView }) {
  const resultLines = lines(strings, detail.label_keys.illustration);
  // 사용자가 고른 보기(정면/측면)의 그림 링크. 얼굴을 처음 열면 정면이다.
  const links = detail.views[view] || detail.views.front;
  // Badge key from the backend (label.placeholder) when this is a placeholder illustration.
  const badgeKey = detail.placeholder ? detail.badge_key || "label.placeholder" : null;
  // 만든 얼굴의 준비된 그림: "자동 확인만 거친 예시 그림" 배지 (세 비교 방식 모두에서 상자 밖에 그대로).
  const autoBadgeKey = autoCheckedKey(detail);
  // 실제 인물 얼굴이면 원본 라벨 키 (원본(실제 사진)). 샘플 얼굴은 null 이라 화면이 예전과 같다.
  const originalKey =
    detail.kind === "real" && detail.label_keys && detail.label_keys.original ? detail.label_keys.original : null;

  // ref 콜백: effect 훅 대신, 이 칸이 화면에 붙는 순간(= 시술을 새로 열 때) 그쪽으로 스크롤한다.
  // 보기(정면/측면)나 비교 방식을 바꿀 때는 이 칸이 그대로 있으므로 스크롤하지 않는다.
  // 함수를 한 번만 만들어 두어야(useState 의 처음 값) 다시 그릴 때마다 스크롤하지 않는다.
  const [scrollHere] = useState(() => (element) => {
    if (element === null || typeof element.scrollIntoView !== "function") return;
    // 움직임 줄이기면 부드러운 스크롤 대신 바로 이동한다.
    const reduced =
      typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    function scrollToBottom() {
      // block "end": 이 칸의 아래 끝을 창의 아래 끝에 맞춘다 (얼굴 전체와 설명이 보이게).
      element.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "end" });
    }
    // 그림이 아직 안 그려졌으면 칸의 높이가 작아서 덜 내려간다.
    // 그래서 첫 그림(원본)이 다 불러와진 뒤에 스크롤한다 (실패해도 한 번은 스크롤한다).
    const firstImage = element.querySelector("img");
    if (!firstImage || (firstImage.complete && firstImage.naturalHeight > 0)) {
      scrollToBottom();
      return;
    }
    firstImage.addEventListener("load", scrollToBottom, { once: true });
    firstImage.addEventListener("error", scrollToBottom, { once: true });
  });

  return (
    <section ref={scrollHere} className="mb-4 scroll-mb-4">
      <h2 className="font-semibold tracking-tight">
        {t(detail.change_key)}
        {detail.trial ? (
          <span className="ml-2 rounded-md border border-line bg-raised px-1.5 py-0.5 text-xs font-normal">{t("treatment.trial_badge")}</span>
        ) : null}
      </h2>
      <p className="mb-3 text-sm text-muted">{t(detail.desc_key)}</p>
      <ViewSwitcher t={t} view={view} views={views} onPick={onView} />
      {/* 상자는 조금 작게(최대 576px): 시술을 고르고 스크롤하면 그림 전체가 한 화면에 들어오게. */}
      <div className="max-w-xl">
        <figure>
          {/* key = view: 보기를 바꾸면 상자를 새로 만든다 (고른 방식은 남고, 위치는 처음 값으로). */}
          <ComparisonBox
            key={view}
            t={t}
            originalSrc={links.original}
            illustrationSrc={links.illustration}
            originalLabelKey={originalKey}
          />
          {/* 실제 사진 라벨: 안전 문구라서 표시(data-safety-text)를 달고, 움직임/흐림 없이 상자 밖에 둔다. */}
          {originalKey ? (
            <p
              data-safety-text
              data-label="real-original"
              className="mt-2 rounded-lg border border-safety-line bg-safety px-3 py-2 text-sm font-medium text-safety-fg"
            >
              {t(originalKey)}
            </p>
          ) : null}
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
                className={BADGE_CLASS}
              >
                {t(badgeKey)}
              </span>
            ) : null}
            {autoBadgeKey ? (
              <span data-badge="auto-checked" data-safety-text className={BADGE_CLASS}>
                {t(autoBadgeKey)}
              </span>
            ) : null}
          </figcaption>
        </figure>
        {/* 부위 한 줄: "이 시술에 대해 사람들이 흔히 문의하는 부위: <부위>" */}
        <p className="mt-2 text-sm text-muted">
          {t(detail.region_note_key)}: {t(detail.region_key)}
        </p>
      </div>
    </section>
  );
}

// 만드는 중인 시술 (만든 얼굴): 그림 대신 기다림 화면. 제목, 설명, "만들고 있어요 / 보통 5분쯤" 과
// (줄이 멈췄으면) 그 이유, 부위 한 줄. 탭이 몇 초마다 다시 물어서 준비되면 TreatmentView 로 바뀐다.
// 움직이는 표시는 motion-safe 일 때만 (움직임 줄이기면 그냥 멈춘 점).
export function WaitingView({ t, detail }) {
  return (
    <section className="mb-4" data-waiting={detail.treatment}>
      <h2 className="font-semibold tracking-tight">{t(detail.change_key)}</h2>
      <p className="mb-3 text-sm text-muted">{t(detail.desc_key)}</p>
      <div className="max-w-xl">
        <div className="flex min-h-40 items-center gap-3 rounded-xl border border-dashed border-line-strong bg-raised p-4" role="status">
          <span aria-hidden="true" className="h-3 w-3 shrink-0 rounded-full bg-accent motion-safe:animate-pulse" />
          <div className="text-sm">
            <p className="font-medium text-fg">{t(detail.wait_key || "builder.wait.making")}</p>
            <p className="mt-1 text-muted">{t(detail.rough_time_key || "builder.wait.rough_time")}</p>
            {detail.paused_key ? <p className="mt-1 text-muted">{t(detail.paused_key)}</p> : null}
          </div>
        </div>
        {/* 부위 한 줄: "이 시술에 대해 사람들이 흔히 문의하는 부위: <부위>" (샘플 얼굴과 같은 말) */}
        <p className="mt-2 text-sm text-muted">
          {t(detail.region_note_key)}: {t(detail.region_key)}
        </p>
      </div>
    </section>
  );
}
