// Face builder start pop-up (spec "Web app": shown on the first simulator-tab open in a session).
// A native modal dialog with two choices: use the sample faces, or build a face; plus a close
// button. Every way out (either choice, close, Escape) counts as an answer, so the pop-up is not
// shown again in this login session.
// "Seen" is kept in a plain module flag and in sessionStorage (wrapped in try/catch, because
// storage can be blocked), so a page reload in the same browser tab keeps it. The app clears it on
// logout and when the session is lost, so the next login sees the pop-up again.
// The simulator tab shows the pop-up only after it checked that the session is not on the
// safety path, and closes it at once when the safety path switches on.

// 이번 로그인 세션에서 팝업에 이미 답했는지 (모듈 변수: 다시 그려도 그대로).
let seenThisPage = false;
// 브라우저 탭 저장소의 키 (보이는 글이 아니다). 사진이나 개인 정보는 넣지 않는다: "1" 하나뿐.
const SEEN_KEY = "simsim.builder_popup_seen";

// 팝업에 이미 답했으면 true.
export function popupSeen() {
  if (seenThisPage) return true;
  try {
    return window.sessionStorage.getItem(SEEN_KEY) === "1";
  } catch {
    return false; // 저장소를 쓸 수 없으면 모듈 변수만 믿는다
  }
}

// 답했다고 적어 둔다 (두 버튼, 닫기, Escape 모두).
export function markPopupSeen() {
  seenThisPage = true;
  try {
    window.sessionStorage.setItem(SEEN_KEY, "1");
  } catch {
    // 저장소를 쓸 수 없어도 이 페이지에서는 모듈 변수로 다시 보이지 않는다
  }
}

// 로그아웃, 세션 끊김: 다음 로그인에서 팝업이 다시 보이게 지운다.
export function clearPopupSeen() {
  seenThisPage = false;
  try {
    window.sessionStorage.removeItem(SEEN_KEY);
  } catch {
    // 지울 수 없어도 괜찮다
  }
}

const TITLE_ID = "builder-popup-title";
const INTRO_ID = "builder-popup-intro";

const primaryClass =
  "rounded-lg bg-accent px-4 py-2 text-sm font-semibold text-on-accent shadow-sm hover:bg-accent-hover";
const secondaryClass =
  "rounded-lg border border-line-strong bg-surface px-4 py-2 text-sm font-medium text-fg shadow-sm hover:bg-raised";
const closeClass =
  "rounded-lg border border-line-strong bg-raised px-3 py-1.5 text-sm text-fg hover:border-accent";

// 대화 상자가 화면에 붙는 순간 한 번 모달로 연다 (모듈 함수라서 다시 그려도 다시 불리지 않는다).
function openModal(node) {
  if (node && !node.open) {
    node.showModal();
  }
}

// onAnswer(choice): choice 는 "samples" (샘플 얼굴로 보기), "build" (얼굴 만들기), "close" (닫기, Escape).
export default function BuilderPopup({ t, onAnswer }) {
  // 어떤 답이든 먼저 "봤음" 을 적고 부모에게 알린다.
  function answer(choice) {
    markPopupSeen();
    onAnswer(choice);
  }

  // Escape 는 브라우저가 바로 닫는 대신 같은 처리를 거치게 한다.
  function onCancel(e) {
    e.preventDefault();
    answer("close");
  }

  return (
    <dialog
      ref={openModal}
      onCancel={onCancel}
      aria-labelledby={TITLE_ID}
      aria-describedby={INTRO_ID}
      data-builder-popup
      className="builder-popup m-auto w-[min(28rem,calc(100vw-2rem))] rounded-2xl border border-line bg-surface p-5 text-fg shadow-2xl"
    >
      <div className="mb-2 flex items-start justify-between gap-3">
        <h2 id={TITLE_ID} className="text-base font-semibold tracking-tight">
          {t("builder.popup.title")}
        </h2>
        <button type="button" className={closeClass} onClick={() => answer("close")}>
          {t("builder.popup.close")}
        </button>
      </div>
      <p id={INTRO_ID} className="mb-4 text-sm text-muted">
        {t("builder.popup.intro")}
      </p>
      <div className="flex flex-wrap gap-2">
        <button type="button" className={secondaryClass} onClick={() => answer("samples")} data-choice="samples">
          {t("builder.popup.use_samples")}
        </button>
        <button type="button" className={primaryClass} onClick={() => answer("build")} data-choice="build">
          {t("builder.popup.build")}
        </button>
      </div>
    </dialog>
  );
}
