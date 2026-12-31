"""Ce qui est dit dans un fichier audio ou vidéo, écrit par cet ordinateur : rien n'est envoyé sur Internet.

Moteur sherpa-onnx (Apache 2.0) et modèle NeMo français, anglais, allemand, espagnol (conditions d'utilisation NVIDIA NGC), installés à la première demande."""
from __future__ import annotations

import atexit
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
from pathlib import Path

from core import engine, speech, videos, videotext

_FLAGS = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
LANGS = ('fr', 'en', 'de', 'es')
_URL = 'https://github.com/k2-fsa/sherpa-onnx/releases/download/'
# système : (archive, octets, SHA-256)
_BUILDS = {
    ('linux', 'x86_64'): ('linux-x64-shared-no-tts', 41877951, 'cfcec5d93bf52bd3d4653fe766a6cf6018ca2986563a4245617b9353c1eb1327'),
    ('win32', 'amd64'): ('win-x64-shared-MD-Release-no-tts', 27600878, '1499cb2ef70798fec2cd9061ef7d632b4cd437bb6505d253d19f8fa4156bba24'),
    ('darwin', 'arm64'): ('osx-arm64-shared-no-tts', 30081908, '3cc8adbcccd438e6246c830ad27dff1bae7606fe83353a0af513b4c920dda824'),
    ('darwin', 'x86_64'): ('osx-x64-shared-no-tts', 33829674, 'd91a4de138514c454adc7f5c684358e1a8d32b6478ea0ac53529b3ff0e72598c'),
}
_MODEL = ('sherpa-onnx-nemo-fast-conformer-ctc-en-de-es-fr-14288-int8', 102875642, 'ea7434ecff117272a70b8a60b70cfc2f04b9b07553aa0ecb91065b69c7b91ec5')
_VAD = ('silero_vad.onnx', 643854, '9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6')
# Longs morceaux : mesuré sur un livre audio, 98 % de mots justes et la ponctuation, contre 85 % avec les réglages d'origine.
_CUT = ('--silero-vad-min-silence-duration=2.5', '--silero-vad-max-speech-duration=30', '--silero-vad-min-speech-duration=0.1')
_NAME = 'sherpa-onnx-vad-with-offline-asr'
_live: set[subprocess.Popen] = set()


@atexit.register
def _quit() -> None:
    """Le navigateur se ferme : aucun calcul ne continue sans lui."""
    for p in list(_live):
        if p.poll() is None:
            p.terminate()


def _base() -> Path:
    return speech._share() / 'private-browser-transcription'


def _build():
    return _BUILDS.get(('win32' if os.name == 'nt' else sys.platform, platform.machine().lower()))


def supported() -> bool:
    return bool(_build())


def _program() -> Path:
    return _base() / 'moteur' / 'bin' / (_NAME + ('.exe' if os.name == 'nt' else ''))


def _parts() -> dict[str, tuple[bool, int]]:
    """Morceau -> (présent, octets à télécharger)."""
    m = _base() / 'modele'
    return {'moteur': (_program().is_file(), _build()[1] if _build() else 0),
            'modele': ((m / 'model.int8.onnx').is_file() and (m / 'tokens.txt').is_file(), _MODEL[1]),
            'voix': ((m / 'silero_vad.onnx').is_file(), _VAD[1])}


def missing() -> int:
    """Mo restant à télécharger ; 0 quand tout est prêt."""
    n = sum(size for ok, size in _parts().values() if not ok)
    return max(1, round(n / 1e6)) if n else 0


def _take(archive: Path, target: Path, wanted) -> None:
    """Sort de l'archive les fichiers voulus, puis met le dossier en place d'un coup. wanted(chemin) -> nom de destination ou ''."""
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        out = Path(tmp) / 'x'
        out.mkdir()
        with tarfile.open(archive) as t:
            for m in t:
                name = wanted(m.name) if m.isfile() else ''
                if name:
                    f = out / name
                    f.parent.mkdir(exist_ok=True)
                    with t.extractfile(m) as src, open(f, 'wb') as dst:
                        shutil.copyfileobj(src, dst)
                    if name.startswith('bin/'):
                        f.chmod(0o755)
        shutil.rmtree(target, ignore_errors=True)
        os.replace(out, target)


def _engine_file(path: str) -> str:
    p = path.removeprefix('./').split('/')
    if len(p) != 3:
        return ''
    if p[1] == 'bin' and (p[2].split('.')[0] == _NAME or p[2].endswith('.dll')):
        return 'bin/' + p[2]
    return 'lib/' + p[2] if p[1] == 'lib' and 'onnxruntime' in p[2] and os.name != 'nt' else ''


def _model_file(path: str) -> str:
    n = path.rsplit('/', 1)[-1]
    return n if n in ('model.int8.onnx', 'tokens.txt') and 'test_wavs' not in path else ''


def install(tell, stop=None) -> None:
    """Télécharge ce qui manque, vérifié et repris après une coupure. tell(pourcentage)."""
    if not supported():
        raise OSError('La transcription n’est pas disponible pour ce type d’ordinateur.')
    base, parts = _base(), _parts()
    total, done = sum(s for ok, s in parts.values() if not ok) or 1, 0
    (base / 'modele').mkdir(parents=True, exist_ok=True)
    name, size, sha = _build()
    jobs = (('moteur', f'v2.0.4/sherpa-onnx-v2.0.4-{name}.tar.bz2', size, sha), ('modele', f'asr-models/{_MODEL[0]}.tar.bz2', *_MODEL[1:]),
            ('voix', 'asr-models/' + _VAD[0], *_VAD[1:]))
    for part, url, size, sha in jobs:           # la voix en dernier : le modèle remplace tout le dossier
        if parts[part][0] and not (part == 'voix' and not parts['modele'][0]):
            continue
        file = base / ('modele/silero_vad.onnx' if part == 'voix' else part + '.tar.bz2')
        engine._download(_URL + url, file, sha, size, lambda n: tell(min(99, int(100 * (done + n) / total))), stop)
        if part != 'voix':
            _take(file, base / part, _engine_file if part == 'moteur' else _model_file)
            file.unlink()
        done += size
    if missing():
        raise OSError('L’installation n’est pas complète. Réessayez.')


def _length(ff: str, path: Path) -> float:
    r = subprocess.run([ff, '-nostdin', '-hide_banner', '-i', str(path)], stdin=subprocess.DEVNULL, capture_output=True, timeout=60, creationflags=_FLAGS)
    m = re.search(rb'Duration: (\d+):(\d\d):(\d\d)', r.stderr)
    return int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3]) if m else 0.0


def _watch(p: subprocess.Popen, stop: threading.Event) -> None:
    _live.add(p)
    while p.poll() is None:
        if stop.wait(0.3):
            p.terminate()
            break
    _live.discard(p)


def subtitles(path: Path) -> list[tuple[float, str]]:
    """Sous-titres posés à côté du fichier (même nom, .srt ou .vtt)."""
    for f in sorted(path.parent.iterdir()):
        if f.suffix.lower() in ('.srt', '.vtt') and (f.stem == path.stem or f.stem.startswith(path.stem + '.')) and f.stat().st_size < 8_000_000:
            rows = videotext.cues(f.read_text('utf-8', 'replace'))
            if rows:
                return rows
    return []


def parse(line: str) -> tuple[float, str] | None:
    m = re.match(r'\s*(\d+(?:\.\d+)?) -- \d+(?:\.\d+)?: ?(.*)', line)
    text = re.sub(r'(?<=\w) - (?=\w)', '-', re.sub(r'\s+([,.])', r'\1', re.sub(r'\s+', ' ', m[2]))).strip() if m else ''
    return (float(m[1]), text) if text else None


_LEAD = 1.0   # silence ajouté avant et après le son : sans lui, le premier mot est perdu quand on parle tout de suite


def run(path: Path, tell, stop: threading.Event) -> list[tuple[float, str]]:
    """(début en secondes, texte). tell(pourcentage) ; stop interrompt (InterruptedError)."""
    ff = videos.ffmpeg_path()
    if not ff:
        raise OSError('Il manque ffmpeg pour lire ce fichier (sudo apt install ffmpeg).')
    length, base = _length(ff, path), _base()
    with tempfile.TemporaryDirectory(prefix='pb-texte-', ignore_cleanup_errors=True) as tmp:
        if length and shutil.disk_usage(tmp).free < length * 32000 + 200_000_000:
            raise OSError('Il n’y a pas assez de place sur le disque pour lire ce fichier.')
        wav, rows = os.path.join(tmp, 'son.wav'), []
        p = subprocess.Popen([ff, '-nostdin', '-v', 'error', '-y', '-i', str(path), '-vn', '-af', f'adelay={_LEAD * 1000:.0f}:all=1,apad=pad_dur={_LEAD}', '-ac', '1', '-ar', '16000', '-c:a', 'pcm_s16le', wav],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=_FLAGS)
        _watch(p, stop)
        code = p.wait()
        if stop.is_set():
            raise InterruptedError
        if code or not os.path.isfile(wav) or os.path.getsize(wav) < 4000 + 64000 * _LEAD:
            raise OSError('Ce fichier n’a pas de son lisible.')
        length = os.path.getsize(wav) / 32000
        tell(0)
        m = base / 'modele'
        cmd = [str(_program()), '--print-args=false', f'--silero-vad-model={m / "silero_vad.onnx"}', *_CUT, f'--tokens={m / "tokens.txt"}',
               f'--nemo-ctc-model={m / "model.int8.onnx"}', f'--num-threads={max(1, min(4, (os.cpu_count() or 2) // 2))}', wav]
        with open(os.path.join(tmp, 'journal'), 'w+b') as log:
            p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=log, creationflags=_FLAGS)
            threading.Thread(target=_watch, args=(p, stop), daemon=True).start()
            for raw in p.stdout:
                row = parse(raw.decode('utf-8', 'replace'))
                if row:
                    row = (max(0.0, row[0] - _LEAD), row[1])
                    rows.append(row)
                    tell(min(99, int(100 * row[0] / length)))
            code = p.wait()
            if stop.is_set():
                raise InterruptedError
            if code:
                log.seek(0)
                print('transcription:', code, log.read()[-600:].decode('utf-8', 'replace'))
                raise OSError('Le moteur de transcription s’est arrêté. Rien n’a été enregistré.')
    return rows
