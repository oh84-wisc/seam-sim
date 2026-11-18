// Loading / error line with an optional "try again" button.
export default function StatusLine({ t, status, onRetry, locked }) {
  if (status === "loading") {
    return <p className="mb-4 text-sm text-slate-400">{t("tab.loading")}</p>;
  }
  if (status === "error") {
    return (
      <p className="mb-4 text-sm text-red-400">
        {t("tab.load_error")}{" "}
        <button type="button" disabled={locked} onClick={onRetry} className="ml-2 rounded border px-2 py-0.5 disabled:opacity-40">
          {t("tab.retry")}
        </button>
      </p>
    );
  }
  return null;
}
