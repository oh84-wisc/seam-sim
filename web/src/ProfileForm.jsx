// Health profile form (optional). Used by the signup profile step and, later, the account page.
// Every field has a "none" checkbox and a free-text box. Saving never blocks:
// the server saves first, then returns findings (gaps, contradictions) that are shown
// ABOVE the saved profile. The findings never judge risk, suitability or need.
import { useState } from "react";
import { saveProfile } from "./api.js";

// Same order as the backend's PROFILE_FIELDS. Keys are written out so the static test can check them.
export const PROFILE_FIELDS = [
  { name: "surgeries", key: "profile.field.surgeries" },
  { name: "allergies", key: "profile.field.allergies" },
  { name: "illnesses", key: "profile.field.illnesses" },
  { name: "medicines", key: "profile.field.medicines" },
  { name: "smoking", key: "profile.field.smoking" },
  { name: "pregnancy", key: "profile.field.pregnancy" },
  { name: "note", key: "profile.field.note" },
];

// Field name -> its label key ("surgeries" -> "profile.field.surgeries"). Unknown names stay as they are.
function fieldLabel(t, name) {
  for (const f of PROFILE_FIELDS) {
    if (f.name === name) {
      return t(f.key);
    }
  }
  return String(name);
}

// One finding -> one line of text. The finding is { key, fields: { field, value, other_field, other_value } }.
// field / other_field are field names, so they are turned into their labels before filling the text.
export function findingText(t, finding) {
  const vars = {};
  const fields = (finding && finding.fields) || {};
  for (const name of Object.keys(fields)) {
    const value = fields[name];
    if (name === "field" || name === "other_field") {
      vars[name] = fieldLabel(t, value);
    } else {
      vars[name] = value === null || value === undefined ? "" : value;
    }
  }
  return t(finding.key, vars);
}

// Saved profile (from the server) -> form state: every field gets { none, text }.
function toFormState(profile) {
  const state = {};
  for (const f of PROFILE_FIELDS) {
    const entry = profile && profile[f.name] ? profile[f.name] : null;
    state[f.name] = { none: !!(entry && entry.none), text: entry && entry.text ? entry.text : "" };
  }
  return state;
}

// Form state -> profile to send. A field with no checkbox and no text is left out (= not answered).
function toProfile(state) {
  const profile = {};
  for (const f of PROFILE_FIELDS) {
    const entry = state[f.name];
    const text = entry.text.trim();
    if (entry.none || text) {
      profile[f.name] = { none: entry.none, text: text || null };
    }
  }
  return profile;
}

// Findings list (shown above the saved profile).
export function FindingsList({ t, findings }) {
  const list = findings || [];
  return (
    <section className="mb-4 rounded-lg border border-slate-600 bg-slate-800 p-3 text-sm">
      <h3 className="mb-1 font-semibold">{t("profile.findings_title")}</h3>
      <p className="mb-2 text-slate-400">{t("profile.findings_hint")}</p>
      {list.length === 0 ? (
        <p>{t("profile.no_findings")}</p>
      ) : (
        <ul className="list-disc space-y-1 pl-5">
          {list.map((finding, i) => (
            <li key={i}>{findingText(t, finding)}</li>
          ))}
        </ul>
      )}
    </section>
  );
}

// Read-only view of a saved profile: every field shows "none", the text, or "not answered".
export function ProfileSummary({ t, profile }) {
  return (
    <dl className="mb-4 divide-y divide-slate-700 rounded-lg border border-slate-700 text-sm">
      {PROFILE_FIELDS.map((f) => {
        const entry = profile ? profile[f.name] : null;
        let shown = t("profile.not_answered");
        if (entry) {
          const parts = [];
          if (entry.none) parts.push(t("profile.none"));
          if (entry.text) parts.push(entry.text);
          shown = parts.join(" / ");
        }
        return (
          <div key={f.name} className="flex flex-col gap-0.5 px-3 py-2 sm:flex-row sm:gap-4">
            <dt className="text-slate-400 sm:w-48 sm:shrink-0">{t(f.key)}</dt>
            <dd className={entry ? "" : "text-slate-500"}>{shown}</dd>
          </div>
        );
      })}
    </dl>
  );
}

// Props:
//   t              text function
//   initialProfile saved profile to start from ({} or null = empty)
//   saveLabel      string key for the save button
//   onSaved(result) called after a save with { profile, findings } (optional)
//   extraButton    element shown beside the save button (e.g. "skip")
//   afterSave      element shown under the saved profile (e.g. "go to chat")
//   editLabel      string key for the button that opens the form again after saving (optional)
export default function ProfileForm({ t, initialProfile, saveLabel, onSaved, extraButton, afterSave, editLabel }) {
  const [form, setForm] = useState(() => toFormState(initialProfile));
  // null while editing; { profile, findings } after a save.
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  function setField(name, change) {
    setForm({ ...form, [name]: { ...form[name], ...change } });
  }

  // Save click: send the profile; the server saves it, then checks it.
  async function onSubmit(e) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    const res = await saveProfile(toProfile(form));
    setBusy(false);
    if (res.ok) {
      const saved = { profile: res.data.profile || {}, findings: res.data.findings || [] };
      setForm(toFormState(saved.profile));
      setResult(saved);
      if (onSaved) onSaved(saved);
      return;
    }
    if (res.status === 401) return; // the app already went back to the login page
    setError(res.error || "tab.load_error");
  }

  if (result) {
    return (
      <div>
        <FindingsList t={t} findings={result.findings} />
        <ProfileSummary t={t} profile={result.profile} />
        <div className="flex flex-wrap gap-2">
          {editLabel && (
            <button type="button" className="rounded border border-slate-500 px-4 py-2 text-sm" onClick={() => setResult(null)}>
              {t(editLabel)}
            </button>
          )}
          {afterSave}
        </div>
      </div>
    );
  }

  return (
    <form onSubmit={onSubmit} noValidate>
      <div className="mb-4 space-y-3">
        {PROFILE_FIELDS.map((f) => (
          <fieldset key={f.name} className="rounded-lg border border-slate-700 p-3">
            <legend className="px-1 text-sm font-medium">{t(f.key)}</legend>
            <label className="mb-2 flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                className="h-4 w-4"
                checked={form[f.name].none}
                onChange={(e) => setField(f.name, { none: e.target.checked })}
              />
              {t("profile.none")}
            </label>
            <input
              type="text"
              aria-label={t(f.key)}
              className="w-full rounded border border-slate-600 bg-slate-900 px-3 py-2 text-sm placeholder:text-slate-500"
              placeholder={t("profile.text_placeholder")}
              value={form[f.name].text}
              maxLength={2000}
              onChange={(e) => setField(f.name, { text: e.target.value })}
            />
          </fieldset>
        ))}
      </div>
      {error && <p className="mb-3 text-sm text-red-300">{t(error)}</p>}
      <div className="flex flex-wrap gap-2">
        <button
          type="submit"
          disabled={busy}
          className="rounded bg-slate-100 px-4 py-2 text-sm font-semibold text-slate-900 disabled:opacity-50"
        >
          {busy ? t("tab.loading") : t(saveLabel)}
        </button>
        {extraButton}
      </div>
    </form>
  );
}
