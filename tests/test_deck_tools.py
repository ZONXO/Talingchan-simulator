"""Tests for tools/deck_io.py and tools/meta_report.py (Phase 2)."""

from __future__ import annotations

from pathlib import Path

from engine.models import DeckCardInput, DeckInput
from tools.deck_io import (
    CardLookup,
    export_deck_text,
    load_cards_lookup_from_db,
    load_deck_json,
    parse_deck_text,
    save_deck_json,
)
from tools.meta_report import format_meta_report


def test_parse_and_export_deck_text_with_thai_names_and_ids() -> None:
    cards = {
        "SD01-002": {"card_id": "SD01-002", "name": "พระนารายณ์", "card_type": "Avatar"},
        "SD01-002-PR": {"card_id": "SD01-002-PR", "name": "พระนารายณ์", "card_type": "Avatar"},
        "CC02-050": {"card_id": "CC02-050", "name": "วิหารเจ้าสมุทร", "card_type": "Magic"},
        "BT01-051": {"card_id": "BT01-051", "name": "ไม่นะ โปโป้ !", "card_type": "LIFE"},
        "SD04-005": {"card_id": "SD04-005", "name": "MEGA ROR.DOR", "card_type": "Avatar"},
    }
    lookup = CardLookup(cards)
    # Prefer base printing over -PR alt-art
    assert lookup.resolve("พระนารายณ์") == "SD01-002"

    deck_text = """
    # Sample BOT TCG Deck
    [Main]
    4 SD01-002 # พระนารายณ์
    วิหารเจ้าสมุทร x2
    1x MEGA ROR.DOR

    [LIFE]
    ไม่นะ โปโป้ ! 1

    [Side]
    CC02-050 x1
    """
    parsed = parse_deck_text(deck_text, lookup, format="BO3", banlist_version="2569-12")
    assert parsed.format == "BO3"
    assert parsed.main == [
        DeckCardInput(card_id="SD01-002", quantity=4),
        DeckCardInput(card_id="CC02-050", quantity=2),
        DeckCardInput(card_id="SD04-005", quantity=1),
    ]
    assert parsed.life == [DeckCardInput(card_id="BT01-051", quantity=1)]
    assert parsed.side == [DeckCardInput(card_id="CC02-050", quantity=1)]

    exported = export_deck_text(parsed, cards)
    assert "4 SD01-002 # พระนารายณ์" in exported
    reparsed = parse_deck_text(exported, lookup, format="BO3", banlist_version="2569-12")
    assert reparsed == parsed


def test_json_roundtrip_and_db_lookup(tmp_path: Path) -> None:
    deck = DeckInput(
        main=[DeckCardInput(card_id="BT01-010", quantity=50)],
        life=[DeckCardInput(card_id="BT01-051", quantity=1)],
        format="BO1",
        banlist_version="2569-12",
    )
    out_path = tmp_path / "sample_deck.json"
    save_deck_json(deck, out_path)
    loaded = load_deck_json(out_path)
    assert loaded == deck

    db_cards = load_cards_lookup_from_db()
    assert len(db_cards) >= 2105
    parsed_from_db = parse_deck_text(
        "[Main]\n4 พระนารายณ์\n[LIFE]\n1 ไม่นะ โปโป้ !",
        db_cards,
    )
    assert db_cards[parsed_from_db.main[0].card_id]["name"] == "พระนารายณ์"
    assert db_cards[parsed_from_db.life[0].card_id]["name"] == "ไม่นะ โปโป้ !"


def test_format_meta_report() -> None:
    summary = {
        "filters": {"banlist_version": "2569-12", "tournament_id": None},
        "total_tournaments": 2,
        "total_entries": 10,
        "entries_with_deck": 10,
        "archetypes": [
            {
                "archetype": "เทพ",
                "count": 4,
                "share": 0.4,
                "top_cut_count": 3,
                "avg_wins": 3.5,
            }
        ],
        "top_cards": [
            {
                "card_id": "SD01-002",
                "name": "พระนารายณ์",
                "card_type": "Avatar",
                "entry_count": 6,
                "inclusion_rate": 0.6,
                "total_copies": 22,
                "avg_copies": 3.67,
            }
        ],
        "cost_curve": {"2": 10.0, "4": 8.0},
        "average_cost": 2.89,
        "gem_curve": {"1": 12.0, "2": 6.0},
        "average_gem_value": 1.33,
    }
    report = format_meta_report(summary)
    assert "Battle of Talingchan Meta Report" in report
    assert "เทพ" in report
    assert "SD01-002" in report
    assert "2.89" in report
    assert "1.33" in report
