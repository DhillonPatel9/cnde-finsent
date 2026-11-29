"""
Step 6: Backfill the past year of company news from Finnhub into the landing zone.

Finnhub returns at most ~250 articles per request, so busy tickers would be
silently truncated. This script requests a 7-day window first and, if the
result looks capped, splits the window in half and retries (down to single
days). Quiet tickers stay at a few calls; busy ones get split as needed.

Raw responses are written exactly as received to:
    landing/source=finnhub/dataset=company_news/ticker=<T>/extract_date=<D>/<from>_<to>_<run_id>.json

Usage (from repo root, .venv active, .env filled in):
    python Scripts/ingestion/backfill_news_finnhub.py --local --tickers XOM --days 14   # quick test
    python Scripts/ingestion/backfill_news_finnhub.py                                   # full run to GCS
    python Scripts/ingestion/backfill_news_finnhub.py --tickers BA DIS                  # rerun specific tickers
"""

import argparse
import os
import sys
import time
from datetime import date, timedelta

from common import LandingWriter, get_json, new_run_id
from config import TICKERS
from dotenv import load_dotenv

URL = "https://finnhub.io/api/v1/company-news"
CAP_THRESHOLD = 200   # a window returning this many or more is treated as possibly truncated
WINDOW_DAYS = 7
CALL_SPACING = 1.1    # seconds between calls; free tier allows 60/min


class Fetcher:
    def __init__(self, key, writer, run_id, extract_date):
        self.key, self.writer = key, writer
        self.run_id, self.extract_date = run_id, extract_date
        self.calls = 0

    def fetch(self, ticker, start, end, stats):
        """Fetch [start, end]; split the window if the result looks capped."""
        time.sleep(CALL_SPACING)
        self.calls += 1
        stats["calls"] += 1
        articles = get_json(URL, params={"symbol": ticker, "from": start.isoformat(),
                                         "to": end.isoformat(), "token": self.key})
        if not isinstance(articles, list):
            raise TypeError(f"unexpected response: {str(articles)[:150]}")

        if len(articles) >= CAP_THRESHOLD and start < end:
            mid = start + (end - start) // 2
            self.fetch(ticker, start, mid, stats)
            self.fetch(ticker, mid + timedelta(days=1), end, stats)
            return

        if len(articles) >= CAP_THRESHOLD:  # single day still at the cap
            stats["capped_days"].append(start.isoformat())
        if articles:
            path = (f"landing/source=finnhub/dataset=company_news/ticker={ticker}/"
                    f"extract_date={self.extract_date}/{start}_{end}_{self.run_id}.json")
            self.writer.write_json(path, articles)
            stats["files"] += 1
            stats["articles"] += len(articles)
            stats["ids"].update(a.get("id") for a in articles)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=365, help="How far back to go (free tier ~1 year)")
    parser.add_argument("--tickers", nargs="+", help="Only these tickers")
    parser.add_argument("--local", action="store_true", help="Write to data/ instead of GCS")
    args = parser.parse_args()

    load_dotenv()
    key = os.environ.get("FINNHUB_API_KEY")
    bucket = os.environ.get("GCS_BUCKET")
    if not key:
        sys.exit("FINNHUB_API_KEY missing from .env")
    if not args.local and not bucket:
        sys.exit("GCS_BUCKET missing from .env (or use --local)")

    writer = LandingWriter(bucket_name=bucket, local_dir="data" if args.local else None)
    run_id = new_run_id()
    end_all = date.today()
    start_all = end_all - timedelta(days=args.days)
    tickers = [t.upper() for t in args.tickers] if args.tickers else TICKERS
    fetcher = Fetcher(key, writer, run_id, end_all.isoformat())

    print(f"Run {run_id}: {start_all} to {end_all}, {len(tickers)} tickers -> {writer.target}")
    print("Expect roughly 10-40 minutes for a full run.\n")

    results, failures = [], []
    for ticker in tickers:
        stats = {"calls": 0, "files": 0, "articles": 0, "ids": set(), "capped_days": []}
        try:
            window_start = start_all
            while window_start <= end_all:
                window_end = min(window_start + timedelta(days=WINDOW_DAYS - 1), end_all)
                fetcher.fetch(ticker, window_start, window_end, stats)
                window_start = window_end + timedelta(days=1)
            results.append((ticker, stats))
            print(f"  {ticker}: {stats['articles']:,} articles, {stats['calls']} calls")
        except Exception as exc:  # one ticker failing shouldn't stop the others  # noqa: BLE001
            failures.append((ticker, str(exc)))
            print(f"  {ticker}: FAILED after {stats['calls']} calls - {exc}")

    print(f"\n{'ticker':<7}{'articles':>9}{'unique_ids':>11}{'calls':>7}{'files':>7}  capped_days")
    for t, s in results:
        capped = len(s["capped_days"])
        print(f"{t:<7}{s['articles']:>9,}{len(s['ids']):>11,}{s['calls']:>7}{s['files']:>7}  "
              f"{capped if capped else '-'}")

    total = sum(s["articles"] for _, s in results)
    print(f"\n{len(results)} of {len(tickers)} tickers succeeded, {total:,} articles, "
          f"{fetcher.calls} API calls.")
    if any(s["capped_days"] for _, s in results):
        print("Note: capped_days > 0 means some single days hit Finnhub's limit and may be truncated.")
    if failures:
        print("Failures (rerun with --tickers):", failures)
        sys.exit(1)


if __name__ == "__main__":
    main()
