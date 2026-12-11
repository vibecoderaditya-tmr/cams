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


class DuplicateUIDError(Exception):
    """Raised when a Free Fire UID is already registered in the tournament."""


class TournamentFullError(Exception):
    """Raised when a tournament has reached its maximum player capacity."""


class PlayerNotFoundError(Exception):
    """Raised when a requested player record does not exist."""


class RegistrationStore(Protocol):
    """Abstract interface for tournament player persistence."""

    def register_player(
        self, payload: PlayerRegistrationRequest
    ) -> tuple[PlayerRecord, int]: ...

    def get_tournament_count(self, tournament_id: str) -> int: ...

    def list_tournaments(self) -> list[dict[str, Any]]: ...

    def get_player(self, tournament_id: str, uid: str) -> PlayerRecord: ...

    def list_players(self, tournament_id: str) -> list[PlayerRecord]: ...

    def update_player(
        self, tournament_id: str, uid: str, payload: PlayerUpdateRequest
    ) -> PlayerRecord: ...

    def delete_player(self, tournament_id: str, uid: str) -> None: ...


def _to_player_record(
    tournament_id: str,
    uid: str,
    raw: dict[str, Any],
    vdo_base_url: str,
) -> PlayerRecord:
    game_name = str(raw.get("game_name", ""))
    team = str(raw.get("team", ""))
    stream_id = str(raw.get("stream_id", uid))
    view_url = str(
        raw.get("view_url") or build_view_url(stream_id, team, game_name, vdo_base_url)
    )
    push_url = build_push_url(stream_id, team, game_name, vdo_base_url)
    return PlayerRecord(
        uid=uid,
        tournament_id=tournament_id,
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
    )


def _apply_registration_update(
    current_players: dict[str, Any] | None,
    payload: PlayerRegistrationRequest,
    max_players: int,
    vdo_base_url: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    players = dict(current_players) if isinstance(current_players, dict) else {}

    if payload.uid in players:
        raise DuplicateUIDError(
            f"UID {payload.uid} is already registered in tournament {payload.tournament_id}."
        )

    if len(players) >= max_players:
        raise TournamentFullError(
            f"Tournament {payload.tournament_id} has reached the maximum of {max_players} players."
        )

    now = int(time.time())
    stream_id = build_stream_id(payload.uid)
    view_url = build_view_url(stream_id, payload.team, payload.game_name, vdo_base_url)

    record_dict: dict[str, Any] = {
        "game_name": payload.game_name,
        "team": payload.team,
        "real_name": payload.real_name,
        "contact": payload.contact,
        "stream_id": stream_id,
        "view_url": view_url,
        "status": "registered",
        "registered_at": now,
    }
    players[payload.uid] = record_dict
    return players, record_dict


def _apply_player_update(
    current: dict[str, Any] | None,
    tournament_id: str,
    uid: str,
    payload: PlayerUpdateRequest,
    vdo_base_url: str,
) -> dict[str, Any]:
    if not isinstance(current, dict):
        raise PlayerNotFoundError(
            f"Player {uid} was not found in tournament {tournament_id}."
        )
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
    updated["view_url"] = build_view_url(
        stream_id,
        str(updated.get("team", "")),
        str(updated.get("game_name", "")),
        vdo_base_url,
    )
    updated["updated_at"] = int(time.time())
    return updated


class FirebaseRegistrationStore:
    """Firebase Realtime Database persistence using atomic transactions."""

    def __init__(self, settings: Settings) -> None:
        if not settings.firebase_database_url:
            raise RuntimeError(
                "FIREBASE_DATABASE_URL must be configured when USE_IN_MEMORY_DB is false."
            )
        self.settings = settings
        ensure_firebase_app(settings)

    def _players_ref(self, tournament_id: str) -> firebase_db.Reference:
        return firebase_db.reference(f"tournaments/{tournament_id}/players")

    def _player_ref(self, tournament_id: str, uid: str) -> firebase_db.Reference:
        return firebase_db.reference(f"tournaments/{tournament_id}/players/{uid}")

    def _cam_ref(self, uid: str) -> firebase_db.Reference:
        return firebase_db.reference(f"cams/{uid}")

    def register_player(
        self, payload: PlayerRegistrationRequest
    ) -> tuple[PlayerRecord, int]:
        captured: dict[str, Any] = {}
        ref = self._players_ref(payload.tournament_id)

        def txn(current: Any) -> dict[str, Any]:
            updated_players, created_record = _apply_registration_update(
                current,
                payload,
                self.settings.max_players_per_tournament,
                self.settings.vdo_base_url,
            )
            captured["record"] = created_record
            captured["count"] = len(updated_players)
            return updated_players

        ref.transaction(txn)
        record = _to_player_record(
            payload.tournament_id,
            payload.uid,
            captured["record"],
            self.settings.vdo_base_url,
        )
        self._cam_ref(payload.uid).set(record.view_url)
        slots_remaining = max(
            0, self.settings.max_players_per_tournament - int(captured["count"])
        )
        return record, slots_remaining

    def get_tournament_count(self, tournament_id: str) -> int:
        data = self._players_ref(tournament_id).get(shallow=True)
        if isinstance(data, dict):
            return len(data)
        return 0

    def list_tournaments(self) -> list[dict[str, Any]]:
        data = firebase_db.reference("tournaments").get()
        if not isinstance(data, dict):
            return []
        result: list[dict[str, Any]] = []
        for tid, body in sorted(data.items()):
            players = body.get("players", {}) if isinstance(body, dict) else {}
            count = len(players) if isinstance(players, dict) else 0
            result.append(
                {
                    "tournament_id": tid,
                    "registered_count": count,
                    "max_players": self.settings.max_players_per_tournament,
                }
            )
        return result

    def get_player(self, tournament_id: str, uid: str) -> PlayerRecord:
        raw = self._player_ref(tournament_id, uid).get()
        if not isinstance(raw, dict):
            raise PlayerNotFoundError(
                f"Player {uid} was not found in tournament {tournament_id}."
            )
        return _to_player_record(
            tournament_id, uid, raw, self.settings.vdo_base_url
        )

    def list_players(self, tournament_id: str) -> list[PlayerRecord]:
        raw_players = self._players_ref(tournament_id).get()
        if not isinstance(raw_players, dict):
            return []
        records = [
            _to_player_record(tournament_id, str(uid), body, self.settings.vdo_base_url)
            for uid, body in raw_players.items()
            if isinstance(body, dict)
        ]
        records.sort(key=lambda item: item.registered_at)
        return records

    def update_player(
        self, tournament_id: str, uid: str, payload: PlayerUpdateRequest
    ) -> PlayerRecord:
        ref = self._player_ref(tournament_id, uid)
        captured: dict[str, Any] = {}

        def txn(current: Any) -> dict[str, Any]:
            updated = _apply_player_update(
                current, tournament_id, uid, payload, self.settings.vdo_base_url
            )
            captured["record"] = updated
            return updated

        ref.transaction(txn)
        record = _to_player_record(
            tournament_id, uid, captured["record"], self.settings.vdo_base_url
        )
        self._cam_ref(uid).set(record.view_url)
        return record

    def delete_player(self, tournament_id: str, uid: str) -> None:
        ref = self._player_ref(tournament_id, uid)
        if not isinstance(ref.get(), dict):
            raise PlayerNotFoundError(
                f"Player {uid} was not found in tournament {tournament_id}."
            )
        ref.delete()

        # Keep cams/{uid} only if the same UID is still registered in another tournament
        fallback_view_url: str | None = None
        all_tournaments = firebase_db.reference("tournaments").get()
        if isinstance(all_tournaments, dict):
            for body in all_tournaments.values():
                players = body.get("players", {}) if isinstance(body, dict) else {}
                if isinstance(players, dict) and isinstance(players.get(uid), dict):
                    other = _to_player_record(
                        tournament_id, uid, players[uid], self.settings.vdo_base_url
                    )
                    fallback_view_url = other.view_url
                    break

        cam_ref = self._cam_ref(uid)
        if fallback_view_url is not None:
            cam_ref.set(fallback_view_url)
        else:
            cam_ref.delete()


class InMemoryRegistrationStore:
    """Thread-safe in-memory store for local development without Firebase and tests."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._data: dict[str, dict[str, dict[str, Any]]] = {}
        self._cams: dict[str, str] = {}
        self._lock = Lock()

    def get_cams(self) -> dict[str, str]:
        with self._lock:
            return dict(self._cams)

    def register_player(
        self, payload: PlayerRegistrationRequest
    ) -> tuple[PlayerRecord, int]:
        with self._lock:
            current = self._data.get(payload.tournament_id, {})
            updated_players, created_record = _apply_registration_update(
                current,
                payload,
                self.settings.max_players_per_tournament,
                self.settings.vdo_base_url,
            )
            self._data[payload.tournament_id] = updated_players
            record = _to_player_record(
                payload.tournament_id,
                payload.uid,
                deepcopy(created_record),
                self.settings.vdo_base_url,
            )
            self._cams[payload.uid] = record.view_url
            slots_remaining = max(
                0, self.settings.max_players_per_tournament - len(updated_players)
            )
            return record, slots_remaining

    def get_tournament_count(self, tournament_id: str) -> int:
        with self._lock:
            return len(self._data.get(tournament_id, {}))

    def list_tournaments(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {
                    "tournament_id": tid,
                    "registered_count": len(players),
                    "max_players": self.settings.max_players_per_tournament,
                }
                for tid, players in sorted(self._data.items())
            ]

    def get_player(self, tournament_id: str, uid: str) -> PlayerRecord:
        with self._lock:
            raw = self._data.get(tournament_id, {}).get(uid)
            if raw is None:
                raise PlayerNotFoundError(
                    f"Player {uid} was not found in tournament {tournament_id}."
                )
            return _to_player_record(
                tournament_id, uid, deepcopy(raw), self.settings.vdo_base_url
            )

    def list_players(self, tournament_id: str) -> list[PlayerRecord]:
        with self._lock:
            players = self._data.get(tournament_id, {})
            records = [
                _to_player_record(
                    tournament_id, uid, deepcopy(body), self.settings.vdo_base_url
                )
                for uid, body in players.items()
            ]
            records.sort(key=lambda item: item.registered_at)
            return records

    def update_player(
        self, tournament_id: str, uid: str, payload: PlayerUpdateRequest
    ) -> PlayerRecord:
        with self._lock:
            players = self._data.get(tournament_id, {})
            updated = _apply_player_update(
                players.get(uid), tournament_id, uid, payload, self.settings.vdo_base_url
            )
            players[uid] = updated
            record = _to_player_record(
                tournament_id, uid, deepcopy(updated), self.settings.vdo_base_url
            )
            self._cams[uid] = record.view_url
            return record

    def delete_player(self, tournament_id: str, uid: str) -> None:
        with self._lock:
            players = self._data.get(tournament_id, {})
            if uid not in players:
                raise PlayerNotFoundError(
                    f"Player {uid} was not found in tournament {tournament_id}."
                )
            del players[uid]
            if not players and tournament_id in self._data:
                del self._data[tournament_id]

            fallback_view_url: str | None = None
            for tid, t_players in self._data.items():
                if uid in t_players:
                    fallback_view_url = _to_player_record(
                        tid, uid, deepcopy(t_players[uid]), self.settings.vdo_base_url
                    ).view_url
                    break

            if fallback_view_url is not None:
                self._cams[uid] = fallback_view_url
            else:
                self._cams.pop(uid, None)
