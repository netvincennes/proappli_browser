from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# Common tracking params (simple, safe-to-remove list)
TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "utm_id", "utm_source_platform", "utm_creative_format", "utm_marketing_tactic",
    "gclid", "dclid", "gbraid", "wbraid", "fbclid", "msclkid", "twclid", "igshid",
    "mc_cid", "mc_eid", "mkt_tok", "yclid", "_hsenc", "_hsmi", "vero_id",
    "oly_anon_id", "oly_enc_id", "rb_clickid", "s_cid", "si",
}

TRACKING_PREFIXES = ("utm_",)


def clean_url(url: str) -> str:
    try:
        parts = urlsplit(url)
    except Exception:
        return url
    if not parts.scheme.startswith("http"):
        return url
    q = parse_qsl(parts.query, keep_blank_values=True)
    kept = []
    changed = False
    for k, v in q:
        lk = k.lower()
        if lk in TRACKING_PARAMS or any(lk.startswith(p) for p in TRACKING_PREFIXES):
            changed = True
            continue
        kept.append((k, v))
    if not changed:
        return url
    new_query = urlencode(kept, doseq=True)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, new_query, parts.fragment))
