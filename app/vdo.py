"""VDO.Ninja Push and View URL generation."""

from urllib.parse import quote


def build_stream_id(uid: str) -> str:
    """Use the player's Free Fire UID directly as the VDO.Ninja stream ID."""
    return uid.strip()


def _format_label(team: str, game_name: str) -> str:
    raw = f"{team.strip()} - {game_name.strip()}"
    return quote(raw, safe="")


def build_push_url(
    stream_id: str,
    team: str,
    game_name: str,
    base_url: str = "https://vdo.ninja/",
) -> str:
    """Generate the VDO.Ninja Push link with mic disabled by default."""
    base = base_url.rstrip("/") + "/"
    label = _format_label(team, game_name)
    return (
        f"{base}?push={quote(stream_id, safe='')}"
        "&width=320&height=180&framerate=24&webcam&fullscreen&autostart"
        "&outboundvideobitrate=300&audiodevice=0"
        f"&label={label}"
    )


def build_view_url(
    stream_id: str,
    team: str,
    game_name: str,
    base_url: str = "https://vdo.ninja/",
) -> str:
    """Generate the VDO.Ninja View link for production output."""
    base = base_url.rstrip("/") + "/"
    label = _format_label(team, game_name)
    return (
        f"{base}?view={quote(stream_id, safe='')}"
        "&cleanoutput&transparent&showlabels&cover&videobitrate=600"
        "&noaudio"
        f"&label={label}"
    )
