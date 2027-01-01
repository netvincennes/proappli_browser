# SPDX-License-Identifier: GPL-3.0-or-later
"""Langues ajoutées par un fichier data/lang/<code>.json."""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tools'))
import langues  # noqa: E402
from core import i18n  # noqa: E402


class Langues(unittest.TestCase):
    def setUp(self):
        self.dir, self.tmp = i18n.LANG_DIR, tempfile.TemporaryDirectory()
        i18n.LANG_DIR = Path(self.tmp.name)
        (i18n.LANG_DIR / 'es.json').write_text(json.dumps({
            '_name': 'Español', 'Accueil': 'Inicio', '{0} image(s) trouvée(s), page {1}.': 'Página {1}: {0} imagen(es).', 'Envoi de « {0} »…': 'Enviando «{0}»…'}), encoding='utf-8')

    def tearDown(self):
        i18n.LANG_DIR = self.dir
        i18n.use('fr')
        self.tmp.cleanup()

    def test_ajout(self):
        self.assertEqual(i18n.languages(), {'fr': 'Français', 'en': 'English', 'es': 'Español'})
        self.assertEqual(i18n.use('es'), 'en')
        self.assertEqual(i18n.normalize_lang('es_ES'), 'en')
        self.assertEqual(i18n.t('en', 'nav.home'), 'Inicio')
        self.assertEqual(i18n.pick('en', '12 image(s) trouvée(s), page 3.', 'x'), 'Página 3: 12 imagen(es).')
        self.assertEqual(i18n.pick('en', 'Envoi de « a {1} $ »…', 'x'), 'Enviando «a {1} $»…')
        self.assertEqual(i18n.pick('en', 'Phrase inconnue', 'Unknown'), 'Unknown')
        self.assertEqual(i18n.pick('fr', 'Accueil', 'Home'), 'Accueil')

    def test_francais_et_anglais(self):
        for code, mot in (('en', 'Home'), ('fr', 'Accueil')):
            self.assertEqual(i18n.pick(i18n.use(code), 'Accueil', 'Home'), mot)
        self.assertEqual(i18n.normalize_lang('zz'), 'fr')

    def test_fichiers_livres(self):
        """Chaque langue livrée est complète et garde ses {0}."""
        want = langues.phrases()
        self.assertGreater(len(want), 1500)
        for p in self.dir.glob('*.json'):
            have = json.loads(p.read_text(encoding='utf-8'))
            self.assertTrue(have.get('_name'), p.name)
            for k in want:
                self.assertEqual(set(re.findall(r'\{\d\}', k)), set(re.findall(r'\{\d\}', have.get(k, ''))), f'{p.name} : {k}')


if __name__ == '__main__':
    unittest.main()
