import { useState } from "react";
import { Card, Cell, Delta, Foot, Kpi, Load, PageHead, Seg, Table, num, pct, usd, useApi } from "../lib.jsx";

// diverging colour for correlation: blue (negative) - white - orange/red (positive)
const heat = (v) => {
  if (v === null) return "transparent";
  const a = Math.min(Math.abs(v), 1);
  return v >= 0 ? `rgba(59, 91, 219, ${0.08 + a * 0.75})` : `rgba(230, 73, 128, ${0.08 + a * 0.75})`;
};

export default function Risk({ summary }) {
  const syms = summary.positions.map((p) => p.symbol);
  const [excl, setExcl] = useState("auto");
  const [index, setIndex] = useState("QQQ");
  const [shock, setShock] = useState(-20);
  const s = useApi(`/api/risk?exclude=${excl}&index=${index}&shock=${shock / 100}`, [excl, index, shock]);
  const toggle = (sym, current) => {
    const set = new Set(current);
    set.has(sym) ? set.delete(sym) : set.add(sym);
    setExcl(set.size ? [...set].join(",") : ",");
  };
  return (
    <>
      <PageHead title="Risk">Concentration, volatility, beta to the S&P 500 and Nasdaq 100 (ETF proxies), correlation, drawdown, and a simple stress test.</PageHead>
      <Load s={s}>
        {(d) => {
          const c = d.concentration;
          const st = d.stress;
          return (
            <>
              <div className="grid g4">
                <Kpi label="Largest position" value={pct(c.top1)} />
                <Kpi label="Top 3 positions" value={pct(c.top3)} />
                <Kpi label="Concentration (HHI)" value={num(c.hhi, 3)} hint="1.0 = one stock" />
                <Kpi label="Effective positions" value={num(c.effective_n, 1)} hint="of 7 held" />
              </div>
              <Card title="Volatility, beta and drawdown" sub="Daily returns, up to three years. Volatility annualised.">
                <div className="row" style={{ marginBottom: 12 }}>
                  <span className="muted">Portfolio statistics exclude (short history):</span>
                  <div className="chips">
                    {summary.positions.map((p) => (
                      <button key={p.symbol} className={`chip ${d.excluded.includes(p.symbol) ? "on" : ""}`} onClick={() => toggle(p.symbol, d.excluded)}>{p.ticker}</button>
                    ))}
                  </div>
                </div>
                <Table
                  cols={[
                    { label: "", render: (r) => <span className={r.kind === "benchmark" ? "muted" : "tk"}>{r.name}</span> },
                    { label: "Volatility", right: true, render: (r) => <Cell v={pct(r.vol)} /> },
                    { label: "Max drawdown", right: true, render: (r) => <Delta v={r.max_dd} plain /> },
                    { label: "Beta S&P 500", right: true, render: (r) => <Cell v={num(r.beta_sp, 2)} /> },
                    { label: "Beta Nasdaq 100", right: true, render: (r) => <Cell v={num(r.beta_ndx, 2)} /> },
                    { label: "Days", right: true, render: (r) => <span className="muted">{r.days}</span> },
                  ]}
                  rows={d.stats}
                  rowClass={(r) => (r.kind === "portfolio" ? "sep" : r.kind === "benchmark" ? "bench" : "")}
                />
                <Foot>Beta is covariance with the ETF proxy divided by its variance. Max drawdown is the worst peak-to-trough fall over the same window. A short history (days column) makes figures less reliable. {d.freshness}</Foot>
              </Card>
              <div className="grid g2">
                <Card title="Correlation of daily returns">
                  <div className="heat" style={{ gridTemplateColumns: `60px repeat(${d.corr.labels.length}, 1fr)` }}>
                    <div />
                    {d.corr.labels.map((l) => <div key={l} className="hd">{l}</div>)}
                    {d.corr.matrix.map((row, i) => (
                      <>
                        <div key={"l" + i} className="hd" style={{ textAlign: "left" }}>{d.corr.labels[i]}</div>
                        {row.map((v, j) => <div key={i + "-" + j} className="cell" style={{ background: heat(v) }}>{v === null ? "" : v.toFixed(2)}</div>)}
                      </>
                    ))}
                  </div>
                </Card>
                <Card title="Stress test" sub="What if the index falls?">
                  <div className="row" style={{ marginBottom: 12 }}>
                    <Seg value={index} onChange={setIndex} options={[["QQQ", "Nasdaq 100"], ["SPY", "S&P 500"]]} />
                    <b style={{ marginLeft: "auto", fontSize: 18 }}>{shock}%</b>
                  </div>
                  <input className="slider" type="range" min={-50} max={0} step={1} value={shock} onChange={(e) => setShock(+e.target.value)} />
                  <div style={{ margin: "16px 0" }}>
                    <div className="muted">Estimated portfolio loss</div>
                    <div className="neg" style={{ fontSize: 28, fontWeight: 700 }}>{usd(st.total_pnl)} <span style={{ fontSize: 16 }}>({pct(st.covered_mv ? st.total_pnl / st.covered_mv : null, 1, true)})</span></div>
                  </div>
                  <Table
                    cols={[
                      { label: "Stock", render: (r) => <span className="tk">{r.ticker}</span> },
                      { label: "Beta", right: true, render: (r) => <Cell v={num(r.beta, 2)} /> },
                      { label: "P&L", right: true, render: (r) => (r.pnl === null ? <Cell v={null} /> : <span className="neg">{usd(r.pnl)}</span>) },
                    ]}
                    rows={st.rows}
                  />
                  <Foot>Linear estimate: market value x beta x shock. A recent listing has a short, noisy beta, and real falls are not linear.</Foot>
                </Card>
              </div>
            </>
          );
        }}
      </Load>
    </>
  );
}
