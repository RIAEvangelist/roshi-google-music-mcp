<!-- mcp-name: io.github.RIAEvangelist/roshi-google-music-mcp -->

<p align="center">
  <a href="https://riaevangelist.github.io/roshi-google-music-mcp/">
    <img src="assets/roshi-google-music-mcp-header.png" alt="Roshi's Google Music MCP" width="100%" />
  </a>
</p>

<h1 align="center">Roshi's Google Music MCP</h1>

<p align="center">
  <strong>100% Local Google / YouTube Music Agent Controller · 4-Stage Song Inference from Clues · Live Search &amp; Playback · Shared Intranet Jukebox Dashboard with Offline QR Pairing · SQLite FTS5 Vault</strong>
</p>

<p align="center">
  <a href="https://riaevangelist.github.io/roshi-google-music-mcp/">Documentation Site</a> ·
  <a href="https://riaevangelist.github.io/roshi-google-music-mcp/capabilities.html">Capabilities &amp; Inference</a> ·
  <a href="https://riaevangelist.github.io/roshi-google-music-mcp/intranet.html">Intranet Jukebox</a> ·
  <a href="https://riaevangelist.github.io/roshi-google-music-mcp/setup.html">Setup &amp; CLI</a> ·
  <a href="https://github.com/RIAEvangelist/roshi-google-music-mcp">GitHub Repository</a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/version-0.1.3-d4a853?style=flat-square" alt="Version 0.1.3" />
  <img src="https://img.shields.io/badge/python-%3E%3D3.10-38bdf8?style=flat-square" alt="Python >= 3.10" />
  <img src="https://img.shields.io/badge/MCP-2.x%20stdio%20%7C%20HTTP-e11d48?style=flat-square" alt="MCP 2.x" />
  <img src="https://img.shields.io/badge/AI%20Hosts-Hermes%20%7C%20Antigravity%20%7C%20Claude%20%7C%20Codex%20%7C%20VS%20Code-0d1728?style=flat-square" alt="Multi-AI Hosts" />
  <img src="https://img.shields.io/badge/platforms-Windows%20%7C%20macOS%20%7C%20Linux-34d399?style=flat-square" alt="Platforms" />
  <img src="https://img.shields.io/badge/license-MIT-d4a853?style=flat-square" alt="MIT License" />
</p>

<p align="center">
  <strong>Available On:</strong>
  <a href="https://pypi.org/project/roshi-google-music-mcp/">PyPI</a> ·
  <a href="https://registry.modelcontextprotocol.io/v0.1/servers?search=io.github.RIAEvangelist/roshi-google-music-mcp">Official MCP Registry</a> ·
  <a href="https://glama.ai/mcp/servers/@RIAEvangelist/roshi-google-music-mcp"><strong>Glama Directory</strong></a>
</p>

<p align="center">
  <a href="https://glama.ai/mcp/servers/@RIAEvangelist/roshi-google-music-mcp">
    <img width="380" height="200" src="https://glama.ai/mcp/servers/@RIAEvangelist/roshi-google-music-mcp/badge" alt="Roshi's Google Music MCP on Glama" />
  </a>
</p>

> **Local-First Notice:** `roshi-google-music-mcp` is designed to be **installed and run 100% locally on your own machine, device, or private server** — never a cloud SaaS. Your YouTube Music session stays inside your real browser profile, your listening history and saved song aliases live strictly on hardware you control, and the Studio dashboard defaults to `local_only` (`127.0.0.1`) with opt-in authenticated Intranet (LAN) jukebox sharing.

---

## Why Roshi's Google Music MCP?

Control **Google / YouTube Music (`music.youtube.com`)** seamlessly from **Hermes**, **OpenClaw**, **Antigravity**, **Claude Code**, **Codex**, **VS Code**, **goose**, **Cline**, standalone CLI scripts, the **Sanctuary Studio Dashboard** (`https://roshi.music.local/`), or any phone/tablet on your local Wi-Fi:

- **Live Playback Control (Zero API Signups, Zero Passwords)** — attaches to your already-signed-in `music.youtube.com` tab via **TWiN's Bridge** (preferred, zero CDP prompts) or **Live Chrome Profile CDP** with anti-freeze idle detach and Roshi's luminous *"Under Agent Control"* tab indicator. Play, pause, skip, previous, seek, adjust volume, mute, shuffle, repeat, thumbs up/down, and launch library playlists.
- **4-Stage Song Inference Engine ("Infer the Song from Any Clue")** — don't remember the title? Give it half-remembered lyrics (*"the song that goes is this the real life"*), a movie/TV/game scene (*"that synth song from Stranger Things when Max runs from Vecna"*), an era/instrument description, a mood/activity, or a personal nickname (*"our road trip anthem"*):
  1. **Local SQLite FTS5 Vault & Saved Aliases** (`<5 ms` recall)
  2. **Roshi Local LLM Reasoning** (delegated via `roshi-environment-mcp` / `roshi-model-manager-mcp` whenever a local LLM is running)
  3. **Multi-Query YouTube Music Innertube Search** (lyric expansion, soundtrack/OST cues, mood queries)
  4. **iTunes Canonical Cross-Verification & Confidence Ranking** — returns the best playable match with honest reasoning + runner-up alternatives.
- **Shared Intranet Jukebox & Phone Remote (`https://roshi.music.local/`)** — flip on opt-in **Intranet (LAN)** mode to display a pure-offline **SVG QR code** (`#pair=<token>` → `HttpOnly` HMAC cookie, single-label mDNS `http://<machine>-roshi-music.local/`, zero query-string token leakage). Choose between:
  - **Full DJ Control** — family, friends, or teammates on your Wi-Fi can play, pause, skip, seek, adjust volume, search, infer songs, and queue tracks from their phone.
  - **Party Jukebox Mode (`jukebox_queue_only`)** — guests can search, infer songs, add tracks to the shared queue, and **upvote** what plays next, while playback controls stay host-only!
- **Real-Time Live Studio Dashboard** — multi-column dark-gold sanctuary UI with resizable & collapsible side rails, **Theater Mode (`T`)**, **Immersive Fullscreen (`F`)**, animated **Zen Mokugyo & Mallet** loader, live Server-Sent Events (`/api/v1/events`) sync across all devices, and a responsive mobile remote bar.

---

## Quick Install & Multi-AI Host Setup

### 1. Zero-Config MCP (`stdio` — Hermes, OpenClaw, Antigravity, Claude Code, Codex, VS Code, Cline, goose)

```json
{
  "mcpServers": {
    "roshi-google-music-mcp": {
      "command": "python",
      "args": ["/path/to/roshi-google-music-mcp/bootstrap_mcp.py"]
    }
  }
}
```

### 2. Standalone CLI (Hermes / Shell / Automation)

```bash
git clone https://github.com/RIAEvangelist/roshi-google-music-mcp.git
cd roshi-google-music-mcp
pip install -e .

# Run full diagnostics (TWiN's Bridge, Chrome CDP, local LLM, vault & hosting)
roshi-google-music-cli doctor

# Connect to your signed-in YouTube Music tab
roshi-google-music-cli connect

# Search directly or infer a song from a clue
roshi-google-music-cli search "Daft Punk Instant Crush"
roshi-google-music-cli infer "that 80s synth song from Stranger Things when Max runs from Vecna"

# Smart one-shot play (auto-detects direct queries vs indirect clues!)
roshi-google-music-cli play "the song that goes hello darkness my old friend"
roshi-google-music-cli play "Bohemian Rhapsody Queen" --queue

# Control live playback
roshi-google-music-cli control pause
roshi-google-music-cli control volume --volume 60
roshi-google-music-cli control next

# Launch the Studio Dashboard at https://roshi.music.local/
roshi-google-music-cli hosting start
roshi-google-music-cli hosting open-dashboard

# Opt into Intranet Sharing (Party Jukebox mode or Full Control)
roshi-google-music-cli hosting enable-intranet --policy jukebox_queue_only
```

---

## MCP Tools Reference

| Tool | Purpose |
|---|---|
| `music_doctor` | Diagnostics: OS storage paths, TWiN's Bridge / Live Chrome CDP readiness, local LLM status, vault stats & hosting |
| `connect_music_browser` | Attach to your real signed-in `music.youtube.com` tab (TWiN's Bridge preferred, Chrome CDP fallback) |
| `get_now_playing` | Live track title, artist, album, artwork, timestamp, volume, shuffle/repeat, like status & Up Next |
| `control_playback` | `play`, `pause`, `toggle`, `next`, `previous`, `seek`, `volume`, `mute`, `unmute`, `shuffle`, `repeat`, `like`, `dislike`, `unlike` |
| `search_music` | Direct YouTube Music search (`songs`, `videos`, `albums`, `artists`, `playlists`, `all`) via Innertube |
| `infer_song` | 4-stage song inference from lyrics, movie/TV/game scenes, vibe, era, instruments, or aliases |
| `play_song` | One-shot smart search/infer + immediate play or shared queue add (supports `dry_run=True`) |
| `manage_queue` | `list`, `add`, `upvote`, `play_item`, `remove`, `clear`, `set_auto_advance` on the Shared Intranet Jukebox Queue |
| `list_playlists` / `play_playlist` / `delete_playlist` | Browse, launch (with optional `shuffle=True`), or safely remove user playlists (`dry_run=True` preview first; system playlists protected) |
| `manage_history_and_aliases` | Search local FTS5 play history and save personal song nicknames/clues (`"our road trip anthem"`) |
| `manage_hosting` | `status`, `enable_intranet`, `disable_intranet`, `set_lan_policy`, `rotate_token`, `get_share_info`, `start` |
| `open_dashboard` | Start the Studio daemon if needed and launch `https://roshi.music.local/` as a native chromeless desktop app |

---

## Unified Storage & Roshi Ecosystem Integration

All user state, SQLite FTS5 databases, hosting config, and logs live strictly outside source repositories under the unified OS-native TWiN/Roshi storage root (overridable via `TWIN_ROSHI_HOME` or `ROSHI_GOOGLE_MUSIC_HOME`):

- **Windows:** `%LOCALAPPDATA%\TWiN\Roshi-MCP\google-music\` (`state/`, `vault/`, `exports/`, `logs/`)
- **macOS:** `~/Library/Application Support/TWiN/Roshi-MCP/google-music/`
- **Linux:** `${XDG_DATA_HOME:-~/.local/share}/TWiN/Roshi-MCP/google-music/`

Integrates seamlessly (and degrades cleanly when standalone) with the Roshi Core Boot Quartet:
- **Roshi Server Manager** (`https://roshi.servers.local/`) — auto-registers `https://roshi.music.local/` (`auto_start=False`, on-demand), local HTTPS reverse proxy, single-label mDNS, and LAN `/trust` CA bootstrap.
- **Roshi Environment & Model Manager** (`https://roshi.env.local/` · `https://roshi.models.local/`) — reuses any already-running local LLM for Stage 2 song inference without spawning unmanaged model runtimes.
- **Roshi Agent Board** (`https://roshi.board.local/`) — optional cross-AI event notifications.

---

## Accessibility & Internationalization (WAI-ARIA 1.2 + 10 Locales)

The documentation site ([`site/app.js`](site/app.js)), local Intranet Jukebox Studio ([`google_music_mcp/dashboard.py`](google_music_mcp/dashboard.py), [`google_music_mcp/hosting.py`](google_music_mcp/hosting.py)), and Intranet sign-in gate ([`google_music_mcp/lan_share.py`](google_music_mcp/lan_share.py)) support standards-based accessibility and browser locale detection:

- **WAI-ARIA 1.2 & Keyboard Ergonomics:** Semantic landmarks, skip-to-content navigation, accessible player/queue controls, and keyboard focus management.
- **10 Languages with RTL Support (`Intl.Locale`):** Browser auto-detection and switcher support for `en`, `es`, `fr`, `de`, `ja`, `zh`, `ko`, `pt`, `ar` (RTL `dir="rtl"`), and `hi`.

---

## The Wizard Nexus & Roshi Ecosystem

**Roshi's Google Music MCP** is built by **RIAEvangelist (Roshi)** as part of **The Wizard Nexus (TWiN)** local-first AI ecosystem:

- **The Wizard Nexus:** [https://thewizardnexus.com/](https://thewizardnexus.com/) · **Technology & Architecture:** [https://thewizardnexus.com/technology.html](https://thewizardnexus.com/technology.html)
- **Roshi MCP Environment & Storefront:** [https://roshi.thewizardnexus.com/](https://roshi.thewizardnexus.com/)
- **Companion TWiN Platforms:** **Redress** ([https://redress.thewizardnexus.com/](https://redress.thewizardnexus.com/)) · **Sentinel** ([https://sentinel.thewizardnexus.com/](https://sentinel.thewizardnexus.com/)) · **PreCrisis** ([https://precrisis.ai/](https://precrisis.ai/))
- **Documentation Site:** [https://riaevangelist.github.io/roshi-google-music-mcp/](https://riaevangelist.github.io/roshi-google-music-mcp/)

---

## License

MIT License © 2026 RIAEvangelist (Roshi) — see [LICENSE](LICENSE). Commercial storefront & ecosystem information: [https://roshi.thewizardnexus.com/](https://roshi.thewizardnexus.com/).
