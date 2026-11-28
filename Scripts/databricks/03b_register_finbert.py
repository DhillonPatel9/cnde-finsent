# Databricks notebook source
# MAGIC %md
# MAGIC # Step 14b: Register FinBERT in MLflow and attach the version to existing scores
# MAGIC
# MAGIC The full scoring run (job `finbert_full_scoring`, 2026-11-27) scored every headline, but MLflow registration failed
# MAGIC (`torchvision` was missing), so scores were stored under the fallback version `ProsusAI/finbert@unknown`.
# MAGIC
# MAGIC Rather than re-scoring for 4+ hours, this notebook:
# MAGIC 1. pins the exact Hugging Face commit of `ProsusAI/finbert`;
# MAGIC 2. **re-scores a random sample of stored headlines and requires identical results**, proving the stored scores came from
# MAGIC    these weights;
# MAGIC 3. registers the model in Unity Catalog (`cnde.finsent.finbert_sentiment`, alias `production`);
# MAGIC 4. relabels the stored scores with the registered version.

# COMMAND ----------

# MAGIC %pip install transformers torch torchvision --quiet

# COMMAND ----------

dbutils.library.restartPython()

# COMMAND ----------

# ruff: noqa: F821  (spark, dbutils, display are provided by Databricks)
import inspect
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

C = "cnde.finsent"
HF_REPO = "ProsusAI/finbert"
REGISTERED = f"{C}.finbert_sentiment"
OLD_VERSION = "ProsusAI/finbert@unknown"
MAX_TOKENS = 64
SAMPLE = 300
TOLERANCE = 1e-4  # max allowed absolute difference in any probability

HF_COMMIT = model_info(HF_REPO).sha
clf = pipeline("text-classification", model=HF_REPO, revision=HF_COMMIT, top_k=None, device=-1)
print(f"{HF_REPO} @ {HF_COMMIT} | transformers {transformers.__version__} | torch {torch.__version__} | mlflow {mlflow.__version__}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1. Verify: re-score a random sample and compare with the stored scores

# COMMAND ----------

scores = spark.table(f"{C}.finbert_headline_scores")
n_old = scores.filter(F.col("model_version") == OLD_VERSION).count()
print(f"stored scores under '{OLD_VERSION}': {n_old:,}")

headlines = spark.table(f"{C}.silver_news").select(F.sha2("headline", 256).alias("text_hash"), "headline").dropDuplicates(
    ["text_hash"]
)
sample = (
    scores.filter(F.col("model_version") == OLD_VERSION)
    .orderBy(F.rand(seed=1)).limit(SAMPLE)
    .join(headlines, "text_hash")
    .collect()
)
outputs = clf([r.headline for r in sample], batch_size=64, truncation=True, max_length=MAX_TOKENS)

max_diff, label_mismatch = 0.0, 0
for r, out in zip(sample, outputs, strict=True):
    p = {d["label"].lower(): float(d["score"]) for d in out}
    max_diff = max(max_diff, abs(p["positive"] - r.prob_positive), abs(p["negative"] - r.prob_negative),
                   abs(p["neutral"] - r.prob_neutral))
    label_mismatch += max(p, key=p.get) != r.sentiment_label
print(f"re-scored {len(sample)} headlines | max probability difference {max_diff:.2e} | label mismatches {label_mismatch}")
assert n_old == 0 or (max_diff <= TOLERANCE and label_mismatch == 0), "Stored scores do not match these weights; do not relabel."

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. Register the model in Unity Catalog (reuses an existing version for the same commit)

# COMMAND ----------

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


mv = existing_version()
if mv is None:
    signature = ModelSignature(inputs=Schema([ColSpec("string")]),
                               outputs=Schema([ColSpec("string", "label"), ColSpec("double", "score")]))
    path_kw = "name" if "name" in inspect.signature(mlflow.transformers.log_model).parameters else "artifact_path"
    with mlflow.start_run(run_name="finbert_register"):
        mlflow.log_params({"hf_repo": HF_REPO, "hf_commit": HF_COMMIT, "max_tokens": MAX_TOKENS,
                           "transformers": transformers.__version__, "torch": torch.__version__})
        mlflow.log_metrics({"verify_sample": len(sample), "verify_max_prob_diff": max_diff,
                            "verify_label_mismatches": label_mismatch})
        mlflow.transformers.log_model(
            transformers_model=clf,
            signature=signature,
            input_example=["Shares rally after the company beats earnings estimates"],
            registered_model_name=REGISTERED,
            **{path_kw: "finbert"},
        )
    newest = max(client.search_model_versions(f"name='{REGISTERED}'"), key=lambda v: int(v.version))
    client.set_model_version_tag(REGISTERED, newest.version, "hf_commit", HF_COMMIT)
    mv = client.get_model_version(REGISTERED, newest.version)
client.set_registered_model_alias(REGISTERED, "production", mv.version)
NEW_VERSION = f"{REGISTERED}/v{mv.version}"
print(f"registered: {NEW_VERSION} | alias production | mlflow_run_id {mv.run_id}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. Relabel the stored scores and the model-version reference table

# COMMAND ----------

spark.sql(f"UPDATE {C}.finbert_headline_scores SET model_version = '{NEW_VERSION}' WHERE model_version = '{OLD_VERSION}'")
spark.sql(f"UPDATE {C}.silver_news_scored SET model_version = '{NEW_VERSION}' WHERE model_version = '{OLD_VERSION}'")

spark.createDataFrame(
    [(NEW_VERSION, "FinBERT", HF_REPO, HF_COMMIT, int(mv.version), mv.run_id,
      datetime.fromtimestamp(mv.creation_timestamp / 1000, UTC))],
    "model_version string, model_name string, hf_repo string, hf_commit string, mlflow_version int, "
    "mlflow_run_id string, registered_at timestamp",
).createOrReplaceTempView("_mv")
spark.sql(f"DELETE FROM {C}.model_versions WHERE model_version = '{OLD_VERSION}'")
spark.sql(f"MERGE INTO {C}.model_versions t USING _mv s ON t.model_version = s.model_version WHEN NOT MATCHED THEN INSERT *")

# COMMAND ----------

check = spark.sql(f"""
SELECT count(*) AS articles,
       count_if(model_version = '{NEW_VERSION}') AS with_registered_version,
       count_if(sentiment_label IS NULL) AS unscored
FROM {C}.silver_news_scored
""").first()
print(f"silver_news_scored: {check.articles:,} articles | {check.with_registered_version:,} carry {NEW_VERSION} | "
      f"{check.unscored} unscored")
display(spark.table(f"{C}.model_versions"))
assert check.with_registered_version == check.articles and check.unscored == 0
