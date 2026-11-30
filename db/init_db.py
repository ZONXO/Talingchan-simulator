"""Initialize PostgreSQL tables and indexes from db/schema.sql."""

from __future__ import annotations

from pathlib import Path

from db.connection import get_connection

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def init_db() -> None:
    """Execute db/schema.sql idempotently against the configured database."""
    sql = SCHEMA_PATH.read_text(encoding="utf-8")
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql)


if __name__ == "__main__":
    init_db()
    print("Database schema initialized successfully.")
