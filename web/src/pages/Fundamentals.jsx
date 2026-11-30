import { Card, Cell, Pill, Foot, Load, PageHead, Table, big, mult, num, pct, useApi } from "../lib.jsx";

const P = (k) => (r) => <Cell v={pct(r[k])} />;
const M = (k) => (r) => <Cell v={mult(r[k])} />;
// value with a "Yahoo" tag when it was filled from Yahoo because the filings had nothing
const Y = (k, fmt) => (r) => (r.yahoo.includes(k) && r[k] !== null ? <span title="From Yahoo Finance: SEC filings lack the inputs">{fmt(r[k])} <Pill kind="warn">Yahoo</Pill></span> : <Cell v={fmt(r[k])} />);

const LABEL = { revenue_ttm: "Revenue (TTM)", ebitda_ttm: "EBITDA (TTM)", op_margin: "Operating margin", net_margin: "Net margin", fcf_ttm: "Free cash flow (TTM)",
  pe: "P/E", pb: "P/B", market_cap: "Market cap", ev_ebitda: "EV/EBITDA" };
const fmtVal = (m, v, kind) => (kind === "pp" ? pct(v) : m === "pe" || m === "pb" || m === "ev_ebitda" ? mult(v) : big(v));

// Marks a cell when Yahoo disagrees with the SEC-based figure behind it (SEC stays the primary source)
const W = (render, ...metrics) => (r) => {
  const hits = r.diffs.filter((d) => metrics.includes(d.metric) && d.preferred && d.flagged && !r.yahoo.includes(d.metric));
  return hits.length === 0 ? render(r) : (
    <span title={hits.map((d) => `Yahoo shows ${fmtVal(d.metric, d.yahoo_value, d.kind)} for ${LABEL[d.metric]} (SEC-based: ${fmtVal(d.metric, d.sec_value, d.kind)})`).join("; ")}>
      {render(r)} <Pill kind="neg">≠ Yahoo</Pill>
    </span>
  );
};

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
                  { label: "Revenue growth", right: true, render: W(P("revenue_growth"), "revenue_ttm") },
                  { label: "Gross margin", right: true, render: Y("gross_margin", pct) },
                  { label: "Operating margin", right: true, render: W(Y("op_margin", pct), "op_margin") },
                  { label: "Net margin", right: true, render: W(P("net_margin"), "net_margin") },
                  { label: "FCF margin", right: true, render: W(P("fcf_margin"), "fcf_ttm") },
                  { label: "FCF yield", right: true, render: W(P("fcf_yield"), "fcf_ttm") },
                  { label: "P/E", right: true, render: W(M("pe"), "pe") },
                  { label: "P/B", right: true, render: W(M("pb"), "pb") },
                  { label: "EV/EBITDA", right: true, render: W(Y("ev_ebitda", mult), "ev_ebitda", "ebitda_ttm") },
                  { label: "Market cap", right: true, render: W((r) => <Cell v={big(r.market_cap)} />, "market_cap") },
                  { label: "Period to", render: (r) => <span className="muted">{r.period}</span> },
                ]}
                rows={d.rows}
              />
              <Foot>Revenue growth is the latest year-to-date against the same period a year earlier. Margins, FCF yield, P/E and EV/EBITDA use trailing twelve months. Market cap is price times the share count implied by net income over diluted EPS, which handles several share classes. EV is market cap plus reported debt less cash and short-term investments (leases excluded). FCF is operating cash flow less capex. n/a means the filings do not give the inputs; nothing is estimated, and recently listed companies have no full fiscal year yet, so their P/E and FCF yield are not shown (EV/EBITDA may come from Yahoo, see below). {d.freshness}</Foot>
            </Card>
            <Card title="SEC filings versus Yahoo" sub="SEC-based figures are primary. Each is compared with Yahoo's and flagged if it differs by more than 10% (more than 2 points for margins). Where possible the comparison uses Yahoo's own quarterly statements for the same four quarters.">
              {(() => {
                const all = d.rows.flatMap((r) => r.diffs.map((x) => ({ ...x, ticker: r.ticker, note: r.diff_notes[x.metric] })));
                const main = all.filter((x) => x.preferred);
                const flagged = main.filter((x) => x.flagged).sort((a, b) => Math.abs(b.diff) - Math.abs(a.diff));
                // Yahoo's headline summary field disagrees with SEC while Yahoo's own statements agree with SEC
                const headline = all.filter((x) => !x.preferred && x.flagged && main.some((m) => m.ticker === x.ticker && m.metric === x.metric && !m.flagged));
                const period = (x) => (x.sec_period === x.yahoo_period || !x.yahoo_period ? x.sec_period : `${x.sec_period} / ${x.yahoo_period}`);
                return (
                  <>
                    <div className={`callout ${flagged.length ? "" : "ok"}`} style={{ marginBottom: 12 }}>
                      <b>{flagged.length} of {main.length}</b>
                      <span>comparisons differ beyond tolerance. Each has an explanation below, found by checking the stored data; the SEC figure is the one used throughout.</span>
                    </div>
                    {flagged.length > 0 && (
                      <Table
                        cols={[
                          { label: "Stock", render: (x) => <span className="tk">{x.ticker}</span> },
                          { label: "Metric", render: (x) => LABEL[x.metric] },
                          { label: "SEC filings", right: true, render: (x) => fmtVal(x.metric, x.sec_value, x.kind) },
                          { label: "Yahoo", right: true, render: (x) => fmtVal(x.metric, x.yahoo_value, x.kind) },
                          { label: "Difference", right: true, render: (x) => <span className="neg">{x.kind === "pp" ? `${(x.diff * 100).toFixed(1)} pts` : pct(x.diff, 0, true)}</span> },
                          { label: "Period (SEC / Yahoo)", render: (x) => <span className="muted">{period(x)}</span> },
                          { label: "Why", render: (x) => <span style={{ whiteSpace: "normal", display: "inline-block", minWidth: 320 }}>{x.note || <span className="muted">Not yet explained</span>}</span> },
                        ]}
                        rows={flagged}
                      />
                    )}
                    {headline.length > 0 && (
                      <div className="callout info" style={{ marginTop: 14 }}>
                        <b>Yahoo's summary fields</b>
                        <span>Yahoo's one-line summary figures for {[...new Set(headline.map((x) => LABEL[x.metric]))].join(", ")} disagree with the SEC figures for {[...new Set(headline.map((x) => x.ticker))].join(", ")}, but Yahoo's own quarterly statements for the same four quarters agree with SEC, so those are not flagged above. The summary fields are the unreliable side.</span>
                      </div>
                    )}
                    <Foot>Compared where both sources have a figure: revenue, EBITDA, operating and net margin, free cash flow, P/E, P/B, market cap and EV/EBITDA. Figures filled in from Yahoo (tagged above) are not compared with themselves. The Period column shows each side's latest quarter when they differ.</Foot>
                  </>
                );
              })()}
            </Card>
            {d.rows.some((r) => r.yahoo.length > 0) && (
              <Card title="Figures taken from Yahoo" sub="Used only where SEC filings do not give the inputs; every other figure is built from SEC data">
                <div className="grid g2">
                  {d.rows.some((r) => r.yahoo.includes("gross_margin")) && (
                    <div className="callout info"><b>Gross margin</b><span>{d.rows.filter((r) => r.yahoo.includes("gross_margin")).map((r) => r.ticker).join(", ")}: these companies do not report a gross-profit line, so Yahoo's figure (revenue less its own measure of cost of revenue) is shown. Definitions differ by company, so compare across names with care.</span></div>
                  )}
                  {d.rows.flatMap((r) => Object.entries(r.yahoo_notes).map(([m, n]) => (
                    <div className="callout info" key={r.ticker + m}><b>{r.ticker} {m === "ev_ebitda" ? "EV/EBITDA" : "operating margin"}</b><span>{n}</span></div>
                  )))}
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
