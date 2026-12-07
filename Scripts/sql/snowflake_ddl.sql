-- =====================================================================
-- Step 16: Snowflake DDL (star schema)
-- Project: Financial News Sentiment & Price Platform (CNDE, Autumn 2026)
-- Repo path: Scripts/sql/snowflake_ddl.sql
--
-- What this creates
--   Warehouse CNDE_WH (X-Small, auto-suspend 60 s)
--   Database  CNDE, schemas STAGING and MART
--   STAGING:  one table per Gold export in gs://cnde-finsent-rs/serving/
--             (column names match the Parquet files so COPY INTO can use
--             MATCH_BY_COLUMN_NAME = CASE_INSENSITIVE)
--   MART:     star schema: 4 dimensions + 2 facts, plus unknown-member
--             rows (key -1) in every dimension
--
-- Not in this file (see snowflake_load.sql)
--   storage integration, stage, COPY INTO, MERGE, SCD2 logic,
--   dim_date generation, orphan-key checks
--
-- Notes
--   * Every object name is fully qualified (cnde.<schema>.<table>), so
--     any single statement can be run on its own, whatever the
--     worksheet's current database is.
--   * Re-runnable: CREATE ... IF NOT EXISTS and guarded inserts, so a
--     second run changes nothing. To change a table's columns, drop it
--     first (DROP TABLE cnde.mart.<name>;) and re-run.
--   * Snowflake does not enforce PRIMARY KEY / UNIQUE / FOREIGN KEY
--     (NOT NULL only). They are declared for documentation, BI tools
--     and the EER, and enforced by the orphan-key check in the load.
--   * Snowflake has no CHECK constraints; allowed values are noted in
--     comments and tested in the data-quality queries.
-- =====================================================================

-- ---------------------------------------------------------------------
-- 0. Compute, database, schemas
-- ---------------------------------------------------------------------

CREATE WAREHOUSE IF NOT EXISTS cnde_wh
WITH
WAREHOUSE_SIZE = 'XSMALL'
AUTO_SUSPEND = 60
AUTO_RESUME = TRUE
INITIALLY_SUSPENDED = TRUE
COMMENT = 'CNDE project warehouse; X-Small, suspends after 60 s';

USE WAREHOUSE cnde_wh;

CREATE DATABASE IF NOT EXISTS cnde
COMMENT = 'CNDE Financial News Sentiment & Price Platform';

USE DATABASE cnde;

CREATE SCHEMA IF NOT EXISTS cnde.staging
COMMENT = 'Copies of the Gold Parquet exports, reloaded each run';

CREATE SCHEMA IF NOT EXISTS cnde.mart
COMMENT = 'Star schema for analysts and the Streamlit dashboard';

-- ---------------------------------------------------------------------
-- 1. STAGING tables (mirror the Gold exports column for column)
-- ---------------------------------------------------------------------

-- Source: serving/gold_sentiment_daily/  (grain: ticker x trading_date)
CREATE TABLE IF NOT EXISTS cnde.staging.gold_sentiment_daily (
    ticker VARCHAR(10),
    trading_date DATE,
    open FLOAT,
    high FLOAT,
    low FLOAT,
    close FLOAT,
    adj_close FLOAT,
    volume NUMBER(38, 0),  -- noqa: RF04
    daily_return FLOAT,
    next_day_return FLOAT,
    article_count NUMBER(38, 0),
    positive_count NUMBER(38, 0),
    negative_count NUMBER(38, 0),
    neutral_count NUMBER(38, 0),
    sentiment_sum FLOAT,
    avg_sentiment FLOAT,
    pct_negative FLOAT,
    rolling_7d_article_count NUMBER(38, 0),
    rolling_7d_sentiment FLOAT,
    news_coverage VARCHAR(10),
    model_version VARCHAR(100)
)
COMMENT = 'Copy of gold_sentiment_daily (20,050 rows expected)';

-- Source: serving/gold_article_sentiment/  (grain: article x ticker)
CREATE TABLE IF NOT EXISTS cnde.staging.gold_article_sentiment (
    article_id VARCHAR(64),
    source_system VARCHAR(10),
    ticker VARCHAR(10),
    headline VARCHAR,
    url VARCHAR,  -- noqa: RF04
    publisher VARCHAR(200),
    published_at_utc TIMESTAMP_NTZ,
    published_at_et TIMESTAMP_NTZ,
    trading_date DATE,
    is_date_only BOOLEAN,
    sentiment_label VARCHAR(8),
    prob_positive FLOAT,
    prob_negative FLOAT,
    prob_neutral FLOAT,
    sentiment_score FLOAT,
    model_version VARCHAR(100)
)
COMMENT = 'Copy of gold_article_sentiment (211,329 rows expected)';

-- Source: serving/model_versions/
CREATE TABLE IF NOT EXISTS cnde.staging.model_versions (
    model_version VARCHAR(100),
    model_name VARCHAR(100),
    hf_repo VARCHAR(200),
    hf_commit VARCHAR(64),
    mlflow_version VARCHAR(20),
    mlflow_run_id VARCHAR(64),
    registered_at TIMESTAMP_NTZ
)
COMMENT = 'Copy of Databricks model_versions';

-- Source: serving/dim_company/ (CSV exported from Cloud SQL company,
-- ticker_history, sector, exchange), or seeded in SQL if the export is
-- impractical. One row per company version; valid_to NULL = current.
CREATE TABLE IF NOT EXISTS cnde.staging.company_versions (
    ticker VARCHAR(10),
    company_name VARCHAR(200),
    sector_name VARCHAR(100),
    exchange_code VARCHAR(20),
    valid_from DATE,
    valid_to DATE
)
COMMENT = 'Company reference data from the Cloud SQL OLTP database';

-- ---------------------------------------------------------------------
-- 2. MART dimensions
-- ---------------------------------------------------------------------

-- Calendar 2018-12-01 to 2026-12-31, generated in snowflake_load.sql.
-- date_key = YYYYMMDD; is_trading_day comes from the distinct
-- trading_date values in gold_sentiment_daily.
CREATE TABLE IF NOT EXISTS cnde.mart.dim_date (
    date_key NUMBER(8, 0) NOT NULL,
    full_date DATE,
    day_of_week VARCHAR(9),
    day_of_week_num NUMBER(1, 0),          -- 1 = Monday ... 7 = Sunday
    month NUMBER(2, 0),
    month_name VARCHAR(9),
    quarter NUMBER(1, 0),
    year NUMBER(4, 0),
    is_trading_day BOOLEAN,
    trading_day_seq NUMBER(6, 0),          -- 1, 2, 3 ... over trading days only
    CONSTRAINT pk_dim_date PRIMARY KEY (date_key),
    CONSTRAINT uq_dim_date_full_date UNIQUE (full_date)
)
COMMENT = 'Date dimension; role-played as published and trading date';

-- SCD Type 2: a new row whenever ticker, sector or exchange changes.
-- WMT has two versions (NYSE, then NASDAQ from 2025-12-09).
-- Open rows use valid_to = 9999-12-31 and is_current = TRUE.
CREATE TABLE IF NOT EXISTS cnde.mart.dim_company (
    company_key NUMBER(10, 0) IDENTITY (1, 1) ORDER NOT NULL,
    ticker VARCHAR(10) NOT NULL,
    company_name VARCHAR(200) NOT NULL,
    sector_name VARCHAR(100) NOT NULL,
    exchange_code VARCHAR(20) NOT NULL,
    valid_from DATE NOT NULL,
    valid_to DATE NOT NULL,
    is_current BOOLEAN NOT NULL,
    CONSTRAINT pk_dim_company PRIMARY KEY (company_key),
    CONSTRAINT uq_dim_company_version UNIQUE (ticker, valid_from)
)
COMMENT = 'Company dimension, SCD Type 2 (one row per version)';

-- One row per (publisher, source_system). Headlines with no publisher
-- (87 % of FNSPID) point to the unknown member, key -1.
CREATE TABLE IF NOT EXISTS cnde.mart.dim_news_source (
    source_key NUMBER(10, 0) IDENTITY (1, 1) ORDER NOT NULL,
    publisher_name VARCHAR(200) NOT NULL,
    source_system VARCHAR(10) NOT NULL,   -- finnhub / fnspid / unknown
    CONSTRAINT pk_dim_news_source PRIMARY KEY (source_key),
    CONSTRAINT uq_dim_news_source UNIQUE (publisher_name, source_system)
)
COMMENT = 'News publisher and the API/dataset it came from';

CREATE TABLE IF NOT EXISTS cnde.mart.dim_model_version (
    model_version_key NUMBER(10, 0) IDENTITY (1, 1) ORDER NOT NULL,
    model_version VARCHAR(100) NOT NULL,  -- cnde.finsent.finbert_sentiment/v1
    model_name VARCHAR(100) NOT NULL,
    hf_repo VARCHAR(200),
    hf_commit VARCHAR(64),
    mlflow_version VARCHAR(20),
    mlflow_run_id VARCHAR(64),
    registered_at TIMESTAMP_NTZ,
    CONSTRAINT pk_dim_model_version PRIMARY KEY (model_version_key),
    CONSTRAINT uq_dim_model_version UNIQUE (model_version)
)
COMMENT = 'FinBERT model versions (Unity Catalog / MLflow)';

-- ---------------------------------------------------------------------
-- 3. MART facts
-- ---------------------------------------------------------------------

-- Grain: one row per company per trading day, including days with no
-- news. Periodic snapshot; the grain is the primary key.
-- company_key = the dim_company version valid on that trading day.
-- Additive measures: volume, *_count, sentiment_sum.
-- Non-additive (never SUM or AVG across rows): avg_sentiment,
-- pct_negative, rolling_*; re-weight from sentiment_sum / article_count.
CREATE TABLE IF NOT EXISTS cnde.mart.fact_daily_sentiment_price (
    date_key NUMBER(8, 0) NOT NULL,
    company_key NUMBER(10, 0) NOT NULL,
    model_version_key NUMBER(10, 0) NOT NULL,
    open_price NUMBER(18, 6),
    high_price NUMBER(18, 6),
    low_price NUMBER(18, 6),
    close_price NUMBER(18, 6),
    adj_close NUMBER(18, 6),              -- split-adjusted; use for returns
    volume NUMBER(38, 0),  -- noqa: RF04
    daily_return FLOAT,                   -- NULL on each ticker's first day
    next_day_return FLOAT,                -- NULL on each ticker's last day
    article_count NUMBER(38, 0) NOT NULL DEFAULT 0,
    positive_count NUMBER(38, 0) NOT NULL DEFAULT 0,
    negative_count NUMBER(38, 0) NOT NULL DEFAULT 0,
    neutral_count NUMBER(38, 0) NOT NULL DEFAULT 0,
    sentiment_sum FLOAT,
    avg_sentiment FLOAT,                  -- NULL when article_count = 0
    pct_negative FLOAT,                   -- NULL when article_count = 0
    rolling_7d_article_count NUMBER(38, 0),
    rolling_7d_sentiment FLOAT,
    news_coverage VARCHAR(10) NOT NULL,   -- fnspid / gap / finnhub
    loaded_at TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
    CONSTRAINT pk_fact_daily PRIMARY KEY (date_key, company_key),
    CONSTRAINT fk_fact_daily_date FOREIGN KEY (date_key)
    REFERENCES cnde.mart.dim_date (date_key),
    CONSTRAINT fk_fact_daily_company FOREIGN KEY (company_key)
    REFERENCES cnde.mart.dim_company (company_key),
    CONSTRAINT fk_fact_daily_model FOREIGN KEY (model_version_key)
    REFERENCES cnde.mart.dim_model_version (model_version_key)
)
COMMENT = 'Daily price and sentiment per company (gold_sentiment_daily)';

-- Grain: one row per article per company (an article can be tagged with
-- several of our tickers). (source_system, article_id, ticker) is the
-- natural key used by the idempotent MERGE. dim_date is role-played:
-- published_date_key = calendar day published (UTC),
-- trading_date_key   = trading day the headline is aligned to.
CREATE TABLE IF NOT EXISTS cnde.mart.fact_headline_sentiment (
    headline_key NUMBER(38, 0) IDENTITY (1, 1) ORDER NOT NULL,
    source_system VARCHAR(10) NOT NULL,   -- natural key part 1
    article_id VARCHAR(64) NOT NULL,      -- natural key part 2
    ticker VARCHAR(10) NOT NULL,          -- natural key part 3 (degenerate)
    company_key NUMBER(10, 0) NOT NULL,
    published_date_key NUMBER(8, 0) NOT NULL,
    trading_date_key NUMBER(8, 0) NOT NULL,
    source_key NUMBER(10, 0) NOT NULL,
    model_version_key NUMBER(10, 0) NOT NULL,
    headline VARCHAR NOT NULL,
    url VARCHAR,  -- noqa: RF04
    published_at_utc TIMESTAMP_NTZ,
    is_date_only BOOLEAN,                 -- TRUE for FNSPID date-only stamps
    sentiment_label VARCHAR(8) NOT NULL,  -- positive / negative / neutral
    prob_positive FLOAT,
    prob_negative FLOAT,
    prob_neutral FLOAT,
    sentiment_score FLOAT,                -- prob_pos - prob_neg, -1..1
    loaded_at TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
    CONSTRAINT pk_fact_headline PRIMARY KEY (headline_key),
    CONSTRAINT uq_fact_headline_nk UNIQUE (source_system, article_id, ticker),
    CONSTRAINT fk_fact_headline_company FOREIGN KEY (company_key)
    REFERENCES cnde.mart.dim_company (company_key),
    CONSTRAINT fk_fact_headline_pub_date FOREIGN KEY (published_date_key)
    REFERENCES cnde.mart.dim_date (date_key),
    CONSTRAINT fk_fact_headline_trd_date FOREIGN KEY (trading_date_key)
    REFERENCES cnde.mart.dim_date (date_key),
    CONSTRAINT fk_fact_headline_source FOREIGN KEY (source_key)
    REFERENCES cnde.mart.dim_news_source (source_key),
    CONSTRAINT fk_fact_headline_model FOREIGN KEY (model_version_key)
    REFERENCES cnde.mart.dim_model_version (model_version_key)
)
COMMENT = 'Scored headlines per company (gold_article_sentiment)';

-- ---------------------------------------------------------------------
-- 4. Unknown members (key -1), inserted once
-- ---------------------------------------------------------------------

INSERT INTO cnde.mart.dim_date (
    date_key, full_date, day_of_week, day_of_week_num, month, month_name,
    quarter, year, is_trading_day, trading_day_seq
)
SELECT
    -1 AS date_key,
    NULL AS full_date,
    'Unknown' AS day_of_week,
    NULL AS day_of_week_num,
    NULL AS month,
    'Unknown' AS month_name,
    NULL AS quarter,
    NULL AS year,
    FALSE AS is_trading_day,
    NULL AS trading_day_seq
WHERE
    NOT EXISTS (
        SELECT 1 FROM cnde.mart.dim_date
        WHERE date_key = -1
    );

INSERT INTO cnde.mart.dim_company (
    company_key, ticker, company_name, sector_name, exchange_code,
    valid_from, valid_to, is_current
)
SELECT
    -1 AS company_key,
    'UNKNOWN' AS ticker,
    'Unknown' AS company_name,
    'Unknown' AS sector_name,
    'Unknown' AS exchange_code,
    '1900-01-01'::DATE AS valid_from,
    '9999-12-31'::DATE AS valid_to,
    TRUE AS is_current
WHERE
    NOT EXISTS (
        SELECT 1 FROM cnde.mart.dim_company
        WHERE company_key = -1
    );

INSERT INTO cnde.mart.dim_news_source (
    source_key, publisher_name, source_system
)
SELECT
    -1 AS source_key,
    'Unknown' AS publisher_name,
    'unknown' AS source_system
WHERE
    NOT EXISTS (
        SELECT 1 FROM cnde.mart.dim_news_source
        WHERE source_key = -1
    );

INSERT INTO cnde.mart.dim_model_version (
    model_version_key, model_version, model_name
)
SELECT
    -1 AS model_version_key,
    'unknown' AS model_version,
    'Unknown' AS model_name
WHERE
    NOT EXISTS (
        SELECT 1 FROM cnde.mart.dim_model_version
        WHERE model_version_key = -1
    );

-- ---------------------------------------------------------------------
-- 5. Quick check after running
-- ---------------------------------------------------------------------
-- SHOW TABLES IN SCHEMA cnde.mart;     -- expect 6 tables
-- SHOW TABLES IN SCHEMA cnde.staging;  -- expect 4 tables
-- SELECT COUNT(*) FROM cnde.mart.dim_company WHERE company_key = -1;
--   expect 1
