import os
from getpass import getpass

import snowflake.connector


# Establish a connection to the team's Snowflake warehouse
def get_connection(password=None):

    # Allow authentication from Streamlit or the terminal
    password = password or os.getenv("SNOWFLAKE_PASSWORD") or getpass(
        "Enter your Snowflake password: "
    )

    return snowflake.connector.connect(
        account="wizkdvg-mv10091",
        user="ARIANA",
        password=password,
        warehouse="CNDE_WH",
        database="CNDE",
        schema="MART",
    )


# Test the connection when running this file directly
if __name__ == "__main__":
    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute(
            "SELECT COUNT(*) FROM CNDE.MART.V_DAILY_COMPANY"
        )

        row_count = cursor.fetchone()[0]

        print("Snowflake connection successful!")
        print(f"Total rows: {row_count:,}")