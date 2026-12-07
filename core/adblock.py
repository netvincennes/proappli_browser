from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Iterable, List

from .blocker import _normalize_domain


def _domain_to_regex(domain: str) -> str:
    d = re.escape(domain.lower().strip("."))
    # match scheme://<subdomains.>domain/
    return r"^[^:]+://+([^/:]+\.)?" + d + r"[:/]"


def build_content_filter_rules(blacklist: Iterable[str], whitelist: Iterable[str]) -> List[dict]:
    """Build WebKit UserContentFilter rules (WebKit content blocker JSON)."""
    rules: List[dict] = []
    bl = sorted({d for d in (_normalize_domain(x) for x in blacklist) if d})
    wl = sorted({d for d in (_normalize_domain(x) for x in whitelist) if d})

    # Whitelist exceptions first (higher intent). WebKit applies rules in order.
    for domain in wl:
        rules.append(
            {
                "trigger": {"url-filter": _domain_to_regex(domain)},
                "action": {"type": "ignore-previous-rules"},
            }
        )

    for domain in bl:
        # block loads to known tracker/ad domains (first and third party)
        rules.append(
            {
                "trigger": {"url-filter": _domain_to_regex(domain)},
                "action": {"type": "block"},
            }
        )

    # Avoid duplicate block rules by collapsing (simple pass)
    seen = set()
    uniq = []
    for r in rules:
        key = json.dumps(r, sort_keys=True)
        if key in seen:
            continue
        seen.add(key)
        uniq.append(r)
    return uniq


def rules_json(blacklist: Iterable[str], whitelist: Iterable[str]) -> str:
    return json.dumps(build_content_filter_rules(blacklist, whitelist), ensure_ascii=False)


def write_rules_file(path: Path, blacklist: Iterable[str], whitelist: Iterable[str]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(rules_json(blacklist, whitelist), encoding="utf-8")
    return path
