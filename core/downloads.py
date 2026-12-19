"""Téléchargements : liste en cours et historique (pb://downloads).

Historique dans profiles/default/downloads.json (lisible par l'utilisateur seul).
Les téléchargements des onglets privés restent en mémoire : jamais écrits dans l'historique.
Aucune fonction de ce module n'utilise le réseau.
"""
from __future__ import annotations

import json
import os
import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

MAX_HISTORY = 500
ACTIVE = 'active'
DONE = 'done'
FAILED = 'failed'
CANCELLED = 'cancelled'

# Fichiers qui peuvent lancer un programme : confirmation avant « Ouvrir ».
RISKY_SUFFIXES = {
    '.exe', '.msi', '.bat', '.cmd', '.com', '.scr', '.ps1', '.vbs', '.js', '.jse', '.wsf', '.hta', '.lnk', '.reg',
    '.jar', '.sh', '.run', '.desktop', '.appimage', '.py', '.pl', '.deb', '.rpm', '.flatpakref', '.dmg', '.pkg',
}


def safe_name(name: str) -> str:
    """Nom de fichier proposé par un site → nom sans chemin ni caractère interdit (Linux et Windows)."""
    n = re.sub(r'[\x00-\x1f\x7f]', '', str(name or '')).replace('\\', '/').split('/')[-1]
    n = re.sub(r'[<>:"|?*]', '_', n).strip().strip('.').strip()
    if len(n.encode('utf-8')) > 200:
        stem, suffix = os.path.splitext(n)
        suffix = suffix[:20]
        n = stem.encode('utf-8')[:200 - len(suffix.encode('utf-8'))].decode('utf-8', 'ignore') + suffix
    return n or 'telechargement'


def unique_path(folder: Path, name: str) -> Path:
    """Chemin libre dans le dossier : rapport.pdf, rapport (1).pdf, rapport (2).pdf…"""
    p = Path(folder) / safe_name(name)
    stem, suffix = p.stem, p.suffix
    if stem.endswith('.tar'):
        stem, suffix = stem[:-4], '.tar' + suffix
    i = 1
    while p.exists():
        p = Path(folder) / f'{stem} ({i}){suffix}'
        i += 1
    return p


def human_size(n: int, lang: str = 'fr') -> str:
    units = ('B', 'KB', 'MB', 'GB', 'TB') if lang == 'en' else ('o', 'Ko', 'Mo', 'Go', 'To')
    v = float(max(0, n))
    i = 0
    while v >= 1024 and i < len(units) - 1:
        v /= 1024
        i += 1
    text = f'{v:.0f}' if i == 0 or v >= 100 else f'{v:.1f}'
    return (text if lang == 'en' else text.replace('.', ',')) + ' ' + units[i]


@dataclass
class Item:
    url: str = ''
    path: str = ''
    state: str = ACTIVE
    received: int = 0
    total: int = 0
    started: float = field(default_factory=time.time)
    ended: float = 0.0
    error: str = ''
    private: bool = False
    id: str = field(default_factory=lambda: uuid.uuid4().hex)

    @property
    def name(self) -> str:
        return Path(self.path).name if self.path else ''

    @property
    def percent(self) -> int | None:
        if self.state == DONE:
            return 100
        return min(99, 100 * self.received // self.total) if self.total > 0 else None

    @property
    def speed(self) -> float:
        dt = time.time() - self.started
        return self.received / dt if dt > 0.5 else 0.0


class DownloadStore:
    def __init__(self, profile_dir: Path):
        self.path = Path(profile_dir) / 'downloads.json'
        self.items: list[Item] = []     # du plus récent au plus ancien
        self.load()

    def load(self) -> None:
        try:
            rows = json.loads(self.path.read_text(encoding='utf-8')).get('items', [])
        except (OSError, ValueError, AttributeError):
            return
        known = set(Item.__dataclass_fields__)
        for row in rows:
            try:
                it = Item(**{k: v for k, v in row.items() if k in known})
            except (TypeError, AttributeError):
                continue
            if it.state == ACTIVE:      # navigateur fermé pendant le téléchargement
                it.state, it.error = FAILED, 'interrupted'
            self.items.append(it)

    def save(self) -> None:
        rows = [asdict(x) for x in self.items if not x.private][:MAX_HISTORY]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix('.tmp')
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as fh:
            json.dump({'v': 1, 'items': rows}, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    def add(self, url: str, path, private: bool = False, total: int = 0) -> Item:
        url = str(url or '')
        if not url.startswith(('http://', 'https://')):
            url = url.split(':', 1)[0] + ':' if ':' in url else ''    # blob:, data: : inutilisable plus tard
        it = Item(url=url[:4000], path=str(path), private=private, total=max(0, int(total or 0)))
        self.items.insert(0, it)
        self.save()
        return it

    def finish(self, it: Item, state: str, error: str = '') -> None:
        if it.state != ACTIVE:
            return
        it.state, it.error, it.ended = state, error, time.time()
        if state == DONE:
            try:
                it.received = it.total = Path(it.path).stat().st_size
            except OSError:
                pass
        self.save()

    def get(self, iid: str) -> Item | None:
        return next((x for x in self.items if x.id == iid), None)

    def active(self) -> list[Item]:
        return [x for x in self.items if x.state == ACTIVE]

    def remove(self, iid: str) -> None:
        self.items = [x for x in self.items if x.id != iid or x.state == ACTIVE]
        self.save()

    def clear(self) -> None:
        """Vide l'historique (les fichiers restent sur le disque, les téléchargements en cours continuent)."""
        self.items = self.active()
        self.save()


def download_store_for(base_dir: Path) -> DownloadStore:
    return DownloadStore(Path(base_dir) / 'profiles' / 'default')
