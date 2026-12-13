"""4-Stage Hybrid Song Inference Engine for Roshi's Google Music MCP.

Resolves vague, indirect, or descriptive requests into exact playable YouTube Music tracks:
  - Remembered lyrics ("the song that goes is this the real life is this just fantasy")
  - Movie / TV / game / commercial scenes ("that synth song from Stranger Things when Max runs from Vecna")
  - Era / instrument / story descriptions ("that 80s song with the iconic drum fill before the chorus")
  - Personal vault aliases ("our road trip song")
  - Mood / activity requests ("mellow instrumental for late-night coding")

Pipeline:
  Stage 1: Local SQLite FTS5 Vault & Saved Aliases (<5ms)
  Stage 2: Local LLM Reasoning via Roshi's Environment / Model Manager (when an LLM is running)
  Stage 3: Multi-Query YouTube Music Innertube + iTunes Canonical Cross-Verification
  Stage 4: Multi-Source Agreement Ranking, Honest Confidence Scoring & Vault Caching
"""

from __future__ import annotations

import json
import re
import urllib.request
from typing import Any, Callable

from .innertube import search_itunes_tracks, search_ytmusic
from .roshi_ecosystem import discover_running_local_llm_endpoint, get_local_opener
from .vault import MusicVault

_CLUE_PHRASE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(that|the)\s+(song|track|tune|music|theme)\s+(that|which|where|from|with|about)\b", re.I),
    re.compile(r"\bgoes\s+like\b|\blyrics?\b|\bsings?\b|\bchorus\b|\bbridge\b|\bverse\b", re.I),
    re.compile(r"\b(movie|film|show|series|season|episode|soundtrack|ost|credits|scene|commercial|ad|anime|game)\b", re.I),
    re.compile(r"\b(something|anything|vibe|mood|playlist|music)\s+(for|like|similar|to)\b", re.I),
    re.compile(r"\b(iconic|famous|viral|tiktok|drum\s+fill|guitar\s+solo|piano\s+intro|sax(?:ophone)?\s+solo)\b", re.I),
    re.compile(r'["“”\'][^"“”\']{6,}["“”\']'),
    re.compile(r"^\s*(what(?:'s| is)\s+the\s+song|find\s+the\s+song|play\s+that\s+song|help\s+me\s+find)", re.I),
)

_FILLER_PREFIX_RE = re.compile(
    r"^\s*(?:please\s+)?(?:can you\s+)?(?:play|put on|find|search for|what(?:'s| is))\s+"
    r"(?:that|the)?\s*(?:song|track|tune|music)?\s*(?:that\s+goes(?:\s+like)?|with\s+the\s+lyrics?|from|about)?\s*",
    re.I,
)

_MEDIA_CUE_RE = re.compile(
    r"\b(movie|film|tv|show|series|season\s*\d+|episode|soundtrack|ost|end\s+credits|opening|theme|scene|game|anime|commercial)\b",
    re.I,
)
_ERA_RE = re.compile(r"\b((?:19|20)\d{2}s?|[5-9]0s|2000s|2010s|2020s)\b", re.I)
_MOOD_RE = re.compile(
    r"\b(chill|mellow|upbeat|sad|melancholy|energetic|focus|coding|study|workout|gym|sleep|ambient|lofi|lo-fi|jazz|rock|pop|hip[- ]?hop|synthwave|city\s+pop|classical|acoustic)\b",
    re.I,
)

_LLM_SYSTEM_PROMPT = (
    "You are an expert musicologist and song identification assistant. "
    "Given a user's clue (lyrics fragment, movie/TV/game scene, era, instrument, vibe, album cover, or partial memory), "
    "identify the most likely real songs. "
    "Return ONLY valid JSON matching: "
    '{"candidates": [{"title": "...", "artist": "...", "album": "...", "confidence": 0.0, "reasoning": "..."}]}. '
    "List up to 5 best candidates ordered from highest to lowest confidence (0.0 to 1.0). "
    "Never invent fake songs; if the request is a mood/activity vibe, pick real iconic tracks matching that vibe."
)


def looks_like_clue(text: str) -> bool:
    """Return True if the input appears to be an indirect clue, lyric fragment, scene, or vibe description."""
    raw = (text or "").strip()
    if not raw:
        return False
    if any(p.search(raw) for p in _CLUE_PHRASE_PATTERNS):
        return True
    words = raw.split()
    # Direct queries are usually <= 6 words like "Daft Punk Instant Crush" or "Bohemian Rhapsody"
    if len(words) >= 8 and " - " not in raw:
        return True
    return False


def parse_clue_signals(clue: str) -> dict[str, Any]:
    """Extract structured signals (quoted lyrics, media cues, eras, moods, cleaned query) from a clue."""
    raw = (clue or "").strip()
    quoted = [m.strip() for m in re.findall(r'["“]([^"”]{4,140})["”]', raw) if m.strip()]
    if not quoted:
        quoted = [m.strip() for m in re.findall(r"'([^']{5,140})'", raw) if m.strip()]
    media_cues = list(dict.fromkeys(m.group(0).lower() for m in _MEDIA_CUE_RE.finditer(raw)))
    eras = list(dict.fromkeys(m.group(0) for m in _ERA_RE.finditer(raw)))
    moods = list(dict.fromkeys(m.group(0).lower() for m in _MOOD_RE.finditer(raw)))

    cleaned = _FILLER_PREFIX_RE.sub("", raw).strip(" \"'?.!,")
    if not cleaned:
        cleaned = raw

    return {
        "raw": raw,
        "cleaned": cleaned,
        "quoted_lyrics": quoted,
        "media_cues": media_cues,
        "eras": eras,
        "moods": moods,
        "is_clue": looks_like_clue(raw),
    }


def _norm_token_set(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(t) >= 2}


def _overlap_score(a: str, b: str) -> float:
    sa, sb = _norm_token_set(a), _norm_token_set(b)
    if not sa or not sb:
        return 0.0
    inter = len(sa & sb)
    return inter / max(1, min(len(sa), len(sb)))


def _query_local_llm(clue: str, *, timeout: float = 12.0) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Ask an already-running local LLM (via Roshi Model Manager / Environment) for song hypotheses."""
    llm_info = discover_running_local_llm_endpoint()
    if not llm_info:
        return [], {"used": False, "reason": "no_running_local_llm"}

    endpoint = f"{llm_info['endpoint'].rstrip('/')}/chat/completions"
    payload = {
        "model": llm_info["model"],
        "temperature": 0.2,
        "max_tokens": 450,
        "messages": [
            {"role": "system", "content": _LLM_SYSTEM_PROMPT},
            {"role": "user", "content": f"Identify the song(s) matching this clue:\n{clue}"},
        ],
    }
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with get_local_opener().open(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        content = str((((data.get("choices") or [{}])[0].get("message") or {}).get("content")) or "").strip()
        # Extract JSON block even if fenced in markdown
        m = re.search(r"\{[\s\S]*\}", content)
        parsed = json.loads(m.group(0) if m else content)
        cands = parsed.get("candidates") if isinstance(parsed, dict) else []
        cleaned: list[dict[str, Any]] = []
        for c in cands or []:
            if not isinstance(c, dict):
                continue
            title = str(c.get("title") or "").strip()
            artist = str(c.get("artist") or "").strip()
            if not title:
                continue
            cleaned.append(
                {
                    "title": title,
                    "artist": artist,
                    "album": str(c.get("album") or "").strip(),
                    "confidence": max(0.1, min(0.99, float(c.get("confidence") or 0.78))),
                    "reasoning": str(c.get("reasoning") or "Inferred by local Roshi LLM from your clue.").strip(),
                }
            )
        return cleaned[:5], {"used": True, "model": llm_info["model"], "candidates_proposed": len(cleaned)}
    except Exception as exc:
        return [], {"used": False, "model": llm_info.get("model", ""), "error": str(exc)[:180]}


class SongInferenceEngine:
    """Multi-stage song inference resolver with injectable search/LLM hooks for deterministic testing."""

    def __init__(
        self,
        vault: MusicVault | None = None,
        *,
        ytmusic_search_fn: Callable[..., list[dict[str, Any]]] = search_ytmusic,
        itunes_search_fn: Callable[..., list[dict[str, Any]]] = search_itunes_tracks,
        llm_infer_fn: Callable[..., tuple[list[dict[str, Any]], dict[str, Any]]] = _query_local_llm,
    ) -> None:
        self.vault = vault or MusicVault()
        self._ytmusic_search = ytmusic_search_fn
        self._itunes_search = itunes_search_fn
        self._llm_infer = llm_infer_fn

    def infer(
        self,
        clue: str,
        *,
        limit: int = 5,
        cookies: list[dict[str, Any]] | None = None,
        use_local_llm: bool = True,
        cache_best_alias: bool = True,
    ) -> dict[str, Any]:
        """Resolve a user's clue/description/lyrics into ranked playable YouTube Music tracks."""
        raw = (clue or "").strip()
        if not raw:
            return {
                "clue": "",
                "best_match": None,
                "candidates": [],
                "signals": parse_clue_signals(""),
                "inference_trace": [],
            }

        signals = parse_clue_signals(raw)
        trace: list[dict[str, Any]] = []
        scored: dict[str, dict[str, Any]] = {}

        def _upsert_candidate(item: dict[str, Any], boost: float, source_tag: str, reason: str) -> None:
            vid = str(item.get("video_id") or "").strip()
            if not vid:
                return
            existing = scored.get(vid)
            if existing is None:
                entry = {
                    "video_id": vid,
                    "title": str(item.get("title") or "").strip(),
                    "artist": str(item.get("artist") or "").strip(),
                    "album": str(item.get("album") or "").strip(),
                    "duration": str(item.get("duration") or "").strip(),
                    "duration_seconds": int(item.get("duration_seconds") or 0),
                    "thumbnail_url": str(item.get("thumbnail_url") or "").strip(),
                    "url": str(item.get("url") or f"https://music.youtube.com/watch?v={vid}"),
                    "result_type": str(item.get("result_type") or "song"),
                    "confidence": max(0.05, min(0.99, float(boost))),
                    "matched_via": [source_tag],
                    "reasoning": reason,
                }
                scored[vid] = entry
            else:
                if source_tag not in existing["matched_via"]:
                    existing["matched_via"].append(source_tag)
                # Multi-source agreement lifts confidence toward 0.98 smoothly
                existing["confidence"] = min(0.98, max(existing["confidence"], float(boost)) + 0.08)
                if reason and len(reason) > len(existing.get("reasoning") or ""):
                    existing["reasoning"] = reason
                for k in ("album", "duration", "thumbnail_url"):
                    if not existing.get(k) and item.get(k):
                        existing[k] = item[k]

        # ── Stage 1: Local Vault & Saved Alias Recall ──
        vault_hits = self.vault.search_vault(raw, limit=5)
        trace.append({"stage": "local_vault", "hits": len(vault_hits)})
        for hit in vault_hits:
            _upsert_candidate(
                hit,
                boost=float(hit.get("confidence") or 0.78),
                source_tag=str(hit.get("matched_via") or "local_vault"),
                reason=str(hit.get("reasoning") or "Matched in local Roshi Music vault."),
            )

        # Short-circuit if exact user alias hit
        exact_alias = next((c for c in scored.values() if "vault_exact_alias" in c["matched_via"]), None)
        if exact_alias:
            ranked = sorted(scored.values(), key=lambda c: c["confidence"], reverse=True)[:limit]
            return {
                "clue": raw,
                "best_match": ranked[0],
                "candidates": ranked,
                "signals": signals,
                "inference_trace": trace,
            }

        # ── Stage 2: Roshi Local LLM Reasoning (via Environment / Model Manager) ──
        llm_hypotheses: list[dict[str, Any]] = []
        if use_local_llm:
            llm_hypotheses, llm_meta = self._llm_infer(raw)
            trace.append({"stage": "roshi_local_llm", **llm_meta})
            for hyp in llm_hypotheses[:4]:
                q_str = f"{hyp['title']} {hyp['artist']}".strip()
                try:
                    yt_hits = self._ytmusic_search(q_str, filter_type="songs", limit=3, cookies=cookies)
                except Exception:
                    yt_hits = []
                for idx, yt in enumerate(yt_hits[:2]):
                    title_sim = _overlap_score(hyp["title"], yt.get("title", ""))
                    artist_sim = _overlap_score(hyp["artist"], yt.get("artist", "")) if hyp.get("artist") else 0.7
                    match_score = float(hyp["confidence"]) * (0.55 + 0.30 * title_sim + 0.15 * artist_sim) - idx * 0.06
                    _upsert_candidate(
                        yt,
                        boost=max(0.35, min(0.96, match_score)),
                        source_tag="roshi_local_llm",
                        reason=hyp.get("reasoning") or f"Inferred '{hyp['title']}' by {hyp['artist']} from your clue.",
                    )

        # ── Stage 3: Smart Multi-Query YouTube Music + iTunes Cross-Verification ──
        search_queries: list[tuple[str, str, float]] = []
        if signals["quoted_lyrics"]:
            lyric = signals["quoted_lyrics"][0]
            search_queries.append((f"{lyric} song", "lyric_phrase", 0.84))
            search_queries.append((lyric, "lyric_raw", 0.78))
        if signals["media_cues"]:
            search_queries.append((f"{signals['cleaned']} soundtrack song", "media_soundtrack", 0.80))
        if signals["cleaned"]:
            search_queries.append((signals["cleaned"], "ytmusic_clue", 0.76))
        if signals["moods"] and len(search_queries) < 3:
            mood_q = " ".join(signals["eras"] + signals["moods"] + ["music"]).strip()
            search_queries.append((mood_q, "mood_vibe", 0.70))

        # Deduplicate search queries
        dedup_queries: list[tuple[str, str, float]] = []
        seen_q: set[str] = set()
        for q_text, q_tag, q_base in search_queries:
            qk = q_text.strip().lower()
            if qk and qk not in seen_q:
                seen_q.add(qk)
                dedup_queries.append((q_text.strip(), q_tag, q_base))

        yt_stage_hits = 0
        for q_text, q_tag, q_base in dedup_queries[:3]:
            try:
                hits = self._ytmusic_search(q_text, filter_type="songs", limit=5, cookies=cookies)
            except Exception:
                hits = []
            yt_stage_hits += len(hits)
            for idx, item in enumerate(hits):
                if not item.get("video_id"):
                    continue
                # Slight bonus for songs with reasonable track length (60s..600s)
                dur = int(item.get("duration_seconds") or 0)
                dur_bonus = 0.04 if 60 <= dur <= 600 else 0.0
                score = q_base - idx * 0.07 + dur_bonus
                first_lyric = signals["quoted_lyrics"][0] if signals["quoted_lyrics"] else signals["cleaned"]
                reason = {
                    "lyric_phrase": f"Matched lyric clue {first_lyric!r} on YouTube Music.",
                    "lyric_raw": f"Matched lyric fragment {first_lyric!r} on YouTube Music.",
                    "media_soundtrack": f"Matched soundtrack/scene reference '{signals['cleaned']}' on YouTube Music.",
                    "mood_vibe": f"Selected matching vibe track for '{signals['cleaned']}'.",
                }.get(q_tag, f"Top YouTube Music match for clue '{signals['cleaned']}'.")
                _upsert_candidate(item, boost=score, source_tag=q_tag, reason=reason)
        trace.append({"stage": "ytmusic_innertube", "queries_run": len(dedup_queries[:3]), "hits": yt_stage_hits})

        # Cross-verify top candidate or clue via iTunes Search API for canonical agreement
        itunes_verified = 0
        itunes_query = (
            f"{llm_hypotheses[0]['title']} {llm_hypotheses[0]['artist']}".strip()
            if llm_hypotheses
            else (signals["quoted_lyrics"][0] if signals["quoted_lyrics"] else signals["cleaned"])
        )
        try:
            it_hits = self._itunes_search(itunes_query, limit=4)
        except Exception:
            it_hits = []
        for it in it_hits:
            for cand in scored.values():
                t_sim = _overlap_score(it["title"], cand["title"])
                a_sim = _overlap_score(it["artist"], cand["artist"])
                if t_sim >= 0.6 and (a_sim >= 0.5 or not cand["artist"]):
                    itunes_verified += 1
                    if "itunes_verified" not in cand["matched_via"]:
                        cand["matched_via"].append("itunes_verified")
                    cand["confidence"] = min(0.98, cand["confidence"] + 0.07)
                    if not cand.get("album") and it.get("album"):
                        cand["album"] = it["album"]
        trace.append({"stage": "itunes_verify", "checked": len(it_hits), "verified": itunes_verified})

        # ── Stage 4: Final Ranking & Optional Alias Cache ──
        ranked = sorted(
            scored.values(),
            key=lambda c: (round(c["confidence"], 3), len(c["matched_via"]), 1 if c.get("result_type") == "song" else 0),
            reverse=True,
        )[: max(1, min(int(limit or 5), 15))]

        for c in ranked:
            c["confidence"] = round(float(c["confidence"]), 3)

        best = ranked[0] if ranked else None
        if cache_best_alias and best and best["confidence"] >= 0.85 and signals["is_clue"] and len(raw) <= 180:
            try:
                self.vault.save_alias(
                    alias_text=raw,
                    video_id=best["video_id"],
                    title=best["title"],
                    artist=best["artist"],
                    album=best.get("album", ""),
                    duration_text=best.get("duration", ""),
                    thumbnail_url=best.get("thumbnail_url", ""),
                    url=best.get("url", ""),
                    notes=best.get("reasoning", ""),
                    confidence=best["confidence"],
                )
            except Exception:
                pass

        return {
            "clue": raw,
            "best_match": best,
            "candidates": ranked,
            "signals": signals,
            "inference_trace": trace,
        }
