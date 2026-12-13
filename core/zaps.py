from __future__ import annotations

"""Nostr zaps (NIP-57), receive/send preparation.

Security model:
- The app never stores wallet secrets.
- Sending a zap only prepares a signed zap request and a Lightning invoice.
- The user pays the invoice with their own wallet (QR / invoice), which is the
  explicit confirmation step.
"""

import json
import time
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

from core.nostr_nip import sign_event, _bech32_encode

USER_AGENT = "PrivateBrowser/0.1 (+local-first; privacy)"
DEFAULT_TIMEOUT = 12.0

# Relays advertised in the zap request so the recipient can publish the receipt.
ZAP_RELAYS = [
    "wss://relay.damus.io",
    "wss://nos.lol",
    "wss://relay.primal.net",
    "wss://nostr.wine",
]


def _norm(v: Any) -> str:
    return str(v or "").strip()


def _get_json(url: str, timeout: float = DEFAULT_TIMEOUT) -> Any:
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "application/json, text/plain, */*",
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    return json.loads(raw.decode("utf-8", errors="replace"))


def lud16_to_lnurl(lud16: str) -> str:
    lud16 = _norm(lud16)
    if "@" not in lud16 or lud16.count("@") != 1:
        raise ValueError("Adresse Lightning invalide (format nom@domaine).")
    name, domain = lud16.split("@", 1)
    name = name.strip()
    domain = domain.strip().lower()
    if not name or not domain or "." not in domain:
        raise ValueError("Adresse Lightning invalide (format nom@domaine).")
    return f"https://{domain}/.well-known/lnurlp/{urllib.parse.quote(name, safe='')}"


def _convertbits(data: bytes, frombits: int, tobits: int, pad: bool = True) -> List[int]:
    acc = 0
    bits = 0
    ret: List[int] = []
    maxv = (1 << tobits) - 1
    for value in data:
        if value < 0 or (value >> frombits):
            raise ValueError("invalid data")
        acc = (acc << frombits) | value
        bits += frombits
        while bits >= tobits:
            bits -= tobits
            ret.append((acc >> bits) & maxv)
    if pad:
        if bits:
            ret.append((acc << (tobits - bits)) & maxv)
    elif bits >= frombits or ((acc << (tobits - bits)) & maxv):
        raise ValueError("invalid padding")
    return ret


def lnurl_encode(url: str) -> str:
    """LUD-01 bech32 encoding of an https LNURL."""
    return _bech32_encode("lnurl", _convertbits(url.encode("utf-8"), 8, 5, True))


def fetch_pay_request(lud16: str, timeout: float = DEFAULT_TIMEOUT) -> Dict[str, Any]:
    url = lud16_to_lnurl(lud16)
    data = _get_json(url, timeout=timeout)
    if not isinstance(data, dict) or _norm(data.get("tag")) != "payRequest":
        raise ValueError("Le wallet du destinataire ne renvoie pas une demande de paiement Lightning valide.")
    if not _norm(data.get("callback")):
        raise ValueError("Réponse Lightning incomplète (callback manquant).")
    return data


def build_zap_request(
    privhex: str,
    pubhex: str,
    recipient_pubhex: str,
    amount_msat: int,
    comment: str = "",
    lud16: str = "",
    relays: Optional[List[str]] = None,
    event_id: str = "",
) -> Dict[str, Any]:
    privhex = _norm(privhex)
    pubhex = _norm(pubhex).lower()
    recipient_pubhex = _norm(recipient_pubhex).lower()
    if not privhex or not pubhex:
        raise ValueError("Clé privée Nostr absente : impossible de signer le zap.")
    if len(recipient_pubhex) != 64:
        raise ValueError("Destinataire Nostr invalide.")
    amount_msat = int(amount_msat)
    if amount_msat <= 0:
        raise ValueError("Montant de zap invalide.")
    if not lud16:
        raise ValueError("Adresse Lightning du destinataire absente.")
    lnurl = lnurl_encode(lud16_to_lnurl(lud16))
    tags: List[List[str]] = [
        ["relays", *(relays or ZAP_RELAYS)],
        ["amount", str(amount_msat)],
        ["lnurl", lnurl],
        ["p", recipient_pubhex],
    ]
    if event_id:
        tags.append(["e", _norm(event_id)])
    ev = {
        "pubkey": pubhex,
        "created_at": int(time.time()),
        "kind": 9734,
        "tags": tags,
        "content": (comment or "").strip()[:280],
    }
    return sign_event(ev, privhex, pubhex)


def request_zap_invoice(pay_request: Dict[str, Any], zap_request: Dict[str, Any], amount_msat: int) -> Dict[str, Any]:
    callback = _norm(pay_request.get("callback"))
    if not callback:
        raise ValueError("Callback Lightning manquant.")
    lnurl = ""
    for tag in (zap_request.get("tags") or []):
        if tag and tag[0] == "lnurl" and len(tag) > 1:
            lnurl = _norm(tag[1])
            break
    params = {
        "amount": str(int(amount_msat)),
        "nostr": json.dumps(zap_request, ensure_ascii=False, separators=(",", ":")),
    }
    if lnurl:
        params["lnurl"] = lnurl
    sep = "&" if "?" in callback else "?"
    url = callback + sep + urllib.parse.urlencode(params)
    data = _get_json(url, timeout=DEFAULT_TIMEOUT)
    if not isinstance(data, dict):
        raise ValueError("Réponse de facture invalide.")
    if _norm(data.get("status")).upper() == "ERROR":
        raise ValueError(_norm(data.get("reason")) or "Le wallet du destinataire a refusé la demande de zap.")
    pr = _norm(data.get("pr"))
    if not pr:
        raise ValueError("Aucune facture Lightning retournée.")
    return data


def prepare_zap(
    lud16: str,
    sender_privhex: str,
    sender_pubhex: str,
    recipient_pubhex: str,
    amount_sats: int,
    comment: str = "",
    event_id: str = "",
) -> Dict[str, Any]:
    """Prepare a NIP-57 zap: signed request + invoice. No payment is made here."""
    amount_msat = int(amount_sats) * 1000
    if amount_msat <= 0:
        raise ValueError("Montant invalide.")
    pay = fetch_pay_request(lud16)
    if not bool(pay.get("allowsNostr")):
        raise ValueError("Ce wallet ne prend pas en charge les zaps NIP-57 (allowsNostr=false).")
    min_send = int(pay.get("minSendable") or 0)
    max_send = int(pay.get("maxSendable") or 0)
    if min_send and amount_msat < min_send:
        raise ValueError(f"Montant trop petit : minimum {max(1, min_send // 1000)} sats.")
    if max_send and amount_msat > max_send:
        raise ValueError(f"Montant trop grand : maximum {max_send // 1000} sats.")
    zap_request = build_zap_request(
        sender_privhex,
        sender_pubhex,
        recipient_pubhex,
        amount_msat,
        comment=comment,
        lud16=lud16,
        event_id=event_id,
    )
    invoice = request_zap_invoice(pay, zap_request, amount_msat)
    return {
        "ok": True,
        "lud16": lud16,
        "amount_sats": int(amount_sats),
        "amount_msat": amount_msat,
        "zap_request": zap_request,
        "invoice": _norm(invoice.get("pr")),
        "verify": _norm(invoice.get("verify")),
        "callback": _norm(pay.get("callback")),
    }
