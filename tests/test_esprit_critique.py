"""Esprit critique du Carnet IA : python -m unittest tests.test_esprit_critique"""
import unittest

from core import critique as C

TEXTE = 'Tous les experts sont d’accord : il faut signer avant ce soir, sinon il sera trop tard.'


class Critique(unittest.TestCase):
    def test_consignes(self):
        far, near = C.ask_rules(True, True), C.ask_rules(False, False)
        for name in ('Omission', 'Demi-vérité', 'Fausse urgence', 'À qui cela profite'):
            self.assertIn(name, far)
            self.assertIn(name, near)
        self.assertLess(len(near), len(far) - 1000)
        self.assertIn('L’autre point de vue', far)
        self.assertNotIn('L’autre point de vue', near)              # d'après le texte seul : rien d'extérieur
        self.assertIn('Ne donne pas de fait qui n’est pas dans le texte', near)

    def test_citations(self):
        self.assertEqual(C.unquoted('Urgence : « il faut signer avant ce soir » [1].', [TEXTE]), [])
        self.assertEqual(C.unquoted('« Il faut absolument signer ce matin même »', [TEXTE]), ['Il faut absolument signer ce matin même'])
        self.assertEqual(C.unquoted('« Où vérifier » et « Quels experts, et où l’ont-ils dit ? »', [TEXTE]), [])      # titre, question
        self.assertEqual(C.unquoted('"il faut signer avant ce soir" et "il faut signer avant demain matin"', [TEXTE]), ['il faut signer avant demain matin'])
        self.assertEqual(C.unquoted('“il faut signer avant ce soir”', ['autre', TEXTE]), [])


if __name__ == '__main__':
    unittest.main()
