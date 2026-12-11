"""Firebase Authentication for admins and signed session/feed tokens for players."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Annotated

import jwt
from fastapi import Cookie, Depends, Header, HTTPException, Response, status
from firebase_admin import auth as firebase_auth

from app.config import Settings, get_settings
from app.firebase_app import ensure_firebase_app

PLAYER_SESSION_COOKIE = "tmr_player_session"
_JWT_ALGORITHM = "HS256"


@dataclass(frozen=True)
class AdminUser:
    """Authenticated administrator identity."""

    uid: str
    email: str | None = None


@dataclass(frozen=True)
class PlayerSession:
    """Verified signed player identity."""

    uid: str


def verify_firebase_token(id_token: str, settings: Settings) -> AdminUser:
    """Verify a Firebase ID token and enforce optional admin allowlists."""
    ensure_firebase_app(settings)
    try:
        decoded = firebase_auth.verify_id_token(id_token, check_revoked=True)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired Firebase authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    uid = str(decoded.get("uid", "")).strip()
    email_raw = decoded.get("email")
    email = str(email_raw).strip().lower() if email_raw else None

    if settings.admin_uids or settings.admin_emails:
        uid_allowed = uid in settings.admin_uids
        email_allowed = email is not None and email in settings.admin_emails
        if not (uid_allowed or email_allowed):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Your account is not authorized for administrator access.",
            )

    return AdminUser(uid=uid, email=email)


def require_admin(
    settings: Annotated[Settings, Depends(get_settings)],
    authorization: Annotated[str | None, Header()] = None,
) -> AdminUser:
    """FastAPI dependency that extracts and verifies the Bearer Firebase ID token."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing administrator Authorization Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = authorization.split(" ", 1)[1].strip()
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Empty administrator Authorization Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return verify_firebase_token(token, settings)


def create_player_session_token(uid: str, settings: Settings) -> str:
    """Create a signed HMAC JWT bound to a registered player UID."""
    now = int(time.time())
    payload = {
        "typ": "player_session",
        "sub": uid,
        "iat": now,
        "exp": now + settings.player_session_ttl_seconds,
    }
    return jwt.encode(payload, settings.player_session_secret, algorithm=_JWT_ALGORITHM)


def verify_player_session_token(token: str, settings: Settings) -> PlayerSession:
    """Verify a signed player session token and return PlayerSession."""
    try:
        decoded = jwt.decode(
            token, settings.player_session_secret, algorithms=[_JWT_ALGORITHM]
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired player session. Please sign in again.",
        ) from exc

    if decoded.get("typ") != "player_session" or not decoded.get("sub"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid player session token.",
        )

    return PlayerSession(uid=str(decoded["sub"]))


def set_player_session_cookie(
    response: Response, uid: str, settings: Settings, is_https: bool = False
) -> str:
    """Issue an HttpOnly signed session cookie for the authenticated player."""
    token = create_player_session_token(uid, settings)
    response.set_cookie(
        key=PLAYER_SESSION_COOKIE,
        value=token,
        max_age=settings.player_session_ttl_seconds,
        httponly=True,
        samesite="lax",
        secure=is_https,
        path="/",
    )
    return token


def clear_player_session_cookie(response: Response) -> None:
    """Clear the player session cookie."""
    response.delete_cookie(key=PLAYER_SESSION_COOKIE, path="/")


def require_player(
    settings: Annotated[Settings, Depends(get_settings)],
    session_cookie: Annotated[
        str | None, Cookie(alias=PLAYER_SESSION_COOKIE)
    ] = None,
    authorization: Annotated[str | None, Header()] = None,
) -> PlayerSession:
    """Authenticate a player from the HttpOnly session cookie or Bearer player token."""
    token = session_cookie
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Player authentication required. Please sign in with your UID.",
        )

    return verify_player_session_token(token, settings)


def create_feed_authorization_token(
    viewer_uid: str,
    target_uid: str,
    team_code: str,
    role: str,
    settings: Settings,
) -> str:
    """Create a short-lived signed token authorizing one team camera feed."""
    now = int(time.time())
    payload = {
        "typ": "camera_feed",
        "viewer": viewer_uid,
        "target": target_uid,
        "team": team_code,
        "role": role,
        "iat": now,
        "exp": now + settings.feed_token_ttl_seconds,
    }
    return jwt.encode(payload, settings.player_session_secret, algorithm=_JWT_ALGORITHM)


def verify_feed_authorization_token(
    token: str, expected_viewer_uid: str, settings: Settings
) -> dict[str, str]:
    """Verify a short-lived camera feed token belongs to the signed-in viewer."""
    try:
        decoded = jwt.decode(
            token, settings.player_session_secret, algorithms=[_JWT_ALGORITHM]
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Camera feed authorization expired or invalid.",
        ) from exc

    if decoded.get("typ") != "camera_feed":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid camera feed authorization token.",
        )

    if str(decoded.get("viewer", "")) != expected_viewer_uid:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Camera feed token does not belong to the authenticated player.",
        )

    return {
        "viewer_uid": str(decoded["viewer"]),
        "target_uid": str(decoded["target"]),
        "team_code": str(decoded["team"]),
        "role": str(decoded["role"]),
    }
