// Theme choice: "system" (default), "light" or "dark". Plain functions, no React hook.
// - "light" / "dark" is saved in localStorage and set as data-theme on <html>.
// - "system" removes both, so the CSS falls back to the OS prefers-color-scheme setting.
// localStorage can be blocked (private window, cleared site data), so every access is guarded.

// The same key is read by the small inline script in index.html (before the first paint).
const STORAGE_KEY = "ui-theme";

export const THEME_CHOICES = ["system", "light", "dark"];

// Only "light" and "dark" are real overrides; anything else means "system".
function isOverride(choice) {
  return choice === "light" || choice === "dark";
}

// The saved choice, or "system" when nothing (or nothing valid) is saved.
export function readSavedTheme() {
  try {
    const value = window.localStorage.getItem(STORAGE_KEY);
    return isOverride(value) ? value : "system";
  } catch {
    return "system";
  }
}

// Put the choice on <html>: the attribute wins over the OS; no attribute = follow the OS.
export function applyTheme(choice) {
  const root = document.documentElement;
  if (isOverride(choice)) {
    root.setAttribute("data-theme", choice);
  } else {
    root.removeAttribute("data-theme");
  }
}

// Remember the choice for the next load. "system" clears the saved value.
export function saveTheme(choice) {
  try {
    if (isOverride(choice)) {
      window.localStorage.setItem(STORAGE_KEY, choice);
    } else {
      window.localStorage.removeItem(STORAGE_KEY);
    }
  } catch {
    // Storage blocked: the choice still applies for this page, it is just not remembered.
  }
}
