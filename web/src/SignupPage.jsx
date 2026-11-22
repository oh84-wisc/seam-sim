// Signup page, in two steps:
//   1. "account": ID, password, birth date, the demo notice and the adult-check note.
//      Under 19 -> a calm, supportive message; no account is made.
//   2. "profile": after signup (the user is now signed in) the optional health profile, with "skip".
//      Saving shows the findings above the saved profile, then the user goes on to the chat tab.
import { useState } from "react";
import { signup } from "./api.js";
import ProfileForm from "./ProfileForm.jsx";
import { inputClass, primaryButton, linkButton } from "./LoginPage.jsx";

// Props: t, onSignedUp(account) (signed in, still on this page), onDone() -> promise (open the tabs),
//        onLogin() opens the login page.
export default function SignupPage({ t, onSignedUp, onDone, onLogin }) {
  const [step, setStep] = useState("account");
  const [id, setId] = useState("");
  const [password, setPassword] = useState("");
  const [birthDate, setBirthDate] = useState("");
  const [busy, setBusy] = useState(false);
  // { error, field } for a normal error; under19 holds the supportive key when the adult check failed.
  const [error, setError] = useState(null);
  const [under19, setUnder19] = useState(null);

  // Signup submit. The server does every check (ID, password length, birth date, age 19+).
  async function onSubmit(e) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    setUnder19(null);
    const res = await signup(id.trim(), password, birthDate.trim());
    setBusy(false);
    if (res.ok && res.data && res.data.account) {
      onSignedUp(res.data.account);
      setPassword("");
      setStep("profile");
      return;
    }
    if (res.error === "error.E_UNDER_19") {
      // Nothing was stored. Show the supportive message only (no red error), and clear the form.
      setUnder19(res.support_key || "signup.under_19_support");
      setId("");
      setPassword("");
      setBirthDate("");
      return;
    }
    setError({ key: res.error || "tab.load_error", field: res.field });
  }

  // Leaving the profile step (skip, or after saving): open the tabs.
  async function finish() {
    if (busy) return;
    setBusy(true);
    await onDone();
  }

  if (step === "profile") {
    return (
      <section className="mx-auto max-w-xl">
        <h2 className="mb-1 text-lg font-semibold">{t("signup.profile_step_title")}</h2>
        <p className="mb-3 text-sm text-slate-400">{t("signup.profile_step_hint")}</p>
        <p className="mb-4 rounded-lg border border-amber-600 bg-amber-950/40 p-3 text-sm">{t("notice.demo")}</p>
        <ProfileForm
          t={t}
          initialProfile={{}}
          saveLabel="signup.profile_save"
          extraButton={
            <button type="button" disabled={busy} className="rounded border border-slate-500 px-4 py-2 text-sm" onClick={finish}>
              {t("signup.profile_skip")}
            </button>
          }
          afterSave={
            <button type="button" disabled={busy} className={primaryButton} onClick={finish}>
              {t("tab.chat") + " →"}
            </button>
          }
        />
      </section>
    );
  }

  // Marks the input that the server named in its error.
  function fieldClass(name) {
    return inputClass + (error && error.field === name ? " border-red-400" : "");
  }

  return (
    <section className="mx-auto max-w-md">
      <h2 className="mb-3 text-lg font-semibold">{t("signup.title")}</h2>
      <p className="mb-3 rounded-lg border border-amber-600 bg-amber-950/40 p-3 text-sm">{t("notice.demo")}</p>
      {under19 && (
        <section className="mb-3 rounded-lg bg-slate-800 p-3 text-sm leading-relaxed" role="status">
          <p>{t("error.E_UNDER_19")}</p>
          <p className="mt-2 text-slate-300">{t(under19)}</p>
        </section>
      )}
      <form onSubmit={onSubmit} className="space-y-3" noValidate>
        <label className="block text-sm">
          <span className="mb-1 block font-medium">{t("signup.id")}</span>
          <input
            type="text"
            className={fieldClass("id")}
            autoComplete="username"
            autoCapitalize="none"
            value={id}
            onChange={(e) => setId(e.target.value)}
          />
          <span className="mt-1 block text-xs text-slate-400">{t("signup.id_hint")}</span>
        </label>
        <label className="block text-sm">
          <span className="mb-1 block font-medium">{t("signup.password")}</span>
          <input
            type="password"
            className={fieldClass("password")}
            autoComplete="new-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
          <span className="mt-1 block text-xs text-slate-400">{t("signup.password_hint")}</span>
        </label>
        <label className="block text-sm">
          <span className="mb-1 block font-medium">{t("signup.birth_date")}</span>
          <input
            type="text"
            inputMode="numeric"
            className={fieldClass("birth_date")}
            autoComplete="bday"
            placeholder="YYYY-MM-DD"
            value={birthDate}
            onChange={(e) => setBirthDate(e.target.value)}
          />
          <span className="mt-1 block text-xs text-slate-400">{t("signup.birth_date_hint")}</span>
        </label>
        <p className="text-sm text-slate-300">{t("signup.adult_check")}</p>
        {error && (
          <p className="text-sm text-red-300" role="alert">
            {t(error.key)}
          </p>
        )}
        <button type="submit" disabled={busy} className={primaryButton + " w-full"}>
          {busy ? t("tab.loading") : t("signup.submit")}
        </button>
      </form>
      <p className="mt-4 text-center">
        <button type="button" className={linkButton} onClick={onLogin}>
          {t("signup.have_account")}
        </button>
      </p>
    </section>
  );
}
