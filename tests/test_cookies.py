"""Cookies : python -m unittest tests.test_cookies"""
import unittest

from core.cookies import allowed, group


class Cookies(unittest.TestCase):
    def test_groupes(self):
        for h, g in (('www.google.fr', 'Google'), ('accounts.google.com', 'Google'), ('google.co.uk', 'Google'), ('google.evil.com', ''), ('google.com.evil.org', ''),
                     ('www.facebook.com', 'Meta'), ('notfacebook.com', ''), ('m.youtube.com', 'Google'), ('netvincennes.fr', ''), ('', '')):
            self.assertEqual(group(h), g, h)

    def test_isolement(self):
        self.assertFalse(allowed('lemonde.fr', 'www.facebook.com', True, 'standard'))
        self.assertFalse(allowed('lemonde.fr', 'www.google.com', True, 'standard'))
        self.assertFalse(allowed('www.facebook.com', 'www.google.com', True, 'standard'))
        self.assertTrue(allowed('www.youtube.com', 'accounts.google.com', True, 'standard'))
        self.assertTrue(allowed('www.facebook.com', 'www.facebook.com', False, 'strict'))
        self.assertTrue(allowed('lemonde.fr', 'lecteur.fr', True, 'standard'))
        self.assertFalse(allowed('lemonde.fr', 'lecteur.fr', True, 'strict'))
        self.assertTrue(allowed('lemonde.fr', 'www.facebook.com', True, 'off'))


if __name__ == '__main__':
    unittest.main()
