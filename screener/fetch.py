"""yfinance による株価取得。

auto_adjust=False で取得すると Open/High/Low/Close/Volume は
「株式分割のみ調整済み」の値になる（配当調整は Adj Close 列にのみ反映）。
本プログラムは分割のみ調整の値を使い、Adj Close は使わない。
"""
from __future__ import annotations

import logging
import time

import pandas as pd
import yfinance as yf

log = logging.getLogger(__name__)

COLUMNS = ["Open", "High", "Low", "Close", "Volume"]


def to_ticker(code: str) -> str:
    return code          # 米国株はティッカーそのまま（BRK-B、^GSPC など）


def repair_split_glitches(df: pd.DataFrame, max_len: int = 5) -> tuple[pd.DataFrame, int]:
    """数日だけ株価が整数倍/整数分の1に跳ねて元に戻る「分割調整の誤り」を補正する。

    例: 分割日前後の数日だけ調整が二重にかかり株価が 1/10 になっている。
    跳ねた日から max_len 日以内に逆方向の同程度の跳ねがあれば、その間を元の水準に戻す。
    戻らない（本当の分割未反映・急変）場合は補正しない。
    """
    df = df.copy()
    if "Volume" in df.columns:
        df["Volume"] = df["Volume"].astype(float)
    close = df["Close"].to_numpy(dtype=float, copy=True)
    fixed = 0
    i = 1
    while i < len(close):
        r = close[i] / close[i - 1] if close[i - 1] else 1.0
        if 0.6 <= r <= 1.67 or r != r:
            i += 1
            continue
        k = round(1 / r) if r < 1 else 1 / round(r)   # 整数比に丸めた補正倍率
        # 整数比にほぼ一致する跳ねだけを対象（値動きの激しい銘柄の急騰・急落を誤補正しない）
        if k == 0 or k == 1 or abs(r * k - 1) > 0.02:
            i += 1
            continue
        for j in range(i + 1, min(i + max_len, len(close) - 1) + 1):
            back = close[j] / close[j - 1] if close[j - 1] else 1.0
            if 0.97 <= r * back <= 1.03:          # 元の水準に戻った
                rows = df.index[i:j]
                for col in ("Open", "High", "Low", "Close"):
                    if col in df.columns:
                        df.loc[rows, col] = df.loc[rows, col] * k
                if "Volume" in df.columns:
                    df.loc[rows, "Volume"] = df.loc[rows, "Volume"] / k
                close[i:j] = close[i:j] * k
                fixed += 1
                i = j
                break
        i += 1
    return df, fixed


def fill_missing_last_close(df: pd.DataFrame, ticker: str) -> pd.DataFrame:
    """最新日の足に始値・出来高はあるのに終値だけ欠けていることがある（Yahoo の日足の不具合）。
    その場合は現在値（quote）で終値を補う。"""
    if df.empty or not pd.isna(df["Close"].iloc[-1]) or pd.isna(df["Open"].iloc[-1]):
        return df
    try:
        price = float(yf.Ticker(ticker).fast_info["lastPrice"])
    except Exception as e:  # noqa: BLE001
        log.warning("%s: 最新の終値を補えませんでした: %s", ticker, e)
        return df
    if not price > 0:
        return df
    df = df.copy()
    i = df.index[-1]
    df.loc[i, "Close"] = price
    df.loc[i, "High"] = max(float(df.loc[i, "High"]), price)
    df.loc[i, "Low"] = min(float(df.loc[i, "Low"]), price)
    return df


def fetch_prices(codes: list[str], period: str = "2y", batch_size: int = 200,
                 retries: int = 3) -> dict[str, pd.DataFrame]:
    """コード -> OHLCV DataFrame の dict を返す。取得できなかった銘柄は含まない。"""
    result: dict[str, pd.DataFrame] = {}
    for i in range(0, len(codes), batch_size):
        batch = codes[i:i + batch_size]
        tickers = [to_ticker(c) for c in batch]
        data = None
        for attempt in range(1, retries + 1):
            try:
                data = yf.download(
                    tickers, period=period, interval="1d",
                    auto_adjust=False, actions=False, group_by="ticker",
                    threads=True, progress=False,
                )
                break
            except Exception as e:  # noqa: BLE001
                log.warning("取得失敗 (%d/%d): %s", attempt, retries, e)
                time.sleep(5 * attempt)
        if data is None or data.empty:
            continue
        for code, t in zip(batch, tickers):
            try:
                df = data[t] if isinstance(data.columns, pd.MultiIndex) else data
            except KeyError:
                continue
            df = df[[c for c in COLUMNS if c in df.columns]]
            df = fill_missing_last_close(df, t)
            df = df.dropna(subset=["Close"])
            if len(df) > 0:
                df.index = pd.to_datetime(df.index).tz_localize(None)
                df, n = repair_split_glitches(df)
                if n:
                    log.info("%s: 分割調整の誤りを %d 箇所補正", code, n)
                result[code] = df
        log.info("取得 %d/%d 銘柄", min(i + batch_size, len(codes)), len(codes))
        time.sleep(1)
    return result
