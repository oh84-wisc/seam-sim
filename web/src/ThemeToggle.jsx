// Theme toggle in the header: three buttons (system / light / dark) shown as a monitor, a sun and a moon.
// The group and each button have spoken names from the strings file; aria-pressed marks the active one.
// A click applies the choice to <html> at once and saves it (plain handler, no effect hook).
import { useState } from "react";
import { THEME_CHOICES, applyTheme, readSavedTheme, saveTheme } from "./theme.js";

// Choice -> its label key.
const LABEL_KEYS = { system: "theme.system", light: "theme.light", dark: "theme.dark" };

// Small inline SVG symbols (no icon package). They follow the text color.
function ThemeSymbol({ name }) {
  const common = {
    width: 16,
    height: 16,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 2,
    strokeLinecap: "round",
    strokeLinejoin: "round",
    "aria-hidden": "true",
    focusable: "false",
  };
  if (name === "light") {
    return (
      <svg {...common}>
        <circle cx="12" cy="12" r="4" />
        <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
      </svg>
    );
  }
  if (name === "dark") {
    return (
      <svg {...common}>
        <path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z" />
      </svg>
    );
  }
  return (
    <svg {...common}>
      <rect x="3" y="4" width="18" height="12" rx="2" />
      <path d="M8 20h8M12 16v4" />
    </svg>
  );
}

export default function ThemeToggle({ t }) {
  // Starts from what main.jsx already applied (the saved choice).
  const [choice, setChoice] = useState(readSavedTheme);

  // Button click: switch the page now and remember the choice.
  function pick(next) {
    applyTheme(next);
    saveTheme(next);
    setChoice(next);
  }

  return (
    <div
      role="group"
      aria-label={t("theme.group")}
      className="inline-flex rounded-lg border border-line bg-surface p-0.5 shadow-card"
    >
      {THEME_CHOICES.map((name) => {
        const pressed = name === choice;
        return (
          <button
            key={name}
            type="button"
            aria-pressed={pressed}
            aria-label={t(LABEL_KEYS[name])}
            title={t(LABEL_KEYS[name])}
            onClick={() => pick(name)}
            className={
              "rounded-md p-1.5 " +
              (pressed ? "bg-accent-soft text-accent-soft-fg" : "text-muted hover:bg-raised hover:text-fg")
            }
          >
            <ThemeSymbol name={name} />
          </button>
        );
      })}
    </div>
  );
}
