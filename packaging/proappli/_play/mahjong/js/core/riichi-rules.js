// Règles du Riichi japonais : tuiles, mains gagnantes, attentes, yaku, fu et points.
// Module pur, sans DOM, testable. Types de tuiles : 0-8 points, 9-17 bambous,
// 18-26 caractères, 27-30 vents (E,S,O,N), 31-33 dragons (blanc, vert, rouge).

import { KINDS, tileName } from './tiles.js';

export const SEAT_WINDS = ['Est', 'Sud', 'Ouest', 'Nord'];
export const ROUND_WINDS = ['Est', 'Sud'];

export function emptyCounts() {
  return new Array(34).fill(0);
}

export function countsFromTiles(tiles) {
  const c = emptyCounts();
  for (const t of tiles) c[t]++;
  return c;
}

export function sumCounts(counts) {
  let s = 0;
  for (let i = 0; i < 34; i++) s += counts[i];
  return s;
}

export function isHonor(k) { return k >= 27; }
export function isTerminal(k) { return k < 27 && (k % 9 === 0 || k % 9 === 8); }
export function isSimple(k) { return k < 27 && !isTerminal(k); }
export function isOrphan(k) { return k >= 27 || isTerminal(k); }
export function isGreen(k) {
  // 2,3,4,6,8 de bambou (kinds 10,11,12,14,16) + dragon vert (32)
  return k === 10 || k === 11 || k === 12 || k === 14 || k === 16 || k === 32;
}
export function suitOf(k) { return k < 27 ? Math.floor(k / 9) : -1; }
export function numOf(k) { return k < 27 ? k % 9 : -1; }

/** Tuile suivante pour le dora (indicateur → dora). */
export function doraFromIndicator(k) {
  if (k < 27) {
    const suit = Math.floor(k / 9);
    const n = k % 9;
    return suit * 9 + ((n + 1) % 9);
  }
  if (k <= 30) return 27 + ((k - 27 + 1) % 4); // vents E→S→O→N→E
  return 31 + ((k - 31 + 1) % 3); // dragons blanc→vert→rouge→blanc
}

export function tileLabel(k) {
  return KINDS[k] ? KINDS[k].name : String(k);
}

// ------------------------------------------------------------------ mains spéciales
export function isChiitoitsu(counts) {
  if (sumCounts(counts) !== 14) return false;
  let pairs = 0;
  for (let k = 0; k < 34; k++) {
    if (counts[k] === 0) continue;
    if (counts[k] !== 2) return false;
    pairs++;
  }
  return pairs === 7;
}

export function isKokushi(counts) {
  if (sumCounts(counts) !== 14) return false;
  const orphans = [0, 8, 9, 17, 18, 26, 27, 28, 29, 30, 31, 32, 33];
  let pair = 0;
  for (let k = 0; k < 34; k++) {
    if (!orphans.includes(k)) { if (counts[k] !== 0) return false; continue; }
    if (counts[k] === 0) return false;
    if (counts[k] === 2) pair++;
    else if (counts[k] !== 1) return false;
  }
  return pair === 1;
}

// ------------------------------------------------------------------ décomposition
function findMeldsRec(counts, needed, current, out) {
  if (needed === 0) {
    for (let i = 0; i < 34; i++) if (counts[i] !== 0) return;
    out.push(current.slice());
    return;
  }
  let i = 0;
  while (i < 34 && counts[i] === 0) i++;
  if (i === 34) return;
  // triplet
  if (counts[i] >= 3) {
    counts[i] -= 3;
    current.push({ type: 'pon', tiles: [i, i, i], open: false, kan: false });
    findMeldsRec(counts, needed - 1, current, out);
    current.pop();
    counts[i] += 3;
  }
  // suite
  if (i < 27 && i % 9 <= 6 && counts[i + 1] > 0 && counts[i + 2] > 0) {
    counts[i]--; counts[i + 1]--; counts[i + 2]--;
    current.push({ type: 'chi', tiles: [i, i + 1, i + 2], open: false, kan: false });
    findMeldsRec(counts, needed - 1, current, out);
    current.pop();
    counts[i]++; counts[i + 1]++; counts[i + 2]++;
  }
}

/**
 * Décompositions standard de la partie cachée (paires + suites/brelans).
 * meldsNeeded = 4 - nombre de melds ouverts (un kan compte pour un meld).
 */
export function decomposeStandard(counts, meldsNeeded) {
  const total = sumCounts(counts);
  if (total !== meldsNeeded * 3 + 2) return [];
  const out = [];
  const c = counts.slice();
  for (let pair = 0; pair < 34; pair++) {
    if (c[pair] < 2) continue;
    c[pair] -= 2;
    const meldsOut = [];
    findMeldsRec(c, meldsNeeded, [], meldsOut);
    for (const melds of meldsOut) out.push({ pair, melds });
    c[pair] += 2;
  }
  return out;
}

/** Vrai si les tuiles cachées + melds forment une main complète (14 tuiles). */
export function isAgari(counts, meldCount = 0) {
  const total = sumCounts(counts);
  if (total !== 14 - meldCount * 3) return false;
  if (meldCount === 0 && (isChiitoitsu(counts) || isKokushi(counts))) return true;
  return decomposeStandard(counts, 4 - meldCount).length > 0;
}

/** Liste des types de tuiles qui complètent une main en attente (13 tuiles). */
export function getWaits(counts, melds = []) {
  const meldCount = melds.length;
  if (sumCounts(counts) !== 13 - meldCount * 3) return [];
  const waits = [];
  const c = counts.slice();
  for (let k = 0; k < 34; k++) {
    if (c[k] >= 4) continue;
    c[k]++;
    if (isAgari(c, meldCount)) waits.push(k);
    c[k]--;
  }
  return waits;
}

export function isTenpai(counts, melds = []) {
  return getWaits(counts, melds).length > 0;
}

// ------------------------------------------------------------------ helpers yaku
function allTilesList(counts, melds) {
  const arr = [];
  for (let k = 0; k < 34; k++) for (let i = 0; i < counts[k]; i++) arr.push(k);
  for (const m of melds) for (const t of m.tiles) arr.push(t);
  return arr;
}

function meldTile(m) { return m.tiles[0]; }
function isPonOrKan(m) { return m.type === 'pon' || m.type === 'kan'; }
function isKanMeld(m) { return m.type === 'kan' || m.kan === true || (m.tiles && m.tiles.length === 4); }

function isRyanmenWin(concealedMelds, winTile) {
  for (const m of concealedMelds) {
    if (m.type !== 'chi') continue;
    const s = m.tiles[0];
    if (!m.tiles.includes(winTile)) continue;
    const n = s % 9;
    if (winTile === s && n !== 6) return true;
    if (winTile === s + 2 && n !== 0) return true;
  }
  return false;
}

function pairIsValue(pair, seatWind, roundWind) {
  if (pair >= 31) return true;
  return pair === 27 + seatWind || pair === 27 + roundWind;
}

function yakuhaiCounts(pair, seatWind, roundWind) {
  // pour une paire : dragons 2 fu, vent du siège 2, vent de manche 2 (cumul possible)
  if (pair >= 31) return 2;
  if (pair >= 27) {
    let fu = 0;
    if (pair === 27 + seatWind) fu += 2;
    if (pair === 27 + roundWind) fu += 2;
    return fu;
  }
  return 0;
}

function computeFu(decomp, allMelds, closed, isTsumo, isPinfu, seatWind, roundWind) {
  let fu = 20;
  if (closed && !isTsumo) fu += 10;
  if (isTsumo && !isPinfu) fu += 2;
  fu += yakuhaiCounts(decomp.pair, seatWind, roundWind);
  for (const m of allMelds) {
    if (m.type === 'chi') continue;
    const k = meldTile(m);
    const simple = isSimple(k);
    const kan = isKanMeld(m);
    const open = !!m.open;
    if (!kan) fu += open ? (simple ? 2 : 4) : (simple ? 4 : 8);
    else fu += open ? (simple ? 8 : 16) : (simple ? 16 : 32);
  }
  if (!closed && fu === 20) fu = 30;
  return Math.ceil(fu / 10) * 10;
}

function limitFor(han, fu) {
  if (han >= 13) return { base: 8000, label: 'Yakuman', yakuman: true };
  if (han >= 11) return { base: 6000, label: 'Sanbaiman', yakuman: false };
  if (han >= 8) return { base: 4000, label: 'Baiman', yakuman: false };
  if (han >= 6) return { base: 3000, label: 'Haneman', yakuman: false };
  if (han >= 5) return { base: 2000, label: 'Mangan', yakuman: false };
  const base = fu * Math.pow(2, 2 + han);
  if (base >= 2000) return { base: 2000, label: 'Mangan', yakuman: false };
  return { base, label: '', yakuman: false };
}

// ------------------------------------------------------------------ évaluation d'une main
/**
 * Évalue une main gagnante.
 * counts : tuiles cachées, tuile gagnante incluse (14 - 3*len(melds)).
 * melds : melds ouverts et kans (ankan : {type:'kan', tiles:[4], open:false, kan:true}).
 * Retourne le meilleur score (ou null si aucun yaku).
 */
export function scoreHand(opts) {
  const {
    counts, melds = [], winTile, isTsumo = false, isRiichi = false, isIppatsu = false,
    isRinshan = false, seatWind = 0, roundWind = 0, doraIndicators = [], uraIndicators = [], isDealer = false,
  } = opts;
  const openMelds = melds.slice();
  const closed = openMelds.every((m) => !m.open);
  const meldCount = openMelds.length;
  const meldsNeeded = 4 - meldCount;
  if (sumCounts(counts) !== meldsNeeded * 3 + 2) return null;
  if (meldCount > 4) return null;

  const doraKinds = doraIndicators.map(doraFromIndicator);
  const uraKinds = isRiichi ? uraIndicators.map(doraFromIndicator) : [];
  const allTiles = allTilesList(counts, openMelds);
  const countOfKind = (k) => allTiles.filter((t) => t === k).length;
  const doraCount = doraKinds.reduce((s, k) => s + countOfKind(k), 0);
  const uraCount = uraKinds.reduce((s, k) => s + countOfKind(k), 0);

  const results = [];

  const finish = (yaku, fu, yakumanHan) => {
    // yaku : [{name, han, dora?}]
    const baseYaku = yaku.filter((y) => !y.dora);
    if (!baseYaku.length) return;
    const doraYaku = [];
    if (doraCount > 0) doraYaku.push({ name: 'Dora', han: doraCount, dora: true });
    if (uraCount > 0) doraYaku.push({ name: 'Ura dora', han: uraCount, dora: true });
    const allYaku = yaku.concat(doraYaku);
    const han = allYaku.reduce((s, y) => s + y.han, 0);
    let lim;
    if (yakumanHan) {
      lim = { base: 8000 * yakumanHan, label: yakumanHan > 1 ? `Yakuman ×${yakumanHan}` : 'Yakuman', yakuman: true };
    } else {
      lim = limitFor(han, fu);
    }
    results.push({ yaku: allYaku, han, fu: lim.yakuman ? 0 : fu, base: lim.base, limit: lim.label, yakuman: !!lim.yakuman, isDealer });
  };

  // --- cas spéciaux (main fermée, aucun meld)
  if (meldCount === 0) {
    if (isKokushi(counts)) {
      finish([{ name: 'Kokushi musou', han: 13, yakuman: true }], 0, 1);
    }
    if (isChiitoitsu(counts)) {
      const y = [];
      if (isRiichi) y.push({ name: 'Riichi', han: 1 });
      if (isIppatsu) y.push({ name: 'Ippatsu', han: 1 });
      if (isTsumo) y.push({ name: 'Menzen tsumo', han: 1 });
      if (isRinshan) y.push({ name: 'Rinshan kaihou', han: 1 });
      y.push({ name: 'Chiitoitsu', han: 2 });
      if (allTiles.every(isSimple)) y.push({ name: 'Tanyao', han: 1 });
      if (allTiles.every((t) => isTerminal(t) || isHonor(t))) y.push({ name: 'Honroutou', han: 2 });
      const suits = new Set(allTiles.filter((t) => t < 27).map(suitOf));
      const hasHonor = allTiles.some((t) => t >= 27);
      if (suits.size === 1) {
        if (hasHonor) y.push({ name: 'Honitsu', han: 3 });
        else y.push({ name: 'Chinitsu', han: 6 });
      }
      const yak = [];
      if (allTiles.every((t) => t >= 27)) yak.push({ name: 'Tsuuiisou', han: 13, yakuman: true });
      if (allTiles.every(isTerminal)) yak.push({ name: 'Chinroutou', han: 13, yakuman: true });
      if (allTiles.every(isGreen)) yak.push({ name: 'Ryuuiisou', han: 13, yakuman: true });
      if (yak.length) finish(yak, 0, yak.length);
      else finish(y, 25, 0);
    }
  }

  // --- mains standard
  const decomps = decomposeStandard(counts, meldsNeeded);
  for (const decomp of decomps) {
    const concealedMelds = decomp.melds;
    const allMelds = openMelds.concat(concealedMelds);
    const pair = decomp.pair;
    const isPinfu = closed
      && allMelds.every((m) => m.type === 'chi')
      && !pairIsValue(pair, seatWind, roundWind)
      && isRyanmenWin(concealedMelds, winTile);

    // --- yakuman
    const yakuman = [];
    const ponsByKind = new Map();
    for (const m of allMelds) {
      if (m.type === 'pon' || m.type === 'kan') ponsByKind.set(m.tiles[0], (ponsByKind.get(m.tiles[0]) || 0) + 1);
    }
    // suuankou : 4 brelans/kan fermés (un brelan complété par ron ne compte pas)
    let concealedTriplets = 0;
    for (const m of openMelds) if (isPonOrKan(m) && !m.open) concealedTriplets++;
    for (const m of concealedMelds) {
      if (m.type !== 'pon') continue;
      if (!isTsumo && m.tiles.includes(winTile)) continue;
      concealedTriplets++;
    }
    if (concealedTriplets >= 4) yakuman.push({ name: 'Suuankou', han: 13, yakuman: true });
    const dragonKinds = [31, 32, 33];
    if (dragonKinds.every((d) => (ponsByKind.get(d) || 0) >= 1)) yakuman.push({ name: 'Daisangen', han: 13, yakuman: true });
    const windKinds = [27, 28, 29, 30];
    const windPons = windKinds.filter((w) => (ponsByKind.get(w) || 0) >= 1).length;
    if (windPons === 4) yakuman.push({ name: 'Daisuushii', han: 13, yakuman: true });
    else if (windPons === 3 && windKinds.includes(pair) && (ponsByKind.get(pair) || 0) === 0) yakuman.push({ name: 'Shousuushii', han: 13, yakuman: true });
    if (allTiles.every((t) => t >= 27)) yakuman.push({ name: 'Tsuuiisou', han: 13, yakuman: true });
    if (allTiles.every(isTerminal)) yakuman.push({ name: 'Chinroutou', han: 13, yakuman: true });
    if (allTiles.every(isGreen)) yakuman.push({ name: 'Ryuuiisou', han: 13, yakuman: true });
    if (yakuman.length) {
      finish(yakuman, 0, yakuman.length);
      continue;
    }

    // --- yaku normaux
    const y = [];
    if (isRiichi) y.push({ name: 'Riichi', han: 1 });
    if (isIppatsu) y.push({ name: 'Ippatsu', han: 1 });
    if (isTsumo && closed) y.push({ name: 'Menzen tsumo', han: 1 });
    if (isRinshan) y.push({ name: 'Rinshan kaihou', han: 1 });
    if (isPinfu) y.push({ name: 'Pinfu', han: 1 });
    if (allTiles.every(isSimple)) y.push({ name: 'Tanyao', han: 1 });

    // yakuhai
    for (const m of allMelds) {
      if (!isPonOrKan(m)) continue;
      const k = meldTile(m);
      if (k >= 31) y.push({ name: 'Yakuhai (dragon)', han: 1 });
      else if (k >= 27) {
        if (k === 27 + seatWind) y.push({ name: `Yakuhai (vent d'${SEAT_WINDS[seatWind]})`, han: 1 });
        if (k === 27 + roundWind) y.push({ name: `Yakuhai (vent d'${ROUND_WINDS[roundWind] || SEAT_WINDS[roundWind]})`, han: 1 });
      }
    }

    // suites
    const chiStarts = new Map(); // "suit:num" → count
    for (const m of allMelds) {
      if (m.type !== 'chi') continue;
      const s = m.tiles[0];
      const key = `${suitOf(s)}:${numOf(s)}`;
      chiStarts.set(key, (chiStarts.get(key) || 0) + 1);
    }
    // iipeikou / ryanpeikou (main fermée)
    if (closed) {
      let pairsOfSeq = 0;
      for (const n of chiStarts.values()) pairsOfSeq += Math.floor(n / 2);
      if (pairsOfSeq >= 2) y.push({ name: 'Ryanpeikou', han: 3 });
      else if (pairsOfSeq === 1) y.push({ name: 'Iipeikou', han: 1 });
    }
    // sanshoku doujun
    for (let n = 0; n <= 6; n++) {
      if ((chiStarts.get(`0:${n}`) || 0) > 0 && (chiStarts.get(`1:${n}`) || 0) > 0 && (chiStarts.get(`2:${n}`) || 0) > 0) {
        y.push({ name: 'Sanshoku doujun', han: closed ? 2 : 1 });
        break;
      }
    }
    // ittsuu
    for (let s = 0; s < 3; s++) {
      if ((chiStarts.get(`${s}:0`) || 0) > 0 && (chiStarts.get(`${s}:3`) || 0) > 0 && (chiStarts.get(`${s}:6`) || 0) > 0) {
        y.push({ name: 'Ittsuu', han: closed ? 2 : 1 });
        break;
      }
    }
    // toitoi / sanankou / sankantsu
    const allPon = allMelds.every(isPonOrKan);
    if (allPon) y.push({ name: 'Toitoi', han: 2 });
    if (concealedTriplets >= 3) y.push({ name: 'Sanankou', han: 2 });
    const kanCount = openMelds.filter(isKanMeld).length;
    if (kanCount >= 3) y.push({ name: 'Sankantsu', han: 2 });
    // honroutou
    if (allTiles.every((t) => isTerminal(t) || isHonor(t))) y.push({ name: 'Honroutou', han: 2 });
    // shousangen
    const dragonPons = dragonKinds.filter((d) => (ponsByKind.get(d) || 0) >= 1).length;
    if (dragonPons === 2 && pair >= 31 && (ponsByKind.get(pair) || 0) === 0) y.push({ name: 'Shousangen', han: 2 });
    // sanshoku doukou
    for (let n = 0; n <= 8; n++) {
      if ((ponsByKind.get(n) || 0) > 0 && (ponsByKind.get(9 + n) || 0) > 0 && (ponsByKind.get(18 + n) || 0) > 0) {
        y.push({ name: 'Sanshoku doukou', han: 2 });
        break;
      }
    }
    // chanta / junchan
    const hasChi = allMelds.some((m) => m.type === 'chi');
    const hasHonorTile = allTiles.some((t) => t >= 27);
    const groupHasTerminalOrHonor = (m) => {
      if (m.type === 'chi') {
        const s = m.tiles[0];
        return s % 9 === 0 || s % 9 === 6;
      }
      return isTerminal(m.tiles[0]) || isHonor(m.tiles[0]);
    };
    const groupHasTerminalOnly = (m) => {
      if (m.type === 'chi') {
        const s = m.tiles[0];
        return s % 9 === 0 || s % 9 === 6;
      }
      return isTerminal(m.tiles[0]);
    };
    const pairTerminalOrHonor = isTerminal(pair) || isHonor(pair);
    const pairTerminalOnly = isTerminal(pair);
    if (hasChi && allMelds.every(groupHasTerminalOrHonor) && pairTerminalOrHonor) {
      if (!hasHonorTile && allMelds.every(groupHasTerminalOnly) && pairTerminalOnly) {
        y.push({ name: 'Junchan', han: closed ? 3 : 2 });
      } else {
        y.push({ name: 'Chanta', han: closed ? 2 : 1 });
      }
    }
    // honitsu / chinitsu
    const suits = new Set(allTiles.filter((t) => t < 27).map(suitOf));
    if (suits.size === 1) {
      if (hasHonorTile) y.push({ name: 'Honitsu', han: closed ? 3 : 2 });
      else y.push({ name: 'Chinitsu', han: closed ? 6 : 5 });
    }

    const fu = computeFu(decomp, allMelds, closed, isTsumo, isPinfu, seatWind, roundWind);
    finish(y, fu, 0);
  }

  if (!results.length) return null;
  results.sort((a, b) => (b.base - a.base) || (b.han - a.han) || (b.fu - a.fu));
  return results[0];
}

/** Paiements d'une main gagnante (hors bâtons riichi). */
export function computePayments(score, isDealer, isTsumo, honba = 0) {
  const base = score.base;
  if (!isTsumo) {
    const amount = Math.ceil((base * (isDealer ? 6 : 4)) / 100) * 100 + honba * 300;
    return { type: 'ron', amount, total: amount };
  }
  if (isDealer) {
    const each = Math.ceil((base * 2) / 100) * 100 + honba * 100;
    return { type: 'tsumo', amounts: [0, each, each, each], each, total: each * 3 };
  }
  const dealerPay = Math.ceil((base * 2) / 100) * 100 + honba * 100;
  const otherPay = Math.ceil(base / 100) * 100 + honba * 100;
  return { type: 'tsumo', dealerPay, otherPay, total: dealerPay + otherPay * 2 };
}

/** Texte lisible d'une main gagnante. */
export function formatScore(score) {
  if (!score) return '';
  const names = score.yaku.map((y) => `${y.name}${y.han > 1 ? ' ×' + y.han : ''}`).join(', ');
  if (score.yakuman) return `Yakuman — ${names}`;
  return `${score.han} han, ${score.fu} fu${score.limit ? ' — ' + score.limit : ''} — ${names}`;
}
