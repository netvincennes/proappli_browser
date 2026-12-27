"""Fonctions propres à macOS, avec les bibliothèques du système (ctypes) : Trousseau, navigateur par défaut, voix.

Importable partout ; les fonctions ne sont à appeler que sur un Mac (MAC est vrai).
"""
from __future__ import annotations

import ctypes
import functools
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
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


# --- application fabriquée : outils fournis et certificats ---
def prepare_env() -> None:
    """À appeler au démarrage. Une application ouverte depuis le Finder ne reçoit presque rien du Terminal."""
    if not MAC or not getattr(sys, 'frozen', False):
        return
    # Le Python de fabrication cherche ses certificats dans un dossier qui n'existe pas sur les autres Mac :
    # sans cette ligne, toutes les connexions https faites hors du moteur web échouent.
    # Ceux de l'application (certifi) d'abord : ceux d'un vieux macOS ne sont plus mis à jour.
    for ca in (os.path.join(getattr(sys, '_MEIPASS', ''), 'certifi', 'cacert.pem'), '/etc/ssl/cert.pem'):
        if not os.environ.get('SSL_CERT_FILE') and os.path.isfile(ca):
            os.environ['SSL_CERT_FILE'] = ca
    own = [str(Path(sys.executable).parent), str(Path(getattr(sys, '_MEIPASS', '')) / 'bin')]      # yt-dlp ; ffmpeg, ffprobe, qjs
    path = [p for p in os.environ.get('PATH', '/usr/bin:/bin').split(':') if p and p not in own]
    os.environ['PATH'] = ':'.join(own + path + [p for p in ('/opt/homebrew/bin', '/usr/local/bin', '/Applications/LibreOffice.app/Contents/MacOS') if p not in path])


# --- mise à jour de l'application ---
def bundle() -> Path | None:
    """Private Browser.app en cours d'exécution."""
    p = Path(sys.executable).resolve()
    return p.parents[2] if len(p.parents) > 2 and p.parents[2].suffix == '.app' else None


def _run(*cmd: str, timeout: int = 600) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def _numbers(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r'\d+', v)[:3])


def stage_update(dmg: Path, version: str, app: Path | None = None) -> Path:
    """Copie l'application du .dmg (déjà vérifié par sa somme signée) à côté de l'actuelle, et la contrôle.

    Rien n'est remplacé ici. UpdateError si la mise à jour ne peut pas se faire : le .dmg est alors ouvert."""
    import plistlib

    from core.updates import UpdateError
    app = app or bundle()

    def by_hand(why: str):
        subprocess.Popen(['open', str(dmg)])
        return UpdateError(why + ' Dans la fenêtre qui s’ouvre, glissez Private Browser dans Applications après avoir quitté le navigateur.')
    if app is None or '/AppTranslocation/' in str(app) or str(app).startswith('/Volumes/'):
        raise by_hand('Private Browser n’est pas dans le dossier Applications.')
    if not os.access(app.parent, os.W_OK) or not os.access(app, os.W_OK):
        raise by_hand('Votre compte ne peut pas modifier ce dossier.')
    new = app.with_name('.' + app.stem + '-nouveau.app')
    shutil.rmtree(new, ignore_errors=True)
    with tempfile.TemporaryDirectory(prefix='pb-dmg-') as t:
        r = _run('hdiutil', 'attach', '-nobrowse', '-readonly', '-noautoopen', '-mountpoint', t, str(dmg))
        if r.returncode:
            raise UpdateError('L’image disque ne s’ouvre pas.')
        try:
            source = next(Path(t).glob('*.app'), None)
            if source is None or _run('ditto', str(source), str(new)).returncode:
                shutil.rmtree(new, ignore_errors=True)
                raise by_hand('La copie a échoué.')
        finally:
            _run('hdiutil', 'detach', t, '-force')
    try:
        info = plistlib.loads((new / 'Contents/Info.plist').read_bytes())
        if info.get('CFBundleIdentifier') != BUNDLE_ID or _numbers(str(info.get('CFBundleShortVersionString'))) != _numbers(version):
            raise UpdateError('Ce fichier ne contient pas la version attendue.')
        if _numbers(str(info.get('LSMinimumSystemVersion', '0'))) > _numbers(platform.mac_ver()[0]):
            raise UpdateError(f"Cette version demande macOS {info['LSMinimumSystemVersion']} ou plus.")
        if _run('codesign', '--verify', '--deep', '--strict', str(new)).returncode:
            raise UpdateError('La nouvelle application est abîmée.')
    except Exception:
        shutil.rmtree(new, ignore_errors=True)
        raise
    return new


# Attend la fermeture du navigateur (une minute au plus), échange les deux applications, remet l'ancienne en cas d'échec.
_SWAP = r"""
pid=$1; app=$2; new=$3; dmg=$4; old="$new.ancien"; n=0
while kill -0 "$pid" 2>/dev/null; do n=$((n+1)); [ $n -gt 300 ] && { rm -rf "$new"; exit 1; }; sleep 0.2; done
rm -rf "$old"
if mv "$app" "$old" && mv "$new" "$app"; then rm -rf "$old"; rm -f "$dmg"; open "$app"; exit 0; fi
[ -d "$app" ] || mv "$old" "$app"
rm -rf "$new"; open "$app"; open "$dmg"; exit 2
"""


def swap_after_exit(new: Path, dmg: Path, app: Path | None = None, pid: int | None = None) -> subprocess.Popen:
    env = {k: v for k, v in os.environ.items() if not k.startswith(('_PYI', 'PYI', 'DYLD_', 'QT'))}
    return subprocess.Popen(['/bin/sh', '-c', _SWAP, 'pb-update', str(pid or os.getpid()), str(app or bundle()), str(new), str(dmg)],
                            env=env, cwd='/', stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def check_app(url: str) -> int:
    """Contrôle de fabrication (PB_MAC_CHECK=adresse d'une vidéo) : https, yt-dlp et ffmpeg depuis l'application."""
    import ssl
    import urllib.request

    from core import updates, videos, videotext
    kept = os.environ.pop('SSL_CERT_FILE', None)
    try:
        urllib.request.urlopen(updates.MANIFEST_URL, timeout=20).close()
        print('sans le réglage des certificats : https marche')
    except OSError as e:
        print('sans le réglage des certificats : https échoue', repr(e)[:160])
    print('certificats de Python :', ssl.get_default_verify_paths().openssl_cafile, '| réglage :', kept)
    assert kept and kept.endswith('certifi/cacert.pem'), kept
    os.environ['SSL_CERT_FILE'] = kept
    urllib.request.install_opener(None)         # sinon urllib garde les certificats de la première connexion
    print('mises à jour :', updates.install_kind(), updates.fetch_manifest().version, bundle())
    print('outils :', videos.ffmpeg_path(), shutil.which('ffprobe'), videotext.ytdlp())
    assert '.app/' in videos.ffmpeg_path() and '.app/' in videotext.ytdlp()
    with tempfile.TemporaryDirectory() as t:
        for fmt in ('mp4', 'mp3'):
            f = Path(videos.download_media(url, fmt, t)['path'])
            print('vidéo enregistrée :', f.name, f.stat().st_size)
            assert f.suffix == '.' + fmt and f.stat().st_size > 5000
    print('APPLICATION OK', flush=True)
    return 0
