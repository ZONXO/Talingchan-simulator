"""Unit tests for scraper/parser.py (Rulebook v3.2 normalization)."""

from __future__ import annotations

import pytest

from scraper.parser import (
    OFFICIAL_KEYWORDS,
    extract_keywords,
    extract_rule_text_hash,
    normalize_card,
    parse_aliases,
    parse_all_cards,
)


def test_parse_aliases_secondary_name_nubwa() -> None:
    aliases = parse_aliases('#การ์ดใบนี้นับว่าเป็น "ค่ายบางระจัน"')
    assert aliases == [
        {"alias_name": "ค่ายบางระจัน", "alias_type": "secondary_name"}
    ]


def test_parse_aliases_shared_main_name() -> None:
    aliases = parse_aliases("#การ์ดใบนี้นับเป็นชื่อ บึงทมิฬ")
    assert aliases == [
        {"alias_name": "บึงทมิฬ", "alias_type": "shared_main_name"}
    ]


def test_parse_aliases_multiple_and_unclosed_quotes() -> None:
    multi = parse_aliases('#Avatar ใบนี้ถือว่ามีชื่อ "หมา" และ "กบ"')
    assert multi == [
        {"alias_name": "หมา", "alias_type": "secondary_name"},
        {"alias_name": "กบ", "alias_type": "secondary_name"},
    ]

    unclosed = parse_aliases('#Avatar ใบนี้ถือว่ามีชื่อ "ขุนพล')
    assert unclosed == [
        {"alias_name": "ขุนพล", "alias_type": "secondary_name"},
    ]


def test_official_17_keywords_extraction() -> None:
    expected_17 = {
        "จุติ",
        "คำสั่งเสีย",
        "เซ่นไหว้",
        "พอดี",
        "สอดแนม",
        "ธรณีสูบ",
        "เลือกปฏิบัติ",
        "สามัคคี",
        "โล่มนุษย์",
        "เตะไข่",
        "เทิร์นละครั้ง",
        "ต่อเนื่อง",
        "สั่งใช้",
        "อัตโนมัติ",
        "ลูกฮึด",
        "แทงหลัง",
        "เนรเทศ",
    }
    assert set(OFFICIAL_KEYWORDS) == expected_17
    assert len(OFFICIAL_KEYWORDS) == 17

    for kw in OFFICIAL_KEYWORDS:
        assert extract_keywords(f"ความสามารถ: {kw} เมื่ออัญเชิญ") == [kw]

    all_text = " ".join(OFFICIAL_KEYWORDS)
    assert set(extract_keywords(all_text)) == expected_17
    assert extract_keywords(None) == []
    assert extract_keywords("") == []


@pytest.mark.parametrize(
    ("ex_value", "expected_flags"),
    [
        ("Only #1", (True, False, False)),
        ("ลำเอียง", (False, True, False)),
        ("โดนใจ", (False, False, True)),
        (None, (False, False, False)),
    ],
)
def test_normalize_card_flags(
    ex_value: str | None,
    expected_flags: tuple[bool, bool, bool],
) -> None:
    raw = {
        "print": "TEST-001",
        "name": "การ์ดทดสอบ",
        "type": "Life",
        "ex": ex_value,
        "mainEffect": "สอดแนม 1\n#การ์ดใบนี้นับเป็นชื่อ บึงทมิฬ",
    }
    card = normalize_card(raw)
    assert card["card_type"] == "LIFE"
    assert (card["is_only_one"], card["is_biased"], card["is_collab"]) == expected_flags
    assert card["keywords"] == ["สอดแนม"]
    assert card["aliases"] == [
        {"alias_name": "บึงทมิฬ", "alias_type": "shared_main_name"}
    ]


def test_extract_rule_text_hash_combines_hashtag_text() -> None:
    result = extract_rule_text_hash(
        "จุติ: จั่วการ์ด 1 ใบ",
        'การ์ดใบนี้นับว่าเป็น "ค่ายบางระจัน"',
    )
    assert result == '#การ์ดใบนี้นับว่าเป็น "ค่ายบางระจัน"'


def test_parse_all_cards_disambiguates_multi_rarity_prints() -> None:
    raw_cards = [
        {"print": "BT01-001", "rare": "C", "name": "A", "type": "Avatar"},
        {"print": "BT01-001", "rare": "SCR", "name": "A", "type": "Avatar"},
    ]
    parsed = parse_all_cards(raw_cards)
    assert [c["card_id"] for c in parsed] == ["BT01-001", "BT01-001-SCR"]
