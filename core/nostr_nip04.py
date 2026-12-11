from __future__ import annotations

"""NIP-04 DM encryption/decryption (legacy but widely supported).

Uses secp256k1 ECDH shared point x-coordinate as AES-256-CBC key.
No external deps besides cryptography (installed).
"""

import base64
import os
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.backends import default_backend

from core.nostr_nip import P, _point_mul, _lift_x, _bytes_from_int, _int


def _priv_to_pub_point(privhex: str):
    from core.nostr_nip import G, N
    d = _int(bytes.fromhex(privhex))
    if d <= 0 or d >= N:
        raise ValueError('invalid privkey')
    return _point_mul(d, G)


def _shared_secret(privhex: str, pubhex: str) -> bytes:
    # pubhex is x-only 32-byte hex
    pub = _lift_x(_int(bytes.fromhex(pubhex)))
    if pub is None:
        raise ValueError('invalid pubkey')
    shared = _point_mul(_int(bytes.fromhex(privhex)), pub)
    if shared is None:
        raise ValueError('invalid shared point')
    return _bytes_from_int(shared[0])  # x coordinate (32 bytes)


def encrypt(privhex_sender: str, pubhex_recipient: str, plaintext: str) -> str:
    key = _shared_secret(privhex_sender, pubhex_recipient)
    iv = os.urandom(16)
    padder = padding.PKCS7(128).padder()
    data = padder.update((plaintext or '').encode('utf-8')) + padder.finalize()
    cipher = Cipher(algorithms.AES(key), modes.CBC(iv), backend=default_backend())
    enc = cipher.encryptor().update(data) + cipher.encryptor().finalize()
    return base64.b64encode(enc).decode() + '?iv=' + base64.b64encode(iv).decode()


def decrypt(privhex_recipient: str, pubhex_sender: str, content: str) -> str:
    if '?iv=' not in (content or ''):
        raise ValueError('not nip04 format')
    ct_b64, iv_b64 = content.split('?iv=', 1)
    key = _shared_secret(privhex_recipient, pubhex_sender)
    ct = base64.b64decode(ct_b64)
    iv = base64.b64decode(iv_b64)
    cipher = Cipher(algorithms.AES(key), modes.CBC(iv), backend=default_backend())
    data = cipher.decryptor().update(ct) + cipher.decryptor().finalize()
    unpadder = padding.PKCS7(128).unpadder()
    plain = unpadder.update(data) + unpadder.finalize()
    return plain.decode('utf-8', errors='replace')
