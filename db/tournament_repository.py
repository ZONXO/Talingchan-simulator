"""Tournament archive & meta analytics repository for Battle of Talingchan (Phase 2)."""

from __future__ import annotations

from datetime import date
from typing import Any

from psycopg.rows import dict_row

from db.connection import get_connection


def create_tournament(
    name: str,
    event_date: date | str,
    tier: int,
    format: str,
    *,
    banlist_version: str | None = None,
    player_count: int | None = None,
    location: str | None = None,
) -> int:
    """Create a tournament record and return its id."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO tournaments (
                    name, event_date, tier, format, banlist_version, player_count, location
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (name, event_date, tier, format, banlist_version, player_count, location),
            )
            return int(cur.fetchone()[0])


def get_tournament(tournament_id: int) -> dict[str, Any] | None:
    """Fetch a tournament with its entries and matches, or None if not found."""
    with get_connection(row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM tournaments WHERE id = %s", (tournament_id,))
            tournament = cur.fetchone()
            if tournament is None:
                return None

            cur.execute(
                """
                SELECT
                    te.*,
                    d.name AS deck_name,
                    d.archetype AS deck_archetype
                FROM tournament_entries te
                LEFT JOIN decks d ON d.id = te.deck_id
                WHERE te.tournament_id = %s
                ORDER BY te.placement NULLS LAST, te.wins DESC, te.id
                """,
                (tournament_id,),
            )
            tournament["entries"] = cur.fetchall()

            cur.execute(
                """
                SELECT *
                FROM matches
                WHERE tournament_id = %s
                ORDER BY round_number, id
                """,
                (tournament_id,),
            )
            tournament["matches"] = cur.fetchall()

    return tournament


def list_tournaments(
    *,
    tier: int | None = None,
    format: str | None = None,
    banlist_version: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """List tournaments with optional filters and entry counts."""
    clauses: list[str] = []
    params: list[Any] = []

    if tier is not None:
        clauses.append("t.tier = %s")
        params.append(tier)
    if format is not None:
        clauses.append("t.format = %s")
        params.append(format)
    if banlist_version is not None:
        clauses.append("t.banlist_version = %s")
        params.append(banlist_version)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"""
        SELECT
            t.*,
            COUNT(te.id)::INT AS entry_count
        FROM tournaments t
        LEFT JOIN tournament_entries te ON te.tournament_id = t.id
        {where_sql}
        GROUP BY t.id
        ORDER BY t.event_date DESC, t.id DESC
        LIMIT %s OFFSET %s
    """
    params.extend([limit, offset])

    with get_connection(row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()


def add_tournament_entry(
    tournament_id: int,
    player_name: str,
    *,
    deck_id: int | None = None,
    placement: int | None = None,
    wins: int = 0,
    losses: int = 0,
) -> int:
    """Add a player/deck entry to a tournament and return its entry id."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO tournament_entries (
                    tournament_id, deck_id, player_name, placement, wins, losses
                )
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (tournament_id, deck_id, player_name, placement, wins, losses),
            )
            return int(cur.fetchone()[0])


def record_match(
    tournament_id: int,
    entry_a_id: int,
    entry_b_id: int,
    round_number: int,
    *,
    winner_entry_id: int | None = None,
    score_a: int | None = None,
    score_b: int | None = None,
) -> int:
    """Record a match result in a tournament and return its match id."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO matches (
                    tournament_id, entry_a_id, entry_b_id, winner_entry_id,
                    round_number, score_a, score_b
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    tournament_id,
                    entry_a_id,
                    entry_b_id,
                    winner_entry_id,
                    round_number,
                    score_a,
                    score_b,
                ),
            )
            return int(cur.fetchone()[0])


def get_meta_summary(
    banlist_version: str | None = None,
    tournament_id: int | None = None,
) -> dict[str, Any]:
    """Compute archetype breakdown, top-cut counts, card inclusion rates, and cost/GEM curves."""
    clauses: list[str] = []
    params: list[Any] = []
    if banlist_version is not None:
        clauses.append("t.banlist_version = %s")
        params.append(banlist_version)
    if tournament_id is not None:
        clauses.append("t.id = %s")
        params.append(tournament_id)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    with get_connection(row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT
                    COUNT(DISTINCT t.id)::INT AS total_tournaments,
                    COUNT(te.id)::INT AS total_entries,
                    COUNT(te.id) FILTER (WHERE te.deck_id IS NOT NULL)::INT AS entries_with_deck
                FROM tournaments t
                LEFT JOIN tournament_entries te ON te.tournament_id = t.id
                {where_sql}
                """,
                params,
            )
            totals = cur.fetchone() or {}
            total_entries = int(totals.get("total_entries", 0))
            entries_with_deck = int(totals.get("entries_with_deck", 0))

            cur.execute(
                f"""
                SELECT
                    COALESCE(NULLIF(TRIM(d.archetype), ''), 'Unknown') AS archetype,
                    COUNT(te.id)::INT AS count,
                    COUNT(te.id) FILTER (
                        WHERE te.placement IS NOT NULL AND te.placement <= 8
                    )::INT AS top_cut_count,
                    COALESCE(AVG(te.wins), 0)::FLOAT AS avg_wins
                FROM tournaments t
                JOIN tournament_entries te ON te.tournament_id = t.id
                LEFT JOIN decks d ON d.id = te.deck_id
                {where_sql}
                GROUP BY COALESCE(NULLIF(TRIM(d.archetype), ''), 'Unknown')
                ORDER BY count DESC, top_cut_count DESC, archetype ASC
                """,
                params,
            )
            archetypes = [
                {
                    "archetype": row["archetype"],
                    "count": row["count"],
                    "share": round(row["count"] / total_entries, 4) if total_entries else 0.0,
                    "top_cut_count": row["top_cut_count"],
                    "avg_wins": round(float(row["avg_wins"]), 2),
                }
                for row in cur.fetchall()
            ]

            cur.execute(
                f"""
                SELECT
                    dc.card_id,
                    c.name,
                    c.card_type,
                    COUNT(DISTINCT te.id)::INT AS entry_count,
                    SUM(dc.quantity)::INT AS total_copies
                FROM tournaments t
                JOIN tournament_entries te ON te.tournament_id = t.id
                JOIN deck_cards dc ON dc.deck_id = te.deck_id
                JOIN cards c ON c.card_id = dc.card_id
                {where_sql}
                GROUP BY dc.card_id, c.name, c.card_type
                ORDER BY entry_count DESC, total_copies DESC, dc.card_id ASC
                LIMIT 30
                """,
                params,
            )
            top_cards = [
                {
                    "card_id": row["card_id"],
                    "name": row["name"],
                    "card_type": row["card_type"],
                    "entry_count": row["entry_count"],
                    "inclusion_rate": (
                        round(row["entry_count"] / entries_with_deck, 4)
                        if entries_with_deck
                        else 0.0
                    ),
                    "total_copies": row["total_copies"],
                    "avg_copies": round(row["total_copies"] / row["entry_count"], 2),
                }
                for row in cur.fetchall()
            ]

            main_where = (
                f"{where_sql} AND dc.zone = 'main'"
                if where_sql
                else "WHERE dc.zone = 'main'"
            )

            cur.execute(
                f"""
                SELECT
                    c.cost,
                    SUM(dc.quantity)::INT AS total_copies
                FROM tournaments t
                JOIN tournament_entries te ON te.tournament_id = t.id
                JOIN deck_cards dc ON dc.deck_id = te.deck_id
                JOIN cards c ON c.card_id = dc.card_id
                {main_where} AND c.cost IS NOT NULL
                GROUP BY c.cost
                ORDER BY c.cost ASC
                """,
                params,
            )
            cost_rows = cur.fetchall()
            cost_curve: dict[int, float] = {}
            total_cost_sum = 0
            total_cost_cards = 0
            for row in cost_rows:
                cost_val = int(row["cost"])
                copies = int(row["total_copies"])
                cost_curve[cost_val] = (
                    round(copies / entries_with_deck, 2) if entries_with_deck else 0.0
                )
                total_cost_sum += cost_val * copies
                total_cost_cards += copies
            average_cost = (
                round(total_cost_sum / total_cost_cards, 2) if total_cost_cards else 0.0
            )

            cur.execute(
                f"""
                SELECT
                    c.gem_value,
                    SUM(dc.quantity)::INT AS total_copies
                FROM tournaments t
                JOIN tournament_entries te ON te.tournament_id = t.id
                JOIN deck_cards dc ON dc.deck_id = te.deck_id
                JOIN cards c ON c.card_id = dc.card_id
                {main_where} AND c.gem_value IS NOT NULL
                GROUP BY c.gem_value
                ORDER BY c.gem_value ASC
                """,
                params,
            )
            gem_rows = cur.fetchall()
            gem_curve: dict[int, float] = {}
            total_gem_sum = 0
            total_gem_cards = 0
            for row in gem_rows:
                gem_val = int(row["gem_value"])
                copies = int(row["total_copies"])
                gem_curve[gem_val] = (
                    round(copies / entries_with_deck, 2) if entries_with_deck else 0.0
                )
                total_gem_sum += gem_val * copies
                total_gem_cards += copies
            average_gem_value = (
                round(total_gem_sum / total_gem_cards, 2) if total_gem_cards else 0.0
            )

    return {
        "filters": {
            "banlist_version": banlist_version,
            "tournament_id": tournament_id,
        },
        "total_tournaments": int(totals.get("total_tournaments", 0)),
        "total_entries": total_entries,
        "entries_with_deck": entries_with_deck,
        "archetypes": archetypes,
        "top_cards": top_cards,
        "cost_curve": cost_curve,
        "average_cost": average_cost,
        "gem_curve": gem_curve,
        "average_gem_value": average_gem_value,
    }
