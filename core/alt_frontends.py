from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import parse_qs, quote, urlsplit, urlunsplit


@dataclass
class RedirectResult:
    url: str
    changed: bool
    reason: str = ""


def _yt_video_id(path: str, qs: dict) -> str:
    if path == "/watch":
        return (qs.get("v", [""])[0] or "").strip()
    # /shorts/<id>, /live/<id>, /v/<id> (do NOT redirect /embed here)
    parts = [p for p in path.split("/") if p]
    if len(parts) >= 2 and parts[0] in {"shorts", "live", "v"}:
        return parts[1]
    return ""




def is_youtube_url(url: str) -> bool:
    try:
        p = urlsplit(url)
    except Exception:
        return False
    if p.scheme not in {"http", "https"}:
        return False
    host = (p.hostname or "").lower()
    return host in {
        "www.youtube.com", "youtube.com", "m.youtube.com", "youtu.be", "music.youtube.com",
        "piped.video", "www.piped.video",
        "yewtu.be", "invidious.nerdvpn.de", "inv.nadeko.net",
        "hyperpipe.surge.sh",
    }


def youtube_alt_targets(url: str, settings=None) -> list[tuple[str, str]]:
    """Return [(label, url)] alternative frontends for a YouTube/YouTube Music URL."""
    try:
        p = urlsplit(url)
    except Exception:
        return []
    if p.scheme not in {"http", "https"}:
        return []
    host = (p.hostname or "").lower()
    path = p.path or "/"
    qs = parse_qs(p.query or "")

    # Extract video id / normalize path from known hosts.
    vid = ""
    kind = "youtube"
    if host in {"music.youtube.com", "hyperpipe.surge.sh"}:
        kind = "music"
        vid = _yt_video_id(path, qs)
    elif host in {"www.youtube.com", "youtube.com", "m.youtube.com"}:
        if path.startswith("/embed/"):
            return []
        vid = _yt_video_id(path, qs)
    elif host == "youtu.be":
        vid = path.lstrip("/")
    elif host in {"piped.video", "www.piped.video", "yewtu.be", "invidious.nerdvpn.de", "inv.nadeko.net"}:
        vid = _yt_video_id(path, qs)
    else:
        return []

    def build(base: str) -> str:
        base = base.rstrip("/")
        if vid:
            return f"{base}/watch?v={quote(vid, safe='')}"
        return base + path + (("?" + p.query) if p.query else "")

    targets = []
    # Original YouTube
    if kind == "music":
        targets.append(("YouTube Music", build("https://music.youtube.com")))
        targets.append(("Hyperpipe", build("https://hyperpipe.surge.sh")))
    else:
        targets.append(("YouTube", build("https://www.youtube.com")))
        piped = "https://piped.video"
        try:
            if settings and getattr(settings, "alt_youtube_instance", ""):
                piped = settings.alt_youtube_instance
        except Exception:
            pass
        targets.append(("Piped", build(piped)))
        targets.append(("Invidious (yewtu.be)", build("https://yewtu.be")))
        targets.append(("Invidious (nadeko)", build("https://inv.nadeko.net")))

    # Deduplicate by URL while preserving order.
    seen = set()
    out = []
    for label, u in targets:
        if u in seen:
            continue
        seen.add(u)
        out.append((label, u))
    return out
def redirect_url(url: str, settings) -> RedirectResult:
    try:
        p = urlsplit(url)
    except Exception:
        return RedirectResult(url, False)
    if p.scheme not in {"http", "https"}:
        return RedirectResult(url, False)

    host = (p.hostname or "").lower()
    path = p.path or "/"
    qs = parse_qs(p.query or "")

    # YouTube Music (before youtube)
    if settings.alt_frontends_enabled and settings.redirect_youtube_music:
        if host in {"music.youtube.com"}:
            inst = (settings.alt_youtube_music_instance or "https://hyperpipe.surge.sh").rstrip("/")
            vid = _yt_video_id(path, qs)
            if vid:
                return RedirectResult(f"{inst}/watch?v={quote(vid, safe='')}", True, "youtube-music")
            # fallback: keep path
            return RedirectResult(inst + path + (("?" + p.query) if p.query else ""), True, "youtube-music")

    # YouTube
    if settings.alt_frontends_enabled and settings.redirect_youtube:
        if host in {"www.youtube.com", "youtube.com", "m.youtube.com", "youtu.be"}:
            # Don't break embeds/players
            if path.startswith("/embed/"):
                return RedirectResult(url, False)
            inst = (settings.alt_youtube_instance or "https://piped.video").rstrip("/")
            if host == "youtu.be":
                vid = path.lstrip("/")
                if vid:
                    return RedirectResult(f"{inst}/watch?v={quote(vid, safe='')}", True, "youtube")
            vid = _yt_video_id(path, qs)
            if vid:
                return RedirectResult(f"{inst}/watch?v={quote(vid, safe='')}", True, "youtube")
            # channels/playlists/search pages: preserve path+query
            return RedirectResult(inst + path + (("?" + p.query) if p.query else ""), True, "youtube")

    # Reddit
    if settings.alt_frontends_enabled and settings.redirect_reddit:
        if host in {"www.reddit.com", "reddit.com", "old.reddit.com", "m.reddit.com"}:
            inst = (settings.alt_reddit_instance or "https://redlib.catsarch.com").rstrip("/")
            return RedirectResult(inst + path + (("?" + p.query) if p.query else ""), True, "reddit")

    # X / Twitter
    if settings.alt_frontends_enabled and settings.redirect_twitter:
        if host in {"twitter.com", "www.twitter.com", "mobile.twitter.com", "x.com", "www.x.com"}:
            inst = (settings.alt_twitter_instance or "https://nitter.net").rstrip("/")
            return RedirectResult(inst + path + (("?" + p.query) if p.query else ""), True, "twitter")

    # Instagram (best effort; alternatives are unstable)
    if settings.alt_frontends_enabled and settings.redirect_instagram:
        if host in {"www.instagram.com", "instagram.com"}:
            inst = (settings.alt_instagram_instance or "").rstrip("/")
            if inst:
                return RedirectResult(inst + path + (("?" + p.query) if p.query else ""), True, "instagram")

    return RedirectResult(url, False)
