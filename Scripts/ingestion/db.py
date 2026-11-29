"""
Database connection helper for the Cloud SQL (PostgreSQL) OLTP store.

Uses Google's Cloud SQL Python Connector: encrypted connection, authenticated
with your Google login (no IP allowlisting, works from any network).

Required in .env:
    INSTANCE_CONNECTION_NAME=project-id:us-central1:cnde-ops
    DB_USER=postgres
    DB_PASSWORD=...
    DB_NAME=cnde_ops

Optional: set DB_HOST (e.g. localhost) to connect directly to a plain Postgres
instead, for local Docker testing or CI.
"""

import os

import pg8000.dbapi

_connector = None


def get_connection(db_name=None):
    db_name = db_name or os.environ.get("DB_NAME", "cnde_ops")
    user = os.environ.get("DB_USER", "postgres")
    password = os.environ["DB_PASSWORD"]

    host = os.environ.get("DB_HOST")
    if host:
        return pg8000.dbapi.connect(user=user, password=password, host=host,
                                    port=int(os.environ.get("DB_PORT", "5432")),
                                    database=db_name)

    global _connector
    from google.cloud.sql.connector import Connector  # only needed for Cloud SQL
    if _connector is None:
        _connector = Connector()
    return _connector.connect(os.environ["INSTANCE_CONNECTION_NAME"], "pg8000",
                              user=user, password=password, db=db_name)


def close_connector():
    global _connector
    if _connector is not None:
        _connector.close()
        _connector = None


def run_sql_file(conn, path):
    """Execute a .sql file statement by statement (files must not contain functions)."""
    with open(path) as f:
        sql = f.read()
    statements = []
    for chunk in sql.split(";"):
        lines = [ln for ln in chunk.splitlines() if not ln.strip().startswith("--")]
        stmt = "\n".join(lines).strip()
        if stmt:
            statements.append(stmt)
    cur = conn.cursor()
    for stmt in statements:
        cur.execute(stmt)
    conn.commit()
    return len(statements)
