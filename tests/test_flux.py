"""Lecture des flux, même mal formés : python -m unittest tests.test_flux"""
import unittest
import xml.etree.ElementTree as ET
from unittest import mock

from core import newssearch, rss


def feed(title: str, link: str = 'https://x.fr/1', head: str = '') -> bytes:
    return f'{head}<rss><channel><item><title>{title}</title><link>{link}</link></item></channel></rss>'.encode()


class Flux(unittest.TestCase):
    def one(self, data: bytes) -> dict:
        rows, _ = newssearch.parse(data)
        self.assertEqual(len(rows), 1)
        return rows[0]

    def test_correct_inchange(self):
        self.assertEqual(self.one(feed('A &amp; B'))['title'], 'A & B')

    def test_mal_formes(self):
        r = self.one(feed('Foot & rugby < tennis &eacute;t&#233; &amp; mer', 'https://x.fr/1?a=1&b=2'))
        self.assertEqual((r['title'], r['url']), ('Foot & rugby < tennis été & mer', 'https://x.fr/1?a=1&b=2'))
        self.assertEqual(self.one(feed('Un\x0b & deux', head='\n<?xml version="1.0" encoding="utf-8"?>'))['title'], 'Un & deux')

    def test_cdata_intact(self):
        self.assertEqual(self.one(feed('<![CDATA[R&D &lt;3]]> & fin'))['title'], 'R&D <3 & fin')

    def test_texte_apres_la_fin(self):
        self.assertEqual(self.one(feed('Un') + b'\n<script>x && y</script> reste')['title'], 'Un')

    def test_encodage(self):
        data = feed('Été & mer', head='<?xml version="1.0" encoding="ISO-8859-1"?>').decode().encode('latin-1')
        self.assertEqual(self.one(data)['title'], 'Été & mer')

    def test_pas_un_flux(self):
        for data in (b'', b'<!DOCTYPE html><html><body><p>Erreur & co<br></body></html>'):
            self.assertRaises(ET.ParseError, rss.xml_root, data)

    def test_page_actualites(self):
        with mock.patch('urllib.request.urlopen') as get:
            get.return_value.__enter__.return_value.read.return_value = feed('A & B')
            self.assertEqual(rss.fetch_feed('https://x.fr/rss'), [{'title': 'A & B', 'url': 'https://x.fr/1'}])


if __name__ == '__main__':
    unittest.main()
