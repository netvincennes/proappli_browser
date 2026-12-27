"""Essai réel de l'IA intégrée sur ce système : téléchargement, démarrage, réponse, recherche par le sens, arrêt (1,4 Go).

    PROAPPLI_IA=dossier-d-essai python tools/test_engine.py"""
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding='utf-8')
if not os.environ.get('PROAPPLI_IA'):
    sys.exit('PROAPPLI_IA manque : le dossier de l’utilisateur ne sert pas aux essais.')
from core import engine as E  # noqa: E402

NAME = next(iter(E.MODELS))
E.install([E.MODELS[NAME], E.EMBED], lambda pc: print(pc, '%') if pc % 25 == 0 else None)
assert E.models() == [NAME] and E.has_embed()
start = time.time()
text = E.chat(NAME, [{'role': 'user', 'content': 'Capitale de la France ? Un seul mot.'}], predict=20)
print('réponse :', text, f'({time.time() - start:.0f} s)', E._seen)
assert 'Paris' in text
a, b, c = E.embed(['une voiture', 'une automobile', 'une tarte aux pommes'])
near = lambda x, y: sum(i * j for i, j in zip(x, y))  # noqa: E731
assert near(a, b) > near(a, c)
E.stop()
assert not list(E.root().glob('serveur-*.json')) and not list(E.root().glob('cle-*'))
print('ENGINE OK')
