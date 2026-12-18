"""出来高（売買代金）急増ランキング。"""
from __future__ import annotations

import datetime as dt

import pandas as pd


def turnover_surge(listed: pd.DataFrame, prices: dict[str, pd.DataFrame], as_of: dt.date,
                   min_turnover: float = 5e8, avg_days: int = 100, top_n: int = 20) -> list[dict]:
    """当日の売買代金 ÷ 過去 avg_days 営業日（当日除く）の平均売買代金 が大きい順に top_n 銘柄。

    売買代金は 終値 × 出来高 で近似する。当日の売買代金が min_turnover 未満の銘柄は除外。
    """
    rows = []
    for u in listed.itertuples():
        df = prices.get(u.code)
        if df is None or len(df) < avg_days + 1 or df.index[-1].date() != as_of:
            continue
        tv = df["Close"] * df["Volume"]
        today = float(tv.iloc[-1])
        if today < min_turnover:
            continue
        avg = float(tv.iloc[-avg_days - 1:-1].mean())
        if not avg > 0:
            continue
        close = df["Close"]
        rows.append({
            "code": u.code, "name": u.name, "market": u.market, "sector": u.sector,
            "market_cap": None,
            "turnover": today,
            "turnover_ratio": today / avg,
            "close": float(close.iloc[-1]),
            "change_pct": float((close.iloc[-1] / close.iloc[-2] - 1) * 100),
        })
    rows.sort(key=lambda r: -r["turnover_ratio"])
    return rows[:top_n]
