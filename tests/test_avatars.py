"""Même npub, même visage que DiceBear : tests/avatars_ref.json vient de @dicebear/core 11.2.1."""
import hashlib
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core import avatars  # noqa: E402

KEYS = ('d', 'fill', 'stroke', 'stroke-width', 'stroke-linejoin', 'stroke-linecap', 'opacity', 'stroke-opacity')
REF = os.environ.get('AVATARS_REF') or ROOT / 'tests' / 'avatars_ref.json'


class AvatarsTest(unittest.TestCase):
    def test_same_as_dicebear(self):
        for seed, expected in json.loads(Path(REF).read_text(encoding='utf-8')).items():
            p = avatars._Portrait(seed)
            lines = [p.color('background')] + ['|'.join(s.get(k, '') for k in KEYS) for s in p.shapes()]
            self.assertEqual(hashlib.sha256('\n'.join(lines).encode()).hexdigest(), expected, seed)

    def test_games_use_the_same_drawings(self):
        games = ROOT / 'packaging' / 'proappli' / '_play' / 'sdk' / 'office-portraits.json'
        self.assertEqual(games.read_bytes(), avatars.STYLE_FILE.read_bytes())

    def test_svg_is_well_formed(self):
        import xml.etree.ElementTree as ET
        self.assertGreater(len(ET.fromstring(avatars.render_avatar_svg('npub1essai'))), 10)


if __name__ == '__main__':
    unittest.main()
