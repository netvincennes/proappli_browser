"""Chiffrement des secrets du profil (clé privée Nostr, mots de passe mail).

Chaque valeur est chiffrée en AES-256-GCM. La clé de chiffrement n'est pas dans le profil quand le
système peut la garder :
  - Linux   : trousseau de la session (Secret Service : GNOME Keyring, KWallet, KeePassXC) ;
  - Windows : fichier profile.key chiffré par le compte Windows (DPAPI) ;
  - macOS   : Trousseau de l'utilisateur ;
  - sinon   : fichier profile.key lisible par l'utilisateur seul (comme passwords.key).

Quelqu'un qui copie seulement le profil (sauvegarde, clé USB, envoi par erreur) ne peut donc pas lire
les secrets, sauf dans le dernier cas. Un programme lancé dans la même session le peut toujours.

Règle : un secret illisible n'est jamais effacé ni remplacé, il est gardé chiffré tel quel.
"""
from __future__ import annotations

import base64
import os
import secrets
import sys
import threading
from pathlib import Path

PREFIX = 'pbsec1:'
_cache: dict[str, dict[str, bytes]] = {}
_lock = threading.RLock()


class SecretError(RuntimeError):
    """Clé indisponible ou valeur illisible."""


def is_encrypted(value) -> bool:
    return isinstance(value, str) and value.startswith(PREFIX)


# --- clé gardée par le système ---

def _keyring():
    """(module Secret, schéma, service) ou None."""
    if sys.platform.startswith('win') or os.environ.get('PB_NO_KEYRING'):
        return None
    try:
        import gi
        gi.require_version('Secret', '1')
        from gi.repository import Secret
        schema = Secret.Schema.new('com.proappli.PrivateBrowser.Profile', Secret.SchemaFlags.NONE,
                                   {'key_id': Secret.SchemaAttributeType.STRING})
        return Secret, schema
    except Exception:
        return None


def _keychain() -> bool:
    return sys.platform == 'darwin' and not os.environ.get('PB_NO_KEYRING')


def _keyring_get(key_id: str) -> bytes | None:
    if _keychain():
        from core import macos
        try:
            raw = macos.keychain_get(key_id)
        except (OSError, AttributeError, ValueError):
            return None
        return raw if raw and len(raw) == 32 else None
    kr = _keyring()
    if kr is None:
        return None
    Secret, schema = kr
    try:
        text = Secret.password_lookup_sync(schema, {'key_id': key_id}, None)
        raw = base64.b64decode(text) if text else b''
        return raw if len(raw) == 32 else None
    except Exception:
        return None


def _keyring_set(key_id: str, key: bytes) -> bool:
    if _keychain():
        from core import macos
        try:
            return macos.keychain_add(key_id, key) and _keyring_get(key_id) == key
        except (OSError, AttributeError, ValueError):
            return False
    kr = _keyring()
    if kr is None:
        return False
    Secret, schema = kr
    try:
        Secret.password_store_sync(schema, {'key_id': key_id}, Secret.COLLECTION_DEFAULT,
                                   'Private Browser (clé du profil)', base64.b64encode(key).decode(), None)
    except Exception:
        return False
    return _keyring_get(key_id) == key      # relue avant de s'en servir


def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [('size', wintypes.DWORD), ('data', ctypes.POINTER(ctypes.c_char))]

    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    buf = ctypes.create_string_buffer(data, len(data))
    src, dst = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), Blob()
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    # 1 = CRYPTPROTECT_UI_FORBIDDEN
    if not fn(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(dst)):
        raise SecretError('Protection Windows (DPAPI) indisponible')
    try:
        return ctypes.string_at(dst.data, dst.size)
    finally:
        kernel32.LocalFree(ctypes.cast(dst.data, ctypes.c_void_p))


# --- clé dans un fichier du profil ---

def write_private(path: Path, data: bytes) -> None:
    """Écriture complète ou rien, fichier lisible par l'utilisateur seul."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    try:
        tmp.unlink()
    except FileNotFoundError:
        pass
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'wb') as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def _key_file(profile: Path) -> Path:
    return profile / 'profile.key'


def _file_read(profile: Path) -> tuple[str, bytes | None]:
    """(identifiant de clé, clé ou None si elle est dans le trousseau ou illisible)."""
    try:
        kind, key_id, data = (_key_file(profile).read_text(encoding='ascii').strip().split(':') + ['', ''])[:3]
    except FileNotFoundError:
        return '', None
    except Exception as e:
        raise SecretError('Fichier profile.key illisible') from e
    if kind == 'keyring':
        return key_id, None
    try:
        raw = base64.b64decode(data)
        if kind == 'dpapi':
            raw = _dpapi(raw, protect=False)
        if kind in ('dpapi', 'file') and len(raw) == 32:
            return key_id, raw
    except Exception as e:
        raise SecretError('Clé du profil illisible') from e
    raise SecretError('Fichier profile.key illisible')


def _in_keyring(profile: Path) -> bool:
    try:
        return _key_file(profile).read_text(encoding='ascii').startswith('keyring:')
    except Exception:
        return False


def _create(profile: Path) -> tuple[str, bytes]:
    key_id, key = secrets.token_hex(8), secrets.token_bytes(32)
    if _keyring_set(key_id, key):
        line = f'keyring:{key_id}:'
    else:
        line = ''
        if sys.platform.startswith('win'):
            try:
                protected = _dpapi(key, protect=True)
                if _dpapi(protected, protect=False) == key:
                    line = f'dpapi:{key_id}:{base64.b64encode(protected).decode()}'
            except Exception:
                line = ''
        line = line or f'file:{key_id}:{base64.b64encode(key).decode()}'
    write_private(_key_file(profile), (line + '\n').encode('ascii'))
    return key_id, key


def _key(profile: Path, key_id: str = '', create: bool = False) -> tuple[str, bytes]:
    with _lock:
        known = _cache.setdefault(str(Path(profile).resolve()), {})
        if key_id and key_id in known:
            return key_id, known[key_id]
        current, raw = _file_read(Path(profile))
        wanted = key_id or current
        if wanted:
            if wanted in known:
                return wanted, known[wanted]
            if raw is None or wanted != current:
                raw = _keyring_get(wanted)      # retrouvée même si profile.key a disparu
            if raw is None:
                raise SecretError('Clé du profil indisponible : déverrouillez le trousseau de la session.')
            known[wanted] = raw
            return wanted, raw
        if not create:
            raise SecretError('Clé du profil introuvable (profile.key).')
        new_id, new = _create(Path(profile))
        known[new_id] = new
        return new_id, new


# --- valeurs ---

def encrypt(profile: Path, value: str, label: str) -> str:
    """Chiffre une valeur. `label` la lie à son usage (une valeur déplacée ailleurs est refusée)."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    try:
        key_id, key = _key(profile, create=True)
    except SecretError:
        with _lock:
            if not _in_keyring(Path(profile)):
                raise
            # Trousseau indisponible : nouvelle clé. Les valeurs déjà chiffrées gardent l'ancienne,
            # qui reste dans le trousseau et sera retrouvée par son identifiant.
            key_id, key = _create(Path(profile))
            _cache.setdefault(str(Path(profile).resolve()), {})[key_id] = key
    nonce = secrets.token_bytes(12)
    data = AESGCM(key).encrypt(nonce, value.encode('utf-8'), label.encode('utf-8'))
    return f'{PREFIX}{key_id}:{base64.b64encode(nonce + data).decode()}'


def decrypt(profile: Path, value: str, label: str) -> str:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    try:
        key_id, data = value[len(PREFIX):].split(':', 1)
        raw = base64.b64decode(data)
    except Exception as e:
        raise SecretError('Valeur chiffrée invalide') from e
    _id, key = _key(profile, key_id=key_id)
    try:
        return AESGCM(key).decrypt(raw[:12], raw[12:], label.encode('utf-8')).decode('utf-8')
    except Exception as e:
        raise SecretError('Valeur chiffrée illisible') from e
