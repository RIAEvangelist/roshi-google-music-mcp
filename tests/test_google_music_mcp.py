"""Comprehensive unit & HTTP integration tests for Roshi's Google Music MCP."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from google_music_mcp.cli import build_parser
from google_music_mcp.dashboard import build_dashboard_server
from google_music_mcp.hosting import (
    authorize_request,
    check_lan_action_allowed,
    disable_intranet,
    enable_intranet,
    get_hosting_status,
    rotate_token,
    set_lan_policy,
)
from google_music_mcp.inference import SongInferenceEngine, looks_like_clue, parse_clue_signals
from google_music_mcp.innertube import parse_duration_seconds, parse_innertube_search_response
from google_music_mcp.music_controller import MusicController, is_system_playlist_id
from google_music_mcp.server import mcp as fastmcp_server
from google_music_mcp.vault import MusicVault


def _make_vault(tmp_path: Path) -> MusicVault:
    return MusicVault(
        vault_dir=tmp_path / "vault",
        config_dir=tmp_path / "state",
        exports_dir=tmp_path / "exports",
        logs_dir=tmp_path / "logs",
    )


def test_vault_history_queue_and_aliases(tmp_path: Path) -> None:
    vault = _make_vault(tmp_path)

    # Record play & query history
    rec = vault.record_play(
        video_id="fJ9rUzIMcZQ",
        title="Bohemian Rhapsody",
        artist="Queen",
        album="A Night at the Opera",
        duration_text="5:55",
        duration_seconds=355,
        requested_by="host",
        inferred_from_clue="is this the real life is this just fantasy",
    )
    assert rec["video_id"] == "fJ9rUzIMcZQ"
    assert len(vault.get_history(query="Queen")) == 1

    # Shared Jukebox Queue ordering by votes & play_next
    q1 = vault.queue_add(video_id="vid_1", title="Track One", artist="Artist A", requested_by="Alice", client_origin="intranet")
    q2 = vault.queue_add(video_id="vid_2", title="Track Two", artist="Artist B", requested_by="Bob", client_origin="intranet")
    vault.queue_upvote(q2["id"], delta=3)
    listed = vault.queue_list()
    assert listed[0]["video_id"] == "vid_2"
    assert listed[0]["votes"] == 4

    nxt = vault.queue_pop_next()
    assert nxt is not None and nxt["video_id"] == "vid_2" and nxt["status"] == "playing"

    # Saved personal alias exact match
    vault.save_alias(
        alias_text="our road trip anthem",
        video_id="dQw4w9WgXcQ",
        title="Road Trip Classic",
        artist="Test Band",
    )
    hits = vault.search_vault("our road trip anthem")
    assert hits and hits[0]["video_id"] == "dQw4w9WgXcQ"
    assert hits[0]["matched_via"] == "vault_exact_alias"

    # Activity feed & stats
    vault.log_activity(actor="Alice", action="queue", detail="Track One", origin="intranet")
    assert vault.get_recent_activity(limit=5)[0]["actor"] == "Alice"
    stats = vault.get_stats()
    assert stats["history_count"] == 1
    assert stats["alias_count"] == 1


def test_innertube_search_parser() -> None:
    assert parse_duration_seconds("3:45") == 225
    assert parse_duration_seconds("1:02:05") == 3725
    assert parse_duration_seconds("bad") == 0

    sample_payload = {
        "contents": {
            "tabbedSearchResultsRenderer": {
                "tabs": [
                    {
                        "tabRenderer": {
                            "content": {
                                "sectionListRenderer": {
                                    "contents": [
                                        {
                                            "musicCardShelfRenderer": {
                                                "title": {"runs": [{"text": "Running Up That Hill (A Deal With God)"}]},
                                                "subtitle": {"runs": [{"text": "Song • Kate Bush • Hounds of Love • 4:59"}]},
                                                "onTap": {"watchEndpoint": {"videoId": "wp43OdtAAkM"}},
                                                "thumbnail": {
                                                    "musicThumbnailRenderer": {
                                                        "thumbnail": {
                                                            "thumbnails": [{"url": "https://img.example/thumb.jpg", "width": 226, "height": 226}]
                                                        }
                                                    }
                                                },
                                            }
                                        },
                                        {
                                            "musicShelfRenderer": {
                                                "contents": [
                                                    {
                                                        "musicResponsiveListItemRenderer": {
                                                            "flexColumns": [
                                                                {
                                                                    "musicResponsiveListItemFlexColumnRenderer": {
                                                                        "text": {"runs": [{"text": "Instant Crush"}]}
                                                                    }
                                                                },
                                                                {
                                                                    "musicResponsiveListItemFlexColumnRenderer": {
                                                                        "text": {"runs": [{"text": "Daft Punk • Random Access Memories • 5:37"}]}
                                                                    }
                                                                },
                                                            ],
                                                            "overlay": {
                                                                "musicItemThumbnailOverlayRenderer": {
                                                                    "content": {
                                                                        "musicPlayButtonRenderer": {
                                                                            "playNavigationEndpoint": {
                                                                                "watchEndpoint": {"videoId": "a5uQMwRMHcs"}
                                                                            }
                                                                        }
                                                                    }
                                                                }
                                                            },
                                                        }
                                                    }
                                                ]
                                            }
                                        },
                                    ]
                                }
                            }
                        }
                    }
                ]
            }
        }
    }

    parsed = parse_innertube_search_response(sample_payload)
    assert len(parsed) == 2
    assert parsed[0]["video_id"] == "wp43OdtAAkM"
    assert parsed[0]["artist"] == "Kate Bush"
    assert parsed[0]["duration_seconds"] == 299
    assert parsed[1]["video_id"] == "a5uQMwRMHcs"
    assert parsed[1]["artist"] == "Daft Punk"


def test_clue_detection_and_four_stage_song_inference(tmp_path: Path) -> None:
    assert looks_like_clue("that synth song from Stranger Things when Max runs from Vecna") is True
    assert looks_like_clue('the song that goes "is this the real life, is this just fantasy"') is True
    assert looks_like_clue("Daft Punk Instant Crush") is False

    sig = parse_clue_signals('play that 80s song from Stranger Things "running up that hill"')
    assert sig["quoted_lyrics"] == ["running up that hill"]
    assert "80s" in sig["eras"]

    vault = _make_vault(tmp_path)

    def fake_llm(clue: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        return (
            [
                {
                    "title": "Running Up That Hill",
                    "artist": "Kate Bush",
                    "album": "Hounds of Love",
                    "confidence": 0.94,
                    "reasoning": "Featured in Stranger Things Season 4 during Max's escape from Vecna.",
                }
            ],
            {"used": True, "model": "mock-local-llm", "candidates_proposed": 1},
        )

    def fake_yt(query: str, **kwargs: Any) -> list[dict[str, Any]]:
        return [
            {
                "video_id": "wp43OdtAAkM",
                "title": "Running Up That Hill (A Deal With God)",
                "artist": "Kate Bush",
                "album": "Hounds of Love",
                "duration": "4:59",
                "duration_seconds": 299,
                "thumbnail_url": "https://img.example/kate.jpg",
                "result_type": "song",
                "url": "https://music.youtube.com/watch?v=wp43OdtAAkM",
            }
        ]

    def fake_itunes(query: str, **kwargs: Any) -> list[dict[str, Any]]:
        return [{"title": "Running Up That Hill", "artist": "Kate Bush", "album": "Hounds of Love", "year": "1985"}]

    engine = SongInferenceEngine(
        vault,
        ytmusic_search_fn=fake_yt,
        itunes_search_fn=fake_itunes,
        llm_infer_fn=fake_llm,
    )
    res = engine.infer("that 80s synth song from Stranger Things when Max runs from Vecna")
    best = res["best_match"]
    assert best is not None
    assert best["video_id"] == "wp43OdtAAkM"
    assert best["confidence"] >= 0.9
    assert "roshi_local_llm" in best["matched_via"]
    assert "itunes_verified" in best["matched_via"]

    # High-confidence clue is cached in vault so second call resolves via Stage 1 exact alias!
    res2 = engine.infer("that 80s synth song from Stranger Things when Max runs from Vecna")
    assert res2["best_match"]["matched_via"] == ["vault_exact_alias"]


def test_hosting_and_intranet_jukebox_policies(tmp_path: Path) -> None:
    state_dir = tmp_path / "state"
    st0 = get_hosting_status(state_dir)
    assert st0["mode"] == "local_only"
    assert st0["bind_host"] == "127.0.0.1"
    assert "bearer_token" not in st0

    # LAN blocked when local_only
    ok, _ = authorize_request("192.168.1.44", {}, state_dir)
    assert ok is False

    # Enable Intranet in Party Jukebox mode
    st1 = enable_intranet(state_dir, lan_control_mode="jukebox_queue_only", allow_lan_volume=False)
    assert st1["mode"] == "intranet"
    assert st1["token_configured"] is True
    assert st1["lan_control_mode"] == "jukebox_queue_only"
    assert st1["allow_lan_volume"] is False

    # Party mode allows LAN guests to read & queue, but blocks transport, volume & host_only
    assert check_lan_action_allowed("read", is_loopback=False, state_dir=state_dir)[0] is True
    assert check_lan_action_allowed("queue", is_loopback=False, state_dir=state_dir)[0] is True
    assert check_lan_action_allowed("transport", is_loopback=False, state_dir=state_dir)[0] is False
    assert check_lan_action_allowed("volume", is_loopback=False, state_dir=state_dir)[0] is False
    assert check_lan_action_allowed("host_only", is_loopback=False, state_dir=state_dir)[0] is False
    assert check_lan_action_allowed("host_only", is_loopback=True, state_dir=state_dir)[0] is True

    # Switch to full_control
    st2 = set_lan_policy(state_dir, lan_control_mode="full_control", allow_lan_volume=True)
    assert st2["lan_control_mode"] == "full_control"
    assert check_lan_action_allowed("transport", is_loopback=False, state_dir=state_dir)[0] is True
    assert check_lan_action_allowed("volume", is_loopback=False, state_dir=state_dir)[0] is True

    old_preview = st2["token_preview"]
    st3 = rotate_token(state_dir)
    assert st3["token_configured"] is True
    assert st3["token_preview"] != old_preview

    st4 = disable_intranet(state_dir)
    assert st4["mode"] == "local_only"


def test_dashboard_http_endpoints_and_offline_qr(tmp_path: Path) -> None:
    vault = _make_vault(tmp_path)

    def fake_yt(query: str, **kwargs: Any) -> list[dict[str, Any]]:
        return [
            {
                "video_id": "testVid123",
                "title": "Test Song",
                "artist": "Test Artist",
                "album": "Test Album",
                "duration": "3:30",
                "duration_seconds": 210,
                "thumbnail_url": "",
                "result_type": "song",
                "url": "https://music.youtube.com/watch?v=testVid123",
            }
        ]

    engine = SongInferenceEngine(vault, ytmusic_search_fn=fake_yt, itunes_search_fn=lambda *a, **k: [], llm_infer_fn=lambda q: ([], {"used": False}))
    ctrl = MusicController(vault, inference_engine=engine, ytmusic_search_fn=fake_yt)
    ctrl._try_get_live_cookies = lambda: []  # type: ignore[method-assign]
    httpd, port, _ = build_dashboard_server(port=0, controller=ctrl, bind_host="127.0.0.1")
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    base = f"http://127.0.0.1:{port}"

    try:
        # Health & static PWA / assets
        with opener.open(f"{base}/api/v1/health", timeout=3) as r:
            health = json.loads(r.read().decode())
            assert health["status"] == "ok"
            assert health["canonical_url"] == "https://roshi.music.local/"

        with opener.open(f"{base}/", timeout=3) as r:
            html = r.read().decode()
            assert "Roshi's Google Music" in html
            assert "mokugyo.png" in html
            assert "Theater" in html

        with opener.open(f"{base}/manifest.webmanifest", timeout=3) as r:
            man = json.loads(r.read().decode())
            assert man["name"] == "Roshi's Google Music"

        with opener.open(f"{base}/assets/logo.png", timeout=3) as r:
            assert r.status == 200
            assert r.read(8).startswith(b"\x89PNG")

        # Inference endpoint
        req = urllib.request.Request(
            f"{base}/api/v1/infer",
            data=json.dumps({"clue": "that song about testing"}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(req, timeout=3) as r:
            inf = json.loads(r.read().decode())
            assert inf["best_match"]["video_id"] == "testVid123"

        # Queue add + upvote
        req_q = urllib.request.Request(
            f"{base}/api/v1/queue/add",
            data=json.dumps({"video_id": "testVid123", "title": "Test Song", "artist": "Test Artist", "requested_by": "Sam"}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(req_q, timeout=3) as r:
            q_added = json.loads(r.read().decode())["queue_item"]
            assert q_added["requested_by"] == "Sam"

        # Enable intranet & verify offline QR SVG endpoint
        req_en = urllib.request.Request(
            f"{base}/api/v1/hosting",
            data=json.dumps({"action": "enable_intranet"}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(req_en, timeout=3) as r:
            h_res = json.loads(r.read().decode())
            assert h_res["mode"] == "intranet"

        with opener.open(f"{base}/api/v1/hosting/share", timeout=3) as r:
            share = json.loads(r.read().decode())
            assert share["intranet_enabled"] is True
            assert "<svg" in (share.get("mdns_qr_svg") or share.get("qr_svg") or "")
            assert "#pair=" in (share.get("mdns_share_url") or share.get("ip_share_url") or share.get("share_url") or "")
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_mcp_tool_surface_and_cli_parser() -> None:
    tool_mgr = getattr(fastmcp_server, "_tool_manager", None)
    if tool_mgr is not None and hasattr(tool_mgr, "_tools"):
        tool_names = set(tool_mgr._tools.keys())
    else:
        import asyncio
        tool_names = {t.name for t in asyncio.run(fastmcp_server.list_tools())}
    expected = {
        "music_doctor",
        "connect_music_browser",
        "get_now_playing",
        "control_playback",
        "search_music",
        "infer_song",
        "play_song",
        "manage_queue",
        "list_playlists",
        "play_playlist",
        "delete_playlist",
        "manage_history_and_aliases",
        "manage_hosting",
        "open_dashboard",
    }
    assert expected.issubset(tool_names)

    parser = build_parser()
    ns = parser.parse_args(["infer", "hello", "darkness", "my", "old", "friend"])
    assert ns.cmd == "infer"
    assert ns.clue == ["hello", "darkness", "my", "old", "friend"]

    ns_del = parser.parse_args(["playlists", "delete", "PLabc123", "--execute", "--confirm"])
    assert ns_del.cmd == "playlists" and ns_del.pl_cmd == "delete" and ns_del.execute is True and ns_del.confirm is True


def test_playlist_deletion_safety_and_host_only(tmp_path: Path) -> None:
    vault = _make_vault(tmp_path)
    ctrl = MusicController(vault)

    # System playlists protected
    assert is_system_playlist_id("LM") is True
    assert is_system_playlist_id("SE") is True
    assert is_system_playlist_id("RDCLAK5uy_abc") is True
    assert is_system_playlist_id("PL1234567890") is False

    # Mock list_playlists + live execution
    ctrl.list_playlists = lambda: {  # type: ignore[method-assign]
        "status": "ok",
        "playlists": [
            {"playlist_id": "LM", "title": "Liked Music", "removable": False},
            {"playlist_id": "PLtest999", "title": "Road Trip Mix", "removable": True},
        ],
    }

    # Protected system playlist cannot be deleted
    prot = ctrl.delete_playlist("LM", dry_run=False, confirm=True)
    assert prot["status"] == "protected"

    # Dry-run preview by default (even when resolving by title!)
    prev = ctrl.delete_playlist("Road Trip Mix")
    assert prev["status"] == "dry_run"
    assert prev["playlist_id"] == "PLtest999"
    assert prev["requires_confirmation"] is True

    # Missing confirm stays dry_run
    prev2 = ctrl.delete_playlist("PLtest999", dry_run=False, confirm=False)
    assert prev2["status"] == "dry_run"

    # Confirmed live delete succeeds & logs activity
    ctrl._run_on_music_page = lambda fn, **kw: ({"ok": True, "method": "innertube_playlist_delete"}, "twin_bridge")  # type: ignore[method-assign]
    deleted = ctrl.delete_playlist("Road Trip Mix", dry_run=False, confirm=True)
    assert deleted["status"] == "deleted"
    assert deleted["playlist_id"] == "PLtest999"
    assert vault.get_recent_activity(limit=5)[0]["action"] == "delete_playlist"

    # Dashboard endpoint enforces host_only + dry_run preview
    httpd, port, _ = build_dashboard_server(port=0, controller=ctrl, bind_host="127.0.0.1")
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/v1/playlists/delete",
            data=json.dumps({"playlist_id": "PLtest999", "confirm": True}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(req, timeout=3) as r:
            res = json.loads(r.read().decode())
            assert res["status"] == "deleted"
    finally:
        httpd.shutdown()
        httpd.server_close()
