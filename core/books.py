"""Livres (pb://books) : bibliothèque locale, conversion EPUB / texte / HTML, recherche de livres libres.

Données dans proappli/monapp/books/ (voir core/userfiles.py), avec de vrais noms et de vrais dossiers ; avant le
choix de ce dossier, dans profiles/default/books/ : library.json et un fichier par livre. Rien n'est envoyé
sur Internet, sauf les recherches et téléchargements demandés par l'utilisateur.

Un livre vient d'Internet : son contenu n'est jamais affiché tel quel. Il est réécrit avec une courte
liste de balises, sans script, sans style et sans lien vers l'extérieur.
"""
from __future__ import annotations

import base64
import hashlib
import html
import io
import json
import os
import posixpath
import re
import time
import urllib.request
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, unquote, urlencode, urlsplit
from xml.etree import ElementTree as ET

from core import userfiles
from core.i18n import L
from core.speech import VOICES

UA = 'Mozilla/5.0 PrivateBrowser'
MAX_BOOK = 80 * 1024 * 1024          # fichier téléchargé ou importé
MAX_UNZIPPED = 600 * 1024 * 1024     # contre les « bombes zip »
MAX_PART = 30 * 1024 * 1024
MAX_IMAGE = 4 * 1024 * 1024
MAX_IMAGES_PER_CHAPTER = 25 * 1024 * 1024
TEXT_CHAPTER = 60_000
EXTRACT = 1000                       # livre protégé : copie, impression ou question à l’IA, en caractères
BOOK_SUFFIXES = ('.epub', '.epubx', '.txt', '.html', '.htm', '.xhtml')


class BookError(Exception):
    """Erreur à montrer telle quelle à l'utilisateur."""


def esc(text) -> str:
    """Texte venu d'un livre ou d'un site → HTML, sans jamais former une adresse d'action interne."""
    return html.escape(str(text or ''), quote=True).replace('pb://', 'pb:&#8203;//')


# --- conversion ------------------------------------------------------------------------------------
_LEAF = {'p', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'pre', 'figcaption', 'dt', 'caption'}
_KEEP = {'blockquote', 'ul', 'ol', 'li', 'dl', 'dd', 'table', 'thead', 'tbody', 'tfoot', 'tr', 'td', 'th', 'figure'}
_BREAK = {'div', 'section', 'article', 'header', 'footer', 'main', 'aside', 'nav', 'body', 'center', 'address', 'form'}
_INLINE = {'em', 'i', 'b', 'strong', 'small', 'sup', 'sub', 'cite', 'q', 'code', 's', 'u'}
_SKIP = {'script', 'style', 'head', 'title', 'iframe', 'object', 'embed', 'template', 'noscript', 'math',
         'audio', 'video', 'select', 'textarea', 'button'}


def anchor_id(value: str) -> str:
    return 'a-' + re.sub(r'[^\w.-]', '_', value or '')[:120]


class _Rewriter(HTMLParser):
    """Réécrit une page de livre avec des balises simples ; chaque paragraphe reçoit un numéro (id p0, p1…)."""

    def __init__(self, image=None, link=None, first: int = 0):
        super().__init__(convert_charrefs=True)
        self.first = first              # numéro du premier paragraphe
        self.out: list[str] = []
        self.paras: list[str] = []      # texte de chaque paragraphe, pour la lecture vocale
        self.stack: list[str] = []
        self.buf: list[str] = []
        self.leaf = ''
        self.skip = 0
        self.drop, self.drop_depth = '', 0     # notice légale (en anglais) du Projet Gutenberg
        self.ids: list[str] = []
        self.image, self.link = image, link
        self.heading = ''

    # paragraphes
    def _open_leaf(self, tag):
        self._close_leaf()
        self.leaf = tag
        self.leaf_depth = len(self.stack)
        self.leaf_at = len(self.out)
        self.out.append('')
        self.buf = []
        self._flush_ids()

    def _close_leaf(self):
        if not self.leaf:
            return
        while len(self.stack) > self.leaf_depth:
            self.out.append(f'</{self.stack.pop()}>')
        text = re.sub(r'\s+', ' ', ''.join(self.buf)).strip()
        if text:
            n = self.first + len(self.paras)
            self.paras.append(text)
            if not self.heading and self.leaf in ('h1', 'h2', 'h3', 'h4'):
                self.heading = text[:160]
            # h1 est réservé au titre du livre dans la page de lecture
            tag = 'h2' if self.leaf == 'h1' else self.leaf
            self.out[self.leaf_at] = f"<{tag} id='p{n}'>"
            self.out.append(f'</{tag}>\n')
        elif any('<img' in x or ' id=' in x for x in self.out[self.leaf_at:]):
            self.out[self.leaf_at] = '<div>'
            self.out.append('</div>\n')
        else:
            del self.out[self.leaf_at:]
        self.leaf = ''

    def _flush_ids(self):
        for i in self.ids:
            self.out.append(f"<span id='{anchor_id(i)}'></span>")
        self.ids = []

    def handle_starttag(self, tag, attrs):
        tag = tag.split(':')[-1]
        if self.drop:
            self.drop_depth += tag == self.drop
            return
        if tag in ('section', 'div', 'header', 'footer') and dict(attrs).get('id') in ('pg-header', 'pg-footer'):
            self._close_leaf()
            self.drop, self.drop_depth = tag, 1
            return
        if tag in _SKIP:
            self.skip += 1
            return
        if self.skip:
            return
        a = {k.split(':')[-1]: (v or '') for k, v in attrs}
        ident = a.get('id') or (a.get('name') if tag == 'a' else '')
        if ident:
            self.ids.append(ident)
            if self.leaf and tag not in _LEAF | _KEEP | _BREAK:
                self._flush_ids()
        if tag in _LEAF:
            self._open_leaf(tag)
        elif tag in _KEEP:
            self._close_leaf()
            self.out.append(f'<{tag}>')
            self.stack.append(tag)
        elif tag in _BREAK:
            self._close_leaf()
        elif tag == 'br':
            if self.leaf:
                self.out.append('<br>')
                self.buf.append(' ')
        elif tag == 'hr':
            self._close_leaf()
            self.out.append('<hr>')
        elif tag in ('img', 'image'):
            src = self.image(a.get('src') or a.get('href') or '') if self.image else ''
            if src:
                if not self.leaf:
                    self._open_leaf('p')
                self.out.append(f"<img src='{src}' alt='{esc(a.get('alt', ''))}'>")
            elif a.get('alt'):
                self.handle_data(' ' + a['alt'] + ' ')
        elif tag in _INLINE or tag == 'a':
            if not self.leaf:
                self._open_leaf('p')
            href = self.link(a.get('href', '')) if tag == 'a' and self.link and a.get('href') else ''
            if tag == 'a':
                if not href:
                    return
                self.out.append(f"<a href='{html.escape(href, quote=True)}'>")
            else:
                self.out.append(f'<{tag}>')
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag.split(':')[-1] not in ('br', 'hr', 'img', 'image'):
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        tag = tag.split(':')[-1]
        if self.drop:
            self.drop_depth -= tag == self.drop
            if not self.drop_depth:
                self.drop = ''
            return
        if tag in _SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        if tag in _LEAF | _BREAK:
            self._close_leaf()
        elif tag in _KEEP:
            self._close_leaf()
            if tag in self.stack:
                while self.stack:
                    t = self.stack.pop()
                    self.out.append(f'</{t}>')
                    if t == tag:
                        break
        elif self.leaf and tag in self.stack[self.leaf_depth:]:
            while self.stack:
                t = self.stack.pop()
                self.out.append(f'</{t}>')
                if t == tag:
                    break

    def handle_data(self, data):
        if self.skip or self.drop:
            return
        if not self.leaf:
            if not data.strip():
                return
            self._open_leaf('p')
        self.out.append(esc(data))
        self.buf.append(data)

    def result(self) -> dict:
        self.close()
        self._close_leaf()
        while self.stack:
            self.out.append(f'</{self.stack.pop()}>')
        self._flush_ids()
        return {'html': ''.join(self.out), 'paras': self.paras, 'heading': self.heading}


def rewrite_html(markup: str, image=None, link=None, first: int = 0) -> dict:
    # Balises vides écrites à la mode XML : HTMLParser les croirait jamais refermées.
    markup = re.sub(r'<(script|style|title|iframe|template|noscript|textarea)\b([^<>]*)/>', '', markup, flags=re.I)
    r = _Rewriter(image, link, first)
    r.feed(markup)
    return r.result()


def _decode(data: bytes) -> str:
    if data[:2] in (b'\xff\xfe', b'\xfe\xff'):
        return data.decode('utf-16', 'replace')
    try:
        return data.decode('utf-8-sig')
    except UnicodeDecodeError:
        return data.decode('cp1252', 'replace')


def _xml(data: bytes):
    if b'<!ENTITY' in data:
        raise BookError('Fichier EPUB refusé : contenu XML inhabituel.')
    try:
        return ET.fromstring(data)
    except ET.ParseError as e:
        raise BookError('Fichier EPUB abîmé.') from e


def _local(el) -> str:
    return el.tag.rsplit('}', 1)[-1] if isinstance(el.tag, str) else ''


def _find_all(root, name):
    return [x for x in root.iter() if _local(x) == name]


class Book:
    """Livre ouvert : title, author, lang, count, chapter(i) et toc [(titre, chapitre, ancre, niveau)]."""
    title = author = lang = ''
    buyer = ''              # npub de l'acheteur, pour un livre protégé (.epubx)
    toc: list
    count = 0

    def _load(self, i: int) -> dict:
        raise NotImplementedError

    def chapter(self, i: int) -> dict:
        cache = self.__dict__.setdefault('_cache', {})
        if i not in cache:
            if len(cache) > 12:
                cache.pop(next(iter(cache)))
            cache[i] = self._load(i)
        return cache[i]


class EpubBook(Book):
    def __init__(self, path, book_id: str = ''):       # path : fichier, ou livre déchiffré en mémoire
        self.book_id = book_id
        try:
            self.zip = zipfile.ZipFile(path)
        except (zipfile.BadZipFile, OSError) as e:
            raise BookError('Ce fichier n’est pas un livre EPUB lisible.') from e
        infos = self.zip.infolist()
        if sum(x.file_size for x in infos) > MAX_UNZIPPED:
            raise BookError('Livre refusé : son contenu décompressé est trop gros.')
        self.names = {x.filename: x for x in infos}
        self._check_drm()
        roots = _find_all(_xml(self._read('META-INF/container.xml')), 'rootfile')
        opf_path = unquote(roots[0].get('full-path') or '') if roots else ''
        opf = _xml(self._read(opf_path))
        self.base = posixpath.dirname(opf_path)

        def meta(name):
            return [(x.text or '').strip() for x in _find_all(opf, name) if (x.text or '').strip()]
        self.title = (meta('title') or [''])[0][:300]
        self.author = ', '.join(meta('creator'))[:200]
        self.lang = re.sub(r'[^A-Za-z-]', '', (meta('language') or [''])[0])[:12]
        items = {x.get('id'): x for x in _find_all(opf, 'item')}
        self.spine = []
        for ref in _find_all(opf, 'itemref'):
            it = items.get(ref.get('idref'))
            if it is not None and 'html' in (it.get('media-type') or ''):
                p = self._resolve(self.base, it.get('href') or '')[0]
                if p in self.names:
                    self.spine.append(p)
        if not self.spine:
            raise BookError('Ce livre EPUB ne contient aucun texte.')
        # Livres numérisés : une page par fichier. On les regroupe en parties d'une longueur agréable.
        sizes = [self.names[p].file_size for p in self.spine]
        self.groups: list[list[str]] = []
        small, room = len(sizes) > 30 and sum(sizes) / len(sizes) < 6000, 0
        for p, size in zip(self.spine, sizes):
            if small and self.groups and room + size < 40_000:
                self.groups[-1].append(p)
                room += size
            else:
                self.groups.append([p])
                room = size
        self.index = {p: i for i, g in enumerate(self.groups) for p in g}
        self.count = len(self.groups)
        self.toc = self._read_toc(opf, items)

    def _check_drm(self):
        if 'META-INF/encryption.xml' not in self.names:
            return
        root = _xml(self._read('META-INF/encryption.xml'))
        for m in _find_all(root, 'EncryptionMethod'):
            algo = m.get('Algorithm') or ''
            if 'embedding' not in algo and 'font' not in algo.lower() and '/RC' not in algo:
                raise BookError('Ce livre est protégé par un verrou numérique (DRM) : il ne peut pas être lu ici.')

    def _read(self, name: str, limit: int = MAX_PART) -> bytes:
        info = self.names.get(name)
        if info is None:
            raise BookError('Fichier EPUB incomplet.')
        if info.file_size > limit:
            raise BookError('Une partie de ce livre est trop grosse.')
        try:
            with self.zip.open(info) as f:
                return f.read(limit + 1)[:limit]
        except (zipfile.BadZipFile, RuntimeError, OSError, NotImplementedError, EOFError) as e:
            raise BookError('Fichier EPUB abîmé.') from e
        except Exception as e:          # zlib.error
            raise BookError('Fichier EPUB abîmé.') from e

    @staticmethod
    def _resolve(folder: str, href: str):
        path, _, frag = href.partition('#')
        path = posixpath.normpath(posixpath.join(folder, unquote(path))) if path else ''
        return path, unquote(frag)

    def _read_toc(self, opf, items) -> list:
        found = []

        def add(title, folder, href, level):
            p, frag = self._resolve(folder, href or '')
            title = re.sub(r'\s+', ' ', title or '').strip()
            if title and p in self.index and len(found) < 3000:
                found.append((title[:200], self.index[p], anchor_id(frag) if frag else '', min(level, 4)))
        try:
            nav = next((x for x in items.values() if 'nav' in (x.get('properties') or '').split()), None)
            if nav is not None:
                p = self._resolve(self.base, nav.get('href') or '')[0]
                folder = posixpath.dirname(p)
                root = _xml(re.sub(rb'&(?!amp;|lt;|gt;|quot;|apos;|#)\w+;', b' ', self._read(p)))
                navs = _find_all(root, 'nav')
                navs = [n for n in navs if any(k.endswith('type') and v == 'toc' for k, v in n.attrib.items())] or navs[:1]

                def walk(el, level):
                    for c in el:
                        if _local(c) == 'a':
                            add(''.join(c.itertext()), folder, c.get('href'), level)
                        else:
                            walk(c, level + (_local(c) == 'ol'))
                for n in navs[:1]:
                    walk(n, -1)
            if not found:
                ncx = next((x for x in items.values() if 'ncx' in (x.get('media-type') or '')), None)
                if ncx is not None:
                    p = self._resolve(self.base, ncx.get('href') or '')[0]
                    folder = posixpath.dirname(p)

                    def points(el, level):
                        for c in el:
                            if _local(c) == 'navPoint':
                                label = next((t for t in c if _local(t) == 'navLabel'), None)
                                content = next((t for t in c if _local(t) == 'content'), None)
                                if label is not None and content is not None:
                                    add(''.join(label.itertext()), folder, content.get('src'), level)
                                points(c, level + 1)
                            elif _local(c) == 'navMap':
                                points(c, 0)
                    points(_xml(self._read(p)), 0)
        except BookError:
            pass
        return found

    def _load(self, i: int) -> dict:
        used = [0]
        parts, paras, heading = [], [], ''
        for path in self.groups[i]:
            d = self._load_file(i, path, used, len(paras))
            parts.append(d['html'])
            paras += d['paras']
            heading = heading or d['heading']
        return {'html': ''.join(parts), 'paras': paras, 'heading': heading}

    def _load_file(self, i: int, path: str, used: list, first: int) -> dict:
        folder = posixpath.dirname(path)

        def image(src):
            p = self._resolve(folder, src)[0]
            info = self.names.get(p)
            if info is None or info.file_size > MAX_IMAGE or used[0] + info.file_size > MAX_IMAGES_PER_CHAPTER:
                return ''
            data = self._read(p, MAX_IMAGE)
            kind = ('image/png' if data[:8] == b'\x89PNG\r\n\x1a\n' else 'image/jpeg' if data[:3] == b'\xff\xd8\xff'
                    else 'image/gif' if data[:4] == b'GIF8'
                    else 'image/webp' if data[:4] == b'RIFF' and data[8:12] == b'WEBP' else '')
            if not kind:
                return ''
            used[0] += len(data)
            return f'data:{kind};base64,' + base64.b64encode(data).decode('ascii')

        def link(href):
            if urlsplit(href).scheme or not self.book_id:
                return ''            # aucun lien vers l'extérieur
            p, frag = self._resolve(folder, href)
            n = self.index.get(p) if p else i
            if n is None:
                return ''
            return f'pb://books?read={self.book_id}&ch={n}' + (f'&a={quote(anchor_id(frag))}' if frag else '')
        return rewrite_html(_decode(self._read(path)), image, link, first)


_CHAPTER = re.compile(r'^\s*((chapitre|chapter|livre|partie|part|book|acte|act|scène|prologue|épilogue|epilogue|préface|'
                      r'preface)\b.{0,70}|[IVXLC]{1,7}\.?)\s*$', re.I)


class PlainBook(Book):
    """Texte brut, découpé en paragraphes et en chapitres."""

    def __init__(self, text: str, title: str = ''):
        self.title = title
        text = text.replace('\r\n', '\n').replace('\r', '\n').replace('\x00', '')
        blocks = [b.strip('\n') for b in re.split(r'\n\s*\n', text) if b.strip()]
        if len(blocks) < 5 and text.count('\n') > 20:      # un paragraphe par ligne
            blocks = [b for b in text.split('\n') if b.strip()]
        self.parts, cur, size = [], [], 0
        self.toc = []
        for b in blocks:
            head = '\n' not in b and bool(_CHAPTER.match(b))
            if cur and ((head and size > 400) or size > TEXT_CHAPTER):
                self.parts.append(cur)
                cur, size = [], 0
            if head:
                self.toc.append((b.strip()[:200], len(self.parts), '', 0))
            cur.append((head, b))
            size += len(b)
        if cur:
            self.parts.append(cur)
        if not self.parts:
            raise BookError('Ce fichier ne contient aucun texte.')
        self.count = len(self.parts)

    def _load(self, i):
        out, paras, heading = [], [], ''
        for head, b in self.parts[i]:
            n, t = len(paras), re.sub(r'\s+', ' ', b).strip()
            tag = 'h2' if head else 'p'
            heading = heading or (t[:160] if head else '')
            # vers et dialogues : lignes courtes gardées telles quelles
            lines = b.strip().split('\n')
            body = '<br>'.join(esc(x.strip()) for x in lines) if len(lines) > 1 and max(map(len, lines)) < 50 else esc(t)
            out.append(f"<{tag} id='p{n}'>{body}</{tag}>\n")
            paras.append(t)
        return {'html': ''.join(out), 'paras': paras, 'heading': heading}


class HtmlBook(Book):
    def __init__(self, markup: str, title: str = ''):
        m = re.search(r'<title[^>]*>(.*?)</title>', markup, re.I | re.S)
        self.title = (re.sub(r'\s+', ' ', html.unescape(m.group(1))).strip() if m else '')[:300] or title
        m = re.search(r'<html[^>]*\blang=["\']?([A-Za-z-]{2,12})', markup, re.I)
        self.lang = m.group(1) if m else ''
        self.only = rewrite_html(markup)
        if not self.only['paras']:
            raise BookError('Ce fichier ne contient aucun texte.')
        self.count, self.toc = 1, []

    def _load(self, i):
        return self.only


def _open_protected(path: Path, book_id: str, base_dir) -> Book:
    from core import epubx as X
    if base_dir is None:        # IA, mémoire, conversions : jamais le livre entier
        raise BookError(L('Ce livre est protégé : il se lit seulement dans la page Livres.'))
    try:
        clear, head = X.decrypt(path.read_bytes(), X.local_key(base_dir))
    except X.EpubxError as e:
        raise BookError(L({
            'NOT_RECIPIENT': f'Ce livre est réservé au compte {X.short(e.npub)}. Ajoutez ce compte à Private Browser (menu du profil), puis rouvrez le livre.',
            'UNSUPPORTED_VERSION': 'Ce livre protégé utilise une autre version du format. Mettez Private Browser à jour, ou redemandez le livre au vendeur.',
            'UNSUPPORTED_KEY_SLOT': 'Ce livre protégé utilise une autre version du format. Mettez Private Browser à jour, ou redemandez le livre au vendeur.',
            'NOT_EPUB': 'Ce fichier protégé ne contient pas de livre EPUB.',
            'DECRYPT_FAILED': 'Ce livre protégé est abîmé ou a été modifié. Redemandez-le au vendeur.',
        }.get(e.code, 'Ce fichier n’est pas un livre protégé lisible.'))) from e
    book = EpubBook(io.BytesIO(clear), book_id)
    book.buyer = head['recipient']
    return book


def open_book(path, book_id: str = '', base_dir=None) -> Book:
    """base_dir : dossier des comptes, nécessaire pour un livre protégé (.epubx)."""
    path = Path(path)
    try:
        if path.stat().st_size > MAX_BOOK:
            raise BookError('Ce fichier est trop gros (80 Mo au maximum).')
        with open(path, 'rb') as f:
            start = f.read(8)
        name = re.sub(r'[_-]+', ' ', path.stem).strip()
        if start[:2] == b'PK':
            return EpubBook(path, book_id)
        if start[:5] == b'EPUBX':
            return _open_protected(path, book_id, base_dir)
        if start[:4] == b'%PDF':
            raise BookError('C’est un PDF : ouvrez-le directement dans le navigateur.')
        suffix = path.suffix.lower()
        if suffix in ('.html', '.htm', '.xhtml'):
            return HtmlBook(_decode(path.read_bytes()), name)
        if suffix == '.txt':
            return PlainBook(_decode(path.read_bytes()), name)
    except OSError as e:
        raise BookError('Fichier introuvable ou illisible.') from e
    raise BookError('Format non reconnu. Formats acceptés : EPUB, TXT, HTML.')


def book_text(book: Book) -> str:
    return '\n\n\n'.join('\n\n'.join(book.chapter(i)['paras']) for i in range(book.count)).strip() + '\n'


def book_markdown(book: Book, limit: int = 2_500_000) -> list[str]:
    """Livre entier en Markdown, avec les titres de chapitres de l'auteur. Un très gros livre (la Bible) donne plusieurs textes."""
    key = lambda s: ' '.join(re.findall(r'\w+', s.casefold()))  # noqa: E731
    top = min((lvl for *_x, lvl in book.toc), default=0)
    names = {}
    for name, n, _a, lvl in book.toc:
        if lvl == top:
            names.setdefault(n, name)
    out, cur, size = [], [], 0
    for i in range(book.count):
        paras, name = list(book.chapter(i)['paras']), re.sub(r'\s+', ' ', names.get(i, '')).strip()
        if name and paras and key(paras[0]) == key(name):
            del paras[0]
        part = '\n\n'.join(([f'# {name}'] if name else []) + paras).strip()
        while part:
            if cur and size + len(part) > limit:
                out.append('\n\n'.join(cur))
                cur, size = [], 0
            cut = len(part) if len(part) <= limit else max(part.rfind('\n\n', limit // 2, limit), 0) or limit
            cur.append(part[:cut])
            size += cut
            part = part[cut:].strip()
    return out + ['\n\n'.join(cur)] if cur else out


def book_html(book: Book, title: str, author: str, lang: str) -> str:
    """Livre entier dans une seule page autonome, lisible par n'importe quel navigateur."""
    body = []
    for i in range(book.count):
        # numéros uniques d'un chapitre à l'autre ; liens internes retirés (ils n'existent que dans pb://books)
        h = re.sub(r"id='(p\d+|a-[^']*)'", lambda m: f"id='c{i}-{m.group(1)}'", book.chapter(i)['html'])
        body.append('<section>' + re.sub(r"<a href='pb:[^']*'>(.*?)</a>", r'\1', h, flags=re.S) + '</section>')
    return (f"<!doctype html>\n<html lang='{esc(lang or 'fr')}'><head><meta charset='utf-8'><title>{esc(title)}</title>"
            "<style>body{max-width:42em;margin:2em auto;padding:0 1em;font:1.15em/1.7 serif}img{max-width:100%;height:auto}"
            "section{break-before:page}</style></head><body>"
            f"<h1>{esc(title)}</h1><p>{esc(author)}</p>{''.join(body)}</body></html>\n")


# --- bibliothèque ----------------------------------------------------------------------------------
PREFS = {'size': 20, 'font': 'serif', 'colors': 'theme', 'width': 'normal', 'rate': 100, 'auto_epub': True}
SIZES = (16, 18, 20, 22, 24, 28, 32, 40, 48)
RATES = (60, 80, 100, 120, 140, 170, 200)


class Library:
    def __init__(self, base_dir):
        app = userfiles.app_dir(base_dir)
        self.base_dir = base_dir
        self.user = app is not None         # dossier de l'utilisateur : titres et dossiers lisibles
        self.dir = app / 'books' if app else Path(base_dir) / 'profiles' / 'default' / 'books'
        self.path = self.dir / 'library.json'
        self.items: list[dict] = []
        self.folders: list[dict] = []
        self.prefs = dict(PREFS)
        self._open = ('', None)
        self._bad: set[str] = set()         # fichiers illisibles déjà signalés
        self.missing = self.user and not self.dir.is_dir()
        self._load()

    def _data(self) -> dict:
        return {'schema_version': 1, 'folders': self.folders, 'items': self.items, 'prefs': self.prefs}

    def _load(self):
        try:
            d = json.loads(self.path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            return
        except (OSError, ValueError):
            # fichier abîmé : gardé de côté, jamais écrasé
            try:
                os.replace(self.path, self.path.with_name(f'library.abime-{int(time.time())}.json'))
            except OSError:
                pass
            return
        self.items = [x for x in d.get('items', []) if isinstance(x, dict) and re.fullmatch(r'[0-9a-f]{32}', str(x.get('id')))]
        self.folders = [x for x in d.get('folders', []) if isinstance(x, dict) and x.get('id') and x.get('name')]
        self.set_prefs(d.get('prefs') or {}, save=False)

    def _ready(self):
        if self.user:
            userfiles.need(self.base_dir)   # clé USB débranchée : ne rien recréer ailleurs
        self.dir.mkdir(parents=True, exist_ok=True)
        if not self.user:
            try:
                os.chmod(self.dir, 0o700)
            except OSError:
                pass

    def save(self):
        self._ready()
        tmp = self.path.with_suffix('.tmp')
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(self._data(), f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    def set_prefs(self, d: dict, save=True):
        def num(key, allowed):
            try:
                v = int(d.get(key))
            except (TypeError, ValueError):
                return
            if v in allowed:
                self.prefs[key] = v
        num('size', SIZES)
        num('rate', RATES)
        for key, allowed in (('font', ('serif', 'sans', 'dys')), ('width', ('narrow', 'normal', 'wide')),
                             ('colors', ('theme', 'light', 'sepia', 'dark', 'contrast'))):
            if d.get(key) in allowed:
                self.prefs[key] = d[key]
        for name in list(d['voices'].values()) if isinstance(d.get('voices'), dict) else [d.get('voice')]:     # une voix par langue
            if name in VOICES or re.fullmatch(r'[a-z]{2,3}_[A-Z]{2}-[\w-]{1,60}', str(name or '')):
                self.prefs['voices'] = {**self.prefs.get('voices', {}), name.split('_')[0]: name}
        if isinstance(d.get('auto_epub'), bool):
            self.prefs['auto_epub'] = d['auto_epub']
        if save:
            self.save()

    def get(self, book_id: str) -> dict | None:
        return next((x for x in self.items if x['id'] == book_id), None)

    def file(self, it: dict) -> Path | None:
        name = str(it.get('file') or '')
        if re.fullmatch(r'[0-9a-f]{32}\.(epubx?|txt|html)', name):
            return self.dir / name
        parts = name.split('/')
        if not self.user or not name.lower().endswith(BOOK_SUFFIXES) or '\\' in name or ':' in name \
                or any(not x or x.startswith('.') for x in parts):
            return None
        return self.dir.joinpath(*parts)

    def _target(self, it: dict, suffix: str) -> Path:
        """Emplacement d'un livre : « Dossier/Titre.epub », ou un numéro avec l'ancien rangement."""
        if not self.user:
            return self.dir / f"{it['id']}.{suffix}"
        name = next((f['name'] for f in self.folders if f['id'] == it.get('folder')), '')
        folder = self.dir / userfiles.clean_name(name, '') if userfiles.clean_name(name, '') else self.dir
        folder.mkdir(parents=True, exist_ok=True)
        return userfiles.free_path(folder, userfiles.clean_name(it.get('title') or 'livre') + '.' + suffix)

    def _close(self, it: dict):
        if self._open[0] == it['id']:
            z = getattr(self._open[1], 'zip', None)
            self._open = ('', None)
            if z:
                z.close()                 # Windows refuse de déplacer ou d'effacer un fichier ouvert

    def move(self, it: dict, fid: str):
        """Classe un livre dans un dossier ; le fichier suit."""
        it['folder'] = fid
        p = self.file(it)
        if self.user and p and p.is_file():
            self._close(it)
            try:
                target = self._target(it, p.suffix.lstrip('.').lower())
                os.rename(p, target)
                it['file'] = target.relative_to(self.dir).as_posix()
            except OSError as e:
                print('book move failed:', e)      # le classement reste noté, le fichier ne bouge pas
        self.save()

    def sync(self) -> int:
        """Prend en compte ce qui a été fait à la main dans le dossier books : livres ajoutés, renommés, effacés."""
        if not self.user or not self.dir.is_dir():
            return 0
        found = {}
        for cur, dirs, files in os.walk(self.dir):
            dirs[:] = [d for d in dirs if not d.startswith('.')]
            for f in files:
                p = Path(cur) / f
                if f.lower().endswith(BOOK_SUFFIXES) and not f.startswith('.') and len(found) < 5000:
                    found[p.relative_to(self.dir).as_posix()] = p
        known = {x['file']: x for x in self.items if x.get('file')}
        lost = {x.get('sha256'): x for f, x in known.items() if f not in found and x.get('sha256')}
        fresh = [(rel, p) for rel, p in found.items() if rel not in known and rel not in self._bad]
        changed = 0
        for rel, p in fresh[:200]:
            try:
                if p.stat().st_size > MAX_BOOK:
                    raise BookError('trop gros')
                digest = hashlib.sha256(p.read_bytes()).hexdigest()
                it = lost.pop(digest, None)
                if it is None:
                    book = open_book(p, base_dir=self.base_dir)
                    book.chapter(0)
                    it = {'id': uuid.uuid4().hex, 'added': int(time.time()), 'favorite': False, 'pos': [0, 0], 'sha256': digest,
                          'size': p.stat().st_size, 'chapters': book.count, 'buyer': book.buyer, 'title': book.title or p.stem, 'author': book.author, 'lang': book.lang}
                    z = getattr(book, 'zip', None)
                    if z:
                        z.close()
                    self.items.append(it)
                else:
                    self._close(it)
                it['file'] = rel
                folder = rel.split('/')[0] if '/' in rel else ''
                cur = next((f['name'] for f in self.folders if f['id'] == it.get('folder')), '')
                if userfiles.clean_name(cur, '') != folder:
                    it['folder'] = self.folder(folder)
                changed += 1
            except (BookError, OSError, ValueError, zipfile.BadZipFile) as e:
                print('book skipped:', rel, e)
                if p.suffix.lower() != '.epubx':        # livre protégé : lisible dès que le bon compte est ajouté
                    self._bad.add(rel)
        for it in lost.values():            # fichier effacé à la main : la fiche ne reste que si c'est un favori
            self._close(it)
            it['file'] = ''
            changed += 1
            if not it.get('favorite'):
                self.items.remove(it)
        if changed:
            self.save()
        return changed

    def copy_into(self, target: Path) -> int:
        """Copie vérifiée de toute la bibliothèque vers un nouveau dossier books. Ne touche pas à l'original."""
        new = Library.__new__(Library)
        new.__dict__.update(base_dir=self.base_dir, user=True, dir=Path(target), path=Path(target) / 'library.json',
                            items=[], folders=[], prefs=dict(self.prefs), _open=('', None), _bad=set())
        new._load()
        have = {x['id'] for x in new.items} | {x.get('sha256') for x in new.items if x.get('sha256')}
        n = 0
        for it in self.items:
            if it['id'] in have or (it.get('sha256') and it['sha256'] in have):
                continue
            copy, src = dict(it), self.file(it)
            name = next((f['name'] for f in self.folders if f['id'] == it.get('folder')), '')
            if name:
                f = next((x for x in new.folders if x['name'].casefold() == name.casefold()), None)
                if f is None:
                    f = {'id': uuid.uuid4().hex[:12], 'name': name}
                    new.folders.append(f)
                copy['folder'] = f['id']
            if src and src.is_file():
                p = new._target(copy, src.suffix.lstrip('.').lower())
                userfiles.copy_checked(src, p)
                copy['file'] = p.relative_to(new.dir).as_posix()
            else:
                copy['file'] = ''
            new.items.append(copy)
            n += 1
        for f in self.folders:
            if not any(x['name'].casefold() == f['name'].casefold() for x in new.folders):
                new.folders.append(dict(f))
        userfiles.write_json(new.path, new._data())
        return n

    def open(self, it: dict) -> Book:
        if self._open[0] != it['id']:
            p = self.file(it)
            if p is None:
                raise BookError('Ce livre est seulement en favori : il n’est pas encore téléchargé.')
            self._open = (it['id'], open_book(p, it['id'], self.base_dir))
        return self._open[1]

    def find_ref(self, ref: str) -> dict | None:
        return next((x for x in self.items if ref and x.get('ref') == ref), None)

    def add_file(self, path, info: dict | None = None) -> dict:
        """Copie un fichier dans la bibliothèque. Un livre déjà présent n'est pas ajouté deux fois."""
        path, info = Path(path), dict(info or {})
        book = open_book(path, base_dir=self.base_dir)
        book.chapter(0)                    # le premier chapitre doit être lisible
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        same = next((x for x in self.items if x.get('sha256') == digest and x.get('file')), None)
        if same:
            return same
        it = self.find_ref(info.get('ref', ''))
        if it is None:
            it = {'id': uuid.uuid4().hex, 'added': int(time.time()), 'favorite': False, 'folder': '', 'pos': [0, 0]}
            self.items.append(it)
        suffix = 'epubx' if book.buyer else 'epub' if isinstance(book, EpubBook) else 'txt' if isinstance(book, PlainBook) else 'html'
        self._ready()
        it['title'] = book.title or info.get('title') or path.stem
        target = self._target(it, suffix)
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
        it.update(file=target.relative_to(self.dir).as_posix(), sha256=digest, size=len(data), chapters=book.count, buyer=book.buyer, author=book.author or info.get('author', ''),
                  lang=book.lang or info.get('lang', ''))
        for k in ('ref', 'source', 'page'):
            if info.get(k):
                it[k] = info[k]
        self.save()
        return it

    def add_favorite(self, info: dict) -> dict:
        it = self.find_ref(info.get('ref', ''))
        if it is None:
            it = {'id': uuid.uuid4().hex, 'added': int(time.time()), 'folder': '', 'pos': [0, 0], 'file': '',
                  **{k: str(info.get(k) or '') for k in ('title', 'author', 'lang', 'ref', 'source', 'page')}}
            self.items.append(it)
        it['favorite'] = True
        self.save()
        return it

    def remove(self, it: dict):
        if self.user:
            userfiles.need(self.base_dir)
        p = self.file(it)
        self._close(it)
        self.items = [x for x in self.items if x['id'] != it['id']]
        self.save()
        if p:
            p.unlink(missing_ok=True)

    def folder(self, name: str) -> str:
        """Identifiant du dossier de ce nom, créé au besoin."""
        name = re.sub(r'\s+', ' ', name or '').strip()[:80]
        if not name:
            return ''
        f = next((x for x in self.folders if x['name'].casefold() == name.casefold()), None)
        if f is None:
            f = {'id': uuid.uuid4().hex[:12], 'name': name}
            self.folders.append(f)
            self.folders.sort(key=lambda x: x['name'].casefold())
            self.save()
        return f['id']

    def remove_folder(self, fid: str):
        """Retire le dossier ; ses livres restent dans la bibliothèque, sans dossier."""
        gone = next((x['name'] for x in self.folders if x['id'] == fid), '')
        self.folders = [x for x in self.folders if x['id'] != fid]
        for x in self.items:
            if x.get('folder') == fid:
                self.move(x, '')
        self.save()
        if self.user and userfiles.clean_name(gone, ''):
            try:
                os.rmdir(self.dir / userfiles.clean_name(gone, ''))      # seulement s'il est vide
            except OSError:
                pass


# --- recherche -------------------------------------------------------------------------------------
LANGS = {'fr': 'fre', 'en': 'eng', 'es': 'spa', 'de': 'ger', 'it': 'ita', 'pt': 'por'}


def _get(url: str, limit: int = 8 * 1024 * 1024, timeout: int = 20) -> bytes:
    if not url.startswith('https://'):
        raise BookError('Adresse refusée.')
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise BookError('Fichier trop gros.')
    return data


# Rayons du Projet Gutenberg : (code, français, anglais, recherche par sujet).
GUT_TOPICS = (('top', 'Les plus lus', 'Most read', ''), ('novel', 'Romans', 'Novels', 's.fiction'), ('crime', 'Policiers', 'Crime', 's.detective'),
              ('sf', 'Science-fiction', 'Science fiction', 's.science s.fiction'), ('tales', 'Contes', 'Fairy tales', 's.fairy s.tales'), ('kids', 'Jeunesse', 'Children', 's.juvenile'),
              ('poetry', 'Poésie', 'Poetry', 's.poetry'), ('drama', 'Théâtre', 'Drama', 's.drama'), ('history', 'Histoire', 'History', 's.history'),
              ('philo', 'Philosophie', 'Philosophy', 's.philosophy'), ('cook', 'Cuisine', 'Cooking', 's.cooking'))


def search_gutenberg(q: str, lang: str, start: int = 1, topic: str = '') -> list[dict]:
    subject = next((t[3] for t in GUT_TOPICS if t[0] == topic), '')
    params = {'query': ' '.join(x for x in (f'l.{lang}' if lang else '', subject, q) if x)}
    if topic:
        params['sort_order'] = 'downloads'
    if start > 1:
        params['start_index'] = start
    root = _xml(_get('https://www.gutenberg.org/ebooks/search.opds/?' + urlencode(params)))
    out = []
    for e in _find_all(root, 'entry'):
        v = {_local(c): (c.text or '').strip() for c in e}
        m = re.search(r'/ebooks/(\d+)\.opds', v.get('id', ''))
        if m:
            out.append({'ref': 'gutenberg:' + m.group(1), 'title': re.sub(r'\s*\((French|Spanish|German|Italian|Portuguese)\)$', '', v.get('title', '')),
                        'author': v.get('content', ''), 'lang': lang, 'source': 'Projet Gutenberg',
                        'page': f'https://www.gutenberg.org/ebooks/{m.group(1)}', 'get': True})
    if out and any(x.get('rel') == 'next' for x in _find_all(root, 'link')):
        out[-1]['more'] = start + 25
    return out


def search_archive(q: str, lang: str) -> list[dict]:
    words = ' '.join(re.findall(r"\w+", q))
    if not words:
        return []
    # Domaine public ou licence libre seulement : n'importe qui peut déposer un livre récent sur archive.org.
    query = (f'(title:({words}) OR creator:({words})) AND mediatype:texts AND format:EPUB '
             'AND -access-restricted-item:true AND (licenseurl:* OR year:[1400 TO 1929])')
    if lang in LANGS:
        names = {'fr': 'French', 'en': 'English', 'es': 'Spanish', 'de': 'German', 'it': 'Italian', 'pt': 'Portuguese'}
        query += f' AND language:({LANGS[lang]} OR {names[lang]})'
    params = [('q', query), ('rows', '15'), ('output', 'json')] + [('fl[]', x) for x in ('identifier', 'title', 'creator', 'year')]
    docs = json.loads(_get('https://archive.org/advancedsearch.php?' + urlencode(params)))['response']['docs']

    def flat(v):
        return ', '.join(map(str, v)) if isinstance(v, list) else str(v or '')
    out = []
    for d in docs:
        if not re.fullmatch(r'[\w.-]{1,120}', str(d.get('identifier'))):
            continue
        year = flat(d.get('year'))
        out.append({'ref': 'archive:' + d['identifier'], 'title': flat(d.get('title')) + (f' ({year})' if year else ''),
                    'author': flat(d.get('creator')), 'lang': lang, 'source': 'Internet Archive',
                    'page': 'https://archive.org/details/' + d['identifier'], 'get': True})
    return out


def search_wikisource(q: str, lang: str) -> list[dict]:
    lang = lang if lang in LANGS else 'fr'
    params = {'action': 'query', 'list': 'search', 'srsearch': q, 'srnamespace': 0, 'srlimit': 30, 'format': 'json'}
    rows = json.loads(_get(f'https://{lang}.wikisource.org/w/api.php?' + urlencode(params)))['query']['search']
    out = []
    for r in rows:
        title = r['title']
        if '/' in title or len(out) >= 10:       # chapitres isolés
            continue
        page = quote(title.replace(' ', '_'))
        out.append({'ref': f'wikisource:{lang}:{title}', 'title': title, 'author': '', 'lang': lang,
                    'source': 'Wikisource', 'page': f'https://{lang}.wikisource.org/wiki/{page}',
                    # Ce service refuse les programmes : le téléchargement passe par un onglet du navigateur.
                    'epub': f'https://ws-export.wmcloud.org/?format=epub-3&lang={lang}&page={page}', 'get': False})
    return out


def search_web(q: str, lang: str) -> list[dict]:
    params = {'q': q, 'type': 'livres', 'lang': lang or 'fr', 'format': 'json'}
    data = json.loads(_get('https://proappli.com/websearch.php?' + urlencode(params), timeout=30))
    rows, labels = data.get('results') or [], data.get('source_labels') or {}
    return [{'ref': 'web:' + r['url'], 'title': str(r.get('title') or r['url']), 'author': str(r.get('author') or ''), 'lang': '',
             'source': labels.get(r.get('source')) or urlsplit(r['url']).hostname or 'web', 'page': r['url'], 'get': False,
             'excerpt': str(r.get('excerpt') or '')[:220]}
            for r in rows if str(r.get('url', '')).startswith(('https://', 'http://'))]


def shops(q: str) -> tuple[list, list]:
    """Simples liens de recherche (librairies, autres catalogues) : rien n'est contacté avant le clic.
    Mêmes adresses que livres_liens() dans websearch.php, plus Kobo et Les Libraires. Aucun lien rémunéré."""
    s = quote(q, safe='')
    gallica = quote('(gallica all "' + q.replace('"', ' ') + '")', safe='')
    return ([('Amazon', 'https://www.amazon.fr/s?i=stripbooks&k=' + s),
             ('Fnac', 'https://recherche.fnac.com/search/quick.do?category=ZONERECHERCHE&text=' + s),
             ('Kobo', 'https://www.kobo.com/fr/fr/search?query=' + s),
             ('Les Libraires', 'https://www.leslibraires.fr/recherche/?q=' + s)],
            [('Gallica (BnF)', 'https://gallica.bnf.fr/services/engine/search/sru?operation=searchRetrieve&exactSearch=false&query=' + gallica),
             ('Google Livres', 'https://www.google.com/search?tbm=bks&q=' + s),
             ('WorldCat', 'https://search.worldcat.org/search?q=' + s)])


def _size(n) -> str:
    from core.downloads import human_size
    try:
        return human_size(int(n))
    except (TypeError, ValueError):
        return ''


def archive_id(r: dict) -> str:
    m = re.match(r'https?://(?:www\.)?archive\.org/details/([\w.-]{1,120})(?:[/?#]|$)', str(r.get('page') or ''))
    return m.group(1) if m else ''


def _archive_files(ident: str) -> list[dict]:
    d = json.loads(_get('https://archive.org/metadata/' + quote(ident)))
    if str((d.get('metadata') or {}).get('access-restricted-item', '')).lower() == 'true':
        return []          # livres à emprunter : rien à télécharger librement
    return [f for f in d.get('files') or [] if f.get('name') and str(f.get('private', '')).lower() != 'true'
            and 'lcp' not in f['name'].lower() and '_encrypted' not in f['name'].lower()]


def formats(r: dict) -> list[dict]:
    """Fichiers proposés pour un résultat : [{kind, url, size}]. Internet Archive : une requête par livre."""
    kind, _, ident = r['ref'].partition(':')
    if kind == 'gutenberg':
        base = f'https://www.gutenberg.org/ebooks/{int(ident)}'
        return [{'kind': k, 'url': base + s, 'size': ''} for k, s in
                (('HTML', '.html.images'), ('TXT', '.txt.utf-8'), ('Kindle', '.kf8.images'))]
    if kind == 'wikisource':
        return [{'kind': k, 'url': r['epub'].replace('format=epub-3', 'format=' + f), 'size': ''} for k, f in
                (('PDF', 'pdf-a4'), ('TXT', 'txt'))]
    ident = archive_id(r)
    if not ident:
        return []
    files, out = _archive_files(ident), []
    for label, test in (('EPUB', lambda n, f: n.endswith('.epub')), ('PDF', lambda n, f: n.endswith('.pdf')),
                        ('TXT', lambda n, f: n.endswith('.txt') and '_meta' not in n),
                        ('Kindle', lambda n, f: n.endswith(('.mobi', '.azw3'))),
                        ('DAISY', lambda n, f: n.endswith('_daisy.zip')),
                        ('MP3', lambda n, f: n.endswith('.mp3'))):
        found = [f for f in files if test(f['name'].lower(), f)]
        # plusieurs volumes ou pistes : le premier fichier, les autres restent sur la page du livre
        if found:
            f = found[0]
            out.append({'kind': label, 'url': f'https://archive.org/download/{quote(ident)}/{quote(f["name"])}',
                        'size': _size(f.get('size')), 'more': len(found) - 1})
    return out


CATALOGS = (('Projet Gutenberg', search_gutenberg), ('Wikisource', search_wikisource), ('Internet Archive', search_archive))
WEB = (('ProAppli Search', search_web),)


def search(q: str, lang: str, web: bool | str = False, topic: str = '', start: int = 1) -> tuple[list[dict], list[str]]:
    """Résultats, et noms des sources qui n'ont pas répondu."""
    sources = (('Projet Gutenberg', lambda a, b: search_gutenberg(a, b, start, topic)),) if web == 'gut' else WEB if web else CATALOGS
    results, failed = [], []
    with ThreadPoolExecutor(len(sources)) as pool:
        jobs = [(name, pool.submit(fn, q, lang)) for name, fn in sources]
        for name, job in jobs:
            try:
                results += job.result()
            except Exception as e:
                print('books search:', name, type(e).__name__, e)
                failed.append(name)
    return results, failed


def download(info: dict) -> bytes:
    """EPUB d'un résultat de catalogue libre."""
    kind, _, ident = info['ref'].partition(':')
    if kind == 'gutenberg':
        last = None
        for form in ('epub3.images', 'epub.images', 'epub.noimages'):
            try:
                data = _get(f'https://www.gutenberg.org/ebooks/{int(ident)}.{form}', MAX_BOOK, 60)
                if data[:2] == b'PK':
                    return data
            except OSError as e:
                last = e
        raise BookError('Pas de version EPUB pour ce livre (c’est peut-être un livre audio).') from last
    if kind == 'archive':
        name = next((f['name'] for f in _archive_files(ident) if f['name'].lower().endswith('.epub')), None)
        if not name:
            raise BookError('Pas de fichier EPUB libre pour ce livre.')
        data = _get(f'https://archive.org/download/{quote(ident)}/{quote(name)}', MAX_BOOK, 90)
        if data[:2] == b'PK':
            return data
    raise BookError('Ce livre ne peut pas être téléchargé automatiquement : ouvrez sa page.')
