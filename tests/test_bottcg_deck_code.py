"""Tests for native bottcg.com Deck Code import, export, and DB validation."""

from __future__ import annotations

from pathlib import Path

from engine.validator import validate_deck_from_db
from tools.deck_io import (
    export_bottcg_deck_code,
    load_cards_lookup_from_db,
    parse_bottcg_deck_code,
)

DRAGON_DECK_PATH = Path("data/decks/dragon_crazy_bottcg.txt")


def test_parse_roundtrip_and_validate_dragon_crazy_deck() -> None:
    raw_code = DRAGON_DECK_PATH.read_text(encoding="utf-8")
    db_cards = load_cards_lookup_from_db()

    deck_name, deck = parse_bottcg_deck_code(
        raw_code,
        db_cards,
        format="BO1",
        banlist_version="2569-12",
    )
    assert deck_name == "มังกรบ้า"
    assert sum(entry.quantity for entry in deck.main) == 50
    assert sum(entry.quantity for entry in deck.life) == 5
    assert deck.side == []

    main_qty = {entry.card_id: entry.quantity for entry in deck.main}
    # Verify rarity-suffixed base vs alt-art resolution
    assert main_qty["BT12-013"] == 2
    assert main_qty["BT12-013-SCR"] == 1
    assert main_qty["KD01-012"] == 2
    assert main_qty["KD01-012-SCR"] == 1

    # Round-trip export matches original bottcg.com deck code
    exported = export_bottcg_deck_code(deck, db_cards, deck_name=deck_name)
    assert exported.strip() == raw_code.strip()

    # Validate against live Postgres & 2569-12 banlist
    validation = validate_deck_from_db(deck)
    assert validation.is_valid is True, f"Unexpected errors: {validation.errors}"
    assert validation.errors == []


def test_bottcg_deck_code_side_deck_roundtrip() -> None:
    db_cards = load_cards_lookup_from_db()
    code = (
        "# Side Test\n\n"
        "# Main Deck\n"
        "4x SD01-002-SR\n\n"
        "# Life Cards\n"
        "1x BT01-051-C\n\n"
        "# Side Deck\n"
        "2x CC02-050-C\n"
    )
    deck_name, deck = parse_bottcg_deck_code(code, db_cards, format="BO3")
    assert deck_name == "Side Test"
    assert len(deck.side) == 1
    assert deck.side[0].quantity == 2

    exported = export_bottcg_deck_code(deck, db_cards, deck_name=deck_name)
    assert "# Side Deck" in exported
    assert "2x CC02-050-" in exported
