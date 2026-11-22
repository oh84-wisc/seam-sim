// Account page: who is signed in, the health profile (view, edit, findings after a save),
// the saved consult notes (newest first, view as text, download as .md) and logout.
// Contract from App: account = { id, birth_date }, onLogout() -> promise (signs out, back to login).
// App renders this page only while the account tab is open, so every visit mounts it again
// and loads fresh data once (see "Start-up load" below). No effect hooks.
// The findings come only from a save (the PUT answer); they are never stored or loaded later,
// and they never judge risk, suitability or need (ADR 0010).
import { useRef, useState } from "react";
import ProfileForm, { ProfileSummary } from "./ProfileForm.jsx";
import NotesList from "./NotesList.jsx";
import { loadAccountData } from "./accountApi.js";
import { primaryButton } from "./LoginPage.jsx";

const outlineButton = "rounded border border-slate-500 px-4 py-2 text-sm disabled:opacity-50";

// True when the profile has no answered field.
function isEmptyProfile(profile) {
  return !profile || Object.keys(profile).length === 0;
}

export default function AccountPage({ t, account, onLogout }) {
  // Saved profile: undefined while loading, then {} or { field: { none, text } }.
  const [profile, setProfile] = useState(undefined);
  const [profileError, setProfileError] = useState(null);
  // Notes: null while loading, then the list (newest first).
  const [notes, setNotes] = useState(null);
  const [notesError, setNotesError] = useState(null);
  // "view" shows the saved profile; "edit" shows ProfileForm (form, then findings after a save).
  const [mode, setMode] = useState("view");
  // Counts edit sessions so each "edit" click starts a fresh form from the saved profile.
  const [formKey, setFormKey] = useState(0);
  const [busy, setBusy] = useState(false);
  // Start-up load guard: true once the load has been started for this mounted page.
  const started = useRef(false);

  // --- Start-up load (no effect hook) -----------------------------------------------------
  // The first render starts the load right here, guarded by the ref so it runs exactly once
  // per mounted page. The state above already starts as "loading", and loadAll sets state
  // only after its first await (the fetches), so nothing is set during this render.
  if (!started.current) {
    started.current = true;
    loadAll();
  }

  // Profile and notes together; each part shows its own calm error if it fails.
  async function loadAll() {
    const data = await loadAccountData();
    if (data.unauthorized) return; // the app already went back to the login page
    setProfile(data.profile === null ? {} : data.profile);
    setProfileError(data.profileError);
    setNotes(data.notes);
    setNotesError(data.notesError);
  }

  // Edit click: open a fresh form from the saved profile.
  function startEdit() {
    setFormKey(formKey + 1);
    setMode("edit");
  }

  // Save answer from ProfileForm: keep the new saved profile. ProfileForm itself shows the
  // findings above the saved profile, with an edit button to change it again.
  function onSaved(result) {
    setProfile(result.profile || {});
    setProfileError(null);
  }

  // Logout click.
  async function logoutClick() {
    if (busy) return;
    setBusy(true);
    await onLogout();
  }

  let profileBody;
  if (profile === undefined) {
    profileBody = <p className="text-sm text-slate-400">{t("tab.loading")}</p>;
  } else if (mode === "edit") {
    profileBody = (
      <ProfileForm
        key={formKey}
        t={t}
        initialProfile={profile}
        saveLabel="account.save"
        editLabel="account.edit"
        onSaved={onSaved}
        extraButton={
          <button type="button" className={outlineButton} onClick={() => setMode("view")}>
            {t("account.cancel")}
          </button>
        }
      />
    );
  } else if (profileError) {
    profileBody = <p className="text-sm text-slate-400">{t(profileError)}</p>;
  } else if (isEmptyProfile(profile)) {
    profileBody = (
      <div>
        <p className="mb-3 text-sm text-slate-400">{t("account.profile_empty")}</p>
        <button type="button" className={primaryButton} onClick={startEdit}>
          {t("account.edit")}
        </button>
      </div>
    );
  } else {
    profileBody = (
      <div>
        <ProfileSummary t={t} profile={profile} />
        <button type="button" className={outlineButton} onClick={startEdit}>
          {t("account.edit")}
        </button>
      </div>
    );
  }

  return (
    <section>
      <h2 className="mb-1 text-lg font-semibold">{t("account.title")}</h2>
      <p className="mb-5 text-sm text-slate-300">{t("account.signed_in_as", { id: account ? account.id : "" })}</p>

      <section className="mb-6">
        <h3 className="mb-2 text-base font-semibold">{t("account.profile_title")}</h3>
        {profileBody}
      </section>

      <NotesList t={t} notes={notes} error={notesError} />

      <button type="button" disabled={busy} className={outlineButton} onClick={logoutClick}>
        {t("account.logout")}
      </button>
    </section>
  );
}
