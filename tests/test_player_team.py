"""Security and functionality tests for the private 2x2 team camera dashboard."""

from fastapi.testclient import TestClient

from app.main import app


def _register_and_get_cookie(
    client: TestClient, uid: str, game_name: str, team_code: str
) -> str:
    res = client.post(
        "/api/register",
        json={"uid": uid, "game_name": game_name, "team_code": team_code},
    )
    assert res.status_code == 201
    cookie = res.cookies.get("tmr_player_session")
    assert cookie
    return cookie


def test_player_team_and_camera_isolation_and_authorized_feeds(
    admin_client: TestClient,
) -> None:
    team_a = admin_client.post("/api/admin/teams", json={"team_name": "Alpha"}).json()
    team_b = admin_client.post("/api/admin/teams", json={"team_name": "Bravo"}).json()
    code_a, code_b = team_a["team_code"], team_b["team_code"]

    cookie_a1 = _register_and_get_cookie(admin_client, "111000111", "A_ONE", code_a)
    _register_and_get_cookie(admin_client, "111000222", "A_TWO", code_a)
    cookie_b1 = _register_and_get_cookie(admin_client, "222000111", "B_ONE", code_b)

    # Unauthenticated client cannot access team or camera endpoints
    with TestClient(app) as anon_client:
        assert anon_client.get("/api/player/team").status_code == 401
        assert anon_client.get("/api/player/team/cameras").status_code == 401
        assert (
            anon_client.post(
                "/api/player/heartbeat", json={"uid": "111000111", "active": True}
            ).status_code
            == 401
        )

    # Player A1 authenticates and fetches their own 2x2 team cameras
    admin_client.cookies.set("tmr_player_session", cookie_a1)
    team_res = admin_client.get("/api/player/team")
    assert team_res.status_code == 200
    team_data = team_res.json()
    assert team_data["team_code"] == code_a
    assert len(team_data["members"]) == 2
    member_uids = {m["uid"] for m in team_data["members"]}
    assert member_uids == {"111000111", "111000222"}
    assert "222000111" not in member_uids

    cams_res = admin_client.get("/api/player/team/cameras")
    assert cams_res.status_code == 200
    cams_data = cams_res.json()
    assert cams_data["self_uid"] == "111000111"
    assert len(cams_data["slots"]) == 4

    # Raw VDO.Ninja URLs must never appear in team/camera JSON
    raw_text = cams_res.text
    assert "vdo.ninja" not in raw_text

    own_slot = cams_data["slots"][0]
    mate_slot = cams_data["slots"][1]
    empty_2 = cams_data["slots"][2]
    empty_3 = cams_data["slots"][3]

    assert own_slot["is_self"] is True
    assert own_slot["uid"] == "111000111"
    assert own_slot["feed_url"].startswith("/api/player/feed/")

    assert mate_slot["is_self"] is False
    assert mate_slot["uid"] == "111000222"
    assert mate_slot["feed_url"].startswith("/api/player/feed/")

    assert empty_2["is_empty"] is True
    assert empty_2["feed_url"] is None
    assert empty_3["is_empty"] is True
    assert empty_3["feed_url"] is None

    # Authorized feed redirects: own -> Push URL, teammate -> View URL
    own_redirect = admin_client.get(own_slot["feed_url"], follow_redirects=False)
    assert own_redirect.status_code == 302
    assert "push=111000111" in own_redirect.headers["location"]

    mate_redirect = admin_client.get(mate_slot["feed_url"], follow_redirects=False)
    assert mate_redirect.status_code == 302
    assert "view=111000222" in mate_redirect.headers["location"]
    assert "push=" not in mate_redirect.headers["location"]

    # Player A1 cannot spoof heartbeat for Player B1
    spoof_hb = admin_client.post(
        "/api/player/heartbeat", json={"uid": "222000111", "active": True}
    )
    assert spoof_hb.status_code == 403

    # Heartbeat makes Player A1 LIVE while A2 remains OFFLINE
    hb_a1 = admin_client.post("/api/player/heartbeat", json={"active": True})
    assert hb_a1.status_code == 200
    status_after_hb = admin_client.get("/api/player/team").json()["members"]
    by_uid = {m["uid"]: m for m in status_after_hb}
    assert by_uid["111000111"]["is_active"] is True
    assert by_uid["111000222"]["is_active"] is False

    # Player B1 from Team Bravo cannot use Player A1's feed token
    admin_client.cookies.set("tmr_player_session", cookie_b1)
    cross_team_feed = admin_client.get(mate_slot["feed_url"], follow_redirects=False)
    assert cross_team_feed.status_code == 403


def test_unassigned_player_is_blocked_from_team_camera_dashboard(
    admin_client: TestClient,
) -> None:
    team = admin_client.post("/api/admin/teams", json={"team_name": "Temp"}).json()
    code = team["team_code"]
    cookie = _register_and_get_cookie(admin_client, "333000111", "SOLO", code)

    # Admin deletes the team -> player becomes unassigned
    assert admin_client.delete(f"/api/admin/teams/{code}").status_code == 200

    admin_client.cookies.set("tmr_player_session", cookie)
    assert admin_client.get("/api/player/team").status_code == 403
    assert admin_client.get("/api/player/team/cameras").status_code == 403

    # Unassigned player can join a new team via signin with new team_code
    new_team = admin_client.post("/api/admin/teams", json={"team_name": "NextTeam"}).json()
    rejoin = admin_client.post(
        "/api/player/signin",
        json={"uid": "333000111", "team_code": new_team["team_code"]},
    )
    assert rejoin.status_code == 200
    assert admin_client.get("/api/player/team/cameras").status_code == 200
