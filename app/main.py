"""FastAPI application entry point for TMR Esports Player Registration System."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.auth import AdminUser, require_admin
from app.config import Settings, get_settings
from app.database import (
    DuplicateUIDError,
    FirebaseRegistrationStore,
    InMemoryRegistrationStore,
    PlayerNotFoundError,
    RegistrationStore,
    TournamentFullError,
)
from app.models import (
    PlayerRecord,
    PlayerRegistrationRequest,
    PlayerUpdateRequest,
    RegistrationResponse,
    TournamentPlayersResponse,
    TournamentStatusResponse,
    normalize_tournament_id,
    normalize_uid,
)
from app.rate_limit import SlidingWindowRateLimiter, extract_client_ip

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"


@lru_cache(maxsize=1)
def _cached_store() -> RegistrationStore:
    settings = get_settings()
    if settings.use_in_memory_db:
        return InMemoryRegistrationStore(settings)
    return FirebaseRegistrationStore(settings)


@lru_cache(maxsize=1)
def _cached_rate_limiter() -> SlidingWindowRateLimiter:
    settings = get_settings()
    return SlidingWindowRateLimiter(
        max_requests=settings.rate_limit_requests,
        window_seconds=settings.rate_limit_window_seconds,
    )


def get_store() -> RegistrationStore:
    return _cached_store()


def get_rate_limiter() -> SlidingWindowRateLimiter:
    return _cached_rate_limiter()


def _parse_tournament_id(tournament_id: str) -> str:
    try:
        return normalize_tournament_id(tournament_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc


def _parse_uid(uid: str) -> str:
    try:
        return normalize_uid(uid)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        docs_url="/api/docs",
        redoc_url="/api/redoc",
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    if STATIC_DIR.exists():
        application.mount(
            "/static", StaticFiles(directory=str(STATIC_DIR)), name="static"
        )

    @application.get("/", include_in_schema=False)
    def serve_registration_page() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @application.get("/admin", include_in_schema=False)
    @application.get("/admin/", include_in_schema=False)
    def serve_admin_page() -> FileResponse:
        return FileResponse(STATIC_DIR / "admin.html")

    @application.get("/api/health")
    def health_check() -> dict[str, str]:
        return {"status": "ok"}

    @application.get("/api/config")
    def public_config(
        cfg: Annotated[Settings, Depends(get_settings)],
    ) -> dict[str, object]:
        return {
            "app_name": cfg.app_name,
            "default_tournament_id": cfg.default_tournament_id,
            "max_players": cfg.max_players_per_tournament,
            "firebase": cfg.public_firebase_web_config(),
        }

    @application.get(
        "/api/tournaments/{tournament_id}/status",
        response_model=TournamentStatusResponse,
    )
    def tournament_status(
        tournament_id: str,
        store: Annotated[RegistrationStore, Depends(get_store)],
        cfg: Annotated[Settings, Depends(get_settings)],
    ) -> TournamentStatusResponse:
        normalized_tid = _parse_tournament_id(tournament_id)
        count = store.get_tournament_count(normalized_tid)
        available = max(0, cfg.max_players_per_tournament - count)
        return TournamentStatusResponse(
            tournament_id=normalized_tid,
            registered_count=count,
            max_players=cfg.max_players_per_tournament,
            slots_available=available,
            is_full=available == 0,
        )

    @application.post(
        "/api/register",
        response_model=RegistrationResponse,
        status_code=status.HTTP_201_CREATED,
    )
    def register_player(
        payload: PlayerRegistrationRequest,
        request: Request,
        store: Annotated[RegistrationStore, Depends(get_store)],
        limiter: Annotated[SlidingWindowRateLimiter, Depends(get_rate_limiter)],
    ) -> RegistrationResponse:
        limiter.check(extract_client_ip(request))

        try:
            record, slots_remaining = store.register_player(payload)
        except DuplicateUIDError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(exc),
            ) from exc
        except TournamentFullError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(exc),
            ) from exc

        return RegistrationResponse(
            success=True,
            message="Registration successful! Redirecting to your VDO.Ninja camera link.",
            uid=record.uid,
            tournament_id=record.tournament_id,
            game_name=record.game_name,
            team=record.team,
            stream_id=record.stream_id,
            push_url=record.push_url,
            view_url=record.view_url,
            status=record.status,
            registered_at=record.registered_at,
            slots_remaining=slots_remaining,
        )

    @application.get("/api/tournaments")
    def list_tournaments(
        _admin: Annotated[AdminUser, Depends(require_admin)],
        store: Annotated[RegistrationStore, Depends(get_store)],
    ) -> dict[str, object]:
        return {"tournaments": store.list_tournaments()}

    @application.get(
        "/api/players/{tournament_id}",
        response_model=TournamentPlayersResponse,
    )
    def get_tournament_players(
        tournament_id: str,
        _admin: Annotated[AdminUser, Depends(require_admin)],
        store: Annotated[RegistrationStore, Depends(get_store)],
        cfg: Annotated[Settings, Depends(get_settings)],
    ) -> TournamentPlayersResponse:
        normalized_tid = _parse_tournament_id(tournament_id)
        players = store.list_players(normalized_tid)
        count = len(players)
        return TournamentPlayersResponse(
            tournament_id=normalized_tid,
            registered_count=count,
            max_players=cfg.max_players_per_tournament,
            slots_available=max(0, cfg.max_players_per_tournament - count),
            players=players,
        )

    @application.get(
        "/api/player/{tournament_id}/{uid}",
        response_model=PlayerRecord,
    )
    def get_player(
        tournament_id: str,
        uid: str,
        _admin: Annotated[AdminUser, Depends(require_admin)],
        store: Annotated[RegistrationStore, Depends(get_store)],
    ) -> PlayerRecord:
        normalized_tid = _parse_tournament_id(tournament_id)
        normalized_uid = _parse_uid(uid)
        try:
            return store.get_player(normalized_tid, normalized_uid)
        except PlayerNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
            ) from exc

    @application.put(
        "/api/player/{tournament_id}/{uid}",
        response_model=PlayerRecord,
    )
    def update_player(
        tournament_id: str,
        uid: str,
        payload: PlayerUpdateRequest,
        _admin: Annotated[AdminUser, Depends(require_admin)],
        store: Annotated[RegistrationStore, Depends(get_store)],
    ) -> PlayerRecord:
        normalized_tid = _parse_tournament_id(tournament_id)
        normalized_uid = _parse_uid(uid)
        try:
            return store.update_player(normalized_tid, normalized_uid, payload)
        except PlayerNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
            ) from exc

    @application.delete("/api/player/{tournament_id}/{uid}")
    def delete_player(
        tournament_id: str,
        uid: str,
        _admin: Annotated[AdminUser, Depends(require_admin)],
        store: Annotated[RegistrationStore, Depends(get_store)],
    ) -> dict[str, object]:
        normalized_tid = _parse_tournament_id(tournament_id)
        normalized_uid = _parse_uid(uid)
        try:
            store.delete_player(normalized_tid, normalized_uid)
        except PlayerNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
            ) from exc
        return {
            "success": True,
            "message": f"Player {normalized_uid} removed from {normalized_tid}.",
        }

    return application


app = create_app()
