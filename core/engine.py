"""IA intégrée : moteur llama.cpp et modèles GGUF, dans un dossier commun à Private Browser et Proappli Office.

  <commun>/moteur/<build>/        llama-server
  <commun>/modeles/<fichier>.gguf
  <commun>/serveur-<id>.json      adresse et clé d'un moteur en marche, pour que l'autre programme l'utilise aussi

Le dossier d'Office 0.3 est lu aussi. Tout écoute sur 127.0.0.1 avec une clé ; chaque fichier téléchargé est vérifié (SHA-256).
"""
from __future__ import annotations

import atexit
import hashlib
import http.client
import json
import math
import os
import platform
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

BUILD = 'b12892'
_GH = f'https://github.com/ggml-org/llama.cpp/releases/download/{BUILD}/llama-{BUILD}-bin-'
# (système, processeur) : (archive, SHA-256, octets)
ENGINES = {
    ('linux', 'x64'): (_GH + 'ubuntu-vulkan-x64.tar.gz', '2809af4a58773f775eda4be8c7fdcfdcf4add51e05597cc5f381e87832a9db37', 38169783),
    ('win32', 'x64'): (_GH + 'win-vulkan-x64.zip', '64fc8a7c45de7a3d87b3c8bea39f0961a3f1fdcb69ce66091d108d75a4da090e', 40125731),
    ('darwin', 'arm64'): (_GH + 'macos-arm64.tar.gz', '63150deeaadf8f185c0d341cc461b4c87cab6093afdc17b4ee7963724cdd6f8a', 16978743),
    ('darwin', 'x64'): (_GH + 'macos-x64.tar.gz', '3541157998544f78ef3692674031ab3ae91ec2ed6771010ddeb244c1a96e152e', 12708959),
}
_HF = 'https://huggingface.co/'
# Mêmes identifiants et fichiers que catalogue/ia.json de Proappli Office. Du plus léger au plus fort.
MODELS = {
    'ProAppli LFM3 1.7B': {'id': 'lfm3-1.7b-qad-q4_0', 'file': 'LFM3-1.7B-QAD-Q4_0.gguf', 'size': 1049615680, 'ram': 4,
                           'url': _HF + 'LiquidAI/LFM3-1.7B-GGUF/resolve/cd0c74c575b5c416f3011b5b4c298077f26ca8c2/LFM3-1.7B-QAD-Q4_0.gguf',
                           'sha': '43a7d09a0e9cba91b63eb7052488b9564569bddfd65754d2e426465e572a7452'},
    'ProAppli Gemma 3 4B': {'id': 'gemma3-4b-q4_k_m', 'file': 'gemma-3-4b-it-Q4_K_M.gguf', 'size': 2489757856, 'ram': 7.5,
                            'url': _HF + 'ggml-org/gemma-3-4b-it-GGUF/resolve/d0976223747697cb51e056d85c532013931fe52e/gemma-3-4b-it-Q4_K_M.gguf',
                            'sha': '882e8d2db44dc554fb0ea5077cb7e4bc49e7342a1f0da57901c0802ea21a0863'},
}
EMBED = {'id': 'embeddinggemma-q8_0', 'file': 'embeddinggemma-300M-Q8_0.gguf', 'size': 333590944,
         'url': _HF + 'ggml-org/embeddinggemma-300M-GGUF/resolve/0f741b5a6585bd53aeb15cd1372c56f2a0f65e12/embeddinggemma-300M-Q8_0.gguf',
         'sha': 'b5ce9d77a3fc4b3b39ccb5643c36777911cc4eb46a66962eadfa3f5f60490d63'}
CTX = 8192
BUSY = 15               # secondes : un fichier partiel plus récent est en train d'être écrit par l'autre programme
SLEEP = 600             # secondes sans question : l'IA quitte la mémoire
_open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open       # vers 127.0.0.1 : jamais de proxy
_lock = threading.RLock()
_mine: dict[str, subprocess.Popen] = {}
_seen: dict = {}


# --- dossiers -------------------------------------------------------------------------------------
def _data() -> Path:
    if os.name == 'nt':
        return Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local')
    if sys.platform == 'darwin':
        return Path.home() / 'Library' / 'Application Support'
    if os.path.exists('/.flatpak-info'):        # Flatpak a son propre dossier : le vrai est celui de la session
        return Path(os.environ.get('HOST_XDG_DATA_HOME') or Path.home() / '.local' / 'share')
    return Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local' / 'share')


def root() -> Path:
    if os.environ.get('PROAPPLI_IA'):
        return Path(os.environ['PROAPPLI_IA'])
    return _data() / ('proappli' if sys.platform.startswith('linux') else 'ProAppli') / 'ia'


def places() -> list[Path]:
    """Le dossier commun, puis celui d'Office 0.3."""
    if os.environ.get('PROAPPLI_IA'):
        return [root()]
    office = Path(os.environ.get('APPDATA') or Path.home() / 'AppData' / 'Roaming') if os.name == 'nt' else _data()
    return [root(), office / 'com.proappli.office' / 'ia']


def _system() -> tuple[str, str]:
    cpu = {'x86_64': 'x64', 'amd64': 'x64', 'arm64': 'arm64', 'aarch64': 'arm64'}.get(platform.machine().lower(), '')
    return 'linux' if sys.platform.startswith('linux') else sys.platform, cpu


def supported() -> bool:
    return _system() in ENGINES


def program() -> Path | None:
    """llama-server : la version prévue d'abord, sinon une autre déjà installée."""
    name = 'llama-server.exe' if os.name == 'nt' else 'llama-server'
    for base in places():
        try:
            builds = sorted((base / 'moteur').iterdir(), key=lambda d: (d.name != BUILD, d.name))
        except OSError:
            continue
        for d in builds:
            if d.name.endswith('.partiel') or not d.is_dir():
                continue
            for p in (d / name, *sorted(d.glob('*/' + name))):
                if p.is_file():
                    return p
    return None


def _path(m: dict) -> Path | None:
    return next((p for p in (b / 'modeles' / m['file'] for b in places()) if p.is_file()), None)


def models() -> list[str]:
    """IA de discussion prêtes à répondre."""
    return [n for n, m in MODELS.items() if _path(m)] if supported() and program() else []


def has_embed() -> bool:
    return bool(supported() and program() and _path(EMBED))


def sizes() -> dict[str, float]:
    return {n: MODELS[n]['size'] / 1e9 for n in models()}


def advised(ram: float) -> str:
    good = [n for n, m in MODELS.items() if ram >= m['ram']]
    return good[-1] if good else next(iter(MODELS))


# --- installation ---------------------------------------------------------------------------------
def _download(url: str, dest: Path, sha: str, size: int, on_progress, stop=None) -> None:
    """Reprend une partie déjà reçue. Le fichier final n'apparaît qu'une fois vérifié."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + '.partiel')
    have = part.stat().st_size if part.exists() else 0
    if have and time.time() - part.stat().st_mtime < BUSY:
        raise OSError('Ce téléchargement est déjà en cours, peut-être dans Proappli Office. Attendez la fin, puis réessayez.')
    if have > size:
        part.unlink()
        have = 0
    if shutil.disk_usage(dest.parent).free < size - have + 500_000_000:
        raise OSError(f'Il n’y a pas assez de place sur le disque : il faut {(size - have) / 1e9 + 0.5:.1f} Go libres.'.replace('.', ',', 1))
    if have < size:
        req = urllib.request.Request(url, headers={'User-Agent': 'PrivateBrowser', **({'Range': f'bytes={have}-'} if have else {})})
        try:
            with urllib.request.urlopen(req, timeout=60) as r, open(part, 'ab' if have and r.status == 206 else 'wb') as f:
                got = have if have and r.status == 206 else 0
                while chunk := r.read1(1 << 18):
                    if stop is not None and stop.is_set():
                        raise InterruptedError
                    f.write(chunk)
                    f.flush()
                    got += len(chunk)
                    on_progress(got)
        except InterruptedError:
            raise
        except OSError as e:
            print('engine download:', repr(e))
            raise OSError('Le téléchargement s’est interrompu. Réessayez : il reprendra où il en était.') from None
        finally:
            if part.exists():
                os.utime(part, (0, 0))          # plus personne n'écrit : la reprise est permise tout de suite
        if part.stat().st_size < size:
            raise OSError('Le téléchargement s’est interrompu. Réessayez : il reprendra où il en était.')
    h = hashlib.sha256()
    with open(part, 'rb') as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    if h.hexdigest() != sha:
        part.unlink(missing_ok=True)
        raise OSError('Le fichier reçu est abîmé ; il a été effacé. Réessayez.')
    os.replace(part, dest)


def _unpack(archive: Path, target: Path) -> None:
    """Décompresse à côté puis met en place d'un coup. Rien ne peut sortir du dossier."""
    tmp = target.with_name(f'{target.name}.{os.getpid()}.partiel')
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    try:
        if archive.name.endswith('.zip'):
            with zipfile.ZipFile(archive) as z:
                z.extractall(tmp)               # zipfile retire déjà les « .. » et les chemins absolus
        else:
            base = tmp.resolve()
            with tarfile.open(archive) as t:
                for m in t.getmembers():
                    here = (tmp / m.name).resolve()
                    link = ((tmp / m.name).parent / m.linkname).resolve() if m.issym() else here
                    if not all(p == base or base in p.parents for p in (here, link)) or not (m.isfile() or m.isdir() or m.issym()):
                        raise OSError('Archive du moteur refusée.')
                    t.extract(m, tmp, set_attrs=not m.issym())
        try:
            tmp.rename(target)
        except OSError:
            if not target.is_dir():             # l'autre programme vient peut-être de l'installer
                raise
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def missing(*wanted: dict) -> float:
    """Go restant à télécharger pour installer ces modèles, moteur compris."""
    return ((0 if program() else ENGINES[_system()][2]) + sum(m['size'] for m in wanted if not _path(m))) / 1e9


def install(wanted: list[dict], on_progress, stop=None) -> None:
    """Moteur s'il manque, puis modèles. on_progress(pourcentage de l'ensemble)."""
    if not supported():
        raise OSError('L’IA intégrée n’existe pas encore pour ce type d’ordinateur.')
    url, sha, weight = ENGINES[_system()]
    todo = ([] if program() else [(url, root() / 'moteur' / url.rsplit('/', 1)[1], sha, weight)])
    todo += [(m['url'], root() / 'modeles' / m['file'], m['sha'], m['size']) for m in wanted if not _path(m)]
    total, before, last = sum(t[3] for t in todo), 0, [-1]

    def tell(got):
        pc = min(100, int(100 * (before + got) / total))
        if pc != last[0]:
            last[0] = pc
            on_progress(pc)
    for u, dest, s, n in todo:
        _download(u, dest, s, n, tell, stop)
        if dest.parent.name == 'moteur':
            _unpack(dest, dest.parent / BUILD)
            dest.unlink(missing_ok=True)
        before += n


def remove(name: str) -> None:
    m = MODELS[name]
    stop(m['id'])
    for b in places():
        for f in (m['file'], m['file'] + '.partiel'):
            (b / 'modeles' / f).unlink(missing_ok=True)


# --- moteur en marche -----------------------------------------------------------------------------
def _write(path: Path, text: str) -> None:
    """Lisible par l'utilisateur seul."""
    tmp = path.with_name(f'{path.name}.{os.getpid()}')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(text)
    os.replace(tmp, path)


def _alive(acc: dict, timeout: float = 3) -> bool:
    """/v1/models demande la clé : un autre programme sur ce port ne passe pas pour notre moteur."""
    try:
        with _open(urllib.request.Request(acc['server'] + '/v1/models', headers={'Authorization': 'Bearer ' + acc['key']}), timeout=timeout) as r:
            return acc['id'] in r.read(100000).decode('utf-8', 'replace')
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _known(ident: str) -> dict:
    try:
        d = json.loads((root() / f'serveur-{ident}.json').read_text('utf-8'))
        acc = {'server': f"http://127.0.0.1:{int(d['port'])}", 'key': str(d['cle']), 'id': ident}
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    return acc if _alive(acc) else {}


def pick_card(listing: str) -> list[str]:
    """Options pour les vraies cartes graphiques seulement : une puce intégrée au processeur est plus lente que lui."""
    found = [m[1] for m in re.finditer(r'(?m)^\s*(\w+): (.+)$', listing) if re.search(r'(?i)nvidia|geforce|quadro|radeon (rx|pro|vii)|\barc\b', m[2])]
    return ['--device', ','.join(found) or 'none']


def _card(exe: Path) -> list[str]:
    if sys.platform == 'darwin':
        return []                               # Mac : le moteur choisit bien tout seul
    if 'card' not in _seen:
        try:
            r = subprocess.run([str(exe), '--list-devices'], cwd=exe.parent, capture_output=True, text=True, errors='replace', timeout=20,
                               stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            _seen['card'] = pick_card(r.stdout + r.stderr)
        except (OSError, subprocess.SubprocessError):
            _seen['card'] = pick_card('')
    return _seen['card']


def _start(m: dict, embed: bool, halt=None) -> dict:
    exe, model, base = program(), _path(m), root()
    if not exe or not model:
        raise OSError('Cette IA n’est plus installée.')
    base.mkdir(parents=True, exist_ok=True)
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    key, ident = secrets.token_hex(24), m['id']
    key_file, log = base / f'cle-{ident}-{os.getpid()}.txt', base / f'serveur-{ident}.log'
    _write(key_file, key)
    args = [str(exe), '--model', str(model), '--alias', ident, '--host', '127.0.0.1', '--port', str(port), '--api-key-file', str(key_file),
            *_card(exe), '--no-webui', '--offline', '--sleep-idle-seconds', str(SLEEP)]
    args += (['--embedding', '--ctx-size', '2048', '--batch-size', '2048', '--ubatch-size', '2048', '--parallel', '1'] if embed else
             ['--ctx-size', str(CTX), '--parallel', '1', '--jinja', '--reasoning', 'off'])
    env = dict(os.environ)
    for k in ('LD_LIBRARY_PATH', 'LD_PRELOAD', 'DYLD_LIBRARY_PATH'):    # celles du navigateur empaqueté gêneraient le moteur
        env.pop(k, None)
    if os.name == 'nt' and getattr(sys, '_MEIPASS', ''):    # bibliothèques Visual C++ livrées avec le navigateur, si Windows ne les a pas
        env['PATH'] = os.pathsep.join([env.get('PATH', ''), sys._MEIPASS, os.path.join(sys._MEIPASS, 'PySide6')])
    try:
        with open(log, 'wb') as out:
            proc = subprocess.Popen(args, cwd=exe.parent, stdin=subprocess.DEVNULL, stdout=out, stderr=out, env=env,
                                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        _mine[ident] = proc
        acc, end = {'server': f'http://127.0.0.1:{port}', 'key': key, 'id': ident}, time.monotonic() + 240
        while not _alive(acc):
            if halt is not None and halt.is_set():
                stop(ident)
                raise InterruptedError
            if proc.poll() is not None or time.monotonic() > end:
                why = log.read_text('utf-8', 'replace')[-1500:]
                print('engine:', proc.poll(), why)
                stop(ident)
                if 'shared librar' in why or proc.returncode in (0xC0000135, 0xC0000135 - (1 << 32)):
                    raise OSError('Il manque un composant du système pour l’IA intégrée ' + ('(Microsoft Visual C++).' if os.name == 'nt' else '(paquet libgomp1 ou libssl3).'))
                raise OSError('L’IA intégrée n’a pas pu démarrer. Fermez quelques programmes pour libérer de la mémoire, puis réessayez.')
            time.sleep(0.3)
    finally:
        key_file.unlink(missing_ok=True)        # lue au démarrage, inutile ensuite
    _write(base / f'serveur-{ident}.json', json.dumps({'port': port, 'cle': key, 'pid': proc.pid}))
    return acc


def ensure(m: dict, embed: bool = False, halt=None) -> dict:
    """{server, key, id} d'un moteur prêt : celui qui tourne déjà, même lancé par Office, sinon un nouveau."""
    with _lock:
        acc = _known(m['id'])
        if acc:
            return acc
        if not embed:                           # une seule IA de discussion à la fois en mémoire
            for ident in [i for i in _mine if i not in (m['id'], EMBED['id'])]:
                stop(ident)
        return _start(m, embed, halt)


def stop(ident: str = '') -> None:
    """Arrête les moteurs lancés par ce programme, jamais ceux d'Office."""
    with _lock:
        for i in [ident] if ident else list(_mine):
            proc = _mine.pop(i, None)
            if proc is None:
                continue
            state = root() / f'serveur-{i}.json'
            try:
                if json.loads(state.read_text('utf-8')).get('pid') == proc.pid:
                    state.unlink()
            except (OSError, ValueError, AttributeError):
                pass
            proc.terminate()
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                proc.kill()


atexit.register(stop)


# --- demandes -------------------------------------------------------------------------------------
def _busy_retry(call, m: dict, embed: bool, halt=None):
    """L'autre programme a pu se fermer, et son moteur avec lui, juste avant la demande : un second essai suffit."""
    try:
        return call(ensure(m, embed, halt))
    except urllib.error.HTTPError:
        raise
    except (ConnectionError, urllib.error.URLError, http.client.HTTPException):
        return call(ensure(m, embed, halt))


def chat(name: str, messages: list[dict], schema=None, halt=None, on_text=None, predict: int = 900) -> str:
    body = {'messages': messages, 'stream': True, 'temperature': 0.2, 'max_tokens': predict, 'repeat_penalty': 1.1, 'cache_prompt': True}
    if schema:
        body['response_format'] = {'type': 'json_schema', 'json_schema': {'name': 'reponse', 'schema': schema}}

    def call(acc):
        req = urllib.request.Request(acc['server'] + '/v1/chat/completions', json.dumps(body).encode(),
                                     {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + acc['key']})
        return _open(req, timeout=600)
    text, last = '', 0.0
    try:
        with _busy_retry(call, MODELS[name], False, halt) as r:
            for line in r:
                if halt is not None and halt.is_set():
                    return ''                   # fermer la connexion arrête aussi le calcul
                if not line.startswith(b'data:') or line[5:].strip() == b'[DONE]':
                    continue
                row = json.loads(line[5:])
                if row.get('error'):
                    raise OSError('L’IA intégrée a échoué : ' + str(row['error'].get('message') or '')[:200])
                text += ((row.get('choices') or [{}])[0].get('delta') or {}).get('content') or ''
                if on_text and time.time() - last > 0.4:
                    last = time.time()
                    on_text(text)
    except InterruptedError:
        return ''
    except urllib.error.HTTPError as e:
        raise OSError(_why(e)) from None
    except (ConnectionError, urllib.error.URLError, http.client.HTTPException):
        raise OSError('L’IA intégrée s’est arrêtée. Réessayez.') from None
    return text


def _why(e: urllib.error.HTTPError) -> str:
    try:
        why = str(json.loads(e.read(20000))['error']['message'])
    except Exception:
        why = f'erreur {e.code}'
    if 'context' in why:
        return 'Ce texte est trop long pour l’IA intégrée. Choisissez un passage plus court.'
    return 'L’IA intégrée a échoué : ' + why[:200]


def embed(texts: list[str]) -> list[list[float]]:
    def call(acc):
        req = urllib.request.Request(acc['server'] + '/v1/embeddings', json.dumps({'input': texts}).encode(),
                                     {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + acc['key']})
        with _open(req, timeout=300) as r:
            return json.loads(r.read(200_000_000))['data']
    rows = sorted(_busy_retry(call, EMBED, True), key=lambda d: d['index'])
    if len(rows) != len(texts) or not all(math.isfinite(d['embedding'][0]) for d in rows):
        raise OSError('Le modèle de recherche a mal répondu.')
    return [d['embedding'] for d in rows]
