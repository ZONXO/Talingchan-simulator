"""Load cached bottcg.com card data into PostgreSQL via db.repository."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from db.init_db import init_db
from db.repository import get_card_stats, upsert_cards
from scraper.fetch_cards import DEFAULT_RAW_PATH
from scraper.parser import parse_all_cards


def load_raw_to_db(raw_path: Path = DEFAULT_RAW_PATH, ensure_schema: bool = False) -> dict:
    """Read raw cached JSON, parse all cards, upsert into Postgres, and return stats."""
    if not raw_path.exists():
        raise FileNotFoundError(
            f"Raw card cache not found at {raw_path}. Run `python -m scraper.fetch_cards` first."
        )

    if ensure_schema:
        init_db()

    raw_cards = json.loads(raw_path.read_text(encoding="utf-8"))
    parsed_cards = parse_all_cards(raw_cards)
    upserted = upsert_cards(parsed_cards)
    stats = get_card_stats()
    return {
        "raw_count": len(raw_cards),
        "parsed_count": len(parsed_cards),
        "upserted_count": upserted,
        "db_stats": stats,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Parse and load raw BOT TCG cards into PostgreSQL.")
    parser.add_argument("--raw-path", type=Path, default=DEFAULT_RAW_PATH, help="Path to raw JSON.")
    parser.add_argument("--init-db", action="store_true", help="Run db/schema.sql before loading.")
    args = parser.parse_args()

    result = load_raw_to_db(raw_path=args.raw_path, ensure_schema=args.init_db)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
