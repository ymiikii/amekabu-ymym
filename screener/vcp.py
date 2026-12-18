"""ボラティリティ収縮（VCP）からのブレイクの検出とスコアリング。

a〜c は前日までの株価で判定し、d（ブレイク判定）だけ当日の株価を使う。
各項目は「満たす/満たさない」ではなく 0〜1 の点数にし、重み付きで合計する。
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

DEFAULTS = {
    "zigzag_pct": 5.0,          # a. この%以上の反転で転換点とする
    "base_lookback": 250,       # a. ベースの起点（最高値）を探す期間（営業日）
    "min_contractions": 2,      # b. 収縮回数
    "max_contractions": 6,
    "shrink_ratio": 0.75,       # b. 各収縮が前回のこの倍率以下なら満点
    "first_max_pct": 35.0,      # b. 最初の収縮の上限
    "last_max_pct": 10.0,       # b. 最後の収縮の上限
    "highs_flat_pct": 5.0,      # b. 収縮の高値のばらつきがこの%以内なら満点
    "dryup_ratio": 0.7,         # c. 最後の収縮の平均出来高 ÷ 50日平均 がこれ未満なら満点
    "vol_pct_rank": 20.0,       # c. 値幅・ATRが過去1年の下位この%以内なら満点
    "volume_avg_days": 50,
    "breakout_volume": 1.5,     # d. 出来高が50日平均のこの倍以上でブレイク
    "min_score": 0.6,
    # 重み（合計100）。重要度 高: 最後の収縮・値動き・出来高 / 中: 漸減・高値横ばい / 低: 回数・最初の収縮・安値切り上げ
    "weights": {
        "last_depth": 20,       # 高  最後の収縮が10%以内
        "volatility": 20,       # 高  直近の値幅・ATRが過去1年の下位20%
        "volume_dryup": 20,     # 高  最後の収縮の出来高が50日平均の0.7倍以下
        "shrinking": 15,        # 中  各収縮が前回より浅い
        "highs_flat": 10,       # 中  高値がほぼ横ばい
        "count": 5,             # 低  収縮が2〜6回
        "first_depth": 5,       # 低  最初の収縮が35%以内
        "lows_rising": 5,       # 低  安値の切り上がり
    },
}


@dataclass
class Swing:
    idx: int          # df 内の位置
    price: float
    kind: str         # "H" or "L"
    confirmed: bool = True


@dataclass
class VcpResult:
    score: float = 0.0
    parts: dict = field(default_factory=dict)
    contractions: list = field(default_factory=list)   # [(高値位置, 安値位置, 下落率%)]
    pivot: float | None = None
    status: str = "-"           # ブレイク / 上抜け(出来高不足) / ピボット中
    swings: list = field(default_factory=list)


def _lin(x: float, good: float, bad: float) -> float:
    """x が good 以下なら1、bad 以上なら0、その間は線形（good<bad）。"""
    if x != x:
        return 0.0
    if x <= good:
        return 1.0
    if x >= bad:
        return 0.0
    return (bad - x) / (bad - good)


# ---------------------------------------------------------------- a. スイング
def zigzag(high: np.ndarray, low: np.ndarray, start: int, pct: float) -> list[Swing]:
    """start（ベースの最高値）を最初の高値とし、pct%以上の反転で転換点を確定する。

    最後の転換点は未確定（まだ pct% 反転していない）でも含める。
    """
    th = pct / 100
    swings = [Swing(start, float(high[start]), "H")]
    mode = "down"                     # 次に探すのは安値
    ext: tuple[int, float] | None = None   # 現在の候補（安値 or 高値）
    for i in range(start + 1, len(high)):
        if mode == "down":
            if ext and high[i] >= ext[1] * (1 + th):     # 安値から pct% 反発 → 安値確定
                swings.append(Swing(ext[0], ext[1], "L"))
                mode, ext = "up", (i, float(high[i]))
            elif ext is None or low[i] < ext[1]:
                ext = (i, float(low[i]))
        else:
            if low[i] <= ext[1] * (1 - th):             # 高値から pct% 反落 → 高値確定
                swings.append(Swing(ext[0], ext[1], "H"))
                mode, ext = "down", (i, float(low[i]))
            elif high[i] > ext[1]:
                ext = (i, float(high[i]))
    if ext and ext[0] != swings[-1].idx:
        swings.append(Swing(ext[0], ext[1], "L" if mode == "down" else "H", confirmed=False))
    return swings


# ---------------------------------------------------------------- c. ボラティリティ
def _pct_rank(series: pd.Series, window: int = 252) -> float:
    """最新値が過去 window 本の中で下から何%か（0〜100）。"""
    s = series.dropna().tail(window)
    if len(s) < 60:
        return float("nan")
    return float((s <= s.iloc[-1]).mean() * 100)


def volatility_ranks(df: pd.DataFrame) -> dict:
    h, l, c = df["High"], df["Low"], df["Close"]
    rng10 = (h.rolling(10).max() - l.rolling(10).min()) / c
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    atr = tr.rolling(14).mean() / c
    return {"range10": _pct_rank(rng10), "atr": _pct_rank(atr)}


# ---------------------------------------------------------------- スコア
def analyze(df: pd.DataFrame, cfg: dict | None = None) -> VcpResult:
    p = {**DEFAULTS, **(cfg or {})}
    w = {**DEFAULTS["weights"], **(p.get("weights") or {})}
    res = VcpResult()
    if len(df) < 120:
        return res

    prev = df.iloc[:-1]                              # a〜c は前日まで
    high = prev["High"].to_numpy(float)
    low = prev["Low"].to_numpy(float)
    n = len(prev)

    # a. ベースの起点 = 直近 base_lookback 本の最高値。そこからZigZag
    lb = min(int(p["base_lookback"]), n)
    start = n - lb + int(np.argmax(high[n - lb:]))
    swings = zigzag(high, low, start, float(p["zigzag_pct"]))
    res.swings = swings

    # b. 高値→次の安値 を1回の収縮として並べる
    cons = []
    for a_, b_ in zip(swings, swings[1:]):
        if a_.kind == "H" and b_.kind == "L":
            cons.append((a_.idx, b_.idx, (a_.price - b_.price) / a_.price * 100))
    res.contractions = cons
    k = len(cons)
    if k == 0:                 # 収縮が無い（ピボットが決まらない）
        res.parts = {key: 0.0 for key in w}
        return res
    depths = [c[2] for c in cons]
    highs = [high[c[0]] for c in cons]
    lows = [low[c[1]] for c in cons]

    # 回数: 2〜6回で満点。1回は0、7回以上は少しずつ減点
    if p["min_contractions"] <= k <= p["max_contractions"]:
        s_count = 1.0
    elif k < p["min_contractions"]:
        s_count = 0.0
    else:
        s_count = max(0.0, 1 - 0.25 * (k - p["max_contractions"]))

    # 前回より浅い: 比率が shrink_ratio 以下で1、1.0以上で0
    if k >= 2:
        s_shrink = float(np.mean([_lin(d2 / d1 if d1 else 9, p["shrink_ratio"], 1.0)
                                  for d1, d2 in zip(depths, depths[1:])]))
    else:
        s_shrink = 0.0

    # 深さ: 最初35%以内（50%で0）、最後10%以内（20%で0）
    s_first = _lin(depths[0], p["first_max_pct"], p["first_max_pct"] + 15)
    s_last = _lin(depths[-1], p["last_max_pct"], p["last_max_pct"] * 2)

    # 構造: 安値の切り上がり割合 / 高値の横ばい度（収縮1回では判定できないので0）
    if k >= 2:
        s_lows = float(np.mean([l2 > l1 for l1, l2 in zip(lows, lows[1:])]))
        spread = (max(highs) / min(highs) - 1) * 100
        s_flat = _lin(spread, p["highs_flat_pct"], p["highs_flat_pct"] * 3)
    else:
        s_lows = s_flat = 0.0

    # c. 出来高: 最後の収縮期間の平均出来高 ÷ 50日平均
    vol = prev["Volume"]
    vavg = vol.tail(int(p["volume_avg_days"])).mean()
    h_i, l_i, _ = cons[-1]
    seg = vol.iloc[h_i:l_i + 1]
    dry = float(seg.mean() / vavg) if vavg > 0 and len(seg) else float("nan")
    s_dry = _lin(dry, p["dryup_ratio"], 1.0)

    # c. 10日値幅・ATRのパーセンタイル（低いほど収縮）
    ranks = volatility_ranks(prev)
    s_vol = float(np.mean([_lin(r, p["vol_pct_rank"], 50.0) for r in ranks.values()]))

    parts = {"last_depth": s_last, "volatility": s_vol, "volume_dryup": s_dry,
             "shrinking": s_shrink, "highs_flat": s_flat,
             "count": s_count, "first_depth": s_first, "lows_rising": s_lows}
    res.parts = {key: round(float(v), 3) for key, v in parts.items()}
    res.parts["_detail"] = {"dryup_ratio": round(dry, 2) if dry == dry else None,
                            **{key: round(v, 1) if v == v else None for key, v in ranks.items()}}
    # 重み付き合計を0〜1に（収縮1回の銘柄は漸減・横ばい・切り上げ・回数が0点になり自然に低くなる）
    res.score = round(float(sum(w[key] * parts[key] for key in w) / sum(w.values())), 3)

    # d. ピボット = 最後の収縮の高値。当日終値で判定
    res.pivot = float(high[h_i])
    today = df.iloc[-1]
    vol_ratio = today["Volume"] / vavg if vavg > 0 else 0
    if today["Close"] > res.pivot:
        res.status = "ブレイク" if vol_ratio >= p["breakout_volume"] else "上抜け(出来高不足)"
    else:
        res.status = "ピボット中"
    return res
