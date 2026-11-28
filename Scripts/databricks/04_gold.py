# Databricks notebook source
# /// script
# [tool.databricks.environment]
# environment_version = "6"
# ///
# MAGIC %md
# MAGIC # Step 15: Gold layer
# MAGIC
# MAGIC | Table | Grain | Purpose |
# MAGIC |---|---|---|
# MAGIC | `gold_sentiment_daily` | ticker × trading day (**every** trading day, even without news) | price, return, news volume and sentiment side by side |
# MAGIC | `gold_article_sentiment` | article × ticker | headline-level scores (feeds the Snowflake headline fact) |
# MAGIC
# MAGIC Rules:
# MAGIC - Additive measures are stored (`article_count`, `sentiment_sum`, label counts) so weekly/monthly rollups can compute
# MAGIC   correctly weighted averages.
# MAGIC - `avg_sentiment` is **NULL when there are no articles** (0 would wrongly mean "neutral news").
# MAGIC - `rolling_7d_sentiment` = Σ sentiment_sum / Σ article_count over the last 7 trading days (article-weighted).
# MAGIC - `daily_return` uses `adj_close` (splits and dividends adjusted); `next_day_return` is the following session's return.
# MAGIC - `news_coverage` marks which source covers the date, or `gap` for the 2024–2025 period with no news (Step 10 finding),
# MAGIC   so analyses can exclude it instead of treating it as "no news".
# MAGIC
# MAGIC A quality gate runs before the tables are considered published; results go to `dq_results` (layer = `gold`).
# MAGIC Gold is also exported as Parquet to `/Volumes/cnde/finsent/serving/` for the Snowflake load (Step 16).

# COMMAND ----------

# ruff: noqa: F821  (spark, dbutils, display are provided by Databricks)
from datetime import UTC, datetime

from pyspark.sql import Window as W
from pyspark.sql import functions as F

C = "cnde.finsent"
SERVING = f"/Volumes/{C.replace('.', '/')}/serving"
RUN_AT = datetime.now(UTC)
dq = []  # (table, check, metric, threshold, passed)


def check(table, name, metric, threshold=None, ok=None):
    passed = ok if ok is not None else (threshold is None or metric <= threshold)
    dq.append((table, name, float(metric), None if threshold is None else float(threshold), bool(passed)))


spark.sql(f"CREATE VOLUME IF NOT EXISTS {C}.serving")
prices = spark.table(f"{C}.silver_prices")
news = spark.table(f"{C}.silver_news_scored")

# COMMAND ----------

# MAGIC %md
# MAGIC ## gold_article_sentiment

# COMMAND ----------

articles = news.select(
    "article_id", "source_system", "ticker", "headline", "url", "publisher", "published_at_utc", "published_at_et",
    "trading_date", "is_date_only", "sentiment_label", "prob_positive", "prob_negative", "prob_neutral",
    "sentiment_score", "model_version",
)
articles.write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(f"{C}.gold_article_sentiment")

# COMMAND ----------

# MAGIC %md
# MAGIC ## gold_sentiment_daily

# COMMAND ----------

daily_news = news.groupBy("ticker", "trading_date").agg(
    F.count("*").alias("article_count"),
    F.sum("sentiment_score").alias("sentiment_sum"),
    F.sum((F.col("sentiment_label") == "positive").cast("int")).alias("positive_count"),
    F.sum((F.col("sentiment_label") == "negative").cast("int")).alias("negative_count"),
    F.sum((F.col("sentiment_label") == "neutral").cast("int")).alias("neutral_count"),
)

# Which news source covers each date (ranges taken from the data, so the gap is never hard-coded)
ranges = {r.source_system: (r.first, r.last) for r in
          news.groupBy("source_system").agg(F.min("trading_date").alias("first"), F.max("trading_date").alias("last")).collect()}
coverage = F.lit("gap")
for src, (first, last) in ranges.items():
    coverage = F.when(F.col("trading_date").between(F.lit(first), F.lit(last)), F.lit(src)).otherwise(coverage)

model_version = news.select("model_version").distinct().first()[0]

by_ticker = W.partitionBy("ticker").orderBy("trading_date")
last7 = by_ticker.rowsBetween(-6, 0)

daily = (
    prices.select("ticker", F.col("trade_date").alias("trading_date"), "open", "high", "low", "close", "adj_close", "volume")
    .join(daily_news, ["ticker", "trading_date"], "left")
    .fillna(0, subset=["article_count", "positive_count", "negative_count", "neutral_count"])
    .withColumn("sentiment_sum", F.coalesce("sentiment_sum", F.lit(0.0)))
    .withColumn("daily_return", F.col("adj_close") / F.lag("adj_close").over(by_ticker) - 1)
    .withColumn("next_day_return", F.lead("daily_return").over(by_ticker))
    .withColumn("avg_sentiment", F.when(F.col("article_count") > 0, F.col("sentiment_sum") / F.col("article_count")))
    .withColumn("pct_negative", F.when(F.col("article_count") > 0, F.col("negative_count") / F.col("article_count")))
    .withColumn("rolling_7d_article_count", F.sum("article_count").over(last7))
    .withColumn("rolling_7d_sentiment",
                F.when(F.col("rolling_7d_article_count") > 0, F.sum("sentiment_sum").over(last7) / F.col("rolling_7d_article_count")))
    .withColumn("news_coverage", coverage)
    .withColumn("model_version", F.lit(model_version))
    .select("ticker", "trading_date", "open", "high", "low", "close", "adj_close", "volume", "daily_return",
            "next_day_return", "article_count", "sentiment_sum", "positive_count", "negative_count", "neutral_count",
            "avg_sentiment", "pct_negative", "rolling_7d_article_count", "rolling_7d_sentiment", "news_coverage",
            "model_version")
)
daily.write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(f"{C}.gold_sentiment_daily")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Quality gate

# COMMAND ----------

gd = spark.table(f"{C}.gold_sentiment_daily")
ga = spark.table(f"{C}.gold_article_sentiment")
g = gd.agg(
    F.count("*").alias("rows"),
    F.countDistinct("ticker", "trading_date").alias("keys"),
    F.countDistinct("ticker").alias("tickers"),
    F.sum("article_count").alias("articles_in_daily"),
    F.sum(((F.col("article_count") == 0) & F.col("avg_sentiment").isNotNull()).cast("int")).alias("avg_on_empty_days"),
    F.sum(((F.col("avg_sentiment") < -1) | (F.col("avg_sentiment") > 1)).cast("int")).alias("avg_out_of_range"),
    F.sum((F.abs("daily_return") > 0.5).cast("int")).alias("returns_gt_50pct"),
    F.sum(F.col("daily_return").isNull().cast("int")).alias("null_returns"),
).first()
n_prices = prices.count()
n_articles = ga.count()
unmatched = n_articles - g.articles_in_daily  # articles whose trading day has no price row yet (e.g. after the last close)

check("gold_sentiment_daily", "rows_vs_silver_prices", g.rows - n_prices, 0, ok=g.rows == n_prices)
check("gold_sentiment_daily", "duplicate_keys", g.rows - g.keys, 0)
check("gold_sentiment_daily", "tickers", g.tickers, ok=g.tickers == 10)
check("gold_sentiment_daily", "avg_sentiment_on_days_without_news", g.avg_on_empty_days, 0)
check("gold_sentiment_daily", "avg_sentiment_outside_minus1_to_1", g.avg_out_of_range, 0)
check("gold_sentiment_daily", "abs_daily_return_gt_50pct", g.returns_gt_50pct, 0)
check("gold_sentiment_daily", "null_daily_return_first_day_per_ticker", g.null_returns, ok=g.null_returns == g.tickers)
check("gold_article_sentiment", "rows_vs_silver_news_scored", n_articles - news.count(), 0, ok=n_articles == news.count())
check("gold_article_sentiment", "articles_after_last_price_date", unmatched)  # informational
check("gold_article_sentiment", "unscored_articles", ga.filter(F.col("sentiment_label").isNull()).count(), 0)

dq_df = spark.createDataFrame(
    [(RUN_AT, "gold", t, n, m, th, ok) for t, n, m, th, ok in dq],
    "run_at timestamp, layer string, table_name string, check_name string, metric double, threshold double, passed boolean",
)
dq_df.write.mode("append").saveAsTable(f"{C}.dq_results")
display(dq_df.select("table_name", "check_name", "metric", "threshold", "passed"))
assert all(ok for *_, ok in dq), "A Gold quality check failed; see the table above. Tables are NOT exported."

# COMMAND ----------

# MAGIC %md
# MAGIC ## Summary

# COMMAND ----------

display(
    gd.groupBy("ticker").agg(
        F.count("*").alias("trading_days"),
        F.sum("article_count").alias("articles"),
        F.sum((F.col("article_count") > 0).cast("int")).alias("days_with_news"),
        F.round(F.sum("sentiment_sum") / F.sum("article_count"), 3).alias("avg_sentiment"),
        F.round(F.avg("pct_negative"), 3).alias("avg_pct_negative_on_news_days"),
    ).orderBy("ticker")
)
display(gd.groupBy("news_coverage").agg(F.count("*").alias("ticker_days"), F.min("trading_date").alias("first"),
                                        F.max("trading_date").alias("last")).orderBy("first"))
display(ga.groupBy("source_system", "sentiment_label").count().orderBy("source_system", "sentiment_label"))

# COMMAND ----------

# MAGIC %md
# MAGIC ## Export for Snowflake (Step 16)

# COMMAND ----------

for t in ["gold_sentiment_daily", "gold_article_sentiment"]:
    spark.table(f"{C}.{t}").write.mode("overwrite").parquet(f"{SERVING}/{t}")
    print(f"exported {t} -> {SERVING}/{t}")
spark.table(f"{C}.model_versions").write.mode("overwrite").parquet(f"{SERVING}/model_versions")
print(f"exported model_versions -> {SERVING}/model_versions")