"""Robustness check for the company-selection rule (>= 300 FNSPID articles every year 2019-2023).

Run from the repo root:  python Scripts/analysis/selection_cutoff_check.py
Reads Docs/profiling/fnspid_coverage.csv (long format: ticker/year/count columns, or wide format:
one row per ticker with one column per year) and prints which candidates pass at each cutoff.
If the same companies pass at every cutoff, the slide can say the exact threshold did not matter.
"""
import re
import sys
from pathlib import Path

import pandas as pd

PATH = Path(sys.argv[1] if len(sys.argv) > 1 else "Docs/profiling/fnspid_coverage.csv")
YEARS = range(2019, 2024)
CUTOFFS = [50, 100, 200, 300, 500]


def per_year_table(cov: pd.DataFrame) -> pd.DataFrame:
    cols = {c.lower(): c for c in cov.columns}
    year_cols = [c for c in cov.columns if re.fullmatch(r"(19|20)\d\d", str(c).strip())]
    ticker = next((cols[k] for k in ("ticker", "stock_symbol", "symbol", "company") if k in cols), cov.columns[0])
    if year_cols:  # wide: one column per year
        wide = cov.set_index(ticker)[year_cols]
        wide.columns = [int(str(c).strip()) for c in wide.columns]
    else:  # long: ticker, year, count
        year = next(cols[k] for k in ("year", "yr") if k in cols)
        count = next((cols[k] for k in ("articles", "count", "n", "n_articles", "article_count") if k in cols),
                     next(c for c in cov.columns if c not in (ticker, year)))
        wide = cov.pivot_table(index=ticker, columns=year, values=count, aggfunc="sum")
    return wide.reindex(columns=list(YEARS)).fillna(0)


if __name__ == "__main__":
    cov = pd.read_csv(PATH)
    print(f"{PATH}: columns = {list(cov.columns)}\n")
    table = per_year_table(cov)
    min_year = table.min(axis=1).sort_values()
    print("Lowest yearly article count 2019-2023, per candidate:")
    print(min_year.astype(int).to_string(), "\n")
    passing = {}
    for cutoff in CUTOFFS:
        passing[cutoff] = sorted(min_year[min_year >= cutoff].index)
        print(f"cutoff {cutoff:>3}: {len(passing[cutoff])} pass -> {passing[cutoff]}")
    same = len({tuple(v) for v in passing.values()}) == 1
    print("\nResult:", "the selection is the same at every cutoff from 50 to 500." if same
          else "the selection changes with the cutoff; report the 300 rule as a judgment call.")
