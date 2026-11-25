-- =====================================================================
-- OLTP schema (Cloud SQL / PostgreSQL 16), normalized to 3NF.
-- Two jobs:
--   1. Reference data: companies, sectors, exchanges, ticker history,
--      data sources, sentiment models.
--   2. Pipeline operations: runs, per-step results, watermarks,
--      data quality results.
-- High-volume facts (articles, prices) live in the lakehouse/warehouse,
-- not here: this store handles small, frequent, integrity-checked writes.
-- Safe to rerun: every statement uses IF NOT EXISTS.
-- =====================================================================

-- ---------- Reference data ----------

CREATE TABLE IF NOT EXISTS sector (
    sector_id    SMALLSERIAL PRIMARY KEY,
    sector_name  VARCHAR(50) NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS exchange (
    exchange_id    SMALLSERIAL PRIMARY KEY,
    exchange_code  VARCHAR(10) NOT NULL UNIQUE,
    exchange_name  VARCHAR(100) NOT NULL
);

CREATE TABLE IF NOT EXISTS company (
    company_id    SERIAL PRIMARY KEY,
    company_name  VARCHAR(200) NOT NULL UNIQUE,
    sector_id     SMALLINT NOT NULL REFERENCES sector (sector_id),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- A company's ticker and listing exchange over time (e.g. WMT: NYSE -> Nasdaq, 2025-12-09).
CREATE TABLE IF NOT EXISTS ticker_history (
    ticker_history_id  SERIAL PRIMARY KEY,
    company_id         INT NOT NULL REFERENCES company (company_id),
    ticker             VARCHAR(10) NOT NULL,
    exchange_id        SMALLINT NOT NULL REFERENCES exchange (exchange_id),
    valid_from         DATE NOT NULL,
    valid_to           DATE,                      -- NULL = current
    UNIQUE (company_id, valid_from),
    CHECK (valid_to IS NULL OR valid_to > valid_from)
);

CREATE TABLE IF NOT EXISTS data_source (
    source_id    SMALLSERIAL PRIMARY KEY,
    source_code  VARCHAR(20) NOT NULL UNIQUE,
    source_type  VARCHAR(10) NOT NULL CHECK (source_type IN ('api', 'dataset')),
    description  TEXT
);

CREATE TABLE IF NOT EXISTS sentiment_model (
    model_id    SMALLSERIAL PRIMARY KEY,
    model_name  VARCHAR(100) NOT NULL UNIQUE,
    hf_repo     VARCHAR(200) NOT NULL
);

CREATE TABLE IF NOT EXISTS model_version (
    model_version_id  SERIAL PRIMARY KEY,
    model_id          SMALLINT NOT NULL REFERENCES sentiment_model (model_id),
    mlflow_version    VARCHAR(20) NOT NULL,
    mlflow_run_id     VARCHAR(64),
    registered_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    is_production     BOOLEAN NOT NULL DEFAULT FALSE,
    UNIQUE (model_id, mlflow_version)
);

-- ---------- Pipeline operations ----------

CREATE TABLE IF NOT EXISTS pipeline_run (
    run_id         VARCHAR(40) PRIMARY KEY,       -- e.g. 20261124T221355Z-e87a05
    pipeline_name  VARCHAR(50) NOT NULL,          -- e.g. daily_ingest, backfill_prices
    started_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at    TIMESTAMPTZ,
    status         VARCHAR(10) NOT NULL DEFAULT 'running'
                   CHECK (status IN ('running', 'success', 'partial', 'failed')),
    triggered_by   VARCHAR(50)                    -- e.g. scheduler, manual
);

-- One row per source x company within a run.
CREATE TABLE IF NOT EXISTS run_step (
    run_step_id      BIGSERIAL PRIMARY KEY,
    run_id           VARCHAR(40) NOT NULL REFERENCES pipeline_run (run_id) ON DELETE CASCADE,
    source_id        SMALLINT NOT NULL REFERENCES data_source (source_id),
    company_id       INT REFERENCES company (company_id),
    window_start     DATE,
    window_end       DATE,
    records_fetched  INT CHECK (records_fetched >= 0),
    files_written    INT CHECK (files_written >= 0),
    status           VARCHAR(10) NOT NULL CHECK (status IN ('success', 'failed', 'skipped')),
    error_message    TEXT,
    started_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at      TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_run_step_run ON run_step (run_id);

-- Last date successfully loaded per source x company: drives incremental loads.
CREATE TABLE IF NOT EXISTS source_watermark (
    source_id         SMALLINT NOT NULL REFERENCES data_source (source_id),
    company_id        INT NOT NULL REFERENCES company (company_id),
    last_loaded_date  DATE NOT NULL,
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_by_run    VARCHAR(40) REFERENCES pipeline_run (run_id),
    PRIMARY KEY (source_id, company_id)
);

CREATE TABLE IF NOT EXISTS dq_check_result (
    dq_check_id   BIGSERIAL PRIMARY KEY,
    run_id        VARCHAR(40) REFERENCES pipeline_run (run_id) ON DELETE CASCADE,
    layer         VARCHAR(10) NOT NULL CHECK (layer IN ('landing', 'bronze', 'silver', 'gold')),
    check_name    VARCHAR(100) NOT NULL,
    metric_value  NUMERIC,
    threshold     NUMERIC,
    passed        BOOLEAN NOT NULL,
    checked_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
