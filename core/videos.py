from __future__ import annotations

import json
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

USER_AGENT = "PrivateBrowser/0.1 (+local-first; privacy)"
DEFAULT_TIMEOUT = 10.0
SEPIASEARCH_BASE = "https://sepiasearch.org"


def _get_json(url: str, timeout: float = DEFAULT_TIMEOUT) -> Any:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json, */*;q=0.8",
        },
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    return json.loads(raw.decode("utf-8", errors="replace"))


def _norm_text(v: Any) -> str:
    return str(v or "").strip()


def _peer_ref(item: Dict[str, Any]) -> Dict[str, str]:
    # SepiaSearch returns full video URL and uuid; instance can be derived from URL/account.host.
    url = _norm_text(item.get("url") or item.get("embedUrl"))
    host = ""
    try:
        host = urllib.parse.urlsplit(url).netloc.lower()
    except Exception:
        host = ""
    if not host:
        acc = item.get("account") or {}
        host = _norm_text(acc.get("host")).lower()
    vid = _norm_text(item.get("uuid") or item.get("shortUUID") or item.get("id"))
    return {"provider": "peertube", "instance": host, "id": vid}


def _thumb(item: Dict[str, Any]) -> str:
    for k in ("thumbnailUrl", "previewUrl"):
        v = _norm_text(item.get(k))
        if v.startswith("https://") or v.startswith("http://"):
            return v
    thumbs = item.get("thumbnails") or []
    if isinstance(thumbs, list):
        for t in thumbs:
            if isinstance(t, dict):
                v = _norm_text(t.get("fileUrl") or t.get("url"))
                if v.startswith("https://") or v.startswith("http://"):
                    return v
    return ""


def search_videos(query: str, page: int = 1, limit: int = 12, provider: str = "peertube") -> Dict[str, Any]:
    query = _norm_text(query)
    page = max(1, int(page or 1))
    limit = max(1, min(30, int(limit or 12)))
    if not query:
        return {"version": 1, "ok": True, "items": [], "page": page, "note": "Requête vide."}
    if provider not in ("peertube", "all", ""):
        return {"version": 1, "ok": True, "items": [], "page": page, "note": f"Fournisseur non branché: {provider}"}

    start = (page - 1) * limit
    url = SEPIASEARCH_BASE + "/api/v1/search/videos?" + urllib.parse.urlencode({
        "search": query,
        "start": str(start),
        "count": str(limit),
        # keep defaults; nsfw excluded by default by API unless requested
    })
    data = _get_json(url)
    items = []
    for it in (data.get("data") or []):
        if not isinstance(it, dict):
            continue
        ref = _peer_ref(it)
        if not ref.get("id") or not ref.get("instance"):
            continue
        acc = it.get("account") or {}
        chan = _norm_text(acc.get("displayName") or acc.get("name"))
        host = _norm_text(acc.get("host"))
        if chan and host:
            chan = f"{chan} ({host})"
        items.append({
            "ref": ref,
            "title": _norm_text(it.get("name")),
            "channel": chan,
            "thumbnail": _thumb(it),
            "durationSec": int(it.get("duration") or 0),
            "publishedAt": _norm_text(it.get("publishedAt") or it.get("createdAt")),
            "views": it.get("views"),
            "licence": _norm_text(((it.get("licence") or {}) if isinstance(it.get("licence"), dict) else {}).get("label")),
            "isShort": False,
            "provider": "peertube",
            "url": _norm_text(it.get("url")),
            "embedUrl": _norm_text(it.get("embedUrl")),
        })
    return {
        "version": 1,
        "ok": True,
        "items": items,
        "page": page,
        "total": int(data.get("total") or 0),
        "note": f"PeerTube via SepiaSearch ({len(items)} résultats).",
    }


def _fetch_peertube_video(ref: Dict[str, Any]) -> Dict[str, Any]:
    host = _norm_text(ref.get("instance"))
    vid = _norm_text(ref.get("id"))
    if not host or not vid:
        raise ValueError("Référence vidéo PeerTube incomplète")
    # basic safety: allow only http(s) hostnames
    if "/" in host or ":" in host:
        host = host.split("/")[0].split(":")[0]
    api = f"https://{host}/api/v1/videos/{urllib.parse.quote(vid, safe='')}"
    return _get_json(api)


def get_video_detail(ref: Dict[str, Any]) -> Dict[str, Any]:
    provider = _norm_text((ref or {}).get("provider"))
    if provider != "peertube":
        raise ValueError("Provider non supporté pour le détail: " + provider)
    data = _fetch_peertube_video(ref)
    acc = data.get("account") or {}
    chan = _norm_text(acc.get("displayName") or acc.get("name"))
    host = _norm_text(acc.get("host") or (ref or {}).get("instance"))
    if chan and host:
        chan = f"{chan} ({host})"
    return {
        "version": 1,
        "ok": True,
        "item": {
            "ref": ref,
            "title": _norm_text(data.get("name")),
            "description": _norm_text(data.get("description")),
            "channel": chan,
            "thumbnail": _norm_text(data.get("thumbnailUrl") or data.get("previewUrl")),
            "durationSec": int(data.get("duration") or 0),
            "publishedAt": _norm_text(data.get("publishedAt") or data.get("createdAt")),
            "views": data.get("views"),
            "licence": _norm_text(((data.get("licence") or {}) if isinstance(data.get("licence"), dict) else {}).get("label")),
            "isShort": False,
            "captions": [],
            "related": [],
            "embedUrl": _norm_text(data.get("embedUrl")),
            "url": _norm_text(data.get("url")),
        },
    }


def resolve_stream(ref: Dict[str, Any]) -> Dict[str, Any]:
    provider = _norm_text((ref or {}).get("provider"))
    if provider == 'mock':
        return {
            "version": 1,
            "ok": True,
            "kind": "progressive",
            "variants": [
                {"url": "https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/BigBuckBunny.mp4", "mime": "video/mp4", "quality": "mp4-test"}
            ],
            "audioTracks": [],
            "expiresAt": None,
            "note": "Flux de test MP4.",
        }
    if provider != "peertube":
        raise ValueError("Provider non supporté pour le flux: " + provider)
    data = _fetch_peertube_video(ref)
    variants: List[Dict[str, Any]] = []
    # Prefer direct file URLs when available
    files = data.get("files") or []
    if isinstance(files, list):
        for f in files:
            if not isinstance(f, dict):
                continue
            fu = _norm_text(f.get("fileUrl") or f.get("fileDownloadUrl"))
            if not fu:
                continue
            res = f.get("resolution") or {}
            label = _norm_text(res.get("label")) or (str(res.get("id")) + "p" if res.get("id") else "")
            variants.append({
                "url": fu,
                "mime": _norm_text(f.get("mimeType") or "video/mp4"),
                "quality": label,
                "size": f.get("size"),
                "fps": f.get("fps"),
            })
    # streamingPlaylists (HLS) fallback/alternative
    playlists = data.get("streamingPlaylists") or []
    hls = []
    if isinstance(playlists, list):
        for pl in playlists:
            if not isinstance(pl, dict):
                continue
            pu = _norm_text(pl.get("playlistUrl"))
            if pu:
                hls.append({"url": pu, "mime": "application/vnd.apple.mpegurl", "quality": "HLS auto"})
            pfiles = pl.get("files") or []
            if isinstance(pfiles, list):
                for f in pfiles:
                    if not isinstance(f, dict):
                        continue
                    fu = _norm_text(f.get("fileUrl"))
                    if not fu:
                        continue
                    res = f.get("resolution") or {}
                    label = _norm_text(res.get("label")) or (str(res.get("id")) + "p" if res.get("id") else "HLS")
                    hls.append({"url": fu, "mime": _norm_text(f.get("mimeType") or "video/mp4"), "quality": label})
    # prefer progressive MP4 first for WebKitGTK simplicity, keep HLS as fallback
    ordered = variants + hls
    kind = "progressive" if variants else ("hls" if hls else "embed")
    embed = _norm_text(data.get("embedUrl"))
    note = "Flux PeerTube résolu localement."
    if not ordered and embed:
        note = "Pas de fichier direct trouvé; repli embed possible."
    return {
        "version": 1,
        "ok": True,
        "kind": kind,
        "variants": ordered,
        "audioTracks": [],
        "expiresAt": None,
        "embedUrl": embed,
        "note": note,
        "title": _norm_text(data.get("name")),
    }
