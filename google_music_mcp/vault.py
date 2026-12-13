"""SQLite + FTS5 local vault for Roshi's Google Music MCP.

Stores:
  - Play history (`play_history`)
  - Shared Intranet Jukebox Queue (`jukebox_queue`) with guest attributions & upvotes
  - Personal song aliases & cached clue inferences (`song_aliases`)
  - Host / Agent / Intranet activity feed (`activity_log`)
  - Instant full-text FTS5 index (`music_fts`) over played, queued, and aliased tracks

All files live strictly under `<TWiN/Roshi-MCP>/google-music/` outside source repositories.
"""

from __future__ import annotations

import datetime as dt
import re
import sqlite3
import threading
from pathlib import Path
from typing import Any

from .config import (
    ensure_private_dir,
    get_default_config_dir,
    get_default_exports_dir,
    get_default_logs_dir,
    get_default_vault_dir,
)


def _utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _normalize_key(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]+", " ", (text or "").lower())).strip()


def _fts_query(raw: str) -> str:
    tokens = [t for t in re.findall(r"[A-Za-z0-9]+", raw or "") if len(t) >= 2]
    if not tokens:
        return ""
    return " OR ".join(f'"{t}"*' for t in tokens[:10])


class MusicVault:
    """Thread-safe local SQLite + FTS5 vault for playback history, shared queue, and song aliases."""

    def __init__(
        self,
        *,
        vault_dir: Path | None = None,
        config_dir: Path | None = None,
        exports_dir: Path | None = None,
        logs_dir: Path | None = None,
    ) -> None:
        self.vault_dir = ensure_private_dir(Path(vault_dir or get_default_vault_dir()))
        self.config_dir = ensure_private_dir(Path(config_dir or get_default_config_dir()))
        self.exports_dir = ensure_private_dir(Path(exports_dir or get_default_exports_dir()))
        self.logs_dir = ensure_private_dir(Path(logs_dir or get_default_logs_dir()))
        self.db_path = self.vault_dir / "vault.db"
        self._lock = threading.RLock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS play_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    video_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    artist TEXT NOT NULL DEFAULT '',
                    album TEXT NOT NULL DEFAULT '',
                    duration_text TEXT NOT NULL DEFAULT '',
                    duration_seconds INTEGER NOT NULL DEFAULT 0,
                    thumbnail_url TEXT NOT NULL DEFAULT '',
                    url TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT 'direct',
                    requested_by TEXT NOT NULL DEFAULT 'host',
                    inferred_from_clue TEXT NOT NULL DEFAULT '',
                    played_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_play_history_played_at ON play_history(played_at DESC);
                CREATE INDEX IF NOT EXISTS idx_play_history_video_id ON play_history(video_id);

                CREATE TABLE IF NOT EXISTS jukebox_queue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    video_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    artist TEXT NOT NULL DEFAULT '',
                    album TEXT NOT NULL DEFAULT '',
                    duration_text TEXT NOT NULL DEFAULT '',
                    duration_seconds INTEGER NOT NULL DEFAULT 0,
                    thumbnail_url TEXT NOT NULL DEFAULT '',
                    url TEXT NOT NULL DEFAULT '',
                    requested_by TEXT NOT NULL DEFAULT 'host',
                    client_origin TEXT NOT NULL DEFAULT 'local',
                    inferred_from_clue TEXT NOT NULL DEFAULT '',
                    votes INTEGER NOT NULL DEFAULT 1,
                    position INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'queued',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_queue_status_pos ON jukebox_queue(status, votes DESC, position ASC);

                CREATE TABLE IF NOT EXISTS song_aliases (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    alias_key TEXT NOT NULL UNIQUE,
                    alias_text TEXT NOT NULL,
                    video_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    artist TEXT NOT NULL DEFAULT '',
                    album TEXT NOT NULL DEFAULT '',
                    duration_text TEXT NOT NULL DEFAULT '',
                    thumbnail_url TEXT NOT NULL DEFAULT '',
                    url TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    confidence REAL NOT NULL DEFAULT 1.0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS activity_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    actor TEXT NOT NULL DEFAULT 'host',
                    action TEXT NOT NULL,
                    detail TEXT NOT NULL DEFAULT '',
                    origin TEXT NOT NULL DEFAULT 'local',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_activity_created ON activity_log(created_at DESC);

                CREATE VIRTUAL TABLE IF NOT EXISTS music_fts USING fts5(
                    video_id UNINDEXED,
                    title,
                    artist,
                    album,
                    clue_text,
                    notes,
                    kind UNINDEXED
                );
                """
            )

    def _index_fts(
        self,
        conn: sqlite3.Connection,
        *,
        video_id: str,
        title: str,
        artist: str = "",
        album: str = "",
        clue_text: str = "",
        notes: str = "",
        kind: str = "history",
    ) -> None:
        conn.execute(
            "DELETE FROM music_fts WHERE video_id = ? AND kind = ? AND clue_text = ?",
            (video_id, kind, clue_text),
        )
        conn.execute(
            """
            INSERT INTO music_fts (video_id, title, artist, album, clue_text, notes, kind)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (video_id, title, artist, album, clue_text, notes, kind),
        )

    # ── Play History ──

    def record_play(
        self,
        *,
        video_id: str,
        title: str,
        artist: str = "",
        album: str = "",
        duration_text: str = "",
        duration_seconds: int = 0,
        thumbnail_url: str = "",
        url: str = "",
        source: str = "direct",
        requested_by: str = "host",
        inferred_from_clue: str = "",
    ) -> dict[str, Any]:
        vid = (video_id or "").strip()
        track_url = (url or "").strip() or (f"https://music.youtube.com/watch?v={vid}" if vid else "")
        now = _utc_now()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO play_history (
                    video_id, title, artist, album, duration_text, duration_seconds,
                    thumbnail_url, url, source, requested_by, inferred_from_clue, played_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    vid,
                    (title or "Unknown Track").strip(),
                    (artist or "").strip(),
                    (album or "").strip(),
                    (duration_text or "").strip(),
                    int(duration_seconds or 0),
                    (thumbnail_url or "").strip(),
                    track_url,
                    (source or "direct").strip(),
                    (requested_by or "host").strip(),
                    (inferred_from_clue or "").strip(),
                    now,
                ),
            )
            self._index_fts(
                conn,
                video_id=vid,
                title=title or "",
                artist=artist or "",
                album=album or "",
                clue_text=inferred_from_clue or "",
                notes=f"played_by:{requested_by}",
                kind="history",
            )
            row = conn.execute("SELECT * FROM play_history WHERE id = ?", (cur.lastrowid,)).fetchone()
            return dict(row) if row else {}

    def get_history(self, *, limit: int = 30, query: str = "") -> list[dict[str, Any]]:
        lim = max(1, min(int(limit or 30), 200))
        q = (query or "").strip()
        with self._lock, self._connect() as conn:
            if not q:
                rows = conn.execute(
                    "SELECT * FROM play_history ORDER BY played_at DESC, id DESC LIMIT ?",
                    (lim,),
                ).fetchall()
                return [dict(r) for r in rows]
            like = f"%{q}%"
            rows = conn.execute(
                """
                SELECT * FROM play_history
                WHERE title LIKE ? OR artist LIKE ? OR album LIKE ? OR inferred_from_clue LIKE ?
                ORDER BY played_at DESC, id DESC LIMIT ?
                """,
                (like, like, like, like, lim),
            ).fetchall()
            return [dict(r) for r in rows]

    # ── Shared Intranet Jukebox Queue ──

    def queue_add(
        self,
        *,
        video_id: str,
        title: str,
        artist: str = "",
        album: str = "",
        duration_text: str = "",
        duration_seconds: int = 0,
        thumbnail_url: str = "",
        url: str = "",
        requested_by: str = "host",
        client_origin: str = "local",
        inferred_from_clue: str = "",
        play_next: bool = False,
    ) -> dict[str, Any]:
        vid = (video_id or "").strip()
        if not vid:
            raise ValueError("video_id is required to add a track to the queue.")
        track_url = (url or "").strip() or f"https://music.youtube.com/watch?v={vid}"
        now = _utc_now()
        with self._lock, self._connect() as conn:
            if play_next:
                min_pos = conn.execute(
                    "SELECT COALESCE(MIN(position), 10) FROM jukebox_queue WHERE status = 'queued'"
                ).fetchone()[0]
                pos = int(min_pos) - 1
                votes = 50
            else:
                max_pos = conn.execute(
                    "SELECT COALESCE(MAX(position), 0) FROM jukebox_queue WHERE status = 'queued'"
                ).fetchone()[0]
                pos = int(max_pos) + 1
                votes = 1
            cur = conn.execute(
                """
                INSERT INTO jukebox_queue (
                    video_id, title, artist, album, duration_text, duration_seconds,
                    thumbnail_url, url, requested_by, client_origin, inferred_from_clue,
                    votes, position, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued', ?)
                """,
                (
                    vid,
                    (title or "Unknown Track").strip(),
                    (artist or "").strip(),
                    (album or "").strip(),
                    (duration_text or "").strip(),
                    int(duration_seconds or 0),
                    (thumbnail_url or "").strip(),
                    track_url,
                    (requested_by or "host").strip()[:48],
                    (client_origin or "local").strip()[:32],
                    (inferred_from_clue or "").strip()[:240],
                    votes,
                    pos,
                    now,
                ),
            )
            self._index_fts(
                conn,
                video_id=vid,
                title=title or "",
                artist=artist or "",
                album=album or "",
                clue_text=inferred_from_clue or "",
                notes=f"queued_by:{requested_by}",
                kind="queue",
            )
            row = conn.execute("SELECT * FROM jukebox_queue WHERE id = ?", (cur.lastrowid,)).fetchone()
            return dict(row) if row else {}

    def queue_list(self, *, include_played: bool = False, limit: int = 100) -> list[dict[str, Any]]:
        lim = max(1, min(int(limit or 100), 300))
        with self._lock, self._connect() as conn:
            if include_played:
                rows = conn.execute(
                    """
                    SELECT * FROM jukebox_queue
                    ORDER BY CASE status WHEN 'playing' THEN 0 WHEN 'queued' THEN 1 ELSE 2 END,
                             votes DESC, position ASC, id ASC
                    LIMIT ?
                    """,
                    (lim,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM jukebox_queue
                    WHERE status IN ('queued', 'playing')
                    ORDER BY CASE status WHEN 'playing' THEN 0 ELSE 1 END,
                             votes DESC, position ASC, id ASC
                    LIMIT ?
                    """,
                    (lim,),
                ).fetchall()
            return [dict(r) for r in rows]

    def queue_get(self, item_id: int) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM jukebox_queue WHERE id = ?", (int(item_id),)).fetchone()
            return dict(row) if row else None

    def queue_upvote(self, item_id: int, delta: int = 1) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE jukebox_queue SET votes = MAX(1, votes + ?) WHERE id = ? AND status = 'queued'",
                (int(delta), int(item_id)),
            )
            row = conn.execute("SELECT * FROM jukebox_queue WHERE id = ?", (int(item_id),)).fetchone()
            return dict(row) if row else None

    def queue_remove(self, item_id: int) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM jukebox_queue WHERE id = ?", (int(item_id),))
            return cur.rowcount > 0

    def queue_clear(self) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM jukebox_queue WHERE status = 'queued'")
            return int(cur.rowcount)

    def queue_pop_next(self) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE jukebox_queue SET status = 'played' WHERE status = 'playing'")
            row = conn.execute(
                """
                SELECT * FROM jukebox_queue
                WHERE status = 'queued'
                ORDER BY votes DESC, position ASC, id ASC
                LIMIT 1
                """
            ).fetchone()
            if not row:
                return None
            conn.execute("UPDATE jukebox_queue SET status = 'playing' WHERE id = ?", (row["id"],))
            updated = conn.execute("SELECT * FROM jukebox_queue WHERE id = ?", (row["id"],)).fetchone()
            return dict(updated) if updated else dict(row)

    def queue_mark_status(self, item_id: int, status: str) -> dict[str, Any] | None:
        clean = (status or "queued").strip().lower()
        if clean not in ("queued", "playing", "played", "skipped"):
            raise ValueError(f"Unsupported queue status: {status!r}")
        with self._lock, self._connect() as conn:
            if clean == "playing":
                conn.execute("UPDATE jukebox_queue SET status = 'played' WHERE status = 'playing'")
            conn.execute("UPDATE jukebox_queue SET status = ? WHERE id = ?", (clean, int(item_id)))
            row = conn.execute("SELECT * FROM jukebox_queue WHERE id = ?", (int(item_id),)).fetchone()
            return dict(row) if row else None

    # ── Song Aliases & Cached Inferences ──

    def save_alias(
        self,
        *,
        alias_text: str,
        video_id: str,
        title: str,
        artist: str = "",
        album: str = "",
        duration_text: str = "",
        thumbnail_url: str = "",
        url: str = "",
        notes: str = "",
        confidence: float = 1.0,
    ) -> dict[str, Any]:
        key = _normalize_key(alias_text)
        if not key:
            raise ValueError("alias_text must contain searchable characters.")
        vid = (video_id or "").strip()
        track_url = (url or "").strip() or (f"https://music.youtube.com/watch?v={vid}" if vid else "")
        now = _utc_now()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO song_aliases (
                    alias_key, alias_text, video_id, title, artist, album,
                    duration_text, thumbnail_url, url, notes, confidence, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(alias_key) DO UPDATE SET
                    alias_text = excluded.alias_text,
                    video_id = excluded.video_id,
                    title = excluded.title,
                    artist = excluded.artist,
                    album = excluded.album,
                    duration_text = excluded.duration_text,
                    thumbnail_url = excluded.thumbnail_url,
                    url = excluded.url,
                    notes = excluded.notes,
                    confidence = excluded.confidence,
                    updated_at = excluded.updated_at
                """,
                (
                    key,
                    alias_text.strip(),
                    vid,
                    (title or "").strip(),
                    (artist or "").strip(),
                    (album or "").strip(),
                    (duration_text or "").strip(),
                    (thumbnail_url or "").strip(),
                    track_url,
                    (notes or "").strip(),
                    float(confidence),
                    now,
                    now,
                ),
            )
            self._index_fts(
                conn,
                video_id=vid,
                title=title or "",
                artist=artist or "",
                album=album or "",
                clue_text=alias_text.strip(),
                notes=notes or "",
                kind="alias",
            )
            row = conn.execute("SELECT * FROM song_aliases WHERE alias_key = ?", (key,)).fetchone()
            return dict(row) if row else {}

    def list_aliases(self, *, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM song_aliases ORDER BY updated_at DESC LIMIT ?",
                (max(1, min(int(limit or 50), 200)),),
            ).fetchall()
            return [dict(r) for r in rows]

    def search_vault(self, query: str, *, limit: int = 10) -> list[dict[str, Any]]:
        """Search saved song aliases and play history via exact normalized key + FTS5."""
        key = _normalize_key(query)
        lim = max(1, min(int(limit or 10), 50))
        results: list[dict[str, Any]] = []
        seen_vids: set[str] = set()

        with self._lock, self._connect() as conn:
            if key:
                exact = conn.execute(
                    "SELECT * FROM song_aliases WHERE alias_key = ?",
                    (key,),
                ).fetchone()
                if exact:
                    d = dict(exact)
                    seen_vids.add(d["video_id"])
                    results.append(
                        {
                            "video_id": d["video_id"],
                            "title": d["title"],
                            "artist": d["artist"],
                            "album": d["album"],
                            "duration": d["duration_text"],
                            "thumbnail_url": d["thumbnail_url"],
                            "url": d["url"] or f"https://music.youtube.com/watch?v={d['video_id']}",
                            "matched_via": "vault_exact_alias",
                            "confidence": 0.99,
                            "reasoning": f"Matched saved local alias: {d['alias_text']!r}",
                        }
                    )

            fts_q = _fts_query(query)
            if fts_q:
                try:
                    rows = conn.execute(
                        """
                        SELECT video_id, title, artist, album, clue_text, notes, kind, bm25(music_fts) AS rank
                        FROM music_fts
                        WHERE music_fts MATCH ?
                        ORDER BY CASE kind WHEN 'alias' THEN 0 ELSE 1 END, rank ASC
                        LIMIT ?
                        """,
                        (fts_q, lim * 2),
                    ).fetchall()
                except sqlite3.OperationalError:
                    rows = []
                for r in rows:
                    vid = str(r["video_id"] or "").strip()
                    if not vid or vid in seen_vids:
                        continue
                    seen_vids.add(vid)
                    # Enrich thumbnail/duration from history or alias table
                    meta = conn.execute(
                        """
                        SELECT thumbnail_url, duration_text, url FROM song_aliases WHERE video_id = ?
                        UNION ALL
                        SELECT thumbnail_url, duration_text, url FROM play_history WHERE video_id = ?
                        LIMIT 1
                        """,
                        (vid, vid),
                    ).fetchone()
                    results.append(
                        {
                            "video_id": vid,
                            "title": r["title"],
                            "artist": r["artist"],
                            "album": r["album"],
                            "duration": (meta["duration_text"] if meta else "") or "",
                            "thumbnail_url": (meta["thumbnail_url"] if meta else "") or "",
                            "url": (meta["url"] if meta else "") or f"https://music.youtube.com/watch?v={vid}",
                            "matched_via": f"vault_fts_{r['kind']}",
                            "confidence": 0.86 if r["kind"] == "alias" else 0.72,
                            "reasoning": f"Recalled from local music vault ({r['kind']})",
                        }
                    )
                    if len(results) >= lim:
                        break
        return results

    # ── Activity Feed ──

    def log_activity(self, *, actor: str, action: str, detail: str = "", origin: str = "local") -> dict[str, Any]:
        now = _utc_now()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO activity_log (actor, action, detail, origin, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                ((actor or "host")[:48], (action or "")[:64], (detail or "")[:300], (origin or "local")[:32], now),
            )
            # Keep feed crisp (latest 400 rows)
            conn.execute(
                """
                DELETE FROM activity_log
                WHERE id NOT IN (SELECT id FROM activity_log ORDER BY id DESC LIMIT 400)
                """
            )
            row = conn.execute("SELECT * FROM activity_log WHERE id = ?", (cur.lastrowid,)).fetchone()
            return dict(row) if row else {}

    def get_recent_activity(self, *, limit: int = 25) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM activity_log ORDER BY id DESC LIMIT ?",
                (max(1, min(int(limit or 25), 100)),),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_stats(self) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            history_count = int(conn.execute("SELECT COUNT(*) FROM play_history").fetchone()[0])
            queue_count = int(conn.execute("SELECT COUNT(*) FROM jukebox_queue WHERE status = 'queued'").fetchone()[0])
            alias_count = int(conn.execute("SELECT COUNT(*) FROM song_aliases").fetchone()[0])
            activity_count = int(conn.execute("SELECT COUNT(*) FROM activity_log").fetchone()[0])
        return {
            "db_path": str(self.db_path),
            "history_count": history_count,
            "queued_count": queue_count,
            "alias_count": alias_count,
            "activity_count": activity_count,
        }
