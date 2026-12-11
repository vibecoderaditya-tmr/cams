"""Tests for team-based player registration, team capacity, concurrency, and returning sign-in."""

from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from app.database import InMemoryRegistrationStore
from app.rate_limit import SlidingWindowRateLimiter


def test_pages_and_health_load(client: TestClient) -> None:
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/").status_code == 200
    assert client.get("/admin").status_code == 200
    player_page = client.get("/player-123456789")
    assert player_page.status_code == 200
    assert "teamGrid" in player_page.text

    cfg = client.get("/api/config")
    assert cfg.status_code == 200
    assert "app_name" in cfg.json()


def test_register_player_with_team_code_generates_vdo_links_and_cams_entry(
    admin_client: TestClient, memory_store: InMemoryRegistrationStore
) -> None:
    team_resp = admin_client.post("/api/admin/teams", json={"team_name": "Team Alpha"})
    assert team_resp.status_code == 201
    team_code = team_resp.json()["team_code"]

    resp = admin_client.post(
        "/api/register",
        json={
            "uid": "123456789",
            "game_name": "ADITYA",
            "team_code": team_code.lower(),
            "real_name": "Aditya Sharma",
            "contact": "aditya#1234",
        },
    )
    assert resp.status_code == 201
    data = resp.json()

    assert data["uid"] == "123456789"
    assert data["team_code"] == team_code
    assert data["team"] == "Team Alpha"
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
    assert memory_store.get_cams() == {"123456789": view_url}


def test_invalid_team_code_and_duplicate_uid_rejected(
    admin_client: TestClient,
) -> None:
    missing_team = admin_client.post(
        "/api/register",
        json={"uid": "987654321", "game_name": "SHADOW", "team_code": "NOPE999"},
    )
    assert missing_team.status_code == 404

    team = admin_client.post("/api/admin/teams", json={"team_name": "TMR"}).json()
    payload = {
        "uid": "987654321",
        "game_name": "SHADOW★FF",
        "team_code": team["team_code"],
    }
    first = admin_client.post("/api/register", json=payload)
    assert first.status_code == 201

    dup = admin_client.post("/api/register", json=payload)
    assert dup.status_code == 409
    assert "already registered" in dup.json()["detail"].lower()


def test_team_capacity_limit_enforced_including_concurrent_requests(
    admin_client: TestClient,
) -> None:
    team = admin_client.post("/api/admin/teams", json={"team_name": "Squad"}).json()
    code = team["team_code"]

    for idx in range(3):
        res = admin_client.post(
            "/api/register",
            json={
                "uid": f"1000000{idx}",
                "game_name": f"PLAYER{idx}",
                "team_code": code,
            },
        )
        assert res.status_code == 201

    def attempt(uid: str) -> int:
        r = admin_client.post(
            "/api/register",
            json={"uid": uid, "game_name": f"RACE_{uid}", "team_code": code},
        )
        return r.status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        statuses = list(pool.map(attempt, ["20000001", "20000002", "20000003", "20000004"]))

    assert statuses.count(201) == 1
    assert statuses.count(409) == 3

    detail = admin_client.get(f"/api/admin/teams/{code}").json()
    assert detail["member_count"] == 4
    assert detail["available_slots"] == 0


def test_invalid_inputs_rejected(client: TestClient) -> None:
    bad_uid = client.post(
        "/api/register",
        json={"uid": "abc123", "game_name": "Player1", "team_code": "ALPHA001"},
    )
    assert bad_uid.status_code == 422

    bad_code = client.post(
        "/api/register",
        json={"uid": "123456789", "game_name": "Player1", "team_code": "!!"},
    )
    assert bad_code.status_code == 422


def test_unlimited_players_across_many_teams(admin_client: TestClient) -> None:
    total = 0
    for t_idx in range(15):
        code = admin_client.post(
            "/api/admin/teams", json={"team_name": f"Team{t_idx}"}
        ).json()["team_code"]
        for m_idx in range(4):
            uid = f"500{t_idx:02d}{m_idx:02d}"
            resp = admin_client.post(
                "/api/register",
                json={"uid": uid, "game_name": f"P{total}", "team_code": code},
            )
            assert resp.status_code == 201
            total += 1

    count_resp = admin_client.get("/api/players/count")
    assert count_resp.status_code == 200
    assert count_resp.json() == {"registered_count": 60}


def test_rate_limiter_blocks_excess_attempts(
    admin_client: TestClient, test_limiter: SlidingWindowRateLimiter
) -> None:
    code = admin_client.post("/api/admin/teams", json={"team_name": "Rate"}).json()[
        "team_code"
    ]
    test_limiter.max_requests = 2
    test_limiter.window_seconds = 60

    r1 = admin_client.post(
        "/api/register",
        json={"uid": "11111111", "game_name": "P1", "team_code": code},
    )
    r2 = admin_client.post(
        "/api/register",
        json={"uid": "22222222", "game_name": "P2", "team_code": code},
    )
    r3 = admin_client.post(
        "/api/register",
        json={"uid": "33333333", "game_name": "P3", "team_code": code},
    )
    assert r1.status_code == 201
    assert r2.status_code == 201
    assert r3.status_code == 429


def test_player_signin_with_team_code_switch_and_error_cases(
    admin_client: TestClient, test_limiter: SlidingWindowRateLimiter
) -> None:
    test_limiter.reset()
    code_a = admin_client.post("/api/admin/teams", json={"team_name": "KiraSquad"}).json()[
        "team_code"
    ]
    code_b = admin_client.post("/api/admin/teams", json={"team_name": "NovaSquad"}).json()[
        "team_code"
    ]

    reg = admin_client.post(
        "/api/register",
        json={
            "uid": "444555666",
            "game_name": "KIRA",
            "team_code": code_a,
            "real_name": "Private Name",
            "contact": "+919999999999",
        },
    )
    assert reg.status_code == 201

    # Sign in with current team code
    ok = admin_client.post(
        "/api/player/signin", json={"uid": "444555666", "team_code": code_a.lower()}
    )
    assert ok.status_code == 200
    data = ok.json()
    assert data["uid"] == "444555666"
    assert data["team_code"] == code_a
    assert data["push_url"] == reg.json()["push_url"]
    assert "real_name" not in data
    assert "contact" not in data

    # Sign in with a different valid team code -> switches team cleanly
    switched = admin_client.post(
        "/api/player/signin", json={"uid": "444555666", "team_code": code_b}
    )
    assert switched.status_code == 200
    assert switched.json()["team_code"] == code_b
    assert admin_client.get(f"/api/admin/teams/{code_a}").json()["member_count"] == 0
    assert admin_client.get(f"/api/admin/teams/{code_b}").json()["member_count"] == 1

    # Fill Team A to 4/4 -> player in Team B cannot switch into full Team A
    for idx in range(4):
        assert (
            admin_client.post(
                "/api/register",
                json={"uid": f"8880001{idx}", "game_name": f"FILL{idx}", "team_code": code_a},
            ).status_code
            == 201
        )
    full_switch = admin_client.post(
        "/api/player/signin", json={"uid": "444555666", "team_code": code_a}
    )
    assert full_switch.status_code == 409
    assert admin_client.get("/api/player/444555666").json()["team_code"] == code_b

    bad_team = admin_client.post(
        "/api/player/signin", json={"uid": "444555666", "team_code": "NOPE999"}
    )
    assert bad_team.status_code == 404

    missing = admin_client.post(
        "/api/player/signin", json={"uid": "999888777", "team_code": code_b}
    )
    assert missing.status_code == 404

    missing_code = admin_client.post("/api/player/signin", json={"uid": "444555666"})
    assert missing_code.status_code == 422

    invalid = admin_client.post(
        "/api/player/signin", json={"uid": "not-a-uid", "team_code": code_b}
    )
    assert invalid.status_code == 422

    admin_client.put("/api/player/444555666", json={"status": "disqualified"})
    blocked = admin_client.post(
        "/api/player/signin", json={"uid": "444555666", "team_code": code_b}
    )
    assert blocked.status_code == 403
