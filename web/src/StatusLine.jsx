// Loading / error line with an optional "try again" button.
export default function StatusLine({ t, status, onRetry, locked }) {
  if (status === "loading") {
    return <p className="mb-4 text-sm text-muted">{t("tab.loading")}</p>;
  }
  if (status === "error") {
    return (
      <p className="mb-4 text-sm text-danger">
        {t("tab.load_error")}{" "}
        <button type="button" disabled={locked} onClick={onRetry} className="ml-2 rounded-md border border-line-strong bg-surface px-2 py-0.5 text-fg shadow-sm hover:bg-raised disabled:cursor-not-allowed disabled:bg-raised disabled:text-muted disabled:shadow-none">
          {t("tab.retry")}
        </button>
      </p>
    );
  }
  return null;
}
