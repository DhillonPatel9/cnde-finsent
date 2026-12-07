-- =====================================================================
-- Step 16: Snowflake load (stage, COPY INTO, MERGE, checks)
-- Project: Financial News Sentiment & Price Platform (CNDE, Autumn 2026)
-- Repo path: Scripts/sql/snowflake_load.sql
-- Run after:  Scripts/sql/snowflake_ddl.sql
--
-- How to run
--   Section 1 is ONE-TIME setup and has a manual step (GCS permission)
--   in the middle. Run 1a, do 1b outside Snowflake, then run 1c.
--   Sections 2-5 are the repeatable load: select them and Run All
--   after every new Gold export. Every statement is idempotent.
--
-- Flow
--   GCS serving/ --COPY--> STAGING (truncate + reload)
--   STAGING --MERGE--> MART dimensions --MERGE--> MART facts
--   then row-count, orphan-key and unknown-member checks (section 5)
-- =====================================================================

USE ROLE accountadmin;
USE WAREHOUSE cnde_wh;

-- Spark writes timestamps as UTC instants. Pin the session to UTC so
-- they land in TIMESTAMP_NTZ columns unshifted.
ALTER SESSION SET TIMEZONE = 'UTC';

-- =====================================================================
-- 1. ONE-TIME SETUP: storage integration and stage
-- =====================================================================

-- 1a. Integration (needs ACCOUNTADMIN)
CREATE STORAGE INTEGRATION IF NOT EXISTS gcs_finsent
TYPE = EXTERNAL_STAGE
STORAGE_PROVIDER = 'GCS'
ENABLED = TRUE
STORAGE_ALLOWED_LOCATIONS = ('gcs://cnde-finsent-rs/serving/');

-- Copy the value in the STORAGE_GCP_SERVICE_ACCOUNT row:
DESC STORAGE INTEGRATION gcs_finsent;

-- 1b. MANUAL, outside Snowflake. Someone with bucket admin (Fernando or
-- Dhillon) runs, with the service account from 1a:
--
--   gcloud storage buckets add-iam-policy-binding gs://cnde-finsent-rs \
--     --member=serviceAccount:<STORAGE_GCP_SERVICE_ACCOUNT> \
--     --role=roles/storage.objectViewer
--
-- Permission changes can take a minute or two to apply.

-- 1c. File format and stage, then check Snowflake can see the files
CREATE FILE FORMAT IF NOT EXISTS cnde.staging.ff_parquet
    TYPE = PARQUET;

CREATE STAGE IF NOT EXISTS cnde.staging.serving
    URL = 'gcs://cnde-finsent-rs/serving/'
    STORAGE_INTEGRATION = gcs_finsent
    FILE_FORMAT = cnde.staging.ff_parquet;

-- Expect .parquet part files plus _SUCCESS / _committed_* markers:
LIST @cnde.staging.serving;

-- =====================================================================
-- 2. STAGING: truncate and reload from the latest export
-- =====================================================================
-- FORCE = TRUE: COPY normally skips files it loaded in the last 64 days,
-- which would leave staging empty after the TRUNCATE on a re-run.
-- PATTERN skips Spark's marker files.

TRUNCATE TABLE cnde.staging.gold_sentiment_daily;
COPY INTO cnde.staging.gold_sentiment_daily
FROM @cnde.staging.serving/gold_sentiment_daily/
PATTERN = '.*[.]parquet'
MATCH_BY_COLUMN_NAME = CASE_INSENSITIVE
FORCE = TRUE;

TRUNCATE TABLE cnde.staging.gold_article_sentiment;
COPY INTO cnde.staging.gold_article_sentiment
FROM @cnde.staging.serving/gold_article_sentiment/
PATTERN = '.*[.]parquet'
MATCH_BY_COLUMN_NAME = CASE_INSENSITIVE
FORCE = TRUE;

TRUNCATE TABLE cnde.staging.model_versions;
COPY INTO cnde.staging.model_versions
FROM @cnde.staging.serving/model_versions/
PATTERN = '.*[.]parquet'
MATCH_BY_COLUMN_NAME = CASE_INSENSITIVE
FORCE = TRUE;

-- Company versions. Preferred source: CSV exported from Cloud SQL
-- (company, ticker_history, sector, exchange) to serving/dim_company/.
-- When that export exists, comment out the INSERT below and use:
--
--   COPY INTO cnde.staging.company_versions
--   FROM @cnde.staging.serving/dim_company/
--   FILE_FORMAT = (TYPE = CSV SKIP_HEADER = 1
--                  FIELD_OPTIONALLY_ENCLOSED_BY = '"'
--                  NULL_IF = ('', 'NULL'))
--   PATTERN = '.*[.]csv'
--   FORCE = TRUE;
--
-- Fallback (handoff-approved): seed in SQL. One row per version;
-- valid_to is inclusive, NULL = current. WMT moved NYSE -> NASDAQ on
-- 2025-12-09. CHECK sector and exchange against Cloud SQL.
TRUNCATE TABLE cnde.staging.company_versions;
INSERT INTO cnde.staging.company_versions (
    ticker, company_name, sector_name, exchange_code, valid_from, valid_to
)
VALUES
(
    'GOOG', 'Alphabet Inc. (Class C)', 'Communication Services', 'NASDAQ',
    '2018-12-01', NULL
),
(
    'DIS', 'The Walt Disney Company', 'Communication Services', 'NYSE',
    '2018-12-01', NULL
),
(
    'NVDA', 'NVIDIA Corporation', 'Information Technology', 'NASDAQ',
    '2018-12-01', NULL
),
(
    'INTC', 'Intel Corporation', 'Information Technology', 'NASDAQ',
    '2018-12-01', NULL
),
(
    'AMD', 'Advanced Micro Devices, Inc.', 'Information Technology',
    'NASDAQ', '2018-12-01', NULL
),
(
    'WMT', 'Walmart Inc.', 'Consumer Staples', 'NYSE',
    '2018-12-01', '2025-12-08'
),
(
    'WMT', 'Walmart Inc.', 'Consumer Staples', 'NASDAQ',
    '2025-12-09', NULL
),
(
    'XOM', 'Exxon Mobil Corporation', 'Energy', 'NYSE',
    '2018-12-01', NULL
),
(
    'GS', 'The Goldman Sachs Group, Inc.', 'Financials', 'NYSE',
    '2018-12-01', NULL
),
(
    'BA', 'The Boeing Company', 'Industrials', 'NYSE',
    '2018-12-01', NULL
),
(
    'MRK', 'Merck & Co., Inc.', 'Health Care', 'NYSE',
    '2018-12-01', NULL
);

-- Quick look: expect 20,050 / 211,329 / 1 / 11
SELECT
    'gold_sentiment_daily' AS staging_table,
    COUNT(*) AS row_count
FROM cnde.staging.gold_sentiment_daily
UNION ALL
SELECT
    'gold_article_sentiment' AS staging_table,
    COUNT(*) AS row_count
FROM cnde.staging.gold_article_sentiment
UNION ALL
SELECT
    'model_versions' AS staging_table,
    COUNT(*) AS row_count
FROM cnde.staging.model_versions
UNION ALL
SELECT
    'company_versions' AS staging_table,
    COUNT(*) AS row_count
FROM cnde.staging.company_versions;

-- =====================================================================
-- 3. DIMENSIONS
-- =====================================================================

-- 3a. dim_date: calendar from 2018-12-01 (or the earliest headline
-- date, if earlier) to 2026-12-31 (or the latest trading date, if
-- later). is_trading_day and trading_day_seq come from the trading days
-- present in Gold, so they are refreshed on every run.
MERGE INTO cnde.mart.dim_date AS t
USING (
    WITH bounds AS (
        SELECT
            LEAST(
                '2018-12-01'::DATE,
                COALESCE(
                    (
                        SELECT MIN(published_at_utc::DATE)
                        FROM cnde.staging.gold_article_sentiment
                    ),
                    '2018-12-01'::DATE
                )
            ) AS start_date,
            GREATEST(
                '2026-12-31'::DATE,
                COALESCE(
                    (
                        SELECT MAX(trading_date)
                        FROM cnde.staging.gold_sentiment_daily
                    ),
                    '2026-12-31'::DATE
                )
            ) AS end_date
    ),

    seq AS (
        SELECT SEQ4() AS n
        FROM TABLE(GENERATOR(ROWCOUNT => 20000))
    ),

    days AS (
        SELECT DATEADD(DAY, seq.n, bounds.start_date) AS d
        FROM bounds
        CROSS JOIN seq
        WHERE DATEADD(DAY, seq.n, bounds.start_date) <= bounds.end_date
    ),

    trading AS (
        SELECT DISTINCT trading_date
        FROM cnde.staging.gold_sentiment_daily
    ),

    cal AS (
        SELECT
            days.d,
            (trading.trading_date IS NOT NULL) AS is_trading_day
        FROM days
        LEFT JOIN trading ON days.d = trading.trading_date
    )

    SELECT
        TO_NUMBER(TO_CHAR(d, 'YYYYMMDD')) AS date_key,
        d AS full_date,
        DECODE(
            DAYOFWEEKISO(d),
            1, 'Monday', 2, 'Tuesday', 3, 'Wednesday', 4, 'Thursday',
            5, 'Friday', 6, 'Saturday', 7, 'Sunday'
        ) AS day_of_week,
        DAYOFWEEKISO(d) AS day_of_week_num,
        MONTH(d) AS month,
        TO_CHAR(d, 'MMMM') AS month_name,
        QUARTER(d) AS quarter,
        YEAR(d) AS year,
        is_trading_day,
        CASE
            WHEN is_trading_day
                THEN
                    ROW_NUMBER() OVER (
                        PARTITION BY is_trading_day ORDER BY d
                    )
        END AS trading_day_seq
    FROM cal
) AS s
    ON t.date_key = s.date_key
WHEN MATCHED THEN
    UPDATE SET
        t.is_trading_day = s.is_trading_day,
        t.trading_day_seq = s.trading_day_seq
WHEN NOT MATCHED THEN INSERT (
    date_key, full_date, day_of_week, day_of_week_num, month, month_name,
    quarter, year, is_trading_day, trading_day_seq
) VALUES (
    s.date_key, s.full_date, s.day_of_week, s.day_of_week_num, s.month,
    s.month_name, s.quarter, s.year, s.is_trading_day, s.trading_day_seq
);

-- 3b. dim_company, SCD Type 2. Each source version (ticker,
-- valid_from) is one row. A new version in Cloud SQL inserts a new row;
-- closing the old version (valid_to set) updates that row to
-- is_current = FALSE. History is never overwritten.
MERGE INTO cnde.mart.dim_company AS t
USING (
    SELECT
        UPPER(TRIM(ticker)) AS ticker,
        company_name,
        sector_name,
        exchange_code,
        valid_from,
        COALESCE(valid_to, '9999-12-31'::DATE) AS valid_to,
        (valid_to IS NULL) AS is_current
    FROM cnde.staging.company_versions
) AS s
    ON t.ticker = s.ticker AND t.valid_from = s.valid_from
WHEN MATCHED AND (
    t.company_name != s.company_name
    OR t.sector_name != s.sector_name
    OR t.exchange_code != s.exchange_code
    OR t.valid_to != s.valid_to
    OR t.is_current != s.is_current
) THEN
    UPDATE SET
        t.company_name = s.company_name,
        t.sector_name = s.sector_name,
        t.exchange_code = s.exchange_code,
        t.valid_to = s.valid_to,
        t.is_current = s.is_current
WHEN NOT MATCHED THEN INSERT (
    ticker, company_name, sector_name, exchange_code,
    valid_from, valid_to, is_current
) VALUES (
    s.ticker, s.company_name, s.sector_name, s.exchange_code,
    s.valid_from, s.valid_to, s.is_current
);

-- 3c. dim_model_version
MERGE INTO cnde.mart.dim_model_version AS t
USING (
    SELECT
        model_version,
        model_name,
        hf_repo,
        hf_commit,
        mlflow_version,
        mlflow_run_id,
        registered_at
    FROM cnde.staging.model_versions
    QUALIFY
        ROW_NUMBER() OVER (
            PARTITION BY model_version ORDER BY registered_at DESC
        ) = 1
) AS s
    ON t.model_version = s.model_version
WHEN MATCHED THEN
    UPDATE SET
        t.model_name = s.model_name,
        t.hf_repo = s.hf_repo,
        t.hf_commit = s.hf_commit,
        t.mlflow_version = s.mlflow_version,
        t.mlflow_run_id = s.mlflow_run_id,
        t.registered_at = s.registered_at
WHEN NOT MATCHED THEN INSERT (
    model_version, model_name, hf_repo, hf_commit,
    mlflow_version, mlflow_run_id, registered_at
) VALUES (
    s.model_version, s.model_name, s.hf_repo, s.hf_commit,
    s.mlflow_version, s.mlflow_run_id, s.registered_at
);

-- 3d. dim_news_source: one row per known (publisher, source_system).
-- Blank publishers are not inserted; their headlines get key -1.
MERGE INTO cnde.mart.dim_news_source AS t
USING (
    SELECT DISTINCT
        TRIM(publisher) AS publisher_name,
        source_system
    FROM cnde.staging.gold_article_sentiment
    WHERE NULLIF(TRIM(publisher), '') IS NOT NULL
) AS s
    ON
        t.publisher_name = s.publisher_name
        AND t.source_system = s.source_system
WHEN NOT MATCHED THEN
    INSERT (publisher_name, source_system)
    VALUES (s.publisher_name, s.source_system);

-- =====================================================================
-- 4. FACTS
-- =====================================================================
-- Lookups fall back to the unknown member (-1) instead of dropping rows,
-- so row counts always match Gold; section 5 reports any -1 keys.
-- company_key = the dim_company version valid on the trading date.

-- 4a. fact_daily_sentiment_price (grain: company x trading day)
MERGE INTO cnde.mart.fact_daily_sentiment_price AS t
USING (
    SELECT
        g.open AS open_price,
        g.high AS high_price,
        g.low AS low_price,
        g.close AS close_price,
        g.adj_close,
        g.volume,
        g.daily_return,
        g.next_day_return,
        g.sentiment_sum,
        g.avg_sentiment,
        g.pct_negative,
        g.rolling_7d_article_count,
        g.rolling_7d_sentiment,
        TO_NUMBER(TO_CHAR(g.trading_date, 'YYYYMMDD')) AS date_key,
        COALESCE(c.company_key, -1) AS company_key,
        COALESCE(m.model_version_key, -1) AS model_version_key,
        COALESCE(g.article_count, 0) AS article_count,
        COALESCE(g.positive_count, 0) AS positive_count,
        COALESCE(g.negative_count, 0) AS negative_count,
        COALESCE(g.neutral_count, 0) AS neutral_count,
        COALESCE(g.news_coverage, 'unknown') AS news_coverage
    FROM cnde.staging.gold_sentiment_daily AS g
    LEFT JOIN cnde.mart.dim_company AS c
        ON
            UPPER(g.ticker) = c.ticker
            AND g.trading_date BETWEEN c.valid_from AND c.valid_to
    LEFT JOIN cnde.mart.dim_model_version AS m
        ON g.model_version = m.model_version
    QUALIFY
        ROW_NUMBER() OVER (
            PARTITION BY g.ticker, g.trading_date ORDER BY g.trading_date
        ) = 1
) AS s
    ON t.date_key = s.date_key AND t.company_key = s.company_key
WHEN MATCHED THEN
    UPDATE SET
        t.model_version_key = s.model_version_key,
        t.open_price = s.open_price,
        t.high_price = s.high_price,
        t.low_price = s.low_price,
        t.close_price = s.close_price,
        t.adj_close = s.adj_close,
        t.volume = s.volume,
        t.daily_return = s.daily_return,
        t.next_day_return = s.next_day_return,
        t.article_count = s.article_count,
        t.positive_count = s.positive_count,
        t.negative_count = s.negative_count,
        t.neutral_count = s.neutral_count,
        t.sentiment_sum = s.sentiment_sum,
        t.avg_sentiment = s.avg_sentiment,
        t.pct_negative = s.pct_negative,
        t.rolling_7d_article_count = s.rolling_7d_article_count,
        t.rolling_7d_sentiment = s.rolling_7d_sentiment,
        t.news_coverage = s.news_coverage,
        t.loaded_at = CURRENT_TIMESTAMP()
WHEN NOT MATCHED THEN INSERT (
    date_key, company_key, model_version_key,
    open_price, high_price, low_price, close_price, adj_close, volume,
    daily_return, next_day_return,
    article_count, positive_count, negative_count, neutral_count,
    sentiment_sum, avg_sentiment, pct_negative,
    rolling_7d_article_count, rolling_7d_sentiment, news_coverage
) VALUES (
    s.date_key, s.company_key, s.model_version_key,
    s.open_price, s.high_price, s.low_price, s.close_price, s.adj_close,
    s.volume, s.daily_return, s.next_day_return,
    s.article_count, s.positive_count, s.negative_count, s.neutral_count,
    s.sentiment_sum, s.avg_sentiment, s.pct_negative,
    s.rolling_7d_article_count, s.rolling_7d_sentiment, s.news_coverage
);

-- 4b. fact_headline_sentiment (grain: article x company)
-- Natural key (source_system, article_id, ticker) makes re-runs update
-- rows instead of duplicating them.
MERGE INTO cnde.mart.fact_headline_sentiment AS t
USING (
    SELECT
        a.source_system,
        a.article_id,
        a.headline,
        a.url,
        a.published_at_utc,
        a.is_date_only,
        a.sentiment_label,
        a.prob_positive,
        a.prob_negative,
        a.prob_neutral,
        a.sentiment_score,
        UPPER(a.ticker) AS ticker,
        COALESCE(c.company_key, -1) AS company_key,
        COALESCE(
            TO_NUMBER(TO_CHAR(a.published_at_utc::DATE, 'YYYYMMDD')), -1
        ) AS published_date_key,
        COALESCE(
            TO_NUMBER(TO_CHAR(a.trading_date, 'YYYYMMDD')), -1
        ) AS trading_date_key,
        COALESCE(ns.source_key, -1) AS source_key,
        COALESCE(m.model_version_key, -1) AS model_version_key
    FROM cnde.staging.gold_article_sentiment AS a
    LEFT JOIN cnde.mart.dim_company AS c
        ON
            UPPER(a.ticker) = c.ticker
            AND a.trading_date BETWEEN c.valid_from AND c.valid_to
    LEFT JOIN cnde.mart.dim_news_source AS ns
        ON
            TRIM(a.publisher) = ns.publisher_name
            AND a.source_system = ns.source_system
    LEFT JOIN cnde.mart.dim_model_version AS m
        ON a.model_version = m.model_version
    QUALIFY
        ROW_NUMBER() OVER (
            PARTITION BY a.source_system, a.article_id, a.ticker
            ORDER BY a.published_at_utc DESC
        ) = 1
) AS s
    ON
        t.source_system = s.source_system
        AND t.article_id = s.article_id
        AND t.ticker = s.ticker
WHEN MATCHED THEN
    UPDATE SET
        t.company_key = s.company_key,
        t.published_date_key = s.published_date_key,
        t.trading_date_key = s.trading_date_key,
        t.source_key = s.source_key,
        t.model_version_key = s.model_version_key,
        t.headline = s.headline,
        t.url = s.url,
        t.published_at_utc = s.published_at_utc,
        t.is_date_only = s.is_date_only,
        t.sentiment_label = s.sentiment_label,
        t.prob_positive = s.prob_positive,
        t.prob_negative = s.prob_negative,
        t.prob_neutral = s.prob_neutral,
        t.sentiment_score = s.sentiment_score,
        t.loaded_at = CURRENT_TIMESTAMP()
WHEN NOT MATCHED THEN INSERT (
    source_system, article_id, ticker, company_key,
    published_date_key, trading_date_key, source_key, model_version_key,
    headline, url, published_at_utc, is_date_only, sentiment_label,
    prob_positive, prob_negative, prob_neutral, sentiment_score
) VALUES (
    s.source_system, s.article_id, s.ticker, s.company_key,
    s.published_date_key, s.trading_date_key, s.source_key,
    s.model_version_key, s.headline, s.url, s.published_at_utc,
    s.is_date_only, s.sentiment_label, s.prob_positive, s.prob_negative,
    s.prob_neutral, s.sentiment_score
);

-- =====================================================================
-- 5. CHECKS (acceptance for Step 16)
-- =====================================================================

-- 5a. Row counts: mart must equal staging (expect 20,050 and 211,329)
SELECT
    'fact_daily_sentiment_price' AS fact_table,
    (
        SELECT COUNT(*) FROM cnde.staging.gold_sentiment_daily
    ) AS staging_rows,
    (
        SELECT COUNT(*) FROM cnde.mart.fact_daily_sentiment_price
    ) AS mart_rows,
    (staging_rows = mart_rows) AS passed
UNION ALL
SELECT
    'fact_headline_sentiment' AS fact_table,
    (
        SELECT COUNT(*) FROM cnde.staging.gold_article_sentiment
    ) AS staging_rows,
    (
        SELECT COUNT(*) FROM cnde.mart.fact_headline_sentiment
    ) AS mart_rows,
    (staging_rows = mart_rows) AS passed;

-- 5b. Orphan keys: fact keys with no dimension row. Snowflake does not
-- enforce foreign keys, so this is the enforcement. Expect all 0.
SELECT
    'daily.date_key' AS fk,
    COUNT(*) AS orphans
FROM cnde.mart.fact_daily_sentiment_price AS f
LEFT JOIN cnde.mart.dim_date AS d ON f.date_key = d.date_key
WHERE d.date_key IS NULL
UNION ALL
SELECT
    'daily.company_key' AS fk,
    COUNT(*) AS orphans
FROM cnde.mart.fact_daily_sentiment_price AS f
LEFT JOIN cnde.mart.dim_company AS c ON f.company_key = c.company_key
WHERE c.company_key IS NULL
UNION ALL
SELECT
    'daily.model_version_key' AS fk,
    COUNT(*) AS orphans
FROM cnde.mart.fact_daily_sentiment_price AS f
LEFT JOIN cnde.mart.dim_model_version AS m
    ON f.model_version_key = m.model_version_key
WHERE m.model_version_key IS NULL
UNION ALL
SELECT
    'headline.company_key' AS fk,
    COUNT(*) AS orphans
FROM cnde.mart.fact_headline_sentiment AS f
LEFT JOIN cnde.mart.dim_company AS c ON f.company_key = c.company_key
WHERE c.company_key IS NULL
UNION ALL
SELECT
    'headline.published_date_key' AS fk,
    COUNT(*) AS orphans
FROM cnde.mart.fact_headline_sentiment AS f
LEFT JOIN cnde.mart.dim_date AS d ON f.published_date_key = d.date_key
WHERE d.date_key IS NULL
UNION ALL
SELECT
    'headline.trading_date_key' AS fk,
    COUNT(*) AS orphans
FROM cnde.mart.fact_headline_sentiment AS f
LEFT JOIN cnde.mart.dim_date AS d ON f.trading_date_key = d.date_key
WHERE d.date_key IS NULL
UNION ALL
SELECT
    'headline.source_key' AS fk,
    COUNT(*) AS orphans
FROM cnde.mart.fact_headline_sentiment AS f
LEFT JOIN cnde.mart.dim_news_source AS ns ON f.source_key = ns.source_key
WHERE ns.source_key IS NULL
UNION ALL
SELECT
    'headline.model_version_key' AS fk,
    COUNT(*) AS orphans
FROM cnde.mart.fact_headline_sentiment AS f
LEFT JOIN cnde.mart.dim_model_version AS m
    ON f.model_version_key = m.model_version_key
WHERE m.model_version_key IS NULL;

-- 5c. Unknown members in use. Expected: source_key -1 for most FNSPID
-- headlines (blank publisher). Anything else above 0 means a lookup
-- failed (e.g. a ticker missing from company_versions): investigate.
SELECT
    'daily.company_key = -1' AS check_name,
    COUNT_IF(company_key = -1) AS row_count
FROM cnde.mart.fact_daily_sentiment_price
UNION ALL
SELECT
    'daily.model_version_key = -1' AS check_name,
    COUNT_IF(model_version_key = -1) AS row_count
FROM cnde.mart.fact_daily_sentiment_price
UNION ALL
SELECT
    'headline.company_key = -1' AS check_name,
    COUNT_IF(company_key = -1) AS row_count
FROM cnde.mart.fact_headline_sentiment
UNION ALL
SELECT
    'headline.published_date_key = -1' AS check_name,
    COUNT_IF(published_date_key = -1) AS row_count
FROM cnde.mart.fact_headline_sentiment
UNION ALL
SELECT
    'headline.source_key = -1 (expected for blank publishers)'
        AS check_name,
    COUNT_IF(source_key = -1) AS row_count
FROM cnde.mart.fact_headline_sentiment
UNION ALL
SELECT
    'headline.model_version_key = -1' AS check_name,
    COUNT_IF(model_version_key = -1) AS row_count
FROM cnde.mart.fact_headline_sentiment;

-- 5d. SCD2 sanity: WMT should show 2 versions, only the NASDAQ one
-- current, and its daily rows should switch exchange on 2025-12-09.
SELECT
    c.ticker,
    c.exchange_code,
    c.valid_from,
    c.valid_to,
    c.is_current,
    COUNT(f.date_key) AS daily_rows
FROM cnde.mart.dim_company AS c
LEFT JOIN cnde.mart.fact_daily_sentiment_price AS f
    ON c.company_key = f.company_key
WHERE c.ticker = 'WMT'
GROUP BY c.ticker, c.exchange_code, c.valid_from, c.valid_to, c.is_current
ORDER BY c.valid_from;
