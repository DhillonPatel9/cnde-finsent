# Exploratory Data Analysis: Summary (Step 19)

Notebook: `Scripts/analysis/eda_correlations.py`, run on `cnde.finsent.gold_sentiment_daily`.
Outputs: `Docs/eda/correlations.csv`, `Docs/eda/event_study.csv`, `Docs/eda/sentiment_distribution.png`.
Sample: **13,762 company-days with news** across 10 companies (2018-12-03 → 2026-11-24). The 2024–2025 coverage gap and days without articles are excluded. Correlations are Spearman's ρ (rank-based, robust to outliers).

## Key findings

- **Same-day: news tone and price move together.** Daily sentiment and same-day return show a modest positive relationship (ρ = +0.168 overall), strongest for NVDA (+0.421) and BA (+0.196). Much of this is descriptive: headlines often report the day's move ("shares jump", "stock falls"), so tone follows price as much as it leads it.
- **Next-day: no predictive signal.** Sentiment and next-day return show no meaningful relationship (ρ = +0.016 overall; largest INTC +0.069, MRK +0.046). This is consistent with prices absorbing public news within the trading day. **Sentiment is not a trading signal.**
- **News volume tracks volatility, whatever the tone.** Article count and absolute return show a modest positive relationship (ρ = +0.167 overall), strongest for INTC (+0.296) and AMD (+0.219). NVDA is the exception (−0.039): it is covered heavily almost every day, so volume carries little information about which days are unusual.
- **The most negative news days flag risk, not direction.** On each company's bottom-10% sentiment days (1,380 events), the average 5-day move size is **4.32% vs 3.84%** after any news day (about 12% larger). The average 5-day return is similar (+0.56% vs +0.44%), so negative news predicts *bigger* moves rather than *down* moves.
- **Distribution:** daily sentiment centers just above zero (median +0.055), because FinBERT labels about 60% of headlines neutral (Positive 20.8%, Negative 18.7%). Every company's average tone is mildly positive; the share of negative headlines separates companies better (BA 23.2%, GS 21.0% highest; MRK 11.2% lowest).
- **Anomalies and coverage (from profiling):** a 21-month window with no news (Jan 2024 – Nov 2025); FNSPID timestamps are date-only (99.8% at midnight UTC); 3.06% of raw news rows were duplicates (0% after Silver); 87% of FNSPID rows have no publisher; 8 NVDA single-day API requests hit Finnhub's ~250-article cap. Details: `Docs/profiling/landing_findings.md`, `Docs/sentiment_gold_results.md`.

## Correlations by company (Spearman ρ)

| Ticker | News days | Sentiment vs same-day return | Sentiment vs next-day return | Volume vs \|return\| |
|---|---|---|---|---|
| AMD | 1,477 | 0.172 | −0.033 | 0.219 |
| BA | 1,038 | 0.196 | 0.032 | 0.166 |
| DIS | 1,380 | 0.108 | −0.008 | 0.143 |
| GOOG | 1,500 | 0.081 | 0.032 | 0.087 |
| GS | 1,435 | 0.172 | 0.030 | 0.130 |
| INTC | 1,492 | 0.195 | 0.069 | 0.296 |
| MRK | 1,404 | 0.106 | 0.046 | 0.194 |
| NVDA | 1,124 | 0.421 | 0.011 | −0.039 |
| WMT | 1,504 | 0.056 | −0.018 | 0.181 |
| XOM | 1,408 | 0.148 | −0.004 | 0.160 |
| **All** | **13,762** | **0.168** | **0.016** | **0.167** |

## Event study: most negative news days vs. all news days

A negative event is a news day in the bottom 10% of that company's daily sentiment (1,380 of 13,762 news days). Values are average cumulative returns in percent.

| Horizon | Return after negative days | Return after all news days | Move size after negative days | Move size after all news days |
|---|---|---|---|---|
| Next 1 day | 0.190 | 0.088 | 1.899 | 1.694 |
| Next 2 days | 0.201 | 0.174 | 2.672 | 2.421 |
| Next 3 days | 0.314 | 0.260 | 3.276 | 2.978 |
| Next 4 days | 0.396 | 0.347 | 3.842 | 3.440 |
| Next 5 days | 0.556 | 0.436 | 4.320 | 3.844 |

## What this means for the platform

1. **Use sentiment for risk monitoring, not forecasting.** The value is in flagging unusually negative or unusually busy news days, which precede larger price swings, so analysts can review exposure the same evening.
2. **Pair tone with volume.** Volume is the stronger volatility indicator for most companies (INTC, AMD, MRK, WMT); NVDA needs a different baseline because its coverage is always high.
3. **Report results with their limits.** Effects are modest and descriptive, labels are model-generated, and the 2024–2025 gap removes two years from the sample.

## Limitations of this analysis

- Correlation, not causation; same-day effects partly reflect headlines describing the price move.
- No statistical significance tests or transaction costs; the event study compares simple averages.
- FNSPID's date-only timestamps mean some "same-day" historical news may have been published after the close.
- Ticker-relevance noise: some articles only mention the company they are tagged to.
