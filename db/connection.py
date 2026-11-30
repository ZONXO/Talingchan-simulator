"""PostgreSQL connection helpers for Battle of Talingchan."""

from __future__ import annotations

import os
from typing import Any

import psycopg
from dotenv import load_dotenv

DEFAULT_DATABASE_URL = "postgresql://bot_tcg:bot_tcg_dev@localhost:5432/talingchan"


def get_database_url() -> str:
    """Return DATABASE_URL from environment or .env, with local dev fallback."""
    load_dotenv(override=False)
    return os.getenv("DATABASE_URL") or DEFAULT_DATABASE_URL


def get_connection(
    *,
    autocommit: bool = False,
    row_factory: Any = None,
) -> psycopg.Connection[Any]:
    """Open and return a new psycopg connection."""
    return psycopg.connect(
        get_database_url(),
        autocommit=autocommit,
        row_factory=row_factory,
    )
