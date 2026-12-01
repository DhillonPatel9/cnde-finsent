-- =====================================================================
-- Step 16: Analytics queries on the Snowflake star schema
-- Project: Financial News Sentiment & Price Platform (CNDE, Autumn 2026)
-- Repo path: Scripts/sql/analytics.sql
-- Run after:  snowflake_ddl.sql, snowflake_load.sql (mart loaded)
--
-- Contents
--   0. View mart.v_daily_company: the daily fact joined to its
--      dimensions (reused by every query here and by the dashboard)
--   1. 7- and 30-trading-day rolling sentiment (window functions)
--   2. Next-day return with LEAD(), and sentiment vs return correlation
--   3. Monthly ranking of companies by sentiment volatility
--   4. Weighted monthly sentiment from additive measures
--   5. Sector roll-up (weighted, through the company dimension)
--
-- Rules followed throughout
--   * Sentiment averages are re-weighted from the additive measures:
--     SUM(sentiment_sum) / SUM(article_count). AVG(avg_sentiment) would
--     give a 1-article day the same weight as a 300-article day.
--   * Sentiment questions exclude the 2024-01-10..2025-11-28 news gap
--     (news_coverage = 'gap') and days with no articles.
--   * Windows partition by ticker, not company_key: WMT has two
--     company_key values (SCD2, NYSE then NASDAQ) but one price history.
--   * Rolling windows count trading days (one fact row per trading day).
-- =====================================================================

USE ROLE accountadmin;
USE WAREHOUSE cnde_wh;

-- ---------------------------------------------------------------------
-- 0. Reusable view: one row per company per trading day, with names
-- ---------------------------------------------------------------------

CREATE OR REPLACE VIEW cnde.mart.v_daily_company
COMMENT = 'Daily fact joined to company, date and model dimensions'
AS
SELECT
    d.full_date AS trading_date,
    d.year,
    d.quarter,
    d.month,
    d.trading_day_seq,
    c.ticker,
    c.company_name,
    c.sector_name,
    c.exchange_code,
    m.model_version,
    f.open_price,
    f.high_price,
    f.low_price,
    f.close_price,
    f.adj_close,
    f.volume,
    f.daily_return,
    f.next_day_return,
    f.article_count,
    f.positive_count,
    f.negative_count,
    f.neutral_count,
    f.sentiment_sum,
    f.avg_sentiment,
    f.pct_negative,
    f.rolling_7d_sentiment,
    f.news_coverage
FROM cnde.mart.fact_daily_sentiment_price AS f
INNER JOIN cnde.mart.dim_date AS d ON f.date_key = d.date_key
INNER JOIN cnde.mart.dim_company AS c ON f.company_key = c.company_key
INNER JOIN cnde.mart.dim_model_version AS m
    ON f.model_version_key = m.model_version_key;

-- ---------------------------------------------------------------------
-- 1. Rolling 7- and 30-trading-day sentiment
-- ---------------------------------------------------------------------
-- Weighted by article count. NULL when the window has no articles
-- (e.g. inside the news gap). rolling_7d_check should equal the
-- rolling_7d_sentiment column computed in Databricks Gold.

SELECT
    ticker,
    trading_date,
    article_count,
    avg_sentiment,
    rolling_7d_sentiment AS rolling_7d_check,
    SUM(sentiment_sum)
        OVER (
            PARTITION BY ticker ORDER BY trading_date
            ROWS BETWEEN 6 PRECEDING AND CURRENT ROW
        )
    / NULLIF(
        SUM(article_count) OVER (
            PARTITION BY ticker ORDER BY trading_date
            ROWS BETWEEN 6 PRECEDING AND CURRENT ROW
        ),
        0
    ) AS rolling_7d_sentiment,
    SUM(sentiment_sum)
        OVER (
            PARTITION BY ticker ORDER BY trading_date
            ROWS BETWEEN 29 PRECEDING AND CURRENT ROW
        )
    / NULLIF(
        SUM(article_count) OVER (
            PARTITION BY ticker ORDER BY trading_date
            ROWS BETWEEN 29 PRECEDING AND CURRENT ROW
        ),
        0
    ) AS rolling_30d_sentiment,
    SUM(article_count) OVER (
        PARTITION BY ticker ORDER BY trading_date
        ROWS BETWEEN 29 PRECEDING AND CURRENT ROW
    ) AS articles_last_30d
FROM cnde.mart.v_daily_company
QUALIFY trading_date >= DATEADD(MONTH, -3, CURRENT_DATE())
ORDER BY ticker, trading_date;

-- ---------------------------------------------------------------------
-- 2a. Next-day return with LEAD()
-- ---------------------------------------------------------------------
-- next_day_return_lead should equal the stored next_day_return.
-- next_day_mismatches counts rows where they differ (expect 0).

WITH lead_calc AS (
    SELECT
        ticker,
        trading_date,
        daily_return,
        next_day_return,
        LEAD(daily_return) OVER (
            PARTITION BY ticker ORDER BY trading_date
        ) AS next_day_return_lead
    FROM cnde.mart.v_daily_company
)

SELECT
    ticker,
    COUNT(*) AS trading_days,
    COUNT_IF(
        ABS(
            COALESCE(next_day_return, 0) - COALESCE(next_day_return_lead, 0)
        ) > 1e-9
    ) AS next_day_mismatches
FROM lead_calc
GROUP BY ticker
ORDER BY ticker;

-- ---------------------------------------------------------------------
-- 2b. Does sentiment line up with same-day and next-day returns?
-- ---------------------------------------------------------------------
-- Pearson correlation per company, news days outside the gap only.
-- next_day_return is the next TRADING day's return (checked in 2a), so
-- it stays correct after the filter removes days without news.
-- Expect weak values; FinBERT labels are model-generated.

SELECT
    ticker,
    sector_name,
    COUNT(*) AS news_days,
    ROUND(CORR(avg_sentiment, daily_return), 3) AS corr_same_day,
    ROUND(CORR(avg_sentiment, next_day_return), 3) AS corr_next_day
FROM cnde.mart.v_daily_company
WHERE news_coverage != 'gap' AND article_count > 0
GROUP BY ticker, sector_name
ORDER BY corr_same_day DESC;

-- ---------------------------------------------------------------------
-- 3. Monthly ranking by sentiment volatility
-- ---------------------------------------------------------------------
-- Volatility = standard deviation of daily sentiment within the month.
-- Months with fewer than 5 news days are left out (too noisy).
-- Rank 1 = most volatile company that month.

WITH monthly AS (
    SELECT
        ticker,
        DATE_TRUNC('MONTH', trading_date) AS month_start,
        COUNT(*) AS news_days,
        SUM(article_count) AS articles,
        STDDEV(avg_sentiment) AS sentiment_volatility
    FROM cnde.mart.v_daily_company
    WHERE news_coverage != 'gap' AND article_count > 0
    GROUP BY ticker, DATE_TRUNC('MONTH', trading_date)
    HAVING COUNT(*) >= 5
)

SELECT
    month_start,
    ticker,
    news_days,
    articles,
    ROUND(sentiment_volatility, 4) AS sentiment_volatility,
    RANK() OVER (
        PARTITION BY month_start ORDER BY sentiment_volatility DESC
    ) AS volatility_rank
FROM monthly
ORDER BY month_start DESC, volatility_rank ASC;

-- ---------------------------------------------------------------------
-- 4. Weighted monthly sentiment from additive measures
-- ---------------------------------------------------------------------
-- weighted_sentiment is the correct monthly figure. naive_avg is shown
-- only to make the point: it averages daily averages and over-weights
-- quiet days. naive_minus_weighted shows how far off it is.

SELECT
    ticker,
    DATE_TRUNC('MONTH', trading_date) AS month_start,
    SUM(article_count) AS articles,
    SUM(positive_count) AS positive,
    SUM(negative_count) AS negative,
    ROUND(SUM(sentiment_sum) / NULLIF(SUM(article_count), 0), 4)
        AS weighted_sentiment,
    ROUND(AVG(avg_sentiment), 4) AS naive_avg,
    ROUND(
        AVG(avg_sentiment)
        - SUM(sentiment_sum) / NULLIF(SUM(article_count), 0),
        4
    ) AS naive_minus_weighted,
    ROUND(SUM(negative_count) / NULLIF(SUM(article_count), 0), 4)
        AS share_negative
FROM cnde.mart.v_daily_company
WHERE news_coverage != 'gap'
GROUP BY ticker, DATE_TRUNC('MONTH', trading_date)
HAVING SUM(article_count) > 0
ORDER BY ticker, month_start;

-- ---------------------------------------------------------------------
-- 5. Sector roll-up (weighted), latest 12 months of news
-- ---------------------------------------------------------------------
-- Uses the company dimension's sector. Weighted the same way, so a
-- heavily covered company (NVDA) counts in proportion to its articles.

SELECT
    sector_name,
    COUNT(DISTINCT ticker) AS companies,
    SUM(article_count) AS articles,
    ROUND(SUM(sentiment_sum) / NULLIF(SUM(article_count), 0), 4)
        AS weighted_sentiment,
    ROUND(SUM(negative_count) / NULLIF(SUM(article_count), 0), 4)
        AS share_negative
FROM cnde.mart.v_daily_company
WHERE
    news_coverage = 'finnhub'
    AND trading_date >= DATEADD(MONTH, -12, CURRENT_DATE())
GROUP BY sector_name
ORDER BY weighted_sentiment DESC;
