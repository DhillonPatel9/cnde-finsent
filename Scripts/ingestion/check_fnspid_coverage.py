"""
Step 1: Verify FNSPID historical news coverage for candidate tickers.

Note: this is the original 12-candidate check. Its results led to the final
ticker list in config.py (several candidates had whole years missing).

Reads only the ticker and date columns from the FNSPID Parquet files on
Hugging Face (no full download), counts articles per ticker per year,
and flags tickers that are too thin to analyze.

Usage:
    pip install duckdb pandas
    python check_fnspid_coverage.py
    python check_fnspid_coverage.py --start-year 2019 --end-year 2023 --min-per-year 300

Optional: set HF_TOKEN in your environment to avoid Hugging Face rate limits.
Output: a printed coverage table and fnspid_coverage.csv (keep it for the profiling report).
"""

import argparse
import os
import sys

import duckdb
import pandas as pd

# Candidate tickers -> sector. Two extra so you can drop the weakest and keep ~10.
CANDIDATES = {
    "AAPL": "Information Technology",
    "MSFT": "Information Technology",
    "NVDA": "Information Technology",
    "AMD": "Information Technology",
    "INTC": "Information Technology",
    "GOOGL": "Communication Services",
    "META": "Communication Services",
    "NFLX": "Communication Services",
    "AMZN": "Consumer Discretionary",
    "TSLA": "Consumer Discretionary",
    "JPM": "Financials",
    "XOM": "Energy",
}

# Older articles may use a previous or sibling ticker. Counts are combined.
ALIASES = {
    "META": ["FB"],
    "GOOGL": ["GOOG"],
}

PATHS_TO_TRY = [
    "hf://datasets/sabareesh88/FNSPID_nasdaq@~parquet/default/train/*.parquet",
    "hf://datasets/sabareesh88/FNSPID_nasdaq/**/*.parquet",
]

SYMBOL_COLS = ["Stock_symbol", "stock_symbol", "symbol", "ticker", "Ticker"]
DATE_COLS = ["Date", "date", "published", "datetime"]


def connect(remote: bool) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    if not remote:
        return con
    con.execute("INSTALL httpfs; LOAD httpfs;")
    token = os.environ.get("HF_TOKEN")
    if token:
        con.execute(f"CREATE SECRET hf_token (TYPE huggingface, TOKEN '{token}');")
    return con


def find_source(con, explicit_path):
    paths = [explicit_path] if explicit_path else PATHS_TO_TRY
    for path in paths:
        try:
            cols = con.execute(f"DESCRIBE SELECT * FROM read_parquet('{path}')").fetchall()
            print(f"Using source: {path}")
            return path, [c[0] for c in cols]
        except Exception as exc:  # noqa: BLE001 - report and try the next path
            print(f"Could not read {path}\n  -> {exc}\n")
    sys.exit("No readable FNSPID source. Paste the errors above back into the chat.")


def pick(columns, candidates, label):
    for name in candidates:
        if name in columns:
            return name
    sys.exit(f"No {label} column found. Columns available: {columns}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--path", help="Override the Parquet path or glob")
    parser.add_argument("--start-year", type=int, default=2019)
    parser.add_argument("--end-year", type=int, default=2023)
    parser.add_argument("--min-per-year", type=int, default=300,
                        help="Minimum articles per year for a ticker to pass")
    parser.add_argument("--out", default="fnspid_coverage.csv")
    args = parser.parse_args()

    con = connect(remote=not args.path or args.path.startswith(('hf://', 'http')))
    path, columns = find_source(con, args.path)
    print(f"Columns: {columns}\n")

    sym_col = pick(columns, SYMBOL_COLS, "ticker")
    date_col = pick(columns, DATE_COLS, "date")

    total_rows = con.execute(f"SELECT COUNT(*) FROM read_parquet('{path}')").fetchone()[0]
    print(f"Total rows in source: {total_rows:,}  (expect ~15.5M if fully converted)\n")

    alias_to_main = {t: t for t in CANDIDATES}
    for main_ticker, aliases in ALIASES.items():
        for a in aliases:
            alias_to_main[a] = main_ticker
    symbol_list = ", ".join(f"'{s}'" for s in alias_to_main)

    print("Counting articles per ticker per year (reads two columns only; may take a few minutes)...")
    raw = con.execute(f"""
        SELECT
            UPPER(TRIM(CAST("{sym_col}" AS VARCHAR)))                    AS symbol,
            TRY_CAST(SUBSTR(CAST("{date_col}" AS VARCHAR), 1, 4) AS INT) AS year,
            COUNT(*)                                                      AS articles
        FROM read_parquet('{path}')
        WHERE UPPER(TRIM(CAST("{sym_col}" AS VARCHAR))) IN ({symbol_list})
        GROUP BY 1, 2
    """).df()

    # Show alias contributions so you can see e.g. how many META articles are tagged FB.
    alias_rows = raw[raw["symbol"].isin([a for v in ALIASES.values() for a in v])]
    if not alias_rows.empty:
        print("\nArticles found under alias tickers (folded into the main ticker):")
        print(alias_rows.groupby("symbol")["articles"].sum().to_string())

    raw["ticker"] = raw["symbol"].map(alias_to_main)
    window = raw[(raw["year"] >= args.start_year) & (raw["year"] <= args.end_year)]
    pivot = (window.pivot_table(index="ticker", columns="year", values="articles",
                                aggfunc="sum", fill_value=0)
             .reindex(list(CANDIDATES), fill_value=0))
    for y in range(args.start_year, args.end_year + 1):
        if y not in pivot.columns:
            pivot[y] = 0
    pivot = pivot[sorted(pivot.columns)]

    pivot["min_year"] = pivot.min(axis=1)
    pivot["total"] = pivot.drop(columns="min_year").sum(axis=1)
    pivot["sector"] = pivot.index.map(CANDIDATES)
    pivot["status"] = pivot["min_year"].apply(
        lambda n: "PASS" if n >= args.min_per_year else "WEAK")

    # Overall date range per ticker, outside the window too
    span = raw.groupby("ticker")["year"].agg(first_year="min", last_year="max")
    pivot = pivot.join(span.astype("Int64"))

    pd.set_option("display.width", 200)
    print(f"\nCoverage {args.start_year}-{args.end_year} "
          f"(PASS = at least {args.min_per_year} articles in every year):\n")
    print(pivot.sort_values("total", ascending=False).to_string())

    passing = pivot[pivot["status"] == "PASS"]
    print(f"\nPassing tickers: {len(passing)} of {len(pivot)}")
    print(f"Articles in window across passing tickers: {int(passing['total'].sum()):,}")
    print(f"Sectors covered by passing tickers: {sorted(passing['sector'].unique())}")

    pivot.to_csv(args.out)
    print(f"\nSaved {args.out}")


if __name__ == "__main__":
    main()
