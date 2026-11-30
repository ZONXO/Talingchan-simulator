"""Normalize raw bottcg.com card JSON into structured BOT TCG records."""

from __future__ import annotations

import re
from typing import Any

OFFICIAL_KEYWORDS: tuple[str, ...] = (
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
)

CARD_TYPE_MAP: dict[str, str] = {
    "Avatar": "Avatar",
    "Magic": "Magic",
    "Construct": "Construct",
    "Life": "LIFE",
    "LIFE": "LIFE",
    "Token": "Token",
}

BASE_IMAGE_URL = "https://cdn.bottcg.com/cards"
SPECIAL_RARITIES = {"SCR", "PR", "CBR"}
SPECIAL_SETS = {"B2SA", "B2SB"}
SET_SUBFOLDERS: dict[str, str] = {
    "SD09": "123v1k1",
    "RM01": "0aslabe",
    "BT12": "thankyoupnes",
    "B2SA": "thankyoupnes",
    "B2SB": "thankyoupnes",
    "CC03": "234b2o",
}

_SECONDARY_NUBWA_RE = re.compile(r'นับว่าเป็น\s*"([^"]+)"?')
_SECONDARY_CHUE_RE = re.compile(r'(?:ถือว่ามีชื่อ|มีชื่อ)\s+(.+)')
_SHARED_MAIN_RE = re.compile(r'นับเป็นชื่อ\s+(.+)')
_QUOTED_OR_UNCLOSED_RE = re.compile(r'"([^"]+)"?')


def build_image_url(print_code: str, rare: str | None = None) -> str:
    """Build the official CDN image URL matching bottcg.com frontend logic."""
    set_code = print_code.split("-")[0]
    subfolder = SET_SUBFOLDERS.get(set_code, "").strip("/")
    base = f"{BASE_IMAGE_URL}/{subfolder}" if subfolder else BASE_IMAGE_URL
    use_rare_suffix = bool(rare and (rare in SPECIAL_RARITIES or set_code in SPECIAL_SETS))
    filename = f"{print_code}-{rare}" if use_rare_suffix else print_code
    return f"{base}/{filename}.png"


def extract_rule_text_hash(
    main_effect: str | None,
    hashtag_text: str | None = None,
) -> str | None:
    """Extract all `#` rule text lines from mainEffect and optional hashtagText."""
    lines: list[str] = []
    if main_effect:
        for line in main_effect.splitlines():
            stripped = line.strip()
            if stripped.startswith("#"):
                lines.append(stripped)

    if hashtag_text and hashtag_text.strip():
        ht = hashtag_text.strip()
        if not ht.startswith("#"):
            ht = f"#{ht}"
        if ht not in lines:
            lines.append(ht)

    return "\n".join(lines) if lines else None


def parse_aliases(rule_text_hash: str | None) -> list[dict[str, str]]:
    """Parse card name aliases from `#` rule text per Rulebook v3.2.

    - `#การ์ดใบนี้นับว่าเป็น "..."` / `#...ถือว่ามีชื่อ "..."` -> `secondary_name`
    - `#การ์ดใบนี้นับเป็นชื่อ ...` -> `shared_main_name`
    """
    if not rule_text_hash:
        return []

    aliases: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def _add(name: str, alias_type: str) -> None:
        cleaned = name.strip().strip('"').strip()
        if not cleaned:
            return
        key = (cleaned, alias_type)
        if key not in seen:
            seen.add(key)
            aliases.append({"alias_name": cleaned, "alias_type": alias_type})

    for line in rule_text_hash.splitlines():
        text = line.strip()
        if not text:
            continue

        # 1. Shared main name: `#การ์ดใบนี้นับเป็นชื่อ ...`
        shared_match = _SHARED_MAIN_RE.search(text)
        if shared_match:
            candidate = shared_match.group(1).strip()
            candidate = re.sub(r'\s+ด้วย$', "", candidate).strip()
            _add(candidate, "shared_main_name")
            continue

        # 2. Secondary name via `นับว่าเป็น "..."`
        nubwa_matches = _SECONDARY_NUBWA_RE.findall(text)
        for name in nubwa_matches:
            _add(name, "secondary_name")

        # 3. Secondary name via `ถือว่ามีชื่อ "..."` (supports multiple names like `"หมา" และ "กบ"`)
        chue_match = _SECONDARY_CHUE_RE.search(text)
        if chue_match:
            tail = chue_match.group(1)
            for name in _QUOTED_OR_UNCLOSED_RE.findall(tail):
                _add(name, "secondary_name")

    return aliases


def extract_keywords(text: str | None) -> list[str]:
    """Return official Rulebook v3.2 keywords present in card text."""
    if not text:
        return []
    return [kw for kw in OFFICIAL_KEYWORDS if kw in text]


def normalize_card(
    raw: dict[str, Any],
    card_id_override: str | None = None,
) -> dict[str, Any]:
    """Normalize a single raw card dict into the DB repository schema."""
    print_code = str(raw.get("print") or "").strip()
    rare = raw.get("rare")
    card_id = card_id_override or print_code

    raw_type = str(raw.get("type") or "").strip()
    card_type = CARD_TYPE_MAP.get(raw_type, raw_type)

    main_effect = raw.get("mainEffect") or ""
    hashtag_text = raw.get("hashtagText") or ""
    if main_effect and hashtag_text:
        ht = hashtag_text.strip()
        ht_line = ht if ht.startswith("#") else f"#{ht}"
        raw_text = f"{main_effect.rstrip()}\n{ht_line}"
    elif hashtag_text:
        ht = hashtag_text.strip()
        raw_text = ht if ht.startswith("#") else f"#{ht}"
    else:
        raw_text = main_effect or None

    rule_text_hash = extract_rule_text_hash(main_effect, hashtag_text)
    aliases = parse_aliases(rule_text_hash)
    keywords = extract_keywords(raw_text)

    ex_val = raw.get("ex")
    set_code = print_code.split("-")[0] if "-" in print_code else (print_code or None)

    return {
        "card_id": card_id,
        "name": str(raw.get("name") or "").strip(),
        "card_type": card_type,
        "magic_subtype": raw.get("subtype"),
        "color": raw.get("color"),
        "cost": raw.get("cost"),
        "gem_value": raw.get("gem"),
        "gem_color": raw.get("gemColor"),
        "power": raw.get("power"),
        "symbol": raw.get("symbol"),
        "is_only_one": ex_val == "Only #1",
        "is_biased": ex_val == "ลำเอียง",
        "is_collab": ex_val == "โดนใจ",
        "raw_text": raw_text,
        "rule_text_hash": rule_text_hash,
        "set_code": set_code,
        "rarity": rare,
        "image_url": build_image_url(print_code, rare) if print_code else None,
        "raw_json": raw,
        "aliases": aliases,
        "keywords": keywords,
    }


def parse_all_cards(raw_cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Normalize all raw cards, disambiguating multi-rarity printings uniquely."""
    seen_ids: set[str] = set()
    normalized: list[dict[str, Any]] = []

    for idx, raw in enumerate(raw_cards):
        print_code = str(raw.get("print") or f"UNKNOWN-{idx}").strip()
        rare = str(raw.get("rare") or "").strip()

        if print_code not in seen_ids:
            card_id = print_code
        elif rare and f"{print_code}-{rare}" not in seen_ids:
            card_id = f"{print_code}-{rare}"
        else:
            card_id = f"{print_code}-{idx}"

        seen_ids.add(card_id)
        normalized.append(normalize_card(raw, card_id_override=card_id))

    return normalized
