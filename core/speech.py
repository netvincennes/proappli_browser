"""Lecture vocale locale (aucun envoi sur Internet) : Piper si une voix est installée, sinon espeak-ng."""
from __future__ import annotations

import atexit
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.request
import wave
import zipfile
from pathlib import Path

from core import macos

_FLAGS = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


# --- texte à dire ---------------------------------------------------------------------------------
_CODES = {'fre': 'fr', 'fra': 'fr', 'eng': 'en', 'spa': 'es', 'ger': 'de', 'deu': 'de', 'ita': 'it', 'por': 'pt'}
_WORDS = {'fr': 'le la les des et est une dans que pour', 'en': 'the of and to in is that it was for', 'es': 'el los las una que por con para del es',
          'de': 'der die das und ist nicht ein zu den mit', 'it': 'il che di una per non con sono della gli', 'pt': 'o os uma que não com para em do da'}
_SCAN = ('This book was produced in EPUB format by the Internet Archive', 'The book pages were scanned and converted to EPUB',
         'The Internet Archive was founded in 1996', 'Created with hocr-to-epub', 'Created with abbyy')


def _short(lang: str) -> str:
    code = re.split(r'[-_]', lang or 'fr')[0].lower()
    return _CODES.get(code, code) or 'fr'


def detect_lang(text: str, default: str = 'fr') -> str:
    """Langue d'un texte, par ses petits mots courants."""
    words = re.findall(r"[^\W\d_]+", text[:40000].casefold())
    score = {k: sum(w in v for w in words) for k, v in ((k, set(v.split())) for k, v in _WORDS.items())}
    best = max(score, key=score.get)
    return best if score[best] > len(words) * 0.05 else _short(default)


def clean(text: str) -> str:
    """Ce qui mérite d'être dit : sans adresses, code, points de conduite ni lettres sans sens d'un livre mal numérisé."""
    if text.startswith(_SCAN) or len(re.findall(r'[.…·_]{4,}', text)) >= 3:       # notice du scan, ou sommaire « Chapitre ..... 12 »
        return ''
    text = re.sub(r'(?:https?://|www\.)\S+', ' ', text)
    text = re.sub(r'[@.#\w][\w\s.#*@,:>()-]{0,80}\{[^{}]*:[^{}]*\}', ' ', text)      # règles CSS
    text = re.sub(r'</?[a-zA-Z][^<>]{0,200}>', ' ', text)
    text = re.sub(r'[.…·_*=~-]{4,}', '. ', text)
    text = re.sub(r'\b\w*(?:(\w)\1{3,}|[cs]{5,}|[bcdfghjklmnpqrstvwxz]{8,})\w*\b', lambda m: m[0] if m[0].isdigit() else ' ', text, flags=re.I)
    text = re.sub(r'\s+', ' ', text).strip()
    return text if re.search(r'\w', text) else ''


def pieces(text: str, size: int = 320) -> list[str]:
    """Bouts de quelques phrases : la voix commence vite, même pour un long paragraphe."""
    out = ['']
    for s in re.findall(r'.+?(?:[.!?…;:]+[»”"’)]*(?=\s|$)|$)\s*', text, re.S):
        for part in ([s] if len(s) <= size * 2 else re.findall(r'.{1,%d}(?:\s|$)|\S{%d,}' % (size, size), s)):
            if out[-1] and len(out[-1]) + len(part) > size:
                out.append('')
            out[-1] += part
    return [x.strip() for x in out if x.strip()]


# --- Piper : belles voix, calculées sur l'ordinateur ----------------------------------------------
_ENGINE = 'https://github.com/rhasspy/piper/releases/download/2023.11.14-2/'
_BUILDS = {
    ('linux', 'x86_64'): ('piper_linux_x86_64.tar.gz', 'a50cb45f355b7af1f6d758c1b360717877ba0a398cc8cbe6d2a7a3a26e225992'),
    ('linux', 'aarch64'): ('piper_linux_aarch64.tar.gz', 'fea0fd2d87c54dbc7078d0f878289f404bd4d6eea6e7444a77835d1537ab88eb'),
    ('win32', 'amd64'): ('piper_windows_amd64.zip', 'f3c58906402b24f3a96d92145f58acba6d86c9b5db896d207f78dc80811efcea'),
}
_HF = 'https://huggingface.co/rhasspy/piper-voices/resolve/main/'
# nom : (libellé, Mo, SHA-256). La première de chaque langue est celle proposée d'abord.
VOICES = {
    'fr_FR-siwis-medium': ('Siwis (femme)', 63, 'b1d946fd68d0347155fa59bce0a018924abbef3c1561181db45ca463d83963ef'),
    'fr_FR-tom-medium': ('Tom (homme)', 64, 'bf65074ccdeeeeaa832e75edb1c0a513c01c9a972bdf085ff8a6e71ea234fd41'),
    'fr_FR-upmc-medium': ('Jessica (femme)', 77, '5fb1f33170653efe62f5d209d7c89743c5402e24e6010cb0b66cd39ec836e315'),
    'en_US-lessac-medium': ('Lessac (femme)', 63, '5efe09e69902187827af646e1a6e9d269dee769f9877d17b16b1b46eeaaf019f'),
    'en_US-amy-medium': ('Amy (femme)', 63, 'cf9ccdec59f05adee47173f6fb4d89e8b0c5f30c178748d2572fe4efd1d2724c'),
    'en_US-ryan-high': ('Ryan (homme)', 121, 'b3990d7606e183ec8dbfba70a4607074f162de1a0c412e0180d1ff60bb154eca'),
    'es_ES-davefx-medium': ('Davefx (homme)', 63, 'd2c9224e122321aac3c33343957fff4d0f465226cb74c66b0f520ca3f8c0dd07'),
    'it_IT-paola-medium': ('Paola (femme)', 63, 'f9b8658aa8c01f8280aa88488f6e7643a639b6225a81514c40440a01f6364a20'),
    'de_DE-thorsten-medium': ('Thorsten (homme)', 63, 'fd270eb3d1ebf91d763f8a0f949b1b1bebdfefaea18c3aaf8577dd34536e064f'),
    'pt_BR-faber-medium': ('Faber (homme)', 63, '75e913eb463db0b6ac7ddf68d3e4c9ac19ace36dc3b710a81039b448352b8ffc'),
}
_exe_ok: dict[str, bool] = {}


def _share() -> Path:
    if os.name == 'nt':
        return Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'PrivateBrowser'
    return Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share')


def _own_exe() -> Path:
    return _share() / 'private-browser-piper' / 'piper' / ('piper.exe' if os.name == 'nt' else 'piper')


def _players():
    if os.name == 'nt':
        return ['winsound']
    if macos.MAC:
        return ['/usr/bin/afplay']
    for cmd in (['paplay'], ['pw-play'], ['aplay', '-q']):
        if shutil.which(cmd[0]):
            return cmd
    return None


def _build():
    return _BUILDS.get(('win32' if os.name == 'nt' else sys.platform, platform.machine().lower()))


def _files() -> dict[str, Path]:
    """Voix présentes : nom -> fichier."""
    out: dict[str, Path] = {}
    for d in ('private-browser-piper/voix', 'piper', 'piper-voices'):
        for m in sorted((_share() / d).glob('*.onnx')):
            if Path(str(m) + '.json').is_file():
                out.setdefault(m.stem, m)
    return out


def installed(lang: str) -> list[str]:
    """Voix prêtes pour cette langue, les conseillées d'abord."""
    order = list(VOICES)
    return sorted((n for n in _files() if n.startswith(_short(lang) + '_')), key=lambda n: (order.index(n) if n in order else 99, n))


def offered(lang: str) -> list[str]:
    """Voix à télécharger pour cette langue."""
    have = installed(lang)
    ready = bool(engine()) or bool(_build())
    return [n for n in VOICES if n.startswith(_short(lang) + '_') and n not in have] if ready and _players() else []


def engine() -> str:
    """Programme Piper qui marche vraiment : celui du navigateur, sinon celui du système. Essayé une fois."""
    files = _files()
    if not files:
        return ''
    for exe in (str(_own_exe()) if _own_exe().is_file() else '', shutil.which('piper') or ''):
        if exe and exe not in _exe_ok:
            with tempfile.TemporaryDirectory() as t:
                _exe_ok[exe] = any(_piper(exe, str(m), 'a', os.path.join(t, 'a.wav'), 100) for m in list(files.values())[:3])
        if exe and _exe_ok[exe]:
            return exe
    return ''


def piper_voice(lang: str, prefer: str = '') -> str:
    """Fichier de la voix Piper pour cette langue ('' sinon)."""
    names = installed(lang)
    if not names or not _players() or not engine():
        return ''
    return str(_files()[prefer if prefer in names else names[0]])


def _piper(exe, model, text, out, rate):
    try:
        subprocess.run([exe, '-m', model, '-f', out, '--length_scale', f'{100 / rate:.2f}'], input=text.encode(),
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120, check=True, creationflags=_FLAGS)
        return out if os.path.getsize(out) > 44 else None
    except (OSError, subprocess.SubprocessError):
        return None


def _fetch(url: str, target: Path, sha: str, tell) -> None:
    h, done = hashlib.sha256(), 0
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'}), timeout=60) as r, open(target, 'wb') as f:
        total = int(r.headers.get('Content-Length') or 0)
        while block := r.read(1 << 18):
            h.update(block)
            f.write(block)
            done += len(block)
            if total:
                tell(int(100 * done / total))
    if sha and h.hexdigest() != sha:
        raise OSError('Le fichier reçu n’est pas celui attendu : rien n’a été installé.')


def install(name: str, tell) -> None:
    """Installe une voix, et Piper s'il manque ou ne marche pas. tell(pourcentage)."""
    _label, _size, sha = VOICES[name]
    lang, who, quality = name.split('-')
    base = _share() / 'private-browser-piper'
    (base / 'voix').mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        t = Path(tmp)
        if name not in _files():
            url = f'{_HF}{lang[:2]}/{lang}/{who}/{quality}/{name}.onnx'
            _fetch(url + '.json', t / 'v.json', '', lambda _p: None)
            conf = json.loads((t / 'v.json').read_text('utf-8'))
            # Piper refuse les fiches récentes où un son est écrit avec deux signes.
            conf['phoneme_id_map'] = {k: v for k, v in conf['phoneme_id_map'].items() if len(k) == 1}
            _fetch(url, t / 'v.onnx', sha, tell)
            (base / 'voix' / f'{name}.onnx.json').write_text(json.dumps(conf), 'utf-8')
            os.replace(t / 'v.onnx', base / 'voix' / f'{name}.onnx')
        if not engine():
            build = _build()
            if not build:
                raise OSError('Ces voix ne sont pas disponibles pour ce type d’ordinateur.')
            _fetch(_ENGINE + build[0], t / build[0], build[1], tell)
            if build[0].endswith('.zip'):
                with zipfile.ZipFile(t / build[0]) as z:
                    z.extractall(t / 'x')
            else:
                with tarfile.open(t / build[0]) as z:
                    z.extractall(t / 'x', filter='data') if hasattr(tarfile, 'data_filter') else z.extractall(t / 'x')
            shutil.rmtree(base / 'piper', ignore_errors=True)
            os.replace(t / 'x' / 'piper', base / 'piper')
            _exe_ok.clear()
    if not engine():
        raise OSError('Les belles voix ne démarrent pas sur cet ordinateur.')


def available() -> bool:
    if macos.MAC:
        return True
    return bool(shutil.which('espeak-ng') or shutil.which('espeak') or piper_voice('fr') or piper_voice('en'))


class Speaker:
    """Lit une liste de paragraphes. on_para(n) et on_end(fini) sont appelés depuis le fil de lecture."""

    def __init__(self):
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._proc = None
        atexit.register(self.stop)

    def stop(self):
        with self._lock:
            self._stop.set()
            p, self._proc = self._proc, None
        if p and p.poll() is None:
            p.terminate()

    def start(self, paras, start, lang, rate, on_para, on_end, voice=''):
        self.stop()
        stop = threading.Event()
        with self._lock:
            self._stop = stop
        threading.Thread(target=self._run, args=(list(paras), start, lang, rate, on_para, on_end, stop, voice), daemon=True).start()

    def _play(self, cmd, stop, text=None) -> bool:
        if cmd[0] == 'winsound':                # Windows : pas de programme de lecture à lancer
            import winsound
            with wave.open(cmd[1]) as w:
                end = time.time() + w.getnframes() / w.getframerate()
            winsound.PlaySound(cmd[1], winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            while time.time() < end and not stop.wait(0.05):
                pass
            winsound.PlaySound(None, 0)
            return not stop.is_set()
        with self._lock:
            if stop.is_set():
                return False
            p = self._proc = subprocess.Popen(cmd, stdin=subprocess.PIPE if text is not None else subprocess.DEVNULL,
                                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=_FLAGS)
        try:
            p.communicate(text.encode('utf-8') if text is not None else None)
        except OSError:
            pass
        return p.returncode == 0 and not stop.is_set()

    def _run(self, paras, start, lang, rate, on_para, on_end, stop, voice):
        done = False
        try:
            model, exe = piper_voice(lang, voice), engine()
            espeak = shutil.which('espeak-ng') or shutil.which('espeak')
            todo = [(n, p) for n in range(max(0, start), len(paras)) for p in pieces(clean(paras[n]))]
            with tempfile.TemporaryDirectory(prefix='pb-voix-', ignore_cleanup_errors=True) as tmp:
                ahead: dict[int, threading.Thread] = {}

                def prepare(i):
                    if model and i < len(todo) and i not in ahead:
                        t = ahead[i] = threading.Thread(target=_piper, daemon=True, args=(exe, model, todo[i][1], os.path.join(tmp, f'{i}.wav'), rate))
                        t.start()
                said = -1
                for i, (n, text) in enumerate(todo):
                    if stop.is_set():
                        return
                    if model:
                        prepare(i)
                        ahead[i].join()
                        prepare(i + 1)          # le suivant est préparé pendant la lecture
                    if stop.is_set():
                        return
                    if n != said:
                        said = n
                        on_para(n)
                    wav = os.path.join(tmp, f'{i}.wav')
                    if model and os.path.exists(wav):
                        ok = self._play(_players() + [wav], stop)
                        try:
                            os.unlink(wav)
                        except OSError:
                            pass
                    elif macos.MAC:
                        ok = self._play(macos.say_command(lang, rate), stop, text)
                    elif espeak:
                        ok = self._play([espeak, '-v', _short(lang), '-s', str(int(165 * rate / 100)), '--stdin'], stop, text)
                    else:
                        ok = False
                    if not ok:
                        return
                for t in ahead.values():
                    t.join()
            done = True
        finally:
            if not stop.is_set():
                on_end(done)
