"""FastAPI Web App integration tests using TestClient against live PostgreSQL."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.server import app
from db.connection import get_connection

TEST_DECK_PREFIX = "__TEST_WEB_DECK__"
DRAGON_DECK_PATH = Path("data/decks/dragon_crazy_bottcg.txt")


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture()
def cleanup_web_decks():
    def _cleanup() -> None:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM decks WHERE name LIKE %s",
                    (f"{TEST_DECK_PREFIX}%",),
                )

    _cleanup()
    yield
    _cleanup()


def test_static_and_index_routes(client: TestClient) -> None:
    res_root = client.get("/")
    assert res_root.status_code == 200
    assert "text/html" in res_root.headers["content-type"]
    assert "Battle of Talingchan" in res_root.text

    res_css = client.get("/static/styles.css")
    assert res_css.status_code == 200

    res_js = client.get("/static/app.js")
    assert res_js.status_code == 200


def test_cards_and_banlists_endpoints(client: TestClient) -> None:
    res_cards = client.get("/api/cards", params={"q": "พระนารายณ์", "card_type": "Avatar", "limit": 10})
    assert res_cards.status_code == 200
    body = res_cards.json()
    assert body["count"] >= 1
    assert any("พระนารายณ์" in c["name"] for c in body["cards"])

    res_banlists = client.get("/api/banlists")
    assert res_banlists.status_code == 200
    versions = {b["version"] for b in res_banlists.json()["banlists"]}
    assert "2569-12" in versions


def test_import_export_and_validate_code_endpoints(client: TestClient) -> None:
    dragon_code = DRAGON_DECK_PATH.read_text(encoding="utf-8")

    res_import = client.post(
        "/api/decks/import-code",
        json={
            "code": dragon_code,
            "format": "BO1",
            "banlist_version": "2569-12",
            "save": False,
        },
    )
    assert res_import.status_code == 200
    data = res_import.json()
    assert data["deck_id"] is None
    assert data["name"] == "มังกรบ้า"
    assert data["validation"]["is_valid"] is True
    assert sum(item["quantity"] for item in data["main"]) == 50
    assert sum(item["quantity"] for item in data["life"]) == 5
    assert data["code"].strip() == dragon_code.strip()

    # Invalid card token should return 400
    res_bad = client.post(
        "/api/decks/import-code",
        json={"code": "# Bad\n\n# Main Deck\n1x NONEXISTENT-999-C"},
    )
    assert res_bad.status_code == 400

    # Export code endpoint
    res_export = client.post(
        "/api/decks/export-code",
        json={
            "deck_name": "มังกรบ้า",
            "main": [{"card_id": item["card_id"], "quantity": item["quantity"]} for item in data["main"]],
            "life": [{"card_id": item["card_id"], "quantity": item["quantity"]} for item in data["life"]],
            "side": [],
        },
    )
    assert res_export.status_code == 200
    assert res_export.json()["code"].strip() == dragon_code.strip()

    # Validate endpoint
    res_validate = client.post(
        "/api/decks/validate",
        json={
            "main": [{"card_id": item["card_id"], "quantity": item["quantity"]} for item in data["main"]],
            "life": [{"card_id": item["card_id"], "quantity": item["quantity"]} for item in data["life"]],
            "side": [],
            "format": "BO1",
            "banlist_version": "2569-12",
        },
    )
    assert res_validate.status_code == 200
    val_body = res_validate.json()
    assert val_body["is_valid"] is True
    assert "cards" in val_body and "BT12-013-SCR" in val_body["cards"]


def test_deck_crud_endpoints(client: TestClient, cleanup_web_decks: None) -> None:
    dragon_code = DRAGON_DECK_PATH.read_text(encoding="utf-8")
    imported = client.post(
        "/api/decks/import-code",
        json={"code": dragon_code, "format": "BO1", "banlist_version": "2569-12", "save": False},
    ).json()

    main_payload = [{"card_id": item["card_id"], "quantity": item["quantity"]} for item in imported["main"]]
    life_payload = [{"card_id": item["card_id"], "quantity": item["quantity"]} for item in imported["life"]]

    # Create
    res_create = client.post(
        "/api/decks",
        json={
            "name": f"{TEST_DECK_PREFIX}Dragon",
            "archetype": "มังกร",
            "format": "BO1",
            "banlist_version": "2569-12",
            "main": main_payload,
            "life": life_payload,
            "side": [],
        },
    )
    assert res_create.status_code == 200
    deck_id = res_create.json()["deck"]["id"]
    assert res_create.json()["validation"]["is_valid"] is True

    # List
    res_list = client.get("/api/decks")
    assert res_list.status_code == 200
    assert any(d["id"] == deck_id for d in res_list.json()["decks"])

    # Get
    res_get = client.get(f"/api/decks/{deck_id}")
    assert res_get.status_code == 200
    assert res_get.json()["deck"]["name"] == f"{TEST_DECK_PREFIX}Dragon"
    assert "# Main Deck" in res_get.json()["code"]

    # Update
    res_put = client.put(
        f"/api/decks/{deck_id}",
        json={
            "name": f"{TEST_DECK_PREFIX}DragonUpdated",
            "archetype": "มังกรไฟ",
            "format": "BO3",
            "banlist_version": "2569-12",
            "main": main_payload,
            "life": life_payload,
            "side": [{"card_id": "CC02-050", "quantity": 1}],
        },
    )
    assert res_put.status_code == 200
    assert res_put.json()["deck"]["name"] == f"{TEST_DECK_PREFIX}DragonUpdated"
    assert res_put.json()["deck"]["format"] == "BO3"

    # Delete
    res_del = client.delete(f"/api/decks/{deck_id}")
    assert res_del.status_code == 200
    assert res_del.json() == {"deleted": True, "deck_id": deck_id}

    # 404 after delete
    assert client.get(f"/api/decks/{deck_id}").status_code == 404
