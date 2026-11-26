# Databricks notebook source
# MAGIC %md
# MAGIC # Step 12: Bronze layer
# MAGIC
# MAGIC Loads every landing file **as received** into Delta tables, one row per record, with lineage columns.
# MAGIC Incremental via Auto Loader (`availableNow`): each run picks up only files not seen before, so reruns add nothing.
# MAGIC
# MAGIC | Table | Source path | Format |
# MAGIC |---|---|---|
# MAGIC | `bronze_prices` | `source=tiingo/dataset=prices/` | JSON array |
# MAGIC | `bronze_company_meta` | `source=tiingo/dataset=meta/` | JSON object |
# MAGIC | `bronze_news_finnhub` | `source=finnhub/dataset=company_news/` | JSON array |
# MAGIC | `bronze_news_fnspid` | `source=fnspid/` | Parquet |
# MAGIC
# MAGIC JSON values are kept as strings (`inferColumnTypes=false`); typing happens in Silver.

# COMMAND ----------

# ruff: noqa: F821  (spark, dbutils, display are provided by Databricks)
CATALOG, SCHEMA = "cnde", "finsent"
LANDING = f"/Volumes/{CATALOG}/{SCHEMA}/landing"
CHECKPOINTS = f"/Volumes/{CATALOG}/{SCHEMA}/checkpoints"

spark.sql(f"CREATE VOLUME IF NOT EXISTS {CATALOG}.{SCHEMA}.checkpoints")

# COMMAND ----------

from pyspark.sql import functions as F


def _blank_to_null(c):
    return F.when(c != "", c)


def add_lineage(df, with_run_id=True):
    path = F.col("_metadata.file_path")
    return (
        df.withColumn("_source_file", path)
        .withColumn("_ingested_at", F.current_timestamp())
        .withColumn("_ticker", _blank_to_null(F.regexp_extract(path, r"ticker=([^/]+)", 1)))
        .withColumn("_extract_date", _blank_to_null(F.regexp_extract(path, r"extract_date=([^/]+)", 1)))
        .withColumn(
            "_run_id",
            # Tiingo: <run_id>.json ; Finnhub: <from>_<to>_<run_id>.json
            _blank_to_null(F.regexp_extract(path, r"([^/_]+)\.json$", 1)) if with_run_id else F.lit(None).cast("string"),
        )
    )


def load_bronze(table, subdir, fmt="json", with_run_id=True):
    opts = {
        "cloudFiles.format": fmt,
        "cloudFiles.schemaLocation": f"{CHECKPOINTS}/{table}/schema",
        "cloudFiles.partitionColumns": "",  # lineage comes from the path explicitly, not partition inference
    }
    if fmt == "json":
        opts["multiLine"] = "true"  # files are JSON arrays (or a single object for meta)
        opts["cloudFiles.inferColumnTypes"] = "false"  # keep values as received
    stream = spark.readStream.format("cloudFiles").options(**opts).load(f"{LANDING}/{subdir}")
    query = (
        add_lineage(stream, with_run_id)
        .writeStream.option("checkpointLocation", f"{CHECKPOINTS}/{table}/checkpoint")
        .trigger(availableNow=True)
        .toTable(f"{CATALOG}.{SCHEMA}.{table}")
    )
    query.awaitTermination()
    print(f"{table}: done")


# COMMAND ----------

load_bronze("bronze_prices", "source=tiingo/dataset=prices/")
load_bronze("bronze_company_meta", "source=tiingo/dataset=meta/")
load_bronze("bronze_news_fnspid", "source=fnspid/", fmt="parquet", with_run_id=False)
load_bronze("bronze_news_finnhub", "source=finnhub/dataset=company_news/")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Reconciliation with the landing profile (Step 10)
# MAGIC Expected values are from `Docs/profiling/landing_profile.md` (2026-11-25). Counts grow as daily files are synced.

# COMMAND ----------

expected = {  # table: (rows, files) at profiling time
    "bronze_prices": (20_170, 40),
    "bronze_company_meta": (13, 13),
    "bronze_news_finnhub": (140_268, 1_137),
    "bronze_news_fnspid": (93_423, 1),
}
rows = []
for table, (exp_rows, exp_files) in expected.items():
    df = spark.table(f"{CATALOG}.{SCHEMA}.{table}")
    stats = df.agg(F.count("*").alias("rows"), F.countDistinct("_source_file").alias("files")).first()
    rows.append((table, stats.rows, exp_rows, stats.files, exp_files, stats.rows >= exp_rows and stats.files >= exp_files))
display(spark.createDataFrame(rows, "table string, rows long, expected_rows long, files long, expected_files long, ok boolean"))

# COMMAND ----------

# Lineage spot check: every row must carry its file, ticker (except FNSPID) and run id (except FNSPID)
display(
    spark.sql(f"""
    SELECT 'bronze_prices' AS t, count_if(_ticker IS NULL) AS null_ticker, count_if(_run_id IS NULL) AS null_run_id,
           count_if(_extract_date IS NULL) AS null_extract_date FROM {CATALOG}.{SCHEMA}.bronze_prices
    UNION ALL
    SELECT 'bronze_news_finnhub', count_if(_ticker IS NULL), count_if(_run_id IS NULL), count_if(_extract_date IS NULL)
    FROM {CATALOG}.{SCHEMA}.bronze_news_finnhub
    UNION ALL
    SELECT 'bronze_company_meta', count_if(_ticker IS NULL), count_if(_run_id IS NULL), count_if(_extract_date IS NULL)
    FROM {CATALOG}.{SCHEMA}.bronze_company_meta
    """)
)
