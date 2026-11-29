import { useState } from "react";
import { useApi } from "./lib.jsx";
import Overview from "./pages/Overview.jsx";
import Fundamentals from "./pages/Fundamentals.jsx";
import Ownership from "./pages/Ownership.jsx";
import Filings from "./pages/Filings.jsx";
import Risk from "./pages/Risk.jsx";
import Entry from "./pages/Entry.jsx";
import Quality from "./pages/Quality.jsx";

const PAGES = [
  ["overview", "Overview", Overview],
  ["fundamentals", "Fundamentals", Fundamentals],
  ["ownership", "Ownership", Ownership],
  ["filings", "Filings", Filings],
  ["risk", "Risk", Risk],
  ["entry", "Entry signals", Entry],
  ["quality", "Data quality", Quality],
];

export default function App() {
  const [page, setPage] = useState(() => window.location.hash.slice(1) || "overview");
  const summary = useApi("/api/summary");
  const go = (p) => { window.location.hash = p; setPage(p); window.scrollTo(0, 0); };
  const Page = (PAGES.find((p) => p[0] === page) || PAGES[0])[2];
  const ro = summary.data?.read_only;
  return (
    <>
      <header className="topbar">
        <div className="topbar-in">
          <div className="brand"><div className="logo" /><span>Equities</span></div>
          <nav className="tabs">
            {PAGES.map(([id, label]) => (
              <button key={id} className={`tab ${page === id ? "on" : ""}`} onClick={() => go(id)}>{label}</button>
            ))}
          </nav>
          <div className="top-right">
            {summary.data && <span className="hide-sm">Closing prices {summary.data.price_date}</span>}
            {summary.data && !ro && <RefreshButton />}
          </div>
        </div>
      </header>
      <main className="main">
        {summary.error ? (
          <div className="callout bad"><b>No data yet</b><span>{summary.error.message}</span></div>
        ) : summary.data ? (
          <Page summary={summary.data} go={go} />
        ) : (
          <div className="loading">Loading...</div>
        )}
      </main>
    </>
  );
}

function RefreshButton() {
  const [busy, setBusy] = useState(false);
  const run = async () => {
    setBusy(true);
    try { await fetch("/api/refresh", { method: "POST" }); } finally { setBusy(false); window.location.reload(); }
  };
  return <button className="btn sm" disabled={busy} onClick={run}>{busy ? "Refreshing..." : "Refresh data"}</button>;
}
