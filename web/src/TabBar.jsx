// Tab bar. Only the simulator tab exists for now (other tabs are out of scope).
export default function TabBar({ t, active, onOpen }) {
  const tabs = [{ id: "simulator", key: "app.tab.simulator" }];
  return (
    <nav className="mb-4 flex gap-2 border-b border-slate-600" role="tablist">
      {tabs.map((tab) => (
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
