# FinBERT Scoring and Gold Layer: Results (Steps 14–15)

Notebooks: `Scripts/databricks/03_finbert.py`, `03b_register_finbert.py`, `04_gold.py`. All tables in `cnde.finsent`.

## Step 14: FinBERT sentiment scoring

| Item | Value |
|---|---|
| Model | `ProsusAI/finbert`, Hugging Face commit `0bc2ac10dda6929bcb1f77ccc43c7ec5c424f031` (inference only) |
| MLflow registration | Unity Catalog model `cnde.finsent.finbert_sentiment` **v1**, alias `production`, run `290f21d7c2fb4927b742803eb4bfcb4a` |
| Input | headline, truncated to 64 tokens |
| Articles scored | **211,329 / 211,329 (100%)**, each row carries `model_version = cnde.finsent.finbert_sentiment/v1` |
| Distinct headlines scored | 166,693 (each unique headline scored once, then joined to every article; 21% fewer model calls) |
| Compute | Databricks serverless CPU (4 cores), ~10 headlines/s; one job run of 4h 16m (`finbert_full_scoring`) |
| Output | `silver_news_scored` (articles + scores), `finbert_headline_scores` (score cache), `model_versions` |

`sentiment_score = prob_positive − prob_negative` (−1 to 1). Labels are **model-generated, not ground truth**.

### Label distribution

| Source | Positive | Neutral | Negative | Total |
|---|---|---|---|---|
| Finnhub | 29,147 | 79,695 | 26,519 | 135,361 |
| FNSPID | 14,893 | 48,153 | 12,922 | 75,968 |
| **All** | **44,040 (20.8%)** | **127,848 (60.5%)** | **39,441 (18.7%)** | **211,329** |

### Spot check (20 random headlines, read by hand)

Clear cases are labeled correctly ("Jim Cramer Views Intel As A Winning Turnaround" +0.94; "Intel's foundry ambitions could be slowed" −0.95). Generic headlines ("3 Top Stocks Under $10") are neutral near 0. Some mildly bullish headlines are classed neutral ("AMD: Upside Momentum Ahead", +0.32): FinBERT is conservative.

The spot check also showed **ticker-relevance noise**: Finnhub returns articles that mention a company, not only articles about it ("Why Apple Stock Ascended Today" tagged INTC; "Intel Is Up 5%" tagged NVDA). Daily sentiment per ticker therefore includes some off-topic news, which will weaken sentiment–return relationships.

### Reproducibility incident (lesson learned)

The full run's MLflow registration failed (`torchvision` was not installed), so the notebook's fallback stored scores under `ProsusAI/finbert@unknown` rather than blocking 4 hours of scoring. Instead of re-scoring, `03b_register_finbert.py` re-scored 300 random stored headlines with the pinned commit: **max probability difference 2.8 × 10⁻⁷, 0 label mismatches**. That proved the stored scores came from those exact weights, after which the model was registered and the scores relabeled to v1. The main notebook now installs `torchvision` and pins the Hugging Face commit.

## Step 15: Gold layer

| Table | Grain | Rows |
|---|---|---|
| `gold_sentiment_daily` | ticker × trading day (every day, with or without news) | 20,050 (10 × 2,005) |
| `gold_article_sentiment` | article × ticker | 211,329 |

Daily columns: OHLC, `adj_close`, `volume`, `daily_return` (adjusted), `next_day_return`, additive measures (`article_count`, `sentiment_sum`, positive/negative/neutral counts), `avg_sentiment` and `pct_negative` (**NULL on days without news**), article-weighted `rolling_7d_sentiment`, `news_coverage` (`fnspid` / `gap` / `finnhub`), `model_version`.

### News coverage per ticker

| Coverage | Trading days | From | To |
|---|---|---|---|
| FNSPID | 1,283 | 2018-12-03 | 2024-01-09 |
| **Gap (no news)** | **474** | 2024-01-10 | 2025-11-28 |
| Finnhub | 248 | 2025-12-01 | 2026-11-24 |

### Per-ticker summary

| Ticker | Articles | Days with news (of 2,005) | Avg sentiment | Avg % negative (news days) |
|---|---|---|---|---|
| AMD | 19,180 | 1,477 | 0.065 | 13.4% |
| BA | 9,944 | 1,038 | 0.045 | **23.2%** |
| DIS | 12,946 | 1,380 | 0.011 | 14.9% |
| GOOG | 34,117 | 1,500 | 0.031 | 14.2% |
| GS | 11,663 | 1,435 | 0.007 | 21.0% |
| INTC | 27,937 | 1,492 | 0.032 | 15.2% |
| MRK | 8,130 | 1,404 | **0.170** | 11.2% |
| NVDA | **60,578** | 1,124 | 0.032 | 19.6% |
| WMT | 14,585 | 1,504 | 0.042 | 15.3% |
| XOM | 11,736 | 1,408 | 0.028 | 19.3% |

### Quality gate (all passed; logged to `dq_results`, layer `gold`)

Row count equals `silver_prices` (0 difference); 0 duplicate keys; 10 tickers; 0 days with an average but no articles; 0 averages outside −1..1; 0 daily returns above 50%; exactly 10 null first-day returns (one per ticker); article table equals `silver_news_scored`; 0 unscored articles. **513** articles fall on 2026-11-25, after the last loaded price; they appear in `gold_article_sentiment` and will join the daily table once that day's price is ingested.

### Serving export

Parquet in `/Volumes/cnde/finsent/serving/`: `gold_sentiment_daily/`, `gold_article_sentiment/`, `model_versions/`. Snowflake (Step 16) loads from here.
