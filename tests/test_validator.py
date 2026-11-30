"""Comprehensive unit and DB integration tests for engine/validator.py (Phase 2)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from engine.models import DeckCardInput, DeckInput
from engine.validator import validate_deck, validate_deck_from_db

BANLIST_2569_12 = json.loads(
    Path("data/banlists/2569-12.json").read_text(encoding="utf-8")
)


def _card(
    card_id: str,
    name: str,
    *,
    card_type: str = "Avatar",
    symbol: str | None = "นักรบ",
    is_only_one: bool = False,
    is_biased: bool = False,
    raw_text: str | None = None,
    aliases: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    return {
        "card_id": card_id,
        "name": name,
        "card_type": card_type,
        "symbol": symbol,
        "is_only_one": is_only_one,
        "is_biased": is_biased,
        "raw_text": raw_text,
        "aliases": aliases or [],
    }


def _base_cards() -> dict[str, dict[str, Any]]:
    cards: dict[str, dict[str, Any]] = {}
    # 13 normal avatars (4 copies each = 52 available)
    for i in range(1, 14):
        cid = f"BASE-{i:03d}"
        cards[cid] = _card(cid, f"นักรบฐาน {i}")
    # 1 Only#1 avatar
    cards["ONLY-001"] = _card("ONLY-001", "จอมทัพหนึ่งเดียว", is_only_one=True)
    cards["ONLY-002"] = _card("ONLY-002", "จอมทัพสำรอง", is_only_one=True)
    # 5 unique LIFE cards
    for i in range(1, 6):
        cid = f"LIFE-{i:03d}"
        cards[cid] = _card(cid, f"ไลฟ์ {i}", card_type="LIFE", symbol=None)
    return cards


def _valid_main() -> list[DeckCardInput]:
    # 12 * 4 = 48 + 1 * 1 + 1 Only#1 = 50
    entries = [DeckCardInput(card_id=f"BASE-{i:03d}", quantity=4) for i in range(1, 13)]
    entries.append(DeckCardInput(card_id="BASE-013", quantity=1))
    entries.append(DeckCardInput(card_id="ONLY-001", quantity=1))
    return entries


def _valid_life() -> list[DeckCardInput]:
    return [DeckCardInput(card_id=f"LIFE-{i:03d}", quantity=1) for i in range(1, 6)]


def _error_codes(result) -> set[str]:
    return {issue.code for issue in result.errors}


def test_valid_bo1_and_bo3_decks() -> None:
    cards = _base_cards()
    bo1 = DeckInput(main=_valid_main(), life=_valid_life(), format="BO1", banlist_version=None)
    res_bo1 = validate_deck(bo1, cards)
    assert res_bo1.is_valid is True
    assert res_bo1.errors == []

    # BO3 with 10 non-Only#1 + 1 Only#1 in Side = 11 total (valid)
    cards["SIDE-001"] = _card("SIDE-001", "การ์ดไซด์ 1", card_type="Magic")
    cards["SIDE-002"] = _card("SIDE-002", "การ์ดไซด์ 2", card_type="Magic")
    cards["SIDE-003"] = _card("SIDE-003", "การ์ดไซด์ 3", card_type="Magic")
    bo3 = DeckInput(
        main=_valid_main(),
        life=_valid_life(),
        side=[
            DeckCardInput(card_id="SIDE-001", quantity=4),
            DeckCardInput(card_id="SIDE-002", quantity=4),
            DeckCardInput(card_id="SIDE-003", quantity=2),
            DeckCardInput(card_id="ONLY-002", quantity=1),
        ],
        format="BO3",
        banlist_version=None,
    )
    res_bo3 = validate_deck(bo3, cards)
    assert res_bo3.is_valid is True


def test_main_life_side_structural_errors() -> None:
    cards = _base_cards()
    cards["TOKEN-001"] = _card("TOKEN-001", "โทเค่น", card_type="Token")

    # Main != 50
    short_main = DeckInput(
        main=_valid_main()[:-1],
        life=_valid_life(),
        banlist_version=None,
    )
    assert "MAIN_DECK_SIZE" in _error_codes(validate_deck(short_main, cards))

    # LIFE != 5 & duplicate LIFE name
    dup_life = DeckInput(
        main=_valid_main(),
        life=[DeckCardInput(card_id="LIFE-001", quantity=2)] + _valid_life()[1:4],
        banlist_version=None,
    )
    codes = _error_codes(validate_deck(dup_life, cards))
    assert "DUPLICATE_LIFE_NAME" in codes

    # LIFE & Token in Main
    bad_main = _valid_main()[:-2] + [
        DeckCardInput(card_id="LIFE-001", quantity=1),
        DeckCardInput(card_id="TOKEN-001", quantity=1),
    ]
    codes = _error_codes(validate_deck(DeckInput(main=bad_main, life=_valid_life(), banlist_version=None), cards))
    assert "INVALID_CARD_TYPE_IN_MAIN" in codes

    # Side Deck in BO1
    bo1_side = DeckInput(
        main=_valid_main(),
        life=_valid_life(),
        side=[DeckCardInput(card_id="BASE-013", quantity=1)],
        format="BO1",
        banlist_version=None,
    )
    assert "SIDE_DECK_NOT_ALLOWED_IN_BO1" in _error_codes(validate_deck(bo1_side, cards))

    # Side Deck in BO3: LIFE forbidden, >10 non-Only#1, >1 Only#1
    cards["SIDE-A"] = _card("SIDE-A", "ไซด์ A")
    cards["SIDE-B"] = _card("SIDE-B", "ไซด์ B")
    cards["SIDE-C"] = _card("SIDE-C", "ไซด์ C")
    cards["ONLY-003"] = _card("ONLY-003", "จอมทัพ 3", is_only_one=True)
    bad_bo3 = DeckInput(
        main=_valid_main(),
        life=_valid_life(),
        side=[
            DeckCardInput(card_id="SIDE-A", quantity=4),
            DeckCardInput(card_id="SIDE-B", quantity=4),
            DeckCardInput(card_id="SIDE-C", quantity=3),  # 11 non-Only#1
            DeckCardInput(card_id="ONLY-002", quantity=1),
            DeckCardInput(card_id="ONLY-003", quantity=1),  # 2 Only#1
            DeckCardInput(card_id="LIFE-001", quantity=1),
        ],
        format="BO3",
        banlist_version=None,
    )
    codes = _error_codes(validate_deck(bad_bo3, cards))
    assert "INVALID_CARD_TYPE_IN_SIDE" in codes
    assert "SIDE_DECK_SIZE" in codes
    assert "SIDE_DECK_NON_ONLY_ONE_LIMIT" in codes
    assert "SIDE_DECK_ONLY_ONE_LIMIT" in codes


def test_only_one_and_fifty_copy_exception_and_biased() -> None:
    cards = _base_cards()
    # Missing Only#1
    no_only = _valid_main()[:-1] + [DeckCardInput(card_id="BASE-013", quantity=1)]
    assert "MISSING_ONLY_ONE" in _error_codes(
        validate_deck(DeckInput(main=no_only, life=_valid_life(), banlist_version=None), cards)
    )

    # Multiple Only#1 in Main
    two_only = _valid_main()[:-2] + [
        DeckCardInput(card_id="ONLY-001", quantity=1),
        DeckCardInput(card_id="ONLY-002", quantity=1),
    ]
    assert "MULTIPLE_ONLY_ONE" in _error_codes(
        validate_deck(DeckInput(main=two_only, life=_valid_life(), banlist_version=None), cards)
    )

    # 50-copy single-card exception
    cards["FIFTY-001"] = _card(
        "FIFTY-001",
        "มดงาน",
        raw_text="สามารถใส่การ์ดใบนี้ใน Deck ได้ 50 ใบ",
    )
    fifty_deck = DeckInput(
        main=[DeckCardInput(card_id="FIFTY-001", quantity=50)],
        life=_valid_life(),
        banlist_version=None,
    )
    assert validate_deck(fifty_deck, cards).is_valid is True

    # Biased ("ลำเอียง") rejected
    cards["BIAS-001"] = _card("BIAS-001", "การ์ดลำเอียง", is_biased=True)
    biased_main = _valid_main()[:-2] + [
        DeckCardInput(card_id="BIAS-001", quantity=1),
        DeckCardInput(card_id="ONLY-001", quantity=1),
    ]
    assert "BIASED_CARD_FORBIDDEN" in _error_codes(
        validate_deck(DeckInput(main=biased_main, life=_valid_life(), banlist_version=None), cards)
    )


def test_copy_quota_alt_art_and_aliasing_rules() -> None:
    cards = _base_cards()
    # Alt-art printings share name -> Main 3 + Side 2 = 5 > 4
    cards["ALT-001"] = _card("ALT-001", "การ์ดซ้ำ")
    cards["ALT-001-PR"] = _card("ALT-001-PR", "การ์ดซ้ำ")
    main_alt = _valid_main()[:-4] + [
        DeckCardInput(card_id="ALT-001", quantity=3),
        DeckCardInput(card_id="ONLY-001", quantity=1),
    ]
    # Fix main to 50
    main_alt = [DeckCardInput(card_id=f"BASE-{i:03d}", quantity=4) for i in range(1, 12)] + [
        DeckCardInput(card_id="BASE-012", quantity=2),
        DeckCardInput(card_id="ALT-001", quantity=3),
        DeckCardInput(card_id="ONLY-001", quantity=1),
    ]
    res_alt = validate_deck(
        DeckInput(
            main=main_alt,
            life=_valid_life(),
            side=[DeckCardInput(card_id="ALT-001-PR", quantity=2)],
            format="BO3",
            banlist_version=None,
        ),
        cards,
    )
    assert "MAX_COPIES_EXCEEDED" in _error_codes(res_alt)

    # secondary_name (#นับว่าเป็น "...") -> 4 + 4 = 8 ALLOWED
    cards["BANG-MAIN"] = _card("BANG-MAIN", "ค่ายบางระจัน")
    cards["BANG-SEC"] = _card(
        "BANG-SEC",
        "นักรบหมู่บ้าน",
        aliases=[{"alias_name": "ค่ายบางระจัน", "alias_type": "secondary_name"}],
    )
    main_sec = [DeckCardInput(card_id=f"BASE-{i:03d}", quantity=4) for i in range(1, 11)] + [
        DeckCardInput(card_id="BASE-011", quantity=1),
        DeckCardInput(card_id="BANG-MAIN", quantity=4),
        DeckCardInput(card_id="BANG-SEC", quantity=4),
        DeckCardInput(card_id="ONLY-001", quantity=1),
    ]
    assert validate_deck(
        DeckInput(main=main_sec, life=_valid_life(), banlist_version=None),
        cards,
    ).is_valid is True

    # shared_main_name (#นับเป็นชื่อ ...) -> วิหารเจ้าสมุทร + บึงทมิฬ <= 4
    cards["SWAMP"] = _card("SWAMP", "บึงทมิฬ", card_type="Magic")
    cards["SHRINE"] = _card(
        "SHRINE",
        "วิหารเจ้าสมุทร",
        card_type="Magic",
        aliases=[{"alias_name": "บึงทมิฬ", "alias_type": "shared_main_name"}],
    )
    main_shared_bad = [DeckCardInput(card_id=f"BASE-{i:03d}", quantity=4) for i in range(1, 11)] + [
        DeckCardInput(card_id="BASE-011", quantity=4),
        DeckCardInput(card_id="SWAMP", quantity=3),
        DeckCardInput(card_id="SHRINE", quantity=2),  # 3 + 2 = 5 > 4
        DeckCardInput(card_id="ONLY-001", quantity=1),
    ]
    assert "MAX_COPIES_EXCEEDED" in _error_codes(
        validate_deck(DeckInput(main=main_shared_bad, life=_valid_life(), banlist_version=None), cards)
    )


def test_banlist_2569_12_tiers_and_choice_groups() -> None:
    cards = _base_cards()
    # Banned card (even via alt-art PR printing with same name)
    cards["BT02-057-PR"] = _card("BT02-057-PR", "ช็อตกัน นัยนาวุธ", card_type="Magic")
    # Limited 1
    cards["BT01-039"] = _card("BT01-039", "เจ้ากล้าดียังไง", card_type="Magic")
    # Limited 2
    cards["SD01-017"] = _card("SD01-017", "อุบัติเหตุ!!!", card_type="Magic")
    # Choice 1 pair: BT01-039 + BT01-042
    cards["BT01-042"] = _card("BT01-042", "ริกกี้ นักปลอมแปลง")
    # Choice 2 pair: BT07-023 + KD01-015
    cards["BT07-023"] = _card("BT07-023", "พี่หน่วง พิธีกรผมสวย")
    cards["KD01-015"] = _card("KD01-015", "เลือกมันสำหรับพวก จน !!!", card_type="Magic")
    # Choice 3 pair: BT07-067 + BT09-055
    cards["BT07-067"] = _card("BT07-067", "หมู่บ้านเห็ด", card_type="Magic")
    cards["BT09-055"] = _card("BT09-055", "คาถา เสกควายเข้าท้อง", card_type="Magic")

    # Test banned in Side + limited_1 (1 Main + 1 Side = 2) + limited_2 (2 Main + 1 Side = 3)
    # + choice_1 + choice_2 + choice_3 violations
    main = [DeckCardInput(card_id=f"BASE-{i:03d}", quantity=4) for i in range(1, 11)] + [
        DeckCardInput(card_id="BASE-011", quantity=1),
        DeckCardInput(card_id="BT01-039", quantity=1),
        DeckCardInput(card_id="BT01-042", quantity=1),
        DeckCardInput(card_id="SD01-017", quantity=2),
        DeckCardInput(card_id="BT07-023", quantity=1),
        DeckCardInput(card_id="KD01-015", quantity=1),
        DeckCardInput(card_id="BT07-067", quantity=1),
        DeckCardInput(card_id="BT09-055", quantity=1),
        DeckCardInput(card_id="ONLY-001", quantity=1),
    ]
    side = [
        DeckCardInput(card_id="BT02-057-PR", quantity=1),
        DeckCardInput(card_id="BT01-039", quantity=1),
        DeckCardInput(card_id="SD01-017", quantity=1),
    ]
    res = validate_deck(
        DeckInput(main=main, life=_valid_life(), side=side, format="BO3", banlist_version="2569-12"),
        cards,
        BANLIST_2569_12,
    )
    codes = _error_codes(res)
    assert "BANLIST_BANNED" in codes
    assert "BANLIST_LIMITED_1" in codes
    assert "BANLIST_LIMITED_2" in codes
    choice_errors = [e for e in res.errors if e.code == "BANLIST_CHOICE_GROUP_VIOLATION"]
    assert len(choice_errors) == 3


def test_banlist_2569_12_all_four_deck_constraints() -> None:
    cards = _base_cards()
    cards["BT08-024"] = _card("BT08-024", "อีสานสลิงเกอร์ ปิ๊ก", symbol="นักดนตรี")
    cards["BT08-060"] = _card("BT08-060", "ดาบศักดิ์สิทธิ์ เอกซ์คาลิเบอร์", card_type="Magic", is_only_one=True)
    cards["SD01-005"] = _card("SD01-005", "เมียพระอิศวร", symbol="เทพ", is_only_one=True)
    cards["KD02-014"] = _card("KD02-014", "สัญญาเลือด", card_type="Magic", is_only_one=True)

    # 1. pick_isan_slinger fails when BASE avatars don't have อีสานสลิงเกอร์
    main_pick = _valid_main()[:-2] + [
        DeckCardInput(card_id="BT08-024", quantity=1),
        DeckCardInput(card_id="ONLY-001", quantity=1),
    ]
    assert "BANLIST_DECK_CONSTRAINT_VIOLATION" in _error_codes(
        validate_deck(
            DeckInput(main=main_pick, life=_valid_life(), banlist_version="2569-12"),
            cards,
            BANLIST_2569_12,
        )
    )

    # 2. excalibur_round_table fails when BASE avatars don't have อัศวินโต๊ะกลม
    main_excal = _valid_main()[:-1] + [DeckCardInput(card_id="BT08-060", quantity=1)]
    assert "BANLIST_DECK_CONSTRAINT_VIOLATION" in _error_codes(
        validate_deck(
            DeckInput(main=main_excal, life=_valid_life(), banlist_version="2569-12"),
            cards,
            BANLIST_2569_12,
        )
    )

    # 3. mia_symbol_constraint fails when BASE avatars don't have symbol เทพ
    main_mia = _valid_main()[:-1] + [DeckCardInput(card_id="SD01-005", quantity=1)]
    assert "BANLIST_DECK_CONSTRAINT_VIOLATION" in _error_codes(
        validate_deck(
            DeckInput(main=main_mia, life=_valid_life(), banlist_version="2569-12"),
            cards,
            BANLIST_2569_12,
        )
    )

    # 4. blood_pact_hell_symbol fails when BASE cards don't have symbol นรก
    main_blood = _valid_main()[:-1] + [DeckCardInput(card_id="KD02-014", quantity=1)]
    assert "BANLIST_DECK_CONSTRAINT_VIOLATION" in _error_codes(
        validate_deck(
            DeckInput(main=main_blood, life=_valid_life(), banlist_version="2569-12"),
            cards,
            BANLIST_2569_12,
        )
    )

    # Passing case for mia_symbol_constraint: all avatars have symbol เทพ
    god_cards = _base_cards()
    god_cards["SD01-005"] = _card("SD01-005", "เมียพระอิศวร", symbol="เทพ", is_only_one=True)
    for cid, c in god_cards.items():
        if c["card_type"] == "Avatar":
            c["symbol"] = "เทพ"
    res_god = validate_deck(
        DeckInput(main=main_mia, life=_valid_life(), banlist_version="2569-12"),
        god_cards,
        BANLIST_2569_12,
    )
    assert res_god.is_valid is True


def test_validate_deck_from_db_fifty_copy_real_cards() -> None:
    deck = DeckInput(
        main=[DeckCardInput(card_id="BT01-010", quantity=50)],
        life=[
            DeckCardInput(card_id="BT01-051", quantity=1),
            DeckCardInput(card_id="BT01-052", quantity=1),
            DeckCardInput(card_id="BT01-053", quantity=1),
            DeckCardInput(card_id="BT01-054", quantity=1),
            DeckCardInput(card_id="BT01-055", quantity=1),
        ],
        format="BO1",
        banlist_version="2569-12",
    )
    res = validate_deck_from_db(deck)
    assert res.is_valid is True
    assert res.errors == []
