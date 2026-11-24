// Login page: ID and password. Any failed login shows the same neutral message
// (the server does not say whether the ID or the password was wrong).
import { useState } from "react";
import { login } from "./api.js";

// Shared Calm clinic styles, used by every screen (kept in this module so imports do not change).
// Motion rule: every transition here sits behind motion-safe:, so "reduce motion" keeps them still.
// Text field: token colors; while focused the border and a soft teal ring fade in.
export const inputClass =
  "w-full rounded-lg border border-line-strong bg-field px-3 py-2 text-base text-fg placeholder:text-muted " +
  "focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/30 " +
  "motion-safe:transition motion-safe:duration-200 motion-safe:ease-out " +
  "disabled:cursor-not-allowed disabled:bg-raised disabled:text-muted";
// Button feedback: lifts a little on hover, presses down on click. "not-disabled" keeps a
// disabled button still (it also works on a link styled as a button).
const buttonMotion =
  "motion-safe:transition motion-safe:duration-150 motion-safe:ease-out " +
  "hover:not-disabled:shadow-md motion-safe:hover:not-disabled:-translate-y-0.5 " +
  "motion-safe:active:not-disabled:translate-y-0 motion-safe:active:not-disabled:scale-[0.97] " +
  "motion-safe:active:not-disabled:shadow-sm ";
// Main action: teal accent. Disabled turns flat grey so it clearly cannot be pressed.
export const primaryButton =
  "inline-flex items-center justify-center rounded-lg bg-accent px-4 py-2 text-sm font-semibold text-on-accent " +
  "shadow-sm hover:bg-accent-hover " +
  buttonMotion +
  "disabled:cursor-not-allowed disabled:bg-line-strong disabled:text-muted disabled:shadow-none";
// Second action: quiet raised button on the surface color.
export const secondaryButton =
  "inline-flex items-center justify-center rounded-lg border border-line-strong bg-surface px-4 py-2 text-sm " +
  "font-medium text-fg shadow-sm hover:bg-raised " +
  buttonMotion +
  "disabled:cursor-not-allowed disabled:border-line disabled:bg-raised disabled:text-muted disabled:shadow-none";
// Text-only action (for example "sign up instead").
export const linkButton = "rounded text-sm font-medium text-accent underline underline-offset-4 hover:text-accent-hover";
// Raised card: rounded, soft shadow, a faint edge in place of a hard border.
export const card = "rounded-2xl border border-line bg-surface p-5 shadow-card";

// Props: t, notice (a string key shown on top, e.g. after the session ended),
//        onLoggedIn(account) -> promise, onSignup() opens the signup page.
export default function LoginPage({ t, notice, onLoggedIn, onSignup }) {
  const [id, setId] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  // Login submit: on success the app opens the tabs (chat first).
  async function onSubmit(e) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    const res = await login(id.trim(), password);
    if (res.ok && res.data && res.data.account) {
      await onLoggedIn(res.data.account);
      return;
    }
    setBusy(false);
    setPassword("");
    // Server not reachable -> the general "could not load" line; any other failure -> one neutral message.
    setError(res.status === 0 ? "tab.load_error" : "error.E_LOGIN_FAILED");
  }

  return (
    <section className={card + " mx-auto mt-4 max-w-md"}>
      <h2 className="mb-4 text-lg font-semibold tracking-tight">{t("login.title")}</h2>
      {notice && <p className="mb-4 rounded-xl bg-raised p-3 text-sm">{t(notice)}</p>}
      <form onSubmit={onSubmit} className="space-y-4" noValidate>
        <label className="block text-sm">
          <span className="mb-1 block font-medium">{t("login.id")}</span>
          <input
            type="text"
            className={inputClass}
            autoComplete="username"
            autoCapitalize="none"
            value={id}
            onChange={(e) => setId(e.target.value)}
          />
        </label>
        <label className="block text-sm">
          <span className="mb-1 block font-medium">{t("login.password")}</span>
          <input
            type="password"
            className={inputClass}
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
        {error && (
          <p className="text-sm text-danger" role="alert">
            {t(error)}
          </p>
        )}
        <button type="submit" disabled={busy} className={primaryButton + " w-full"}>
          {busy ? t("tab.loading") : t("login.submit")}
        </button>
      </form>
      <p className="mt-5 text-center">
        <button type="button" className={linkButton} onClick={onSignup}>
          {t("login.no_account")}
        </button>
      </p>
    </section>
  );
}
