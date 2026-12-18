"""RSレーティング・RSラインの計算。"""
from __future__ import annotations

import numpy as np
import pandas as pd


def rs_score(close: pd.Series, weights: dict[int, float]) -> float:
    """RSスコア = Σ 重み × (N営業日前からの騰落率)。データ不足なら NaN。"""
    need = max(weights)
    if len(close) <= need:
        return float("nan")
    last = close.iloc[-1]
    score = 0.0
    for n, w in weights.items():
        past = close.iloc[-1 - n]
        if not past or pd.isna(past):
            return float("nan")
        score += w * (last / past - 1)
    return float(score)


def rs_ratings(scores: pd.Series) -> pd.Series:
    """スコアをユニバース内のパーセンタイル順位に変換し 1〜99 にする（99が最強）。"""
    s = scores.dropna()
    if len(s) == 0:
        return pd.Series(dtype=int)
    if len(s) == 1:
        return pd.Series(99, index=s.index)
    pct = (s.rank(method="average") - 1) / (len(s) - 1)   # 0〜1
    return (1 + np.floor(pct * 98 + 0.5)).astype(int).clip(1, 99)


def rs_line(close: pd.Series, bench: pd.Series) -> pd.Series:
    """RSライン = 株価 ÷ S&P500（ベンチマークは株価の日付に合わせて前日値で補完）。"""
    b = bench.reindex(close.index.union(bench.index)).ffill().reindex(close.index)
    return close / b


def rs_line_new_high(line: pd.Series, days: int = 252) -> bool:
    """当日のRSラインが直近 days 営業日（当日含む）の最高値か。"""
    s = line.dropna()
    if len(s) < days or pd.isna(line.iloc[-1]):
        return False
    return bool(s.iloc[-1] >= s.tail(days).max())


def gap_to_high(line: pd.Series, days: int = 252) -> float | None:
    """当日のRSラインが直近 days 営業日の最高値から何%下にあるか（高値更新なら0）。"""
    s = line.dropna()
    if len(s) < days or pd.isna(line.iloc[-1]):
        return None
    hi = float(s.tail(days).max())
    return max(0.0, (1 - float(s.iloc[-1]) / hi) * 100) if hi > 0 else None


def normalize(line: pd.Series, base_days: int = 252) -> pd.Series:
    """base_days 営業日前の値を 100 とする。"""
    if len(line) <= base_days:
        base = line.dropna().iloc[0]
    else:
        base = line.iloc[-1 - base_days]
        if pd.isna(base):
            base = line.dropna().iloc[0]
    return line / base * 100


def volume_ratio(volume: pd.Series, days: int = 50) -> float:
    if len(volume) < days + 1:
        return float("nan")
    avg = volume.iloc[-days - 1:-1].mean()
    return float(volume.iloc[-1] / avg) if avg > 0 else float("nan")


def split_suspect(close: pd.Series, threshold_pct: float = 40, lookback: int = 10) -> bool:
    """分割未反映の疑い: 直近で1日の変動率が閾値を超えた。"""
    ret = close.pct_change().tail(lookback).abs() * 100
    return bool((ret > threshold_pct).any())


def days_since_prev_high(line: pd.Series, days: int = 252) -> tuple[int | None, bool]:
    """当日の52週高値更新が「何営業日ぶり」か。

    前回RSラインが直近 days 営業日の高値を更新した日から当日までの営業日数を返す。
    データ内に前回の更新が見つからない場合は (遡れた日数, True) を返す（「N日以上」の意味）。
    """
    s = line.dropna()
    hi = s.rolling(days, min_periods=days).max()
    is_high = (s >= hi) & hi.notna()
    flags = is_high.to_numpy()
    n = len(flags)
    for k in range(n - 2, -1, -1):
        if flags[k]:
            return n - 1 - k, False
    valid = int(hi.notna().sum())
    return (valid - 1 if valid > 0 else None), True
