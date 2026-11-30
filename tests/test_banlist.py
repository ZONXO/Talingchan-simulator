"""Verification tests for December 2569 Banlist (data/banlists/2569-12.json) and DB persistence."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from db.connection import get_connection
from db.repository import get_banlist, get_card_by_id, list_banlists, upsert_banlist

BANLIST_PATH = Path("data/banlists/2569-12.json")
SCHEMA_PATH = Path("data/banlists/schema.json")
TEST_BANLIST_VERSION = "__TEST_VERIFIER_BANLIST__"


def _iter_card_refs(banlist: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    refs: list[tuple[str, dict[str, Any]]] = []
    for section in ("banned", "limited_1", "limited_2"):
        for idx, item in enumerate(banlist[section]):
            refs.append((f"{section}[{idx}]", item))
    for g_idx, group in enumerate(banlist["choice_groups"]):
        for o_idx, item in enumerate(group["options"]):
            refs.append((f"choice_groups[{g_idx}].options[{o_idx}]", item))
    for c_idx, constraint in enumerate(banlist["deck_constraints"]):
        for t_idx, item in enumerate(constraint["trigger_cards"]):
            refs.append((f"deck_constraints[{c_idx}].trigger_cards[{t_idx}]", item))
    return refs


@pytest.fixture()
def cleanup_test_banlist():
    def _delete() -> None:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM banlists WHERE version = %s",
                    (TEST_BANLIST_VERSION,),
                )

    _delete()
    yield
    _delete()


def test_banlist_conforms_to_schema() -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    data = json.loads(BANLIST_PATH.read_text(encoding="utf-8"))

    for req_field in schema["required"]:
        assert req_field in data, f"Missing required field: {req_field}"

    assert isinstance(data["version"], str) and data["version"] == "2569-12"
    assert isinstance(data["effective_date_th"], str) and data["effective_date_th"]
    assert isinstance(data["applies_to_side_deck"], bool) and data["applies_to_side_deck"] is True
    assert data.get("status") == "verified"

    for section in ("banned", "limited_1", "limited_2"):
        assert isinstance(data[section], list)
        for item in data[section]:
            assert isinstance(item["card_name"], str) and item["card_name"]
            assert item.get("card_id") is None or isinstance(item["card_id"], str)

    valid_rule_types = set(
        schema["properties"]["choice_groups"]["items"]["properties"]["rule_type"]["enum"]
    )
    for group in data["choice_groups"]:
        assert isinstance(group["group_id"], str) and group["group_id"]
        assert group["rule_type"] in valid_rule_types
        assert isinstance(group["options"], list) and len(group["options"]) >= 2
        for opt in group["options"]:
            assert isinstance(opt["card_name"], str) and opt["card_name"]

    valid_scopes = set(
        schema["properties"]["deck_constraints"]["items"]["properties"]["scope"]["enum"]
    )
    for constraint in data["deck_constraints"]:
        assert isinstance(constraint["constraint_id"], str) and constraint["constraint_id"]
        assert constraint["scope"] in valid_scopes
        assert isinstance(constraint["trigger_cards"], list) and constraint["trigger_cards"]
        assert isinstance(constraint["requirement"], dict) and constraint["requirement"]


def test_banlist_counts_and_no_exclusive_duplicates() -> None:
    data = json.loads(BANLIST_PATH.read_text(encoding="utf-8"))

    assert len(data["banned"]) == 5
    assert len(data["limited_1"]) == 12
    assert len(data["limited_2"]) == 20
    assert len(data["choice_groups"]) == 3
    assert len(data["deck_constraints"]) == 4

    seen_ids: dict[str, str] = {}
    for tier in ("banned", "limited_1", "limited_2"):
        for idx, item in enumerate(data[tier]):
            cid = item.get("card_id")
            if cid is None:
                continue
            assert cid not in seen_ids, (
                f"Duplicate card_id {cid} in {tier}[{idx}] (already in {seen_ids[cid]})"
            )
            seen_ids[cid] = f"{tier}[{idx}]"


def test_all_card_ids_present_and_match_postgres_cards() -> None:
    data = json.loads(BANLIST_PATH.read_text(encoding="utf-8"))

    for location, ref in _iter_card_refs(data):
        cid = ref.get("card_id")
        assert cid is not None and isinstance(cid, str) and cid.strip(), (
            f"{location}: expected verified non-null card_id, got {cid!r}"
        )
        card = get_card_by_id(cid)
        assert card is not None, f"{location}: card_id {cid!r} not found in Postgres cards"
        assert card["name"] == ref["card_name"], (
            f"{location}: card_name {ref['card_name']!r} != DB name {card['name']!r} for {cid}"
        )


def test_banlist_persisted_in_postgres_and_upsert_idempotent(
    cleanup_test_banlist: None,
) -> None:
    data = json.loads(BANLIST_PATH.read_text(encoding="utf-8"))

    stored = get_banlist("2569-12")
    assert stored is not None
    assert stored["version"] == "2569-12"
    assert stored["applies_to_side_deck"] is True
    assert stored["status"] == "verified"
    assert stored["rules_json"] == data

    all_versions = {row["version"] for row in list_banlists()}
    assert "2569-12" in all_versions

    # Idempotent upsert check with synthetic test version
    synthetic = {
        **data,
        "version": TEST_BANLIST_VERSION,
        "status": "template",
    }
    assert upsert_banlist(synthetic) == TEST_BANLIST_VERSION
    assert upsert_banlist({**synthetic, "status": "verified"}) == TEST_BANLIST_VERSION

    fetched = get_banlist(TEST_BANLIST_VERSION)
    assert fetched is not None
    assert fetched["status"] == "verified"

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FROM banlists WHERE version = %s",
                (TEST_BANLIST_VERSION,),
            )
            assert cur.fetchone()[0] == 1
