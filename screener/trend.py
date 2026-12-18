"""トレンドテンプレート（上昇トレンド判定）。"""
from __future__ import annotations

import pandas as pd


def trend_template(df: pd.DataFrame, cfg: dict | None = None) -> bool:
    """以下をすべて満たせば True。

    - 終値 > 50日線 > 100日線 > 200日線
    - 200日線が1か月（ma200_up_days 営業日）以上上向き = 当日の200日線 > N営業日前の200日線
    - 52週安値から +30% 以上、52週高値から −25% 以内（高値・安値は日中の値）
    """
    c = cfg or {}
    up_days = int(c.get("ma200_up_days", 21))
    above_low = float(c.get("above_52w_low_pct", 30))
    within_high = float(c.get("within_52w_high_pct", 25))
    close = df["Close"]
    if len(close) < 200 + up_days:
        return False
    ma50 = close.rolling(50).mean()
    ma100 = close.rolling(100).mean()
    ma200 = close.rolling(200).mean()
    last = close.iloc[-1]
    if not (last > ma50.iloc[-1] > ma100.iloc[-1] > ma200.iloc[-1]):
        return False
    if not (ma200.iloc[-1] > ma200.iloc[-1 - up_days]):
        return False
    low52 = df["Low"].tail(252).min()
    high52 = df["High"].tail(252).max()
    if not (last >= low52 * (1 + above_low / 100)):
        return False
    if not (last >= high52 * (1 - within_high / 100)):
        return False
    return True
