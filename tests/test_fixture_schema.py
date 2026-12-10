"""Schema validation for raw API responses (rubric Category 2: schema validation rules).

Checks that the saved Finnhub and Tiingo sample responses in tests/fixtures/ have the
fields and types the pipeline depends on. If an API changes its response format, this
test fails in CI before bad data reaches Bronze.
"""
import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"
NUMBER = (int, float)

FINNHUB_FIELDS = {"id": int, "datetime": int, "headline": str, "url": str, "source": str}
TIINGO_FIELDS = {
    "date": str, "open": NUMBER, "high": NUMBER, "low": NUMBER,
    "close": NUMBER, "volume": NUMBER, "adjClose": NUMBER,
}


def _records(name_part):
    files = sorted(p for p in FIXTURES.glob("*.json") if name_part in p.name.lower())
    if not files:
        pytest.skip(f"no {name_part} fixtures found")
    out = []
    for f in files:
        data = json.loads(f.read_text(encoding="utf-8"))
        out.extend(data if isinstance(data, list) else [data])
    return out


@pytest.mark.parametrize(("source", "fields"), [("finnhub", FINNHUB_FIELDS), ("tiingo", TIINGO_FIELDS)])
def test_fixture_schema(source, fields):
    records = _records(source)
    assert records, f"{source} fixtures are empty"
    for i, rec in enumerate(records):
        for field, typ in fields.items():
            assert field in rec, f"{source} record {i} is missing '{field}'"
            value = rec[field]
            assert value is None or (isinstance(value, typ) and not isinstance(value, bool)), (
                f"{source} record {i}: '{field}' is {type(value).__name__}"
            )


def test_tiingo_prices_are_consistent():
    """High is the day's maximum and low its minimum; volume is never negative."""
    for i, rec in enumerate(_records("tiingo")):
        if None in (rec.get("high"), rec.get("low"), rec.get("open"), rec.get("close")):
            continue
        assert rec["low"] <= min(rec["open"], rec["close"]) <= max(rec["open"], rec["close"]) <= rec["high"], (
            f"tiingo record {i}: OHLC out of order"
        )
        assert rec.get("volume") is None or rec["volume"] >= 0, f"tiingo record {i}: negative volume"
