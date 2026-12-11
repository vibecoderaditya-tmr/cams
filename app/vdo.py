"""VDO.Ninja Push and View URL generation."""

from urllib.parse import quote


def build_stream_id(uid: str) -> str:
    """Use the player's Free Fire UID directly as the VDO.Ninja stream ID."""
    return uid.strip()


def build_push_url(
    stream_id: str,
    base_url: str = "https://vdo.ninja/",
) -> str:
    """Generate the VDO.Ninja Push link with microphone muted by default."""
    base = base_url.rstrip("/") + "/"
    return (
        f"{base}?push={quote(stream_id, safe='')}"
        "&width=320&height=180&framerate=24&webcam&fullscreen&autostart"
        "&outboundvideobitrate=300&mute"
    )


def build_view_url(
    stream_id: str,
    base_url: str = "https://vdo.ninja/",
) -> str:
    """Generate the VDO.Ninja View link for production output."""
    base = base_url.rstrip("/") + "/"
    return (
        f"{base}?view={quote(stream_id, safe='')}"
        "&cleanoutput&transparent&showlabels&cover&videobitrate=600&noaudio"
    )


def build_authorized_feed_path(feed_token: str) -> str:
    """Return the backend-authorized feed redirect endpoint path."""
    return f"/api/player/feed/{quote(feed_token, safe='')}"
