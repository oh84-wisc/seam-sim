// Blink timer: swaps the two pictures every 500 ms in the blink comparison mode.
// Plain module with setInterval, no React hook (same idea as frameId in sliderHint.js).

// 지금 돌고 있는 타이머 번호 (0 = 아무것도 돌지 않음).
// 모듈 변수라서 한 번에 타이머는 하나만 돈다.
let intervalId = 0;

// 두 그림을 바꾸는 간격 (1초에 2번, 깜빡임 기준인 1초 3번보다 적다).
export const BLINK_MS = 500;

// 타이머를 시작한다. boxElement 는 번갈아 보기 상자(ref 콜백으로 받은 요소),
// onSwap 은 그림을 한 번 바꾸는 함수다. 이미 돌던 타이머는 먼저 멈춘다.
export function startBlink(boxElement, onSwap) {
  stopBlink();
  if (!boxElement) {
    return;
  }
  intervalId = window.setInterval(function tick() {
    // 스스로 멈추기: 상자가 화면에서 사라졌으면(다른 탭, 다른 시술 등)
    // 멈추는 호출을 누가 빠뜨렸더라도 여기서 타이머를 끈다. 그림은 바꾸지 않는다.
    if (!boxElement.isConnected) {
      stopBlink();
      return;
    }
    onSwap();
  }, BLINK_MS);
}

// 타이머를 멈춘다. 아무것도 돌지 않을 때 불러도 괜찮다.
// 방식, 보기, 시술, 얼굴을 바꾸거나 탭을 떠날 때 부른다.
export function stopBlink() {
  if (intervalId) {
    window.clearInterval(intervalId);
    intervalId = 0;
  }
}
