"""Tests for Firebase-protected admin endpoints and CRUD operations."""

from fastapi.testclient import TestClient


def test_admin_endpoints_require_auth(client: TestClient) -> None:
    assert client.get("/api/players").status_code == 401
    assert client.get("/api/player/123456789").status_code == 401
    assert client.put("/api/player/123456789", json={"team": "NEW"}).status_code == 401
    assert client.delete("/api/player/123456789").status_code == 401


def test_admin_crud_workflow(admin_client: TestClient, memory_store) -> None:
    reg = admin_client.post(
        "/api/register",
        json={
            "uid": "555666777",
            "game_name": "VIPER",
            "team": "TMR",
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

    missing_hb = admin_client.post(
        "/api/player/heartbeat", json={"uid": "999999999", "active": True}
    )
    assert missing_hb.status_code == 404

    single = admin_client.get("/api/player/555666777")
    assert single.status_code == 200
    assert single.json()["real_name"] == "Rohan"

    updated = admin_client.put(
        "/api/player/555666777",
        json={"game_name": "VIPER_PRO", "team": "TMR_ELITE", "status": "checked_in"},
    )
    assert updated.status_code == 200
    updated_data = updated.json()
    assert updated_data["game_name"] == "VIPER_PRO"
    assert updated_data["status"] == "checked_in"
    assert (
        updated_data["view_url"]
        == "https://vdo.ninja/?view=555666777&cleanoutput&transparent&showlabels&cover&videobitrate=600&noaudio"
    )
    assert (
        updated_data["push_url"]
        == "https://vdo.ninja/?push=555666777&width=320&height=180&framerate=24&webcam&fullscreen&autostart&outboundvideobitrate=300&mute"
    )
    assert memory_store.get_cams()["555666777"] == updated_data["view_url"]

    deleted = admin_client.delete("/api/player/555666777")
    assert deleted.status_code == 200
    assert "555666777" not in memory_store.get_cams()

    missing = admin_client.get("/api/player/555666777")
    assert missing.status_code == 404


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
