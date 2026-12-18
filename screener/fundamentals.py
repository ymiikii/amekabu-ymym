"""決算データ（Yahoo Finance）。抽出銘柄だけ取得する。"""
from __future__ import annotations

import logging

import pandas as pd
import yfinance as yf

log = logging.getLogger(__name__)


def op_income_yoy(code: str) -> dict:
    """直近四半期の営業利益の前年同期比。

    戻り値: {"yoy": 成長率% or None, "label": 表示用文字列, "period": "YYYY-MM"(直近四半期末)}
    """
    out = {"yoy": None, "label": "-", "period": None}
    try:
        q = yf.Ticker(code).quarterly_income_stmt
    except Exception as e:  # noqa: BLE001
        log.warning("%s 決算取得失敗: %s", code, e)
        return out
    if q is None or q.empty or "Operating Income" not in q.index:
        return out
    oi = q.loc["Operating Income"].dropna()
    if oi.empty:
        return out
    oi.index = pd.to_datetime(oi.index)
    oi = oi.sort_index()
    cur_date, cur = oi.index[-1], float(oi.iloc[-1])
    out["period"] = cur_date.strftime("%Y-%m")
    # 前年同期 = 約1年前（±20日）の四半期
    target = cur_date - pd.DateOffset(years=1)
    prev = oi[(oi.index >= target - pd.Timedelta(days=20)) & (oi.index <= target + pd.Timedelta(days=20))]
    if prev.empty:
        out["label"] = "比較不可"
        return out
    p = float(prev.iloc[-1])
    if p > 0 and cur < 0:
        out["yoy"] = -100.0           # 並べ替え・色分け用（表示は文字）
        out["label"] = "赤字転落"
    elif p > 0:
        out["yoy"] = (cur / p - 1) * 100
        out["label"] = f"{out['yoy']:+.0f}%"
    elif cur > 0:
        out["yoy"] = 100.0            # 色分け用（表示は文字）
        out["label"] = "黒字転換"
    else:
        out["label"] = "赤字"
    return out
