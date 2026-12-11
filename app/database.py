"""Database repositories for player registrations (Firebase RTDB & in-memory test store)."""

from __future__ import annotations

import time
from copy import deepcopy
from threading import Lock
from typing import Any, Protocol

from firebase_admin import db as firebase_db

from app.config import Settings
from app.firebase_app import ensure_firebase_app
from app.models import PlayerRecord, PlayerRegistrationRequest, PlayerUpdateRequest
from app.vdo import build_push_url, build_stream_id, build_view_url

ACTIVE_LINK_TTL_SECONDS = 30


class DuplicateUIDError(Exception):
    """Raised when a Free Fire UID is already registered."""


class PlayerNotFoundError(Exception):
    """Raised when a requested player record does not exist."""


class RegistrationStore(Protocol):
    """Abstract interface for player persistence."""

    def register_player(self, payload: PlayerRegistrationRequest) -> PlayerRecord: ...

    def get_player_count(self) -> int: ...

    def get_player(self, uid: str) -> PlayerRecord: ...

    def list_players(self) -> list[PlayerRecord]: ...

    def update_player(
        self, uid: str, payload: PlayerUpdateRequest
    ) -> PlayerRecord: ...

    def record_heartbeat(self, uid: str, active: bool) -> bool: ...

    def delete_player(self, uid: str) -> None: ...


def _is_link_active(raw: dict[str, Any], now: int | None = None) -> bool:
    if not raw.get("link_active"):
        return False
    last_seen = raw.get("last_seen")
    if last_seen is None:
        return False
    current_ts = int(time.time()) if now is None else now
    return (current_ts - int(last_seen)) <= ACTIVE_LINK_TTL_SECONDS


def _to_player_record(
    uid: str,
    raw: dict[str, Any],
    vdo_base_url: str,
    now: int | None = None,
) -> PlayerRecord:
    game_name = str(raw.get("game_name", ""))
    team = str(raw.get("team", ""))
    stream_id = str(raw.get("stream_id", uid))
    view_url = str(
        raw.get("view_url") or build_view_url(stream_id, vdo_base_url)
    )
    push_url = build_push_url(stream_id, vdo_base_url)
    last_seen_raw = raw.get("last_seen")
    return PlayerRecord(
        uid=uid,
        game_name=game_name,
        team=team,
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
    vdo_base_url: str,
) -> dict[str, Any]:
    if isinstance(current, dict):
        raise DuplicateUIDError(f"UID {payload.uid} is already registered.")

    now = int(time.time())
    stream_id = build_stream_id(payload.uid)
    view_url = build_view_url(stream_id, vdo_base_url)
    return {
        "game_name": payload.game_name,
        "team": payload.team,
        "real_name": payload.real_name,
        "contact": payload.contact,
        "stream_id": stream_id,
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
    if payload.team is not None:
        updated["team"] = payload.team
    if payload.real_name is not None:
        updated["real_name"] = payload.real_name
    if payload.contact is not None:
        updated["contact"] = payload.contact
    if payload.status is not None:
        updated["status"] = payload.status

    stream_id = str(updated.get("stream_id", uid))
    updated["view_url"] = build_view_url(stream_id, vdo_base_url)
    updated["updated_at"] = int(time.time())
    return updated


class FirebaseRegistrationStore:
    """Firebase Realtime Database persistence using atomic per-UID transactions."""

    def __init__(self, settings: Settings) -> None:
        if not settings.firebase_database_url:
            raise RuntimeError(
                "FIREBASE_DATABASE_URL must be configured when USE_IN_MEMORY_DB is false."
            )
        self.settings = settings
        ensure_firebase_app(settings)

    def _players_ref(self) -> firebase_db.Reference:
        return firebase_db.reference("players")

    def _player_ref(self, uid: str) -> firebase_db.Reference:
        return firebase_db.reference(f"players/{uid}")

    def _cam_ref(self, uid: str) -> firebase_db.Reference:
        return firebase_db.reference(f"cams/{uid}")

    def register_player(self, payload: PlayerRegistrationRequest) -> PlayerRecord:
        captured: dict[str, Any] = {}
        ref = self._player_ref(payload.uid)

        def txn(current: Any) -> dict[str, Any]:
            created = _build_new_player_dict(
                current, payload, self.settings.vdo_base_url
            )
            captured["record"] = created
            return created

        ref.transaction(txn)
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
        ref = self._player_ref(uid)
        if not isinstance(ref.get(), dict):
            raise PlayerNotFoundError(f"Player {uid} was not found.")
        ref.delete()
        self._cam_ref(uid).delete()


class InMemoryRegistrationStore:
    """Thread-safe in-memory store for local development without Firebase and tests."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._players: dict[str, dict[str, Any]] = {}
        self._cams: dict[str, str] = {}
        self._lock = Lock()

    def get_cams(self) -> dict[str, str]:
        with self._lock:
            return dict(self._cams)

    def register_player(self, payload: PlayerRegistrationRequest) -> PlayerRecord:
        with self._lock:
            created = _build_new_player_dict(
                self._players.get(payload.uid), payload, self.settings.vdo_base_url
            )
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
            records = [
                _to_player_record(uid, deepcopy(body), self.settings.vdo_base_url, now)
                for uid, body in self._players.items()
            ]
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
            if uid not in self._players:
                raise PlayerNotFoundError(f"Player {uid} was not found.")
            del self._players[uid]
            self._cams.pop(uid, None)
