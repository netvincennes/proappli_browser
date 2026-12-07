from __future__ import annotations

import json
import time
import urllib.request
from pathlib import Path
from typing import Dict, List, Tuple

from .blocker import normalize_domain

# Small built-in seed lists (can be extended / replaced by user updates).
BUILTIN_LISTS: Dict[str, str] = {
    "ads-trackers": "builtin:ads-trackers",
}

# A compact, practical starter set (domains). Users can update/extend via UI.
BUILTIN_DOMAINS: Dict[str, List[str]] = {
    "phishing-local": [
        # Small local seed; extend via updates/import. Keep empty-safe.
    ],
    "ads-trackers": [
        "doubleclick.net",
        "googleadservices.com",
        "googlesyndication.com",
        "google-analytics.com",
        "googletagmanager.com",
        "adservice.google.com",
        "facebook.net",
        "connect.facebook.net",
        "graph.facebook.com",
        "analytics.twitter.com",
        "ads-twitter.com",
        "bat.bing.com",
        "clarity.ms",
        "hotjar.com",
        "segment.io",
        "mixpanel.com",
        "sentry.io",
        "taboola.com",
        "outbrain.com",
        "criteo.com",
        "scorecardresearch.com",
        "newrelic.com",
        "quantserve.com",
        "matomo.cloud",
    ]
}


def _parse_hosts_or_domains(text: str) -> List[str]:
    out: List[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("!"):
            continue
        # ABP domain rule: ||domain^
        if line.startswith("||"):
            dom = line[2:].split("^", 1)[0].split("/", 1)[0]
            d = normalize_domain(dom)
            if d:
                out.append(d)
            continue
        # hosts line
        parts = line.split()
        if len(parts) >= 2 and parts[0] in {"0.0.0.0", "127.0.0.1", "::1"}:
            d = normalize_domain(parts[1])
            if d:
                out.append(d)
            continue
        # plain domain or URL
        if "/" in line or ":" in line:
            d = normalize_domain(line)
            if d:
                out.append(d)
            continue
        d = normalize_domain(line)
        if d and "." in d:
            out.append(d)
    return sorted(set(out))


def load_cached_list(path: Path) -> List[str]:
    if not path.exists():
        return []
    return _parse_hosts_or_domains(path.read_text(encoding="utf-8", errors="ignore"))


def save_cached_list(path: Path, domains: List[str], source: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    meta = f"# source: {source}\n# updated: {time.strftime('%Y-%m-%d %H:%M:%S')}\n" if source else ""
    body = "\n".join(sorted(set(domains)))
    path.write_text(meta + body + ("\n" if body else ""), encoding="utf-8")


def fetch_list(url: str, timeout: float = 15.0) -> List[str]:
    req = urllib.request.Request(url, headers={"User-Agent": "PrivateBrowser/0.1"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        text = resp.read().decode("utf-8", errors="ignore")
    return _parse_hosts_or_domains(text)


def update_list_from_url(url: str, cache_path: Path) -> Tuple[int, str]:
    domains = fetch_list(url)
    save_cached_list(cache_path, domains, source=url)
    return len(domains), url


def ensure_builtin_lists(cache_dir: Path) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True)
    for name, domains in BUILTIN_DOMAINS.items():
        p = cache_dir / f"{name}.txt"
        if not p.exists():
            save_cached_list(p, domains, source=BUILTIN_LISTS.get(name, "builtin"))


def load_enabled_lists(cache_dir: Path, enabled: List[str]) -> List[str]:
    ensure_builtin_lists(cache_dir)
    domains: List[str] = []
    for name in enabled:
        domains.extend(load_cached_list(cache_dir / f"{name}.txt"))
    return sorted(set(domains))


def list_catalog(cache_dir: Path) -> Dict[str, Dict[str, object]]:
    ensure_builtin_lists(cache_dir)
    catalog = {}
    for p in sorted(cache_dir.glob("*.txt")):
        name = p.stem
        domains = load_cached_list(p)
        catalog[name] = {"path": str(p), "count": len(domains)}
    return catalog
