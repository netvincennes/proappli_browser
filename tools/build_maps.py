#!/usr/bin/env python3
"""Prépare les cartes multijoueur à partir du pack de niveaux.

    python3 tools/build_maps.py

Sortie :
    packaging/proappli/_play/minitanks/maps/index.json   (liste légère)
    packaging/proappli/_play/minitanks/maps/<ID>.json    (une carte par niveau)

Le multijoueur charge la carte à la demande, ce qui garde la page légère même
avec les 158 niveaux.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACK = ROOT / 'data/games/levels/tank_levels.fixed.json'
OUT = ROOT / 'packaging/proappli/_play/minitanks/maps'

MODES = {
    'Duel': 'Duels (arènes symétriques)',
    'Survie': 'Survie (arènes)',
    'Campagne': 'Campagne (monde 1 à 3)',
    'Défense de base': 'Défense de base',
    'Puzzle': 'Puzzles (petites salles)',
    'Contre-la-montre': 'Contre-la-montre',
}


def main() -> int:
    data = json.loads(PACK.read_text(encoding='utf-8'))
    OUT.mkdir(parents=True, exist_ok=True)
    index = []
    for lvl in data['niveaux']:
        lid = lvl['id']
        entry = {
            'id': lid,
            'mode': lvl['mode'],
            'name': lvl.get('scene', ''),
            'monde': lvl.get('monde', 0),
        }
        index.append(entry)
        (OUT / f'{lid}.json').write_text(
            json.dumps({'id': lid, 'mode': lvl['mode'], 'name': entry['name'], 'grid': lvl['grille']},
                       ensure_ascii=False),
            encoding='utf-8')
    groups = []
    for mode, label in MODES.items():
        items = [e for e in index if e['mode'] == mode]
        if items:
            groups.append({'label': label, 'maps': items})
    (OUT / 'index.json').write_text(json.dumps({'groups': groups}, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f"{len(index)} cartes, {len(groups)} groupes — {OUT}")
    for e in index[:3]:
        print('  exemple :', e)
    return 0


if __name__ == '__main__':
    sys.exit(main())
