"""
Step 2: Smoke-test the Finnhub and Tiingo API keys for all 10 tickers.

For each ticker it pulls the last 7 days of news (Finnhub) and prices (Tiingo),
prints a pass/fail table, and saves one raw sample response per source to
tests/fixtures/ for schema documentation and CI tests.

Usage (from the folder containing your .env):
    pip install requests python-dotenv
    python Scripts/ingestion/smoke_test_apis.py
"""

import json
import os
import time
from datetime import date, timedelta
from pathlib import Path

import requests
from dotenv import load_dotenv

from config import TICKERS
FIXTURES = Path("tests/fixtures")


def get_json(url, params=None, headers=None):
    """GET with one polite retry on rate limiting. Returns (status_code, data)."""
    for attempt in range(2):
        resp = requests.get(url, params=params, headers=headers, timeout=30)
        if resp.status_code == 429 and attempt == 0:
            wait = int(resp.headers.get("Retry-After", 30))
            print(f"  rate limited, waiting {wait}s...")
            time.sleep(wait)
            continue
        try:
            return resp.status_code, resp.json()
        except ValueError:
            return resp.status_code, resp.text[:200]
    return resp.status_code, None


def main():
    load_dotenv()
    finnhub_key = os.environ.get("FINNHUB_API_KEY")
    tiingo_key = os.environ.get("TIINGO_API_KEY")
    missing = [n for n, v in [("FINNHUB_API_KEY", finnhub_key),
                              ("TIINGO_API_KEY", tiingo_key)] if not v]
    if missing:
        raise SystemExit(f"Missing in .env: {missing}")

    end = date.today()
    start = end - timedelta(days=7)
    FIXTURES.mkdir(parents=True, exist_ok=True)
    saved = {"finnhub": False, "tiingo": False}
    results = []

    for ticker in TICKERS:
        # Finnhub company news
        f_status, news = get_json(
            "https://finnhub.io/api/v1/company-news",
            params={"symbol": ticker, "from": start.isoformat(),
                    "to": end.isoformat(), "token": finnhub_key},
        )
        n_news = len(news) if isinstance(news, list) else 0
        if n_news and not saved["finnhub"]:
            (FIXTURES / "finnhub_company_news_sample.json").write_text(
                json.dumps(news[:5], indent=2))
            saved["finnhub"] = True
            print(f"Finnhub fields: {sorted(news[0].keys())}")

        # Tiingo daily prices
        t_status, prices = get_json(
            f"https://api.tiingo.com/tiingo/daily/{ticker}/prices",
            params={"startDate": start.isoformat(), "endDate": end.isoformat()},
            headers={"Authorization": f"Token {tiingo_key}"},
        )
        n_prices = len(prices) if isinstance(prices, list) else 0
        if n_prices and not saved["tiingo"]:
            (FIXTURES / "tiingo_daily_prices_sample.json").write_text(
                json.dumps(prices, indent=2))
            saved["tiingo"] = True
            print(f"Tiingo fields:  {sorted(prices[0].keys())}")

        ok = f_status == 200 and t_status == 200 and n_news > 0 and n_prices > 0
        results.append((ticker, f_status, n_news, t_status, n_prices,
                        "PASS" if ok else "CHECK"))
        if not ok:
            print(f"  {ticker}: Finnhub -> {str(news)[:150]} | Tiingo -> {str(prices)[:150]}")
        time.sleep(1.1)  # stay far below both free-tier rate limits

    print(f"\nWindow: {start} to {end}\n")
    print(f"{'ticker':<7}{'finnhub':>9}{'articles':>10}{'tiingo':>8}{'days':>6}  status")
    for t, fs, nn, ts, npx, st in results:
        print(f"{t:<7}{fs:>9}{nn:>10}{ts:>8}{npx:>6}  {st}")

    passed = sum(r[-1] == "PASS" for r in results)
    print(f"\n{passed} of {len(results)} tickers passed.")
    print(f"Fixtures saved to {FIXTURES}/: "
          f"{[k for k, v in saved.items() if v]}")


if __name__ == "__main__":
    main()
