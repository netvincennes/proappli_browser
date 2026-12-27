"""Mémoire du dossier proappli : index de recherche SQLite (mots + sens). Reconstructible : les fichiers font foi.

L'index est dans la partie privée (profiles/default/index, exclu de git et des paquets : il contient
le texte des fichiers), jamais dans le dossier de l'utilisateur. Rien ne part sur Internet."""
from __future__ import annotations

import heapq
import os
import re
import sqlite3
import threading
from array import array
from html import unescape
from operator import mul
from pathlib import Path

from core import ai, tomd, userfiles

VERSION = 2
CHUNK = 900
MAX_FILE = 60 * 1024 * 1024
MAX_TEXT = 3_000_000
MAX_CHUNKS = 40000
TEXT_SUFFIXES = {'.txt', '.md', '.csv', '.json', '.log', '.text', '.srt', '.vtt', '.ics', '.vcf'}
HTML_SUFFIXES = {'.html', '.htm', '.xhtml'}
OFFICE = {'.docx', '.odt', '.ods', '.odp', '.xlsx', '.pptx', '.pdf'}
MADE = '/ia/'            # dossier des textes écrits par l'IA : trouvables, mais jamais repris comme source


def _decode(data: bytes) -> str:
    try:
        return data.decode('utf-8-sig')
    except UnicodeDecodeError:
        return data.decode('cp1252', 'replace')


def _untag(s: str) -> str:
    s = re.sub(r'(?is)<(script|style)\b.*?</\1\s*>', ' ', s)
    s = re.sub(r'(?i)<(?:br|/p|/div|/li|/h[1-6]|/tr|/w:p|/text:p|/text:h)\b[^>]*>', '\n', s)
    return unescape(re.sub(r'<[^>]+>', ' ', s))


def extract(path: Path) -> tuple[str, str]:
    """(titre, texte) d'un fichier. Texte vide si le contenu n'est pas lisible : le nom reste trouvable."""
    suffix, title = path.suffix.lower(), path.stem
    if suffix == '.url':
        from core.bookmarks import read_url_file
        d = read_url_file(path)
        return (d['title'], d['title'] + '\n' + d['url']) if d else (title, '')
    if path.stat().st_size > MAX_FILE:
        return title, ''
    if suffix == '.md':
        meta, text = tomd.split_front(_decode(path.read_bytes())[:MAX_TEXT])
        return meta.get('title') or re.sub(r'\.(doc|table|pres)$', '', title), text
    if suffix in TEXT_SUFFIXES:
        return title, _decode(path.read_bytes())[:MAX_TEXT]
    if suffix in HTML_SUFFIXES:
        return title, _untag(_decode(path.read_bytes())[:MAX_TEXT * 2])[:MAX_TEXT]
    if suffix == '.epub':
        from core import books
        book = books.open_book(path)
        try:
            out, size = [], 0
            for i in range(book.count):
                part = '\n\n'.join(book.chapter(i)['paras'])
                out.append(part)
                size += len(part)
                if size > MAX_TEXT:
                    break
            return book.title or title, '\n\n'.join(out)[:MAX_TEXT]
        finally:
            z = getattr(book, 'zip', None)
            if z:
                z.close()
    if suffix in OFFICE:
        try:
            return title, '\n\n'.join(m for _t, _k, m in tomd.convert(path))[:MAX_TEXT]
        except tomd.ConvertError:
            return title, ''
    return title, ''


def chunks(text: str) -> list[str]:
    """Passages d'environ 900 caractères, coupés entre deux paragraphes ou deux phrases."""
    out, cur = [], ''
    for para in re.split(r'\n\s*\n', text):
        para = re.sub(r'\s+', ' ', para).strip()
        while para:
            room = CHUNK - len(cur)
            if len(para) <= room:
                cur, para = (cur + '\n' + para).strip(), ''
            elif cur:
                out.append(cur)
                cur = ''
            else:
                cut = max(para.rfind(c, CHUNK // 2, CHUNK) for c in '.!?; ')
                cut = cut + 1 if cut > 0 else CHUNK
                out.append(para[:cut].strip())
                para = para[cut:].strip()
    return out + [cur] if cur else out


class Memory:
    def __init__(self, base_dir):
        self.base_dir = Path(base_dir)
        self.path = self.base_dir / 'profiles' / 'default' / 'index' / 'fichiers.sqlite'
        self._write = threading.Lock()      # une seule mise à jour à la fois
        self._ready = False

    def _db(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            db = self._connect()
        except sqlite3.DatabaseError as e:
            if isinstance(e, sqlite3.OperationalError) and 'locked' in str(e):
                raise
            print('index rebuilt:', e)      # abîmé : il se refait à partir des fichiers
            for s in ('', '-wal', '-shm'):
                Path(str(self.path) + s).unlink(missing_ok=True)
            db = self._connect()
        return db

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=20)
        try:
            db.execute('pragma journal_mode=wal')
            if not self._ready:
                if db.execute('pragma user_version').fetchone()[0] != VERSION:
                    db.executescript(f'''drop table if exists files; drop table if exists chunks; drop table if exists words;
                        create table files(rel text primary key, mtime integer, size integer, title text);
                        create table chunks(id integer primary key, rel text, n integer, text text, model text, vec blob);
                        create index chunks_rel on chunks(rel);
                        create virtual table words using fts5(title, text, tokenize='unicode61 remove_diacritics 2');
                        pragma user_version={VERSION};''')
                try:
                    os.chmod(self.path, 0o600)
                except OSError:
                    pass
                self._ready = True
            return db
        except BaseException:
            db.close()
            raise

    def clear(self) -> None:
        with self._write:
            db = self._db()
            try:
                db.executescript('delete from files; delete from chunks; delete from words;')
            finally:
                db.close()

    @staticmethod
    def _forget(db, rel):
        db.execute('delete from words where rowid in (select id from chunks where rel=?)', (rel,))
        db.execute('delete from chunks where rel=?', (rel,))
        db.execute('delete from files where rel=?', (rel,))

    def update(self) -> int:
        """Relit ce qui a changé. Dossier absent (clé débranchée) : l'index est gardé tel quel."""
        if not userfiles.available(self.base_dir):
            return 0
        root = userfiles.app_dir(self.base_dir)
        with self._write:
            db = self._db()
            try:
                known = {r[0]: (r[1], r[2]) for r in db.execute('select rel, mtime, size from files')}
                seen, changed = set(), 0
                total = db.execute('select count(*) from chunks').fetchone()[0]
                for cur, dirs, files in os.walk(root):
                    dirs[:] = [d for d in dirs if not d.startswith('.')]
                    for name in files:
                        p = Path(cur) / name
                        rel = p.relative_to(root).as_posix()
                        if name.startswith('.') or rel == 'books/library.json' or p.is_symlink():
                            continue
                        try:
                            st = p.stat()
                        except OSError:
                            continue
                        seen.add(rel)
                        if known.get(rel) == (st.st_mtime_ns, st.st_size):
                            continue
                        try:
                            title, text = extract(p)
                        except Exception as e:      # un fichier abîmé ne doit pas arrêter les autres
                            print('index skipped:', rel, type(e).__name__, e)
                            title, text = p.stem, ''
                        self._forget(db, rel)
                        db.execute('insert into files values(?,?,?,?)', (rel, st.st_mtime_ns, st.st_size, title))
                        where = rel.replace('/', ' ').replace('_', ' ')
                        for n, part in enumerate(chunks(text) or ['']):
                            if total >= MAX_CHUNKS and n:
                                break
                            total += 1
                            cid = db.execute('insert into chunks(rel, n, text) values(?,?,?)', (rel, n, part)).lastrowid
                            db.execute('insert into words(rowid, title, text) values(?,?,?)', (cid, f'{title} {where}' if n == 0 else title, part))
                        changed += 1
                        db.commit()
                if root.is_dir():               # débranché pendant la lecture : ne rien oublier
                    for rel in set(known) - seen:
                        self._forget(db, rel)
                        changed += 1
                db.commit()
                return changed
            finally:
                db.close()

    def embed_step(self, model: str, size: int = 8, scope: str = '') -> int:
        """Calcule le sens de quelques passages ; renvoie ce qu'il reste à faire. Le début de chaque fichier passe d'abord."""
        cond, args = self._scope(scope)
        todo = f"from chunks c where c.text<>'' and (c.model is null or c.model<>?) and {cond}"
        db = self._db()
        try:
            rows = db.execute(f'select c.id, c.text {todo} order by c.n, c.id limit ?', (model, *args, size)).fetchall()
            if not rows:
                return 0
            vecs = ai.embed([t for _i, t in rows], model)
            with self._write:
                db.executemany('update chunks set model=?, vec=? where id=? and text=?', [(model, v.tobytes(), i, t) for v, (i, t) in zip(vecs, rows)])
                db.commit()
            return db.execute(f'select count(*) {todo}', (model, *args)).fetchone()[0]
        finally:
            db.close()

    def nearness(self, ideas: list[str], scope: str, model: str) -> dict:
        """{(fichier, passage): proximité} avec l'idée la plus proche, pour les passages déjà calculés."""
        ideas = [i for i in ideas if i.strip()][:16]
        cond, args = self._scope(scope)
        wanted, out = ai.embed(ideas, model, True) if ideas else [], {}
        db = self._db()
        try:
            for rel, text, blob in db.execute(f'select c.rel, c.text, c.vec from chunks c where c.model=? and {cond}', (model, *args)):
                v = array('f')
                v.frombytes(blob)
                near = [sum(map(mul, q, v)) for q in wanted if len(q) == len(v)]
                if near:
                    out[rel, text] = max(near)
        finally:
            db.close()
        return out

    def stats(self) -> dict:
        db = self._db()
        try:
            f = db.execute('select count(*) from files').fetchone()[0]
            c, v = db.execute("select count(*), count(vec) from chunks where text<>''").fetchone()
            return {'files': f, 'chunks': c, 'vectors': v}
        finally:
            db.close()

    @staticmethod
    def _scope(scope: str):
        """Tout, un dossier, ou un projet : son dossier et ceux qui portent son nom (bookmarks/<projet>, books/<projet>…)."""
        if not scope:
            return '1', ()
        def like(p):
            return re.sub(r'([\\%_])', r'\\\1', p) + '/%'
        if scope.startswith('projet:'):
            name = scope[7:]
            tops = [d for d in userfiles.DIRS]
            return '(' + ' or '.join(["c.rel like ? escape '\\'"] * len(tops)) + ')', tuple(like(f'{t}/{name}') for t in tops)
        return "c.rel like ? escape '\\'", (like(scope),)

    def search(self, query: str, scope: str = '', limit: int = 20, model: str = '', per_file: int = 1) -> list[dict]:
        """Passages les plus proches, par les mots et, si un modèle est installé, par le sens."""
        words = re.findall(r'\w+', query, re.U)[:20]
        cond, args = self._scope(scope)
        score, rows = {}, {}
        db = self._db()
        try:
            if words:
                stop = [w for w in words if len(w) > 2 and w.casefold() not in ai._STOP] or words
                for op, weight in ((' ', 1.6), (' OR ', 1.0)):      # tous les mots d'abord, puis au moins un
                    match = op.join('"' + w + '"' + ('*' if len(w) > 2 else '') for w in stop)
                    found = db.execute(f'select c.id, c.rel, c.n, c.text from words join chunks c on c.id=words.rowid '
                                       f'where words match ? and {cond} order by bm25(words, 4.0, 1.0) limit 60', (match, *args)).fetchall()
                    for i, r in enumerate(found):
                        rows[r[0]] = r
                        score[r[0]] = score.get(r[0], 0) + weight / (20 + i)
            if model and words:
                try:
                    q = ai.embed([query], model, True)[0]
                    best = []
                    for cid, blob in db.execute(f'select c.id, c.vec from chunks c where c.model=? and {cond}', (model, *args)):
                        v = array('f')
                        v.frombytes(blob)
                        if len(v) == len(q):
                            best.append((sum(map(mul, q, v)), cid))
                    for i, (s, cid) in enumerate(heapq.nlargest(40, best)):
                        if s < 0.25:
                            break
                        score[cid] = score.get(cid, 0) + 1.4 / (20 + i)
                        if cid not in rows:
                            rows[cid] = db.execute('select id, rel, n, text from chunks where id=?', (cid,)).fetchone()
                except Exception as e:              # IA arrêtée : la recherche par mots reste
                    print('semantic search:', type(e).__name__, e)
            titles = dict(db.execute('select rel, title from files'))
        finally:
            db.close()
        out, count = [], {}
        for cid in sorted(score, key=lambda k: -score[k]):
            r = rows.get(cid)
            if not r or count.get(r[1], 0) >= per_file:
                continue
            count[r[1]] = count.get(r[1], 0) + 1
            out.append({'rel': r[1], 'title': titles.get(r[1]) or r[1], 'n': r[2], 'text': r[3]})
            if len(out) >= limit:
                break
        return out

    def passages(self, question: str, scope: str, model: str, limit: int = ai.PASSAGE, before: str = '', per_file: int = 3) -> list[dict]:
        """Extraits à donner à l'IA, les plus proches d'abord. before : question précédente, pour comprendre « et combien ? »."""
        out, size, seen = [], 0, set()
        found = self.search(question, scope, max(12, per_file), model, per_file=per_file)
        if before and len(re.findall(r'\w{4,}', question)) < 5:
            more = self.search(before + ' ' + question, scope, 8, model, per_file=3)
            found = [x for pair in zip(found, more) for x in pair] + found[len(more):] + more[len(found):]
        for r in found:
            key = (r['rel'], r['n'])
            if not r['text'] or key in seen or MADE in r['rel'] or size + len(r['text']) + len(r['title']) > limit:
                continue
            seen.add(key)
            size += len(r['text']) + len(r['title'])
            out.append(r)
        return out

    def passage(self, question: str, scope: str, model: str, limit: int = ai.PASSAGE, per_file: int = 3) -> tuple[str, list[dict]]:
        """Les mêmes extraits en un seul texte, et la liste des fichiers utilisés."""
        rows = self.passages(question, scope, model, limit, per_file=per_file)
        used = {r['rel']: r for r in reversed(rows)}
        return '\n\n'.join(f"[{r['title']}]\n{r['text']}" for r in rows), [r for r in rows if used.get(r['rel']) is r]

    def around(self, rel: str, n: int) -> list[str]:
        """Le passage avec celui d'avant et celui d'après : [avant, passage, après]."""
        db = self._db()
        try:
            rows = dict(db.execute('select n, text from chunks where rel=? and n between ? and ?', (rel, n - 1, n + 1)))
        finally:
            db.close()
        return [rows.get(n - 1, ''), rows.get(n, ''), rows.get(n + 1, '')]

    def size(self, scope: str) -> int:
        """Taille des sources, en caractères, sans les relire."""
        cond, args = self._scope(scope)
        db = self._db()
        try:
            return db.execute(f"select coalesce(sum(length(c.text)), 0) from chunks c where instr(c.rel, '{MADE}')=0 and c.rel not like '%/projet.md' and {cond}", args).fetchone()[0]
        finally:
            db.close()

    def texts(self, scope: str) -> list[tuple[str, str, list[str]]]:
        """[(fichier, titre, passages dans l'ordre)] des sources, sans les textes de l'IA ni la fiche du projet."""
        cond, args = self._scope(scope)
        db = self._db()
        try:
            rows = db.execute(f"select c.rel, c.n, c.text from chunks c where c.text<>'' and {cond} order by c.rel, c.n", args).fetchall()
            titles = dict(db.execute('select rel, title from files'))
        finally:
            db.close()
        out = {}
        for rel, _n, text in rows:
            if MADE not in rel and not rel.endswith('/projet.md') and not rel.startswith('bookmarks/'):
                out.setdefault(rel, []).append(text)
        return [(rel, titles.get(rel) or rel, parts) for rel, parts in out.items()]


def snippet(text: str, query: str, size: int = 220) -> str:
    """Court extrait autour du premier mot trouvé."""
    low = text.casefold()
    at = min((i for i in (low.find(w.casefold()[:6]) for w in re.findall(r'\w{3,}', query)) if i >= 0), default=0)
    start = max(0, at - 60)
    if start:
        start = text.find(' ', start) + 1 or start
    return ('…' if start else '') + text[start:start + size].replace('\n', ' ') + ('…' if len(text) > start + size else '')
