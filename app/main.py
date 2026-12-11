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
)
from app.models import (
    PlayerHeartbeatRequest,
    PlayerRecord,
    PlayerRegistrationRequest,
    PlayerSignInRequest,
    PlayersListResponse,
    PlayerUpdateRequest,
    RegistrationCountResponse,
    RegistrationResponse,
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
        return FileResponse(
            STATIC_DIR / "index.html",
            headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
        )

    @application.get("/admin", include_in_schema=False)
    @application.get("/admin/", include_in_schema=False)
    def serve_admin_page() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "admin.html",
            headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
        )

    @application.get("/player-{uid}", include_in_schema=False)
    def serve_player_camera_page(uid: str) -> FileResponse:
        return FileResponse(
            STATIC_DIR / "player.html",
            headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
        )

    @application.get("/api/health")
    def health_check() -> dict[str, str]:
        return {"status": "ok"}

    @application.get("/api/config")
    def public_config(
        cfg: Annotated[Settings, Depends(get_settings)],
    ) -> dict[str, object]:
        return {
            "app_name": cfg.app_name,
            "firebase": cfg.public_firebase_web_config(),
        }

    @application.get(
        "/api/players/count",
        response_model=RegistrationCountResponse,
    )
    def public_player_count(
        store: Annotated[RegistrationStore, Depends(get_store)],
    ) -> RegistrationCountResponse:
        return RegistrationCountResponse(registered_count=store.get_player_count())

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
            record = store.register_player(payload)
        except DuplicateUIDError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(exc),
            ) from exc

        return RegistrationResponse(
            success=True,
            message="Registration successful! Opening your VDO.Ninja camera.",
            uid=record.uid,
            game_name=record.game_name,
            team=record.team,
            stream_id=record.stream_id,
            push_url=record.push_url,
            view_url=record.view_url,
            status=record.status,
            registered_at=record.registered_at,
        )

    @application.post(
        "/api/player/signin",
        response_model=RegistrationResponse,
    )
    def sign_in_player(
        payload: PlayerSignInRequest,
        request: Request,
        store: Annotated[RegistrationStore, Depends(get_store)],
        limiter: Annotated[SlidingWindowRateLimiter, Depends(get_rate_limiter)],
    ) -> RegistrationResponse:
        limiter.check(extract_client_ip(request))

        try:
            record = store.get_player(payload.uid)
        except PlayerNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No registration found for UID {payload.uid}. Please register first.",
            ) from exc

        if record.status == "disqualified":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This player is marked as disqualified and cannot open the camera.",
            )

        return RegistrationResponse(
            success=True,
            message="Signed in! Opening your VDO.Ninja camera.",
            uid=record.uid,
            game_name=record.game_name,
            team=record.team,
            stream_id=record.stream_id,
            push_url=record.push_url,
            view_url=record.view_url,
            status=record.status,
            registered_at=record.registered_at,
        )

    @application.post("/api/player/heartbeat")
    def player_heartbeat(
        payload: PlayerHeartbeatRequest,
        store: Annotated[RegistrationStore, Depends(get_store)],
    ) -> dict[str, object]:
        try:
            active = store.record_heartbeat(payload.uid, payload.active)
        except PlayerNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=str(exc),
            ) from exc
        return {"success": True, "uid": payload.uid, "active": active}

    @application.get(
        "/api/players",
        response_model=PlayersListResponse,
    )
    def list_all_players(
        _admin: Annotated[AdminUser, Depends(require_admin)],
        store: Annotated[RegistrationStore, Depends(get_store)],
    ) -> PlayersListResponse:
        players = store.list_players()
        active_count = sum(1 for player in players if player.is_link_active)
        return PlayersListResponse(
            registered_count=len(players),
            active_links_count=active_count,
            players=players,
        )

    @application.get(
        "/api/player/{uid}",
        response_model=PlayerRecord,
    )
    def get_player(
        uid: str,
        _admin: Annotated[AdminUser, Depends(require_admin)],
        store: Annotated[RegistrationStore, Depends(get_store)],
    ) -> PlayerRecord:
        normalized_uid = _parse_uid(uid)
        try:
            return store.get_player(normalized_uid)
        except PlayerNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
            ) from exc

    @application.put(
        "/api/player/{uid}",
        response_model=PlayerRecord,
    )
    def update_player(
        uid: str,
        payload: PlayerUpdateRequest,
        _admin: Annotated[AdminUser, Depends(require_admin)],
        store: Annotated[RegistrationStore, Depends(get_store)],
    ) -> PlayerRecord:
        normalized_uid = _parse_uid(uid)
        try:
            return store.update_player(normalized_uid, payload)
        except PlayerNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
            ) from exc

    @application.delete("/api/player/{uid}")
    def delete_player(
        uid: str,
        _admin: Annotated[AdminUser, Depends(require_admin)],
        store: Annotated[RegistrationStore, Depends(get_store)],
    ) -> dict[str, object]:
        normalized_uid = _parse_uid(uid)
        try:
            store.delete_player(normalized_uid)
        except PlayerNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
            ) from exc
        return {
            "success": True,
            "message": f"Player {normalized_uid} removed.",
        }

    return application


app = create_app()
