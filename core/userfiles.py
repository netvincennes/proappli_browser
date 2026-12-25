"""Dossier des fichiers de l'utilisateur : proappli/monapp (même arborescence que Proappli Talk).

Trois endroits séparés : le programme, ce dossier (visible, choisi par l'utilisateur) et la partie privée
(base_dir : clés, mots de passe, réglages, index). Aucune clé ni aucun mot de passe n'est écrit ici.

Tant que le dossier n'est pas choisi, app_dir() vaut None et l'ancien rangement (profiles/default) sert encore.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from pathlib import Path

APP_DIR_NAME = 'monapp'
DIRS = ('documents', 'books', 'images', 'videos', 'music', 'webpages', 'bookmarks', 'databases')
DAILY = 'daily'
_RESERVED = re.compile(r'(con|prn|aux|nul|com\d|lpt\d)(\..*)?$', re.I)      # noms interdits par Windows


class FilesUnavailable(OSError):
    """Le dossier choisi n'est pas joignable (clé USB débranchée, disque absent)."""

    def __init__(self, path):
        super().__init__(f'Votre dossier de fichiers est introuvable : {path}. Rebranchez le disque ou la clé USB, '
                         'ou choisissez un autre dossier dans pb://files.')


def _config(base_dir) -> Path:
    return Path(base_dir) / 'profiles' / 'default' / 'files.json'


def read_config(base_dir) -> dict:
    try:
        d = json.loads(_config(base_dir).read_text(encoding='utf-8'))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def write_json(path: Path, data, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def set_option(base_dir, key: str, value) -> None:
    write_json(_config(base_dir), {**read_config(base_dir), key: value})


def default_root(base_dir) -> Path:
    # Profil à part (tests, version portable) : jamais le vrai dossier de l'utilisateur.
    if (os.environ.get('PRIVATE_BROWSER_HOME') or '').strip():
        return Path(base_dir) / 'proappli'
    return Path.home() / 'proappli'


def app_dir(base_dir) -> Path | None:
    root = str(read_config(base_dir).get('root') or '')
    return Path(root) / APP_DIR_NAME if root else None


def available(base_dir) -> bool:
    d = app_dir(base_dir)
    return bool(d and d.is_dir())


def need(base_dir) -> Path:
    """Dossier prêt à recevoir un fichier. Jamais recréé en silence s'il a disparu."""
    d = app_dir(base_dir)
    if d is None or not d.is_dir():
        raise FilesUnavailable(d or default_root(base_dir))
    return d


def clean_name(name: str, default: str = 'sans nom', limit: int = 120) -> str:
    """Nom de fichier ou de dossier valable sous Windows, Mac et Linux."""
    n = re.sub(r'[\x00-\x1f\x7f<>:"/\\|?*]+', ' ', str(name or ''))
    n = re.sub(r'\s+', ' ', n).strip(' .')
    while len(n.encode('utf-8')) > limit:
        n = n[:-1]
    n = n.strip(' .') or default
    return n + '_' if _RESERVED.match(n) else n


def clean_folder(folder: str) -> str:
    parts = [clean_name(p, '') for p in str(folder or '').replace('\\', '/').split('/')]
    return '/'.join(p for p in parts if p)


def free_path(folder: Path, name: str) -> Path:
    """« Titre.epub », puis « Titre (2).epub »… Le test ignore les majuscules, comme Windows et Mac."""
    try:
        used = {x.casefold() for x in os.listdir(folder)}
    except OSError:
        used = set()
    stem, suffix = os.path.splitext(name)
    n, i = name, 2
    while n.casefold() in used:
        n, i = f'{stem} ({i}){suffix}', i + 1
    return folder / n


def resolve(base_dir, rel: str) -> Path:
    """Chemin relatif venu d'une page → fichier du dossier, sans jamais en sortir."""
    root = need(base_dir).resolve()
    parts = [p for p in str(rel or '').replace('\\', '/').split('/') if p]
    if any(p == '..' or p.startswith('.') or ':' in p for p in parts):
        raise OSError('Chemin refusé.')
    p = root.joinpath(*parts).resolve()
    if p != root and root not in p.parents:
        raise OSError('Chemin refusé.')
    return p


def ensure(app: Path) -> None:
    app.mkdir(parents=True, exist_ok=True)
    for d in DIRS:
        (app / d).mkdir(exist_ok=True)
    (app / 'bookmarks' / DAILY).mkdir(exist_ok=True)


def pick_root(chosen) -> Path:
    """Dossier désigné par l'utilisateur → racine. Un dossier quelconque reçoit un sous-dossier « proappli »."""
    p = Path(chosen).expanduser()
    if p.name == APP_DIR_NAME and (p / 'documents').is_dir():
        return p.parent
    if p.name.casefold() == 'proappli' or (p / APP_DIR_NAME).is_dir():
        return p
    return p / 'proappli'


def _same(a: Path, b: Path) -> bool:
    def digest(p):
        h = hashlib.sha256()
        with open(p, 'rb') as f:
            for block in iter(lambda: f.read(1 << 20), b''):
                h.update(block)
        return h.digest()
    return digest(a) == digest(b)


def copy_checked(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name('.' + dst.name + '.part')
    try:
        shutil.copyfile(src, tmp)
        if not _same(src, tmp):
            raise OSError(f'Copie incorrecte : {src.name}')
        os.replace(tmp, dst)
    finally:
        tmp.unlink(missing_ok=True)


def setup(base_dir, chosen=None) -> dict:
    """Crée le dossier et y COPIE marque-pages et livres. Les anciens fichiers restent en place : c'est la sauvegarde.

    Le nouveau dossier n'est retenu qu'une fois tout copié et vérifié ; en cas d'erreur, rien ne change."""
    from core import bookmarks as bm
    from core import books
    old_app = app_dir(base_dir)
    root = pick_root(chosen) if chosen else default_root(base_dir)
    app = root / APP_DIR_NAME
    base = Path(base_dir).resolve()
    if (Path(root).resolve() == base or base in Path(root).resolve().parents) and not os.environ.get('PRIVATE_BROWSER_HOME'):
        raise OSError('Ce dossier est celui du programme : choisissez-en un autre.')
    if old_app and old_app.is_dir() and old_app.resolve() == app.resolve():
        ensure(app)
        return {'root': str(root), 'bookmarks': 0, 'books': 0, 'skipped': 0}
    new = not root.exists()
    ensure(app)
    if new and os.name != 'nt':
        try:
            os.chmod(root, 0o700)
        except OSError:
            pass
    done, skipped = bm.copy_into(bm.load_bookmarks(base_dir), app / 'bookmarks')
    n_books = books.Library(base_dir).copy_into(app / 'books')
    write_json(_config(base_dir), {**read_config(base_dir), 'root': str(root.absolute())})
    return {'root': str(root), 'bookmarks': done, 'books': n_books, 'skipped': skipped}


# --- projets (documents/<projet>/projet.md, comme dans Talk) ------------------------------------------
PROJECT_TEMPLATE = '''# {name}

## Description

## Objectifs
- 

## Tâches

### Todo
- [ ] 

### Doing
- [ ] 

### Done
- [x] 

## Notes'''


def new_project(base_dir, name: str) -> str:
    name = clean_name(name, '')
    if not name:
        raise OSError('Donnez un nom au projet.')
    folder = need(base_dir) / 'documents' / name
    if folder.exists():
        raise OSError(f'« {name} » existe déjà.')
    folder.mkdir(parents=True)
    (folder / 'projet.md').write_text(PROJECT_TEMPLATE.format(name=name), encoding='utf-8')
    return 'documents/' + name


def projects(base_dir) -> list[str]:
    d = app_dir(base_dir)
    try:
        return sorted((x.name for x in (d / 'documents').iterdir() if x.is_dir() and not x.name.startswith('.')), key=str.casefold)
    except (OSError, TypeError):
        return []
