// Login page: ID and password. Any failed login shows the same neutral message
// (the server does not say whether the ID or the password was wrong).
import { useState } from "react";
import { login } from "./api.js";

export const inputClass =
  "w-full rounded border border-slate-600 bg-slate-900 px-3 py-2 text-base placeholder:text-slate-500";
export const primaryButton =
  "rounded bg-slate-100 px-4 py-2 text-sm font-semibold text-slate-900 disabled:opacity-50";
export const linkButton = "text-sm text-slate-300 underline underline-offset-2";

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
    <section className="mx-auto max-w-md">
      <h2 className="mb-3 text-lg font-semibold">{t("login.title")}</h2>
      {notice && <p className="mb-3 rounded-lg bg-slate-800 p-3 text-sm">{t(notice)}</p>}
      <form onSubmit={onSubmit} className="space-y-3" noValidate>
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
          <p className="text-sm text-red-300" role="alert">
            {t(error)}
          </p>
        )}
        <button type="submit" disabled={busy} className={primaryButton + " w-full"}>
          {busy ? t("tab.loading") : t("login.submit")}
        </button>
      </form>
      <p className="mt-4 text-center">
        <button type="button" className={linkButton} onClick={onSignup}>
          {t("login.no_account")}
        </button>
      </p>
    </section>
  );
}
