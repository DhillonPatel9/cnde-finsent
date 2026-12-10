# Silver Layer: Cleaning Results (Step 13)

Built by `Scripts/databricks/02_silver.py` (full rebuild per run) from the Bronze tables in `cnde.finsent`.
Every check below is also appended to `cnde.finsent.dq_results` (layer = `silver`) on each run.

## News: from raw to analysis-ready

| Stage | Rows | Removed | Why |
|---|---|---|---|
| Raw (Finnhub 140,268 + FNSPID 93,423) | 233,691 | | |
| Invalid ticker / missing headline / missing time | 233,691 | 0 | All rows had a valid ticker, headline and timestamp |
| Before first price date (2018-12-03) | 217,990 | 15,701 | FNSPID back to 2009; no returns exist for those dates |
| Pass 1: same article id + ticker | 213,184 | 4,806 | Overlapping fetch windows (matches the Step 10 profile: 4,779 Finnhub + 27 FNSPID) |
| Pass 2: same normalized headline + ticker + trading day | **211,329** | 1,855 | Syndicated copies of one story under different URLs |

Duplicates were 3.06% of in-range rows before cleaning and **0%** after (target < 1%).

| Source | Rows | Tickers | First trading day | Last trading day |
|---|---|---|---|---|
| Finnhub | 135,361 | 10 | 2025-12-01 | 2026-11-25 |
| FNSPID | 75,968 | 10 | 2018-12-03 | 2024-01-09 |

Finnhub's first article (Sunday 2025-11-30) correctly rolls forward to Monday 2025-12-01.

## Quality gates (all passed)

| Check | Result | Target |
|---|---|---|
| `silver_prices` duplicate (ticker, date) keys | 0 | 0 |
| `silver_prices` null `adj_close` | 0 | 0 |
| `silver_prices` adjusted daily moves > 50% | 0 | informational |
| `silver_news` duplicate rate | 0% | < 1% |
| Null rate: headline, url, published_at_utc, trading_date | 0% each | < 2% |
| Articles assigned to a session before their publication date | 0 | 0 (look-ahead guard) |

## Rules applied

- **Trading-date alignment.** Finnhub: published at or after 16:00 ET goes to the next session. FNSPID is date-only (Step 10 finding), so its calendar date is used and `published_at_et` is left NULL. Weekends and market holidays roll forward to the next date present in `silver_prices`; beyond the last price date, to the next weekday.
- **Headline normalization** (for pass 2): lowercase; every Unicode space becomes a space; anything that is not a letter, number or space is removed; whitespace collapsed.
- **Prices:** typed; when the 5-day re-fetch overlaps, the latest extract wins.

## Verification

The Spark logic is checked against the unit-tested Python reference (`Scripts/transform/rules.py`, 17 tests) on a ~4,000-row sample every run: **0 trading-date mismatches, 0 headline mismatches**.

Two engine differences were found and fixed during development, both worth noting as lessons learned:
1. Databricks Photon (RE2 regex) reads the inline flag `(?U)` as "ungreedy", where Java reads it as "Unicode". Whitespace collapsing silently failed for 6.6% of headlines. Fixed by using only flag-free patterns.
2. Non-breaking spaces (`\xa0`) were being deleted, merging words ("isacm"). They now become spaces.

## Missing values and imputation

We do not impute missing values. Sentiment stays NULL on days with no articles (never 0, which would wrongly read as neutral). `daily_return` is NULL on each company's first trading day and `next_day_return` on its last. Headlines with no publisher (87% of FNSPID) map to an "unknown" member (key −1) in Snowflake instead of being dropped. Days in the 2024–2025 news gap keep their prices and are flagged `news_coverage = 'gap'`.
