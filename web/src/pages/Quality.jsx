import { useState } from "react";
import { Card, Foot, Load, PageHead, Pill, Seg, Table, num, useApi } from "../lib.jsx";

const KIND = { PASS: "pos", WARN: "warn", FAIL: "neg", ok: "pos", gap: "warn" };
const ICON = { PASS: "✓", WARN: "!", FAIL: "✕" };

export default function Quality() {
  const s = useApi("/api/quality");
  const [area, setArea] = useState("all");
  return (
    <>
      <PageHead title="Data quality">Every figure carries its source and refresh time. These checks confirm the numbers tie, and any gap in the sources is listed rather than filled in.</PageHead>
      <Load s={s}>
        {(d) => {
          const areas = ["all", ...new Set(d.refresh.map((r) => r.area))];
          const log = d.refresh.filter((r) => area === "all" || r.area === area);
          const f = d.checks.filter((c) => c.status === "FAIL").length, w = d.checks.filter((c) => c.status === "WARN").length;
          return (
            <>
              <div className={`callout ${f ? "bad" : w ? "" : "ok"}`} style={{ marginBottom: 16 }}>
                <b>{d.checks.length - f - w} of {d.checks.length} passed</b><span>{w} warning(s), {f} failure(s). Last run {d.checks[0]?.run_at}.</span>
              </div>
              <Card title="Reconciliation checks">
                {d.checks.map((c) => (
                  <div className="tx" key={c.check_name}>
                    <div style={{ minWidth: 0 }}><div style={{ fontWeight: 600 }}>{c.check_name}</div><div className="muted" style={{ whiteSpace: "normal" }}>{c.detail}</div></div>
                    <Pill kind={KIND[c.status]}>{ICON[c.status]} {c.status}</Pill>
                  </div>
                ))}
              </Card>
              <Card title="Sources and last refresh" right={<Seg value={area} onChange={setArea} options={areas} />}>
                <Table
                  cols={[
                    { label: "Area", render: (r) => r.area },
                    { label: "Item", render: (r) => <span className="tk">{r.item}</span> },
                    { label: "Source", render: (r) => <span className="muted">{r.source}</span> },
                    { label: "Refreshed", render: (r) => r.refreshed_at },
                    { label: "Status", render: (r) => <Pill kind={KIND[r.status]}>{r.status}</Pill> },
                    { label: "Note", render: (r) => <span className="muted">{r.note}</span> },
                  ]}
                  rows={log}
                />
              </Card>
              <Card title="Stored raw responses" sub="Every response is kept untouched so any figure can be traced back">
                <Table
                  cols={[
                    { label: "Source", render: (r) => r.source }, { label: "Files", right: true, render: (r) => r.files },
                    { label: "Size (MB)", right: true, render: (r) => num(r.mb, 1) }, { label: "Last fetched", render: (r) => r.last_fetched },
                  ]}
                  rows={d.raw}
                />
              </Card>
            </>
          );
        }}
      </Load>
    </>
  );
}
