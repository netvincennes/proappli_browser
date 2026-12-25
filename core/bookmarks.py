"""Marque-pages. Dans le dossier de l'utilisateur : un fichier .url par lien (Windows et Mac l'ouvrent d'un double-clic),
les sous-dossiers sont de vrais dossiers. Avant le choix de ce dossier : ancien fichier bookmarks.json."""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import List
from urllib.parse import quote

from core import userfiles

ORDER = '.ordre.json'
MAX_URL_FILE = 64 * 1024
MAX_FILES = 20000
_REFUSED = re.compile(r'\s*(javascript|data|vbscript|blob):|\s*pb:/*action', re.I)


@dataclass
class Bookmark:
    title: str
    url: str
    added_at: str = ""
    folder: str = ""
    path: str = ""          # fichier .url, relatif au dossier bookmarks ; vide avec l'ancien rangement

    @staticmethod
    def now_iso() -> str:
        return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def as_dicts(bookmarks: List[Bookmark]) -> list[dict]:
    return [{"title": b.title, "url": b.url, "added_at": b.added_at, "folder": b.folder} for b in bookmarks]


# --- fichiers .url ---------------------------------------------------------------------------------
def read_url_file(path) -> dict | None:
    """{'url', 'title', 'added'} d'un fichier .url, ou None. Les adresses qui lancent du code sont refusées."""
    path = Path(path)
    try:
        if path.stat().st_size > MAX_URL_FILE:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    if data[:2] in (b'\xff\xfe', b'\xfe\xff'):
        text = data.decode('utf-16', 'replace')
    else:
        try:
            text = data.decode('utf-8-sig')
        except UnicodeDecodeError:
            text = data.decode('cp1252', 'replace')
    section, found = '', {}
    for line in text.splitlines():
        line = line.strip()
        if line.startswith('[') and line.endswith(']'):
            section = line[1:-1].casefold()
        elif '=' in line:
            k, v = line.split('=', 1)
            found.setdefault((section, k.strip().casefold()), v.strip())
    url = found.get(('internetshortcut', 'url'), '')
    if not url or _REFUSED.match(url):
        return None
    title = found.get(('proappli', 'title'), '')
    # Fichier renommé dans l'explorateur : c'est son nom qui compte.
    if not title or re.sub(r' \(\d+\)$', '', path.stem) != userfiles.clean_name(title, 'lien'):
        title = path.stem
    return {'url': url, 'title': title, 'added': found.get(('proappli', 'added'), '')}


def norm_url(url: str) -> str:
    """Adresse sur une ligne, lettres accentuées encodées : la même écriture partout, donc pas de doublon."""
    url = re.sub(r'[\x00-\x1f\x7f]+', '', url or '').strip().replace(' ', '%20')
    return quote(url, safe="%/:=&?~#+!$,;'@()*[]|^`{}\\\"<>")


def write_url_file(path: Path, title: str, url: str, added: str = '') -> None:
    def flat(s):
        return re.sub(r'[\x00-\x1f\x7f]+', ' ', s).strip()
    data = f'[InternetShortcut]\r\nURL={norm_url(url)}\r\n\r\n[ProAppli]\r\nTitle={flat(title)}\r\nAdded={flat(added)}\r\n'
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name('.' + path.name + '.tmp')
    tmp.write_bytes(data.encode('utf-8'))
    os.replace(tmp, path)


def new_url_file(folder: Path, title: str, url: str, added: str = '') -> Path:
    if _REFUSED.match(url):
        raise OSError('Adresse refusée.')
    folder.mkdir(parents=True, exist_ok=True)
    p = userfiles.free_path(folder, userfiles.clean_name(title, 'lien') + '.url')
    write_url_file(p, title, url, added or Bookmark.now_iso())
    return p


def _walk(root: Path):
    n = 0
    for cur, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith('.'))
        for f in files:
            if f.lower().endswith('.url') and not f.startswith('.'):
                n += 1
                if n > MAX_FILES:
                    return
                yield Path(cur) / f


def _load_dir(root: Path) -> List[Bookmark]:
    try:
        order = {p: i for i, p in enumerate(json.loads((root / ORDER).read_text(encoding='utf-8')))}
    except (OSError, ValueError, TypeError):
        order = {}
    rows = []
    for p in _walk(root):
        d = read_url_file(p)
        if d is None:
            continue
        rel = p.relative_to(root).as_posix()
        folder = rel.rpartition('/')[0]
        try:
            m = p.stat().st_mtime
        except OSError:
            continue
        # Un fichier déposé à la main n'a pas encore de rang : il passe en tête, le plus récent d'abord.
        rows.append(((order.get(rel, -1), -m), Bookmark(d['title'], d['url'], d['added'], folder, rel)))
    rows.sort(key=lambda r: r[0])
    return [b for _k, b in rows]


def _save_order(root: Path, bookmarks: List[Bookmark]) -> None:
    userfiles.write_json(root / ORDER, [b.path for b in bookmarks], 0o644)


def _dir(base_dir) -> Path | None:
    d = userfiles.app_dir(base_dir)
    return d / 'bookmarks' if d else None


def copy_into(bookmarks: List[Bookmark], root: Path) -> tuple[int, int]:
    """Copie des marque-pages dans un dossier ; ceux qui y sont déjà sont laissés. (copiés, refusés)"""
    present = _load_dir(root)
    known = {(b.url, b.folder.casefold()) for b in present}
    fresh, skipped = [], 0
    for b in bookmarks:
        folder = userfiles.clean_folder(b.folder)
        if _REFUSED.match(b.url):
            skipped += 1
            continue
        if (norm_url(b.url), folder.casefold()) in known:
            continue
        known.add((norm_url(b.url), folder.casefold()))
        p = new_url_file(root / folder, b.title or b.url, b.url, b.added_at)
        fresh.append(Bookmark(b.title, b.url, b.added_at, folder, p.relative_to(root).as_posix()))
    _save_order(root, fresh + present)
    return len(fresh), skipped


# --- API commune -----------------------------------------------------------------------------------
def bookmarks_path(base_dir: Path) -> Path:
    """Dossier des fichiers .url, ou ancien fichier JSON."""
    return _dir(base_dir) or Path(base_dir) / "profiles" / "default" / "bookmarks.json"


def load_bookmarks(base_dir: Path) -> List[Bookmark]:
    root = _dir(base_dir)
    if root is not None:
        return _load_dir(root)
    try:
        data = json.loads(bookmarks_path(base_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    items: List[Bookmark] = []
    for row in data if isinstance(data, list) else []:
        url = str(row.get("url", "")).strip() if isinstance(row, dict) else ''
        if url:
            items.append(Bookmark(title=str(row.get("title", "")).strip() or url, url=url,
                                  added_at=str(row.get("added_at", "")).strip(), folder=str(row.get("folder", "")).strip()))
    return items


def save_bookmarks(base_dir: Path, bookmarks: List[Bookmark]) -> Path:
    """Enregistre la liste. Avec des fichiers .url, un lien absent de la liste n'est jamais effacé ici."""
    root = _dir(base_dir)
    if root is None:
        path = bookmarks_path(base_dir)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(as_dicts(bookmarks), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return path
    userfiles.need(base_dir)
    for b in bookmarks:
        b.folder = userfiles.clean_folder(b.folder)
        cur = root / b.path if b.path else None
        old = read_url_file(cur) if cur else None
        if old and (old['title'], old['url'], b.path.rpartition('/')[0]) == (b.title, b.url, b.folder):
            continue
        p = new_url_file(root / b.folder, b.title, b.url, b.added_at)
        if old and cur:
            cur.unlink(missing_ok=True)
        b.path = p.relative_to(root).as_posix()
    _save_order(root, bookmarks)
    return root


def add_bookmark(base_dir: Path, title: str, url: str, folder: str = "") -> List[Bookmark]:
    bookmarks = load_bookmarks(base_dir)
    title = (title or "").strip() or (url or "").strip()
    url = norm_url(url)
    folder = (folder or "").strip()
    if not url:
        return bookmarks
    for b in bookmarks:
        if b.url == url:
            b.title = title
            if folder:
                b.folder = folder
            save_bookmarks(base_dir, bookmarks)
            return bookmarks
    bookmarks.insert(0, Bookmark(title=title, url=url, added_at=Bookmark.now_iso(), folder=folder))
    save_bookmarks(base_dir, bookmarks)
    return bookmarks


def update_bookmark(base_dir: Path, old_url: str, title: str, url: str, folder: str = "") -> List[Bookmark]:
    bookmarks = load_bookmarks(base_dir)
    old_url = (old_url or "").strip()
    url = norm_url(url)
    for b in bookmarks:
        if b.url == old_url:
            b.title = (title or "").strip() or url
            b.url = url
            b.folder = (folder or "").strip()
            break
    save_bookmarks(base_dir, bookmarks)
    return bookmarks


def move_bookmark(base_dir: Path, url: str, direction: int) -> List[Bookmark]:
    """direction : -1 monte, +1 descend, parmi les liens du même dossier."""
    bookmarks = load_bookmarks(base_dir)
    idx = next((i for i, b in enumerate(bookmarks) if b.url == url), -1)
    if idx < 0:
        return bookmarks
    step = 1 if int(direction) > 0 else -1
    j = idx + step
    while 0 <= j < len(bookmarks) and bookmarks[j].folder != bookmarks[idx].folder:
        j += step
    if not 0 <= j < len(bookmarks):
        return bookmarks
    bookmarks[idx], bookmarks[j] = bookmarks[j], bookmarks[idx]
    save_bookmarks(base_dir, bookmarks)
    return bookmarks


def _drop(base_dir, gone) -> List[Bookmark]:
    root = _dir(base_dir)
    items = load_bookmarks(base_dir)
    keep = [b for b in items if not gone(b)]
    if root is not None:
        userfiles.need(base_dir)
        for b in items:
            if gone(b):
                (root / b.path).unlink(missing_ok=True)
    save_bookmarks(base_dir, keep)
    return keep


def remove_bookmark(base_dir: Path, url: str) -> List[Bookmark]:
    return _drop(base_dir, lambda b: b.url == url)


def dissolve_folder(base_dir: Path, folder: str) -> List[Bookmark]:
    """Retire un dossier : ses liens sont gardés, sans dossier. Le vrai dossier n'est effacé que s'il est vide."""
    items = load_bookmarks(base_dir)
    for b in items:
        if b.folder == folder:
            b.folder = ""
    save_bookmarks(base_dir, items)
    root = _dir(base_dir)
    if root is not None and userfiles.clean_folder(folder):
        try:
            os.rmdir(root / userfiles.clean_folder(folder))
        except OSError:
            pass
    return items
