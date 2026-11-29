import { useEffect, useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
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
      <PageHead title="Entry signals" right={anyLive ? <Pill kind="pos">● Live quotes</Pill> : <Pill>Last close</Pill>}>
        Set the price or valuation level you would act at for each stock. The dashboard flags it when the level is reached, and shows the trend so you can judge the timing.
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
  return (
    <Card
      title="Price trend"
      sub="Daily close with 50 and 200-day moving averages; your price levels are drawn as dashed lines"
      right={<div className="row"><Seg value={w} onChange={setW} options={["3M", "6M", "1Y", "3Y"]} /></div>}
    >
      <div className="chips" style={{ marginBottom: 14 }}>{tickers.map((x) => <button key={x} className={`chip ${x === t ? "on" : ""}`} onClick={() => setT(x)}>{x}</button>)}</div>
      <Load s={s}>
        {(d) => {
          const st = d.stats;
          const sign = (v) => (v === null ? null : <span className={v >= 0 ? "pos" : "neg"}>{pct(v, 1, true)}</span>);
          return (
            <>
              <div className="row" style={{ marginBottom: 6, gap: 18 }}>
                <div><span style={{ fontSize: 26, fontWeight: 700 }}>${num(d.last, 2)}</span> {d.live ? <Pill kind="pos">● live</Pill> : <Pill>last close</Pill>}</div>
                <span className="muted">{d.live ? `quote as of ${d.live.asof}` : `close ${d.close_date}`}</span>
              </div>
              <div style={{ height: 340 }}>
                <ResponsiveContainer>
                  <LineChart data={d.series} margin={{ left: 0, right: 8, top: 8 }}>
                    <CartesianGrid stroke="var(--line)" vertical={false} />
                    <XAxis dataKey="date" tick={{ fontSize: 12, fill: "var(--muted)" }} minTickGap={50} tickFormatter={(v) => v.slice(0, 7)} stroke="var(--line)" />
                    <YAxis tick={{ fontSize: 12, fill: "var(--muted)" }} domain={["auto", "auto"]} stroke="var(--line)" width={54} tickFormatter={(v) => num(v, 0)} />
                    <Tooltip contentStyle={{ background: "var(--card)", border: "1px solid var(--line)", borderRadius: 10 }} formatter={(v) => (v === null ? "-" : num(v, 2))} />
                    <Legend />
                    <Line isAnimationActive={false} type="monotone" dataKey="close" name="Close" dot={false} stroke="#3b5bdb" strokeWidth={2.2} />
                    <Line isAnimationActive={false} type="monotone" dataKey="ma50" name="50-day avg" dot={false} stroke="#f08c00" strokeWidth={1.4} connectNulls={false} />
                    <Line isAnimationActive={false} type="monotone" dataKey="ma200" name="200-day avg" dot={false} stroke="#868e96" strokeWidth={1.4} connectNulls={false} />
                    <ReferenceLine y={d.last} stroke="#0ca678" strokeDasharray="2 3" label={{ value: "now", fill: "#0ca678", fontSize: 12, position: "insideTopRight" }} />
                    {levels.map((l) => <ReferenceLine key={l.level} y={l.level} stroke={l.status === "REACHED" ? "#15803d" : "#e64980"} strokeDasharray="6 4" label={{ value: `entry ${num(l.level, 2)}`, fill: "#e64980", fontSize: 12, position: "insideBottomRight" }} />)}
                  </LineChart>
                </ResponsiveContainer>
              </div>
              <div className="grid g4" style={{ marginTop: 14 }}>
                <div><div className="muted">52-week range</div>
                  <div className="bar" style={{ margin: "8px 0 4px", height: 8 }}><div style={{ width: `${(st.range_pos ?? 0) * 100}%` }} /></div>
                  <div className="muted" style={{ fontSize: 12 }}>${num(st.low_52w, 2)} to ${num(st.high_52w, 2)} · {sign(st.pct_from_high)} from high</div></div>
                <div><div className="muted">Versus 50-day / 200-day average</div>
                  <div style={{ fontWeight: 600, marginTop: 4 }}>{sign(st.vs_ma50) ?? "n/a"} / {sign(st.vs_ma200) ?? "n/a"}</div>
                  <div className="muted" style={{ fontSize: 12 }}>{st.ma_cross ?? "needs 200 days of history"}</div></div>
                <div><div className="muted">Momentum</div>
                  <div style={{ fontWeight: 600, marginTop: 4 }}>1M {sign(st.ret_1m) ?? "n/a"} · 3M {sign(st.ret_3m) ?? "n/a"}</div>
                  <div className="muted" style={{ fontSize: 12 }}>RSI(14) {st.rsi14 === null ? "n/a" : num(st.rsi14, 0)}{st.rsi14 !== null && st.rsi14 < 30 ? " · oversold" : st.rsi14 > 70 ? " · overbought" : ""}</div></div>
                <div><div className="muted">Your price level</div>
                  <div style={{ fontWeight: 600, marginTop: 4 }}>{levels.length ? levels.map((l) => `$${num(l.level, 2)}`).join(", ") : "not set"}</div>
                  <div className="muted" style={{ fontSize: 12 }}>{levels.length ? levels.map((l) => `${pct(d.last / l.level - 1, 1, true)} vs level`).join(", ") : "add one below"}</div></div>
              </div>
              <Foot>History from stored daily closes ({st.days_of_history} days; a recently listed stock has too little for the 200-day average). Moving averages and RSI are simple trend indicators, not forecasts.</Foot>
            </>
          );
        }}
      </Load>
    </Card>
  );
}
