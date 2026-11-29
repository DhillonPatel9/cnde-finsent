# SQL queries used by the Streamlit dashboard.
# Retrieve processed data from the Snowflake MART schema.


# Retrieve daily stock prices and aggregated news sentiment
DAILY_COMPANY_QUERY = """
SELECT *
FROM CNDE.MART.V_DAILY_COMPANY
ORDER BY TICKER, TRADING_DATE
"""


# Retrieve individual headlines for the selected company
# and date range.
# Parameters are supplied by the Streamlit dashboard.
# DIM_DATE maps numerical date keys to actual calendar dates.
HEADLINE_QUERY = """
SELECT
    TICKER,
    HEADLINE,
    URL,
    SOURCE_SYSTEM,
    TRADING_DATE_KEY,
    PUBLISHED_AT_UTC,
    IS_DATE_ONLY,
    SENTIMENT_LABEL,
    SENTIMENT_SCORE,
    PROB_POSITIVE,
    PROB_NEGATIVE,
    PROB_NEUTRAL
FROM CNDE.MART.FACT_HEADLINE_SENTIMENT
WHERE TICKER = %s
    AND TRADING_DATE_KEY IN (
        SELECT DATE_KEY
        FROM CNDE.MART.DIM_DATE
        WHERE FULL_DATE BETWEEN %s AND %s
    )
ORDER BY TRADING_DATE_KEY DESC, HEADLINE_KEY DESC
LIMIT 1000
"""


# Retrieve pipeline data quality check results
# Display the most recent pipeline executions first.
DATA_QUALITY_QUERY = """
SELECT *
FROM CNDE.MART.DQ_LOAD_RESULTS
ORDER BY RUN_AT DESC
"""