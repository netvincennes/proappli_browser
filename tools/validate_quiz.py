#!/usr/bin/env python3
"""Valide les packs de quiz .table.md (format ProAppli Tabler/Writer/Presenter).

    python3 tools/validate_quiz.py data/quiz/*.table.md
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

REQUIRED = ['id', 'type', 'question', 'options', 'correcte', 'explication']
BILINGUAL = ['question_en', 'options_en', 'correcte_en', 'explication_en']


def split_row(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip('|').split('|')]


def split_options(cell: str) -> list[str]:
    # virgules échappées avec \,
    out, cur, i = [], '', 0
    while i < len(cell):
        ch = cell[i]
        if ch == '\\' and i + 1 < len(cell) and cell[i + 1] == ',':
            cur += ','
            i += 2
            continue
        if ch == ',':
            out.append(cur.strip())
            cur = ''
        else:
            cur += ch
        i += 1
    out.append(cur.strip())
    return [o for o in out if o]


def parse(path: Path) -> tuple[dict, list[dict]]:
    text = path.read_text(encoding='utf-8')
    meta = {}
    body = text
    m = re.match(r'^---\s*\n(.*?)\n---\s*\n', text, re.S)
    if m:
        for line in m.group(1).splitlines():
            if ':' in line:
                k, v = line.split(':', 1)
                meta[k.strip()] = v.strip()
        body = text[m.end():]
    rows = [ln for ln in body.splitlines() if ln.strip().startswith('|')]
    if len(rows) < 3:
        return meta, []
    header = split_row(rows[0])
    data = []
    for ln in rows[2:]:
        cells = split_row(ln)
        if not any(cells):
            continue
        row = {header[i]: (cells[i] if i < len(cells) else '') for i in range(len(header))}
        data.append(row)
    return meta, data


def main(argv: list[str]) -> int:
    files = [Path(a) for a in argv[1:]] or sorted(Path('data/quiz').glob('*.table.md'))
    errors = 0
    warns = 0
    for f in files:
        meta, rows = parse(f)
        errs: list[str] = []
        if meta.get('type') != 'quiz':
            errs.append("frontmatter 'type: quiz' manquant")
        if not meta.get('title'):
            errs.append('frontmatter title manquant')
        bilingual = 'en' in (meta.get('lang') or '')
        if not rows:
            errs.append('aucune ligne de question')
        ids = set()
        for n, r in enumerate(rows, 1):
            rid = r.get('id', '?')
            miss = [c for c in REQUIRED if not r.get(c)]
            if miss:
                errs.append(f'q{rid}: colonnes manquantes {miss}')
                continue
            if rid in ids:
                errs.append(f'q{rid}: id en double')
            ids.add(rid)
            if r['type'] != 'qcm_simple':
                errs.append(f"q{rid}: type inconnu {r['type']!r}")
            opts = split_options(r['options'])
            if not (2 <= len(opts) <= 6):
                errs.append(f"q{rid}: {len(opts)} options (attendu 2 à 6)")
            if r['correcte'] not in opts:
                errs.append(f"q{rid}: 'correcte' ({r['correcte']}) absent des options {opts}")
            if len(set(opts)) != len(opts):
                errs.append(f'q{rid}: options en double')
            if bilingual:
                miss2 = [c for c in BILINGUAL if not r.get(c)]
                if miss2:
                    errs.append(f'q{rid}: colonnes anglaises manquantes {miss2}')
                else:
                    opts_en = split_options(r['options_en'])
                    if r['correcte_en'] not in opts_en:
                        errs.append(f"q{rid}: 'correcte_en' absent des options_en")
                    if len(opts_en) != len(opts):
                        errs.append(f'q{rid}: nombres d options FR/EN differents')
            diff = r.get('difficulte', '')
            if diff and diff not in ('1', '2', '3'):
                errs.append(f'q{rid}: difficulte {diff} hors 1-3')
        for e in errs:
            print(f'[ERREUR] {f.name}: {e}')
        errors += len(errs)
        print(f'{f.name}: {len(rows)} questions, {len(errs)} erreur(s)')
    print(f'\nTotal: {errors} erreur(s) sur {len(files)} pack(s).')
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
