"""Database package for Battle of Talingchan (BOT TCG)."""

from db.connection import DEFAULT_DATABASE_URL, get_connection, get_database_url
from db.deck_repository import (
    create_deck,
    delete_deck,
    get_deck,
    list_decks,
    update_deck_cards,
)
from db.init_db import init_db
from db.repository import (
    get_banlist,
    get_card_by_id,
    get_card_stats,
    list_banlists,
    search_cards,
    upsert_banlist,
    upsert_cards,
)
from db.tournament_repository import (
    add_tournament_entry,
    create_tournament,
    get_meta_summary,
    get_tournament,
    list_tournaments,
    record_match,
)

__all__ = [
    "DEFAULT_DATABASE_URL",
    "get_connection",
    "get_database_url",
    "init_db",
    "upsert_cards",
    "get_card_by_id",
    "search_cards",
    "get_card_stats",
    "upsert_banlist",
    "get_banlist",
    "list_banlists",
    "create_deck",
    "get_deck",
    "list_decks",
    "update_deck_cards",
    "delete_deck",
    "create_tournament",
    "get_tournament",
    "list_tournaments",
    "add_tournament_entry",
    "record_match",
    "get_meta_summary",
]
