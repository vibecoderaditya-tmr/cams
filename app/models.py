"""Pydantic schemas and strict field validators for player registration and admin operations."""

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

UID_PATTERN = re.compile(r"^[0-9]{6,15}$")
TOURNAMENT_ID_PATTERN = re.compile(r"^[A-Z0-9_-]{3,32}$")
CONTROL_CHARS_PATTERN = re.compile(r"[\x00-\x1f\x7f]")


def _clean_text(value: str, field_label: str, min_len: int, max_len: int) -> str:
    cleaned = CONTROL_CHARS_PATTERN.sub("", value).strip()
    if len(cleaned) < min_len or len(cleaned) > max_len:
        raise ValueError(
            f"{field_label} must be between {min_len} and {max_len} characters."
        )
    return cleaned


def _clean_optional_text(value: str | None, field_label: str, max_len: int) -> str:
    if value is None:
        return ""
    cleaned = CONTROL_CHARS_PATTERN.sub("", value).strip()
    if len(cleaned) > max_len:
        raise ValueError(f"{field_label} must be at most {max_len} characters.")
    return cleaned


def normalize_uid(uid: str) -> str:
    cleaned = uid.strip()
    if not UID_PATTERN.fullmatch(cleaned):
        raise ValueError("Free Fire UID must be 6 to 15 numeric digits.")
    return cleaned


def normalize_tournament_id(tournament_id: str) -> str:
    cleaned = tournament_id.strip().upper()
    if not TOURNAMENT_ID_PATTERN.fullmatch(cleaned):
        raise ValueError(
            "Tournament ID must be 3 to 32 characters (letters, numbers, '-' or '_')."
        )
    return cleaned


class PlayerRegistrationRequest(BaseModel):
    """Payload submitted by a player on the registration page."""

    uid: str = Field(..., description="Free Fire numeric UID")
    game_name: str = Field(..., description="In-game display name")
    team: str = Field(..., description="Team name")
    tournament_id: str = Field(..., description="Tournament identifier")
    real_name: str = Field(default="", description="Optional real name")
    contact: str = Field(default="", description="Optional contact details")

    @field_validator("uid")
    @classmethod
    def validate_uid(cls, value: str) -> str:
        return normalize_uid(value)

    @field_validator("game_name")
    @classmethod
    def validate_game_name(cls, value: str) -> str:
        return _clean_text(value, "In-game name", 2, 32)

    @field_validator("team")
    @classmethod
    def validate_team(cls, value: str) -> str:
        return _clean_text(value, "Team name", 2, 32)

    @field_validator("tournament_id")
    @classmethod
    def validate_tournament_id(cls, value: str) -> str:
        return normalize_tournament_id(value)

    @field_validator("real_name")
    @classmethod
    def validate_real_name(cls, value: str) -> str:
        return _clean_optional_text(value, "Real name", 64)

    @field_validator("contact")
    @classmethod
    def validate_contact(cls, value: str) -> str:
        return _clean_optional_text(value, "Contact information", 64)


class PlayerUpdateRequest(BaseModel):
    """Payload used by administrators to update a registered player."""

    game_name: str | None = None
    team: str | None = None
    real_name: str | None = None
    contact: str | None = None
    status: Literal["registered", "checked_in", "disqualified"] | None = None

    @field_validator("game_name")
    @classmethod
    def validate_game_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _clean_text(value, "In-game name", 2, 32)

    @field_validator("team")
    @classmethod
    def validate_team(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _clean_text(value, "Team name", 2, 32)

    @field_validator("real_name")
    @classmethod
    def validate_real_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _clean_optional_text(value, "Real name", 64)

    @field_validator("contact")
    @classmethod
    def validate_contact(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _clean_optional_text(value, "Contact information", 64)


class PlayerRecord(BaseModel):
    """Stored and API-facing player record."""

    uid: str
    tournament_id: str
    game_name: str
    team: str
    real_name: str = ""
    contact: str = ""
    stream_id: str
    view_url: str
    push_url: str
    status: str = "registered"
    registered_at: int
    updated_at: int | None = None


class RegistrationResponse(BaseModel):
    """Response returned to the player after successful registration."""

    success: bool = True
    message: str
    uid: str
    tournament_id: str
    game_name: str
    team: str
    stream_id: str
    push_url: str
    view_url: str
    status: str
    registered_at: int
    slots_remaining: int


class TournamentStatusResponse(BaseModel):
    """Public non-PII slot availability summary for a tournament."""

    tournament_id: str
    registered_count: int
    max_players: int
    slots_available: int
    is_full: bool


class TournamentPlayersResponse(BaseModel):
    """Admin response containing all players in a tournament."""

    tournament_id: str
    registered_count: int
    max_players: int
    slots_available: int
    players: list[PlayerRecord]
