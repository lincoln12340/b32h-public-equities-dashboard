import { useEffect, useState } from "react";

export const COLORS = ["#3b5bdb", "#0ca678", "#f08c00", "#e64980", "#7048e8", "#15aabf", "#82c91e"];
export const BENCH_COLORS = ["#868e96", "#adb5bd", "#495057"];

export const isNil = (v) => v === null || v === undefined || Number.isNaN(v);
export const pct = (v, d = 1, sign = false) => (isNil(v) ? null : `${sign && v > 0 ? "+" : ""}${(v * 100).toFixed(d)}%`);
export const num = (v, d = 1) => (isNil(v) ? null : v.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }));
export const mult = (v) => (isNil(v) ? null : `${v.toFixed(1)}x`);
export const usd = (v) => (isNil(v) ? null : `${v < 0 ? "-" : ""}$${Math.abs(v).toLocaleString("en-US", { maximumFractionDigits: 0 })}`);
export const big = (v) => {
  if (isNil(v)) return null;
  const a = Math.abs(v), s = v < 0 ? "-" : "";
  return a >= 1e12 ? `${s}$${(a / 1e12).toFixed(2)}tn` : a >= 1e9 ? `${s}$${(a / 1e9).toFixed(1)}bn` : `${s}$${(a / 1e6).toFixed(1)}m`;
};

/** Fetch JSON from the API with loading and error state. `deps` re-fetches. */
export function useApi(url, deps = []) {
  const [state, set] = useState({ data: null, error: null, loading: true });
  useEffect(() => {
    let live = true;
    set((s) => ({ ...s, loading: true }));
    fetch(url)
      .then((r) => (r.ok ? r.json() : r.json().then((j) => Promise.reject(new Error(j.detail || r.statusText)))))
      .then((data) => live && set({ data, error: null, loading: false }))
      .catch((error) => live && set({ data: null, error, loading: false }));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [url, ...deps]);
  return state;
}

export function Load({ s, children }) {
  if (s.loading && !s.data) return <div className="loading">Loading...</div>;
  if (s.error) return <div className="callout bad"><b>Could not load data</b><span>{s.error.message}</span></div>;
  return children(s.data);
}

export const Na = () => <span className="na">n/a</span>;
export const Cell = ({ v }) => (v === null || v === undefined ? <Na /> : v);
export const Delta = ({ v, d = 1, plain = false }) =>
  isNil(v) ? <Na /> : <span className={plain ? "" : v >= 0 ? "pos" : "neg"}>{pct(v, d, true)}</span>;

export function Card({ title, sub, right, children, className = "" }) {
  return (
    <section className={`card ${className}`}>
      {(title || right) && (
        <div className="card-top">
          <div>{title && <h2>{title}</h2>}{sub && <div className="sub">{sub}</div>}</div>
          {right}
        </div>
      )}
      {children}
    </section>
  );
}

export const Kpi = ({ label, value, hint }) => (
  <div className="card kpi"><div className="label">{label}</div><div className="value">{value}</div>{hint && <div className="hint">{hint}</div>}</div>
);

export function Seg({ value, onChange, options }) {
  return (
    <div className="seg">
      {options.map((o) => {
        const [v, l] = Array.isArray(o) ? o : [o, o];
        return <button key={v} className={v === value ? "on" : ""} onClick={() => onChange(v)}>{l}</button>;
      })}
    </div>
  );
}

export const Foot = ({ children }) => <div className="foot"><span>ⓘ</span><span>{children}</span></div>;

export function Table({ cols, rows, rowClass }) {
  return (
    <div className="tablewrap">
      <table>
        <thead><tr>{cols.map((c) => <th key={c.label} className={c.right ? "r" : ""}>{c.label}</th>)}</tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className={rowClass ? rowClass(r) : ""}>
              {cols.map((c) => <td key={c.label} className={c.right ? "r" : ""}>{c.render(r)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export const Pill = ({ kind = "", children }) => <span className={`pill ${kind}`}>{children}</span>;
export const PageHead = ({ title, children, right }) => (
  <div className="head"><div><h1>{title}</h1>{children && <p>{children}</p>}</div>{right}</div>
);
