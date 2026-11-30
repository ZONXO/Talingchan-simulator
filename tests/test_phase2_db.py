"""Phase 2 database schema, deck repository, and tournament/meta repository tests."""

from __future__ import annotations

import psycopg
import pytest

from db.connection import get_connection
from db.deck_repository import (
    create_deck,
    delete_deck,
    get_deck,
    list_decks,
    update_deck_cards,
)
from db.tournament_repository import (
    add_tournament_entry,
    create_tournament,
    get_meta_summary,
    get_tournament,
    list_tournaments,
    record_match,
)

TEST_PREFIX = "__TEST_VERIFIER_P2__"


@pytest.fixture()
def cleanup_phase2_data():
    """Remove synthetic test decks and tournaments before and after each test."""
    def _cleanup() -> None:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM tournaments WHERE name LIKE %s",
                    (f"{TEST_PREFIX}%",),
                )
                cur.execute(
                    "DELETE FROM decks WHERE name LIKE %s",
                    (f"{TEST_PREFIX}%",),
                )

    _cleanup()
    yield
    _cleanup()


def test_phase2_tables_and_indexes_exist() -> None:
    expected_tables = {
        "decks",
        "deck_cards",
        "tournaments",
        "tournament_entries",
        "matches",
    }
    expected_indexes = {
        "idx_deck_cards_card_id",
        "idx_tournaments_event_date",
        "idx_tournament_entries_tournament_id",
        "idx_tournament_entries_deck_id",
        "idx_matches_tournament_id",
    }
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'public'
                """
            )
            actual_tables = {row[0] for row in cur.fetchall()}
            cur.execute(
                """
                SELECT indexname
                FROM pg_indexes
                WHERE schemaname = 'public'
                """
            )
            actual_indexes = {row[0] for row in cur.fetchall()}

    assert expected_tables.issubset(actual_tables)
    assert expected_indexes.issubset(actual_indexes)


def test_phase2_check_constraints_enforced(cleanup_phase2_data: None) -> None:
    with pytest.raises(psycopg.errors.CheckViolation):
        create_deck(f"{TEST_PREFIX}InvalidFormat", format="BO5")

    deck_id = create_deck(f"{TEST_PREFIX}ConstraintDeck", format="BO1", banlist_version="2569-12")
    with pytest.raises(psycopg.errors.CheckViolation):
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO deck_cards (deck_id, card_id, zone, quantity)
                    VALUES (%s, 'SD01-002', 'invalid_zone', 1)
                    """,
                    (deck_id,),
                )

    with pytest.raises(psycopg.errors.CheckViolation):
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO deck_cards (deck_id, card_id, zone, quantity)
                    VALUES (%s, 'SD01-002', 'main', 0)
                    """,
                    (deck_id,),
                )

    with pytest.raises(psycopg.errors.CheckViolation):
        create_tournament(
            f"{TEST_PREFIX}InvalidTier",
            event_date="2026-12-01",
            tier=9,
            format="BO1",
        )


def test_deck_repository_crud(cleanup_phase2_data: None) -> None:
    deck_id = create_deck(
        f"{TEST_PREFIX}Gods",
        archetype="เทพ",
        format="BO3",
        banlist_version="2569-12",
        notes="Phase 2 test deck",
        main={"SD01-002": 4, "SD01-005": 1},
        life={"BT01-051": 1},
        side={"CC02-050": 2},
    )
    assert isinstance(deck_id, int)

    fetched = get_deck(deck_id)
    assert fetched is not None
    assert fetched["name"] == f"{TEST_PREFIX}Gods"
    assert fetched["archetype"] == "เทพ"
    assert fetched["format"] == "BO3"
    assert fetched["counts"] == {"main": 5, "life": 1, "side": 2}
    assert len(fetched["main"]) == 2
    assert len(fetched["life"]) == 1
    assert len(fetched["side"]) == 1

    listed = list_decks(archetype="เทพ", format="BO3", banlist_version="2569-12")
    matching = [d for d in listed if d["id"] == deck_id]
    assert len(matching) == 1
    assert matching[0]["main_count"] == 5

    update_deck_cards(
        deck_id,
        main={"SD01-002": 3},
        life={"BT01-051": 1},
        side={},
    )
    updated = get_deck(deck_id)
    assert updated is not None
    assert updated["counts"] == {"main": 3, "life": 1, "side": 0}

    assert delete_deck(deck_id) is True
    assert get_deck(deck_id) is None
    assert delete_deck(deck_id) is False


def test_tournament_repository_and_meta_summary(cleanup_phase2_data: None) -> None:
    deck_a = create_deck(
        f"{TEST_PREFIX}DeckA",
        archetype="__TEST_ARCH_A__",
        format="BO3",
        banlist_version="2569-12",
        main={"SD01-002": 4, "CC02-050": 2},
        life={"BT01-051": 1},
    )
    deck_b = create_deck(
        f"{TEST_PREFIX}DeckB",
        archetype="__TEST_ARCH_B__",
        format="BO3",
        banlist_version="2569-12",
        main={"SD01-002": 2, "BT10-073": 3},
        life={"BT01-051": 1},
    )

    t_id = create_tournament(
        f"{TEST_PREFIX}Monthly",
        event_date="2026-12-15",
        tier=2,
        format="BO3",
        banlist_version="2569-12",
        player_count=16,
        location="Bangkok",
    )
    entry_a = add_tournament_entry(
        t_id, "Player A", deck_id=deck_a, placement=1, wins=4, losses=0
    )
    entry_b = add_tournament_entry(
        t_id, "Player B", deck_id=deck_b, placement=2, wins=3, losses=1
    )
    match_id = record_match(
        t_id,
        entry_a,
        entry_b,
        round_number=4,
        winner_entry_id=entry_a,
        score_a=2,
        score_b=1,
    )
    assert isinstance(match_id, int)

    t_data = get_tournament(t_id)
    assert t_data is not None
    assert len(t_data["entries"]) == 2
    assert len(t_data["matches"]) == 1
    assert t_data["matches"][0]["winner_entry_id"] == entry_a

    listed = list_tournaments(tier=2, format="BO3", banlist_version="2569-12")
    assert any(t["id"] == t_id and t["entry_count"] == 2 for t in listed)

    meta = get_meta_summary(tournament_id=t_id)
    assert meta["total_tournaments"] == 1
    assert meta["total_entries"] == 2
    assert meta["entries_with_deck"] == 2
    arch_names = {a["archetype"] for a in meta["archetypes"]}
    assert arch_names == {"__TEST_ARCH_A__", "__TEST_ARCH_B__"}
    top_card_ids = {c["card_id"]: c for c in meta["top_cards"]}
    assert top_card_ids["SD01-002"]["entry_count"] == 2
    assert top_card_ids["SD01-002"]["total_copies"] == 6
    assert meta["average_cost"] > 0
    assert meta["average_gem_value"] > 0
