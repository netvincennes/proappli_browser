from __future__ import annotations

"""NIP-44 v2 encryption/decryption (minimal).

Spec: https://github.com/nostr-protocol/nips/blob/master/44.md
- conversation key: HKDF-extract(sha256, ikm=shared_x, salt="nip44-v2")
- message keys: HKDF-expand(sha256, prk=conv_key, info=nonce, L=76)
- chacha20 (IETF, RFC 8439): key 32, nonce 12, counter starts at 0
- padding per spec
- MAC = HMAC-SHA256(hmac_key, nonce || ciphertext)
"""

import base64
import hashlib
import hmac
import math
import os
import struct
from typing import Tuple

from core.nostr_nip import _int, _bytes_from_int, _point_mul, _lift_x, N


def _shared_secret_x(privhex: str, pubhex: str) -> bytes:
    pub = _lift_x(_int(bytes.fromhex(pubhex)))
    if pub is None:
        raise ValueError('invalid pubkey')
    d = _int(bytes.fromhex(privhex))
    if d <= 0 or d >= N:
        raise ValueError('invalid privkey')
    shared = _point_mul(d, pub)
    if shared is None:
        raise ValueError('invalid shared point')
    return _bytes_from_int(shared[0])


def _hkdf_extract(salt: bytes, ikm: bytes) -> bytes:
    return hmac.new(salt, ikm, hashlib.sha256).digest()


def _hkdf_expand(prk: bytes, info: bytes, length: int) -> bytes:
    out = b""
    t = b""
    c = 1
    while len(out) < length:
        t = hmac.new(prk, t + info + bytes([c]), hashlib.sha256).digest()
        out += t
        c += 1
    return out[:length]


def conversation_key(privhex: str, pubhex: str) -> bytes:
    shared_x = _shared_secret_x(privhex, pubhex)
    return _hkdf_extract(b"nip44-v2", shared_x)


def _message_keys(conv_key: bytes, nonce: bytes) -> Tuple[bytes, bytes, bytes]:
    if len(nonce) != 32:
        raise ValueError('invalid nonce')
    keys = _hkdf_expand(conv_key, nonce, 76)
    return keys[0:32], keys[32:44], keys[44:76]  # chacha_key(32), chacha_nonce(12), hmac_key(32)


# ---- ChaCha20 (RFC 8439 / IETF) pure python ----
def _rotl32(v: int, c: int) -> int:
    v &= 0xffffffff
    return ((v << c) & 0xffffffff) | (v >> (32 - c))


def _quarter_round(s, a, b, c, d):
    s[a] = (s[a] + s[b]) & 0xffffffff; s[d] ^= s[a]; s[d] = _rotl32(s[d], 16)
    s[c] = (s[c] + s[d]) & 0xffffffff; s[b] ^= s[c]; s[b] = _rotl32(s[b], 12)
    s[a] = (s[a] + s[b]) & 0xffffffff; s[d] ^= s[a]; s[d] = _rotl32(s[d], 8)
    s[c] = (s[c] + s[d]) & 0xffffffff; s[b] ^= s[c]; s[b] = _rotl32(s[b], 7)


def _chacha20_block(key: bytes, counter: int, nonce: bytes) -> bytes:
    # key 32 bytes, nonce 12 bytes
    if len(key) != 32 or len(nonce) != 12:
        raise ValueError('bad key/nonce length')
    constants = b"expand 32-byte k"
    state = list(struct.unpack('<4I', constants))
    state += list(struct.unpack('<8I', key))
    state += [counter & 0xffffffff]
    state += list(struct.unpack('<3I', nonce))
    working = state[:]
    for _ in range(10):
        _quarter_round(working, 0, 4, 8, 12)
        _quarter_round(working, 1, 5, 9, 13)
        _quarter_round(working, 2, 6, 10, 14)
        _quarter_round(working, 3, 7, 11, 15)
        _quarter_round(working, 0, 5, 10, 15)
        _quarter_round(working, 1, 6, 11, 12)
        _quarter_round(working, 2, 7, 8, 13)
        _quarter_round(working, 3, 4, 9, 14)
    out = [(working[i] + state[i]) & 0xffffffff for i in range(16)]
    return struct.pack('<16I', *out)


def _chacha20_xor(key: bytes, nonce: bytes, data: bytes) -> bytes:
    out = bytearray()
    counter = 0
    for i in range(0, len(data), 64):
        block = _chacha20_block(key, counter, nonce)
        chunk = data[i:i+64]
        out.extend(bytes(a ^ b for a, b in zip(chunk, block)))
        counter += 1
    return bytes(out)


# ---- padding (NIP-44) ----
def _calc_padded_len(n: int) -> int:
    if n < 1 or n > 65535:
        raise ValueError('invalid plaintext length')
    if n <= 32:
        return 32
    next_power = 1 << (math.floor(math.log2(n - 1)) + 1)
    chunk = 32 if next_power <= 256 else next_power // 8
    return chunk * (math.floor((n - 1) / chunk) + 1)


def _pad(plaintext: str) -> bytes:
    data = (plaintext or '').encode('utf-8')
    n = len(data)
    if n < 1 or n > 65535:
        raise ValueError('invalid plaintext length')
    padded_len = _calc_padded_len(n)
    return n.to_bytes(2, 'big') + data + (b"\x00" * (padded_len - n))


def _unpad(padded: bytes) -> str:
    if len(padded) < 2:
        raise ValueError('invalid padded data')
    n = int.from_bytes(padded[:2], 'big')
    if n < 1 or n > len(padded) - 2:
        raise ValueError('invalid padding')
    data = padded[2:2 + n]
    rest = padded[2 + n:]
    if len(rest) != _calc_padded_len(n) - n:
        # allow but keep strict-ish; spec expects exact
        if len(padded) != 2 + _calc_padded_len(n):
            raise ValueError('invalid padding length')
    if any(b != 0 for b in rest):
        raise ValueError('invalid padding bytes')
    return data.decode('utf-8', errors='strict')


def encrypt(privhex_sender: str, pubhex_recipient: str, plaintext: str, version: int = 2) -> str:
    if version != 2:
        raise ValueError('unsupported nip44 version')
    conv_key = conversation_key(privhex_sender, pubhex_recipient)
    nonce = os.urandom(32)
    chacha_key, chacha_nonce, hmac_key = _message_keys(conv_key, nonce)
    padded = _pad(plaintext)
    ciphertext = _chacha20_xor(chacha_key, chacha_nonce, padded)
    mac = hmac.new(hmac_key, nonce + ciphertext, hashlib.sha256).digest()
    payload = bytes([2]) + nonce + ciphertext + mac
    return base64.b64encode(payload).decode('ascii')


def decrypt(privhex_recipient: str, pubhex_sender: str, payload_b64: str) -> str:
    raw = base64.b64decode((payload_b64 or '').strip())
    if len(raw) < 99:
        raise ValueError('invalid nip44 payload')
    ver = raw[0]
    if ver != 2:
        raise ValueError('unsupported nip44 version')
    nonce = raw[1:33]
    mac = raw[-32:]
    ciphertext = raw[33:-32]
    conv_key = conversation_key(privhex_recipient, pubhex_sender)
    chacha_key, chacha_nonce, hmac_key = _message_keys(conv_key, nonce)
    expected = hmac.new(hmac_key, nonce + ciphertext, hashlib.sha256).digest()
    if not hmac.compare_digest(expected, mac):
        raise ValueError('nip44 mac mismatch')
    padded = _chacha20_xor(chacha_key, chacha_nonce, ciphertext)
    return _unpad(padded)
