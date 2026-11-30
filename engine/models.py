"""Pydantic v2 models for deck input and validation results."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class DeckCardInput(BaseModel):
    """A single card entry (ID and quantity) in a deck zone."""

    card_id: str
    quantity: int


class DeckInput(BaseModel):
    """Full deck list submitted for validation."""

    main: list[DeckCardInput]
    life: list[DeckCardInput]
    side: list[DeckCardInput] = Field(default_factory=list)
    format: Literal["BO1", "BO3"] = "BO1"
    banlist_version: str | None = "2569-12"


class ValidationIssue(BaseModel):
    """A single validation error or warning."""

    code: str
    severity: Literal["error", "warning"]
    message: str
    card_ids: list[str] = Field(default_factory=list)


class ValidationResult(BaseModel):
    """Outcome of validating a deck against BOT TCG rules and banlist."""

    is_valid: bool
    errors: list[ValidationIssue] = Field(default_factory=list)
    warnings: list[ValidationIssue] = Field(default_factory=list)
    stats: dict[str, Any] = Field(default_factory=dict)
