"""Firebase Authentication verification for administrative endpoints."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header, HTTPException, status
from firebase_admin import auth as firebase_auth

from app.config import Settings, get_settings
from app.firebase_app import ensure_firebase_app


@dataclass(frozen=True)
class AdminUser:
    """Authenticated administrator identity."""

    uid: str
    email: str | None = None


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
