import { useState } from "react";
import { useApi } from "./lib.jsx";
import Overview from "./pages/Overview.jsx";
import Fundamentals from "./pages/Fundamentals.jsx";
import Ownership from "./pages/Ownership.jsx";
import Filings from "./pages/Filings.jsx";
import Risk from "./pages/Risk.jsx";
import Entry from "./pages/Entry.jsx";
import Quality from "./pages/Quality.jsx";

const icon = (d) => (
  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d={d} /></svg>
);
const PAGES = [
  ["overview", "Overview", "M3 12l9-8 9 8M5 10v10h14V10", Overview],
  ["fundamentals", "Fundamentals", "M4 20V10M10 20V4M16 20v-8M22 20H2", Fundamentals],
  ["ownership", "Ownership", "M17 21v-2a4 4 0 00-4-4H7a4 4 0 00-4 4v2M10 11a4 4 0 100-8 4 4 0 000 8zM21 21v-2a4 4 0 00-3-3.9M16 3.1a4 4 0 010 7.8", Ownership],
  ["filings", "Filings & insiders", "M14 3H6a2 2 0 00-2 2v14a2 2 0 002 2h12a2 2 0 002-2V9zM14 3v6h6M8 13h8M8 17h8", Filings],
  ["risk", "Risk", "M12 3l9 16H3zM12 10v4M12 17h.01", Risk],
  ["entry", "Entry signals", "M12 22a10 10 0 100-20 10 10 0 000 20zM12 18a6 6 0 100-12 6 6 0 000 12zM12 14a2 2 0 100-4 2 2 0 000 4z", Entry],
  ["quality", "Data quality", "M9 12l2 2 4-4M12 22a10 10 0 100-20 10 10 0 000 20z", Quality],
];

export default function App() {
  const [page, setPage] = useState(() => window.location.hash.slice(1) || "overview");
  const summary = useApi("/api/summary");
  const go = (p) => { window.location.hash = p; setPage(p); window.scrollTo(0, 0); };
  const Page = (PAGES.find((p) => p[0] === page) || PAGES[0])[3];
  const ro = summary.data?.read_only;
  return (
    <div className="shell">
      <aside className="side">
        <div className="brand"><div className="logo">◧</div>Equities</div>
        {PAGES.map(([id, label, d]) => (
          <button key={id} className={`nav ${page === id ? "on" : ""}`} onClick={() => go(id)}>{icon(d)}{label}</button>
        ))}
        <div className="side-foot">
          {summary.data && <>Prices as of {summary.data.price_date}<br />{ro ? "Hosted demo: data refreshed at deploy time." : <RefreshButton />}</>}
        </div>
      </aside>
      <main className="main">
        {summary.error ? (
          <div className="callout bad"><b>No data yet</b><span>{summary.error.message}</span></div>
        ) : summary.data ? (
          <Page summary={summary.data} go={go} />
        ) : (
          <div className="loading">Loading...</div>
        )}
      </main>
    </div>
  );
}

function RefreshButton() {
  const [busy, setBusy] = useState(false);
  const run = async () => {
    setBusy(true);
    try { await fetch("/api/refresh", { method: "POST" }); } finally { setBusy(false); window.location.reload(); }
  };
  return <button className="btn sm" style={{ marginTop: 8 }} disabled={busy} onClick={run}>{busy ? "Refreshing..." : "Refresh data"}</button>;
}
