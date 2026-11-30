"""Deck list import/export (text & JSON) and CLI for Battle of Talingchan."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

from psycopg.rows import dict_row

from db.connection import get_connection
from db.deck_repository import create_deck
from engine.models import DeckCardInput, DeckInput, ValidationResult
from engine.validator import validate_deck_from_db

_HEADER_RE = re.compile(r"^\s*\[([^\]]+)\]\s*$")
_HASH_LINE_RE = re.compile(r"^\s*#\s*(.+?)\s*$")
_INLINE_COMMENT_RE = re.compile(r"\s+#.*$")
_QTY_PREFIX_RE = re.compile(r"^(\d+)\s*[xX]?\s+(.+?)\s*$")
_QTY_SUFFIX_X_RE = re.compile(r"^(.+?)\s+[xX]\s*(\d+)\s*$")
_QTY_SUFFIX_NUM_RE = re.compile(r"^(.+?)\s+(\d+)\s*$")

_ZONE_ALIASES: dict[str, Literal["main", "life", "side"]] = {
    "main": "main",
    "main deck": "main",
    "life": "life",
    "life card": "life",
    "life cards": "life",
    "life deck": "life",
    "side": "side",
    "side deck": "side",
}


def _printing_sort_key(card_id: str) -> tuple[int, int, str]:
    """Sort key preferring base printings over alt-art suffixes and promos."""
    parts = card_id.split("-")
    has_suffix = 1 if len(parts) > 2 else 0
    is_promo = 1 if card_id.upper().startswith("PRMO") else 0
    return (has_suffix, is_promo, card_id)


def _normalize_name(name: str) -> str:
    return " ".join(name.strip().split())


class CardLookup:
    """In-memory index for resolving card_id or Thai card name to a canonical card_id."""

    def __init__(self, cards: Mapping[str, Mapping[str, Any]] | Iterable[Mapping[str, Any]]) -> None:
        self.by_id: dict[str, dict[str, Any]] = {}
        self._by_id_upper: dict[str, str] = {}
        self._by_name: dict[str, list[str]] = {}

        items: Iterable[Mapping[str, Any]]
        if isinstance(cards, Mapping):
            items = cards.values()
        else:
            items = cards

        for raw in items:
            card = dict(raw)
            card_id = str(card["card_id"]).strip()
            self.by_id[card_id] = card
            self._by_id_upper[card_id.upper()] = card_id
            name = _normalize_name(str(card.get("name") or ""))
            if name:
                self._by_name.setdefault(name, []).append(card_id)

        for name, ids in self._by_name.items():
            ids.sort(key=_printing_sort_key)

    def resolve(self, token: str) -> str:
        """Resolve an exact card_id, rarity-suffixed bottcg.com ID, or Thai card name."""
        cleaned = token.strip()
        if not cleaned:
            raise ValueError("Empty card identifier")

        if cleaned in self.by_id:
            return cleaned

        upper_match = self._by_id_upper.get(cleaned.upper())
        if upper_match is not None:
            return upper_match

        fallback_base_id: str | None = None
        if "-" in cleaned:
            base_print, suffix = cleaned.rsplit("-", 1)
            base_id = self._by_id_upper.get(base_print.upper())
            if base_id is not None:
                base_rarity = str(self.by_id[base_id].get("rarity") or "").strip().upper()
                if base_rarity and base_rarity == suffix.upper():
                    return base_id
                fallback_base_id = base_id

        norm_name = _normalize_name(cleaned)
        name_matches = self._by_name.get(norm_name)
        if name_matches:
            return name_matches[0]

        if fallback_base_id is not None:
            return fallback_base_id

        raise ValueError(f"Unknown card: {token!r}")


def load_cards_lookup_from_db() -> dict[str, dict[str, Any]]:
    """Load all cards from PostgreSQL keyed by card_id."""
    with get_connection(row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    card_id,
                    name,
                    card_type,
                    magic_subtype,
                    color,
                    cost,
                    gem_value,
                    gem_color,
                    power,
                    symbol,
                    is_only_one,
                    is_biased,
                    is_collab,
                    set_code,
                    rarity
                FROM cards
                ORDER BY card_id
                """
            )
            rows = cur.fetchall()
    return {row["card_id"]: row for row in rows}


def _coerce_lookup(
    cards_lookup: CardLookup | Mapping[str, Mapping[str, Any]] | Iterable[Mapping[str, Any]] | None,
) -> CardLookup:
    if isinstance(cards_lookup, CardLookup):
        return cards_lookup
    if cards_lookup is None:
        return CardLookup(load_cards_lookup_from_db())
    return CardLookup(cards_lookup)


def _parse_deck_line(line: str) -> tuple[int, str]:
    """Parse one non-empty, non-header deck line into (quantity, card_token)."""
    # Strip trailing export-style comment (` # card_name`)
    cleaned = _INLINE_COMMENT_RE.sub("", line).strip()

    for pattern, qty_group, token_group in (
        (_QTY_PREFIX_RE, 1, 2),
        (_QTY_SUFFIX_X_RE, 2, 1),
        (_QTY_SUFFIX_NUM_RE, 2, 1),
    ):
        match = pattern.match(cleaned)
        if match:
            qty = int(match.group(qty_group))
            token = match.group(token_group).strip()
            if qty <= 0:
                raise ValueError(f"Quantity must be positive, got {qty} in line: {line!r}")
            return qty, token

    # Bare card_id or card name without quantity -> default to 1
    return 1, cleaned


def _parse_deck_with_title(
    text: str,
    cards_lookup: CardLookup | Mapping[str, Mapping[str, Any]] | Iterable[Mapping[str, Any]] | None = None,
    *,
    format: Literal["BO1", "BO3"] = "BO1",
    banlist_version: str | None = "2569-12",
) -> tuple[str | None, DeckInput]:
    """Parse plain-text or bottcg.com deck code into (deck_name, DeckInput)."""
    lookup = _coerce_lookup(cards_lookup)
    current_zone: Literal["main", "life", "side"] = "main"
    zone_counts: dict[str, dict[str, int]] = {"main": {}, "life": {}, "side": {}}
    deck_name: str | None = None
    seen_section_or_card = False

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("//"):
            continue

        if stripped.startswith("#"):
            hash_match = _HASH_LINE_RE.match(stripped)
            if hash_match:
                header_text = hash_match.group(1).strip()
                header_key = " ".join(header_text.lower().split())
                if header_key in _ZONE_ALIASES:
                    current_zone = _ZONE_ALIASES[header_key]
                    seen_section_or_card = True
                elif not seen_section_or_card and deck_name is None and header_text:
                    deck_name = header_text
            continue

        header_match = _HEADER_RE.match(stripped)
        if header_match:
            header_key = " ".join(header_match.group(1).strip().lower().split())
            if header_key not in _ZONE_ALIASES:
                raise ValueError(f"Unknown deck section [{header_match.group(1)}] at line {line_no}")
            current_zone = _ZONE_ALIASES[header_key]
            seen_section_or_card = True
            continue

        seen_section_or_card = True
        qty, token = _parse_deck_line(stripped)
        try:
            card_id = lookup.resolve(token)
        except ValueError as exc:
            raise ValueError(f"Line {line_no} ([{current_zone}]): {exc}") from exc

        zone_map = zone_counts[current_zone]
        zone_map[card_id] = zone_map.get(card_id, 0) + qty

    deck = DeckInput(
        main=[DeckCardInput(card_id=cid, quantity=qty) for cid, qty in zone_counts["main"].items()],
        life=[DeckCardInput(card_id=cid, quantity=qty) for cid, qty in zone_counts["life"].items()],
        side=[DeckCardInput(card_id=cid, quantity=qty) for cid, qty in zone_counts["side"].items()],
        format=format,
        banlist_version=banlist_version,
    )
    return deck_name, deck


def parse_deck_text(
    text: str,
    cards_lookup: CardLookup | Mapping[str, Mapping[str, Any]] | Iterable[Mapping[str, Any]] | None = None,
    *,
    format: Literal["BO1", "BO3"] = "BO1",
    banlist_version: str | None = "2569-12",
) -> DeckInput:
    """Parse a plain-text deck list into a DeckInput.

    Supports `[Main]`/`# Main Deck`, `[LIFE]`/`# Life Cards`, `[Side]`/`# Side Deck`
    headers (defaulting to Main), and line formats like `4 SD01-002`, `SD01-002 x4`,
    `3x BT09-026-C`, `4x พระนารายณ์`, `พระนารายณ์ 4`.
    """
    _, deck = _parse_deck_with_title(
        text,
        cards_lookup,
        format=format,
        banlist_version=banlist_version,
    )
    return deck


def parse_bottcg_deck_code(
    text: str,
    cards_lookup: CardLookup | Mapping[str, Mapping[str, Any]] | Iterable[Mapping[str, Any]] | None = None,
    *,
    format: Literal["BO1", "BO3"] = "BO1",
    banlist_version: str | None = "2569-12",
) -> tuple[str | None, DeckInput]:
    """Parse a native bottcg.com Deck Code into `(deck_name, DeckInput)`."""
    return _parse_deck_with_title(
        text,
        cards_lookup,
        format=format,
        banlist_version=banlist_version,
    )


def _format_bottcg_card_id(card_id: str, card: Mapping[str, Any] | None) -> str:
    """Format canonical card_id as `<print>-<rarity>` for bottcg.com Deck Code."""
    if len(card_id.split("-")) >= 3:
        return card_id
    if card and card.get("rarity"):
        rarity = str(card["rarity"]).strip()
        if rarity:
            return f"{card_id}-{rarity}"
    return card_id


def export_bottcg_deck_code(
    deck: DeckInput,
    cards_by_id: Mapping[str, Mapping[str, Any]] | None = None,
    deck_name: str = "Untitled Deck",
) -> str:
    """Export a DeckInput in native bottcg.com Deck Code format."""
    cards_map = cards_by_id or {}
    title = deck_name.strip() or "Untitled Deck"
    lines: list[str] = [f"# {title}", "", "# Main Deck"]

    for entry in deck.main:
        code_id = _format_bottcg_card_id(entry.card_id, cards_map.get(entry.card_id))
        lines.append(f"{entry.quantity}x {code_id}")

    lines.extend(["", "# Life Cards"])
    for entry in deck.life:
        code_id = _format_bottcg_card_id(entry.card_id, cards_map.get(entry.card_id))
        lines.append(f"{entry.quantity}x {code_id}")

    if deck.side:
        lines.extend(["", "# Side Deck"])
        for entry in deck.side:
            code_id = _format_bottcg_card_id(entry.card_id, cards_map.get(entry.card_id))
            lines.append(f"{entry.quantity}x {code_id}")

    return "\n".join(lines) + "\n"


def export_deck_text(
    deck: DeckInput,
    cards_by_id: Mapping[str, Mapping[str, Any]] | None = None,
) -> str:
    """Export a DeckInput as human-readable text (`qty card_id # card_name`)."""
    cards_map = cards_by_id or {}
    sections: list[tuple[str, list[DeckCardInput]]] = [
        ("Main", deck.main),
        ("LIFE", deck.life),
    ]
    if deck.side:
        sections.append(("Side", deck.side))

    lines: list[str] = []
    for idx, (header, entries) in enumerate(sections):
        if idx > 0:
            lines.append("")
        lines.append(f"[{header}]")
        for entry in entries:
            card = cards_map.get(entry.card_id)
            if card and card.get("name"):
                lines.append(f"{entry.quantity} {entry.card_id} # {card['name']}")
            else:
                lines.append(f"{entry.quantity} {entry.card_id}")
    return "\n".join(lines) + "\n"


def load_deck_json(path: str | Path) -> DeckInput:
    """Load a DeckInput from a JSON file."""
    content = Path(path).read_text(encoding="utf-8")
    return DeckInput.model_validate_json(content)


def save_deck_json(deck: DeckInput, path: str | Path) -> Path:
    """Save a DeckInput to a JSON file and return its Path."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(deck.model_dump(mode="json"), ensure_ascii=False, indent=2)
    target.write_text(payload + "\n", encoding="utf-8")
    return target


def _load_deck_file(
    path: Path,
    *,
    format_override: Literal["BO1", "BO3"] | None = None,
    banlist_override: str | None = None,
) -> DeckInput:
    if path.suffix.lower() == ".json":
        deck = load_deck_json(path)
        updates: dict[str, Any] = {}
        if format_override is not None:
            updates["format"] = format_override
        if banlist_override is not None:
            updates["banlist_version"] = banlist_override
        return deck.model_copy(update=updates) if updates else deck

    text = path.read_text(encoding="utf-8")
    return parse_deck_text(
        text,
        format=format_override or "BO1",
        banlist_version=banlist_override if banlist_override is not None else "2569-12",
    )


def _print_validation_result(result: ValidationResult) -> None:
    status = "VALID" if result.is_valid else "INVALID"
    print(f"Validation: {status}")
    if result.stats:
        main_cnt = result.stats.get("main_count", "?")
        life_cnt = result.stats.get("life_count", "?")
        side_cnt = result.stats.get("side_count", "?")
        print(f"Counts: Main={main_cnt}, LIFE={life_cnt}, Side={side_cnt}")
    if result.errors:
        print(f"Errors ({len(result.errors)}):")
        for issue in result.errors:
            cards_str = f" [{', '.join(issue.card_ids)}]" if issue.card_ids else ""
            print(f"  - [{issue.code}] {issue.message}{cards_str}")
    if result.warnings:
        print(f"Warnings ({len(result.warnings)}):")
        for issue in result.warnings:
            cards_str = f" [{', '.join(issue.card_ids)}]" if issue.card_ids else ""
            print(f"  - [{issue.code}] {issue.message}{cards_str}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m tools.deck_io",
        description="Battle of Talingchan deck validation and import CLI.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    val_parser = subparsers.add_parser("validate", help="Validate a deck file (.txt or .json).")
    val_parser.add_argument("file", help="Path to deck file (.txt or .json).")
    val_parser.add_argument("--format", choices=["BO1", "BO3"], default=None, help="Match format.")
    val_parser.add_argument("--banlist", default=None, help="Banlist version (e.g. 2569-12).")

    imp_parser = subparsers.add_parser("import", help="Validate and import a deck into PostgreSQL.")
    imp_parser.add_argument("file", help="Path to deck file (.txt or .json).")
    imp_parser.add_argument("--name", required=True, help="Deck name to store.")
    imp_parser.add_argument("--archetype", default=None, help="Deck archetype label.")
    imp_parser.add_argument("--format", choices=["BO1", "BO3"], default=None, help="Match format.")
    imp_parser.add_argument("--banlist", default=None, help="Banlist version (e.g. 2569-12).")
    imp_parser.add_argument("--notes", default=None, help="Optional deck notes.")
    imp_parser.add_argument(
        "--skip-validate",
        action="store_true",
        help="Skip rule/banlist validation before importing.",
    )

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    deck_path = Path(args.file)

    try:
        deck = _load_deck_file(
            deck_path,
            format_override=args.format,
            banlist_override=args.banlist,
        )
    except FileNotFoundError:
        print(f"Error: Deck file not found: {deck_path}", file=sys.stderr)
        return 2

    if args.command == "validate":
        result = validate_deck_from_db(deck)
        _print_validation_result(result)
        return 0 if result.is_valid else 1

    if args.command == "import":
        if not args.skip_validate:
            result = validate_deck_from_db(deck)
            _print_validation_result(result)
            if not result.is_valid:
                return 1

        deck_id = create_deck(
            name=args.name,
            archetype=args.archetype,
            format=deck.format,
            banlist_version=deck.banlist_version,
            notes=args.notes,
            main=[item.model_dump() for item in deck.main],
            life=[item.model_dump() for item in deck.life],
            side=[item.model_dump() for item in deck.side],
        )
        print(f"Imported deck id={deck_id}: {args.name} ({deck.format}, banlist={deck.banlist_version})")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
