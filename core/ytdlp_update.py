"""Linux : yt-dlp récent pour Private Browser, à la demande de l'utilisateur.

Les paquets des distributions vieillissent vite, et YouTube refuse alors les vidéos (403). Le fichier officiel (3 Mo)
est placé dans le dossier de données du navigateur ; le reste du système n'est pas touché.
Windows et Mac : yt-dlp est livré avec l'application."""
from __future__ import annotations

import datetime as dt
import hashlib
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

RELEASE = 'https://github.com/yt-dlp/yt-dlp/releases/latest/download/'
OLD_DAYS = 45


def own_path() -> Path:
    base = os.environ.get('PRIVATE_BROWSER_HOME') or Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share') / 'private-browser'
    return Path(base) / 'bin' / 'yt-dlp'


def possible() -> bool:
    return sys.platform.startswith('linux') and not getattr(sys, 'frozen', False)


def version(exe: str) -> str:
    try:
        return subprocess.run([exe, '--ignore-config', '--version'], capture_output=True, text=True, timeout=20).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ''


def is_old(text: str, today: dt.date | None = None) -> bool:
    m = re.match(r'(\d{4})\.(\d{2})\.(\d{2})', text or '')
    try:
        return not m or ((today or dt.date.today()) - dt.date(*map(int, m.groups()))).days > OLD_DAYS
    except ValueError:
        return True


def _get(url: str, limit: int) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'PrivateBrowser'}), timeout=30) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise RuntimeError('Fichier trop gros.')
    return data


def install() -> str:
    """Télécharge, contrôle la somme SHA-256 publiée, essaie, puis met en place. Renvoie la version."""
    if not possible():
        raise RuntimeError("yt-dlp est livré avec l'application : installez la dernière version de Private Browser.")
    sums, data = _get(RELEASE + 'SHA2-256SUMS', 100_000).decode('ascii', 'replace'), _get(RELEASE + 'yt-dlp', 30_000_000)
    wanted = next((line.split()[0] for line in sums.splitlines() if line.split()[1:] == ['yt-dlp']), '')
    if hashlib.sha256(data).hexdigest() != wanted:
        raise RuntimeError('Le fichier reçu ne correspond pas à sa somme de contrôle. Réessayez plus tard.')
    target = own_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix='yt-dlp-')
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
        os.chmod(tmp, 0o755)
        got = version(tmp)
        if not got:
            raise RuntimeError('Le nouveau yt-dlp ne démarre pas sur cet ordinateur (Python 3.10 ou plus récent est nécessaire).')
        os.replace(tmp, target)
        return got
    finally:
        Path(tmp).unlink(missing_ok=True)
