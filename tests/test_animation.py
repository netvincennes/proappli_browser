"""Bouton ⬇ pendant un téléchargement : python -m unittest tests.test_animation"""
import unittest
from types import SimpleNamespace as N
from unittest import mock

try:
    from ui_linux import downloads_ui as D
except (ImportError, ValueError):       # pas de GTK sur cette machine
    D = None


@unittest.skipIf(D is None, 'GTK absent')
class Bouton(unittest.TestCase):
    def test_cercle(self):
        class B(D.DownloadsMixin):
            active, text = [], ''
            _downloads = lambda s: N(active=lambda: s.active)
            def _dl_button_update(s, a): s.text = s._dl_button_text(a)
        b = B()
        with mock.patch.object(D.GLib, 'timeout_add', return_value=7) as timer:
            b._dl_wait(1)
            seen = [b.text] + [b._dl_turn() and b.text for _ in range(4)]
            self.assertEqual(len(set(seen)), 4)
            self.assertEqual(seen[0], seen[4])
            b.active = [N(percent=42)]
            self.assertTrue(b._dl_turn())
            self.assertIn('42 %', b.text)
            self.assertEqual(timer.call_count, 1)       # un seul minuteur
            b.active = []
            b._dl_wait(-1)
            self.assertEqual(b.text, '⬇')
            self.assertFalse(b._dl_turn())
            b._dl_wait(1)
            self.assertEqual(timer.call_count, 2)       # repart au téléchargement suivant


if __name__ == '__main__':
    unittest.main()
