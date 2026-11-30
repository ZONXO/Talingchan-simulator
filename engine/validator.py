"""Core deck and banlist validator for Battle of Talingchan (BOT TCG)."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from engine.models import (
    DeckCardInput,
    DeckInput,
    ValidationIssue,
    ValidationResult,
)

_RE_FIFTY_COPY = re.compile(r"สามารถใส่.*(?:Deck|เด็ค).*50\s*ใบ")
_RE_MULTI_ONLY_ONE_MAX = re.compile(
    r"สามารถใส่การ์ดใบนี้ใน\s*(?:Deck|เด็ค)\s*ได้สูงสุด\s*(\d+)\s*ใบ"
)
_RE_PAIRED_ONLY_ONE = re.compile(r"จะต้องใส่\s*Only\s*#?1")


class _UnionFind:
    """Disjoint-set structure for grouping card names with shared_main_name aliases."""

    def __init__(self) -> None:
        self._parent: dict[str, str] = {}

    def find(self, item: str) -> str:
        if item not in self._parent:
            self._parent[item] = item
        while self._parent[item] != item:
            self._parent[item] = self._parent[self._parent[item]]
            item = self._parent[item]
        return item

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            # Keep deterministic canonical representative (lexicographically smaller or first)
            self._parent[rb] = ra


def _build_name_resolver(cards_by_id: dict[str, dict[str, Any]]) -> _UnionFind:
    """Build equivalence classes for card names and shared_main_name aliases.

    Note: ``secondary_name`` aliases (``#นับว่าเป็น "..."``) are intentionally
    excluded so they do not share the 4-copy quota with the primary name.
    """
    uf = _UnionFind()
    for card in cards_by_id.values():
        name = card.get("name") or ""
        if not name:
            continue
        uf.find(name)
        for alias in card.get("aliases") or []:
            if alias.get("alias_type") == "shared_main_name":
                alias_name = alias.get("alias_name")
                if alias_name:
                    uf.union(alias_name, name)
    return uf


def _canonical_name(card: dict[str, Any], uf: _UnionFind) -> str:
    name = card.get("name") or card.get("card_id") or ""
    return uf.find(name)


def _is_fifty_copy_card(card: dict[str, Any]) -> bool:
    raw_text = card.get("raw_text") or ""
    return bool(_RE_FIFTY_COPY.search(raw_text))


def _multi_only_one_limit(card: dict[str, Any]) -> int | None:
    """Return max copies if card is a multi-copy Only#1 card, else None."""
    if not card.get("is_only_one"):
        return None
    raw_text = card.get("raw_text") or ""
    match = _RE_MULTI_ONLY_ONE_MAX.search(raw_text)
    if match:
        return int(match.group(1))
    return None


def _has_paired_only_one_text(card: dict[str, Any]) -> bool:
    raw_text = card.get("raw_text") or ""
    return bool(_RE_PAIRED_ONLY_ONE.search(raw_text))


def _aggregate_zone(
    entries: list[DeckCardInput],
    cards_by_id: dict[str, dict[str, Any]],
    zone_label: str,
    errors: list[ValidationIssue],
) -> dict[str, int]:
    """Validate entry quantities and existence, returning {card_id: total_qty}."""
    counts: dict[str, int] = defaultdict(int)
    for entry in entries:
        if entry.quantity <= 0:
            errors.append(
                ValidationIssue(
                    code="INVALID_QUANTITY",
                    severity="error",
                    message=(
                        f"Card {entry.card_id} in {zone_label} has invalid quantity "
                        f"{entry.quantity}; must be > 0."
                    ),
                    card_ids=[entry.card_id],
                )
            )
            continue
        if entry.card_id not in cards_by_id:
            errors.append(
                ValidationIssue(
                    code="UNKNOWN_CARD",
                    severity="error",
                    message=f"Unknown card_id '{entry.card_id}' in {zone_label}.",
                    card_ids=[entry.card_id],
                )
            )
            continue
        counts[entry.card_id] += entry.quantity
    return dict(counts)


def _validate_main_and_only_one(
    main_counts: dict[str, int],
    cards_by_id: dict[str, dict[str, Any]],
    uf: _UnionFind,
    errors: list[ValidationIssue],
) -> None:
    total_main = sum(main_counts.values())
    if total_main != 50:
        errors.append(
            ValidationIssue(
                code="MAIN_DECK_SIZE",
                severity="error",
                message=f"Main Deck must contain exactly 50 cards (got {total_main}).",
            )
        )

    only_one_by_canon: dict[str, int] = defaultdict(int)
    only_one_card_ids: dict[str, list[str]] = defaultdict(list)
    only_one_limits: dict[str, int | None] = {}
    only_one_paired: dict[str, bool] = {}

    for card_id, qty in main_counts.items():
        card = cards_by_id[card_id]
        card_type = card.get("card_type")
        if card_type in ("LIFE", "Token"):
            errors.append(
                ValidationIssue(
                    code="INVALID_CARD_TYPE_IN_MAIN",
                    severity="error",
                    message=(
                        f"Card {card_id} ({card.get('name')}) has type '{card_type}' "
                        "which is not allowed in Main Deck."
                    ),
                    card_ids=[card_id],
                )
            )
        if card.get("is_biased"):
            errors.append(
                ValidationIssue(
                    code="BIASED_CARD_FORBIDDEN",
                    severity="error",
                    message=(
                        f"Biased card {card_id} ({card.get('name')}) is forbidden in Main Deck."
                    ),
                    card_ids=[card_id],
                )
            )
        if card.get("is_only_one"):
            canon = _canonical_name(card, uf)
            only_one_by_canon[canon] += qty
            only_one_card_ids[canon].append(card_id)
            limit = _multi_only_one_limit(card)
            if limit is not None:
                only_one_limits[canon] = max(only_one_limits.get(canon, 0) or 0, limit)
            else:
                only_one_limits.setdefault(canon, None)
            only_one_paired[canon] = only_one_paired.get(canon, False) or _has_paired_only_one_text(card)

    # Check 50-copy single-card exception (Rulebook p.5)
    main_canons = {_canonical_name(cards_by_id[cid], uf) for cid in main_counts}
    is_fifty_copy_deck = (
        total_main == 50
        and len(main_canons) == 1
        and all(_is_fifty_copy_card(cards_by_id[cid]) for cid in main_counts)
    )

    total_only_one = sum(only_one_by_canon.values())
    if total_only_one == 0:
        if not is_fifty_copy_deck:
            errors.append(
                ValidationIssue(
                    code="MISSING_ONLY_ONE",
                    severity="error",
                    message="Main Deck must contain exactly 1 Only #1 card (found 0).",
                )
            )
        return

    if len(only_one_by_canon) > 1:
        has_paired = any(only_one_paired.values())
        if not has_paired or len(only_one_by_canon) > 2:
            all_ids = [cid for ids in only_one_card_ids.values() for cid in ids]
            errors.append(
                ValidationIssue(
                    code="MULTIPLE_ONLY_ONE",
                    severity="error",
                    message=(
                        f"Main Deck contains multiple distinct Only #1 cards "
                        f"({len(only_one_by_canon)})."
                    ),
                    card_ids=all_ids,
                )
            )

    for canon, qty in only_one_by_canon.items():
        multi_limit = only_one_limits.get(canon)
        max_allowed = multi_limit if multi_limit is not None else 1
        if qty > max_allowed:
            code = "ONLY_ONE_LIMIT_EXCEEDED" if multi_limit is not None else "MULTIPLE_ONLY_ONE"
            errors.append(
                ValidationIssue(
                    code=code,
                    severity="error",
                    message=(
                        f"Only #1 card '{cards_by_id[only_one_card_ids[canon][0]].get('name')}' "
                        f"in Main Deck has {qty} copies (max {max_allowed})."
                    ),
                    card_ids=only_one_card_ids[canon],
                )
            )


def _validate_life(
    life_counts: dict[str, int],
    cards_by_id: dict[str, dict[str, Any]],
    uf: _UnionFind,
    errors: list[ValidationIssue],
) -> None:
    total_life = sum(life_counts.values())
    if total_life != 5:
        errors.append(
            ValidationIssue(
                code="LIFE_DECK_SIZE",
                severity="error",
                message=f"LIFE Deck must contain exactly 5 cards (got {total_life}).",
            )
        )

    seen_canons: dict[str, list[str]] = defaultdict(list)
    for card_id, qty in life_counts.items():
        card = cards_by_id[card_id]
        if card.get("card_type") != "LIFE":
            errors.append(
                ValidationIssue(
                    code="INVALID_CARD_TYPE_IN_LIFE",
                    severity="error",
                    message=(
                        f"Card {card_id} ({card.get('name')}) has type '{card.get('card_type')}' "
                        "but LIFE Deck only accepts 'LIFE' cards."
                    ),
                    card_ids=[card_id],
                )
            )
        canon = _canonical_name(card, uf)
        seen_canons[canon].extend([card_id] * qty)

    for canon, cids in seen_canons.items():
        if len(cids) > 1:
            unique_ids = list(dict.fromkeys(cids))
            errors.append(
                ValidationIssue(
                    code="DUPLICATE_LIFE_NAME",
                    severity="error",
                    message=(
                        f"LIFE Deck must have 5 unique card names; duplicate found for "
                        f"'{cards_by_id[unique_ids[0]].get('name')}'."
                    ),
                    card_ids=unique_ids,
                )
            )


def _validate_side(
    side_counts: dict[str, int],
    deck_format: str,
    cards_by_id: dict[str, dict[str, Any]],
    uf: _UnionFind,
    errors: list[ValidationIssue],
) -> None:
    total_side = sum(side_counts.values())
    if deck_format == "BO1":
        if total_side > 0:
            errors.append(
                ValidationIssue(
                    code="SIDE_DECK_NOT_ALLOWED_IN_BO1",
                    severity="error",
                    message=f"Side Deck must be empty in BO1 format (got {total_side} cards).",
                    card_ids=list(side_counts.keys()),
                )
            )
        return

    # BO3 rules
    side_only_one_total = 0
    side_non_only_one_total = 0
    side_only_one_by_canon: dict[str, int] = defaultdict(int)
    side_only_one_ids: dict[str, list[str]] = defaultdict(list)
    side_only_one_limits: dict[str, int | None] = {}

    for card_id, qty in side_counts.items():
        card = cards_by_id[card_id]
        card_type = card.get("card_type")
        if card_type in ("LIFE", "Token"):
            errors.append(
                ValidationIssue(
                    code="INVALID_CARD_TYPE_IN_SIDE",
                    severity="error",
                    message=(
                        f"Card {card_id} ({card.get('name')}) has type '{card_type}' "
                        "which is not allowed in Side Deck."
                    ),
                    card_ids=[card_id],
                )
            )
        if card.get("is_biased"):
            errors.append(
                ValidationIssue(
                    code="BIASED_CARD_FORBIDDEN",
                    severity="error",
                    message=(
                        f"Biased card {card_id} ({card.get('name')}) is forbidden in Side Deck."
                    ),
                    card_ids=[card_id],
                )
            )
        if card.get("is_only_one"):
            side_only_one_total += qty
            canon = _canonical_name(card, uf)
            side_only_one_by_canon[canon] += qty
            side_only_one_ids[canon].append(card_id)
            limit = _multi_only_one_limit(card)
            if limit is not None:
                side_only_one_limits[canon] = max(side_only_one_limits.get(canon, 0) or 0, limit)
            else:
                side_only_one_limits.setdefault(canon, None)
        else:
            side_non_only_one_total += qty

    if total_side > 11:
        errors.append(
            ValidationIssue(
                code="SIDE_DECK_SIZE",
                severity="error",
                message=f"Side Deck in BO3 cannot exceed 11 cards (got {total_side}).",
            )
        )

    # Check non-Only#1 limit (max 10 normally, reduced if multi-copy Only#1 > 1 in Side)
    max_non_only_one = 10 if side_only_one_total <= 1 else max(0, 11 - side_only_one_total)
    if side_non_only_one_total > max_non_only_one:
        errors.append(
            ValidationIssue(
                code="SIDE_DECK_NON_ONLY_ONE_LIMIT",
                severity="error",
                message=(
                    f"Side Deck has {side_non_only_one_total} non-Only#1 cards "
                    f"(max {max_non_only_one})."
                ),
            )
        )

    if len(side_only_one_by_canon) > 1:
        all_ids = [cid for ids in side_only_one_ids.values() for cid in ids]
        errors.append(
            ValidationIssue(
                code="SIDE_DECK_ONLY_ONE_LIMIT",
                severity="error",
                message="Side Deck can contain at most 1 Only #1 card.",
                card_ids=all_ids,
            )
        )
    elif len(side_only_one_by_canon) == 1:
        canon, qty = next(iter(side_only_one_by_canon.items()))
        multi_limit = side_only_one_limits.get(canon)
        max_side_only_one = multi_limit if multi_limit is not None else 1
        if qty > max_side_only_one:
            errors.append(
                ValidationIssue(
                    code="SIDE_DECK_ONLY_ONE_LIMIT",
                    severity="error",
                    message=(
                        f"Side Deck has {qty} copies of Only #1 card "
                        f"'{cards_by_id[side_only_one_ids[canon][0]].get('name')}' "
                        f"(max {max_side_only_one})."
                    ),
                    card_ids=side_only_one_ids[canon],
                )
            )


def _validate_copy_quotas(
    combined_counts: dict[str, int],
    cards_by_id: dict[str, dict[str, Any]],
    uf: _UnionFind,
    errors: list[ValidationIssue],
) -> None:
    """Enforce max 4 copies per canonical name across Main + Side combined."""
    by_canon: dict[str, int] = defaultdict(int)
    ids_by_canon: dict[str, list[str]] = defaultdict(list)

    for card_id, qty in combined_counts.items():
        canon = _canonical_name(cards_by_id[card_id], uf)
        by_canon[canon] += qty
        ids_by_canon[canon].append(card_id)

    for canon, qty in by_canon.items():
        cids = ids_by_canon[canon]
        cards = [cards_by_id[cid] for cid in cids]

        if any(_is_fifty_copy_card(c) for c in cards):
            max_allowed = 50
        elif any(c.get("is_only_one") for c in cards):
            limits = [_multi_only_one_limit(c) for c in cards]
            numeric_limits = [lim for lim in limits if lim is not None]
            max_allowed = max(numeric_limits) if numeric_limits else 1
            if qty > max_allowed:
                errors.append(
                    ValidationIssue(
                        code="ONLY_ONE_LIMIT_EXCEEDED",
                        severity="error",
                        message=(
                            f"Only #1 card '{cards[0].get('name')}' has {qty} copies across "
                            f"Main + Side (max {max_allowed})."
                        ),
                        card_ids=cids,
                    )
                )
            continue
        else:
            max_allowed = 4

        if qty > max_allowed:
            errors.append(
                ValidationIssue(
                    code="MAX_COPIES_EXCEEDED",
                    severity="error",
                    message=(
                        f"Card '{cards[0].get('name')}' has {qty} copies across Main + Side "
                        f"(max {max_allowed})."
                    ),
                    card_ids=cids,
                )
            )


def _match_banlist_ref(
    ref: dict[str, Any],
    card_id: str,
    card: dict[str, Any],
    uf: _UnionFind,
) -> bool:
    """Match a banlist cardRef against a card by card_id or canonical name."""
    ref_id = ref.get("card_id")
    if ref_id and ref_id == card_id:
        return True
    ref_name = ref.get("card_name")
    if ref_name:
        if card.get("name") == ref_name:
            return True
        if uf.find(ref_name) == _canonical_name(card, uf):
            return True
    return False


def _card_satisfies_requirement(
    card: dict[str, Any],
    requirement: dict[str, Any],
) -> bool:
    """Evaluate a banlist deck_constraint requirement against a single card."""
    name = card.get("name") or ""
    raw_text = card.get("raw_text") or ""
    symbol = card.get("symbol") or ""
    alias_names = [a.get("alias_name") or "" for a in (card.get("aliases") or [])]

    if "name_or_text_contains" in requirement:
        needle = requirement["name_or_text_contains"]
        if needle in name or needle in raw_text:
            return True
        if any(needle in alias for alias in alias_names):
            return True
        return False

    if "symbol_in" in requirement:
        allowed_symbols = set(requirement["symbol_in"])
        return symbol in allowed_symbols

    if "symbol_or_text_contains_symbol" in requirement:
        target_sym = requirement["symbol_or_text_contains_symbol"]
        if symbol == target_sym:
            return True
        if f"[{target_sym}]" in raw_text or target_sym in raw_text:
            return True
        return False

    return True


def _validate_banlist(
    main_counts: dict[str, int],
    side_counts: dict[str, int],
    cards_by_id: dict[str, dict[str, Any]],
    uf: _UnionFind,
    banlist: dict[str, Any],
    errors: list[ValidationIssue],
) -> None:
    rules = banlist.get("rules_json") if isinstance(banlist.get("rules_json"), dict) else banlist
    applies_to_side = bool(rules.get("applies_to_side_deck", True))

    checked_counts: dict[str, int] = dict(main_counts)
    if applies_to_side:
        for cid, qty in side_counts.items():
            checked_counts[cid] = checked_counts.get(cid, 0) + qty

    # 1. banned (0), limited_1 (<=1), limited_2 (<=2)
    limit_tiers = [
        ("banned", 0, "BANLIST_BANNED"),
        ("limited_1", 1, "BANLIST_LIMITED_1"),
        ("limited_2", 2, "BANLIST_LIMITED_2"),
    ]
    for key, max_qty, code in limit_tiers:
        for ref in rules.get(key) or []:
            matched_ids: list[str] = []
            matched_total = 0
            for cid, qty in checked_counts.items():
                if _match_banlist_ref(ref, cid, cards_by_id[cid], uf):
                    matched_ids.append(cid)
                    matched_total += qty
            if matched_total > max_qty:
                errors.append(
                    ValidationIssue(
                        code=code,
                        severity="error",
                        message=(
                            f"Banlist violation ({key}): '{ref.get('card_name')}' has "
                            f"{matched_total} copies (max {max_qty})."
                        ),
                        card_ids=matched_ids,
                    )
                )

    # 2. choice_groups ("เลือกใส่")
    for group in rules.get("choice_groups") or []:
        options = group.get("options") or []
        present_options: list[tuple[str, list[str]]] = []
        for opt in options:
            opt_ids = [
                cid
                for cid in checked_counts
                if _match_banlist_ref(opt, cid, cards_by_id[cid], uf)
            ]
            if opt_ids:
                present_options.append((opt.get("card_name") or opt.get("card_id") or "", opt_ids))
        if len(present_options) >= 2:
            all_ids = [cid for _, cids in present_options for cid in cids]
            names = ", ".join(name for name, _ in present_options)
            errors.append(
                ValidationIssue(
                    code="BANLIST_CHOICE_GROUP_VIOLATION",
                    severity="error",
                    message=(
                        f"Banlist choice group '{group.get('group_id')}' violated: "
                        f"cannot play [{names}] together."
                    ),
                    card_ids=all_ids,
                )
            )

    # 3. deck_constraints ("เงื่อนไขพิเศษทั้งเด็ค")
    for constraint in rules.get("deck_constraints") or []:
        triggers = constraint.get("trigger_cards") or []
        triggered = any(
            _match_banlist_ref(trig, cid, cards_by_id[cid], uf)
            for trig in triggers
            for cid in checked_counts
        )
        if not triggered:
            continue

        scope = constraint.get("scope")
        requirement = constraint.get("requirement") or {}
        violating_ids: list[str] = []

        for cid in checked_counts:
            card = cards_by_id[cid]
            if scope == "all_avatars_in_deck" and card.get("card_type") != "Avatar":
                continue
            if not _card_satisfies_requirement(card, requirement):
                violating_ids.append(cid)

        if violating_ids:
            desc = constraint.get("description_th") or constraint.get("constraint_id")
            errors.append(
                ValidationIssue(
                    code="BANLIST_DECK_CONSTRAINT_VIOLATION",
                    severity="error",
                    message=f"Banlist deck constraint violated ({desc}): {violating_ids}",
                    card_ids=violating_ids,
                )
            )


def _compute_stats(
    main_counts: dict[str, int],
    life_counts: dict[str, int],
    side_counts: dict[str, int],
    cards_by_id: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    by_type: dict[str, int] = defaultdict(int)
    only_one_main = 0
    only_one_side = 0
    costs: list[int] = []

    for cid, qty in main_counts.items():
        card = cards_by_id[cid]
        ctype = card.get("card_type") or "Unknown"
        by_type[ctype] += qty
        if card.get("is_only_one"):
            only_one_main += qty
        if card.get("cost") is not None:
            costs.extend([int(card["cost"])] * qty)

    for cid, qty in side_counts.items():
        if cards_by_id[cid].get("is_only_one"):
            only_one_side += qty

    return {
        "main_count": sum(main_counts.values()),
        "life_count": sum(life_counts.values()),
        "side_count": sum(side_counts.values()),
        "only_one_main": only_one_main,
        "only_one_side": only_one_side,
        "main_by_type": dict(by_type),
        "avg_cost": round(sum(costs) / len(costs), 2) if costs else 0.0,
    }


def validate_deck(
    deck: DeckInput,
    cards_by_id: dict[str, dict[str, Any]],
    banlist: dict[str, Any] | None = None,
) -> ValidationResult:
    """Validate a deck against Rulebook v3.2, Floor Rules, and an optional banlist."""
    errors: list[ValidationIssue] = []
    warnings: list[ValidationIssue] = []

    main_counts = _aggregate_zone(deck.main, cards_by_id, "main", errors)
    life_counts = _aggregate_zone(deck.life, cards_by_id, "life", errors)
    side_counts = _aggregate_zone(deck.side, cards_by_id, "side", errors)

    uf = _build_name_resolver(cards_by_id)

    _validate_main_and_only_one(main_counts, cards_by_id, uf, errors)
    _validate_life(life_counts, cards_by_id, uf, errors)
    _validate_side(side_counts, deck.format, cards_by_id, uf, errors)

    combined_counts: dict[str, int] = dict(main_counts)
    for cid, qty in side_counts.items():
        combined_counts[cid] = combined_counts.get(cid, 0) + qty

    _validate_copy_quotas(combined_counts, cards_by_id, uf, errors)

    if banlist is not None:
        _validate_banlist(main_counts, side_counts, cards_by_id, uf, banlist, errors)

    stats = _compute_stats(main_counts, life_counts, side_counts, cards_by_id)
    return ValidationResult(
        is_valid=len(errors) == 0,
        errors=errors,
        warnings=warnings,
        stats=stats,
    )


def validate_deck_from_db(deck: DeckInput) -> ValidationResult:
    """Load referenced cards (with aliases) and banlist from PostgreSQL and validate."""
    from db.repository import get_banlist, get_card_by_id

    all_ids = {
        entry.card_id
        for zone in (deck.main, deck.life, deck.side)
        for entry in zone
    }
    cards_by_id: dict[str, dict[str, Any]] = {}
    for cid in all_ids:
        card = get_card_by_id(cid)
        if card is not None:
            cards_by_id[cid] = card

    banlist: dict[str, Any] | None = None
    banlist_missing = False
    if deck.banlist_version:
        banlist_row = get_banlist(deck.banlist_version)
        if banlist_row is None:
            banlist_missing = True
        else:
            banlist = banlist_row.get("rules_json") or banlist_row

    result = validate_deck(deck, cards_by_id, banlist=banlist)
    if banlist_missing:
        result.errors.append(
            ValidationIssue(
                code="BANLIST_NOT_FOUND",
                severity="error",
                message=f"Banlist version '{deck.banlist_version}' not found in database.",
            )
        )
        result.is_valid = False
    return result
