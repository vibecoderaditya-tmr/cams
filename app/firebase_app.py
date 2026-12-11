"""Shared Firebase Admin SDK initialization."""

from __future__ import annotations

import firebase_admin
from firebase_admin import credentials

from app.config import Settings


def ensure_firebase_app(settings: Settings) -> firebase_admin.App:
    """Initialize and return the default Firebase Admin app."""
    try:
        return firebase_admin.get_app()
    except ValueError:
        pass

    service_account = settings.load_service_account_dict()
    options: dict[str, str] = {}
    if settings.firebase_database_url:
        options["databaseURL"] = settings.firebase_database_url

    if service_account is not None:
        cred = credentials.Certificate(service_account)
        return firebase_admin.initialize_app(cred, options=options)

    if settings.firebase_web_project_id:
        options["projectId"] = settings.firebase_web_project_id

    return firebase_admin.initialize_app(options=options or None)
