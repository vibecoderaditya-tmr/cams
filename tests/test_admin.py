"""Tests for Firebase-protected admin player, team, and membership APIs."""

from fastapi.testclient import TestClient

from app.database import InMemoryRegistrationStore


def test_admin_endpoints_require_auth(client: TestClient) -> None:
    assert client.get("/api/players").status_code == 401
    assert client.get("/api/player/123456789").status_code == 401
    assert client.put("/api/player/123456789", json={"game_name": "NEW"}).status_code == 401
    assert client.delete("/api/player/123456789").status_code == 401

    assert client.post("/api/admin/teams", json={"team_name": "Alpha"}).status_code == 401
    assert client.get("/api/admin/teams").status_code == 401
    assert client.get("/api/admin/teams/ALPHA001").status_code == 401
    assert client.put("/api/admin/teams/ALPHA001", json={"team_name": "Beta"}).status_code == 401
    assert client.delete("/api/admin/teams/ALPHA001").status_code == 401
    assert (
        client.post("/api/admin/teams/ALPHA001/members", json={"uid": "123456789"}).status_code
        == 401
    )
    assert client.delete("/api/admin/teams/ALPHA001/members/123456789").status_code == 401
    assert (
        client.put("/api/admin/players/123456789/team", json={"team_code": "ALPHA001"}).status_code
        == 401
    )


def test_admin_crud_and_heartbeat_workflow(
    admin_client: TestClient, memory_store: InMemoryRegistrationStore
) -> None:
    team = admin_client.post("/api/admin/teams", json={"team_name": "TMR"}).json()
    code = team["team_code"]

    reg = admin_client.post(
        "/api/register",
        json={
            "uid": "555666777",
            "game_name": "VIPER",
            "team_code": code,
            "real_name": "Rohan",
            "contact": "+9100000000",
        },
    )
    assert reg.status_code == 201
    assert memory_store.get_cams()["555666777"] == reg.json()["view_url"]

    listing = admin_client.get("/api/players")
    assert listing.status_code == 200
    listing_data = listing.json()
    assert listing_data["registered_count"] == 1
    assert listing_data["active_links_count"] == 0
    assert listing_data["unassigned_count"] == 0
    assert listing_data["players"][0]["uid"] == "555666777"
    assert listing_data["players"][0]["is_link_active"] is False

    hb_on = admin_client.post(
        "/api/player/heartbeat", json={"uid": "555666777", "active": True}
    )
    assert hb_on.status_code == 200
    listing_active = admin_client.get("/api/players").json()
    assert listing_active["active_links_count"] == 1
    assert listing_active["players"][0]["is_link_active"] is True

    hb_off = admin_client.post(
        "/api/player/heartbeat", json={"uid": "555666777", "active": False}
    )
    assert hb_off.status_code == 200
    listing_inactive = admin_client.get("/api/players").json()
    assert listing_inactive["active_links_count"] == 0
    assert listing_inactive["players"][0]["is_link_active"] is False

    single = admin_client.get("/api/player/555666777")
    assert single.status_code == 200
    assert single.json()["real_name"] == "Rohan"

    updated = admin_client.put(
        "/api/player/555666777",
        json={"game_name": "VIPER_PRO", "status": "checked_in"},
    )
    assert updated.status_code == 200
    updated_data = updated.json()
    assert updated_data["game_name"] == "VIPER_PRO"
    assert updated_data["status"] == "checked_in"
    assert memory_store.get_cams()["555666777"] == updated_data["view_url"]

    deleted = admin_client.delete("/api/player/555666777")
    assert deleted.status_code == 200
    assert "555666777" not in memory_store.get_cams()

    missing = admin_client.get("/api/player/555666777")
    assert missing.status_code == 404


def test_team_management_edit_delete_unassign_and_reassign(
    admin_client: TestClient, memory_store: InMemoryRegistrationStore
) -> None:
    t1 = admin_client.post("/api/admin/teams", json={"team_name": "Team Alpha"}).json()
    t2 = admin_client.post("/api/admin/teams", json={"team_name": "Team Bravo"}).json()
    c1, c2 = t1["team_code"], t2["team_code"]
    assert c1 != c2

    # Register 2 players in Team Alpha
    for uid, ign in [("111222333", "ALPHA1"), ("111222444", "ALPHA2")]:
        res = admin_client.post(
            "/api/register",
            json={"uid": uid, "game_name": ign, "team_code": c1},
        )
        assert res.status_code == 201

    # Rename Team Alpha -> syncs member team display name while keeping code
    renamed = admin_client.put(f"/api/admin/teams/{c1}", json={"team_name": "Alpha Prime"})
    assert renamed.status_code == 200
    assert renamed.json()["team_code"] == c1
    assert renamed.json()["team_name"] == "Alpha Prime"
    assert admin_client.get("/api/player/111222333").json()["team"] == "Alpha Prime"

    # Reassign ALPHA1 from Team Alpha -> Team Bravo
    moved = admin_client.put(
        "/api/admin/players/111222333/team", json={"team_code": c2}
    )
    assert moved.status_code == 200
    assert moved.json()["team_code"] == c2
    assert admin_client.get(f"/api/admin/teams/{c1}").json()["member_count"] == 1
    assert admin_client.get(f"/api/admin/teams/{c2}").json()["member_count"] == 1

    # Delete Team Alpha -> preserves ALPHA2 player & cams entry as unassigned
    del_team = admin_client.delete(f"/api/admin/teams/{c1}")
    assert del_team.status_code == 200
    assert admin_client.get(f"/api/admin/teams/{c1}").status_code == 404

    alpha2 = admin_client.get("/api/player/111222444").json()
    assert alpha2["team_code"] is None
    assert "111222444" in memory_store.get_cams()

    # Assign unassigned ALPHA2 into Team Bravo
    assigned = admin_client.post(
        f"/api/admin/teams/{c2}/members", json={"uid": "111222444"}
    )
    assert assigned.status_code == 200
    assert assigned.json()["member_count"] == 2

    # Remove ALPHA2 from Team Bravo without deleting registration
    removed = admin_client.delete(f"/api/admin/teams/{c2}/members/111222444")
    assert removed.status_code == 200
    assert removed.json()["member_count"] == 1
    assert admin_client.get("/api/player/111222444").json()["team_code"] is None

    # Fill Team Bravo to 4 members and verify capacity error on 5th assignment
    for uid in ("30000001", "30000002", "30000003"):
        r = admin_client.post(
            "/api/register", json={"uid": uid, "game_name": f"B_{uid}", "team_code": c2}
        )
        assert r.status_code == 201
    full_assign = admin_client.post(
        f"/api/admin/teams/{c2}/members", json={"uid": "111222444"}
    )
    assert full_assign.status_code == 409


def test_legacy_player_migration_endpoint(
    admin_client: TestClient, memory_store: InMemoryRegistrationStore
) -> None:
    memory_store._players["777888999"] = {
        "game_name": "LEGACY",
        "team": "OLD",
        "stream_id": "777888999",
        "status": "registered",
        "registered_at": 1700000000,
    }
    res = admin_client.post("/api/admin/migrate-players")
    assert res.status_code == 200
    assert res.json()["migrated_count"] == 1

    migrated = admin_client.get("/api/player/777888999").json()
    assert migrated["team_code"] is None
    assert "push=777888999" in migrated["push_url"]
    assert "777888999" in memory_store.get_cams()


def test_firebase_auth_allowlist_and_invalid_token(monkeypatch) -> None:
    from fastapi import HTTPException

    from app import auth as auth_module
    from app.config import Settings

    settings = Settings()
    settings.admin_emails = frozenset({"boss@tmresports.com"})
    settings.admin_uids = frozenset()

    monkeypatch.setattr(auth_module, "ensure_firebase_app", lambda _s: None)
    monkeypatch.setattr(
        auth_module.firebase_auth,
        "verify_id_token",
        lambda token, check_revoked=True: (
            {"uid": "u1", "email": "intruder@example.com"}
            if token == "non-admin-token"
            else {"uid": "u2", "email": "boss@tmresports.com"}
        ),
    )

    try:
        auth_module.verify_firebase_token("non-admin-token", settings)
        raise AssertionError("Expected 403 for non-allowlisted user")
    except HTTPException as exc:
        assert exc.status_code == 403

    admin = auth_module.verify_firebase_token("boss-token", settings)
    assert admin.uid == "u2"
    assert admin.email == "boss@tmresports.com"
