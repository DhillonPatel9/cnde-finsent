"""
Step 5: Backfill daily prices from Tiingo into the landing zone.

For each ticker, fetches company metadata and full daily price history
(raw and split-adjusted), and writes the raw JSON exactly as received to:

    landing/source=tiingo/dataset=prices/ticker=<T>/extract_date=<YYYY-MM-DD>/<run_id>.json
    landing/source=tiingo/dataset=meta/ticker=<T>/extract_date=<YYYY-MM-DD>/<run_id>.json

Usage (from the repo root, with .env filled in):
    python Scripts/ingestion/backfill_prices.py            # writes to the GCS bucket
    python Scripts/ingestion/backfill_prices.py --local    # writes to data/landing for testing
    python Scripts/ingestion/backfill_prices.py --tickers DIS NVDA   # rerun specific tickers
"""

import argparse
import os
import sys
import time
from datetime import date

from common import LandingWriter, get_json, new_run_id
from config import TICKERS
from dotenv import load_dotenv

TIINGO = "https://api.tiingo.com/tiingo/daily"
# Start one month before 2019 so the first 2019 trading day has a prior close for returns.
DEFAULT_START = "2018-12-01"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default=DEFAULT_START)
    parser.add_argument("--end", default=date.today().isoformat())
    parser.add_argument("--local", action="store_true", help="Write to data/landing instead of GCS")
    parser.add_argument("--tickers", nargs="+", help="Only these tickers (e.g. to rerun failures)")
    args = parser.parse_args()

    load_dotenv()
    key = os.environ.get("TIINGO_API_KEY")
    bucket = os.environ.get("GCS_BUCKET")
    if not key:
        sys.exit("TIINGO_API_KEY missing from .env")
    if not args.local and not bucket:
        sys.exit("GCS_BUCKET missing from .env (or use --local)")

    writer = LandingWriter(bucket_name=bucket, local_dir="data" if args.local else None)
    headers = {"Authorization": f"Token {key}"}
    run_id = new_run_id()
    extract_date = date.today().isoformat()
    print(f"Run {run_id}: {args.start} to {args.end} -> {writer.target}\n")

    tickers = [t.upper() for t in args.tickers] if args.tickers else TICKERS
    results, failures = [], []
    for ticker in tickers:
        try:
            meta = get_json(f"{TIINGO}/{ticker}", headers=headers)
            prices = get_json(f"{TIINGO}/{ticker}/prices", headers=headers,
                              params={"startDate": args.start, "endDate": args.end})
            if not prices:
                raise RuntimeError("empty price history")

            base = f"ticker={ticker}/extract_date={extract_date}/{run_id}.json"
            writer.write_json(f"landing/source=tiingo/dataset=meta/{base}", meta)
            writer.write_json(f"landing/source=tiingo/dataset=prices/{base}", prices)

            splits = [(p["date"][:10], p["splitFactor"]) for p in prices
                      if p.get("splitFactor", 1) not in (1, 1.0)]
            results.append((ticker, len(prices), prices[0]["date"][:10],
                            prices[-1]["date"][:10], splits, meta.get("exchangeCode", "?")))
            print(f"  {ticker}: {len(prices):,} days written")
        except Exception as exc:  # keep going; one bad ticker shouldn't kill the run  # noqa: BLE001
            failures.append((ticker, str(exc)))
            print(f"  {ticker}: FAILED - {exc}")
        time.sleep(1.5)  # well under Tiingo's free-tier limits

    print(f"\n{'ticker':<7}{'days':>7}  {'first':<11}{'last':<11}{'exch':<7}splits")
    for t, n, first, last, splits, exch in results:
        split_txt = ", ".join(f"{d} ({f:g}:1)" for d, f in splits) or "-"
        print(f"{t:<7}{n:>7}  {first:<11}{last:<11}{exch:<7}{split_txt}")

    total = sum(r[1] for r in results)
    print(f"\n{len(results)} of {len(tickers)} tickers succeeded, {total:,} price rows total.")
    if failures:
        print("Failures:", failures)
        sys.exit(1)


if __name__ == "__main__":
    main()
