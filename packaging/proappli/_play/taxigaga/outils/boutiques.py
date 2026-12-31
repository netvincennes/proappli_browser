#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fabrique ../boutiques.json (ou ../boutiques-vincennes.json) : enseignes, métro et arrêts de bus d'OpenStreetMap (© contributeurs OpenStreetMap, ODbL).

Usage : boutiques.py DOSSIER [paris|vincennes]   (boutiques.json, réponse Overpass « out center tags » ; la carte de la ville doit exister)
Chaque enseigne est posée sur le mur le plus proche : [x, y, direction du mur en degrés, largeur, sorte, nom], en décimètres."""
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
CITY = sys.argv[2] if len(sys.argv) > 2 else 'paris'
LAT, LON = {'paris': (48.8620, 2.3212), 'vincennes': (48.8440, 2.4360)}[CITY]
KX, KY, TILE = 111320 * math.cos(math.radians(LAT)), 111195, 250
paris = json.loads((HERE / f'{CITY}.json').read_text('utf-8'))
KINDS = ['autre', 'boulangerie', 'cafe', 'restaurant', 'pharmacie', 'mode', 'fleurs', 'livres', 'epicerie', 'coiffeur', 'banque', 'hotel', 'spectacle', 'bijoux']
SORT = {'bakery': 1, 'pastry': 1, 'chocolate': 1, 'confectionery': 1, 'cafe': 2, 'bar': 2, 'pub': 2, 'tobacco': 2, 'restaurant': 3, 'fast_food': 3, 'ice_cream': 3, 'pharmacy': 4, 'chemist': 4, 'clothes': 5, 'shoes': 5, 'fashion_accessories': 5,
        'bag': 5, 'boutique': 5, 'florist': 6, 'books': 7, 'stationery': 7, 'newsagent': 7, 'convenience': 8, 'supermarket': 8, 'greengrocer': 8, 'butcher': 8, 'cheese': 8, 'wine': 8, 'alcohol': 8, 'deli': 8, 'seafood': 8,
        'hairdresser': 9, 'beauty': 9, 'perfumery': 9, 'cosmetics': 9, 'bank': 10, 'hotel': 11, 'cinema': 12, 'theatre': 12, 'jewelry': 13, 'watches': 13}
grid = defaultdict(list)
for rows in paris['blocks'].values():
    for _h, _seed, ring, *_holes in rows:
        pts, x, y = [], 0, 0
        for i in range(0, len(ring), 2):
            x += ring[i]
            y += ring[i + 1]
            pts.append((x / 10, y / 10))
        area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1]))
        if area < 0:
            pts.reverse()
        for a, b in zip(pts, pts[1:] + pts[:1]):
            d = math.dist(a, b)
            if d >= 3.2:
                for c in {(int((a[0] + (b[0] - a[0]) * k / 4) // 30), int((a[1] + (b[1] - a[1]) * k / 4) // 30)) for k in range(5)}:
                    grid[c].append((a, b, d))
roads = defaultdict(list)
nodes = paris['nodes']
for _a, _b, w, _one, _name, line in paris['edges']:
    x = y = 0
    pts = []
    for i in range(0, len(line), 2):
        x += line[i]
        y += line[i + 1]
        pts.append((x / 10, y / 10))
    for a, b in zip(pts, pts[1:]):
        for k in range(int(math.dist(a, b) // 15) + 2):
            t = min(1, k * 15 / (math.dist(a, b) or 1))
            p = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            roads[int(p[0] // 30), int(p[1] // 30)].append((p, w / 20))


def road(x, y):
    c = (int(x // 30), int(y // 30))
    return min((math.dist(p, (x, y)) - w for i in (-1, 0, 1) for j in (-1, 0, 1) for p, w in roads.get((c[0] + i, c[1] + j), ())), default=99)


out, used, count, metro, bus, stations = defaultdict(list), defaultdict(list), Counter(), [], [], []
NAMES = {'Espace Informatique': 'Espace Informatique de Vincennes'}
rows = json.loads((Path(sys.argv[1]) / 'boutiques.json').read_text('utf-8'))['elements']
rows.sort(key=lambda e: e.get('tags', {}).get('name') not in NAMES)      # la boutique de la maison choisit son mur en premier
for e in rows:
    t, c = e.get('tags', {}), e.get('center', e)
    if 'lat' not in c:
        continue
    x, y = (c['lon'] - LON) * KX, (LAT - c['lat']) * KY
    if t.get('railway') == 'station':
        stations.append((x, y, t.get('name', '')))
    elif t.get('railway') == 'subway_entrance':
        metro.append([x, y])
    elif t.get('highway') == 'bus_stop':
        bus.append([round(x * 10), round(y * 10)])
    elif t.get('historic') and not t.get('shop') or t.get('tourism') not in (None, 'hotel'):
        continue
    elif t.get('name') and t.get('shop') not in ('vacant', 'no'):
        kind = next((SORT[v] for v in (t.get('shop'), t.get('amenity'), t.get('tourism')) if v in SORT), 0)
        best = None
        cx, cy = int(x // 30), int(y // 30)
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                for a, b, d in grid.get((cx + i, cy + j), ()):
                    s = max(1.6, min(d - 1.6, ((x - a[0]) * (b[0] - a[0]) + (y - a[1]) * (b[1] - a[1])) / d))
                    px, py = a[0] + (b[0] - a[0]) * s / d, a[1] + (b[1] - a[1]) * s / d
                    nx, ny = (b[1] - a[1]) / d, -(b[0] - a[0]) / d
                    front = road(px + nx * 3, py + ny * 3)
                    cost = math.dist((px, py), (x, y)) + max(0, front) * 1.5
                    if front < 14 and (best is None or cost < best[0]):
                        best = (cost, a, b, d, s)
        if not best or best[0] > 40:
            continue
        _c, a, b, d, s = best
        taken = used[a, b]
        width = min(6.4, d - .4)
        spots = sorted((k * .5 + width / 2 + .2 for k in range(int((d - width) / .5) + 1)), key=lambda v: abs(v - s))
        spot = next((v for v in spots if all(abs(v - o) >= (width + w) / 2 + .15 for o, w in taken)), None)
        if spot is None and width > 3.4:
            width = 3.4
            spot = next((v for v in (k * .5 + 1.9 for k in range(int(max(0, d - 3.8) / .5) + 1)) if all(abs(v - o) >= (width + w) / 2 + .15 for o, w in taken)), None)
        if spot is None:
            continue
        taken.append((spot, width))
        px, py = a[0] + (b[0] - a[0]) * spot / d, a[1] + (b[1] - a[1]) * spot / d
        out[f'{math.floor(px / TILE)},{math.floor(py / TILE)}'].append([round(px * 10), round(py * 10), round(math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))), round(width * 10), kind, NAMES.get(t['name'], ' '.join(t['name'].split())[:30])])
        count[KINDS[kind]] += 1
rows = []
for x, y in metro:
    name = min(stations, key=lambda s: math.dist(s[:2], (x, y)), default=(0, 0, ''))
    if not any(math.dist((x, y), (a / 10, b / 10)) < 18 for a, b, _n in rows):
        rows.append([round(x * 10), round(y * 10), name[2] if math.dist(name[:2], (x, y)) < 260 else ''])
data = {'source': '© contributeurs OpenStreetMap, ODbL 1.0', 'sortes': KINDS, 'shops': dict(out), 'metro': rows, 'bus': bus}
OUT = HERE / ('boutiques.json' if CITY == 'paris' else f'boutiques-{CITY}.json')
OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')), 'utf-8')
print(sum(count.values()), 'enseignes', dict(count), len(rows), 'bouches de métro', len(bus), 'arrêts de bus', OUT.stat().st_size // 1000, 'Ko')
