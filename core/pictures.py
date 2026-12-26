"""Images du dossier de l'utilisateur : albums (vrais dossiers), étiquettes et descriptions.

Étiquettes et descriptions sont dans monapp/databases/images.json, attachées au contenu de l'image :
renommer ou déplacer le fichier ne les perd pas."""
from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata
from pathlib import Path

from core import userfiles as UF
from core.media_server import IMAGE

ROOT = 'images'
MAX = 5000


def plain(t: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFD', str(t).casefold()) if not unicodedata.combining(c))


def split_tags(text: str) -> list[str]:
    out = {}
    for t in re.split(r'[,;#\n]+', str(text or '')):
        t = re.sub(r'\s+', ' ', t).strip()[:40]
        if t:
            out.setdefault(plain(t), t)
    return list(out.values())[:30]


def short(rel: str) -> str:
    return hashlib.sha1(rel.encode('utf-8', 'surrogatepass')).hexdigest()[:12]


class Pictures:
    def __init__(self, base_dir):
        self.base_dir = base_dir

    @property
    def _path(self) -> Path:
        return UF.need(self.base_dir) / 'databases' / 'images.json'

    def _read(self) -> dict:
        try:
            d = json.loads(self._path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            d = {}
        except ValueError:                      # fichier abîmé : gardé de côté, jamais écrasé
            os.replace(self._path, UF.free_path(self._path.parent, 'images-abime.json'))
            d = {}
        d = d if isinstance(d, dict) else {}
        for k in ('items', 'files'):
            if not isinstance(d.get(k), dict):
                d[k] = {}
        return d

    def _key(self, p: Path, st) -> str:
        with open(p, 'rb') as f:
            head = f.read(65536)
            f.seek(max(0, st.st_size - 4096))
            return hashlib.sha1(head + f.read() + str(st.st_size).encode()).hexdigest()[:20]

    def all(self) -> list[dict]:
        """Toutes les images, les plus récentes d'abord : rel, id, key, title, album, tags, text, time."""
        root = UF.need(self.base_dir) / ROOT
        d = self._read()
        old, files, out = d['files'], {}, []
        for here, dirs, names in os.walk(root):
            dirs[:] = [x for x in dirs if not x.startswith('.')]
            for n in names:
                p = Path(here, n)
                if n.startswith('.') or p.suffix.lower() not in IMAGE or len(out) >= MAX:
                    continue
                rel = p.relative_to(root.parent).as_posix()
                try:
                    st = p.stat()
                    was = old.get(rel)
                    key = was[2] if was and was[:2] == [st.st_size, st.st_mtime_ns] else self._key(p, st)
                except (OSError, TypeError, IndexError):
                    continue
                files[rel] = [st.st_size, st.st_mtime_ns, key]
                it = d['items'].get(key) or {}
                album = p.parent.relative_to(root).as_posix()
                out.append({'rel': rel, 'id': short(rel), 'key': key, 'title': p.stem, 'album': '' if album == '.' else album,
                            'tags': list(it.get('tags') or []), 'text': str(it.get('text') or ''), 'source': str(it.get('source') or ''), 'time': st.st_mtime})
        if files != old:
            d['files'] = files
            UF.write_json(self._path, d)
        return sorted(out, key=lambda x: (-x['time'], x['rel']))

    def albums(self) -> list[str]:
        root = UF.need(self.base_dir) / ROOT
        out = []
        for here, dirs, _n in os.walk(root):
            dirs[:] = [x for x in dirs if not x.startswith('.')]
            out += [Path(here, x).relative_to(root).as_posix() for x in dirs]
        return sorted(out, key=plain)

    def edit(self, pics: list[dict], tags=None, text=None, add=(), source=None) -> None:
        """tags, text, source : remplacent ; add : étiquettes ajoutées."""
        d = self._read()
        for x in pics:
            it = d['items'].setdefault(x['key'], {})
            if tags is not None:
                it['tags'] = list(tags)
            if add:
                it['tags'] = split_tags(','.join([*(it.get('tags') or []), *add]))
            if text is not None:
                it['text'] = str(text).strip()[:2000]
            if source is not None:
                it['source'] = str(source).strip()[:600]
            if not any(it.get(k) for k in ('tags', 'text', 'source')):
                del d['items'][x['key']]
        UF.write_json(self._path, d)

    def add_data(self, data: bytes, name: str, album: str = '', text: str = '', source: str = '') -> str:
        """Enregistre une image reçue du web ; une image déjà présente n'est pas copiée deux fois."""
        folder = UF.resolve(self.base_dir, f'{ROOT}/{album}'.rstrip('/'))
        folder.mkdir(parents=True, exist_ok=True)
        p = UF.free_path(folder, UF.clean_name(Path(name).stem, 'image') + Path(name).suffix)
        tmp = p.with_name('.' + p.name + '.part')
        try:
            tmp.write_bytes(data)
            key = self._key(tmp, tmp.stat())
            same = next((x for x in self.all() if x['key'] == key), None)
            if same:
                return same['rel']
            os.replace(tmp, p)
        finally:
            tmp.unlink(missing_ok=True)
        rel = p.relative_to(UF.need(self.base_dir).resolve()).as_posix()
        self.edit([{'key': key}], text=text, source=source)
        return rel

    def move(self, pics: list[dict], album: str) -> list[str]:
        root = UF.need(self.base_dir)
        folder = UF.resolve(self.base_dir, f'{ROOT}/{album}'.rstrip('/'))
        if not folder.is_dir():
            raise OSError('Album introuvable.')
        out = []
        for x in pics:
            src = UF.resolve(self.base_dir, x['rel'])
            if src.parent != folder:
                dst = UF.free_path(folder, src.name)
                os.rename(src, dst)
                src = dst
            out.append(src.relative_to(root.resolve()).as_posix())
        return out

    def new_album(self, parent: str, name: str) -> str:
        name = UF.clean_name(name, '')
        if not name or name.startswith('.'):
            raise OSError('Donnez un nom à l’album.')
        p = UF.resolve(self.base_dir, f'{ROOT}/{parent}/{name}')
        if p.exists():
            raise OSError(f'« {name} » existe déjà.')
        p.mkdir(parents=True)
        return f'{parent}/{name}'.strip('/')


def matches(x: dict, words: str) -> bool:
    text = plain(' '.join([x['title'], x['album'], x['text'], *x['tags']]))
    return all(w in text for w in plain(words).split())
