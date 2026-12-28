from __future__ import annotations

"""Minimal Nostr helpers for Private Browser (NIP-01/NIP-07/NIP-19).

- Real secp256k1 keypair generation
- BIP-340 Schnorr signatures for event signing
- NIP-19 bech32 npub/nsec encode/decode
- NIP-01 event id/signature

No third-party deps; uses Python stdlib + hashlib.
"""

from dataclasses import dataclass
import hashlib
import json
import os
import secrets
from typing import Any

# ---- bech32 (BIP-0173) minimal ----
_CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


def _bech32_polymod(values):
    gen = [0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3]
    chk = 1
    for v in values:
        b = chk >> 25
        chk = ((chk & 0x1ffffff) << 5) ^ v
        for i in range(5):
            chk ^= gen[i] if ((b >> i) & 1) else 0
    return chk


def _bech32_hrp_expand(hrp):
    return [ord(x) >> 5 for x in hrp] + [0] + [ord(x) & 31 for x in hrp]


def _bech32_create_checksum(hrp, data):
    values = _bech32_hrp_expand(hrp) + data
    polymod = _bech32_polymod(values + [0, 0, 0, 0, 0, 0]) ^ 1
    return [(polymod >> 5 * (5 - i)) & 31 for i in range(6)]


def _bech32_encode(hrp, data):
    combined = data + _bech32_create_checksum(hrp, data)
    return hrp + '1' + ''.join(_CHARSET[d] for d in combined)


def _bech32_decode(bech):
    if not bech or any(ord(x) < 33 or ord(x) > 126 for x in bech):
        return None, None
    bech = bech.lower()
    pos = bech.rfind('1')
    if pos < 1 or pos + 7 > len(bech) or len(bech) > 90:
        return None, None
    if not all(c in _CHARSET for c in bech[pos + 1:]):
        return None, None
    hrp = bech[:pos]
    data = [_CHARSET.find(x) for x in bech[pos + 1:]]
    if _bech32_polymod(_bech32_hrp_expand(hrp) + data) != 1:
        return None, None
    return hrp, data[:-6]


def _convertbits(data, frombits, tobits, pad=True):
    acc = 0
    bits = 0
    ret = []
    maxv = (1 << tobits) - 1
    max_acc = (1 << (frombits + tobits - 1)) - 1
    for value in data:
        if value < 0 or (value >> frombits):
            return None
        acc = ((acc << frombits) | value) & max_acc
        bits += frombits
        while bits >= tobits:
            bits -= tobits
            ret.append((acc >> bits) & maxv)
    if pad:
        if bits:
            ret.append((acc << (tobits - bits)) & maxv)
    elif bits >= frombits or ((acc << (tobits - bits)) & maxv):
        return None
    return ret


def nip19_encode(hrp: str, raw: bytes) -> str:
    data = _convertbits(list(raw), 8, 5)
    if data is None:
        raise ValueError('convertbits failed')
    return _bech32_encode(hrp, data)


def nip19_decode(value: str) -> tuple[str, bytes]:
    hrp, data = _bech32_decode((value or '').strip())
    if hrp is None or data is None:
        raise ValueError('invalid bech32')
    # bech32 words are 5-bit; convert to 8-bit bytes
    raw = _convertbits(data, 5, 8, False)
    if raw is None:
        raise ValueError('invalid payload')
    return hrp, bytes(raw)


# ---- secp256k1 BIP340 schnorr (minimal) ----
# Curve params
P = 2**256 - 2**32 - 977
N = 0xFFFFFFFF_FFFFFFFF_FFFFFFFF_FFFFFFFE_BAAEDCE6_AF48A03B_BFD25E8C_D0364141
G = (0x79BE667E_F9DCBBAC_55A06295_CE870B07_029BFCDB_2DCE28D9_59F2815B_16F81798,
     0x483ADA77_26A3C465_5DA4FBFC_0E1108A8_FD17B448_A6855419_9C47D08F_FB10D4B8)


def _inv(a, m=P):
    return pow(a % m, m - 2, m)


def _is_on_curve(pt):
    if pt is None:
        return True
    x, y = pt
    return (y * y - x * x * x - 7) % P == 0


def _point_add(a, b):
    if a is None:
        return b
    if b is None:
        return a
    x1, y1 = a
    x2, y2 = b
    if x1 == x2:
        if y1 != y2:
            return None
        lam = (3 * x1 * x1 * _inv(2 * y1)) % P
    else:
        lam = ((y2 - y1) * _inv(x2 - x1)) % P
    x3 = (lam * lam - x1 - x2) % P
    y3 = (lam * (x1 - x3) - y1) % P
    return (x3, y3)


def _point_mul(k, pt):
    res = None
    addend = pt
    k = k % N
    while k:
        if k & 1:
            res = _point_add(res, addend)
        addend = _point_add(addend, addend)
        k >>= 1
    return res


def _x(pt):
    return pt[0]


def _has_even_y(pt):
    return pt[1] % 2 == 0


def _bytes_from_int(x):
    return int(x).to_bytes(32, 'big')


def _int(b):
    return int.from_bytes(b, 'big')


def _tagged_hash(tag: str, msg: bytes) -> bytes:
    th = hashlib.sha256(tag.encode()).digest()
    return hashlib.sha256(th + th + msg).digest()


def _lift_x(x):
    if x >= P:
        return None
    y_sq = (pow(x, 3, P) + 7) % P
    y = pow(y_sq, (P + 1) // 4, P)
    if pow(y, 2, P) != y_sq:
        return None
    if y % 2 != 0:
        y = P - y
    return (x, y)


def pubkey_from_priv(priv: bytes) -> bytes:
    d = _int(priv)
    if d <= 0 or d >= N:
        raise ValueError('invalid private key')
    Pk = _point_mul(d, G)
    if Pk is None:
        raise ValueError('invalid private key')
    return _bytes_from_int(_x(Pk))


def is_valid_privkey_hex(hexkey: str) -> bool:
    try:
        b = bytes.fromhex((hexkey or '').strip())
        d = _int(b)
        return len(b) == 32 and 0 < d < N
    except Exception:
        return False


def is_valid_pubkey_hex(hexkey: str) -> bool:
    try:
        b = bytes.fromhex((hexkey or '').strip())
        if len(b) == 32:
            return _lift_x(_int(b)) is not None
        if len(b) == 33 and b[0] in (2, 3):
            return _lift_x(_int(b[1:])) is not None
        return False
    except Exception:
        return False


def normalize_pubkey_hex(hexkey: str) -> str:
    b = bytes.fromhex((hexkey or '').strip())
    if len(b) == 32:
        if _lift_x(_int(b)) is None:
            raise ValueError('invalid x-only pubkey')
        return b.hex()
    if len(b) == 33 and b[0] in (2, 3):
        x = b[1:]
        if _lift_x(_int(x)) is None:
            raise ValueError('invalid compressed pubkey')
        return x.hex()
    raise ValueError('unsupported pubkey format')


def generate_privkey_hex() -> str:
    while True:
        b = secrets.token_bytes(32)
        d = _int(b)
        if 0 < d < N:
            return b.hex()


def keypair_hex() -> tuple[str, str]:
    sk = generate_privkey_hex()
    pk = pubkey_from_priv(bytes.fromhex(sk)).hex()
    return sk, pk


def keypair_nip19() -> tuple[str, str, str, str]:
    sk_hex, pk_hex = keypair_hex()
    return nip19_encode('nsec', bytes.fromhex(sk_hex)), nip19_encode('npub', bytes.fromhex(pk_hex)), sk_hex, pk_hex


def _as_32bytes(raw) -> bytes:
    # bech32 convertbits may return list[int] or bytes-like depending on impl.
    if isinstance(raw, (bytes, bytearray)):
        b = bytes(raw)
    elif isinstance(raw, list):
        b = bytes(raw)
    else:
        b = bytes(raw)
    return b


def privhex_from_nsec(nsec: str) -> str:
    hrp, raw = nip19_decode((nsec or '').strip())
    b = _as_32bytes(raw)
    if hrp != 'nsec' or len(b) != 32:
        raise ValueError('not an nsec')
    return b.hex()


def pubhex_from_npub(npub: str) -> str:
    hrp, raw = nip19_decode((npub or '').strip())
    b = _as_32bytes(raw)
    if hrp != 'npub' or len(b) != 32:
        raise ValueError('not an npub')
    return b.hex()


def _parse_tlv(raw: bytes) -> dict[int, list[bytes]]:
    out: dict[int, list[bytes]] = {}
    i = 0
    while i + 2 <= len(raw):
        t = raw[i]
        l = raw[i + 1]
        i += 2
        if i + l > len(raw):
            break
        out.setdefault(t, []).append(raw[i:i + l])
        i += l
    return out


def pubhex_from_nprofile(nprofile: str) -> str:
    hrp, raw = nip19_decode((nprofile or '').strip())
    b = _as_32bytes(raw)
    if hrp != 'nprofile':
        raise ValueError('not an nprofile')
    tlv = _parse_tlv(b)
    vals = tlv.get(0) or []
    if not vals or len(vals[0]) != 32:
        raise ValueError('nprofile missing pubkey')
    return vals[0].hex()


def find_address(text: str) -> str:
    """Première adresse valide (npub ou nprofile) d'un texte quelconque : un SMS, un e-mail, un lien nostr:. '' sinon."""
    import re
    for t in (str(text or ''), re.sub(r'[\s>]+', '', str(text or ''))):      # une messagerie a pu couper l'adresse en deux lignes
        for m in re.finditer(r'npub1[02-9ac-hj-np-z]{58}|nprofile1[02-9ac-hj-np-z]{50,}', t, re.I):
            try:
                pubhex_from_any(m[0].lower())
                return m[0].lower()
            except Exception:
                continue
    return ''


def pubhex_from_any(value: str) -> str:
    v = (value or '').strip()
    if not v:
        raise ValueError('valeur vide')
    # strip nostr: URI
    if v.lower().startswith('nostr:'):
        v = v[6:].strip()
    # remove spaces/newlines
    v = ''.join(v.split())
    low = v.lower()
    if low.startswith('npub1'):
        return pubhex_from_npub(v)
    if low.startswith('nprofile1'):
        return pubhex_from_nprofile(v)
    # hex (x-only 32 bytes or compressed 33 bytes)
    return normalize_pubkey_hex(v)


def ensure_nostr_keys(npub: str = '', nsec: str = '') -> tuple[str, str, str, str]:
    """Return (npub, nsec, privhex, pubhex). Generate if missing/invalid."""
    sk_hex = ''
    pk_hex = ''
    try:
        if nsec:
            sk_hex = privhex_from_nsec(nsec)
    except Exception:
        sk_hex = ''
    try:
        if npub:
            pk_hex = pubhex_from_npub(npub)
    except Exception:
        pk_hex = ''
    if sk_hex and not is_valid_privkey_hex(sk_hex):
        sk_hex = ''
    if pk_hex:
        try:
            pk_hex = normalize_pubkey_hex(pk_hex)
        except Exception:
            pk_hex = ''
    if sk_hex:
        derived = pubkey_from_priv(bytes.fromhex(sk_hex)).hex()
        if pk_hex and pk_hex != derived:
            # trust private key
            pk_hex = derived
        else:
            pk_hex = derived
    elif pk_hex:
        # public only: cannot sign
        pass
    else:
        sk_hex, pk_hex = keypair_hex()
    nsec_out = nip19_encode('nsec', bytes.fromhex(sk_hex)) if sk_hex else ''
    npub_out = nip19_encode('npub', bytes.fromhex(pk_hex)) if pk_hex else ''
    return npub_out, nsec_out, sk_hex, pk_hex


def schnorr_sign(msg32: bytes, priv32: bytes, aux_rand: bytes | None = None) -> bytes:
    if len(msg32) != 32 or len(priv32) != 32:
        raise ValueError('msg and priv must be 32 bytes')
    d0 = _int(priv32)
    if d0 <= 0 or d0 >= N:
        raise ValueError('invalid private key')
    Pk = _point_mul(d0, G)
    if Pk is None:
        raise ValueError('invalid private key')
    d = d0 if _has_even_y(Pk) else (N - d0)
    t = bytes((a ^ b) for a, b in zip(_bytes_from_int(d), _tagged_hash('BIP0340/aux', aux_rand or secrets.token_bytes(32))))
    k0 = _int(_tagged_hash('BIP0340/nonce', t + _bytes_from_int(_x(Pk)) + msg32)) % N
    if k0 == 0:
        raise ValueError('nonce is zero')
    R = _point_mul(k0, G)
    if R is None:
        raise ValueError('R is infinity')
    k = k0 if _has_even_y(R) else (N - k0)
    e = _int(_tagged_hash('BIP0340/challenge', _bytes_from_int(_x(R)) + _bytes_from_int(_x(Pk)) + msg32)) % N
    sig = _bytes_from_int(_x(R)) + _bytes_from_int((k + e * d) % N)
    # optional verify
    if not schnorr_verify(msg32, _bytes_from_int(_x(Pk)), sig):
        raise ValueError('signature verification failed')
    return sig


def schnorr_verify(msg32: bytes, pub32: bytes, sig64: bytes) -> bool:
    try:
        if len(msg32) != 32 or len(pub32) != 32 or len(sig64) != 64:
            return False
        Pk = _lift_x(_int(pub32))
        if Pk is None:
            return False
        r = _int(sig64[:32])
        s = _int(sig64[32:])
        if r >= P or s >= N:
            return False
        e = _int(_tagged_hash('BIP0340/challenge', sig64[:32] + pub32 + msg32)) % N
        R = _point_add(_point_mul(s, G), _point_mul((N - e) % N, Pk))
        if R is None or (not _has_even_y(R)) or _x(R) != r:
            return False
        return True
    except Exception:
        return False


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def event_id_hex(event: dict) -> str:
    payload = [
        0,
        event.get('pubkey', ''),
        int(event.get('created_at', 0)),
        int(event.get('kind', 0)),
        event.get('tags', []) or [],
        event.get('content', '') or '',
    ]
    raw = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode()
    return sha256_hex(raw)


def sign_event(event: dict, privhex: str, pubhex: str) -> dict:
    ev = dict(event or {})
    ev['pubkey'] = pubhex
    ev.setdefault('created_at', int(__import__('time').time()))
    ev.setdefault('kind', 1)
    ev.setdefault('tags', [])
    ev.setdefault('content', '')
    ev['id'] = event_id_hex(ev)
    sig = schnorr_sign(bytes.fromhex(ev['id']), bytes.fromhex(privhex)).hex()
    ev['sig'] = sig
    return ev
