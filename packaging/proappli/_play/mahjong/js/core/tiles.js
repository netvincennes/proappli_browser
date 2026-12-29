// Définition des 42 types de tuiles du mahjong (34 standards + 4 fleurs + 4 saisons).
// Le puzzle solitaire utilise 144 tuiles (72 paires) ; le Riichi utilisera les 34 standards.

export const KINDS = [];

function add(group, num, name, extra) {
  const id = KINDS.length;
  KINDS.push(Object.assign({ id, group, num, name }, extra || {}));
  return id;
}

for (let n = 1; n <= 9; n++) add('dot', n, `${n} de points`);
for (let n = 1; n <= 9; n++) add('bamboo', n, `${n} de bambous`);
for (let n = 1; n <= 9; n++) add('char', n, `${n} de caractères`);
const WINDS = ['Est', 'Sud', 'Ouest', 'Nord'];
WINDS.forEach((w, i) => add('wind', i, `Vent d'${w}`));
add('dragon', 0, 'Dragon blanc');
add('dragon', 1, 'Dragon vert');
add('dragon', 2, 'Dragon rouge');
const FLOWERS = ['Prunier', 'Orchidée', 'Chrysanthème', 'Bambou'];
FLOWERS.forEach((f, i) => add('flower', i, `Fleur · ${f}`));
const SEASONS = ['Printemps', 'Été', 'Automne', 'Hiver'];
SEASONS.forEach((s, i) => add('season', i, `Saison · ${s}`));

export const KIND_COUNT = KINDS.length; // 42
export const STANDARD_COUNT = 34;
export const FLOWER_START = 34;
export const SEASON_START = 38;

export const WINDS_CHARS = ['東', '南', '西', '北'];
export const DRAGON_CHARS = ['白', '發', '中'];
export const NUM_CHARS = ['一', '二', '三', '四', '五', '六', '七', '八', '九'];
export const SEASON_CHARS = ['春', '夏', '秋', '冬'];
export const FLOWER_CHARS = ['梅', '蘭', '菊', '竹'];

/** Groupe de correspondance : les fleurs se marient entre elles, les saisons entre elles. */
export function matchGroup(kind) {
  const k = KINDS[kind];
  if (!k) return -1;
  if (k.group === 'flower') return 'flower';
  if (k.group === 'season') return 'season';
  return kind;
}

/** Deux types de tuiles peuvent-ils former une paire ? */
export function tilesMatch(a, b) {
  if (a === b) return true;
  return matchGroup(a) === matchGroup(b) && (KINDS[a].group === 'flower' || KINDS[a].group === 'season');
}

export function tileName(kind) {
  return KINDS[kind] ? KINDS[kind].name : 'Tuile';
}

/**
 * Les 72 paires du jeu complet (144 tuiles) :
 * - 34 types standards × 2 paires identiques = 68 paires (4 exemplaires chacun)
 * - 2 paires de fleurs (fleurs différentes, appariées par groupe)
 * - 2 paires de saisons
 */
export function buildPairPool() {
  const pairs = [];
  for (let k = 0; k < STANDARD_COUNT; k++) {
    pairs.push([k, k]);
    pairs.push([k, k]);
  }
  pairs.push([FLOWER_START + 0, FLOWER_START + 1]);
  pairs.push([FLOWER_START + 2, FLOWER_START + 3]);
  pairs.push([SEASON_START + 0, SEASON_START + 1]);
  pairs.push([SEASON_START + 2, SEASON_START + 3]);
  return pairs;
}

/**
 * Reconstruit la liste des paires à partir d'un multiset de types restants.
 * Chaque type standard doit avoir un compte pair ; fleurs et saisons un total pair.
 */
export function pairsFromKinds(kinds) {
  const counts = new Map();
  for (const k of kinds) counts.set(k, (counts.get(k) || 0) + 1);
  const pairs = [];
  const flowerKinds = [];
  const seasonKinds = [];
  for (const [k, n] of counts.entries()) {
    const info = KINDS[k];
    if (!info) throw new Error('Type de tuile inconnu : ' + k);
    if (info.group === 'flower') {
      for (let i = 0; i < n; i++) flowerKinds.push(k);
    } else if (info.group === 'season') {
      for (let i = 0; i < n; i++) seasonKinds.push(k);
    } else {
      if (n % 2 !== 0) throw new Error('Compte impair pour la tuile ' + k);
      for (let i = 0; i < n / 2; i++) pairs.push([k, k]);
    }
  }
  if (flowerKinds.length % 2 !== 0) throw new Error('Total de fleurs impair');
  if (seasonKinds.length % 2 !== 0) throw new Error('Total de saisons impair');
  for (let i = 0; i < flowerKinds.length; i += 2) pairs.push([flowerKinds[i], flowerKinds[i + 1]]);
  for (let i = 0; i < seasonKinds.length; i += 2) pairs.push([seasonKinds[i], seasonKinds[i + 1]]);
  return pairs;
}
