from __future__ import annotations

import json
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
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
    acc = item.get("account") or {}
    return {
        "provider": "peertube",
        "instance": host,
        "id": vid,
        "accountName": _norm_text(acc.get("name")),
        "channelName": _norm_text((item.get("channel") or {}).get("name")),
    }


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


_FLAGS = getattr(subprocess, 'CREATE_NO_WINDOW', 0)      # Windows : pas de fenêtre noire


def _which(cmd: str) -> str:
    import shutil
    return shutil.which(cmd) or ""


def ytdlp_path() -> str:
    """yt-dlp : celui mis à jour par le navigateur, celui de l'utilisateur (souvent plus récent), puis celui livré avec l'application (Windows, Mac), puis celui du système."""
    import os
    from core import ytdlp_update
    own = [str(ytdlp_update.own_path())] if ytdlp_update.possible() else []     # mis à jour depuis pb://videos
    own += [os.path.expanduser('~/.local/bin/yt-dlp'), os.path.expanduser('~/.local/bin/yt_dlp')]
    if getattr(sys, 'frozen', False):
        own.append(str(Path(sys.executable).parent / ('yt-dlp.exe' if os.name == 'nt' else 'yt-dlp')))
    for cand in own:
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return _which('yt-dlp') or _which('yt_dlp')


def _no_ytdlp() -> str:
    if sys.platform.startswith('linux'):
        return "Il manque yt-dlp, le programme qui enregistre les vidéos. Dans un terminal : sudo apt install yt-dlp"
    return "Il manque yt-dlp, le programme qui enregistre les vidéos. Installez la dernière version de Private Browser : elle le contient."


def _run_yt_dlp(args: List[str], timeout: float = 20.0) -> str:
    exe = ytdlp_path()
    if not exe:
        raise RuntimeError(_no_ytdlp())
    p = subprocess.run([exe, "--encoding", "utf-8"] + args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, encoding="utf-8", errors="replace", creationflags=_FLAGS)
    if p.returncode != 0:
        err = (p.stderr or p.stdout or "").strip()
        raise RuntimeError(err[-400:] or "yt-dlp error")
    return p.stdout


def _yt_search(query: str, limit: int = 8) -> List[Dict[str, Any]]:
    # Use yt-dlp ytsearch (no API key). Flat playlist for speed.
    out = _run_yt_dlp([
        "--dump-single-json", "--flat-playlist", "--no-warnings", "--skip-download",
        f"ytsearch{max(1,min(20,int(limit)))}:{query}",
    ], timeout=25.0)
    data = json.loads(out)
    entries = data.get("entries") or []
    items: List[Dict[str, Any]] = []
    for it in entries:
        if not isinstance(it, dict):
            continue
        vid = _norm_text(it.get("id"))
        url = _norm_text(it.get("url") or it.get("webpage_url"))
        if vid and not url.startswith("http"):
            url = f"https://www.youtube.com/watch?v={vid}"
        if not url:
            continue
        title = _norm_text(it.get("title"))
        channel = _norm_text(it.get("channel") or it.get("uploader") or it.get("channel_id"))
        thumb = ""
        thumbs = it.get("thumbnails") or []
        if isinstance(thumbs, list) and thumbs:
            # pick last/medium
            for t in reversed(thumbs):
                if isinstance(t, dict) and _norm_text(t.get("url")).startswith("http"):
                    thumb = _norm_text(t.get("url"))
                    break
        if not thumb and vid:
            thumb = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
        dur = it.get("duration")
        try:
            dur = int(dur) if dur is not None else 0
        except Exception:
            dur = 0
        cid = _norm_text(it.get("channel_id"))
        churl = _norm_text(it.get("channel_url") or it.get("uploader_url"))
        if not churl and cid.startswith("UC"):
            churl = f"https://www.youtube.com/channel/{cid}"
        items.append({
            "ref": {"provider": "youtube", "id": vid, "url": url},
            "title": title or url,
            "channel": channel,
            "thumbnail": thumb,
            "durationSec": dur,
            "publishedAt": "",
            "views": it.get("view_count"),
            "licence": "",
            "isShort": False,
            "provider": "youtube",
            "url": url,
            "embedUrl": f"https://proappli.com/appli/embed/youtube.php?id={vid}" if vid else "",
            "channel_url": churl,
            "channel_id": cid,
        })
    return items


def _peer_search(query: str, page: int, limit: int) -> Dict[str, Any]:
    start = (page - 1) * limit
    url = SEPIASEARCH_BASE + "/api/v1/search/videos?" + urllib.parse.urlencode({
        "search": query,
        "start": str(start),
        "count": str(limit),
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
            "channel_url": (f"https://{host}/accounts/{_norm_text(acc.get('name'))}" if host and _norm_text(acc.get('name')) else ""),
        })
    return {"items": items, "total": int(data.get("total") or 0)}


ODYSEE_SEARCH = "https://lighthouse.odysee.tv/search"


def _odysee_search(query: str, limit: int = 5) -> List[Dict[str, Any]]:
    if len(query.strip()) < 3:
        return []
    params = {
        "s": query,
        "size": str(limit),
        "from": "0",
        "claimType": "file",
        "nsfw": "false",
        "mediaType": "video",
        "include": "channel,thumbnail_url,title,description,duration,release_time",
    }
    data = _get_json(ODYSEE_SEARCH + "?" + urllib.parse.urlencode(params))
    if not isinstance(data, list):
        return []
    items: List[Dict[str, Any]] = []
    for e in data:
        if not isinstance(e, dict):
            continue
        claim_id = _norm_text(e.get("claimId"))
        name = _norm_text(e.get("name"))
        if not claim_id or not name:
            continue
        chan = _norm_text(e.get("channel"))
        chan_id = _norm_text(e.get("channel_claim_id"))
        channel_url = f"https://odysee.com/{chan}:{chan_id}" if chan and chan_id else ""
        video_url = f"https://odysee.com/{name}:{claim_id}"
        items.append({
            "ref": {"provider": "odysee", "id": claim_id, "name": name, "url": video_url},
            "title": _norm_text(e.get("title")) or name,
            "channel": chan.lstrip("@"),
            "thumbnail": _norm_text(e.get("thumbnail_url")),
            "durationSec": int(e.get("duration") or 0),
            "publishedAt": _norm_text(e.get("release_time")),
            "views": None,
            "licence": "",
            "isShort": False,
            "provider": "odysee",
            "url": video_url,
            "embedUrl": f"https://odysee.com/$/embed/{name}:{claim_id}",
            "channel_url": channel_url,
        })
        if len(items) >= limit:
            break
    return items


def _resolve_odysee(ref: Dict[str, Any]) -> Dict[str, Any]:
    claim_id = _norm_text(ref.get("id"))
    name = _norm_text(ref.get("name"))
    url = _norm_text(ref.get("url"))
    if not claim_id:
        raise ValueError("Référence Odysee incomplète")
    embed = f"https://odysee.com/$/embed/{name}:{claim_id}" if name else ""
    return {
        "version": 1,
        "ref": {"provider": "odysee", "id": claim_id, "name": name, "url": url},
        "variants": [],
        "embedUrl": embed,
        "thumbnail": "",
        "title": name or "Odysee",
        "expiresAt": None,
        "note": "Odysee: lecture via embed (pas de flux direct intégré).",
        "sourceUrl": url,
    }


CB_API = "https://api.crowdbunker.com"


def _cb_search(query: str, limit: int = 6) -> List[Dict[str, Any]]:
    url = CB_API + "/search/posts?" + urllib.parse.urlencode({"q": query})
    data = _get_json(url)
    items: List[Dict[str, Any]] = []
    for hit in (data.get("hits") or []):
        if not isinstance(hit, dict):
            continue
        doc = hit.get("document") or {}
        if not isinstance(doc, dict):
            continue
        uid = _norm_text(doc.get("uid"))
        if not uid:
            continue
        if _norm_text(doc.get("mediaType")) and _norm_text(doc.get("mediaType")) != "video":
            continue
        title = _norm_text(doc.get("title")) or uid
        thumb = _norm_text(doc.get("thumbnailUrl"))
        pub_ts = doc.get("publishedAtTimestamp")
        published = ""
        try:
            if pub_ts:
                import datetime as _dt
                published = _dt.datetime.utcfromtimestamp(int(pub_ts)).strftime("%Y-%m-%dT%H:%M:%SZ")
        except Exception:
            published = ""
        items.append({
            "ref": {"provider": "crowdbunker", "id": uid, "url": f"https://crowdbunker.com/v/{uid}"},
            "title": title,
            "channel": _norm_text(doc.get("channelName")),
            "thumbnail": thumb,
            "durationSec": int(doc.get("videoDuration") or 0),
            "publishedAt": published,
            "views": doc.get("viewCount"),
            "licence": "",
            "isShort": False,
            "provider": "crowdbunker",
            "url": f"https://crowdbunker.com/v/{uid}",
            "embedUrl": "",
            "channel_url": f"https://crowdbunker.com/@{_norm_text(doc.get('channelUid'))}" if _norm_text(doc.get("channelUid")) else "",
        })
        if len(items) >= limit:
            break
    return items


def _cb_details(uid: str) -> Dict[str, Any]:
    return _get_json(CB_API + "/post/" + urllib.parse.quote(uid, safe="") + "/details")


def _resolve_crowdbunker(ref: Dict[str, Any]) -> Dict[str, Any]:
    uid = _norm_text(ref.get("id") or ref.get("uid"))
    url = _norm_text(ref.get("url"))
    if not uid and "/v/" in url:
        uid = url.split("/v/")[-1].split("?")[0]
    if not uid:
        raise ValueError("Référence CrowdBunker incomplète")
    data = _cb_details(uid)
    v = data.get("video") or {}
    variants: List[Dict[str, Any]] = []
    hls = ((v.get("hlsManifest") or {}) if isinstance(v.get("hlsManifest"), dict) else {})
    if hls.get("url"):
        variants.append({"url": _norm_text(hls.get("url")), "mime": "application/vnd.apple.mpegurl", "quality": "auto"})
    dash = ((v.get("dashManifest") or {}) if isinstance(v.get("dashManifest"), dict) else {})
    if dash.get("url"):
        variants.append({"url": _norm_text(dash.get("url")), "mime": "application/dash+xml", "quality": "auto"})
    thumb = ""
    for t in (v.get("thumbnails") or []):
        if isinstance(t, dict) and _norm_text(t.get("name")) in ("medium", "default") and _norm_text(t.get("url")):
            thumb = _norm_text(t.get("url"))
            if _norm_text(t.get("name")) == "medium":
                break
    return {
        "version": 1,
        "ref": {"provider": "crowdbunker", "id": uid, "url": f"https://crowdbunker.com/v/{uid}"},
        "variants": variants,
        "embedUrl": f"https://crowdbunker.com/embed/{uid}?autoplay=1",     # /v/… refuse d’être affiché dans une autre page
        "thumbnail": thumb,
        "title": _norm_text(v.get("title")) or "CrowdBunker",
        "expiresAt": None,
        "note": "Flux CrowdBunker via API (HLS/DASH). La lecture dépend du support du navigateur.",
        "sourceUrl": f"https://crowdbunker.com/v/{uid}",
    }


def search_videos(query: str, page: int = 1, limit: int = 12, provider: str = "all") -> Dict[str, Any]:
    query = _norm_text(query)
    page = max(1, int(page or 1))
    limit = max(1, min(30, int(limit or 12)))
    if not query:
        return {"version": 1, "ok": True, "items": [], "page": page, "note": "Requête vide."}

    allowed = ("youtube", "crowdbunker", "odysee", "peertube")
    raw = (provider or "all").strip().lower()
    if raw in ("", "all"):
        selected = list(allowed)
        all_mode = True
    else:
        tokens = {t.strip() for t in raw.split(",") if t.strip()}
        selected = [p for p in allowed if p in tokens]
        unknown = tokens - set(allowed)
        all_mode = False
        if not selected:
            selected = list(allowed)
            all_mode = True
        if unknown:
            pass  # unknown providers are simply ignored

    items: List[Dict[str, Any]] = []
    notes: List[str] = []

    def _alloc(name: str) -> int:
        if all_mode:
            if name == "youtube":
                return max(5, int(round(limit * 0.6)))
            if name == "peertube":
                return max(2, limit - len(items))
            return max(2, int(round(limit * 0.2)))
        return max(2, int(round(limit / max(1, len(selected)))))

    if "youtube" in selected:
        try:
            yt_items = _yt_search(query, limit=_alloc("youtube"))
            items.extend(yt_items)
            notes.append(f"YouTube: {len(yt_items)}")
        except Exception as e:
            notes.append(f"YouTube indisponible: {e}")

    if "crowdbunker" in selected:
        try:
            cb_items = _cb_search(query, limit=_alloc("crowdbunker"))
            items.extend(cb_items)
            notes.append(f"CrowdBunker: {len(cb_items)}")
        except Exception as e:
            notes.append(f"CrowdBunker indisponible: {e}")

    if "odysee" in selected:
        try:
            od_items = _odysee_search(query, limit=_alloc("odysee"))
            items.extend(od_items)
            notes.append(f"Odysee: {len(od_items)}")
        except Exception as e:
            notes.append(f"Odysee indisponible: {e}")

    if "peertube" in selected:
        try:
            pt = _peer_search(query, page=page, limit=_alloc("peertube"))
            pt_items = pt.get("items") or []
            seen = {(_norm_text(x.get('url')) or _norm_text((x.get('ref') or {}).get('id'))) for x in items}
            added = 0
            for it in pt_items:
                k = _norm_text(it.get('url')) or _norm_text((it.get('ref') or {}).get('id'))
                if k and k in seen:
                    continue
                seen.add(k)
                items.append(it)
                added += 1
            notes.append(f"PeerTube: {added}")
        except Exception as e:
            notes.append(f"PeerTube indisponible: {e}")

    return {
        "version": 1,
        "ok": True,
        "items": items[:limit],
        "page": page,
        "total": len(items),
        "note": " | ".join(notes),
    }


def _app_root() -> Path:
    return Path(__file__).resolve().parent.parent


def ffmpeg_path() -> str:
    """Locate ffmpeg: bundled bin/ first (Linux/Windows), then PATH."""
    import os
    env = _norm_text(os.environ.get("PRIVATE_BROWSER_FFMPEG"))
    if env and Path(env).is_file():
        return env
    root = _app_root()
    for name in ("ffmpeg", "ffmpeg.exe"):
        cand = root / "bin" / name
        if cand.is_file():
            try:
                os.chmod(cand, 0o755)
            except Exception:
                pass
            return str(cand)
    return _which("ffmpeg") or ""


def ffmpeg_available() -> bool:
    return bool(ffmpeg_path())


def _crowdbunker_download(url: str) -> tuple[str, str]:
    """(flux, titre) : le site refuse yt-dlp (403), qui sait en revanche enregistrer le flux DASH. ('', '') pour un autre site."""
    u = urllib.parse.urlsplit(url)
    if (u.hostname or '').removeprefix('www.') != 'crowdbunker.com' or not u.path.startswith('/v/'):
        return '', ''
    r = _resolve_crowdbunker({'id': u.path.split('/')[2]})
    found = {v['mime']: v['url'] for v in r['variants']}
    stream = found.get('application/dash+xml') or found.get('application/vnd.apple.mpegurl') or ''
    if not stream.startswith('https://'):
        raise RuntimeError("CrowdBunker ne donne pas de flux pour cette vidéo.")
    title = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', ' ', r['title']).strip(' .')[:120] or 'CrowdBunker'
    return stream, title


def download_media(url: str, fmt: str = "mp4", out_dir: str = "", timeout: float = 1800.0, name: str = "", cookies: str = "") -> Dict[str, Any]:
    """Download a video/audio with yt-dlp. Returns {ok, path, paths, message}.

    name : nom du fichier sans extension, \\0 pour le titre de la vidéo (réseaux sociaux ; numéroté si la publication a plusieurs vidéos). cookies : fichier de cookies."""
    url = _norm_text(url)
    fmt = (_norm_text(fmt) or "mp4").lower()
    if not url:
        raise ValueError("URL vide.")
    exe = ytdlp_path()
    if not exe:
        raise RuntimeError(_no_ytdlp())
    import os
    from pathlib import Path as _P
    out_dir = _norm_text(out_dir) or os.path.expanduser("~/Videos")
    _P(out_dir).mkdir(parents=True, exist_ok=True)
    stream, title = _crowdbunker_download(url)
    args = [exe, "--encoding", "utf-8", "--no-playlist", "--no-warnings", "--print", "after_move:filepath",
            "-o", str(_P(out_dir) / ((title.replace("%", "%%") if stream else "%(title)s") + ".%(ext)s"))]
    if name:
        args[args.index("-o") + 1] = str(_P(out_dir) / (name.replace("%", "%%").replace("\0", "%(title).80B") + "%(playlist_index& {}|)s.%(ext)s"))
        args += ["--ignore-config", "--no-overwrites", "-S", "vcodec:h264,res,acodec:aac"]     # H.264 : lisible partout
    if cookies:
        args += ["--cookies", cookies]
    ff = ffmpeg_path()
    if ff:
        args += ["--ffmpeg-location", str(_P(ff).parent)]
    if fmt == "mp3":
        if not ffmpeg_available():
            raise RuntimeError("ffmpeg est requis pour convertir en MP3. Installez-le (sudo apt install ffmpeg).")
        args += ["-x", "--audio-format", "mp3", "--audio-quality", "0"]
    else:
        if ffmpeg_available():
            args += ["-f", "bv*[vcodec^=avc1]+ba[ext=m4a]/bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b",
                     "--merge-output-format", "mp4", "--remux-video", "mp4"]
        else:
            # No ffmpeg: only a progressive MP4 can be saved without merging.
            args += ["-f", "b[ext=mp4]/b"]
    args.append(stream or url)
    p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", errors="replace", timeout=timeout, creationflags=_FLAGS)
    out = (p.stdout or "").strip()
    err = (p.stderr or "").strip()
    if p.returncode != 0:
        raise RuntimeError((err or out or "yt-dlp error")[-600:])
    path = ""
    for line in reversed(out.splitlines()):
        line = line.strip().strip('"')
        if line and ("/" in line or "\\" in line) and not line.startswith("["):
            path = line
            break
    paths = [x.strip() for x in out.splitlines() if _P(x.strip()).is_file()]
    return {"ok": True, "path": path, "paths": paths, "message": "Téléchargement terminé.", "format": fmt}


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


def _resolve_youtube(ref: Dict[str, Any]) -> Dict[str, Any]:
    url = _norm_text(ref.get('url'))
    vid = _norm_text(ref.get('id'))
    if not url and vid:
        url = f"https://www.youtube.com/watch?v={vid}"
    if not url:
        raise ValueError("Référence YouTube incomplète")
    variants: List[Dict[str, Any]] = []
    title = _norm_text(ref.get('title'))
    thumb = ""
    note = ""
    try:
        out = _run_yt_dlp(["-J", "--no-warnings", "--skip-download", url], timeout=25.0)
        data = json.loads(out)
        title = _norm_text(data.get('title')) or title
        thumb = _norm_text(data.get('thumbnail'))
        fmts = data.get('formats') or []
        best = None
        for f in fmts:
            if not isinstance(f, dict):
                continue
            fu = _norm_text(f.get('url'))
            if not fu.startswith('http'):
                continue
            if _norm_text(f.get('vcodec')) == 'none' or _norm_text(f.get('acodec')) == 'none':
                continue
            ext = _norm_text(f.get('ext'))
            score = 0
            if ext == 'mp4':
                score += 10
            if 'avc' in _norm_text(f.get('vcodec')).lower() or 'h264' in _norm_text(f.get('vcodec')).lower():
                score += 2
            score += int(f.get('height') or 0) / 1000.0
            cand = (score, f)
            if best is None or cand[0] > best[0]:
                best = cand
        if best:
            f = best[1]
            variants.append({
                "url": _norm_text(f.get('url')),
                "mime": 'video/mp4' if _norm_text(f.get('ext')) == 'mp4' else ('video/' + _norm_text(f.get('ext') or 'mp4')),
                "quality": _norm_text(f.get('format_note') or (str(f.get('height') or '') + 'p')),
                "size": f.get('filesize') or f.get('filesize_approx'),
                "fps": f.get('fps'),
            })
            note = "Flux YouTube résolu via yt-dlp (URL temporaire)."
        else:
            note = "Pas de flux progressif direct; ouvrir la source."
        # Image et son dans un seul flux HLS : lu directement là où le moteur le permet (WebKitGTK).
        master = next((_norm_text(f.get('manifest_url')) for f in fmts if isinstance(f, dict)
                       and 'm3u8' in _norm_text(f.get('protocol')) and _norm_text(f.get('manifest_url')).startswith('https://')), '')
        if master:
            variants.append({"url": master, "mime": "application/vnd.apple.mpegurl", "quality": ""})
    except Exception as e:
        note = f"Résolution yt-dlp indisponible: {e}"
    # Un yt-dlp ancien ne reçoit plus le flux HLS de YouTube : la page propose alors de le mettre à jour.
    from core import ytdlp_update
    outdated = ytdlp_update.possible() and not any('mpegurl' in v['mime'] for v in variants) and ytdlp_update.is_old(ytdlp_update.version(ytdlp_path() or 'yt-dlp'))
    return {
        "ytdlpOld": outdated,
        "version": 1,
        "ref": {"provider": "youtube", "id": vid, "url": url},
        "variants": variants,
        "embedUrl": f"https://proappli.com/appli/embed/youtube.php?id={vid}" if vid else "",
        "thumbnail": thumb,
        "title": title or "YouTube",
        "expiresAt": None,
        "note": note,
        "sourceUrl": url,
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
    if provider == 'youtube':
        return _resolve_youtube(ref or {})
    if provider == 'crowdbunker':
        return _resolve_crowdbunker(ref or {})
    if provider == 'odysee':
        return _resolve_odysee(ref or {})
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
