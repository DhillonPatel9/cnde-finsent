"""
Step 8: Daily incremental ingestion.

For each company and source (Tiingo prices, Finnhub news):
  1. read the watermark (last loaded date) from Cloud SQL
  2. fetch only data since then, with a short overlap for late/corrected data
  3. write raw JSON to the landing zone (same layout as the backfills)
  4. log a run_step row and advance the watermark on success
Then records a load-success data quality check and closes the run.

Overlap re-fetches a few days each run; duplicates are removed in Silver,
so reruns are always safe.

Usage (repo root, .venv active, .env filled in):
    python Scripts/ingestion/daily_ingest.py            # real run -> GCS + Cloud SQL
    python Scripts/ingestion/daily_ingest.py --local    # raw files to data/, still logs to Cloud SQL
Exit code is non-zero if any step failed (so a scheduler can alert on it).
"""

import argparse
import os
import sys
import time
from datetime import date, timedelta

from backfill_news_finnhub import WINDOW_DAYS, Fetcher
from common import LandingWriter, get_json, new_run_id
from db import close_connector, get_connection
from dotenv import load_dotenv

TIINGO = "https://api.tiingo.com/tiingo/daily"
OVERLAP_DAYS = {"tiingo": 5, "finnhub": 2}
LOAD_SUCCESS_TARGET = 0.99


def load_targets(cur):
    """Current ticker per company, plus source IDs and watermarks."""
    cur.execute("""
        SELECT c.company_id, th.ticker
        FROM company c
        JOIN ticker_history th ON th.company_id = c.company_id AND th.valid_to IS NULL
        ORDER BY th.ticker
    """)
    companies = cur.fetchall()
    cur.execute("SELECT source_code, source_id FROM data_source")
    sources = dict(cur.fetchall())
    cur.execute("SELECT source_id, company_id, last_loaded_date FROM source_watermark")
    watermarks = {(s, c): d for s, c, d in cur.fetchall()}
    return companies, sources, watermarks


def fetch_prices(ticker, start, end, key, writer, run_id, extract_date):
    prices = get_json(f"{TIINGO}/{ticker}/prices",
                      headers={"Authorization": f"Token {key}"},
                      params={"startDate": start.isoformat(), "endDate": end.isoformat()})
    if not prices:
        return 0, 0, None
    writer.write_json(f"landing/source=tiingo/dataset=prices/ticker={ticker}/"
                      f"extract_date={extract_date}/{run_id}.json", prices)
    last_date = max(date.fromisoformat(p["date"][:10]) for p in prices)
    return len(prices), 1, last_date


def fetch_news(ticker, start, end, fetcher):
    stats = {"calls": 0, "files": 0, "articles": 0, "ids": set(), "capped_days": []}
    window_start = start
    while window_start <= end:
        window_end = min(window_start + timedelta(days=WINDOW_DAYS - 1), end)
        fetcher.fetch(ticker, window_start, window_end, stats)
        window_start = window_end + timedelta(days=1)
    return stats["articles"], stats["files"], end


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--local", action="store_true", help="Write raw files to data/ instead of GCS")
    parser.add_argument("--triggered-by", default=os.environ.get("TRIGGERED_BY", "manual"))
    args = parser.parse_args()

    load_dotenv()
    keys = {"tiingo": os.environ.get("TIINGO_API_KEY"), "finnhub": os.environ.get("FINNHUB_API_KEY")}
    if not all(keys.values()):
        sys.exit("TIINGO_API_KEY and FINNHUB_API_KEY are required")
    bucket = os.environ.get("GCS_BUCKET")
    if not args.local and not bucket:
        sys.exit("GCS_BUCKET missing (or use --local)")

    writer = LandingWriter(bucket_name=bucket, local_dir="data" if args.local else None)
    run_id = new_run_id()
    today = date.today()
    extract_date = today.isoformat()
    fetcher = Fetcher(keys["finnhub"], writer, run_id, extract_date)

    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("INSERT INTO pipeline_run (run_id, pipeline_name, triggered_by) "
                    "VALUES (%s, 'daily_ingest', %s)", (run_id, args.triggered_by))
        conn.commit()
        companies, sources, watermarks = load_targets(cur)
        print(f"Run {run_id} -> {writer.target}\n")
        print(f"{'source':<9}{'ticker':<7}{'window':<25}{'records':>8}  status")

        n_ok = n_fail = n_skip = 0
        for source in ("tiingo", "finnhub"):
            source_id = sources[source]
            for company_id, ticker in companies:
                wm = watermarks.get((source_id, company_id))
                start = (wm - timedelta(days=OVERLAP_DAYS[source])) if wm else today - timedelta(days=30)
                end = today
                status, records, files, error, new_wm = "success", 0, 0, None, None
                try:
                    if source == "tiingo":
                        records, files, new_wm = fetch_prices(ticker, start, end, keys["tiingo"],
                                                              writer, run_id, extract_date)
                        time.sleep(1.5)
                    else:
                        records, files, new_wm = fetch_news(ticker, start, end, fetcher)
                    if records == 0:
                        status = "skipped"  # e.g. weekend/holiday: nothing new yet
                except Exception as exc:  # log and continue with the next company  # noqa: BLE001
                    status, error = "failed", str(exc)[:1000]

                cur.execute("""
                    INSERT INTO run_step (run_id, source_id, company_id, window_start, window_end,
                                          records_fetched, files_written, status, error_message,
                                          finished_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, now())
                """, (run_id, source_id, company_id, start, end, records, files, status, error))
                # Advance the watermark only forward, and only on success.
                if status == "success" and new_wm and (wm is None or new_wm > wm):
                    cur.execute("""
                        INSERT INTO source_watermark (source_id, company_id, last_loaded_date,
                                                      updated_at, updated_by_run)
                        VALUES (%s, %s, %s, now(), %s)
                        ON CONFLICT (source_id, company_id) DO UPDATE
                        SET last_loaded_date = EXCLUDED.last_loaded_date,
                            updated_at = now(), updated_by_run = EXCLUDED.updated_by_run
                    """, (source_id, company_id, new_wm, run_id))
                conn.commit()

                n_ok += status == "success"
                n_fail += status == "failed"
                n_skip += status == "skipped"
                window = f"{start} to {end}"
                print(f"{source:<9}{ticker:<7}{window:<25}{records:>8}  {status}"
                      + (f" ({error[:60]})" if error else ""))

        attempted = n_ok + n_fail
        success_rate = (n_ok / attempted) if attempted else 1.0
        cur.execute("""
            INSERT INTO dq_check_result (run_id, layer, check_name, metric_value, threshold, passed)
            VALUES (%s, 'landing', 'daily_load_success_rate', %s, %s, %s)
        """, (run_id, round(success_rate, 4), LOAD_SUCCESS_TARGET, success_rate >= LOAD_SUCCESS_TARGET))

        final = "success" if n_fail == 0 else ("failed" if n_ok == 0 else "partial")
        cur.execute("UPDATE pipeline_run SET status = %s, finished_at = now() WHERE run_id = %s",
                    (final, run_id))
        conn.commit()
        print(f"\nRun {final}: {n_ok} succeeded, {n_skip} skipped (no new data), {n_fail} failed. "
              f"Load success rate {success_rate:.1%} (target {LOAD_SUCCESS_TARGET:.0%}).")
    except Exception:
        conn.rollback()
        cur.execute("UPDATE pipeline_run SET status = 'failed', finished_at = now() WHERE run_id = %s",
                    (run_id,))
        conn.commit()
        raise
    finally:
        conn.close()
        close_connector()

    if final != "success":
        sys.exit(1)


if __name__ == "__main__":
    main()
