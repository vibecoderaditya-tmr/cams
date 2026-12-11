"""Pytest fixtures for testing FastAPI endpoints with in-memory store and mocked Firebase Auth."""

from __future__ import annotations

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient

from app.auth import AdminUser, require_admin
from app.config import Settings, get_settings
from app.database import InMemoryRegistrationStore
from app.main import app, get_player_api_limiter, get_rate_limiter, get_store
from app.rate_limit import SlidingWindowRateLimiter


@pytest.fixture()
def test_settings() -> Settings:
    settings = Settings()
    settings.use_in_memory_db = True
    settings.player_session_secret = "test-player-session-secret-0123456789"
    settings.rate_limit_requests = 200
    settings.rate_limit_window_seconds = 60
    settings.player_api_rate_limit_requests = 500
    settings.player_api_rate_limit_window_seconds = 60
    return settings


@pytest.fixture()
def memory_store(test_settings: Settings) -> InMemoryRegistrationStore:
    return InMemoryRegistrationStore(test_settings)


@pytest.fixture()
def test_limiter() -> SlidingWindowRateLimiter:
    return SlidingWindowRateLimiter(max_requests=200, window_seconds=60)


@pytest.fixture()
def test_player_limiter() -> SlidingWindowRateLimiter:
    return SlidingWindowRateLimiter(max_requests=500, window_seconds=60)


@pytest.fixture()
def client(
    test_settings: Settings,
    memory_store: InMemoryRegistrationStore,
    test_limiter: SlidingWindowRateLimiter,
    test_player_limiter: SlidingWindowRateLimiter,
) -> Generator[TestClient, None, None]:
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_store] = lambda: memory_store
    app.dependency_overrides[get_rate_limiter] = lambda: test_limiter
    app.dependency_overrides[get_player_api_limiter] = lambda: test_player_limiter

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()


@pytest.fixture()
def admin_client(
    test_settings: Settings,
    memory_store: InMemoryRegistrationStore,
    test_limiter: SlidingWindowRateLimiter,
    test_player_limiter: SlidingWindowRateLimiter,
) -> Generator[TestClient, None, None]:
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_store] = lambda: memory_store
    app.dependency_overrides[get_rate_limiter] = lambda: test_limiter
    app.dependency_overrides[get_player_api_limiter] = lambda: test_player_limiter
    app.dependency_overrides[require_admin] = lambda: AdminUser(
        uid="admin-uid-1", email="admin@tmresports.com"
    )

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
