import { useState } from "react";
import { Card, Foot, Kpi, Load, PageHead, Pill, Table, num, useApi } from "../lib.jsx";

const CODES = { P: "Purchase", S: "Sale", A: "Award", M: "Option exercise", F: "Tax withholding", G: "Gift", D: "Disposal to issuer", C: "Conversion" };

export default function Filings({ summary }) {
  const tickers = summary.positions.map((p) => p.ticker);
  const [t, setT] = useState(tickers[0]);
  const s = useApi(`/api/filings/${encodeURIComponent(t)}`, [t]);
  return (
    <>
      <PageHead title="Filings & insider activity" right={<div className="chips">{tickers.map((x) => <button key={x} className={`chip ${x === t ? "on" : ""}`} onClick={() => setT(x)}>{x}</button>)}</div>}>
        Recent 8-K, 10-Q and 10-K filings and Form 4 insider transactions straight from SEC EDGAR.
      </PageHead>
      <Load s={s}>
        {(d) => {
          const buys = d.form4.filter((x) => x.code === "P").length, sells = d.form4.filter((x) => x.code === "S").length;
          return (
            <>
              <Card title="Recent filings">
                {d.filings.length === 0 ? <div className="empty">No filings found.</div> : (
                  <Table
                    cols={[
                      { label: "Form", render: (r) => <Pill kind={r.form.startsWith("8") ? "" : "accent"}>{r.form}</Pill> },
                      { label: "Filed", render: (r) => r.filing_date },
                      { label: "Period", render: (r) => <span className="muted">{r.report_date || "-"}</span> },
                      { label: "Description", render: (r) => <span style={{ whiteSpace: "normal" }}>{r.description}</span> },
                      { label: "", right: true, render: (r) => <a href={r.url} target="_blank" rel="noreferrer">Open ↗</a> },
                    ]}
                    rows={d.filings}
                  />
                )}
                <Foot>{d.freshness}</Foot>
              </Card>
              <div className="grid g4" style={{ marginTop: 16 }}>
                <Kpi label="Open-market buys" value={<span className="pos">{buys}</span>} hint="Code P in recent filings" />
                <Kpi label="Open-market sales" value={<span className="neg">{sells}</span>} hint="Code S in recent filings" />
              </div>
              <Card title="Form 4 insider transactions" sub="Non-derivative transactions in the most recent Form 4 filings">
                {d.form4.length === 0 ? <div className="empty">No Form 4 transactions found.</div> : (
                  <Table
                    cols={[
                      { label: "Date", render: (r) => r.tx_date },
                      { label: "Insider", render: (r) => <span className="tk">{r.insider}</span> },
                      { label: "Role", render: (r) => <span className="muted">{r.role || "-"}</span> },
                      { label: "Type", render: (r) => <Pill kind={r.code === "P" ? "pos" : r.code === "S" ? "neg" : ""}>{CODES[r.code] || r.code}</Pill> },
                      { label: "Shares", right: true, render: (r) => num(r.shares, 0) },
                      { label: "Price", right: true, render: (r) => (r.price ? `$${num(r.price, 2)}` : <span className="na">-</span>) },
                      { label: "Owned after", right: true, render: (r) => num(r.owned_after, 0) },
                      { label: "", right: true, render: (r) => <a href={r.url} target="_blank" rel="noreferrer">Open ↗</a> },
                    ]}
                    rows={d.form4}
                  />
                )}
                <Foot>Awards, option exercises, tax withholding and gifts are not discretionary trades; open-market purchases and sales are the informative ones. {d.freshness_form4}</Foot>
              </Card>
            </>
          );
        }}
      </Load>
    </>
  );
}
