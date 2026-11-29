import { useState } from "react";
import { Card, Delta, Foot, Load, PageHead, Pill, Table, big, num, useApi } from "../lib.jsx";

const ACTION = { NEW: "accent", BOUGHT: "pos", SOLD: "neg", EXITED: "neg", UNCHANGED: "" };

export default function Ownership({ summary }) {
  const s = useApi("/api/ownership");
  const tickers = summary.positions.map((p) => p.ticker);
  const [t, setT] = useState(tickers[0]);
  return (
    <>
      <PageHead title="Institutional ownership">Who owns our stocks and how that changed last quarter, from SEC 13F filings.</PageHead>
      <Load s={s}>
        {(d) => {
          const h = d.holders.filter((x) => x.ticker === t && x.rank !== null).sort((a, b) => a.rank - b.rank);
          const bad = d.holders.filter((x) => x.ticker === t && x.rank === null);
          const maxShares = Math.max(...h.map((x) => x.shares), 1);
          const byFiler = {};
          d.watchlist.forEach((w) => (byFiler[w.filer] = [...(byFiler[w.filer] || []), w]));
          return (
            <>
              <Card
                title="Largest holders"
                sub={h[0] ? `Quarter ending ${h[0].period} versus ${h[0].prior_period}` : ""}
                right={<div className="chips">{tickers.map((x) => <button key={x} className={`chip ${x === t ? "on" : ""}`} onClick={() => setT(x)}>{x}</button>)}</div>}
              >
                {h.length === 0 ? <div className="empty">No 13F holders found for {t} in the SEC data set.</div> : (
                  <Table
                    cols={[
                      { label: "#", render: (r) => <span className="muted">{r.rank}</span> },
                      { label: "Holder", render: (r) => <span className="tk">{r.holder}</span> },
                      { label: "Shares", right: true, render: (r) => num(r.shares, 0) },
                      { label: "", render: (r) => <div className="bar"><div style={{ width: `${(r.shares / maxShares) * 100}%` }} /></div> },
                      { label: "Prior quarter", right: true, render: (r) => (r.prior_shares ? num(r.prior_shares, 0) : <span className="na">-</span>) },
                      { label: "Change", right: true, render: (r) => (r.is_new ? <Pill kind="accent">NEW</Pill> : <Delta v={r.change_pct} />) },
                      { label: "Value", right: true, render: (r) => big(r.value_usd) },
                    ]}
                    rows={h}
                  />
                )}
                {bad.length > 0 && (
                  <div className="callout" style={{ marginTop: 14 }}>
                    <b>Excluded</b>
                    <span>{bad.map((b) => b.holder).join(", ")} reported share counts larger than the company can have outstanding, so its 13F filing is treated as erroneous and left out of the ranking.</span>
                  </div>
                )}
                <Foot>13F covers long US-listed equity positions of managers above $100m and is filed up to 45 days after quarter end. {d.freshness}</Foot>
              </Card>

              <h2 style={{ margin: "26px 0 4px", fontSize: 17 }}>Watchlist: what these funds bought and sold in our names</h2>
              <div className="muted" style={{ marginBottom: 14 }}>Latest 13F filing versus the one before, fetched directly from EDGAR. A fund with no row for a stock holds none of it.</div>
              <div className="grid g3">
                {d.watch_status.map((st) => (
                  <Card key={st.filer} className="filer">
                    <header>
                      <div><h2>{st.filer}</h2><div className="muted" style={{ fontSize: 12 }}>EDGAR: {st.edgar_name} · quarter {st.period}</div></div>
                    </header>
                    {(byFiler[st.filer] || []).length === 0 && <div className="muted" style={{ marginTop: 10 }}>No positions in our names.</div>}
                    {(byFiler[st.filer] || []).map((w) => (
                      <div className="tx" key={w.ticker}>
                        <div><span className="tk">{w.ticker}</span> <span className="muted">{num(w.shares, 0)} sh</span></div>
                        <div className="row" style={{ gap: 8 }}>
                          {w.action !== "NEW" && w.action !== "EXITED" && w.action !== "UNCHANGED" && <Delta v={w.change_pct} />}
                          <Pill kind={ACTION[w.action]}>{w.action}</Pill>
                        </div>
                      </div>
                    ))}
                  </Card>
                ))}
              </div>
            </>
          );
        }}
      </Load>
    </>
  );
}
