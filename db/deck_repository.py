"""Deck persistence repository for Battle of Talingchan (Phase 2)."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from psycopg.rows import dict_row

from db.connection import get_connection

ZoneCardsInput = dict[str, int] | list[dict[str, Any]] | None


def _normalize_zone_items(items: ZoneCardsInput) -> list[tuple[str, int]]:
    """Collapse dict or list-of-dicts zone input into [(card_id, total_qty), ...]."""
    if not items:
        return []

    counts: dict[str, int] = defaultdict(int)
    if isinstance(items, dict):
        for card_id, qty in items.items():
            counts[str(card_id)] += int(qty)
    else:
        for entry in items:
            counts[str(entry["card_id"])] += int(entry.get("quantity", 1))

    return [(cid, qty) for cid, qty in counts.items()]


def _insert_zone_cards(
    cur: Any,
    deck_id: int,
    zone: str,
    items: ZoneCardsInput,
) -> None:
    """Insert normalized cards for one deck zone."""
    rows = _normalize_zone_items(items)
    if not rows:
        return
    cur.executemany(
        """
        INSERT INTO deck_cards (deck_id, card_id, zone, quantity)
        VALUES (%s, %s, %s, %s)
        """,
        [(deck_id, card_id, zone, qty) for card_id, qty in rows],
    )


def create_deck(
    name: str,
    *,
    archetype: str | None = None,
    format: str = "BO1",
    banlist_version: str | None = None,
    notes: str | None = None,
    main: ZoneCardsInput = None,
    life: ZoneCardsInput = None,
    side: ZoneCardsInput = None,
) -> int:
    """Create a deck and optionally populate main/life/side cards in one transaction."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO decks (name, archetype, format, banlist_version, notes)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id
                """,
                (name, archetype, format, banlist_version, notes),
            )
            deck_id = int(cur.fetchone()[0])

            _insert_zone_cards(cur, deck_id, "main", main)
            _insert_zone_cards(cur, deck_id, "life", life)
            _insert_zone_cards(cur, deck_id, "side", side)

    return deck_id


def get_deck(deck_id: int) -> dict[str, Any] | None:
    """Fetch a deck by id with cards grouped by zone ('main', 'life', 'side')."""
    with get_connection(row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM decks WHERE id = %s", (deck_id,))
            deck = cur.fetchone()
            if deck is None:
                return None

            cur.execute(
                """
                SELECT
                    dc.zone,
                    dc.card_id,
                    dc.quantity,
                    c.name,
                    c.card_type,
                    c.magic_subtype,
                    c.color,
                    c.cost,
                    c.gem_value,
                    c.gem_color,
                    c.power,
                    c.symbol,
                    c.is_only_one,
                    c.is_biased,
                    c.is_collab,
                    c.set_code,
                    c.rarity,
                    c.image_url
                FROM deck_cards dc
                JOIN cards c ON c.card_id = dc.card_id
                WHERE dc.deck_id = %s
                ORDER BY dc.zone, dc.card_id
                """,
                (deck_id,),
            )
            rows = cur.fetchall()

    zones: dict[str, list[dict[str, Any]]] = {"main": [], "life": [], "side": []}
    counts = {"main": 0, "life": 0, "side": 0}
    for row in rows:
        zone = row["zone"]
        zones[zone].append(row)
        counts[zone] += int(row["quantity"])

    deck["main"] = zones["main"]
    deck["life"] = zones["life"]
    deck["side"] = zones["side"]
    deck["counts"] = counts
    return deck


def list_decks(
    *,
    archetype: str | None = None,
    format: str | None = None,
    banlist_version: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """List decks with optional filters and per-zone card counts."""
    clauses: list[str] = []
    params: list[Any] = []

    if archetype is not None:
        clauses.append("d.archetype = %s")
        params.append(archetype)
    if format is not None:
        clauses.append("d.format = %s")
        params.append(format)
    if banlist_version is not None:
        clauses.append("d.banlist_version = %s")
        params.append(banlist_version)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"""
        SELECT
            d.*,
            COALESCE(SUM(dc.quantity) FILTER (WHERE dc.zone = 'main'), 0)::INT AS main_count,
            COALESCE(SUM(dc.quantity) FILTER (WHERE dc.zone = 'life'), 0)::INT AS life_count,
            COALESCE(SUM(dc.quantity) FILTER (WHERE dc.zone = 'side'), 0)::INT AS side_count
        FROM decks d
        LEFT JOIN deck_cards dc ON dc.deck_id = d.id
        {where_sql}
        GROUP BY d.id
        ORDER BY d.id DESC
        LIMIT %s OFFSET %s
    """
    params.extend([limit, offset])

    with get_connection(row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()


def update_deck_cards(
    deck_id: int,
    main: ZoneCardsInput = None,
    life: ZoneCardsInput = None,
    side: ZoneCardsInput = None,
) -> None:
    """Replace all cards (main, life, side) for an existing deck in one transaction."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE decks SET updated_at = NOW() WHERE id = %s RETURNING id",
                (deck_id,),
            )
            if cur.fetchone() is None:
                raise ValueError(f"Deck {deck_id} does not exist.")

            cur.execute("DELETE FROM deck_cards WHERE deck_id = %s", (deck_id,))
            _insert_zone_cards(cur, deck_id, "main", main)
            _insert_zone_cards(cur, deck_id, "life", life)
            _insert_zone_cards(cur, deck_id, "side", side)


def delete_deck(deck_id: int) -> bool:
    """Delete a deck by id. Returns True if deleted, False if not found."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM decks WHERE id = %s", (deck_id,))
            return cur.rowcount > 0
