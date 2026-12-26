"""Serveur d'IA de l'utilisateur, sur son réseau ou chez lui : Ollama, ou tout serveur compatible OpenAI (llama-server, LM Studio…).

Réglages : {server, kind, model, ctx, think, key}. La clé, facultative, est gardée chiffrée comme celle d'OpenRouter."""
from __future__ import annotations

import ipaddress
import json
import re
import socket
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from core import ai, secret_box

CTX = 16384             # assez pour un chapitre ; davantage déborde vite d'une carte graphique
LABEL = 'serveur-ia'


class _Same(urllib.request.HTTPRedirectHandler):
    """Une redirection enverrait les textes et la clé ailleurs que sur le serveur choisi."""
    def redirect_request(self, *_a):
        return None


# Un serveur du réseau local ne se joint pas par un proxy.
_open = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Same).open


def is_near(host: str) -> bool:
    """Cette adresse reste-t-elle sur cet ordinateur ou sur le réseau local (ou un VPN) ?"""
    try:
        found = {r[4][0].split('%')[0] for r in socket.getaddrinfo(host, None)}
    except OSError:
        raise OSError('Ce nom de serveur est introuvable. Essayez son adresse, par exemple 192.168.1.20.') from None
    near = [ipaddress.ip_address(a) for a in found]
    return bool(near) and all(a.is_private or a.is_loopback or a.is_link_local or (a.version == 4 and a in ipaddress.ip_network('100.64.0.0/10')) for a in near)


def address(text: str) -> str:
    """« 192.168.1.20 » devient « http://192.168.1.20:11434 ». OSError si l'adresse n'est pas utilisable."""
    text = re.sub(r'\s+', '', text).rstrip('/')
    full = text if re.match(r'(?i)https?://', text) else 'http://' + text
    try:
        u = urlsplit(full)
        host, port = u.hostname or '', u.port
    except ValueError:
        host, port, u = '', None, None
    if not host or u.username or u.query or u.fragment or not re.fullmatch(r'[\w.:-]+', host):
        raise OSError('Cette adresse n’est pas valable. Exemple : 192.168.1.20:11434')
    scheme = u.scheme.lower()
    if scheme == 'http' and not is_near(host):
        raise OSError('Ce serveur est sur Internet : son adresse doit commencer par https://, sinon vos textes circuleraient en clair.')
    if port is None and scheme == 'http':
        port = 11434
    path = re.sub(r'/(v1|api)$', '', u.path.rstrip('/'))
    return f"{scheme}://{'[' + host + ']' if ':' in host else host}{f':{port}' if port else ''}{path}"


def _call(server: str, path: str, key: str = '', body: dict | None = None, timeout: float = 8):
    head = {'Content-Type': 'application/json', **({'Authorization': 'Bearer ' + key} if key else {})}
    return _open(urllib.request.Request(server + path, None if body is None else json.dumps(body).encode(), head), timeout=timeout)


def _get(server: str, path: str, key: str = '', body: dict | None = None) -> dict:
    with _call(server, path, key, body) as r:
        d = json.loads(r.read(8_000_000))
    return d if isinstance(d, dict) else {}


def explain(e: Exception) -> str:
    if isinstance(e, urllib.error.HTTPError):
        if e.code in (401, 403):
            return 'Ce serveur demande une clé d’accès, ou refuse celle-ci.'
        try:
            why = json.loads(e.read(20000)).get('error') or ''
            why = str(why.get('message') if isinstance(why, dict) else why)[:200]
        except Exception:
            why = ''
        return f'Le serveur d’IA a répondu : erreur {e.code}. {why}'.strip()
    return 'Le serveur d’IA ne répond pas. Vérifiez qu’il est allumé, et qu’Ollama accepte le réseau (OLLAMA_HOST=0.0.0.0).'


def look(server: str, key: str = '') -> tuple[str, list[str]]:
    """(sorte de serveur, modèles de discussion). OSError avec une explication s'il ne répond pas."""
    try:
        try:
            rows = _get(server, '/api/tags', key).get('models')
            if isinstance(rows, list):
                return 'ollama', [n for n in (str(m.get('name') or '') for m in sorted(rows, key=lambda m: m.get('size') or 0)) if n and not ai._is_embed(n)]
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise
        except ValueError:
            pass
        return 'openai', [n for n in (str(m.get('id') or '') for m in _get(server, '/v1/models', key).get('data') or []) if n and not ai._is_embed(n)]
    except (OSError, ValueError) as e:
        raise OSError(explain(e)) from None


def details(server: str, kind: str, model: str, key: str = '') -> dict:
    """Longueur de texte acceptée, et si le modèle réfléchit avant de répondre."""
    ctx, think = CTX, False
    if kind == 'ollama':
        try:
            d = _get(server, '/api/show', key, {'model': model})
            sizes = [v for k, v in (d.get('model_info') or {}).items() if k.endswith('.context_length') and isinstance(v, int)]
            ctx, think = min([CTX] + sizes), 'thinking' in (d.get('capabilities') or [])
        except (OSError, ValueError):
            pass
    else:
        ctx = 8192                          # inconnue avec ces serveurs : on reste prudent
    return {'ctx': ctx, 'think': think}


def chat(acc: dict, messages: list[dict], schema=None, stop=None, on_text=None, predict: int = 900) -> str:
    """Même usage que ai.chat()."""
    ollama = acc['kind'] == 'ollama'
    d = {'model': acc['model'], 'stream': True, 'messages': messages}
    if ollama:
        d.update(keep_alive='10m', options={'num_ctx': acc.get('ctx') or CTX, 'temperature': 0.2, 'num_predict': predict, 'repeat_penalty': 1.1})
        if acc.get('think'):
            d['think'] = False
        if schema:
            d['format'] = schema
    else:
        d.update(temperature=0.2, max_tokens=predict)
        if schema:
            d['response_format'] = {'type': 'json_schema', 'json_schema': {'name': 'reponse', 'strict': False, 'schema': schema}}
    text, last = '', 0.0
    try:
        with _call(acc['server'], '/api/chat' if ollama else '/v1/chat/completions', acc.get('key') or '', d, 600) as r:
            for line in r:
                if stop is not None and stop.is_set():
                    return ''               # fermer la connexion arrête aussi le calcul
                if not ollama:
                    if not line.startswith(b'data:') or line[5:].strip() == b'[DONE]':
                        continue
                    line = line[5:]
                row = json.loads(line) if line.strip() else {}
                if row.get('error'):
                    why = row['error']
                    raise RuntimeError(str(why.get('message') if isinstance(why, dict) else why)[:200])
                part = row.get('message') if ollama else ((row.get('choices') or [{}])[0].get('delta'))
                text += (part or {}).get('content') or ''
                if on_text and time.time() - last > 0.4:
                    last = time.time()
                    on_text(text)
    except RuntimeError as e:
        raise OSError(f'Le serveur d’IA a répondu : {e}') from None
    except OSError as e:
        raise OSError(explain(e)) from None
    return re.sub(r'^\s*```\w*\s*|\s*```\s*$', '', text) if schema else text


# --- réglages -------------------------------------------------------------------------------------
def _file(base) -> Path:
    return Path(base) / 'profiles' / 'default' / 'serveur-ia.json'


def load(base) -> dict:
    try:
        d = json.loads(_file(base).read_text('utf-8'))
        if not isinstance(d, dict) or not all(isinstance(d.get(k), str) for k in ('server', 'kind', 'model')):
            return {}
        d['key'] = secret_box.decrypt(_file(base).parent, d['key'], LABEL) if d.get('key') else ''
        return d
    except (OSError, ValueError, secret_box.SecretError):
        return {}


def save(base, d: dict) -> None:
    key = d.get('key') or ''
    out = {**d, 'key': secret_box.encrypt(_file(base).parent, key, LABEL) if key else ''}
    secret_box.write_private(_file(base), json.dumps(out).encode())


def forget(base) -> None:
    _file(base).unlink(missing_ok=True)
