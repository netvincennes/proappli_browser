"""Tout document en Markdown, dans les formats de ProAppli Office : .doc.md (texte), .table.md (tableau), .pres.md (diapositives).

Conversion locale, sans macro ni lien suivi : seuls le texte et sa structure sont lus. L'original n'est jamais modifié."""
from __future__ import annotations

import csv
import io
import re
import shutil
import subprocess
import tempfile
import zipfile
from datetime import datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree as ET

from core import userfiles as UF

MAX_FILE = 60 * 1024 * 1024
MAX_XML = 80 * 1024 * 1024
MAX_TEXT = 3_000_000
MAX_ROWS = 20000
HTML = {'.html', '.htm', '.xhtml', '.mhtml'}
PLAIN = {'.txt', '.text', '.log', '.srt', '.vtt', '.ics', '.vcf', '.json'}
OLD = {'.doc': 'docx', '.xls': 'xlsx', '.ppt': 'pptx', '.rtf': 'docx'}     # par LibreOffice s'il est installé
SUFFIXES = HTML | PLAIN | set(OLD) | {'.md', '.docx', '.xlsx', '.pptx', '.odt', '.ods', '.odp', '.csv', '.tsv', '.pdf', '.epub'}
pdf_reader = None           # fonction(chemin) -> [texte de chaque page], fournie par la version Qt (Windows n'a pas pdftotext)
_FLAGS = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


class ConvertError(OSError):
    pass


# --- HTML ---------------------------------------------------------------------------------------
class _Html(HTMLParser):
    SKIP = {'script', 'style', 'noscript', 'template', 'svg', 'head', 'iframe', 'button', 'select', 'textarea'}
    BLOCK = {'p', 'div', 'section', 'article', 'main', 'figure', 'figcaption', 'dl', 'dt', 'dd', 'address', 'details', 'summary', 'form', 'header', 'footer'}

    def __init__(self, base=''):
        super().__init__(convert_charrefs=True)
        self.base, self.out, self.skip, self.lists, self.pre = base, [], 0, [], 0
        self.table = self.row = None
        self.link, self.title = [], ''

    def put(self, s):
        if self.row is not None:
            self.row[-1] += s
        elif self.table is None:
            self.out.append(s)

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
            return
        if self.skip:
            return
        a = dict(attrs)
        if re.fullmatch('h[1-6]', tag):
            self.put('\n\n' + '#' * int(tag[1]) + ' ')
        elif tag in ('ul', 'ol'):
            self.lists.append([tag, 0])
            self.put('' if len(self.lists) > 1 else '\n\n')
        elif tag == 'li':
            kind = self.lists[-1] if self.lists else ['ul', 0]
            kind[1] += 1
            self.put('\n' + '  ' * max(0, len(self.lists) - 1) + (f'{kind[1]}. ' if kind[0] == 'ol' else '- '))
        elif tag == 'br':
            self.put('\n' if self.row is None else ' ')
        elif tag == 'hr':
            self.put('\n\n')
        elif tag == 'blockquote':
            self.put('\n\n> ')
        elif tag == 'pre':
            self.pre += 1
            self.put('\n\n```\n')
        elif tag == 'code' and not self.pre:
            self.put('`')
        elif tag in ('b', 'strong'):
            self.put('**')
        elif tag == 'img' and (a.get('alt') or '').strip():
            self.put(f"(image : {a['alt'].strip()[:200]})")
        elif tag == 'a':
            href = (a.get('href') or '').strip()
            if self.base:
                from urllib.parse import urljoin
                try:
                    href = urljoin(self.base, href)
                except ValueError:
                    href = ''
            self.link.append(href if href.startswith(('http://', 'https://')) else '')
            if self.link[-1]:
                self.put('[')
        elif tag == 'table' and self.table is None:
            self.table = []
        elif tag == 'tr' and self.table is not None:
            self.row = None
            self.table.append([])
        elif tag in ('td', 'th') and self.table:
            self.row = self.table[-1]
            self.row.append('')
        elif tag in self.BLOCK:
            self.put('\n\n' if self.row is None else ' ')

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        if tag in ('ul', 'ol'):
            if self.lists:
                self.lists.pop()
            if not self.lists:
                self.put('\n\n')
        elif tag == 'pre':
            self.pre = max(0, self.pre - 1)
            self.put('\n```\n\n')
        elif tag == 'code' and not self.pre:
            self.put('`')
        elif tag in ('b', 'strong'):
            self.put('**')
        elif tag == 'a' and self.link:
            href = self.link.pop()
            if href:
                self.put(f']({href.replace(" ", "%20").replace(")", "%29")})')
        elif tag in ('td', 'th'):
            self.row = None
        elif tag == 'table' and self.table is not None:
            rows, self.table, self.row = self.table, None, None
            self.out.append('\n\n' + table(rows) + '\n\n')
        elif tag in self.BLOCK or re.fullmatch('h[1-6]', tag) or tag == 'blockquote':
            self.put('\n\n' if self.row is None else ' ')

    def handle_data(self, data):
        if not self.skip:
            self.put(data if self.pre else re.sub(r'\s+', ' ', data))


def tidy(md: str) -> str:
    md = re.sub(r'\*\*\s*\*\*|\[\s*\]\([^)]*\)', '', md.replace('\r\n', '\n').replace('\xa0', ' ').replace('\x0c', '\n'))
    md = re.sub(r'[ \t]+\n', '\n', md)
    md = re.sub(r'\n +(?=[^\s\-\d])', '\n', md)
    return re.sub(r'\n{3,}', '\n\n', md).strip() + '\n'


def html(text: str, base: str = '') -> str:
    p = _Html(base)
    p.feed(text[:MAX_TEXT * 3])
    p.close()
    return tidy(''.join(p.out))[:MAX_TEXT]


def table(rows) -> str:
    """Tableau Markdown ; la première ligne sert d'en-tête."""
    rows = [[re.sub(r'\s+', ' ', str(c)).strip().replace('|', '/') for c in r] for r in rows]
    rows = [r for r in rows if any(r)][:MAX_ROWS]
    if not rows:
        return ''
    n = max(map(len, rows))
    while n > 1 and not any(len(r) >= n and r[n - 1] for r in rows):
        n -= 1
    rows = [(r + [''] * n)[:n] for r in rows]
    if n == 1:
        return '\n\n'.join(r[0] for r in rows)
    line = lambda r: '| ' + ' | '.join(r) + ' |'  # noqa: E731
    return '\n'.join([line(rows[0]), '|' + '---|' * n] + [line(r) for r in rows[1:]])


# --- fichiers de bureautique (zip + XML) ----------------------------------------------------------
def _xml(z: zipfile.ZipFile, name: str):
    try:
        info = z.getinfo(name)
    except KeyError:
        return None
    if info.file_size > MAX_XML:
        raise ConvertError('Document trop gros.')
    data = z.read(info)
    if b'<!DOCTYPE' in data[:2000] or b'<!ENTITY' in data:
        raise ConvertError('Document refusé : il contient des définitions inhabituelles.')
    return ET.fromstring(data)


def _n(e) -> str:
    return e.tag.rpartition('}')[2] if isinstance(e.tag, str) else ''


def _a(e, name: str, default=''):
    return next((v for k, v in e.attrib.items() if k.rpartition('}')[2] == name), default)


def _kids(e, name):
    return [c for c in e if _n(c) == name]


def _first(e, name):
    return next((c for c in e.iter() if _n(c) == name), None)


def _runs(p) -> str:
    out = []
    for e in p.iter():
        k = _n(e)
        if k == 't':
            out.append(e.text or '')
        elif k in ('tab', 'br', 'cr'):
            out.append(' ')
    return re.sub(r'\s+', ' ', ''.join(out)).strip()


def _docx(z) -> str:
    level = {}
    styles = _xml(z, 'word/styles.xml')
    for s in (_kids(styles, 'style') if styles is not None else []):
        name, o = _first(s, 'name'), _first(s, 'outlineLvl')
        label = _a(name, 'val').lower() if name is not None else ''
        m = re.search(r'(?:heading|titre) (\d)', label)
        if m or o is not None:
            level[_a(s, 'styleId')] = min(6, int(m[1]) if m else int(_a(o, 'val', '0')) + 1)
        elif label in ('title', 'titre'):
            level[_a(s, 'styleId')] = 1
    body = _first(_xml(z, 'word/document.xml'), 'body')
    out = []

    def walk(e):
        for c in e:
            k = _n(c)
            if k == 'p':
                t = _runs(c)
                if not t:
                    continue
                st, num = _first(c, 'pStyle'), _first(c, 'numPr')
                h = level.get(_a(st, 'val'), 0) if st is not None else 0
                if h:
                    out.append('\n' + '#' * h + ' ' + t + '\n')
                elif num is not None:
                    il = _first(num, 'ilvl')
                    out.append('  ' * min(5, int(_a(il, 'val', '0') or 0) if il is not None else 0) + '- ' + t)
                else:
                    out.append('\n' + t + '\n')
            elif k == 'tbl':
                rows = [[' '.join(filter(None, (_runs(p) for p in tc.iter() if _n(p) == 'p'))) for tc in _kids(tr, 'tc')] for tr in _kids(c, 'tr')]
                out.append('\n' + table(rows) + '\n')
            elif k in ('sdt', 'sdtContent', 'ins', 'smartTag', 'customXml'):
                walk(c)
    walk(body)
    return '\n'.join(out)


def _rels(z, part: str) -> dict:
    d, _, f = part.rpartition('/')
    root = _xml(z, f'{d}/_rels/{f}.rels')
    out = {}
    for r in (root if root is not None else []):
        t = _a(r, 'Target')
        path = t.lstrip('/') if t.startswith('/') else '/'.join([d, t])
        while re.search(r'[^/]+/\.\./', path):
            path = re.sub(r'[^/]+/\.\./', '', path, count=1)
        out[_a(r, 'Id')] = path
    return out


def _pptx(z) -> str:
    rels, pres = _rels(z, 'ppt/presentation.xml'), _xml(z, 'ppt/presentation.xml')
    slides = []
    for s in (e for e in pres.iter() if _n(e) == 'sldId'):
        rid = next((v for k, v in s.attrib.items() if k.endswith('}id')), '')
        root = _xml(z, rels.get(rid, ''))
        if root is None:
            continue
        title, body = '', []
        for sp in (e for e in root.iter() if _n(e) in ('sp', 'graphicFrame')):
            if _n(sp) == 'graphicFrame':
                tbl = _first(sp, 'tbl')
                if tbl is not None:
                    body.append('\n' + table([[_runs(tc) for tc in _kids(tr, 'tc')] for tr in _kids(tbl, 'tr')]) + '\n')
                continue
            ph = _first(sp, 'ph')
            kind = _a(ph, 'type') if ph is not None else 'text'
            if kind in ('sldNum', 'dt', 'ftr'):
                continue
            paras = []
            for p in (e for e in sp.iter() if _n(e) == 'p'):
                t, pr = _runs(p), _first(p, 'pPr')
                if t:
                    paras.append((int(_a(pr, 'lvl', '0') or 0) if pr is not None else 0, t))
            if kind in ('title', 'ctrTitle') and not title:
                title = ' '.join(t for _l, t in paras)
            elif len(paras) == 1:
                body.append('\n' + paras[0][1] + '\n')
            else:
                body += ['  ' * lv + '- ' + t for lv, t in paras]
        slides.append((f'# {title}\n\n' if title else '') + '\n'.join(body).strip())
    return '\n\n---\n\n'.join(s.strip() for s in slides if s.strip())


def _date_styles(z) -> set:
    st, out = _xml(z, 'xl/styles.xml'), set()
    if st is None:
        return out
    fmts = {_a(f, 'numFmtId'): _a(f, 'formatCode') for f in st.iter() if _n(f) == 'numFmt'}
    xfs = next((c for c in st if _n(c) == 'cellXfs'), [])
    for i, x in enumerate(xfs):
        f = _a(x, 'numFmtId')
        code = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', '', fmts.get(f, '')).lower()
        if f in ('14', '15', '16', '17', '22') or 'yy' in code or ('d' in code and 'm' in code):
            out.add(i)
    return out


def _xlsx(z) -> list[tuple[str, list]]:
    ss = _xml(z, 'xl/sharedStrings.xml')
    shared = [_runs(si) for si in _kids(ss, 'si')] if ss is not None else []
    book, rels, dates = _xml(z, 'xl/workbook.xml'), _rels(z, 'xl/workbook.xml'), _date_styles(z)
    pr = _first(book, 'workbookPr')
    epoch = datetime(1904, 1, 1) if pr is not None and _a(pr, 'date1904') in ('1', 'true') else datetime(1899, 12, 30)
    out = []
    for sh in (e for e in book.iter() if _n(e) == 'sheet'):
        rid = next((v for k, v in sh.attrib.items() if k.endswith('}id')), '')
        root = _xml(z, rels.get(rid, ''))
        if root is None:
            continue
        rows = []
        for r in (e for e in root.iter() if _n(e) == 'row'):
            row = []
            for c in _kids(r, 'c'):
                m = re.match('[A-Z]+', _a(c, 'r'))
                if m:                       # cases vides sautées dans le fichier
                    col = 0
                    for ch in m[0]:
                        col = col * 26 + ord(ch) - 64
                    row += [''] * (min(col, 500) - 1 - len(row))
                v, t = _first(c, 'v'), _a(c, 't')
                val = (v.text or '') if v is not None else ''
                if t == 's':
                    val = shared[int(val)] if val.isdigit() and int(val) < len(shared) else ''
                elif t == 'inlineStr':
                    val = _runs(c)
                elif t == 'b':
                    val = 'oui' if val == '1' else 'non'
                elif val and t in ('', 'n'):
                    try:
                        x = float(val)
                        if int(_a(c, 's', '0') or 0) in dates and 0 < x < 2958466:
                            d = epoch + timedelta(days=x)
                            val = d.strftime('%Y-%m-%d' if x == int(x) else '%Y-%m-%d %H:%M')
                        else:
                            val = f'{x:.12g}' if abs(x) < 1e15 else val
                    except (ValueError, OverflowError):
                        pass
                row.append(val)
            rows.append(row)
            if len(rows) >= MAX_ROWS:
                break
        if any(any(r) for r in rows):
            out.append((_a(sh, 'name') or f'Feuille {len(out) + 1}', rows))
    return out


def _odf_text(e) -> str:
    out = [e.text or '']
    for c in e:
        k = _n(c)
        if k == 's':
            out.append(' ' * min(20, int(_a(c, 'c', '1') or 1)))
        elif k in ('tab', 'line-break'):
            out.append(' ')
        elif k not in ('note', 'annotation'):
            out.append(_odf_text(c))
        out.append(c.tail or '')
    return ''.join(out)


def _odf_rows(t) -> list:
    rows = []
    for r in (e for e in t.iter() if _n(e) == 'table-row'):
        row = []
        for c in r:
            if _n(c) in ('table-cell', 'covered-table-cell'):
                val = ' '.join(_odf_text(p).strip() for p in c.iter() if _n(p) == 'p')
                row += [val] * (min(500, int(_a(c, 'number-columns-repeated', '1') or 1)) if val or len(row) < 500 else 0)
        while row and not row[-1]:
            row.pop()
        rows += [row] * (min(200, int(_a(r, 'number-rows-repeated', '1') or 1)) if row else 1)
        if len(rows) >= MAX_ROWS:
            break
    return rows


def _odf_blocks(e, depth=0) -> list:
    out = []
    for c in e:
        k = _n(c)
        if k == 'h':
            out.append('\n' + '#' * min(6, int(_a(c, 'outline-level', '1') or 1)) + ' ' + _odf_text(c).strip() + '\n')
        elif k == 'p':
            t = re.sub(r'\s+', ' ', _odf_text(c)).strip()
            if t:
                h = '# ' if _a(c, 'style-name') == 'Title' and not depth else ''
                out.append('  ' * (depth - 1) + '- ' + t if depth else '\n' + h + t + '\n')
        elif k == 'table':
            out.append('\n' + table(_odf_rows(c)) + '\n')
        elif k == 'list':
            out += _odf_blocks(c, depth + 1)
        elif k in ('list-item', 'section', 'list-header', 'frame', 'text-box', 'g', 'custom-shape'):
            out += _odf_blocks(c, depth)
    return out


def _odf(z, kind: str):
    body = _first(_xml(z, 'content.xml'), 'body')
    if kind == '.ods':
        return [(_a(t, 'name') or 'Feuille', _odf_rows(t)) for t in body.iter() if _n(t) == 'table']
    if kind == '.odp':
        slides = []
        for page in (e for e in body.iter() if _n(e) == 'page'):
            title, rest = '', []
            for f in page:
                if _n(f) == 'notes':
                    continue
                if _a(f, 'class') == 'title' and not title:
                    title = re.sub(r'\s+', ' ', ' '.join(_odf_text(p) for p in f.iter() if _n(p) == 'p')).strip()
                else:
                    rest += _odf_blocks([f])
            slides.append((f'# {title}\n\n' if title else '') + '\n'.join(rest).strip())
        return '\n\n---\n\n'.join(s.strip() for s in slides if s.strip())
    text = _first(body, 'text')
    return '\n'.join(_odf_blocks(text if text is not None else body))


# --- PDF ------------------------------------------------------------------------------------------
def pdf_pages(path: Path) -> list[str]:
    if shutil.which('pdftotext'):
        r = subprocess.run(['pdftotext', '-q', '-enc', 'UTF-8', str(path.absolute()), '-'], capture_output=True, timeout=120, creationflags=_FLAGS)
        return r.stdout.decode('utf-8', 'replace')[:MAX_TEXT].split('\x0c')
    return pdf_reader(path) if pdf_reader else []


def _pdf(path: Path) -> str:
    out = []
    for i, page in enumerate(pdf_pages(path), 1):
        paras = []
        for block in re.split(r'\n\s*\n', page):
            t = re.sub(r'(\w)[-\u00ad]\n(?=[a-zà-ÿ])', r'\1', block.strip())       # mots coupés en fin de ligne
            t = re.sub(r'\n(?=\s*[•▪◦‣\uf0a7\uf0b7\ue000-\uf8ff–-]\s)', '\n\n', t)
            for p in t.split('\n\n'):
                p = re.sub(r'\s+', ' ', p).strip()
                if p:
                    paras.append(re.sub(r'^[•▪◦‣\ue000-\uf8ff]\s*', '- ', p))
        if paras:
            out.append(f'*Page {i}*\n\n' + '\n\n'.join(paras))
    return '\n\n'.join(out)


# --- entrée unique ---------------------------------------------------------------------------------
def _decode(data: bytes) -> str:
    if data[:2] in (b'\xff\xfe', b'\xfe\xff'):
        return data.decode('utf-16', 'replace')
    try:
        return data.decode('utf-8-sig')
    except UnicodeDecodeError:
        return data.decode('cp1252', 'replace')


def _csv(text: str, suffix: str) -> list:
    try:
        sep = '\t' if suffix == '.tsv' else csv.Sniffer().sniff(text[:8000], ',;\t|').delimiter
    except csv.Error:
        sep = ','
    return [r for _i, r in zip(range(MAX_ROWS), csv.reader(io.StringIO(text), delimiter=sep))]


def convert(path) -> list[tuple[str, str, str]]:
    """[(titre, sorte, markdown)] ; sorte : 'doc', 'table' ou 'pres'. Un classeur donne un tableau par feuille."""
    path = Path(path)
    suffix, title = path.suffix.lower(), re.sub(r'\.(doc|table|pres)$', '', path.stem)
    if path.stat().st_size > MAX_FILE:
        raise ConvertError('Fichier trop gros (60 Mo au plus).')
    try:
        if suffix in OLD:
            exe = shutil.which('soffice') or shutil.which('libreoffice')
            if not exe:
                raise ConvertError(f'Ancien format {suffix} : enregistrez-le d’abord en {OLD[suffix]}.')
            with tempfile.TemporaryDirectory(prefix='pb-md-') as tmp:
                subprocess.run([exe, f'-env:UserInstallation={Path(tmp, "p").as_uri()}', '--headless', '--convert-to', OLD[suffix], '--outdir', tmp, str(path.absolute())],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120, creationflags=_FLAGS)
                made = next(Path(tmp).glob('*.' + OLD[suffix]), None)
                if made is None:
                    raise ConvertError('Ce document n’a pas pu être converti.')
                return [(title if s == 'doc' or len(r) == 1 else t, s, m) for r in [convert(made)] for t, s, m in r]
        if suffix == '.pdf':
            out = [(title, 'doc', _pdf(path))]
        elif suffix in HTML:
            text = _decode(path.read_bytes())
            if suffix == '.mhtml':
                import email
                import email.policy
                part = email.message_from_string(text, policy=email.policy.default).get_body(('html',))
                text = part.get_content() if part else ''
            out = [(title, 'doc', html(text))]
        elif suffix == '.md':
            kind = next((k for k in ('table', 'pres') if path.name.lower().endswith(f'.{k}.md')), 'doc')
            return [(title, kind, _decode(path.read_bytes())[:MAX_TEXT])]
        elif suffix in ('.csv', '.tsv'):
            out = [(title, 'table', table(_csv(_decode(path.read_bytes())[:MAX_TEXT], suffix)))]
        elif suffix == '.epub':
            from core.memory import extract
            t, text = extract(path)
            out = [(t or title, 'doc', text)]
        elif suffix in PLAIN:
            out = [(title, 'doc', _decode(path.read_bytes())[:MAX_TEXT])]
        elif suffix in ('.docx', '.pptx', '.xlsx', '.odt', '.odp', '.ods'):
            with zipfile.ZipFile(path) as z:
                got = {'.docx': _docx, '.pptx': _pptx, '.xlsx': _xlsx}.get(suffix, lambda z: _odf(z, suffix))(z)
            if isinstance(got, list):
                got = [(n, table(r)) for n, r in got]
                got = [(n, t) for n, t in got if t]
                out = [(title if len(got) == 1 else f'{title} - {n}', 'table', t) for n, t in got]
            else:
                out = [(title, 'pres' if suffix in ('.pptx', '.odp') else 'doc', got)]
        else:
            raise ConvertError(f'Type de fichier non pris en charge : {suffix or path.name}')
    except ConvertError:
        raise
    except (zipfile.BadZipFile, ET.ParseError, KeyError, ValueError, AttributeError, TypeError, IndexError, NotImplementedError, RuntimeError, subprocess.SubprocessError) as e:
        print('tomd:', path.suffix, type(e).__name__, e)
        raise ConvertError('Ce document est abîmé, protégé par un mot de passe, ou n’est pas du type annoncé.') from e
    out = [(t, k, tidy(m)[:MAX_TEXT]) for t, k, m in out if m.strip()]
    if not out:
        raise ConvertError('Aucun texte trouvé : c’est peut-être un document scanné (des images).')
    return out


def front(**fields) -> str:
    """En-tête d'un fichier ProAppli."""
    row = [f'{k}: ' + re.sub(r'\s+', ' ', str(v)).strip() for k, v in fields.items() if v not in (None, '')]
    return '---\n' + '\n'.join(row) + '\n---\n\n'


def split_front(text: str) -> tuple[dict, str]:
    m = re.match(r'^\ufeff?---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|$)', text, re.S)
    if not m:
        return {}, text
    meta = {k.strip(): v.strip().strip('"\'') for k, s, v in (ln.partition(':') for ln in m[1].splitlines()) if s and not k.startswith((' ', '#'))}
    return meta, text[m.end():]


def save(folder: Path, title: str, kind: str, md: str, name: str = '', **meta) -> Path:
    """Écrit <name ou titre>.<sorte>.md sans jamais remplacer un fichier."""
    folder.mkdir(parents=True, exist_ok=True)
    name, n = UF.clean_name(name or title, 'document', 100), 1
    while True:
        path = folder / (name + (f' ({n})' if n > 1 else '') + f'.{kind}.md')
        try:
            with open(path, 'x', encoding='utf-8', newline='\n') as f:
                f.write((md if md.startswith('---\n') and not meta else front(title=title, **meta) + md).rstrip() + '\n')
            return path
        except FileExistsError:
            n += 1
