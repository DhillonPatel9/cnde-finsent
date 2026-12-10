# Databricks notebook source
# MAGIC %md
# MAGIC # EDA: does news sentiment relate to returns? (Step 19)
# MAGIC
# MAGIC Reads `cnde.finsent.gold_sentiment_daily` (read-only) and answers the business questions with numbers:
# MAGIC 1. Does daily sentiment correlate with same-day and next-day returns, by company?
# MAGIC 2. Do strongly negative news days precede larger moves over the next 1–5 days? (event study)
# MAGIC 3. Which companies are most news-sensitive?
# MAGIC 4. Does news **volume**, regardless of tone, relate to volatility (|return|)?
# MAGIC
# MAGIC Only real news days are used: the 2024–2025 coverage gap and days with no articles are excluded.
# MAGIC Spearman correlation is used (rank-based, robust to outliers). |ρ| below about 0.1 is weak, which is normal
# MAGIC for daily news sentiment; report it honestly, and never as a trading signal.
# MAGIC
# MAGIC Outputs (saved to `/Volumes/cnde/finsent/serving/eda/` and displayed for download):
# MAGIC `correlations.csv`, `event_study.csv`, `sentiment_distribution.png`, and summary bullets for `Docs/eda_summary.md`.

# COMMAND ----------

# ruff: noqa: F821  (spark, display are provided by Databricks)
import os

import matplotlib.pyplot as plt
import pandas as pd

OUT = "/Volumes/cnde/finsent/serving/eda"
os.makedirs(OUT, exist_ok=True)

df = spark.table("cnde.finsent.gold_sentiment_daily").toPandas()
df = df.sort_values(["ticker", "trading_date"]).reset_index(drop=True)

# Forward cumulative returns over the next 1-5 sessions (computed on ALL trading days, before filtering)
df_fwd = df.copy()
gross = pd.Series(1.0, index=df.index)
for h in range(1, 6):
    gross = gross * (1 + df.groupby("ticker")["daily_return"].shift(-h))
    df_fwd[f"fwd_{h}d"] = gross - 1

news = df_fwd[(df_fwd["news_coverage"] != "gap") & (df_fwd["article_count"] > 0)].copy()
news["abs_return"] = news["daily_return"].abs()
print(f"{len(df):,} ticker-days in Gold; {len(news):,} with news (gap and empty days excluded)")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1, 3, 4: Spearman correlations per company and overall

# COMMAND ----------


def corr_table(g):
    return pd.Series({
        "news_days": len(g),
        "sent_vs_same_day": g["avg_sentiment"].corr(g["daily_return"], method="spearman"),
        "sent_vs_next_day": g["avg_sentiment"].corr(g["next_day_return"], method="spearman"),
        "volume_vs_abs_return": g["article_count"].corr(g["abs_return"], method="spearman"),
    })


cols = ["avg_sentiment", "daily_return", "next_day_return", "article_count", "abs_return"]
by_ticker = news.groupby("ticker")[cols].apply(corr_table)
overall = corr_table(news).to_frame("ALL").T
result = pd.concat([by_ticker, overall]).round(3)
result["news_days"] = result["news_days"].astype(int)
result.index.name = "ticker"
result.to_csv(f"{OUT}/correlations.csv")
display(result.reset_index())

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2: Event study, the most negative news days vs. all news days
# MAGIC
# MAGIC A "negative event" is a news day in the bottom 10% of that company's daily sentiment.
# MAGIC Compare the average cumulative return over the next 1–5 sessions with the average after any news day.

# COMMAND ----------

news["neg_event"] = news["avg_sentiment"] <= news.groupby("ticker")["avg_sentiment"].transform(lambda s: s.quantile(0.10))
fwd_cols = [f"fwd_{h}d" for h in range(1, 6)]
event = pd.DataFrame({
    "after_negative_days": news.loc[news["neg_event"], fwd_cols].mean(),
    "after_all_news_days": news[fwd_cols].mean(),
    "after_negative_abs": news.loc[news["neg_event"], fwd_cols].abs().mean(),
    "after_all_abs": news[fwd_cols].abs().mean(),
})
event["difference"] = event["after_negative_days"] - event["after_all_news_days"]
event.index = [f"next {h} day{'s' if h > 1 else ''}" for h in range(1, 6)]
event.index.name = "horizon"
event_pct = (event * 100).round(3)
event_pct.to_csv(f"{OUT}/event_study.csv")
print(f"negative events: {int(news['neg_event'].sum()):,} of {len(news):,} news days (values in %)")
display(event_pct.reset_index())

# COMMAND ----------

# MAGIC %md
# MAGIC ## Distribution of daily sentiment

# COMMAND ----------

fig, ax = plt.subplots(figsize=(8, 4.5))
news["avg_sentiment"].plot.hist(bins=40, color="#172A46", ax=ax)
ax.axvline(0, color="#5B6B82", linewidth=1)
ax.set_xlabel("Average daily sentiment (-1 to 1)")
ax.set_ylabel("Ticker-days")
ax.set_title("Daily sentiment on news days")
fig.tight_layout()
fig.savefig(f"{OUT}/sentiment_distribution.png", dpi=200)
display(fig)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Summary bullets for `Docs/eda_summary.md` (copy the printed text)

# COMMAND ----------

r = result.drop(index="ALL")
a = result.loc["ALL"]
d5 = event_pct.loc["next 5 days"]


def strength(rho):
    """Plain-language strength and direction of a Spearman correlation."""
    size = abs(rho)
    word = "no meaningful" if size < 0.05 else "a weak" if size < 0.1 else "a modest" if size < 0.3 else "a strong"
    if size < 0.05:
        return f"{word} relationship (ρ = {rho:+.3f})"
    return f"{word} {'positive' if rho > 0 else 'negative'} relationship (ρ = {rho:+.3f})"


def leaders(col, n=2):
    top = r[col].abs().sort_values(ascending=False).index[:n]
    return ", ".join(f"{t} ({r.loc[t, col]:+.3f})" for t in top)


lines = [
    f"- Sample: {len(news):,} company-days with news across {r.shape[0]} companies (2024–2025 gap and no-news days excluded).",
    (f"- Same-day: sentiment and same-day return show {strength(a['sent_vs_same_day'])} overall; "
    f"strongest for {leaders('sent_vs_same_day')}."),
    (f"- Next-day: sentiment and next-day return show {strength(a['sent_vs_next_day'])} overall; "
    f"strongest for {leaders('sent_vs_next_day')}. Not a trading signal."),
    (f"- News volume vs. volatility (|return|): {strength(a['volume_vs_abs_return'])} overall; "
    f"strongest for {leaders('volume_vs_abs_return')}."),
    (f"- Most negative news days (bottom 10% per company): average 5-day return {d5['after_negative_days']:+.2f}% vs "
    f"{d5['after_all_news_days']:+.2f}% after any news day; average 5-day move size {d5['after_negative_abs']:.2f}% vs "
    f"{d5['after_all_abs']:.2f}%."),
    (f"- Distribution: daily sentiment centers just above zero (median {news['avg_sentiment'].median():+.3f}), "
    "because FinBERT labels most headlines neutral."),
]
print("\n".join(lines))
print(f"\nFiles saved to {OUT}: correlations.csv, event_study.csv, sentiment_distribution.png")
