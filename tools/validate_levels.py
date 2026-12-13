#!/usr/bin/env python3
"""Validateur de niveaux Mini Tanks.

Usage :
    python3 tools/validate_levels.py data/games/levels/tank_levels.json
    python3 tools/validate_levels.py --json data/games/levels/tank_levels.json

Le fichier attendu est celui du générateur :
    { "legende": "...", "niveaux": [ {mode, id, scene, indice, grille, ...}, ... ] }

Aucune dépendance. Sortie lisible + code retour 1 si erreur bloquante.
"""
from __future__ import annotations

import json
import sys
from collections import deque

W, H = 21, 13

SOLID = set('#WU')                       # infranchissable par un char
TERRAIN = set('WMIGLPR')                  # eau, boue, glace, herbe, lave, pont, clôture rouge
HAZARDS = set('FZ')                       # émetteur de feu, tourelle neutre
SHOOT_THROUGH = set('WGIB*?+>=!~$x')      # le projectile passe au-dessus / à travers
DESTRUCTIBLE = set('BOX')                 # détruit par un tir (O = mine, explose au contact)
ENEMIES = set('123456789mgab')
BONUS = set('+*>=!~$?x')
MARKERS = set('@&HECN')
KEYS = set('KDSTY')

ALLOWED = SOLID | TERRAIN | HAZARDS | SHOOT_THROUGH | DESTRUCTIBLE | ENEMIES | BONUS | MARKERS | KEYS | set('./\\')

MODES = {'Campagne', 'Survie', 'Contre-la-montre', 'Défense de base', 'Duel', 'Puzzle'}


def load(path: str) -> dict:
    with open(path, encoding='utf-8') as f:
        return json.load(f)


class Issue:
    def __init__(self, level: str, severity: str, msg: str):
        self.level, self.severity, self.msg = level, severity, msg

    def __str__(self) -> str:
        return f"[{self.severity}] {self.level}: {self.msg}"


def check_grid(lvl: dict, out: list[Issue]) -> bool:
    lid = lvl.get('id', '?')
    grid = lvl.get('grille') or []
    if not grid:
        out.append(Issue(lid, 'ERREUR', 'grille vide'))
        return False
    ok = True
    if len(grid) != H:
        out.append(Issue(lid, 'ERREUR', f'{len(grid)} lignes au lieu de {H}'))
        ok = False
    for i, row in enumerate(grid):
        if len(row) != W:
            out.append(Issue(lid, 'ERREUR', f'ligne {i} : {len(row)} colonnes au lieu de {W}'))
            ok = False
        bad = sorted(set(row) - ALLOWED)
        if bad:
            out.append(Issue(lid, 'ERREUR', f'ligne {i} : caractères inconnus {bad}'))
            ok = False
        if row and (row[0] != '#' or row[-1] != '#'):
            out.append(Issue(lid, 'ERREUR', f'ligne {i} : bord non fermé'))
            ok = False
    if grid and (set(grid[0]) != {'#'} or set(grid[-1]) != {'#'}):
        out.append(Issue(lid, 'ERREUR', 'haut ou bas de grille non fermé'))
        ok = False
    return ok


def cells(grid: list[str], chars: set[str]) -> list[tuple[int, int]]:
    return [(x, y) for y, row in enumerate(grid) for x, c in enumerate(row) if c in chars]


def walkable(c: str, have_key: bool, b_solid: bool = False) -> bool:
    if c in '#WU':
        return False
    if c == 'D':
        return have_key
    if b_solid and c == 'B':
        return False
    return True


def reachable(grid: list[str], start: tuple[int, int], have_key: bool,
              b_solid: bool = False) -> set[tuple[int, int]]:
    if not start:
        return set()
    seen = {start}
    q = deque([start])
    while q:
        x, y = q.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if not (0 <= nx < W and 0 <= ny < H):
                continue
            if (nx, ny) in seen:
                continue
            c = grid[ny][nx]
            if not walkable(c, have_key, b_solid):
                continue
            seen.add((nx, ny))
            q.append((nx, ny))
    return seen


def line_of_sight_free(grid: list[str], a: tuple[int, int], b: tuple[int, int]) -> bool:
    """Vrai si un tir direct passe (pas de mur indestructible entre les deux)."""
    ax, ay = a
    bx, by = b
    if ax != bx and ay != by:
        return False
    if ax == bx:
        step = 1 if by > ay else -1
        rng = range(ay + step, by, step)
        return all(grid[y][ax] not in '#B' for y in rng)
    step = 1 if bx > ax else -1
    rng = range(ax + step, bx, step)
    return all(grid[ay][x] not in '#B' for x in rng)


def check_rules(lvl: dict, out: list[Issue]) -> None:
    lid = lvl.get('id', '?')
    mode = lvl.get('mode', '?')
    grid = lvl['grille']
    if mode not in MODES:
        out.append(Issue(lid, 'ERREUR', f'mode inconnu : {mode}'))

    starts = cells(grid, {'@'})
    starts2 = cells(grid, {'&'})
    if mode == 'Duel':
        if len(starts) != 1 or len(starts2) != 1:
            out.append(Issue(lid, 'ERREUR', 'un duel doit avoir exactement un @ et un &'))
    else:
        if len(starts) != 1:
            out.append(Issue(lid, 'ERREUR', f'{len(starts)} départ(s) @ au lieu de 1'))
        if starts2:
            out.append(Issue(lid, 'AVERT', 'symbole & dans un mode non-duel'))

    enemies = cells(grid, ENEMIES)
    if mode in {'Campagne', 'Puzzle'} and not enemies:
        out.append(Issue(lid, 'ERREUR', 'aucun ennemi'))
    if mode == 'Duel' and enemies:
        out.append(Issue(lid, 'AVERT', 'des ennemis dans une arène de duel'))

    if mode in {'Survie', 'Défense de base'} and not cells(grid, {'E'}):
        out.append(Issue(lid, 'ERREUR', 'aucun point d’apparition E'))
    if mode == 'Défense de base' and not cells(grid, {'H'}):
        out.append(Issue(lid, 'ERREUR', 'aucune base H'))
    if mode == 'Contre-la-montre':
        if not cells(grid, {'N'}):
            out.append(Issue(lid, 'ERREUR', 'aucune arrivée N'))
        if not cells(grid, {'C'}):
            out.append(Issue(lid, 'ERREUR', 'aucun point de passage C'))

    k = len(cells(grid, {'K'}))
    d = len(cells(grid, {'D'}))
    s_sw = len(cells(grid, {'S'}))
    if d and k not in (0, d) and not s_sw:
        out.append(Issue(lid, 'AVERT', f'{k} clé(s) pour {d} porte(s)'))
    t, y = len(cells(grid, {'T'})), len(cells(grid, {'Y'}))
    if t != y:
        out.append(Issue(lid, 'AVERT', f'téléporteurs non appariés : {t} T / {y} Y'))

    # Accessibilité
    if starts:
        free = reachable(grid, starts[0], have_key=False)
        with_key = reachable(grid, starts[0], have_key=True)
        strict = reachable(grid, starts[0], have_key=True, b_solid=True)
        for tgt in enemies + cells(grid, {'N', 'C', 'H'}):
            if tgt not in strict and tgt in with_key:
                out.append(Issue(lid, 'INFO', f'accès à {tgt} uniquement via un bloc destructible (brèche)'))
                break
        for ex, ey in enemies:
            if (ex, ey) in free:
                continue
            # à portée de tir depuis une case accessible ?
            shootable = any(line_of_sight_free(grid, (px, py), (ex, ey)) for (px, py) in free)
            if not shootable:
                # utile seulement si l'ennemi ne peut pas venir de lui-même
                out.append(Issue(lid, 'AVERT', f'ennemi ({ex},{ey}) ni accessible ni à portée de tir'))
        for nx, ny in cells(grid, {'N'}):
            if (nx, ny) not in with_key:
                out.append(Issue(lid, 'ERREUR', f'arrivée ({nx},{ny}) inatteignable'))
        for cx, cy in cells(grid, {'C'}):
            if (cx, cy) not in with_key:
                out.append(Issue(lid, 'ERREUR', f'point de passage ({cx},{cy}) inatteignable'))
        if d and not k and not s_sw:
            out.append(Issue(lid, 'AVERT', 'porte ni clé ni interrupteur : blocage possible'))

    # Mines collées au départ
    if starts:
        sx, sy = starts[0]
        for mx, my in cells(grid, {'O'}):
            if abs(mx - sx) + abs(my - sy) <= 1:
                out.append(Issue(lid, 'ERREUR', 'mine à côté du départ'))

    # Indice
    if not (lvl.get('indice') or '').strip():
        out.append(Issue(lid, 'AVERT', 'indice manquant'))


def check_pack(data: dict, out: list[Issue]) -> None:
    levels = data.get('niveaux') or []
    if not levels:
        out.append(Issue('pack', 'ERREUR', 'aucun niveau'))
        return
    ids = {}
    sigs = {}
    by_mode = {}
    for lvl in levels:
        lid = lvl.get('id', '?')
        by_mode[lvl.get('mode', '?')] = by_mode.get(lvl.get('mode', '?'), 0) + 1
        if lid in ids:
            out.append(Issue(lid, 'ERREUR', 'identifiant en double'))
        ids[lid] = True
        grid = lvl.get('grille') or []
        sig = '\n'.join(grid)
        if sig in sigs:
            out.append(Issue(lid, 'AVERT', f'grille identique à {sigs[sig]}'))
        else:
            sigs[sig] = lid
    print('\nNiveaux par mode :')
    for m, n in sorted(by_mode.items()):
        print(f'  {m:20s} {n}')


def main(argv: list[str]) -> int:
    args = [a for a in argv[1:] if not a.startswith('--')]
    if not args:
        print(__doc__)
        return 2
    path = args[0]
    data = load(path)
    out: list[Issue] = []
    check_pack(data, out)
    for lvl in data.get('niveaux', []):
        if not check_grid(lvl, out):
            continue
        check_rules(lvl, out)

    errors = [i for i in out if i.severity == 'ERREUR']
    warns = [i for i in out if i.severity == 'AVERT']
    for i in out:
        print(i)
    print(f'\n{len(errors)} erreur(s), {len(warns)} avertissement(s), {len(data.get("niveaux", []))} niveau(x).')
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
