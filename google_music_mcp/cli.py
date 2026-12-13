"""Standalone CLI for Roshi's Google Music MCP (`roshi-google-music-cli`).

First-class support for Hermes, OpenClaw, shell scripts, automation, and direct terminal control.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from . import CANONICAL_URL, DEFAULT_DASHBOARD_PORT, SERVICE_ID, SERVICE_NAME, __version__
from .dashboard import serve_dashboard
from .desktop_app import open_dashboard_window
from .hosting import (
    disable_intranet,
    enable_intranet,
    get_hosting_status,
    rotate_token,
    set_lan_policy,
)
from .music_controller import VALID_PLAYBACK_ACTIONS, MusicController
from .process_identity import apply_current_process_identity
from .roshi_ecosystem import get_ecosystem_status
from .vault import MusicVault


def _print_json(data: Any) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="roshi-google-music-cli",
        description=f"{SERVICE_NAME} v{__version__} — Control Google / YouTube Music, infer songs from clues, and share an intranet jukebox.",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("doctor", help="Check browser readiness, TWiN's Bridge, local LLM inference, vault & hosting")

    c_conn = sub.add_parser("connect", help="Connect to signed-in YouTube Music browser tab")
    c_conn.add_argument("--browser", default="", help="Preferred browser id (chrome, brave, msedge, etc.)")

    c_now = sub.add_parser("now", help="Show currently playing track")
    c_now.add_argument("--cached", action="store_true", help="Read cached state without touching browser")

    c_search = sub.add_parser("search", help="Search YouTube Music directly")
    c_search.add_argument("query", nargs="+", help="Search query")
    c_search.add_argument("--filter", default="songs", choices=["songs", "videos", "albums", "artists", "playlists", "all"])
    c_search.add_argument("--limit", type=int, default=10)

    c_infer = sub.add_parser("infer", help="Infer a song from lyrics, movie scene, vibe, or clue")
    c_infer.add_argument("clue", nargs="+", help="Song clue or description")
    c_infer.add_argument("--limit", type=int, default=5)
    c_infer.add_argument("--no-llm", action="store_true", help="Skip local LLM inference stage")

    c_play = sub.add_parser("play", help="Search or infer a song and play (or queue) it")
    c_play.add_argument("query", nargs="*", help="Song title/artist or descriptive clue")
    c_play.add_argument("--video-id", default="", help="Exact YouTube Music video_id")
    c_play.add_argument("--playlist-id", default="", help="Exact YouTube Music playlist_id")
    c_play.add_argument("--infer", action="store_true", help="Force song inference mode")
    c_play.add_argument("--queue", action="store_true", help="Add to shared jukebox queue instead of interrupting")
    c_play.add_argument("--next", action="store_true", help="Insert at top of queue when using --queue")
    c_play.add_argument("--dry-run", action="store_true", help="Resolve track without driving browser")

    c_ctrl = sub.add_parser("control", help="Send playback transport/volume/like/shuffle/repeat/speed/AV/autoplay/radio action")
    c_ctrl.add_argument("action", choices=list(VALID_PLAYBACK_ACTIONS))
    c_ctrl.add_argument("--position", type=int, default=None, help="Seek position in seconds")
    c_ctrl.add_argument("--delta", type=int, default=None, help="Rewind/forward delta in seconds")
    c_ctrl.add_argument("--volume", type=int, default=None, help="Volume percentage (0-100)")
    c_ctrl.add_argument("--repeat", default=None, choices=["off", "all", "one"])
    c_ctrl.add_argument("--rate", type=float, default=None, help="Playback speed (0.25 to 2.0)")
    c_ctrl.add_argument("--mode", default=None, choices=["song", "video", "toggle"], help="Song/Video toggle mode")
    c_ctrl.add_argument("--autoplay", default=None, choices=["true", "false"], help="YouTube Music Autoplay state")

    c_q = sub.add_parser("queue", help="Manage the Shared Intranet Jukebox Queue")
    q_sub = c_q.add_subparsers(dest="q_cmd", required=True)
    q_list = q_sub.add_parser("list", help="List queued tracks and YouTube Music Up Next")
    q_list.add_argument("--live", action="store_true", help="Refresh live YouTube Music queue from connected browser tab")
    q_sync = q_sub.add_parser("sync", help="Sync Shared Jukebox Queue with live YouTube Music queue")
    q_sync.add_argument("--direction", default="both", choices=["both", "pull", "push"])
    q_add = q_sub.add_parser("add", help="Search/infer and add track to queue")
    q_add.add_argument("query", nargs="+")
    q_add.add_argument("--next", action="store_true")
    q_up = q_sub.add_parser("upvote", help="Upvote a queued track")
    q_up.add_argument("item_id", type=int)
    q_rm = q_sub.add_parser("remove", help="Remove a queued track")
    q_rm.add_argument("item_id", type=int)
    q_sub.add_parser("clear", help="Clear queued tracks")

    c_pl = sub.add_parser("playlists", help="List, play, or remove YouTube Music playlists")
    pl_sub = c_pl.add_subparsers(dest="pl_cmd", required=True)
    pl_sub.add_parser("list", help="List library playlists")
    pl_play = pl_sub.add_parser("play", help="Play a playlist by ID or name")
    pl_play.add_argument("target", nargs="+")
    pl_play.add_argument("--shuffle", action="store_true")
    pl_del = pl_sub.add_parser("delete", help="Remove a user playlist (dry-run by default; pass --execute --confirm)")
    pl_del.add_argument("target", nargs="+")
    pl_del.add_argument("--execute", action="store_true", help="Actually execute removal instead of dry-run preview")
    pl_del.add_argument("--confirm", action="store_true", help="Explicit confirmation flag required with --execute")

    c_hist = sub.add_parser("history", help="Show local listening history")
    c_hist.add_argument("--query", default="")
    c_hist.add_argument("--limit", type=int, default=20)

    c_alias = sub.add_parser("alias", help="Save or list personal song aliases/clues")
    al_sub = c_alias.add_subparsers(dest="al_cmd", required=True)
    al_sub.add_parser("list", help="List saved aliases")
    al_set = al_sub.add_parser("save", help="Save a clue/nickname -> video_id alias")
    al_set.add_argument("--clue", required=True)
    al_set.add_argument("--video-id", required=True)
    al_set.add_argument("--title", default="")
    al_set.add_argument("--artist", default="")

    c_host = sub.add_parser("hosting", help="Local-Only / Intranet hosting & Studio dashboard controls")
    h_sub = c_host.add_subparsers(dest="h_cmd", required=True)
    h_sub.add_parser("status", help="Show hosting status")
    h_en = h_sub.add_parser("enable-intranet", help="Enable authenticated LAN jukebox sharing")
    h_en.add_argument("--policy", default=None, choices=["full_control", "jukebox_queue_only"])
    h_en.add_argument("--no-lan-volume", action="store_true")
    h_en.add_argument("--port", type=int, default=DEFAULT_DASHBOARD_PORT)
    h_dis = h_sub.add_parser("disable-intranet", help="Switch back to strict local_only (127.0.0.1)")
    h_dis.add_argument("--port", type=int, default=DEFAULT_DASHBOARD_PORT)
    h_pol = h_sub.add_parser("policy", help="Configure intranet guest permissions")
    h_pol.add_argument("--mode", default=None, choices=["full_control", "jukebox_queue_only"])
    h_pol.add_argument("--allow-volume", default=None, choices=["true", "false"])
    h_rot = h_sub.add_parser("rotate-token", help="Rotate Bearer token and sign out existing LAN guests")
    h_rot.add_argument("--port", type=int, default=DEFAULT_DASHBOARD_PORT)
    h_start = h_sub.add_parser("start", aliases=["serve"], help="Run Studio dashboard server in foreground")
    h_start.add_argument("--port", type=int, default=DEFAULT_DASHBOARD_PORT)
    h_open = h_sub.add_parser("open-dashboard", help=f"Open {CANONICAL_URL}/ as a native desktop app")
    h_open.add_argument("--port", type=int, default=DEFAULT_DASHBOARD_PORT)

    return p


def main(argv: list[str] | None = None) -> int:
    apply_current_process_identity(SERVICE_ID, SERVICE_NAME)
    parser = build_parser()
    args = parser.parse_args(argv)
    vault = MusicVault()
    ctrl = MusicController(vault)

    if args.cmd == "doctor":
        rep = ctrl.get_doctor_report()
        rep["hosting"] = get_hosting_status(vault.config_dir)
        rep["ecosystem"] = get_ecosystem_status()
        _print_json(rep)
        return 0
    if args.cmd == "connect":
        _print_json(ctrl.connect(browser_id=args.browser))
        return 0
    if args.cmd == "now":
        _print_json(ctrl.get_now_playing(live_refresh=not args.cached))
        return 0
    if args.cmd == "search":
        _print_json(ctrl.search_music(" ".join(args.query), filter_type=args.filter, limit=args.limit))
        return 0
    if args.cmd == "infer":
        _print_json(ctrl.infer_song(" ".join(args.clue), limit=args.limit, use_local_llm=not args.no_llm))
        return 0
    if args.cmd == "play":
        _print_json(
            ctrl.play_song(
                query=" ".join(args.query),
                video_id=args.video_id,
                playlist_id=args.playlist_id,
                infer=True if args.infer else None,
                queue_only=args.queue,
                play_next=args.next,
                requested_by="cli",
                client_origin="cli",
                dry_run=args.dry_run,
            )
        )
        return 0
    if args.cmd == "control":
        ap = None if args.autoplay is None else (args.autoplay == "true")
        _print_json(
            ctrl.control_playback(
                args.action,
                position_seconds=args.position,
                delta_seconds=args.delta,
                volume_percent=args.volume,
                repeat_mode=args.repeat,
                playback_rate=args.rate,
                playback_mode=args.mode,
                autoplay=ap,
                actor="cli",
                client_origin="cli",
            )
        )
        return 0
    if args.cmd == "queue":
        if args.q_cmd == "list":
            _print_json(ctrl.get_queue(live_refresh=bool(getattr(args, "live", False))))
        elif args.q_cmd == "sync":
            _print_json(ctrl.sync_queue(direction=args.direction))
        elif args.q_cmd == "add":
            _print_json(ctrl.play_song(query=" ".join(args.query), queue_only=True, play_next=args.next, requested_by="cli", client_origin="cli"))
        elif args.q_cmd == "upvote":
            _print_json({"queue_item": vault.queue_upvote(args.item_id)})
        elif args.q_cmd == "remove":
            _print_json({"removed": vault.queue_remove(args.item_id)})
        elif args.q_cmd == "clear":
            _print_json({"cleared": vault.queue_clear()})
        return 0
    if args.cmd == "playlists":
        if args.pl_cmd == "list":
            _print_json(ctrl.list_playlists())
        elif args.pl_cmd == "play":
            _print_json(ctrl.play_playlist(" ".join(args.target), shuffle=args.shuffle, requested_by="cli", client_origin="cli"))
        elif args.pl_cmd == "delete":
            _print_json(
                ctrl.delete_playlist(
                    " ".join(args.target),
                    dry_run=not args.execute,
                    confirm=bool(args.confirm),
                    actor="cli",
                    client_origin="cli",
                )
            )
        return 0
    if args.cmd == "history":
        _print_json({"history": vault.get_history(limit=args.limit, query=args.query)})
        return 0
    if args.cmd == "alias":
        if args.al_cmd == "list":
            _print_json({"aliases": vault.list_aliases()})
        elif args.al_cmd == "save":
            _print_json({"alias": vault.save_alias(alias_text=args.clue, video_id=args.video_id, title=args.title or args.video_id, artist=args.artist)})
        return 0
    if args.cmd == "hosting":
        if args.h_cmd == "status":
            _print_json(get_hosting_status(vault.config_dir))
        elif args.h_cmd == "enable-intranet":
            _print_json(
                enable_intranet(
                    vault.config_dir,
                    lan_control_mode=args.policy,
                    allow_lan_volume=False if args.no_lan_volume else None,
                    port=args.port,
                )
            )
        elif args.h_cmd == "disable-intranet":
            _print_json(disable_intranet(vault.config_dir, port=args.port))
        elif args.h_cmd == "policy":
            allow_v = None if args.allow_volume is None else (args.allow_volume == "true")
            _print_json(set_lan_policy(vault.config_dir, lan_control_mode=args.mode, allow_lan_volume=allow_v))
        elif args.h_cmd == "rotate-token":
            _print_json(rotate_token(vault.config_dir, port=args.port))
        elif args.h_cmd in ("start", "serve"):
            serve_dashboard(port=args.port, controller=ctrl)
        elif args.h_cmd == "open-dashboard":
            _print_json(open_dashboard_window(port=args.port))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
