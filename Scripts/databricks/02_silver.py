# Databricks notebook source
# MAGIC %md
# MAGIC # Step 13: Silver layer
# MAGIC
# MAGIC Cleans, types and deduplicates Bronze. Full rebuild on every run (idempotent; ~250K rows).
# MAGIC
# MAGIC | Table | Grain | Key rules |
# MAGIC |---|---|---|
# MAGIC | `silver_prices` | ticker × trade_date | typed; latest extract wins over re-fetch overlap; flags \|move\| > 50% |
# MAGIC | `silver_news` | article × ticker | unified Finnhub + FNSPID schema; UTC + ET timestamps; trading-date alignment; two-pass dedupe |
# MAGIC
# MAGIC Rules come from `Docs/profiling/landing_findings.md`:
# MAGIC - **Finnhub** has real timestamps: published at/after 16:00 ET rolls to the next session.
# MAGIC - **FNSPID** is date-only (99.8% at 00:00 UTC): its calendar date is used, never the after-close rule.
# MAGIC - Weekends/holidays roll forward to the next trading day (calendar = dates present in `silver_prices`).
# MAGIC - News before the first price date (2018-12-03) is dropped: no return can be computed for it.
# MAGIC
# MAGIC The Spark expressions mirror `Scripts/transform/rules.py`; the last section checks parity against it.

# COMMAND ----------

# ruff: noqa: F821  (spark, dbutils, display are provided by Databricks)
import os
import sys
from datetime import UTC, datetime

from pyspark.sql import Window as W
from pyspark.sql import functions as F

sys.path.insert(0, os.path.abspath(".."))  # Scripts/ inside the Git folder
import importlib  # noqa: E402, RUF100

import transform.rules  # noqa: E402, RUF100

importlib.reload(transform.rules)  # always use the rules.py just pulled, never a copy cached by an earlier run
from transform.rules import SPARK_SPACE_CLASS, normalize_headline, trading_date_for  # noqa: E402, RUF100

spark.conf.set("spark.sql.session.timeZone", "UTC")  # all timestamp <-> date conversions in UTC

C = "cnde.finsent"
TICKERS = ["GOOG", "DIS", "NVDA", "INTC", "AMD", "WMT", "XOM", "GS", "BA", "MRK"]  # mirrors Scripts/ingestion/config.py
MIN_DATE = "2018-12-03"
ET = "America/New_York"
RUN_AT = datetime.now(UTC)
dq = []  # (table, check, metric, threshold, passed)


def blank_to_null(c):
    c = F.col(c) if isinstance(c, str) else c
    return F.when(F.trim(c) != "", c)


def spark_normalize(c):
    """Spark mirror of rules.normalize_headline. No inline regex flags: '(?U)' means 'ungreedy' on Photon."""
    x = F.lower(F.coalesce(c, F.lit("")))
    x = F.regexp_replace(x, SPARK_SPACE_CLASS, " ")  # every kind of space -> ' '
    x = F.regexp_replace(x, r"[^\p{L}\p{N} ]", "")  # keep letters, numbers, spaces
    x = F.regexp_replace(x, " +", " ")
    return F.trim(x)


def check(table, name, metric, threshold=None, ok=None):
    passed = ok if ok is not None else (threshold is None or metric <= threshold)
    dq.append((table, name, float(metric), None if threshold is None else float(threshold), bool(passed)))


# COMMAND ----------

# MAGIC %md
# MAGIC ## silver_prices

# COMMAND ----------

price_cols = ["open", "high", "low", "close", "adjOpen", "adjHigh", "adjLow", "adjClose", "divCash", "splitFactor"]
renames = {"adjOpen": "adj_open", "adjHigh": "adj_high", "adjLow": "adj_low", "adjClose": "adj_close",
           "divCash": "div_cash", "splitFactor": "split_factor"}

bp = spark.table(f"{C}.bronze_prices")
prices = bp.select(
    F.upper(F.trim("_ticker")).alias("ticker"),
    F.to_date(F.substring("date", 1, 10)).alias("trade_date"),
    *[F.col(c).cast("double").alias(renames.get(c, c)) for c in price_cols],
    F.col("volume").cast("double").cast("bigint").alias("volume"),
    F.col("adjVolume").cast("double").cast("bigint").alias("adj_volume"),
    "_extract_date", "_run_id", "_source_file",
)
latest_first = W.partitionBy("ticker", "trade_date").orderBy(F.col("_extract_date").desc(), F.col("_run_id").desc())
prices = prices.withColumn("_rn", F.row_number().over(latest_first)).filter("_rn = 1").drop("_rn")
by_ticker = W.partitionBy("ticker").orderBy("trade_date")
prices = prices.withColumn(
    "is_large_move", F.coalesce(F.abs(F.col("adj_close") / F.lag("adj_close").over(by_ticker) - 1) > 0.5, F.lit(False))
)
prices.write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(f"{C}.silver_prices")

sp = spark.table(f"{C}.silver_prices")
p = sp.agg(
    F.count("*").alias("rows"),
    F.countDistinct("ticker", "trade_date").alias("keys"),
    F.sum(F.col("adj_close").isNull().cast("int")).alias("null_adj_close"),
    F.sum(F.col("is_large_move").cast("int")).alias("large_moves"),
    F.min("trade_date").alias("first"), F.max("trade_date").alias("last"),
).first()
check("silver_prices", "rows", p.rows, ok=p.rows > 0)
check("silver_prices", "duplicate_keys", p.rows - p.keys, 0)
check("silver_prices", "null_adj_close", p.null_adj_close, 0)
check("silver_prices", "large_moves_gt_50pct", p.large_moves)  # informational
print(f"silver_prices: {p.rows:,} rows, {bp.count() - p.rows:,} overlap duplicates removed, {p.first} → {p.last}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## silver_news: unify both sources

# COMMAND ----------

fh = spark.table(f"{C}.bronze_news_finnhub").select(
    F.col("id").cast("string").alias("article_id"),
    F.lit("finnhub").alias("source_system"),
    F.upper(F.trim("_ticker")).alias("ticker"),
    blank_to_null("headline").alias("headline"),
    blank_to_null("summary").alias("summary"),
    blank_to_null("url").alias("url"),
    blank_to_null("source").alias("publisher"),
    F.timestamp_seconds(F.col("datetime").cast("bigint")).alias("published_at_utc"),
    F.lit(False).alias("is_date_only"),
    "_source_file", "_ingested_at",
)
fn = spark.table(f"{C}.bronze_news_fnspid").select(
    F.sha2(F.col("Url"), 256).alias("article_id"),
    F.lit("fnspid").alias("source_system"),
    F.upper(F.trim("Stock_symbol")).alias("ticker"),
    blank_to_null("Article_title").alias("headline"),
    blank_to_null("Lsa_summary").alias("summary"),
    blank_to_null("Url").alias("url"),
    blank_to_null("Publisher").alias("publisher"),
    F.to_timestamp(F.regexp_replace("Date", r"\s*UTC$", ""), "yyyy-MM-dd HH:mm:ss").alias("published_at_utc"),
    F.lit(True).alias("is_date_only"),
    "_source_file", "_ingested_at",
)
raw = fh.unionByName(fn)
n_raw = raw.count()

valid = raw.filter(F.col("ticker").isin(TICKERS) & F.col("headline").isNotNull() & F.col("published_at_utc").isNotNull())
n_valid = valid.count()
in_range = valid.filter(F.to_date("published_at_utc") >= F.lit(MIN_DATE))
n_in_range = in_range.count()

# Pass 1: same article id + ticker (overlapping fetch windows); keep the most recently ingested copy
p1 = W.partitionBy("source_system", "article_id", "ticker").orderBy(F.col("_ingested_at").desc(), F.col("_source_file").desc())
news = in_range.withColumn("_rn", F.row_number().over(p1)).filter("_rn = 1").drop("_rn")
n_pass1 = news.count()

# COMMAND ----------

# MAGIC %md
# MAGIC ## Trading-date alignment

# COMMAND ----------

et_ts = F.from_utc_timestamp("published_at_utc", ET)  # ET wall-clock time (session time zone is UTC)
# Date-only rows have no real time of day, so their ET timestamp is left NULL rather than shown as 19:00 the day before
news = news.withColumn("published_at_et", F.when(~F.col("is_date_only"), et_ts)).withColumn(
    "candidate_date",
    F.when(F.col("is_date_only"), F.to_date("published_at_utc"))
    .when(F.hour(et_ts) >= 16, F.date_add(F.to_date(et_ts), 1))
    .otherwise(F.to_date(et_ts)),
)

# Calendar: every date -> first trading session on/after it. Trading days = dates in silver_prices;
# after the last price date (prices not loaded yet) fall back to weekdays. Rebuilt every run.
trading_days = sp.select(F.col("trade_date").alias("d")).distinct().withColumn("is_td", F.lit(True))
last_price = p.last
hi = news.agg(F.max("candidate_date")).first()[0]
hi = max(hi, last_price)
all_dates = spark.sql(f"SELECT explode(sequence(DATE'{MIN_DATE}', date_add(DATE'{hi}', 14))) AS cal_date")
cal = all_dates.join(trading_days, all_dates.cal_date == trading_days.d, "left").withColumn(
    "is_session",
    F.when(F.col("cal_date") <= F.lit(last_price), F.coalesce("is_td", F.lit(False))).otherwise(
        F.dayofweek("cal_date").between(2, 6)  # 1 = Sunday, 7 = Saturday
    ),
)
forward = W.orderBy("cal_date").rowsBetween(0, W.unboundedFollowing)
date_map = cal.withColumn("trading_date", F.min(F.when(F.col("is_session"), F.col("cal_date"))).over(forward)).select(
    "cal_date", "trading_date"
)
news = news.join(F.broadcast(date_map), news.candidate_date == date_map.cal_date, "left").drop("cal_date")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Pass 2: syndicated copies (normalized headline + ticker + trading date)

# COMMAND ----------

news = news.withColumn("_norm", spark_normalize(F.col("headline"))).withColumn(
    "headline_hash", F.when(F.col("_norm") != "", F.sha2(F.col("_norm"), 256))
)
p2 = W.partitionBy("ticker", "headline_hash", "trading_date").orderBy("published_at_utc", "source_system", "article_id")
news = (
    news.withColumn("_rn", F.when(F.col("headline_hash").isNull(), F.lit(1)).otherwise(F.row_number().over(p2)))
    .filter("_rn = 1")
    .drop("_rn", "_norm", "candidate_date")
)
silver_cols = ["article_id", "source_system", "ticker", "headline", "summary", "url", "publisher", "published_at_utc",
               "published_at_et", "trading_date", "headline_hash", "is_date_only", "_source_file"]
news.select(*silver_cols).write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(f"{C}.silver_news")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Quality checks (deck targets: duplicate rate < 1%, key-field null rate < 2%)

# COMMAND ----------

sn = spark.table(f"{C}.silver_news")
s = sn.agg(
    F.count("*").alias("rows"),
    F.countDistinct("source_system", "article_id", "ticker").alias("keys"),
    *[F.sum(F.col(c).isNull().cast("int")).alias(f"null_{c}") for c in ["headline", "url", "published_at_utc", "trading_date"]],
    F.sum((F.col("trading_date") < F.to_date("published_at_utc")).cast("int")).alias("trading_before_utc_date"),
).first()
n_final = s.rows
check("silver_news", "rows_raw", n_raw)
check("silver_news", "dropped_invalid_ticker_headline_or_time", n_raw - n_valid)
check("silver_news", "dropped_before_2018_12_03", n_valid - n_in_range)
check("silver_news", "pass1_removed_id_ticker", n_in_range - n_pass1)
check("silver_news", "pass2_removed_syndicated", n_pass1 - n_final)
check("silver_news", "rows_final", n_final, ok=n_final > 0)
check("silver_news", "duplicate_rate_pct", 100 * (n_final - s.keys) / n_final, 1.0)
for c in ["headline", "url", "published_at_utc", "trading_date"]:
    check("silver_news", f"null_rate_pct_{c}", 100 * s[f"null_{c}"] / n_final, 2.0)
# Look-ahead guard: a session can never precede the article's (UTC) publication date for timestamped news.
# FNSPID (date-only) is allowed to equal its calendar date.
check("silver_news", "trading_date_before_publication", s.trading_before_utc_date, 0)

by_source = sn.groupBy("source_system").agg(F.count("*").alias("rows"), F.countDistinct("ticker").alias("tickers"),
                                            F.min("trading_date").alias("first"), F.max("trading_date").alias("last"))
display(by_source)

dq_df = spark.createDataFrame(
    [(RUN_AT, "silver", t, n, m, th, ok) for t, n, m, th, ok in dq],
    "run_at timestamp, layer string, table_name string, check_name string, metric double, threshold double, passed boolean",
)
dq_df.write.mode("append").saveAsTable(f"{C}.dq_results")
display(dq_df.select("table_name", "check_name", "metric", "threshold", "passed"))
assert all(ok for *_, ok in dq), "A Silver quality check failed; see the table above."

# COMMAND ----------

# MAGIC %md
# MAGIC ## Parity with `rules.py` (tested reference implementation)

# COMMAND ----------

days = sorted(r.trade_date for r in sp.select("trade_date").distinct().collect())
sample = (
    sn.sample(fraction=min(1.0, 4000 / n_final), seed=7)
    .select("headline", "is_date_only", "trading_date", F.unix_timestamp("published_at_utc").alias("ts"),
            spark_normalize(F.col("headline")).alias("spark_norm"))
    .collect()
)
td_bad = [r for r in sample if trading_date_for(datetime.fromtimestamp(r.ts, UTC), days, r.is_date_only) != r.trading_date]
hl_bad = [r for r in sample if normalize_headline(r.headline) != r.spark_norm]
print(f"parity sample: {len(sample):,} rows | trading-date mismatches: {len(td_bad)} | headline mismatches: {len(hl_bad)}")
for r in hl_bad[:5]:
    print("  headline:", repr(r.headline), "| python:", repr(normalize_headline(r.headline)), "| spark:", repr(r.spark_norm))
assert not td_bad, f"trading-date parity failed, e.g. {td_bad[:3]}"
assert len(hl_bad) <= 0.001 * len(sample), "headline normalization differs between Spark and rules.py"
