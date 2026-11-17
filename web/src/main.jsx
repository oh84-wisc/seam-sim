// Entry point. Strings and the face list load once here, before the first render,
// from a plain promise (no React effect). The result is passed to App as props.
import { createRoot } from "react-dom/client";
import "./index.css";
import App from "./App.jsx";
import { loadStrings, loadFaces } from "./api.js";
import { text } from "./strings.js";

const root = createRoot(document.getElementById("root"));

// Load strings first; the face list may fail on its own (the tab can retry it).
async function start() {
  let strings = null;
  let faces = null;
  try {
    strings = await loadStrings();
    document.title = text(strings, "app.title");
  } catch {
    strings = null;
  }
  if (strings) {
    try {
      faces = await loadFaces();
    } catch {
      faces = null;
    }
  }
  root.render(<App initialStrings={strings} initialFaces={faces} onReload={start} />);
}

start();
