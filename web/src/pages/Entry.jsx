import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, Foot, Load, PageHead, Pill, Seg, num, pct, useApi } from "../lib.jsx";

const METRICS = [["price", "Price ($)"], ["pe", "P/E"], ["pb", "P/B"], ["fcf_yield", "FCF yield (%)"]];
const fmtCur = (m, v) => (v === null ? null : m === "fcf_yield" ? pct(v) : num(v, 2));
// how far the current value is from the level: percent for price/P/E/P/B, points for FCF yield
const away = (f) => (f.current === null ? null : f.metric === "fcf_yield" ? `${((f.current - f.level) * 100).toFixed(1)} pts` : pct(f.current / f.level - 1, 1, true));

export default function Entry({ summary }) {
  const tickers = summary.positions.map((p) => p.ticker);
  const s = useApi("/api/entry");
  const [flags, setFlags] = useState(null);
  const [rows, setRows] = useState([]);
  const [saving, setSaving] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [prices, setPrices] = useState({});

  // server holds fcf_yield as a fraction; the UI edits it as a percent
  const fromServer = (f) => f.map((x) => ({ ticker: x.ticker, metric: x.metric, level: x.metric === "fcf_yield" ? x.level * 100 : x.level }));
  const apply = (d) => { setFlags(d.flags); setRows(fromServer(d.flags)); setPrices(d.prices); setDirty(false); };
  useEffect(() => { if (s.data) apply(s.data); }, [s.data]);

  // refresh live prices and flags every minute (the server caches quotes for 60 seconds)
  useEffect(() => {
    const id = setInterval(() => { if (!dirty) fetch("/api/entry").then((r) => r.json()).then(apply).catch(() => {}); }, 60000);
    return () => clearInterval(id);
  }, [dirty]);

  const send = async (url, method, body) => {
    setSaving(true);
    const r = await fetch(url, { method, headers: { "Content-Type": "application/json" }, body: body && JSON.stringify(body) });
    const d = await r.json();
    setSaving(false);
    if (r.ok) apply(d);
  };
  const save = () => send("/api/entry", "PUT", rows.filter((r) => r.level !== "" && !Number.isNaN(+r.level)).map((r) => ({ ...r, level: r.metric === "fcf_yield" ? r.level / 100 : +r.level })));
  const edit = (i, patch) => { setRows(rows.map((r, j) => (j === i ? { ...r, ...patch } : r))); setDirty(true); };
  const cur = (r) => flags?.find((f) => f.ticker === r.ticker && f.metric === r.metric);
  const hits = (flags || []).filter((f) => f.status === "REACHED");
  const anyLive = Object.values(prices).some((p) => p.live);

  return (
    <>
      <PageHead title="Entry signals" right={anyLive ? <Pill kind="pos">Live quotes</Pill> : <Pill>Last close</Pill>}>
        Set the price or valuation level you would act at for each stock. The dashboard flags it when the level is reached, and shows price and volume so you can judge the timing.
      </PageHead>
      <Load s={s}>
        {() => (
          <>
            {flags?.length > 0 && (
              <div className={`callout ${hits.length ? "ok" : "info"}`} style={{ marginBottom: 16 }}>
                <b>{hits.length ? `${hits.length} reached` : "None reached"}</b>
                <span>{hits.length ? hits.map((h) => `${h.ticker} ${h.metric}`).join(", ") : `${flags.length} level(s) set; none triggered at current prices.`}</span>
              </div>
            )}
            <TrendCard tickers={tickers} flags={flags || []} prices={prices} />
            <Card
              title="Your levels"
              sub="Price, P/E and P/B trigger at or below the level; FCF yield triggers at or above it. Valuation ratios are re-based to the current price. Saved in a small SQLite table."
              right={<div className="row">
                <button className="btn" onClick={() => send("/api/entry/suggest", "POST")} disabled={saving}>Suggest: price 10% below current</button>
                <button className="btn primary" onClick={save} disabled={saving || !dirty}>{saving ? "Saving..." : "Save levels"}</button>
              </div>}
            >
              {rows.length === 0 && <div className="empty">No levels yet. Add one below, or use the suggestion button.</div>}
              {rows.length > 0 && (
                <div className="tablewrap"><table>
                  <thead><tr><th>Stock</th><th>Metric</th><th>Level</th><th className="r">Current</th><th className="r">Away</th><th>Status</th><th /></tr></thead>
                  <tbody>
                    {rows.map((r, i) => {
                      const f = cur(r);
                      const show = f && !dirty;
                      return (
                        <tr key={i}>
                          <td style={{ width: 130 }}><select className="input" value={r.ticker} onChange={(e) => edit(i, { ticker: e.target.value })}>{tickers.map((t) => <option key={t}>{t}</option>)}</select></td>
                          <td style={{ width: 170 }}><select className="input" value={r.metric} onChange={(e) => edit(i, { metric: e.target.value })}>{METRICS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></td>
                          <td style={{ width: 140 }}><input className="input" type="number" step="any" value={r.level} onChange={(e) => edit(i, { level: e.target.value })} /></td>
                          <td className="r">{show ? fmtCur(f.metric, f.current) ?? <span className="na">n/a</span> : <span className="muted">-</span>}</td>
                          <td className="r">{show ? away(f) ?? <span className="na">n/a</span> : <span className="muted">-</span>}</td>
                          <td>{show ? <Pill kind={f.status === "REACHED" ? "pos" : f.status === "waiting" ? "" : "warn"}>{f.status === "REACHED" ? "Reached" : f.status === "waiting" ? "Waiting" : "No data"}</Pill> : <span className="muted">Save to check</span>}</td>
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
              <Foot>Live price: latest Yahoo quote, delayed up to about 15 minutes and refreshed every minute while this page is open (outside market hours it is the last trade). Valuation from SEC filings, re-based to that price. {s.data.freshness} On the hosted demo the saved levels are shared by everyone who opens it.</Foot>
            </Card>
          </>
        )}
      </Load>
    </>
  );
}

function TrendCard({ tickers, flags, prices }) {
  const [t, setT] = useState(tickers[0]);
  const [w, setW] = useState("1Y");
  const s = useApi(`/api/trend/${encodeURIComponent(t)}?window=${w}`, [t, w]);
  const levels = flags.filter((f) => f.ticker === t && f.metric === "price");
  const axis = { tick: { fontSize: 12, fill: "var(--muted)" }, stroke: "var(--line)", tickLine: false };
  const tip = { contentStyle: { background: "var(--card)", border: "1px solid var(--line)", borderRadius: 8, fontSize: 13, boxShadow: "none" } };
  return (
    <Card title="Price and volume" right={<Seg value={w} onChange={setW} options={["1M", "3M", "6M", "1Y", "3Y"]} />}>
      <div className="chips" style={{ margin: "12px 0 18px" }}>{tickers.map((x) => <button key={x} className={`chip ${x === t ? "on" : ""}`} onClick={() => setT(x)}>{x}</button>)}</div>
      <Load s={s}>
        {(d) => (
          <>
            <div className="quote">
              <span className="px">${num(d.last, 2)}</span>
              {d.day_change !== null && <span className={d.day_change >= 0 ? "pos" : "neg"}>{pct(d.day_change, 2, true)} today</span>}
              <span className="muted">{pct(d.period_change, 1, true)} over {w}</span>
              {d.live ? <Pill kind="pos">Live</Pill> : <Pill>Last close</Pill>}
              <span className="muted" style={{ fontSize: 12.5 }}>{d.live ? `as of ${d.live.asof}` : d.close_date}</span>
            </div>
            <div style={{ height: 280 }}>
              <ResponsiveContainer>
                <LineChart data={d.series} syncId="trend" margin={{ left: 0, right: 8, top: 8, bottom: 0 }}>
                  <CartesianGrid stroke="var(--line)" vertical={false} />
                  <XAxis dataKey="date" hide />
                  <YAxis {...axis} axisLine={false} domain={["auto", "auto"]} width={52} tickFormatter={(v) => num(v, 0)} />
                  <Tooltip {...tip} formatter={(v) => [`$${num(v, 2)}`, "Close"]} />
                  <Line isAnimationActive={false} type="monotone" dataKey="close" dot={false} stroke="var(--ink)" strokeWidth={1.8} />
                  {levels.map((l) => <ReferenceLine key={l.level} y={l.level} stroke={l.status === "REACHED" ? "#047857" : "#4f46e5"} strokeDasharray="5 4" label={{ value: `Entry ${num(l.level, 2)}`, fill: l.status === "REACHED" ? "#047857" : "#4f46e5", fontSize: 12, position: "insideBottomRight" }} />)}
                </LineChart>
              </ResponsiveContainer>
            </div>
            {d.has_volume && (
              <div style={{ height: 110 }}>
                <ResponsiveContainer>
                  <BarChart data={d.series} syncId="trend" margin={{ left: 0, right: 8, top: 0, bottom: 0 }}>
                    <XAxis dataKey="date" {...axis} minTickGap={60} tickFormatter={(v) => v.slice(0, 7)} />
                    <YAxis {...axis} axisLine={false} width={52} tickFormatter={(v) => `${(v / 1e6).toFixed(0)}m`} />
                    <Tooltip {...tip} formatter={(v) => [`${(v / 1e6).toFixed(1)}m shares`, "Volume"]} />
                    <Bar dataKey="volume" fill="var(--muted)" opacity={0.55} isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
            <Foot>Daily close and shares traded. The latest price is the most recent Yahoo quote, delayed up to about 15 minutes. Dashed line: your entry price, if set.</Foot>
          </>
        )}
      </Load>
    </Card>
  );
}
