// Small line shown while the controls are locked.
export default function LockedNotice({ t, locked }) {
  if (!locked) {
    return null;
  }
  return <p className="mb-2 text-sm font-medium text-amber-400">{t("tab.locked")}</p>;
}
