// Sauvegarde locale, réglages, progression (étoiles, médailles, déblocages).
// Tout est stocké dans localStorage, sans réseau.

export const SAVE_KEY = 'mahjong.save.v1';

export const DEFAULT_SETTINGS = Object.freeze({
  music: true,
  sfx: true,
  musicVol: 0.5,
  sfxVol: 0.7,
  theme: 'jade',
  reducedMotion: false,
  assistant: true,
});

export const THEME_NAMES = ['jade', 'night', 'sakura'];

export const RIICHI_LEVELS = ['easy', 'medium', 'hard'];

function defaultSave() {
  return {
    version: 1,
    settings: Object.assign({}, DEFAULT_SETTINGS),
    levels: {},
    stats: { wins: 0, games: 0, pairs: 0, hints: 0, undos: 0, shuffles: 0, time: 0 },
    daily: {},
    tutorialDone: false,
    riichiTutorialDone: false,
    riichi: {
      levels: {},
      stats: { games: 0, wins: 0, hands: 0, riichiWins: 0 },
    },
  };
}

function sanitizeRiichiLevel(v) {
  const o = v && typeof v === 'object' ? v : {};
  return {
    stars: Math.max(0, Math.min(3, Math.floor(Number(o.stars) || 0))),
    bestScore: Math.max(0, Math.floor(Number(o.bestScore) || 0)),
    bestRank: Math.max(0, Math.min(4, Math.floor(Number(o.bestRank) || 0))),
  };
}

function sanitizeRiichi(v) {
  const base = { levels: {}, stats: { games: 0, wins: 0, hands: 0, riichiWins: 0 } };
  if (!v || typeof v !== 'object') return base;
  if (v.levels && typeof v.levels === 'object') {
    for (const id of RIICHI_LEVELS) {
      if (v.levels[id]) base.levels[id] = sanitizeRiichiLevel(v.levels[id]);
    }
  }
  if (v.stats && typeof v.stats === 'object') {
    for (const k of Object.keys(base.stats)) {
      const n = Number(v.stats[k]);
      base.stats[k] = Number.isFinite(n) && n >= 0 ? n : 0;
    }
  }
  return base;
}

function sanitizeSettings(s) {
  const out = Object.assign({}, DEFAULT_SETTINGS);
  if (!s || typeof s !== 'object') return out;
  out.music = s.music !== false;
  out.sfx = s.sfx !== false;
  out.musicVol = clamp01(Number(s.musicVol));
  out.sfxVol = clamp01(Number(s.sfxVol));
  out.theme = THEME_NAMES.includes(s.theme) ? s.theme : 'jade';
  out.reducedMotion = !!s.reducedMotion;
  out.assistant = s.assistant !== false;
  return out;
}

function clamp01(n) {
  if (!Number.isFinite(n)) return 0.5;
  return Math.max(0, Math.min(1, n));
}

function sanitizeLevel(v) {
  const o = v && typeof v === 'object' ? v : {};
  return {
    stars: Math.max(0, Math.min(3, Math.floor(Number(o.stars) || 0))),
    bestScore: Math.max(0, Math.floor(Number(o.bestScore) || 0)),
    bestTime: Math.max(0, Number(o.bestTime) || 0),
  };
}

/** Étoiles gagnées selon le nombre d'aides utilisées (indices + annulations + mélanges). */
export function starsForAssists(assists) {
  if (assists <= 0) return 3;
  if (assists <= 2) return 2;
  return 1;
}

export class Progress {
  constructor(storage) {
    this.storage = storage || null;
    this.data = defaultSave();
    this.load();
  }

  load() {
    const base = defaultSave();
    try {
      const raw = this.storage ? this.storage.getItem(SAVE_KEY) : null;
      if (!raw) { this.data = base; return this.data; }
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== 'object') { this.data = base; return this.data; }
      base.settings = sanitizeSettings(parsed.settings);
      base.tutorialDone = !!parsed.tutorialDone;
      base.riichiTutorialDone = !!parsed.riichiTutorialDone;
      if (parsed.levels && typeof parsed.levels === 'object') {
        for (const [id, v] of Object.entries(parsed.levels)) base.levels[id] = sanitizeLevel(v);
      }
      if (parsed.stats && typeof parsed.stats === 'object') {
        for (const k of Object.keys(base.stats)) {
          const n = Number(parsed.stats[k]);
          base.stats[k] = Number.isFinite(n) && n >= 0 ? n : 0;
        }
      }
      if (parsed.daily && typeof parsed.daily === 'object') {
        base.daily = {
          date: String(parsed.daily.date || ''),
          stars: Math.max(0, Math.min(3, Math.floor(Number(parsed.daily.stars) || 0))),
          bestScore: Math.max(0, Math.floor(Number(parsed.daily.bestScore) || 0)),
          bestTime: Math.max(0, Number(parsed.daily.bestTime) || 0),
        };
      }
      base.riichi = sanitizeRiichi(parsed.riichi);
      this.data = base;
    } catch (e) {
      this.data = base;
    }
    return this.data;
  }

  save() {
    try {
      if (this.storage) this.storage.setItem(SAVE_KEY, JSON.stringify(this.data));
    } catch (e) { /* quota / stockage refusé : on continue en mémoire */ }
  }

  get settings() {
    return this.data.settings;
  }

  updateSettings(patch) {
    this.data.settings = sanitizeSettings(Object.assign({}, this.data.settings, patch || {}));
    this.save();
    return this.data.settings;
  }

  getLevel(id) {
    return this.data.levels[id] || { stars: 0, bestScore: 0, bestTime: 0 };
  }

  /** Un plateau est débloqué s'il est le premier ou si le précédent a au moins 1 étoile. */
  isUnlocked(layoutId, layouts) {
    const idx = layouts.findIndex((l) => l.id === layoutId);
    if (idx <= 0) return true;
    const prev = layouts[idx - 1];
    return this.getLevel(prev.id).stars >= 1;
  }

  nextLevelId(layoutId, layouts) {
    const idx = layouts.findIndex((l) => l.id === layoutId);
    if (idx < 0 || idx + 1 >= layouts.length) return null;
    const next = layouts[idx + 1];
    return this.isUnlocked(next.id, layouts) ? next.id : null;
  }

  /** Enregistre le résultat d'un niveau (garde les meilleurs scores/temps). */
  recordLevel(id, result) {
    const cur = this.getLevel(id);
    const stars = Math.max(cur.stars, Math.max(0, Math.min(3, Math.floor(result.stars || 0))));
    const bestScore = Math.max(cur.bestScore, Math.floor(result.score || 0));
    const t = Number(result.time);
    const bestTime = cur.bestTime > 0 ? (Number.isFinite(t) && t > 0 ? Math.min(cur.bestTime, t) : cur.bestTime) : (Number.isFinite(t) && t > 0 ? t : 0);
    this.data.levels[id] = { stars, bestScore, bestTime };
    this.save();
    return this.data.levels[id];
  }

  recordGame({ won, pairs, hints, undos, shuffles, time }) {
    const s = this.data.stats;
    s.games += 1;
    if (won) s.wins += 1;
    s.pairs += Math.max(0, Math.floor(pairs || 0));
    s.hints += Math.max(0, Math.floor(hints || 0));
    s.undos += Math.max(0, Math.floor(undos || 0));
    s.shuffles += Math.max(0, Math.floor(shuffles || 0));
    s.time += Math.max(0, Number(time) || 0);
    this.save();
  }

  recordDaily(date, result) {
    const cur = this.data.daily && this.data.daily.date === date ? this.data.daily : { date, stars: 0, bestScore: 0, bestTime: 0 };
    cur.stars = Math.max(cur.stars, Math.max(0, Math.min(3, Math.floor(result.stars || 0))));
    cur.bestScore = Math.max(cur.bestScore, Math.floor(result.score || 0));
    const t = Number(result.time);
    if (Number.isFinite(t) && t > 0) cur.bestTime = cur.bestTime > 0 ? Math.min(cur.bestTime, t) : t;
    this.data.daily = cur;
    this.save();
    return cur;
  }

  totalStars() {
    return Object.values(this.data.levels).reduce((sum, l) => sum + (l.stars || 0), 0);
  }

  completedLevels(layouts) {
    return layouts.filter((l) => this.getLevel(l.id).stars > 0).length;
  }

  markTutorialDone() {
    this.data.tutorialDone = true;
    this.save();
  }

  markRiichiTutorialDone() {
    this.data.riichiTutorialDone = true;
    this.save();
  }

  // ------------------------------------------------------------------ Riichi
  getRiichiLevel(id) {
    return (this.data.riichi && this.data.riichi.levels[id]) || { stars: 0, bestScore: 0, bestRank: 0 };
  }

  riichiUnlocked(id) {
    if (id === 'easy') return true;
    if (id === 'medium') return this.getRiichiLevel('easy').stars >= 1;
    if (id === 'hard') return this.getRiichiLevel('medium').stars >= 1;
    return false;
  }

  riichiTotalStars() {
    return RIICHI_LEVELS.reduce((s, id) => s + this.getRiichiLevel(id).stars, 0);
  }

  recordRiichi(id, result) {
    if (!RIICHI_LEVELS.includes(id)) return null;
    const cur = this.getRiichiLevel(id);
    const stars = Math.max(cur.stars, Math.max(0, Math.min(3, Math.floor(result.stars || 0))));
    const bestScore = Math.max(cur.bestScore, Math.floor(result.score || 0));
    const r = Math.floor(result.rank || 0);
    const bestRank = cur.bestRank > 0 ? (r > 0 ? Math.min(cur.bestRank, r) : cur.bestRank) : (r > 0 ? r : 0);
    const lvl = { stars, bestScore, bestRank };
    this.data.riichi.levels[id] = lvl;
    this.save();
    return lvl;
  }

  recordRiichiGame({ won, hands, riichiWin }) {
    const s = this.data.riichi.stats;
    s.games += 1;
    if (won) s.wins += 1;
    s.hands += Math.max(0, Math.floor(hands || 0));
    if (riichiWin) s.riichiWins += 1;
    this.save();
  }

  medals(layouts) {
    const levels = layouts || [];
    const completed = levels.length ? this.completedLevels(levels) : Object.values(this.data.levels).filter((l) => l.stars > 0).length;
    const totalStars = this.totalStars();
    const hasThree = Object.values(this.data.levels).some((l) => l.stars >= 3);
    const daily3 = this.data.daily && this.data.daily.stars >= 3;
    const stats = this.data.stats;
    const r = this.data.riichi || { levels: {}, stats: {} };
    const rl = r.levels || {};
    const rs = r.stats || {};
    const riichiDone = RIICHI_LEVELS.every((id) => (rl[id] && rl[id].stars >= 1));
    const hard3 = rl.hard && rl.hard.stars >= 3;
    const defs = [
      { id: 'premier_pas', icon: '🌱', name: 'Premier pas', desc: 'Gagner une première partie', earned: stats.wins >= 1 },
      { id: 'sans_faute', icon: '✨', name: 'Sans faute', desc: 'Réussir un niveau avec 3 étoiles', earned: hasThree },
      { id: 'collectionneur', icon: '🗺️', name: 'Collectionneur', desc: 'Terminer les 6 plateaux', earned: levels.length > 0 && completed >= levels.length },
      { id: 'etoile_or', icon: '🌟', name: 'Étoile d’or', desc: 'Cumuler 15 étoiles', earned: totalStars >= 15 },
      { id: 'marathonien', icon: '🏮', name: 'Marathonien', desc: 'Gagner 10 parties', earned: stats.wins >= 10 },
      { id: 'roi_du_jour', icon: '👑', name: 'Roi du jour', desc: 'Réussir le défi du jour avec 3 étoiles', earned: !!daily3 },
      { id: 'riichi_entree', icon: '🎴', name: 'Entrée en scène', desc: 'Remporter une partie de Riichi', earned: (rs.wins || 0) >= 1 },
      { id: 'riichi_eleve', icon: '🎓', name: 'Élève appliqué', desc: 'Terminer le tutoriel Riichi', earned: !!this.data.riichiTutorialDone },
      { id: 'riichi_tournoi', icon: '🏆', name: 'Tournoi complet', desc: 'Terminer les 3 niveaux Riichi', earned: riichiDone },
      { id: 'riichi_roi', icon: '👑', name: 'Roi du Riichi', desc: '3 étoiles au niveau Expert', earned: !!hard3 },
    ];
    return defs;
  }

  resetProgress() {
    const settings = this.data.settings;
    this.data = defaultSave();
    this.data.settings = settings;
    this.save();
  }

  resetAll() {
    this.data = defaultSave();
    this.save();
  }
}

export { defaultSave };
