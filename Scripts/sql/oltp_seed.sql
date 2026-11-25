-- =====================================================================
-- Reference data seed. Safe to rerun (ON CONFLICT DO NOTHING).
-- =====================================================================

INSERT INTO sector (sector_name) VALUES
    ('Communication Services'), ('Information Technology'), ('Consumer Staples'),
    ('Energy'), ('Financials'), ('Industrials'), ('Health Care')
ON CONFLICT (sector_name) DO NOTHING;

INSERT INTO exchange (exchange_code, exchange_name) VALUES
    ('NASDAQ', 'Nasdaq Stock Market'),
    ('NYSE',   'New York Stock Exchange')
ON CONFLICT (exchange_code) DO NOTHING;

INSERT INTO company (company_name, sector_id)
SELECT v.company_name, s.sector_id
FROM (VALUES
    ('Alphabet Inc. (Class C)',        'Communication Services'),
    ('The Walt Disney Company',        'Communication Services'),
    ('NVIDIA Corporation',             'Information Technology'),
    ('Intel Corporation',              'Information Technology'),
    ('Advanced Micro Devices, Inc.',   'Information Technology'),
    ('Walmart Inc.',                   'Consumer Staples'),
    ('Exxon Mobil Corporation',        'Energy'),
    ('The Goldman Sachs Group, Inc.',  'Financials'),
    ('The Boeing Company',             'Industrials'),
    ('Merck & Co., Inc.',              'Health Care')
) AS v (company_name, sector_name)
JOIN sector s ON s.sector_name = v.sector_name
ON CONFLICT (company_name) DO NOTHING;

-- Ticker/exchange history from 2018-12-01 (start of the price backfill).
-- WMT moved its listing from NYSE to Nasdaq on 2025-12-09 (Walmart 8-K, Nov 20, 2025).
INSERT INTO ticker_history (company_id, ticker, exchange_id, valid_from, valid_to)
SELECT c.company_id, v.ticker, e.exchange_id, v.valid_from::DATE, v.valid_to::DATE
FROM (VALUES
    ('Alphabet Inc. (Class C)',       'GOOG', 'NASDAQ', '2018-12-01', NULL),
    ('The Walt Disney Company',       'DIS',  'NYSE',   '2018-12-01', NULL),
    ('NVIDIA Corporation',            'NVDA', 'NASDAQ', '2018-12-01', NULL),
    ('Intel Corporation',             'INTC', 'NASDAQ', '2018-12-01', NULL),
    ('Advanced Micro Devices, Inc.',  'AMD',  'NASDAQ', '2018-12-01', NULL),
    ('Walmart Inc.',                  'WMT',  'NYSE',   '2018-12-01', '2025-12-09'),
    ('Walmart Inc.',                  'WMT',  'NASDAQ', '2025-12-09', NULL),
    ('Exxon Mobil Corporation',       'XOM',  'NYSE',   '2018-12-01', NULL),
    ('The Goldman Sachs Group, Inc.', 'GS',   'NYSE',   '2018-12-01', NULL),
    ('The Boeing Company',            'BA',   'NYSE',   '2018-12-01', NULL),
    ('Merck & Co., Inc.',             'MRK',  'NYSE',   '2018-12-01', NULL)
) AS v (company_name, ticker, exchange_code, valid_from, valid_to)
JOIN company  c ON c.company_name  = v.company_name
JOIN exchange e ON e.exchange_code = v.exchange_code
ON CONFLICT (company_id, valid_from) DO NOTHING;

INSERT INTO data_source (source_code, source_type, description) VALUES
    ('fnspid',  'dataset', 'FNSPID financial news dataset (Hugging Face), historical backfill through 2023'),
    ('finnhub', 'api',     'Finnhub company-news API, daily incremental news'),
    ('tiingo',  'api',     'Tiingo end-of-day API, daily split-adjusted prices')
ON CONFLICT (source_code) DO NOTHING;

INSERT INTO sentiment_model (model_name, hf_repo) VALUES
    ('FinBERT', 'ProsusAI/finbert')
ON CONFLICT (model_name) DO NOTHING;

-- Watermarks: both backfills (steps 5 and 6) loaded data through 2026-11-24.
INSERT INTO source_watermark (source_id, company_id, last_loaded_date)
SELECT ds.source_id, c.company_id, DATE '2026-11-24'
FROM data_source ds CROSS JOIN company c
WHERE ds.source_code IN ('finnhub', 'tiingo')
ON CONFLICT (source_id, company_id) DO NOTHING;
