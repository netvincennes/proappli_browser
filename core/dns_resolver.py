from __future__ import annotations

import json
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import List, Optional


@dataclass
class DnsResult:
    name: str
    addresses: List[str]
    blocked: bool = False
    source: str = "doh"


class DohResolver:
    """Minimal DoH resolver (RFC8484 JSON API) used by the core.

    Note: WebKitGTK performs its own resolution; this resolver is used for
    application-level checks and can be reused by future platform UIs.
    """

    def __init__(self, endpoint: str, timeout: float = 5.0):
        self.endpoint = endpoint
        self.timeout = timeout

    def resolve(self, name: str, type_: str = "A") -> DnsResult:
        query = urllib.parse.urlencode({"name": name, "type": type_})
        url = f"{self.endpoint}?{query}"
        req = urllib.request.Request(url, headers={"Accept": "application/dns-json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except Exception:
            return DnsResult(name=name, addresses=[], blocked=False, source="doh-error")

        answers = payload.get("Answer", []) or []
        addresses = [a.get("data") for a in answers if a.get("data")]
        # AdGuard DNS returns 0.0.0.0 / :: for blocked domains on some profiles
        blocked = any(a in {"0.0.0.0", "::", "0.0.0.0.0"} for a in addresses)
        return DnsResult(name=name, addresses=addresses, blocked=blocked, source="doh")

    def is_blocked(self, name: str) -> Optional[bool]:
        res = self.resolve(name, "A")
        if res.source == "doh-error":
            return None
        if res.blocked:
            return True
        # If no answer but query succeeded, treat as unknown/not-blocked here.
        return False
