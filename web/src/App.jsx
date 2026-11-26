// App shell.
//   Signed out -> login page or signup page.
//   Signed in  -> tab bar (chat, simulator, account); chat is the tab that opens after login.
// The app owns the cross-tab contract:
//   ChatTab     gets onOpenIllustration(faceId, treatment): switch to the simulator with that choice.
//   SimulatorTab gets initialSelection ({ faceId, treatment } or null) and initialFaces.
//   AccountPage gets account and onLogout().
// Any 401 from any call (the session is gone) returns to the login page.
// Face in use (face builder T10, user story 46): the simulator tab reports the face the user last
// picked (onFaceChosen). A chat illustration offer then opens the offered treatment on THAT face
// (a built face or a sample face) when it is still in the cached face list, with its state if it
// is not ready; otherwise on the face the chat offered. A real face (ADR 0017) is never used here:
// the offer then opens on the chat's face as before.
// All data loads happen in click / submit handlers (no effect hooks).
import { useState } from "react";
import TabBar from "./TabBar.jsx";
import SimulatorTab from "./SimulatorTab.jsx";
import ChatTab from "./ChatTab.jsx";
import AccountPage from "./AccountPage.jsx";
import LoginPage, { secondaryButton } from "./LoginPage.jsx";
import ThemeToggle from "./ThemeToggle.jsx";
import Logo from "./Logo.jsx";
import SignupPage from "./SignupPage.jsx";
import { loadFaces, logout, setUnauthorizedHandler, stopMakingPoll } from "./api.js";
import { stopBlink } from "./blinkTimer.js";
import { stopBuildPoll } from "./buildPoll.js";
import { clearPopupSeen } from "./BuilderPopup.jsx";
import { text } from "./strings.js";

export default function App({ initialStrings, initialAccount, initialFaces, onReload }) {
  const strings = initialStrings;
  // Who is signed in: { id, birth_date } or null.
  const [account, setAccount] = useState(initialAccount || null);
  // Which screen: "login", "signup" or "app" (the tabs).
  const [stage, setStage] = useState(initialAccount ? "app" : "login");
  const [tab, setTab] = useState("chat");
  const [faces, setFaces] = useState(initialFaces || null);
  // The face and treatment the simulator should open with (set by the chat's illustration offer).
  const [simSelection, setSimSelection] = useState(null);
  // Changes every time the chat opens an illustration, so the simulator tab starts fresh with it.
  const [simKey, setSimKey] = useState(0);
  // 시뮬레이터에서 마지막으로 고른 얼굴 id (채팅의 그림 제안이 이 얼굴로 열린다). 없으면 null.
  const [faceInUse, setFaceInUse] = useState(null);
  // A string key shown on the login page (e.g. after the session ended).
  const [loginNotice, setLoginNotice] = useState(null);
  // The tab whose body should fade in right now ("simulator" or "account"), or null.
  // Set when the user opens that tab; cleared shortly after the fade has started (see onFadeStart),
  // so a later change inside the tab can never replay the fade.
  const [fadingTab, setFadingTab] = useState(null);

  // Session gone (any 401): forget the account and show the login page.
  function onUnauthorized() {
    // 다음 로그인에서 얼굴 만들기 팝업이 다시 보이게 한다.
    clearPopupSeen();
    stopMakingPoll();
    setAccount(null);
    setFaces(null);
    setSimSelection(null);
    setFaceInUse(null);
    setStage("login");
    setLoginNotice("error.E_LOGIN_REQUIRED");
  }
  // Hand the latest function to api.js on every render (a plain assignment, nothing else).
  setUnauthorizedHandler(onUnauthorized);

  // Without strings there is no text to show; offer only a symbol button to try again
  // (no theme toggle either, because it has no labels without strings).
  if (!strings) {
    return (
      <main className="p-4">
        <button type="button" className={secondaryButton} onClick={onReload} aria-label="reload">
          {"↻"}
        </button>
      </main>
    );
  }

  const t = (key, vars) => text(strings, key, vars);

  // Open the tabs for a signed-in account: load the face list first (it needs the session),
  // then show the chat tab.
  async function enterApp(signedIn) {
    // 로그인 / 가입이 끝났다: 이 계정의 첫 시뮬레이터 탭에서 얼굴 만들기 팝업이 다시 보이게 한다
    // (다른 계정이 남긴 "봤음" 표시를 지운다).
    clearPopupSeen();
    let list = null;
    try {
      list = await loadFaces();
    } catch {
      list = null; // the simulator tab can retry
    }
    setAccount(signedIn);
    setFaces(list);
    setSimSelection(null);
    setFaceInUse(null);
    setLoginNotice(null);
    setTab("chat");
    setStage("app");
  }

  // Signup done (the server signed the user in). The signup page stays open for the profile step.
  function onSignedUp(signedIn) {
    // 새 계정: 예전 계정의 팝업 "봤음" 표시를 지운다.
    clearPopupSeen();
    setAccount(signedIn);
    setLoginNotice(null);
  }

  // Tab bar click. Opening the simulator by hand starts without a preselected illustration.
  function openTab(id) {
    if (id === tab) return; // already open: nothing changes, nothing moves
    if (tab === "simulator") {
      // 시뮬레이터 탭을 떠난다: 번갈아 보기 타이머를 멈춘다.
      stopBlink();
      // 얼굴 만들기 상태 타이머도 멈춘다 (탭의 leaveTab 도 멈추지만 여기서 먼저).
      stopBuildPoll();
      // 만드는 중인 예시 그림을 다시 묻는 타이머도 멈춘다.
      stopMakingPoll();
    }
    if (id === "simulator") {
      setSimSelection(null);
    }
    // The chat is never faded: it stays mounted and must look exactly as it was left.
    setFadingTab(id === "chat" ? null : id);
    setTab(id);
  }

  // The fade has started on a tab body: drop its class once the fade is surely over (it lasts 200 ms).
  // The body keeps no animation class afterwards, so nothing can start it again.
  function onFadeStart(e, id) {
    if (e.target !== e.currentTarget) return; // an animation inside the tab, not the fade
    setTimeout(() => setFadingTab((current) => (current === id ? null : current)), 300);
  }

  // Class for a tab body: the fade only while that tab is the one fading in.
  function fadeClass(id) {
    return fadingTab === id ? "motion-safe:animate-fade-in" : "";
  }

  // Chat's illustration offer "yes": switch to the simulator with that face and treatment.
  function onOpenIllustration(faceId, treatment) {
    // 시뮬레이터 탭이 새로 만들어진다: 이전 번갈아 보기 타이머를 멈춘다.
    stopBlink();
    stopMakingPoll();
    // 지금 쓰는 얼굴(만든 얼굴 또는 샘플 얼굴)이 목록에 아직 있으면 그 얼굴로 연다.
    setSimSelection({ faceId: faceForOffer(faceId), treatment });
    setSimKey(simKey + 1);
    setFadingTab("simulator");
    setTab("simulator");
  }

  // 그림 제안을 열 얼굴: 지금 쓰는 얼굴이 기억한 목록에 있고 실제 인물 얼굴이 아니면 그 얼굴, 아니면 제안의 얼굴.
  function faceForOffer(offeredId) {
    const list = faces && Array.isArray(faces.faces) ? faces.faces : [];
    const item = faceInUse ? list.find((x) => x.face_id === faceInUse) : null;
    if (item && item.kind !== "real") {
      return item.face_id;
    }
    return offeredId;
  }

  // Logout click: end the session on the server, then show the login page.
  async function onLogout() {
    await logout();
    // 로그아웃: 다음 로그인에서 얼굴 만들기 팝업이 다시 보이게 한다.
    clearPopupSeen();
    stopMakingPoll();
    setAccount(null);
    setFaces(null);
    setSimSelection(null);
    setFaceInUse(null);
    setLoginNotice(null);
    setStage("login");
  }

  let body;
  if (stage === "login") {
    body = (
      <LoginPage
        t={t}
        notice={loginNotice}
        onLoggedIn={enterApp}
        onSignup={() => {
          setLoginNotice(null);
          setStage("signup");
        }}
      />
    );
  } else if (stage === "signup") {
    body = (
      <SignupPage
        t={t}
        onSignedUp={onSignedUp}
        onDone={() => enterApp(account)}
        onLogin={() => setStage("login")}
      />
    );
  } else {
    body = (
      <>
        <TabBar t={t} active={tab} onOpen={openTab} />
        {/* The chat stays mounted for the whole signed-in session (only hidden on other tabs),
            so its transcript and an open handoff survive a trip to the simulator and back.
            It unmounts when the stage leaves "app" (logout, lost session), so a new login starts empty. */}
        <div className={tab === "chat" ? "" : "hidden"}>
          <ChatTab strings={strings} t={t} onOpenIllustration={onOpenIllustration} />
        </div>
        {/* Simulator and account bodies are created when their tab opens, so they fade in then.
            A safety text inside never fades: index.css stops any animation on an element that
            contains one (it appears at full strength even if it shows up during the fade). */}
        {tab === "simulator" && (
          <div className={fadeClass("simulator")} onAnimationStart={(e) => onFadeStart(e, "simulator")}>
            <SimulatorTab
              key={simKey}
              strings={strings}
              t={t}
              initialFaces={faces}
              initialSelection={simSelection}
              onFacesLoaded={setFaces}
              onFaceChosen={setFaceInUse}
            />
          </div>
        )}
        {tab === "account" && (
          <div className={fadeClass("account")} onAnimationStart={(e) => onFadeStart(e, "account")}>
            <AccountPage strings={strings} t={t} account={account} onLogout={onLogout} />
          </div>
        )}
      </>
    );
  }

  return (
    <div className="mx-auto max-w-5xl px-4 pb-10 text-fg">
      {/* The header (logo + title + subtitle + theme toggle) is shown on login, signup and the signed-in tabs.
          이름은 언제나 부제와 함께 쓴다 (ADR 0018): "심심 (Seam-Sim)" 아래에 "성형 정보 도우미". */}
      <header className="flex items-center justify-between gap-3 pt-5 pb-3">
        <div className="flex min-w-0 items-center gap-2">
          {/* 로고는 테마의 강조색을 따른다 (그림은 aria-hidden, 이름은 옆 글이 읽힌다) */}
          <Logo className="shrink-0 text-accent" />
          <div className="min-w-0">
            <h1 className="text-xl font-semibold leading-tight tracking-tight">{t("app.title")}</h1>
            <p className="text-xs text-muted">{t("app.subtitle")}</p>
          </div>
        </div>
        <ThemeToggle t={t} />
      </header>
      {body}
    </div>
  );
}
