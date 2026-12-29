// IA du Riichi japonais : 3 niveaux (facile, moyen, difficile).
// Calcule le shanten (normale, chiitoitsu, kokushi), l'ukeire et une défense simple.
// Ne regarde jamais les tuiles cachées des adversaires ni le mur.

import {
  getWaits, sumCounts, isSimple, isTerminal, isHonor, suitOf, numOf,
} from './riichi-rules.js';

const ORPHANS = [0, 8, 9, 17, 18, 26, 27, 28, 29, 30, 31, 32, 33];

// ------------------------------------------------------------------ shanten
const shantenMemo = new Map();

function standardShanten(counts, meldCount) {
  const c = counts.slice();
  const target = 4 - meldCount;
  let best = 8;
  function rec(i, melds, taatsu, pair) {
    if (best <= -1) return;
    while (i < 34 && c[i] === 0) i++;
    if (i >= 34) {
      const totalM = meldCount + melds;
      const t = Math.min(taatsu, Math.max(0, 4 - totalM));
      const sh = 8 - 2 * totalM - t - (pair ? 1 : 0);
      if (sh < best) best = sh;
      return;
    }
    if (melds > target) return;
    // triplet
    if (c[i] >= 3 && melds < target) {
      c[i] -= 3; rec(i, melds + 1, taatsu, pair); c[i] += 3;
    }
    // suite
    if (i < 27 && i % 9 <= 6 && c[i + 1] > 0 && c[i + 2] > 0 && melds < target) {
      c[i]--; c[i + 1]--; c[i + 2]--;
      rec(i, melds + 1, taatsu, pair);
      c[i]++; c[i + 1]++; c[i + 2]++;
    }
    // paire (tête ou taatsu)
    if (c[i] >= 2) {
      if (!pair) { c[i] -= 2; rec(i, melds, taatsu, true); c[i] += 2; }
      if (melds + taatsu < target) { c[i] -= 2; rec(i, melds, taatsu + 1, pair); c[i] += 2; }
    }
    // taatsu adjacents / espacés
    if (i < 27 && i % 9 <= 7 && c[i + 1] > 0 && melds + taatsu < target) {
      c[i]--; c[i + 1]--; rec(i, melds, taatsu + 1, pair); c[i]++; c[i + 1]++;
    }
    if (i < 27 && i % 9 <= 6 && c[i + 2] > 0 && melds + taatsu < target) {
      c[i]--; c[i + 2]--; rec(i, melds, taatsu + 1, pair); c[i]++; c[i + 2]++;
    }
    // ignorer le reste de cette tuile
    const saved = c[i];
    c[i] = 0;
    rec(i + 1, melds, taatsu, pair);
    c[i] = saved;
  }
  rec(0, 0, 0, false);
  return best;
}

function chiitoiShanten(counts) {
  let pairs = 0;
  let kinds = 0;
  for (let k = 0; k < 34; k++) {
    if (counts[k] > 0) kinds++;
    if (counts[k] >= 2) pairs++;
  }
  return 6 - pairs + Math.max(0, 7 - kinds);
}

function kokushiShanten(counts) {
  let unique = 0;
  let pair = false;
  for (const k of ORPHANS) {
    if (counts[k] > 0) unique++;
    if (counts[k] >= 2) pair = true;
  }
  return 13 - unique - (pair ? 1 : 0);
}

/** Shanten d'une main (0 = tenpai, -1 = main complète). */
export function shanten(counts, meldCount = 0) {
  if (meldCount > 4) return 8;
  const key = counts.join('') + '|' + meldCount;
  const cached = shantenMemo.get(key);
  if (cached !== undefined) return cached;
  let best = standardShanten(counts, meldCount);
  if (meldCount === 0) {
    best = Math.min(best, chiitoiShanten(counts), kokushiShanten(counts));
  }
  if (shantenMemo.size > 40000) shantenMemo.clear();
  shantenMemo.set(key, best);
  return best;
}

// ------------------------------------------------------------------ ukeire / visibilité
export function visibleCounts(engine, p) {
  const vis = new Array(34).fill(0);
  const pl = engine.players[p];
  for (let k = 0; k < 34; k++) vis[k] += pl.hand[k];
  for (const m of pl.melds) for (const t of m.tiles) vis[t]++;
  for (const q of engine.players) {
    for (const d of q.discards) vis[d.kind]++;
    for (const m of q.melds) for (const t of m.tiles) vis[t]++;
  }
  for (const d of engine.doraIndicators) vis[d]++;
  return vis;
}

export function ukeireInfo(counts, meldCount, shantenVal, visible) {
  let improving = 0;
  let waits = 0;
  let waitKinds = 0;
  const c = counts.slice();
  for (let k = 0; k < 34; k++) {
    if (c[k] >= 4) continue;
    c[k]++;
    const s2 = shanten(c, meldCount);
    c[k]--;
    if (s2 < shantenVal) {
      const rem = Math.max(0, 4 - (visible ? visible[k] : c[k]));
      improving += rem;
      if (s2 === -1) { waits += rem; waitKinds++; }
    }
  }
  return { improving, waits, waitKinds };
}

function minShantenAfterDiscard(counts, meldCount) {
  let best = 8;
  for (let k = 0; k < 34; k++) {
    if (counts[k] <= 0) continue;
    counts[k]--;
    const s = shanten(counts, meldCount);
    counts[k]++;
    if (s < best) best = s;
  }
  return best;
}

function isYakuhaiKind(engine, pl, k) {
  if (k >= 31) return true;
  return k >= 27 && (k === 27 + pl.seatWind || k === 27 + engine.roundWind);
}

function allTilesOf(counts, melds, extraMeld) {
  const arr = [];
  for (let k = 0; k < 34; k++) for (let i = 0; i < counts[k]; i++) arr.push(k);
  for (const m of melds) for (const t of m.tiles) arr.push(t);
  if (extraMeld) for (const t of extraMeld.tiles) arr.push(t);
  return arr;
}

function hasYakuPotential(engine, pl, counts, melds, extraMeld) {
  const tiles = allTilesOf(counts, melds, extraMeld);
  if (tiles.every(isSimple)) return true; // tanyao
  // yakuhai existant ou nouveau
  const allMelds = melds.concat(extraMeld ? [extraMeld] : []);
  for (const m of allMelds) {
    if ((m.type === 'pon' || m.type === 'kan') && isYakuhaiKind(engine, pl, m.tiles[0])) return true;
  }
  const suits = new Set(tiles.filter((t) => t < 27).map(suitOf));
  if (suits.size === 1) return true; // honitsu / chinitsu
  if (tiles.every((t) => isTerminal(t) || isHonor(t))) return true; // honroutou / toitoi
  return false;
}

// ------------------------------------------------------------------ IA
export class RiichiAI {
  constructor(difficulty = 'medium', rng = Math.random) {
    this.difficulty = difficulty;
    this.rng = rng;
  }

  _rand() { return this.rng(); }

  /** Décision sur son tour (phase discard, current = p). */
  decideTurn(engine, p) {
    const pl = engine.players[p];
    const tsumo = engine.canTsumo(p);
    if (tsumo) return { action: 'tsumo', score: tsumo };

    if (pl.riichi) {
      // En riichi, on défausse la tuile piochée (tsumogiri).
      return { action: 'discard', kind: pl.drawnTile };
    }

    // Déclaration de riichi
    const riichiKinds = engine.getRiichiDiscards(p);
    if (riichiKinds.length) {
      const wantRiichi = this.difficulty === 'easy' ? this._rand() < 0.45 : true;
      if (wantRiichi) {
        const best = this._bestRiichiDiscard(engine, p, riichiKinds);
        if (best != null) return { action: 'discard', kind: best, riichi: true };
      }
    }

    const kind = this.chooseDiscard(engine, p);
    return { action: 'discard', kind };
  }

  _bestRiichiDiscard(engine, p, kinds) {
    const pl = engine.players[p];
    const vis = visibleCounts(engine, p);
    let best = null;
    let bestScore = -Infinity;
    for (const k of kinds) {
      pl.hand[k]--;
      const waits = getWaits(pl.hand, pl.melds);
      pl.hand[k]++;
      let remaining = 0;
      for (const w of waits) remaining += Math.max(0, 4 - vis[w]);
      const score = remaining * 10 + waits.length + this._rand() * 0.5;
      if (score > bestScore) { bestScore = score; best = k; }
    }
    return best;
  }

  _isolationBonus(k, count) {
    if (count >= 2) return 0;
    if (isHonor(k)) return 6;
    if (isTerminal(k)) return 4;
    return 1;
  }

  _dangerScore(engine, p, k) {
    // Plus le score est élevé, plus la tuile est sûre.
    let safety = 0;
    const pl = engine.players[p];
    for (const q of engine.players) {
      if (q.index === p) continue;
      const threat = q.riichi || q.melds.filter((m) => m.open).length >= 2;
      if (!threat) continue;
      let safe = 0;
      if (q.discards.some((d) => d.kind === k)) safe = 3;
      else if (isHonor(k)) safe = 1.5;
      else if (isTerminal(k)) safe = 1;
      safety += safe;
    }
    return safety;
  }

  chooseDiscard(engine, p) {
    const pl = engine.players[p];
    const meldCount = pl.melds.length;
    const kinds = [];
    for (let k = 0; k < 34; k++) if (pl.hand[k] > 0) kinds.push(k);
    if (!kinds.length) return 0;

    if (this.difficulty === 'easy') {
      // Facile : hasard, avec une légère préférence pour jeter honneurs/terminaux isolés.
      if (this._rand() < 0.55) return kinds[Math.floor(this._rand() * kinds.length)];
      let best = kinds[0];
      let bestScore = -Infinity;
      for (const k of kinds) {
        const sc = this._isolationBonus(k, pl.hand[k]) + this._rand() * 4;
        if (sc > bestScore) { bestScore = sc; best = k; }
      }
      return best;
    }

    const vis = visibleCounts(engine, p);
    const hard = this.difficulty === 'hard';
    const anyThreat = hard && engine.players.some((q) => q.index !== p && (q.riichi || q.melds.filter((m) => m.open).length >= 2));
    const candidates = [];
    for (const k of kinds) {
      pl.hand[k]--;
      const s = shanten(pl.hand, meldCount);
      pl.hand[k]++;
      candidates.push({ k, s });
    }
    const minS = Math.min(...candidates.map((c) => c.s));
    let best = null;
    let bestScore = -Infinity;
    for (const cand of candidates) {
      if (cand.s > minS) continue;
      const k = cand.k;
      pl.hand[k]--;
      const info = ukeireInfo(pl.hand, meldCount, minS, vis);
      pl.hand[k]++;
      let score = 0;
      if (minS === 0) score += info.waits * 100 + info.waitKinds * 20;
      score += info.improving * 3;
      // Garder les dora (approximation : on ne connaît que les indicateurs).
      // Éviter de casser paires/brelans isolés.
      score += this._isolationBonus(k, pl.hand[k]);
      if (hard && anyThreat) {
        const weight = minS >= 2 ? 25 : (minS === 1 ? 10 : 3);
        score += this._dangerScore(engine, p, k) * weight;
      }
      // petite préférence pour jeter la tuile piochée si tout est égal
      if (pl.drawnTile === k) score += 0.3;
      score += this._rand() * 0.5;
      if (score > bestScore) { bestScore = score; best = k; }
    }
    return best == null ? kinds[0] : best;
  }

  /** Décision face à un appel (ron/pon/kan/chi/pass). */
  decideCall(engine, p, options, kind) {
    if (options.ron) return { type: 'ron' };
    const pl = engine.players[p];
    const rng = () => this._rand();

    if (this.difficulty === 'easy') {
      if (options.pon && rng() < 0.16) return { type: 'pon' };
      if (options.kan && rng() < 0.04) return { type: 'kan' };
      if (options.chi && options.chi.length && rng() < 0.1) {
        return { type: 'chi', seq: options.chi[Math.floor(rng() * options.chi.length)] };
      }
      return { type: 'pass' };
    }

    const curShanten = shanten(pl.hand, pl.melds.length);
    const yakuhai = isYakuhaiKind(engine, pl, kind);

    if (options.pon) {
      if (yakuhai) return { type: 'pon' };
      const c = pl.hand.slice();
      c[kind] -= 2;
      const ns = minShantenAfterDiscard(c, pl.melds.length + 1);
      const meld = { type: 'pon', tiles: [kind, kind, kind], open: true, kan: false };
      const potential = hasYakuPotential(engine, pl, c, pl.melds, meld);
      if (potential && ns < curShanten) return { type: 'pon' };
      if (potential && ns === curShanten && ns <= 1 && rng() < (this.difficulty === 'hard' ? 0.25 : 0.4)) return { type: 'pon' };
    }
    if (options.chi && options.chi.length) {
      let bestSeq = null;
      let bestNs = curShanten;
      for (const seq of options.chi) {
        const c = pl.hand.slice();
        let skipped = false;
        for (const t of seq) {
          if (t === kind && !skipped) { skipped = true; continue; }
          c[t]--;
        }
        const ns = minShantenAfterDiscard(c, pl.melds.length + 1);
        const meld = { type: 'chi', tiles: seq.slice(), open: true, kan: false };
        const potential = hasYakuPotential(engine, pl, c, pl.melds, meld);
        if (potential && ns < bestNs) { bestNs = ns; bestSeq = seq; }
      }
      if (bestSeq && rng() < (this.difficulty === 'hard' ? 0.8 : 0.65)) return { type: 'chi', seq: bestSeq };
    }
    if (options.kan) {
      if (yakuhai && this.difficulty === 'hard' && rng() < 0.25) return { type: 'kan' };
    }
    return { type: 'pass' };
  }
}
