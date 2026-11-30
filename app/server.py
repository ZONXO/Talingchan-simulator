"""FastAPI server for Battle of Talingchan (BOT TCG) Deck Builder."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from db.connection import get_connection
from db.deck_repository import (
    create_deck,
    delete_deck,
    get_deck,
    list_decks,
    update_deck_cards,
)
from db.repository import get_card_by_id, list_banlists, search_cards
from engine.models import DeckCardInput, DeckInput
from engine.validator import validate_deck_from_db
from tools.deck_io import export_bottcg_deck_code, parse_bottcg_deck_code

STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(
    title="Battle of Talingchan Deck Builder",
    description="Local Deck Builder & BOT TCG Deck Code Web App",
    version="0.1.0",
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class ImportCodeRequest(BaseModel):
    code: str = Field(..., min_length=1)
    format: Literal["BO1", "BO3"] = "BO1"
    banlist_version: str | None = "2569-12"
    save: bool = False
    archetype: str | None = None


class ExportCodeRequest(BaseModel):
    deck_name: str = "Untitled Deck"
    main: list[DeckCardInput] = Field(default_factory=list)
    life: list[DeckCardInput] = Field(default_factory=list)
    side: list[DeckCardInput] = Field(default_factory=list)


class SaveDeckRequest(BaseModel):
    name: str = Field(..., min_length=1)
    archetype: str | None = None
    format: Literal["BO1", "BO3"] = "BO1"
    banlist_version: str | None = "2569-12"
    notes: str | None = None
    main: list[DeckCardInput] = Field(default_factory=list)
    life: list[DeckCardInput] = Field(default_factory=list)
    side: list[DeckCardInput] = Field(default_factory=list)


class UpdateDeckRequest(BaseModel):
    name: str | None = None
    archetype: str | None = None
    format: Literal["BO1", "BO3"] | None = None
    banlist_version: str | None = None
    notes: str | None = None
    main: list[DeckCardInput] | None = None
    life: list[DeckCardInput] | None = None
    side: list[DeckCardInput] | None = None


def _fetch_cards_map(card_ids: set[str]) -> dict[str, dict[str, Any]]:
    """Fetch full card metadata from Postgres keyed by card_id."""
    cards_by_id: dict[str, dict[str, Any]] = {}
    for cid in card_ids:
        card = get_card_by_id(cid)
        if card is not None:
            cards_by_id[cid] = card
    return cards_by_id


def _hydrate_zone(
    entries: list[DeckCardInput],
    cards_by_id: dict[str, dict[str, Any]],
    zone: str,
) -> list[dict[str, Any]]:
    """Combine DeckCardInput entries with full card metadata."""
    hydrated: list[dict[str, Any]] = []
    for entry in entries:
        card = cards_by_id.get(entry.card_id, {})
        hydrated.append(
            {
                "zone": zone,
                "card_id": entry.card_id,
                "quantity": entry.quantity,
                "name": card.get("name", entry.card_id),
                "card_type": card.get("card_type"),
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
                "set_code": card.get("set_code"),
                "rarity": card.get("rarity"),
                "image_url": card.get("image_url"),
            }
        )
    return hydrated


def _deck_input_from_db_deck(deck: dict[str, Any]) -> DeckInput:
    """Convert a get_deck() dict into a DeckInput for validation and export."""
    return DeckInput(
        main=[
            DeckCardInput(card_id=row["card_id"], quantity=int(row["quantity"]))
            for row in deck.get("main", [])
        ],
        life=[
            DeckCardInput(card_id=row["card_id"], quantity=int(row["quantity"]))
            for row in deck.get("life", [])
        ],
        side=[
            DeckCardInput(card_id=row["card_id"], quantity=int(row["quantity"]))
            for row in deck.get("side", [])
        ],
        format=deck.get("format") or "BO1",
        banlist_version=deck.get("banlist_version"),
    )


def _cards_map_from_db_deck(deck: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Extract card_id -> metadata mapping from hydrated DB deck rows."""
    cards_by_id: dict[str, dict[str, Any]] = {}
    for zone in ("main", "life", "side"):
        for row in deck.get(zone, []):
            cards_by_id[row["card_id"]] = row
    return cards_by_id


def _zone_payload_to_dicts(entries: list[DeckCardInput]) -> list[dict[str, Any]]:
    return [{"card_id": e.card_id, "quantity": e.quantity} for e in entries]


@app.get("/", include_in_schema=False)
def read_index() -> FileResponse:
    """Serve the Deck Builder SPA."""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/cards")
def api_search_cards(
    q: str = Query(default="", description="Search by card name"),
    card_type: str = Query(default=""),
    color: str = Query(default=""),
    symbol: str = Query(default=""),
    limit: int = Query(default=60, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """Search cards from PostgreSQL."""
    cards = search_cards(
        name=q.strip() or None,
        card_type=card_type.strip() or None,
        color=color.strip() or None,
        symbol=symbol.strip() or None,
        limit=limit,
        offset=offset,
    )
    return {"cards": cards, "count": len(cards), "limit": limit, "offset": offset}


@app.get("/api/banlists")
def api_list_banlists() -> dict[str, Any]:
    """Return available banlists from PostgreSQL."""
    banlists = list_banlists()
    return {"banlists": banlists}


@app.get("/api/decks")
def api_list_decks() -> dict[str, Any]:
    """List saved decks from PostgreSQL."""
    decks = list_decks()
    return {"decks": decks}


@app.get("/api/decks/{deck_id}")
def api_get_deck(deck_id: int) -> dict[str, Any]:
    """Return full hydrated deck, live validation, and bottcg deck code."""
    deck = get_deck(deck_id)
    if deck is None:
        raise HTTPException(
            status_code=404,
            detail=f"ไม่พบเด็ค ID {deck_id} (Deck not found)",
        )
    deck_input = _deck_input_from_db_deck(deck)
    validation = validate_deck_from_db(deck_input)
    cards_by_id = _cards_map_from_db_deck(deck)
    code = export_bottcg_deck_code(deck_input, cards_by_id, deck_name=deck["name"])
    return {
        "deck": deck,
        "validation": validation.model_dump(),
        "code": code,
    }


@app.post("/api/decks/import-code")
def api_import_deck_code(req: ImportCodeRequest) -> dict[str, Any]:
    """Parse a bottcg.com deck code, validate it, and optionally save to Postgres."""
    try:
        deck_name, deck_input = parse_bottcg_deck_code(
            req.code,
            format=req.format,
            banlist_version=req.banlist_version,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"ไม่สามารถอ่านรหัสเด็คได้: {exc} (Failed to parse deck code)",
        ) from exc

    resolved_name = (deck_name or "").strip() or "Untitled Deck"
    all_ids = {
        entry.card_id
        for zone in (deck_input.main, deck_input.life, deck_input.side)
        for entry in zone
    }
    cards_by_id = _fetch_cards_map(all_ids)
    validation = validate_deck_from_db(deck_input)
    exported_code = export_bottcg_deck_code(
        deck_input,
        cards_by_id,
        deck_name=resolved_name,
    )

    saved_deck_id: int | None = None
    if req.save:
        saved_deck_id = create_deck(
            name=resolved_name,
            archetype=req.archetype,
            format=deck_input.format,
            banlist_version=deck_input.banlist_version,
            main=_zone_payload_to_dicts(deck_input.main),
            life=_zone_payload_to_dicts(deck_input.life),
            side=_zone_payload_to_dicts(deck_input.side),
        )

    return {
        "deck_id": saved_deck_id,
        "name": resolved_name,
        "archetype": req.archetype,
        "format": deck_input.format,
        "banlist_version": deck_input.banlist_version,
        "main": _hydrate_zone(deck_input.main, cards_by_id, "main"),
        "life": _hydrate_zone(deck_input.life, cards_by_id, "life"),
        "side": _hydrate_zone(deck_input.side, cards_by_id, "side"),
        "validation": validation.model_dump(),
        "code": exported_code,
    }


@app.post("/api/decks/export-code")
def api_export_deck_code(req: ExportCodeRequest) -> dict[str, str]:
    """Export deck lists into exact bottcg.com deck code format."""
    deck_input = DeckInput(main=req.main, life=req.life, side=req.side)
    all_ids = {
        entry.card_id
        for zone in (deck_input.main, deck_input.life, deck_input.side)
        for entry in zone
    }
    cards_by_id = _fetch_cards_map(all_ids)
    code = export_bottcg_deck_code(
        deck_input,
        cards_by_id,
        deck_name=req.deck_name.strip() or "Untitled Deck",
    )
    return {"code": code}


@app.post("/api/decks/validate")
def api_validate_deck(deck_input: DeckInput) -> dict[str, Any]:
    """Validate a DeckInput and return ValidationResult plus hydrated card metadata."""
    validation = validate_deck_from_db(deck_input)
    all_ids = {
        entry.card_id
        for zone in (deck_input.main, deck_input.life, deck_input.side)
        for entry in zone
    }
    cards_by_id = _fetch_cards_map(all_ids)
    return {
        **validation.model_dump(),
        "cards": cards_by_id,
    }


@app.post("/api/decks")
def api_create_deck(req: SaveDeckRequest) -> dict[str, Any]:
    """Create and persist a new deck in PostgreSQL."""
    deck_id = create_deck(
        name=req.name.strip(),
        archetype=req.archetype,
        format=req.format,
        banlist_version=req.banlist_version,
        notes=req.notes,
        main=_zone_payload_to_dicts(req.main),
        life=_zone_payload_to_dicts(req.life),
        side=_zone_payload_to_dicts(req.side),
    )
    return api_get_deck(deck_id)


@app.put("/api/decks/{deck_id}")
def api_update_deck(deck_id: int, req: UpdateDeckRequest) -> dict[str, Any]:
    """Update deck metadata and/or cards in PostgreSQL."""
    existing = get_deck(deck_id)
    if existing is None:
        raise HTTPException(
            status_code=404,
            detail=f"ไม่พบเด็ค ID {deck_id} (Deck not found)",
        )

    if any(
        val is not None
        for val in (req.name, req.archetype, req.format, req.banlist_version, req.notes)
    ):
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE decks
                    SET
                        name = COALESCE(%s, name),
                        archetype = COALESCE(%s, archetype),
                        format = COALESCE(%s, format),
                        banlist_version = COALESCE(%s, banlist_version),
                        notes = COALESCE(%s, notes),
                        updated_at = NOW()
                    WHERE id = %s
                    """,
                    (
                        req.name.strip() if req.name is not None else None,
                        req.archetype,
                        req.format,
                        req.banlist_version,
                        req.notes,
                        deck_id,
                    ),
                )

    if req.main is not None or req.life is not None or req.side is not None:
        main_cards = (
            _zone_payload_to_dicts(req.main)
            if req.main is not None
            else existing["main"]
        )
        life_cards = (
            _zone_payload_to_dicts(req.life)
            if req.life is not None
            else existing["life"]
        )
        side_cards = (
            _zone_payload_to_dicts(req.side)
            if req.side is not None
            else existing["side"]
        )
        update_deck_cards(deck_id, main=main_cards, life=life_cards, side=side_cards)

    return api_get_deck(deck_id)


@app.delete("/api/decks/{deck_id}")
def api_delete_deck(deck_id: int) -> dict[str, Any]:
    """Delete a deck from PostgreSQL."""
    deleted = delete_deck(deck_id)
    if not deleted:
        raise HTTPException(
            status_code=404,
            detail=f"ไม่พบเด็ค ID {deck_id} (Deck not found)",
        )
    return {"deleted": True, "deck_id": deck_id}
