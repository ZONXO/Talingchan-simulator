"""Card database repository for Battle of Talingchan."""

from __future__ import annotations

from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from db.connection import get_connection

_UPSERT_CARD_SQL = """
INSERT INTO cards (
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
    raw_text,
    rule_text_hash,
    set_code,
    rarity,
    image_url,
    raw_json
)
VALUES (
    %(card_id)s,
    %(name)s,
    %(card_type)s,
    %(magic_subtype)s,
    %(color)s,
    %(cost)s,
    %(gem_value)s,
    %(gem_color)s,
    %(power)s,
    %(symbol)s,
    %(is_only_one)s,
    %(is_biased)s,
    %(is_collab)s,
    %(raw_text)s,
    %(rule_text_hash)s,
    %(set_code)s,
    %(rarity)s,
    %(image_url)s,
    %(raw_json)s
)
ON CONFLICT (card_id) DO UPDATE SET
    name = EXCLUDED.name,
    card_type = EXCLUDED.card_type,
    magic_subtype = EXCLUDED.magic_subtype,
    color = EXCLUDED.color,
    cost = EXCLUDED.cost,
    gem_value = EXCLUDED.gem_value,
    gem_color = EXCLUDED.gem_color,
    power = EXCLUDED.power,
    symbol = EXCLUDED.symbol,
    is_only_one = EXCLUDED.is_only_one,
    is_biased = EXCLUDED.is_biased,
    is_collab = EXCLUDED.is_collab,
    raw_text = EXCLUDED.raw_text,
    rule_text_hash = EXCLUDED.rule_text_hash,
    set_code = EXCLUDED.set_code,
    rarity = EXCLUDED.rarity,
    image_url = EXCLUDED.image_url,
    raw_json = EXCLUDED.raw_json,
    updated_at = NOW();
"""


def _normalize_card_params(card: dict[str, Any]) -> dict[str, Any]:
    """Build parameter dict for _UPSERT_CARD_SQL from a card dict."""
    raw_json = card.get("raw_json")
    return {
        "card_id": card["card_id"],
        "name": card["name"],
        "card_type": card["card_type"],
        "magic_subtype": card.get("magic_subtype"),
        "color": card.get("color"),
        "cost": card.get("cost"),
        "gem_value": card.get("gem_value"),
        "gem_color": card.get("gem_color"),
        "power": card.get("power"),
        "symbol": card.get("symbol"),
        "is_only_one": bool(card.get("is_only_one", False)),
        "is_biased": bool(card.get("is_biased", False)),
        "is_collab": bool(card.get("is_collab", False)),
        "raw_text": card.get("raw_text"),
        "rule_text_hash": card.get("rule_text_hash"),
        "set_code": card.get("set_code"),
        "rarity": card.get("rarity"),
        "image_url": card.get("image_url"),
        "raw_json": Jsonb(raw_json) if raw_json is not None else None,
    }


def upsert_cards(cards: list[dict[str, Any]]) -> int:
    """Upsert cards along with their aliases and keywords in a single transaction.

    Each item in ``cards`` must include ``card_id``, ``name``, and ``card_type``,
    and may include optional card columns plus ``aliases`` (list of
    ``{"alias_name": str, "alias_type": "secondary_name" | "shared_main_name"}``)
    and ``keywords`` (list of str).
    """
    if not cards:
        return 0

    with get_connection() as conn:
        with conn.cursor() as cur:
            for card in cards:
                params = _normalize_card_params(card)
                card_id = params["card_id"]
                cur.execute(_UPSERT_CARD_SQL, params)

                cur.execute("DELETE FROM card_aliases WHERE card_id = %s", (card_id,))
                aliases = card.get("aliases") or []
                if aliases:
                    cur.executemany(
                        """
                        INSERT INTO card_aliases (card_id, alias_name, alias_type)
                        VALUES (%s, %s, %s)
                        ON CONFLICT (card_id, alias_name, alias_type) DO NOTHING
                        """,
                        [
                            (card_id, alias["alias_name"], alias["alias_type"])
                            for alias in aliases
                        ],
                    )

                cur.execute("DELETE FROM card_keywords WHERE card_id = %s", (card_id,))
                keywords = card.get("keywords") or []
                if keywords:
                    cur.executemany(
                        """
                        INSERT INTO card_keywords (card_id, keyword)
                        VALUES (%s, %s)
                        ON CONFLICT (card_id, keyword) DO NOTHING
                        """,
                        [(card_id, kw) for kw in keywords],
                    )

    return len(cards)


def get_card_by_id(card_id: str) -> dict[str, Any] | None:
    """Fetch a single card by card_id, including its aliases and keywords."""
    with get_connection(row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM cards WHERE card_id = %s", (card_id,))
            card = cur.fetchone()
            if card is None:
                return None

            cur.execute(
                """
                SELECT alias_name, alias_type
                FROM card_aliases
                WHERE card_id = %s
                ORDER BY id
                """,
                (card_id,),
            )
            card["aliases"] = cur.fetchall()

            cur.execute(
                """
                SELECT keyword
                FROM card_keywords
                WHERE card_id = %s
                ORDER BY keyword
                """,
                (card_id,),
            )
            card["keywords"] = [row["keyword"] for row in cur.fetchall()]
            return card


def search_cards(
    *,
    name: str | None = None,
    card_type: str | None = None,
    color: str | None = None,
    symbol: str | None = None,
    set_code: str | None = None,
    keyword: str | None = None,
    is_only_one: bool | None = None,
    is_biased: bool | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """Search cards with optional filters and pagination."""
    clauses: list[str] = []
    params: list[Any] = []

    if name is not None:
        clauses.append("c.name ILIKE %s")
        params.append(f"%{name}%")
    if card_type is not None:
        clauses.append("c.card_type = %s")
        params.append(card_type)
    if color is not None:
        clauses.append("c.color = %s")
        params.append(color)
    if symbol is not None:
        clauses.append("c.symbol = %s")
        params.append(symbol)
    if set_code is not None:
        clauses.append("c.set_code = %s")
        params.append(set_code)
    if is_only_one is not None:
        clauses.append("c.is_only_one = %s")
        params.append(is_only_one)
    if is_biased is not None:
        clauses.append("c.is_biased = %s")
        params.append(is_biased)
    if keyword is not None:
        clauses.append(
            "EXISTS (SELECT 1 FROM card_keywords ck "
            "WHERE ck.card_id = c.card_id AND ck.keyword = %s)"
        )
        params.append(keyword)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"""
        SELECT c.*
        FROM cards c
        {where_sql}
        ORDER BY c.card_id
        LIMIT %s OFFSET %s
    """
    params.extend([limit, offset])

    with get_connection(row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()


def get_card_stats() -> dict[str, Any]:
    """Return aggregate card, alias, and keyword counts."""
    with get_connection(row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    COUNT(*) AS total_cards,
                    COUNT(*) FILTER (WHERE is_only_one) AS only_one_count,
                    COUNT(*) FILTER (WHERE is_biased) AS biased_count,
                    COUNT(*) FILTER (WHERE is_collab) AS collab_count
                FROM cards
                """
            )
            totals = cur.fetchone() or {}

            cur.execute(
                """
                SELECT card_type, COUNT(*) AS cnt
                FROM cards
                GROUP BY card_type
                ORDER BY card_type
                """
            )
            by_type = {row["card_type"]: row["cnt"] for row in cur.fetchall()}

            cur.execute(
                """
                SELECT COALESCE(set_code, '') AS set_code, COUNT(*) AS cnt
                FROM cards
                GROUP BY COALESCE(set_code, '')
                ORDER BY set_code
                """
            )
            by_set = {row["set_code"]: row["cnt"] for row in cur.fetchall()}

            cur.execute("SELECT COUNT(*) AS cnt FROM card_aliases")
            total_aliases = (cur.fetchone() or {}).get("cnt", 0)

            cur.execute("SELECT COUNT(*) AS cnt FROM card_keywords")
            total_keywords = (cur.fetchone() or {}).get("cnt", 0)

    return {
        "total_cards": totals.get("total_cards", 0),
        "only_one_count": totals.get("only_one_count", 0),
        "biased_count": totals.get("biased_count", 0),
        "collab_count": totals.get("collab_count", 0),
        "by_type": by_type,
        "by_set": by_set,
        "total_aliases": total_aliases,
        "total_keywords": total_keywords,
    }


_UPSERT_BANLIST_SQL = """
INSERT INTO banlists (
    version,
    effective_date_th,
    applies_to_side_deck,
    status,
    rules_json
)
VALUES (
    %(version)s,
    %(effective_date_th)s,
    %(applies_to_side_deck)s,
    %(status)s,
    %(rules_json)s
)
ON CONFLICT (version) DO UPDATE SET
    effective_date_th = EXCLUDED.effective_date_th,
    applies_to_side_deck = EXCLUDED.applies_to_side_deck,
    status = EXCLUDED.status,
    rules_json = EXCLUDED.rules_json;
"""


def upsert_banlist(banlist: dict[str, Any]) -> str:
    """Upsert a banlist record into the banlists table and return its version.

    Accepts either a full banlist JSON document (matching data/banlists/schema.json)
    or a dict with an explicit ``rules_json`` dict.
    """
    version = str(banlist["version"])
    rules_json = banlist.get("rules_json")
    if not isinstance(rules_json, dict):
        rules_json = banlist

    params = {
        "version": version,
        "effective_date_th": banlist["effective_date_th"],
        "applies_to_side_deck": bool(banlist.get("applies_to_side_deck", True)),
        "status": banlist.get("status", "template"),
        "rules_json": Jsonb(rules_json),
    }

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(_UPSERT_BANLIST_SQL, params)

    return version


def get_banlist(version: str) -> dict[str, Any] | None:
    """Fetch a single banlist by version, or None if not found."""
    with get_connection(row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT version, effective_date_th, applies_to_side_deck, status, rules_json, created_at
                FROM banlists
                WHERE version = %s
                """,
                (version,),
            )
            return cur.fetchone()


def list_banlists() -> list[dict[str, Any]]:
    """Return all stored banlists ordered by version descending."""
    with get_connection(row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT version, effective_date_th, applies_to_side_deck, status, rules_json, created_at
                FROM banlists
                ORDER BY version DESC
                """
            )
            return cur.fetchall()

