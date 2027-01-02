"""Contenu du panneau « Favoris » : favoris quotidiens, projets (liens et fichiers), autres favoris. Commun à GTK et Qt."""
from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlencode

from core import bookmarks as BM, userfiles as UF

GROUPS = ('section', 'project', 'folder')          # lignes qui s'ouvrent et se ferment
MAX_FILES = 100                                    # par projet ; le reste se voit dans « Mes fichiers »
_ICONS = {'.url': '🔗', '.md': '📝', '.txt': '📝', '.pdf': '📕', '.epub': '📖', '.epubx': '📖', '.mp3': '🎵', '.ogg': '🎵', '.m4a': '🎵', '.flac': '🎵', '.wav': '🎵', '.mp4': '🎬', '.webm': '🎬', '.mkv': '🎬',
          '.jpg': '🖼', '.jpeg': '🖼', '.png': '🖼', '.gif': '🖼', '.webp': '🖼', '.svg': '🖼', '.xlsx': '📊', '.ods': '📊', '.csv': '📊'}


def _node(kind, label, url='', folder='', children=None) -> dict:
    return {'kind': kind, 'label': label, 'url': url, 'folder': folder, 'children': children or []}


def _files(app: Path, name: str) -> tuple[list[dict], bool]:
    """Fichiers du projet : documents/<projet> et les dossiers du même nom (books, images…). (lignes, il en reste)"""
    out = []
    for top in UF.DIRS:
        if top in ('bookmarks', 'databases'):
            continue
        root = app / top / name
        for cur, dirs, files in os.walk(root):
            dirs[:] = sorted((d for d in dirs if not d.startswith('.')), key=str.casefold)
            for f in sorted(files, key=lambda f: (f != 'projet.md', f.casefold())):
                if f.startswith('.'):
                    continue
                if len(out) >= MAX_FILES:
                    return out, True
                p = Path(cur, f)
                sub, ext = p.relative_to(root).as_posix(), p.suffix.lower()
                out.append(_node('file', f"{_ICONS.get(ext, '📄')} {sub[:-4] if ext == '.url' else sub}", p.relative_to(app).as_posix(), name))
    return out, False


def build(base_dir, tr) -> list[dict]:
    """tr(français, anglais). kind : section, project, folder, bookmark, file (url = chemin dans monapp), page (url = adresse), note."""
    by = {}
    for b in BM.load_bookmarks(base_dir):
        by.setdefault((b.folder or '').strip(), []).append(_node('bookmark', (b.title or b.url).strip() or b.url, b.url, (b.folder or '').strip()))
    app = UF.app_dir(base_dir)
    names = UF.projects(base_dir) if app else []

    def under(name):                               # dossier et sous-dossiers, sans tenir compte des majuscules
        n = name.casefold()
        return [x for f in [f for f in by if f.casefold() == n or f.casefold().startswith(n + '/')] for x in by.pop(f)]
    top = [_node('section', tr('⭐ Quotidiens', '⭐ Daily'), folder=UF.DAILY, children=under(UF.DAILY)
                 or [_node('note', tr('(vide : choisissez un favori, puis 📁)', '(empty: select a favourite, then 📁)'), folder=UF.DAILY)])]
    projects = []
    for name in names:
        rows, more = _files(app, name)
        where = tr('📂 Voir tout dans Mes fichiers', '📂 See all in My files') if more else tr('📂 Ouvrir le dossier', '📂 Open folder')
        projects.append(_node('project', f'📁 {name}', folder=name, children=under(name) + rows
                              + [_node('page', where, 'pb://files?' + urlencode({'d': 'documents/' + name}), name)]))
    if app:
        top.append(_node('section', tr('🗂 Projets', '🗂 Projects'), children=projects
                         or [_node('page', tr('＋ Créer un projet', '＋ Create a project'), 'pb://files?d=documents')]))
    loose = by.pop('', [])
    return top + [_node('folder', f'📁 {f}', folder=f, children=rows) for f, rows in by.items()] + loose


def folders(base_dir) -> list[str]:
    """Où classer un favori : quotidiens, projets, puis dossiers existants."""
    seen, out = set(), []
    for f in [UF.DAILY, *UF.projects(base_dir), *(b.folder.strip() for b in BM.load_bookmarks(base_dir) if b.folder)]:
        if f and f.casefold() not in seen:
            seen.add(f.casefold())
            out.append(f)
    return out
