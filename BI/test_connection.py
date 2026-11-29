
from connection import get_connection
from queries import (
    DAILY_COMPANY_QUERY,
    DATA_QUALITY_QUERY,
    HEADLINE_QUERY,
)


# Execute a SQL query with optional parameters
# and return the results as a pandas DataFrame
def fetch_data(conn, query, params=None):
    with conn.cursor() as cursor:
        if params is None:
            cursor.execute(query)
        else:
            cursor.execute(query, params)

        return cursor.fetch_pandas_all()


# Test all three dashboard data sources
if __name__ == "__main__":

    with get_connection() as conn:

        # Retrieve daily stock prices and sentiment
        daily_df = fetch_data(conn, DAILY_COMPANY_QUERY)

        print("\n--- DAILY COMPANY DATA ---")
        print("Shape:", daily_df.shape)
        print(daily_df.head())
        print("Columns:", daily_df.columns.tolist())

        # Define sample filters for the headline query
        ticker = "AMD"
        start_date = "2026-01-01"
        end_date = "2026-11-25"

        # Retrieve headlines for the selected company and period
        headlines_df = fetch_data(
            conn,
            HEADLINE_QUERY,
            (ticker, start_date, end_date),
        )

        print("\n--- HEADLINE DATA ---")
        print("Shape:", headlines_df.shape)
        print(headlines_df.head())
        print("Columns:", headlines_df.columns.tolist())

        # Retrieve data quality monitoring results
        quality_df = fetch_data(conn, DATA_QUALITY_QUERY)

        print("\n--- DATA QUALITY RESULTS ---")
        print("Shape:", quality_df.shape)
        print(quality_df.head())
        print("Columns:", quality_df.columns.tolist())

        print("\nAll three dashboard data sources tested successfully!")
