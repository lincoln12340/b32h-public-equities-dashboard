import { useEffect, useState } from "react";
import { Card, Foot, Load, PageHead, Pill, Table, num, pct, useApi } from "../lib.jsx";

const METRICS = [["price", "Price ($)"], ["pe", "P/E"], ["pb", "P/B"], ["fcf_yield", "FCF yield (%)"]];
const fmtCur = (m, v) => (v === null ? null : m === "fcf_yield" ? pct(v) : num(v, 2));

export default function Entry({ summary }) {
  const tickers = summary.positions.map((p) => p.ticker);
  const s = useApi("/api/entry");
  const [flags, setFlags] = useState(null);
  const [rows, setRows] = useState([]);
  const [saving, setSaving] = useState(false);
  const [dirty, setDirty] = useState(false);

  // server holds fcf_yield as a fraction; the UI edits it as a percent
  const fromServer = (f) => f.map((x) => ({ ticker: x.ticker, metric: x.metric, level: x.metric === "fcf_yield" ? x.level * 100 : x.level }));
  useEffect(() => { if (s.data) { setFlags(s.data.flags); setRows(fromServer(s.data.flags)); setDirty(false); } }, [s.data]);

  const send = async (url, method, body) => {
    setSaving(true);
    const r = await fetch(url, { method, headers: { "Content-Type": "application/json" }, body: body && JSON.stringify(body) });
    const d = await r.json();
    setSaving(false);
    if (r.ok) { setFlags(d.flags); setRows(fromServer(d.flags)); setDirty(false); }
  };
  const save = () => send("/api/entry", "PUT", rows.filter((r) => r.level !== "" && !Number.isNaN(+r.level)).map((r) => ({ ...r, level: r.metric === "fcf_yield" ? r.level / 100 : +r.level })));
  const edit = (i, patch) => { setRows(rows.map((r, j) => (j === i ? { ...r, ...patch } : r))); setDirty(true); };
  const cur = (r) => flags?.find((f) => f.ticker === r.ticker && f.metric === r.metric);
  const hits = (flags || []).filter((f) => f.status === "REACHED");

  return (
    <>
      <PageHead title="Entry signals">Set the price or valuation level you would act at for each stock. The dashboard flags it when the level is reached.</PageHead>
      <Load s={s}>
        {() => (
          <>
            {flags?.length > 0 && (
              <div className={`callout ${hits.length ? "ok" : "info"}`} style={{ marginBottom: 16 }}>
                <b>{hits.length ? `${hits.length} reached` : "None reached"}</b>
                <span>{hits.length ? hits.map((h) => `${h.ticker} ${h.metric}`).join(", ") : `${flags.length} level(s) set; none triggered at current prices.`}</span>
              </div>
            )}
            <Card
              title="Your levels"
              sub="Price, P/E and P/B trigger at or below the level; FCF yield triggers at or above it. Saved in a small SQLite table."
              right={<div className="row">
                <button className="btn" onClick={() => send("/api/entry/suggest", "POST")} disabled={saving}>Suggest: price 10% below current</button>
                <button className="btn primary" onClick={save} disabled={saving || !dirty}>{saving ? "Saving..." : "Save levels"}</button>
              </div>}
            >
              {rows.length === 0 && <div className="empty">No levels yet. Add one below, or use the suggestion button.</div>}
              {rows.length > 0 && (
                <div className="tablewrap"><table>
                  <thead><tr><th>Stock</th><th>Metric</th><th>Level</th><th className="r">Current</th><th>Status</th><th /></tr></thead>
                  <tbody>
                    {rows.map((r, i) => {
                      const f = cur(r);
                      return (
                        <tr key={i}>
                          <td style={{ width: 130 }}><select className="input" value={r.ticker} onChange={(e) => edit(i, { ticker: e.target.value })}>{tickers.map((t) => <option key={t}>{t}</option>)}</select></td>
                          <td style={{ width: 170 }}><select className="input" value={r.metric} onChange={(e) => edit(i, { metric: e.target.value })}>{METRICS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></td>
                          <td style={{ width: 140 }}><input className="input" type="number" step="any" value={r.level} onChange={(e) => edit(i, { level: e.target.value })} /></td>
                          <td className="r">{f && !dirty ? fmtCur(f.metric, f.current) ?? <span className="na">n/a</span> : <span className="muted">-</span>}</td>
                          <td>{f && !dirty ? <Pill kind={f.status === "REACHED" ? "pos" : f.status === "waiting" ? "" : "warn"}>{f.status === "REACHED" ? "Reached" : f.status === "waiting" ? "Waiting" : "No data"}</Pill> : <span className="muted">Save to check</span>}</td>
                          <td className="r"><button className="btn sm" onClick={() => { setRows(rows.filter((_, j) => j !== i)); setDirty(true); }}>Remove</button></td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table></div>
              )}
              <div style={{ marginTop: 14 }}>
                <button className="btn" onClick={() => { setRows([...rows, { ticker: tickers[0], metric: "price", level: "" }]); setDirty(true); }}>+ Add level</button>
              </div>
              <Foot>Current values: price from Yahoo Finance, valuation from SEC filings. {s.data.freshness} On the hosted demo the saved levels are shared by everyone who opens it.</Foot>
            </Card>
          </>
        )}
      </Load>
    </>
  );
}
