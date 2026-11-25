"""
Step 7b: Create the OLTP database, tables, and reference data in Cloud SQL.

Safe to rerun. Creates database cnde_ops if missing, applies
Scripts/sql/oltp_schema.sql and Scripts/sql/oltp_seed.sql, then prints row
counts per table as verification.

Usage (repo root, .venv active, .env filled in):
    python Scripts/ingestion/setup_oltp.py
"""

import os
from pathlib import Path

from dotenv import load_dotenv

from db import close_connector, get_connection, run_sql_file

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"
TABLES = ["sector", "exchange", "company", "ticker_history", "data_source",
          "sentiment_model", "model_version", "pipeline_run", "run_step",
          "source_watermark", "dq_check_result"]


def ensure_database(name):
    conn = get_connection("postgres")
    conn.autocommit = True  # CREATE DATABASE can't run inside a transaction
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,))
    if cur.fetchone():
        print(f"Database {name} already exists")
    else:
        cur.execute(f'CREATE DATABASE "{name}"')
        print(f"Created database {name}")
    conn.close()


def main():
    load_dotenv()
    db_name = os.environ.get("DB_NAME", "cnde_ops")
    try:
        ensure_database(db_name)
        conn = get_connection(db_name)
        n = run_sql_file(conn, SQL_DIR / "oltp_schema.sql")
        print(f"Schema applied ({n} statements)")
        n = run_sql_file(conn, SQL_DIR / "oltp_seed.sql")
        print(f"Seed applied ({n} statements)\n")

        cur = conn.cursor()
        print(f"{'table':<18}{'rows':>6}")
        for t in TABLES:
            cur.execute(f"SELECT COUNT(*) FROM {t}")
            print(f"{t:<18}{cur.fetchone()[0]:>6}")

        cur.execute("""
            SELECT th.ticker, e.exchange_code, th.valid_from, th.valid_to
            FROM ticker_history th JOIN exchange e USING (exchange_id)
            WHERE th.ticker = 'WMT' ORDER BY th.valid_from
        """)
        print("\nWMT exchange history (SCD example):")
        for row in cur.fetchall():
            print("  ", row[0], row[1], row[2], "->", row[3] or "current")
        conn.close()
    finally:
        close_connector()


if __name__ == "__main__":
    main()
