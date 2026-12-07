from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, List, Optional
from urllib.parse import urlparse


def normalize_domain(value: str) -> str:
    v = value.strip().lower()
    if not v or v.startswith("#") or v.startswith("!"):
        return ""
    if v.startswith("||"):
        v = v[2:]
        v = v.split("^", 1)[0]
    if v.startswith("http://") or v.startswith("https://"):
        v = urlparse(v).hostname or ""
    if v.startswith("*."):
        v = v[2:]
    v = v.split("/", 1)[0].split(":", 1)[0]
    return v.strip(".")


def _normalize_domain(value: str) -> str:
    return normalize_domain(value)


def _host_matches(host: str, rules_set: set) -> Optional[str]:
    host = host.lower().strip(".")
    if not host:
        return None
    parts = host.split(".")
    # check exact and parent domains: sub.example.com -> sub.example.com, example.com
    for i in range(len(parts) - 1):
        candidate = ".".join(parts[i:])
        if candidate in rules_set:
            return candidate
    return None


@dataclass
class BlockDecision:
    blocked: bool
    reason: str = ""
    matched_rule: Optional[str] = None


@dataclass
class Blocker:
    blacklist: List[str] = field(default_factory=list)
    whitelist: List[str] = field(default_factory=list)
    _blackset: set = field(default_factory=set, repr=False)
    _whiteset: set = field(default_factory=set, repr=False)

    @classmethod
    def from_lists(cls, blacklist: Iterable[str], whitelist: Iterable[str]) -> "Blocker":
        bl = sorted({d for d in (_normalize_domain(x) for x in blacklist) if d})
        wl = sorted({d for d in (_normalize_domain(x) for x in whitelist) if d})
        return cls(blacklist=bl, whitelist=wl, _blackset=set(bl), _whiteset=set(wl))

    def _refresh_sets(self):
        self._blackset = set(self.blacklist)
        self._whiteset = set(self.whitelist)

    def add_to_blacklist(self, domain: str) -> None:
        d = _normalize_domain(domain)
        if d and d not in self._blackset:
            self.blacklist.append(d)
            self.blacklist.sort()
            self._refresh_sets()

    def add_to_whitelist(self, domain: str) -> None:
        d = _normalize_domain(domain)
        if d and d not in self._whiteset:
            self.whitelist.append(d)
            self.whitelist.sort()
            self._refresh_sets()

    def remove_from_blacklist(self, domain: str) -> None:
        d = _normalize_domain(domain)
        self.blacklist = [x for x in self.blacklist if x != d]
        self._refresh_sets()

    def remove_from_whitelist(self, domain: str) -> None:
        d = _normalize_domain(domain)
        self.whitelist = [x for x in self.whitelist if x != d]
        self._refresh_sets()

    def check_url(self, url: str) -> BlockDecision:
        host = (urlparse(url).hostname or "").lower().strip(".")
        if not host:
            return BlockDecision(False, "no-host")
        rule = _host_matches(host, self._whiteset)
        if rule:
            return BlockDecision(False, "whitelisted", rule)
        rule = _host_matches(host, self._blackset)
        if rule:
            return BlockDecision(True, "blacklisted", rule)
        return BlockDecision(False, "allowed")

    def check_host(self, host: str) -> BlockDecision:
        return self.check_url(f"https://{host}/")


def load_list_file(path: Path) -> List[str]:
    if not path.exists():
        return []
    items: List[str] = []
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("!"):
            continue
        # hosts format: 0.0.0.0 domain
        parts = line.split()
        if len(parts) >= 2 and parts[0] in {"0.0.0.0", "127.0.0.1", "::1"}:
            items.append(parts[1])
        else:
            items.append(line)
    return sorted({d for d in (normalize_domain(x) for x in items) if d})


def save_list_file(path: Path, domains: Iterable[str], header: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines: List[str] = []
    if header:
        lines.extend(header.rstrip().splitlines())
    seen = set()
    for d in sorted({normalize_domain(x) for x in domains if normalize_domain(x)}):
        if d in seen:
            continue
        seen.add(d)
        lines.append(d)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def domain_from_url(url: str) -> str:
    return normalize_domain(urlparse(url).hostname or url)
