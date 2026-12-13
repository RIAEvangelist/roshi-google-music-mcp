"""Zero-API-Key YouTube Music Innertube Search, Up-Next & Public Music Metadata Client.

Queries YouTube Music (`music.youtube.com/youtubei/v1/*`) directly using the standard WEB_REMIX
client context (optionally forwarding live signed-in session cookies for personalized playlists/library),
and provides free public iTunes / MusicBrainz cross-verification helpers for song inference.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from .config import YTMUSIC_INNERTUBE_BASE, YTMUSIC_ORIGIN

# Official WEB_REMIX search filter params on YouTube Music
YTMUSIC_SEARCH_PARAMS: dict[str, str] = {
    "songs": "EgWKAQIIAWoKEAkQBRAKEAMQBA%3D%3D",
    "videos": "EgWKAQIQAWoKEAkQBRAKEAMQBA%3D%3D",
    "albums": "EgWKAQIYAWoKEAkQBRAKEAMQBA%3D%3D",
    "artists": "EgWKAQIgAWoKEAkQBRAKEAMQBA%3D%3D",
    "playlists": "Eg-KAQwIABAAGAAgACgBMABqChAEEAMQCRAFEAo%3D",
    "all": "",
}

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def parse_duration_seconds(duration_text: str) -> int:
    """Parse `3:45` or `1:02:15` into integer seconds."""
    clean = (duration_text or "").strip()
    if not re.match(r"^\d+(?::\d{2}){1,2}$", clean):
        return 0
    parts = [int(p) for p in clean.split(":")]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    return 0


def _build_sapisidhash(sapisid: str, origin: str = YTMUSIC_ORIGIN) -> str:
    ts = int(time.time())
    digest = hashlib.sha1(f"{ts} {sapisid} {origin}".encode("utf-8")).hexdigest()
    return f"SAPISIDHASH {ts}_{digest}"


def _build_innertube_headers(cookies: list[dict[str, Any]] | None = None) -> dict[str, str]:
    headers = {
        "Content-Type": "application/json",
        "Origin": YTMUSIC_ORIGIN,
        "Referer": f"{YTMUSIC_ORIGIN}/",
        "User-Agent": _USER_AGENT,
        "Accept-Language": "en-US,en;q=0.9",
        "X-Goog-AuthUser": "0",
        "X-Origin": YTMUSIC_ORIGIN,
    }
    if cookies:
        cookie_pairs: list[str] = []
        sapisid = ""
        for c in cookies:
            name = str(c.get("name") or "").strip()
            val = str(c.get("value") or "")
            if not name:
                continue
            cookie_pairs.append(f"{name}={val}")
            if name in ("SAPISID", "__Secure-3PAPISID") and not sapisid:
                sapisid = val
        if cookie_pairs:
            headers["Cookie"] = "; ".join(cookie_pairs)
        if sapisid:
            headers["Authorization"] = _build_sapisidhash(sapisid, YTMUSIC_ORIGIN)
    return headers


def _innertube_post(
    endpoint: str,
    payload: dict[str, Any],
    *,
    cookies: list[dict[str, Any]] | None = None,
    timeout: float = 10.0,
) -> dict[str, Any]:
    url = f"{YTMUSIC_INNERTUBE_BASE}/{endpoint.lstrip('/')}?prettyPrint=false"
    body = {
        "context": {
            "client": {
                "clientName": "WEB_REMIX",
                "clientVersion": "1.20250101.01.00",
                "hl": "en",
                "gl": "US",
            }
        },
        **payload,
    }
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers=_build_innertube_headers(cookies),
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _runs_text(obj: Any) -> str:
    if not isinstance(obj, dict):
        return ""
    if "simpleText" in obj:
        return str(obj["simpleText"] or "").strip()
    runs = obj.get("runs")
    if isinstance(runs, list):
        return "".join(str(r.get("text") or "") for r in runs if isinstance(r, dict)).strip()
    return ""


def _best_thumbnail(node: Any) -> str:
    if not isinstance(node, dict):
        return ""
    thumbs = (
        node.get("thumbnails")
        or (node.get("musicThumbnailRenderer") or {}).get("thumbnail", {}).get("thumbnails")
        or (node.get("thumbnail") or {}).get("musicThumbnailRenderer", {}).get("thumbnail", {}).get("thumbnails")
        or []
    )
    if isinstance(thumbs, list) and thumbs:
        best = max(
            (t for t in thumbs if isinstance(t, dict) and t.get("url")),
            key=lambda t: int(t.get("width") or 0) * int(t.get("height") or 0),
            default=None,
        )
        if best:
            url = str(best["url"])
            if url.startswith("//"):
                url = "https:" + url
            return url
    return ""


def _extract_video_and_playlist_ids(node: Any) -> tuple[str, str, str]:
    """Recursively find `(video_id, playlist_id, browse_id)` inside a renderer dict."""
    video_id = ""
    playlist_id = ""
    browse_id = ""

    def _walk(cur: Any, depth: int = 0) -> None:
        nonlocal video_id, playlist_id, browse_id
        if depth > 9 or (video_id and playlist_id):
            return
        if isinstance(cur, dict):
            if not video_id and isinstance(cur.get("videoId"), str) and cur["videoId"].strip():
                video_id = cur["videoId"].strip()
            if not playlist_id and isinstance(cur.get("playlistId"), str) and cur["playlistId"].strip():
                playlist_id = cur["playlistId"].strip()
            if not browse_id and isinstance(cur.get("browseId"), str) and cur["browseId"].strip():
                browse_id = cur["browseId"].strip()
            for v in cur.values():
                if isinstance(v, (dict, list)):
                    _walk(v, depth + 1)
        elif isinstance(cur, list):
            for item in cur:
                if isinstance(item, (dict, list)):
                    _walk(item, depth + 1)

    _walk(node)
    return video_id, playlist_id, browse_id


def _parse_responsive_item(renderer: dict[str, Any], default_type: str = "song") -> dict[str, Any] | None:
    cols = renderer.get("flexColumns") or []
    if not isinstance(cols, list) or not cols:
        return None

    col_texts: list[str] = []
    for col in cols:
        flex = (col or {}).get("musicResponsiveListItemFlexColumnRenderer") or {}
        t = _runs_text(flex.get("text"))
        if t:
            col_texts.append(t)

    title = col_texts[0] if col_texts else ""
    if not title:
        return None

    video_id, playlist_id, browse_id = _extract_video_and_playlist_ids(renderer)
    if not video_id and not playlist_id and not browse_id:
        return None

    subtitle = col_texts[1] if len(col_texts) > 1 else ""
    parts = [p.strip() for p in re.split(r"\s*[•·]\s*", subtitle) if p.strip()]

    result_type = default_type
    duration = ""
    artist = ""
    album = ""

    cleaned_parts: list[str] = []
    for p in parts:
        low = p.lower()
        if low in ("song", "video", "album", "single", "ep", "artist", "playlist", "podcast", "episode"):
            result_type = low
            continue
        if re.match(r"^\d+(?::\d{2}){1,2}$", p):
            duration = p
            continue
        if "views" in low or "plays" in low or "subscribers" in low or "monthly audience" in low:
            continue
        cleaned_parts.append(p)

    if cleaned_parts:
        artist = cleaned_parts[0]
    if len(cleaned_parts) >= 2:
        album = cleaned_parts[1]

    # Also check fixedColumns for duration if missing
    if not duration:
        for fcol in renderer.get("fixedColumns") or []:
            fc = (fcol or {}).get("musicResponsiveListItemFixedColumnRenderer") or {}
            ft = _runs_text(fc.get("text"))
            if re.match(r"^\d+(?::\d{2}){1,2}$", ft):
                duration = ft
                break

    thumb = _best_thumbnail(renderer.get("thumbnail"))
    url = (
        f"https://music.youtube.com/watch?v={video_id}"
        if video_id
        else (f"https://music.youtube.com/playlist?list={playlist_id}" if playlist_id else f"https://music.youtube.com/browse/{browse_id}")
    )

    return {
        "video_id": video_id,
        "playlist_id": playlist_id,
        "browse_id": browse_id,
        "title": title,
        "artist": artist,
        "album": album,
        "duration": duration,
        "duration_seconds": parse_duration_seconds(duration),
        "thumbnail_url": thumb,
        "result_type": result_type,
        "url": url,
    }


def _parse_card_shelf(renderer: dict[str, Any]) -> dict[str, Any] | None:
    title = _runs_text(renderer.get("title"))
    if not title:
        return None
    video_id, playlist_id, browse_id = _extract_video_and_playlist_ids(renderer)
    if not video_id and not playlist_id:
        return None
    subtitle = _runs_text(renderer.get("subtitle"))
    parts = [p.strip() for p in re.split(r"\s*[•·]\s*", subtitle) if p.strip()]
    result_type = "song"
    duration = ""
    cleaned: list[str] = []
    for p in parts:
        low = p.lower()
        if low in ("song", "video", "album", "single", "artist", "playlist"):
            result_type = low
            continue
        if re.match(r"^\d+(?::\d{2}){1,2}$", p):
            duration = p
            continue
        if "plays" in low or "views" in low:
            continue
        cleaned.append(p)
    return {
        "video_id": video_id,
        "playlist_id": playlist_id,
        "browse_id": browse_id,
        "title": title,
        "artist": cleaned[0] if cleaned else "",
        "album": cleaned[1] if len(cleaned) > 1 else "",
        "duration": duration,
        "duration_seconds": parse_duration_seconds(duration),
        "thumbnail_url": _best_thumbnail(renderer.get("thumbnail")),
        "result_type": result_type,
        "url": f"https://music.youtube.com/watch?v={video_id}" if video_id else f"https://music.youtube.com/playlist?list={playlist_id}",
    }


def parse_innertube_search_response(data: dict[str, Any], *, default_type: str = "song", limit: int = 12) -> list[dict[str, Any]]:
    """Extract clean track/playlist/album items from a raw Innertube `/search` JSON payload."""
    results: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _add(item: dict[str, Any] | None) -> None:
        if not item:
            return
        dedupe = item.get("video_id") or item.get("playlist_id") or item.get("browse_id") or f"{item['title']}|{item['artist']}"
        if dedupe in seen:
            return
        seen.add(dedupe)
        results.append(item)

    def _walk(node: Any, depth: int = 0) -> None:
        if depth > 16 or len(results) >= limit:
            return
        if isinstance(node, dict):
            if "musicCardShelfRenderer" in node:
                _add(_parse_card_shelf(node["musicCardShelfRenderer"]))
            if "musicResponsiveListItemRenderer" in node:
                _add(_parse_responsive_item(node["musicResponsiveListItemRenderer"], default_type=default_type))
            for v in node.values():
                if isinstance(v, (dict, list)):
                    _walk(v, depth + 1)
        elif isinstance(node, list):
            for item in node:
                if isinstance(item, (dict, list)):
                    _walk(item, depth + 1)

    _walk(data)
    return results[:limit]


def search_ytmusic(
    query: str,
    *,
    filter_type: str = "songs",
    limit: int = 10,
    cookies: list[dict[str, Any]] | None = None,
    timeout: float = 10.0,
) -> list[dict[str, Any]]:
    """Search YouTube Music directly via Innertube API and return structured playable results."""
    q = (query or "").strip()
    if not q:
        return []
    flt = (filter_type or "songs").strip().lower()
    if flt not in YTMUSIC_SEARCH_PARAMS:
        flt = "songs"
    payload: dict[str, Any] = {"query": q}
    params = YTMUSIC_SEARCH_PARAMS[flt]
    if params:
        payload["params"] = urllib.parse.unquote(params)
    raw = _innertube_post("search", payload, cookies=cookies, timeout=timeout)
    default_kind = flt[:-1] if flt.endswith("s") and flt != "all" else "song"
    items = parse_innertube_search_response(raw, default_type=default_kind, limit=max(1, min(int(limit or 10), 40)))
    # If strict 'songs' filter yielded nothing (e.g. live covers / OST videos), retry unfiltered
    if not items and flt == "songs":
        raw_all = _innertube_post("search", {"query": q}, cookies=cookies, timeout=timeout)
        items = parse_innertube_search_response(raw_all, default_type="song", limit=max(1, min(int(limit or 10), 40)))
    return items


def fetch_up_next(
    video_id: str,
    *,
    playlist_id: str = "",
    limit: int = 20,
    cookies: list[dict[str, Any]] | None = None,
    timeout: float = 10.0,
) -> list[dict[str, Any]]:
    """Fetch YouTube Music's Up Next / radio queue for a `video_id` via Innertube `/next`."""
    vid = (video_id or "").strip()
    if not vid:
        return []
    payload: dict[str, Any] = {"videoId": vid, "isAudioOnly": True}
    if playlist_id:
        payload["playlistId"] = playlist_id
    try:
        raw = _innertube_post("next", payload, cookies=cookies, timeout=timeout)
    except Exception:
        return []

    tracks: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _walk(node: Any, depth: int = 0) -> None:
        if depth > 18 or len(tracks) >= limit:
            return
        if isinstance(node, dict):
            pr = node.get("playlistPanelVideoRenderer")
            if isinstance(pr, dict):
                pvid = str(pr.get("videoId") or "").strip()
                title = _runs_text(pr.get("title"))
                if pvid and title and pvid not in seen:
                    seen.add(pvid)
                    byline = _runs_text(pr.get("shortBylineText") or pr.get("longBylineText"))
                    bparts = [p.strip() for p in re.split(r"\s*[•·]\s*", byline) if p.strip()]
                    dur = _runs_text(pr.get("lengthText"))
                    tracks.append(
                        {
                            "video_id": pvid,
                            "title": title,
                            "artist": bparts[0] if bparts else "",
                            "album": bparts[1] if len(bparts) > 1 else "",
                            "duration": dur,
                            "duration_seconds": parse_duration_seconds(dur),
                            "thumbnail_url": _best_thumbnail(pr.get("thumbnail")),
                            "url": f"https://music.youtube.com/watch?v={pvid}",
                            "selected": bool(pr.get("selected")),
                        }
                    )
            for v in node.values():
                if isinstance(v, (dict, list)):
                    _walk(v, depth + 1)
        elif isinstance(node, list):
            for item in node:
                if isinstance(item, (dict, list)):
                    _walk(item, depth + 1)

    _walk(raw)
    return tracks[:limit]


def _extract_next_tab_browse_ids(raw: dict[str, Any]) -> dict[str, str]:
    """Extract `lyrics` and `related` browseIds from an Innertube `/next` response."""
    found: dict[str, str] = {}

    def _walk(node: Any, depth: int = 0) -> None:
        if depth > 14 or ("lyrics" in found and "related" in found):
            return
        if isinstance(node, dict):
            tr = node.get("tabRenderer")
            if isinstance(tr, dict):
                title = str(tr.get("title") or "").strip().lower()
                bid = str(((tr.get("endpoint") or {}).get("browseEndpoint") or {}).get("browseId") or "").strip()
                if bid:
                    if "lyric" in title or bid.startswith("MPLYt"):
                        found["lyrics"] = bid
                    elif "related" in title or bid.startswith("MPTRt"):
                        found["related"] = bid
            for v in node.values():
                if isinstance(v, (dict, list)):
                    _walk(v, depth + 1)
        elif isinstance(node, list):
            for item in node:
                if isinstance(item, (dict, list)):
                    _walk(item, depth + 1)

    _walk(raw)
    return found


def fetch_track_lyrics(
    video_id: str,
    *,
    cookies: list[dict[str, Any]] | None = None,
    timeout: float = 10.0,
) -> dict[str, Any]:
    """Fetch official YouTube Music lyrics for a `video_id` via Innertube `/next` + `/browse`."""
    vid = (video_id or "").strip()
    if not vid:
        return {"status": "missing_video_id", "video_id": "", "lyrics": "", "source": ""}
    try:
        nxt = _innertube_post("next", {"videoId": vid, "isAudioOnly": True}, cookies=cookies, timeout=timeout)
        tabs = _extract_next_tab_browse_ids(nxt)
        bid = tabs.get("lyrics", "")
        if not bid:
            return {"status": "unavailable", "video_id": vid, "lyrics": "", "source": "", "message": "Lyrics not available for this track."}
        bdata = _innertube_post("browse", {"browseId": bid}, cookies=cookies, timeout=timeout)
    except Exception as exc:
        return {"status": "error", "video_id": vid, "lyrics": "", "source": "", "error": str(exc)}

    shelf: dict[str, Any] | None = None

    def _find_shelf(node: Any, depth: int = 0) -> None:
        nonlocal shelf
        if depth > 14 or shelf is not None:
            return
        if isinstance(node, dict):
            if isinstance(node.get("musicDescriptionShelfRenderer"), dict):
                shelf = node["musicDescriptionShelfRenderer"]
                return
            for v in node.values():
                if isinstance(v, (dict, list)):
                    _find_shelf(v, depth + 1)
        elif isinstance(node, list):
            for item in node:
                if isinstance(item, (dict, list)):
                    _find_shelf(item, depth + 1)

    _find_shelf(bdata)
    if not shelf:
        return {"status": "unavailable", "video_id": vid, "lyrics": "", "source": "", "message": "Lyrics not available for this track."}

    lyrics_text = _runs_text(shelf.get("description"))
    source_text = _runs_text(shelf.get("footer"))
    if not lyrics_text:
        return {"status": "unavailable", "video_id": vid, "lyrics": "", "source": "", "message": "Lyrics not available for this track."}
    return {"status": "ok", "video_id": vid, "lyrics": lyrics_text, "source": source_text}


def fetch_related_tracks(
    video_id: str,
    *,
    limit: int = 12,
    cookies: list[dict[str, Any]] | None = None,
    timeout: float = 10.0,
) -> dict[str, Any]:
    """Fetch YouTube Music 'Related' songs & playlists for a `video_id` via Innertube `/next` + `/browse`."""
    vid = (video_id or "").strip()
    if not vid:
        return {"status": "missing_video_id", "video_id": "", "count": 0, "tracks": []}
    try:
        nxt = _innertube_post("next", {"videoId": vid, "isAudioOnly": True}, cookies=cookies, timeout=timeout)
        tabs = _extract_next_tab_browse_ids(nxt)
        bid = tabs.get("related", "")
        if not bid:
            return {"status": "unavailable", "video_id": vid, "count": 0, "tracks": []}
        bdata = _innertube_post("browse", {"browseId": bid}, cookies=cookies, timeout=timeout)
        tracks = parse_innertube_search_response(bdata, default_type="song", limit=max(1, min(int(limit or 12), 30)))
        seen = {t.get("video_id") or t.get("playlist_id") or t.get("browse_id") for t in tracks}

        # Supplement with musicTwoRowItemRenderer cards (albums, singles, playlists, related releases)
        def _walk_two_row(node: Any, depth: int = 0) -> None:
            if depth > 16 or len(tracks) >= max(1, min(int(limit or 12), 30)):
                return
            if isinstance(node, dict):
                tr = node.get("musicTwoRowItemRenderer")
                if isinstance(tr, dict):
                    title = _runs_text(tr.get("title"))
                    sub = _runs_text(tr.get("subtitle"))
                    vid, pid, b_id = _extract_video_and_playlist_ids(tr)
                    key = vid or pid or b_id
                    if title and key and key not in seen and (vid or pid):
                        seen.add(key)
                        tracks.append(
                            {
                                "video_id": vid,
                                "playlist_id": pid,
                                "browse_id": b_id,
                                "title": title,
                                "artist": sub,
                                "album": "",
                                "duration": "",
                                "duration_seconds": 0,
                                "thumbnail_url": _best_thumbnail(tr.get("thumbnailRenderer") or tr.get("thumbnail")),
                                "result_type": "song" if vid else "playlist",
                                "url": f"https://music.youtube.com/watch?v={vid}" if vid else f"https://music.youtube.com/playlist?list={pid}",
                            }
                        )
                for v in node.values():
                    if isinstance(v, (dict, list)):
                        _walk_two_row(v, depth + 1)
            elif isinstance(node, list):
                for item in node:
                    if isinstance(item, (dict, list)):
                        _walk_two_row(item, depth + 1)

        _walk_two_row(bdata)
        playable = [t for t in tracks if t.get("video_id") or t.get("playlist_id")]
        return {"status": "ok", "video_id": vid, "count": len(playable), "tracks": playable}
    except Exception as exc:
        return {"status": "error", "video_id": vid, "count": 0, "tracks": [], "error": str(exc)}


def search_itunes_tracks(query: str, *, limit: int = 5, timeout: float = 5.0) -> list[dict[str, Any]]:
    """Zero-API-key iTunes Search API cross-reference for canonical song title/artist/album/year verification."""
    q = (query or "").strip()
    if not q:
        return []
    qs = urllib.parse.urlencode({"term": q, "media": "music", "entity": "song", "limit": str(max(1, min(limit, 10)))})
    url = f"https://itunes.apple.com/search?{qs}"
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception:
        return []
    out: list[dict[str, Any]] = []
    for item in data.get("results") or []:
        if not isinstance(item, dict):
            continue
        title = str(item.get("trackName") or "").strip()
        artist = str(item.get("artistName") or "").strip()
        if not title or not artist:
            continue
        release = str(item.get("releaseDate") or "")[:4]
        out.append(
            {
                "title": title,
                "artist": artist,
                "album": str(item.get("collectionName") or "").strip(),
                "year": release,
                "genre": str(item.get("primaryGenreName") or "").strip(),
                "duration_seconds": int((item.get("trackTimeMillis") or 0) / 1000),
                "thumbnail_url": str(item.get("artworkUrl100") or "").replace("100x100bb", "512x512bb"),
            }
        )
    return out
