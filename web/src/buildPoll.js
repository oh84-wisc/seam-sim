// Build-status poll timer: asks for the face builder's build status about once a second while a
// build runs. Plain module with setTimeout, no React hook (same idea as blinkTimer.js).
// Only one poll runs at a time. The next ask is planned only after the previous answer came back,
// so asks never pile up. stopBuildPoll() is called when the builder closes, when the simulator tab
// is left, and when the safety path switches on; the timer also stops by itself once its element
// (the builder view) is gone from the page.

// 지금 기다리는 타이머 번호 (0 = 없음).
let timeoutId = 0;
// 돌기 번호: 멈추거나 새로 시작할 때마다 1 씩 늘린다. 늦게 온 답이 멈춘 타이머를 다시 켜지 못하게 한다.
let runId = 0;

// 상태를 묻는 간격 (1초).
export const POLL_MS = 1000;
// 두 번째부터의 가장 짧은 간격 (실수로 0 을 넘겨도 요청이 쏟아지지 않게).
export const MIN_MS = 250;

// 타이머를 시작한다. element 는 빌더 화면 요소 (ref 로 받은 것), onPoll 은 상태를 한 번 묻는 함수다.
// onPoll 이 false 를 돌려주면 (빌드가 끝남, 안전 경로 등) 타이머가 멈춘다. 그 밖에는 계속 묻는다.
// firstMs: 첫 번째 물음까지 기다리는 시간 (기본 ms). 0 이면 첫 번째만 바로 묻고, 그 뒤는 언제나 ms 간격이다.
// 이미 돌던 타이머는 먼저 멈춘다.
export function startBuildPoll(element, onPoll, ms = POLL_MS, firstMs = ms) {
  stopBuildPoll();
  if (!element) {
    return;
  }
  const myRun = runId;

  async function tick() {
    timeoutId = 0;
    if (myRun !== runId) return;
    // 스스로 멈추기: 빌더 화면이 사라졌으면 (다른 탭, 로그아웃 등) 묻지 않고 끝낸다.
    if (!element.isConnected) {
      stopBuildPoll();
      return;
    }
    let again = true;
    try {
      again = (await onPoll()) !== false;
    } catch {
      again = true; // 한 번 실패해도 다음 번에 다시 묻는다
    }
    // 답을 기다리는 동안 멈췄으면 (닫기, 탭 떠나기, 안전 경로) 다시 켜지 않는다.
    if (myRun !== runId) return;
    if (!again) {
      stopBuildPoll();
      return;
    }
    // 두 번째부터는 언제나 보통 간격 (0 이 와도 너무 자주 묻지 않게 최소 간격을 지킨다).
    timeoutId = window.setTimeout(tick, Math.max(ms, MIN_MS));
  }

  timeoutId = window.setTimeout(tick, Math.max(0, firstMs));
}

// 타이머를 멈춘다. 아무것도 돌지 않을 때 불러도 괜찮다.
export function stopBuildPoll() {
  runId++;
  if (timeoutId) {
    window.clearTimeout(timeoutId);
    timeoutId = 0;
  }
}

// 지금 타이머가 기다리는 중인지 (화면 검사용).
export function isBuildPolling() {
  return timeoutId !== 0;
}
