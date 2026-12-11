"""Tests for player registration, VDO.Ninja link generation, capacity limits, and rate limiting."""

from fastapi.testclient import TestClient

from app.rate_limit import SlidingWindowRateLimiter


def test_pages_and_health_load(client: TestClient) -> None:
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/").status_code == 200
    assert client.get("/admin").status_code == 200

    cfg = client.get("/api/config")
    assert cfg.status_code == 200
    assert cfg.json()["max_players"] == 48


def test_register_player_generates_vdo_links_with_mic_disabled(
    client: TestClient, memory_store
) -> None:
    resp = client.post(
        "/api/register",
        json={
            "uid": "123456789",
            "game_name": "ADITYA",
            "team": "TMR",
            "tournament_id": "tmr2026",
            "real_name": "Aditya Sharma",
            "contact": "aditya#1234",
        },
    )
    assert resp.status_code == 201
    data = resp.json()

    assert data["uid"] == "123456789"
    assert data["tournament_id"] == "TMR2026"
    assert data["stream_id"] == "123456789"
    assert data["slots_remaining"] == 47

    push_url = data["push_url"]
    view_url = data["view_url"]
    assert "push=123456789" in push_url
    assert "&audiodevice=0" in push_url
    assert "&autostart" in push_url
    assert "label=TMR%20-%20ADITYA" in push_url

    assert "view=123456789" in view_url
    assert "&cleanoutput&transparent&showlabels&cover&videobitrate=600" in view_url
    assert "&noaudio" in view_url
    assert "label=TMR%20-%20ADITYA" in view_url

    assert memory_store.get_cams() == {"123456789": view_url}


def test_duplicate_uid_rejected_and_different_tournament_allowed(
    client: TestClient,
) -> None:
    payload = {
        "uid": "987654321",
        "game_name": "SHADOW★FF",
        "team": "TMR ALPHA",
        "tournament_id": "TMR2026",
    }
    first = client.post("/api/register", json=payload)
    assert first.status_code == 201

    dup = client.post("/api/register", json=payload)
    assert dup.status_code == 409
    assert "already registered" in dup.json()["detail"].lower()

    other_tournament = client.post(
        "/api/register", json={**payload, "tournament_id": "TMR_CUP_2"}
    )
    assert other_tournament.status_code == 201
    assert other_tournament.json()["stream_id"] == "987654321"


def test_invalid_inputs_rejected(client: TestClient) -> None:
    bad_uid = client.post(
        "/api/register",
        json={
            "uid": "abc123",
            "game_name": "Player1",
            "team": "TMR",
            "tournament_id": "TMR2026",
        },
    )
    assert bad_uid.status_code == 422

    short_uid = client.post(
        "/api/register",
        json={
            "uid": "12345",
            "game_name": "Player1",
            "team": "TMR",
            "tournament_id": "TMR2026",
        },
    )
    assert short_uid.status_code == 422

    bad_tid = client.post(
        "/api/register",
        json={
            "uid": "123456789",
            "game_name": "Player1",
            "team": "TMR",
            "tournament_id": "TMR 2026!",
        },
    )
    assert bad_tid.status_code == 422


def test_48_player_capacity_limit_and_public_status(client: TestClient) -> None:
    for idx in range(48):
        uid = f"100000{idx:02d}"
        resp = client.post(
            "/api/register",
            json={
                "uid": uid,
                "game_name": f"PLAYER{idx}",
                "team": f"TEAM{idx // 4}",
                "tournament_id": "TMR48",
            },
        )
        assert resp.status_code == 201

    status_resp = client.get("/api/tournaments/TMR48/status")
    assert status_resp.status_code == 200
    status_data = status_resp.json()
    assert status_data["registered_count"] == 48
    assert status_data["slots_available"] == 0
    assert status_data["is_full"] is True

    overflow = client.post(
        "/api/register",
        json={
            "uid": "999999999",
            "game_name": "EXTRA",
            "team": "TEAMX",
            "tournament_id": "TMR48",
        },
    )
    assert overflow.status_code == 409
    assert "48" in overflow.json()["detail"]


def test_rate_limiter_blocks_excess_attempts(
    client: TestClient, test_limiter: SlidingWindowRateLimiter
) -> None:
    test_limiter.max_requests = 2
    test_limiter.window_seconds = 60

    r1 = client.post(
        "/api/register",
        json={
            "uid": "11111111",
            "game_name": "P1",
            "team": "T1",
            "tournament_id": "RLTEST",
        },
    )
    r2 = client.post(
        "/api/register",
        json={
            "uid": "22222222",
            "game_name": "P2",
            "team": "T1",
            "tournament_id": "RLTEST",
        },
    )
    r3 = client.post(
        "/api/register",
        json={
            "uid": "33333333",
            "game_name": "P3",
            "team": "T1",
            "tournament_id": "RLTEST",
        },
    )
    assert r1.status_code == 201
    assert r2.status_code == 201
    assert r3.status_code == 429
