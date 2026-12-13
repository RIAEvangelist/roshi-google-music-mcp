"""Live Google / YouTube Music (`music.youtube.com`) Controller & Shared Jukebox Coordinator.

Connection priority:
  1. TWiN's Bridge MV3 Extension (`twin_bridge_client.py`) — zero CDP prompts, zero Chrome freeze,
     native `chrome.tabs` / `chrome.cookies` / `chrome.scripting` + Roshi "Under Agent Control" indicator.
  2. Persistent Live Chrome Profile CDP (`PersistentMusicBridge` in `live_browser.py`) — anti-freeze
     event-loop pump + 20s idle auto-detach + Chrome auto-spawn onto `https://music.youtube.com/`.

Capabilities:
  - Search YouTube Music directly via Innertube (`search_music`) with optional live browser cookies.
  - Infer songs from partial lyrics, movie/TV/game scenes, era, vibe, or aliases (`infer_song`).
  - One-shot smart play (`play_song`) — auto-detects direct queries vs indirect clues.
  - Full live transport control (`play`, `pause`, `toggle`, `next`, `previous`, `seek`, `volume`,
    `mute`, `unmute`, `toggle_mute`, `shuffle`, `repeat`, `like`, `dislike`, `unlike`).
  - Live Now Playing snapshot + Up Next + Shared Intranet Jukebox Queue + Auto-Advance Watchdog.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import threading
import time
import urllib.parse
from typing import Any, Callable

from . import SERVICE_ID
from .config import YTMUSIC_HOME_URL, YTMUSIC_ORIGIN, YTMUSIC_PLAYLIST_URL, YTMUSIC_WATCH_URL
from .inference import SongInferenceEngine, looks_like_clue
from .innertube import (
    fetch_related_tracks,
    fetch_track_lyrics,
    fetch_up_next,
    parse_duration_seconds,
    search_ytmusic,
)
from .live_browser import (
    apply_agent_tab_indicator,
    clear_agent_tab_indicator,
    discover_system_browsers,
    get_music_cdp_bridge,
    load_preferred_browser,
)
from .twin_bridge_client import (
    TwinBridgeClient,
    TwinBridgeInstalledButUnavailableError,
    TwinBridgeUnavailableError,
    ensure_twin_bridge_session,
    get_twin_bridge_status,
)
from .vault import MusicVault

VALID_PLAYBACK_ACTIONS: tuple[str, ...] = (
    "play",
    "pause",
    "toggle",
    "next",
    "previous",
    "seek",
    "rewind",
    "forward",
    "volume",
    "mute",
    "unmute",
    "toggle_mute",
    "shuffle",
    "repeat",
    "like",
    "dislike",
    "unlike",
    "playback_rate",
    "playback_mode",
    "autoplay",
    "start_radio",
)

_READ_NOW_PLAYING_JS = r"""
() => {
  const bar = document.querySelector('ytmusic-player-bar');
  const video = document.querySelector('video.html5-main-video, video');
  const url = String(window.location.href || '');
  let videoId = '';
  let playlistId = '';
  try {
    const u = new URL(url);
    videoId = u.searchParams.get('v') || '';
    playlistId = u.searchParams.get('list') || '';
  } catch (_) {}

  const titleEl = bar ? bar.querySelector('.title.style-scope.ytmusic-player-bar, yt-formatted-string.title') : null;
  const bylineEl = bar ? bar.querySelector('.byline.style-scope.ytmusic-player-bar, .subtitle yt-formatted-string.byline') : null;
  const imgEl = bar ? bar.querySelector('img.image, .thumbnail-image-wrapper img') : null;
  const playBtn = bar ? bar.querySelector('#play-pause-button button, #play-pause-button, tp-yt-paper-icon-button.play-pause-button') : null;
  const repeatBtn = bar ? bar.querySelector('.repeat button, yt-icon-button.repeat button, .repeat, button[aria-label*="Repeat" i]') : null;
  const shuffleBtn = bar ? bar.querySelector('.shuffle button, yt-icon-button.shuffle button, .shuffle, button[aria-label*="Shuffle" i]') : null;
  const likeRenderer = bar ? bar.querySelector('ytmusic-like-button-renderer') : null;
  const likeBtn = bar ? bar.querySelector('#button-shape-like button, ytmusic-like-button-renderer .like button, button[aria-label="Like"]') : null;
  const dislikeBtn = bar ? bar.querySelector('#button-shape-dislike button, ytmusic-like-button-renderer .dislike button, button[aria-label="Dislike"]') : null;
  const volSlider = bar ? bar.querySelector('#volume-slider, tp-yt-paper-slider.volume-slider') : null;
  const muteBtn = bar ? bar.querySelector('.volume button, yt-icon-button.volume button, button[aria-label="Mute"], button[aria-label="Unmute"]') : null;

  const title = (titleEl && titleEl.textContent ? titleEl.textContent.trim() : '') || '';
  const bylineRaw = (bylineEl && bylineEl.textContent ? bylineEl.textContent.trim() : '') || '';
  const bylineParts = bylineRaw.split(/\s*[•·]\s*/).map(s => s.trim()).filter(Boolean);
  const artist = bylineParts[0] || '';
  const album = bylineParts[1] && !/^\d{4}$/.test(bylineParts[1]) ? bylineParts[1] : '';
  const year = bylineParts.find(p => /^(19|20)\d{2}$/.test(p)) || '';

  const currentTime = video && Number.isFinite(video.currentTime) ? Math.floor(video.currentTime) : 0;
  const duration = video && Number.isFinite(video.duration) && video.duration > 0 ? Math.floor(video.duration) : 0;
  const isPlaying = video ? (!video.paused && !video.ended && video.readyState >= 2) : (
    playBtn ? /pause/i.test(String(playBtn.getAttribute('title') || playBtn.getAttribute('aria-label') || '')) : false
  );
  const sliderVal = volSlider ? Number(volSlider.getAttribute('aria-valuenow') ?? volSlider.value) : NaN;
  const volume = Number.isFinite(sliderVal) ? Math.round(sliderVal) : (video ? Math.round((video.volume || 0) * 100) : 100);
  const muteLbl = muteBtn ? String(muteBtn.getAttribute('aria-label') || muteBtn.getAttribute('title') || '').toLowerCase() : '';
  const muted = video ? (Boolean(video.muted) || muteLbl === 'unmute') : (muteLbl === 'unmute');
  const playbackRate = video && Number.isFinite(video.playbackRate) && video.playbackRate > 0 ? Number(video.playbackRate) : 1.0;

  const barRepAttr = bar ? String(bar.getAttribute('repeat-mode') || '').toUpperCase() : '';
  let repeatMode = 'off';
  if (barRepAttr === 'ONE') repeatMode = 'one';
  else if (barRepAttr === 'ALL') repeatMode = 'all';
  else if (barRepAttr === 'NONE') repeatMode = 'off';
  else {
    const repLabel = repeatBtn ? String(repeatBtn.getAttribute('aria-label') || repeatBtn.getAttribute('title') || '').toLowerCase() : '';
    if (repLabel.includes('one')) repeatMode = 'one';
    else if (repLabel.includes('all')) repeatMode = 'all';
  }

  const shufPressed = shuffleBtn ? (
    shuffleBtn.getAttribute('aria-pressed') === 'true' ||
    shuffleBtn.classList.contains('active')
  ) : false;

  let likeStatus = 'indifferent';
  const rendererLikeAttr = likeRenderer ? String(likeRenderer.getAttribute('like-status') || '').toUpperCase() : '';
  if (rendererLikeAttr === 'LIKE') likeStatus = 'like';
  else if (rendererLikeAttr === 'DISLIKE') likeStatus = 'dislike';
  else if (likeBtn && likeBtn.getAttribute('aria-pressed') === 'true') likeStatus = 'like';
  else if (dislikeBtn && dislikeBtn.getAttribute('aria-pressed') === 'true') likeStatus = 'dislike';

  // Song / Video toggle (ytmusic-av-toggle)
  const avToggle = document.querySelector('ytmusic-av-toggle');
  const avAvailable = Boolean(avToggle && !avToggle.hasAttribute('toggle-disabled') && avToggle.querySelector('.video-button'));
  let playbackMode = 'song';
  if (avToggle) {
    const pmAttr = String(avToggle.getAttribute('playback-mode') || '').toUpperCase();
    const vidBtn = avToggle.querySelector('.video-button');
    if (pmAttr.includes('OMV') || (vidBtn && vidBtn.getAttribute('aria-pressed') === 'true')) {
      playbackMode = 'video';
    }
  }

  // YouTube Music native Autoplay toggle (#automix)
  const automixEl = document.querySelector('#automix, ytmusic-tab-renderer tp-yt-paper-toggle-button');
  const ytmusicAutoplay = automixEl
    ? (typeof automixEl.checked === 'boolean' ? automixEl.checked : automixEl.getAttribute('aria-pressed') === 'true')
    : null;

  const runsText = (obj) => {
    if (!obj) return '';
    if (typeof obj === 'string') return obj.trim();
    if (obj.simpleText) return String(obj.simpleText).trim();
    if (Array.isArray(obj.runs)) return obj.runs.map(r => (r && r.text) || '').join('').trim();
    return '';
  };
  const bestThumb = (thumbObj) => {
    const arr = (thumbObj && thumbObj.thumbnails) || [];
    if (!Array.isArray(arr) || !arr.length) return '';
    const last = arr[arr.length - 1];
    return last && last.url ? String(last.url) : '';
  };

  // Tier 1: Read live YouTube Music queue directly from Polymer / Redux store (works even when Up Next drawer is collapsed)
  const upNext = [];
  let upNextSource = 'none';
  try {
    const hosts = [
      document.querySelector('ytmusic-app'),
      document.querySelector('ytmusic-player-page'),
      document.querySelector('ytmusic-player-queue'),
      bar,
    ].filter(Boolean);
    let rawItems = null;
    for (const h of hosts) {
      try {
        if (h.store && typeof h.store.getState === 'function') {
          const st = h.store.getState();
          const qItems = st && st.queue && Array.isArray(st.queue.items) ? st.queue.items : null;
          if (qItems && qItems.length) {
            rawItems = qItems;
            if (!playlistId && st.queue.playlistId) playlistId = String(st.queue.playlistId);
            break;
          }
        }
        if (h.queue && Array.isArray(h.queue.items) && h.queue.items.length) {
          rawItems = h.queue.items;
          break;
        }
        if (h.__data && h.__data.queue && Array.isArray(h.__data.queue.items) && h.__data.queue.items.length) {
          rawItems = h.__data.queue.items;
          break;
        }
      } catch (_) {}
    }
    if (Array.isArray(rawItems) && rawItems.length) {
      rawItems.slice(0, 40).forEach((entry, idx) => {
        if (!entry || typeof entry !== 'object') return;
        let pr = entry.playlistPanelVideoRenderer || null;
        if (!pr && entry.playlistPanelVideoWrapperRenderer) {
          const primary = entry.playlistPanelVideoWrapperRenderer.primaryRenderer || {};
          pr = primary.playlistPanelVideoRenderer || null;
        }
        if (!pr) return;
        const vid = String(
          pr.videoId ||
          (pr.navigationEndpoint && pr.navigationEndpoint.watchEndpoint && pr.navigationEndpoint.watchEndpoint.videoId) ||
          ''
        ).trim();
        const itemTitle = runsText(pr.title);
        if (!itemTitle) return;
        const byline = runsText(pr.shortBylineText || pr.longBylineText);
        const bparts = byline.split(/\s*[•·]\s*/).map(s => s.trim()).filter(Boolean);
        const dur = runsText(pr.lengthText);
        const sel = Boolean(pr.selected);
        if (sel && vid && !videoId) videoId = vid;
        if (!playlistId && pr.navigationEndpoint && pr.navigationEndpoint.watchEndpoint && pr.navigationEndpoint.watchEndpoint.playlistId) {
          playlistId = String(pr.navigationEndpoint.watchEndpoint.playlistId);
        }
        upNext.push({
          video_id: vid,
          title: itemTitle,
          artist: bparts[0] || '',
          album: bparts[1] || '',
          duration: dur,
          thumbnail_url: bestThumb(pr.thumbnail),
          selected: sel,
          queue_index: idx,
        });
      });
      if (upNext.length) upNextSource = 'ytmusic_live_store';
    }
  } catch (_) {}

  // Tier 2: Read visible Up Next queue items from DOM if Polymer store wasn't exposed
  if (!upNext.length) {
    document.querySelectorAll('ytmusic-player-queue-item').forEach((item, idx) => {
      if (idx >= 30) return;
      const t = (item.querySelector('.song-title') || {}).textContent || '';
      const a = (item.querySelector('.byline') || {}).textContent || '';
      const d = (item.querySelector('.duration') || {}).textContent || '';
      const img = item.querySelector('img');
      const selected = item.hasAttribute('selected');
      let itemVid = '';
      let itemThumb = '';
      try {
        const dObj = item.data || (item.__data && item.__data.data) || null;
        if (dObj) {
          itemVid = String(
            dObj.videoId ||
            (dObj.navigationEndpoint && dObj.navigationEndpoint.watchEndpoint && dObj.navigationEndpoint.watchEndpoint.videoId) ||
            ''
          ).trim();
          itemThumb = bestThumb(dObj.thumbnail);
        }
        if (!itemVid) {
          const link = item.querySelector('a[href*="v="]');
          if (link) {
            const m = String(link.getAttribute('href') || '').match(/[?&]v=([A-Za-z0-9_-]{6,})/);
            if (m) itemVid = m[1];
          }
        }
      } catch (_) {}
      const domSrc = img ? String(img.src || '') : '';
      const finalThumb = itemThumb || (domSrc && !domSrc.startsWith('data:image/gif') ? domSrc : (itemVid ? `https://i.ytimg.com/vi/${itemVid}/hqdefault.jpg` : ''));
      if (selected && itemVid && !videoId) videoId = itemVid;
      if (t.trim()) {
        upNext.push({
          video_id: itemVid,
          title: t.trim(),
          artist: a.trim(),
          duration: d.trim(),
          thumbnail_url: finalThumb,
          selected,
          queue_index: idx,
        });
      }
    });
    if (upNext.length) upNextSource = 'ytmusic_dom';
  }

  // Check if signed in (avatar button present vs Sign in link)
  const signInLink = document.querySelector('a.sign-in-link, a[href*="accounts.google.com/ServiceLogin"]');
  const signedIn = !signInLink || Boolean(document.querySelector('ytmusic-settings-button img, button#avatar-btn'));

  return {
    connected: true,
    signed_in: signedIn,
    url,
    video_id: videoId,
    playlist_id: playlistId,
    title,
    artist,
    album,
    year,
    thumbnail_url: imgEl ? String(imgEl.src || '') : '',
    is_playing: isPlaying,
    current_seconds: currentTime,
    duration_seconds: duration,
    ended: video ? Boolean(video.ended) : false,
    volume_percent: volume,
    muted,
    playback_rate: playbackRate,
    playback_mode: playbackMode,
    av_toggle_available: avAvailable,
    ytmusic_autoplay: ytmusicAutoplay,
    repeat_mode: repeatMode,
    shuffle: shufPressed,
    like_status: likeStatus,
    up_next: upNext,
    up_next_source: upNextSource,
  };
}
"""

_ADD_TO_YTMUSIC_QUEUE_JS = r"""
async ({ video_id, play_next = false }) => {
  const vid = String(video_id || '').trim();
  if (!vid) return { ok: false, method: 'none', error: 'Missing video_id' };
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const insertPos = play_next ? 'INSERT_AFTER_CURRENT_VIDEO' : 'INSERT_AT_END';
  const endpoint = {
    queueAddEndpoint: {
      queueTarget: {
        videoId: vid,
        onEmptyQueue: { watchEndpoint: { videoId: vid } },
      },
      queueInsertPosition: insertPos,
      commands: [],
    },
  };

  const hasVideoInQueue = () => {
    try {
      const app = document.querySelector('ytmusic-app');
      const st = app && app.store && typeof app.store.getState === 'function' ? app.store.getState() : null;
      const items = st && st.queue && Array.isArray(st.queue.items) ? st.queue.items : [];
      for (const entry of items) {
        const pr = entry.playlistPanelVideoRenderer ||
          (entry.playlistPanelVideoWrapperRenderer && entry.playlistPanelVideoWrapperRenderer.primaryRenderer && entry.playlistPanelVideoWrapperRenderer.primaryRenderer.playlistPanelVideoRenderer);
        if (pr && String(pr.videoId || '') === vid) return true;
      }
    } catch (_) {}
    try {
      const nodes = document.querySelectorAll('ytmusic-player-queue-item');
      for (const item of nodes) {
        const dObj = item.data || (item.__data && item.__data.data) || null;
        if (dObj && String(dObj.videoId || '') === vid) return true;
      }
    } catch (_) {}
    return false;
  };

  let dispatched = false;
  let method = 'none';
  const app = document.querySelector('ytmusic-app');
  const playerPage = document.querySelector('ytmusic-player-page');

  try {
    if (app && typeof app.resolveCommand === 'function') {
      app.resolveCommand(endpoint);
      dispatched = true;
      method = 'ytmusic_app_resolveCommand';
    } else if (app && typeof app.handleServiceRequest_ === 'function') {
      app.handleServiceRequest_(app, endpoint);
      dispatched = true;
      method = 'ytmusic_app_handleServiceRequest';
    } else if (app && typeof app.fire === 'function') {
      app.fire('yt-service-request', [app, endpoint]);
      dispatched = true;
      method = 'ytmusic_app_fire_service_request';
    } else if (playerPage && typeof playerPage.fire === 'function') {
      playerPage.fire('yt-service-request', [playerPage, endpoint]);
      dispatched = true;
      method = 'ytmusic_player_page_fire';
    } else if (app) {
      app.dispatchEvent(new CustomEvent('yt-service-request', {
        detail: [app, endpoint],
        bubbles: true,
        composed: true,
      }));
      dispatched = true;
      method = 'yt_service_request_dom_event';
    }
  } catch (err) {
    return { ok: false, method, error: String(err) };
  }

  if (!dispatched) {
    return { ok: false, method: 'none', error: 'ytmusic-app controller element not ready on page' };
  }

  for (let i = 0; i < 6; i++) {
    await sleep(180);
    if (hasVideoInQueue()) {
      return { ok: true, method, verified_in_queue: true, insert_position: insertPos };
    }
  }
  return { ok: true, method, verified_in_queue: false, insert_position: insertPos };
}
"""

_PLAY_QUEUE_INDEX_JS = r"""
async ({ video_id = '', queue_index = -1 }) => {
  const vid = String(video_id || '').trim();
  const idx = Number.isInteger(queue_index) ? queue_index : -1;
  const items = Array.from(document.querySelectorAll('ytmusic-player-queue-item'));
  let target = null;
  if (idx >= 0 && idx < items.length) {
    target = items[idx];
  }
  if (!target && vid) {
    target = items.find((item) => {
      const dObj = item.data || (item.__data && item.__data.data) || null;
      const itemVid = dObj ? String(dObj.videoId || '') : '';
      return itemVid === vid;
    }) || null;
  }
  if (target) {
    const playBtn = target.querySelector('ytmusic-play-button-renderer, .left-items, .play-button, button');
    (playBtn || target).click();
    return { ok: true, method: 'dom_queue_item_click' };
  }
  try {
    const app = document.querySelector('ytmusic-app');
    if (app && app.store && typeof app.store.dispatch === 'function' && idx >= 0) {
      app.store.dispatch({ type: 'SET_INDEX', payload: idx });
      return { ok: true, method: 'redux_set_index' };
    }
  } catch (_) {}
  return { ok: false, method: 'none' };
}
"""

_CONTROL_PLAYBACK_JS = r"""
async ({ action, position_seconds = null, delta_seconds = null, volume_percent = null, repeat_mode = null, playback_rate = null, playback_mode = null, autoplay = null }) => {
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const bar = document.querySelector('ytmusic-player-bar');
  const video = document.querySelector('video.html5-main-video, video');
  const findClickable = (sel, root = bar || document) => {
    const el = root ? root.querySelector(sel) : null;
    if (!el) return null;
    if (el.tagName === 'BUTTON') return el;
    const innerBtn = el.querySelector('button');
    return innerBtn || el;
  };
  const clickEl = (sel, root = bar || document) => {
    const target = findClickable(sel, root);
    if (target) { target.click(); return true; }
    return false;
  };
  let applied = false;
  let note = '';

  switch (action) {
    case 'play':
      if (video) {
        if (video.paused) {
          const clicked = clickEl('#play-pause-button button, #play-pause-button');
          if (!clicked) {
            await video.play().catch(() => {});
          }
        }
        applied = true;
      } else {
        applied = clickEl('#play-pause-button button, #play-pause-button, tp-yt-paper-icon-button.play-pause-button');
      }
      break;
    case 'pause':
      if (video) {
        if (!video.paused) {
          const clicked = clickEl('#play-pause-button button, #play-pause-button');
          if (!clicked) video.pause();
        }
        applied = true;
      } else {
        applied = clickEl('#play-pause-button button, #play-pause-button, tp-yt-paper-icon-button.play-pause-button');
      }
      break;
    case 'toggle':
      applied = clickEl('#play-pause-button button, #play-pause-button, tp-yt-paper-icon-button.play-pause-button');
      if (!applied && video) {
        if (video.paused) await video.play().catch(() => {});
        else video.pause();
        applied = true;
      }
      break;
    case 'next':
      applied = clickEl('.next-button button, yt-icon-button.next-button button, .next-button, button[aria-label="Next"]');
      break;
    case 'previous':
      applied = clickEl('.previous-button button, yt-icon-button.previous-button button, .previous-button, button[aria-label="Previous"]');
      break;
    case 'seek':
      if (video && position_seconds !== null && Number.isFinite(Number(position_seconds))) {
        const dur = Number.isFinite(video.duration) && video.duration > 0 ? video.duration : 99999;
        video.currentTime = Math.max(0, Math.min(dur, Number(position_seconds)));
        applied = true;
      }
      break;
    case 'rewind': {
      const step = Number.isFinite(Number(delta_seconds)) && Number(delta_seconds) > 0 ? Number(delta_seconds) : 10;
      const rewBtn = bar ? bar.querySelector('.rewind-button:not([hidden]) button') : null;
      if (rewBtn && step === 10 && getComputedStyle(rewBtn.closest('yt-icon-button') || rewBtn).display !== 'none') {
        rewBtn.click();
        applied = true;
      } else if (video) {
        video.currentTime = Math.max(0, (Number(video.currentTime) || 0) - step);
        applied = true;
      }
      break;
    }
    case 'forward': {
      const step = Number.isFinite(Number(delta_seconds)) && Number(delta_seconds) > 0 ? Number(delta_seconds) : 10;
      const ffBtn = bar ? bar.querySelector('.fast-forward-button:not([hidden]) button') : null;
      if (ffBtn && step === 30 && getComputedStyle(ffBtn.closest('yt-icon-button') || ffBtn).display !== 'none') {
        ffBtn.click();
        applied = true;
      } else if (video) {
        const dur = Number.isFinite(video.duration) && video.duration > 0 ? video.duration : 99999;
        video.currentTime = Math.min(dur, (Number(video.currentTime) || 0) + step);
        applied = true;
      }
      break;
    }
    case 'volume':
      if (volume_percent !== null && Number.isFinite(Number(volume_percent))) {
        const pct = Math.max(0, Math.min(100, Math.round(Number(volume_percent))));
        const slider = bar ? bar.querySelector('#volume-slider, tp-yt-paper-slider.volume-slider') : null;
        if (slider) {
          try {
            slider.value = pct;
            if ('immediateValue' in slider) slider.immediateValue = pct;
            slider.dispatchEvent(new CustomEvent('immediate-value-changed', { detail: { value: pct }, bubbles: true, composed: true }));
            slider.dispatchEvent(new CustomEvent('value-change', { detail: { value: pct }, bubbles: true, composed: true }));
            slider.dispatchEvent(new Event('change', { bubbles: true }));
          } catch (_) {}
        }
        if (video) {
          video.volume = pct / 100.0;
          if (pct > 0 && video.muted) {
            const unmuteBtn = bar ? bar.querySelector('.volume button[aria-label="Unmute"]') : null;
            if (unmuteBtn) unmuteBtn.click();
            else video.muted = false;
          }
        }
        applied = true;
      }
      break;
    case 'mute': {
      const muteBtn = bar ? bar.querySelector('.volume button[aria-label="Mute"]') : null;
      if (muteBtn) { muteBtn.click(); applied = true; }
      else if (video) { video.muted = true; applied = true; }
      break;
    }
    case 'unmute': {
      const unmuteBtn = bar ? bar.querySelector('.volume button[aria-label="Unmute"]') : null;
      if (unmuteBtn) { unmuteBtn.click(); applied = true; }
      else if (video) { video.muted = false; applied = true; }
      break;
    }
    case 'toggle_mute':
      applied = clickEl('.volume button, yt-icon-button.volume button, button[aria-label="Mute"], button[aria-label="Unmute"]');
      if (!applied && video) { video.muted = !video.muted; applied = true; }
      break;
    case 'shuffle':
      applied = clickEl('.shuffle button, yt-icon-button.shuffle button, #expand-shuffle button, button[aria-label="Shuffle"]');
      break;
    case 'repeat': {
      const btn = findClickable('.repeat button, yt-icon-button.repeat button, #expand-repeat button, button[aria-label*="Repeat" i]');
      const readRep = () => {
        const attr = bar ? String(bar.getAttribute('repeat-mode') || '').toUpperCase() : '';
        if (attr === 'ONE') return 'one';
        if (attr === 'ALL') return 'all';
        if (attr === 'NONE') return 'off';
        const lbl = btn ? String(btn.getAttribute('aria-label') || btn.getAttribute('title') || '').toLowerCase() : '';
        return lbl.includes('one') ? 'one' : (lbl.includes('all') ? 'all' : 'off');
      };
      if (btn) {
        if (!repeat_mode) {
          btn.click();
          applied = true;
        } else {
          const want = String(repeat_mode).toLowerCase();
          for (let i = 0; i < 3; i++) {
            if (readRep() === want) { applied = true; break; }
            btn.click();
            await sleep(160);
          }
          applied = true;
        }
      }
      break;
    }
    case 'like':
      applied = clickEl('#button-shape-like button, ytmusic-like-button-renderer .like button, button[aria-label="Like"]');
      break;
    case 'dislike':
      applied = clickEl('#button-shape-dislike button, ytmusic-like-button-renderer .dislike button, button[aria-label="Dislike"]');
      break;
    case 'unlike': {
      const lr = bar ? bar.querySelector('ytmusic-like-button-renderer') : null;
      const st = lr ? String(lr.getAttribute('like-status') || '').toUpperCase() : '';
      const lbtn = findClickable('#button-shape-like button, ytmusic-like-button-renderer .like button, button[aria-label="Like"]');
      const dbtn = findClickable('#button-shape-dislike button, ytmusic-like-button-renderer .dislike button, button[aria-label="Dislike"]');
      if (st === 'LIKE' || (lbtn && lbtn.getAttribute('aria-pressed') === 'true')) {
        if (lbtn) { lbtn.click(); applied = true; }
      } else if (st === 'DISLIKE' || (dbtn && dbtn.getAttribute('aria-pressed') === 'true')) {
        if (dbtn) { dbtn.click(); applied = true; }
      } else {
        applied = true;
        note = 'already indifferent';
      }
      break;
    }
    case 'playback_rate': {
      const rate = Number(playback_rate);
      if (video && Number.isFinite(rate) && rate >= 0.25 && rate <= 2.5) {
        video.playbackRate = rate;
        applied = true;
      }
      break;
    }
    case 'playback_mode': {
      const av = document.querySelector('ytmusic-av-toggle');
      if (av && !av.hasAttribute('toggle-disabled')) {
        const curVideo = String(av.getAttribute('playback-mode') || '').toUpperCase().includes('OMV');
        const want = String(playback_mode || 'toggle').toLowerCase();
        const targetIsVideo = want === 'video' ? true : (want === 'song' ? false : !curVideo);
        const btn = av.querySelector(targetIsVideo ? '.video-button' : '.song-button');
        if (btn) { btn.click(); applied = true; }
        else { note = 'av toggle button unavailable'; }
      } else {
        note = 'Song/Video toggle unavailable for this track';
      }
      break;
    }
    case 'autoplay': {
      const am = document.querySelector('#automix, ytmusic-tab-renderer tp-yt-paper-toggle-button');
      if (am) {
        const cur = typeof am.checked === 'boolean' ? am.checked : am.getAttribute('aria-pressed') === 'true';
        const want = autoplay === null || autoplay === undefined ? !cur : Boolean(autoplay);
        if (cur !== want) am.click();
        applied = true;
      } else {
        note = 'Autoplay toggle not found in DOM';
      }
      break;
    }
    default:
      note = 'unknown action';
  }
  return { applied, action, note };
}
"""

_ADD_TO_PLAYLIST_INNERTUBE_JS = r"""
async ({ playlist_id, video_id }) => {
  const pid = String(playlist_id || '').replace(/^VL/, '').trim();
  const vid = String(video_id || '').trim();
  if (!pid || !vid) return { ok: false, error: 'Missing playlist_id or video_id' };
  try {
    const ytcfg = window.ytcfg;
    const apiKey = ytcfg && typeof ytcfg.get === 'function' ? ytcfg.get('INNERTUBE_API_KEY') : '';
    const ctx = ytcfg && typeof ytcfg.get === 'function' ? ytcfg.get('INNERTUBE_CONTEXT') : null;
    const cookieMatch = document.cookie.match(/(?:^|;\s*)(?:__Secure-3PAPISID|SAPISID)=([^;]+)/);
    if (!apiKey || !ctx || !cookieMatch || !window.crypto || !window.crypto.subtle) {
      return { ok: false, error: 'YouTube Music session context unavailable' };
    }
    const sapisid = decodeURIComponent(cookieMatch[1]);
    const ts = Math.floor(Date.now() / 1000);
    const origin = window.location.origin || 'https://music.youtube.com';
    const data = new TextEncoder().encode(`${ts} ${sapisid} ${origin}`);
    const digestBuf = await window.crypto.subtle.digest('SHA-1', data);
    const hashHex = Array.from(new Uint8Array(digestBuf)).map(b => b.toString(16).padStart(2, '0')).join('');
    const resp = await fetch(`/youtubei/v1/browse/edit_playlist?key=${encodeURIComponent(apiKey)}&prettyPrint=false`, {
      method: 'POST',
      credentials: 'include',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `SAPISIDHASH ${ts}_${hashHex}`,
        'X-Origin': origin,
        'X-Goog-AuthUser': String(ytcfg.get('SESSION_INDEX') || '0'),
      },
      body: JSON.stringify({
        context: ctx,
        playlistId: pid,
        actions: [{ action: 'ACTION_ADD_VIDEO', addedVideoId: vid, dedupeOption: 'DEDUPE_OPTION_CHECK' }],
      }),
    });
    const text = await resp.text();
    let parsed = {};
    try { parsed = JSON.parse(text); } catch (_) {}
    if (resp.ok && !parsed.error) {
      return { ok: true, status_code: resp.status, playlist_id: pid, video_id: vid };
    }
    return { ok: false, status_code: resp.status, error: (parsed.error && parsed.error.message) || `HTTP ${resp.status}` };
  } catch (err) {
    return { ok: false, error: String(err) };
  }
}
"""

_READ_PLAYLISTS_JS = r"""
async () => {
  const seen = new Set();
  const playlists = [];
  const addPl = (pid, title, subtitle = '', thumb = '') => {
    const cleanId = String(pid || '').replace(/^VL/, '').trim();
    const cleanTitle = String(title || '').trim();
    if (!cleanId || !cleanTitle || cleanTitle.length > 140 || seen.has(cleanId)) return;
    seen.add(cleanId);
    const removable = !(/^(LM|SE|WL|LL|RD|OLAK)/i.test(cleanId));
    playlists.push({
      playlist_id: cleanId,
      title: cleanTitle,
      subtitle: String(subtitle || '').trim(),
      thumbnail_url: String(thumb || '').trim(),
      removable,
      url: `https://music.youtube.com/playlist?list=${cleanId}`,
    });
  };

  // 1. Prefer in-tab authenticated Innertube browse (FEmusic_liked_playlists) — zero page navigation, keeps audio playing
  try {
    const ytcfg = window.ytcfg;
    const apiKey = ytcfg && typeof ytcfg.get === 'function' ? ytcfg.get('INNERTUBE_API_KEY') : '';
    const ctx = ytcfg && typeof ytcfg.get === 'function' ? ytcfg.get('INNERTUBE_CONTEXT') : null;
    const cookieMatch = document.cookie.match(/(?:^|;\s*)(?:__Secure-3PAPISID|SAPISID)=([^;]+)/);
    if (apiKey && ctx && cookieMatch && window.crypto && window.crypto.subtle) {
      const sapisid = decodeURIComponent(cookieMatch[1]);
      const ts = Math.floor(Date.now() / 1000);
      const origin = window.location.origin || 'https://music.youtube.com';
      const data = new TextEncoder().encode(`${ts} ${sapisid} ${origin}`);
      const digestBuf = await window.crypto.subtle.digest('SHA-1', data);
      const hashHex = Array.from(new Uint8Array(digestBuf)).map(b => b.toString(16).padStart(2, '0')).join('');
      const resp = await fetch(`/youtubei/v1/browse?key=${encodeURIComponent(apiKey)}&prettyPrint=false`, {
        method: 'POST',
        credentials: 'include',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `SAPISIDHASH ${ts}_${hashHex}`,
          'X-Origin': origin,
          'X-Goog-AuthUser': String(ytcfg.get('SESSION_INDEX') || '0'),
        },
        body: JSON.stringify({ context: ctx, browseId: 'FEmusic_liked_playlists' }),
      });
      if (resp.ok) {
        const json = await resp.json();
        const runsText = (obj) => {
          if (!obj) return '';
          if (obj.simpleText) return String(obj.simpleText);
          if (Array.isArray(obj.runs)) return obj.runs.map(r => r.text || '').join('');
          return '';
        };
        const walk = (node, depth = 0) => {
          if (!node || depth > 16) return;
          if (Array.isArray(node)) { node.forEach(x => walk(x, depth + 1)); return; }
          if (typeof node !== 'object') return;
          const twoRow = node.musicTwoRowItemRenderer;
          if (twoRow) {
            const title = runsText(twoRow.title);
            const sub = runsText(twoRow.subtitle);
            const bid = (twoRow.navigationEndpoint && twoRow.navigationEndpoint.browseEndpoint && twoRow.navigationEndpoint.browseEndpoint.browseId) || '';
            const pid = (twoRow.thumbnailOverlay && JSON.stringify(twoRow.thumbnailOverlay).match(/"playlistId"\s*:\s*"([^"]+)"/)?.[1]) || (bid.startsWith('VL') ? bid.slice(2) : '');
            const thumbs = twoRow.thumbnailRenderer?.musicThumbnailRenderer?.thumbnail?.thumbnails || [];
            const thumb = thumbs.length ? thumbs[thumbs.length - 1].url : '';
            if (pid && title) addPl(pid, title, sub, thumb);
          }
          for (const v of Object.values(node)) {
            if (v && typeof v === 'object') walk(v, depth + 1);
          }
        };
        walk(json);
      }
    }
  } catch (_) {}

  // 2. Supplement with any playlists visible in the DOM / sidebar
  const anchors = document.querySelectorAll('a[href*="list="], ytmusic-guide-entry-renderer a, ytmusic-two-row-item-renderer a');
  anchors.forEach((a) => {
    const href = a.getAttribute('href') || '';
    const m = href.match(/[?&]list=([A-Za-z0-9_-]+)/);
    if (!m) return;
    const container = a.closest('ytmusic-guide-entry-renderer, ytmusic-two-row-item-renderer, ytmusic-responsive-list-item-renderer') || a;
    const titleEl = container.querySelector('.title, yt-formatted-string.title') || a;
    const subEl = container.querySelector('.subtitle, yt-formatted-string.subtitle');
    const img = container.querySelector('img');
    addPl(m[1], titleEl.textContent || '', subEl ? (subEl.textContent || '') : '', img ? (img.src || '') : '');
  });
  return playlists.slice(0, 60);
}
"""

_DELETE_PLAYLIST_INNERTUBE_JS = r"""
async ({ playlist_id }) => {
  const pid = String(playlist_id || '').replace(/^VL/, '').trim();
  if (!pid) return { ok: false, method: 'innertube', error: 'Missing playlist_id' };
  try {
    const ytcfg = window.ytcfg;
    const apiKey = ytcfg && typeof ytcfg.get === 'function' ? ytcfg.get('INNERTUBE_API_KEY') : '';
    const ctx = ytcfg && typeof ytcfg.get === 'function' ? ytcfg.get('INNERTUBE_CONTEXT') : null;
    const cookieMatch = document.cookie.match(/(?:^|;\s*)(?:__Secure-3PAPISID|SAPISID)=([^;]+)/);
    if (!apiKey || !ctx || !cookieMatch || !window.crypto || !window.crypto.subtle) {
      return { ok: false, method: 'innertube', error: 'YouTube Music session context unavailable for direct Innertube delete' };
    }
    const sapisid = decodeURIComponent(cookieMatch[1]);
    const ts = Math.floor(Date.now() / 1000);
    const origin = window.location.origin || 'https://music.youtube.com';
    const data = new TextEncoder().encode(`${ts} ${sapisid} ${origin}`);
    const digestBuf = await window.crypto.subtle.digest('SHA-1', data);
    const hashHex = Array.from(new Uint8Array(digestBuf)).map(b => b.toString(16).padStart(2, '0')).join('');
    const headers = {
      'Content-Type': 'application/json',
      'Authorization': `SAPISIDHASH ${ts}_${hashHex}`,
      'X-Origin': origin,
      'X-Goog-AuthUser': String(ytcfg.get('SESSION_INDEX') || '0'),
    };
    const resp = await fetch(`/youtubei/v1/playlist/delete?key=${encodeURIComponent(apiKey)}&prettyPrint=false`, {
      method: 'POST',
      credentials: 'include',
      headers,
      body: JSON.stringify({ context: ctx, playlistId: pid }),
    });
    const text = await resp.text();
    let parsed = {};
    try { parsed = JSON.parse(text); } catch (_) {}
    if (resp.ok && !parsed.error) {
      return { ok: true, method: 'innertube_playlist_delete', status_code: resp.status };
    }
    // If playlist is saved (not owned), try removing from library via like/removelikeplaylist
    const resp2 = await fetch(`/youtubei/v1/like/removelike?key=${encodeURIComponent(apiKey)}&prettyPrint=false`, {
      method: 'POST',
      credentials: 'include',
      headers,
      body: JSON.stringify({ context: ctx, target: { playlistId: pid } }),
    });
    if (resp2.ok) {
      return { ok: true, method: 'innertube_remove_saved_playlist', status_code: resp2.status };
    }
    return {
      ok: false,
      method: 'innertube',
      status_code: resp.status,
      error: (parsed.error && parsed.error.message) || `HTTP ${resp.status}`,
    };
  } catch (err) {
    return { ok: false, method: 'innertube', error: String(err) };
  }
}
"""

_DELETE_PLAYLIST_DOM_JS = r"""
async () => {
  const sleep = (ms) => new Promise(r => setTimeout(r, ms));
  const menuBtn = document.querySelector(
    'ytmusic-responsive-header-renderer ytmusic-menu-renderer button, ' +
    'ytmusic-detail-header-renderer ytmusic-menu-renderer button, ' +
    'ytmusic-editable-playlist-detail-header-renderer ytmusic-menu-renderer button, ' +
    'button[aria-label*="Action menu" i], button[aria-label*="More actions" i]'
  );
  if (!menuBtn) return { ok: false, method: 'dom', error: 'Playlist action menu button not found' };
  menuBtn.click();
  await sleep(600);
  const items = Array.from(document.querySelectorAll(
    'ytmusic-menu-service-item-renderer, ytmusic-menu-navigation-item-renderer, tp-yt-paper-item'
  ));
  const delItem = items.find((el) => /delete\s+playlist|remove\s+playlist\s+from\s+library/i.test(el.textContent || ''));
  if (!delItem) return { ok: false, method: 'dom', error: 'Delete/Remove playlist menu option not found' };
  const label = (delItem.textContent || '').trim();
  delItem.click();
  await sleep(600);
  const confirmBtn = document.querySelector(
    'yt-confirm-dialog-renderer #confirm-button button, ' +
    'yt-confirm-dialog-renderer yt-button-renderer#confirm-button, ' +
    'tp-yt-paper-dialog button[aria-label*="Delete" i], ' +
    'tp-yt-paper-dialog #confirm-button'
  );
  if (confirmBtn) {
    confirmBtn.click();
    await sleep(500);
    return { ok: true, method: 'dom_confirm_dialog', action_label: label };
  }
  return { ok: true, method: 'dom_menu_action', action_label: label };
}
"""


def is_system_playlist_id(playlist_id: str) -> bool:
    """Return True if `playlist_id` is a built-in YouTube Music system playlist/mix that cannot be deleted."""
    pid = (playlist_id or "").strip().removeprefix("VL")
    if not pid:
        return True
    return bool(re.match(r"^(?:LM|SE|WL|LL|RD|OLAK)", pid, re.I))


def _format_mmss(seconds: int) -> str:
    sec = max(0, int(seconds or 0))
    m, s = divmod(sec, 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


class MusicController:
    """Unified controller for YouTube Music playback, search, song inference, and shared intranet queue."""

    def __init__(
        self,
        vault: MusicVault | None = None,
        *,
        inference_engine: SongInferenceEngine | None = None,
        ytmusic_search_fn: Callable[..., list[dict[str, Any]]] = search_ytmusic,
    ) -> None:
        self.vault = vault or MusicVault()
        self.inference = inference_engine or SongInferenceEngine(self.vault, ytmusic_search_fn=ytmusic_search_fn)
        self._ytmusic_search = ytmusic_search_fn
        self._state_lock = threading.RLock()
        self._auto_advance = True
        self._sync_to_ytmusic = True
        self._listeners: list[Callable[[dict[str, Any]], None]] = []
        self._cached_state: dict[str, Any] = {
            "connected": False,
            "transport": "none",
            "signed_in": False,
            "video_id": "",
            "playlist_id": "",
            "title": "",
            "artist": "",
            "album": "",
            "year": "",
            "thumbnail_url": "",
            "url": "",
            "is_playing": False,
            "current_seconds": 0,
            "duration_seconds": 0,
            "progress_text": "0:00 / 0:00",
            "volume_percent": 100,
            "muted": False,
            "playback_rate": 1.0,
            "playback_mode": "song",
            "av_toggle_available": False,
            "ytmusic_autoplay": None,
            "repeat_mode": "off",
            "shuffle": False,
            "like_status": "indifferent",
            "up_next": [],
            "up_next_source": "none",
            "inferred_from_clue": "",
            "requested_by": "",
            "updated_at": "",
        }
        self._preferred_bridge_session_id: str = ""

    # ── Event Subscribers (SSE Dashboard Broadcast) ──

    def add_listener(self, cb: Callable[[dict[str, Any]], None]) -> None:
        with self._state_lock:
            if cb not in self._listeners:
                self._listeners.append(cb)

    def remove_listener(self, cb: Callable[[dict[str, Any]], None]) -> None:
        with self._state_lock:
            if cb in self._listeners:
                self._listeners.remove(cb)

    def _emit_event(self, event_type: str, payload: dict[str, Any]) -> None:
        msg = {
            "type": event_type,
            "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
            "data": payload,
        }
        with self._state_lock:
            listeners = list(self._listeners)
        for cb in listeners:
            try:
                cb(msg)
            except Exception:
                pass

    def get_cached_state(self) -> dict[str, Any]:
        with self._state_lock:
            return dict(self._cached_state)

    def _update_cached_state(self, patch: dict[str, Any]) -> dict[str, Any]:
        with self._state_lock:
            self._cached_state.update(patch)
            cur_s = int(self._cached_state.get("current_seconds") or 0)
            dur_s = int(self._cached_state.get("duration_seconds") or 0)
            self._cached_state["progress_text"] = f"{_format_mmss(cur_s)} / {_format_mmss(dur_s)}"
            self._cached_state["updated_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
            snap = dict(self._cached_state)
        self._emit_event("state", snap)
        return snap

    # ── Live Browser Session Execution (TWiN's Bridge First -> Persistent Chrome CDP Fallback) ──

    def _find_open_ytmusic_bridge_tab(self, eff_browser: str) -> tuple[TwinBridgeClient, Any, dict[str, Any]] | None:
        """Scan active TWiN's Bridge sessions (preferred session & browser first) for an already-open YouTube Music tab."""
        from .twin_bridge_client import TwinBridgePage

        st = get_twin_bridge_status(mcp_id=SERVICE_ID, timeout=1.0)
        sessions = [
            s for s in (st.get("sessions") or [])
            if isinstance(s, dict) and not s.get("paused") and s.get("sse_connected", True) and s.get("session_id")
        ]
        if not sessions:
            return None

        pref_sid = self._preferred_bridge_session_id
        def _rank(s: dict[str, Any]) -> tuple[int, int]:
            sid = str(s.get("session_id") or "")
            br = str(s.get("browser") or "").lower()
            return (0 if (pref_sid and sid == pref_sid) else 1, 0 if br == eff_browser else 1)

        for s in sorted(sessions, key=_rank):
            sid = str(s.get("session_id") or "")
            client = TwinBridgeClient(
                mcp_id=SERVICE_ID,
                session_id=sid,
                browser_id=str(s.get("browser") or eff_browser),
                profile_directory=str(s.get("profile_directory") or ""),
            )
            try:
                tabs_res = client.dispatch("tabs.list", {}, timeout=1.5) or {}
            except Exception:
                continue
            for t in tabs_res.get("tabs") or []:
                if YTMUSIC_ORIGIN in str(t.get("url") or "").lower() and t.get("id"):
                    self._preferred_bridge_session_id = sid
                    page = TwinBridgePage(client, int(t["id"]), initial_url=str(t.get("url") or ""))
                    return client, page, s
        return None

    def _run_on_music_page(
        self,
        action_fn: Callable[[Any, str], Any],
        *,
        target_url: str = YTMUSIC_HOME_URL,
        status_text: str = "Connected · Live DJ",
        browser_id: str = "",
        activate: bool = False,
        wake_if_closed: bool = True,
        existing_only: bool = False,
    ) -> tuple[Any, str]:
        """Run `action_fn(page, transport)` against a live `music.youtube.com` tab."""
        eff_browser = (browser_id or load_preferred_browser(self.vault.config_dir) or "chrome").strip().lower()

        # 1. Prefer TWiN's Bridge MV3 Extension (zero CDP prompts, zero Chrome freeze)
        try:
            # First scan ALL active Bridge sessions for an already-open YouTube Music tab
            # (critical when multiple Chrome profiles are open simultaneously!)
            found = self._find_open_ytmusic_bridge_tab(eff_browser)
            if found is not None:
                _client, page, _sess = found
                if activate:
                    try:
                        page.bring_to_front()
                    except Exception:
                        pass
                try:
                    page.set_indicator(status_text, mode="active", service_name="Roshi Google Music")
                except Exception:
                    pass
                try:
                    result = action_fn(page, "twin_bridge")
                finally:
                    try:
                        page.set_indicator("Connected · Listening", mode="watching", service_name="Roshi Google Music")
                    except Exception:
                        pass
                return result, "twin_bridge"

            if existing_only:
                raise RuntimeError("No open YouTube Music tab found in browser.")

            sess = ensure_twin_bridge_session(
                target_url,
                browser_id=eff_browser,
                mcp_id=SERVICE_ID,
                wake_if_closed=wake_if_closed,
                raise_if_installed=True,
            )
            if sess is not None:
                self._preferred_bridge_session_id = str(sess.get("session_id") or "")
                client = TwinBridgeClient(
                    mcp_id=SERVICE_ID,
                    session_id=self._preferred_bridge_session_id,
                    browser_id=str(sess.get("browser") or eff_browser),
                    profile_directory=str(sess.get("profile_directory") or ""),
                )
                _ctx, page, _opened = client.open_context_and_page(
                    target_url,
                    match_prefixes=[YTMUSIC_ORIGIN],
                    activate=activate,
                    service_name="Roshi Google Music",
                    status_text=status_text,
                )
                try:
                    result = action_fn(page, "twin_bridge")
                finally:
                    try:
                        page.set_indicator("Connected · Listening", mode="watching", service_name="Roshi Google Music")
                    except Exception:
                        pass
                return result, "twin_bridge"
        except TwinBridgeInstalledButUnavailableError:
            raise
        except TwinBridgeUnavailableError:
            pass
        except RuntimeError:
            if existing_only:
                raise
        except Exception:
            if existing_only:
                raise

        if existing_only:
            raise RuntimeError("No live YouTube Music browser session connected.")

        # 2. Fallback: Persistent Live Chrome Profile CDP Bridge
        bridge = get_music_cdp_bridge()

        def _cdp_job(b: Any) -> Any:
            browser, _meta = b.get_cdp_browser(browser_id=eff_browser, target_url=target_url)
            contexts = browser.contexts
            ctx = contexts[0] if contexts else browser.new_context()
            page = None
            for p in ctx.pages:
                try:
                    if YTMUSIC_ORIGIN in (p.url or "").lower():
                        page = p
                        break
                except Exception:
                    continue
            if page is None:
                page = ctx.new_page()
                page.goto(target_url, wait_until="domcontentloaded", timeout=35_000)
            if activate:
                try:
                    page.bring_to_front()
                except Exception:
                    pass
            apply_agent_tab_indicator(page, status_text, mode="active")
            try:
                return action_fn(page, "live_cdp")
            finally:
                try:
                    apply_agent_tab_indicator(page, "Connected · Listening", mode="watching")
                except Exception:
                    pass

        res = bridge.execute(_cdp_job, timeout=90.0)
        return res, "live_cdp"

    def _try_get_live_cookies(self) -> list[dict[str, Any]]:
        """Best-effort cookie pull via TWiN's Bridge so Innertube search/playlists see personalized results."""
        try:
            st = get_twin_bridge_status(mcp_id=SERVICE_ID, timeout=0.5)
            if st.get("connected"):
                client = TwinBridgeClient(mcp_id=SERVICE_ID)
                return client.get_cookies(domains=["music.youtube.com", ".youtube.com"], timeout=1.5)
        except Exception:
            pass
        return []

    # ── Public High-Level Actions ──

    def connect(self, *, browser_id: str = "", activate: bool = True) -> dict[str, Any]:
        """Connect to or open the user's signed-in YouTube Music (`music.youtube.com`) tab."""
        try:
            def _inspect(page: Any, transport: str) -> dict[str, Any]:
                if YTMUSIC_ORIGIN not in (page.url or "").lower():
                    page.goto(YTMUSIC_HOME_URL, wait_until="domcontentloaded", timeout=35_000)
                    page.wait_for_timeout(1200)
                snap = page.evaluate(_READ_NOW_PLAYING_JS) or {}
                snap["transport"] = transport
                return snap

            snap, transport = self._run_on_music_page(
                _inspect,
                target_url=YTMUSIC_HOME_URL,
                status_text="Connecting to YouTube Music…",
                browser_id=browser_id,
                activate=activate,
                wake_if_closed=True,
            )
            merged = self._update_cached_state(snap)
            self.vault.log_activity(actor="host", action="connect", detail=f"Connected via {transport}", origin="local")
            return {
                "status": "connected" if merged.get("signed_in") else "needs_sign_in",
                "transport": transport,
                "signed_in": bool(merged.get("signed_in")),
                "now_playing": merged,
                "message": (
                    "Connected to YouTube Music!"
                    if merged.get("signed_in")
                    else "Opened YouTube Music — please sign in inside your browser tab if prompted."
                ),
            }
        except ConnectionError as exc:
            try:
                err_obj = json.loads(str(exc))
            except Exception:
                err_obj = {"code": "browser_unavailable", "message": str(exc)}
            return {"status": "needs_browser_setup", **err_obj}
        except Exception as exc:
            return {"status": "error", "error": str(exc)}

    def has_listeners(self) -> bool:
        with self._state_lock:
            return bool(self._listeners)

    def _reconcile_jukebox_with_now_playing(self, snap: dict[str, Any]) -> bool:
        """Align jukebox_queue 'playing' state with whatever video_id YouTube Music is actually playing."""
        cur_vid = str(snap.get("video_id") or "").strip()
        if not cur_vid:
            return False
        changed = False
        items = self.vault.queue_list()
        for q in items:
            if q.get("status") == "playing" and str(q.get("video_id") or "").strip() != cur_vid:
                self.vault.queue_mark_status(int(q["id"]), "played")
                changed = True
            elif q.get("status") == "queued" and str(q.get("video_id") or "").strip() == cur_vid:
                self.vault.queue_mark_status(int(q["id"]), "playing")
                changed = True
        if changed:
            self._emit_event("queue", {"items": self.vault.queue_list()})
        return changed

    def get_now_playing(self, *, live_refresh: bool = True) -> dict[str, Any]:
        """Return live Now Playing state (refreshing from YouTube Music tab when connected)."""
        if not live_refresh:
            return self.get_cached_state()
        try:
            def _read(page: Any, transport: str) -> dict[str, Any]:
                snap = page.evaluate(_READ_NOW_PLAYING_JS) or {}
                snap["transport"] = transport
                return snap

            snap, _transport = self._run_on_music_page(
                _read,
                target_url=YTMUSIC_HOME_URL,
                status_text="Syncing player state…",
                activate=False,
                wake_if_closed=False,
                existing_only=True,
            )
            # Enrich up_next via Innertube if live store/DOM didn't yield tracks
            if snap.get("video_id") and not snap.get("up_next"):
                cookies = self._try_get_live_cookies()
                snap["up_next"] = fetch_up_next(
                    snap["video_id"],
                    playlist_id=str(snap.get("playlist_id") or ""),
                    limit=20,
                    cookies=cookies,
                )
                if snap["up_next"]:
                    snap["up_next_source"] = "innertube_next"
            updated = self._update_cached_state(snap)
            self._reconcile_jukebox_with_now_playing(updated)
            return updated
        except Exception:
            return self.get_cached_state()

    def search_music(
        self,
        query: str,
        *,
        filter_type: str = "songs",
        limit: int = 10,
    ) -> dict[str, Any]:
        """Search YouTube Music directly via Innertube (plus local vault matches)."""
        q = (query or "").strip()
        if not q:
            return {"query": "", "filter": filter_type, "results": [], "vault_matches": []}
        cookies = self._try_get_live_cookies()
        results: list[dict[str, Any]] = []
        error = ""
        try:
            results = self._ytmusic_search(q, filter_type=filter_type, limit=limit, cookies=cookies)
        except Exception as exc:
            error = str(exc)
        vault_matches = self.vault.search_vault(q, limit=4)
        out: dict[str, Any] = {
            "query": q,
            "filter": filter_type,
            "count": len(results),
            "results": results,
            "vault_matches": vault_matches,
        }
        if error:
            out["warning"] = f"Live YouTube Music search returned an error: {error}"
        return out

    def infer_song(
        self,
        clue: str,
        *,
        limit: int = 5,
        use_local_llm: bool = True,
    ) -> dict[str, Any]:
        """Infer a song from partial lyrics, movie/TV/game scenes, era, vibe, or aliases."""
        cookies = self._try_get_live_cookies()
        return self.inference.infer(
            clue,
            limit=limit,
            cookies=cookies,
            use_local_llm=use_local_llm,
        )

    def play_track_by_id(
        self,
        video_id: str,
        *,
        title: str = "",
        artist: str = "",
        album: str = "",
        duration: str = "",
        duration_seconds: int = 0,
        thumbnail_url: str = "",
        playlist_id: str = "",
        shuffle: bool = False,
        requested_by: str = "host",
        client_origin: str = "local",
        inferred_from_clue: str = "",
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Play a specific YouTube Music `video_id` (and optional `playlist_id`) in the live browser."""
        vid = (video_id or "").strip()
        pid = (playlist_id or "").strip()
        if not vid and not pid:
            raise ValueError("Either video_id or playlist_id is required.")

        params: dict[str, str] = {}
        if vid:
            params["v"] = vid
        if pid:
            params["list"] = pid
        if shuffle:
            params["shuffle"] = "1"
        watch_url = f"{YTMUSIC_WATCH_URL}?{urllib.parse.urlencode(params)}" if vid else f"{YTMUSIC_PLAYLIST_URL}?list={urllib.parse.quote(pid)}"

        dur_sec = int(duration_seconds or parse_duration_seconds(duration))

        if dry_run:
            return {
                "status": "dry_run",
                "video_id": vid,
                "playlist_id": pid,
                "title": title,
                "artist": artist,
                "url": watch_url,
                "requested_by": requested_by,
                "inferred_from_clue": inferred_from_clue,
            }

        snap_out: dict[str, Any] = {}
        transport_used = "cached"
        browser_error = ""

        try:
            def _play_nav(page: Any, transport: str) -> dict[str, Any]:
                page.goto(watch_url, wait_until="domcontentloaded", timeout=35_000)
                page.wait_for_timeout(1600)
                # Ensure playback starts cleanly (unlock autoplay / click play if paused)
                page.evaluate(_CONTROL_PLAYBACK_JS, {"action": "play"})
                page.wait_for_timeout(500)
                snap = page.evaluate(_READ_NOW_PLAYING_JS) or {}
                snap["transport"] = transport
                return snap

            snap_out, transport_used = self._run_on_music_page(
                _play_nav,
                target_url=watch_url,
                status_text=f"Playing: {title or vid}",
                activate=False,
                wake_if_closed=True,
            )
        except Exception as exc:
            browser_error = str(exc)

        final_title = str(snap_out.get("title") or title or vid or pid)
        final_artist = str(snap_out.get("artist") or artist)
        final_album = str(snap_out.get("album") or album)
        final_thumb = str(snap_out.get("thumbnail_url") or thumbnail_url)
        final_dur_sec = int(snap_out.get("duration_seconds") or dur_sec)

        state_patch = {
            **snap_out,
            "video_id": str(snap_out.get("video_id") or vid),
            "title": final_title,
            "artist": final_artist,
            "album": final_album,
            "thumbnail_url": final_thumb,
            "url": watch_url,
            "duration_seconds": final_dur_sec,
            "is_playing": bool(snap_out.get("is_playing", not browser_error)),
            "inferred_from_clue": inferred_from_clue,
            "requested_by": requested_by,
            "transport": transport_used,
        }
        if not state_patch.get("up_next") and state_patch.get("video_id"):
            cookies = self._try_get_live_cookies()
            state_patch["up_next"] = fetch_up_next(
                state_patch["video_id"],
                playlist_id=str(state_patch.get("playlist_id") or pid),
                limit=20,
                cookies=cookies,
            )
            if state_patch["up_next"]:
                state_patch["up_next_source"] = "innertube_next"

        updated = self._update_cached_state(state_patch)
        self.vault.record_play(
            video_id=state_patch["video_id"] or pid,
            title=final_title,
            artist=final_artist,
            album=final_album,
            duration_text=duration or _format_mmss(final_dur_sec),
            duration_seconds=final_dur_sec,
            thumbnail_url=final_thumb,
            url=watch_url,
            source="inferred" if inferred_from_clue else "direct",
            requested_by=requested_by,
            inferred_from_clue=inferred_from_clue,
        )
        self.vault.log_activity(
            actor=requested_by,
            action="play",
            detail=f"{final_title} — {final_artist}".strip(" —") + (f" (inferred from: {inferred_from_clue})" if inferred_from_clue else ""),
            origin=client_origin,
        )
        self._emit_event("activity", {"actor": requested_by, "action": "play", "title": final_title, "artist": final_artist})

        res: dict[str, Any] = {
            "status": "playing" if not browser_error else "queued_browser_offline",
            "transport": transport_used,
            "now_playing": updated,
            "url": watch_url,
        }
        if browser_error:
            res["browser_warning"] = browser_error
        return res

    def play_song(
        self,
        *,
        query: str = "",
        video_id: str = "",
        playlist_id: str = "",
        infer: bool | None = None,
        queue_only: bool = False,
        play_next: bool = False,
        requested_by: str = "host",
        client_origin: str = "local",
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Smart search/infer + play (or queue) entry point used by MCP tools, CLI, and Dashboard."""
        if video_id or (playlist_id and not query):
            if queue_only and video_id:
                return self.add_to_queue(
                    video_id=video_id,
                    title=query or video_id,
                    requested_by=requested_by,
                    client_origin=client_origin,
                    play_next=play_next,
                )
            return self.play_track_by_id(
                video_id=video_id,
                playlist_id=playlist_id,
                requested_by=requested_by,
                client_origin=client_origin,
                dry_run=dry_run,
            )

        q = (query or "").strip()
        if not q:
            raise ValueError("Provide a song query, clue, video_id, or playlist_id.")

        should_infer = bool(infer) if infer is not None else looks_like_clue(q)
        chosen: dict[str, Any] | None = None
        inference_result: dict[str, Any] | None = None
        alternatives: list[dict[str, Any]] = []

        if should_infer:
            inference_result = self.infer_song(q, limit=5)
            chosen = inference_result.get("best_match")
            alternatives = list(inference_result.get("candidates") or [])[1:5]
        else:
            search_res = self.search_music(q, filter_type="songs", limit=6)
            hits = [r for r in (search_res.get("results") or []) if r.get("video_id")]
            if hits:
                chosen = hits[0]
                alternatives = hits[1:5]
            else:
                # Automatic fallback to inference engine if direct search found nothing!
                inference_result = self.infer_song(q, limit=5)
                chosen = inference_result.get("best_match")
                alternatives = list(inference_result.get("candidates") or [])[1:5]

        if not chosen or not chosen.get("video_id"):
            return {
                "status": "not_found",
                "query": q,
                "inferred": should_infer,
                "message": f"Could not find a playable YouTube Music track matching {q!r}.",
            }

        clue_label = q if inference_result is not None else ""
        if queue_only:
            q_res = self.add_to_queue(
                video_id=chosen["video_id"],
                title=chosen.get("title", ""),
                artist=chosen.get("artist", ""),
                album=chosen.get("album", ""),
                duration_text=chosen.get("duration", ""),
                duration_seconds=int(chosen.get("duration_seconds") or 0),
                thumbnail_url=chosen.get("thumbnail_url", ""),
                url=chosen.get("url", ""),
                requested_by=requested_by,
                client_origin=client_origin,
                inferred_from_clue=clue_label,
                play_next=play_next,
            )
            return {
                **q_res,
                "inferred": inference_result is not None,
                "confidence": chosen.get("confidence"),
                "reasoning": chosen.get("reasoning", ""),
                "alternatives": alternatives,
            }

        play_res = self.play_track_by_id(
            video_id=chosen["video_id"],
            title=chosen.get("title", ""),
            artist=chosen.get("artist", ""),
            album=chosen.get("album", ""),
            duration=chosen.get("duration", ""),
            duration_seconds=int(chosen.get("duration_seconds") or 0),
            thumbnail_url=chosen.get("thumbnail_url", ""),
            requested_by=requested_by,
            client_origin=client_origin,
            inferred_from_clue=clue_label,
            dry_run=dry_run,
        )
        play_res["inferred"] = inference_result is not None
        if inference_result is not None:
            play_res["confidence"] = chosen.get("confidence")
            play_res["reasoning"] = chosen.get("reasoning", "")
            play_res["inference_trace"] = inference_result.get("inference_trace", [])
        play_res["alternatives"] = alternatives
        return play_res

    def control_playback(
        self,
        action: str,
        *,
        position_seconds: int | None = None,
        delta_seconds: int | None = None,
        volume_percent: int | None = None,
        repeat_mode: str | None = None,
        playback_rate: float | None = None,
        playback_mode: str | None = None,
        autoplay: bool | None = None,
        video_id: str = "",
        actor: str = "host",
        client_origin: str = "local",
    ) -> dict[str, Any]:
        """Execute a live transport/volume/like/shuffle/repeat/speed/AV/autoplay/radio control on YouTube Music."""
        act = (action or "").strip().lower()
        if act not in VALID_PLAYBACK_ACTIONS:
            raise ValueError(f"Unsupported playback action {action!r}. Valid: {', '.join(VALID_PLAYBACK_ACTIONS)}")

        if act == "start_radio":
            return self.start_radio(video_id=video_id, requested_by=actor, client_origin=client_origin)

        # When clicking 'next' and the shared intranet jukebox queue has a waiting track, play it!
        if act == "next":
            next_queued = self.vault.queue_pop_next()
            if next_queued:
                res = self.play_track_by_id(
                    video_id=next_queued["video_id"],
                    title=next_queued["title"],
                    artist=next_queued["artist"],
                    album=next_queued["album"],
                    duration=next_queued["duration_text"],
                    duration_seconds=int(next_queued["duration_seconds"] or 0),
                    thumbnail_url=next_queued["thumbnail_url"],
                    requested_by=next_queued["requested_by"],
                    client_origin=next_queued["client_origin"],
                    inferred_from_clue=next_queued["inferred_from_clue"],
                )
                self._emit_event("queue", {"items": self.vault.queue_list()})
                res["from_jukebox_queue"] = True
                return res

        try:
            def _do_control(page: Any, transport: str) -> dict[str, Any]:
                ctrl_res = page.evaluate(
                    _CONTROL_PLAYBACK_JS,
                    {
                        "action": act,
                        "position_seconds": position_seconds,
                        "delta_seconds": delta_seconds,
                        "volume_percent": volume_percent,
                        "repeat_mode": repeat_mode,
                        "playback_rate": playback_rate,
                        "playback_mode": playback_mode,
                        "autoplay": autoplay,
                    },
                ) or {}
                wait_ms = 550 if act in ("like", "dislike", "unlike", "repeat", "shuffle", "playback_mode", "autoplay", "next", "previous") else 300
                page.wait_for_timeout(wait_ms)
                snap = page.evaluate(_READ_NOW_PLAYING_JS) or {}
                snap["transport"] = transport
                return {"control": ctrl_res, "now_playing": snap}

            res, transport = self._run_on_music_page(
                _do_control,
                target_url=YTMUSIC_HOME_URL,
                status_text=f"Action: {act}",
                activate=False,
                wake_if_closed=False,
                existing_only=True,
            )
            updated = self._update_cached_state(res["now_playing"])
            self._reconcile_jukebox_with_now_playing(updated)
            self.vault.log_activity(actor=actor, action=act, detail=f"via {transport}", origin=client_origin)
            return {
                "status": "ok",
                "action": act,
                "applied": bool((res.get("control") or {}).get("applied", True)),
                "note": str((res.get("control") or {}).get("note") or ""),
                "transport": transport,
                "now_playing": updated,
            }
        except Exception as exc:
            # Update local cached intent cleanly if browser tab isn't currently attached
            patch: dict[str, Any] = {}
            if act == "pause":
                patch["is_playing"] = False
            elif act == "play":
                patch["is_playing"] = True
            elif act == "toggle":
                patch["is_playing"] = not bool(self._cached_state.get("is_playing"))
            elif act == "volume" and volume_percent is not None:
                patch["volume_percent"] = max(0, min(100, int(volume_percent)))
                patch["muted"] = False
            elif act == "mute":
                patch["muted"] = True
            elif act == "unmute":
                patch["muted"] = False
            elif act == "seek" and position_seconds is not None:
                patch["current_seconds"] = max(0, int(position_seconds))
            elif act == "playback_rate" and playback_rate is not None:
                patch["playback_rate"] = float(playback_rate)
            updated = self._update_cached_state(patch) if patch else self.get_cached_state()
            return {
                "status": "browser_not_connected",
                "action": act,
                "applied": False,
                "error": str(exc),
                "now_playing": updated,
            }

    def start_radio(
        self,
        *,
        video_id: str = "",
        requested_by: str = "host",
        client_origin: str = "local",
    ) -> dict[str, Any]:
        """Start YouTube Music's official song radio mix (`RDAMVM<video_id>`) from the current or specified track."""
        cur = self.get_cached_state()
        vid = (video_id or str(cur.get("video_id") or "")).strip()
        if not vid:
            return {"status": "missing_video_id", "error": "No track currently playing or video_id specified."}
        radio_pid = f"RDAMVM{vid}"
        res = self.play_track_by_id(
            video_id=vid,
            playlist_id=radio_pid,
            title=str(cur.get("title") or vid),
            artist=str(cur.get("artist") or ""),
            thumbnail_url=str(cur.get("thumbnail_url") or ""),
            requested_by=requested_by,
            client_origin=client_origin,
        )
        res["radio_playlist_id"] = radio_pid
        return res

    def get_lyrics(self, video_id: str = "") -> dict[str, Any]:
        """Fetch official YouTube Music lyrics for the active or specified `video_id`."""
        vid = (video_id or str(self._cached_state.get("video_id") or "")).strip()
        if not vid:
            snap = self.get_now_playing(live_refresh=True)
            vid = str(snap.get("video_id") or "").strip()
        cookies = self._try_get_live_cookies()
        return fetch_track_lyrics(vid, cookies=cookies)

    def get_related(self, video_id: str = "", *, limit: int = 12) -> dict[str, Any]:
        """Fetch YouTube Music 'Related' tracks & playlists for the active or specified `video_id`."""
        vid = (video_id or str(self._cached_state.get("video_id") or "")).strip()
        if not vid:
            snap = self.get_now_playing(live_refresh=True)
            vid = str(snap.get("video_id") or "").strip()
        cookies = self._try_get_live_cookies()
        return fetch_related_tracks(vid, limit=limit, cookies=cookies)

    def add_track_to_playlist(
        self,
        playlist_id: str,
        video_id: str = "",
        *,
        actor: str = "host",
        client_origin: str = "local",
    ) -> dict[str, Any]:
        """Save the active or specified `video_id` into one of the user's YouTube Music playlists (zero interruption)."""
        pid = (playlist_id or "").strip().removeprefix("VL")
        vid = (video_id or str(self._cached_state.get("video_id") or "")).strip()
        if not pid or not vid:
            return {"status": "error", "error": "Both playlist_id and video_id (or an active playing track) are required."}
        try:
            def _add(page: Any, transport: str) -> dict[str, Any]:
                res = page.evaluate(_ADD_TO_PLAYLIST_INNERTUBE_JS, {"playlist_id": pid, "video_id": vid}) or {}
                return {**res, "transport": transport}

            res, transport = self._run_on_music_page(
                _add,
                target_url=YTMUSIC_HOME_URL,
                status_text="Saving track to playlist…",
                activate=False,
                wake_if_closed=False,
                existing_only=True,
            )
            if res.get("ok"):
                self.vault.log_activity(actor=actor, action="save_to_playlist", detail=f"{vid} -> {pid}", origin=client_origin)
                return {"status": "saved", "playlist_id": pid, "video_id": vid, "transport": transport}
            return {"status": "failed", "playlist_id": pid, "video_id": vid, "error": res.get("error") or "Failed to save track to playlist."}
        except Exception as exc:
            return {"status": "error", "playlist_id": pid, "video_id": vid, "error": str(exc)}

    def list_playlists(self) -> dict[str, Any]:
        """Fetch the user's YouTube Music library playlists from the live browser tab."""
        try:
            def _read_pl(page: Any, transport: str) -> list[dict[str, Any]]:
                items = page.evaluate(_READ_PLAYLISTS_JS) or []
                return items if isinstance(items, list) else []

            items, transport = self._run_on_music_page(
                _read_pl,
                target_url=f"{YTMUSIC_ORIGIN}/library/playlists",
                status_text="Reading library playlists…",
                activate=False,
                wake_if_closed=False,
            )
            return {"status": "ok", "transport": transport, "count": len(items), "playlists": items}
        except Exception as exc:
            return {"status": "browser_not_connected", "count": 0, "playlists": [], "error": str(exc)}

    def play_playlist(
        self,
        playlist_id_or_name: str,
        *,
        shuffle: bool = False,
        requested_by: str = "host",
        client_origin: str = "local",
    ) -> dict[str, Any]:
        """Play a playlist by exact `playlist_id` (e.g. `PL...` / `LM`) or search by name."""
        raw = (playlist_id_or_name or "").strip()
        if not raw:
            raise ValueError("playlist_id_or_name is required.")

        # Direct playlist ID pattern (PL..., OLAK..., RDCLAK..., LM, etc.)
        if re.match(r"^(?:PL|OLAK|RDCLAK|VL|LM)[A-Za-z0-9_-]*$", raw):
            pid = raw[2:] if raw.startswith("VL") else raw
            return self.play_track_by_id(
                video_id="",
                playlist_id=pid,
                title=f"Playlist {pid}",
                shuffle=shuffle,
                requested_by=requested_by,
                client_origin=client_origin,
            )

        # Search user's library playlists first, then public YouTube Music playlists
        lib = self.list_playlists()
        for pl in lib.get("playlists") or []:
            if raw.lower() in str(pl.get("title") or "").lower():
                return self.play_track_by_id(
                    video_id="",
                    playlist_id=pl["playlist_id"],
                    title=pl["title"],
                    thumbnail_url=pl.get("thumbnail_url", ""),
                    shuffle=shuffle,
                    requested_by=requested_by,
                    client_origin=client_origin,
                )

        pub = self.search_music(raw, filter_type="playlists", limit=5)
        for item in pub.get("results") or []:
            pid = item.get("playlist_id") or (item.get("browse_id") or "").removeprefix("VL")
            if pid:
                return self.play_track_by_id(
                    video_id=item.get("video_id", ""),
                    playlist_id=pid,
                    title=item.get("title", raw),
                    artist=item.get("artist", ""),
                    thumbnail_url=item.get("thumbnail_url", ""),
                    shuffle=shuffle,
                    requested_by=requested_by,
                    client_origin=client_origin,
                )

        return {"status": "not_found", "query": raw, "message": f"No playlist found matching {raw!r}."}

    def delete_playlist(
        self,
        playlist_id_or_name: str,
        *,
        dry_run: bool = True,
        confirm: bool = False,
        actor: str = "host",
        client_origin: str = "local",
    ) -> dict[str, Any]:
        """Remove a user playlist from YouTube Music (dry-run preview first; requires `dry_run=False, confirm=True`)."""
        raw = (playlist_id_or_name or "").strip()
        if not raw:
            raise ValueError("playlist_id_or_name is required.")

        resolved_id = ""
        resolved_title = ""
        if re.match(r"^(?:PL|OLAK|RDCLAK|RD|VL|LM|SE|WL|LL)[A-Za-z0-9_-]*$", raw):
            resolved_id = raw[2:] if raw.startswith("VL") else raw
            lib = self.list_playlists()
            for pl in lib.get("playlists") or []:
                if str(pl.get("playlist_id") or "") == resolved_id:
                    resolved_title = str(pl.get("title") or "")
                    break
        else:
            lib = self.list_playlists()
            matches = [
                pl
                for pl in (lib.get("playlists") or [])
                if raw.lower() in str(pl.get("title") or "").lower()
            ]
            exact = [pl for pl in matches if str(pl.get("title") or "").strip().lower() == raw.lower()]
            if len(exact) == 1:
                matches = exact
            if not matches:
                return {
                    "status": "not_found",
                    "query": raw,
                    "message": f"No library playlist found matching {raw!r}.",
                }
            if len(matches) > 1:
                return {
                    "status": "ambiguous",
                    "query": raw,
                    "matches": matches[:10],
                    "message": (
                        f"Multiple library playlists matched {raw!r}. Pass the exact `playlist_id` to remove one."
                    ),
                }
            resolved_id = str(matches[0].get("playlist_id") or "")
            resolved_title = str(matches[0].get("title") or "")

        if is_system_playlist_id(resolved_id):
            return {
                "status": "protected",
                "playlist_id": resolved_id,
                "title": resolved_title or resolved_id,
                "error": f"System or auto-generated playlist ({resolved_id}) cannot be deleted.",
            }

        playlist_url = f"{YTMUSIC_PLAYLIST_URL}?list={urllib.parse.quote(resolved_id)}"
        if dry_run or not confirm:
            return {
                "status": "dry_run",
                "playlist_id": resolved_id,
                "title": resolved_title or resolved_id,
                "url": playlist_url,
                "requires_confirmation": True,
                "message": (
                    f"Preview only: ready to permanently remove playlist '{resolved_title or resolved_id}' "
                    f"({resolved_id}) from YouTube Music. Re-call with dry_run=False and confirm=True to proceed."
                ),
            }

        try:
            def _do_delete(page: Any, transport: str) -> dict[str, Any]:
                # Primary fast path: in-tab authenticated Innertube delete (zero playback interruption)
                res = page.evaluate(_DELETE_PLAYLIST_INNERTUBE_JS, {"playlist_id": resolved_id}) or {}
                if res.get("ok"):
                    return {**res, "transport": transport}
                # Fallback: navigate to playlist page and click Delete Playlist in the action menu
                page.goto(playlist_url, wait_until="domcontentloaded", timeout=35_000)
                page.wait_for_timeout(1500)
                dom_res = page.evaluate(_DELETE_PLAYLIST_DOM_JS) or {}
                return {**dom_res, "innertube_attempt": res, "transport": transport}

            result, transport = self._run_on_music_page(
                _do_delete,
                target_url=YTMUSIC_HOME_URL,
                status_text=f"Removing playlist: {resolved_title or resolved_id}",
                activate=False,
                wake_if_closed=True,
            )
            if result.get("ok"):
                self.vault.log_activity(
                    actor=actor,
                    action="delete_playlist",
                    detail=f"{resolved_title or resolved_id} ({resolved_id})",
                    origin=client_origin,
                )
                self._emit_event("playlists", {"deleted": resolved_id, "title": resolved_title})
                return {
                    "status": "deleted",
                    "playlist_id": resolved_id,
                    "title": resolved_title or resolved_id,
                    "method": result.get("method", "innertube"),
                    "transport": transport,
                }
            return {
                "status": "failed",
                "playlist_id": resolved_id,
                "title": resolved_title or resolved_id,
                "transport": transport,
                "error": result.get("error") or "YouTube Music did not confirm playlist removal.",
                "details": result,
            }
        except Exception as exc:
            return {
                "status": "error",
                "playlist_id": resolved_id,
                "title": resolved_title or resolved_id,
                "error": str(exc),
            }

    # ── Shared Intranet Jukebox Queue Management & Live YouTube Music Queue Sync ──

    def _compute_queue_sync_summary(self, jukebox_items: list[dict[str, Any]], up_next_items: list[dict[str, Any]]) -> dict[str, Any]:
        queued_vids = [str(q.get("video_id") or "").strip() for q in jukebox_items if q.get("status") == "queued" and q.get("video_id")]
        yt_vids = {str(t.get("video_id") or "").strip() for t in up_next_items if t.get("video_id")}
        synced_vids = [v for v in queued_vids if v in yt_vids]
        missing_vids = [v for v in queued_vids if v not in yt_vids]
        source = str(self._cached_state.get("up_next_source") or "none")
        connected = bool(self._cached_state.get("connected"))
        in_sync = bool(connected and source in ("ytmusic_live_store", "ytmusic_dom") and not missing_vids)
        return {
            "connected": connected,
            "sync_to_ytmusic": self._sync_to_ytmusic,
            "up_next_source": source,
            "in_sync": in_sync,
            "jukebox_queued_count": len(queued_vids),
            "jukebox_in_ytmusic_count": len(synced_vids),
            "jukebox_pending_push_count": len(missing_vids),
            "ytmusic_queue_count": len(up_next_items),
        }

    def push_track_to_ytmusic_queue(self, video_id: str, *, play_next: bool = False) -> dict[str, Any]:
        """Best-effort push of a `video_id` directly into the live YouTube Music browser queue."""
        vid = (video_id or "").strip()
        if not vid:
            return {"synced": False, "method": "none", "error": "Missing video_id"}
        try:
            def _push(page: Any, transport: str) -> dict[str, Any]:
                res = page.evaluate(_ADD_TO_YTMUSIC_QUEUE_JS, {"video_id": vid, "play_next": bool(play_next)}) or {}
                snap = page.evaluate(_READ_NOW_PLAYING_JS) or {}
                snap["transport"] = transport
                return {"push": res, "now_playing": snap, "transport": transport}

            out, transport = self._run_on_music_page(
                _push,
                target_url=YTMUSIC_HOME_URL,
                status_text="Syncing track to YouTube Music queue…",
                activate=False,
                wake_if_closed=False,
                existing_only=True,
            )
            push_res = out.get("push") or {}
            snap = out.get("now_playing") or {}
            if snap:
                self._update_cached_state(snap)
            return {
                "synced": bool(push_res.get("ok")),
                "verified_in_queue": bool(push_res.get("verified_in_queue")),
                "method": str(push_res.get("method") or "none"),
                "transport": transport,
                "error": str(push_res.get("error") or ""),
            }
        except Exception as exc:
            return {"synced": False, "verified_in_queue": False, "method": "offline", "error": str(exc)}

    def add_to_queue(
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
        sync_to_ytmusic: bool | None = None,
    ) -> dict[str, Any]:
        """Add a track to the Shared Jukebox Queue and (when connected) push it into YouTube Music's live queue."""
        item = self.vault.queue_add(
            video_id=video_id,
            title=title,
            artist=artist,
            album=album,
            duration_text=duration_text,
            duration_seconds=duration_seconds,
            thumbnail_url=thumbnail_url,
            url=url,
            requested_by=requested_by,
            client_origin=client_origin,
            inferred_from_clue=inferred_from_clue,
            play_next=play_next,
        )
        should_sync = self._sync_to_ytmusic if sync_to_ytmusic is None else bool(sync_to_ytmusic)
        sync_res = (
            self.push_track_to_ytmusic_queue(item["video_id"], play_next=play_next)
            if should_sync
            else {"synced": False, "verified_in_queue": False, "method": "disabled"}
        )
        detail = f"{item['title']} — {item['artist']}".strip(" —")
        if sync_res.get("synced"):
            detail += " [synced to YT Music]"
        self.vault.log_activity(actor=requested_by, action="queue", detail=detail, origin=client_origin)
        self._emit_event("queue", {"items": self.vault.queue_list(), "ytmusic_synced": bool(sync_res.get("synced"))})
        return {
            "status": "queued",
            "queue_item": item,
            "ytmusic_synced": bool(sync_res.get("synced")),
            "ytmusic_verified": bool(sync_res.get("verified_in_queue")),
            "ytmusic_sync_method": sync_res.get("method", "none"),
            "ytmusic_sync_error": sync_res.get("error", ""),
        }

    def sync_queue(self, *, direction: str = "both") -> dict[str, Any]:
        """Sync the Shared Jukebox Queue with YouTube Music's live browser queue (`pull`, `push`, or `both`)."""
        mode = (direction or "both").strip().lower()
        if mode not in ("pull", "push", "both"):
            mode = "both"

        snap = self.get_now_playing(live_refresh=True)
        pushed_ids: list[str] = []
        failed_ids: list[str] = []

        if mode in ("push", "both") and snap.get("connected"):
            yt_vids = {str(t.get("video_id") or "").strip() for t in (snap.get("up_next") or []) if t.get("video_id")}
            if snap.get("video_id"):
                yt_vids.add(str(snap["video_id"]).strip())
            queued = [q for q in self.vault.queue_list() if q.get("status") == "queued"]
            for q in queued:
                vid = str(q.get("video_id") or "").strip()
                if not vid or vid in yt_vids:
                    continue
                res = self.push_track_to_ytmusic_queue(vid, play_next=False)
                if res.get("synced"):
                    pushed_ids.append(vid)
                    yt_vids.add(vid)
                else:
                    failed_ids.append(vid)
            if pushed_ids:
                snap = self.get_now_playing(live_refresh=True)

        jukebox = self.vault.queue_list()
        up_next = list(snap.get("up_next") or [])
        summary = self._compute_queue_sync_summary(jukebox, up_next)
        self._emit_event("queue", {"items": jukebox, "sync": summary})
        return {
            "status": "synced" if snap.get("connected") else "browser_not_connected",
            "direction": mode,
            "pushed_count": len(pushed_ids),
            "pushed_video_ids": pushed_ids,
            "failed_video_ids": failed_ids,
            "sync": summary,
            "auto_advance": self._auto_advance,
            "jukebox_queue": jukebox,
            "ytmusic_up_next": up_next,
            "now_playing": snap,
        }

    def play_up_next_item(
        self,
        *,
        video_id: str = "",
        queue_index: int = -1,
        title: str = "",
        artist: str = "",
        thumbnail_url: str = "",
        requested_by: str = "host",
        client_origin: str = "local",
    ) -> dict[str, Any]:
        """Jump to a track in YouTube Music's live Up Next queue without wiping the queue when possible."""
        vid = (video_id or "").strip()
        idx = int(queue_index) if queue_index is not None else -1
        if idx >= 0 or vid:
            try:
                def _jump(page: Any, transport: str) -> dict[str, Any]:
                    jump_res = page.evaluate(_PLAY_QUEUE_INDEX_JS, {"video_id": vid, "queue_index": idx}) or {}
                    if not jump_res.get("ok"):
                        return {"jumped": False, "jump": jump_res}
                    page.wait_for_timeout(600)
                    snap = page.evaluate(_READ_NOW_PLAYING_JS) or {}
                    snap["transport"] = transport
                    return {"jumped": True, "jump": jump_res, "now_playing": snap, "transport": transport}

                out, transport = self._run_on_music_page(
                    _jump,
                    target_url=YTMUSIC_HOME_URL,
                    status_text=f"Jumping to queue track: {title or vid}",
                    activate=False,
                    wake_if_closed=False,
                    existing_only=True,
                )
                if out.get("jumped") and out.get("now_playing"):
                    updated = self._update_cached_state(out["now_playing"])
                    self._reconcile_jukebox_with_now_playing(updated)
                    self.vault.log_activity(
                        actor=requested_by,
                        action="play",
                        detail=f"{updated.get('title') or title} — {updated.get('artist') or artist}".strip(" —"),
                        origin=client_origin,
                    )
                    self._emit_event("queue", {"items": self.vault.queue_list()})
                    return {
                        "status": "playing",
                        "transport": transport,
                        "method": (out.get("jump") or {}).get("method", "queue_jump"),
                        "now_playing": updated,
                    }
            except Exception:
                pass

        # Fallback: play_track_by_id while preserving active playlist_id if present
        active_pid = str(self._cached_state.get("playlist_id") or "")
        return self.play_track_by_id(
            video_id=vid,
            playlist_id=active_pid,
            title=title,
            artist=artist,
            thumbnail_url=thumbnail_url,
            requested_by=requested_by,
            client_origin=client_origin,
        )

    def get_queue(self, *, live_refresh: bool = False) -> dict[str, Any]:
        if live_refresh:
            self.get_now_playing(live_refresh=True)
        jukebox = self.vault.queue_list()
        up_next = list(self._cached_state.get("up_next") or [])
        return {
            "auto_advance": self._auto_advance,
            "sync_to_ytmusic": self._sync_to_ytmusic,
            "sync": self._compute_queue_sync_summary(jukebox, up_next),
            "jukebox_queue": jukebox,
            "ytmusic_up_next": up_next,
        }

    def set_auto_advance(self, enabled: bool) -> dict[str, Any]:
        self._auto_advance = bool(enabled)
        self._emit_event("queue", {"auto_advance": self._auto_advance, "items": self.vault.queue_list()})
        return {"auto_advance": self._auto_advance}

    def play_queue_item(self, item_id: int, *, actor: str = "host", client_origin: str = "local") -> dict[str, Any]:
        item = self.vault.queue_get(item_id)
        if not item:
            return {"status": "not_found", "error": f"Queue item #{item_id} not found."}
        self.vault.queue_mark_status(item_id, "playing")
        res = self.play_track_by_id(
            video_id=item["video_id"],
            title=item["title"],
            artist=item["artist"],
            album=item["album"],
            duration=item["duration_text"],
            duration_seconds=int(item["duration_seconds"] or 0),
            thumbnail_url=item["thumbnail_url"],
            requested_by=item["requested_by"] or actor,
            client_origin=item["client_origin"] or client_origin,
            inferred_from_clue=item["inferred_from_clue"],
        )
        self._emit_event("queue", {"items": self.vault.queue_list()})
        return res

    def check_auto_advance_once(self) -> dict[str, Any] | None:
        """Keep live YouTube Music state synced for listeners and auto-advance Jukebox Queue when a track ends."""
        queued = [q for q in self.vault.queue_list() if q.get("status") == "queued"]
        if not queued and not self.has_listeners():
            return None
        snap = self.get_now_playing(live_refresh=True)
        if not snap.get("connected"):
            return None
        if not self._auto_advance or not queued:
            return None
        dur = int(snap.get("duration_seconds") or 0)
        cur = int(snap.get("current_seconds") or 0)
        if snap.get("ended") or (dur >= 15 and cur >= dur - 2 and not snap.get("is_playing")):
            nxt = self.vault.queue_pop_next()
            if nxt:
                res = self.play_track_by_id(
                    video_id=nxt["video_id"],
                    title=nxt["title"],
                    artist=nxt["artist"],
                    album=nxt["album"],
                    duration=nxt["duration_text"],
                    duration_seconds=int(nxt["duration_seconds"] or 0),
                    thumbnail_url=nxt["thumbnail_url"],
                    requested_by=nxt["requested_by"],
                    client_origin=nxt["client_origin"],
                    inferred_from_clue=nxt["inferred_from_clue"],
                )
                self._emit_event("queue", {"items": self.vault.queue_list()})
                return res
        return None

    def get_doctor_report(self) -> dict[str, Any]:
        tb = get_twin_bridge_status(mcp_id=SERVICE_ID, timeout=0.6)
        browsers = discover_system_browsers(self.vault.config_dir)
        return {
            "service_id": SERVICE_ID,
            "twin_bridge": {
                "server_manager_online": bool(tb.get("server_manager_online")),
                "extension_installed": bool(tb.get("extension_installed")),
                "connected": bool(tb.get("connected")),
                "active_sessions": int(tb.get("active_session_count") or 0),
            },
            "browsers": browsers,
            "vault": self.vault.get_stats(),
            "now_playing": self.get_cached_state(),
        }
