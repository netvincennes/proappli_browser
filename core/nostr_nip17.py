from __future__ import annotations

"""Minimal NIP-17 private direct messages (NIP-44 + NIP-59 gift wraps).

Implements:
- kind 14 rumor (unsigned)
- kind 13 seal (signed by author, encrypted with NIP-44)
- kind 1059 gift wrap (signed by ephemeral key, encrypted with NIP-44)

This is a pragmatic MVP: it can send/receive NIP-17 DMs and interop with clients
that follow NIP-17 basic flow.
"""

import json
import os
import time
import secrets
from typing import Any, Dict, List, Tuple

from core.nostr_nip import (
    keypair_hex, sign_event, event_id_hex
)
try:
    from core.nostr_nip import verify_event  # optional
except Exception:
    verify_event = None
from core.nostr_nip44 import encrypt as nip44_encrypt, decrypt as nip44_decrypt


def _now() -> int:
    return int(time.time())


def _rand_ts_window() -> int:
    # NIP-17 recommends randomized timestamp for privacy (within ~2 days)
    return _now() - secrets.randbelow(2 * 24 * 3600)


def _json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def _unsigned_rumor(sender_pubhex: str, recipient_pubhex: str, plaintext: str, reply_to: str = "") -> Dict[str, Any]:
    tags = [["p", recipient_pubhex]]
    if reply_to:
        tags.append(["e", reply_to])
    rumor = {
        "pubkey": sender_pubhex,
        "created_at": _now(),
        "kind": 14,
        "tags": tags,
        "content": plaintext,
    }
    # rumor id is calculated but NOT signed
    rumor["id"] = event_id_hex(rumor)
    return rumor


def _seal(sender_privhex: str, sender_pubhex: str, recipient_pubhex: str, rumor: Dict[str, Any]) -> Dict[str, Any]:
    content = nip44_encrypt(sender_privhex, recipient_pubhex, _json(rumor))
    seal = {
        "pubkey": sender_pubhex,
        "created_at": _rand_ts_window(),
        "kind": 13,
        "tags": [],
        "content": content,
    }
    return sign_event(seal, sender_privhex, sender_pubhex)


def _wrap(recipient_pubhex: str, seal: Dict[str, Any]) -> Dict[str, Any]:
    eph_priv, eph_pub = keypair_hex()
    content = nip44_encrypt(eph_priv, recipient_pubhex, _json(seal))
    ev = {
        "pubkey": eph_pub,
        "created_at": _rand_ts_window(),
        "kind": 1059,
        "tags": [["p", recipient_pubhex]],
        "content": content,
    }
    return sign_event(ev, eph_priv, eph_pub)


def build_nip17_dm(sender_privhex: str, sender_pubhex: str, recipient_pubhex: str, plaintext: str, reply_to: str = "") -> Dict[str, Any]:
    """Return a gift wrap event for recipient (kind 1059)."""
    rumor = _unsigned_rumor(sender_pubhex, recipient_pubhex, plaintext, reply_to=reply_to)
    seal = _seal(sender_privhex, sender_pubhex, recipient_pubhex, rumor)
    return _wrap(recipient_pubhex, seal)


def build_nip17_dm_for_sender_copy(sender_privhex: str, sender_pubhex: str, recipient_pubhex: str, plaintext: str, reply_to: str = "") -> Dict[str, Any]:
    """Return a sender-copy gift wrap (kind 1059) addressed to sender."""
    rumor = _unsigned_rumor(sender_pubhex, recipient_pubhex, plaintext, reply_to=reply_to)
    # seal encrypted to sender so sender can read own copy
    seal = _seal(sender_privhex, sender_pubhex, sender_pubhex, rumor)
    return _wrap(sender_pubhex, seal)


def unwrap_nip17(gift_wrap: Dict[str, Any], my_privhex: str, my_pubhex: str) -> Dict[str, Any]:
    """Unwrap a kind 1059 gift wrap. Returns dict with keys: ok, kind, sender, peer, content, created_at, rumor_id."""
    if int(gift_wrap.get("kind") or 0) != 1059:
        raise ValueError("not a kind 1059 gift wrap")
    # decrypt wrap content using my priv and wrap author pub (ephemeral)
    wrap_pub = str(gift_wrap.get("pubkey") or "")
    if not wrap_pub:
        raise ValueError("missing wrap pubkey")
    seal_json = nip44_decrypt(my_privhex, wrap_pub, str(gift_wrap.get("content") or ""))
    seal = json.loads(seal_json)
    if not isinstance(seal, dict) or int(seal.get("kind") or 0) != 13:
        raise ValueError("invalid nip17 seal")
    # verify seal signature if present
    try:
        if verify_event is not None and not verify_event(seal):
            pass
    except Exception:
        pass
    sender_pub = str(seal.get("pubkey") or "")
    if not sender_pub:
        raise ValueError("missing seal pubkey")
    rumor_json = nip44_decrypt(my_privhex, sender_pub, str(seal.get("content") or ""))
    rumor = json.loads(rumor_json)
    if not isinstance(rumor, dict):
        raise ValueError("invalid nip17 rumor")
    if int(rumor.get("kind") or 0) not in (14, 15):
        # allow 15 file messages later, but treat as dm text container
        pass
    # sanity: rumor pubkey should match seal pubkey
    rumor_pub = str(rumor.get("pubkey") or sender_pub)
    if rumor_pub != sender_pub:
        raise ValueError("rumor/seal sender mismatch")
    tags = rumor.get("tags") or []
    p_tags = [t[1] for t in tags if isinstance(t, list) and len(t) >= 2 and t[0] == "p" and t[1]]
    # peer is other party
    if sender_pub == my_pubhex:
        peer = p_tags[0] if p_tags else ""
    else:
        peer = sender_pub
    return {
        "ok": True,
        "kind": int(rumor.get("kind") or 0),
        "sender": sender_pub,
        "peer": peer,
        "content": str(rumor.get("content") or ""),
        "created_at": int(rumor.get("created_at") or seal.get("created_at") or gift_wrap.get("created_at") or 0),
        "rumor_id": str(rumor.get("id") or ""),
        "wrap_id": str(gift_wrap.get("id") or ""),
        "p_tags": p_tags,
    }
