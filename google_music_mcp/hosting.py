"""Unified Local-Only / Intranet (LAN) Hosting configuration & Shared Jukebox Policy for Roshi's Google Music MCP.

Security contract:
  - Defaults strictly to ``local_only`` (``127.0.0.1``).
  - Opt-in ``intranet`` (LAN) mode enables private-network access and auto-generates a
    ``rsh_...`` Bearer token persisted at ``<state_dir>/hosting.json`` (atomic write, ``0600`` on POSIX).
  - Supports granular Intranet Control Policy:
      * ``full_control``: Authenticated LAN guests can play, pause, skip, seek, adjust volume, search, infer, and queue.
      * ``jukebox_queue_only``: Party mode — LAN guests can search, infer, add to queue, and upvote,
        while transport controls (pause, skip, volume, clear queue) stay host-only.
  - Routine status calls NEVER return the raw ``bearer_token`` — only ``token_configured`` and
    a masked preview (``rsh_...abcd``).
"""

from __future__ import annotations

import datetime as dt
import hmac
import ipaddress
import json
import os
import secrets
import socket
import threading
from pathlib import Path
from typing import Any

from . import CANONICAL_HOSTNAME, DEFAULT_DASHBOARD_PORT, SERVICE_ID, SERVICE_NAME
from .config import ensure_private_dir, get_default_config_dir, tighten_file_permissions
from .roshi_ecosystem import register_with_server_manager

LOCAL_HOSTNAME = CANONICAL_HOSTNAME
CANONICAL_URL = f"https://{LOCAL_HOSTNAME}/"
DEFAULT_PORT = DEFAULT_DASHBOARD_PORT
TOKEN_ENV_VAR = "GOOGLE_MUSIC_MCP_TOKEN"

VALID_LAN_CONTROL_MODES: tuple[str, ...] = ("full_control", "jukebox_queue_only")

_RFC1918_NETWORKS = (
    ipaddress.IPv4Network("10.0.0.0/8"),
    ipaddress.IPv4Network("172.16.0.0/12"),
    ipaddress.IPv4Network("192.168.0.0/16"),
)
_LOCK = threading.Lock()


def default_state_dir() -> Path:
    return get_default_config_dir()


def hosting_config_path(state_dir: Path | None = None) -> Path:
    base = (state_dir or default_state_dir()).expanduser().resolve()
    return base / "hosting.json"


def generate_bearer_token() -> str:
    return f"rsh_{secrets.token_urlsafe(24)}"


def mask_token(token: str) -> str:
    clean = (token or "").strip()
    if not clean:
        return ""
    if len(clean) <= 8:
        return f"{clean[:4]}...****"
    return f"{clean[:4]}...{clean[-4:]}"


def is_rfc1918_ipv4(ip_str: str) -> bool:
    try:
        addr = ipaddress.IPv4Address((ip_str or "").strip())
    except ValueError:
        return False
    if addr.is_loopback or addr.is_link_local or addr.is_multicast or addr.is_unspecified:
        return False
    return any(addr in net for net in _RFC1918_NETWORKS)


def detect_lan_ipv4_addresses() -> list[str]:
    found: list[str] = []

    def _add(cand: str) -> None:
        ip = (cand or "").strip()
        if ip and is_rfc1918_ipv4(ip) and ip not in found:
            found.append(ip)

    for target in (("192.0.2.1", 80), ("8.8.8.8", 80)):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.settimeout(0.2)
            sock.connect(target)
            _add(sock.getsockname()[0])
        except OSError:
            pass
        finally:
            try:
                sock.close()
            except OSError:
                pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            _add(str(info[4][0]))
    except OSError:
        pass
    return found


def is_loopback_address(ip: str | None) -> bool:
    raw = (ip or "").strip()
    if not raw:
        return False
    if raw.lower() == "localhost":
        return True
    if raw.startswith("::ffff:"):
        raw = raw[len("::ffff:") :]
    if "%" in raw:
        raw = raw.split("%", 1)[0]
    try:
        return ipaddress.ip_address(raw).is_loopback
    except ValueError:
        return False


def is_loopback_request(client_ip: str | None, headers: Any = None) -> bool:
    if not is_loopback_address(client_ip):
        return False
    if headers is not None:
        try:
            xff = str(headers.get("X-Forwarded-For") or "").strip()
            xri = str(headers.get("X-Real-IP") or "").strip()
        except Exception:
            xff, xri = "", ""
        if xff and not is_loopback_address(xff.split(",", 1)[0].strip()):
            return False
        if xri and not is_loopback_address(xri):
            return False
    return True


def _default_config() -> dict[str, Any]:
    return {
        "mode": "local_only",
        "require_auth": True,
        "bearer_token": "",
        "lan_control_mode": "full_control",
        "allow_lan_volume": True,
        "server_manager_synced": False,
        "updated_at": "",
    }


def _atomic_write_hosting(path: Path, data: dict[str, Any]) -> None:
    ensure_private_dir(path.parent)
    tmp = path.with_suffix(f".json.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tighten_file_permissions(tmp)
    os.replace(tmp, path)
    tighten_file_permissions(path)


def load_hosting_config(state_dir: Path | None = None) -> dict[str, Any]:
    path = hosting_config_path(state_dir)
    with _LOCK:
        if not path.is_file():
            return _default_config()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                cfg = _default_config()
                cfg.update(raw)
                if cfg.get("lan_control_mode") not in VALID_LAN_CONTROL_MODES:
                    cfg["lan_control_mode"] = "full_control"
                return cfg
        except Exception:
            pass
    return _default_config()


def save_hosting_config(cfg: dict[str, Any], state_dir: Path | None = None) -> dict[str, Any]:
    path = hosting_config_path(state_dir)
    merged = _default_config()
    merged.update(cfg)
    if merged.get("lan_control_mode") not in VALID_LAN_CONTROL_MODES:
        merged["lan_control_mode"] = "full_control"
    merged["updated_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
    with _LOCK:
        _atomic_write_hosting(path, merged)
    return merged


def get_hosting_status(state_dir: Path | None = None, *, port: int = DEFAULT_PORT) -> dict[str, Any]:
    cfg = load_hosting_config(state_dir)
    mode = "intranet" if cfg.get("mode") == "intranet" else "local_only"
    token = str(os.environ.get(TOKEN_ENV_VAR) or cfg.get("bearer_token") or "").strip()
    bind_host = "0.0.0.0" if mode == "intranet" else "127.0.0.1"
    return {
        "service_id": SERVICE_ID,
        "service_name": SERVICE_NAME,
        "mode": mode,
        "bind_host": bind_host,
        "port": int(port),
        "canonical_hostname": LOCAL_HOSTNAME,
        "canonical_url": CANONICAL_URL,
        "require_auth": bool(cfg.get("require_auth", True)),
        "token_configured": bool(token),
        "token_preview": mask_token(token),
        "lan_control_mode": str(cfg.get("lan_control_mode") or "full_control"),
        "allow_lan_volume": bool(cfg.get("allow_lan_volume", True)),
        "lan_ips": detect_lan_ipv4_addresses() if mode == "intranet" else [],
        "updated_at": cfg.get("updated_at", ""),
    }


def enable_intranet(
    state_dir: Path | None = None,
    *,
    require_auth: bool = True,
    lan_control_mode: str | None = None,
    allow_lan_volume: bool | None = None,
    port: int = DEFAULT_PORT,
) -> dict[str, Any]:
    cfg = load_hosting_config(state_dir)
    token = str(cfg.get("bearer_token") or "").strip()
    if require_auth and not token:
        token = generate_bearer_token()
    cfg["mode"] = "intranet"
    cfg["require_auth"] = bool(require_auth)
    cfg["bearer_token"] = token
    if lan_control_mode in VALID_LAN_CONTROL_MODES:
        cfg["lan_control_mode"] = lan_control_mode
    if allow_lan_volume is not None:
        cfg["allow_lan_volume"] = bool(allow_lan_volume)
    sm = register_with_server_manager(port=port, expected_exposure="intranet")
    cfg["server_manager_synced"] = bool(sm.get("registered"))
    save_hosting_config(cfg, state_dir)
    return get_hosting_status(state_dir, port=port)


def disable_intranet(state_dir: Path | None = None, *, port: int = DEFAULT_PORT) -> dict[str, Any]:
    cfg = load_hosting_config(state_dir)
    cfg["mode"] = "local_only"
    sm = register_with_server_manager(port=port, expected_exposure="local_only")
    cfg["server_manager_synced"] = bool(sm.get("registered"))
    save_hosting_config(cfg, state_dir)
    return get_hosting_status(state_dir, port=port)


def set_lan_policy(
    state_dir: Path | None = None,
    *,
    lan_control_mode: str | None = None,
    allow_lan_volume: bool | None = None,
    port: int = DEFAULT_PORT,
) -> dict[str, Any]:
    cfg = load_hosting_config(state_dir)
    if lan_control_mode is not None:
        if lan_control_mode not in VALID_LAN_CONTROL_MODES:
            raise ValueError(f"Invalid lan_control_mode {lan_control_mode!r}; expected one of {VALID_LAN_CONTROL_MODES}")
        cfg["lan_control_mode"] = lan_control_mode
    if allow_lan_volume is not None:
        cfg["allow_lan_volume"] = bool(allow_lan_volume)
    save_hosting_config(cfg, state_dir)
    return get_hosting_status(state_dir, port=port)


def rotate_token(state_dir: Path | None = None, *, port: int = DEFAULT_PORT) -> dict[str, Any]:
    cfg = load_hosting_config(state_dir)
    cfg["bearer_token"] = generate_bearer_token()
    save_hosting_config(cfg, state_dir)
    return get_hosting_status(state_dir, port=port)


def authorize_request(client_ip: str | None, headers: Any, state_dir: Path | None = None) -> tuple[bool, str]:
    cfg = load_hosting_config(state_dir)
    mode = "intranet" if cfg.get("mode") == "intranet" else "local_only"
    if is_loopback_request(client_ip, headers):
        return True, "loopback"
    if mode != "intranet":
        return False, "LAN access denied: service is in local_only mode."
    if not cfg.get("require_auth", True):
        return True, "intranet_open"
    expected = str(os.environ.get(TOKEN_ENV_VAR) or cfg.get("bearer_token") or "").strip()
    if not expected:
        return False, "Intranet Bearer token not configured."
    auth_hdr = str(headers.get("Authorization") or "").strip() if headers else ""
    if auth_hdr.lower().startswith("bearer "):
        supplied = auth_hdr[7:].strip()
        if hmac.compare_digest(supplied, expected):
            return True, "bearer"
    return False, "Missing or invalid Bearer token."


def check_lan_action_allowed(
    action_scope: str,
    *,
    is_loopback: bool,
    state_dir: Path | None = None,
) -> tuple[bool, str]:
    """Enforce `lan_control_mode` for non-loopback requests.

    Scopes:
      - ``read``: status, now playing, queue list, playlists, search, infer
      - ``queue``: add to queue, upvote, infer-and-queue
      - ``transport``: play, pause, skip, previous, seek, play_now, like, shuffle, repeat, clear_queue
      - ``volume``: set volume, mute, unmute
      - ``host_only``: hosting config, browser setup, token rotation, connect browser
    """
    if is_loopback:
        return True, "loopback"
    if action_scope == "host_only":
        return False, "Host-only administrative action blocked for intranet clients."
    if action_scope in ("read", "queue"):
        return True, "allowed"
    cfg = load_hosting_config(state_dir)
    mode = str(cfg.get("lan_control_mode") or "full_control")
    if action_scope == "volume" and not bool(cfg.get("allow_lan_volume", True)):
        return False, "Volume controls are restricted to the host."
    if mode == "jukebox_queue_only":
        return False, "Party Jukebox mode is active: intranet guests can search, infer, queue, and upvote tracks while the host manages playback controls."
    return True, "full_control"
