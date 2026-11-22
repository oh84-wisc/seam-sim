// App shell.
//   Signed out -> login page or signup page.
//   Signed in  -> tab bar (chat, simulator, account); chat is the tab that opens after login.
// The app owns the cross-tab contract:
//   ChatTab     gets onOpenIllustration(faceId, treatment): switch to the simulator with that choice.
//   SimulatorTab gets initialSelection ({ faceId, treatment } or null) and initialFaces.
//   AccountPage gets account and onLogout().
// Any 401 from any call (the session is gone) returns to the login page.
// All data loads happen in click / submit handlers (no effect hooks).
import { useState } from "react";
import TabBar from "./TabBar.jsx";
import SimulatorTab from "./SimulatorTab.jsx";
import ChatTab from "./ChatTab.jsx";
import AccountPage from "./AccountPage.jsx";
import LoginPage from "./LoginPage.jsx";
import SignupPage from "./SignupPage.jsx";
import { loadFaces, logout, setUnauthorizedHandler } from "./api.js";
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
  // A string key shown on the login page (e.g. after the session ended).
  const [loginNotice, setLoginNotice] = useState(null);

  // Session gone (any 401): forget the account and show the login page.
  function onUnauthorized() {
    setAccount(null);
    setFaces(null);
    setSimSelection(null);
    setStage("login");
    setLoginNotice("error.E_LOGIN_REQUIRED");
  }
  // Hand the latest function to api.js on every render (a plain assignment, nothing else).
  setUnauthorizedHandler(onUnauthorized);

  // Without strings there is no text to show; offer only a symbol button to try again.
  if (!strings) {
    return (
      <main className="p-4">
        <button type="button" className="rounded border px-3 py-1 text-lg" onClick={onReload} aria-label="reload">
          {"↻"}
        </button>
      </main>
    );
  }

  const t = (key, vars) => text(strings, key, vars);

  // Open the tabs for a signed-in account: load the face list first (it needs the session),
  // then show the chat tab.
  async function enterApp(signedIn) {
    let list = null;
    try {
      list = await loadFaces();
    } catch {
      list = null; // the simulator tab can retry
    }
    setAccount(signedIn);
    setFaces(list);
    setSimSelection(null);
    setLoginNotice(null);
    setTab("chat");
    setStage("app");
  }

  // Signup done (the server signed the user in). The signup page stays open for the profile step.
  function onSignedUp(signedIn) {
    setAccount(signedIn);
    setLoginNotice(null);
  }

  // Tab bar click. Opening the simulator by hand starts without a preselected illustration.
  function openTab(id) {
    if (id === "simulator") {
      setSimSelection(null);
    }
    setTab(id);
  }

  // Chat's illustration offer "yes": switch to the simulator with that face and treatment.
  function onOpenIllustration(faceId, treatment) {
    setSimSelection({ faceId, treatment });
    setSimKey(simKey + 1);
    setTab("simulator");
  }

  // Logout click: end the session on the server, then show the login page.
  async function onLogout() {
    await logout();
    setAccount(null);
    setFaces(null);
    setSimSelection(null);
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
        {tab === "simulator" && (
          <SimulatorTab key={simKey} strings={strings} t={t} initialFaces={faces} initialSelection={simSelection} />
        )}
        {tab === "account" && <AccountPage strings={strings} t={t} account={account} onLogout={onLogout} />}
      </>
    );
  }

  return (
    <div className="mx-auto max-w-5xl px-4 pb-10 text-slate-100">
      <header className="pt-4 pb-2">
        <h1 className="text-xl font-semibold">{t("app.title")}</h1>
      </header>
      {body}
    </div>
  );
}
