"""Relais pb-media:// (version Linux) : donne à hls.js les flux vidéo que YouTube et CrowdBunker réservent à leurs propres pages.

Seules les pages vidéo du navigateur peuvent s'en servir (jeton secret), et seulement vers les serveurs de HOSTS.
"""
from __future__ import annotations

import re
import secrets
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, urlsplit

from gi.repository import Gio, GLib, WebKit2

SCHEME = 'pb-media'
PAGE = 'pb://videos'
HOSTS = ('.googlevideo.com', '.video-cdn.divulg.org')      # YouTube, CrowdBunker
MAX = 64_000_000
AGENT = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36'


def allowed(url: str) -> bool:
    try:
        p = urlsplit(url)
        return p.scheme == 'https' and p.port in (None, 443) and (p.hostname or '').endswith(HOSTS)
    except ValueError:
        return False


class _SameHosts(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, newurl) if allowed(newurl) else None


class MediaRelay:
    def __init__(self):
        self.token = secrets.token_urlsafe(18)
        self._contexts, self._pool = set(), ThreadPoolExecutor(6, 'pb-media')
        self._open = urllib.request.build_opener(_SameHosts()).open

    def install(self, context) -> None:
        if id(context) in self._contexts:
            return
        try:
            context.register_uri_scheme(SCHEME, self._on_request)
            sm = context.get_security_manager()
            sm.register_uri_scheme_as_secure(SCHEME)
            sm.register_uri_scheme_as_cors_enabled(SCHEME)
            self._contexts.add(id(context))
        except Exception as e:
            print('media relay unavailable:', e)

    def _on_request(self, request, *_a) -> None:
        q = parse_qs(urlsplit(request.get_uri() or '').query)
        url = (q.get('u') or [''])[0]
        if not secrets.compare_digest((q.get('k') or [''])[0].encode(), self.token.encode()) or not allowed(url):
            self._fail(request, 'refusé')
            return
        part = (q.get('r') or [''])[0]
        self._pool.submit(self._fetch, request, url, part if re.fullmatch(r'bytes=\d+-\d+', part) else '')

    def _fetch(self, request, url: str, part: str = '') -> None:
        try:
            head = {'User-Agent': AGENT, **({'Range': part} if part else {})}
            with self._open(urllib.request.Request(url, headers=head), timeout=20) as r:
                if part and r.status != 206:
                    raise OSError('morceau refusé')
                data, kind = r.read(MAX), r.headers.get('Content-Type') or 'application/octet-stream'
            GLib.idle_add(self._send, request, data, kind)
        except Exception as e:
            GLib.idle_add(self._fail, request, type(e).__name__)

    @staticmethod
    def _fail(request, why: str) -> bool:
        request.finish_error(GLib.Error.new_literal(Gio.io_error_quark(), why, Gio.IOErrorEnum.FAILED))
        return False

    @staticmethod
    def _send(request, data: bytes, kind: str) -> bool:
        from gi.repository import Soup
        resp = WebKit2.URISchemeResponse.new(Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(data)), len(data))
        head = Soup.MessageHeaders.new(Soup.MessageHeadersType.RESPONSE)
        head.append('Content-Type', kind)
        head.append('Access-Control-Allow-Origin', PAGE)
        head.append('X-Content-Type-Options', 'nosniff')
        resp.set_http_headers(head)
        resp.set_content_type(kind)
        request.finish_with_response(resp)
        return False
