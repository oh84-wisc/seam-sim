// Chosen comparison mode (split / overlay / blink), kept for the whole page load.
// Plain module, no React hook (same idea as hintPlayed in sliderHint.js).

// 지금 고른 비교 방식. 컴포넌트 안 state 가 아니라 모듈 변수라서
// 보기(정면/측면), 시술, 얼굴을 바꿔 컴포넌트가 새로 만들어져도 그대로 남는다.
// 페이지를 새로 고치면 처음 값인 "split"(나눠 보기)으로 돌아간다.
let chosenMode = "split";

export const MODES = ["split", "overlay", "blink"];

// 지금 고른 비교 방식을 돌려준다.
export function getMode() {
  return chosenMode;
}

// 비교 방식을 바꾼다. 모르는 이름은 무시한다.
export function setMode(name) {
  if (MODES.includes(name)) {
    chosenMode = name;
  }
}
