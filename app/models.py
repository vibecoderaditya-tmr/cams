"""Pydantic schemas and strict field validators for player registration, teams, and admin operations."""

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

UID_PATTERN = re.compile(r"^[0-9]{6,15}$")
TEAM_CODE_PATTERN = re.compile(r"^[A-Z0-9]{4,16}$")
CONTROL_CHARS_PATTERN = re.compile(r"[\x00-\x1f\x7f]")
MAX_TEAM_CAPACITY = 4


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


def normalize_team_code(code: str) -> str:
    cleaned = CONTROL_CHARS_PATTERN.sub("", code).strip().upper()
    if not TEAM_CODE_PATTERN.fullmatch(cleaned):
        raise ValueError("Team code must be 4 to 16 alphanumeric characters.")
    return cleaned


class PlayerRegistrationRequest(BaseModel):
    """Payload submitted by a player on the registration page."""

    uid: str = Field(..., description="Free Fire numeric UID")
    game_name: str = Field(..., description="In-game display name")
    team_code: str = Field(..., description="Administrator-issued Team Code")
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

    @field_validator("team_code")
    @classmethod
    def validate_team_code(cls, value: str) -> str:
        return normalize_team_code(value)

    @field_validator("real_name")
    @classmethod
    def validate_real_name(cls, value: str) -> str:
        return _clean_optional_text(value, "Real name", 64)

    @field_validator("contact")
    @classmethod
    def validate_contact(cls, value: str) -> str:
        return _clean_optional_text(value, "Contact information", 64)


class PlayerSignInRequest(BaseModel):
    """Payload submitted by an already-registered player to sign in or switch teams."""

    uid: str = Field(..., description="Free Fire numeric UID")
    team_code: str = Field(..., description="Administrator-issued Team Code")

    @field_validator("uid")
    @classmethod
    def validate_uid(cls, value: str) -> str:
        return normalize_uid(value)

    @field_validator("team_code")
    @classmethod
    def validate_team_code(cls, value: str) -> str:
        return normalize_team_code(value)


class PlayerUpdateRequest(BaseModel):
    """Payload used by administrators to update a registered player."""

    game_name: str | None = None
    real_name: str | None = None
    contact: str | None = None
    status: Literal["registered", "checked_in", "disqualified"] | None = None

    @field_validator("game_name")
    @classmethod
    def validate_game_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _clean_text(value, "In-game name", 2, 32)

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

    uid: str | None = Field(default=None, description="Optional Free Fire numeric UID")
    active: bool = Field(default=True, description="Whether the link is currently active")

    @field_validator("uid")
    @classmethod
    def validate_uid(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return normalize_uid(value)


class PlayerRecord(BaseModel):
    """Stored and API-facing player record."""

    uid: str
    game_name: str
    team: str = ""
    team_code: str | None = None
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
    """Response returned to the player after successful registration or sign-in."""

    success: bool = True
    message: str
    uid: str
    game_name: str
    team: str = ""
    team_code: str | None = None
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
    unassigned_count: int = 0
    players: list[PlayerRecord]


# --- Team Schemas ---


class TeamCreateRequest(BaseModel):
    """Payload for administrator team creation."""

    team_name: str = Field(..., description="Display name for the team")

    @field_validator("team_name")
    @classmethod
    def validate_team_name(cls, value: str) -> str:
        return _clean_text(value, "Team name", 2, 32)


class TeamUpdateRequest(BaseModel):
    """Payload for updating team metadata."""

    team_name: str = Field(..., description="Updated team display name")

    @field_validator("team_name")
    @classmethod
    def validate_team_name(cls, value: str) -> str:
        return _clean_text(value, "Team name", 2, 32)


class TeamMemberAssignRequest(BaseModel):
    """Payload to assign an existing unassigned player to a team."""

    uid: str = Field(..., description="Registered player Free Fire UID")

    @field_validator("uid")
    @classmethod
    def validate_uid(cls, value: str) -> str:
        return normalize_uid(value)


class PlayerTeamReassignRequest(BaseModel):
    """Payload to move an existing player to another team."""

    team_code: str = Field(..., description="Destination Team Code")

    @field_validator("team_code")
    @classmethod
    def validate_team_code(cls, value: str) -> str:
        return normalize_team_code(value)


class TeamMemberSummary(BaseModel):
    """Admin-facing summary of a team member."""

    uid: str
    game_name: str
    status: str
    is_link_active: bool
    registered_at: int
    push_url: str
    view_url: str


class TeamSummary(BaseModel):
    """Admin-facing team summary with slot and live counts."""

    team_code: str
    team_name: str
    created_at: int
    created_by: str
    member_count: int
    max_capacity: int = MAX_TEAM_CAPACITY
    available_slots: int
    live_count: int
    offline_count: int
    member_uids: list[str]


class TeamDetailResponse(TeamSummary):
    """Admin-facing team detail including member records."""

    members: list[TeamMemberSummary]


class TeamsListResponse(BaseModel):
    """Admin-facing list of all teams."""

    total_teams: int
    teams: list[TeamSummary]


class PlayerTeamMemberView(BaseModel):
    """Safe teammate view returned to an authenticated player."""

    uid: str
    game_name: str
    is_self: bool
    is_active: bool


class PlayerTeamResponse(BaseModel):
    """Response for GET /api/player/team."""

    team_code: str
    team_name: str
    max_capacity: int = MAX_TEAM_CAPACITY
    members: list[PlayerTeamMemberView]


class PlayerCameraSlot(BaseModel):
    """One slot in the player's 2x2 camera dashboard."""

    slot_index: int
    is_empty: bool
    uid: str | None = None
    game_name: str | None = None
    is_self: bool = False
    is_active: bool = False
    feed_url: str | None = None


class PlayerTeamCamerasResponse(BaseModel):
    """Response for GET /api/player/team/cameras with authorized feed paths only."""

    team_code: str
    team_name: str
    self_uid: str
    slots: list[PlayerCameraSlot]
