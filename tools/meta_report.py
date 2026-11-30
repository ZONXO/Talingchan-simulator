"""Meta analytics formatter and CLI for Battle of Talingchan."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from typing import Any

from db.tournament_repository import get_meta_summary


def _pct(ratio: float) -> str:
    return f"{ratio * 100:.1f}%"


def _format_curve(label: str, curve: dict[Any, float]) -> list[str]:
    if not curve:
        return [f"  {label}: (no data)"]
    items = sorted(curve.items(), key=lambda kv: int(kv[0]))
    lines: list[str] = []
    for key, avg_copies in items:
        bar_len = min(20, max(0, round(avg_copies)))
        bar = "#" * bar_len
        lines.append(f"  {label} {str(key):>2}: {avg_copies:5.2f} avg copies  {bar}")
    return lines


def format_meta_report(summary: dict[str, Any]) -> str:
    """Format a meta summary dict from db.tournament_repository.get_meta_summary."""
    filters = summary.get("filters") or {}
    banlist_version = filters.get("banlist_version") or "All"
    tournament_id = filters.get("tournament_id")
    tournament_label = str(tournament_id) if tournament_id is not None else "All"

    total_tournaments = int(summary.get("total_tournaments", 0))
    total_entries = int(summary.get("total_entries", 0))
    entries_with_deck = int(summary.get("entries_with_deck", 0))

    lines: list[str] = [
        "=== Battle of Talingchan Meta Report ===",
        f"Filters: banlist={banlist_version} | tournament_id={tournament_label}",
        (
            f"Overview: {total_tournaments} tournament(s) | "
            f"{total_entries} entries ({entries_with_deck} with decklists)"
        ),
        "",
        "--- Archetype Distribution & Top-Cut Share ---",
    ]

    archetypes = summary.get("archetypes") or []
    if not archetypes:
        lines.append("  (no archetype data)")
    else:
        total_top_cut = sum(int(a.get("top_cut_count", 0)) for a in archetypes)
        lines.append(
            f"  {'Archetype':<26} {'Count':>5} {'Share':>7} {'TopCut':>7} {'TC Share':>9} {'AvgWins':>8}"
        )
        lines.append("  " + "-" * 67)
        for row in archetypes:
            name = str(row.get("archetype") or "Unknown")[:26]
            count = int(row.get("count", 0))
            share = float(row.get("share", 0.0))
            top_cut = int(row.get("top_cut_count", 0))
            tc_share = (top_cut / total_top_cut) if total_top_cut else 0.0
            avg_wins = float(row.get("avg_wins", 0.0))
            lines.append(
                f"  {name:<26} {count:>5} {_pct(share):>7} {top_cut:>7} "
                f"{_pct(tc_share):>9} {avg_wins:>8.2f}"
            )

    lines.extend(["", "--- Top Card Inclusion Rates ---"])
    top_cards = summary.get("top_cards") or []
    if not top_cards:
        lines.append("  (no card inclusion data)")
    else:
        lines.append(
            f"  {'Card ID':<14} {'Name':<28} {'Type':<10} {'Decks':>5} {'Incl%':>7} {'Avg':>6} {'Total':>6}"
        )
        lines.append("  " + "-" * 82)
        for card in top_cards:
            card_id = str(card.get("card_id") or "")[:14]
            name = str(card.get("name") or "")[:28]
            card_type = str(card.get("card_type") or "")[:10]
            entry_count = int(card.get("entry_count", 0))
            inclusion_rate = float(card.get("inclusion_rate", 0.0))
            avg_copies = float(card.get("avg_copies", 0.0))
            total_copies = int(card.get("total_copies", 0))
            lines.append(
                f"  {card_id:<14} {name:<28} {card_type:<10} {entry_count:>5} "
                f"{_pct(inclusion_rate):>7} {avg_copies:>6.2f} {total_copies:>6}"
            )

    average_cost = float(summary.get("average_cost", 0.0))
    average_gem = float(summary.get("average_gem_value", 0.0))
    cost_curve = summary.get("cost_curve") or {}
    gem_curve = summary.get("gem_curve") or {}

    lines.extend(
        [
            "",
            "--- Main Deck Cost & GEM Curve ---",
            f"Average Cost: {average_cost:.2f}",
            *_format_curve("Cost", cost_curve),
            f"Average GEM Value: {average_gem:.2f}",
            *_format_curve("GEM ", gem_curve),
        ]
    )

    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m tools.meta_report",
        description="Print Battle of Talingchan tournament meta summary.",
    )
    parser.add_argument(
        "--banlist",
        dest="banlist_version",
        default=None,
        help="Filter by banlist version (e.g. 2569-12).",
    )
    parser.add_argument(
        "--tournament-id",
        type=int,
        default=None,
        help="Filter by a specific tournament ID.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print raw JSON summary instead of formatted text.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    summary = get_meta_summary(
        banlist_version=args.banlist_version,
        tournament_id=args.tournament_id,
    )
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(format_meta_report(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
