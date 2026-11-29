"""Risk analytics from stored daily prices: concentration, volatility, beta, drawdown, correlation, stress test."""
import numpy as np
import pandas as pd

import metrics

TRADING_DAYS = 252
WINDOW = TRADING_DAYS * 3  # up to three years of daily returns


def daily_returns(con, symbols) -> pd.DataFrame:
    cols = {s: metrics.price_series(con, s) for s in symbols}
    prices = pd.DataFrame({s: v for s, v in cols.items() if len(v)})
    return prices.pct_change(fill_method=None).iloc[1:].tail(WINDOW)


def concentration(weights: pd.Series) -> dict:
    w = weights.dropna().sort_values(ascending=False)
    hhi = float((w ** 2).sum())
    return {"top1": float(w.iloc[0]), "top3": float(w.iloc[:3].sum()), "hhi": hhi, "effective_n": 1 / hhi}


def max_drawdown(r: pd.Series) -> float:
    wealth = (1 + r.dropna()).cumprod()
    return float((wealth / wealth.cummax() - 1).min()) if len(wealth) else np.nan


def beta(r: pd.Series, bench: pd.Series) -> float:
    both = pd.concat([r, bench], axis=1).dropna()
    if len(both) < 60:
        return np.nan
    return float(both.cov().iloc[0, 1] / both.iloc[:, 1].var())


def stats_table(rets: pd.DataFrame, bench_cols: dict) -> pd.DataFrame:
    """Per-column stats. bench_cols = {'S&P 500': 'SPY', 'Nasdaq 100': 'QQQ'}."""
    rows = []
    for c in rets.columns:
        r = rets[c].dropna()
        row = {"symbol": c, "days": len(r), "vol_ann": r.std() * np.sqrt(TRADING_DAYS) if len(r) > 20 else np.nan,
               "max_drawdown": max_drawdown(r)}
        for label, b in bench_cols.items():
            row[f"beta_{label}"] = beta(rets[c], rets[b]) if b in rets else np.nan
        rows.append(row)
    return pd.DataFrame(rows).set_index("symbol")


def portfolio_series(rets: pd.DataFrame, weights: pd.Series) -> pd.Series:
    """Daily return of the portfolio at fixed current weights, over dates where every selected position has data."""
    cols = [c for c in weights.index if c in rets]
    r = rets[cols].dropna()
    w = weights[cols] / weights[cols].sum()
    return (r * w).sum(axis=1)


def stress(weights_mv: pd.Series, betas: pd.Series, shock: float) -> pd.DataFrame:
    """Linear stress: position P&L = market value x beta to the shocked index x shock. Positions without a beta are shown, not guessed."""
    df = pd.DataFrame({"market_value": weights_mv, "beta": betas})
    df["pnl"] = df.market_value * df.beta * shock
    df["pnl_pct_of_position"] = df.beta * shock
    return df
