# Financial News Sentiment & Price Platform

Cloud-native pipeline that pairs daily stock prices with FinBERT sentiment scores
from financial news for 10 companies, built on GCP, Databricks, Cloud SQL, and Snowflake.

## Tickers
GOOG, DIS, NVDA, INTC, AMD, WMT, XOM, GS, BA, MRK (7 sectors; see `Scripts/ingestion/config.py`).

## Data sources
| Source | Role | Coverage |
|---|---|---|
| FNSPID (Hugging Face) | Historical news backfill | Through 2023 |
| Finnhub | Daily incremental news | Rolling ~1 year |
| Tiingo | Daily prices (split-adjusted) | Full history |

Known gap: no news source covers roughly 2024 to late 2025 (FNSPID ends in 2023; Finnhub free tier reaches back ~1 year).

Extraction filter on FNSPID: project tickers only; `Author` (PII) and full article text removed before landing.

## Repository layout
```
README.md          Architecture, reproduction steps
Docs/              Deck, scope document, profiling reports
Scripts/           Ingestion, profiling, SQL, transformations
Docker/            Dockerfiles and compose files
.github/workflows/ CI/CD
BI/                Streamlit app
Video/             Presentation link
References.md      Citations
```

## Setup
```
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # then fill in your keys
```

## Reproduction (so far)
1. `Scripts/ingestion/check_fnspid_coverage.py`: coverage check that selected the tickers. Results in `Docs/profiling/fnspid_coverage.csv`.
2. `Scripts/ingestion/extract_fnspid.py` (run in Colab): builds the historical news backfill file.
3. `python Scripts/ingestion/smoke_test_apis.py`: verifies API keys; sample responses in `tests/fixtures/`.
