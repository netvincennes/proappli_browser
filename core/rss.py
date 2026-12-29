from __future__ import annotations

import html as _html
import json
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List


def feeds_path(base_dir: Path) -> Path:
    return base_dir / "profiles" / "default" / "feeds.json"


def default_feeds() -> List[Dict[str, str]]:
    return [
        {"name": "FranceSoir", "url": "https://www.francesoir.fr/rss.xml"},
        {"name": "Epoch Times (FR)", "url": "https://www.epochtimes.fr/feed/"},
        {"name": "Epoch Times (EN - World)", "url": "https://www.theepochtimes.com/world/feed"},
    ]


def _normalize_feeds(items) -> List[Dict[str, str]]:
    out = []
    seen = set()
    if isinstance(items, list):
        for row in items:
            if not isinstance(row, dict):
                continue
            name = str(row.get("name", "")).strip()
            url = str(row.get("url", "")).strip()
            if not url:
                continue
            if not url.startswith(("http://", "https://")):
                continue
            key = url.lower()
            if key in seen:
                continue
            seen.add(key)
            out.append({"name": name or url, "url": url})
    return out


def load_feeds(base_dir: Path) -> List[Dict[str, str]]:
    path = feeds_path(base_dir)
    if not path.exists():
        feeds = default_feeds()
        save_feeds(base_dir, feeds)
        return feeds
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        out = _normalize_feeds(data)
        # migrate old built-in defaults to new defaults
        old_defaults = {
            "https://www.france24.com/fr/rss",
            "https://www.lemonde.fr/rss/une.xml",
        }
        if out and {f["url"] for f in out} == old_defaults:
            feeds = default_feeds()
            save_feeds(base_dir, feeds)
            return feeds
        return out or default_feeds()
    except Exception:
        return default_feeds()


def save_feeds(base_dir: Path, feeds: List[Dict[str, str]]) -> None:
    path = feeds_path(base_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    clean = _normalize_feeds(feeds)
    path.write_text(json.dumps(clean, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _normalize_source_url(url: str) -> str:
    url = (url or "").strip()
    if url.startswith("@"):
        return "https://t.me/s/" + url[1:]
    if "t.me/" in url and "/s/" not in url:
        url = re.sub(r"t\.me/(?!s/)", "t.me/s/", url, count=1)
    return url


def add_feed(base_dir: Path, name: str, url: str) -> None:
    feeds = load_feeds(base_dir)
    url = _normalize_source_url(url)
    name = (name or "").strip() or url
    if not url.startswith(("http://", "https://")):
        return
    if any(f.get("url", "").lower() == url.lower() for f in feeds):
        return
    feeds.append({"name": name, "url": url})
    save_feeds(base_dir, feeds)


def remove_feed(base_dir: Path, url: str) -> None:
    url = (url or "").strip().lower()
    feeds = load_feeds(base_dir)
    feeds = [f for f in feeds if f.get("url", "").lower() != url]
    if not feeds:
        feeds = default_feeds()
    save_feeds(base_dir, feeds)


def news_cache_path(base_dir: Path) -> Path:
    return base_dir / "profiles" / "default" / "news_cache.json"


def load_news_cache(base_dir: Path) -> Dict[str, dict]:
    path = news_cache_path(base_dir)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_news_cache_entry(base_dir: Path, url: str, items: List[Dict[str, str]], ts: float | None = None) -> None:
    key = (url or "").strip().lower()
    if not key:
        return
    path = news_cache_path(base_dir)
    data = load_news_cache(base_dir)
    data[key] = {
        "items": [{"title": str(i.get("title") or ""), "url": str(i.get("url") or "")} for i in (items or [])],
        "ts": float(ts if ts is not None else time.time()),
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except Exception:
        pass


def _telegram_channel_name(url: str) -> str:
    u = (url or "").strip()
    if u.startswith("@"):
        return u[1:].strip()
    m = re.search(r"t\.me/(?:s/)?([A-Za-z0-9_]+)", u)
    return m.group(1) if m else ""


def is_telegram_source(url: str) -> bool:
    u = (url or "").strip()
    return u.startswith("@") or ("t.me/" in u and bool(_telegram_channel_name(u)))


def fetch_telegram_channel(url: str, limit: int = 8, timeout: float = 10.0) -> List[Dict[str, str]]:
    """Read a public Telegram channel preview (t.me/s/<name>), without account or token."""
    name = _telegram_channel_name(url)
    if not name:
        return []
    req = urllib.request.Request(
        f"https://t.me/s/{name}",
        headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        page = resp.read().decode("utf-8", errors="replace")
    msgs = re.findall(
        r'<div class="tgme_widget_message[^"]*"[^>]*data-post="([^"]+)"(.*?)(?=<div class="tgme_widget_message[^"]*"[^>]*data-post=|\Z)',
        page, re.S,
    )
    out: List[Dict[str, str]] = []
    for post, body in msgs[-max(1, int(limit)):]:
        m = re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', body, re.S)
        text = ""
        if m:
            text = re.sub(r"<br\s*/?>", "\n", m.group(1), flags=re.I)
            text = re.sub(r"<[^>]+>", " ", text)
            text = _html.unescape(re.sub(r"[ \t]+", " ", text)).strip()
        if not text:
            text = "[Média / message sans texte]"
        first = text.splitlines()[0].strip() if text.splitlines() else text
        title = first if len(first) <= 140 else first[:137] + "…"
        out.append({"title": title, "url": f"https://t.me/{post}"})
    out.reverse()
    return out


def discover_feed(url: str, timeout: float = 8.0) -> str:
    """Try to find an RSS/Atom feed for a page URL. Returns '' if none found."""
    url = _normalize_source_url(url)
    if not url.startswith(("http://", "https://")):
        return ""
    if is_telegram_source(url):
        return url
    low = url.lower().split("?")[0]
    if low.endswith((".rss", ".xml", ".atom")) or "/feed" in low:
        return url
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; PrivateBrowser/0.1)"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ctype = (resp.headers.get("Content-Type") or "").lower()
            raw = resp.read(400000)
    except Exception:
        raw = b""
        ctype = ""
    if raw:
        text = raw.decode("utf-8", errors="replace")
        # direct feed
        if any(x in ctype for x in ("rss", "atom", "xml")) and text.lstrip().startswith(("<?xml", "<rss", "<feed")):
            return url
        for m in re.finditer(r"<link\b[^>]*>", text, re.I):
            tag = m.group(0)
            if not re.search(r"rel=[\"']alternate[\"']", tag, re.I):
                continue
            if not re.search(r"type=[\"']application/(?:rss|atom)\+xml[\"']", tag, re.I):
                continue
            hm = re.search(r"href=[\"']([^\"']+)[\"']", tag, re.I)
            if hm:
                return urllib.parse.urljoin(url, _html.unescape(hm.group(1)))
    # common fallbacks: page directory first, then site root
    parsed = urllib.parse.urlsplit(url)
    origin = f"{parsed.scheme}://{parsed.netloc}/"
    bases = [url.split("#")[0], origin]
    seen = set()
    for base in bases:
        for suffix in ("/feed", "/feed/", "/rss", "/rss.xml", "/feed.xml", "/atom.xml", "/index.xml"):
            cand = urllib.parse.urljoin(base if base.endswith("/") else base + "/", suffix.lstrip("/"))
            if cand in seen:
                continue
            seen.add(cand)
            try:
                req = urllib.request.Request(cand, headers={"User-Agent": "Mozilla/5.0 (compatible; PrivateBrowser/0.1)"})
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    ctype = (resp.headers.get("Content-Type") or "").lower()
                    head = resp.read(300).decode("utf-8", errors="replace").lstrip()
                if ("xml" in ctype or "rss" in ctype or "atom" in ctype) and head.startswith(("<?xml", "<rss", "<feed")):
                    return cand
            except Exception:
                continue
    return ""


def xml_root(data: bytes) -> ET.Element:
    """Racine d'un flux. S'il est mal formé (« & » ou « < » non échappé, entité HTML, caractère interdit), il est réparé puis relu."""
    try:
        return ET.fromstring(data)
    except (ET.ParseError, ValueError, LookupError) as e:
        first = e
    m = re.match(rb"\s*<\?xml[^>]*?encoding\s*=\s*[\"']([A-Za-z0-9._-]+)", data.removeprefix(b"\xef\xbb\xbf")[:200])
    try:
        text = data.decode(m.group(1).decode() if m else "utf-8", errors="replace")
    except LookupError:
        text = data.decode("utf-8", errors="replace")
    text = re.sub(r"[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", "", text).lstrip("\ufeff \t\r\n")
    text = re.sub(r"^<\?xml.*?\?>", "", text, flags=re.S)
    end = list(re.finditer(r"</(?:rss|feed|rdf:RDF)\s*>", text, flags=re.I))
    if end:
        text = text[:end[-1].end()]         # certains sites ajoutent du texte après la fin du flux

    def entity(m: re.Match) -> str:
        if m.group(1) in ("amp;", "lt;", "gt;", "quot;", "apos;"):
            return m.group(0)
        char = _html.unescape(m.group(0)) if m.group(1) else "&"
        return _html.escape(char)

    parts = re.split(r"(<!\[CDATA\[.*?\]\]>)", text, flags=re.S)
    for i in range(0, len(parts), 2):       # le contenu des CDATA est déjà du texte libre
        s = re.sub(r"&(#\d{1,7};|#[xX][0-9a-fA-F]{1,6};|[A-Za-z][A-Za-z0-9]{1,31};)?", entity, parts[i])
        parts[i] = re.sub(r"<(?![A-Za-z_/!?])", "&lt;", s)
    try:
        return ET.fromstring("".join(parts))
    except ET.ParseError:
        raise first from None


def fetch_feed(url: str, limit: int = 8, timeout: float = 10.0) -> List[Dict[str, str]]:
    if is_telegram_source(url):
        return fetch_telegram_channel(url, limit=limit, timeout=timeout)
    req = urllib.request.Request(url, headers={"User-Agent": "PrivateBrowser/0.1"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
    root = xml_root(data)
    items: List[Dict[str, str]] = []

    # RSS 2.0
    for item in root.findall(".//item"):
        title = _html.unescape((item.findtext("title") or "").strip())
        link = (item.findtext("link") or "").strip()
        if title and link:
            items.append({"title": title, "url": link})
        if len(items) >= limit:
            return items

    # Atom
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    for entry in root.findall(".//atom:entry", ns):
        title = _html.unescape((entry.findtext("atom:title", default="", namespaces=ns) or "").strip())
        link = ""
        for ln in entry.findall("atom:link", ns):
            href = (ln.attrib.get("href") or "").strip()
            rel = (ln.attrib.get("rel") or "alternate").strip()
            if href and rel in ("alternate", ""):
                link = href
                break
        if title and link:
            items.append({"title": title, "url": link})
        if len(items) >= limit:
            break
    return items
