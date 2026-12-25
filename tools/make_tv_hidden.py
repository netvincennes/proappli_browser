#!/usr/bin/env python3
"""Fabrique la liste des chaînes masquées par langue (core/iptv_hidden.py, et IptvHidden.kt avec --android DOSSIER).

Source : https://iptv-org.github.io/api/feeds.json. Une chaîne dont toutes les langues sont hors liste est masquée ;
langue inconnue : elle reste visible."""
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core.iptv import SHOWN  # noqa: E402

# Langues d'Europe (codes corrects et fautes fréquentes de la source), hébreu, langues des Philippines.
KEPT = set('''eng gle gla cym cor bre fra oci frp cos ita srd scn nap vec lld fur roh spa cat eus glg ast arg ext por mwl
 deu ger gsw bar ltz nds nld dut fry lim dan swe nor nob nno isl fao fin est lav lit sme pol ces cze slk hsb dsb slv svl hrv bos srp srb
 ser hbs cnr mkd mak bul ron rum mol hun ell gre sqi shq rus ukr urk bel rue mlt rom lat yid
 heb hib fil tgl tag ceb ilo hil war pam pag bik'''.split())

# Listes par thème, langue ou monde : les principales seulement. Un pays choisi montre toutes ses langues d'Europe.
MAIN = set('eng fra rus deu ger gsw spa ita por nld dut heb hib fil tgl tag ceb ilo hil war pam pag bik'.split())

data = json.load(open(sys.argv[sys.argv.index('--feeds') + 1])) if '--feeds' in sys.argv else json.load(
    urllib.request.urlopen('https://iptv-org.github.io/api/feeds.json', timeout=60))


def hidden(kept):
    by = {}
    for f in data:
        if f['channel'].rsplit('.', 1)[-1].upper() in SHOWN:
            by.setdefault(f['channel'], []).append((f['id'], not f['languages'] or bool(kept & set(f['languages']))))
    rows = []
    for cid, feeds in by.items():
        if not any(ok for _i, ok in feeds):
            rows.append(cid)                                            # toute la chaîne
        else:
            rows += [f'{cid}@{i}' for i, ok in feeds if not ok]         # une seule version de la chaîne
    return {r.lower() for r in rows}


def block(rows):
    lines, line = [], ''
    for r in sorted(rows):
        if len(line) + len(r) > 150:
            lines.append(line)
            line = ''
        line = (line + ' ' + r).strip()
    return '\n'.join(lines + [line])


far = hidden(KEPT)
minor = hidden(MAIN) - far
note = 'Chaînes masquées à cause de leur langue. Fabriqué par tools/make_tv_hidden.py de proappli_browser.'
q = "'''"
(ROOT / 'core/iptv_hidden.py').write_text(
    f'"""{note}"""\n# Partout.\nHIDDEN = frozenset({q}\n{block(far)}\n{q}.split())\n# En plus, dans les langues, les thèmes et « Monde ».\n'
    f'MINOR = frozenset({q}\n{block(minor)}\n{q}.split())\n', encoding='utf-8')
if '--android' in sys.argv:
    p = Path(sys.argv[sys.argv.index('--android') + 1]) / 'app/src/main/java/com/proappli/browser/data/IptvHidden.kt'
    q, end = '"""', """.split(' ', '\\n').filter { it.isNotEmpty() }.toSet()\n"""
    p.write_text(f'package com.proappli.browser.data\n\n/** {note} Partout. */\ninternal val IPTV_HIDDEN: Set<String> = {q}\n{block(far)}\n{q}{end}'
                 f'\n/** En plus, dans les langues, les thèmes et « Monde ». */\ninternal val IPTV_MINOR: Set<String> = {q}\n{block(minor)}\n{q}{end}', encoding='utf-8')
print(len(far), 'masquées partout,', len(minor), 'dans les thèmes')
