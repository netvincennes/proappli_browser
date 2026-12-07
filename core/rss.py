from __future__ import annotations

import json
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


def add_feed(base_dir: Path, name: str, url: str) -> None:
    feeds = load_feeds(base_dir)
    url = (url or "").strip()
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


def fetch_feed(url: str, limit: int = 8, timeout: float = 10.0) -> List[Dict[str, str]]:
    req = urllib.request.Request(url, headers={"User-Agent": "PrivateBrowser/0.1"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
    root = ET.fromstring(data)
    items: List[Dict[str, str]] = []

    # RSS 2.0
    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        if title and link:
            items.append({"title": title, "url": link})
        if len(items) >= limit:
            return items

    # Atom
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    for entry in root.findall(".//atom:entry", ns):
        title = (entry.findtext("atom:title", default="", namespaces=ns) or "").strip()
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
