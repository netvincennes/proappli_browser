#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Langues de la version ordinateur (Linux, Windows, Mac).

  python3 tools/langues.py modele es Español   crée ou complète data/lang/es.json : clé = phrase française, valeur = phrase anglaise à traduire
  python3 tools/langues.py                      dit ce qui manque dans chaque fichier de langue

{0}, {1}… sont les valeurs mises dans la phrase : elles doivent rester dans la traduction. Même format que sur Android (assets/lang).
"""
import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LANG = ROOT / 'data' / 'lang'
CALLS = ('_tf', '_t', 'tr', 'tf', 'pick', 'i18n_pick')


def text(n):
    """Phrase d'un nœud, avec {0}, {1}… à la place des valeurs ; None si ce n'est pas un texte écrit dans le code."""
    parts = []

    def walk(x):
        if isinstance(x, ast.Constant) and isinstance(x.value, str):
            parts.append(x.value)
        elif isinstance(x, ast.JoinedStr):
            for v in x.values:
                parts.append(v.value if isinstance(v, ast.Constant) else None)
        elif isinstance(x, ast.BinOp) and isinstance(x.op, ast.Add):
            return walk(x.left) and walk(x.right)
        else:
            return False
        return True
    if not walk(n):
        return None
    out, i = '', 0
    for p in parts:
        if p is None:
            out, i = out + '{%d}' % i, i + 1
        else:
            out += p
    return out


def phrases():
    """{français: anglais} de tout le programme."""
    sys.path.insert(0, str(ROOT))
    from core import i18n
    out = {v['fr']: v['en'] for v in i18n.STRINGS.values() if v.get('fr') and v.get('en')}
    for d in ('core', 'ui_linux', 'ui_qt'):
        for f in sorted((ROOT / d).glob('*.py')):
            for n in ast.walk(ast.parse(f.read_text(encoding='utf-8'))):
                if isinstance(n, ast.Call) and getattr(n.func, 'attr', getattr(n.func, 'id', '')) in CALLS and len(n.args) >= 2:
                    fr, en = text(n.args[-2]), text(n.args[-1])
                    if fr and en and re.search(r'[^\W\d_]', re.sub(r'\{\d\}', '', fr)):
                        out.setdefault(fr, en)
    for f in ('en.json', 'fr.json'):                     # phrases de L() et des pages : en.json français -> anglais, fr.json anglais -> français
        for k, v in json.loads((LANG / f).read_text(encoding='utf-8')).items():
            if k != '_name':
                out.setdefault(k, v if f == 'en.json' else k)
    return out


def main(a):
    want = phrases()
    if a[:1] == ['modele'] and len(a) == 3 and re.fullmatch(r'[a-z]{2,3}', a[1]) and a[1] not in ('fr', 'en'):
        p = LANG / (a[1] + '.json')
        old = json.loads(p.read_text(encoding='utf-8')) if p.exists() else {}
        new = {'_name': a[2], **{k: old.get(k, v) for k, v in want.items()}}
        LANG.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(new, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        print(p, len(want), 'phrases')
        return 0
    print(len(want), 'phrases dans le programme')
    for p in sorted(LANG.glob('*.json')):
        if p.stem in ('fr', 'en'):
            continue
        have = json.loads(p.read_text(encoding='utf-8'))
        print(p.name, 'manquent :', [k for k in want if not have.get(k)])
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
