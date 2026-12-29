"""Favoris des autres navigateurs (Firefox, Chrome, Chromium, Edge, Brave…) : trouvés sur cet ordinateur, ou lus dans un fichier HTML ou JSON.

Rien n'est modifié chez l'autre navigateur : sa base est copiée puis lue."""
from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import tempfile
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

from core.bookmarks import Bookmark

FIREFOX = {'Firefox': ('.mozilla/firefox', 'snap/firefox/common/.mozilla/firefox', '.var/app/org.mozilla.firefox/.mozilla/firefox', '.config/mozilla/firefox',
                       'Library/Application Support/Firefox/Profiles', '%APPDATA%/Mozilla/Firefox/Profiles'),
           'LibreWolf': ('.librewolf', '.var/app/io.gitlab.librewolf-community/.librewolf', '%APPDATA%/librewolf/Profiles')}
CHROMIUM = {'Chrome': ('.config/google-chrome', '.var/app/com.google.Chrome/config/google-chrome', 'Library/Application Support/Google/Chrome', '%LOCALAPPDATA%/Google/Chrome/User Data'),
            'Chromium': ('.config/chromium', 'snap/chromium/common/chromium', '.var/app/org.chromium.Chromium/config/chromium', 'Library/Application Support/Chromium', '%LOCALAPPDATA%/Chromium/User Data'),
            'Edge': ('.config/microsoft-edge', '.var/app/com.microsoft.Edge/config/microsoft-edge', 'Library/Application Support/Microsoft Edge', '%LOCALAPPDATA%/Microsoft/Edge/User Data'),
            'Brave': ('.config/BraveSoftware/Brave-Browser', '.var/app/com.brave.Browser/config/BraveSoftware/Brave-Browser', 'Library/Application Support/BraveSoftware/Brave-Browser', '%LOCALAPPDATA%/BraveSoftware/Brave-Browser/User Data'),
            'Vivaldi': ('.config/vivaldi', 'Library/Application Support/Vivaldi', '%LOCALAPPDATA%/Vivaldi/User Data')}
MAX_FILE = 200 * 1024 * 1024


def _folder(place: str, home: Path) -> Path | None:
    m = re.match(r'%(\w+)%/(.*)', place)
    if not m:
        return home / place
    return Path(os.environ[m[1]]) / m[2] if os.environ.get(m[1]) else None


def _when(seconds: float) -> str:
    try:
        return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec='seconds') if seconds > 0 else ''
    except (OverflowError, OSError, ValueError):
        return ''


def _add(out: list, title, url, added: str, folder: list[str]) -> None:
    url = str(url or '').strip()
    if re.match(r'(https?|ftp)://', url, re.I):         # ni place:, ni javascript:, ni about:
        out.append(Bookmark(re.sub(r'\s+', ' ', str(title or '')).strip() or url, url, added, '/'.join(f.replace('/', '-').strip() for f in folder if f and f.strip())))


def read_firefox(path: Path) -> list[Bookmark]:
    if path.stat().st_size > MAX_FILE:
        raise OSError('Ce fichier est trop gros.')
    with tempfile.TemporaryDirectory(prefix='pb-import-') as tmp:
        for end in ('', '-wal'):                        # Firefox ouvert : les derniers favoris sont dans le fichier -wal
            if Path(str(path) + end).is_file():
                shutil.copyfile(str(path) + end, Path(tmp) / ('places.sqlite' + end))
        db = sqlite3.connect(Path(tmp) / 'places.sqlite')
        try:
            rows = db.execute('SELECT b.id, b.type, b.parent, b.title, b.dateAdded, b.guid, p.url FROM moz_bookmarks b LEFT JOIN moz_places p ON p.id = b.fk ORDER BY b.parent, b.position').fetchall()
        except sqlite3.Error as e:
            raise OSError('Les favoris de Firefox sont illisibles.') from e
        finally:
            db.close()
    nodes, out = {r[0]: r for r in rows}, []
    for r in rows:
        if r[1] != 1:
            continue
        folder, up, seen = [], r[2], set()
        while up in nodes and up not in seen:
            seen.add(up)
            guid = nodes[up][5] or ''
            if guid == 'tags________':                  # une étiquette n'est pas un dossier
                break
            if not guid.endswith('____'):               # les racines de Firefox (menu, barre…) n'ont pas de nom utile
                folder.insert(0, nodes[up][3] or '')
            up = nodes[up][2]
        else:
            _add(out, r[3], r[6], _when((r[4] or 0) / 1e6), folder)
    return out


def read_chromium(path: Path) -> list[Bookmark]:
    if path.stat().st_size > MAX_FILE:
        raise OSError('Ce fichier est trop gros.')
    return _chromium(json.loads(path.read_text('utf-8', 'replace')))


def _chromium(data) -> list[Bookmark]:
    out: list = []

    def walk(node, folder):
        if not isinstance(node, dict) or len(folder) > 30:
            return
        if node.get('type') == 'url':
            try:
                added = _when(int(node.get('date_added') or 0) / 1e6 - 11644473600)
            except (TypeError, ValueError):
                added = ''
            _add(out, node.get('name'), node.get('url'), added, folder)
        for c in node.get('children') or []:
            walk(c, folder + [str(c.get('name') or '')] if isinstance(c, dict) and c.get('type') == 'folder' else folder)
    for root in (data.get('roots') or {}).values():
        walk(root, [])
    return out


class _Html(HTMLParser):
    """Fichier « bookmarks.html », que tous les navigateurs savent exporter."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.stack, self.name, self.link, self.text = [], [], None, None, ''

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'dl':
            self.stack.append(self.name or '')
            self.name = None
        elif tag == 'h3':
            self.text, self.name = '', ''
            self.root = 'personal_toolbar_folder' in a or 'unfiled_bookmarks_folder' in a
        elif tag == 'a':
            self.text, self.link = '', a

    def handle_endtag(self, tag):
        if tag == 'dl' and self.stack:
            self.stack.pop()
        elif tag == 'h3':
            self.name = '' if self.root else self.text
        elif tag == 'a' and self.link is not None:
            added = self.link.get('add_date') or ''
            _add(self.out, self.text, self.link.get('href'), _when(int(added)) if added.isdigit() else '', self.stack)
            self.link = None

    def handle_data(self, data):
        self.text += data


def read_file(path: Path) -> list[Bookmark]:
    """Fichier choisi par l'utilisateur : HTML exporté, JSON de Private Browser, ou fichier Bookmarks de Chromium."""
    if path.stat().st_size > MAX_FILE:
        raise OSError('Ce fichier est trop gros.')
    text = path.read_bytes().decode('utf-8-sig', 'replace')
    if text.lstrip()[:1] in ('{', '['):
        try:
            data = json.loads(text)
        except ValueError as e:
            raise OSError('Ce fichier JSON est illisible.') from e
        if isinstance(data, dict):
            return _chromium(data)
        out: list = []
        for r in data:
            if isinstance(r, dict):
                _add(out, r.get('title'), r.get('url'), str(r.get('added_at') or ''), str(r.get('folder') or '').split('/'))
        return out
    p = _Html()
    p.feed(text)
    return p.out


def sources(home: Path | None = None) -> list[dict]:
    """[{'id', 'name', 'path', 'read'}] : les navigateurs trouvés sur cet ordinateur."""
    home, out, seen = home or Path.home(), [], set()
    for names, pattern, read in ((FIREFOX, '*/places.sqlite', read_firefox), (CHROMIUM, '*/Bookmarks', read_chromium)):
        for name, places in names.items():
            for root in filter(None, (_folder(p, home) for p in places)):
                try:
                    files = sorted(root.glob(pattern))
                except OSError:
                    continue
                for f in files:
                    real = os.path.realpath(f)
                    if real not in seen:
                        seen.add(real)
                        out.append({'id': str(len(out)), 'name': name, 'profile': f.parent.name, 'path': f, 'read': read})
    return out
