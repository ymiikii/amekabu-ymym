"""対象銘柄リストの取得（NASDAQ Trader の上場銘柄一覧 ＋ Yahoo Finance の時価総額）。"""
from __future__ import annotations

import datetime as dt
import io
import logging
import re
import time
from functools import lru_cache
from pathlib import Path

import pandas as pd
import requests

log = logging.getLogger(__name__)

HEADERS = {"User-Agent": "Mozilla/5.0"}
NASDAQ_URL = "https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqlisted.txt"
OTHER_URL = "https://www.nasdaqtrader.com/dynamic/SymDir/otherlisted.txt"
EXCHANGES = {"Q": "NASDAQ", "N": "NYSE", "A": "NYSE American", "P": "NYSE Arca", "Z": "Cboe", "V": "IEX"}

# 普通株以外（ADR・優先株・ワラント・ユニット・債券など）を名前で除外
EXCLUDE = re.compile(
    r"Depositary|\bADS\b|\bADR\b|Warrant|\bRights?\b|\bUnits?\b|Preferred|Preference|"
    r"\bNotes?\b|Debenture|\bBonds?\b|%|Beneficial Interest|Limited Partnership|\bL\.?P\.?\b|ETN|Fund\b",
    re.I)
# 表示名から外す末尾の語
NAME_TAIL = re.compile(
    r"\s*[-,]?\s*(Class [A-Z]\s+)?(Common Stock|Ordinary Shares|Common Shares|Capital Stock|"
    r"Subordinate Voting Shares|Voting Shares|Shares)\b.*$", re.I)
NAME_SUFFIX = re.compile(
    r"[,\s]+(Inc\.?|Incorporated|Corp\.?|Corporation|& Co\.?|Co\.?|Company|Ltd\.?|Limited|[Pp][Ll][Cc]\.?|N\.V\.|S\.A\.|"
    r"AG|SE|L\.L\.C\.|LLC|Holdings?|Group|& Co\.?)$")


def _read(url: str) -> pd.DataFrame:
    r = requests.get(url, timeout=60, headers=HEADERS)
    r.raise_for_status()
    df = pd.read_csv(io.StringIO(r.text), sep="|", dtype=str).fillna("")
    return df[~df.iloc[:, 0].str.startswith("File Creation Time")]


def clean_name(name: str) -> str:
    return NAME_TAIL.sub("", name).strip(" -,")


def short_name(name: str) -> str:
    """一覧用に会社形態などの語を外す（Apple Inc. → Apple）。"""
    s = re.sub(r"\s*\(The\)|\s+Class [A-Z]$", "", name).strip()
    for _ in range(3):
        t = NAME_SUFFIX.sub("", s).strip(" ,")
        if t == s or not t:
            break
        s = t
    return s


@lru_cache(maxsize=1)
def load_listed() -> pd.DataFrame:
    """NASDAQ・NYSE などの上場銘柄一覧を code / name / market / sector の列で返す（Yahoo形式のティッカー）。"""
    nq = _read(NASDAQ_URL)
    nq = nq[(nq["Test Issue"] != "Y") & (nq["ETF"] != "Y")]
    a = pd.DataFrame({"symbol": nq["Symbol"], "name": nq["Security Name"], "market": "NASDAQ"})
    ot = _read(OTHER_URL)
    ot = ot[(ot["Test Issue"] != "Y") & (ot["ETF"] != "Y")]
    b = pd.DataFrame({"symbol": ot["ACT Symbol"], "name": ot["Security Name"],
                      "market": ot["Exchange"].map(EXCHANGES).fillna(ot["Exchange"])})
    df = pd.concat([a, b], ignore_index=True)
    df = df[~df["symbol"].str.contains(r"[$^]", regex=True)]
    df = df[~df["name"].str.contains(EXCLUDE)]
    return pd.DataFrame({
        "code": df["symbol"].str.replace(".", "-", regex=False).str.strip(),   # BRK.B → BRK-B（Yahoo形式）
        "name": df["name"].map(clean_name),
        "market": df["market"],
        "sector": "",
    }).drop_duplicates("code").reset_index(drop=True)


def fetch_market_caps(min_cap: float) -> pd.DataFrame:
    """Yahoo Finance のスクリーナーで時価総額 min_cap 以上の米国株を取得（code, market_cap, yname）。"""
    import yfinance as yf
    from yfinance import EquityQuery as Q

    q = Q("and", [Q("eq", ["region", "us"]), Q("gt", ["intradaymarketcap", min_cap])])
    rows, offset, total = [], 0, None
    while total is None or offset < total:
        for attempt in range(1, 6):
            try:
                r = yf.screen(q, size=250, offset=offset, sortField="intradaymarketcap", sortAsc=False)
                break
            except Exception as e:  # noqa: BLE001
                if attempt == 5:
                    raise
                log.warning("時価総額リストの取得失敗（offset %d, %d/5）: %s", offset, attempt, e)
                time.sleep(10 * attempt)
        time.sleep(1)
        quotes = r.get("quotes", [])
        total = r.get("total", 0)
        if not quotes:
            break
        for x in quotes:
            if x.get("marketCap") and x.get("quoteType", "EQUITY") == "EQUITY":
                rows.append({"code": x.get("symbol", ""), "market_cap": float(x["marketCap"]),
                             "yname": x.get("shortName") or x.get("longName") or ""})
        offset += len(quotes)
    log.info("時価総額リスト取得: %d 件（Yahoo総数 %s）", len(rows), total)
    if not rows:
        raise RuntimeError("時価総額リストを取得できませんでした")
    return pd.DataFrame(rows).drop_duplicates("code")


def load_market_caps(cache: Path, min_cap: float, refresh_days: int) -> pd.DataFrame:
    """キャッシュが新しければそれを使い、古ければ取り直す（失敗時は古いキャッシュで続行）。"""
    if cache.exists():
        age = (dt.datetime.now() - dt.datetime.fromtimestamp(cache.stat().st_mtime)).days
        cached = pd.read_csv(cache, dtype={"code": str}, keep_default_na=False)
        meta_ok = "min_cap" in cached.columns and float(cached["min_cap"].iloc[0]) == float(min_cap)
        if age < refresh_days and meta_ok:
            log.info("時価総額リスト: キャッシュ使用（%d日前）", age)
            return cached
    else:
        cached = None
    try:
        df = fetch_market_caps(min_cap)
    except Exception as e:  # noqa: BLE001
        if cached is not None:
            log.warning("時価総額の取得に失敗。古いキャッシュを使用します: %s", e)
            return cached
        raise
    df["min_cap"] = min_cap
    cache.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(cache, index=False)
    return df


def select_universe(cfg: dict, cache: Path) -> pd.DataFrame:
    df = load_listed()
    markets = cfg.get("markets") or ["NASDAQ", "NYSE"]
    df = df[df["market"].isin(markets)]
    codes = [str(c) for c in (cfg.get("codes") or [])]
    if codes:
        out = df[df["code"].isin(codes)].assign(market_cap=float("nan"))
    else:
        min_cap = float(cfg.get("min_market_cap", 1e9))
        caps = load_market_caps(cache, min_cap, int(cfg.get("market_cap_refresh_days", 7)))
        out = df.merge(caps[["code", "market_cap"]], on="code", how="inner")
        out = out[out["market_cap"] >= min_cap]
    log.info("対象銘柄: %d 件", len(out))
    return out.reset_index(drop=True)
