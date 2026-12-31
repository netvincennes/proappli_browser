#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fabrique ../paris.json ou ../vincennes.json depuis des extraits OpenStreetMap (© contributeurs OpenStreetMap, ODbL).

Usage : carte.py DOSSIER [paris|vincennes]   (routes.json, decor.json et bati.json, réponses Overpass « out geom » ; requêtes dans README.md)
Unité : le décimètre, x vers l'est, y vers le sud. Demande la bibliothèque shapely."""
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

from shapely import make_valid
from shapely.geometry import LineString, Polygon, box
from shapely.ops import polygonize, unary_union
from shapely.strtree import STRtree

CITY = sys.argv[2] if len(sys.argv) > 2 else 'paris'
TILE = 250.0
LAT, LON, S, W, N, E = {'paris': (48.8620, 2.3212, 48.8455, 2.2845, 48.8785, 2.3580), 'vincennes': (48.8440, 2.4360, 48.8290, 2.4130, 48.8545, 2.4570)}[CITY]
KX, KY = 111320 * math.cos(math.radians(LAT)), 111195
WIDTH = {'primary': 14, 'secondary': 12, 'tertiary': 10, 'residential': 7.5, 'unclassified': 8, 'living_street': 7}
src = Path(sys.argv[1])
load = lambda n: json.loads((src / f'{n}.json').read_text('utf-8'))['elements']  # noqa: E731
xy = lambda p: ((p['lon'] - LON) * KX, (LAT - p['lat']) * KY)  # noqa: E731
(x0, y0), (x1, y1) = xy({'lon': W, 'lat': N}), xy({'lon': E, 'lat': S})
zone = box(x0, y0, x1, y1)
q = lambda v: round(v * 10)  # noqa: E731


def num(v, default=0.0):
    try:
        return float(str(v).split(';')[0].replace('m', '').replace(',', '.'))
    except ValueError:
        return default


def polys(g):
    if g.is_empty:
        return []
    return [p for p in getattr(g, 'geoms', [g]) for p in (polys(p) if hasattr(p, 'geoms') else [p]) if p.geom_type == 'Polygon' and p.area > 4]


def area(e):
    if e['type'] == 'way':
        pts = [xy(p) for p in e['geometry']]
        return make_valid(Polygon(pts)) if len(pts) > 3 and pts[0] == pts[-1] else Polygon()
    rings = {'outer': [], 'inner': []}
    for m in e.get('members', []):
        if m.get('geometry') and m['type'] == 'way':
            rings['inner' if m['role'] == 'inner' else 'outer'].append(LineString([xy(p) for p in m['geometry'] if p]))
    out = unary_union(list(polygonize(unary_union(rings['outer']))))
    return out.difference(unary_union(list(polygonize(unary_union(rings['inner']))))) if rings['inner'] else out


def flat(ring):
    """Contour en décimètres, chaque point par rapport au précédent."""
    out, px, py = [], 0, 0
    for x, y in list(ring.coords)[:-1]:
        x, y = q(x), q(y)
        out += [x - px, y - py]
        px, py = x, y
    return out


shape = lambda p: [flat(p.exterior)] + [flat(r) for r in p.interiors if Polygon(r).area > 12]  # noqa: E731

# --- rues : graphe coupé aux carrefours, plus grande partie d'un seul tenant ---------------------
ways, seen = [], Counter()
for e in load('routes'):
    t = e['tags']
    if t.get('tunnel') not in (None, 'no') or num(t.get('layer')) < 0 or t.get('access') in ('private', 'no'):
        continue
    kind = t['highway'].replace('_link', '')
    one = t.get('oneway') in ('yes', '1', '-1') or t.get('junction') == 'roundabout'
    lanes = num(t.get('lanes'))
    w = max(6.5, lanes * 3.3 + 1) if lanes else WIDTH.get(kind, 9) * (0.75 if one and kind in ('primary', 'secondary') else 1)
    ids, pts = e['nodes'], [xy(p) for p in e['geometry']]
    if t.get('oneway') == '-1':
        ids, pts = ids[::-1], pts[::-1]
    ways.append((ids, pts, min(w, 24), int(one), t.get('name', '')))
    seen.update(ids)
    seen.update((ids[0], ids[-1]))
pos, edges, near = {}, [], defaultdict(set)
for ids, pts, w, one, name in ways:
    start = 0
    for i in range(1, len(ids)):
        if seen[ids[i]] > 1 or i == len(ids) - 1:
            a, b = ids[start], ids[i]
            if a != b:
                pos[a], pos[b] = pts[start], pts[i]
                edges.append((a, b, pts[start:i + 1], w, one, name))
                near[a].add(b)
                near[b].add(a)
            start = i
best, todo = set(), set(pos)
while todo:
    group, stack = set(), [todo.pop()]
    while stack:
        n = stack.pop()
        if n not in group:
            group.add(n)
            stack += near[n] - group
    todo -= group
    best = max(best, group, key=len)
edges = [e for e in edges if e[0] in best]
index = {n: i for i, n in enumerate(sorted(best))}
road = unary_union([LineString(e[2]).buffer(e[3] / 2, quad_segs=3) for e in edges])
road = road.buffer(1.5, quad_segs=2).buffer(-1.5, quad_segs=2).simplify(0.25)

# --- eau, ponts, jardins, places -----------------------------------------------------------------
water, green, square, ramparts = [], [], [], []
for e in load('decor'):
    t = e.get('tags', {})
    if e['type'] == 'node':
        continue
    if t.get('barrier') == 'city_wall':
        ramparts.append(LineString([xy(p) for p in e['geometry']]))
    if not any(k in t for k in ('natural', 'leisure', 'landuse', 'highway')):
        continue
    g = area(e)
    if not g.is_empty:
        (water if t.get('natural') == 'water' else square if t.get('highway') == 'pedestrian' else green).append(g)
water = unary_union(water).intersection(zone.buffer(300)).simplify(0.8)
river = unary_union([p for p in polys(water) if p.area > 20000])
deck = road.buffer(3, quad_segs=2).intersection(river.buffer(2)).simplify(0.4)
green = unary_union(green).intersection(zone).difference(road.buffer(1.5)).difference(water).simplify(0.6)
square = unary_union(square).intersection(zone).difference(road).simplify(0.6)
bank = river.difference(deck).boundary.intersection(zone).simplify(0.6)
ramparts = unary_union(ramparts).difference(road.buffer(3)).simplify(0.4) if ramparts else LineString()
rails = [[q(v) for c in l.coords for v in c] for l in getattr(bank, 'geoms', [bank]) if l.length > 3]

# --- bâtiments : jamais sur la chaussée ----------------------------------------------------------
SKIP = {'Tour Eiffel', 'Arc de Triomphe', 'Arc de triomphe de l’Étoile', "Arc de triomphe de l'Étoile", 'Pyramide du Louvre', 'Donjon', 'Chemin de ronde'}
clear = road.buffer(1.2, quad_segs=1)
cut = polys(clear.intersection(zone)) or [clear]
pieces = [g for x in range(int(x0 // 100), int(x1 // 100) + 1) for y in range(int(y0 // 100), int(y1 // 100) + 1)
          if not (g := clear.intersection(box(x * 100, y * 100, x * 100 + 100, y * 100 + 100))).is_empty]
tree = STRtree(pieces)
blocks = defaultdict(list)
total = 0
for e in load('bati'):
    t = e['tags']
    if t.get('name') in SKIP or t.get('building') in ('roof', 'bridge') or num(t.get('layer')) < 0:
        continue
    g = area(e).intersection(zone)
    hits = [pieces[i] for i in tree.query(g)] if not g.is_empty else []
    if hits:
        g = g.difference(unary_union(hits))
    lv = num(t.get('building:levels'))
    h = num(t.get('height')) or (lv * 3.2 + 2.5 if lv else 15 + e['id'] % 8)
    for p in polys(g.simplify(0.7)):
        if p.area < 28:
            continue
        c = p.centroid
        blocks[f'{int(c.x // TILE)},{int(c.y // TILE)}'].append([q(max(4, min(h, 210))), e['id'] % 97 + (1000 if t.get('building') == 'castle' or 'Sainte-Chapelle' in t.get('name', '') else 0), *shape(p)])
        total += 1


def tiles(g):
    out = {}
    for x in range(int(x0 // TILE) - 1, int(x1 // TILE) + 2):
        for y in range(int(y0 // TILE) - 1, int(y1 // TILE) + 2):
            part = polys(g.intersection(box(x * TILE, y * TILE, (x + 1) * TILE, (y + 1) * TILE)))
            if part:
                out[f'{x},{y}'] = [shape(p) for p in part]
    return out


PLACES = [('Tour Eiffel', 48.8570, 2.2952), ('Arc de Triomphe', 48.8738, 2.2965), ('Musée du Louvre', 48.8612, 2.3335), ('Notre-Dame', 48.8533, 2.3478), ('Opéra Garnier', 48.8712, 2.3318),
          ('Les Invalides', 48.8585, 2.3130), ('Place de la Concorde', 48.8656, 2.3212), ('Musée d’Orsay', 48.8602, 2.3258), ('Grand Palais', 48.8665, 2.3130), ('Trocadéro', 48.8628, 2.2872),
          ('La Madeleine', 48.8695, 2.3243), ('Gare Saint-Lazare', 48.8755, 2.3255), ('Châtelet', 48.8577, 2.3473), ('Centre Pompidou', 48.8606, 2.3531), ('Panthéon', 48.8463, 2.3448),
          ('La Sorbonne', 48.8487, 2.3425), ('Place Vendôme', 48.8675, 2.3294), ('Hôtel de Ville', 48.8567, 2.3515), ('Saint-Germain-des-Prés', 48.8538, 2.3335), ('Les Halles', 48.8624, 2.3465),
          ('Palais-Royal', 48.8630, 2.3362), ('Grands Boulevards', 48.8715, 2.3431), ('École Militaire', 48.8547, 2.3060), ('Champs-Élysées', 48.8698, 2.3075), ('Pont Neuf', 48.8570, 2.3415),
          ('Saint-Sulpice', 48.8510, 2.3335), ('Sénat', 48.8489, 2.3370), ('Folies Bergère', 48.8742, 2.3450)]
if CITY == 'vincennes':
    PLACES = [('Espace Informatique de Vincennes', 48.84771, 2.43575), ('Château de Vincennes', 48.8447, 2.4364), ('Mairie de Vincennes', 48.8476, 2.4398), ('Mairie de Saint-Mandé', 48.8432, 2.4191), ('Parc zoologique', 48.8330, 2.4160)]
    WANT = {'Vincennes': 'Gare de Vincennes (RER)', 'Bérault': 'Métro Bérault', 'Saint-Mandé': 'Métro Saint-Mandé', 'Porte de Vincennes': 'Porte de Vincennes', 'Lac des Minimes': 'Lac des Minimes', 'Lac de Saint-Mandé': 'Lac de Saint-Mandé', 'Parc floral de Paris': 'Parc floral', 'Parc Floral de Paris': 'Parc floral', 'Fort Neuf de Vincennes': 'Fort Neuf'}
    for e in load('boutiques') + load('decor') + load('bati'):
        t = e.get('tags', {})
        n = WANT.get(t.get('name'))
        if n and n not in [p[0] for p in PLACES] and not ('railway' not in t and n.startswith(('Gare', 'Métro', 'Porte'))):
            c = e.get('center') or (e if 'lat' in e else None)
            if not c:
                g = e.get('geometry') or [p for m in e['members'] for p in m.get('geometry', []) if p]
                c = {'lat': sum(p['lat'] for p in g) / len(g), 'lon': sum(p['lon'] for p in g) / len(g)}
            if S < c['lat'] < N and W < c['lon'] < E:
                PLACES.append((n, c['lat'], c['lon']))
names = sorted({e[5] for e in edges if e[5]})
at = {n: i for i, n in enumerate(names)}


def line(pts):
    s = LineString(pts).simplify(0.3)
    out, px, py = [], 0, 0
    for x, y in s.coords:
        x, y = q(x), q(y)
        out += [x - px, y - py]
        px, py = x, y
    return out


data = {'source': '© contributeurs OpenStreetMap, ODbL 1.0', 'city': CITY, 'origin': [LAT, LON], 'tile': TILE, 'box': [q(v) for v in (x0, y0, x1, y1)], 'names': names,
        'nodes': [q(v) for n in sorted(best) for v in pos[n]],
        'edges': [[index[a], index[b], q(w), one, at.get(name, -1), line(pts)] for a, b, pts, w, one, name in edges],
        'road': tiles(road), 'water': tiles(water), 'deck': tiles(deck), 'green': tiles(green), 'square': tiles(square), 'rails': rails, 'ramparts': [[q(v) for c in g.coords for v in c] for g in getattr(ramparts, 'geoms', [ramparts]) if g.length > 3], 'blocks': dict(blocks),
        'places': [[n, *(q(v) for v in xy({'lat': a, 'lon': o}))] for n, a, o in PLACES]}
out = Path(__file__).resolve().parent.parent / f'{CITY}.json'
out.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')), 'utf-8')
print(f'{len(index)} carrefours, {len(edges)} tronçons, {total} bâtiments, {len(rails)} parapets, lieux {[p[0] for p in PLACES]}, {out.stat().st_size // 1000} Ko')
