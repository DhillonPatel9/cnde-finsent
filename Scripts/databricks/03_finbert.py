# Databricks notebook source
# MAGIC %md
# MAGIC # Step 14: FinBERT sentiment scoring + MLflow
# MAGIC
# MAGIC Scores every Silver headline with `ProsusAI/finbert` (inference only; labels are **model-generated**, not ground truth).
# MAGIC
# MAGIC - **Unique headlines only.** Many articles share a headline (one story tagged to several tickers), so each distinct
# MAGIC   headline text is scored once into `finbert_headline_scores`, then joined back to every article.
# MAGIC - **Incremental and resumable.** Only headlines without a score for the current model version are scored, and results are
# MAGIC   appended in chunks. If the session stops, re-running continues where it left off.
# MAGIC - **MLflow.** The pipeline is logged and registered once in Unity Catalog (`cnde.finsent.finbert_sentiment`, alias
# MAGIC   `production`); every scored row carries that version.
# MAGIC
# MAGIC **Mode** (widget at the top): `test` scores 2,000 headlines and estimates the full run time; `full` scores everything.
# MAGIC Output: `silver_news_scored` = `silver_news` + `sentiment_label`, `prob_positive`, `prob_negative`, `prob_neutral`,
# MAGIC `sentiment_score` (= prob_positive − prob_negative, range −1 to 1), `model_version`.

# COMMAND ----------

# MAGIC %pip install transformers torch torchvision --quiet

# COMMAND ----------

dbutils.library.restartPython()

# COMMAND ----------

# ruff: noqa: F821  (spark, dbutils, display are provided by Databricks)
import inspect
import os
import time
from datetime import UTC, datetime

import mlflow
import torch
import transformers
from huggingface_hub import model_info
from mlflow import MlflowClient
from mlflow.models.signature import ModelSignature
from mlflow.types.schema import ColSpec, Schema
from pyspark.sql import functions as F
from transformers import pipeline

dbutils.widgets.dropdown("mode", "test", ["test", "full"], "Mode")
MODE = dbutils.widgets.get("mode")

C = "cnde.finsent"
HF_REPO = "ProsusAI/finbert"
REGISTERED = f"{C}.finbert_sentiment"
MAX_TOKENS = 64  # headlines are short; truncation keeps CPU inference fast
BATCH = 64
CHUNK = 5_000  # rows scored between writes (progress is saved after each chunk)
TEST_LIMIT = 2_000
SCORES = f"{C}.finbert_headline_scores"

torch.set_num_threads(os.cpu_count() or 4)
print(f"mode={MODE} | cpus={os.cpu_count()} | transformers {transformers.__version__} | torch {torch.__version__}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Load the model and register it in MLflow (once per Hugging Face commit)

# COMMAND ----------

HF_COMMIT = model_info(HF_REPO).sha  # exact weights; also the key used to find the registered MLflow version
clf = pipeline("text-classification", model=HF_REPO, revision=HF_COMMIT, top_k=None, device=-1)

mlflow.set_registry_uri("databricks-uc")
user = spark.sql("SELECT current_user()").first()[0]
mlflow.set_experiment(f"/Users/{user}/cnde_finbert")
client = MlflowClient()


def existing_version():
    try:
        versions = client.search_model_versions(f"name='{REGISTERED}'")
    except Exception:  # noqa: BLE001  (model not registered yet)
        return None
    matches = [v for v in versions if (v.tags or {}).get("hf_commit") == HF_COMMIT]
    return max(matches, key=lambda v: int(v.version)) if matches else None


SIGNATURE = ModelSignature(inputs=Schema([ColSpec("string")]),
                           outputs=Schema([ColSpec("string", "label"), ColSpec("double", "score")]))

try:
    mv = existing_version()
    if mv is None:
        with mlflow.start_run(run_name="finbert_register"):
            mlflow.log_params({"hf_repo": HF_REPO, "hf_commit": HF_COMMIT, "max_tokens": MAX_TOKENS,
                               "transformers": transformers.__version__, "torch": torch.__version__})
            mlflow.transformers.log_model(
                transformers_model=clf,
                **{"name" if "name" in inspect.signature(mlflow.transformers.log_model).parameters else "artifact_path": "finbert"},
                signature=SIGNATURE,
                input_example=["Shares rally after the company beats earnings estimates"],
                registered_model_name=REGISTERED,
            )
        newest = max(client.search_model_versions(f"name='{REGISTERED}'"), key=lambda v: int(v.version))
        client.set_model_version_tag(REGISTERED, newest.version, "hf_commit", HF_COMMIT)
        mv = client.get_model_version(REGISTERED, newest.version)
        print(f"registered {REGISTERED} v{mv.version}")
    client.set_registered_model_alias(REGISTERED, "production", mv.version)
    MODEL_VERSION, MLFLOW_VERSION, RUN_ID = f"{REGISTERED}/v{mv.version}", int(mv.version), mv.run_id
    REGISTERED_AT = datetime.fromtimestamp(mv.creation_timestamp / 1000, UTC)
except Exception as e:  # noqa: BLE001  never let a registry problem block scoring; the version string still pins the exact weights
    print(f"WARNING: MLflow registration failed ({type(e).__name__}: {e}). Scoring continues; send this message to fix it.")
    MODEL_VERSION, MLFLOW_VERSION, RUN_ID, REGISTERED_AT = f"{HF_REPO}@{HF_COMMIT[:12]}", None, None, datetime.now(UTC)

print(f"model_version = {MODEL_VERSION} | hf_commit = {HF_COMMIT} | mlflow_run_id = {RUN_ID}")

# Model-version reference row (feeds Snowflake dim_model_version in Step 16 and Cloud SQL model_version)
spark.createDataFrame(
    [(MODEL_VERSION, "FinBERT", HF_REPO, HF_COMMIT, MLFLOW_VERSION, RUN_ID, REGISTERED_AT)],
    "model_version string, model_name string, hf_repo string, hf_commit string, mlflow_version int, "
    "mlflow_run_id string, registered_at timestamp",
).createOrReplaceTempView("_mv")
spark.sql(f"CREATE TABLE IF NOT EXISTS {C}.model_versions AS SELECT * FROM _mv WHERE false")
spark.sql(f"MERGE INTO {C}.model_versions t USING _mv s ON t.model_version = s.model_version WHEN NOT MATCHED THEN INSERT *")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Score headlines not yet scored for this model version

# COMMAND ----------

spark.sql(f"""
CREATE TABLE IF NOT EXISTS {SCORES} (
  text_hash STRING, sentiment_label STRING, prob_positive DOUBLE, prob_negative DOUBLE, prob_neutral DOUBLE,
  sentiment_score DOUBLE, model_version STRING, scored_at TIMESTAMP)
""")

headlines = spark.table(f"{C}.silver_news").select(F.sha2("headline", 256).alias("text_hash"), "headline").dropDuplicates(
    ["text_hash"]
)
done = spark.table(SCORES).filter(F.col("model_version") == MODEL_VERSION).select("text_hash")
todo_df = headlines.join(done, "text_hash", "left_anti")
n_unique = headlines.count()
todo = (todo_df.limit(TEST_LIMIT) if MODE == "test" else todo_df).collect()
print(f"unique headlines: {n_unique:,} | already scored: {n_unique - todo_df.count():,} | scoring now: {len(todo):,}")

schema = ("text_hash string, sentiment_label string, prob_positive double, prob_negative double, prob_neutral double, "
          "sentiment_score double, model_version string, scored_at timestamp")


def score_chunk(rows):
    outputs = clf([r.headline for r in rows], batch_size=BATCH, truncation=True, max_length=MAX_TOKENS)
    now = datetime.now(UTC)
    result = []
    for r, out in zip(rows, outputs, strict=True):
        p = {d["label"].lower(): float(d["score"]) for d in out}
        label = max(p, key=p.get)
        result.append((r.text_hash, label, p["positive"], p["negative"], p["neutral"],
                       p["positive"] - p["negative"], MODEL_VERSION, now))
    return result


start, scored = time.time(), 0
with mlflow.start_run(run_name=f"finbert_score_{MODE}"):
    mlflow.log_params({"model_version": MODEL_VERSION, "mode": MODE, "batch": BATCH, "max_tokens": MAX_TOKENS})
    for i in range(0, len(todo), CHUNK):
        chunk = todo[i : i + CHUNK]
        spark.createDataFrame(score_chunk(chunk), schema).write.mode("append").saveAsTable(SCORES)
        scored += len(chunk)
        rate = scored / (time.time() - start)
        remaining = (len(todo) - scored) / rate / 60
        print(f"  {scored:,}/{len(todo):,} scored | {rate:,.1f} headlines/s | ~{remaining:,.0f} min left", flush=True)
    elapsed = time.time() - start
    rate = scored / elapsed if elapsed and scored else 0.0
    mlflow.log_metrics({"headlines_scored": scored, "seconds": elapsed, "headlines_per_sec": rate})

if MODE == "test" and rate:
    left = todo_df.count()
    print(f"\nTEST RESULT: {rate:,.1f} headlines/s → the remaining {left:,} headlines need about {left / rate / 60:,.0f} minutes.")
    print("Switch the 'mode' widget at the top to 'full' and click Run all to score everything.")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Build `silver_news_scored`

# COMMAND ----------

scores = spark.table(SCORES).filter(F.col("model_version") == MODEL_VERSION).dropDuplicates(["text_hash"]).drop("scored_at")
scored_news = spark.table(f"{C}.silver_news").withColumn("text_hash", F.sha2("headline", 256)).join(scores, "text_hash", "left")
scored_news.drop("text_hash").write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(f"{C}.silver_news_scored")

sns = spark.table(f"{C}.silver_news_scored")
cov = sns.agg(F.count("*").alias("rows"), F.count("sentiment_label").alias("scored")).first()
pct = 100 * cov.scored / cov.rows
print(f"silver_news_scored: {cov.rows:,} articles | {cov.scored:,} with a FinBERT label ({pct:.2f}%)")

display(
    sns.filter(F.col("sentiment_label").isNotNull())
    .groupBy("source_system", "sentiment_label").count()
    .orderBy("source_system", "sentiment_label")
)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Spot check: 20 random headlines (read them and judge whether the label is sensible)

# COMMAND ----------

display(
    sns.filter(F.col("sentiment_label").isNotNull())
    .orderBy(F.rand(seed=14)).limit(20)
    .select("ticker", "headline", "sentiment_label", F.round("sentiment_score", 3).alias("score"))
)

# COMMAND ----------

if MODE == "full":
    ok = cov.scored == cov.rows
    spark.createDataFrame(
        [(datetime.now(UTC), "silver", "silver_news_scored", "scored_coverage_pct", float(pct), 100.0, ok)],
        "run_at timestamp, layer string, table_name string, check_name string, metric double, threshold double, passed boolean",
    ).write.mode("append").saveAsTable(f"{C}.dq_results")
    assert ok, f"{cov.rows - cov.scored:,} articles have no score; re-run to finish scoring."
