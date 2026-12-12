from __future__ import annotations

"""Local video channel subscriptions (YouTube, PeerTube, Odysee).

Local-first: subscriptions stored as JSON in profile. Network fetches happen only
when the user asks to refresh subscriptions / latest videos.
"""

from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit, quote
import json
import re
import time
import urllib.request
import xml.etree.ElementTree as ET

USER_AGENT = "PrivateBrowser/0.1 (+local-first; privacy)"
TIMEOUT = 10.0


def subs_path(base_dir: Path) -> Path:
    p = base_dir / "profiles" / "default"
    p.mkdir(parents=True, exist_ok=True)
    return p / "video_subscriptions.json"


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def load_subscriptions(base_dir: Path) -> List[Dict[str, Any]]:
    p = subs_path(base_dir)
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        items = data.get("subscriptions", []) if isinstance(data, dict) else []
        out = []
        for it in items:
            if isinstance(it, dict) and (it.get("feed_url") or it.get("url")):
                out.append(it)
        return out
    except Exception:
        return []


def save_subscriptions(base_dir: Path, items: List[Dict[str, Any]]) -> None:
    p = subs_path(base_dir)
    p.write_text(json.dumps({"version": 1, "subscriptions": items}, ensure_ascii=False, indent=2), encoding="utf-8")


def _fetch_text(url: str, timeout: float = TIMEOUT) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/atom+xml,application/rss+xml,application/xml,text/xml,*/*;q=0.8"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    return raw.decode("utf-8", errors="replace")


def _fetch_bytes(url: str, timeout: float = TIMEOUT) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _clean(s: Any) -> str:
    return str(s or "").strip()


def detect_platform(url: str) -> str:
    u = _clean(url).lower()
    host = ""
    try:
        host = urlsplit(u).netloc.lower()
    except Exception:
        host = ""
    if "youtube.com" in host or "youtu.be" in host:
        return "youtube"
    if "odysee.com" in host:
        return "odysee"
    if "crowdbunker.com" in host:
        return "crowdbunker"
    # default: peertube-like or custom
    return "peertube"


def _yt_channel_id_from_url(url: str) -> str:
    u = _clean(url)
    try:
        parts = urlsplit(u)
        host = (parts.netloc or "").lower()
        path = parts.path or ""
    except Exception:
        return ""
    if "youtube.com" not in host and "youtu.be" not in host:
        return ""
    m = re.search(r"/channel/(UC[\w-]{10,})", path)
    if m:
        return m.group(1)
    return ""


def _yt_extract_channel_id_from_html(html_text: str) -> str:
    for pat in [
        r'"channelId"\s*:\s*"(UC[\w-]{10,})"',
        r'"externalId"\s*:\s*"(UC[\w-]{10,})"',
        r'<meta itemprop="channelId" content="(UC[\w-]{10,})"',
        r'"browseId"\s*:\s*"(UC[\w-]{10,})"',
    ]:
        m = re.search(pat, html_text)
        if m:
            return m.group(1)
    return ""


def resolve_youtube_channel(url: str) -> Dict[str, Any]:
    u = _clean(url)
    channel_id = _yt_channel_id_from_url(u)
    name = ""
    if not channel_id:
        # try fetching the page (handle / @name / c/ / user/ / video page)
        raw = _fetch_bytes(u, timeout=TIMEOUT)
        text = raw.decode("utf-8", errors="replace")
        channel_id = _yt_extract_channel_id_from_html(text)
        m = re.search(r'<meta property="og:title" content="([^"]+)"', text)
        if m:
            name = html_unescape(m.group(1))
    if not channel_id:
        raise ValueError("Impossible de trouver l'identifiant de chaîne YouTube (channel_id). Utilisez une URL de chaîne /channel/UC... ou une URL @handle.")
    feed_url = f"https://www.youtube.com/feeds/videos.xml?channel_id={quote(channel_id, safe='')}"
    # try to get name from feed if missing
    if not name:
        try:
            feed = _fetch_text(feed_url, timeout=TIMEOUT)
            name = _feed_title(feed) or name
        except Exception:
            pass
    return {
        "platform": "youtube",
        "name": name or channel_id,
        "url": f"https://www.youtube.com/channel/{channel_id}",
        "feed_url": feed_url,
        "channel_id": channel_id,
    }


def html_unescape(s: str) -> str:
    import html
    return html.unescape(s or "")


def resolve_odysee_channel(url: str) -> Dict[str, Any]:
    u = _clean(url)
    # normalize to https://odysee.com/@Name:id
    try:
        parts = urlsplit(u)
        host = (parts.netloc or "").lower()
        path = parts.path or ""
    except Exception:
        raise ValueError("URL Odysee invalide")
    if "odysee.com" not in host:
        raise ValueError("URL Odysee invalide")
    # expected /@channel:claimid or /@channel:claimid/...
    m = re.match(r"^/(@[^/]+:[0-9a-fA-F]+)", path)
    if not m:
        # maybe /@name without id
        m2 = re.match(r"^/(@[^/]+)", path)
        if m2:
            chan = m2.group(1)
        else:
            raise ValueError("URL de chaîne Odysee invalide. Format attendu: https://odysee.com/@Nom:ID")
    else:
        chan = m.group(1)
    canon = f"https://odysee.com/{chan}"
    feed_url = f"https://odysee.com/$/rss/{chan.lstrip('/')}"
    name = chan.split(':')[0].lstrip('@')
    # try to improve name from feed
    try:
        feed = _fetch_text(feed_url, timeout=TIMEOUT)
        name = _feed_title(feed) or name
    except Exception:
        pass
    return {
        "platform": "odysee",
        "name": name or chan,
        "url": canon,
        "feed_url": feed_url,
        "channel_id": chan,
    }


def resolve_peertube_channel(url: str = "", instance: str = "", account_name: str = "", channel_name: str = "", display_name: str = "") -> Dict[str, Any]:
    # Prefer explicit channel/account names; else parse URL.
    u = _clean(url)
    host = _clean(instance).lower()
    acct = _clean(account_name)
    vchan = _clean(channel_name)
    if u and not host:
        p = urlsplit(u)
        host = (p.netloc or "").lower()
        path = p.path or ""
        # /video-channels/name or /c/name or /a/name or /@name
        m = re.search(r"/video-channels/([^/?#]+)", path)
        if m:
            vchan = vchan or m.group(1)
        m = re.search(r"/(?:accounts|a)/([^/?#]+)", path)
        if m:
            acct = acct or m.group(1)
        m = re.search(r"/c/([^/?#]+)", path)
        if m:
            vchan = vchan or m.group(1)
        m = re.search(r"/@([^/?#]+)", path)
        if m and not acct:
            acct = m.group(1)
    if not host:
        raise ValueError("Instance PeerTube introuvable")
    host = host.split('/')[0].split(':')[0]
    name = _clean(display_name) or vchan or acct or host
    if vchan:
        feed_url = f"https://{host}/feeds/videos.xml?videoChannelName={quote(vchan, safe='')}"
        canon = f"https://{host}/video-channels/{quote(vchan, safe='')}"
        cid = f"videoChannelName:{vchan}"
    elif acct:
        feed_url = f"https://{host}/feeds/videos.xml?accountName={quote(acct, safe='')}"
        canon = f"https://{host}/accounts/{quote(acct, safe='')}"
        cid = f"accountName:{acct}"
    else:
        # fallback: try URL as channel page and look for feed link
        if not u:
            raise ValueError("URL PeerTube/chaîne invalide")
        canon = u
        feed_url = u.rstrip('/') + '/rss'
        cid = u
    # try to refine name from feed
    try:
        feed = _fetch_text(feed_url, timeout=TIMEOUT)
        name = _feed_title(feed) or name
    except Exception:
        pass
    return {
        "platform": "peertube",
        "name": name,
        "url": canon,
        "feed_url": feed_url,
        "channel_id": cid,
        "instance": host,
    }


def _crowdbunker_name_from_url(url: str) -> str:
    u = _clean(url)
    try:
        path = (urlsplit(u).path or '').strip('/')
    except Exception:
        return ''
    m = re.match(r'^@([^/]+)', path)
    if m:
        return m.group(1)
    m = re.match(r'^(?:channel|c)/([^/]+)', path)
    if m:
        return m.group(1)
    m = re.match(r'^@?([^/]+)$', path)
    return m.group(1) if m else ''


def _cb_api_json(path: str, timeout: float = 20.0) -> Any:
    url = 'https://api.crowdbunker.com' + path
    last_exc = None
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, headers={
                'User-Agent': USER_AGENT,
                'Accept': 'application/json, text/plain, */*',
            })
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
            return json.loads(raw.decode('utf-8', errors='replace'))
        except Exception as e:
            last_exc = e
            time.sleep(0.6)
    raise last_exc if last_exc else RuntimeError('CrowdBunker API error')


def _crowdbunker_channel_items(url_or_name: str, limit: int = 10) -> List[Dict[str, Any]]:
    name = _crowdbunker_name_from_url(url_or_name)
    if not name:
        raise ValueError("URL de chaîne CrowdBunker invalide. Format attendu: https://crowdbunker.com/@Nom")
    data = _cb_api_json(f'/organization/{quote(name, safe="")}/posts')
    items = []
    for it in (data.get('items') or [])[:max(1, int(limit or 10))]:
        if not isinstance(it, dict):
            continue
        vid = it.get('video') or {}
        uid = _clean(it.get('uid') or vid.get('id'))
        if not uid:
            continue
        title = _clean(vid.get('title')) or uid
        thumb = ''
        thumbs = vid.get('thumbnails') or []
        if isinstance(thumbs, list):
            # prefer medium/default
            by_name = {_clean(t.get('name')): _clean(t.get('url')) for t in thumbs if isinstance(t, dict)}
            thumb = by_name.get('medium') or by_name.get('default') or next((_clean(t.get('url')) for t in thumbs if isinstance(t, dict) and _clean(t.get('url')).startswith('http')), '')
        chan = _clean((it.get('channel') or {}).get('name') or (it.get('organization') or {}).get('name'))
        items.append({
            'title': title,
            'url': f'https://crowdbunker.com/v/{uid}',
            'thumbnail': thumb,
            'published': _clean(it.get('publishedAt') or vid.get('publishedAt') or it.get('createdAt')),
            'channel': chan,
            'platform': 'crowdbunker',
            'video_id': uid,
            'description': _clean(vid.get('description'))[:180],
        })
    return items


def resolve_crowdbunker_channel(url: str) -> Dict[str, Any]:
    u = _clean(url)
    try:
        host = (urlsplit(u).netloc or '').lower()
    except Exception:
        raise ValueError('URL CrowdBunker invalide')
    if 'crowdbunker.com' not in host:
        raise ValueError('URL CrowdBunker invalide')
    name = _crowdbunker_name_from_url(u)
    if not name:
        raise ValueError("URL de chaîne CrowdBunker invalide. Format attendu: https://crowdbunker.com/@Nom")
    canon = f"https://crowdbunker.com/@{name}"
    display = name
    # Try API to get the real channel display name (best effort)
    try:
        data = _cb_api_json(f'/organization/{quote(name, safe="")}/posts')
        for it in (data.get('items') or []):
            if isinstance(it, dict):
                nm = _clean((it.get('channel') or {}).get('name') or (it.get('organization') or {}).get('name'))
                if nm:
                    display = nm
                    break
    except Exception:
        pass
    return {
        "platform": "crowdbunker",
        "name": display or name,
        "url": canon,
        "feed_url": "",  # no RSS: direct JSON API used at refresh time
        "channel_id": "@" + name.lstrip('@'),
    }


def resolve_subscription(url: str = "", platform: str = "", **kwargs) -> Dict[str, Any]:
    u = _clean(url)
    p = _clean(platform).lower() or (detect_platform(u) if u else "")
    if p == "youtube":
        return resolve_youtube_channel(u)
    if p == "odysee":
        return resolve_odysee_channel(u)
    if p == "peertube":
        return resolve_peertube_channel(url=u, **kwargs)
    if p == "crowdbunker":
        return resolve_crowdbunker_channel(u)
    raise ValueError("Plateforme non supportée pour l'abonnement: " + (p or '?'))


def add_subscription(base_dir: Path, sub: Dict[str, Any]) -> Dict[str, Any]:
    items = load_subscriptions(base_dir)
    feed = _clean(sub.get('feed_url'))
    url = _clean(sub.get('url'))
    # dedupe by feed_url or url
    for it in items:
        if feed and _clean(it.get('feed_url')) == feed:
            it.update({k: v for k, v in sub.items() if v})
            save_subscriptions(base_dir, items)
            return it
        if url and _clean(it.get('url')) == url:
            it.update({k: v for k, v in sub.items() if v})
            save_subscriptions(base_dir, items)
            return it
    entry = {
        "id": str(int(time.time() * 1000)) + "-" + str(abs(hash(feed or url)) % 100000),
        "platform": _clean(sub.get("platform") or detect_platform(url)),
        "name": _clean(sub.get("name") or url or feed),
        "url": url,
        "feed_url": feed,
        "channel_id": _clean(sub.get("channel_id")),
        "instance": _clean(sub.get("instance")),
        "added_at": _now(),
    }
    items.insert(0, entry)
    save_subscriptions(base_dir, items)
    return entry


def remove_subscription(base_dir: Path, sub_id: str = "", feed_url: str = "", url: str = "") -> int:
    items = load_subscriptions(base_dir)
    before = len(items)
    sid = _clean(sub_id)
    feed = _clean(feed_url)
    u = _clean(url)
    items = [it for it in items if not (
        (sid and _clean(it.get('id')) == sid) or
        (feed and _clean(it.get('feed_url')) == feed) or
        (u and _clean(it.get('url')) == u)
    )]
    if len(items) != before:
        save_subscriptions(base_dir, items)
    return before - len(items)


def _text(el: Optional[ET.Element], path: str, ns: Dict[str,str]) -> str:
    if el is None:
        return ""
    found = el.find(path, ns)
    if found is None:
        return ""
    return _clean(found.text)


def _attr(el: Optional[ET.Element], path: str, attr: str, ns: Dict[str,str]) -> str:
    if el is None:
        return ""
    found = el.find(path, ns)
    if found is None:
        return ""
    return _clean(found.get(attr))


def _feed_title(xml_text: str) -> str:
    try:
        root = ET.fromstring(xml_text)
    except Exception:
        return ""
    # Atom
    ns = {'a': 'http://www.w3.org/2005/Atom'}
    t = _text(root, 'a:title', ns)
    if t:
        return html_unescape(t)
    # RSS
    t = _text(root, 'channel/title', {})
    return html_unescape(t)


def parse_feed(xml_text: str, platform: str = "", source_name: str = "") -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    try:
        root = ET.fromstring(xml_text)
    except Exception:
        return out
    ns = {
        'a': 'http://www.w3.org/2005/Atom',
        'yt': 'http://www.youtube.com/xml/schemas/2015',
        'media': 'http://search.yahoo.com/mrss/',
    }
    # Atom entries
    entries = root.findall('a:entry', ns)
    if entries:
        feed_title = html_unescape(_text(root, 'a:title', ns) or source_name)
        for e in entries:
            title = html_unescape(_text(e, 'a:title', ns))
            link = _attr(e, "a:link[@rel='alternate']", 'href', ns) or _attr(e, 'a:link', 'href', ns)
            if not link:
                # some feeds use link text
                link = _text(e, 'a:link', ns)
            published = _text(e, 'a:published', ns) or _text(e, 'a:updated', ns)
            video_id = _text(e, 'yt:videoId', ns)
            thumb = _attr(e, 'media:group/media:thumbnail', 'url', ns)
            if not thumb and video_id:
                thumb = f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"
            if not link and video_id:
                link = f"https://www.youtube.com/watch?v={video_id}"
            channel = html_unescape(_text(e, 'a:author/a:name', ns) or feed_title)
            if not title and not link:
                continue
            out.append({
                'title': title or link,
                'url': link,
                'thumbnail': thumb,
                'published': published,
                'channel': channel,
                'platform': platform or detect_platform(link),
                'video_id': video_id,
            })
        return out

    # RSS items
    channel = root.find('channel')
    if channel is None:
        return out
    feed_title = html_unescape(_text(channel, 'title', {}) or source_name)
    for it in channel.findall('item'):
        title = html_unescape(_text(it, 'title', {}))
        link = _text(it, 'link', {})
        published = _text(it, 'pubDate', {}) or _text(it, '{http://purl.org/dc/elements/1.1/}date', {})
        # media thumbnail
        thumb = ''
        mt = it.find('{http://search.yahoo.com/mrss/}thumbnail')
        if mt is not None:
            thumb = _clean(mt.get('url'))
        if not thumb:
            enc = it.find('enclosure')
            if enc is not None and _clean(enc.get('type','')).startswith('image'):
                thumb = _clean(enc.get('url'))
        desc = html_unescape(_text(it, 'description', {}))
        chan = feed_title
        author = it.find('{http://purl.org/dc/elements/1.1/}creator')
        if author is not None and _clean(author.text):
            chan = html_unescape(_clean(author.text))
        if not title and not link:
            continue
        out.append({
            'title': title or link,
            'url': link,
            'thumbnail': thumb,
            'published': published,
            'channel': chan,
            'platform': platform or detect_platform(link),
            'description': desc[:180],
        })
    return out


def _yt_dlp_channel_items(channel_url: str, platform: str, source_name: str, limit: int = 10) -> List[Dict[str, Any]]:
    import subprocess, shutil, os
    exe = ''
    for cand in [os.path.expanduser('~/.local/bin/yt-dlp'), os.path.expanduser('~/.local/bin/yt_dlp')]:
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            exe = cand
            break
    if not exe:
        exe = shutil.which('yt-dlp') or shutil.which('yt_dlp') or ''
    if not exe:
        raise RuntimeError('yt-dlp non installé (nécessaire pour ce canal)')
    # --flat-playlist avoids downloading; -J gives JSON
    p = subprocess.run([exe, '--dump-single-json', '--flat-playlist', '--no-warnings', '--skip-download', channel_url],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=35, text=True)
    if p.returncode != 0:
        err = (p.stderr or p.stdout or '').strip()
        raise RuntimeError(err[-400:] or 'yt-dlp error')
    data = json.loads(p.stdout)
    entries = data.get('entries') or []
    items = []
    for it in entries[:max(1,int(limit))]:
        if not isinstance(it, dict):
            continue
        vid = _clean(it.get('id'))
        url = _clean(it.get('url') or it.get('webpage_url'))
        if url and not url.startswith('http'):
            # yt-dlp sometimes returns just id
            if platform == 'crowdbunker':
                url = f"https://crowdbunker.com/v/{url}"
            elif platform == 'youtube':
                url = f"https://www.youtube.com/watch?v={url}"
        title = _clean(it.get('title')) or url or vid
        thumb = ''
        thumbs = it.get('thumbnails') or []
        if isinstance(thumbs, list):
            for t in reversed(thumbs):
                if isinstance(t, dict) and _clean(t.get('url')).startswith('http'):
                    thumb = _clean(t.get('url')); break
        items.append({
            'title': title,
            'url': url,
            'thumbnail': thumb,
            'published': _clean(it.get('upload_date') or it.get('release_date') or ''),
            'channel': _clean(it.get('channel') or it.get('uploader') or source_name),
            'platform': platform,
            'video_id': vid,
        })
    return items


def fetch_subscription_items(sub: Dict[str, Any], limit: int = 10) -> List[Dict[str, Any]]:
    feed_url = _clean(sub.get('feed_url'))
    platform = _clean(sub.get('platform'))
    if platform == 'crowdbunker':
        items = _crowdbunker_channel_items(_clean(sub.get('url')), limit=limit)
        for it in items:
            it['subscription_id'] = _clean(sub.get('id'))
            it['subscription_name'] = _clean(sub.get('name'))
        return items[:max(1, int(limit or 10))]
    if not feed_url:
        return []
    try:
        xml_text = _fetch_text(feed_url, timeout=TIMEOUT)
    except Exception:
        if platform == 'youtube':
            items = _yt_dlp_channel_items(_clean(sub.get('url')), platform=platform, source_name=_clean(sub.get('name')), limit=limit)
            for it in items:
                it['subscription_id'] = _clean(sub.get('id'))
                it['subscription_name'] = _clean(sub.get('name'))
            return items
        raise
    items = parse_feed(xml_text, platform=platform, source_name=_clean(sub.get('name')))
    for it in items:
        it['subscription_id'] = _clean(sub.get('id'))
        it['subscription_name'] = _clean(sub.get('name'))
    return items[:max(1, int(limit or 10))]


def cache_path(base_dir: Path) -> Path:
    p = base_dir / "profiles" / "default"
    p.mkdir(parents=True, exist_ok=True)
    return p / "video_subscriptions_cache.json"


def load_latest_cache(base_dir: Path) -> Dict[str, Any]:
    p = cache_path(base_dir)
    if not p.exists():
        return {'items': [], 'errors': [], 'count': 0, 'subs': 0, 'fetched_at': ''}
    try:
        data = json.loads(p.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {'items': [], 'errors': [], 'count': 0, 'subs': 0, 'fetched_at': ''}
    except Exception:
        return {'items': [], 'errors': [], 'count': 0, 'subs': 0, 'fetched_at': ''}


def save_latest_cache(base_dir: Path, data: Dict[str, Any]) -> None:
    p = cache_path(base_dir)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


def fetch_all_latest(base_dir: Path, limit_per_channel: int = 5, max_channels: int = 30) -> Dict[str, Any]:
    subs = load_subscriptions(base_dir)
    all_items: List[Dict[str, Any]] = []
    errors: List[Dict[str, str]] = []
    for sub in subs[:max_channels]:
        try:
            all_items.extend(fetch_subscription_items(sub, limit=limit_per_channel))
        except Exception as e:
            errors.append({'name': _clean(sub.get('name') or sub.get('url')), 'error': str(e)})
    # sort by published desc (best effort; ISO 8601/ RFC822 mixed)
    def key(it):
        p = _clean(it.get('published'))
        return p
    all_items.sort(key=key, reverse=True)
    data = {'items': all_items, 'errors': errors, 'count': len(all_items), 'subs': len(subs), 'fetched_at': _now()}
    try:
        save_latest_cache(base_dir, data)
    except Exception:
        pass
    return data
