import { useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { BENCH_COLORS, COLORS, Card, Cell, Delta, Foot, Kpi, Load, PageHead, Pill, Seg, Table, num, pct, usd, useApi } from "../lib.jsx";

export default function Overview({ summary }) {
  const { positions } = summary;
  const colorOf = Object.fromEntries(positions.map((p, i) => [p.ticker, COLORS[i % COLORS.length]]));
  const ck = summary.checks;
  const bad = (ck.FAIL || 0) > 0, warn = (ck.WARN || 0) > 0;
  return (
    <>
      <PageHead title="Portfolio overview">Seven single-stock positions. Every figure is pulled by code from public sources; the source and refresh time sit under each section.</PageHead>
      <div className="grid g4">
        <Kpi label="Total market value" value={usd(summary.total_mv)} hint={`${positions.length} positions`} />
        <Kpi label="Largest position" value={pct(Math.max(...positions.map((p) => p.weight)))} hint={positions.reduce((a, b) => (b.weight > a.weight ? b : a)).name} />
        <Kpi label="Prices as of" value={summary.price_date} hint="Last close" />
        <Kpi label="Data checks" value={<span className={bad ? "neg" : warn ? "" : "pos"}>{ck.PASS || 0} passed</span>} hint={`${ck.WARN || 0} warnings, ${ck.FAIL || 0} failed`} />
      </div>
      <Card title="Allocation" sub="Share of total market value">
        <div className="stack">{positions.map((p) => <div key={p.ticker} title={`${p.ticker} ${pct(p.weight)}`} style={{ width: `${p.weight * 100}%`, background: colorOf[p.ticker] }} />)}</div>
      </Card>
      <Card title="Positions">
        <Table
          cols={[
            { label: "Stock", render: (p) => <><span className="dot" style={{ background: colorOf[p.ticker] }} /><span className="tk">{p.ticker}</span> <span className="muted">{p.name}</span></> },
            { label: "Shares", right: true, render: (p) => num(p.shares, 0) },
            { label: "Price", right: true, render: (p) => <>${num(p.price, 2)}</> },
            { label: "Market value", right: true, render: (p) => usd(p.market_value) },
            { label: "Weight", right: true, render: (p) => pct(p.weight) },
          ]}
          rows={positions}
        />
        <Foot>{summary.freshness.prices}</Foot>
      </Card>
      <Returns summary={summary} />
      <Performance colorOf={colorOf} />
    </>
  );
}

function Returns({ summary }) {
  const s = useApi("/api/returns");
  const [ref, setRef] = useState(summary.benchmarks[0].symbol);
  return (
    <Card
      title="Returns"
      sub="Total return (adjusted close) with excess return against a chosen benchmark"
      right={<Seg value={ref} onChange={setRef} options={summary.benchmarks.map((b) => [b.symbol, b.label.split(" (")[0]])} />}
    >
      <Load s={s}>
        {(d) => {
          const base = d.rows.find((r) => r.key === ref).returns;
          const pcov = d.horizons.filter((h) => d.coverage[h] < 0.999);
          return (
            <>
              <Table
                cols={[
                  { label: "", render: (r) => <span className={r.kind === "position" ? "tk" : ""}>{r.label}</span> },
                  ...d.horizons.flatMap((h) => [
                    { label: h, right: true, render: (r) => <Delta v={r.returns[h]} /> },
                  ]),
                ]}
                rows={d.rows}
                rowClass={(r) => (r.kind === "benchmark" ? "bench" : r.kind === "portfolio" ? "sep" : "")}
              />
              <h2 style={{ fontSize: 14, margin: "22px 0 4px" }}>Excess return vs {summary.benchmarks.find((b) => b.symbol === ref).label}</h2>
              <Table
                cols={[
                  { label: "", render: (r) => <span className="tk">{r.label}</span> },
                  ...d.horizons.map((h) => ({ label: h, right: true, render: (r) => <Delta v={r.returns[h] === null || base[h] === null ? null : r.returns[h] - base[h]} /> })),
                ]}
                rows={d.rows.filter((r) => r.kind !== "benchmark")}
                rowClass={(r) => (r.kind === "portfolio" ? "sep" : "")}
              />
              {pcov.length > 0 && (
                <div className="callout info" style={{ marginTop: 14 }}>
                  <b>Short history</b>
                  <span>Portfolio return covers only positions with enough history ({pcov.map((h) => `${h} ${pct(d.coverage[h], 0)}`).join(", ")}; weights renormalised). A recently listed stock shows n/a rather than an invented figure.</span>
                </div>
              )}
              <Foot>1W = 7 calendar days, 1M = one calendar month, YTD from the last close of the prior year. Benchmarks are ETF proxies because index data needs licences. {summary.freshness.prices}</Foot>
            </>
          );
        }}
      </Load>
    </Card>
  );
}

function Performance({ colorOf }) {
  const [w, setW] = useState("1Y");
  const s = useApi(`/api/performance?window=${w}`, [w]);
  return (
    <Card title="Rebased performance" sub="Each line starts at 100 at the beginning of the window (or its first available date)" right={<Seg value={w} onChange={setW} options={["6M", "1Y", "3Y"]} />}>
      <Load s={s}>
        {(d) => (
          <div style={{ height: 380 }}>
            <ResponsiveContainer>
              <LineChart data={d.series} margin={{ left: 0, right: 8, top: 8 }}>
                <CartesianGrid stroke="var(--line)" vertical={false} />
                <XAxis dataKey="date" tick={{ fontSize: 12, fill: "var(--muted)" }} minTickGap={50} tickFormatter={(v) => v.slice(0, 7)} stroke="var(--line)" />
                <YAxis tick={{ fontSize: 12, fill: "var(--muted)" }} domain={["auto", "auto"]} stroke="var(--line)" width={42} />
                <Tooltip contentStyle={{ background: "var(--card)", border: "1px solid var(--line)", borderRadius: 10 }} formatter={(v) => v?.toFixed(1)} />
                <Legend />
                {d.keys.map((k) => {
                  const b = d.benchmarks.indexOf(k);
                  return <Line key={k} type="monotone" dataKey={k} dot={false} connectNulls={false} strokeWidth={b >= 0 ? 1.6 : 2.2}
                    strokeDasharray={b >= 0 ? "5 4" : undefined} stroke={b >= 0 ? BENCH_COLORS[b] : colorOf[k]} />;
                })}
              </LineChart>
            </ResponsiveContainer>
          </div>
        )}
      </Load>
    </Card>
  );
}
