"""End-to-end verification tests for ingested BOT TCG card data in PostgreSQL."""

from __future__ import annotations

import json
from pathlib import Path

from db.connection import get_connection
from db.repository import get_card_by_id, get_card_stats, search_cards


def test_cards_loaded_with_non_empty_id_and_name() -> None:
    stats = get_card_stats()
    assert stats["total_cards"] > 0

    raw_path = Path("data/raw/bottcg_cards_raw.json")
    if raw_path.exists():
        raw_cards = json.loads(raw_path.read_text(encoding="utf-8"))
        assert stats["total_cards"] == len(raw_cards)

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*)
                FROM cards
                WHERE TRIM(card_id) = '' OR TRIM(name) = '' OR TRIM(card_type) = ''
                """
            )
            invalid_count = cur.fetchone()[0]
    assert invalid_count == 0


def test_card_type_distribution_is_sane() -> None:
    stats = get_card_stats()
    by_type = stats["by_type"]

    assert by_type.get("Avatar", 0) > 500
    assert by_type.get("Magic", 0) > 100
    assert by_type.get("Construct", 0) > 10
    assert by_type.get("LIFE", 0) >= 5
    assert stats["only_one_count"] > 0
    assert stats["biased_count"] > 0
    assert stats["collab_count"] > 0
    assert stats["total_aliases"] > 0
    assert stats["total_keywords"] > 0


def test_spot_check_rulebook_v32_cards() -> None:
    # พระนารายณ์ (SD01-002)
    narai = get_card_by_id("SD01-002")
    assert narai is not None
    assert "พระนารายณ์" in narai["name"]
    assert narai["card_type"] == "Avatar"

    # วิหารเจ้าสมุทร (CC02-050) -> #การ์ดใบนี้นับเป็นชื่อ บึงทมิฬ
    vihan = search_cards(name="วิหารเจ้าสมุทร")
    assert len(vihan) >= 1
    vihan_full = get_card_by_id(vihan[0]["card_id"])
    assert vihan_full is not None
    assert vihan_full["card_type"] == "Magic"
    assert {
        "alias_name": "บึงทมิฬ",
        "alias_type": "shared_main_name",
    } in vihan_full["aliases"]

    # ดวงจันทร์วันเพ็ญ (if present in DB)
    moon = search_cards(name="ดวงจันทร์วันเพ็ญ")
    if moon:
        assert moon[0]["card_type"] in {"Magic", "Avatar", "Construct", "LIFE"}
