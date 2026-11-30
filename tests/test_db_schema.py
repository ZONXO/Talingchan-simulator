"""Database schema and repository verification tests (Phase 1)."""

from __future__ import annotations

import pytest
import psycopg

from db.connection import get_connection
from db.repository import get_card_by_id, search_cards, upsert_cards

TEST_CARD_ID = "__TEST_VERIFIER_CARD_001__"


@pytest.fixture()
def cleanup_test_card():
    """Ensure synthetic test card is removed before and after each test."""
    def _delete() -> None:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM cards WHERE card_id = %s", (TEST_CARD_ID,))

    _delete()
    yield
    _delete()


def test_required_tables_exist() -> None:
    expected_tables = {"cards", "card_aliases", "card_keywords", "banlists"}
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

    assert expected_tables.issubset(actual_tables)


def test_cards_columns_match_phase1_spec() -> None:
    expected_columns = {
        "card_id",
        "name",
        "card_type",
        "magic_subtype",
        "color",
        "cost",
        "gem_value",
        "gem_color",
        "power",
        "symbol",
        "is_only_one",
        "is_biased",
        "is_collab",
        "raw_text",
        "rule_text_hash",
        "set_code",
        "rarity",
        "image_url",
        "raw_json",
        "created_at",
        "updated_at",
    }
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT column_name
                FROM information_schema.columns
                WHERE table_schema = 'public' AND table_name = 'cards'
                """
            )
            actual_columns = {row[0] for row in cur.fetchall()}

    assert expected_columns.issubset(actual_columns)


def test_required_indexes_exist() -> None:
    expected_indexes = {
        "idx_cards_name",
        "idx_cards_card_type",
        "idx_cards_symbol",
        "idx_cards_set_code",
        "idx_card_aliases_alias_name",
        "idx_card_keywords_keyword",
    }
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT indexname
                FROM pg_indexes
                WHERE schemaname = 'public'
                """
            )
            actual_indexes = {row[0] for row in cur.fetchall()}

    assert expected_indexes.issubset(actual_indexes)


def test_card_aliases_check_constraint_rejects_invalid_type(cleanup_test_card: None) -> None:
    upsert_cards(
        [
            {
                "card_id": TEST_CARD_ID,
                "name": "การ์ดทดสอบ",
                "card_type": "Avatar",
            }
        ]
    )

    with pytest.raises(psycopg.errors.CheckViolation):
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO card_aliases (card_id, alias_name, alias_type)
                    VALUES (%s, %s, %s)
                    """,
                    (TEST_CARD_ID, "ชื่อผิด", "invalid_alias_type"),
                )


def test_upsert_cards_is_idempotent_and_searchable(cleanup_test_card: None) -> None:
    initial_card = {
        "card_id": TEST_CARD_ID,
        "name": "นักรบผู้ทดสอบ",
        "card_type": "Avatar",
        "magic_subtype": None,
        "color": "แดง",
        "cost": 3,
        "gem_value": 2,
        "gem_color": "แดง",
        "power": 5,
        "symbol": "นักรบ",
        "is_only_one": True,
        "is_biased": False,
        "is_collab": True,
        "raw_text": 'จุติ: ทำลาย Avatar\n#การ์ดใบนี้นับว่าเป็น "ค่ายบางระจัน"',
        "rule_text_hash": '#การ์ดใบนี้นับว่าเป็น "ค่ายบางระจัน"',
        "set_code": "TEST",
        "rarity": "SR",
        "image_url": "https://example.com/test.png",
        "raw_json": {"id": TEST_CARD_ID},
        "aliases": [
            {"alias_name": "ค่ายบางระจัน", "alias_type": "secondary_name"},
        ],
        "keywords": ["จุติ"],
    }

    assert upsert_cards([initial_card]) == 1

    # Re-run upsert with updated power, alias, and keyword
    updated_card = {
        **initial_card,
        "power": 6,
        "aliases": [
            {"alias_name": "ค่ายบางระจัน", "alias_type": "secondary_name"},
            {"alias_name": "บึงทมิฬ", "alias_type": "shared_main_name"},
        ],
        "keywords": ["จุติ", "เตะไข่"],
    }
    assert upsert_cards([updated_card]) == 1

    fetched = get_card_by_id(TEST_CARD_ID)
    assert fetched is not None
    assert fetched["power"] == 6
    assert fetched["is_only_one"] is True
    assert fetched["is_collab"] is True
    assert fetched["aliases"] == [
        {"alias_name": "ค่ายบางระจัน", "alias_type": "secondary_name"},
        {"alias_name": "บึงทมิฬ", "alias_type": "shared_main_name"},
    ]
    assert fetched["keywords"] == ["จุติ", "เตะไข่"]

    # Verify no duplicate rows were created
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM cards WHERE card_id = %s", (TEST_CARD_ID,))
            assert cur.fetchone()[0] == 1
            cur.execute("SELECT COUNT(*) FROM card_aliases WHERE card_id = %s", (TEST_CARD_ID,))
            assert cur.fetchone()[0] == 2
            cur.execute("SELECT COUNT(*) FROM card_keywords WHERE card_id = %s", (TEST_CARD_ID,))
            assert cur.fetchone()[0] == 2

    # Verify search_cards filters
    found = search_cards(
        name="นักรบผู้ทดสอบ",
        card_type="Avatar",
        keyword="เตะไข่",
        is_only_one=True,
        set_code="TEST",
    )
    assert [c["card_id"] for c in found] == [TEST_CARD_ID]
