"""Pure-Python transformation rules shared by profiling (step 10), Silver (step 13) and CI tests (step 18).

The Silver notebook implements the same rules as Spark expressions and checks parity against these
functions on a sample, so this module is the tested reference. Keep it free of Spark / cloud imports.
"""
from __future__ import annotations

import bisect
import math
from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
MARKET_CLOSE = time(16, 0)

# Whitespace as Spark's (Java/Photon) `\\s` sees it: ASCII only. Anything else that is not a letter or number is dropped.
_ASCII_WS = " \t\n\r\f\v"


def normalize_headline(text: object) -> str:
    """Normalize a headline for syndicated-duplicate detection.

    Lowercase; keep only letters, numbers and ASCII whitespace (punctuation, symbols, underscores and
    non-ASCII spaces are removed); collapse whitespace; trim. None / NaN / blank -> "" (callers treat ""
    as 'no headline', never as a duplicate key).

    Mirrored in Spark (identical on Java regex and Photon/RE2) by:
    `lower` -> `regexp_replace('[^\\p{L}\\p{N}\\s]', '')` -> `regexp_replace('\\s+', ' ')` -> `trim`.
    """
    if text is None or (isinstance(text, float) and math.isnan(text)):
        return ""
    kept = "".join(ch for ch in str(text).lower() if ch.isalpha() or ch.isnumeric() or ch in _ASCII_WS)
    return " ".join(kept.split())


def candidate_session_date(published_utc: datetime, date_only: bool = False) -> date:
    """First calendar date whose trading session could react to the article.

    Timestamped articles: ET calendar date, or the next day if published at/after 16:00 ET (market close).
    Date-only sources (FNSPID stores 00:00 UTC): the UTC calendar date itself; no time-of-day rule applies.
    """
    if published_utc.tzinfo is None:
        published_utc = published_utc.replace(tzinfo=UTC)
    if date_only:
        return published_utc.astimezone(UTC).date()
    et = published_utc.astimezone(ET)
    return et.date() + timedelta(days=1) if et.time() >= MARKET_CLOSE else et.date()


def next_trading_day(d: date, trading_days: Sequence[date]) -> date:
    """Earliest trading day >= d. `trading_days` must be sorted ascending.

    Beyond the last known trading day (prices not loaded yet), fall back to the next weekday.
    """
    i = bisect.bisect_left(trading_days, d)
    if i < len(trading_days):
        return trading_days[i]
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def trading_date_for(published_utc: datetime, trading_days: Sequence[date], date_only: bool = False) -> date:
    """Trading session an article is assigned to (prevents look-ahead bias)."""
    return next_trading_day(candidate_session_date(published_utc, date_only), trading_days)
