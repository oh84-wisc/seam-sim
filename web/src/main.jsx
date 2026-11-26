// Entry point. Before the first render, from a plain promise (no React hook):
//   1. load the strings,
//   2. ask the backend whether the session cookie is still signed in (GET /api/auth/me),
//   3. only when signed in, load the face list (it needs a session now).
// The results are passed to App as props.
// The saved theme choice is put on <html> first of all, before the strings load and before the
// first render, so the page never paints in the wrong theme.
import { applyTheme, readSavedTheme } from "./theme.js";
import { createRoot } from "react-dom/client";
import "./index.css";
import App from "./App.jsx";
import { loadStrings, loadFaces, currentAccount } from "./api.js";
import { text } from "./strings.js";

// Early apply: plain code at module top level (no hook).
applyTheme(readSavedTheme());

const root = createRoot(document.getElementById("root"));

async function start() {
  let strings = null;
  let account = null;
  let faces = null;
  try {
    strings = await loadStrings();
    // 탭 제목: 이름 + " · " + 부제 (이름은 언제나 부제와 함께 쓴다, ADR 0018)
    document.title = text(strings, "app.title") + " · " + text(strings, "app.subtitle");
  } catch {
    strings = null;
  }
  if (strings) {
    // A 401 here only means "not signed in": the app opens on the login page.
    const me = await currentAccount();
    if (me.ok && me.data && me.data.account) {
      account = me.data.account;
    }
  }
  if (account) {
    // The face list may fail on its own (the simulator tab can retry it).
    try {
      faces = await loadFaces();
    } catch {
      faces = null;
    }
  }
  root.render(<App initialStrings={strings} initialAccount={account} initialFaces={faces} onReload={start} />);
}

start();
