import math
from datetime import UTC, date, datetime

from transform.rules import (
    candidate_session_date,
    next_trading_day,
    normalize_headline,
    trading_date_for,
)

# Mon 2025-12-22 .. Fri 2026-01-02, with the 12-25 and 01-01 market holidays removed
DAYS = [date(2025, 12, d) for d in (22, 23, 24, 26, 29, 30, 31)] + [date(2026, 1, 2)]


# ---- headline normalization
def test_lowercase_punctuation_whitespace():
    assert normalize_headline("  NVIDIA's   Q3: Beats!  ") == "nvidias q3 beats"


def test_syndicated_variants_match():
    assert normalize_headline("Boeing Shares Fall -- Report") == normalize_headline("boeing shares fall: report")


def test_missing_values_are_empty():
    assert normalize_headline(None) == ""
    assert normalize_headline(math.nan) == ""
    assert normalize_headline("   ") == ""
    assert normalize_headline("?!") == ""


def test_accents_kept_symbols_and_underscores_removed():
    assert normalize_headline("Nestlé beats -- estimates") == "nestlé beats estimates"
    assert normalize_headline("snake_case & co") == "snakecase co"


def test_removed_symbol_does_not_leave_double_space():
    # regression: Photon read the old '(?U)' regex flag as 'ungreedy', leaving "music  electronics"
    assert normalize_headline("Music & Electronics Stores") == "music electronics stores"
    assert normalize_headline("Huang  - report") == "huang report"


def test_curly_quotes_and_dashes():
    assert normalize_headline("AMD Stock\u2019s Rally \u2013 Chip Stocks") == "amd stocks rally chip stocks"


def test_unicode_spaces_become_spaces():
    # regression: FNSPID/Finnhub headlines use non-breaking spaces between words
    assert normalize_headline("Is\u00a0ACM Research, Inc. (ACMR)\u00a0A Good Stock\u00a0To\u00a0Buy Now?") == (
        "is acm research inc acmr a good stock to buy now"
    )
    assert normalize_headline("a\u2009b\u3000c\tdon\u2028e") == "a b c don e"


def test_zero_width_and_emoji_removed():
    assert normalize_headline("NVDA\u200b \U0001F680 soars") == "nvda soars"


# ---- trading-date alignment
def test_before_close_same_day():
    # 15:59 EST (UTC-5) on Tue 2025-12-23
    assert trading_date_for(datetime(2025, 12, 23, 20, 59, tzinfo=UTC), DAYS) == date(2025, 12, 23)


def test_at_or_after_close_next_session():
    assert trading_date_for(datetime(2025, 12, 23, 21, 0, tzinfo=UTC), DAYS) == date(2025, 12, 24)


def test_daylight_saving_close():
    # 16:00 EDT = 20:00 UTC in July: after close
    assert candidate_session_date(datetime(2026, 7, 1, 20, 0, tzinfo=UTC)) == date(2026, 7, 2)
    assert candidate_session_date(datetime(2026, 7, 1, 19, 59, tzinfo=UTC)) == date(2026, 7, 1)


def test_friday_after_close_rolls_to_monday():
    assert trading_date_for(datetime(2025, 12, 26, 22, 0, tzinfo=UTC), DAYS) == date(2025, 12, 29)


def test_weekend_rolls_to_monday():
    assert trading_date_for(datetime(2025, 12, 27, 15, 0, tzinfo=UTC), DAYS) == date(2025, 12, 29)


def test_holiday_rolls_forward():
    assert trading_date_for(datetime(2025, 12, 25, 15, 0, tzinfo=UTC), DAYS) == date(2025, 12, 26)
    # after close on the eve of a holiday skips the holiday too
    assert trading_date_for(datetime(2025, 12, 24, 21, 30, tzinfo=UTC), DAYS) == date(2025, 12, 26)


def test_date_only_source_uses_utc_calendar_date():
    # FNSPID midnight UTC is 19:00 ET the previous day; the date-only rule must not shift it
    assert trading_date_for(datetime(2025, 12, 23, 0, 0, tzinfo=UTC), DAYS, date_only=True) == date(2025, 12, 23)
    assert trading_date_for(datetime(2025, 12, 27, 0, 0, tzinfo=UTC), DAYS, date_only=True) == date(2025, 12, 29)


def test_beyond_calendar_uses_next_weekday():
    assert next_trading_day(date(2026, 1, 3), DAYS) == date(2026, 1, 5)  # Saturday -> Monday
    assert next_trading_day(date(2026, 1, 6), DAYS) == date(2026, 1, 6)


def test_naive_datetime_treated_as_utc():
    assert candidate_session_date(datetime(2025, 12, 23, 21, 0)) == date(2025, 12, 24)
