// Tab bar shown after login: chat (default), simulator, account.
export const TABS = [
  { id: "chat", key: "tab.chat" },
  { id: "simulator", key: "tab.simulator" },
  { id: "account", key: "tab.account" },
];

export default function TabBar({ t, active, onOpen }) {
  return (
    <nav className="mb-4 flex flex-wrap gap-1 border-b border-slate-600" role="tablist">
      {TABS.map((tab) => (
        <button
          key={tab.id}
          type="button"
          role="tab"
          aria-selected={active === tab.id}
          onClick={() => onOpen(tab.id)}
          className={
            "-mb-px border-b-2 px-3 py-2 text-sm " +
            (active === tab.id ? "border-slate-100 font-semibold" : "border-transparent text-slate-400")
          }
        >
          {t(tab.key)}
        </button>
      ))}
    </nav>
  );
}
