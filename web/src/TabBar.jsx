// Tab bar shown after login: chat (default), simulator, account.
export const TABS = [
  { id: "chat", key: "tab.chat" },
  { id: "simulator", key: "tab.simulator" },
  { id: "account", key: "tab.account" },
];

export default function TabBar({ t, active, onOpen }) {
  // The tabs have equal widths, so the marker's place is worked out here in render from the
  // active tab's index: one tab wide, moved right by index x its own width.
  // Only transform moves (no width/left animation), and only behind motion-safe:.
  let index = 0;
  for (let i = 0; i < TABS.length; i++) {
    if (TABS[i].id === active) index = i;
  }
  // The column count comes from TABS too, so the grid and the marker math always agree.
  const gridStyle = { gridTemplateColumns: "repeat(" + TABS.length + ", minmax(0, 1fr))" };
  const markerStyle = {
    width: 100 / TABS.length + "%",
    transform: "translateX(" + index * 100 + "%)",
  };
  return (
    <nav className="mb-5 border-b border-line">
      <div className="relative grid w-full max-w-md" style={gridStyle} role="tablist">
        {TABS.map((tab) => (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={active === tab.id}
            onClick={() => onOpen(tab.id)}
            className={
              "rounded-t-md px-3 py-2 text-center text-sm motion-safe:transition-colors motion-safe:duration-150 " +
              (active === tab.id ? "font-semibold text-accent" : "text-muted hover:text-fg")
            }
          >
            {t(tab.key)}
          </button>
        ))}
        {/* The active-tab marker: one element that slides under the chosen tab. */}
        <span
          aria-hidden="true"
          data-tab-marker
          className="pointer-events-none absolute -bottom-px left-0 h-0.5 rounded-full bg-accent motion-safe:transition-transform motion-safe:duration-300 motion-safe:ease-[cubic-bezier(0.34,1.56,0.64,1)]"
          style={markerStyle}
        />
      </div>
    </nav>
  );
}
