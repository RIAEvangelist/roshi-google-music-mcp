"""Roshi's Google Music Sanctuary Studio — Local HTTP/REST/SSE API & Multi-Column Intranet Jukebox Dashboard.

Canonical URL: `https://roshi.music.local/` (default loopback port `8803`, on-demand `auto_start=False`).
Features:
  - Resizable & independently collapsible Left and Right rails (`localStorage` persisted, double-click reset).
  - Theater Mode (`T`) and Immersive Fullscreen Mode (`F`, `Esc` exit), ignored inside text inputs.
  - Animated Zen Mokugyo & Mallet loader (`/assets/mokugyo.png` + `/assets/mokugyo-mallet.png`).
  - Hero Now Playing deck with album art glow, live scrubber, transport controls, volume, Shuffle/Repeat/Like.
  - Dual-Mode Search + ✨ 4-Stage Song Inference Bar (lyrics, movie scenes, vibes, descriptions) with confidence badges.
  - Real-time Server-Sent Events (`GET /api/v1/events`) keeping desktop and intranet phone remotes synced live.
  - Local-Only default + Opt-In Intranet (LAN) Sharing via offline SVG QR, single-label mDNS, Bearer/HttpOnly cookie,
    and host-controlled `Full Control` vs `Party Jukebox (Queue & Upvote Only)` policy.
"""

from __future__ import annotations

import json
import mimetypes
import queue
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from . import CANONICAL_HOSTNAME, CANONICAL_URL, DEFAULT_DASHBOARD_PORT, SERVICE_ID, SERVICE_NAME, __version__
from .desktop_app import (
    SERVICE_WORKER_JS,
    build_web_manifest,
    get_app_install_status,
    mark_app_install_state,
    open_dashboard_window,
)
from .hosting import (
    authorize_request,
    check_lan_action_allowed,
    disable_intranet,
    enable_intranet,
    get_hosting_status,
    is_loopback_request,
    load_hosting_config,
    rotate_token,
    set_lan_policy,
)
from .lan_share import bind_http_server_with_fallback, wrap_handler_with_lan_share
from .live_browser import (
    bring_browser_window_to_front,
    discover_system_browsers,
    open_remote_debugging_setup,
    save_preferred_browser,
)
from .music_controller import MusicController
from .roshi_ecosystem import get_ecosystem_status, register_with_server_manager
from .vault import MusicVault

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"

DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover" />
<meta name="theme-color" content="#08101c" />
<title>Roshi's Google Music MCP — Live DJ &amp; Intranet Jukebox Studio</title>
<script>
(function(){var s=["en","es","fr","de","ja","zh","ko","pt","ar","hi"];function n(t){if(!t)return"";var b=String(t).trim().toLowerCase().split(/[-_]/)[0];return s.indexOf(b)!==-1?b:"";}var c="";try{c=n(new URLSearchParams(location.search).get("lang"));}catch(_){}if(!c){try{c=n(localStorage.getItem("roshi_music_locale"));}catch(_){}}if(!c){var l=navigator.languages&&navigator.languages.length?navigator.languages:[navigator.language||"en"];for(var i=0;i<l.length;i++){c=n(l[i]);if(c)break;}}c=c||"en";document.documentElement.lang=c;document.documentElement.dir=c==="ar"?"rtl":"ltr";})();
</script>
<link rel="icon" type="image/png" href="/assets/logo.png" />
<link rel="manifest" href="/manifest.webmanifest" />
<style>
  :root {
    --bg: #08101c;
    --panel: #0d1728;
    --panel-2: #122036;
    --panel-3: #172944;
    --border: rgba(212, 168, 83, 0.24);
    --border-soft: rgba(148, 163, 184, 0.16);
    --gold: #d4a853;
    --gold-hi: #f5d380;
    --cyan: #38bdf8;
    --ruby: #e11d48;
    --green: #34d399;
    --red: #f87171;
    --text: #e8eef7;
    --muted: #93a4bd;
    --left-w: 262px;
    --right-w: 346px;
  }
  * { box-sizing: border-box; }
  html, body {
    margin: 0; padding: 0; height: 100%; overflow: hidden; overflow-x: clip;
    background: var(--bg); color: var(--text);
    font: 14px/1.45 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  }
  .sr-only {
    position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px;
    overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; border: 0;
  }
  .skip-link {
    position: absolute; left: -9999px; top: 8px; z-index: 2000;
    background: var(--gold); color: #08101c; padding: 10px 16px;
    border-radius: 8px; font-weight: 800; text-decoration: none;
  }
  .skip-link:focus { left: 12px; outline: 2px solid var(--cyan); outline-offset: 2px; }
  [dir="rtl"] .skip-link { left: auto; right: -9999px; }
  [dir="rtl"] .skip-link:focus { left: auto; right: 12px; }
  :focus-visible { outline: 2px solid var(--cyan); outline-offset: 2px; }
  .center-pane:focus { outline: none; }
  .lang-select {
    background: var(--panel-2); color: var(--text); border: 1px solid var(--border);
    border-radius: 8px; padding: 5px 8px; font: 600 12px/1.2 inherit; cursor: pointer;
  }
  .app-shell { display: flex; flex-direction: column; block-size: 100dvh; inline-size: 100%; max-inline-size: 100%; overflow-x: clip; }
  .topbar {
    height: 54px; flex: 0 0 54px; display: flex; align-items: center; justify-content: space-between;
    padding: 0 14px; background: linear-gradient(90deg, #091323, #111c33);
    border-bottom: 1px solid var(--border); gap: 10px; z-index: 20; min-inline-size: 0;
  }
  .brand { display: flex; align-items: center; gap: 10px; min-width: 0; }
  .brand img { width: 32px; height: 32px; object-fit: contain; flex: 0 0 auto; }
  .brand h1 { font-size: 15px; margin: 0; font-weight: 700; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .pill {
    display: inline-flex; align-items: center; gap: 6px; padding: 3px 9px; border-radius: 999px;
    font-size: 11px; font-weight: 700; border: 1px solid var(--border); background: rgba(212,168,83,0.12); color: var(--gold);
    white-space: nowrap;
  }
  .pill.cyan { border-color: rgba(56,189,248,0.45); background: rgba(56,189,248,0.12); color: var(--cyan); }
  .pill.ok { border-color: rgba(52,211,153,0.45); background: rgba(52,211,153,0.12); color: var(--green); }
  .pill.ruby { border-color: rgba(225,29,72,0.5); background: rgba(225,29,72,0.16); color: #fda4af; }
  .toolbar { display: flex; align-items: center; gap: 6px; flex-wrap: nowrap; }
  button, .btn {
    background: var(--panel-2); color: var(--text); border: 1px solid var(--border-soft);
    border-radius: 8px; padding: 6px 11px; font: 600 12px/1.2 inherit; cursor: pointer;
    transition: border-color 0.15s, background 0.15s, transform 0.1s;
    display: inline-flex; align-items: center; justify-content: center; gap: 6px;
  }
  button:hover:not(:disabled) { border-color: var(--gold); background: var(--panel-3); }
  button:disabled { opacity: 0.45; cursor: not-allowed; }
  button.primary { background: linear-gradient(135deg, #e11d48, #be123c); border-color: rgba(251,113,133,0.55); color: #fff; }
  button.primary:hover:not(:disabled) { filter: brightness(1.08); }
  button.gold { background: rgba(212,168,83,0.16); border-color: var(--gold); color: var(--gold-hi); }
  button.cyan { background: rgba(56,189,248,0.14); border-color: rgba(56,189,248,0.5); color: var(--cyan); }
  button.active { border-color: var(--cyan); color: var(--cyan); background: rgba(56,189,248,0.16); }
  button.icon-btn { width: 34px; height: 34px; padding: 0; border-radius: 999px; font-size: 14px; }
  button.play-main { width: 52px; height: 52px; border-radius: 999px; font-size: 20px; background: linear-gradient(135deg, var(--gold), #b98932); color: #08101c; border-color: var(--gold-hi); box-shadow: 0 8px 24px rgba(212,168,83,0.32); }
  button.play-main:hover:not(:disabled) { transform: scale(1.04); filter: brightness(1.06); }

  /* Multi-column Studio Workspace */
  .workspace { flex: 1 1 auto; display: flex; min-height: 0; overflow: hidden; }
  .rail {
    background: var(--panel); display: flex; flex-direction: column; min-height: 0; overflow: hidden;
    transition: width 0.18s ease, min-width 0.18s ease;
  }
  .rail.left { width: var(--left-w); min-width: 180px; max-width: 420px; border-right: 1px solid var(--border-soft); flex: 0 0 auto; }
  .rail.right { width: var(--right-w); min-width: 220px; max-width: 520px; border-left: 1px solid var(--border-soft); flex: 0 0 auto; }
  .rail.collapsed { width: 0 !important; min-width: 0 !important; border: none !important; opacity: 0; pointer-events: none; }
  .splitter {
    width: 5px; cursor: col-resize; background: transparent; flex: 0 0 5px; position: relative; z-index: 5;
  }
  .splitter:hover, .splitter.dragging { background: rgba(212,168,83,0.45); }
  .splitter.hidden { display: none; }
  .center-pane {
    flex: 1 1 auto; min-width: 0; display: flex; flex-direction: column; min-height: 0; overflow: hidden;
    background: radial-gradient(circle at 22% 8%, rgba(225,29,72,0.08), transparent 42%),
                radial-gradient(circle at 82% 14%, rgba(56,189,248,0.08), transparent 44%),
                var(--bg);
  }
  .rail-head {
    padding: 12px 14px; border-bottom: 1px solid var(--border-soft); display: flex; align-items: center; justify-content: space-between;
    font-size: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.7px; color: var(--gold);
  }
  .rail-body { flex: 1 1 auto; overflow-y: auto; padding: 10px; min-height: 0; }

  /* Left Navigation */
  .nav-item {
    width: 100%; justify-content: flex-start; padding: 9px 11px; margin-bottom: 4px;
    background: transparent; border: 1px solid transparent; border-radius: 9px; font-size: 13px; color: var(--text);
  }
  .nav-item:hover { background: rgba(255,255,255,0.04); border-color: var(--border-soft); }
  .nav-item.active { background: rgba(212,168,83,0.14); border-color: var(--border); color: var(--gold-hi); }
  .section-lbl { font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.6px; color: var(--muted); margin: 14px 6px 6px; }

  /* Top Search + Song Inference Bar inside Center Stage */
  .search-dock {
    padding: 12px 16px; border-bottom: 1px solid var(--border-soft); background: rgba(13,23,40,0.78);
    display: flex; flex-direction: column; gap: 8px; flex: 0 0 auto; inline-size: 100%;
  }
  .search-row { display: flex; gap: 8px; align-items: center; inline-size: 100%; }
  .search-input {
    flex: 1 1 auto; min-inline-size: 0; inline-size: 100%; background: #070e19; color: var(--text); border: 1px solid var(--border-soft);
    border-radius: 10px; padding: 10px 13px; font: 14px/1.3 inherit; outline: none;
  }
  .search-input:focus { border-color: var(--gold); box-shadow: 0 0 0 2px rgba(212,168,83,0.18); }
  .mode-tabs { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
  .mode-chip {
    font-size: 11px; padding: 4px 10px; border-radius: 999px; border: 1px solid var(--border-soft);
    background: rgba(255,255,255,0.03); color: var(--muted); cursor: pointer; font-weight: 600;
  }
  .mode-chip.active { border-color: var(--gold); color: var(--gold-hi); background: rgba(212,168,83,0.14); }
  .mode-chip.infer.active { border-color: var(--cyan); color: var(--cyan); background: rgba(56,189,248,0.14); }

  /* Center Scrollable Stage */
  .stage-body { flex: 1 1 auto; overflow-y: auto; padding: 18px; min-height: 0; }
  .view { display: none; }
  .view.active { display: block; }

  /* Now Playing Hero Card */
  .hero-deck {
    background: linear-gradient(145deg, rgba(18,32,54,0.92), rgba(9,18,34,0.96));
    border: 1px solid var(--border); border-radius: 18px; padding: 20px;
    display: grid; grid-template-columns: 188px 1fr; gap: 22px; align-items: center;
    box-shadow: 0 18px 48px rgba(0,0,0,0.42);
  }
  .art-wrap {
    width: 188px; height: 188px; border-radius: 14px; overflow: hidden; position: relative;
    background: linear-gradient(135deg, #16243d, #0a1324); border: 1px solid var(--border);
    display: flex; align-items: center; justify-content: center; box-shadow: 0 12px 32px rgba(0,0,0,0.5);
  }
  .art-wrap img { width: 100%; height: 100%; object-fit: cover; }
  .art-wrap img.placeholder { width: 110px; height: 110px; object-fit: contain; opacity: 0.92; }
  .np-meta { min-width: 0; }
  .np-kicker { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 6px; }
  .np-title { font-size: 24px; font-weight: 800; margin: 0; line-height: 1.2; color: #fff; }
  .np-artist { font-size: 15px; color: var(--gold-hi); margin: 4px 0 0; font-weight: 600; }
  .np-album { font-size: 12px; color: var(--muted); margin: 2px 0 0; }
  .np-clue {
    margin-top: 8px; padding: 6px 10px; border-radius: 8px; font-size: 12px;
    background: rgba(56,189,248,0.1); border: 1px solid rgba(56,189,248,0.3); color: #bae6fd;
  }
  .scrubber-row { display: flex; align-items: center; gap: 10px; margin-top: 16px; }
  .scrubber-row input[type="range"] { flex: 1 1 auto; accent-color: var(--gold); cursor: pointer; }
  .time-lbl { font-size: 11px; color: var(--muted); font-variant-numeric: tabular-nums; min-width: 40px; }
  .transport-row { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-top: 14px; flex-wrap: wrap; }
  .transport-group { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; justify-content: center; }
  .vol-group { display: flex; align-items: center; gap: 8px; min-width: 150px; }
  .vol-group input[type="range"] { width: 100px; accent-color: var(--cyan); cursor: pointer; }
  .parity-bar { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; margin-top: 12px; }
  .av-switch {
    display: inline-flex; border-radius: 999px; background: rgba(7,14,25,0.85);
    border: 1px solid var(--border-soft); padding: 2px; gap: 2px;
  }
  .av-switch button {
    border: none; border-radius: 999px; padding: 4px 10px; font-size: 11px; background: transparent; color: var(--muted);
  }
  .av-switch button.active { background: rgba(212,168,83,0.22); color: var(--gold-hi); }
  #btnLike.active { border-color: var(--green); color: var(--green); background: rgba(52,211,153,0.18); box-shadow: 0 0 0 1px rgba(52,211,153,0.35); }
  #btnDislike.active { border-color: var(--ruby); color: #fda4af; background: rgba(225,29,72,0.22); box-shadow: 0 0 0 1px rgba(225,29,72,0.35); }
  .lyrics-box {
    white-space: pre-wrap; font-size: 14px; line-height: 1.7; color: var(--text);
    max-block-size: 420px; overflow-y: auto; overscroll-behavior: contain; padding: 6px 2px;
  }
  dialog.studio-dialog {
    background: var(--panel); color: var(--text); border: 1px solid var(--gold);
    border-radius: 16px; max-inline-size: 440px; inline-size: calc(100% - 28px);
    padding: 18px; box-shadow: 0 24px 64px rgba(0,0,0,0.7);
  }
  dialog.studio-dialog:modal { overscroll-behavior: contain; }
  dialog.studio-dialog::backdrop {
    background: rgba(4,8,16,0.74); overflow: hidden; overscroll-behavior: contain;
  }
  .studio-toast {
    position: fixed; inset-block-end: 70px; inset-inline-start: 50%; transform: translateX(-50%);
    background: rgba(13,23,40,0.96); border: 1px solid var(--gold); color: var(--gold-hi);
    padding: 7px 14px; border-radius: 999px; font-size: 12px; font-weight: 700;
    box-shadow: 0 10px 30px rgba(0,0,0,0.5); z-index: 80; opacity: 0; pointer-events: none;
    transition: opacity 0.18s ease;
  }
  .studio-toast.show { opacity: 1; }

  /* Cards & Track Rows */
  .card {
    background: var(--panel); border: 1px solid var(--border-soft); border-radius: 14px; padding: 14px; margin-top: 14px;
  }
  .card h3 { margin: 0 0 10px; font-size: 14px; color: var(--gold); display: flex; align-items: center; justify-content: space-between; gap: 8px; }
  .track-row {
    display: flex; align-items: center; gap: 11px; padding: 9px 10px; border-radius: 10px;
    border: 1px solid transparent; transition: background 0.14s, border-color 0.14s;
  }
  .track-row:hover { background: rgba(255,255,255,0.04); border-color: var(--border-soft); }
  .track-thumb {
    width: 44px; height: 44px; border-radius: 8px; object-fit: cover; flex: 0 0 44px;
    background: #0a1426; border: 1px solid var(--border-soft);
  }
  .track-info { flex: 1 1 auto; min-width: 0; }
  .track-title { font-weight: 700; font-size: 13px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .track-sub { font-size: 12px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .track-reason { font-size: 11px; color: #7dd3fc; margin-top: 2px; }
  .track-actions { display: flex; align-items: center; gap: 6px; flex: 0 0 auto; }

  /* Queue & Activity in Right Rail */
  .q-item {
    background: var(--panel-2); border: 1px solid var(--border-soft); border-radius: 10px;
    padding: 9px 10px; margin-bottom: 8px; display: flex; flex-direction: column; gap: 6px;
  }
  .q-item.playing { border-color: var(--gold); background: rgba(212,168,83,0.1); }
  .track-row.playing { border-color: var(--gold); background: rgba(212,168,83,0.1); }
  .q-top { display: flex; align-items: center; gap: 9px; }
  .q-foot { display: flex; align-items: center; justify-content: space-between; font-size: 11px; color: var(--muted); gap: 6px; }
  .q-sync-banner {
    display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap;
    padding: 8px 10px; border-radius: 10px; margin-bottom: 10px;
    background: rgba(56,189,248,0.08); border: 1px solid rgba(56,189,248,0.24); font-size: 12px; color: var(--muted);
  }
  .q-badge {
    display: inline-flex; align-items: center; justify-content: center; min-inline-size: 18px; block-size: 18px;
    padding: 0 5px; border-radius: 999px; font-size: 10px; font-weight: 800;
    background: var(--gold); color: #08101c; margin-inline-start: 4px;
  }
  .inline-queue-card { display: none; }
  body.right-collapsed .inline-queue-card,
  body.theater-mode .inline-queue-card,
  body.fullscreen-mode .inline-queue-card { display: block; }
  .act-item { font-size: 12px; padding: 6px 0; border-bottom: 1px solid rgba(148,163,184,0.1); color: var(--muted); }
  .act-item strong { color: var(--text); }

  /* Intranet Share & Browser Cards */
  .share-grid { display: grid; grid-template-columns: 220px 1fr; gap: 18px; align-items: start; }
  .qr-box {
    background: #fff; border-radius: 14px; padding: 12px; width: 220px; height: 220px;
    display: flex; align-items: center; justify-content: center;
  }
  .qr-box svg { width: 100%; height: 100%; }
  .browser-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(185px, 1fr)); gap: 10px; border: none; padding: 0; margin: 10px 0; }
  .browser-card {
    background: var(--panel-2); border: 1px solid var(--border-soft); border-radius: 12px;
    padding: 12px; cursor: pointer; display: flex; flex-direction: column; gap: 6px; transition: border-color 0.15s;
  }
  .browser-card.selected { border-color: var(--gold); background: rgba(212,168,83,0.12); box-shadow: 0 0 0 1px var(--gold); }
  .browser-card input { display: none; }

  /* Zen Mokugyo & Mallet Loader */
  .mokugyo-loader {
    display: none; align-items: center; justify-content: center; gap: 14px; padding: 18px;
    border-radius: 14px; background: rgba(13,23,40,0.92); border: 1px solid var(--border); margin: 12px 0;
  }
  .mokugyo-loader.show { display: flex; }
  .mokugyo-stage { position: relative; width: 64px; height: 64px; flex: 0 0 64px; }
  .mokugyo-drum { width: 56px; height: 56px; position: absolute; left: 4px; bottom: 0; object-fit: contain; animation: mokuPulse 1.1s ease-in-out infinite; }
  .mokugyo-mallet { width: 42px; height: 42px; position: absolute; right: -4px; top: -4px; transform-origin: 85% 85%; object-fit: contain; animation: malletTap 1.1s ease-in-out infinite; }
  .mokugyo-ring {
    position: absolute; inset: 4px; border-radius: 50%; border: 2px solid var(--gold); opacity: 0;
    animation: mokuRipple 1.1s ease-out infinite; pointer-events: none;
  }
  @keyframes malletTap {
    0%, 100% { transform: rotate(22deg); }
    42% { transform: rotate(-16deg); }
    55% { transform: rotate(10deg); }
  }
  @keyframes mokuPulse {
    0%, 38%, 100% { transform: scale(1); }
    46% { transform: scale(1.06, 0.95); }
  }
  @keyframes mokuRipple {
    0%, 40% { opacity: 0; transform: scale(0.75); }
    48% { opacity: 0.75; border-color: var(--gold); }
    100% { opacity: 0; transform: scale(1.45); border-color: var(--cyan); }
  }

  /* Theater & Immersive Fullscreen Modes */
  body.theater-mode .rail, body.theater-mode .splitter { display: none !important; }
  body.fullscreen-mode .rail, body.fullscreen-mode .splitter { display: none !important; }
  .fs-exit-banner {
    display: none; position: fixed; bottom: 16px; right: 16px; z-index: 60;
    background: rgba(8,16,28,0.92); border: 1px solid var(--gold); border-radius: 999px; padding: 6px 12px;
  }
  body.fullscreen-mode .fs-exit-banner, body.theater-mode .fs-exit-banner { display: inline-flex; gap: 8px; align-items: center; }

  /* PWA Install Modal */
  .modal-backdrop {
    display: none; position: fixed; inset: 0; z-index: 90; background: rgba(4,8,16,0.72);
    align-items: center; justify-content: center; padding: 20px;
  }
  .modal-backdrop.open { display: flex; }
  .modal-card {
    background: var(--panel); border: 1px solid var(--gold); border-radius: 16px; max-width: 440px; width: 100%;
    padding: 20px; box-shadow: 0 24px 64px rgba(0,0,0,0.65);
  }

  /* Mobile Phone Remote Responsive Bar */
  .mobile-tabs { display: none; }
  @media (max-width: 900px) {
    .rail.left, .rail.right, .splitter { display: none !important; }
    .topbar { padding: 0 10px; gap: 6px; }
    .brand { flex: 1 1 auto; min-inline-size: 0; gap: 8px; }
    .brand h1 { font-size: 14px; }
    #hostModePill { display: none; }
    .search-dock { padding: 8px 0; gap: 8px; inline-size: 100%; }
    .search-row { flex-wrap: wrap; gap: 8px; inline-size: 100%; }
    .search-row .search-input {
      flex: 1 0 100%; inline-size: 100%; min-inline-size: 0;
      border-radius: 0; border-inline: none; padding: 12px 14px; font-size: 16px;
    }
    .search-row button { flex: 1 1 0; min-block-size: 40px; }
    .search-row button:first-of-type { margin-inline-start: 10px; }
    .search-row button:last-of-type { margin-inline-end: 10px; }
    .mode-tabs {
      padding-inline: 10px; flex-wrap: nowrap; overflow-x: auto;
      overscroll-behavior-x: contain; scrollbar-width: none;
    }
    .mode-tabs::-webkit-scrollbar { display: none; }
    .mode-chip { flex: 0 0 auto; white-space: nowrap; }
    #searchHint { display: none; }
    .stage-body { padding: 12px 10px; }
    .hero-deck { grid-template-columns: 1fr; text-align: center; padding: 16px 14px; gap: 14px; }
    .art-wrap { margin: 0 auto; width: 152px; height: 152px; }
    .np-kicker, .transport-row, .parity-bar { justify-content: center; }
    .share-grid { grid-template-columns: 1fr; }
    .inline-queue-card { display: block; }
    .mobile-tabs {
      display: flex; flex: 0 0 58px; border-top: 1px solid var(--border); background: #091323;
      justify-content: space-around; align-items: center; padding-bottom: env(safe-area-inset-bottom);
    }
    .mobile-tabs button { flex: 1 1 0; border: none; background: transparent; border-radius: 0; height: 100%; font-size: 12px; padding: 0 4px; }
    .mobile-tabs button.active { color: var(--gold-hi); background: rgba(212,168,83,0.12); }
    .hide-mobile { display: none !important; }
    .toolbar { gap: 4px; }
    #btnConnectTop { padding: 6px 8px; font-size: 11px; white-space: nowrap; }
    #dashLangSelect { padding: 4px 6px; font-size: 11px; max-width: 88px; }
  }
  @media (prefers-reduced-motion: reduce) {
    *, *::before, *::after {
      animation-duration: 0.01ms !important;
      animation-iteration-count: 1 !important;
      transition-duration: 0.01ms !important;
    }
  }
  @media (forced-colors: active) {
    .skip-link, button, .btn, .card, .q-item, .modal-card, dialog.studio-dialog, .lang-select {
      border: 1px solid ButtonText;
    }
  }
</style>
</head>
<body>
<a class="skip-link" href="#main-content" id="dashSkipLink">Skip to main content</a>
<div class="app-shell">
  <header class="topbar" role="banner">
    <div class="brand">
      <img src="/assets/logo.png" alt="Roshi Google Music" />
      <h1 id="dashBrandTitle">Roshi's Google Music</h1>
      <span id="hostModePill" class="pill">LOCAL ONLY</span>
      <span id="connPill" class="pill cyan" role="status" aria-live="polite">Checking…</span>
      <span id="partyPill" class="pill ruby" style="display:none;">PARTY JUKEBOX</span>
    </div>
    <div class="toolbar">
      <select id="dashLangSelect" class="lang-select" aria-label="Language">
        <option value="en">English</option>
        <option value="es">Español</option>
        <option value="fr">Français</option>
        <option value="de">Deutsch</option>
        <option value="ja">日本語</option>
        <option value="zh">中文</option>
        <option value="ko">한국어</option>
        <option value="pt">Português</option>
        <option value="ar">العربية</option>
        <option value="hi">हिन्दी</option>
      </select>
      <button id="btnToggleLeft" class="hide-mobile" title="Toggle Left Rail" aria-label="Toggle Left Rail">◧</button>
      <button id="btnToggleRight" class="hide-mobile" title="Toggle Queue Rail" aria-label="Toggle Queue Rail">◨</button>
      <button id="btnTheater" class="hide-mobile" title="Theater Mode (T)">Theater</button>
      <button id="btnFullscreen" class="hide-mobile" title="Immersive Fullscreen (F)">Fullscreen</button>
      <button id="btnInstallApp" class="gold" style="display:none;">Install App</button>
      <button id="btnConnectTop" class="primary">Connect Music</button>
    </div>
  </header>

  <div class="workspace">
    <!-- Left Navigation Rail -->
    <aside id="leftRail" class="rail left" aria-label="Studio Navigation and Vault Stats">
      <div class="rail-head">
        <span>Sanctuary Studio</span>
        <button id="btnCollapseLeft" title="Collapse left rail" aria-label="Collapse left rail" style="padding:2px 7px;">‹</button>
      </div>
      <div class="rail-body">
        <div role="tablist" aria-label="Studio Views">
          <button type="button" class="nav-item active" id="navBtn-now" role="tab" aria-selected="true" aria-controls="view-now" tabindex="0" data-view="now">🎵 Now Playing &amp; Search</button>
          <button type="button" class="nav-item" id="navBtn-queue" role="tab" aria-selected="false" aria-controls="view-queue" tabindex="-1" data-view="queue">📋 Queue &amp; Up Next <span id="navQueueCount" class="pill" style="margin-left:auto;padding:1px 6px;">0</span></button>
          <button type="button" class="nav-item" id="navBtn-playlists" role="tab" aria-selected="false" aria-controls="view-playlists" tabindex="-1" data-view="playlists">📀 Library Playlists</button>
          <button type="button" class="nav-item" id="navBtn-history" role="tab" aria-selected="false" aria-controls="view-history" tabindex="-1" data-view="history">📜 History &amp; Song Aliases</button>
          <button type="button" class="nav-item" id="navBtn-share" role="tab" aria-selected="false" aria-controls="view-share" tabindex="-1" data-view="share">📡 Intranet Share &amp; QR</button>
          <button type="button" class="nav-item" id="navBtn-setup" role="tab" aria-selected="false" aria-controls="view-setup" tabindex="-1" data-view="setup">🌐 Browser Setup</button>
        </div>

        <div class="section-lbl"><label for="guestNameInput">Your Name on Jukebox</label></div>
        <div style="display:flex;gap:6px;padding:0 4px;">
          <input id="guestNameInput" class="search-input" style="padding:6px 9px;font-size:12px;" placeholder="Host / Your name" />
        </div>

        <div class="section-lbl">Vault &amp; Ecosystem</div>
        <div id="vaultStatsBox" class="card" style="margin-top:6px;padding:10px;font-size:12px;color:var(--muted);">
          Loading stats…
        </div>
      </div>
    </aside>
    <div id="splitLeft" class="splitter" title="Drag to resize · Double-click to reset"></div>

    <!-- Center Stage -->
    <main id="main-content" class="center-pane" tabindex="-1">
      <div class="search-dock">
        <form id="searchForm" class="search-row">
          <label class="sr-only" for="searchInput" id="searchLabel">Play a song or describe a clue</label>
          <input id="searchInput" class="search-input" placeholder="Play a song, or describe a clue (lyrics, movie scene, vibe, era)…" autocomplete="off" />
          <button type="submit" id="btnSearchSubmit" class="primary">Search</button>
          <button type="button" id="btnInstantPlay" class="gold">▶ Play Best</button>
        </form>
        <div class="mode-tabs">
          <span class="mode-chip active" data-mode="smart">✨ Smart (Auto-Infer Clues)</span>
          <span class="mode-chip infer" data-mode="infer">🧠 Always Infer Song</span>
          <span class="mode-chip" data-mode="songs">🎵 Songs</span>
          <span class="mode-chip" data-mode="videos">🎬 Videos</span>
          <span class="mode-chip" data-mode="playlists">📀 Playlists</span>
          <span style="margin-left:auto;font-size:11px;color:var(--muted);" id="searchHint">Try: &ldquo;that 80s synth song from Stranger Things when Max runs from Vecna&rdquo;</span>
        </div>
      </div>

      <div class="stage-body">
        <!-- Zen Mokugyo & Mallet Loader -->
        <div id="mokugyoLoader" class="mokugyo-loader" role="status" aria-live="polite">
          <div class="mokugyo-stage">
            <div class="mokugyo-ring"></div>
            <img class="mokugyo-drum" src="/assets/mokugyo.png" alt="Mokugyo" />
            <img class="mokugyo-mallet" src="/assets/mokugyo-mallet.png" alt="Mallet" />
          </div>
          <div>
            <div id="mokugyoTitle" style="font-weight:700;color:var(--gold-hi);">Listening to the clues…</div>
            <div id="mokugyoSub" style="font-size:12px;color:var(--muted);">Resolving track via Vault, Roshi Local LLM &amp; YouTube Music</div>
          </div>
        </div>

        <!-- VIEW: NOW PLAYING & SEARCH / INFERENCE RESULTS -->
        <section id="view-now" class="view active" role="tabpanel" aria-labelledby="navBtn-now">
          <div class="hero-deck">
            <div class="art-wrap">
              <img id="npArt" class="placeholder" src="/assets/logo.png" alt="Album Art" />
            </div>
            <div class="np-meta">
              <div class="np-kicker">
                <span id="npStatusBadge" class="pill">READY</span>
                <span id="npTransportBadge" class="pill cyan" style="display:none;">TWiN Bridge</span>
                <span id="npRequesterBadge" class="pill" style="display:none;"></span>
                <div id="avSwitch" class="av-switch" style="display:none;" aria-label="Song or Video mode">
                  <button type="button" id="btnAvSong" class="transport-ctl active" title="Audio track (Song)">Song</button>
                  <button type="button" id="btnAvVideo" class="transport-ctl" title="Music Video">Video</button>
                </div>
              </div>
              <h2 id="npTitle" class="np-title">Nothing Playing Yet</h2>
              <div id="npArtist" class="np-artist">Search any song or describe a clue above</div>
              <div id="npAlbum" class="np-album"></div>
              <div id="npClue" class="np-clue" style="display:none;"></div>

              <div class="scrubber-row">
                <span id="lblCurTime" class="time-lbl">0:00</span>
                <input id="seekSlider" type="range" min="0" max="100" value="0" />
                <span id="lblDurTime" class="time-lbl">0:00</span>
              </div>

              <div class="transport-row">
                <div class="transport-group">
                  <button class="icon-btn transport-ctl" data-act="shuffle" id="btnShuffle" title="Shuffle queue">🔀</button>
                  <button class="icon-btn transport-ctl" data-act="previous" title="Previous">⏮</button>
                  <button class="icon-btn transport-ctl" data-act="rewind" title="Rewind 10s" style="font-size:11px;font-weight:800;">-10</button>
                  <button class="play-main transport-ctl" data-act="toggle" id="btnPlayPause" title="Play / Pause">▶</button>
                  <button class="icon-btn transport-ctl" data-act="forward" title="Forward 10s" style="font-size:11px;font-weight:800;">+10</button>
                  <button class="icon-btn transport-ctl" data-act="next" title="Next">⏭</button>
                  <button class="icon-btn transport-ctl" data-act="repeat" id="btnRepeat" title="Repeat: Off">🔁</button>
                  <button class="icon-btn transport-ctl" data-act="like" id="btnLike" aria-pressed="false" title="Like">👍</button>
                  <button class="icon-btn transport-ctl" data-act="dislike" id="btnDislike" aria-pressed="false" title="Dislike">👎</button>
                </div>
                <div class="vol-group">
                  <button class="icon-btn vol-ctl" data-act="toggle_mute" id="btnMute" title="Mute / Unmute">🔊</button>
                  <input id="volSlider" class="vol-ctl" type="range" min="0" max="100" value="80" />
                  <span id="lblVol" class="time-lbl">80%</span>
                </div>
              </div>

              <div class="parity-bar">
                <button type="button" id="btnSpeed" class="transport-ctl" style="padding:4px 9px;font-size:11px;" title="Playback speed">1× Speed</button>
                <button type="button" id="btnStartRadio" class="transport-ctl" data-act="start_radio" style="padding:4px 9px;font-size:11px;" title="Start YouTube Music song radio">📻 Start Radio</button>
                <button type="button" id="btnSaveToPlaylist" class="transport-ctl gold" style="padding:4px 9px;font-size:11px;" title="Save current song to a YouTube Music playlist">➕ Save to Playlist</button>
                <button type="button" id="btnShowLyrics" class="cyan" style="padding:4px 9px;font-size:11px;" title="Show YouTube Music Lyrics">🎤 Lyrics</button>
                <button type="button" id="btnShowRelated" class="cyan" style="padding:4px 9px;font-size:11px;" title="Show Related songs">✨ Related</button>
              </div>
            </div>
          </div>

          <!-- Lyrics / Related Drawer Card (YouTube Music Player Page Parity) -->
          <div id="trackInfoCard" class="card" style="display:none;">
            <h3>
              <span id="trackInfoTitle">Lyrics</span>
              <span style="display:flex;gap:6px;align-items:center;">
                <span id="trackInfoMeta" style="font-size:11px;color:var(--muted);font-weight:500;"></span>
                <button type="button" id="btnCloseTrackInfo" style="padding:2px 8px;font-size:11px;">✕</button>
              </span>
            </h3>
            <div id="trackInfoBody"></div>
          </div>

          <!-- Search / Song Inference Results Card -->
          <div id="resultsCard" class="card" style="display:none;">
            <h3>
              <span id="resultsHeading">Search Results</span>
              <span id="resultsMeta" style="font-size:11px;color:var(--muted);font-weight:500;"></span>
            </h3>
            <div id="resultsList"></div>
          </div>

          <!-- Inline Queue Preview (shown automatically on mobile or when Right Queue Rail is collapsed) -->
          <div id="inlineQueueCard" class="card inline-queue-card">
            <h3>
              <span>Queue &amp; YouTube Music Up Next</span>
              <span style="display:flex;gap:6px;align-items:center;">
                <button id="btnSyncQueueInline" class="cyan" style="padding:3px 8px;font-size:11px;">↻ Sync YT</button>
                <button id="btnOpenFullQueue" class="gold" style="padding:3px 8px;font-size:11px;">Open Full Queue →</button>
              </span>
            </h3>
            <div id="inlineQueueSyncStatus" style="font-size:11px;color:var(--muted);margin-bottom:8px;">Checking YouTube Music queue sync…</div>
            <div id="inlineQueueList"></div>
          </div>
        </section>

        <!-- VIEW: DEDICATED QUEUE & YOUTUBE MUSIC UP NEXT (Mobile Tab + Full-Stage View) -->
        <section id="view-queue" class="view" role="tabpanel" aria-labelledby="navBtn-queue" hidden>
          <div class="q-sync-banner">
            <div>
              <strong style="color:var(--text);">YouTube Music Queue Sync:</strong>
              <span id="fullQueueSyncText">Checking live YouTube Music tab…</span>
            </div>
            <button id="btnSyncQueueFull" class="cyan" style="padding:4px 10px;font-size:11px;">↻ Sync with YouTube Music</button>
          </div>
          <div class="card" style="margin-top:0;">
            <h3>
              <span>Shared Jukebox Queue</span>
              <span style="display:flex;gap:6px;">
                <button id="btnAutoAdvFull" class="active" style="padding:3px 9px;font-size:11px;" title="Auto-play next queued track">Auto</button>
                <button id="btnClearQueueFull" class="transport-ctl" style="padding:3px 9px;font-size:11px;" title="Clear queue">Clear</button>
              </span>
            </h3>
            <div id="fullQueueList" style="color:var(--muted);font-size:12px;">Queue is empty — search or infer a song and click <strong>+ Queue</strong>.</div>
          </div>
          <div class="card">
            <h3>
              <span>YouTube Music Up Next</span>
              <span style="display:flex;gap:6px;align-items:center;">
                <button type="button" id="btnYtAutoplayFull" class="transport-ctl" style="padding:2px 8px;font-size:11px;" title="Toggle YouTube Music Autoplay">YT Autoplay</button>
                <span id="fullUpNextBadge" class="pill cyan" style="padding:1px 7px;">0 tracks</span>
              </span>
            </h3>
            <div id="fullUpNextList" style="color:var(--muted);font-size:12px;">No Up Next tracks loaded yet. Click <strong>Sync with YouTube Music</strong> or start playing a song.</div>
          </div>
          <div class="card">
            <h3><span>Live Intranet Activity</span></h3>
            <div id="fullActivityFeed" style="color:var(--muted);font-size:12px;">Waiting for activity…</div>
          </div>
        </section>

        <!-- VIEW: PLAYLISTS -->
        <section id="view-playlists" class="view" role="tabpanel" aria-labelledby="navBtn-playlists" hidden>
          <div class="card" style="margin-top:0;">
            <h3>
              <span>Your YouTube Music Playlists</span>
              <button id="btnRefreshPlaylists" class="cyan">Refresh</button>
            </h3>
            <div id="playlistsList" style="color:var(--muted);font-size:13px;">Click Refresh to load playlists from your connected YouTube Music tab.</div>
          </div>
        </section>

        <!-- VIEW: HISTORY & SONG ALIASES -->
        <section id="view-history" class="view" role="tabpanel" aria-labelledby="navBtn-history" hidden>
          <div class="card" style="margin-top:0;">
            <h3>
              <span>Save a Personal Song Alias / Clue</span>
            </h3>
            <div style="display:grid;grid-template-columns:1fr 1fr auto;gap:8px;">
              <input id="aliasClueInput" class="search-input" placeholder="Clue / nickname (e.g. our road trip song)" />
              <input id="aliasVidInput" class="search-input" placeholder="YouTube Music video ID (or leave blank for current track)" />
              <button id="btnSaveAlias" class="gold">Save Alias</button>
            </div>
          </div>
          <div class="card">
            <h3><span>Saved Song Aliases &amp; Learned Clues</span></h3>
            <div id="aliasesList" style="color:var(--muted);font-size:13px;">No saved aliases yet.</div>
          </div>
          <div class="card">
            <h3><span>Recent Listening History</span></h3>
            <div id="historyList" style="color:var(--muted);font-size:13px;">No plays recorded yet.</div>
          </div>
        </section>

        <!-- VIEW: INTRANET SHARE & QR -->
        <section id="view-share" class="view" role="tabpanel" aria-labelledby="navBtn-share" hidden>
          <div class="card" style="margin-top:0;">
            <h3>
              <span>Share Music Control on Your Intranet (LAN)</span>
              <span id="shareStatusBadge" class="pill">LOCAL ONLY</span>
            </h3>
            <p style="color:var(--muted);margin:0 0 12px;font-size:13px;">
              Default is strictly <strong>Local Only (127.0.0.1)</strong>. Enable Intranet Sharing to let phones, tablets, and laptops on your Wi-Fi scan an offline QR code and control playback or queue songs in Party Jukebox mode.
            </p>
            <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:14px;">
              <button id="btnEnableLan" class="primary">Enable Intranet Sharing</button>
              <button id="btnDisableLan">Disable (Local Only)</button>
              <button id="btnRotateToken" class="gold">Rotate Token (Sign Out All Guests)</button>
            </div>
            <div style="display:flex;gap:12px;flex-wrap:wrap;align-items:center;padding:12px;border-radius:10px;background:var(--panel-2);border:1px solid var(--border-soft);margin-bottom:14px;">
              <strong style="font-size:12px;color:var(--gold);">Intranet Guest Permissions:</strong>
              <label style="font-size:13px;cursor:pointer;">
                <input type="radio" name="lanPolicy" value="full_control" checked /> Full DJ Control (Play/Pause/Skip/Volume/Queue)
              </label>
              <label style="font-size:13px;cursor:pointer;">
                <input type="radio" name="lanPolicy" value="jukebox_queue_only" /> Party Jukebox (Search, Infer, Queue &amp; Upvote Only)
              </label>
              <label style="font-size:13px;cursor:pointer;margin-left:auto;">
                <input type="checkbox" id="chkLanVol" checked /> Allow LAN Volume
              </label>
            </div>
            <div id="shareQrPanel" style="display:none;">
              <div class="mode-tabs" style="margin-bottom:12px;">
                <span class="mode-chip active" data-share-tab="mdns">mDNS (Recommended)</span>
                <span class="mode-chip" data-share-tab="ip">LAN IP</span>
                <span class="mode-chip" data-share-tab="cert">HTTPS Cert (/trust)</span>
              </div>
              <div class="share-grid">
                <div class="qr-box" id="qrSvgBox"></div>
                <div>
                  <div style="font-size:12px;color:var(--muted);margin-bottom:4px;" id="shareTabDesc">Scan with any phone camera on your Wi-Fi for instant paired access:</div>
                  <input id="shareLinkInput" class="search-input" readonly style="width:100%;font-family:monospace;font-size:12px;margin-bottom:8px;" />
                  <div style="display:flex;gap:8px;flex-wrap:wrap;">
                    <button id="btnCopyShareLink" class="cyan">Copy Link</button>
                    <span id="shareTokenPreview" class="pill"></span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        <!-- VIEW: BROWSER SETUP (CHROME-FIRST) -->
        <section id="view-setup" class="view" role="tabpanel" aria-labelledby="navBtn-setup" hidden>
          <div class="card" style="margin-top:0;">
            <h3><span>Live Browser Connection (TWiN's Bridge + Live Chrome Profile)</span></h3>
            <p style="color:var(--muted);font-size:13px;margin:0 0 10px;">
              Roshi's Google Music MCP prefers <strong>TWiN's Bridge</strong> (zero CDP prompts) and seamlessly falls back to your signed-in desktop browser profile so you never enter passwords or solve 2FA in a blank window.
            </p>
            <fieldset id="browserCards" class="browser-grid"></fieldset>
            <div id="browserCallout" style="padding:10px 12px;border-radius:10px;background:var(--panel-2);border:1px solid var(--border-soft);font-size:12px;color:var(--muted);margin-bottom:12px;">
              Detecting installed browsers…
            </div>
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <button id="btnConnectPrimary" class="primary">Connect via Live Google Chrome</button>
              <button id="btnOpenInspect" class="gold">Open chrome://inspect/#remote-debugging</button>
              <button id="btnFocusBrowser">Focus Browser</button>
              <button id="btnRefreshBrowsers">Check Again</button>
            </div>
          </div>
        </section>
      </div>
    </main>

    <div id="splitRight" class="splitter" title="Drag to resize · Double-click to reset"></div>

    <!-- Right Shared Jukebox Queue & Activity Rail -->
    <aside id="rightRail" class="rail right" aria-label="Shared Jukebox Queue and Activity">
      <div class="rail-head">
        <span>Queue <span id="rightQueueCount" class="pill" style="margin-left:4px;padding:1px 6px;">0</span></span>
        <div style="display:flex;gap:4px;">
          <button id="btnSyncQueueRail" class="cyan" style="padding:2px 7px;font-size:11px;" title="Sync with live YouTube Music queue">↻ YT</button>
          <button id="btnAutoAdv" class="active" style="padding:2px 7px;font-size:11px;" title="Auto-play next queued track">Auto</button>
          <button id="btnClearQueue" class="transport-ctl" style="padding:2px 7px;font-size:11px;" title="Clear queue">Clear</button>
          <button id="btnCollapseRight" title="Collapse right rail" style="padding:2px 7px;">›</button>
        </div>
      </div>
      <div class="rail-body">
        <div id="railSyncStatus" style="font-size:11px;color:var(--muted);margin-bottom:8px;">Syncing with YouTube Music…</div>
        <div id="queueList" style="color:var(--muted);font-size:12px;">Queue is empty — search or infer a song and click <strong>+ Queue</strong>.</div>
        <div class="section-lbl" style="margin-top:16px;display:flex;align-items:center;justify-content:space-between;">
          <span>YouTube Music Up Next</span>
          <button type="button" id="btnYtAutoplayRail" class="transport-ctl" style="padding:2px 7px;font-size:10px;" title="Toggle YouTube Music Autoplay">YT Autoplay</button>
        </div>
        <div id="upNextList" style="color:var(--muted);font-size:12px;">No Up Next tracks loaded.</div>
        <div class="section-lbl" style="margin-top:16px;">Live Intranet Activity</div>
        <div id="activityFeed" style="color:var(--muted);font-size:12px;">Waiting for activity…</div>
      </div>
    </aside>
  </div>

  <!-- Mobile Bottom Navigation Bar (Intranet Phone Remote) -->
  <nav class="mobile-tabs" aria-label="Mobile Remote Navigation">
    <button class="active" data-mview="now">🎵 Player</button>
    <button data-mview="queue">📋 Queue<span id="mobQueueBadge" class="q-badge" style="display:none;">0</span></button>
    <button data-mview="playlists">📀 Playlists</button>
    <button data-mview="history">📜 History</button>
  </nav>
</div>

<!-- Exit Theater / Fullscreen Pill -->
<div class="fs-exit-banner">
  <span style="font-size:12px;color:var(--gold-hi);" id="modeExitLabel">Theater Mode</span>
  <button id="btnExitImmersive" class="gold" style="padding:4px 10px;">Exit (Esc)</button>
</div>

<!-- Canonical-Origin Guarded PWA Install Modal -->
<div id="installModal" class="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="installModalTitle">
  <div class="modal-card">
    <div style="display:flex;align-items:center;gap:12px;margin-bottom:10px;">
      <img src="/assets/logo.png" alt="Logo" style="width:44px;height:44px;" />
      <div>
        <h3 id="installModalTitle" style="margin:0;color:var(--gold-hi);">Install Roshi's Google Music</h3>
        <div style="font-size:12px;color:var(--muted);">Launch as a native local desktop app from https://roshi.music.local/</div>
      </div>
    </div>
    <p style="font-size:13px;color:var(--muted);margin:0 0 16px;">
      Install this studio as a standalone chromeless app window with instant agent control and intranet jukebox sharing.
    </p>
    <div style="display:flex;justify-content:flex-end;gap:8px;">
      <button id="btnDismissInstall">Not now</button>
      <button id="btnConfirmInstall" class="primary">Install App</button>
    </div>
  </div>
</div>

<!-- Native Modal Dialog: Save Current Track to YouTube Music Playlist -->
<dialog id="savePlDialog" class="studio-dialog" closedby="any" aria-labelledby="savePlTitle">
  <h1 id="savePlTitle" style="font-size:16px;margin:0 0 6px;color:var(--gold-hi);">Save to YouTube Music Playlist</h1>
  <div id="savePlTrackLabel" style="font-size:12px;color:var(--muted);margin-bottom:12px;">Select a playlist</div>
  <div id="savePlList" style="max-block-size:280px;overflow-y:auto;overscroll-behavior:contain;margin-bottom:12px;">Loading playlists…</div>
  <form method="dialog" style="display:flex;justify-content:flex-end;gap:8px;">
    <button value="cancel" autofocus>Close</button>
  </form>
</dialog>

<!-- Concise Action Feedback Toast -->
<div id="studioToast" class="studio-toast" role="status" aria-live="polite"></div>

<script>
(() => {
  const $ = (id) => document.getElementById(id);
  const state = {
    isLoopback: true,
    lanControlMode: 'full_control',
    allowLanVolume: true,
    searchMode: 'smart',
    nowPlaying: {},
    queue: [],
    upNext: [],
    queueSync: {},
    shareData: null,
    shareTab: 'mdns',
    browsers: [],
    selectedBrowser: 'chrome',
    deferredPrompt: null,
    leftCollapsed: localStorage.getItem('rgm_left_collapsed') === '1',
    rightCollapsed: localStorage.getItem('rgm_right_collapsed') === '1',
    theater: false,
  };

  function esc(s) {
    return String(s || '').replace(/[&<>"']/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  }
  function fmtSec(sec) {
    const s = Math.max(0, Math.floor(Number(sec) || 0));
    const m = Math.floor(s / 60), r = s % 60;
    return `${m}:${String(r).padStart(2, '0')}`;
  }
  function guestName() {
    const v = ($('guestNameInput') ? $('guestNameInput').value.trim() : '') || localStorage.getItem('rgm_guest_name') || '';
    return v || (state.isLoopback ? 'host' : 'Intranet Guest');
  }
  function showLoader(title, sub) {
    $('mokugyoTitle').textContent = title || 'Working…';
    $('mokugyoSub').textContent = sub || '';
    $('mokugyoLoader').classList.add('show');
  }
  function hideLoader() {
    $('mokugyoLoader').classList.remove('show');
  }
  let _toastTimer = null;
  function showToast(msg) {
    const el = $('studioToast');
    if (!el || !msg) return;
    el.textContent = String(msg);
    el.classList.add('show');
    clearTimeout(_toastTimer);
    _toastTimer = setTimeout(() => el.classList.remove('show'), 2200);
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, {
      headers: { 'Content-Type': 'application/json', ...(opts.headers || {}) },
      ...opts,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  // ── Layout Controls: Resizable & Collapsible Rails + Theater + Fullscreen ──
  function applyLayout() {
    const lw = localStorage.getItem('rgm_left_w');
    const rw = localStorage.getItem('rgm_right_w');
    if (lw) document.documentElement.style.setProperty('--left-w', lw + 'px');
    if (rw) document.documentElement.style.setProperty('--right-w', rw + 'px');
    $('leftRail').classList.toggle('collapsed', state.leftCollapsed);
    $('splitLeft').classList.toggle('hidden', state.leftCollapsed);
    $('rightRail').classList.toggle('collapsed', state.rightCollapsed);
    $('splitRight').classList.toggle('hidden', state.rightCollapsed);
    $('btnToggleLeft').classList.toggle('active', !state.leftCollapsed);
    $('btnToggleRight').classList.toggle('active', !state.rightCollapsed);
    document.body.classList.toggle('right-collapsed', state.rightCollapsed);
    document.body.classList.toggle('theater-mode', state.theater);
    $('btnTheater').classList.toggle('active', state.theater);
  }
  function bindSplitter(el, varName, storageKey, isRight, defaultW, minW, maxW) {
    let dragging = false;
    el.addEventListener('mousedown', (e) => {
      dragging = true;
      el.classList.add('dragging');
      e.preventDefault();
    });
    el.addEventListener('dblclick', () => {
      document.documentElement.style.setProperty(varName, defaultW + 'px');
      localStorage.setItem(storageKey, String(defaultW));
    });
    window.addEventListener('mousemove', (e) => {
      if (!dragging) return;
      const w = isRight ? (window.innerWidth - e.clientX) : e.clientX;
      const clamped = Math.max(minW, Math.min(maxW, Math.round(w)));
      document.documentElement.style.setProperty(varName, clamped + 'px');
      localStorage.setItem(storageKey, String(clamped));
    });
    window.addEventListener('mouseup', () => {
      if (!dragging) return;
      dragging = false;
      el.classList.remove('dragging');
    });
  }
  bindSplitter($('splitLeft'), '--left-w', 'rgm_left_w', false, 262, 180, 420);
  bindSplitter($('splitRight'), '--right-w', 'rgm_right_w', true, 346, 220, 520);

  $('btnToggleLeft').onclick = $('btnCollapseLeft').onclick = () => {
    state.leftCollapsed = !state.leftCollapsed;
    localStorage.setItem('rgm_left_collapsed', state.leftCollapsed ? '1' : '0');
    applyLayout();
  };
  $('btnToggleRight').onclick = $('btnCollapseRight').onclick = () => {
    state.rightCollapsed = !state.rightCollapsed;
    localStorage.setItem('rgm_right_collapsed', state.rightCollapsed ? '1' : '0');
    applyLayout();
  };
  function toggleTheater() {
    state.theater = !state.theater;
    $('modeExitLabel').textContent = 'Theater Mode';
    applyLayout();
  }
  async function toggleFullscreen() {
    if (!document.fullscreenElement) {
      await document.documentElement.requestFullscreen().catch(() => {});
    } else {
      await document.exitFullscreen().catch(() => {});
    }
  }
  $('btnTheater').onclick = toggleTheater;
  $('btnFullscreen').onclick = toggleFullscreen;
  $('btnExitImmersive').onclick = () => {
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    state.theater = false;
    applyLayout();
  };
  document.addEventListener('fullscreenchange', () => {
    const fs = Boolean(document.fullscreenElement);
    document.body.classList.toggle('fullscreen-mode', fs);
    $('btnFullscreen').classList.toggle('active', fs);
    if (fs) $('modeExitLabel').textContent = 'Immersive Fullscreen';
  });
  document.addEventListener('keydown', (e) => {
    const tag = (e.target && e.target.tagName || '').toLowerCase();
    if (tag === 'input' || tag === 'textarea' || (e.target && e.target.isContentEditable)) return;
    if (e.key === 't' || e.key === 'T') { e.preventDefault(); toggleTheater(); }
    else if (e.key === 'f' || e.key === 'F') { e.preventDefault(); toggleFullscreen(); }
    if (e.key === 'Escape' && $('installModal') && $('installModal').classList.contains('open')) {
      closeInstallModal();
    } else if (e.key === 'Escape' && state.theater) { state.theater = false; applyLayout(); }
  });

  // ── Navigation Views ──
  function switchView(viewName, focusTab) {
    document.querySelectorAll('.view').forEach((v) => {
      const active = v.id === ('view-' + viewName);
      v.classList.toggle('active', active);
      v.hidden = !active;
    });
    document.querySelectorAll('.nav-item').forEach((n) => {
      const active = n.dataset.view === viewName;
      n.classList.toggle('active', active);
      n.setAttribute('aria-selected', active ? 'true' : 'false');
      n.setAttribute('tabindex', active ? '0' : '-1');
      if (active && focusTab) n.focus();
    });
    document.querySelectorAll('.mobile-tabs button').forEach((b) => b.classList.toggle('active', b.dataset.mview === viewName));
    const stage = document.querySelector('.stage-body');
    if (stage) stage.scrollTop = 0;
    if (viewName === 'queue') {
      renderQueue();
      renderUpNext();
      renderSyncStatus();
      refreshQueueAndActivity(true);
    }
    if (viewName === 'history') loadHistoryAndAliases();
    if (viewName === 'share') loadShareInfo();
    if (viewName === 'setup') loadBrowsers();
    if (viewName === 'playlists') loadPlaylists();
  }
  const navTablist = document.querySelector('[role="tablist"]');
  if (navTablist) {
    navTablist.addEventListener('keydown', (ev) => {
      const tabs = Array.from(navTablist.querySelectorAll('[role="tab"]'));
      const idx = tabs.indexOf(document.activeElement);
      if (idx === -1) return;
      let next = -1;
      if (ev.key === 'ArrowRight' || ev.key === 'ArrowDown') next = (idx + 1) % tabs.length;
      else if (ev.key === 'ArrowLeft' || ev.key === 'ArrowUp') next = (idx - 1 + tabs.length) % tabs.length;
      else if (ev.key === 'Home') next = 0;
      else if (ev.key === 'End') next = tabs.length - 1;
      if (next !== -1) {
        ev.preventDefault();
        const vn = tabs[next].dataset.view;
        if (vn) switchView(vn, true);
      }
    });
  }
  document.querySelectorAll('.nav-item').forEach((btn) => {
    btn.onclick = () => switchView(btn.dataset.view);
  });
  document.querySelectorAll('.mobile-tabs button').forEach((btn) => {
    btn.onclick = () => switchView(btn.dataset.mview);
  });
  if ($('btnOpenFullQueue')) {
    $('btnOpenFullQueue').onclick = () => switchView('queue');
  }

  // ── Guest Name Persistence ──
  $('guestNameInput').value = localStorage.getItem('rgm_guest_name') || '';
  $('guestNameInput').addEventListener('input', () => {
    localStorage.setItem('rgm_guest_name', $('guestNameInput').value.trim());
  });

  // ── Permissions UI Helper ──
  function applyPermissionLocks() {
    const partyRestricted = !state.isLoopback && state.lanControlMode === 'jukebox_queue_only';
    $('partyPill').style.display = partyRestricted ? 'inline-flex' : 'none';
    document.querySelectorAll('.transport-ctl').forEach((el) => { el.disabled = partyRestricted; });
    const volRestricted = !state.isLoopback && (partyRestricted || !state.allowLanVolume);
    document.querySelectorAll('.vol-ctl').forEach((el) => { el.disabled = volRestricted; });
    $('navShare').style.display = state.isLoopback ? 'inline-flex' : 'none';
    $('navSetup').style.display = state.isLoopback ? 'inline-flex' : 'none';
    $('btnConnectTop').style.display = state.isLoopback ? 'inline-flex' : 'none';
    $('btnInstantPlay').textContent = partyRestricted ? '+ Queue Best' : '▶ Play Best';
  }

  // ── Render Now Playing ──
  function renderNowPlaying(np) {
    state.nowPlaying = np || {};
    const title = np.title || 'Nothing Playing Yet';
    $('npTitle').textContent = title;
    $('npArtist').textContent = np.artist || 'Search any song or describe a clue above';
    $('npAlbum').textContent = [np.album, np.year].filter(Boolean).join(' · ');
    const art = $('npArt');
    if (np.thumbnail_url) {
      art.src = np.thumbnail_url;
      art.classList.remove('placeholder');
    } else {
      art.src = '/assets/logo.png';
      art.classList.add('placeholder');
    }
    const playing = Boolean(np.is_playing);
    $('npStatusBadge').textContent = playing ? 'PLAYING' : (np.title ? 'PAUSED' : 'READY');
    $('npStatusBadge').className = playing ? 'pill ok' : 'pill';
    $('btnPlayPause').textContent = playing ? '⏸' : '▶';

    if (np.transport && np.transport !== 'none' && np.transport !== 'cached') {
      $('npTransportBadge').style.display = 'inline-flex';
      $('npTransportBadge').textContent = np.transport === 'twin_bridge' ? "TWiN's Bridge" : 'Live Chrome CDP';
    }
    if (np.requested_by) {
      $('npRequesterBadge').style.display = 'inline-flex';
      $('npRequesterBadge').textContent = `Requested by ${np.requested_by}`;
    } else {
      $('npRequesterBadge').style.display = 'none';
    }
    if (np.inferred_from_clue) {
      $('npClue').style.display = 'block';
      $('npClue').textContent = `✨ Inferred from clue: "${np.inferred_from_clue}"`;
    } else {
      $('npClue').style.display = 'none';
    }

    const dur = Math.max(0, Number(np.duration_seconds) || 0);
    const cur = Math.max(0, Number(np.current_seconds) || 0);
    $('seekSlider').max = dur || 100;
    $('seekSlider').value = Math.min(cur, dur || 100);
    $('lblCurTime').textContent = fmtSec(cur);
    $('lblDurTime').textContent = fmtSec(dur);

    const vol = Number.isFinite(Number(np.volume_percent)) ? Number(np.volume_percent) : 80;
    $('volSlider').value = vol;
    $('lblVol').textContent = np.muted ? 'Mute' : `${vol}%`;
    $('btnMute').textContent = np.muted || vol === 0 ? '🔇' : '🔊';
    $('btnShuffle').classList.toggle('active', Boolean(np.shuffle));
    const repMode = np.repeat_mode || 'off';
    $('btnRepeat').classList.toggle('active', repMode !== 'off');
    $('btnRepeat').textContent = repMode === 'one' ? '🔂' : '🔁';
    $('btnRepeat').title = `Repeat: ${repMode === 'one' ? 'One' : (repMode === 'all' ? 'All' : 'Off')}`;
    const isLiked = np.like_status === 'like';
    const isDisliked = np.like_status === 'dislike';
    $('btnLike').classList.toggle('active', isLiked);
    $('btnLike').setAttribute('aria-pressed', isLiked ? 'true' : 'false');
    $('btnLike').title = isLiked ? 'Remove Like' : 'Like';
    $('btnDislike').classList.toggle('active', isDisliked);
    $('btnDislike').setAttribute('aria-pressed', isDisliked ? 'true' : 'false');
    $('btnDislike').title = isDisliked ? 'Remove Dislike' : 'Dislike';

    // Playback Speed parity
    const rate = Number(np.playback_rate) || 1;
    if ($('btnSpeed')) {
      const rateTxt = Number.isInteger(rate) ? `${rate}×` : `${rate.toFixed(2).replace(/0$/, '')}×`;
      $('btnSpeed').textContent = `${rateTxt} Speed`;
      $('btnSpeed').classList.toggle('active', rate !== 1);
    }

    // Song / Video toggle parity (ytmusic-av-toggle)
    if ($('avSwitch')) {
      const showAv = Boolean(np.av_toggle_available);
      $('avSwitch').style.display = showAv ? 'inline-flex' : 'none';
      const isVid = np.playback_mode === 'video';
      if ($('btnAvSong')) $('btnAvSong').classList.toggle('active', !isVid);
      if ($('btnAvVideo')) $('btnAvVideo').classList.toggle('active', isVid);
    }

    // YouTube Music native Autoplay toggle parity (#automix)
    if (typeof np.ytmusic_autoplay === 'boolean') {
      if ($('btnYtAutoplayRail')) {
        $('btnYtAutoplayRail').classList.toggle('active', np.ytmusic_autoplay);
        $('btnYtAutoplayRail').textContent = np.ytmusic_autoplay ? 'YT Autoplay: On' : 'YT Autoplay: Off';
      }
      if ($('btnYtAutoplayFull')) {
        $('btnYtAutoplayFull').classList.toggle('active', np.ytmusic_autoplay);
        $('btnYtAutoplayFull').textContent = np.ytmusic_autoplay ? 'YT Autoplay: On' : 'YT Autoplay: Off';
      }
    }

    $('connPill').textContent = np.connected ? 'YouTube Music Live' : 'Ready (Idle)';
    $('connPill').className = np.connected ? 'pill ok' : 'pill cyan';

    if (Array.isArray(np.up_next)) {
      state.upNext = np.up_next;
      if (np.up_next_source) {
        state.queueSync = {
          ...(state.queueSync || {}),
          connected: Boolean(np.connected),
          up_next_source: np.up_next_source,
          ytmusic_queue_count: np.up_next.length,
        };
      }
      renderUpNext();
      renderSyncStatus();
      renderInlineQueue();
    }
  }

  function updateQueueCounts() {
    const jCount = (state.queue || []).length;
    const uCount = (state.upNext || []).length;
    const total = jCount + uCount;
    if ($('navQueueCount')) $('navQueueCount').textContent = String(total);
    if ($('rightQueueCount')) $('rightQueueCount').textContent = String(jCount || uCount);
    if ($('fullUpNextBadge')) $('fullUpNextBadge').textContent = `${uCount} ${uCount === 1 ? 'track' : 'tracks'}`;
    const mobBadge = $('mobQueueBadge');
    if (mobBadge) {
      mobBadge.textContent = String(total);
      mobBadge.style.display = total > 0 ? 'inline-flex' : 'none';
    }
  }

  function renderSyncStatus() {
    const s = state.queueSync || {};
    const connected = Boolean(s.connected || state.nowPlaying.connected);
    const src = s.up_next_source || state.nowPlaying.up_next_source || 'none';
    let text = 'Not connected to YouTube Music tab yet — click Connect Music or ↻ Sync YT.';
    let color = 'var(--muted)';
    if (connected && (src === 'ytmusic_live_store' || src === 'ytmusic_dom')) {
      if (s.jukebox_pending_push_count > 0) {
        text = `Connected to live YouTube Music queue (${s.ytmusic_queue_count || state.upNext.length} tracks) · ${s.jukebox_pending_push_count} jukebox track(s) pending push — click ↻ Sync YT.`;
        color = 'var(--gold-hi)';
      } else {
        text = `Synced with live YouTube Music queue (${s.ytmusic_queue_count || state.upNext.length} tracks). New + Queue tracks push straight to YouTube Music.`;
        color = 'var(--green)';
      }
    } else if (connected && src === 'innertube_next') {
      text = `Connected · showing YouTube Music Up Next (${state.upNext.length} tracks).`;
      color = 'var(--cyan)';
    } else if (connected) {
      text = 'Connected to YouTube Music — start playing a song to load the live queue.';
      color = 'var(--cyan)';
    }
    if ($('railSyncStatus')) { $('railSyncStatus').textContent = text; $('railSyncStatus').style.color = color; }
    if ($('fullQueueSyncText')) { $('fullQueueSyncText').textContent = text; $('fullQueueSyncText').style.color = color; }
    if ($('inlineQueueSyncStatus')) { $('inlineQueueSyncStatus').textContent = text; $('inlineQueueSyncStatus').style.color = color; }
  }

  function buildQueueHtml() {
    const partyRestricted = !state.isLoopback && state.lanControlMode === 'jukebox_queue_only';
    const ytVids = new Set((state.upNext || []).map((t) => t.video_id).filter(Boolean));
    return !state.queue.length
      ? '<div style="color:var(--muted);font-size:12px;">Shared Jukebox Queue is empty — search or infer a song and click <strong>+ Queue</strong>.</div>'
      : state.queue.map((q) => {
          const inYt = q.video_id && ytVids.has(q.video_id);
          return `
          <div class="q-item ${q.status === 'playing' ? 'playing' : ''}">
            <div class="q-top">
              <img class="track-thumb" style="width:36px;height:36px;flex:0 0 36px;" src="${esc(q.thumbnail_url || '/assets/logo.png')}" alt="" />
              <div class="track-info">
                <div class="track-title">
                  ${esc(q.title)}
                  ${inYt ? '<span class="pill ok" style="margin-left:5px;padding:1px 6px;font-size:10px;">YT Synced</span>' : ''}
                </div>
                <div class="track-sub">${esc(q.artist || 'YouTube Music')} ${q.duration_text ? '· ' + esc(q.duration_text) : ''}</div>
              </div>
              <button onclick="window._rgmUpvote(${q.id})" title="Upvote track" style="padding:4px 8px;">▲ ${q.votes}</button>
            </div>
            ${q.inferred_from_clue ? `<div class="track-reason">✨ "${esc(q.inferred_from_clue)}"</div>` : ''}
            <div class="q-foot">
              <span>by <strong>${esc(q.requested_by || 'host')}</strong> (${esc(q.client_origin || 'local')})</span>
              <span style="display:flex;gap:4px;">
                ${!partyRestricted ? `<button onclick="window._rgmPlayQ(${q.id})" style="padding:2px 7px;font-size:11px;">▶</button>` : ''}
                ${!partyRestricted ? `<button onclick="window._rgmDelQ(${q.id})" style="padding:2px 7px;font-size:11px;">✕</button>` : ''}
              </span>
            </div>
          </div>`;
        }).join('');
  }

  function renderQueue() {
    const html = buildQueueHtml();
    $('queueList').innerHTML = html;
    if ($('fullQueueList')) $('fullQueueList').innerHTML = html;
    updateQueueCounts();
    renderInlineQueue();
  }

  function buildUpNextHtml(limit = 20) {
    const partyRestricted = !state.isLoopback && state.lanControlMode === 'jukebox_queue_only';
    const list = state.upNext || [];
    if (!list.length) {
      return '<div style="color:var(--muted);font-size:12px;">No YouTube Music Up Next tracks loaded yet. Start playing or click <strong>↻ YT</strong> to sync.</div>';
    }
    window._rgmUpNextItems = list;
    return list.slice(0, limit).map((t, i) => {
      const qIdx = Number.isInteger(t.queue_index) ? t.queue_index : i;
      return `
      <div class="track-row ${t.selected ? 'playing' : ''}" style="padding:6px 6px;">
        <img class="track-thumb" style="width:34px;height:34px;flex:0 0 34px;" src="${esc(t.thumbnail_url || '/assets/logo.png')}" alt="" />
        <div class="track-info">
          <div class="track-title" style="font-size:12px;">
            ${esc(t.title)}
            ${t.selected ? '<span class="pill ok" style="margin-left:5px;padding:1px 6px;font-size:10px;">Playing</span>' : ''}
          </div>
          <div class="track-sub" style="font-size:11px;">${esc(t.artist)} ${t.duration ? '· ' + esc(t.duration) : ''}</div>
        </div>
        <div class="track-actions">
          ${!partyRestricted && (t.video_id || qIdx >= 0) ? `<button onclick="window._rgmPlayUpNext(${i})" title="Play in YouTube Music queue" style="padding:3px 7px;font-size:11px;">▶</button>` : ''}
          ${t.video_id ? `<button class="gold" onclick="window._rgmQueueUpNext(${i})" title="Add to Shared Jukebox Queue" style="padding:3px 7px;font-size:11px;">+ Q</button>` : ''}
        </div>
      </div>`;
    }).join('');
  }

  function renderUpNext() {
    $('upNextList').innerHTML = buildUpNextHtml(15);
    if ($('fullUpNextList')) $('fullUpNextList').innerHTML = buildUpNextHtml(30);
    updateQueueCounts();
    renderInlineQueue();
  }

  function renderInlineQueue() {
    const box = $('inlineQueueList');
    if (!box) return;
    const parts = [];
    if (state.queue.length) {
      parts.push('<div class="section-lbl" style="margin:2px 0 6px;">Shared Jukebox Queue</div>' + buildQueueHtml());
    }
    if (state.upNext.length) {
      parts.push('<div class="section-lbl" style="margin:10px 0 6px;">YouTube Music Up Next</div>' + buildUpNextHtml(6));
    }
    if (!parts.length) {
      box.innerHTML = '<div style="color:var(--muted);font-size:12px;">No songs queued yet. Search above and tap <strong>+ Queue</strong>, or tap <strong>↻ Sync YT</strong> to pull your live YouTube Music queue.</div>';
    } else {
      box.innerHTML = parts.join('');
    }
  }

  function renderActivity(items) {
    const html = (!items || !items.length)
      ? '<div style="color:var(--muted);font-size:12px;">No activity yet.</div>'
      : items.slice(0, 14).map((a) => `
          <div class="act-item">
            <strong>${esc(a.actor)}</strong> <span style="color:var(--gold);">${esc(a.action)}</span>
            ${a.detail ? `— ${esc(a.detail)}` : ''}
          </div>`).join('');
    $('activityFeed').innerHTML = html;
    if ($('fullActivityFeed')) $('fullActivityFeed').innerHTML = html;
  }

  // ── Search & Song Inference ──
  document.querySelectorAll('.mode-chip[data-mode]').forEach((chip) => {
    chip.onclick = () => {
      document.querySelectorAll('.mode-chip[data-mode]').forEach((c) => c.classList.remove('active'));
      chip.classList.add('active');
      state.searchMode = chip.dataset.mode;
    };
  });

  function renderResults(heading, metaText, items, clueUsed = '') {
    const partyRestricted = !state.isLoopback && state.lanControlMode === 'jukebox_queue_only';
    $('resultsCard').style.display = 'block';
    $('resultsHeading').textContent = heading;
    $('resultsMeta').textContent = metaText || '';
    if (!items || !items.length) {
      $('resultsList').innerHTML = '<div style="color:var(--muted);font-size:13px;">No matching tracks found. Try rephrasing or switching to Always Infer Song.</div>';
      return;
    }
    window._rgmLastItems = items;
    $('resultsList').innerHTML = items.map((t, i) => `
      <div class="track-row">
        <img class="track-thumb" src="${esc(t.thumbnail_url || '/assets/logo.png')}" alt="" />
        <div class="track-info">
          <div class="track-title">
            ${esc(t.title)}
            ${t.confidence ? `<span class="pill cyan" style="margin-left:6px;padding:1px 7px;">${Math.round(t.confidence * 100)}% match</span>` : ''}
          </div>
          <div class="track-sub">${esc([t.artist, t.album, t.duration].filter(Boolean).join(' · '))}</div>
          ${t.reasoning ? `<div class="track-reason">✨ ${esc(t.reasoning)}</div>` : ''}
        </div>
        <div class="track-actions">
          ${!partyRestricted && t.video_id ? `<button class="primary" onclick="window._rgmPick(${i}, false, '${esc(clueUsed)}')">▶ Play</button>` : ''}
          ${t.video_id ? `<button class="gold" onclick="window._rgmPick(${i}, true, '${esc(clueUsed)}')">+ Queue</button>` : ''}
        </div>
      </div>`).join('');
  }

  async function runSearchOrInfer(instantPlay = false) {
    const q = $('searchInput').value.trim();
    if (!q) return;
    switchView('now');
    const partyRestricted = !state.isLoopback && state.lanControlMode === 'jukebox_queue_only';
    const wantInfer = state.searchMode === 'infer';
    showLoader(
      wantInfer || state.searchMode === 'smart' ? 'Inferring & searching YouTube Music…' : 'Searching YouTube Music…',
      `"${q}"`
    );
    try {
      if (instantPlay) {
        const res = await api('/api/v1/play', {
          method: 'POST',
          body: JSON.stringify({
            query: q,
            infer: wantInfer ? true : (state.searchMode === 'smart' ? null : false),
            queue_only: partyRestricted,
            requested_by: guestName(),
          }),
        });
        if (res.now_playing) renderNowPlaying(res.now_playing);
        await refreshQueueAndActivity();
        if (res.alternatives && res.alternatives.length) {
          renderResults(
            res.inferred ? '✨ Inferred & Playing (Runner-up Alternatives)' : 'Top Matches',
            res.reasoning || '',
            res.alternatives,
            res.inferred ? q : ''
          );
        }
      } else if (wantInfer || (state.searchMode === 'smart' && q.split(/\s+/).length >= 6)) {
        const res = await api('/api/v1/infer', {
          method: 'POST',
          body: JSON.stringify({ clue: q, limit: 6 }),
        });
        const stages = (res.inference_trace || []).map((s) => s.stage).join(' → ');
        renderResults('✨ Song Inference Candidates', stages, res.candidates || [], q);
      } else {
        const flt = ['songs', 'videos', 'playlists'].includes(state.searchMode) ? state.searchMode : 'songs';
        const res = await api(`/api/v1/search?q=${encodeURIComponent(q)}&filter=${encodeURIComponent(flt)}&limit=10`);
        renderResults(`Results for "${q}"`, `${res.count || 0} tracks`, res.results || []);
      }
    } catch (err) {
      renderResults('Search Error', err.message, []);
    } finally {
      hideLoader();
    }
  }

  $('searchForm').onsubmit = (e) => { e.preventDefault(); runSearchOrInfer(false); };
  $('btnInstantPlay').onclick = () => runSearchOrInfer(true);

  window._rgmPick = async (idx, queueOnly, clue) => {
    const item = (window._rgmLastItems || [])[idx];
    if (!item) return;
    showLoader(queueOnly ? 'Adding to Shared Queue…' : `Starting "${item.title}"…`, item.artist || '');
    try {
      if (queueOnly) {
        await api('/api/v1/queue/add', {
          method: 'POST',
          body: JSON.stringify({ ...item, requested_by: guestName(), inferred_from_clue: clue }),
        });
      } else {
        const res = await api('/api/v1/play', {
          method: 'POST',
          body: JSON.stringify({
            video_id: item.video_id,
            title: item.title,
            artist: item.artist,
            album: item.album,
            duration: item.duration,
            thumbnail_url: item.thumbnail_url,
            requested_by: guestName(),
            inferred_from_clue: clue,
          }),
        });
        if (res.now_playing) renderNowPlaying(res.now_playing);
      }
      await refreshQueueAndActivity();
    } catch (err) {
      alert(err.message);
    } finally {
      hideLoader();
    }
  };
  window._rgmPlayId = async (vid, title, artist, thumb) => {
    const res = await api('/api/v1/play', {
      method: 'POST',
      body: JSON.stringify({ video_id: vid, title, artist, thumbnail_url: thumb, requested_by: guestName() }),
    });
    if (res.now_playing) renderNowPlaying(res.now_playing);
    await refreshQueueAndActivity();
  };
  window._rgmUpvote = async (id) => {
    await api('/api/v1/queue/upvote', { method: 'POST', body: JSON.stringify({ id, actor: guestName() }) });
    await refreshQueueAndActivity();
  };
  window._rgmPlayQ = async (id) => {
    const res = await api('/api/v1/queue/play', { method: 'POST', body: JSON.stringify({ id, actor: guestName() }) });
    if (res.now_playing) renderNowPlaying(res.now_playing);
    await refreshQueueAndActivity();
  };
  window._rgmDelQ = async (id) => {
    await api('/api/v1/queue/remove', { method: 'POST', body: JSON.stringify({ id }) });
    await refreshQueueAndActivity();
  };
  window._rgmPlayUpNext = async (idx) => {
    const item = (window._rgmUpNextItems || [])[idx];
    if (!item) return;
    showLoader(`Playing "${item.title}"…`, item.artist || 'From YouTube Music queue');
    try {
      const res = await api('/api/v1/queue/play-up-next', {
        method: 'POST',
        body: JSON.stringify({
          video_id: item.video_id || '',
          queue_index: Number.isInteger(item.queue_index) ? item.queue_index : idx,
          title: item.title || '',
          artist: item.artist || '',
          thumbnail_url: item.thumbnail_url || '',
          requested_by: guestName(),
        }),
      });
      if (res.now_playing) renderNowPlaying(res.now_playing);
      await refreshQueueAndActivity();
    } catch (err) {
      alert(err.message);
    } finally {
      hideLoader();
    }
  };
  window._rgmQueueUpNext = async (idx) => {
    const item = (window._rgmUpNextItems || [])[idx];
    if (!item || !item.video_id) return;
    await api('/api/v1/queue/add', {
      method: 'POST',
      body: JSON.stringify({ ...item, requested_by: guestName() }),
    });
    await refreshQueueAndActivity();
  };
  async function syncYouTubeQueue() {
    showLoader('Syncing with YouTube Music Queue…', 'Reading live browser queue & pushing pending Jukebox tracks');
    try {
      const res = await api('/api/v1/queue/sync', {
        method: 'POST',
        body: JSON.stringify({ direction: 'both', actor: guestName() }),
      });
      if (res.now_playing) renderNowPlaying(res.now_playing);
      state.queue = res.jukebox_queue || [];
      state.upNext = res.ytmusic_up_next || [];
      state.queueSync = res.sync || {};
      renderQueue();
      renderUpNext();
      renderSyncStatus();
    } catch (err) {
      alert(err.message);
    } finally {
      hideLoader();
    }
  }

  // ── Transport, Volume & YouTube Music Feature-Parity Controls ──
  async function sendControl(payload, toastLabel = '') {
    try {
      const res = await api('/api/v1/control', {
        method: 'POST',
        body: JSON.stringify({ ...payload, actor: guestName() }),
      });
      if (res.now_playing) renderNowPlaying(res.now_playing);
      if (res.status === 'browser_not_connected') {
        showToast('Connect YouTube Music tab first');
      } else if (res.applied === false && res.note) {
        showToast(res.note);
      } else if (toastLabel) {
        showToast(toastLabel);
      }
      await refreshQueueAndActivity();
      return res;
    } catch (err) {
      showToast(err.message);
      return null;
    }
  }
  document.querySelectorAll('[data-act]').forEach((btn) => {
    btn.onclick = async () => {
      const act = btn.dataset.act;
      const res = await sendControl({ action: act });
      if (res && res.status === 'ok' && res.now_playing) {
        const np = res.now_playing;
        if (act === 'like') showToast(np.like_status === 'like' ? 'Liked on YouTube Music' : 'Like removed');
        else if (act === 'dislike') showToast(np.like_status === 'dislike' ? 'Disliked on YouTube Music' : 'Dislike removed');
        else if (act === 'repeat') showToast(`Repeat: ${np.repeat_mode || 'off'}`);
        else if (act === 'shuffle') showToast('Shuffled YouTube Music queue');
        else if (act === 'start_radio') showToast('Started YouTube Music Radio');
      }
    };
  });
  if ($('btnAvSong')) $('btnAvSong').onclick = () => sendControl({ action: 'playback_mode', playback_mode: 'song' }, 'Switched to Song');
  if ($('btnAvVideo')) $('btnAvVideo').onclick = () => sendControl({ action: 'playback_mode', playback_mode: 'video' }, 'Switched to Video');
  const SPEEDS = [1, 1.25, 1.5, 2, 0.75];
  if ($('btnSpeed')) {
    $('btnSpeed').onclick = () => {
      const cur = Number(state.nowPlaying.playback_rate) || 1;
      const idx = SPEEDS.findIndex((s) => Math.abs(s - cur) < 0.05);
      const next = SPEEDS[(idx + 1) % SPEEDS.length];
      sendControl({ action: 'playback_rate', playback_rate: next }, `Playback speed: ${next}×`);
    };
  }
  const toggleYtAutoplay = async () => {
    const res = await sendControl({ action: 'autoplay' });
    if (res && res.now_playing && typeof res.now_playing.ytmusic_autoplay === 'boolean') {
      showToast(res.now_playing.ytmusic_autoplay ? 'YouTube Music Autoplay: On' : 'YouTube Music Autoplay: Off');
    }
  };
  if ($('btnYtAutoplayRail')) $('btnYtAutoplayRail').onclick = toggleYtAutoplay;
  if ($('btnYtAutoplayFull')) $('btnYtAutoplayFull').onclick = toggleYtAutoplay;

  // Lyrics & Related (YouTube Music Player Page Tabs Parity)
  if ($('btnCloseTrackInfo')) $('btnCloseTrackInfo').onclick = () => { $('trackInfoCard').style.display = 'none'; };
  if ($('btnShowLyrics')) {
    $('btnShowLyrics').onclick = async () => {
      $('trackInfoCard').style.display = 'block';
      $('trackInfoTitle').textContent = `🎤 Lyrics — ${state.nowPlaying.title || 'Current Track'}`;
      $('trackInfoMeta').textContent = 'Loading…';
      $('trackInfoBody').innerHTML = '<div style="color:var(--muted);font-size:12px;">Fetching official YouTube Music lyrics…</div>';
      try {
        const vid = state.nowPlaying.video_id || '';
        const res = await api(`/api/v1/lyrics${vid ? '?video_id=' + encodeURIComponent(vid) : ''}`);
        if (res.status === 'ok' && res.lyrics) {
          $('trackInfoMeta').textContent = res.source || 'YouTube Music';
          $('trackInfoBody').innerHTML = `<div class="lyrics-box">${esc(res.lyrics)}</div>`;
        } else {
          $('trackInfoMeta').textContent = '';
          $('trackInfoBody').innerHTML = `<div style="color:var(--muted);font-size:13px;">${esc(res.message || res.error || 'Lyrics not available for this track.')}</div>`;
        }
      } catch (err) {
        $('trackInfoMeta').textContent = '';
        $('trackInfoBody').innerHTML = `<div style="color:var(--red);font-size:13px;">${esc(err.message)}</div>`;
      }
    };
  }
  if ($('btnShowRelated')) {
    $('btnShowRelated').onclick = async () => {
      $('trackInfoCard').style.display = 'block';
      $('trackInfoTitle').textContent = `✨ Related to ${state.nowPlaying.title || 'Current Track'}`;
      $('trackInfoMeta').textContent = 'Loading…';
      $('trackInfoBody').innerHTML = '<div style="color:var(--muted);font-size:12px;">Fetching related tracks from YouTube Music…</div>';
      try {
        const vid = state.nowPlaying.video_id || '';
        const res = await api(`/api/v1/related${vid ? '?video_id=' + encodeURIComponent(vid) : ''}`);
        const tracks = res.tracks || [];
        $('trackInfoMeta').textContent = `${tracks.length} tracks`;
        if (!tracks.length) {
          $('trackInfoBody').innerHTML = '<div style="color:var(--muted);font-size:13px;">No related tracks available right now.</div>';
          return;
        }
        window._rgmRelatedItems = tracks;
        const partyRestricted = !state.isLoopback && state.lanControlMode === 'jukebox_queue_only';
        $('trackInfoBody').innerHTML = tracks.map((t, i) => `
          <div class="track-row">
            <img class="track-thumb" src="${esc(t.thumbnail_url || '/assets/logo.png')}" alt="" />
            <div class="track-info">
              <div class="track-title">${esc(t.title)}</div>
              <div class="track-sub">${esc([t.artist, t.album, t.duration].filter(Boolean).join(' · '))}</div>
            </div>
            <div class="track-actions">
              ${!partyRestricted && (t.video_id || t.playlist_id) ? `<button class="primary" onclick="window._rgmPickRelated(${i}, false)">▶ Play</button>` : ''}
              ${t.video_id ? `<button class="gold" onclick="window._rgmPickRelated(${i}, true)">+ Queue</button>` : ''}
            </div>
          </div>`).join('');
      } catch (err) {
        $('trackInfoMeta').textContent = '';
        $('trackInfoBody').innerHTML = `<div style="color:var(--red);font-size:13px;">${esc(err.message)}</div>`;
      }
    };
  }
  window._rgmPickRelated = async (idx, queueOnly) => {
    const item = (window._rgmRelatedItems || [])[idx];
    if (!item || (!item.video_id && !item.playlist_id)) return;
    if (queueOnly && item.video_id) {
      await api('/api/v1/queue/add', { method: 'POST', body: JSON.stringify({ ...item, requested_by: guestName() }) });
      showToast(`Queued "${item.title}"`);
    } else if (item.video_id) {
      const res = await api('/api/v1/play', { method: 'POST', body: JSON.stringify({ ...item, requested_by: guestName() }) });
      if (res.now_playing) renderNowPlaying(res.now_playing);
    } else if (item.playlist_id) {
      const res = await api('/api/v1/playlists/play', { method: 'POST', body: JSON.stringify({ playlist_id: item.playlist_id, requested_by: guestName() }) });
      if (res.now_playing) renderNowPlaying(res.now_playing);
    }
    await refreshQueueAndActivity();
  };

  // Native <dialog> Save to Playlist (with closedby light-dismiss fallback)
  if (!('closedBy' in HTMLDialogElement.prototype)) {
    const outside = (e, dlg) => {
      const r = dlg.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    for (const dlg of document.querySelectorAll('dialog[closedby="any"]')) {
      let pressedOutside = false;
      dlg.addEventListener('pointerdown', (e) => { pressedOutside = outside(e, dlg); });
      dlg.addEventListener('pointerup', (e) => { if (pressedOutside && outside(e, dlg)) dlg.close(); });
    }
  }
  if ($('btnSaveToPlaylist')) {
    $('btnSaveToPlaylist').onclick = async () => {
      const vid = state.nowPlaying.video_id || '';
      if (!vid) { showToast('Play a track first to save it to a playlist'); return; }
      const dlg = $('savePlDialog');
      $('savePlTrackLabel').textContent = `${state.nowPlaying.title || vid} — ${state.nowPlaying.artist || ''}`.replace(/\s+—\s*$/, '');
      $('savePlList').innerHTML = '<div style="color:var(--muted);font-size:12px;">Loading your YouTube Music playlists…</div>';
      dlg.showModal();
      try {
        const res = await api('/api/v1/playlists');
        const pls = (res.playlists || []).filter((p) => p.removable !== false);
        if (!pls.length) {
          $('savePlList').innerHTML = '<div style="color:var(--muted);font-size:12px;">No editable playlists found in your YouTube Music library.</div>';
          return;
        }
        window._rgmSavePls = pls;
        $('savePlList').innerHTML = pls.map((pl, i) => `
          <div class="track-row" style="padding:7px 6px;">
            <img class="track-thumb" style="width:34px;height:34px;flex:0 0 34px;" src="${esc(pl.thumbnail_url || '/assets/logo.png')}" alt="" />
            <div class="track-info">
              <div class="track-title" style="font-size:13px;">${esc(pl.title)}</div>
              <div class="track-sub" style="font-size:11px;">${esc(pl.subtitle || pl.playlist_id)}</div>
            </div>
            <button type="button" class="gold" onclick="window._rgmSaveToPlIdx(${i})" style="padding:4px 10px;font-size:11px;">+ Save</button>
          </div>`).join('');
      } catch (err) {
        $('savePlList').innerHTML = `<div style="color:var(--red);font-size:12px;">${esc(err.message)}</div>`;
      }
    };
  }
  window._rgmSaveToPlIdx = async (idx) => {
    const pl = (window._rgmSavePls || [])[idx];
    const vid = state.nowPlaying.video_id || '';
    if (!pl || !vid) return;
    try {
      const res = await api('/api/v1/playlists/add-track', {
        method: 'POST',
        body: JSON.stringify({ playlist_id: pl.playlist_id, video_id: vid, actor: guestName() }),
      });
      if (res.status === 'saved') {
        $('savePlDialog').close();
        showToast(`Saved to "${pl.title}"`);
      } else {
        showToast(res.error || 'Could not save to playlist');
      }
    } catch (err) {
      showToast(err.message);
    }
  };

  // Smooth 1s local scrubber progression while playing
  setInterval(() => {
    if (!state.nowPlaying || !state.nowPlaying.is_playing) return;
    const dur = Number(state.nowPlaying.duration_seconds) || 0;
    const cur = Number(state.nowPlaying.current_seconds) || 0;
    if (dur > 0 && cur < dur) {
      state.nowPlaying.current_seconds = cur + 1;
      $('seekSlider').value = state.nowPlaying.current_seconds;
      $('lblCurTime').textContent = fmtSec(state.nowPlaying.current_seconds);
    }
  }, 1000);

  $('seekSlider').onchange = async () => {
    sendControl({ action: 'seek', position_seconds: Number($('seekSlider').value) });
  };
  $('volSlider').onchange = async () => {
    const v = Number($('volSlider').value);
    $('lblVol').textContent = `${v}%`;
    sendControl({ action: 'volume', volume_percent: v });
  };
  const clearQueueHandler = async () => {
    await api('/api/v1/queue/clear', { method: 'POST', body: JSON.stringify({ actor: guestName() }) });
    await refreshQueueAndActivity();
  };
  const toggleAutoAdvHandler = async () => {
    const nextVal = !$('btnAutoAdv').classList.contains('active');
    const res = await api('/api/v1/queue/auto-advance', { method: 'POST', body: JSON.stringify({ enabled: nextVal }) });
    $('btnAutoAdv').classList.toggle('active', Boolean(res.auto_advance));
    if ($('btnAutoAdvFull')) $('btnAutoAdvFull').classList.toggle('active', Boolean(res.auto_advance));
  };
  $('btnClearQueue').onclick = clearQueueHandler;
  if ($('btnClearQueueFull')) $('btnClearQueueFull').onclick = clearQueueHandler;
  $('btnAutoAdv').onclick = toggleAutoAdvHandler;
  if ($('btnAutoAdvFull')) $('btnAutoAdvFull').onclick = toggleAutoAdvHandler;
  if ($('btnSyncQueueRail')) $('btnSyncQueueRail').onclick = syncYouTubeQueue;
  if ($('btnSyncQueueFull')) $('btnSyncQueueFull').onclick = syncYouTubeQueue;
  if ($('btnSyncQueueInline')) $('btnSyncQueueInline').onclick = syncYouTubeQueue;

  // ── Playlists, History & Aliases ──
  async function loadPlaylists() {
    $('playlistsList').textContent = 'Loading playlists…';
    try {
      const res = await api('/api/v1/playlists');
      const items = res.playlists || [];
      if (!items.length) {
        $('playlistsList').innerHTML = '<div style="color:var(--muted);">No playlists found yet — connect your signed-in YouTube Music tab first.</div>';
        return;
      }
      $('playlistsList').innerHTML = items.map((pl) => `
        <div class="track-row">
          <img class="track-thumb" src="${esc(pl.thumbnail_url || '/assets/logo.png')}" alt="" />
          <div class="track-info">
            <div class="track-title">
              ${esc(pl.title)}
              ${pl.removable === false ? '<span class="pill" style="margin-left:6px;padding:1px 6px;">System</span>' : ''}
            </div>
            <div class="track-sub">${esc(pl.subtitle || pl.playlist_id)}</div>
          </div>
          <div class="track-actions">
            <button class="primary" onclick="window._rgmPlayPl('${esc(pl.playlist_id)}', false)">▶ Play</button>
            <button class="gold" onclick="window._rgmPlayPl('${esc(pl.playlist_id)}', true)">🔀 Shuffle</button>
            ${state.isLoopback && pl.removable !== false ? `<button onclick="window._rgmDelPl('${esc(pl.playlist_id)}','${esc(pl.title)}')" title="Remove playlist from YouTube Music" style="border-color:rgba(248,113,113,0.45);color:#fca5a5;">🗑 Remove</button>` : ''}
          </div>
        </div>`).join('');
    } catch (err) {
      $('playlistsList').textContent = err.message;
    }
  }
  $('btnRefreshPlaylists').onclick = loadPlaylists;
  window._rgmPlayPl = async (pid, shuf) => {
    showLoader('Starting playlist…', pid);
    try {
      const res = await api('/api/v1/playlists/play', {
        method: 'POST',
        body: JSON.stringify({ playlist_id: pid, shuffle: shuf, requested_by: guestName() }),
      });
      if (res.now_playing) renderNowPlaying(res.now_playing);
      switchView('now');
    } catch (err) { alert(err.message); }
    finally { hideLoader(); }
  };
  window._rgmDelPl = async (pid, title) => {
    if (!confirm(`Remove playlist "${title || pid}" from your YouTube Music library?\n\nPlaylist ID: ${pid}`)) return;
    showLoader('Removing playlist…', title || pid);
    try {
      const res = await api('/api/v1/playlists/delete', {
        method: 'POST',
        body: JSON.stringify({ playlist_id: pid, confirm: true, actor: guestName() }),
      });
      if (res.status === 'deleted') {
        await loadPlaylists();
        await refreshQueueAndActivity();
      } else {
        alert(res.error || res.message || `Could not remove playlist (${res.status})`);
      }
    } catch (err) { alert(err.message); }
    finally { hideLoader(); }
  };

  async function loadHistoryAndAliases() {
    const [hist, aliases] = await Promise.all([
      api('/api/v1/history?limit=25').catch(() => ({ history: [] })),
      api('/api/v1/aliases?limit=30').catch(() => ({ aliases: [] })),
    ]);
    const al = aliases.aliases || [];
    $('aliasesList').innerHTML = !al.length
      ? '<div style="color:var(--muted);">No aliases saved yet.</div>'
      : al.map((a) => `
        <div class="track-row">
          <div class="track-info">
            <div class="track-title">“${esc(a.alias_text)}” → ${esc(a.title)}</div>
            <div class="track-sub">${esc(a.artist)} · ${esc(a.notes || a.video_id)}</div>
          </div>
          <button class="primary" onclick="window._rgmPlayId('${esc(a.video_id)}','${esc(a.title)}','${esc(a.artist)}','${esc(a.thumbnail_url || '')}')">▶ Play</button>
        </div>`).join('');

    const hi = hist.history || [];
    $('historyList').innerHTML = !hi.length
      ? '<div style="color:var(--muted);">No plays yet.</div>'
      : hi.map((h) => `
        <div class="track-row">
          <img class="track-thumb" src="${esc(h.thumbnail_url || '/assets/logo.png')}" alt="" />
          <div class="track-info">
            <div class="track-title">${esc(h.title)}</div>
            <div class="track-sub">${esc(h.artist)} · by ${esc(h.requested_by)} ${h.inferred_from_clue ? '· ✨ ' + esc(h.inferred_from_clue) : ''}</div>
          </div>
          <button class="gold" onclick="window._rgmPlayId('${esc(h.video_id)}','${esc(h.title)}','${esc(h.artist)}','${esc(h.thumbnail_url || '')}')">▶ Play</button>
        </div>`).join('');
  }
  $('btnSaveAlias').onclick = async () => {
    const alias_text = $('aliasClueInput').value.trim();
    const vid = $('aliasVidInput').value.trim() || state.nowPlaying.video_id || '';
    if (!alias_text || !vid) { alert('Enter a clue/nickname and either play a track or supply a video_id.'); return; }
    await api('/api/v1/aliases', {
      method: 'POST',
      body: JSON.stringify({
        alias_text,
        video_id: vid,
        title: state.nowPlaying.title || vid,
        artist: state.nowPlaying.artist || '',
        thumbnail_url: state.nowPlaying.thumbnail_url || '',
      }),
    });
    $('aliasClueInput').value = '';
    $('aliasVidInput').value = '';
    await loadHistoryAndAliases();
  };

  // ── Intranet Share & QR ──
  function renderShareTab() {
    const d = state.shareData;
    if (!d || !d.intranet_enabled) {
      $('shareQrPanel').style.display = 'none';
      return;
    }
    $('shareQrPanel').style.display = 'block';
    const tab = state.shareTab;
    let url = d.mdns_share_url || d.share_url || '';
    let svg = d.mdns_qr_svg || d.qr_svg || '';
    let desc = 'Scan with any phone on your Wi-Fi (single-label mDNS, port-free via Roshi Server Manager):';
    if (tab === 'ip') {
      url = d.ip_share_url || d.share_url || '';
      svg = d.ip_qr_svg || d.qr_svg || '';
      desc = 'Direct LAN IP pairing link (fallback if mDNS is blocked on your router):';
    } else if (tab === 'cert') {
      url = d.trust_url || d.trust_mdns_url || d.trust_ip_url || '';
      svg = d.trust_qr_svg || d.qr_svg || '';
      desc = 'Install Roshi Local CA certificate on phones/tablets for trusted HTTPS:';
    }
    $('qrSvgBox').innerHTML = svg || '<span style="color:#08101c;font-size:12px;">QR unavailable</span>';
    $('shareLinkInput').value = url;
    $('shareTabDesc').textContent = desc;
    $('shareTokenPreview').textContent = d.token_preview ? `Token: ${d.token_preview}` : '';
  }
  document.querySelectorAll('[data-share-tab]').forEach((el) => {
    el.onclick = () => {
      document.querySelectorAll('[data-share-tab]').forEach((c) => c.classList.remove('active'));
      el.classList.add('active');
      state.shareTab = el.dataset.shareTab;
      renderShareTab();
    };
  });
  async function loadShareInfo() {
    if (!state.isLoopback) return;
    try {
      const h = await api('/api/v1/hosting');
      updateHostingBadges(h);
      const s = await api('/api/v1/hosting/share');
      state.shareData = s;
      renderShareTab();
    } catch (_) {}
  }
  function updateHostingBadges(h) {
    const lan = h.mode === 'intranet';
    $('hostModePill').textContent = lan ? 'INTRANET (LAN)' : 'LOCAL ONLY';
    $('hostModePill').className = lan ? 'pill ok' : 'pill';
    $('shareStatusBadge').textContent = lan ? 'INTRANET ACTIVE' : 'LOCAL ONLY';
    $('shareStatusBadge').className = lan ? 'pill ok' : 'pill';
    state.lanControlMode = h.lan_control_mode || 'full_control';
    state.allowLanVolume = h.allow_lan_volume !== false;
    document.querySelectorAll('input[name="lanPolicy"]').forEach((r) => {
      r.checked = r.value === state.lanControlMode;
    });
    $('chkLanVol').checked = state.allowLanVolume;
    applyPermissionLocks();
  }
  $('btnEnableLan').onclick = async () => {
    const h = await api('/api/v1/hosting', { method: 'POST', body: JSON.stringify({ action: 'enable_intranet' }) });
    updateHostingBadges(h);
    await loadShareInfo();
  };
  $('btnDisableLan').onclick = async () => {
    const h = await api('/api/v1/hosting', { method: 'POST', body: JSON.stringify({ action: 'disable_intranet' }) });
    updateHostingBadges(h);
    await loadShareInfo();
  };
  $('btnRotateToken').onclick = async () => {
    const h = await api('/api/v1/hosting', { method: 'POST', body: JSON.stringify({ action: 'rotate_token' }) });
    updateHostingBadges(h);
    await loadShareInfo();
  };
  document.querySelectorAll('input[name="lanPolicy"]').forEach((r) => {
    r.onchange = async () => {
      const h = await api('/api/v1/hosting', {
        method: 'POST',
        body: JSON.stringify({ action: 'set_lan_policy', lan_control_mode: r.value, allow_lan_volume: $('chkLanVol').checked }),
      });
      updateHostingBadges(h);
    };
  });
  $('chkLanVol').onchange = async () => {
    const h = await api('/api/v1/hosting', {
      method: 'POST',
      body: JSON.stringify({ action: 'set_lan_policy', allow_lan_volume: $('chkLanVol').checked }),
    });
    updateHostingBadges(h);
  };
  $('btnCopyShareLink').onclick = () => {
    navigator.clipboard && navigator.clipboard.writeText($('shareLinkInput').value);
    $('btnCopyShareLink').textContent = 'Copied!';
    setTimeout(() => ($('btnCopyShareLink').textContent = 'Copy Link'), 1400);
  };

  // ── Chrome-First Browser Setup Cards ──
  function selectBrowserUI(bid) {
    state.selectedBrowser = bid;
    const b = (state.browsers || []).find((x) => x.id === bid) || { id: bid, name: bid, inspect_url: 'chrome://inspect/#remote-debugging' };
    document.querySelectorAll('.browser-card').forEach((c) => {
      c.classList.toggle('selected', c.dataset.bid === bid);
    });
    $('btnConnectPrimary').textContent = `Connect via Live ${b.name}`;
    $('btnOpenInspect').textContent = `Open ${b.inspect_url || 'chrome://inspect/#remote-debugging'}`;
    $('browserCallout').textContent = b.live_attach_ready
      ? `${b.name} is live and ready for instant YouTube Music profile attachment.`
      : `${b.name} is installed. Click Connect to open YouTube Music in your signed-in profile (or enable Remote Debugging if TWiN's Bridge isn't installed).`;
  }
  async function loadBrowsers() {
    if (!state.isLoopback) return;
    try {
      const data = await api('/api/v1/auth/browsers');
      state.browsers = data.browsers || [];
      const eff = data.effective_browser || data.preferred_browser || 'chrome';
      $('browserCards').innerHTML = state.browsers.map((b) => `
        <label class="browser-card ${b.id === eff ? 'selected' : ''}" data-bid="${esc(b.id)}">
          <input type="radio" name="browserChoice" value="${esc(b.id)}" ${b.id === eff ? 'checked' : ''} />
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <strong>${esc(b.name)}</strong>
            ${b.id === eff ? '<span class="pill" style="padding:1px 6px;">✓ Active</span>' : ''}
          </div>
          <div style="font-size:11px;color:${b.live_attach_ready ? 'var(--green)' : 'var(--muted)'};">
            ${b.live_attach_ready ? '● Live Profile Ready' : '○ Installed'}
          </div>
        </label>`).join('');
      document.querySelectorAll('.browser-card').forEach((card) => {
        card.onclick = () => {
          const bid = card.dataset.bid;
          selectBrowserUI(bid);
          api('/api/v1/auth/browser', { method: 'POST', body: JSON.stringify({ browser: bid }) }).catch(() => {});
        };
      });
      selectBrowserUI(eff);
    } catch (_) {}
  }
  async function connectMusic() {
    showLoader('Connecting to YouTube Music…', 'Reusing your signed-in browser profile');
    try {
      const res = await api('/api/v1/connect', {
        method: 'POST',
        body: JSON.stringify({ browser: state.selectedBrowser }),
      });
      if (res.now_playing) renderNowPlaying(res.now_playing);
      if (res.status === 'needs_browser_setup') {
        switchView('setup');
        $('browserCallout').textContent = res.message || 'Enable Remote Debugging or install TWiN Bridge to connect.';
      }
    } catch (err) {
      alert(err.message);
    } finally {
      hideLoader();
    }
  }
  $('btnConnectTop').onclick = connectMusic;
  $('btnConnectPrimary').onclick = connectMusic;
  $('btnOpenInspect').onclick = () => api('/api/v1/auth/open-remote-debugging', { method: 'POST', body: JSON.stringify({ browser: state.selectedBrowser, force_open: true }) }).catch(() => {});
  $('btnFocusBrowser').onclick = () => api('/api/v1/auth/focus-browser', { method: 'POST', body: JSON.stringify({ browser: state.selectedBrowser }) }).catch(() => {});
  $('btnRefreshBrowsers').onclick = loadBrowsers;

  // ── Canonical-Origin Guarded PWA Install ──
  const isCanonicalOrigin = window.location.protocol === 'https:' && window.location.hostname.toLowerCase() === 'roshi.music.local';
  if (isCanonicalOrigin && 'serviceWorker' in navigator) {
    navigator.serviceWorker.register('/sw.js').catch(() => {});
    window.addEventListener('beforeinstallprompt', (e) => {
      e.preventDefault();
      state.deferredPrompt = e;
      $('btnInstallApp').style.display = 'inline-flex';
    });
    api('/api/v1/app/status').then((st) => {
      if (!st.installed) {
        $('btnInstallApp').style.display = 'inline-flex';
        if (!st.dismissed) $('installModal').classList.add('open');
      }
    }).catch(() => {});
  }
  let _installOpener = null;
  function closeInstallModal() {
    $('installModal').classList.remove('open');
    if (_installOpener && typeof _installOpener.focus === 'function') _installOpener.focus();
    _installOpener = null;
  }
  $('btnInstallApp').onclick = () => {
    _installOpener = document.activeElement;
    $('installModal').classList.add('open');
    if ($('btnConfirmInstall')) $('btnConfirmInstall').focus();
  };
  $('btnDismissInstall').onclick = () => {
    closeInstallModal();
    api('/api/v1/app/dismiss-install', { method: 'POST', body: '{}' }).catch(() => {});
  };
  $('btnConfirmInstall').onclick = async () => {
    if (state.deferredPrompt) {
      state.deferredPrompt.prompt();
      await state.deferredPrompt.userChoice.catch(() => {});
      state.deferredPrompt = null;
    }
    await api('/api/v1/app/install', { method: 'POST', body: '{}' }).catch(() => {});
    closeInstallModal();
    $('btnInstallApp').style.display = 'none';
  };

  const MUSIC_DASH_I18N = {
    en: { skip: 'Skip to main content', connect: 'Connect Music', searchBtn: 'Search', playBest: '▶ Play Best', lang: 'Language' },
    es: { skip: 'Ir al contenido principal', connect: 'Conectar Música', searchBtn: 'Buscar', playBest: '▶ Reproducir Mejor', lang: 'Idioma' },
    fr: { skip: 'Aller au contenu principal', connect: 'Connecter Musique', searchBtn: 'Rechercher', playBest: '▶ Lire le meilleur', lang: 'Langue' },
    de: { skip: 'Zum Hauptinhalt springen', connect: 'Musik verbinden', searchBtn: 'Suchen', playBest: '▶ Besten abspielen', lang: 'Sprache' },
    ja: { skip: 'メインコンテンツへ移動', connect: '音楽を接続', searchBtn: '検索', playBest: '▶ ベストを再生', lang: '言語' },
    zh: { skip: '跳到主要内容', connect: '连接音乐', searchBtn: '搜索', playBest: '▶ 播放最佳', lang: '语言' },
    ko: { skip: '본문으로 건너뛰기', connect: '음악 연결', searchBtn: '검색', playBest: '▶ 추천 재생', lang: '언어' },
    pt: { skip: 'Ir para o conteúdo principal', connect: 'Conectar Música', searchBtn: 'Buscar', playBest: '▶ Tocar Melhor', lang: 'Idioma' },
    ar: { skip: 'الانتقال إلى المحتوى الرئيسي', connect: 'توصيل الموسيقى', searchBtn: 'بحث', playBest: '▶ تشغيل الأفضل', lang: 'اللغة' },
    hi: { skip: 'मुख्य सामग्री पर जाएं', connect: 'संगीत कनेक्ट करें', searchBtn: 'खोजें', playBest: '▶ सर्वश्रेष्ठ चलाएं', lang: 'भाषा' },
  };
  function initMusicLocale() {
    const supported = Object.keys(MUSIC_DASH_I18N);
    const norm = (t) => {
      if (!t) return '';
      try {
        if (typeof Intl !== 'undefined' && Intl.Locale) {
          const l = new Intl.Locale(String(t).trim()).language.toLowerCase();
          if (supported.includes(l)) return l;
        }
      } catch (_) {}
      const b = String(t).trim().toLowerCase().split(/[-_]/)[0];
      return supported.includes(b) ? b : '';
    };
    const apply = (lang) => {
      const code = norm(lang) || 'en';
      const tr = MUSIC_DASH_I18N[code] || MUSIC_DASH_I18N.en;
      document.documentElement.lang = code;
      document.documentElement.dir = code === 'ar' ? 'rtl' : 'ltr';
      const sel = $('dashLangSelect');
      if (sel) { sel.value = code; sel.setAttribute('aria-label', tr.lang); }
      const setTxt = (id, v) => { const el = $(id); if (el) el.textContent = v; };
      setTxt('dashSkipLink', tr.skip);
      setTxt('btnConnectTop', tr.connect);
      setTxt('btnSearchSubmit', tr.searchBtn);
      setTxt('btnInstantPlay', tr.playBest);
    };
    let initial = '';
    try { initial = norm(new URLSearchParams(location.search).get('lang')); } catch (_) {}
    if (!initial) { try { initial = norm(localStorage.getItem('roshi_music_locale')); } catch (_) {} }
    if (!initial) {
      const langs = Array.isArray(navigator.languages) && navigator.languages.length ? navigator.languages : [navigator.language || 'en'];
      for (const item of langs) { initial = norm(item); if (initial) break; }
    }
    apply(initial || 'en');
    const sel = $('dashLangSelect');
    if (sel) {
      sel.addEventListener('change', (ev) => {
        const next = norm(ev.target.value) || 'en';
        try { localStorage.setItem('roshi_music_locale', next); } catch (_) {}
        apply(next);
      });
    }
  }
  initMusicLocale();

  // ── Initial Load + Live SSE Sync ──
  async function refreshQueueAndActivity(live = false) {
    const [qRes, actRes] = await Promise.all([
      api(`/api/v1/queue${live ? '?live=1' : ''}`).catch(() => ({ jukebox_queue: [], ytmusic_up_next: [] })),
      api('/api/v1/activity?limit=15').catch(() => ({ activity: [] })),
    ]);
    state.queue = qRes.jukebox_queue || [];
    if (Array.isArray(qRes.ytmusic_up_next)) state.upNext = qRes.ytmusic_up_next;
    if (qRes.sync && typeof qRes.sync === 'object') state.queueSync = qRes.sync;
    if (typeof qRes.auto_advance === 'boolean') {
      $('btnAutoAdv').classList.toggle('active', qRes.auto_advance);
      if ($('btnAutoAdvFull')) $('btnAutoAdvFull').classList.toggle('active', qRes.auto_advance);
    }
    renderQueue();
    renderUpNext();
    renderSyncStatus();
    renderActivity(actRes.activity || []);
  }

  async function bootstrap() {
    applyLayout();
    try {
      const st = await api('/api/v1/status');
      state.isLoopback = Boolean(st.client_is_loopback);
      updateHostingBadges(st.hosting || {});
      renderNowPlaying(st.now_playing || {});
      const vs = st.vault || {};
      const eco = st.ecosystem || {};
      $('vaultStatsBox').innerHTML = `
        <div>Plays archived: <strong style="color:var(--text);">${vs.history_count || 0}</strong></div>
        <div>Saved aliases: <strong style="color:var(--text);">${vs.alias_count || 0}</strong></div>
        <div>Local LLM: <strong style="color:${eco.local_llm_ready ? 'var(--green)' : 'var(--muted)'};">${eco.local_llm_ready ? esc(eco.local_llm_model || 'Ready') : 'Fallback Mode'}</strong></div>
        <div>Server Mgr: <strong style="color:${eco.server_manager_online ? 'var(--green)' : 'var(--muted)'};">${eco.server_manager_online ? 'Online' : 'Standalone'}</strong></div>
      `;
    } catch (_) {}
    await refreshQueueAndActivity(false);
    // Non-blocking live pull from connected YouTube Music tab so Now Playing & Queue populate automatically
    api('/api/v1/now-playing?live=1').then((np) => {
      if (np && np.connected) renderNowPlaying(np);
      return refreshQueueAndActivity(false);
    }).catch(() => {});

    // Live SSE Stream for real-time desktop + intranet phone sync
    if (window.EventSource) {
      const es = new EventSource('/api/v1/events');
      es.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data);
          if (msg.type === 'state' && msg.data) renderNowPlaying(msg.data);
          if (msg.type === 'queue') refreshQueueAndActivity(false);
          if (msg.type === 'activity') refreshQueueAndActivity(false);
        } catch (_) {}
      };
    }
  }
  bootstrap();
})();
</script>
</body>
</html>
"""


def _make_handler(controller: MusicController, port: int) -> type[BaseHTTPRequestHandler]:
    vault = controller.vault

    class MusicDashboardHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _client_ip(self) -> str:
            return str(self.client_address[0] if self.client_address else "")

        def _is_loopback(self) -> bool:
            return is_loopback_request(self._client_ip(), self.headers)

        def _client_origin_label(self) -> str:
            return "local" if self._is_loopback() else f"intranet:{self._client_ip()}"

        def _send_bytes(self, status: int, data: bytes, content_type: str, extra_headers: dict[str, str] | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra_headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def _send_json(self, status: int, obj: Any) -> None:
            self._send_bytes(status, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0:
                return {}
            raw = self.rfile.read(min(length, 2 * 1024 * 1024))
            try:
                parsed = json.loads(raw.decode("utf-8"))
                return parsed if isinstance(parsed, dict) else {}
            except Exception:
                return {}

        def _require_auth(self) -> bool:
            ok, reason = authorize_request(self._client_ip(), self.headers, vault.config_dir)
            if not ok:
                self._send_json(401, {"error": reason})
                return False
            return True

        def _require_scope(self, scope: str) -> bool:
            allowed, reason = check_lan_action_allowed(scope, is_loopback=self._is_loopback(), state_dir=vault.config_dir)
            if not allowed:
                self._send_json(403, {"error": reason, "scope": scope})
                return False
            return True

        def _serve_asset(self, rel_path: str) -> None:
            clean = Path(rel_path).name
            target = (ASSETS_DIR / clean).resolve()
            if not target.is_file() or target.parent != ASSETS_DIR.resolve():
                self._send_json(404, {"error": "Asset not found"})
                return
            ctype, _ = mimetypes.guess_type(str(target))
            self._send_bytes(200, target.read_bytes(), ctype or "application/octet-stream")

        def _serve_sse(self) -> None:
            if not self._require_auth():
                return
            q: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=64)

            def _on_evt(msg: dict[str, Any]) -> None:
                try:
                    q.put_nowait(msg)
                except queue.Full:
                    pass

            controller.add_listener(_on_evt)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            try:
                # Initial snapshot push
                init_payload = json.dumps({"type": "state", "data": controller.get_cached_state()})
                self.wfile.write(f"data: {init_payload}\n\n".encode("utf-8"))
                self.wfile.flush()
                deadline = time.monotonic() + 300.0
                while time.monotonic() < deadline:
                    try:
                        msg = q.get(timeout=15.0)
                        line = f"data: {json.dumps(msg, ensure_ascii=False)}\n\n".encode("utf-8")
                        self.wfile.write(line)
                        self.wfile.flush()
                    except queue.Empty:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            finally:
                controller.remove_listener(_on_evt)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            qs = urllib.parse.parse_qs(parsed.query)

            if path == "/api/v1/health":
                return self._send_json(
                    200,
                    {
                        "status": "ok",
                        "service_id": SERVICE_ID,
                        "service_name": SERVICE_NAME,
                        "version": __version__,
                        "canonical_url": f"{CANONICAL_URL}/",
                    },
                )
            if path == "/manifest.webmanifest":
                return self._send_bytes(
                    200,
                    json.dumps(build_web_manifest(), indent=2).encode("utf-8"),
                    "application/manifest+json; charset=utf-8",
                )
            if path == "/sw.js":
                return self._send_bytes(200, SERVICE_WORKER_JS.encode("utf-8"), "application/javascript; charset=utf-8")
            if path.startswith("/assets/"):
                return self._serve_asset(path[len("/assets/") :])

            if not self._require_auth():
                return

            if path in ("/", "/index.html", "/setup"):
                return self._send_bytes(200, DASHBOARD_HTML.encode("utf-8"), "text/html; charset=utf-8")
            if path == "/api/v1/events":
                return self._serve_sse()
            if path == "/api/v1/status":
                return self._send_json(
                    200,
                    {
                        "service_id": SERVICE_ID,
                        "service_name": SERVICE_NAME,
                        "version": __version__,
                        "client_is_loopback": self._is_loopback(),
                        "hosting": get_hosting_status(vault.config_dir, port=port),
                        "vault": vault.get_stats(),
                        "now_playing": controller.get_cached_state(),
                        "ecosystem": get_ecosystem_status(),
                    },
                )
            if path == "/api/v1/now-playing":
                live = (qs.get("live", ["0"])[0] or "0").lower() in ("1", "true", "yes")
                return self._send_json(200, controller.get_now_playing(live_refresh=live))
            if path == "/api/v1/search":
                q = qs.get("q", [""])[0]
                flt = qs.get("filter", ["songs"])[0]
                lim = int(qs.get("limit", ["10"])[0] or 10)
                return self._send_json(200, controller.search_music(q, filter_type=flt, limit=lim))
            if path == "/api/v1/queue":
                live = (qs.get("live", ["0"])[0] or "0").lower() in ("1", "true", "yes")
                return self._send_json(200, controller.get_queue(live_refresh=live))
            if path == "/api/v1/playlists":
                return self._send_json(200, controller.list_playlists())
            if path == "/api/v1/lyrics":
                vid = qs.get("video_id", [""])[0]
                return self._send_json(200, controller.get_lyrics(vid))
            if path == "/api/v1/related":
                vid = qs.get("video_id", [""])[0]
                lim = int(qs.get("limit", ["12"])[0] or 12)
                return self._send_json(200, controller.get_related(vid, limit=lim))
            if path == "/api/v1/history":
                lim = int(qs.get("limit", ["30"])[0] or 30)
                q = qs.get("q", [""])[0]
                return self._send_json(200, {"history": vault.get_history(limit=lim, query=q)})
            if path == "/api/v1/aliases":
                lim = int(qs.get("limit", ["50"])[0] or 50)
                return self._send_json(200, {"aliases": vault.list_aliases(limit=lim)})
            if path == "/api/v1/activity":
                lim = int(qs.get("limit", ["25"])[0] or 25)
                return self._send_json(200, {"activity": vault.get_recent_activity(limit=lim)})
            if path == "/api/v1/hosting":
                return self._send_json(200, get_hosting_status(vault.config_dir, port=port))
            if path == "/api/v1/auth/browsers":
                return self._send_json(200, discover_system_browsers(vault.config_dir))
            if path == "/api/v1/app/status":
                return self._send_json(200, get_app_install_status(vault.config_dir))
            return self._send_json(404, {"error": "Not found"})

        def do_POST(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path

            if not self._require_auth():
                return
            body = self._read_json()
            origin = self._client_origin_label()
            actor = str(body.get("requested_by") or body.get("actor") or ("host" if self._is_loopback() else "Intranet Guest")).strip()[:48]

            try:
                if path == "/api/v1/infer":
                    res = controller.infer_song(
                        str(body.get("clue") or body.get("query") or ""),
                        limit=int(body.get("limit") or 5),
                        use_local_llm=bool(body.get("use_local_llm", True)),
                    )
                    return self._send_json(200, res)

                if path == "/api/v1/play":
                    queue_only = bool(body.get("queue_only", False))
                    scope = "queue" if queue_only else "transport"
                    if not self._require_scope(scope):
                        return
                    if body.get("video_id") and not body.get("query"):
                        res = controller.play_track_by_id(
                            video_id=str(body.get("video_id") or ""),
                            title=str(body.get("title") or ""),
                            artist=str(body.get("artist") or ""),
                            album=str(body.get("album") or ""),
                            duration=str(body.get("duration") or ""),
                            thumbnail_url=str(body.get("thumbnail_url") or ""),
                            playlist_id=str(body.get("playlist_id") or ""),
                            shuffle=bool(body.get("shuffle", False)),
                            requested_by=actor,
                            client_origin=origin,
                            inferred_from_clue=str(body.get("inferred_from_clue") or ""),
                        )
                    else:
                        res = controller.play_song(
                            query=str(body.get("query") or ""),
                            video_id=str(body.get("video_id") or ""),
                            playlist_id=str(body.get("playlist_id") or ""),
                            infer=body.get("infer"),
                            queue_only=queue_only,
                            play_next=bool(body.get("play_next", False)),
                            requested_by=actor,
                            client_origin=origin,
                        )
                    return self._send_json(200, res)

                if path == "/api/v1/control":
                    act = str(body.get("action") or "").strip().lower()
                    scope = "volume" if act in ("volume", "mute", "unmute", "toggle_mute") else "transport"
                    if not self._require_scope(scope):
                        return
                    res = controller.control_playback(
                        act,
                        position_seconds=body.get("position_seconds"),
                        delta_seconds=body.get("delta_seconds"),
                        volume_percent=body.get("volume_percent"),
                        repeat_mode=body.get("repeat_mode"),
                        playback_rate=body.get("playback_rate"),
                        playback_mode=body.get("playback_mode"),
                        autoplay=body.get("autoplay"),
                        video_id=str(body.get("video_id") or ""),
                        actor=actor,
                        client_origin=origin,
                    )
                    return self._send_json(200, res)

                if path == "/api/v1/queue/add":
                    if not self._require_scope("queue"):
                        return
                    res = controller.add_to_queue(
                        video_id=str(body.get("video_id") or ""),
                        title=str(body.get("title") or ""),
                        artist=str(body.get("artist") or ""),
                        album=str(body.get("album") or ""),
                        duration_text=str(body.get("duration") or body.get("duration_text") or ""),
                        duration_seconds=int(body.get("duration_seconds") or 0),
                        thumbnail_url=str(body.get("thumbnail_url") or ""),
                        url=str(body.get("url") or ""),
                        requested_by=actor,
                        client_origin=origin,
                        inferred_from_clue=str(body.get("inferred_from_clue") or ""),
                        play_next=bool(body.get("play_next", False)),
                    )
                    return self._send_json(200, res)

                if path == "/api/v1/queue/sync":
                    if not self._require_scope("queue"):
                        return
                    res = controller.sync_queue(direction=str(body.get("direction") or "both"))
                    return self._send_json(200, res)

                if path == "/api/v1/queue/play-up-next":
                    if not self._require_scope("transport"):
                        return
                    res = controller.play_up_next_item(
                        video_id=str(body.get("video_id") or ""),
                        queue_index=int(body.get("queue_index") if body.get("queue_index") is not None else -1),
                        title=str(body.get("title") or ""),
                        artist=str(body.get("artist") or ""),
                        thumbnail_url=str(body.get("thumbnail_url") or ""),
                        requested_by=actor,
                        client_origin=origin,
                    )
                    return self._send_json(200, res)

                if path == "/api/v1/queue/upvote":
                    if not self._require_scope("queue"):
                        return
                    updated = vault.queue_upvote(int(body.get("id") or 0))
                    if not updated:
                        return self._send_json(404, {"error": "Queue item not found"})
                    vault.log_activity(actor=actor, action="upvote", detail=updated["title"], origin=origin)
                    controller._emit_event("queue", {"items": vault.queue_list()})
                    return self._send_json(200, {"queue_item": updated})

                if path == "/api/v1/queue/play":
                    if not self._require_scope("transport"):
                        return
                    res = controller.play_queue_item(int(body.get("id") or 0), actor=actor, client_origin=origin)
                    return self._send_json(200, res)

                if path == "/api/v1/queue/remove":
                    if not self._require_scope("transport"):
                        return
                    removed = vault.queue_remove(int(body.get("id") or 0))
                    controller._emit_event("queue", {"items": vault.queue_list()})
                    return self._send_json(200, {"removed": removed})

                if path == "/api/v1/queue/clear":
                    if not self._require_scope("transport"):
                        return
                    count = vault.queue_clear()
                    vault.log_activity(actor=actor, action="clear_queue", detail=f"Cleared {count} tracks", origin=origin)
                    controller._emit_event("queue", {"items": vault.queue_list()})
                    return self._send_json(200, {"cleared": count})

                if path == "/api/v1/queue/auto-advance":
                    if not self._require_scope("transport"):
                        return
                    return self._send_json(200, controller.set_auto_advance(bool(body.get("enabled", True))))

                if path == "/api/v1/playlists/play":
                    if not self._require_scope("transport"):
                        return
                    res = controller.play_playlist(
                        str(body.get("playlist_id") or body.get("name") or ""),
                        shuffle=bool(body.get("shuffle", False)),
                        requested_by=actor,
                        client_origin=origin,
                    )
                    return self._send_json(200, res)

                if path == "/api/v1/playlists/add-track":
                    if not self._require_scope("transport"):
                        return
                    res = controller.add_track_to_playlist(
                        str(body.get("playlist_id") or ""),
                        str(body.get("video_id") or ""),
                        actor=actor,
                        client_origin=origin,
                    )
                    return self._send_json(200, res)

                if path == "/api/v1/playlists/delete":
                    if not self._require_scope("host_only"):
                        return
                    confirmed = bool(body.get("confirm", False))
                    res = controller.delete_playlist(
                        str(body.get("playlist_id") or body.get("name") or ""),
                        dry_run=not confirmed,
                        confirm=confirmed,
                        actor=actor,
                        client_origin=origin,
                    )
                    return self._send_json(200, res)

                if path == "/api/v1/aliases":
                    if not self._require_scope("queue"):
                        return
                    saved = vault.save_alias(
                        alias_text=str(body.get("alias_text") or ""),
                        video_id=str(body.get("video_id") or ""),
                        title=str(body.get("title") or ""),
                        artist=str(body.get("artist") or ""),
                        album=str(body.get("album") or ""),
                        thumbnail_url=str(body.get("thumbnail_url") or ""),
                        notes=str(body.get("notes") or f"Saved by {actor}"),
                    )
                    return self._send_json(200, {"alias": saved})

                # ── Host-Only Endpoints (Loopback Required) ──
                if path == "/api/v1/connect":
                    if not self._require_scope("host_only"):
                        return
                    res = controller.connect(browser_id=str(body.get("browser") or ""))
                    return self._send_json(200, res)

                if path == "/api/v1/auth/browser":
                    if not self._require_scope("host_only"):
                        return
                    saved = save_preferred_browser(str(body.get("browser") or "chrome"), vault.config_dir)
                    return self._send_json(200, {"preferred_browser": saved})

                if path == "/api/v1/auth/open-remote-debugging":
                    if not self._require_scope("host_only"):
                        return
                    res = open_remote_debugging_setup(
                        str(body.get("browser") or "chrome"),
                        force_open=bool(body.get("force_open", True)),
                    )
                    return self._send_json(200, res)

                if path == "/api/v1/auth/focus-browser":
                    if not self._require_scope("host_only"):
                        return
                    ok = bring_browser_window_to_front(str(body.get("browser") or "chrome"))
                    return self._send_json(200, {"focused": ok})

                if path == "/api/v1/hosting":
                    if not self._require_scope("host_only"):
                        return
                    act = str(body.get("action") or "status").lower()
                    if act == "enable_intranet":
                        return self._send_json(
                            200,
                            enable_intranet(
                                vault.config_dir,
                                lan_control_mode=body.get("lan_control_mode"),
                                allow_lan_volume=body.get("allow_lan_volume"),
                                port=port,
                            ),
                        )
                    if act == "disable_intranet":
                        return self._send_json(200, disable_intranet(vault.config_dir, port=port))
                    if act == "rotate_token":
                        return self._send_json(200, rotate_token(vault.config_dir, port=port))
                    if act == "set_lan_policy":
                        return self._send_json(
                            200,
                            set_lan_policy(
                                vault.config_dir,
                                lan_control_mode=body.get("lan_control_mode"),
                                allow_lan_volume=body.get("allow_lan_volume"),
                                port=port,
                            ),
                        )
                    return self._send_json(200, get_hosting_status(vault.config_dir, port=port))

                if path == "/api/v1/app/install":
                    if not self._require_scope("host_only"):
                        return
                    return self._send_json(200, mark_app_install_state(installed=True, state_dir=vault.config_dir))
                if path == "/api/v1/app/dismiss-install":
                    if not self._require_scope("host_only"):
                        return
                    return self._send_json(200, mark_app_install_state(dismissed=True, state_dir=vault.config_dir))
                if path == "/api/v1/app/open":
                    if not self._require_scope("host_only"):
                        return
                    return self._send_json(200, open_dashboard_window(port=port))

                return self._send_json(404, {"error": "Not found"})
            except ValueError as exc:
                return self._send_json(400, {"error": str(exc)})
            except Exception as exc:
                return self._send_json(500, {"error": str(exc)})

    return MusicDashboardHandler


def build_dashboard_server(
    *,
    port: int = DEFAULT_DASHBOARD_PORT,
    controller: MusicController | None = None,
    bind_host: str | None = None,
) -> tuple[ThreadingHTTPServer, int, MusicController]:
    """Create the wrapped HTTP server (with offline QR LAN sharing & open-port fallback)."""
    ctrl = controller or MusicController()
    hosting = get_hosting_status(ctrl.vault.config_dir, port=port)
    host = bind_host or hosting["bind_host"]

    actual_port_box = [int(port)]

    def _lan_state(_h: Any) -> dict[str, Any]:
        hc = load_hosting_config(ctrl.vault.config_dir)
        return {
            "intranet_enabled": str(hc.get("mode") or "local_only") == "intranet" or host in ("0.0.0.0", "::"),
            "require_auth": bool(hc.get("require_auth", True)),
            "bearer_token": str(hc.get("bearer_token") or "").strip(),
            "port": actual_port_box[0],
        }

    wrapped = wrap_handler_with_lan_share(
        _make_handler(ctrl, port),
        service_name="Roshi's Google Music Studio",
        local_hostname=CANONICAL_HOSTNAME,
        get_state_fn=_lan_state,
    )
    httpd, actual_port, _fell_back = bind_http_server_with_fallback(
        ThreadingHTTPServer, host, int(port), wrapped
    )
    actual_port_box[0] = actual_port
    return httpd, actual_port, ctrl


def serve_dashboard(
    *,
    port: int = DEFAULT_DASHBOARD_PORT,
    controller: MusicController | None = None,
    register_server_manager: bool = True,
) -> None:
    """Run the Roshi Google Music Sanctuary Studio HTTP server (foreground)."""
    httpd, actual_port, ctrl = build_dashboard_server(port=port, controller=controller)
    hosting = get_hosting_status(ctrl.vault.config_dir, port=actual_port)

    if register_server_manager:
        threading.Thread(
            target=register_with_server_manager,
            kwargs={"port": actual_port, "expected_exposure": hosting["mode"]},
            daemon=True,
        ).start()

    # Lightweight auto-advance watchdog for Shared Jukebox Queue
    stop_evt = threading.Event()

    def _watchdog() -> None:
        while not stop_evt.wait(6.0):
            try:
                ctrl.check_auto_advance_once()
            except Exception:
                pass

    threading.Thread(target=_watchdog, name="roshi-music-jukebox-watchdog", daemon=True).start()

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop_evt.set()
        httpd.server_close()
