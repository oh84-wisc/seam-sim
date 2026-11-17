// App shell: a header and a tab bar. The simulator is one tab of the app.
import { useState } from "react";
import TabBar from "./TabBar.jsx";
import SimulatorTab from "./SimulatorTab.jsx";
import { text } from "./strings.js";

export default function App({ initialStrings, initialFaces, onReload }) {
  const [tab, setTab] = useState("simulator");
  const strings = initialStrings;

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

  return (
    <div className="mx-auto max-w-5xl px-4 pb-10 text-slate-800">
      <header className="pt-4 pb-2">
        <h1 className="text-xl font-semibold">{t("app.title")}</h1>
      </header>
      <TabBar t={t} active={tab} onOpen={setTab} />
      {tab === "simulator" && <SimulatorTab strings={strings} t={t} initialFaces={initialFaces} />}
    </div>
  );
}
