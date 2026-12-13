"""FastMCP Server for Roshi's Google Music MCP (`roshi-google-music-mcp`).

Controls Google / YouTube Music (`music.youtube.com`) from any MCP host (Hermes, OpenClaw,
Antigravity, Claude Code, Codex, VS Code, Cline, goose) via TWiN's Bridge or Live Chrome Profile CDP,
with 4-stage song inference from vague clues and an opt-in Intranet Jukebox Studio dashboard.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from typing import Any

try:
    from mcp.server.mcpserver import MCPServer as FastMCP
except ImportError:
    from mcp.server.fastmcp import FastMCP  # type: ignore[no-redef]

from . import CANONICAL_HOSTNAME, CANONICAL_URL, DEFAULT_DASHBOARD_PORT, SERVICE_ID, SERVICE_NAME, __version__
from .config import get_default_config_dir, get_default_exports_dir, get_default_logs_dir, get_default_vault_dir
from .desktop_app import open_dashboard_window
from .hosting import (
    disable_intranet,
    enable_intranet,
    get_hosting_status,
    rotate_token,
    set_lan_policy,
)
from .lan_share import build_lan_share_payload
from .music_controller import MusicController
from .process_identity import apply_current_process_identity
from .roshi_ecosystem import (
    ensure_service_started_via_server_manager,
    get_ecosystem_status,
    register_with_server_manager,
)
from .vault import MusicVault

mcp = FastMCP(
    SERVICE_ID,
    instructions=(
        "Control Google / YouTube Music (music.youtube.com) locally from your agent platform, "
        "search and play tracks directly, infer songs from partial lyrics / movie scenes / vibes / descriptions, "
        "manage playlists and the shared Intranet Jukebox queue, and open or share the local Studio dashboard "
        "at https://roshi.music.local/."
    ),
)

_CONTROLLER_LOCK = threading.Lock()
_CONTROLLER: MusicController | None = None


def _get_controller() -> MusicController:
    global _CONTROLLER
    with _CONTROLLER_LOCK:
        if _CONTROLLER is None:
            _CONTROLLER = MusicController(MusicVault())
        return _CONTROLLER


def _json(data: Any) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False)


def _start_dashboard_daemon_bg(port: int = DEFAULT_DASHBOARD_PORT) -> dict[str, Any]:
    """Ensure the local Studio dashboard daemon is running — preferring Roshi Server Manager first."""
    sm_res = ensure_service_started_via_server_manager(port=port)
    if sm_res.get("started") or sm_res.get("already_running"):
        return sm_res

    import urllib.request

    health_url = f"http://127.0.0.1:{port}/api/v1/health"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    cmd = [sys.executable, "-m", "google_music_mcp.cli", "hosting", "start", "--port", str(port)]
    kwargs: dict[str, Any] = {
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "stdin": subprocess.DEVNULL,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = (
            getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        )
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen(cmd, **kwargs)

    for _ in range(25):
        time.sleep(0.2)
        try:
            with opener.open(health_url, timeout=0.4) as resp:
                if resp.status == 200:
                    register_with_server_manager(port=port)
                    return {"started": True, "already_running": False, "managed_by": "standalone", "canonical_url": f"{CANONICAL_URL}/"}
        except Exception:
            continue
    return {"started": False, "already_running": False, "canonical_url": f"{CANONICAL_URL}/"}


@mcp.tool()
def music_doctor() -> str:
    """Run full diagnostics: OS storage paths, TWiN's Bridge / Chrome CDP readiness, vault stats, hosting & ecosystem."""
    ctrl = _get_controller()
    report = ctrl.get_doctor_report()
    report["version"] = __version__
    report["canonical_url"] = f"{CANONICAL_URL}/"
    report["storage"] = {
        "state_dir": str(get_default_config_dir()),
        "vault_dir": str(get_default_vault_dir()),
        "exports_dir": str(get_default_exports_dir()),
        "logs_dir": str(get_default_logs_dir()),
    }
    report["hosting"] = get_hosting_status(ctrl.vault.config_dir)
    report["ecosystem"] = get_ecosystem_status()
    return _json(report)


@mcp.tool()
def connect_music_browser(browser: str = "", activate: bool = True) -> str:
    """Attach to the user's real signed-in YouTube Music tab via TWiN's Bridge or Live Chrome Profile CDP."""
    ctrl = _get_controller()
    return _json(ctrl.connect(browser_id=browser, activate=activate))


@mcp.tool()
def get_now_playing(live_refresh: bool = True) -> str:
    """Get the currently playing YouTube Music track, artwork, timestamp, volume, shuffle/repeat, like state & Up Next."""
    ctrl = _get_controller()
    return _json(ctrl.get_now_playing(live_refresh=live_refresh))


@mcp.tool()
def control_playback(
    action: str,
    position_seconds: int | None = None,
    delta_seconds: int | None = None,
    volume_percent: int | None = None,
    repeat_mode: str | None = None,
    playback_rate: float | None = None,
    playback_mode: str | None = None,
    autoplay: bool | None = None,
) -> str:
    """Control live Google / YouTube Music playback with full player parity.

    Supported `action` values:
      `play`, `pause`, `toggle`, `next`, `previous`, `seek`, `rewind`, `forward`,
      `volume`, `mute`, `unmute`, `toggle_mute`, `shuffle`, `repeat`,
      `like`, `dislike`, `unlike`, `playback_rate`, `playback_mode` (`song`/`video`/`toggle`),
      `autoplay` (`true`/`false`), `start_radio`.
    """
    ctrl = _get_controller()
    return _json(
        ctrl.control_playback(
            action,
            position_seconds=position_seconds,
            delta_seconds=delta_seconds,
            volume_percent=volume_percent,
            repeat_mode=repeat_mode,
            playback_rate=playback_rate,
            playback_mode=playback_mode,
            autoplay=autoplay,
            actor="agent",
            client_origin="mcp",
        )
    )


@mcp.tool()
def search_music(query: str, filter_type: str = "songs", limit: int = 10) -> str:
    """Search Google / YouTube Music directly (`songs`, `videos`, `albums`, `artists`, `playlists`, or `all`)."""
    ctrl = _get_controller()
    return _json(ctrl.search_music(query, filter_type=filter_type, limit=limit))


@mcp.tool()
def infer_song(clue: str, limit: int = 5, use_local_llm: bool = True) -> str:
    """Infer a song from partial lyrics, movie/TV/game scenes, era, instrument, album cover, vibe, or personal alias.

    Uses a 4-stage pipeline: Local FTS5 Vault & Aliases -> Roshi Local LLM (if running via Model Manager) ->
    Multi-Query YouTube Music Innertube -> iTunes canonical verification. Returns ranked playable `video_id`s
    with honest confidence scores and reasoning.
    """
    ctrl = _get_controller()
    return _json(ctrl.infer_song(clue, limit=limit, use_local_llm=use_local_llm))


@mcp.tool()
def play_song(
    query: str = "",
    video_id: str = "",
    playlist_id: str = "",
    infer: bool | None = None,
    queue_only: bool = False,
    play_next: bool = False,
    requested_by: str = "agent",
    dry_run: bool = False,
) -> str:
    """Search for or infer a song and immediately play it (or queue it) on Google / YouTube Music.

    Pass a direct title/artist (`"Daft Punk Instant Crush"`), a vague clue (`"that synth song from Stranger Things
    when Max runs from Vecna"`), a remembered lyric, a saved alias, or an exact `video_id`. When `infer` is omitted,
    indirect clues are detected and inferred automatically.
    """
    ctrl = _get_controller()
    return _json(
        ctrl.play_song(
            query=query,
            video_id=video_id,
            playlist_id=playlist_id,
            infer=infer,
            queue_only=queue_only,
            play_next=play_next,
            requested_by=requested_by,
            client_origin="mcp",
            dry_run=dry_run,
        )
    )


@mcp.tool()
def manage_queue(
    action: str = "list",
    query: str = "",
    video_id: str = "",
    item_id: int = 0,
    play_next: bool = False,
    auto_advance: bool | None = None,
    direction: str = "both",
    live_refresh: bool = False,
    requested_by: str = "agent",
) -> str:
    """Manage the Shared Intranet Jukebox Queue and live YouTube Music Up Next sync.

    Actions: `list`, `sync`, `add`, `upvote`, `play_item`, `remove`, `clear`, `set_auto_advance`.
    """
    ctrl = _get_controller()
    act = (action or "list").strip().lower()
    if act == "list":
        return _json(ctrl.get_queue(live_refresh=live_refresh))
    if act == "sync":
        return _json(ctrl.sync_queue(direction=direction))
    if act == "add":
        return _json(
            ctrl.play_song(
                query=query,
                video_id=video_id,
                queue_only=True,
                play_next=play_next,
                requested_by=requested_by,
                client_origin="mcp",
            )
        )
    if act == "upvote":
        item = ctrl.vault.queue_upvote(int(item_id))
        return _json({"queue_item": item} if item else {"error": f"Queue item #{item_id} not found."})
    if act == "play_item":
        return _json(ctrl.play_queue_item(int(item_id), actor=requested_by, client_origin="mcp"))
    if act == "remove":
        return _json({"removed": ctrl.vault.queue_remove(int(item_id))})
    if act == "clear":
        return _json({"cleared": ctrl.vault.queue_clear()})
    if act == "set_auto_advance":
        return _json(ctrl.set_auto_advance(bool(True if auto_advance is None else auto_advance)))
    return _json({"error": f"Unsupported queue action: {action!r}"})


@mcp.tool()
def list_playlists() -> str:
    """List the user's YouTube Music library playlists from the connected browser session."""
    ctrl = _get_controller()
    return _json(ctrl.list_playlists())


@mcp.tool()
def play_playlist(playlist_id_or_name: str, shuffle: bool = False) -> str:
    """Start playing a YouTube Music playlist by exact playlist ID or title search (optional shuffle)."""
    ctrl = _get_controller()
    return _json(
        ctrl.play_playlist(
            playlist_id_or_name,
            shuffle=shuffle,
            requested_by="agent",
            client_origin="mcp",
        )
    )


@mcp.tool()
def delete_playlist(playlist_id_or_name: str, dry_run: bool = True, confirm: bool = False) -> str:
    """Remove a user playlist from YouTube Music (deletes owned playlist or removes saved playlist from library).

    Safety contract: defaults to `dry_run=True` preview. Always confirm the exact playlist title and
    `playlist_id` with the user before calling with `dry_run=False, confirm=True`. System playlists
    (like Liked Music `LM`) are protected and cannot be deleted.
    """
    ctrl = _get_controller()
    return _json(
        ctrl.delete_playlist(
            playlist_id_or_name,
            dry_run=dry_run,
            confirm=confirm,
            actor="agent",
            client_origin="mcp",
        )
    )


@mcp.tool()
def manage_history_and_aliases(
    action: str = "history",
    query: str = "",
    alias_text: str = "",
    video_id: str = "",
    title: str = "",
    artist: str = "",
    notes: str = "",
    limit: int = 25,
) -> str:
    """Inspect local listening history, search the FTS5 vault, or save personal song aliases/clues.

    Actions: `history`, `search_vault`, `list_aliases`, `save_alias`.
    """
    ctrl = _get_controller()
    act = (action or "history").strip().lower()
    if act == "history":
        return _json({"history": ctrl.vault.get_history(limit=limit, query=query)})
    if act == "search_vault":
        return _json({"matches": ctrl.vault.search_vault(query, limit=limit)})
    if act == "list_aliases":
        return _json({"aliases": ctrl.vault.list_aliases(limit=limit)})
    if act == "save_alias":
        cur = ctrl.get_cached_state()
        vid = (video_id or cur.get("video_id") or "").strip()
        if not alias_text.strip() or not vid:
            return _json({"error": "Provide alias_text and either video_id or an active playing track."})
        saved = ctrl.vault.save_alias(
            alias_text=alias_text,
            video_id=vid,
            title=title or cur.get("title") or vid,
            artist=artist or cur.get("artist") or "",
            notes=notes,
        )
        return _json({"alias": saved})
    return _json({"error": f"Unsupported action: {action!r}"})


@mcp.tool()
def manage_hosting(
    action: str = "status",
    lan_control_mode: str | None = None,
    allow_lan_volume: bool | None = None,
    port: int = DEFAULT_DASHBOARD_PORT,
) -> str:
    """Manage Local-Only (`127.0.0.1`) vs Opt-In Intranet (LAN) Jukebox Hosting & Guest Permissions.

    Actions: `status`, `enable_intranet`, `disable_intranet`, `set_lan_policy`, `rotate_token`, `get_share_info`, `start`.
    `lan_control_mode`: `full_control` (guests can play/pause/skip/queue) or `jukebox_queue_only` (party mode: guests search/infer/queue/upvote only).
    """
    ctrl = _get_controller()
    act = (action or "status").strip().lower()
    if act == "enable_intranet":
        return _json(
            enable_intranet(
                ctrl.vault.config_dir,
                lan_control_mode=lan_control_mode,
                allow_lan_volume=allow_lan_volume,
                port=port,
            )
        )
    if act == "disable_intranet":
        return _json(disable_intranet(ctrl.vault.config_dir, port=port))
    if act == "rotate_token":
        return _json(rotate_token(ctrl.vault.config_dir, port=port))
    if act == "set_lan_policy":
        return _json(
            set_lan_policy(
                ctrl.vault.config_dir,
                lan_control_mode=lan_control_mode,
                allow_lan_volume=allow_lan_volume,
                port=port,
            )
        )
    if act == "start":
        return _json(_start_dashboard_daemon_bg(port=port))
    if act == "get_share_info":
        st = get_hosting_status(ctrl.vault.config_dir, port=port)
        # Never leak raw bearer token in MCP tool output; expose mDNS / canonical hints + masked preview
        payload = build_lan_share_payload(
            service_name="Roshi's Google Music Studio",
            local_hostname=CANONICAL_HOSTNAME,
            port=port,
            lan_ips=list(st.get("lan_ips") or []),
            bearer_token="",
            intranet_enabled=(st["mode"] == "intranet"),
        )
        payload["token_preview"] = st["token_preview"]
        payload["canonical_url"] = f"{CANONICAL_URL}/"
        payload["note"] = "Open https://roshi.music.local/ -> Intranet Share on the host to scan the authenticated QR code."
        return _json(payload)
    return _json(get_hosting_status(ctrl.vault.config_dir, port=port))


@mcp.tool()
def open_dashboard(port: int = DEFAULT_DASHBOARD_PORT) -> str:
    """Start the Google Music Studio daemon if needed and open `https://roshi.music.local/` as a native desktop app."""
    _start_dashboard_daemon_bg(port=port)
    return _json(open_dashboard_window(port=port))


def main() -> int:
    apply_current_process_identity(SERVICE_ID, SERVICE_NAME)
    transport = os.environ.get("GOOGLE_MUSIC_MCP_TRANSPORT", "stdio").strip().lower()
    if transport in ("streamable-http", "http"):
        mcp.run(transport="streamable-http")
    else:
        mcp.run(transport="stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
