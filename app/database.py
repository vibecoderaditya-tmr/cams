"""Database repositories for players, teams, and camera mappings (Firebase RTDB & in-memory)."""

from __future__ import annotations

import re
import secrets
import time
from copy import deepcopy
from threading import Lock
from typing import Any, Protocol

from firebase_admin import db as firebase_db

from app.config import Settings
from app.firebase_app import ensure_firebase_app
from app.models import (
    MAX_TEAM_CAPACITY,
    PlayerRecord,
    PlayerRegistrationRequest,
    PlayerUpdateRequest,
    TeamDetailResponse,
    TeamMemberSummary,
    TeamSummary,
)
from app.vdo import build_push_url, build_stream_id, build_view_url

ACTIVE_LINK_TTL_SECONDS = 30
_CODE_ALNUM_RE = re.compile(r"[^A-Z0-9]")
_CODE_SUFFIX_CHARS = "0123456789ABCDEFGHJKLMNPQRSTUVWXYZ"


class DuplicateUIDError(Exception):
    """Raised when a Free Fire UID is already registered."""


class PlayerNotFoundError(Exception):
    """Raised when a requested player record does not exist."""


class TeamNotFoundError(Exception):
    """Raised when a requested team code does not exist."""


class TeamFullError(Exception):
    """Raised when a team already has the maximum of 4 members."""


class PlayerAlreadyInTeamError(Exception):
    """Raised when attempting to assign an already-assigned player."""


class PlayerNotInTeamError(Exception):
    """Raised when a player is not assigned to the specified team."""


class RegistrationStore(Protocol):
    """Abstract interface for player, team, and camera persistence."""

    def register_player(self, payload: PlayerRegistrationRequest) -> PlayerRecord: ...

    def get_player_count(self) -> int: ...

    def get_player(self, uid: str) -> PlayerRecord: ...

    def list_players(self) -> list[PlayerRecord]: ...

    def update_player(
        self, uid: str, payload: PlayerUpdateRequest
    ) -> PlayerRecord: ...

    def record_heartbeat(self, uid: str, active: bool) -> bool: ...

    def delete_player(self, uid: str) -> None: ...

    def create_team(self, team_name: str, created_by: str) -> TeamSummary: ...

    def list_teams(self) -> list[TeamSummary]: ...

    def get_team_detail(self, code: str) -> TeamDetailResponse: ...

    def update_team(self, code: str, team_name: str) -> TeamSummary: ...

    def delete_team(self, code: str) -> None: ...

    def assign_player_to_team(self, code: str, uid: str) -> TeamDetailResponse: ...

    def remove_player_from_team(self, code: str, uid: str) -> TeamDetailResponse: ...

    def reassign_player_team(self, uid: str, destination_code: str) -> PlayerRecord: ...

    def sign_in_and_join_team(self, uid: str, team_code: str) -> PlayerRecord: ...

    def get_player_team_context(
        self, uid: str
    ) -> tuple[PlayerRecord, TeamSummary, list[PlayerRecord]]: ...

    def migrate_legacy_players(self) -> int: ...


def _is_link_active(raw: dict[str, Any], now: int | None = None) -> bool:
    if not raw.get("link_active"):
        return False
    last_seen = raw.get("last_seen")
    if last_seen is None:
        return False
    current_ts = int(time.time()) if now is None else now
    return (current_ts - int(last_seen)) <= ACTIVE_LINK_TTL_SECONDS


def _generate_candidate_team_code(team_name: str, attempt: int = 0) -> str:
    cleaned = _CODE_ALNUM_RE.sub("", team_name.upper())
    if cleaned.startswith("TEAM") and len(cleaned) > 4:
        cleaned = cleaned[4:]
    prefix = cleaned[:5] if len(cleaned) >= 2 else "TMR"
    if attempt == 0:
        suffix = "".join(secrets.choice("0123456789") for _ in range(3))
    else:
        suffix = "".join(secrets.choice(_CODE_SUFFIX_CHARS) for _ in range(4))
    return f"{prefix}{suffix}"


def _to_player_record(
    uid: str,
    raw: dict[str, Any],
    vdo_base_url: str,
    now: int | None = None,
) -> PlayerRecord:
    game_name = str(raw.get("game_name", ""))
    team = str(raw.get("team", ""))
    raw_code = raw.get("team_code")
    team_code = str(raw_code).strip().upper() if raw_code else None
    stream_id = str(raw.get("stream_id", uid))
    view_url = str(raw.get("view_url") or build_view_url(stream_id, vdo_base_url))
    push_url = str(raw.get("push_url") or build_push_url(stream_id, vdo_base_url))
    last_seen_raw = raw.get("last_seen")
    return PlayerRecord(
        uid=uid,
        game_name=game_name,
        team=team,
        team_code=team_code,
        real_name=str(raw.get("real_name", "")),
        contact=str(raw.get("contact", "")),
        stream_id=stream_id,
        view_url=view_url,
        push_url=push_url,
        status=str(raw.get("status", "registered")),
        registered_at=int(raw.get("registered_at", 0)),
        updated_at=int(raw["updated_at"]) if raw.get("updated_at") is not None else None,
        last_seen=int(last_seen_raw) if last_seen_raw is not None else None,
        is_link_active=_is_link_active(raw, now),
    )


def _build_new_player_dict(
    current: Any,
    payload: PlayerRegistrationRequest,
    team_name: str,
    vdo_base_url: str,
) -> dict[str, Any]:
    if isinstance(current, dict):
        raise DuplicateUIDError(f"UID {payload.uid} is already registered.")

    now = int(time.time())
    stream_id = build_stream_id(payload.uid)
    push_url = build_push_url(stream_id, vdo_base_url)
    view_url = build_view_url(stream_id, vdo_base_url)
    return {
        "game_name": payload.game_name,
        "team": team_name,
        "team_code": payload.team_code,
        "real_name": payload.real_name,
        "contact": payload.contact,
        "stream_id": stream_id,
        "push_url": push_url,
        "view_url": view_url,
        "status": "registered",
        "registered_at": now,
    }


def _apply_player_update(
    current: dict[str, Any] | None,
    uid: str,
    payload: PlayerUpdateRequest,
    vdo_base_url: str,
) -> dict[str, Any]:
    if not isinstance(current, dict):
        raise PlayerNotFoundError(f"Player {uid} was not found.")

    updated = dict(current)
    if payload.game_name is not None:
        updated["game_name"] = payload.game_name
    if payload.real_name is not None:
        updated["real_name"] = payload.real_name
    if payload.contact is not None:
        updated["contact"] = payload.contact
    if payload.status is not None:
        updated["status"] = payload.status

    stream_id = str(updated.get("stream_id", uid))
    updated["push_url"] = build_push_url(stream_id, vdo_base_url)
    updated["view_url"] = build_view_url(stream_id, vdo_base_url)
    updated["updated_at"] = int(time.time())
    return updated


def _extract_member_uids(team_raw: dict[str, Any]) -> list[str]:
    members = team_raw.get("members")
    if not isinstance(members, dict):
        return []
    return [str(uid) for uid, enabled in members.items() if enabled]


def _build_team_summary(
    code: str,
    team_raw: dict[str, Any],
    players_by_uid: dict[str, PlayerRecord],
) -> TeamSummary:
    member_uids = _extract_member_uids(team_raw)
    member_records = [players_by_uid[u] for u in member_uids if u in players_by_uid]
    live_count = sum(1 for m in member_records if m.is_link_active)
    member_count = len(member_uids)
    return TeamSummary(
        team_code=code,
        team_name=str(team_raw.get("team_name", "")),
        created_at=int(team_raw.get("created_at", 0)),
        created_by=str(team_raw.get("created_by", "")),
        member_count=member_count,
        max_capacity=MAX_TEAM_CAPACITY,
        available_slots=max(0, MAX_TEAM_CAPACITY - member_count),
        live_count=live_count,
        offline_count=max(0, member_count - live_count),
        member_uids=member_uids,
    )


def _build_team_detail(
    code: str,
    team_raw: dict[str, Any],
    players_by_uid: dict[str, PlayerRecord],
) -> TeamDetailResponse:
    summary = _build_team_summary(code, team_raw, players_by_uid)
    members: list[TeamMemberSummary] = []
    for uid in summary.member_uids:
        rec = players_by_uid.get(uid)
        if rec is None:
            continue
        members.append(
            TeamMemberSummary(
                uid=rec.uid,
                game_name=rec.game_name,
                status=rec.status,
                is_link_active=rec.is_link_active,
                registered_at=rec.registered_at,
                push_url=rec.push_url,
                view_url=rec.view_url,
            )
        )
    members.sort(key=lambda item: item.registered_at)
    return TeamDetailResponse(
        **summary.model_dump(),
        members=members,
    )


class _CodeCollisionError(Exception):
    """Internal signal to retry generating a unique team code."""


class FirebaseRegistrationStore:
    """Firebase Realtime Database persistence using atomic transactions & multi-location updates."""

    def __init__(self, settings: Settings) -> None:
        if not settings.firebase_database_url:
            raise RuntimeError(
                "FIREBASE_DATABASE_URL must be configured when USE_IN_MEMORY_DB is false."
            )
        self.settings = settings
        ensure_firebase_app(settings)

    def _root_ref(self) -> firebase_db.Reference:
        return firebase_db.reference("/")

    def _players_ref(self) -> firebase_db.Reference:
        return firebase_db.reference("players")

    def _player_ref(self, uid: str) -> firebase_db.Reference:
        return firebase_db.reference(f"players/{uid}")

    def _cam_ref(self, uid: str) -> firebase_db.Reference:
        return firebase_db.reference(f"cams/{uid}")

    def _teams_ref(self) -> firebase_db.Reference:
        return firebase_db.reference("teams")

    def _team_ref(self, code: str) -> firebase_db.Reference:
        return firebase_db.reference(f"teams/{code}")

    def _add_member_to_team_txn(self, code: str, uid: str) -> str:
        """Atomically add `uid` to `teams/{code}/members` enforcing capacity <= 4."""
        captured: dict[str, str] = {}

        def txn(current: Any) -> dict[str, Any]:
            if not isinstance(current, dict):
                raise TeamNotFoundError(f"Team code {code} does not exist.")
            members = dict(current.get("members") or {})
            if members.get(uid):
                raise PlayerAlreadyInTeamError(
                    f"Player {uid} is already assigned to team {code}."
                )
            if len(members) >= MAX_TEAM_CAPACITY:
                raise TeamFullError(
                    f"Team {code} is full (maximum {MAX_TEAM_CAPACITY} players)."
                )
            members[uid] = True
            updated = dict(current)
            updated["members"] = members
            captured["team_name"] = str(current.get("team_name", ""))
            return updated

        self._team_ref(code).transaction(txn)
        return captured["team_name"]

    def _remove_member_from_team_txn(self, code: str, uid: str) -> None:
        def txn(current: Any) -> Any:
            if not isinstance(current, dict):
                return current
            members = dict(current.get("members") or {})
            members.pop(uid, None)
            updated = dict(current)
            updated["members"] = members or None
            return updated

        self._team_ref(code).transaction(txn)

    def register_player(self, payload: PlayerRegistrationRequest) -> PlayerRecord:
        team_name = self._add_member_to_team_txn(payload.team_code, payload.uid)

        captured: dict[str, Any] = {}
        player_ref = self._player_ref(payload.uid)

        def player_txn(current: Any) -> dict[str, Any]:
            created = _build_new_player_dict(
                current, payload, team_name, self.settings.vdo_base_url
            )
            captured["record"] = created
            return created

        try:
            player_ref.transaction(player_txn)
        except Exception:
            self._remove_member_from_team_txn(payload.team_code, payload.uid)
            raise

        record = _to_player_record(
            payload.uid, captured["record"], self.settings.vdo_base_url
        )
        self._cam_ref(payload.uid).set(record.view_url)
        return record

    def get_player_count(self) -> int:
        data = self._players_ref().get(shallow=True)
        if isinstance(data, dict):
            return len(data)
        return 0

    def get_player(self, uid: str) -> PlayerRecord:
        raw = self._player_ref(uid).get()
        if not isinstance(raw, dict):
            raise PlayerNotFoundError(f"Player {uid} was not found.")
        return _to_player_record(uid, raw, self.settings.vdo_base_url)

    def list_players(self) -> list[PlayerRecord]:
        raw_players = self._players_ref().get()
        if not isinstance(raw_players, dict):
            return []
        now = int(time.time())
        records = [
            _to_player_record(str(uid), body, self.settings.vdo_base_url, now)
            for uid, body in raw_players.items()
            if isinstance(body, dict)
        ]
        records.sort(key=lambda item: item.registered_at)
        return records

    def update_player(self, uid: str, payload: PlayerUpdateRequest) -> PlayerRecord:
        ref = self._player_ref(uid)
        captured: dict[str, Any] = {}

        def txn(current: Any) -> dict[str, Any]:
            updated = _apply_player_update(
                current, uid, payload, self.settings.vdo_base_url
            )
            captured["record"] = updated
            return updated

        ref.transaction(txn)
        record = _to_player_record(uid, captured["record"], self.settings.vdo_base_url)
        self._cam_ref(uid).set(record.view_url)
        return record

    def record_heartbeat(self, uid: str, active: bool) -> bool:
        ref = self._player_ref(uid)
        if not isinstance(ref.get(), dict):
            raise PlayerNotFoundError(f"Player {uid} was not found.")
        now = int(time.time())
        ref.update({"link_active": active, "last_seen": now})
        return active

    def delete_player(self, uid: str) -> None:
        raw = self._player_ref(uid).get()
        if not isinstance(raw, dict):
            raise PlayerNotFoundError(f"Player {uid} was not found.")
        team_code = raw.get("team_code")
        updates: dict[str, Any] = {
            f"players/{uid}": None,
            f"cams/{uid}": None,
        }
        if team_code:
            updates[f"teams/{str(team_code).upper()}/members/{uid}"] = None
        self._root_ref().update(updates)

    def create_team(self, team_name: str, created_by: str) -> TeamSummary:
        now = int(time.time())
        for attempt in range(12):
            code = _generate_candidate_team_code(team_name, attempt)
            team_dict = {
                "team_name": team_name,
                "created_at": now,
                "created_by": created_by,
                "members": {},
            }

            def txn(current: Any, new_body: dict[str, Any] = team_dict) -> dict[str, Any]:
                if isinstance(current, dict):
                    raise _CodeCollisionError()
                return new_body

            try:
                self._team_ref(code).transaction(txn)
                return _build_team_summary(code, team_dict, {})
            except _CodeCollisionError:
                continue

        raise RuntimeError("Unable to generate a unique team code. Please try again.")

    def list_teams(self) -> list[TeamSummary]:
        raw_teams = self._teams_ref().get()
        if not isinstance(raw_teams, dict):
            return []
        players_by_uid = {p.uid: p for p in self.list_players()}
        summaries = [
            _build_team_summary(str(code).upper(), body, players_by_uid)
            for code, body in raw_teams.items()
            if isinstance(body, dict)
        ]
        summaries.sort(key=lambda item: item.created_at, reverse=True)
        return summaries

    def get_team_detail(self, code: str) -> TeamDetailResponse:
        raw_team = self._team_ref(code).get()
        if not isinstance(raw_team, dict):
            raise TeamNotFoundError(f"Team code {code} was not found.")
        member_uids = _extract_member_uids(raw_team)
        now = int(time.time())
        players_by_uid: dict[str, PlayerRecord] = {}
        for uid in member_uids:
            raw_player = self._player_ref(uid).get()
            if isinstance(raw_player, dict):
                players_by_uid[uid] = _to_player_record(
                    uid, raw_player, self.settings.vdo_base_url, now
                )
        return _build_team_detail(code, raw_team, players_by_uid)

    def update_team(self, code: str, team_name: str) -> TeamSummary:
        captured: dict[str, Any] = {}

        def txn(current: Any) -> dict[str, Any]:
            if not isinstance(current, dict):
                raise TeamNotFoundError(f"Team code {code} was not found.")
            updated = dict(current)
            updated["team_name"] = team_name
            captured["team"] = updated
            return updated

        self._team_ref(code).transaction(txn)
        member_uids = _extract_member_uids(captured["team"])
        if member_uids:
            now = int(time.time())
            updates: dict[str, Any] = {}
            for uid in member_uids:
                updates[f"players/{uid}/team"] = team_name
                updates[f"players/{uid}/updated_at"] = now
            self._root_ref().update(updates)

        players_by_uid = {p.uid: p for p in self.list_players()}
        return _build_team_summary(code, captured["team"], players_by_uid)

    def delete_team(self, code: str) -> None:
        raw_team = self._team_ref(code).get()
        if not isinstance(raw_team, dict):
            raise TeamNotFoundError(f"Team code {code} was not found.")

        affected_uids = set(_extract_member_uids(raw_team))
        raw_players = self._players_ref().get()
        if isinstance(raw_players, dict):
            for uid, body in raw_players.items():
                if isinstance(body, dict) and str(body.get("team_code") or "").upper() == code:
                    affected_uids.add(str(uid))

        now = int(time.time())
        updates: dict[str, Any] = {f"teams/{code}": None}
        for uid in affected_uids:
            updates[f"players/{uid}/team_code"] = None
            updates[f"players/{uid}/team"] = ""
            updates[f"players/{uid}/updated_at"] = now
        self._root_ref().update(updates)

    def assign_player_to_team(self, code: str, uid: str) -> TeamDetailResponse:
        player = self.get_player(uid)
        if player.team_code:
            raise PlayerAlreadyInTeamError(
                f"Player {uid} is already assigned to team {player.team_code}."
            )

        team_name = self._add_member_to_team_txn(code, uid)

        def player_txn(current: Any) -> dict[str, Any]:
            if not isinstance(current, dict):
                raise PlayerNotFoundError(f"Player {uid} was not found.")
            if current.get("team_code"):
                raise PlayerAlreadyInTeamError(
                    f"Player {uid} is already assigned to team {current.get('team_code')}."
                )
            updated = dict(current)
            updated["team_code"] = code
            updated["team"] = team_name
            updated["updated_at"] = int(time.time())
            return updated

        try:
            self._player_ref(uid).transaction(player_txn)
        except Exception:
            self._remove_member_from_team_txn(code, uid)
            raise

        return self.get_team_detail(code)

    def remove_player_from_team(self, code: str, uid: str) -> TeamDetailResponse:
        raw_team = self._team_ref(code).get()
        if not isinstance(raw_team, dict):
            raise TeamNotFoundError(f"Team code {code} was not found.")
        player = self.get_player(uid)
        members = raw_team.get("members") or {}
        if not members.get(uid) and player.team_code != code:
            raise PlayerNotInTeamError(f"Player {uid} is not a member of team {code}.")

        now = int(time.time())
        updates: dict[str, Any] = {
            f"teams/{code}/members/{uid}": None,
            f"players/{uid}/team_code": None,
            f"players/{uid}/team": "",
            f"players/{uid}/updated_at": now,
        }
        self._root_ref().update(updates)
        return self.get_team_detail(code)

    def reassign_player_team(self, uid: str, destination_code: str) -> PlayerRecord:
        player = self.get_player(uid)
        old_code = player.team_code
        if old_code == destination_code:
            raise PlayerAlreadyInTeamError(
                f"Player {uid} is already assigned to team {destination_code}."
            )

        dest_team_name = self._add_member_to_team_txn(destination_code, uid)

        now = int(time.time())
        updates: dict[str, Any] = {
            f"players/{uid}/team_code": destination_code,
            f"players/{uid}/team": dest_team_name,
            f"players/{uid}/updated_at": now,
        }
        if old_code:
            updates[f"teams/{old_code}/members/{uid}"] = None

        try:
            self._root_ref().update(updates)
        except Exception:
            self._remove_member_from_team_txn(destination_code, uid)
            raise

        return self.get_player(uid)

    def sign_in_and_join_team(self, uid: str, team_code: str) -> PlayerRecord:
        player = self.get_player(uid)
        if player.team_code == team_code:
            raw_team = self._team_ref(team_code).get()
            if not isinstance(raw_team, dict):
                raise TeamNotFoundError(f"Team code {team_code} does not exist.")
            members = raw_team.get("members") or {}
            if members.get(uid):
                return player
            # Ensure membership entry exists if player record referenced this team
            self._add_member_to_team_txn(team_code, uid)
            return self.get_player(uid)
        return self.reassign_player_team(uid, team_code)

    def get_player_team_context(
        self, uid: str
    ) -> tuple[PlayerRecord, TeamSummary, list[PlayerRecord]]:
        player = self.get_player(uid)
        if not player.team_code:
            raise PlayerNotInTeamError(
                "You are not currently assigned to any team. Please contact an administrator."
            )

        raw_team = self._team_ref(player.team_code).get()
        if not isinstance(raw_team, dict):
            raise PlayerNotInTeamError(
                "Your assigned team no longer exists. Please contact an administrator."
            )

        member_uids = _extract_member_uids(raw_team)
        if uid not in member_uids:
            raise PlayerNotInTeamError(
                "Team membership mismatch. Please contact an administrator."
            )

        now = int(time.time())
        members: list[PlayerRecord] = []
        players_by_uid: dict[str, PlayerRecord] = {}
        for m_uid in member_uids:
            raw_member = self._player_ref(m_uid).get()
            if isinstance(raw_member, dict):
                rec = _to_player_record(
                    m_uid, raw_member, self.settings.vdo_base_url, now
                )
                players_by_uid[m_uid] = rec
                members.append(rec)

        members.sort(key=lambda item: (0 if item.uid == uid else 1, item.registered_at))
        summary = _build_team_summary(player.team_code, raw_team, players_by_uid)
        return player, summary, members

    def migrate_legacy_players(self) -> int:
        raw_players = self._players_ref().get()
        if not isinstance(raw_players, dict):
            return 0
        updates: dict[str, Any] = {}
        migrated = 0
        for uid, body in raw_players.items():
            if not isinstance(body, dict):
                continue
            stream_id = str(body.get("stream_id") or uid)
            expected_push = build_push_url(stream_id, self.settings.vdo_base_url)
            expected_view = build_view_url(stream_id, self.settings.vdo_base_url)
            changed = False
            if body.get("push_url") != expected_push:
                updates[f"players/{uid}/push_url"] = expected_push
                changed = True
            if body.get("view_url") != expected_view:
                updates[f"players/{uid}/view_url"] = expected_view
                updates[f"cams/{uid}"] = expected_view
                changed = True
            if "team_code" not in body:
                updates[f"players/{uid}/team_code"] = None
                changed = True
            if changed:
                migrated += 1

        if updates:
            self._root_ref().update(updates)
        return migrated


class InMemoryRegistrationStore:
    """Thread-safe in-memory store for local development without Firebase and tests."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._players: dict[str, dict[str, Any]] = {}
        self._teams: dict[str, dict[str, Any]] = {}
        self._cams: dict[str, str] = {}
        self._lock = Lock()

    def get_cams(self) -> dict[str, str]:
        with self._lock:
            return dict(self._cams)

    def _players_map_unlocked(self, now: int) -> dict[str, PlayerRecord]:
        return {
            uid: _to_player_record(uid, deepcopy(body), self.settings.vdo_base_url, now)
            for uid, body in self._players.items()
        }

    def register_player(self, payload: PlayerRegistrationRequest) -> PlayerRecord:
        with self._lock:
            team = self._teams.get(payload.team_code)
            if team is None:
                raise TeamNotFoundError(f"Team code {payload.team_code} does not exist.")
            if payload.uid in self._players:
                raise DuplicateUIDError(f"UID {payload.uid} is already registered.")
            members = dict(team.get("members") or {})
            if len(members) >= MAX_TEAM_CAPACITY:
                raise TeamFullError(
                    f"Team {payload.team_code} is full (maximum {MAX_TEAM_CAPACITY} players)."
                )

            team_name = str(team.get("team_name", ""))
            created = _build_new_player_dict(
                None, payload, team_name, self.settings.vdo_base_url
            )
            members[payload.uid] = True
            team["members"] = members
            self._players[payload.uid] = created
            record = _to_player_record(
                payload.uid, deepcopy(created), self.settings.vdo_base_url
            )
            self._cams[payload.uid] = record.view_url
            return record

    def get_player_count(self) -> int:
        with self._lock:
            return len(self._players)

    def get_player(self, uid: str) -> PlayerRecord:
        with self._lock:
            raw = self._players.get(uid)
            if raw is None:
                raise PlayerNotFoundError(f"Player {uid} was not found.")
            return _to_player_record(uid, deepcopy(raw), self.settings.vdo_base_url)

    def list_players(self) -> list[PlayerRecord]:
        with self._lock:
            now = int(time.time())
            records = list(self._players_map_unlocked(now).values())
            records.sort(key=lambda item: item.registered_at)
            return records

    def update_player(self, uid: str, payload: PlayerUpdateRequest) -> PlayerRecord:
        with self._lock:
            updated = _apply_player_update(
                self._players.get(uid), uid, payload, self.settings.vdo_base_url
            )
            self._players[uid] = updated
            record = _to_player_record(
                uid, deepcopy(updated), self.settings.vdo_base_url
            )
            self._cams[uid] = record.view_url
            return record

    def record_heartbeat(self, uid: str, active: bool) -> bool:
        with self._lock:
            player = self._players.get(uid)
            if player is None:
                raise PlayerNotFoundError(f"Player {uid} was not found.")
            player["link_active"] = active
            player["last_seen"] = int(time.time())
            return active

    def delete_player(self, uid: str) -> None:
        with self._lock:
            raw = self._players.get(uid)
            if raw is None:
                raise PlayerNotFoundError(f"Player {uid} was not found.")
            team_code = raw.get("team_code")
            if team_code and str(team_code) in self._teams:
                members = dict(self._teams[str(team_code)].get("members") or {})
                members.pop(uid, None)
                self._teams[str(team_code)]["members"] = members
            del self._players[uid]
            self._cams.pop(uid, None)

    def create_team(self, team_name: str, created_by: str) -> TeamSummary:
        with self._lock:
            now = int(time.time())
            for attempt in range(12):
                code = _generate_candidate_team_code(team_name, attempt)
                if code in self._teams:
                    continue
                team_dict = {
                    "team_name": team_name,
                    "created_at": now,
                    "created_by": created_by,
                    "members": {},
                }
                self._teams[code] = team_dict
                return _build_team_summary(code, team_dict, {})
            raise RuntimeError("Unable to generate a unique team code.")

    def list_teams(self) -> list[TeamSummary]:
        with self._lock:
            now = int(time.time())
            players_by_uid = self._players_map_unlocked(now)
            summaries = [
                _build_team_summary(code, body, players_by_uid)
                for code, body in self._teams.items()
            ]
            summaries.sort(key=lambda item: item.created_at, reverse=True)
            return summaries

    def get_team_detail(self, code: str) -> TeamDetailResponse:
        with self._lock:
            team = self._teams.get(code)
            if team is None:
                raise TeamNotFoundError(f"Team code {code} was not found.")
            now = int(time.time())
            players_by_uid = self._players_map_unlocked(now)
            return _build_team_detail(code, team, players_by_uid)

    def update_team(self, code: str, team_name: str) -> TeamSummary:
        with self._lock:
            team = self._teams.get(code)
            if team is None:
                raise TeamNotFoundError(f"Team code {code} was not found.")
            team["team_name"] = team_name
            now = int(time.time())
            for uid in _extract_member_uids(team):
                if uid in self._players:
                    self._players[uid]["team"] = team_name
                    self._players[uid]["updated_at"] = now
            players_by_uid = self._players_map_unlocked(now)
            return _build_team_summary(code, team, players_by_uid)

    def delete_team(self, code: str) -> None:
        with self._lock:
            team = self._teams.get(code)
            if team is None:
                raise TeamNotFoundError(f"Team code {code} was not found.")
            now = int(time.time())
            for uid, p in self._players.items():
                if uid in (team.get("members") or {}) or p.get("team_code") == code:
                    p["team_code"] = None
                    p["team"] = ""
                    p["updated_at"] = now
            del self._teams[code]

    def assign_player_to_team(self, code: str, uid: str) -> TeamDetailResponse:
        with self._lock:
            team = self._teams.get(code)
            if team is None:
                raise TeamNotFoundError(f"Team code {code} was not found.")
            player = self._players.get(uid)
            if player is None:
                raise PlayerNotFoundError(f"Player {uid} was not found.")
            if player.get("team_code"):
                raise PlayerAlreadyInTeamError(
                    f"Player {uid} is already assigned to team {player['team_code']}."
                )
            members = dict(team.get("members") or {})
            if len(members) >= MAX_TEAM_CAPACITY:
                raise TeamFullError(
                    f"Team {code} is full (maximum {MAX_TEAM_CAPACITY} players)."
                )
            members[uid] = True
            team["members"] = members
            player["team_code"] = code
            player["team"] = str(team.get("team_name", ""))
            player["updated_at"] = int(time.time())
            now = int(time.time())
            return _build_team_detail(code, team, self._players_map_unlocked(now))

    def remove_player_from_team(self, code: str, uid: str) -> TeamDetailResponse:
        with self._lock:
            team = self._teams.get(code)
            if team is None:
                raise TeamNotFoundError(f"Team code {code} was not found.")
            player = self._players.get(uid)
            if player is None:
                raise PlayerNotFoundError(f"Player {uid} was not found.")
            members = dict(team.get("members") or {})
            if not members.get(uid) and player.get("team_code") != code:
                raise PlayerNotInTeamError(
                    f"Player {uid} is not a member of team {code}."
                )
            members.pop(uid, None)
            team["members"] = members
            player["team_code"] = None
            player["team"] = ""
            player["updated_at"] = int(time.time())
            now = int(time.time())
            return _build_team_detail(code, team, self._players_map_unlocked(now))

    def reassign_player_team(self, uid: str, destination_code: str) -> PlayerRecord:
        with self._lock:
            player = self._players.get(uid)
            if player is None:
                raise PlayerNotFoundError(f"Player {uid} was not found.")
            dest_team = self._teams.get(destination_code)
            if dest_team is None:
                raise TeamNotFoundError(
                    f"Team code {destination_code} was not found."
                )
            old_code = player.get("team_code")
            if old_code == destination_code:
                raise PlayerAlreadyInTeamError(
                    f"Player {uid} is already assigned to team {destination_code}."
                )
            dest_members = dict(dest_team.get("members") or {})
            if len(dest_members) >= MAX_TEAM_CAPACITY:
                raise TeamFullError(
                    f"Team {destination_code} is full (maximum {MAX_TEAM_CAPACITY} players)."
                )
            if old_code and str(old_code) in self._teams:
                old_members = dict(self._teams[str(old_code)].get("members") or {})
                old_members.pop(uid, None)
                self._teams[str(old_code)]["members"] = old_members
            dest_members[uid] = True
            dest_team["members"] = dest_members
            player["team_code"] = destination_code
            player["team"] = str(dest_team.get("team_name", ""))
            player["updated_at"] = int(time.time())
            return _to_player_record(
                uid, deepcopy(player), self.settings.vdo_base_url
            )

    def sign_in_and_join_team(self, uid: str, team_code: str) -> PlayerRecord:
        with self._lock:
            raw_player = self._players.get(uid)
            if raw_player is None:
                raise PlayerNotFoundError(f"Player {uid} was not found.")
            team = self._teams.get(team_code)
            if team is None:
                raise TeamNotFoundError(f"Team code {team_code} does not exist.")

            old_code = raw_player.get("team_code")
            if old_code == team_code:
                members = dict(team.get("members") or {})
                if not members.get(uid):
                    if len(members) >= MAX_TEAM_CAPACITY:
                        raise TeamFullError(
                            f"Team {team_code} is full (maximum {MAX_TEAM_CAPACITY} players)."
                        )
                    members[uid] = True
                    team["members"] = members
                return _to_player_record(
                    uid, deepcopy(raw_player), self.settings.vdo_base_url
                )

            dest_members = dict(team.get("members") or {})
            if len(dest_members) >= MAX_TEAM_CAPACITY:
                raise TeamFullError(
                    f"Team {team_code} is full (maximum {MAX_TEAM_CAPACITY} players)."
                )
            if old_code and str(old_code) in self._teams:
                old_members = dict(self._teams[str(old_code)].get("members") or {})
                old_members.pop(uid, None)
                self._teams[str(old_code)]["members"] = old_members
            dest_members[uid] = True
            team["members"] = dest_members
            raw_player["team_code"] = team_code
            raw_player["team"] = str(team.get("team_name", ""))
            raw_player["updated_at"] = int(time.time())
            return _to_player_record(
                uid, deepcopy(raw_player), self.settings.vdo_base_url
            )

    def get_player_team_context(
        self, uid: str
    ) -> tuple[PlayerRecord, TeamSummary, list[PlayerRecord]]:
        with self._lock:
            now = int(time.time())
            players_by_uid = self._players_map_unlocked(now)
            player = players_by_uid.get(uid)
            if player is None:
                raise PlayerNotFoundError(f"Player {uid} was not found.")
            if not player.team_code:
                raise PlayerNotInTeamError(
                    "You are not currently assigned to any team. Please contact an administrator."
                )
            team_raw = self._teams.get(player.team_code)
            if team_raw is None:
                raise PlayerNotInTeamError(
                    "Your assigned team no longer exists. Please contact an administrator."
                )
            member_uids = _extract_member_uids(team_raw)
            if uid not in member_uids:
                raise PlayerNotInTeamError(
                    "Team membership mismatch. Please contact an administrator."
                )
            members = [players_by_uid[m] for m in member_uids if m in players_by_uid]
            members.sort(key=lambda item: (0 if item.uid == uid else 1, item.registered_at))
            summary = _build_team_summary(player.team_code, team_raw, players_by_uid)
            return player, summary, members

    def migrate_legacy_players(self) -> int:
        with self._lock:
            migrated = 0
            for uid, body in self._players.items():
                stream_id = str(body.get("stream_id") or uid)
                expected_push = build_push_url(stream_id, self.settings.vdo_base_url)
                expected_view = build_view_url(stream_id, self.settings.vdo_base_url)
                changed = False
                if body.get("push_url") != expected_push:
                    body["push_url"] = expected_push
                    changed = True
                if body.get("view_url") != expected_view:
                    body["view_url"] = expected_view
                    self._cams[uid] = expected_view
                    changed = True
                if "team_code" not in body:
                    body["team_code"] = None
                    changed = True
                if changed:
                    migrated += 1
            return migrated
