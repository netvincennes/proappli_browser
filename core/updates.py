"""Mises à jour de Private Browser : manifeste signé, vérification et téléchargement.

Fonctionnement
--------------
Le site publie ``pb-update.json`` :

    {"payload": "<JSON en base64>", "sig": "<signature Ed25519 du payload, base64>"}

Le payload décrit la dernière version et ses fichiers (url, sha256, taille) :

    {"product": "private-browser", "version": "0.3.2", "date": "2026-12-20",
     "notes_fr": "...", "page": "https://proappli.com/...",
     "files": {"windows-qt": {"url": ..., "sha256": ..., "size": ...}, "deb": {...}, "rpm": {...}}}

La clé publique est inscrite dans le navigateur (``PUBLIC_KEYS``) ; la clé privée reste sur le
poste de l'éditeur (``~/.config/private-browser-release/``), jamais sur le serveur ni sur GitHub.
Un manifeste non signé, mal signé ou d'un autre produit est refusé : même si le serveur était
piraté, il ne pourrait pas faire installer un faux fichier.

Vie privée : la vérification est une simple requête GET, sans identifiant ni cookie, au plus une
fois par jour, et seulement si l'utilisateur l'a acceptée (réglage ``update_check``).
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import platform
import re
import sys
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from core import __version__

PRODUCT = 'private-browser'
MANIFEST_URL = 'https://proappli.com/_resources/downloads/pb-update.json'
USER_AGENT = 'PrivateBrowser-Updater'
CHECK_INTERVAL = 24 * 3600
MAX_MANIFEST = 256 * 1024
MAX_FILE = 600 * 1024 * 1024

# Clés publiques Ed25519 (32 octets, base64) acceptées pour signer le manifeste.
PUBLIC_KEYS: tuple[str, ...] = (
    'RyNbUf9K3FFk8Yhe9Vd8xLBfz5fgZPuuxLpY2zUP5eY=',
)


class UpdateError(RuntimeError):
    pass


# --- versions ---------------------------------------------------------------------------------
def parse_version(v: str) -> tuple:
    """'0.3.1-beta' → (0, 3, 1, 0, 'beta') ; une version finale passe après ses préversions."""
    m = re.match(r'^\s*v?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:[-.]?([a-z]+)\.?(\d*))?', str(v or '').lower())
    if not m:
        return (0, 0, 0, 0, '')
    major, minor, patch, tag, num = m.groups()
    # beta et rc comptent comme « préversion » ; sans étiquette (ou -beta utilisé comme nom de
    # canal pour toute la série 0.x) la comparaison se fait d'abord sur les chiffres.
    final = 1 if not tag or tag == 'beta' else 0
    return (int(major), int(minor or 0), int(patch or 0), final, int(num or 0))


def is_newer(candidate: str, current: str = __version__) -> bool:
    return parse_version(candidate) > parse_version(current)


# --- manifeste ----------------------------------------------------------------------------------
@dataclass
class UpdateFile:
    url: str
    sha256: str
    size: int = 0


@dataclass
class UpdateInfo:
    version: str
    date: str = ''
    notes_fr: str = ''
    notes_en: str = ''
    page: str = ''
    files: dict[str, UpdateFile] = field(default_factory=dict)

    def notes(self, lang: str = 'fr') -> str:
        return (self.notes_en if lang == 'en' and self.notes_en else self.notes_fr) or ''


def _allowed_url(url: str) -> bool:
    if url.startswith('https://'):
        return True
    # Tests locaux uniquement (manifeste remplacé par PRIVATE_BROWSER_UPDATE_URL).
    return bool(os.environ.get('PRIVATE_BROWSER_UPDATE_URL')) and re.match(
        r'^http://(localhost|127\.0\.0\.1)(:\d+)?/', url) is not None


def verify_manifest(raw: bytes, keys: tuple[str, ...] | None = None) -> UpdateInfo:
    """Vérifie la signature et la forme du manifeste ; lève UpdateError sinon."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        outer = json.loads(raw.decode('utf-8'))
        payload = base64.b64decode(outer['payload'], validate=True)
        sig = base64.b64decode(outer['sig'], validate=True)
    except Exception as exc:
        raise UpdateError('Fichier de mise à jour illisible.') from exc
    ok = False
    for k in (keys if keys is not None else PUBLIC_KEYS):
        try:
            Ed25519PublicKey.from_public_bytes(base64.b64decode(k)).verify(sig, payload)
            ok = True
            break
        except (InvalidSignature, ValueError):
            continue
    if not ok:
        raise UpdateError('Signature de la mise à jour invalide : elle a été refusée.')
    try:
        data = json.loads(payload.decode('utf-8'))
    except Exception as exc:
        raise UpdateError('Contenu de la mise à jour illisible.') from exc
    if data.get('product') != PRODUCT:
        raise UpdateError('Ce fichier ne concerne pas Private Browser.')
    version = str(data.get('version') or '')
    if not re.match(r'^\d+\.\d+(\.\d+)?([-.][a-z0-9.]+)?$', version):
        raise UpdateError('Numéro de version invalide.')
    files = {}
    for name, f in (data.get('files') or {}).items():
        url, sha = str(f.get('url') or ''), str(f.get('sha256') or '').lower()
        if not _allowed_url(url) or not re.fullmatch(r'[0-9a-f]{64}', sha):
            raise UpdateError(f'Fichier « {name} » invalide dans la mise à jour.')
        files[str(name)] = UpdateFile(url=url, sha256=sha, size=int(f.get('size') or 0))
    page = str(data.get('page') or '')
    return UpdateInfo(version=version, date=str(data.get('date') or ''),
                      notes_fr=str(data.get('notes_fr') or '')[:4000],
                      notes_en=str(data.get('notes_en') or '')[:4000],
                      page=page if page.startswith('https://') else '', files=files)


def sign_manifest(payload: dict, private_key_pem: bytes) -> bytes:
    """Côté éditeur : produit le contenu de pb-update.json."""
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    key = load_pem_private_key(private_key_pem, password=None)
    body = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    sig = key.sign(body)
    return (json.dumps({'payload': base64.b64encode(body).decode(), 'sig': base64.b64encode(sig).decode()},
                       indent=1) + '\n').encode('utf-8')


# --- réseau -------------------------------------------------------------------------------------
def manifest_url() -> str:
    return os.environ.get('PRIVATE_BROWSER_UPDATE_URL') or MANIFEST_URL


def _open(url: str, timeout: float):
    if not _allowed_url(url):
        raise UpdateError('Adresse de téléchargement refusée.')
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT, 'Cache-Control': 'no-cache'})
    return urllib.request.urlopen(req, timeout=timeout)  # noqa: S310 (https vérifié ci-dessus)


def fetch_manifest(timeout: float = 15.0) -> UpdateInfo:
    try:
        with _open(manifest_url(), timeout) as r:
            raw = r.read(MAX_MANIFEST + 1)
    except UpdateError:
        raise
    except Exception as exc:
        raise UpdateError(f'Impossible de joindre le serveur de mises à jour ({exc.__class__.__name__}: {getattr(exc, "reason", exc)}).') from exc
    if len(raw) > MAX_MANIFEST:
        raise UpdateError('Fichier de mise à jour trop gros.')
    return verify_manifest(raw)


# --- état local ---------------------------------------------------------------------------------
def _state_path(base_dir: Path) -> Path:
    return Path(base_dir) / 'updates.json'


def load_state(base_dir: Path) -> dict:
    try:
        return json.loads(_state_path(base_dir).read_text(encoding='utf-8'))
    except Exception:
        return {}


def save_state(base_dir: Path, state: dict) -> None:
    p = _state_path(base_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix('.tmp')
    tmp.write_text(json.dumps(state, indent=1, ensure_ascii=False), encoding='utf-8')
    os.replace(tmp, p)


def info_from_state(state: dict) -> UpdateInfo | None:
    d = state.get('latest')
    if not isinstance(d, dict):
        return None
    try:
        return UpdateInfo(version=d['version'], date=d.get('date', ''), notes_fr=d.get('notes_fr', ''),
                          notes_en=d.get('notes_en', ''), page=d.get('page', ''),
                          files={k: UpdateFile(**v) for k, v in (d.get('files') or {}).items()})
    except Exception:
        return None


def check(base_dir: Path, force: bool = False) -> UpdateInfo | None:
    """Renvoie la mise à jour disponible (plus récente que la version installée) ou None.

    Sans ``force``, le serveur est interrogé au plus une fois par jour ; sinon la dernière réponse
    vérifiée (gardée dans updates.json) est réutilisée.
    """
    state = load_state(base_dir)
    now = time.time()
    if force or now - float(state.get('last_check') or 0) >= CHECK_INTERVAL:
        try:
            info = fetch_manifest()
            # Jamais de retour en arrière : une version plus ancienne que la dernière vue est ignorée.
            seen = state.get('latest', {}).get('version', '') if isinstance(state.get('latest'), dict) else ''
            if not seen or not is_newer(seen, info.version):
                state['latest'] = {'version': info.version, 'date': info.date, 'notes_fr': info.notes_fr,
                                   'notes_en': info.notes_en, 'page': info.page,
                                   'files': {k: vars(v) for k, v in info.files.items()}}
            state['last_check'] = now
            state.pop('last_error', None)
        except UpdateError as exc:
            state['last_check'] = now - CHECK_INTERVAL + 3600   # nouvel essai dans une heure
            state['last_error'] = str(exc)
            save_state(base_dir, state)
            if force:
                raise
            return None
        save_state(base_dir, state)
    info = info_from_state(state)
    return info if info and is_newer(info.version) else None


# --- plate-forme et installation ----------------------------------------------------------------
def install_kind() -> str:
    """Comment cette copie a été installée : windows-qt, macos-apple-silicon, macos-intel, deb, rpm, flatpak ou dev (copie de développement)."""
    if getattr(sys, 'frozen', False) and sys.platform == 'win32':
        return 'windows-qt'
    if getattr(sys, 'frozen', False) and sys.platform == 'darwin':
        return 'macos-apple-silicon' if platform.machine() == 'arm64' else 'macos-intel'
    if os.environ.get('FLATPAK_ID') or Path('/.flatpak-info').exists():
        return 'flatpak'
    app_dir = Path(__file__).resolve().parent.parent
    if not (app_dir / '.installed').exists():
        return 'dev'
    if sys.platform.startswith('linux'):
        if Path('/etc/debian_version').exists() or Path('/var/lib/dpkg/status').exists():
            return 'deb'
        if Path('/etc/redhat-release').exists() or Path('/var/lib/rpm').exists():
            return 'rpm'
    return 'other'


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def download(f: UpdateFile, dest: Path, progress: Callable[[int, int], None] | None = None,
             cancelled: Callable[[], bool] | None = None) -> Path:
    """Télécharge et vérifie la somme SHA-256 ; le fichier n'est gardé que s'il est intact."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + '.part')
    h = hashlib.sha256()
    done = 0
    try:
        with _open(f.url, 60) as r, open(part, 'wb') as out:
            total = int(r.headers.get('Content-Length') or f.size or 0)
            while True:
                if cancelled and cancelled():
                    raise UpdateError('Téléchargement annulé.')
                chunk = r.read(1 << 16)
                if not chunk:
                    break
                done += len(chunk)
                if done > MAX_FILE:
                    raise UpdateError('Fichier trop gros.')
                h.update(chunk)
                out.write(chunk)
                if progress:
                    progress(done, total)
    except UpdateError:
        part.unlink(missing_ok=True)
        raise
    except Exception as exc:
        part.unlink(missing_ok=True)
        raise UpdateError(f'Téléchargement interrompu ({exc.__class__.__name__}).') from exc
    if h.hexdigest() != f.sha256:
        part.unlink(missing_ok=True)
        raise UpdateError('Le fichier téléchargé ne correspond pas à la somme de contrôle : il a été supprimé.')
    os.replace(part, dest)
    return dest


def launch_windows_installer(setup: Path) -> None:
    """Lance l'installeur en silencieux ; il attend la fermeture du navigateur puis le relance."""
    import subprocess
    if not setup.is_file():
        raise UpdateError('Installeur introuvable.')
    flags = 0x00000008 | 0x00000200   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([str(setup), '/S', '/RELAUNCH'], creationflags=flags, close_fds=True)  # noqa: S603
