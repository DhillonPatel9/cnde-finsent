# FinSent Analytics: Financial News Sentiment & Price Platform

![CI](https://github.com/DhillonPatel9/cnde-finsent/actions/workflows/ci.yml/badge.svg)

**ADSP 31011 Cloud Native Data Engineering · UChicago MS in Applied Data Science · Autumn 2026**
Riccardo Serafin · Ariana Rodriguez · Fernando Barrios · Dhillon Patel

| | |
|---|---|
| **Live dashboard** | https://finsent-dashboard-419145979070.us-central1.run.app (first load takes 10–20 s while Cloud Run starts) |
| **Video walkthrough** | _Add the MP4 file name in `Video/` or an unlisted link here after recording._ |
| **Executive deck** | `Docs/` (PPTX and PDF) |

## What it does

Investment analysts track companies using news and stock prices, but those live in separate sources and formats, and the tone of the news is rarely measured. FinSent is an automated cloud pipeline that collects daily news and prices for 10 companies across 7 sectors, scores every headline with **FinBERT** (a pretrained financial sentiment model), and serves analysis-ready tables in Snowflake and a public Streamlit dashboard. Every number traces back to its source file, load run and model version.

FinBERT labels are model-generated, not ground truth. The model is used for inference only.

## Architecture

```mermaid
flowchart LR
    subgraph Sources
        T[Tiingo prices API]
        F[Finnhub news API]
        H[FNSPID history dataset]
    end
    S[Cloud Scheduler<br/>8 PM ET weekdays] --> J[Cloud Run Job<br/>daily-ingest]
    T --> J
    F --> J
    H --> L
    J -->|raw JSON / Parquet| L[(GCS landing zone<br/>gs://cnde-finsent-rs/landing)]
    J <-->|watermarks, run logs, DQ| P[(Cloud SQL PostgreSQL<br/>OLTP, 3NF)]
    L -->|landing sync<br/>Databricks CLI| B
    subgraph Databricks["Databricks lakehouse (Unity Catalog cnde.finsent)"]
        B[Bronze<br/>raw + lineage] --> SV[Silver<br/>clean, dedupe,<br/>trading-date align]
        SV --> FB[FinBERT scoring<br/>MLflow model v1]
        FB --> G[Gold<br/>daily + article tables,<br/>quality gate]
    end
    G -->|Parquet export| SE[(GCS serving/)]
    SE -->|COPY INTO + MERGE| W[(Snowflake star schema<br/>CNDE.MART)]
    W --> D[Streamlit dashboard<br/>Cloud Run service]
    CI[GitHub Actions CI<br/>lint, tests, Docker builds] -.-> J
    CI -.-> D
```

| Layer | Technology | Why |
|---|---|---|
| Ingestion | Cloud Run Job + Cloud Scheduler | Incremental daily loads driven by watermarks |
| Operational store (OLTP) | Cloud SQL PostgreSQL, 3NF | Small, frequent, integrity-checked writes: run logs, watermarks, reference data |
| Data lake | Google Cloud Storage | Raw files kept exactly as received |
| Processing + ML | Databricks (Delta, Auto Loader, MLflow) | Spark transforms and FinBERT scoring with a registered, versioned model |
| Serving (OLAP) | Snowflake star schema | Governed analyst SQL with compute isolated from the pipeline |
| Dashboard | Streamlit on Cloud Run | Public, scales to zero, read-only Snowflake user |

**Deviation from the original plan:** Databricks Free Edition runs on AWS and cannot read GCS directly, so landing files are synced into a Unity Catalog volume with the Databricks CLI ("landing sync"), and Gold returns to GCS the same way for Snowflake.

## Results at a glance

| Stage | Rows |
|---|---|
| Raw news (Finnhub 140,268 + FNSPID 93,423) | 233,691 |
| Silver news after cleaning and two-pass dedupe | 211,329 |
| Articles scored by FinBERT (`cnde.finsent.finbert_sentiment` v1) | 211,329 (100%) |
| Gold daily table (10 companies × 2,005 trading days) | 20,050 |
| Snowflake `FACT_DAILY_SENTIMENT_PRICE` / `FACT_HEADLINE_SENTIMENT` | 20,050 / 211,329 (match Gold exactly) |

Details: `Docs/profiling/` (landing profile and findings), `Docs/silver_quality.md`, `Docs/sentiment_gold_results.md`, `Docs/eda_summary.md`, `Docs/star_schema_eer.png`.

## Repository layout

```
.github/workflows/ci.yml      CI: ruff, sqlfluff, pytest, Postgres integration test, Docker builds
BI/                           Streamlit dashboard (app.py, connection.py, queries.py, styles.py)
Docker/                       Dockerfile.ingest, Dockerfile.streamlit, deploy_ingest.sh, cloudbuild.streamlit.yaml
Docs/                         Profiling, data-quality and results reports, diagrams, deck
Scripts/ingestion/            API backfills, daily incremental ingest, Cloud SQL setup
Scripts/profiling/            Landing-zone profiling
Scripts/transform/            Tested transformation rules (headline normalization, trading-date alignment)
Scripts/databricks/           01_bronze, 02_silver, 03_finbert, 03b_register_finbert, 04_gold notebooks
Scripts/analysis/             EDA correlations notebook, selection-cutoff check
Scripts/sql/                  Cloud SQL schema/seed; Snowflake DDL, load, task and analytics SQL
tests/                        pytest suites, fixtures, OLTP checks
Video/                        Video walkthrough
```

## Reproducing the pipeline

### 0. Prerequisites

Python 3.12, Git, the Google Cloud CLI, the Databricks CLI, a Databricks workspace, a Snowflake account, and API keys for Finnhub and Tiingo.

```bash
git clone https://github.com/DhillonPatel9/cnde-finsent.git
cd cnde-finsent
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env               # fill in keys and database settings; never commit .env
python -m pytest -q tests          # all tests should pass
```

`.env` keys: `FINNHUB_API_KEY, TIINGO_API_KEY, HF_TOKEN, GCS_BUCKET, INSTANCE_CONNECTION_NAME, DB_USER, DB_PASSWORD, DB_NAME, GOOGLE_CLOUD_PROJECT`.

```bash
gcloud auth login
gcloud auth application-default login
gcloud config set project <your-project-id>
```

### 1. Ingestion and Cloud SQL

```bash
python Scripts/ingestion/smoke_test_apis.py        # check API keys
python Scripts/ingestion/setup_oltp.py             # create the Cloud SQL schema and seed reference data
python Scripts/ingestion/backfill_prices.py        # Tiingo price history
python Scripts/ingestion/backfill_news_finnhub.py  # Finnhub news (adaptive window splitting)
# FNSPID: run Scripts/ingestion/extract_fnspid.py (in Colab) and upload the Parquet to landing/source=fnspid/
python Scripts/ingestion/daily_ingest.py           # one incremental run locally
bash Docker/deploy_ingest.sh                       # build the image and deploy the Cloud Run job + scheduler
```

### 2. Profiling

```bash
gcloud storage rsync -r gs://<bucket>/landing ./data/landing
python Scripts/profiling/profile_landing.py --local ./data   # writes Docs/profiling/landing_profile.md
```

### 3. Databricks (Bronze → Silver → FinBERT → Gold)

```bash
databricks auth login --host https://<workspace>.cloud.databricks.com
databricks fs cp -r ./data/landing dbfs:/Volumes/cnde/finsent/landing --overwrite   # landing sync
```

Connect the repo as a Databricks **Git folder**, then run these notebooks in order on **Serverless** compute:

1. `Scripts/databricks/01_bronze` (Auto Loader; reruns add zero rows)
2. `Scripts/databricks/02_silver` (cleaning, dedupe, trading-date alignment; prints quality and parity checks)
3. `Scripts/databricks/03_finbert` with the **mode** widget set to `full` (best run as a Databricks Job; it resumes if interrupted)
4. `Scripts/databricks/04_gold` (Gold tables, quality gate, Parquet export to `/Volumes/cnde/finsent/serving`)

`03b_register_finbert` is a one-time repair notebook that registers the model and relabels stored scores after verification; it is not part of a normal run.

Send Gold to the serving bucket for Snowflake:

```bash
databricks fs cp -r dbfs:/Volumes/cnde/finsent/serving ./data/serving --overwrite
gcloud storage rsync -r --delete-unmatched-destination-objects ./data/serving gs://<bucket>/serving
```

### 4. Snowflake star schema

Run in a Snowflake worksheet, in order:

1. `Scripts/sql/snowflake_ddl.sql` (database, schemas, warehouse, mart tables)
2. `Scripts/sql/snowflake_load.sql` (storage integration, stage, `COPY INTO` staging, `MERGE` into the mart incl. SCD Type 2)
3. `Scripts/sql/snowflake_task.sql` (scheduled reload)
4. `Scripts/sql/analytics.sql` (rolling sentiment, next-day returns, rankings)

After creating the storage integration, grant Snowflake's service account read access to the bucket:

```bash
gcloud storage buckets add-iam-policy-binding gs://<bucket> \
  --member=serviceAccount:<STORAGE_GCP_SERVICE_ACCOUNT> --role=roles/storage.objectViewer
```

### 5. Dashboard

Run locally (prompts for the Snowflake password in the sidebar unless `SNOWFLAKE_PASSWORD` is set):

```bash
export SNOWFLAKE_USER=<user> SNOWFLAKE_ROLE=<role>    # PowerShell: $env:SNOWFLAKE_USER = "<user>"
python -m streamlit run BI/app.py
```

Deploy publicly with a read-only Snowflake user whose password lives in Secret Manager:

```bash
gcloud builds submit --config Docker/cloudbuild.streamlit.yaml .
gcloud run deploy finsent-dashboard \
  --image us-central1-docker.pkg.dev/<project>/cnde/finsent-dashboard:latest \
  --region us-central1 --port 8501 --allow-unauthenticated \
  --service-account dashboard-runner@<project>.iam.gserviceaccount.com \
  --set-env-vars "SNOWFLAKE_USER=DASHBOARD_APP,SNOWFLAKE_ROLE=DASHBOARD_RO" \
  --set-secrets SNOWFLAKE_PASSWORD=SNOWFLAKE_DASHBOARD_PASSWORD:latest
```

On Windows PowerShell, keep the quotes around `--set-env-vars`: without them, the comma silently merges both settings into one value.

### 6. Analysis

Run `Scripts/analysis/eda_correlations` in Databricks (Spearman correlations, event study, sentiment distribution) and `python Scripts/analysis/selection_cutoff_check.py` locally (robustness of the company-selection rule). Results: `Docs/eda_summary.md`, `Docs/eda/`.

## Data quality and governance

- **Profiling first:** record counts, null and duplicate rates, schema documentation and API truncation for every source (`Docs/profiling/`).
- **Cleaning rules are tested code:** `Scripts/transform/rules.py` (17 unit tests) is the reference, and the Silver notebook re-checks its Spark logic against it on every run.
- **Quality gates** in Silver and Gold (duplicate keys, null rates, return sanity, row reconciliation) are logged to `cnde.finsent.dq_results`; daily loads log a success-rate check to Cloud SQL.
- **Schema validation:** `tests/test_fixture_schema.py` checks saved API responses for the fields and types the pipeline depends on.
- **No imputation:** missing sentiment stays NULL (never 0); blank publishers map to an "unknown" dimension member; the 2024–2025 news gap is flagged, not filled.
- **Security:** no PII (author fields dropped at extraction); credentials only in Secret Manager or local `.env`; the public dashboard uses a read-only Snowflake user and a dedicated service account.

## Limitations

- No news for Jan 2024 – Nov 2025 (FNSPID ends; Finnhub's free tier covers one year). Prices have no gap.
- FNSPID timestamps are date-only, so same-day look-ahead cannot be ruled out for historical news.
- Some Finnhub articles are tagged to companies they only mention.
- 8 NVDA single-day API requests hit Finnhub's ~250-article cap.

## Team

| Member | Area |
|---|---|
| Dhillon Patel | Ingestion, Cloud SQL (OLTP), repository and CI |
| Fernando Barrios | Profiling, Databricks Bronze/Silver/Gold, FinBERT + MLflow, dashboard deployment |
| Ariana Rodriguez | Snowflake star schema, dashboard |
| Riccardo Serafin | Business case, analysis and recommendations |

_Confirm the areas above match who built what before submitting._

## References

See [`References.md`](References.md).
