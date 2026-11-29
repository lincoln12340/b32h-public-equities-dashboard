import { Card, Cell, Pill, Foot, Load, PageHead, Table, big, mult, num, pct, useApi } from "../lib.jsx";

const P = (k) => (r) => <Cell v={pct(r[k])} />;
const M = (k) => (r) => <Cell v={mult(r[k])} />;

export default function Fundamentals() {
  const s = useApi("/api/fundamentals");
  return (
    <>
      <PageHead title="Fundamentals & valuation">Growth, margins, cash generation and multiples from company filings (SEC XBRL), with a note where reported earnings mislead.</PageHead>
      <Load s={s}>
        {(d) => (
          <>
            <Card title="Key metrics">
              <Table
                cols={[
                  { label: "Stock", render: (r) => <span className="tk">{r.ticker}</span> },
                  { label: "Revenue growth", right: true, render: P("revenue_growth") },
                  { label: "Gross margin", right: true, render: P("gross_margin") },
                  { label: "Operating margin", right: true, render: P("op_margin") },
                  { label: "Net margin", right: true, render: P("net_margin") },
                  { label: "FCF margin", right: true, render: P("fcf_margin") },
                  { label: "FCF yield", right: true, render: P("fcf_yield") },
                  { label: "P/E", right: true, render: M("pe") },
                  { label: "P/B", right: true, render: M("pb") },
                  { label: "EV/EBITDA", right: true, render: (r) => (r.ev_ebitda_source ? <span title={r.ev_ebitda_source}>{mult(r.ev_ebitda)} <Pill kind="warn">Yahoo</Pill></span> : <Cell v={mult(r.ev_ebitda)} />) },
                  { label: "Market cap", right: true, render: (r) => <Cell v={big(r.market_cap)} /> },
                  { label: "Period to", render: (r) => <span className="muted">{r.period}</span> },
                ]}
                rows={d.rows}
              />
              <Foot>Revenue growth is the latest year-to-date against the same period a year earlier. Margins, FCF yield, P/E and EV/EBITDA use trailing twelve months. Market cap is price times the share count implied by net income over diluted EPS, which handles several share classes. EV is market cap plus reported debt less cash and short-term investments (leases excluded). FCF is operating cash flow less capex. n/a means the filings do not give the inputs; nothing is estimated, and recently listed companies have no full fiscal year yet, so their P/E and FCF yield are not shown (EV/EBITDA may come from Yahoo, see below). {d.freshness}</Foot>
            </Card>
            {d.rows.some((r) => r.ev_ebitda_note) && (
              <Card title="EV/EBITDA taken from Yahoo" sub="Used only where SEC filings do not give the inputs; all other EV/EBITDA figures are built from SEC data">
                <div className="grid g2">
                  {d.rows.filter((r) => r.ev_ebitda_note).map((r) => (
                    <div className="callout info" key={r.ticker}><b>{r.ticker}</b><span>{r.ev_ebitda_note}</span></div>
                  ))}
                </div>
                <Foot>Where both exist, Yahoo's EBITDA is checked against the SEC-derived figure on the Data quality page. {d.freshness_yahoo}</Foot>
              </Card>
            )}
            <Card title="Where reported earnings mislead" sub="Read these before leaning on P/E">
              <div className="grid g2">
                {d.rows.filter((r) => r.note).map((r) => (
                  <div className="callout" key={r.ticker}><b>{r.ticker}</b><span>{r.note}{r.ticker === "BRK.A" && r.pb ? ` Price-to-book is currently ${num(r.pb, 2)}x.` : ""}</span></div>
                ))}
              </div>
            </Card>
          </>
        )}
      </Load>
    </>
  );
}
