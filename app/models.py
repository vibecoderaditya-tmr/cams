"""Pydantic schemas and strict field validators for player registration and admin operations."""

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

UID_PATTERN = re.compile(r"^[0-9]{6,15}$")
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


class PlayerRegistrationRequest(BaseModel):
    """Payload submitted by a player on the registration page."""

    uid: str = Field(..., description="Free Fire numeric UID")
    game_name: str = Field(..., description="In-game display name")
    team: str = Field(..., description="Team name")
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

    @field_validator("real_name")
    @classmethod
    def validate_real_name(cls, value: str) -> str:
        return _clean_optional_text(value, "Real name", 64)

    @field_validator("contact")
    @classmethod
    def validate_contact(cls, value: str) -> str:
        return _clean_optional_text(value, "Contact information", 64)


class PlayerSignInRequest(BaseModel):
    """Payload submitted by an already-registered player to reopen their camera."""

    uid: str = Field(..., description="Free Fire numeric UID")

    @field_validator("uid")
    @classmethod
    def validate_uid(cls, value: str) -> str:
        return normalize_uid(value)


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


class PlayerHeartbeatRequest(BaseModel):
    """Heartbeat sent by the embedded camera stage to track active links."""

    uid: str = Field(..., description="Free Fire numeric UID")
    active: bool = Field(default=True, description="Whether the link is currently active")

    @field_validator("uid")
    @classmethod
    def validate_uid(cls, value: str) -> str:
        return normalize_uid(value)


class PlayerRecord(BaseModel):
    """Stored and API-facing player record."""

    uid: str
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
    last_seen: int | None = None
    is_link_active: bool = False


class RegistrationResponse(BaseModel):
    """Response returned to the player after successful registration."""

    success: bool = True
    message: str
    uid: str
    game_name: str
    team: str
    stream_id: str
    push_url: str
    view_url: str
    status: str
    registered_at: int


class RegistrationCountResponse(BaseModel):
    """Public non-PII registered player count."""

    registered_count: int


class PlayersListResponse(BaseModel):
    """Admin response containing all registered players."""

    registered_count: int
    active_links_count: int
    players: list[PlayerRecord]
