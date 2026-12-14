#!/usr/bin/env python3
"""Corrige les défauts bloquants du pack de niveaux (accessibilité), sans toucher au reste.

    python3 tools/fix_levels.py data/games/levels/tank_levels.json

Sortie : <nom>.fixed.json (l'original n'est jamais modifié).

Méthode : pour chaque niveau dont l'arrivée ou un point de passage est inaccessible,
on cherche le chemin qui traverse le moins de murs (0-1 BFS) et on ouvre ces murs
(uniquement des `#`). Chaque ouverture est listée.
"""
from __future__ import annotations

import json
import sys
from collections import deque
from pathlib import Path

W, H = 21, 13
BLOCK = set('#WUBD')


def find_goal(level: dict) -> list[tuple[int, int]]:
    return [(x, y) for y, row in enumerate(level['grille'])
            for x, c in enumerate(row) if c in 'NC']


def start_of(level: dict) -> tuple[int, int] | None:
    for y, row in enumerate(level['grille']):
        for x, c in enumerate(row):
            if c == '@':
                return x, y
    return None


def cheap_path(grid: list[str], start: tuple[int, int], goals: set[tuple[int, int]]):
    """0-1 BFS : entrer dans un mur coûte 1, une case libre coûte 0."""
    dist = {start: 0}
    prev: dict[tuple[int, int], tuple[int, int] | None] = {start: None}
    q = deque([start])
    best = None
    while q:
        cur = q.popleft()
        if cur in goals:
            best = cur
            break
        x, y = cur
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if not (0 <= nx < W and 0 <= ny < H):
                continue
            c = grid[ny][nx]
            if c in 'WU':          # eau / clôture bleue : on ne saurait pas les ouvrir
                continue
            if c == 'B':           # bloc destructible : le joueur peut le casser lui-même
                cost = 0
            elif c == '#':
                cost = 1
            else:
                cost = 0
            nd = dist[cur] + cost
            if (nx, ny) not in dist or nd < dist[(nx, ny)]:
                dist[(nx, ny)] = nd
                prev[(nx, ny)] = cur
                if cost:
                    q.append((nx, ny))
                else:
                    q.appendleft((nx, ny))
    if best is None:
        return None, None
    path = []
    cur = best
    while cur is not None:
        path.append(cur)
        cur = prev[cur]
    path.reverse()
    return path, dist[best]


def reachable_from(grid: list[str], start: tuple[int, int]) -> set[tuple[int, int]]:
    seen = {start}
    q = deque([start])
    while q:
        x, y = q.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < W and 0 <= ny < H and (nx, ny) not in seen and grid[ny][nx] not in BLOCK:
                seen.add((nx, ny))
                q.append((nx, ny))
    return seen


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    src = Path(argv[1])
    data = json.loads(src.read_text(encoding='utf-8'))
    total = 0
    for lvl in data['niveaux']:
        grid = lvl['grille']
        start = start_of(lvl)
        goals = set(find_goal(lvl))
        if not start or not goals:
            continue
        opened = []
        for _ in range(4):
            reach = reachable_from(grid, start)
            missing = [g for g in goals if g not in reach]
            if not missing:
                break
            path, cost = cheap_path(grid, start, {missing[0]})
            if path is None:
                print(f"{lvl['id']}: aucun chemin possible vers {missing[0]}")
                break
            cut = [(x, y) for (x, y) in path if grid[y][x] == '#']
            if not cut:
                print(f"{lvl['id']}: chemin trouvé sans mur, mais {missing[0]} reste hors d'atteinte")
                break
            for (x, y) in cut:
                line = grid[y]
                grid[y] = line[:x] + '.' + line[x + 1:]
                opened.append((x, y))
        if opened:
            total += len(opened)
            print(f"{lvl['id']}: ouverture(s) {opened}")
    out = src.with_suffix('.fixed.json')
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'{total} case(s) ouverte(s) — {out}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
