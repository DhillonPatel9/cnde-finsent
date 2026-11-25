# Landing-Zone Profiling Report

Generated 2026-11-25 22:55 UTC by `Scripts/profiling/profile_landing.py` from `data\landing`. All numbers describe raw data as received; nothing here is cleaned. Re-run the script to refresh.

## 1. Inventory

| source | files | raw_rows | unique_rows |
|---|---|---|---|
| finnhub | 1,137 | 140,268 | 135,489 |
| fnspid | 1 | 93,423 | 93,396 |
| tiingo prices | 40 | 20,170 | 20,050 |
| tiingo meta | 13 | 13 | 10 |


## 2. Record counts per source × ticker × year

Unique articles (Finnhub by `id`+ticker, FNSPID by URL+ticker) and unique trading days for Tiingo. Raw vs unique per cell is in `counts_by_source_ticker_year.csv`.

### finnhub

| ticker | 2025 | 2026 | total |
|---|---|---|---|
| AMD | 546 | 11,867 | 12,413 |
| BA | 306 | 4,365 | 4,671 |
| DIS | 316 | 3,145 | 3,461 |
| GOOG | 1,212 | 23,153 | 24,365 |
| GS | 264 | 5,391 | 5,655 |
| INTC | 427 | 18,578 | 19,005 |
| MRK | 223 | 3,336 | 3,559 |
| NVDA | 1,383 | 50,081 | 51,464 |
| WMT | 351 | 5,837 | 6,188 |
| XOM | 229 | 4,479 | 4,708 |
| TOTAL | 5,257 | 130,232 | 135,489 |


### fnspid

| ticker | 2009 | 2010 | 2011 | 2012 | 2013 | 2014 | 2015 | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | total |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| AMD | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 34 | 1,389 | 926 | 891 | 1,063 | 812 | 1,864 | 2,160 | 70 | 9,209 |
| BA | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 703 | 1,327 | 2,025 | 677 | 926 | 417 | 0 | 6,075 |
| DIS | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1,035 | 2,866 | 1,741 | 1,922 | 2,080 | 0 | 9,644 |
| GOOG | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 47 | 2,141 | 2,081 | 1,472 | 1,878 | 2,311 | 0 | 9,930 |
| GS | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 746 | 972 | 805 | 563 | 1,028 | 1,436 | 1,429 | 1,751 | 0 | 8,730 |
| INTC | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 26 | 2,124 | 2,708 | 1,558 | 1,212 | 1,398 | 2,114 | 0 | 11,140 |
| MRK | 35 | 280 | 338 | 415 | 496 | 745 | 685 | 865 | 1,189 | 1,132 | 849 | 803 | 884 | 1,078 | 980 | 0 | 10,774 |
| NVDA | 0 | 0 | 226 | 183 | 144 | 118 | 180 | 337 | 615 | 526 | 508 | 309 | 711 | 2,368 | 5,637 | 0 | 11,862 |
| WMT | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 116 | 1,340 | 2,034 | 1,486 | 1,883 | 1,827 | 0 | 8,686 |
| XOM | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 101 | 543 | 1,523 | 1,242 | 1,959 | 1,978 | 0 | 7,346 |
| TOTAL | 35 | 280 | 564 | 598 | 640 | 863 | 865 | 1,982 | 4,191 | 6,480 | 11,905 | 15,290 | 11,673 | 16,705 | 21,255 | 70 | 93,396 |


### tiingo

| ticker | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 | total |
|---|---|---|---|---|---|---|---|---|---|---|
| AMD | 19 | 252 | 253 | 252 | 251 | 250 | 252 | 250 | 226 | 2,005 |
| BA | 19 | 252 | 253 | 252 | 251 | 250 | 252 | 250 | 226 | 2,005 |
| DIS | 19 | 252 | 253 | 252 | 251 | 250 | 252 | 250 | 226 | 2,005 |
| GOOG | 19 | 252 | 253 | 252 | 251 | 250 | 252 | 250 | 226 | 2,005 |
| GS | 19 | 252 | 253 | 252 | 251 | 250 | 252 | 250 | 226 | 2,005 |
| INTC | 19 | 252 | 253 | 252 | 251 | 250 | 252 | 250 | 226 | 2,005 |
| MRK | 19 | 252 | 253 | 252 | 251 | 250 | 252 | 250 | 226 | 2,005 |
| NVDA | 19 | 252 | 253 | 252 | 251 | 250 | 252 | 250 | 226 | 2,005 |
| WMT | 19 | 252 | 253 | 252 | 251 | 250 | 252 | 250 | 226 | 2,005 |
| XOM | 19 | 252 | 253 | 252 | 251 | 250 | 252 | 250 | 226 | 2,005 |
| TOTAL | 190 | 2,520 | 2,530 | 2,520 | 2,510 | 2,500 | 2,520 | 2,500 | 2,260 | 20,050 |


## 3. Date coverage and the news gap

| source | ticker | articles | first | last | per_year | gap_from | gap_to | gap_days |
|---|---|---|---|---|---|---|---|---|
| finnhub | AMD | 12,413 | 2025-11-30 | 2026-11-25 | 12,594 | 2024-01-09 | 2025-11-30 | 691 |
| finnhub | BA | 4,671 | 2025-11-30 | 2026-11-25 | 4,739 | 2023-12-16 | 2025-11-30 | 715 |
| finnhub | DIS | 3,461 | 2025-11-30 | 2026-11-25 | 3,511 | 2023-12-16 | 2025-11-30 | 715 |
| finnhub | GOOG | 24,365 | 2025-11-30 | 2026-11-25 | 24,720 | 2023-12-16 | 2025-11-30 | 715 |
| finnhub | GS | 5,655 | 2025-11-30 | 2026-11-25 | 5,737 | 2023-12-16 | 2025-11-30 | 715 |
| finnhub | INTC | 19,005 | 2025-11-30 | 2026-11-25 | 19,282 | 2023-12-16 | 2025-11-30 | 715 |
| finnhub | MRK | 3,559 | 2025-11-30 | 2026-11-25 | 3,611 | 2023-12-16 | 2025-11-30 | 715 |
| finnhub | NVDA | 51,464 | 2025-11-30 | 2026-11-25 | 52,215 | 2023-12-16 | 2025-11-30 | 715 |
| finnhub | WMT | 6,188 | 2025-11-30 | 2026-11-25 | 6,278 | 2023-12-16 | 2025-11-30 | 715 |
| finnhub | XOM | 4,708 | 2025-12-01 | 2026-11-25 | 4,790 | 2023-12-16 | 2025-12-01 | 716 |
| fnspid | AMD | 9,209 | 2016-12-12 | 2024-01-09 | 1,302 | 2024-01-09 | 2025-11-30 | 691 |
| fnspid | BA | 6,075 | 2018-05-24 | 2023-12-16 | 1,092 | 2023-12-16 | 2025-11-30 | 715 |
| fnspid | DIS | 9,644 | 2019-06-13 | 2023-12-16 | 2,139 | 2023-12-16 | 2025-11-30 | 715 |
| fnspid | GOOG | 9,930 | 2018-11-13 | 2023-12-16 | 1,951 | 2023-12-16 | 2025-11-30 | 715 |
| fnspid | GS | 8,730 | 2016-01-25 | 2023-12-16 | 1,106 | 2023-12-16 | 2025-11-30 | 715 |
| fnspid | INTC | 11,140 | 2017-12-26 | 2023-12-16 | 1,866 | 2023-12-16 | 2025-11-30 | 715 |
| fnspid | MRK | 10,774 | 2009-07-27 | 2023-12-16 | 749 | 2023-12-16 | 2025-11-30 | 715 |
| fnspid | NVDA | 11,862 | 2011-03-03 | 2023-12-16 | 928 | 2023-12-16 | 2025-11-30 | 715 |
| fnspid | WMT | 8,686 | 2018-12-01 | 2023-12-16 | 1,723 | 2023-12-16 | 2025-11-30 | 715 |
| fnspid | XOM | 7,346 | 2018-06-27 | 2023-12-16 | 1,343 | 2023-12-16 | 2025-12-01 | 716 |
| tiingo | AMD | 2,005 | 2018-12-03 | 2026-11-24 | 251 |  |  |  |
| tiingo | BA | 2,005 | 2018-12-03 | 2026-11-24 | 251 |  |  |  |
| tiingo | DIS | 2,005 | 2018-12-03 | 2026-11-24 | 251 |  |  |  |
| tiingo | GOOG | 2,005 | 2018-12-03 | 2026-11-24 | 251 |  |  |  |
| tiingo | GS | 2,005 | 2018-12-03 | 2026-11-24 | 251 |  |  |  |
| tiingo | INTC | 2,005 | 2018-12-03 | 2026-11-24 | 251 |  |  |  |
| tiingo | MRK | 2,005 | 2018-12-03 | 2026-11-24 | 251 |  |  |  |
| tiingo | NVDA | 2,005 | 2018-12-03 | 2026-11-24 | 251 |  |  |  |
| tiingo | WMT | 2,005 | 2018-12-03 | 2026-11-24 | 251 |  |  |  |
| tiingo | XOM | 2,005 | 2018-12-03 | 2026-11-24 | 251 |  |  |  |


**Months with zero news from either source:** 2009-10 → 2009-10 (1 months), 2024-02 → 2025-10 (21 months). Prices have no comparable gap: 77 weekdays without a price row across the price history, consistent with market holidays.

![monthly news](charts/news_monthly.png)

### Timestamp semantics

| source | rows | midnight_utc_pct | after_16et_pct | weekend_et_pct |
|---|---|---|---|---|
| finnhub | 140,268 | 0.09 | 19.67 | 12.42 |
| fnspid | 93,423 | 99.8 | 99.85 | 21.35 |


FNSPID `Date` samples: `2024-01-09 00:00:00 UTC`, `2024-01-08 00:00:00 UTC`, `2024-01-07 00:00:00 UTC`; 0 values failed to parse. `midnight_utc_pct` near 100% means the source carries dates only; its `after_16et_pct` is then an artifact (00:00 UTC = 19:00/20:00 ET the previous day) and the after-16:00 ET rule cannot apply to it. `after_16et_pct` and `weekend_et_pct` preview how many articles the step-13 trading-date rule will roll forward.

## 4. Null and blank rates

| source | field | rows | null | null_pct | blank | blank_pct |
|---|---|---|---|---|---|---|
| finnhub | id | 140,268 | 0 | 0 | 0 | 0 |
| finnhub | datetime | 140,268 | 0 | 0 | 0 | 0 |
| finnhub | headline | 140,268 | 0 | 0 | 0 | 0 |
| finnhub | summary | 140,268 | 0 | 0 | 2,399 | 1.71 |
| finnhub | url | 140,268 | 0 | 0 | 0 | 0 |
| finnhub | source | 140,268 | 0 | 0 | 0 | 0 |
| finnhub | related | 140,268 | 0 | 0 | 0 | 0 |
| finnhub | category | 140,268 | 0 | 0 | 0 | 0 |
| finnhub | image | 140,268 | 0 | 0 | 6,689 | 4.769 |
| fnspid | Date | 93,423 | 0 | 0 | 0 | 0 |
| fnspid | Article_title | 93,423 | 0 | 0 | 0 | 0 |
| fnspid | Url | 93,423 | 0 | 0 | 0 | 0 |
| fnspid | Publisher | 93,423 | 0 | 0 | 81,460 | 87.195 |
| fnspid | Lsa_summary | 93,423 | 0 | 0 | 11,963 | 12.805 |
| fnspid | Stock_symbol | 93,423 | 0 | 0 | 0 | 0 |
| tiingo_prices | date | 20,170 | 0 | 0 | 0 | 0 |
| tiingo_prices | open | 20,170 | 0 | 0 | 0 | 0 |
| tiingo_prices | high | 20,170 | 0 | 0 | 0 | 0 |
| tiingo_prices | low | 20,170 | 0 | 0 | 0 | 0 |
| tiingo_prices | close | 20,170 | 0 | 0 | 0 | 0 |
| tiingo_prices | volume | 20,170 | 0 | 0 | 0 | 0 |
| tiingo_prices | adjOpen | 20,170 | 0 | 0 | 0 | 0 |
| tiingo_prices | adjHigh | 20,170 | 0 | 0 | 0 | 0 |
| tiingo_prices | adjLow | 20,170 | 0 | 0 | 0 | 0 |
| tiingo_prices | adjClose | 20,170 | 0 | 0 | 0 | 0 |
| tiingo_prices | adjVolume | 20,170 | 0 | 0 | 0 | 0 |
| tiingo_prices | divCash | 20,170 | 0 | 0 | 0 | 0 |
| tiingo_prices | splitFactor | 20,170 | 0 | 0 | 0 | 0 |


## 5. Duplicates

| source | check | rows | unique | duplicates | dup_pct | note |
|---|---|---|---|---|---|---|
| finnhub | id (global) | 140,268 | 107,365 | 32,903 | 23.457 | 23,403 ids legitimately tagged to >1 ticker |
| finnhub | pass 1: id + ticker | 140,268 | 135,489 | 4,779 | 3.407 | overlap/boundary duplicates |
| finnhub | url + ticker | 140,268 | 135,489 | 4,779 | 3.407 |  |
| finnhub | pass 2: norm headline + ticker + date (after pass 1) | 135,489 | 135,457 | 32 | 0.024 | syndicated copies |
| fnspid | pass 1: url + ticker | 93,423 | 93,396 | 27 | 0.029 |  |
| fnspid | pass 2: norm headline + ticker + date (after pass 1) | 93,396 | 91,594 | 1,802 | 1.929 | syndicated copies |
| tiingo_prices | ticker + trade_date | 20,170 | 20,050 | 120 | 0.595 | expected: 5-day re-fetch overlap |


Tiingo overlapping (ticker, date) keys whose values differ between fetches: **10** (`tiingo_overlap_conflicts.csv`). Adjusted prices are re-based after each dividend, so small `adjClose` differences between fetches are expected; Silver keeps the latest `extract_date`. Finnhub rows where `related` ≠ requested ticker: 0.

## 6. Schema by source

| source | field | type | example | description |
|---|---|---|---|---|
| finnhub | category | str | company | Finnhub news category (e.g. 'company') |
| finnhub | datetime | int64 | 1,764,540,180 | Publish time, Unix seconds, UTC |
| finnhub | headline | str | AMD plans frustrating GPU chip change | Article headline (text scored by FinBERT) |
| finnhub | id | int64 | 137,649,635 | Finnhub article id (natural key) |
| finnhub | image | str | https://s.yimg.com/rz/stage/p/yahoo_finance_en-US_h_p_financ… | Thumbnail URL (often blank) |
| finnhub | related | str | AMD | Ticker the article was requested for |
| finnhub | source | str | Yahoo | Publisher name |
| finnhub | summary | str | AMD plans to boost the price of Radeon GPUs by 10% in early … | Short article summary from Finnhub |
| finnhub | url | str | https://finnhub.io/api/news?id=85bf402268c8f0f567265ad4409bb… | Article URL |
| fnspid | Date | str | 2024-01-09 00:00:00 UTC | Publish timestamp as string (UTC) |
| fnspid | Article_title | str | Is iShares Semiconductor ETF (SOXX) a Strong ETF Right Now? | Article headline |
| fnspid | Stock_symbol | str | AMD | Ticker the article is tagged with |
| fnspid | Url | str | https://www.nasdaq.com/articles/is-ishares-semiconductor-etf… | Article URL (natural key; hashed for article_id) |
| fnspid | Publisher | str | Benzinga Newsdesk | Publisher name |
| fnspid | Lsa_summary | str | Taking into account individual holdings, Advanced Micro Devi… | Extractive (LSA) summary from the FNSPID authors |
| tiingo_prices | date | str | 2018-12-03T00:00:00.000Z | Trading date (ISO timestamp at 00:00 UTC) |
| tiingo_prices | close | float64 | 23.71 | Raw close |
| tiingo_prices | high | float64 | 23.75 | Raw high |
| tiingo_prices | low | float64 | 22.37 | Raw low |
| tiingo_prices | open | float64 | 22.48 | Raw open |
| tiingo_prices | volume | int64 | 139,605,406 | Raw share volume |
| tiingo_prices | adjClose | float64 | 23.71 | Adjusted close (use for returns) |
| tiingo_prices | adjHigh | float64 | 23.75 | Adjusted high |
| tiingo_prices | adjLow | float64 | 22.37 | Adjusted low |
| tiingo_prices | adjOpen | float64 | 22.48 | Split/dividend-adjusted open |
| tiingo_prices | adjVolume | int64 | 139,605,406 | Split-adjusted volume |
| tiingo_prices | divCash | float64 | 0 | Cash dividend paid on this date |
| tiingo_prices | splitFactor | float64 | 1 | Split factor on this date (1.0 = none) |
| tiingo_meta | ticker | str | AMD |  |
| tiingo_meta | name | str | Advanced Micro Devices Inc |  |
| tiingo_meta | description | str | Advanced Micro Devices, Inc. (AMD) is a global semiconductor… |  |
| tiingo_meta | startDate | str | 1983-03-21 |  |
| tiingo_meta | endDate | str | 2026-11-24 |  |
| tiingo_meta | exchangeCode | str | NASDAQ |  |


## 7. Finnhub capped requests (≥ 250 articles)

A capped single-day file means that day is probably truncated (window can't be split further). Capped multi-day files from daily runs mean the 2-day re-fetch window may also be truncated. Per-file list in `finnhub_capped_files.csv`.

| ticker | files | capped_single_day | capped_multi_day | median_per_day | p95_per_day | max_per_day | days_ge_cap |
|---|---|---|---|---|---|---|---|
| AMD | 113 | 0 | 0 | 27 | 91 | 165 | 0 |
| BA | 58 | 0 | 0 | 10 | 37 | 92 | 0 |
| DIS | 59 | 0 | 0 | 7 | 21.6 | 130 | 0 |
| GOOG | 192 | 0 | 0 | 67 | 137 | 210 | 0 |
| GS | 62 | 0 | 0 | 14 | 34 | 123 | 0 |
| INTC | 153 | 0 | 0 | 42.5 | 134.15 | 232 | 0 |
| MRK | 56 | 0 | 0 | 9 | 25 | 61 | 0 |
| NVDA | 326 | 8 | 0 | 151 | 241 | 273 | 5 |
| WMT | 62 | 0 | 0 | 15 | 42 | 117 | 0 |
| XOM | 56 | 0 | 0 | 11 | 33 | 91 | 0 |


## 8. Splits, dividends and price sanity

### Split factors ≠ 1

| ticker | trade_date | splitFactor | interpretation |
|---|---|---|---|
| GOOG | 2022-07-18 | 20 | forward split 20:1 |
| MRK | 2021-06-03 | 1.048 | non-integer factor: corporate-action adjustment (e.g. spin-off), not a split |
| NVDA | 2021-07-20 | 4 | forward split 4:1 |
| NVDA | 2024-06-10 | 10 | forward split 10:1 |
| WMT | 2024-02-26 | 3 | forward split 3:1 |


### Dividends

| ticker | dividend_events | total_div_cash | last_dividend |
|---|---|---|---|
| BA | 5 | 10.275 | 2020-02-13 |
| DIS | 9 | 5.89 | 2026-06-30 |
| GOOG | 10 | 2.08 | 2026-09-04 |
| GS | 31 | 74.65 | 2026-09-01 |
| INTC | 23 | 6.545 | 2024-08-07 |
| MRK | 32 | 22.64 | 2026-09-15 |
| NVDA | 31 | 2.62 | 2026-09-10 |
| WMT | 32 | 14.032 | 2026-08-21 |
| XOM | 32 | 29.63 | 2026-11-16 |


### Sanity checks (deduplicated prices)

| check | rows |
|---|---|
| high < low | 0 |
| close outside [low, high] | 0 |
| non-positive close or adjClose | 0 |
| zero volume | 0 |
| \|adj daily return\| > 50% | 0 |
| business days with no price row (≈ market holidays) | 77 |


### Largest adjusted daily moves

| ticker | trade_date | adjClose | adj_return |
|---|---|---|---|
| NVDA | 2026-11-23 | 165.05 | 0.315 |
| INTC | 2026-10-30 | 65.76 | -0.286 |
| INTC | 2024-08-02 | 21.34 | -0.261 |
| NVDA | 2023-05-25 | 37.86 | 0.244 |
| BA | 2020-03-25 | 158.73 | 0.243 |
| BA | 2020-03-16 | 129.61 | -0.238 |
| AMD | 2025-04-09 | 96.84 | 0.238 |
| AMD | 2025-10-06 | 203.71 | 0.237 |
| INTC | 2026-04-24 | 82.54 | 0.236 |
| INTC | 2025-09-18 | 30.57 | 0.228 |


### Tiingo metadata files per ticker

| ticker | meta_files |
|---|---|
| AMD | 1 |
| BA | 2 |
| DIS | 2 |
| GOOG | 1 |
| GS | 1 |
| INTC | 1 |
| MRK | 1 |
| NVDA | 2 |
| WMT | 1 |
| XOM | 1 |

More than one file means a rerun; Bronze keeps both and Silver keeps the latest.

## 9. Volume skew

- **finnhub**: highest NVDA (~52,215/yr), lowest DIS (~3,511/yr), ratio 14.9×.
- **fnspid**: highest DIS (~2,139/yr), lowest MRK (~749/yr), ratio 2.9×.

![articles per ticker](charts/articles_per_ticker.png)
