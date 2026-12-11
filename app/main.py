"""FastAPI application entry point for TMR Esports Player & Team Camera System."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.auth import (
    AdminUser,
    PlayerSession,
    clear_player_session_cookie,
    create_feed_authorization_token,
    require_admin,
    require_player,
    set_player_session_cookie,
    verify_feed_authorization_token,
)
from app.config import Settings, get_settings
from app.database import (
    DuplicateUIDError,
    FirebaseRegistrationStore,
    InMemoryRegistrationStore,
    PlayerAlreadyInTeamError,
    PlayerNotFoundError,
    PlayerNotInTeamError,
    RegistrationStore,
    TeamFullError,
    TeamNotFoundError,
)
from app.models import (
    MAX_TEAM_CAPACITY,
    PlayerCameraSlot,
    PlayerHeartbeatRequest,
    PlayerRecord,
    PlayerRegistrationRequest,
    PlayerSignInRequest,
    PlayersListResponse,
    PlayerTeamCamerasResponse,
    PlayerTeamMemberView,
    PlayerTeamReassignRequest,
    PlayerTeamResponse,
    PlayerUpdateRequest,
    RegistrationCountResponse,
    RegistrationResponse,
    TeamCreateRequest,
    TeamDetailResponse,
    TeamMemberAssignRequest,
    TeamsListResponse,
    TeamSummary,
    TeamUpdateRequest,
    normalize_team_code,
    normalize_uid,
)
from app.rate_limit import SlidingWindowRateLimiter, extract_client_ip
from app.vdo import build_authorized_feed_path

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


@lru_cache(maxsize=1)
def _cached_player_api_limiter() -> SlidingWindowRateLimiter:
    settings = get_settings()
    return SlidingWindowRateLimiter(
        max_requests=settings.player_api_rate_limit_requests,
        window_seconds=settings.player_api_rate_limit_window_seconds,
    )


def get_store() -> RegistrationStore:
    return _cached_store()


def get_rate_limiter() -> SlidingWindowRateLimiter:
    return _cached_rate_limiter()


def get_player_api_limiter() -> SlidingWindowRateLimiter:
    return _cached_player_api_limiter()


def _parse_uid(uid: str) -> str:
    try:
        return normalize_uid(uid)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc


def _parse_team_code(code: str) -> str:
    try:
        return normalize_team_code(code)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc


def _is_https_request(request: Request) -> bool:
    forwarded_proto = request.headers.get("x-forwarded-proto", "").lower()
    if forwarded_proto:
        return forwarded_proto.split(",")[0].strip() == "https"
    return request.url.scheme == "https"


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(
        title=settings.app_name,
        version="2.0.0",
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
        response: Response,
        store: Annotated[RegistrationStore, Depends(get_store)],
        limiter: Annotated[SlidingWindowRateLimiter, Depends(get_rate_limiter)],
        cfg: Annotated[Settings, Depends(get_settings)],
    ) -> RegistrationResponse:
        limiter.check(extract_client_ip(request))

        try:
            record = store.register_player(payload)
        except TeamNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=str(exc),
            ) from exc
        except (DuplicateUIDError, TeamFullError, PlayerAlreadyInTeamError) as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(exc),
            ) from exc

        set_player_session_cookie(
            response, record.uid, cfg, is_https=_is_https_request(request)
        )

        return RegistrationResponse(
            success=True,
            message="Registration successful! Opening your team camera dashboard.",
            uid=record.uid,
            game_name=record.game_name,
            team=record.team,
            team_code=record.team_code,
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
        response: Response,
        store: Annotated[RegistrationStore, Depends(get_store)],
        limiter: Annotated[SlidingWindowRateLimiter, Depends(get_rate_limiter)],
        cfg: Annotated[Settings, Depends(get_settings)],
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

        try:
            record = store.sign_in_and_join_team(payload.uid, payload.team_code)
        except TeamNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=str(exc),
            ) from exc
        except TeamFullError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(exc),
            ) from exc

        set_player_session_cookie(
            response, record.uid, cfg, is_https=_is_https_request(request)
        )

        return RegistrationResponse(
            success=True,
            message="Signed in! Opening your team camera dashboard.",
            uid=record.uid,
            game_name=record.game_name,
            team=record.team,
            team_code=record.team_code,
            stream_id=record.stream_id,
            push_url=record.push_url,
            view_url=record.view_url,
            status=record.status,
            registered_at=record.registered_at,
        )

    @application.post("/api/player/logout")
    def logout_player(response: Response) -> dict[str, bool]:
        clear_player_session_cookie(response)
        return {"success": True}

    @application.post("/api/player/heartbeat")
    def player_heartbeat(
        payload: PlayerHeartbeatRequest,
        request: Request,
        session: Annotated[PlayerSession, Depends(require_player)],
        store: Annotated[RegistrationStore, Depends(get_store)],
        limiter: Annotated[SlidingWindowRateLimiter, Depends(get_player_api_limiter)],
    ) -> dict[str, object]:
        limiter.check(extract_client_ip(request))
        if payload.uid is not None and payload.uid != session.uid:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cannot update heartbeat for another player.",
            )
        try:
            active = store.record_heartbeat(session.uid, payload.active)
        except PlayerNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=str(exc),
            ) from exc
        return {"success": True, "uid": session.uid, "active": active}

    @application.get(
        "/api/player/team",
        response_model=PlayerTeamResponse,
    )
    def get_my_team(
        request: Request,
        session: Annotated[PlayerSession, Depends(require_player)],
        store: Annotated[RegistrationStore, Depends(get_store)],
        limiter: Annotated[SlidingWindowRateLimiter, Depends(get_player_api_limiter)],
    ) -> PlayerTeamResponse:
        limiter.check(extract_client_ip(request))
        try:
            self_player, team_summary, members = store.get_player_team_context(
                session.uid
            )
        except PlayerNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
            ) from exc
        except PlayerNotInTeamError as exc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)
            ) from exc

        if self_player.status == "disqualified":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This player is marked as disqualified.",
            )

        member_views = [
            PlayerTeamMemberView(
                uid=member.uid,
                game_name=member.game_name,
                is_self=(member.uid == session.uid),
                is_active=member.is_link_active,
            )
            for member in members
        ]
        return PlayerTeamResponse(
            team_code=team_summary.team_code,
            team_name=team_summary.team_name,
            max_capacity=MAX_TEAM_CAPACITY,
            members=member_views,
        )

    @application.get(
        "/api/player/team/cameras",
        response_model=PlayerTeamCamerasResponse,
    )
    def get_my_team_cameras(
        request: Request,
        session: Annotated[PlayerSession, Depends(require_player)],
        store: Annotated[RegistrationStore, Depends(get_store)],
        limiter: Annotated[SlidingWindowRateLimiter, Depends(get_player_api_limiter)],
        cfg: Annotated[Settings, Depends(get_settings)],
    ) -> PlayerTeamCamerasResponse:
        limiter.check(extract_client_ip(request))
        try:
            self_player, team_summary, members = store.get_player_team_context(
                session.uid
            )
        except PlayerNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
            ) from exc
        except PlayerNotInTeamError as exc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)
            ) from exc

        if self_player.status == "disqualified":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This player is marked as disqualified.",
            )

        slots: list[PlayerCameraSlot] = []
        for idx in range(MAX_TEAM_CAPACITY):
            if idx < len(members):
                member = members[idx]
                is_self = member.uid == session.uid
                role = "push" if is_self else "view"
                feed_token = create_feed_authorization_token(
                    viewer_uid=session.uid,
                    target_uid=member.uid,
                    team_code=team_summary.team_code,
                    role=role,
                    settings=cfg,
                )
                slots.append(
                    PlayerCameraSlot(
                        slot_index=idx,
                        is_empty=False,
                        uid=member.uid,
                        game_name=member.game_name,
                        is_self=is_self,
                        is_active=member.is_link_active,
                        feed_url=build_authorized_feed_path(feed_token),
                    )
                )
            else:
                slots.append(PlayerCameraSlot(slot_index=idx, is_empty=True))

        return PlayerTeamCamerasResponse(
            team_code=team_summary.team_code,
            team_name=team_summary.team_name,
            self_uid=session.uid,
            slots=slots,
        )

    @application.get("/api/player/feed/{feed_token}", include_in_schema=False)
    def authorize_camera_feed_redirect(
        feed_token: str,
        request: Request,
        session: Annotated[PlayerSession, Depends(require_player)],
        store: Annotated[RegistrationStore, Depends(get_store)],
        limiter: Annotated[SlidingWindowRateLimiter, Depends(get_player_api_limiter)],
        cfg: Annotated[Settings, Depends(get_settings)],
    ) -> RedirectResponse:
        limiter.check(extract_client_ip(request))
        claims = verify_feed_authorization_token(feed_token, session.uid, cfg)

        try:
            self_player, team_summary, members = store.get_player_team_context(
                session.uid
            )
        except (PlayerNotFoundError, PlayerNotInTeamError) as exc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)
            ) from exc

        if self_player.status == "disqualified":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Player is disqualified.",
            )

        if team_summary.team_code != claims["team_code"]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Team membership has changed. Refresh camera dashboard.",
            )

        target_uid = claims["target_uid"]
        target = next((m for m in members if m.uid == target_uid), None)
        if target is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Requested player is not on your team.",
            )

        if claims["role"] == "push":
            if target.uid != session.uid:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Cannot access another player's Push URL.",
                )
            target_url = target.push_url
        else:
            target_url = target.view_url

        return RedirectResponse(
            url=target_url,
            status_code=status.HTTP_302_FOUND,
            headers={"Cache-Control": "no-store"},
        )

    # --- Admin Player Endpoints ---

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
        unassigned_count = sum(1 for player in players if not player.team_code)
        return PlayersListResponse(
            registered_count=len(players),
            active_links_count=active_count,
            unassigned_count=unassigned_count,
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

    # --- Admin Team Management Endpoints ---

    @application.post(
        "/api/admin/teams",
        response_model=TeamSummary,
        status_code=status.HTTP_201_CREATED,
    )
    def create_team(
        payload: TeamCreateRequest,
        admin: Annotated[AdminUser, Depends(require_admin)],
        store: Annotated[RegistrationStore, Depends(get_store)],
    ) -> TeamSummary:
        return store.create_team(payload.team_name, admin.uid)

    @application.get(
        "/api/admin/teams",
        response_model=TeamsListResponse,
    )
    def list_teams(
        _admin: Annotated[AdminUser, Depends(require_admin)],
        store: Annotated[RegistrationStore, Depends(get_store)],
    ) -> TeamsListResponse:
        teams = store.list_teams()
        return TeamsListResponse(total_teams=len(teams), teams=teams)

    @application.get(
        "/api/admin/teams/{code}",
        response_model=TeamDetailResponse,
    )
    def get_team_detail(
        code: str,
        _admin: Annotated[AdminUser, Depends(require_admin)],
        store: Annotated[RegistrationStore, Depends(get_store)],
    ) -> TeamDetailResponse:
        normalized_code = _parse_team_code(code)
        try:
            return store.get_team_detail(normalized_code)
        except TeamNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
            ) from exc

    @application.put(
        "/api/admin/teams/{code}",
        response_model=TeamSummary,
    )
    def update_team(
        code: str,
        payload: TeamUpdateRequest,
        _admin: Annotated[AdminUser, Depends(require_admin)],
        store: Annotated[RegistrationStore, Depends(get_store)],
    ) -> TeamSummary:
        normalized_code = _parse_team_code(code)
        try:
            return store.update_team(normalized_code, payload.team_name)
        except TeamNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
            ) from exc

    @application.delete("/api/admin/teams/{code}")
    def delete_team(
        code: str,
        _admin: Annotated[AdminUser, Depends(require_admin)],
        store: Annotated[RegistrationStore, Depends(get_store)],
    ) -> dict[str, object]:
        normalized_code = _parse_team_code(code)
        try:
            store.delete_team(normalized_code)
        except TeamNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
            ) from exc
        return {
            "success": True,
            "message": f"Team {normalized_code} deleted and members unassigned.",
        }

    @application.post(
        "/api/admin/teams/{code}/members",
        response_model=TeamDetailResponse,
    )
    def assign_team_member(
        code: str,
        payload: TeamMemberAssignRequest,
        _admin: Annotated[AdminUser, Depends(require_admin)],
        store: Annotated[RegistrationStore, Depends(get_store)],
    ) -> TeamDetailResponse:
        normalized_code = _parse_team_code(code)
        try:
            return store.assign_player_to_team(normalized_code, payload.uid)
        except (TeamNotFoundError, PlayerNotFoundError) as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
            ) from exc
        except (TeamFullError, PlayerAlreadyInTeamError) as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail=str(exc)
            ) from exc

    @application.delete(
        "/api/admin/teams/{code}/members/{uid}",
        response_model=TeamDetailResponse,
    )
    def remove_team_member(
        code: str,
        uid: str,
        _admin: Annotated[AdminUser, Depends(require_admin)],
        store: Annotated[RegistrationStore, Depends(get_store)],
    ) -> TeamDetailResponse:
        normalized_code = _parse_team_code(code)
        normalized_uid = _parse_uid(uid)
        try:
            return store.remove_player_from_team(normalized_code, normalized_uid)
        except (TeamNotFoundError, PlayerNotFoundError) as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
            ) from exc
        except PlayerNotInTeamError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail=str(exc)
            ) from exc

    @application.put(
        "/api/admin/players/{uid}/team",
        response_model=PlayerRecord,
    )
    def reassign_player_team(
        uid: str,
        payload: PlayerTeamReassignRequest,
        _admin: Annotated[AdminUser, Depends(require_admin)],
        store: Annotated[RegistrationStore, Depends(get_store)],
    ) -> PlayerRecord:
        normalized_uid = _parse_uid(uid)
        try:
            return store.reassign_player_team(normalized_uid, payload.team_code)
        except (PlayerNotFoundError, TeamNotFoundError) as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
            ) from exc
        except (TeamFullError, PlayerAlreadyInTeamError) as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail=str(exc)
            ) from exc

    @application.post("/api/admin/migrate-players")
    def migrate_legacy_players(
        _admin: Annotated[AdminUser, Depends(require_admin)],
        store: Annotated[RegistrationStore, Depends(get_store)],
    ) -> dict[str, object]:
        migrated_count = store.migrate_legacy_players()
        return {"success": True, "migrated_count": migrated_count}

    return application


app = create_app()
