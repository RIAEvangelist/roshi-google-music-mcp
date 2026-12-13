---
name: roshi-google-music-mcp
description: >-
  100% local Google / YouTube Music (`music.youtube.com`) agent controller, 4-stage song inference
  from lyrics/movie scenes/vibes/clues, live search & playback, shared intranet jukebox dashboard
  with offline QR pairing (`https://roshi.music.local/`), and SQLite FTS5 history & alias vault.
  Use when the user asks to play, pause, skip, search, infer a song from clues, queue tracks,
  manage playlists, or share music control across their local intranet.
---

# Roshi's Google Music MCP

Control Google / YouTube Music (`music.youtube.com`) from any AI agent, the Studio dashboard (`https://roshi.music.local/`), or phones/laptops on your intranet.

## Core Workflows

1. **Play a song by name or vague clue (Smart Auto-Infer)**:
   - Call `play_song(query="...")` — direct queries (`"Daft Punk Instant Crush"`) search YouTube Music immediately; indirect clues (*"that synth song from Stranger Things when Max runs from Vecna"*, partial lyrics, vibes) automatically invoke the 4-stage song inference engine (Local Vault/Aliases → Roshi Local LLM via Environment/Model Manager → Multi-Query Innertube → iTunes verification).
   - If the user wants to browse candidates before playing, call `infer_song(clue="...")` first.

2. **Live Playback Control**:
   - Use `get_now_playing()` to inspect the active track, timestamp, volume, shuffle/repeat, like state, and Up Next queue.
   - Use `control_playback(action=...)` for `play`, `pause`, `toggle`, `next`, `previous`, `seek`, `volume`, `mute`, `unmute`, `toggle_mute`, `shuffle`, `repeat`, `like`, `dislike`, `unlike`.
   - Use `list_playlists()`, `play_playlist(...)`, and `delete_playlist(playlist_id_or_name, dry_run=True)` (always previewing first and requiring user confirmation before calling `dry_run=False, confirm=True`).

3. **Shared Intranet Jukebox & Dashboard (`https://roshi.music.local/`)**:
   - Call `open_dashboard()` to start the Studio daemon and launch `https://roshi.music.local/` as a native desktop app window.
   - Call `manage_hosting(action="enable_intranet", lan_control_mode="full_control"|"jukebox_queue_only")` to enable authenticated LAN sharing so phones on the user's Wi-Fi can scan the offline QR code on the host dashboard and control playback or queue/upvote songs.
   - Use `manage_queue(action="list"|"add"|"upvote"|"play_item"|"remove"|"clear"|"set_auto_advance")` to coordinate the shared queue.

4. **Browser Connection**:
   - Prefers **TWiN's Bridge** MV3 extension (zero CDP prompts) and falls back cleanly to Live Chrome Profile CDP via `connect_music_browser()`.
   - Never ask for Google passwords or bypass 2FA; reuse the user's signed-in browser profile.
