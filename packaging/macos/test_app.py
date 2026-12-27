"""Contrôles sur l'application fabriquée : outils vidéo, https, mise à jour. python test_app.py APPLICATION IMAGE.dmg"""
import functools
import hashlib
import http.server
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from core import __version__, macos, updates  # noqa: E402

app, dmg = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
tools = app / 'Contents/Frameworks/bin'
t = Path(tempfile.mkdtemp())


def run(*a, **k):
    r = subprocess.run([str(x) for x in a], capture_output=True, text=True, timeout=k.pop('timeout', 120), **k)
    assert r.returncode == 0, (a, r.stdout[-1500:], r.stderr[-1500:])
    return r.stdout + r.stderr


# ffmpeg : licence, aucune bibliothèque extérieure au système
conf = run(tools / 'ffmpeg', '-version')
assert '--enable-gpl' not in conf and '--enable-nonfree' not in conf and 'libmp3lame' in conf, conf
assert 'Lesser General Public' in run(tools / 'ffmpeg', '-L')
for n in ('ffmpeg', 'ffprobe', 'qjs'):
    libs = [x.split()[0] for x in run('otool', '-L', tools / n).splitlines()[1:]]
    assert all(x.startswith(('/usr/lib/', '/System/')) for x in libs), (n, libs)
assert run(tools / 'qjs', '-e', 'print(6*7)').strip() == '42'
print('OK', conf.splitlines()[0], '| yt-dlp', run(app / 'Contents/MacOS/yt-dlp', '--version').strip())

# Vidéo locale, enregistrée en mp4 et en mp3 par l'application elle-même, sans l'environnement du Terminal
web = t / 'web'
web.mkdir()
run(tools / 'ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=size=320x180:rate=15', '-f', 'lavfi', '-i', 'sine=440', '-t', '4',
    '-c:v', 'mpeg4', '-c:a', 'aac', web / 'essai.mp4')
srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(web)))
threading.Thread(target=srv.serve_forever, daemon=True).start()
clean = {'HOME': os.environ['HOME'], 'PATH': '/usr/bin:/bin:/usr/sbin:/sbin', 'PRIVATE_BROWSER_HOME': str(t / 'home'), 'LANG': 'fr_FR.UTF-8'}
out = run(app / 'Contents/MacOS/PrivateBrowser', env={**clean, 'PB_MAC_CHECK': f'http://127.0.0.1:{srv.server_port}/essai.mp4'}, timeout=240)
print(out)
assert 'APPLICATION OK' in out

# YouTube refuse souvent les machines de GitHub : pour information seulement.
r = subprocess.run([str(app / 'Contents/MacOS/yt-dlp'), '--ignore-config', '--simulate', '--print', '%(title)s | %(format)s', 'https://www.youtube.com/watch?v=aircAruvnKk'],
                   env=clean, capture_output=True, text=True, timeout=120)
print('YouTube (information) :', (r.stdout.strip() or r.stderr.strip())[-600:])

# Mise à jour : une ancienne copie est remplacée après la fermeture, puis la nouvelle s'ouvre
apps = t / 'Applications avec espaces'
apps.mkdir()
old = apps / 'Private Browser.app'
run('ditto', app, old)
(old / 'Contents/ancienne').write_text('x')
shutil.copy(dmg, web / 'maj.dmg')
os.environ['PRIVATE_BROWSER_UPDATE_URL'] = 'http://127.0.0.1/'
sha = hashlib.sha256(dmg.read_bytes()).hexdigest()
got = updates.download(updates.UpdateFile(f'http://127.0.0.1:{srv.server_port}/maj.dmg', sha), t / 'recu' / 'maj.dmg')
for version, why in (('9.9.9', 'version attendue'),):
    try:
        macos.stage_update(got, version, old)
        raise SystemExit('mauvaise version acceptée')
    except updates.UpdateError as e:
        assert why in str(e), e
assert [p.name for p in apps.iterdir()] == ['Private Browser.app']
new = macos.stage_update(got, __version__, old)
browser = subprocess.Popen(['sleep', '4'])
threading.Thread(target=browser.wait, daemon=True).start()
job = macos.swap_after_exit(new, got, old, browser.pid)
time.sleep(1.5)
assert (old / 'Contents/ancienne').exists(), 'remplacée avant la fermeture'
assert job.wait(60) == 0
assert not (old / 'Contents/ancienne').exists() and not got.exists() and [p.name for p in apps.iterdir()] == ['Private Browser.app']
run('codesign', '--verify', '--deep', '--strict', old)
for _ in range(40):
    if subprocess.run(['pgrep', '-f', str(old / 'Contents/MacOS/PrivateBrowser')], capture_output=True).returncode == 0:
        break
    time.sleep(1)
else:
    raise SystemExit('la nouvelle version ne s’est pas ouverte')
time.sleep(5)
subprocess.run(['pkill', '-f', str(old / 'Contents/MacOS/PrivateBrowser')])
print('OK mise à jour remplacée et relancée')

# Échec de l'échange : l'ancienne application revient
job = macos.swap_after_exit(apps / 'absente.app', t / 'absent.dmg', old, 999999)
assert job.wait(60) == 2 and (old / 'Contents/MacOS/PrivateBrowser').exists()
time.sleep(4)
subprocess.run(['pkill', '-f', str(old / 'Contents/MacOS/PrivateBrowser')])
print('OK retour à l’ancienne version\nTESTS APPLICATION OK')
sys.stdout.flush()
os._exit(0)
