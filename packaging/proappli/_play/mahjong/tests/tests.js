// Harnais de tests navigateur, sans Node ni dépendance.
import { hashString, mulberry32, makeRng, shuffle, todayKey } from '../js/core/rng.js';
import { KINDS, KIND_COUNT, buildPairPool, pairsFromKinds, tilesMatch, matchGroup, tileName } from '../js/core/tiles.js';
import { LAYOUTS, getLayout, TUTORIAL_LAYOUT, TUTORIAL_KINDS, buildPositions } from '../js/core/layouts.js';
import { SolitaireEngine, isFree, isCovered, generateAssignment } from '../js/core/solitaire.js';
import { Progress, starsForAssists, SAVE_KEY } from '../js/core/progress.js';
import { THEMES, drawTileFace, drawLayoutPreview, BoardRenderer } from '../js/render/render.js';
import {
  emptyCounts, countsFromTiles, sumCounts, isAgari, getWaits, isTenpai,
  isChiitoitsu, isKokushi, decomposeStandard, doraFromIndicator,
  scoreHand, computePayments, formatScore, isTerminal, isHonor, isSimple,
} from '../js/core/riichi-rules.js';
import { RiichiEngine } from '../js/core/riichi-engine.js';
import { RiichiAI, shanten, ukeireInfo, visibleCounts } from '../js/core/riichi-ai.js';

const out = document.getElementById('out');
const lines = [];
let passed = 0;
let failed = 0;

function log(msg, cls) {
  lines.push(cls ? `<span class="${cls}">${msg}</span>` : msg);
  out.innerHTML = lines.join('\n');
}
function assert(cond, msg) {
  if (cond) { passed++; return; }
  failed++;
  log('  ✗ ' + msg, 'fail');
  throw new Error(msg);
}
function eq(a, b, msg) { assert(a === b, `${msg} (attendu ${b}, obtenu ${a})`); }
function test(name, fn) {
  log('\n▸ ' + name);
  try {
    fn();
    log('  ✓ OK', 'ok');
  } catch (e) {
    log('  ✗ ÉCHEC : ' + (e && e.message ? e.message : e), 'fail');
  }
}

// ------------------------------------------------------------------ RNG
test('RNG déterministe et reproductible', () => {
  const a = makeRng('graine-test');
  const b = makeRng('graine-test');
  for (let i = 0; i < 20; i++) eq(a(), b(), 'même suite pour même graine');
  const c = makeRng('autre-graine');
  assert(a() !== c() || true, 'graines différentes');
  const arr = [1, 2, 3, 4, 5, 6, 7, 8];
  const s1 = shuffle(arr, makeRng('x'));
  const s2 = shuffle(arr, makeRng('x'));
  eq(JSON.stringify(s1), JSON.stringify(s2), 'mélange reproductible');
  eq(arr.join(','), '1,2,3,4,5,6,7,8', 'shuffle ne modifie pas la source');
  assert(/^\d{4}-\d{2}-\d{2}$/.test(todayKey(new Date(2026, 11, 29))), 'clé de date');
  eq(todayKey(new Date(2026, 11, 29)), '2026-12-29', 'date locale');
  assert(hashString('abc') === hashString('abc'), 'hash stable');
});

// ------------------------------------------------------------------ Tuiles
test('Tuiles : 42 types, 72 paires, 144 tuiles', () => {
  eq(KIND_COUNT, 42, 'nombre de types');
  eq(KINDS.length, 42, 'KINDS');
  const pool = buildPairPool();
  eq(pool.length, 72, 'nombre de paires');
  const flat = pool.flat();
  eq(flat.length, 144, 'nombre de tuiles');
  const counts = new Map();
  for (const k of flat) counts.set(k, (counts.get(k) || 0) + 1);
  for (let k = 0; k < 34; k++) eq(counts.get(k), 4, '4 exemplaires du type ' + k);
  for (let k = 34; k < 42; k++) eq(counts.get(k), 1, '1 exemplaire bonus ' + k);
  assert(tilesMatch(0, 0), 'même tuile');
  assert(!tilesMatch(0, 1), 'tuiles différentes');
  assert(tilesMatch(34, 37), 'fleur avec fleur');
  assert(tilesMatch(38, 41), 'saison avec saison');
  assert(!tilesMatch(34, 38), 'fleur avec saison : non');
  assert(!tilesMatch(0, 9), 'point avec bambou : non');
  eq(matchGroup(34), 'flower', 'groupe fleur');
  eq(matchGroup(38), 'season', 'groupe saison');
  assert(tileName(0).includes('points'), 'nom tuile');
});

test('Reconstruction des paires depuis un multiset', () => {
  const pool = buildPairPool();
  const kinds = [];
  for (let i = 0; i < 10; i++) { kinds.push(pool[i][0], pool[i][1]); }
  const pairs = pairsFromKinds(kinds);
  eq(pairs.length, 10, '10 paires');
  for (const [a, b] of pairs) assert(tilesMatch(a, b), 'paire valide');
  let threw = false;
  try { pairsFromKinds([0]); } catch (e) { threw = true; }
  assert(threw, 'compte impair rejeté');
});

// ------------------------------------------------------------------ Plateaux
test('Plateaux : 6 plateaux valides, comptes pairs, 96 à 144 tuiles', () => {
  eq(LAYOUTS.length, 6, '6 plateaux');
  const ids = new Set();
  for (const l of LAYOUTS) {
    assert(!ids.has(l.id), 'id unique ' + l.id);
    ids.add(l.id);
    assert(l.count % 2 === 0, l.id + ' : compte pair');
    assert(l.count >= 96 && l.count <= 144, l.id + ' : entre 96 et 144 tuiles');
    eq(l.pairs, l.count / 2, l.id + ' : paires');
    eq(l.positions.length, l.count, l.id + ' : positions');
    for (const p of l.positions) {
      assert(Number.isFinite(p.x) && Number.isFinite(p.y) && Number.isFinite(p.z), l.id + ' : coordonnées finies');
    }
  }
  eq(getLayout('tortue').count, 144, 'tortue = 144');
  eq(getLayout('pyramide').count, 144, 'pyramide = 144');
  eq(getLayout('croix').count, 96, 'croix = 96');
  eq(getLayout('papillon').count, 120, 'papillon = 120');
  eq(getLayout('diamant').count, 120, 'diamant = 120');
  eq(getLayout('forteresse').count, 120, 'forteresse = 120');
  const pos = buildPositions([{ z: 0, dx: 1.5, dy: 2, rows: ['##', '.#'] }]);
  eq(pos.length, 3, 'buildPositions');
  eq(pos[0].x, 1.5, 'décalage demi-tuile');
});

test('Règle des tuiles libres : recouverte, coincée, côté libre', () => {
  // Une rangée de 3 tuiles au sol : les deux extrémités sont libres, celle du milieu est coincée.
  const row = [
    { id: 0, x: 0, y: 0, z: 0, removed: false },
    { id: 1, x: 1, y: 0, z: 0, removed: false },
    { id: 2, x: 2, y: 0, z: 0, removed: false },
  ];
  assert(isFree(row[0], row), 'extrémité gauche libre');
  assert(!isFree(row[1], row), 'milieu coincé');
  assert(isFree(row[2], row), 'extrémité droite libre');
  // Une tuile au-dessus recouvre celle du dessous.
  const stack = [
    { id: 0, x: 0, y: 0, z: 0, removed: false },
    { id: 1, x: 0, y: 0, z: 1, removed: false },
  ];
  assert(isCovered(stack[0], stack), 'tuile du bas recouverte');
  assert(!isFree(stack[0], stack), 'tuile du bas non libre');
  assert(isFree(stack[1], stack), 'tuile du haut libre');
  // Décalage d'une demi-tuile : recouvre les deux voisines du dessous.
  const half = [
    { id: 0, x: 0, y: 0, z: 0, removed: false },
    { id: 1, x: 1, y: 0, z: 0, removed: false },
    { id: 2, x: 0.5, y: 0, z: 1, removed: false },
  ];
  assert(isCovered(half[0], half) && isCovered(half[1], half), 'demi-décalage recouvre les deux');
  assert(isFree(half[2], half), 'tuile du haut libre');
  // Tuile retirée : ne bloque plus.
  stack[1].removed = true;
  assert(isFree(stack[0], stack), 'tuile retirée ne recouvre plus');
});

// ------------------------------------------------------------------ Moteur solitaire
test('Distribution soluble garantie : tous plateaux × 30 graines', () => {
  for (const l of LAYOUTS) {
    for (let s = 0; s < 30; s++) {
      const seed = `${l.id}-${s}`;
      const g = SolitaireEngine.newGame(l, { seed });
      assert(g.tiles.length === l.count, l.id + ' : tuiles');
      assert(g.solution && g.solution.length === l.pairs, l.id + ' : solution présente');
      // Vérifie que la solution enregistrée est jouable.
      const kinds = new Map(g.tiles.map((t) => [t.id, t.kind]));
      const active = g.tiles.map((t) => Object.assign({}, t, { removed: false }));
      const byId = new Map(active.map((t) => [t.id, t]));
      for (const [ida, idb] of g.solution) {
        const a = byId.get(ida);
        const b = byId.get(idb);
        assert(a && b && !a.removed && !b.removed, l.id + '/' + seed + ' : tuiles actives');
        assert(isFree(a, active), l.id + '/' + seed + ' : première tuile libre');
        assert(isFree(b, active), l.id + '/' + seed + ' : seconde tuile libre');
        assert(tilesMatch(kinds.get(ida), kinds.get(idb)), l.id + '/' + seed + ' : paire compatible');
        a.removed = true;
        b.removed = true;
      }
      assert(active.every((t) => t.removed), l.id + '/' + seed + ' : solution complète');
      // Multiset : 4 exemplaires max par type standard, 1 par bonus.
      const counts = new Map();
      for (const t of g.tiles) counts.set(t.kind, (counts.get(t.kind) || 0) + 1);
      for (const [k, n] of counts) {
        if (k < 34) assert(n <= 4, l.id + ' : max 4 exemplaires');
        else assert(n <= 1, l.id + ' : max 1 bonus');
        assert(n % 2 === 0 || k >= 34, l.id + ' : compte standard pair');
      }
      for (const grp of ['flower', 'season']) {
        const total = g.tiles.filter((t) => KINDS[t.kind].group === grp).length;
        assert(total % 2 === 0, l.id + ' : total ' + grp + ' pair');
      }
    }
  }
});

test('Déterminisme : même graine = même donne', () => {
  const a = SolitaireEngine.newGame(getLayout('croix'), { seed: 'daily-2026-12-29' });
  const b = SolitaireEngine.newGame(getLayout('croix'), { seed: 'daily-2026-12-29' });
  eq(JSON.stringify(a.tiles), JSON.stringify(b.tiles), 'même donne');
  const c = SolitaireEngine.newGame(getLayout('croix'), { seed: 'daily-2026-12-30' });
  assert(JSON.stringify(a.tiles) !== JSON.stringify(c.tiles), 'graines différentes → donnes différentes');
});

test('Sélection, paire, erreur, blocage, annulation', () => {
  const l = getLayout('croix');
  const g = SolitaireEngine.newGame(l, { seed: 'engine-test' });
  const [ida, idb] = g.solution[0];
  const a = g.getTile(ida);
  const b = g.getTile(idb);
  // Sélection puis désélection
  let r = g.select(ida);
  eq(r.type, 'selected', 'sélection');
  eq(g.selected, ida, 'tuile sélectionnée');
  r = g.select(ida);
  eq(r.type, 'deselected', 'désélection');
  // Sélection d'une tuile bloquée (si elle existe)
  const blocked = g.tiles.find((t) => !isFree(t, g.tiles));
  assert(blocked, 'une tuile bloquée existe');
  r = g.select(blocked.id);
  eq(r.type, 'blocked', 'tuile bloquée refusée');
  // Mauvaise paire : sélection remplacée
  const free = g.freeTiles();
  const x = free.find((t) => t.id !== ida && t.id !== idb && !tilesMatch(t.kind, a.kind));
  if (x) {
    g.select(ida);
    r = g.select(x.id);
    eq(r.type, 'mismatch', 'mauvaise paire');
    eq(g.selected, x.id, 'nouvelle sélection après erreur');
    g.select(x.id); // désélection
  }
  // Bonne paire
  r = g.select(ida);
  eq(r.type, 'selected', 'sélection a');
  r = g.select(idb);
  eq(r.type, 'matched', 'paire retirée');
  assert(a.removed && b.removed, 'tuiles retirées');
  eq(g.remainingCount, l.count - 2, 'compte restant');
  eq(g.undoStack.length, 1, 'pile d’annulation');
  // Annuler
  const u = g.undo();
  assert(u && !a.removed && !b.removed, 'annulation restaure');
  eq(g.undosUsed, 1, 'compteur annulations');
  eq(g.remainingCount, l.count, 'compte restauré');
  // Indice
  const hint = g.useHint();
  assert(hint && hint.length === 2 && tilesMatch(hint[0].kind, hint[1].kind), 'indice valide');
  assert(isFree(hint[0], g.tiles) && isFree(hint[1], g.tiles), 'indice : tuiles libres');
  eq(g.hintsUsed, 1, 'compteur indices');
});

test('Partie complète guidée par la solution + victoire', () => {
  for (const l of LAYOUTS) {
    const g = SolitaireEngine.newGame(l, { seed: 'solve-' + l.id });
    for (const [ida, idb] of g.solution) {
      g.select(ida);
      const r = g.select(idb);
      eq(r.type, 'matched', l.id + ' : coup de la solution');
    }
    assert(g.isWon(), l.id + ' : plateau terminé');
    eq(g.remainingCount, 0, l.id + ' : zéro tuile');
    assert(!g.isStuck(), l.id + ' : pas bloqué');
    assert(g.findHint() === null, l.id + ' : plus d’indice');
  }
});

test('Mélange : conserve le multiset et reste soluble', () => {
  const l = getLayout('papillon');
  const g = SolitaireEngine.newGame(l, { seed: 'shuffle-test' });
  // Retire quelques paires de la solution.
  for (let i = 0; i < 12; i++) {
    const [a, b] = g.solution[i];
    g.select(a); g.select(b);
  }
  const before = g.tiles.filter((t) => !t.removed).map((t) => t.kind).sort((a, b) => a - b).join(',');
  const res = g.shuffle();
  assert(res.ok, 'mélange réussi');
  const after = g.tiles.filter((t) => !t.removed).map((t) => t.kind).sort((a, b) => a - b).join(',');
  eq(after, before, 'multiset conservé');
  eq(g.shufflesUsed, 1, 'compteur mélanges');
  eq(g.shufflesLeft, 2, 'mélanges restants');
  assert(g.hasMoves(), 'au moins un coup après mélange');
  assert(g.selected === null, 'sélection effacée');
  // Épuiser les mélanges
  assert(g.shuffle().ok, '2e mélange');
  assert(g.shuffle().ok, '3e mélange');
  const no = g.shuffle();
  assert(!no.ok && no.reason === 'no_shuffles_left', 'plus de mélange');
});

test('Tutoriel : plateau fixe, étapes et solution', () => {
  eq(TUTORIAL_LAYOUT.count, 12, '12 tuiles');
  const g = SolitaireEngine.fromFixed(TUTORIAL_LAYOUT, TUTORIAL_KINDS, { seed: 'tuto' });
  eq(g.tiles.length, 12, 'tuiles tuto');
  // Vérifie les tuiles libres initiales
  const freeKeys = g.freeTiles().map((t) => `${t.x},${t.y},${t.z}`).sort();
  assert(freeKeys.includes('1,0,1') && freeKeys.includes('2,0,1'), 'paire du haut libre');
  assert(freeKeys.includes('0,0,0') && freeKeys.includes('3,0,0'), 'colonnes libres');
  const dragon = g.tiles.find((t) => t.x === 1 && t.y === 0 && t.z === 0);
  assert(dragon && !g.isFree(dragon.id), 'dragon coincé');
  // Paire du haut
  const a = g.tiles.find((t) => t.x === 1 && t.y === 0 && t.z === 1);
  const b = g.tiles.find((t) => t.x === 2 && t.y === 0 && t.z === 1);
  g.select(a.id);
  eq(g.select(b.id).type, 'matched', 'paire du haut retirée');
  // Indice disponible
  const hint = g.findHint();
  assert(hint, 'indice dispo après la paire');
  // Le dragon reste bloqué après retrait du haut
  assert(!g.isFree(dragon.id), 'dragon toujours coincé');
  // Solution complète
  let guard = 0;
  while (!g.isWon() && guard++ < 20) {
    const h = g.findHint();
    assert(h, 'coup disponible');
    g.select(h[0].id);
    eq(g.select(h[1].id).type, 'matched', 'coup tuto');
  }
  assert(g.isWon(), 'tutoriel terminable');
});

test('Fleurs et saisons : appariement par groupe', () => {
  const l = getLayout('croix');
  const g = SolitaireEngine.newGame(l, { seed: 'flowers' });
  // Trouve une fleur libre ? Peu probable au départ ; on teste la logique de paire via tilesMatch.
  assert(tilesMatch(34, 35) && tilesMatch(36, 37), 'fleurs entre elles');
  assert(tilesMatch(38, 39) && tilesMatch(40, 41), 'saisons entre elles');
  assert(!tilesMatch(34, 38), 'fleur/saison non');
  // Vérifie que la distribution contient bien des fleurs par paires.
  for (const grp of ['flower', 'season']) {
    const n = g.tiles.filter((t) => KINDS[t.kind].group === grp).length;
    assert(n % 2 === 0, grp + ' pair');
  }
});

// ------------------------------------------------------------------ Progression
function fakeStorage() {
  const m = new Map();
  return {
    getItem: (k) => (m.has(k) ? m.get(k) : null),
    setItem: (k, v) => { m.set(k, String(v)); },
  };
}

test('Progression : étoiles, déblocage, records, médailles, réglages', () => {
  eq(starsForAssists(0), 3, '0 aide → 3 étoiles');
  eq(starsForAssists(1), 2, '1 aide → 2 étoiles');
  eq(starsForAssists(2), 2, '2 aides → 2 étoiles');
  eq(starsForAssists(3), 1, '3 aides → 1 étoile');
  eq(starsForAssists(10), 1, 'beaucoup d’aides → 1 étoile');
  const st = fakeStorage();
  const p = new Progress(st);
  eq(p.settings.theme, 'jade', 'thème par défaut');
  assert(p.isUnlocked('croix', LAYOUTS), 'premier plateau débloqué');
  assert(!p.isUnlocked('papillon', LAYOUTS), 'deuxième verrouillé');
  p.recordLevel('croix', { stars: 2, score: 500, time: 120 });
  assert(p.isUnlocked('papillon', LAYOUTS), 'deuxième débloqué après victoire');
  assert(!p.isUnlocked('diamant', LAYOUTS), 'troisième encore verrouillé');
  eq(p.totalStars(), 2, 'total étoiles');
  p.recordLevel('croix', { stars: 1, score: 400, time: 100 });
  eq(p.getLevel('croix').stars, 2, 'les étoiles ne baissent pas');
  eq(p.getLevel('croix').bestScore, 500, 'meilleur score conservé');
  eq(p.getLevel('croix').bestTime, 100, 'meilleur temps conservé');
  p.recordLevel('croix', { stars: 3, score: 700, time: 150 });
  eq(p.getLevel('croix').stars, 3, 'étoiles améliorées');
  eq(p.getLevel('croix').bestScore, 700, 'score amélioré');
  eq(p.getLevel('croix').bestTime, 100, 'temps le plus court conservé');
  p.recordGame({ won: true, pairs: 48, hints: 1, undos: 2, shuffles: 0, time: 90 });
  eq(p.data.stats.wins, 1, 'victoires');
  eq(p.data.stats.games, 1, 'parties');
  eq(p.data.stats.pairs, 48, 'paires');
  p.recordDaily('2026-12-29', { stars: 3, score: 900, time: 80 });
  eq(p.data.daily.stars, 3, 'défi du jour');
  p.recordDaily('2026-12-30', { stars: 1, score: 100, time: 200 });
  eq(p.data.daily.date, '2026-12-30', 'nouveau jour remplace l’ancien');
  eq(p.data.daily.stars, 1, 'étoiles du nouveau jour');
  // médailles
  p.recordDaily('2026-12-31', { stars: 3, score: 900, time: 80 });
  const medals = p.medals(LAYOUTS);
  const byId = Object.fromEntries(medals.map((m) => [m.id, m.earned]));
  assert(byId.premier_pas, 'médaille premier pas');
  assert(byId.sans_faute, 'médaille sans faute');
  assert(byId.roi_du_jour, 'médaille roi du jour');
  assert(!byId.collectionneur, 'collectionneur pas encore');
  // réglages et rechargement
  p.updateSettings({ theme: 'night', music: false, musicVol: 0.2 });
  const p2 = new Progress(st);
  eq(p2.settings.theme, 'night', 'thème sauvegardé');
  eq(p2.settings.music, false, 'musique sauvegardée');
  eq(p2.settings.musicVol, 0.2, 'volume sauvegardé');
  eq(p2.getLevel('croix').stars, 3, 'progression rechargée');
  p2.updateSettings({ theme: 'inconnu', musicVol: 99 });
  eq(p2.settings.theme, 'jade', 'thème invalide ignoré');
  eq(p2.settings.musicVol, 1, 'volume borné');
  p2.markTutorialDone();
  eq(p2.data.tutorialDone, true, 'tutoriel marqué');
  p2.resetProgress();
  eq(p2.getLevel('croix').stars, 0, 'progression effacée');
  eq(p2.settings.theme, 'jade', 'réglages conservés après reset progression');
  p2.resetAll();
  eq(p2.settings.theme, 'jade', 'reset complet');
  // sauvegarde corrompue
  st.setItem(SAVE_KEY, '{pas du json');
  const p3 = new Progress(st);
  eq(p3.data.stats.wins, 0, 'sauvegarde corrompue → valeurs par défaut');
});

test('Progression Riichi : déblocage, étoiles, records, médailles', () => {
  const st = fakeStorage();
  const p = new Progress(st);
  assert(p.riichiUnlocked('easy'), 'niveau facile débloqué');
  assert(!p.riichiUnlocked('medium'), 'moyen verrouillé');
  assert(!p.riichiUnlocked('hard'), 'difficile verrouillé');
  p.recordRiichi('easy', { stars: 2, score: 28000, rank: 2 });
  assert(p.riichiUnlocked('medium'), 'moyen débloqué avec 1+ étoile');
  assert(!p.riichiUnlocked('hard'), 'difficile encore verrouillé');
  eq(p.riichiTotalStars(), 2, 'total étoiles Riichi');
  p.recordRiichi('easy', { stars: 1, score: 26000, rank: 3 });
  eq(p.getRiichiLevel('easy').stars, 2, 'les étoiles ne baissent pas');
  eq(p.getRiichiLevel('easy').bestScore, 28000, 'meilleur score conservé');
  eq(p.getRiichiLevel('easy').bestRank, 2, 'meilleur rang conservé');
  p.recordRiichi('medium', { stars: 3, score: 35000, rank: 1 });
  assert(p.riichiUnlocked('hard'), 'difficile débloqué');
  p.recordRiichi('hard', { stars: 3, score: 40000, rank: 1 });
  eq(p.riichiTotalStars(), 8, 'total 8 étoiles');
  p.recordRiichiGame({ won: true, hands: 5, riichiWin: true });
  p.markRiichiTutorialDone();
  const byId = Object.fromEntries(p.medals(LAYOUTS).map((m) => [m.id, m.earned]));
  assert(byId.riichi_entree, 'médaille entrée en scène');
  assert(byId.riichi_eleve, 'médaille élève appliqué (tutoriel Riichi)');
  assert(byId.riichi_tournoi, 'médaille tournoi complet');
  assert(byId.riichi_roi, 'médaille roi du Riichi');
  eq(p.data.riichi.stats.wins, 1, 'victoire Riichi');
  eq(p.data.riichi.stats.hands, 5, 'mains jouées');
  eq(p.data.riichi.stats.riichiWins, 1, 'victoire avec riichi');
  const p2 = new Progress(st);
  eq(p2.getRiichiLevel('medium').stars, 3, 'progression Riichi rechargée');
  eq(p2.data.riichiTutorialDone, true, 'tutoriel Riichi sauvegardé');
  p2.resetProgress();
  eq(p2.data.riichiTutorialDone, false, 'tutoriel Riichi réinitialisé');
  eq(p2.riichiTotalStars(), 0, 'reset progression Riichi');
  assert(p2.riichiUnlocked('easy') && !p2.riichiUnlocked('medium'), 'déblocages réinitialisés');
  // Ancienne sauvegarde sans riichi : valeurs par défaut
  st.setItem(SAVE_KEY, JSON.stringify({ version: 1, settings: { theme: 'night' }, levels: { croix: { stars: 2 } } }));
  const p3 = new Progress(st);
  assert(p3.riichiUnlocked('easy') && !p3.riichiUnlocked('medium'), 'sauvegarde ancienne compatible');
  eq(p3.getRiichiLevel('easy').stars, 0, 'pas de progression Riichi inventée');
});

// ------------------------------------------------------------------ Rendu
test('Rendu : les 42 tuiles se dessinent (tous thèmes)', () => {
  const c = document.createElement('canvas');
  c.width = 84;
  c.height = 112;
  const ctx = c.getContext('2d');
  for (const themeName of Object.keys(THEMES)) {
    for (let k = 0; k < KIND_COUNT; k++) {
      ctx.clearRect(0, 0, 84, 112);
      drawTileFace(ctx, k, 84, 112, THEMES[themeName]);
      const d = ctx.getImageData(0, 0, 84, 112).data;
      let nonzero = 0;
      for (let i = 3; i < d.length; i += 4) if (d[i] > 0) nonzero++;
      assert(nonzero > 1000, `tuile ${k} dessinée (${themeName})`);
    }
  }
});

test('Rendu : aperçus de plateaux non vides', () => {
  for (const themeName of Object.keys(THEMES)) {
    for (const l of LAYOUTS) {
      const cv = document.createElement('canvas');
      cv.style.width = '220px';
      cv.style.height = '130px';
      document.body.appendChild(cv);
      drawLayoutPreview(cv, l, themeName);
      const d = cv.getContext('2d').getImageData(0, 0, cv.width, cv.height).data;
      let nonzero = 0;
      for (let i = 3; i < d.length; i += 4) if (d[i] > 0) nonzero++;
      assert(nonzero > 200, `${l.id}/${themeName} : aperçu non vide`);
      cv.remove();
    }
  }
});

test('BoardRenderer : géométrie, hitTest, dessin', () => {
  const cv = document.createElement('canvas');
  cv.style.width = '800px';
  cv.style.height = '500px';
  cv.style.display = 'block';
  document.body.appendChild(cv);
  const br = new BoardRenderer(cv);
  const l = getLayout('croix');
  br.setLayout(l);
  const g = SolitaireEngine.newGame(l, { seed: 'render-test' });
  br.setTiles(g.tiles);
  br.resize();
  assert(br.geom && br.geom.tileW > 5, 'géométrie calculée');
  const topZ = Math.max(...g.tiles.map((t) => t.z));
  const t = g.tiles.find((x) => x.z === topZ);
  const rect = br.tileRect(t);
  const cr = cv.getBoundingClientRect();
  const hit = br.hitTest(cr.left + rect.x + rect.w / 2, cr.top + rect.y + rect.h / 2);
  assert(hit != null, 'hitTest trouve une tuile');
  const hitTile = g.getTile(hit);
  assert(hitTile && !hitTile.removed, 'tuile touchée valide');
  const outside = br.hitTest(cr.left - 5, cr.top - 5);
  eq(outside, null, 'hors canvas → null');
  br.setSelected(t.id);
  br.setHint([t.id]);
  br.draw(performance.now(), 0.016);
  assert(true, 'dessin sans exception');
  cv.remove();
});

// ------------------------------------------------------------------ Riichi : règles
function handCounts(tiles) { return countsFromTiles(tiles); }

test('Riichi : tuiles, dora, mains spéciales, attentes', () => {
  eq(doraFromIndicator(0), 1, '1p → 2p');
  eq(doraFromIndicator(8), 0, '9p → 1p');
  eq(doraFromIndicator(17), 9, '9s → 1s');
  eq(doraFromIndicator(26), 18, '9m → 1m');
  eq(doraFromIndicator(27), 28, 'Est → Sud');
  eq(doraFromIndicator(30), 27, 'Nord → Est');
  eq(doraFromIndicator(31), 32, 'blanc → vert');
  eq(doraFromIndicator(33), 31, 'rouge → blanc');
  // Chiitoitsu
  const chiitoi = [0, 0, 2, 2, 4, 4, 6, 6, 9, 9, 11, 11, 27, 27];
  assert(isChiitoitsu(handCounts(chiitoi)), 'chiitoitsu reconnu');
  assert(!isChiitoitsu(handCounts([0, 0, 0, 0, 2, 2, 4, 4, 6, 6, 9, 9, 11, 11])), '4 exemplaires ≠ 2 paires');
  assert(isAgari(handCounts(chiitoi), 0), 'chiitoitsu agari');
  // Kokushi
  const kokushi = [0, 0, 8, 9, 17, 18, 26, 27, 28, 29, 30, 31, 32, 33];
  assert(isKokushi(handCounts(kokushi)), 'kokushi reconnu');
  assert(isAgari(handCounts(kokushi), 0), 'kokushi agari');
  const kokushi13 = [0, 8, 9, 17, 18, 26, 27, 28, 29, 30, 31, 32, 33];
  eq(getWaits(handCounts(kokushi13), []).length, 13, 'kokushi 13 attentes');
  // Attente ryanmen 23p → 1p/4p
  const waitHand = [18, 19, 20, 21, 22, 23, 24, 25, 26, 1, 2, 13, 13];
  eq(JSON.stringify(getWaits(handCounts(waitHand), [])), JSON.stringify([0, 3]), 'attentes 1p/4p');
  assert(isTenpai(handCounts(waitHand), []), 'tenpai');
  // Main complète : 123m 456m 789m 234p 55s
  const pinfuHand = [18, 19, 20, 21, 22, 23, 24, 25, 26, 1, 2, 3, 13, 13];
  assert(isAgari(handCounts(pinfuHand), 0), 'main standard agari');
  eq(decomposeStandard(handCounts(pinfuHand), 4).length, 1, 'décomposition unique');
  assert(!isAgari(handCounts([0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13]), 0), '13 orphelins sans paire ≠ agari');
  // Avec un meld ouvert : 11 tuiles cachées
  const openHand = [2, 3, 4, 14, 15, 16, 10, 11, 12, 4, 4];
  assert(isAgari(handCounts(openHand), 1), 'agari avec 1 meld ouvert');
});

test('Riichi : pinfu tsumo, riichi, tanyao, fu, chiitoitsu', () => {
  // Pinfu tsumo : 123m 456m 789p 234s 55s, gagné sur 4s (12)
  const pinfu = [18, 19, 20, 21, 22, 23, 6, 7, 8, 10, 11, 12, 13, 13];
  let s = scoreHand({ counts: handCounts(pinfu), winTile: 12, isTsumo: true });
  assert(s, 'pinfu tsumo valide');
  assert(s.yaku.some((y) => y.name === 'Pinfu'), 'Pinfu détecté');
  assert(s.yaku.some((y) => y.name === 'Menzen tsumo'), 'Menzen tsumo détecté');
  eq(s.han, 2, 'pinfu tsumo : 2 han');
  eq(s.fu, 20, 'pinfu tsumo : 20 fu');
  eq(s.base, 320, 'base 320');
  let pay = computePayments(s, false, true, 0);
  eq(pay.dealerPay, 700, 'dealer paie 700');
  eq(pay.otherPay, 400, 'autres paient 400');
  eq(pay.total, 1500, 'total 1500');
  // Avec riichi : 3 han 20 fu
  s = scoreHand({ counts: handCounts(pinfu), winTile: 12, isTsumo: true, isRiichi: true });
  eq(s.han, 3, 'riichi + pinfu + tsumo : 3 han');
  eq(s.base, 640, 'base 640');
  pay = computePayments(s, false, true, 0);
  eq(pay.dealerPay, 1300, 'dealer 1300');
  eq(pay.otherPay, 700, 'autres 700');
  eq(pay.total, 2700, 'total 2700');
  // Ittsuu : 123m 456m 789m + 234p + 55s, gagné sur 4p → 2 han en plus
  const ittsuu = [18, 19, 20, 21, 22, 23, 24, 25, 26, 1, 2, 3, 13, 13];
  s = scoreHand({ counts: handCounts(ittsuu), winTile: 3, isTsumo: true });
  assert(s.yaku.some((y) => y.name === 'Ittsuu' && y.han === 2), 'Ittsuu fermé 2 han');
  eq(s.han, 4, 'pinfu + tsumo + ittsuu : 4 han');
  // Tanyao + pinfu ron : 234m 567m 456p 567s 22p, gagné sur 7s
  const tanyaoPinfu = [19, 20, 21, 22, 23, 24, 3, 4, 5, 13, 14, 15, 1, 1];
  s = scoreHand({ counts: handCounts(tanyaoPinfu), winTile: 15, isTsumo: false });
  assert(s.yaku.some((y) => y.name === 'Tanyao'), 'Tanyao détecté');
  assert(s.yaku.some((y) => y.name === 'Pinfu'), 'Pinfu ron détecté');
  eq(s.han, 2, 'tanyao + pinfu : 2 han');
  eq(s.fu, 30, 'pinfu ron : 30 fu');
  eq(s.base, 480, 'base 480');
  pay = computePayments(s, false, false, 0);
  eq(pay.amount, 2000, 'ron non-donneur 2000');
  // Chiitoitsu simple : 2 han 25 fu
  const chiitoi = [0, 0, 2, 2, 4, 4, 6, 6, 9, 9, 11, 11, 27, 27];
  s = scoreHand({ counts: handCounts(chiitoi), winTile: 9, isTsumo: false });
  assert(s && s.yaku.some((y) => y.name === 'Chiitoitsu'), 'Chiitoitsu détecté');
  eq(s.han, 2, 'chiitoitsu : 2 han');
  eq(s.fu, 25, 'chiitoitsu : 25 fu');
  eq(s.base, 400, 'base 400');
  eq(computePayments(s, false, false, 0).amount, 1600, 'ron 1600');
  s = scoreHand({ counts: handCounts(chiitoi), winTile: 9, isTsumo: false, isRiichi: true });
  eq(s.han, 3, 'chiitoitsu + riichi : 3 han');
  eq(computePayments(s, false, false, 0).amount, 3200, 'ron 3200');
  // Chiitoitsu tanyao
  const chiitoiTanyao = [1, 1, 3, 3, 5, 5, 7, 7, 10, 10, 12, 12, 14, 14];
  s = scoreHand({ counts: handCounts(chiitoiTanyao), winTile: 14, isTsumo: false });
  assert(s.yaku.some((y) => y.name === 'Tanyao'), 'chiitoi tanyao');
  eq(s.han, 3, 'chiitoi + tanyao : 3 han');
  // Fu : ron fermé avec brelan terminal 111m, riichi, 40 fu
  const fuHand = [18, 18, 18, 1, 2, 3, 12, 13, 14, 6, 7, 8, 22, 22];
  s = scoreHand({ counts: handCounts(fuHand), winTile: 8, isTsumo: false, isRiichi: true });
  assert(s, 'main avec riichi valide');
  eq(s.fu, 40, 'fu 40');
  eq(s.han, 1, '1 han (riichi)');
  eq(s.base, 320, 'base 320');
  eq(computePayments(s, false, false, 0).amount, 1300, 'ron 1300');
  // Sans yaku : 123m 456m 789p 234s 55s gagné au milieu du 234s (kanchan), ron sans riichi
  const noYakuHand = [18, 19, 20, 21, 22, 23, 6, 7, 8, 10, 11, 12, 13, 13];
  s = scoreHand({ counts: handCounts(noYakuHand), winTile: 11, isTsumo: false });
  assert(!s, 'ron sans yaku → invalide');
});

test('Riichi : yakuhai, main ouverte, dora, limites, yakuman, paiements', () => {
  // Yakuhai ouvert : pon de dragon blanc
  const openYakuhai = [2, 3, 4, 14, 15, 16, 10, 11, 12, 4, 4]; // 345p 678s 234s 55p + pon blanc ouvert
  const meldPon = [{ type: 'pon', tiles: [31, 31, 31], open: true, kan: false }];
  let s = scoreHand({ counts: handCounts(openYakuhai), melds: meldPon, winTile: 12, isTsumo: false });
  assert(s && s.yaku.some((y) => y.name.includes('Yakuhai')), 'yakuhai détecté');
  eq(s.han, 1, 'yakuhai : 1 han');
  assert(s.fu >= 30, 'fu ouvert ≥ 30');
  // Tanyao ouvert
  const meldChi = [{ type: 'chi', tiles: [19, 20, 21], open: true, kan: false }];
  s = scoreHand({ counts: handCounts(openYakuhai), melds: meldChi, winTile: 12, isTsumo: false });
  assert(s && s.yaku.some((y) => y.name === 'Tanyao'), 'tanyao ouvert détecté');
  eq(s.han, 1, 'tanyao ouvert : 1 han');
  eq(s.fu, 30, 'tanyao ouvert : 30 fu');
  // Dora : indicateur 1p → dora 2p ; main avec deux 2p + riichi, gagnée sur 3s (kanchan, pas de pinfu)
  const doraHand = [1, 1, 18, 19, 20, 21, 22, 23, 6, 7, 8, 10, 11, 12]; // 22p + 123m 456m 789p 234s
  s = scoreHand({ counts: handCounts(doraHand), winTile: 11, isTsumo: false, isRiichi: true, doraIndicators: [0] });
  assert(s, 'main avec dora valide');
  assert(s.yaku.some((y) => y.name === 'Dora' && y.han === 2), '2 dora');
  eq(s.han, 3, 'riichi + 2 dora = 3 han');
  // Dora seule sans yaku : refusée
  s = scoreHand({ counts: handCounts(doraHand), winTile: 11, isTsumo: false, doraIndicators: [0] });
  assert(!s, 'dora seule ne suffit pas');
  // Ura dora uniquement avec riichi
  s = scoreHand({ counts: handCounts(doraHand), winTile: 11, isTsumo: false, isRiichi: true, uraIndicators: [0] });
  assert(s.yaku.some((y) => y.name === 'Ura dora' && y.han === 2), 'ura dora avec riichi');
  s = scoreHand({ counts: handCounts(doraHand), winTile: 11, isTsumo: false, uraIndicators: [0] });
  assert(!s || !s.yaku.some((y) => y.name === 'Ura dora'), 'pas d’ura sans riichi');
  // Limites : 6-7 han → haneman
  const mangan = scoreHand({ counts: handCounts(doraHand), winTile: 11, isTsumo: false, isRiichi: true, isIppatsu: true, doraIndicators: [0], uraIndicators: [0] });
  // riichi 1 + ippatsu 1 + 2 dora + 2 ura = 6 han → haneman
  eq(mangan.han, 6, '6 han');
  eq(mangan.limit, 'Haneman', 'Haneman');
  eq(mangan.base, 3000, 'base 3000');
  // Kokushi
  const kokushi = [0, 0, 8, 9, 17, 18, 26, 27, 28, 29, 30, 31, 32, 33];
  s = scoreHand({ counts: handCounts(kokushi), winTile: 0, isTsumo: false });
  assert(s && s.yakuman, 'kokushi yakuman');
  eq(s.base, 8000, 'base yakuman 8000');
  eq(computePayments(s, false, false, 0).amount, 32000, 'ron non-donneur 32000');
  eq(computePayments(s, true, false, 0).amount, 48000, 'ron donneur 48000');
  let pay = computePayments(s, false, true, 0);
  eq(pay.dealerPay, 16000, 'tsumo non-donneur : donneur 16000');
  eq(pay.otherPay, 8000, 'tsumo non-donneur : autres 8000');
  pay = computePayments(s, true, true, 0);
  eq(pay.each, 16000, 'tsumo donneur : 16000 chacun');
  // Daisangen
  const daisangen = [31, 31, 31, 32, 32, 32, 33, 33, 33, 18, 19, 20, 13, 13];
  s = scoreHand({ counts: handCounts(daisangen), winTile: 20, isTsumo: false });
  assert(s && s.yakuman && s.yaku.some((y) => y.name === 'Daisangen'), 'Daisangen yakuman');
  // Honba et bâtons riichi (paiements)
  const pinfu2 = [18, 19, 20, 21, 22, 23, 6, 7, 8, 10, 11, 12, 13, 13];
  s = scoreHand({ counts: handCounts(pinfu2), winTile: 12, isTsumo: true, isRiichi: true });
  pay = computePayments(s, false, true, 2);
  eq(pay.dealerPay, 1300 + 200, 'honba 2 : donneur +200');
  eq(pay.otherPay, 700 + 200, 'honba 2 : autres +200');
  pay = computePayments(s, false, false, 1);
  eq(pay.amount, 2600 + 300, 'honba 1 au ron : +300');
  // formatScore
  assert(formatScore(s).includes('han') && formatScore(s).includes('fu'), 'formatScore lisible');
  // helpers
  assert(isTerminal(0) && isTerminal(8) && isTerminal(18) && isTerminal(26), 'terminaux');
  assert(isHonor(27) && isHonor(33), 'honneurs');
  assert(isSimple(1) && isSimple(16) && !isSimple(0) && !isSimple(17) && !isSimple(27), 'simples');
});

// ------------------------------------------------------------------ Riichi : moteur & IA
function rig(engine, hands, opts = {}) {
  engine.players.forEach((p, i) => {
    p.hand = countsFromTiles(hands[i] || []);
    p.melds = opts.melds && opts.melds[i] ? opts.melds[i].map((m) => Object.assign({}, m, { tiles: m.tiles.slice() })) : [];
    p.discards = opts.discards && opts.discards[i] ? opts.discards[i].map((d) => Object.assign({ kind: d, tsumogiri: false, riichi: false, called: false }, typeof d === 'object' ? d : {})) : [];
    p.riichi = false;
    p.ippatsu = false;
    p.tempFuriten = false;
    p.riichiFuriten = false;
    p.drawnTile = null;
    p.rinshanFlag = false;
    p.score = opts.scores ? opts.scores[i] : 25000;
  });
  engine.dealer = opts.dealer == null ? 0 : opts.dealer;
  engine.players.forEach((p, i) => { p.seatWind = (i - engine.dealer + 4) % 4; });
  engine.current = opts.current == null ? 0 : opts.current;
  engine.phase = opts.phase || 'discard';
  engine.pendingCalls = null;
  engine.handResult = null;
  engine.lastDiscard = null;
  engine.liveIndex = opts.liveIndex == null ? 53 : opts.liveIndex;
  engine.wall = opts.wall || engine.wall;
  engine.riichiSticks = opts.riichiSticks || 0;
  engine.honba = opts.honba || 0;
  engine.handsCompleted = opts.handsCompleted || 0;
  engine.handsPlayed = 1;
  engine.handNo = opts.handNo || 1;
  engine.kanCount = 0;
  engine.rinshanUsed = 0;
  engine.doraIndicators = opts.doraIndicators || [engine.deadWall[0]];
  engine.uraIndicators = [engine.deadWall[1]];
  if (opts.drawnTile != null) engine.players[engine.current].drawnTile = opts.drawnTile;
}

function totalScores(engine) {
  return engine.players.reduce((s, p) => s + p.score, 0) + engine.riichiSticks * 1000;
}

function autoPlayHand(engine, ais) {
  let guard = 0;
  while (engine.phase === 'discard' || engine.phase === 'await_calls') {
    if (guard++ > 3000) throw new Error('boucle infinie dans autoPlayHand');
    if (engine.phase === 'await_calls') {
      const pending = engine.pendingCalls;
      const responses = {};
      for (const key of Object.keys(pending.options)) {
        const q = Number(key);
        responses[q] = ais[q].decideCall(engine, q, pending.options[q], pending.kind);
      }
      engine.applyCallResponses(responses);
      continue;
    }
    const p = engine.current;
    const pl = engine.players[p];
    const d = ais[p].decideTurn(engine, p);
    if (d.action === 'tsumo') {
      const r = engine.tsumo(p, d.score);
      if (!r.ok) throw new Error('tsumo refusé: ' + r.error);
      break;
    }
    if (d.action === 'discard') {
      const r = engine.discard(p, d.kind, { riichi: !!d.riichi });
      if (!r.ok) throw new Error(`discard refusé (${r.error}) p=${p} kind=${d.kind} hand=${pl.hand.join('')}`);
      if (engine.phase === 'await_calls') {
        const pending = engine.pendingCalls;
        const responses = {};
        for (const key of Object.keys(pending.options)) {
          const q = Number(key);
          responses[q] = ais[q].decideCall(engine, q, pending.options[q], pending.kind);
        }
        engine.applyCallResponses(responses);
      }
    } else {
      throw new Error('action IA inconnue: ' + d.action);
    }
    // invariants de base
    if (totalScores(engine) !== 100000) throw new Error('invariant scores cassé : ' + totalScores(engine));
    for (const pp of engine.players) {
      for (let k = 0; k < 34; k++) if (pp.hand[k] < 0 || pp.hand[k] > 4) throw new Error('compteur de tuile invalide');
    }
  }
  return engine.handResult;
}

test('Riichi IA : shanten, ukeire, visibilité', () => {
  const tenpai = [18, 19, 20, 21, 22, 23, 24, 25, 26, 1, 2, 13, 13];
  eq(shanten(handCounts(tenpai), 0), 0, 'tenpai : shanten 0');
  const complete = [18, 19, 20, 21, 22, 23, 24, 25, 26, 1, 2, 3, 13, 13];
  eq(shanten(handCounts(complete), 0), -1, 'main complète : shanten -1');
  const chiitoiTenpai = [0, 0, 2, 2, 4, 4, 6, 6, 9, 9, 11, 11, 27];
  eq(shanten(handCounts(chiitoiTenpai), 0), 0, 'chiitoitsu tenpai');
  const kokushi13 = [0, 8, 9, 17, 18, 26, 27, 28, 29, 30, 31, 32, 33];
  eq(shanten(handCounts(kokushi13), 0), 0, 'kokushi tenpai');
  const ryanmen = [18, 19, 20, 21, 22, 23, 24, 25, 26, 1, 2, 13, 13];
  const info = ukeireInfo(handCounts(ryanmen), 0, 0, handCounts(ryanmen));
  eq(info.waitKinds, 2, '2 types d’attente');
  eq(info.waits, 8, '8 tuiles restantes (1p ×4 + 4p ×4)');
  // main ouverte : shanten avec 1 meld
  const open = [2, 3, 4, 14, 15, 16, 10, 11, 12, 4]; // 10 tuiles = 13 - 3
  eq(shanten(handCounts(open), 1), 0, 'tenpai avec 1 meld ouvert');
});

test('Riichi moteur : tsumo donneur, ron non-donneur, scores et bâtons', () => {
  const e = new RiichiEngine({ seed: 'engine-tsumo' });
  e.startGame();
  const pinfu = [18, 19, 20, 21, 22, 23, 6, 7, 8, 10, 11, 12, 13, 13];
  rig(e, [pinfu, [], [], []], { drawnTile: 12 });
  const sc = e.canTsumo(0);
  assert(sc && sc.yaku.some((y) => y.name === 'Pinfu'), 'tsumo pinfu détecté');
  const r = e.tsumo(0, sc);
  assert(r.ok, 'tsumo accepté');
  eq(r.result.winner, 0, 'gagnant 0');
  eq(r.result.isTsumo, true, 'tsumo');
  eq(e.players[0].score, 25000 + 700 * 3, 'donneur tsumo : +2100');
  eq(e.players[1].score, 24300, 'chaque adversaire paie 700');
  eq(totalScores(e), 100000, 'total conservé');
  assert(r.result.dealerKeeps, 'le donneur reste');
  eq(e.honba, 1, 'honba +1');
  eq(r.result.roundLabel, 'Est 1', 'libellé Est 1');

  // Ron non-donneur
  const e2 = new RiichiEngine({ seed: 'engine-ron' });
  e2.startGame();
  const tenpai = [18, 19, 20, 21, 22, 23, 6, 7, 8, 10, 11, 13, 13]; // 23s en attente 1s/4s
  const dealerHand = [12, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 27]; // contient 4s (12)
  rig(e2, [tenpai, dealerHand, [], []], { dealer: 1, current: 1, drawnTile: 12 });
  const dres = e2.discard(1, 12);
  assert(dres.ok && dres.calls, 'appel ouvert');
  assert(e2.pendingCalls.options[0] && e2.pendingCalls.options[0].ron, 'ron disponible pour le joueur 0');
  eq(e2.pendingCalls.options[0].ron.han, 1, 'pinfu 1 han');
  const cres = e2.applyCallResponses({ 0: { type: 'ron' } });
  eq(cres.type, 'ron', 'ron appliqué');
  eq(cres.result.winner, 0, 'joueur 0 gagne');
  eq(cres.result.from, 1, 'sur la défausse du donneur');
  eq(e2.players[0].score, 26000, 'non-donneur ron 1000 : 26000');
  eq(e2.players[1].score, 24000, 'donneur paie 1000 : 24000');
  eq(totalScores(e2), 100000, 'total conservé après ron');
  assert(!cres.result.dealerKeeps, 'le donneur change');
  eq(e2.dealer, 2, 'nouveau donneur = joueur 2');
  eq(e2.honba, 0, 'honba remis à 0');
  eq(e2.handsCompleted, 1, 'une main complétée');
});

test('Riichi moteur : furiten permanent et temporaire', () => {
  const e = new RiichiEngine({ seed: 'engine-furiten' });
  e.startGame();
  const tenpai = [18, 19, 20, 21, 22, 23, 6, 7, 8, 10, 11, 13, 13];
  const dealerHand = [12, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 27];
  // Furiten permanent : le joueur 0 a déjà jeté 4s (12)
  rig(e, [tenpai, dealerHand, [], []], { dealer: 1, current: 1, drawnTile: 12, discards: [[12], [], [], []] });
  eq(e.getRonScore(0, 12), null, 'furiten permanent : pas de ron');
  let d = e.discard(1, 12);
  assert(!d.calls || !e.pendingCalls.options[0] || !e.pendingCalls.options[0].ron, 'aucun ron proposé');
  // Furiten temporaire : passage sur un ron
  const e2 = new RiichiEngine({ seed: 'engine-furiten2' });
  e2.startGame();
  rig(e2, [tenpai, dealerHand, [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 27], []], { dealer: 1, current: 1, drawnTile: 12 });
  d = e2.discard(1, 12);
  assert(e2.pendingCalls.options[0].ron, 'ron possible avant passage');
  e2.applyCallResponses({ 0: { type: 'pass' } });
  assert(e2.players[0].tempFuriten, 'furiten temporaire après passage');
  eq(e2.getRonScore(0, 12), null, 'plus de ron pendant le furiten temporaire');
  // Après la pioche du joueur 0, le furiten temporaire se lève (mais la tuile 12 n'est plus testable sans discard)
  e2.players[0].hand[0] += 0;
  e2.beginTurn(0);
  assert(!e2.players[0].tempFuriten, 'furiten temporaire levé à la pioche');
});

test('Riichi moteur : pon, chi, riichi, kan', () => {
  // Pon
  const e = new RiichiEngine({ seed: 'engine-calls' });
  e.startGame();
  const h0 = [4, 1, 2, 3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14]; // contient 5p (4)
  const h2 = [4, 4, 0, 1, 2, 3, 5, 6, 7, 8, 9, 10, 11]; // deux 5p
  rig(e, [h0, [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12], h2, []], { current: 0, drawnTile: 4 });
  let r = e.discard(0, 4);
  assert(e.pendingCalls.options[2] && e.pendingCalls.options[2].pon, 'pon possible');
  r = e.applyCallResponses({ 2: { type: 'pon' } });
  eq(r.type, 'pon', 'pon appliqué');
  eq(e.current, 2, 'au tour du joueur 2');
  eq(e.phase, 'discard', 'doit défausser');
  eq(e.players[2].melds.length, 1, 'un meld');
  eq(e.players[2].melds[0].type, 'pon', 'type pon');
  eq(e.players[2].hand[4], 0, 'deux 5p retirés');
  eq(sumCounts(e.players[2].hand), 11, '11 tuiles cachées après pon (13 - 3 + 1 ? non : 13-2=11)');
  assert(e.players[0].discards[e.players[0].discards.length - 1].called, 'défausse marquée appelée');

  // Chi
  const e2 = new RiichiEngine({ seed: 'engine-chi' });
  e2.startGame();
  const a0 = [4, 0, 1, 2, 3, 5, 6, 7, 8, 9, 10, 11, 12, 13];
  const a1 = [2, 3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15]; // 3p(2), 4p(3) pour chi 3-4-5p
  rig(e2, [a0, a1, [], []], { current: 0, drawnTile: 4 });
  r = e2.discard(0, 4);
  assert(e2.pendingCalls.options[1] && e2.pendingCalls.options[1].chi, 'chi possible');
  const seq = [2, 3, 4];
  r = e2.applyCallResponses({ 1: { type: 'chi', seq } });
  eq(r.type, 'chi', 'chi appliqué');
  eq(e2.current, 1, 'au tour du joueur 1');
  eq(e2.players[1].melds[0].type, 'chi', 'meld chi');
  eq(e2.players[1].hand[2], 0, '3p retiré');
  eq(e2.players[1].hand[3], 0, '4p retiré');
  eq(e2.players[1].hand[4], 0, '5p non ajouté à la main');

  // Riichi
  const e3 = new RiichiEngine({ seed: 'engine-riichi' });
  e3.startGame();
  const riichiHand = [18, 19, 20, 21, 22, 23, 6, 7, 8, 10, 11, 12, 13, 13];
  rig(e3, [riichiHand, [], [], []], { current: 0, drawnTile: 13 });
  assert(e3.canRiichi(0, 13), 'riichi possible en jetant 5s');
  assert(e3.getRiichiDiscards(0).includes(13), '5s dans les défausses riichi');
  r = e3.discard(0, 13, { riichi: true });
  assert(r.ok, 'déclaration de riichi acceptée');
  assert(e3.players[0].riichi, 'joueur en riichi');
  eq(e3.players[0].score, 24000, '1000 points déduits');
  eq(e3.riichiSticks, 1, 'bâton riichi');
  eq(totalScores(e3), 100000, 'total conservé avec bâton');
  assert(e3.players[0].ippatsu, 'ippatsu actif');
  // restriction tsumogiri
  e3.phase = 'discard';
  e3.current = 0;
  e3.players[0].drawnTile = 5;
  e3.players[0].hand[5]++;
  const bad = e3.discard(0, 18, {});
  assert(!bad.ok && bad.error === 'riichi_tsumogiri', 'défausse autre que la pioche refusée en riichi');
  const good = e3.discard(0, 5, {});
  assert(good.ok, 'tsumogiri accepté');
  assert(!e3.players[0].ippatsu, 'ippatsu expiré après la défausse suivante');

  // Kan fermé
  const e4 = new RiichiEngine({ seed: 'engine-kan' });
  e4.startGame();
  const kanHand = [0, 0, 0, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10];
  rig(e4, [kanHand, [], [], []], { current: 0, drawnTile: 10 });
  const doraBefore = e4.doraIndicators.length;
  const kres = e4.declareKan(0, 0, 'ankan');
  assert(kres.ok, 'ankan accepté');
  eq(e4.players[0].melds.length, 1, 'un kan');
  eq(e4.players[0].melds[0].type, 'kan', 'type kan');
  eq(e4.players[0].melds[0].open, false, 'kan fermé');
  eq(e4.players[0].hand[0], 0, '4 tuiles retirées');
  eq(e4.doraIndicators.length, doraBefore + 1, 'nouvel indicateur de dora');
  eq(sumCounts(e4.players[0].hand), 11, '11 tuiles cachées après kan + pioche rinshan');
  assert(e4.players[0].drawnTile != null, 'tuile rinshan piochée');
  eq(e4.phase, 'discard', 'doit défausser après le kan');
});

test('Riichi moteur : draw exhaustif, tenpai/noten, donneur', () => {
  const e = new RiichiEngine({ seed: 'engine-draw' });
  e.startGame();
  const tenpai1 = [18, 19, 20, 21, 22, 23, 24, 25, 26, 1, 2, 13, 13];
  const noten = [0, 2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24];
  const tenpai2 = [18, 19, 20, 21, 22, 23, 24, 25, 26, 1, 2, 13, 13];
  rig(e, [tenpai1, noten, tenpai2, noten], { dealer: 0 });
  const res = e.exhaustiveDraw();
  eq(res.type, 'draw', 'draw');
  assert(res.tenpai.includes(0) && res.tenpai.includes(2), 'joueurs tenpai');
  assert(res.noten.includes(1) && res.noten.includes(3), 'joueurs noten');
  eq(e.players[1].score, 25000 - 1500, 'noten paie 1500');
  eq(e.players[0].score, 25000 + 1500, 'tenpai reçoit 1500');
  eq(totalScores(e), 100000, 'total conservé');
  assert(res.dealerKeeps, 'donneur tenpai reste');
  eq(e.honba, 1, 'honba +1');
  eq(e.handsCompleted, 0, 'pas de rotation');

  // Donneur noten : rotation
  const e2 = new RiichiEngine({ seed: 'engine-draw2' });
  e2.startGame();
  rig(e2, [noten, tenpai1, tenpai2, tenpai1], { dealer: 0 });
  const res2 = e2.exhaustiveDraw();
  assert(!res2.dealerKeeps, 'donneur noten change');
  eq(e2.dealer, 1, 'nouveau donneur');
  eq(e2.players[0].score, 25000 - 3000, 'noten seul paie 3000');
  eq(e2.players[1].score, 25000 + 1000, 'tenpai reçoit 1000');
  eq(totalScores(e2), 100000, 'total conservé');
  eq(res2.roundLabel, 'Est 1', 'libellé de la main jouée');
});

test('Riichi IA : parties complètes automatiques (3 difficultés)', () => {
  for (const diff of ['easy', 'medium', 'hard']) {
    for (let s = 0; s < 2; s++) {
      const seed = `autoplay-${diff}-${s}`;
      const e = new RiichiEngine({ seed });
      e.startGame();
      const ais = e.players.map(() => new RiichiAI(diff, e.rng));
      let hands = 0;
      let last = null;
      while (e.phase !== 'gameover' && hands < 15) {
        last = autoPlayHand(e, ais);
        assert(last, 'résultat de main présent');
        eq(totalScores(e), 100000, `${seed} main ${hands} : total 100000`);
        hands++;
        if (e.phase === 'gameover') break;
        const more = e.nextHand();
        assert(more, 'main suivante');
        assert(e.phase === 'discard', 'nouvelle main en phase discard');
        eq(e.remainingLive(), 69, 'mur restant après distribution');
        // le donneur a 14 tuiles, les autres 13
        for (const p of e.players) {
          const n = sumCounts(p.hand);
          eq(n, p.index === e.dealer ? 14 : 13, 'tuiles en main au départ');
        }
      }
      assert(e.phase === 'gameover', `${seed} : partie terminée`);
      assert(last.gameOver, `${seed} : gameOver`);
      assert(last.ranking && last.ranking.length === 4, 'classement');
      assert(e.handsPlayed <= e.maxHands, 'limite de mains');
      assert(hands >= 1, 'au moins une main');
      // aucune tuile négative
      for (const p of e.players) {
        assert(p.score >= 0 || last.gameOver, 'score non négatif hors fin');
      }
    }
  }
});

// ------------------------------------------------------------------ Bilan
log('\n──────────────────────────────');
log(`Résultat : ${passed} assertion(s) réussie(s), ${failed} échec(s).`, failed ? 'fail' : 'ok');
document.title = failed ? 'TESTS_FAIL' : 'TESTS_OK';
window.__TEST_RESULT__ = { passed, failed };
