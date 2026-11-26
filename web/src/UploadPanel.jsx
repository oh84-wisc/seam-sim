// Upload placeholder panel (ADR 0017 "Upload placeholder": shown, not built).
// A modal dialog with the intro line and two slots, front (required) and profile (optional).
// Each slot takes one PNG/JPEG file or one camera frame, sends it to POST /api/sim/photo-check
// and shows the answer: the retake hint or the pass line. No illustration, no next step.
// The photo is held only in this component's state and dropped when the panel closes; it is never
// saved (no browser storage) and never sent anywhere else.
// Camera start / stop happen only in event handlers (camera button, capture, close); the simulator
// tab also stops the camera when it leaves (its leave handler). No effect hook.
// Keyboard: the native modal dialog moves focus in on open, keeps Tab inside, and Escape closes
// (the cancel event goes to the same close handler, which also stops the camera).
import { useRef, useState } from "react";
import { flushSync } from "react-dom";
import * as camera from "./camera.js";
import { photoCheck } from "./api.js";

// 두 칸: 정면(필수), 측면(선택). 순서도 이대로 보인다.
const SLOTS = [
  { view: "front", labelKey: "upload.slot.front" },
  { view: "profile", labelKey: "upload.slot.profile" },
];

// 다시 그릴 때 사진의 긴 변 끝 (이보다 크면 줄인다). 검사는 어차피 작게 줄여서 본다.
const MAX_SIDE = 4096;
const TITLE_ID = "upload-panel-title";
const INTRO_ID = "upload-panel-intro";

const buttonClass =
  "rounded-lg border border-line-strong bg-raised px-3 py-1.5 text-sm text-fg hover:border-accent disabled:cursor-not-allowed disabled:opacity-50";
const primaryClass =
  "rounded-lg bg-accent px-3 py-1.5 text-sm font-medium text-on-accent hover:bg-accent-hover";

// 대화 상자가 화면에 붙는 순간 한 번 모달로 연다 (모듈 함수라서 다시 그려도 다시 불리지 않는다).
function openModal(node) {
  if (node && !node.open) {
    node.showModal();
  }
}

// 붙는 순간 한 번 초점을 받는다 (카메라를 켰을 때 "이 장면 찍기" 버튼).
function focusOnMount(node) {
  if (node) {
    node.focus();
  }
}

// 통과 문장. minutes 가 숫자면 {minutes} 를 채운다.
// minutes 가 없으면 (설정에 아직 없음) "(약 {minutes}분)" 같은 괄호 부분을 통째로 빼서
// "{minutes}" 나 "null" 글자가 보이지 않게 한다. 새 문구는 쓰지 않는다.
export function passLine(t, minutes) {
  if (typeof minutes === "number" && isFinite(minutes)) {
    return t("upload.pass", { minutes });
  }
  const raw = t("upload.pass");
  return raw
    .replace(/\s*[(（][^()（）]*\{minutes\}[^()（）]*[)）]/g, "")
    .split("{minutes}")
    .join("");
}

// 고른 파일을 캔버스에 다시 그려 JPEG Blob 으로 만든다.
// - 휴대폰의 여러 장 JPEG(MPO), EXIF 정보가 사라지고 백엔드가 받는 보통 JPEG 가 된다.
// - 브라우저가 EXIF 방향대로 돌려서 그리므로 사진 방향은 그대로다.
// - PNG/JPEG 가 아니거나 그림을 풀 수 없으면 null.
async function reencodeFile(file) {
  if (!file || (file.type !== "image/png" && file.type !== "image/jpeg")) {
    return null;
  }
  let bitmap = null;
  try {
    bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
  } catch {
    return null;
  }
  const scale = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(bitmap.width * scale));
  canvas.height = Math.max(1, Math.round(bitmap.height * scale));
  const ctx = canvas.getContext("2d");
  // 투명한 PNG 는 흰 바탕 위에 그린다 (JPEG 에는 투명이 없다).
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();
  return await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.92));
}

export default function UploadPanel({ t, onClose, onSafetyPath }) {
  // 칸마다 지금 들고 있는 사진 (Blob). 이 컴포넌트 상태에만 있고, 닫으면 버린다.
  const [photos, setPhotos] = useState({});
  // 칸마다 결과: { state: "checking" | "pass" | "retake" | "error", key, minutes }
  const [results, setResults] = useState({});
  // 카메라가 지금 어느 칸을 위해 켜져 있는지 ("front" / "profile" / null).
  const [cameraView, setCameraView] = useState(null);
  // 카메라를 켤 수 없었으면 true (카메라 버튼만 잠그고, 파일 고르기는 그대로 쓴다).
  const [cameraBroken, setCameraBroken] = useState(!camera.cameraSupported());
  // 카메라 화면을 보여 주는 video 요소 (하나를 두 칸이 같이 쓴다).
  const videoRef = useRef(null);
  // 칸마다 마지막 검사 번호: 늦게 온 예전 답은 버린다.
  const tickets = useRef({ front: 0, profile: 0 });
  // 닫힌 뒤에 온 답은 무시한다.
  const closed = useRef(false);

  // 닫기 (닫기 버튼, Escape): 카메라를 끄고, 들고 있던 사진을 버리고, 부모에게 알린다.
  function close() {
    closed.current = true;
    camera.stop();
    setCameraView(null);
    setPhotos({});
    setResults({});
    onClose();
  }

  // Escape 는 브라우저가 대화 상자를 바로 닫는 대신 같은 닫기 처리를 거치게 한다.
  function onCancel(e) {
    e.preventDefault();
    close();
  }

  // 사진 한 장을 검사 받는다. 결과는 그 칸에만 보인다.
  async function runCheck(view, blob) {
    const ticket = ++tickets.current[view];
    setPhotos((p) => ({ ...p, [view]: blob }));
    setResults((r) => ({ ...r, [view]: { state: "checking" } }));
    const res = await photoCheck(view, blob);
    if (closed.current || ticket !== tickets.current[view]) return;
    if (!res.ok && res.error === "error.E_SAFETY_PATH") {
      // 안전 경로: 패널을 닫고 카드도 숨긴다 (부모가 처리).
      closed.current = true;
      camera.stop();
      setPhotos({});
      onSafetyPath();
      return;
    }
    let result;
    if (res.ok && res.data && res.data.ok === true) {
      result = { state: "pass", minutes: res.data.minutes };
    } else if (res.ok && res.data && typeof res.data.reason_key === "string" && res.data.reason_key.startsWith("upload.retake.")) {
      result = { state: "retake", key: res.data.reason_key };
    } else if (res.status === 0) {
      // 서버에 닿지 못함 (너무 큰 본문을 서버가 끊은 경우도 여기로 온다): 중립 문구.
      result = { state: "error", key: "error.E_NETWORK" };
    } else {
      result = { state: "error", key: res.error || "error.E_BAD_REQUEST" };
    }
    setResults((r) => ({ ...r, [view]: result }));
  }

  // 파일을 골랐을 때: 카메라는 끄고, 다시 그려서 검사 받는다.
  async function pickFile(view, file) {
    camera.stop();
    setCameraView(null);
    if (!file) return;
    setResults((r) => ({ ...r, [view]: { state: "checking" } }));
    const blob = await reencodeFile(file);
    if (closed.current) return;
    if (!blob) {
      setResults((r) => ({ ...r, [view]: { state: "error", key: "error.E_BAD_REQUEST" } }));
      return;
    }
    // 크기 검사(10 MB)는 photoCheck 가 보내기 전에 한다.
    await runCheck(view, blob);
  }

  // 카메라 버튼: 이 칸을 위해 카메라를 켠다 (다른 칸의 카메라는 먼저 꺼진다).
  async function openCamera(view) {
    setCameraView(null);
    const ok = await camera.start(videoRef.current);
    if (closed.current) {
      camera.stop();
      return;
    }
    if (!ok) {
      // 카메라 버튼이 잠기므로 초점을 같은 칸의 파일 고르기 버튼으로 옮긴다 (키보드 사용자가 길을 잃지 않게).
      flushSync(() => setCameraBroken(true));
      const fileButton = document.getElementById("upload-file-" + view);
      if (fileButton) fileButton.focus();
      return;
    }
    setCameraView(view);
  }

  // 찍기 버튼: 한 장을 찍고 바로 카메라를 끈 뒤 검사 받는다.
  async function capture() {
    const view = cameraView;
    const blob = await camera.captureFrame();
    camera.stop();
    // 찍기 버튼이 사라지므로 초점을 그 칸의 카메라 버튼으로 돌려 둔다.
    // flushSync: 버튼이 다시 눌릴 수 있게(잠김 풀림) 화면을 먼저 바꾼 뒤 초점을 옮긴다.
    flushSync(() => setCameraView(null));
    const back = document.getElementById("upload-camera-" + view);
    if (back) back.focus();
    if (blob && view) {
      await runCheck(view, blob);
    }
  }

  return (
    <dialog
      ref={openModal}
      onCancel={onCancel}
      aria-labelledby={TITLE_ID}
      aria-describedby={INTRO_ID}
      data-upload-panel
      className="upload-panel m-auto max-h-[90vh] w-[min(32rem,calc(100vw-2rem))] overflow-y-auto rounded-2xl border border-line bg-surface p-5 text-fg shadow-2xl"
    >
      <div className="mb-2 flex items-start justify-between gap-3">
        <h2 id={TITLE_ID} className="text-base font-semibold tracking-tight">
          {t("upload.card")}
        </h2>
        <button type="button" className={buttonClass} onClick={close}>
          {t("upload.button.close")}
        </button>
      </div>
      <p id={INTRO_ID} className="mb-4 text-sm text-muted">
        {t("upload.intro")}
      </p>

      <div className="grid gap-3 sm:grid-cols-2">
        {SLOTS.map((slot) => (
          <Slot
            key={slot.view}
            t={t}
            view={slot.view}
            labelKey={slot.labelKey}
            hasPhoto={!!photos[slot.view]}
            result={results[slot.view]}
            cameraOn={cameraView === slot.view}
            cameraBroken={cameraBroken}
            onFile={pickFile}
            onCamera={openCamera}
          />
        ))}
      </div>

      {/* 카메라 화면: 하나를 두 칸이 같이 쓴다. 켜졌을 때만 보인다 (좌우를 뒤집지 않는다: 측면 방향 검사 때문). */}
      <div className={cameraView ? "mt-4" : "hidden"} data-camera-area>
        <video ref={videoRef} muted playsInline className="mb-2 max-h-[45vh] w-full rounded-lg bg-raised object-contain" />
        {cameraView && (
          <button type="button" ref={focusOnMount} className={primaryClass} onClick={capture}>
            {t("upload.button.capture")}
          </button>
        )}
      </div>
    </dialog>
  );
}

// 칸 하나: 이름, 파일 고르기, 카메라로 찍기, 결과 한 줄.
function Slot({ t, view, labelKey, hasPhoto, result, cameraOn, cameraBroken, onFile, onCamera }) {
  // 숨긴 파일 입력: 버튼을 누르면 이 입력을 대신 눌러 파일 창을 연다 (키보드로도 된다).
  const inputRef = useRef(null);
  const headingId = "upload-slot-" + view;
  const noteId = "upload-camera-note-" + view;

  function onChange(e) {
    const file = e.target.files && e.target.files[0];
    // 같은 파일을 다시 골라도 change 가 오도록 비운다.
    e.target.value = "";
    onFile(view, file || null);
  }

  let line = null;
  if (result && result.state === "checking") line = t("upload.checking");
  if (result && result.state === "pass") line = passLine(t, result.minutes);
  if (result && (result.state === "retake" || result.state === "error")) line = t(result.key);

  return (
    <section
      aria-labelledby={headingId}
      data-slot={view}
      data-has-photo={hasPhoto ? "yes" : "no"}
      className="rounded-xl border border-line bg-raised p-3"
    >
      <h3 id={headingId} className="mb-2 text-sm font-semibold">
        {t(labelKey)}
      </h3>
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          id={"upload-file-" + view}
          className={buttonClass}
          onClick={() => inputRef.current.click()}
        >
          {t("upload.button.file")}
        </button>
        <input
          ref={inputRef}
          type="file"
          accept="image/png,image/jpeg"
          className="hidden"
          tabIndex={-1}
          aria-hidden="true"
          data-file-input={view}
          onChange={onChange}
        />
        <button
          type="button"
          id={"upload-camera-" + view}
          className={buttonClass}
          disabled={cameraOn || cameraBroken}
          aria-describedby={cameraBroken ? noteId : undefined}
          onClick={() => onCamera(view)}
        >
          {t("upload.button.camera")}
        </button>
      </div>
      {/* 카메라를 켤 수 없을 때 (권한 거절, 카메라 없음, 지원 안 함): 잠긴 카메라 버튼 옆에 이유를 적는다. */}
      {cameraBroken && (
        <p id={noteId} data-camera-note className="mt-2 text-xs text-muted">
          {t("upload.camera_unavailable")}
        </p>
      )}
      {/* 결과 한 줄: 화면 읽기 프로그램이 바뀔 때 읽어 준다. 그림이나 다음 단계 버튼은 없다. */}
      <p role="status" aria-live="polite" data-result={result ? result.state : "none"} className="mt-2 min-h-5 text-sm">
        {line}
      </p>
    </section>
  );
}
