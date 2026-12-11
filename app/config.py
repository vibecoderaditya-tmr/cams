"""Application configuration loaded from environment variables."""

import json
import os
from functools import lru_cache
from typing import Any

from dotenv import load_dotenv

load_dotenv()


def _parse_csv_set(raw: str, lowercase: bool = False) -> frozenset[str]:
    items = [item.strip() for item in raw.split(",") if item.strip()]
    if lowercase:
        return frozenset(item.lower() for item in items)
    return frozenset(items)


class Settings:
    """Central runtime configuration."""

    def __init__(self) -> None:
        self.app_name: str = os.getenv("APP_NAME", "TMR Esports Registration")
        self.vdo_base_url: str = os.getenv("VDO_BASE_URL", "https://vdo.ninja/")

        # Firebase Admin SDK
        self.firebase_database_url: str = os.getenv("FIREBASE_DATABASE_URL", "").strip()
        self.firebase_service_account_json: str = os.getenv(
            "FIREBASE_SERVICE_ACCOUNT_JSON", ""
        ).strip()
        self.firebase_service_account_path: str = os.getenv(
            "FIREBASE_SERVICE_ACCOUNT_PATH", ""
        ).strip()
        self.use_in_memory_db: bool = (
            os.getenv("USE_IN_MEMORY_DB", "false").strip().lower() == "true"
        )

        # Firebase Web SDK public config (safe to expose to admin frontend)
        self.firebase_web_api_key: str = os.getenv("FIREBASE_WEB_API_KEY", "").strip()
        self.firebase_web_auth_domain: str = os.getenv(
            "FIREBASE_WEB_AUTH_DOMAIN", ""
        ).strip()
        self.firebase_web_project_id: str = os.getenv(
            "FIREBASE_WEB_PROJECT_ID", ""
        ).strip()
        self.firebase_web_app_id: str = os.getenv("FIREBASE_WEB_APP_ID", "").strip()

        # Admin authorization allowlist (optional; if both empty, any verified Firebase user is allowed)
        self.admin_emails: frozenset[str] = _parse_csv_set(
            os.getenv("ADMIN_EMAILS", ""), lowercase=True
        )
        self.admin_uids: frozenset[str] = _parse_csv_set(os.getenv("ADMIN_UIDS", ""))

        # Rate limiting for registration & player endpoints
        self.rate_limit_requests: int = int(os.getenv("RATE_LIMIT_REQUESTS", "10"))
        self.rate_limit_window_seconds: int = int(
            os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60")
        )
        self.player_api_rate_limit_requests: int = int(
            os.getenv("PLAYER_API_RATE_LIMIT_REQUESTS", "120")
        )
        self.player_api_rate_limit_window_seconds: int = int(
            os.getenv("PLAYER_API_RATE_LIMIT_WINDOW_SECONDS", "60")
        )

        # Signed player session & feed authorization secret
        explicit_secret = os.getenv("PLAYER_SESSION_SECRET", "").strip()
        self.player_session_secret: str = explicit_secret or self._derive_fallback_secret()
        self.player_session_ttl_seconds: int = int(
            os.getenv("PLAYER_SESSION_TTL_SECONDS", "43200")
        )
        self.feed_token_ttl_seconds: int = int(
            os.getenv("FEED_TOKEN_TTL_SECONDS", "300")
        )

        # CORS
        raw_origins = os.getenv("CORS_ORIGINS", "*").strip()
        self.cors_origins: list[str] = (
            ["*"]
            if raw_origins == "*"
            else [o.strip() for o in raw_origins.split(",") if o.strip()]
        )

    def _derive_fallback_secret(self) -> str:
        """Derive a deterministic signing secret when PLAYER_SESSION_SECRET is unset."""
        import hashlib

        sa = None
        try:
            sa = self.load_service_account_dict()
        except Exception:
            sa = None
        if isinstance(sa, dict) and sa.get("private_key"):
            seed = f"{sa.get('project_id', '')}:{sa['private_key']}"
        elif self.firebase_web_api_key or self.firebase_database_url:
            seed = f"{self.firebase_web_api_key}:{self.firebase_database_url}"
        else:
            seed = "tmr-esports-dev-player-session-secret"
        return hashlib.sha256(seed.encode("utf-8")).hexdigest()

    def load_service_account_dict(self) -> dict[str, Any] | None:
        """Load Firebase service account credentials from JSON string or file path."""
        if self.firebase_service_account_json:
            return json.loads(self.firebase_service_account_json)
        if self.firebase_service_account_path:
            with open(self.firebase_service_account_path, encoding="utf-8") as fp:
                return json.load(fp)
        return None

    def public_firebase_web_config(self) -> dict[str, str]:
        """Return non-secret Firebase Web SDK settings for Firebase Auth in admin UI."""
        config: dict[str, str] = {}
        if self.firebase_web_api_key:
            config["apiKey"] = self.firebase_web_api_key
        if self.firebase_web_auth_domain:
            config["authDomain"] = self.firebase_web_auth_domain
        if self.firebase_web_project_id:
            config["projectId"] = self.firebase_web_project_id
        if self.firebase_web_app_id:
            config["appId"] = self.firebase_web_app_id
        if self.firebase_database_url:
            config["databaseURL"] = self.firebase_database_url
        return config


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
