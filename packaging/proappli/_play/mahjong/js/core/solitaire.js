// Moteur du mahjong solitaire (logique pure, sans DOM).
// Règles : une tuile est libre si elle n'est recouverte par aucune tuile d'une
// couche supérieure et si elle n'est pas coincée entre deux voisins immédiats
// de sa couche (il suffit qu'un côté soit libre).

import { buildPairPool, pairsFromKinds, tilesMatch, matchGroup, KINDS } from './tiles.js';
import { makeRng, shuffle, randInt } from './rng.js';

const EPS = 1e-9;

/** Vrai si une tuile d'une couche supérieure recouvre cette tuile. */
export function isCovered(tile, tiles) {
  for (const o of tiles) {
    if (o.removed || o === tile || o.id === tile.id) continue;
    if (o.z > tile.z + EPS && Math.abs(o.x - tile.x) < 1 - EPS && Math.abs(o.y - tile.y) < 1 - EPS) {
      return true;
    }
  }
  return false;
}

/** Vrai si la tuile est libre (ni recouverte, ni coincée entre deux voisins). */
export function isFree(tile, tiles) {
  if (tile.removed) return false;
  let left = false;
  let right = false;
  for (const o of tiles) {
    if (o.removed || o === tile || o.id === tile.id) continue;
    if (o.z > tile.z + EPS && Math.abs(o.x - tile.x) < 1 - EPS && Math.abs(o.y - tile.y) < 1 - EPS) {
      return false;
    }
    if (Math.abs(o.z - tile.z) < EPS && Math.abs(o.y - tile.y) < 1 - EPS) {
      const dx = o.x - tile.x;
      if (dx < -EPS && dx >= -1 - EPS) left = true;
      if (dx > EPS && dx <= 1 + EPS) right = true;
    }
  }
  return !(left && right);
}

/**
 * Construit une distribution garantie soluble :
 * on retire deux positions libres à chaque étape et on leur attribue une paire.
 * L'ordre de retrait enregistré est une solution valide du plateau.
 * Retourne null si le plateau se retrouve coincé (moins de deux tuiles libres).
 */
export function generateAssignment(positions, pairs, rng) {
  const n = positions.length;
  if (n !== pairs.length * 2) throw new Error('Positions et paires incohérentes');
  const tiles = positions.map((p, i) => ({ id: i, kind: -1, x: p.x, y: p.y, z: p.z, removed: false }));
  const order = [];
  for (let step = 0; step < pairs.length; step++) {
    const free = [];
    for (const t of tiles) if (!t.removed && isFree(t, tiles)) free.push(t);
    if (free.length < 2) return null;
    const i = randInt(rng, free.length);
    let j = randInt(rng, free.length - 1);
    if (j >= i) j++;
    const a = free[i];
    const b = free[j];
    a.removed = true;
    b.removed = true;
    order.push([a.id, b.id]);
  }
  for (let step = 0; step < order.length; step++) {
    const pair = pairs[step];
    tiles[order[step][0]].kind = pair[0];
    tiles[order[step][1]].kind = pair[1];
  }
  return { tiles, solution: order };
}

/** Distribution soluble avec quelques tentatives, puis repli aléatoire. */
export function buildSolvableTiles(positions, pairs, rng, attempts = 40) {
  for (let i = 0; i < attempts; i++) {
    const res = generateAssignment(positions, pairs, rng);
    if (res) return res;
  }
  const flat = [];
  for (const p of pairs) { flat.push(p[0]); flat.push(p[1]); }
  const mixed = shuffle(flat, rng);
  const tiles = positions.map((p, i) => ({ id: i, kind: mixed[i], x: p.x, y: p.y, z: p.z, removed: false }));
  return { tiles, solution: null };
}

export class SolitaireEngine {
  /**
   * @param {object} layout  plateau (positions, pairs, ...)
   * @param {Array} tiles    tuiles initiales {id, kind, x, y, z, removed}
   * @param {object} opts    { rng, maxShuffles, solution }
   */
  constructor(layout, tiles, opts = {}) {
    this.layout = layout;
    this.tiles = tiles.map((t) => Object.assign({}, t, { removed: !!t.removed }));
    this.byId = new Map(this.tiles.map((t) => [t.id, t]));
    this.rng = opts.rng || makeRng();
    this.maxShuffles = opts.maxShuffles == null ? 3 : opts.maxShuffles;
    this.selected = null;
    this.undoStack = [];
    this.hintsUsed = 0;
    this.undosUsed = 0;
    this.shufflesUsed = 0;
    this.solution = opts.solution || null;
  }

  /** Nouvelle partie (donne garantie soluble). */
  static newGame(layout, opts = {}) {
    const rng = opts.rng || makeRng(opts.seed);
    const pairsNeeded = layout.pairs;
    const pool = shuffle(buildPairPool(), rng).slice(0, pairsNeeded);
    const built = buildSolvableTiles(layout.positions, pool, rng);
    const tiles = built.tiles.map((t) => Object.assign({}, t, { removed: false }));
    return new SolitaireEngine(layout, tiles, {
      rng,
      maxShuffles: opts.maxShuffles == null ? 3 : opts.maxShuffles,
      solution: built.solution,
    });
  }

  /** Partie avec une distribution fixée (tutoriel). */
  static fromFixed(layout, kindByKey, opts = {}) {
    const tiles = layout.positions.map((p, i) => {
      const key = `${p.x},${p.y},${p.z}`;
      if (!(key in kindByKey)) throw new Error('Type manquant pour ' + key);
      return { id: i, kind: kindByKey[key], x: p.x, y: p.y, z: p.z, removed: false };
    });
    return new SolitaireEngine(layout, tiles, opts);
  }

  getTile(id) {
    return this.byId.get(id) || null;
  }

  get remainingCount() {
    let n = 0;
    for (const t of this.tiles) if (!t.removed) n++;
    return n;
  }

  get remainingPairs() {
    return this.remainingCount / 2;
  }

  get shufflesLeft() {
    return Math.max(0, this.maxShuffles - this.shufflesUsed);
  }

  isFree(id) {
    const t = this.byId.get(id);
    return !!t && isFree(t, this.tiles);
  }

  freeTiles() {
    return this.tiles.filter((t) => isFree(t, this.tiles));
  }

  isWon() {
    return this.tiles.every((t) => t.removed);
  }

  /** Existe-t-il au moins une paire libre ? */
  hasMoves() {
    const counts = new Map();
    for (const t of this.freeTiles()) {
      const g = matchGroup(t.kind);
      const n = (counts.get(g) || 0) + 1;
      if (n >= 2) return true;
      counts.set(g, n);
    }
    return false;
  }

  isStuck() {
    return !this.isWon() && !this.hasMoves();
  }

  /** Cherche une paire libre (sans consommer d'indice). */
  findHint() {
    const free = this.freeTiles();
    const seen = new Map();
    for (const t of free) {
      const g = matchGroup(t.kind);
      if (seen.has(g)) {
        const other = seen.get(g);
        return [other, t];
      }
      seen.set(g, t);
    }
    return null;
  }

  /** Utilise un indice (comptabilisé). */
  useHint() {
    const pair = this.findHint();
    if (pair) this.hintsUsed++;
    return pair;
  }

  /**
   * Sélectionne / joue une tuile.
   * Types de résultat : none | blocked | selected | deselected | mismatch | matched
   */
  select(id) {
    const t = this.byId.get(id);
    if (!t || t.removed) return { type: 'none' };
    if (!isFree(t, this.tiles)) return { type: 'blocked', tile: t };
    if (this.selected == null) {
      this.selected = id;
      return { type: 'selected', tile: t };
    }
    if (this.selected === id) {
      this.selected = null;
      return { type: 'deselected', tile: t };
    }
    const a = this.byId.get(this.selected);
    if (!a || a.removed) {
      this.selected = id;
      return { type: 'selected', tile: t };
    }
    if (tilesMatch(a.kind, t.kind)) {
      a.removed = true;
      t.removed = true;
      this.undoStack.push([a.id, t.id]);
      this.selected = null;
      return { type: 'matched', pair: [a, t], won: this.isWon() };
    }
    const previous = a;
    this.selected = id;
    return { type: 'mismatch', tile: t, previous };
  }

  /** Annule la dernière paire retirée. */
  undo() {
    if (!this.undoStack.length) return null;
    const [ida, idb] = this.undoStack.pop();
    const a = this.byId.get(ida);
    const b = this.byId.get(idb);
    if (a) a.removed = false;
    if (b) b.removed = false;
    this.selected = null;
    this.undosUsed++;
    return [a, b];
  }

  /**
   * Mélange les tuiles restantes en reconstruisant une distribution soluble
   * avec le même multiset de types.
   */
  shuffle() {
    if (this.shufflesLeft <= 0) return { ok: false, reason: 'no_shuffles_left' };
    const active = this.tiles.filter((t) => !t.removed);
    if (active.length < 2) return { ok: false, reason: 'too_few' };
    let pairs;
    try {
      pairs = pairsFromKinds(active.map((t) => t.kind));
    } catch (e) {
      return { ok: false, reason: 'bad_multiset' };
    }
    const positions = active.map((t) => ({ x: t.x, y: t.y, z: t.z }));
    let built = null;
    for (let attempt = 0; attempt < 40 && !built; attempt++) {
      built = generateAssignment(positions, shuffle(pairs, this.rng), this.rng);
    }
    if (!built) return { ok: false, reason: 'no_assignment' };
    active.forEach((t, i) => { t.kind = built.tiles[i].kind; });
    this.selected = null;
    this.shufflesUsed++;
    this.solution = null;
    return { ok: true };
  }
}

export { KINDS };
