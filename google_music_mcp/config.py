"""Configuration and unified OS-native TWiN/Roshi storage paths for Roshi's Google Music MCP.

Storage Standard (`TWiN/Roshi-MCP`):
  - Windows: `%LOCALAPPDATA%\\TWiN\\Roshi-MCP\\google-music\\` (`state/`, `vault/`, `exports/`, `logs/`)
  - macOS:   `~/Library/Application Support/TWiN/Roshi-MCP/google-music/`
  - Linux:   `${XDG_DATA_HOME:-~/.local/share}/TWiN/Roshi-MCP/google-music/`
  - Shared:  `<root>/shared/` (`auth_preferences.json`, `privacy_patterns.json`)
  - Overridable via `TWIN_ROSHI_HOME` or `ROSHI_GOOGLE_MUSIC_HOME`.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from . import CANONICAL_HOSTNAME, DEFAULT_DASHBOARD_PORT

YTMUSIC_ORIGIN = "https://music.youtube.com"
YTMUSIC_HOME_URL = "https://music.youtube.com/"
YTMUSIC_SEARCH_URL = "https://music.youtube.com/search"
YTMUSIC_WATCH_URL = "https://music.youtube.com/watch"
YTMUSIC_PLAYLIST_URL = "https://music.youtube.com/playlist"
YTMUSIC_INNERTUBE_BASE = "https://music.youtube.com/youtubei/v1"


def get_twin_roshi_root() -> Path:
    """Return the unified OS-native TWiN/Roshi-MCP shared storage root."""
    override = os.environ.get("TWIN_ROSHI_HOME", "").strip()
    if override:
        return Path(os.path.expanduser(override)).resolve()
    if sys.platform == "win32":
        local_app = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return (Path(local_app) / "TWiN" / "Roshi-MCP").resolve()
    if sys.platform == "darwin":
        return (Path.home() / "Library" / "Application Support" / "TWiN" / "Roshi-MCP").resolve()
    xdg = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return (Path(xdg) / "TWiN" / "Roshi-MCP").resolve()


def get_shared_dir() -> Path:
    """Return `<TWiN/Roshi-MCP>/shared/` for cross-MCP user preferences."""
    return get_twin_roshi_root() / "shared"


def get_service_root() -> Path:
    """Return the isolated Google Music service root under `<TWiN/Roshi-MCP>/google-music/`."""
    override = os.environ.get("ROSHI_GOOGLE_MUSIC_HOME", "").strip()
    if override:
        return Path(os.path.expanduser(override)).resolve()
    return get_twin_roshi_root() / "google-music"


def get_default_config_dir() -> Path:
    override = os.environ.get("GOOGLE_MUSIC_MCP_CONFIG_DIR", "").strip()
    if override:
        return Path(os.path.expanduser(override)).resolve()
    return get_service_root() / "state"


def get_default_vault_dir() -> Path:
    override = os.environ.get("GOOGLE_MUSIC_MCP_VAULT_DIR", "").strip()
    if override:
        return Path(os.path.expanduser(override)).resolve()
    return get_service_root() / "vault"


def get_default_exports_dir() -> Path:
    override = os.environ.get("GOOGLE_MUSIC_MCP_EXPORTS_DIR", "").strip()
    if override:
        return Path(os.path.expanduser(override)).resolve()
    return get_service_root() / "exports"


def get_default_logs_dir() -> Path:
    override = os.environ.get("GOOGLE_MUSIC_MCP_LOGS_DIR", "").strip()
    if override:
        return Path(os.path.expanduser(override)).resolve()
    return get_service_root() / "logs"


DEFAULT_CONFIG_DIR = get_default_config_dir()
DEFAULT_VAULT_DIR = get_default_vault_dir()
DEFAULT_EXPORTS_DIR = get_default_exports_dir()
DEFAULT_LOGS_DIR = get_default_logs_dir()
DEFAULT_PORT = int(os.environ.get("GOOGLE_MUSIC_MCP_PORT") or DEFAULT_DASHBOARD_PORT)
DEFAULT_HOSTNAME = CANONICAL_HOSTNAME


def ensure_private_dir(path: Path) -> Path:
    """Create directory if needed and tighten permissions on POSIX (0700)."""
    resolved = Path(path).expanduser().resolve()
    resolved.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        try:
            os.chmod(resolved, 0o700)
        except OSError:
            pass
    return resolved


def tighten_file_permissions(path: Path) -> None:
    """Restrict file permissions to owner-only (0600) on POSIX."""
    if os.name != "nt":
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
