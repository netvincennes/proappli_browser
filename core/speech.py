"""Lecture vocale locale (aucun envoi sur Internet) : Piper si une voix est installée, sinon espeak-ng."""
from __future__ import annotations

import atexit
import os
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

_FLAGS = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def _short(lang: str) -> str:
    return (lang or 'fr').split('-')[0].split('_')[0].lower() or 'fr'


def _players():
    for cmd in (['paplay'], ['pw-play'], ['aplay', '-q']):
        if shutil.which(cmd[0]):
            return cmd
    return None


_piper_ok: dict[str, bool] = {}


def piper_voice(lang: str) -> str:
    """Voix Piper utilisable pour cette langue ('' sinon). Le programme est essayé une fois."""
    exe = shutil.which('piper')
    if not exe or not _players():
        return ''
    share = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share')
    for d in (share / 'piper', share / 'piper-voices'):
        for m in sorted(d.glob(_short(lang) + '_*.onnx')):
            if not Path(str(m) + '.json').is_file():
                continue
            if exe not in _piper_ok:
                with tempfile.TemporaryDirectory() as t:
                    out = os.path.join(t, 'a.wav')
                    _piper_ok[exe] = _piper(exe, str(m), 'a', out, 100) is not None
            return str(m) if _piper_ok[exe] else ''
    return ''


def _piper(exe, model, text, out, rate):
    try:
        subprocess.run([exe, '-m', model, '-f', out, '--length_scale', f'{100 / rate:.2f}'], input=text.encode(),
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120, check=True)
        return out if os.path.getsize(out) > 44 else None
    except (OSError, subprocess.SubprocessError):
        return None


def available() -> bool:
    return bool(shutil.which('espeak-ng') or shutil.which('espeak') or piper_voice('fr'))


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

    def start(self, paras, start, lang, rate, on_para, on_end):
        self.stop()
        stop = threading.Event()
        with self._lock:
            self._stop = stop
        threading.Thread(target=self._run, args=(list(paras), start, lang, rate, on_para, on_end, stop), daemon=True).start()

    def _play(self, cmd, stop, text=None) -> bool:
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

    def _run(self, paras, start, lang, rate, on_para, on_end, stop):
        done = False
        try:
            model = piper_voice(lang)
            espeak = shutil.which('espeak-ng') or shutil.which('espeak')
            with tempfile.TemporaryDirectory(prefix='pb-voix-') as tmp:
                ahead: dict[int, threading.Thread] = {}

                def prepare(n):
                    if model and n < len(paras) and n not in ahead:
                        t = ahead[n] = threading.Thread(target=_piper, daemon=True, args=(
                            shutil.which('piper'), model, paras[n].replace('\n', ' '), os.path.join(tmp, f'{n}.wav'), rate))
                        t.start()
                for n in range(max(0, start), len(paras)):
                    if stop.is_set():
                        return
                    if model:
                        prepare(n)
                        ahead[n].join()
                        prepare(n + 1)          # le suivant est préparé pendant la lecture
                    if stop.is_set():
                        return
                    on_para(n)
                    wav = os.path.join(tmp, f'{n}.wav')
                    if model and os.path.exists(wav):
                        ok = self._play(_players() + [wav], stop)
                        os.unlink(wav)
                    elif espeak:
                        ok = self._play([espeak, '-v', _short(lang), '-s', str(int(165 * rate / 100)), '--stdin'], stop, paras[n])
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
