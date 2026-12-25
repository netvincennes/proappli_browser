"""Choix de l'IA : modèles locaux adaptés à cet ordinateur (Ollama), ou compte OpenRouter de l'utilisateur."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

from core import ai, secret_box
from core import userfiles as UF

API = 'https://openrouter.ai/api/v1'
REMOTE = ai.REMOTE
# Modèles généraux et multilingues d'Ollama : (nom, Go à télécharger). Du plus léger au plus fort.
CATALOG = [('gemma3:1b', 0.8), ('qwen3.5:2b', 2.7), ('ministral-3:3b', 3.0), ('gemma3:4b', 3.4), ('gemma4:e2b', 4.6), ('ministral-3:8b', 6.0), ('qwen3.5:9b', 6.6),
           ('gemma4:12b', 8.0), ('ministral-3:14b', 9.1), ('gpt-oss:20b', 13.8), ('gemma4:26b', 18.7), ('qwen3.6:35b', 22.6)]
_FLAGS = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
_seen: dict = {}


# --- cet ordinateur -----------------------------------------------------------------------------
def memory_gb() -> float:
    try:
        if os.name == 'nt':
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [('size', ctypes.c_ulong), ('load', ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in ('total', 'free', 'a', 'b', 'c', 'd', 'e')]
            st = Status()
            st.size = ctypes.sizeof(Status)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
            return st.total / 1e9
        return os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES') / 1e9
    except (OSError, ValueError, AttributeError):
        return 0.0


def video_gb() -> float:
    """Mémoire d'une carte NVIDIA ; 0 si absente ou inconnue."""
    if 'gpu' not in _seen:
        _seen['gpu'] = 0.0
        tool = shutil.which('nvidia-smi')
        if tool:
            try:
                r = subprocess.run([tool, '--query-gpu=memory.total', '--format=csv,noheader,nounits'], capture_output=True, text=True, timeout=5, creationflags=_FLAGS)
                _seen['gpu'] = max((float(x) for x in r.stdout.split()), default=0.0) / 1000
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
    return _seen['gpu']


def fit(size: float, ram: float, gpu: float = 0.0) -> str:
    """'ok', 'lent' ou 'non' : le modèle, sa mémoire de travail et le reste du système doivent tenir."""
    need = size * 1.15 + 1
    if gpu and need <= gpu:
        return 'ok'
    if ram and need > ram * 0.7:
        return 'non'
    return 'ok' if size <= 3.5 else 'lent'      # sans carte graphique, un gros modèle répond lentement


def advised(ram: float, gpu: float = 0.0) -> str:
    good = [n for n, s in CATALOG if fit(s, ram, gpu) == 'ok']
    return good[-1] if good else CATALOG[0][0]


def valid_name(name: str) -> bool:
    return bool(re.fullmatch(r'[\w.-]+(/[\w.-]+){0,2}(:[\w.-]+)?', name)) and '..' not in name


def download_gb(name: str) -> float:
    """Taille annoncée par la bibliothèque d'Ollama ; 0 si elle est inconnue."""
    base, _, tag = name.partition(':')
    if '/' not in base:
        base = 'library/' + base
    try:
        req = urllib.request.Request(f'https://registry.ollama.ai/v2/{base}/manifests/{tag or "latest"}', headers={'Accept': 'application/vnd.docker.distribution.manifest.v2+json'})
        with urllib.request.urlopen(req, timeout=12) as r:
            return sum(x['size'] for x in json.loads(r.read(1_000_000))['layers']) / 1e9
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise OSError('Ce modèle n’existe pas chez Ollama.') from None
        return 0.0
    except (OSError, ValueError, KeyError):
        return 0.0


# --- compte OpenRouter ----------------------------------------------------------------------------
def _file(base) -> Path:
    return Path(base) / 'profiles' / 'default' / 'openrouter.json'


def account(base) -> dict:
    """{key, model, ctx, json, free, effort}. La clé n'est en clair qu'en mémoire."""
    try:
        d = json.loads(_file(base).read_text('utf-8'))
    except (OSError, ValueError):
        return {}
    try:
        d['key'] = secret_box.decrypt(_file(base).parent, d.get('key') or '', 'openrouter')
    except (secret_box.SecretError, ValueError):
        d['key'] = ''
    return d if d['key'] else {}


def save(base, d: dict) -> None:
    out = {**d, 'key': secret_box.encrypt(_file(base).parent, d['key'], 'openrouter')}
    secret_box.write_private(_file(base), json.dumps(out).encode())


def forget(base) -> None:
    _file(base).unlink(missing_ok=True)


def check_key(key: str) -> dict:
    """Renseignements du compte ; OSError si la clé est refusée."""
    if not re.fullmatch(r'sk-or-[\w-]{10,200}', key):
        raise OSError('Une clé OpenRouter commence par « sk-or- ». Copiez-la en entier.')
    try:
        with urllib.request.urlopen(urllib.request.Request(API + '/key', headers={'Authorization': 'Bearer ' + key}), timeout=20) as r:
            return json.loads(r.read(1_000_000)).get('data') or {}
    except urllib.error.HTTPError as e:
        raise OSError(ai.remote_error(e)) from None
    except urllib.error.URLError:
        raise OSError('OpenRouter ne répond pas. Vérifiez votre connexion Internet.') from None


def remote_models() -> list[dict]:
    """Modèles de texte d'OpenRouter : id, name, price (dollars pour un million de mots-morceaux, lus et écrits), ctx, json, effort."""
    if time.time() - _seen.get('when', 0) < 3600:
        return _seen['rows']
    try:
        with urllib.request.urlopen(API + '/models', timeout=20) as r:
            data = json.loads(r.read(30_000_000))['data']
    except (OSError, ValueError, KeyError):
        raise OSError('La liste d’OpenRouter ne répond pas. Réessayez plus tard.') from None
    rows = []
    for m in data:
        try:
            arch, can, think = m.get('architecture') or {}, m.get('supported_parameters') or [], m.get('reasoning') or {}
            price = [float((m.get('pricing') or {}).get(k) or 0) * 1e6 for k in ('prompt', 'completion')]
            if 'text' not in (arch.get('input_modalities') or []) or arch.get('output_modalities') != ['text'] or min(price) < 0 or m['id'].startswith('~') or int(m.get('context_length') or 0) < 8000:
                continue
            efforts = think.get('supported_efforts') or []
            rows.append({'id': m['id'], 'name': str(m.get('name') or m['id']), 'price': price, 'ctx': int(m['context_length']), 'json': 'structured_outputs' in can,
                         'effort': next((e for e in ('none', 'minimal', 'low') if e in efforts and not (e == 'none' and think.get('mandatory'))), 'low' if 'reasoning' in can else '')})
        except (KeyError, TypeError, ValueError):
            continue
    rows.sort(key=lambda m: (sum(m['price']) > 0, m['name'].casefold()))
    _seen.update(rows=rows, when=time.time())
    return rows
