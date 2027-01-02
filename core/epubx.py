# SPDX-License-Identifier: AGPL-3.0-or-later
"""Livres EPUBX version 2 : un EPUB chiffré pour le compte Nostr de l'acheteur.

Format ouvert : https://github.com/netvincennes/epubx (spec/epubx-v2.md).
Tout se passe en mémoire : ni le livre en clair, ni sa clé ne sont écrits sur le disque ou donnés à une page.
"""
from __future__ import annotations

import base64
import binascii
import json
import struct

MAGIC = b'EPUBX2\r\n'
MAX_HEADER = 65536
TYPES = ('nip44', 'ecdh')


class EpubxError(Exception):
    """`code` : BAD_FORMAT, UNSUPPORTED_VERSION, UNSUPPORTED_KEY_SLOT, NOT_RECIPIENT, DECRYPT_FAILED ou NOT_EPUB."""

    def __init__(self, code: str, text: str = '', npub: str = ''):
        super().__init__(text or code)
        self.code, self.npub = code, npub


def _need(ok, text: str = '') -> None:
    if not ok:
        raise EpubxError('BAD_FORMAT', text)


def _b64(value, low: int, high: int = 0) -> bytes:
    """Base64 canonique seulement : une seule écriture possible pour les mêmes octets."""
    _need(isinstance(value, str))
    try:
        raw = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        raw = b''
    _need(low <= len(raw) <= (high or low) and base64.b64encode(raw).decode() == value)
    return raw


def _hex(value, size: int) -> str:
    _need(isinstance(value, str) and len(value) == size and all(c in '0123456789abcdef' for c in value))
    return value


def _unique(pairs) -> dict:
    d = dict(pairs)
    _need(len(d) == len(pairs), 'nom répété')
    return d


def is_epubx(start: bytes) -> bool:
    return start[:5] == b'EPUBX'


def read_header(data: bytes) -> tuple[dict, bytes, bytes]:
    """(en-tête vérifié, ses octets exacts, contenu chiffré)."""
    from core import nostr_nip as N
    _need(is_epubx(data))
    if data[:8] != MAGIC:
        raise EpubxError('UNSUPPORTED_VERSION' if data[6:8] == b'\r\n' else 'BAD_FORMAT')
    _need(len(data) >= 12)
    size = struct.unpack('>I', data[8:12])[0]
    _need(2 <= size <= MAX_HEADER and len(data) >= 12 + size + 16)
    raw, body = data[12:12 + size], data[12 + size:]
    try:
        h = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique)
    except (ValueError, RecursionError) as e:
        raise EpubxError('BAD_FORMAT') from e
    _need(isinstance(h, dict) and h.get('format') == 'epubx')
    if type(h.get('version')) is not int or h['version'] != 2 or h.get('alg') != 'AES-256-GCM' or h.get('curve') != 'secp256k1':
        raise EpubxError('UNSUPPORTED_VERSION')
    pub = _hex(h.get('recipient_pubkey'), 64)
    _need(N.is_valid_pubkey_hex(pub) and h.get('recipient') == N.nip19_encode('npub', bytes.fromhex(pub)))
    _b64(h.get('nonce'), 12)
    slots = h.get('key_slots')
    _need(isinstance(slots, list) and 1 <= len(slots) <= 16)
    for s in slots:
        _need(isinstance(s, dict) and isinstance(s.get('type'), str))
        if s['type'] == 'ecdh':
            point = _hex(s.get('ephemeral_pubkey'), 66)
            _need(point[:2] in ('02', '03') and N.is_valid_pubkey_hex(point[2:]))
            _b64(s.get('nonce'), 12)
            _b64(s.get('wrapped_key'), 48)
        elif s['type'] == 'nip44':
            _need(N.is_valid_pubkey_hex(_hex(s.get('sender_pubkey'), 64)))
            _need(_b64(s.get('ciphertext'), 99, 4096)[0] == 2)
    _need(all(isinstance(h.get(k, ''), str) for k in ('created_at', 'title', 'author')))
    return h, raw, body


def _book_key(slot: dict, priv: str, pub: str) -> bytes | None:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from core import nostr_nip44 as N44
    try:
        if slot['type'] == 'nip44':
            text = N44.decrypt(priv, slot['sender_pubkey'], slot['ciphertext'])
            head, key = text[:13], text[13:]
            return bytes.fromhex(key) if head == 'epubx:v2:cek:' and len(key) == 64 and key == key.lower() else None
        nonce, info = base64.b64decode(slot['nonce']), ('epubx:v2:ecdh:' + pub).encode()
        # x(e·B) ne dépend pas de la parité du point : l'abscisse suffit.
        shared = N44._shared_secret_x(priv, slot['ephemeral_pubkey'][2:])
        wrap = N44._hkdf_expand(N44._hkdf_extract(nonce, shared), info, 32)
        return AESGCM(wrap).decrypt(nonce, base64.b64decode(slot['wrapped_key']), info)
    except Exception:       # enveloppe abîmée : la suivante est essayée
        return None


def decrypt(data: bytes, private_key_for) -> tuple[bytes, dict]:
    """(EPUB en clair, en-tête). `private_key_for(pubkey)` rend la clé privée hexadécimale du compte, ou ''."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from core import nostr_nip as N
    h, raw, body = read_header(data)
    pub = h['recipient_pubkey']
    priv = private_key_for(pub) or ''
    if not priv or N.pubkey_from_priv(bytes.fromhex(priv)).hex() != pub:
        raise EpubxError('NOT_RECIPIENT', npub=h['recipient'])
    slots = [s for s in h['key_slots'] if s['type'] in TYPES]
    if not slots:
        raise EpubxError('UNSUPPORTED_KEY_SLOT')
    for s in slots:
        key = _book_key(s, priv, pub)
        if key is None:
            continue
        try:
            clear = AESGCM(key).decrypt(base64.b64decode(h['nonce']), body, raw)
        except Exception:
            continue
        if clear[:2] != b'PK':
            raise EpubxError('NOT_EPUB')
        return clear, h
    raise EpubxError('DECRYPT_FAILED')


def local_key(base_dir):
    """Cherche la clé parmi tous les comptes de ce navigateur, pas seulement le compte actif."""
    def find(pub: str) -> str:
        from core import nostr, nostr_nip as N
        for ident in nostr.load_identity_store(base_dir).identities:
            try:
                if N.pubhex_from_npub(ident.npub) == pub:
                    return N.privhex_from_nsec(ident.nsec)
            except Exception:       # compte sans vraie clé, ou clé verrouillée
                continue
        return ''
    return find


def short(npub: str) -> str:
    return npub[:12] + '…' + npub[-6:] if len(npub) > 24 else npub
