// Camera for the upload placeholder (ADR 0017): one live camera stream at a time.
// Plain module, no React hook (same idea as blinkTimer.js). start / stop are called only from
// event handlers: the camera button, the capture button, the panel's close handler and the
// simulator tab's leave handler. The frame never leaves this page except as the body of
// POST /api/sim/photo-check (see api.js photoCheck); nothing is stored.

// 지금 켜져 있는 카메라 스트림과 그것을 보여 주는 video 요소 (없으면 null).
// 모듈 변수라서 카메라는 한 번에 하나만 켜진다.
let stream = null;
let video = null;
// stop() 을 부를 때마다 1씩 는다. 권한을 기다리는 사이에 꺼졌는지 알아보는 번호표다.
let ticket = 0;

// 이 브라우저에서 카메라를 쓸 수 있는지 (localhost 는 보안 출처라 보통 쓸 수 있다).
export function cameraSupported() {
  return !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
}

// 카메라를 켜서 videoEl 에 보여 준다. 이미 켜진 카메라는 먼저 끈다.
// 성공하면 true, 권한 거절이나 카메라 없음이면 false (오류를 밖으로 던지지 않는다).
export async function start(videoEl) {
  stop();
  if (!videoEl || !cameraSupported()) {
    return false;
  }
  const mine = ticket;
  let got = null;
  try {
    // 소리는 받지 않는다. 앞 카메라(셀카 쪽)를 먼저 고른다.
    got = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "user" }, audio: false });
  } catch {
    return false;
  }
  // 권한을 기다리는 사이에 stop() 이 불렸으면 (닫기, 탭 떠나기, 다른 칸의 카메라)
  // 방금 받은 스트림을 바로 끄고 켜지 않는다. 카메라가 몰래 켜진 채 남지 않게 한다.
  if (mine !== ticket) {
    for (const track of got.getTracks()) {
      track.stop();
    }
    return false;
  }
  stream = got;
  video = videoEl;
  videoEl.srcObject = got;
  try {
    await videoEl.play();
  } catch {
    // 자동 재생이 막혀도 스트림은 붙어 있다 (muted + playsInline 이라 보통 막히지 않는다).
  }
  return true;
}

// 카메라가 지금 켜져 있는지.
export function isOn() {
  return stream !== null;
}

// 지금 보이는 장면 한 장을 JPEG Blob 으로 찍는다 (캔버스에 그려서 다시 만든다).
// 카메라가 꺼져 있거나 아직 화면이 없으면 null. 찍은 뒤 카메라는 부르는 쪽이 stop() 으로 끈다.
export async function captureFrame() {
  if (!stream || !video || !video.videoWidth || !video.videoHeight) {
    return null;
  }
  const canvas = document.createElement("canvas");
  canvas.width = video.videoWidth;
  canvas.height = video.videoHeight;
  canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
  return await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.92));
}

// 카메라를 끈다: 모든 트랙을 멈추고 video 에서 떼어 낸다. 꺼져 있을 때 불러도 괜찮다.
export function stop() {
  ticket++;
  if (stream) {
    for (const track of stream.getTracks()) {
      track.stop();
    }
  }
  if (video) {
    video.srcObject = null;
  }
  stream = null;
  video = null;
}
