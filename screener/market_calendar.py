"""米国市場（NYSE）の営業日判定。"""
from __future__ import annotations

import datetime as dt

import holidays

_NYSE = holidays.financial_holidays("NYSE")


def is_trading_day(day: dt.date) -> bool:
    """土日・NYSEの休場日を休場とみなす。"""
    if day.weekday() >= 5:
        return False
    return day not in _NYSE
