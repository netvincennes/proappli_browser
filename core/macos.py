"""Fonctions propres à macOS, avec les bibliothèques du système (ctypes) : Trousseau, navigateur par défaut, voix.

Importable partout ; les fonctions ne sont à appeler que sur un Mac (MAC est vrai).
"""
from __future__ import annotations

import ctypes
import functools
import re
import subprocess
import sys
from pathlib import Path

MAC = sys.platform == 'darwin'
BUNDLE_ID = 'com.proappli.PrivateBrowser'
SERVICE = 'com.proappli.PrivateBrowser.Profile'
_FW = '/System/Library/Frameworks/'
_UTF8 = 0x08000100
_NOT_FOUND, _DUPLICATE = -25300, -25299


def user_dir() -> Path:
    return Path.home() / 'Library' / 'Application Support' / 'PrivateBrowser'


# --- objets CoreFoundation ---
@functools.lru_cache(maxsize=1)
def _libs():
    cf = ctypes.CDLL(_FW + 'CoreFoundation.framework/CoreFoundation')
    sec = ctypes.CDLL(_FW + 'Security.framework/Security')
    ls = ctypes.CDLL(_FW + 'CoreServices.framework/CoreServices')
    p, n = ctypes.c_void_p, ctypes.c_long
    for lib, name, res, args in (
            (cf, 'CFStringCreateWithCString', p, [p, ctypes.c_char_p, ctypes.c_uint32]),
            (cf, 'CFStringGetCString', ctypes.c_bool, [p, ctypes.c_char_p, n, ctypes.c_uint32]),
            (cf, 'CFDataCreate', p, [p, ctypes.c_char_p, n]),
            (cf, 'CFDataGetLength', n, [p]),
            (cf, 'CFDataGetBytePtr', p, [p]),
            (cf, 'CFDictionaryCreate', p, [p, ctypes.POINTER(p), ctypes.POINTER(p), n, p, p]),
            (cf, 'CFRelease', None, [p]),
            (sec, 'SecItemAdd', ctypes.c_int32, [p, p]),
            (sec, 'SecItemCopyMatching', ctypes.c_int32, [p, ctypes.POINTER(p)]),
            (sec, 'SecItemDelete', ctypes.c_int32, [p]),
            (ls, 'LSCopyDefaultHandlerForURLScheme', p, [p]),
            (ls, 'LSSetDefaultHandlerForURLScheme', ctypes.c_int32, [p, p]),
            (ls, 'LSCopyDefaultRoleHandlerForContentType', p, [p, ctypes.c_uint32]),
            (ls, 'LSSetDefaultRoleHandlerForContentType', ctypes.c_int32, [p, ctypes.c_uint32, p])):
        fn = getattr(lib, name)
        fn.restype, fn.argtypes = res, args
    return cf, sec, ls


class _Pool:
    """Libère à la sortie les objets CoreFoundation créés pendant l'appel."""

    def __enter__(self):
        self.cf, self.sec, self.ls = _libs()
        self.items = []
        return self

    def __exit__(self, *_exc):
        for o in self.items:
            self.cf.CFRelease(o)

    def own(self, obj):
        if not obj:
            raise OSError('CoreFoundation : objet non créé')
        self.items.append(obj)
        return obj

    def text(self, s: str):
        return self.own(self.cf.CFStringCreateWithCString(None, s.encode('utf-8'), _UTF8))

    def data(self, b: bytes):
        return self.own(self.cf.CFDataCreate(None, b, len(b)))

    def const(self, name: str, lib=None):
        return ctypes.c_void_p.in_dll(lib or self.sec, name).value

    def dict(self, pairs: dict):
        k = (ctypes.c_void_p * len(pairs))(*pairs.keys())
        v = (ctypes.c_void_p * len(pairs))(*pairs.values())
        callbacks = [ctypes.addressof(ctypes.c_char.in_dll(self.cf, n)) for n in ('kCFTypeDictionaryKeyCallBacks', 'kCFTypeDictionaryValueCallBacks')]
        return self.own(self.cf.CFDictionaryCreate(None, k, v, len(pairs), *callbacks))

    def string(self, ref) -> str:
        """Texte d'une CFString reçue du système ('' si absente)."""
        if not ref:
            return ''
        self.own(ref)
        buf = ctypes.create_string_buffer(1024)
        return buf.value.decode('utf-8') if self.cf.CFStringGetCString(ref, buf, len(buf), _UTF8) else ''


# --- Trousseau ---
def _item(p: _Pool, account: str) -> dict:
    return {p.const('kSecClass'): p.const('kSecClassGenericPassword'),
            p.const('kSecAttrService'): p.text(SERVICE), p.const('kSecAttrAccount'): p.text(account)}


def keychain_get(account: str) -> bytes | None:
    """None si la clé est absente ou si l'accès est refusé."""
    with _Pool() as p:
        q = _item(p, account)
        q[p.const('kSecReturnData')] = p.const('kCFBooleanTrue', p.cf)
        q[p.const('kSecMatchLimit')] = p.const('kSecMatchLimitOne')
        out = ctypes.c_void_p()
        if p.sec.SecItemCopyMatching(p.dict(q), ctypes.byref(out)) != 0 or not out.value:
            return None
        ref = p.own(out.value)
        return ctypes.string_at(p.cf.CFDataGetBytePtr(ref), p.cf.CFDataGetLength(ref))


def keychain_add(account: str, secret: bytes) -> bool:
    """Ajoute une clé. Ne remplace jamais une clé existante."""
    with _Pool() as p:
        q = _item(p, account)
        q[p.const('kSecAttrLabel')] = p.text('Private Browser (clé du profil)')
        q[p.const('kSecValueData')] = p.data(secret)
        return p.sec.SecItemAdd(p.dict(q), None) == 0


def keychain_delete(account: str) -> bool:
    """Réservé aux tests : le navigateur n'efface jamais une clé."""
    with _Pool() as p:
        return p.sec.SecItemDelete(p.dict(_item(p, account))) == 0


# --- navigateur et lecteur PDF par défaut ---
_ALL_ROLES = 0xFFFFFFFF


def default_app(kind: str) -> str:
    """Identifiant de l'application qui ouvre 'https' ou un type comme 'com.adobe.pdf'."""
    with _Pool() as p:
        if '.' in kind:
            return p.string(p.ls.LSCopyDefaultRoleHandlerForContentType(p.text(kind), _ALL_ROLES))
        return p.string(p.ls.LSCopyDefaultHandlerForURLScheme(p.text(kind)))


def ask_default(kind: str) -> bool:
    """Demande au système ; pour les liens web, macOS affiche sa propre confirmation."""
    with _Pool() as p:
        me = p.text(BUNDLE_ID)
        if '.' in kind:
            return p.ls.LSSetDefaultRoleHandlerForContentType(p.text(kind), _ALL_ROLES, me) == 0
        return p.ls.LSSetDefaultHandlerForURLScheme(p.text(kind), me) == 0


# --- voix du système (commande say) ---
_PREFERRED = {'fr': ('Audrey', 'Aurélie', 'Thomas', 'Amélie', 'Marie'), 'en': ('Samantha', 'Daniel', 'Alex', 'Karen'),
              'es': ('Mónica', 'Paulina'), 'it': ('Alice', 'Federica'), 'de': ('Anna', 'Petra'), 'pt': ('Luciana', 'Joana')}


def parse_voices(text: str) -> list[tuple[str, str]]:
    """Sortie de « say -v ? » -> [(nom, langue)]."""
    return [(m[1], m[2].lower()) for m in re.finditer(r'^(\S.*?)\s+([a-z]{2,3})[_-]\S+\s+#', text, re.M)]


@functools.lru_cache(maxsize=1)
def _voices() -> tuple:
    try:
        return tuple(parse_voices(subprocess.run(['/usr/bin/say', '-v', '?'], capture_output=True, timeout=15).stdout.decode('utf-8', 'replace')))
    except (OSError, subprocess.SubprocessError):
        return ()


def pick_voices(lang: str, voices) -> list[str]:
    """Voix naturelles de cette langue, les meilleures d'abord ; les voix fantaisie ne servent qu'à défaut."""
    short = (lang or 'fr')[:2].lower()
    names = [n for n, code in voices if code == short]
    rank = {w: i for i, w in enumerate(_PREFERRED.get(short, ()))}
    good = sorted((n for n in names if n.split(' ')[0] in rank),
                  key=lambda n: (0 if 'Premium' in n else 1 if '(' in n else 2, rank[n.split(' ')[0]]))
    return good or names[:1]


def voices(lang: str) -> list[str]:
    return pick_voices(lang, _voices())


def say_command(lang: str, rate: int = 100, out: str = '', second: bool = False) -> list[str]:
    """Commande qui lit le texte reçu sur l'entrée standard, ou l'écrit dans un fichier WAV."""
    names = voices(lang)
    cmd = ['/usr/bin/say', '-r', str(int(175 * rate / 100))]
    if names:
        cmd += ['-v', names[1] if second and len(names) > 1 else names[0]]
    if out:
        cmd += ['-o', out, '--file-format=WAVE', '--data-format=LEI16@22050']
    return cmd + ['-f', '-']


# --- raccourcis clavier ---
# Qt remplace déjà Ctrl par Cmd. Restent les touches que macOS garde pour lui (Cmd+H masque, Cmd+Tab change
# d'application, F11 montre le bureau) et Option, qui sert à taper { [ | @ … : jamais de raccourci Option+lettre.
_KEYS = {'Alt+Left': 'Ctrl+[', 'Alt+Right': 'Ctrl+]', 'Alt+Home': 'Ctrl+Shift+H', 'Ctrl+H': 'Ctrl+Y', 'F11': 'Ctrl+Meta+F',
         'Ctrl+Tab': 'Meta+Tab', 'Ctrl+Shift+Tab': 'Meta+Shift+Tab', 'Alt+D': None, 'Alt+M': None}
_LABELS = {'Alt (seul) ou F10': 'F10', 'Ctrl+L ou Alt+D': 'Cmd+L', 'Alt+← / Alt+→': 'Cmd+[ / Cmd+]', 'Alt+Début': 'Cmd+Maj+H',
           'Ctrl+Tab / Ctrl+Maj+Tab': 'Ctrl+Tab / Ctrl+Maj+Tab', 'F11': 'Ctrl+Cmd+F', '(F11)': '(Ctrl+Cmd+F)'}


def keys(names: list[str]) -> list[str]:
    """Raccourcis Qt à utiliser sur Mac à la place de ceux de Windows et Linux."""
    return [k for k in (_KEYS.get(n, n) for n in names) if k]


def label(text: str) -> str:
    """Texte d'un menu ou de l'aide, avec les touches du Mac."""
    if text in _LABELS:
        return _LABELS[text]
    return text.replace('Ctrl', 'Cmd').replace('(F11)', _LABELS['(F11)'])
