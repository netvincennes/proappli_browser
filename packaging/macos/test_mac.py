"""Vérifications sur un vrai macOS (CI) : Trousseau, mots de passe, voix, barre de menus, ouverture de liens.

PRIVATE_BROWSER_HOME=/dossier/jetable python packaging/macos/test_mac.py
"""
import os
import secrets
import sys
import tempfile
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from core import macos, notebook, passwords, secret_box  # noqa: E402

assert macos.MAC and os.environ.get('PRIVATE_BROWSER_HOME'), 'Mac et dossier jetable obligatoires'
made = []


def key_id(profile):
    kind, kid = (profile / 'profile.key').read_text().split(':')[:2]
    assert kind == 'keyring', f'clé hors du Trousseau : {kind}'
    made.append(kid)
    return kid


try:
    with tempfile.TemporaryDirectory() as t:
        # Clé du profil (Nostr, mail)
        prof = Path(t) / 'a'
        sealed = secret_box.encrypt(prof, 'secret é', 'essai')
        kid = key_id(prof)
        assert len((prof / 'profile.key').read_text().strip().split(':')[2]) == 0
        secret_box._cache.clear()
        assert secret_box.decrypt(prof, sealed, 'essai') == 'secret é'
        assert not macos.keychain_add(kid, b'x' * 32), 'une clé existante a été remplacée'
        assert macos.keychain_get('absente-' + kid) is None
        print('OK Trousseau')

        # Mots de passe des sites : nouveau coffre, puis coffre de la première version d'essai
        s = passwords.PasswordStore(Path(t) / 'b')
        s.upsert('https://example.org', 'moi', 'mdp')
        s.save()
        key_id(Path(t) / 'b')
        assert (Path(t) / 'b/passwords.key').read_text().startswith('pbsec1:')
        old = Path(t) / 'c'
        old.mkdir()
        (old / 'passwords.key').write_bytes(secrets.token_bytes(32))
        os.environ['PB_NO_KEYRING'] = '1'
        protect, passwords.PasswordStore._protect = passwords.PasswordStore._protect, lambda *_: False
        s = passwords.PasswordStore(old)
        s.upsert('https://example.org', 'moi', 'ancien')
        s.save()
        assert len((old / 'passwords.key').read_bytes()) == 32
        passwords.PasswordStore._protect = protect
        del os.environ['PB_NO_KEYRING']
        assert passwords.PasswordStore(old).logins[0].password == 'ancien'
        key_id(old)
        assert (old / 'passwords.key').read_text().startswith('pbsec1:')
        secret_box._cache.clear()
        assert passwords.PasswordStore(old).logins[0].password == 'ancien'
        # Clé retirée du Trousseau : erreur, et le fichier n'est pas remplacé
        before = (old / 'passwords.key').read_bytes()
        assert macos.keychain_delete(made.pop())
        secret_box._cache.clear()
        for act in (lambda: passwords.PasswordStore(old), lambda: s._key(create=True)):
            try:
                act()
                raise AssertionError('clé absente acceptée')
            except secret_box.SecretError:
                pass
        assert (old / 'passwords.key').read_bytes() == before
        print('OK mots de passe')

        # Voix
        out = str(Path(t) / 'v.wav')
        print('voix fr :', macos.voices('fr'), '| en :', macos.voices('en'))
        notebook._say('Bonjour, ceci est un essai.', 'B', 'fr', out)
        with wave.open(out) as w:
            sec = w.getnframes() / w.getframerate()
        assert w.getsampwidth() == 2 and sec > 0.5, sec
        assert len(notebook._samples(out)[1]) > 1000
        print(f'OK voix ({sec:.1f} s)')
finally:
    for kid in made:
        macos.keychain_delete(kid)

print('navigateur par défaut :', macos.default_app('https'), '| PDF :', macos.default_app('com.adobe.pdf'))

from ui_qt import app as qt  # noqa: E402
qt.register_scheme()
app = qt.App(['test'])
win = qt.MainWindow()
menus = {a.text(): [x.text() for x in a.menu().actions()] for a in win.menuBar().actions()}
print('menus :', {k: len(v) for k, v in menus.items()})
from core.i18n import L  # noqa: E402
assert list(menus)[:3] == [L('Fichier'), L('Édition'), L('Affichage')] and list(menus)[-1] == L('Aide') and len(menus) == 9, list(menus)
assert not any('Ctrl+Maj' in x or 'Ctrl+Shift' in x or 'VigiRing' in x for v in menus.values() for x in v)
print('OK barre de menus')

from PySide6.QtCore import QUrl  # noqa: E402
from PySide6.QtGui import QFileOpenEvent  # noqa: E402
app.sendEvent(app, QFileOpenEvent(QUrl('https://example.org/a?b=1&c=%C3%A9')))
app.sendEvent(app, QFileOpenEvent(QUrl('javascript:alert(1)')))
assert app.waiting == ['https://example.org/a?b=1&c=%C3%A9'], app.waiting
print('OK liens')
win.dispose()
print('TESTS MAC OK')
sys.stdout.flush()
os._exit(0)
