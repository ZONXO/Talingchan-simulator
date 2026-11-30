"""Load verified/mapped banlist JSON into PostgreSQL via db.repository."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from db.repository import get_banlist, get_card_by_id, upsert_banlist

DEFAULT_BANLIST_PATH = Path(__file__).resolve().parent.parent / "data" / "banlists" / "2569-12.json"


def _iter_card_refs(banlist: dict):
    for tier in ("banned", "limited_1", "limited_2"):
        for item in banlist.get(tier, []):
            yield tier, item
    for grp in banlist.get("choice_groups", []):
        for item in grp.get("options", []):
            yield f"choice_groups.{grp.get('group_id')}", item
    for con in banlist.get("deck_constraints", []):
        for item in con.get("trigger_cards", []):
            yield f"deck_constraints.{con.get('constraint_id')}", item


def load_banlist_to_db(banlist_path: Path = DEFAULT_BANLIST_PATH) -> dict:
    """Validate non-null card_ids against Postgres cards table and upsert banlist."""
    if not banlist_path.exists():
        raise FileNotFoundError(f"Banlist file not found: {banlist_path}")

    banlist = json.loads(banlist_path.read_text(encoding="utf-8"))

    verified_refs = 0
    unconfirmed_refs = 0
    for loc, item in _iter_card_refs(banlist):
        cid = item.get("card_id")
        if cid is None:
            unconfirmed_refs += 1
            continue
        row = get_card_by_id(cid)
        if row is None:
            raise ValueError(f"[{loc}] card_id {cid!r} not found in PostgreSQL cards table")
        if row["name"] != item.get("card_name"):
            raise ValueError(
                f"[{loc}] card_name mismatch for {cid}: JSON={item.get('card_name')!r}, DB={row['name']!r}"
            )
        verified_refs += 1

    version = upsert_banlist(banlist)
    stored = get_banlist(version)
    return {
        "version": version,
        "status": stored["status"] if stored else None,
        "verified_refs": verified_refs,
        "unconfirmed_refs": unconfirmed_refs,
        "counts": {
            "banned": len(banlist.get("banned", [])),
            "limited_1": len(banlist.get("limited_1", [])),
            "limited_2": len(banlist.get("limited_2", [])),
            "choice_groups": len(banlist.get("choice_groups", [])),
            "deck_constraints": len(banlist.get("deck_constraints", [])),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Load a banlist JSON file into PostgreSQL.")
    parser.add_argument("--path", type=Path, default=DEFAULT_BANLIST_PATH, help="Path to banlist JSON.")
    args = parser.parse_args()

    result = load_banlist_to_db(banlist_path=args.path)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
