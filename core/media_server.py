"""Musique, vidéos et images du dossier de l'utilisateur, servies au lecteur du navigateur seulement.

Écoute sur 127.0.0.1, adresse avec un jeton secret, et uniquement les sons, vidéos et images du dossier proappli."""
from __future__ import annotations

import os
import re
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from core import userfiles as UF

AUDIO = {'.mp3': 'audio/mpeg', '.m4a': 'audio/mp4', '.aac': 'audio/aac', '.ogg': 'audio/ogg', '.oga': 'audio/ogg', '.opus': 'audio/ogg', '.wav': 'audio/wav', '.flac': 'audio/flac'}
VIDEO = {'.mp4': 'video/mp4', '.m4v': 'video/mp4', '.webm': 'video/webm', '.ogv': 'video/ogg', '.mkv': 'video/x-matroska', '.mov': 'video/quicktime', '.avi': 'video/x-msvideo'}
IMAGE = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.gif': 'image/gif', '.webp': 'image/webp', '.svg': 'image/svg+xml', '.bmp': 'image/bmp',
         '.avif': 'image/avif', '.tif': 'image/tiff', '.tiff': 'image/tiff', '.heic': 'image/heic'}
CONVERT = {'.tif', '.tiff', '.heic'}         # formats que les navigateurs n'affichent pas
TYPES = {**AUDIO, **VIDEO, **IMAGE}
KINDS = {'music': AUDIO, 'videos': VIDEO}
MAX = 1000


def library(base_dir, kind: str, also: str = '') -> list[dict]:
    """[{rel, title, folder}] : contenu de music/ ou videos/, sous-dossiers compris. also : fichier rangé ailleurs, avec ses voisins."""
    root, types, out = UF.need(base_dir), KINDS[kind], []

    def add(folder: Path, deep: bool):
        for here, dirs, files in os.walk(folder):
            dirs[:] = sorted((d for d in dirs if not d.startswith('.')), key=str.casefold) if deep else []
            for f in sorted(files, key=lambda f: [int(x) if x.isdigit() else x.casefold() for x in re.split(r'(\d+)', f)]):
                p = Path(here, f)
                if not f.startswith('.') and p.suffix.lower() in types and len(out) < MAX:
                    sub = p.parent.relative_to(folder).as_posix()
                    out.append({'rel': p.relative_to(root).as_posix(), 'title': p.stem, 'folder': '' if sub == '.' else sub})
    if also and not also.startswith(kind + '/'):
        add(UF.resolve(base_dir, also).parent, False)
    else:
        add(root / kind, True)
    return out


class MediaServer:
    def __init__(self, base_dir):
        self.base_dir, self.token, self._srv = base_dir, secrets.token_urlsafe(24), None
        self.convert = None             # convert(chemin, côté maximal) -> image réduite en PNG ou JPEG

    def url(self, rel: str) -> str:
        if self._srv is None:
            self._srv = ThreadingHTTPServer(('127.0.0.1', 0), self._handler())
            self._srv.daemon_threads = True
            threading.Thread(target=self._srv.serve_forever, daemon=True).start()
        return f'http://127.0.0.1:{self._srv.server_port}/{self.token}/{quote(rel)}'

    def _handler(self):
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'
            timeout = 60

            def log_message(self, *_a):
                pass

            def _none(self, code):
                self.send_response(code)
                self.send_header('Content-Length', '0')
                self.end_headers()

            def do_HEAD(self):
                self._serve(False)

            def do_GET(self):
                self._serve(True)

            def _small(self, path, px, body):
                try:
                    data = outer.convert(path, px)
                except Exception:               # image abîmée ou format inconnu
                    return self._none(415)
                self.send_response(200)
                self.send_header('Content-Type', 'image/png' if data[:4] == b'\x89PNG' else 'image/jpeg')
                self.send_header('Content-Length', str(len(data)))
                self.send_header('Cache-Control', 'private, max-age=3600')
                self.end_headers()
                if body:
                    try:
                        self.wfile.write(data)
                    except OSError:
                        self.close_connection = True

            def _serve(self, body):
                token, _, rel = urlsplit(self.path).path.lstrip('/').partition('/')
                host = f'127.0.0.1:{self.server.server_port}'
                if not secrets.compare_digest(token.encode(), outer.token.encode()) or self.headers.get('Host') != host:
                    return self._none(404)
                try:
                    path = UF.resolve(outer.base_dir, unquote(rel))
                    kind = TYPES[path.suffix.lower()]
                    px = re.fullmatch(r'px=(\d{2,4})', urlsplit(self.path).query)
                    if px and kind.startswith('image/') and outer.convert:
                        return self._small(path, int(px[1]), body)
                    f = open(path, 'rb')
                except (OSError, KeyError):
                    return self._none(404)
                with f:
                    size = os.fstat(f.fileno()).st_size
                    first, last, code = 0, size - 1, 200
                    m = re.fullmatch(r'bytes=(\d*)-(\d*)', self.headers.get('Range') or '')
                    if m and (m[1] or m[2]):
                        first, last = (int(m[1]), min(int(m[2] or last), last)) if m[1] else (max(0, size - int(m[2])), last)
                        code = 206
                        if first > last:
                            self.send_response(416)
                            self.send_header('Content-Range', f'bytes */{size}')
                            self.send_header('Content-Length', '0')
                            return self.end_headers()
                    self.send_response(code)
                    self.send_header('Content-Type', kind)
                    self.send_header('Accept-Ranges', 'bytes')
                    self.send_header('Content-Length', str(last - first + 1))
                    self.send_header('X-Content-Type-Options', 'nosniff')
                    self.send_header('Cache-Control', 'no-store')
                    self.send_header('Content-Security-Policy', 'sandbox')          # un SVG ne lance aucun programme
                    if code == 206:
                        self.send_header('Content-Range', f'bytes {first}-{last}/{size}')
                    self.end_headers()
                    left = last - first + 1
                    f.seek(first)
                    try:
                        while body and left > 0 and (block := f.read(min(left, 1 << 18))):
                            self.wfile.write(block)
                            left -= len(block)
                    except OSError:             # le lecteur a changé de morceau
                        self.close_connection = True
        return Handler
