"""Tests for tournament-independent player registration, unlimited capacity, and rate limiting."""

from fastapi.testclient import TestClient

from app.rate_limit import SlidingWindowRateLimiter


def test_pages_and_health_load(client: TestClient) -> None:
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/").status_code == 200
    assert client.get("/admin").status_code == 200
    player_page = client.get("/player-123456789")
    assert player_page.status_code == 200
    assert "vdoIframe" in player_page.text

    cfg = client.get("/api/config")
    assert cfg.status_code == 200
    assert "app_name" in cfg.json()


def test_register_player_generates_vdo_links_and_cams_entry(
    client: TestClient, memory_store
) -> None:
    resp = client.post(
        "/api/register",
        json={
            "uid": "123456789",
            "game_name": "ADITYA",
            "team": "TMR",
            "real_name": "Aditya Sharma",
            "contact": "aditya#1234",
        },
    )
    assert resp.status_code == 201
    data = resp.json()

    assert data["uid"] == "123456789"
    assert data["stream_id"] == "123456789"

    push_url = data["push_url"]
    view_url = data["view_url"]
    assert (
        push_url
        == "https://vdo.ninja/?push=123456789&width=320&height=180&framerate=24&webcam&fullscreen&autostart&outboundvideobitrate=300&mute"
    )
    assert (
        view_url
        == "https://vdo.ninja/?view=123456789&cleanoutput&transparent&showlabels&cover&videobitrate=600&noaudio"
    )
    assert "&label=" not in push_url
    assert "&label=" not in view_url

    assert memory_store.get_cams() == {"123456789": view_url}


def test_duplicate_uid_rejected(client: TestClient) -> None:
    payload = {
        "uid": "987654321",
        "game_name": "SHADOW★FF",
        "team": "TMR ALPHA",
    }
    first = client.post("/api/register", json=payload)
    assert first.status_code == 201

    dup = client.post("/api/register", json=payload)
    assert dup.status_code == 409
    assert "already registered" in dup.json()["detail"].lower()


def test_invalid_inputs_rejected(client: TestClient) -> None:
    bad_uid = client.post(
        "/api/register",
        json={
            "uid": "abc123",
            "game_name": "Player1",
            "team": "TMR",
        },
    )
    assert bad_uid.status_code == 422

    short_uid = client.post(
        "/api/register",
        json={
            "uid": "12345",
            "game_name": "Player1",
            "team": "TMR",
        },
    )
    assert short_uid.status_code == 422


def test_unlimited_player_registrations_allowed(client: TestClient) -> None:
    for idx in range(60):
        uid = f"100000{idx:02d}"
        resp = client.post(
            "/api/register",
            json={
                "uid": uid,
                "game_name": f"PLAYER{idx}",
                "team": f"TEAM{idx // 4}",
            },
        )
        assert resp.status_code == 201

    count_resp = client.get("/api/players/count")
    assert count_resp.status_code == 200
    assert count_resp.json() == {"registered_count": 60}


def test_rate_limiter_blocks_excess_attempts(
    client: TestClient, test_limiter: SlidingWindowRateLimiter
) -> None:
    test_limiter.max_requests = 2
    test_limiter.window_seconds = 60

    r1 = client.post(
        "/api/register",
        json={"uid": "11111111", "game_name": "P1", "team": "T1"},
    )
    r2 = client.post(
        "/api/register",
        json={"uid": "22222222", "game_name": "P2", "team": "T1"},
    )
    r3 = client.post(
        "/api/register",
        json={"uid": "33333333", "game_name": "P3", "team": "T1"},
    )
    assert r1.status_code == 201
    assert r2.status_code == 201
    assert r3.status_code == 429


def test_player_signin_by_uid_and_error_cases(
    admin_client: TestClient, test_limiter: SlidingWindowRateLimiter
) -> None:
    test_limiter.reset()

    reg = admin_client.post(
        "/api/register",
        json={
            "uid": "444555666",
            "game_name": "KIRA",
            "team": "TMR",
            "real_name": "Private Name",
            "contact": "+919999999999",
        },
    )
    assert reg.status_code == 201

    ok = admin_client.post("/api/player/signin", json={"uid": "444555666"})
    assert ok.status_code == 200
    data = ok.json()
    assert data["uid"] == "444555666"
    assert data["game_name"] == "KIRA"
    assert data["push_url"] == reg.json()["push_url"]
    assert "real_name" not in data
    assert "contact" not in data

    missing = admin_client.post("/api/player/signin", json={"uid": "999888777"})
    assert missing.status_code == 404

    invalid = admin_client.post("/api/player/signin", json={"uid": "not-a-uid"})
    assert invalid.status_code == 422

    admin_client.put("/api/player/444555666", json={"status": "disqualified"})
    blocked = admin_client.post("/api/player/signin", json={"uid": "444555666"})
    assert blocked.status_code == 403
