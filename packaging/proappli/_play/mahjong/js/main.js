// Point d'entrée de l'application : navigation, réglages, niveaux, boucle de rendu.
// Tout est en modules ES natifs, sans build ni Node.

import { Progress, starsForAssists, THEME_NAMES } from './core/progress.js';
import { LAYOUTS, getLayout } from './core/layouts.js';
import { todayKey, hashString } from './core/rng.js';
import { AudioEngine } from './audio/audio.js';
import { BackgroundRenderer, BoardRenderer, drawLayoutPreview, drawTilePreview, THEMES } from './render/render.js';
import { SolitaireGameController } from './game-solitaire.js';
import { TutorialController } from './tutorial.js';
import { RiichiGameController, RIICHI_LEVELS } from './riichi-game.js';
import { RiichiRenderer } from './render/riichi-render.js';
import { RiichiTutorialController } from './riichi-tutorial.js';
import { MultiLobbyController } from './multi-lobby.js';
import { OnlineRiichiController } from './riichi-online.js';

const $ = (id) => document.getElementById(id);

const bgCanvas = $('bgCanvas');
const boardCanvas = $('boardCanvas');
const tutorialCanvas = $('tutorialCanvas');
const riichiCanvas = $('riichiCanvas');

const progress = new Progress(window.localStorage);
let settings = progress.settings;
const audio = new AudioEngine(settings);
const bg = new BackgroundRenderer(bgCanvas);
const board = new BoardRenderer(boardCanvas);
const tutoBoard = new BoardRenderer(tutorialCanvas);
const riichiRenderer = new RiichiRenderer(riichiCanvas);

let currentScreen = 'home';
let gameCtrl = null;
let tutoCtrl = null;
let riichiCtrl = null;
let riichiTutoCtrl = null;
let multiCtrl = null;
let onlineCtrl = null;
let toastTimer = null;
let lastTime = 0;
let resultOpts = null;

const app = {
  progress,
  audio,
  board,
  get settings() { return progress.settings; },
  showToast,
  openPause,
  closePause,
  openResult,
  hideResult,
  goLevels,
  goHome,
  startLevel,
  startDaily,
  refreshHomeStats,
  refreshLevels: renderLevels,
  riichiRenderer,
  goRiichiMenu,
  startRiichi,
  submitScore,
  goMultiMenu,
  startOnlineGame,
};

// ------------------------------------------------------------------ PB Games SDK (NOSTR)
const SCORE_BOARDS = {
  solitaire: 'mahjong-solitaire',
  riichi: 'mahjong-riichi',
  multi: 'mahjong-multi',
};

function pb() {
  return (typeof window !== 'undefined' && window.PBGames) ? window.PBGames : null;
}

function escapeHtml(v) {
  return String(v == null ? '' : v).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

async function submitScore(kind, score, extra) {
  const P = pb();
  if (!P || !P.Scores || typeof P.Scores.submit !== 'function') return { ok: false, reason: 'no_sdk' };
  try {
    const canSign = P.hasSigner ? P.hasSigner() : !!(window.nostr && typeof window.nostr.signEvent === 'function');
    if (!canSign) return { ok: false, reason: 'no_signer' };
    let who = null;
    try { who = await P.who(); } catch (e) { who = null; }
    if (!who || !who.pubkey) return { ok: false, reason: 'no_identity' };
    const board = SCORE_BOARDS[kind] || ('mahjong-' + kind);
    const res = await P.Scores.submit(board, Number(score) || 0, Object.assign({ mode: kind }, extra || {}));
    if (res && res.ok) showToast('🏆 Score publié au classement !', 2300);
    return res || { ok: false };
  } catch (e) {
    return { ok: false, error: String(e && e.message ? e.message : e) };
  }
}

let lbBoard = 'mahjong-solitaire';
let lbSeq = 0;

function syncLeaderboardTabs() {
  document.querySelectorAll('.lb-tab').forEach((b) => b.classList.toggle('active', b.dataset.board === lbBoard));
}

function renderLeaderboardIdentity() {
  const el = $('lbIdentity');
  if (!el) return;
  const P = pb();
  if (!P) {
    el.innerHTML = '<span class="lb-hint">SDK PB Games indisponible : classement hors ligne.</span>';
    return;
  }
  let prof = null;
  try { prof = P.profile ? P.profile() : null; } catch (e) { prof = null; }
  const canSign = P.hasSigner ? P.hasSigner() : !!(window.nostr && typeof window.nostr.signEvent === 'function');
  if (prof && prof.pubkey) {
    const av = P.avatarHtml ? P.avatarHtml(prof.pubkey, { picture: prof.picture || '', size: 28 }) : '';
    let np = prof.npub || '';
    if (!np && P.npubEncode) { try { np = P.npubEncode(prof.pubkey); } catch (e) { np = ''; } }
    const short = np && P.npubShort ? P.npubShort(np) : '';
    el.innerHTML = av + `<span class="lb-me"><b>${escapeHtml(prof.name || 'Joueur')}</b><small>${escapeHtml(short)}${canSign ? '' : ' · lecture seule'}</small></span>`;
  } else {
    el.innerHTML = '<span class="lb-hint">👤 Invité — créez votre profil NOSTR dans Private Browser (ou utilisez une extension NIP-07) pour publier vos scores et apparaître au classement.</span>';
  }
}

async function loadLeaderboard(board) {
  const list = $('lbList');
  if (!list) return;
  const seq = ++lbSeq;
  list.innerHTML = '<div class="lb-loading">Chargement du classement…</div>';
  const P = pb();
  if (!P || !P.Scores || typeof P.Scores.top !== 'function') {
    list.innerHTML = '<div class="lb-loading">Classement indisponible (SDK PB Games absent).</div>';
    return;
  }
  try {
    const rows = await P.Scores.top(board, { best: 15 });
    if (seq !== lbSeq) return;
    renderLeaderboardRows(rows || []);
  } catch (e) {
    if (seq !== lbSeq) return;
    list.innerHTML = '<div class="lb-loading">Classement indisponible pour le moment (connexion ou serveur).</div>';
  }
}

function renderLeaderboardRows(rows) {
  const list = $('lbList');
  if (!list) return;
  if (!rows.length) {
    list.innerHTML = '<div class="lb-loading">Aucun score publié pour le moment.<br><span>Terminez une partie avec un profil NOSTR pour ouvrir le classement !</span></div>';
    return;
  }
  const P = pb();
  let myPub = '';
  try { const prof = P && P.profile ? P.profile() : null; myPub = prof && prof.pubkey ? prof.pubkey : ''; } catch (e) { myPub = ''; }
  list.innerHTML = '';
  rows.forEach((r, i) => {
    const row = document.createElement('div');
    row.className = 'lb-row' + (myPub && r.pubkey === myPub ? ' me' : '');
    const av = P && P.avatarHtml ? P.avatarHtml(r.pubkey, { picture: r.picture || '', size: 26 }) : '';
    const rank = i === 0 ? '🥇' : i === 1 ? '🥈' : i === 2 ? '🥉' : String(i + 1);
    const shortNpub = r.npub ? (P.npubShort ? P.npubShort(r.npub) : r.npub) : '';
    row.innerHTML = `<span class="lb-rank">${rank}</span>${av}<span class="lb-who"><b>${escapeHtml(r.name || 'Joueur')}</b><small>${escapeHtml(shortNpub)}</small></span><span class="lb-pts">${escapeHtml(String(r.score))}</span>`;
    list.appendChild(row);
  });
}

function openLeaderboard(board) {
  if (board) lbBoard = board;
  syncLeaderboardTabs();
  renderLeaderboardIdentity();
  $('modalLeaderboard').classList.remove('hidden');
  loadLeaderboard(lbBoard);
}

function closeLeaderboard() {
  $('modalLeaderboard').classList.add('hidden');
  lbSeq++;
}

// ------------------------------------------------------------------ thème & réglages
function applyTheme(name) {
  const theme = THEMES[name] ? name : 'jade';
  document.documentElement.dataset.theme = theme;
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute('content', getComputedStyle(document.documentElement).getPropertyValue('--theme-color').trim() || THEMES[theme].bg1);
  bg.setTheme(theme);
  board.setTheme(theme);
  tutoBoard.setTheme(theme);
  riichiRenderer.setTheme(theme);
  redrawHeroTiles();
  if (currentScreen === 'levels') renderLevels();
  if (currentScreen === 'riichi') renderRiichiMenu();
  if (currentScreen === 'riichi-tutorial' && riichiTutoCtrl) riichiTutoCtrl.render();
}

function applySettings(patch, opts) {
  settings = progress.updateSettings(patch || {});
  audio.applySettings(settings);
  bg.setReducedMotion(settings.reducedMotion);
  document.documentElement.classList.toggle('reduced-motion', !!settings.reducedMotion);
  if (opts && opts.theme) applyTheme(settings.theme);
  syncSettingsUI();
  updateSoundButton();
}

function updateSoundButton() {
  const on = settings.music || settings.sfx;
  const btn = $('btnSound');
  if (btn) {
    btn.textContent = on ? '🔊' : '🔇';
    btn.setAttribute('aria-pressed', on ? 'true' : 'false');
  }
}

function syncSettingsUI() {
  $('setMusic').checked = !!settings.music;
  $('setSfx').checked = !!settings.sfx;
  $('setMusicVol').value = String(Math.round(settings.musicVol * 100));
  $('setSfxVol').value = String(Math.round(settings.sfxVol * 100));
  $('setReducedMotion').checked = !!settings.reducedMotion;
  $('setAssistant').checked = !!settings.assistant;
  document.querySelectorAll('[data-theme-choice]').forEach((b) => {
    b.classList.toggle('active', b.dataset.themeChoice === settings.theme);
  });
}

let settingsPausedGame = false;

function openSettings() {
  syncSettingsUI();
  if (currentScreen === 'game' && gameCtrl && !gameCtrl.finished && !gameCtrl.paused) {
    settingsPausedGame = true;
    gameCtrl.pause();
  }
  $('modalSettings').classList.remove('hidden');
}

function closeSettings() {
  $('modalSettings').classList.add('hidden');
  if (settingsPausedGame) {
    settingsPausedGame = false;
    if (currentScreen === 'game' && gameCtrl && !gameCtrl.finished && gameCtrl.paused) gameCtrl.resume();
  }
}

// ------------------------------------------------------------------ toast
function showToast(msg, ms) {
  const el = $('toast');
  el.textContent = msg;
  el.classList.remove('hidden');
  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add('hidden'), ms || 2600);
}

// ------------------------------------------------------------------ navigation
function setBackVisible(visible) {
  $('btnBack').hidden = !visible;
}

function updateTopbarForScreen(name) {
  if (name === 'home') setBackVisible(false);
  else if (name === 'levels' || name === 'coming' || name === 'riichi' || name === 'riichi-tutorial' || name === 'multi') setBackVisible(true);
  else setBackVisible(false);
}

function showScreen(name) {
  if (currentScreen === 'game' && name !== 'game' && gameCtrl) {
    gameCtrl.destroy();
    gameCtrl = null;
  }
  if (currentScreen === 'tutorial' && name !== 'tutorial' && tutoCtrl) {
    tutoCtrl.destroy();
    tutoCtrl = null;
  }
  if (currentScreen === 'riichi-game' && name !== 'riichi-game') {
    if (riichiCtrl) { riichiCtrl.destroy(); riichiCtrl = null; }
    if (onlineCtrl) { onlineCtrl.destroy(); onlineCtrl = null; }
  }
  if (currentScreen === 'riichi-tutorial' && name !== 'riichi-tutorial' && riichiTutoCtrl) {
    riichiTutoCtrl.destroy();
    riichiTutoCtrl = null;
  }
  if (currentScreen === 'multi' && name !== 'multi' && multiCtrl) {
    multiCtrl.destroy();
    multiCtrl = null;
  }
  document.querySelectorAll('.screen').forEach((s) => s.classList.remove('active'));
  const target = $('screen-' + name);
  if (target) target.classList.add('active');
  currentScreen = name;
  updateTopbarForScreen(name);
  // musique selon l'écran
  if (name === 'home' || name === 'coming' || name === 'multi') audio.setMode('menu');
  else if (name === 'levels') audio.setMode('levels');
  else if (name === 'game') audio.setMode('solitaire');
  else if (name === 'tutorial' || name === 'riichi-tutorial') audio.setMode('tutorial');
  else if (name === 'riichi' || name === 'riichi-game') audio.setMode('riichi');
  if (name === 'home') refreshHomeStats();
  if (name === 'levels') {
    renderLevels();
  }
  if (name === 'riichi') renderRiichiMenu();
  if (name === 'multi') startMultiLobby();
  if (name === 'game' || name === 'tutorial' || name === 'riichi-game') {
    // le canvas vient d'être affiché : on recalcule après le layout
    requestAnimationFrame(() => {
      if (name === 'game') board.resize();
      if (name === 'tutorial') tutoBoard.resize();
      if (name === 'riichi-game') riichiRenderer.resize();
    });
  }
}

function goHome() {
  closeSettings();
  hideResult();
  closePause();
  showScreen('home');
}

function goLevels() {
  hideResult();
  closePause();
  showScreen('levels');
}

function goRiichiMenu() {
  closeSettings();
  hideResult();
  closePause();
  showScreen('riichi');
}

function goBack() {
  if (currentScreen === 'riichi-tutorial') { goRiichiMenu(); return; }
  if (currentScreen === 'riichi') { goHome(); return; }
  if (currentScreen === 'riichi-game') { goHome(); return; }
  if (currentScreen === 'multi') { goHome(); return; }
  if (currentScreen === 'levels' || currentScreen === 'coming') goHome();
  else goHome();
}

// ------------------------------------------------------------------ accueil
function redrawHeroTiles() {
  const theme = progress.settings.theme;
  document.querySelectorAll('.hero-tile').forEach((c) => {
    const kind = Number(c.dataset.kind);
    drawTilePreview(c, Number.isFinite(kind) ? kind : 0, theme);
  });
}

function refreshHomeStats() {
  const el = $('homeStats');
  if (!el) return;
  const completed = progress.completedLevels(LAYOUTS);
  const stars = progress.totalStars();
  const medals = progress.medals(LAYOUTS).filter((m) => m.earned).length;
  const games = progress.data.stats.games;
  const rDone = RIICHI_LEVELS.filter((l) => progress.getRiichiLevel(l.id).stars > 0).length;
  const rStars = progress.riichiTotalStars();
  el.innerHTML = `<span>🗺️ <b>${completed}/${LAYOUTS.length}</b> plateaux</span>` +
    `<span>⭐ <b>${stars}/${LAYOUTS.length * 3}</b> étoiles</span>` +
    `<span>🎴 <b>${rDone}/3</b> niveaux Riichi</span>` +
    `<span>🌟 <b>${rStars}/9</b> étoiles Riichi</span>` +
    `<span>🏅 <b>${medals}/${progress.medals(LAYOUTS).length}</b> médailles</span>` +
    `<span>🎮 <b>${games}</b> partie${games > 1 ? 's' : ''}</span>`;
}

// ------------------------------------------------------------------ plateaux
function dailyInfo() {
  const date = todayKey();
  const layout = LAYOUTS[hashString('layout:' + date) % LAYOUTS.length];
  return { date, layout, seed: 'daily:' + date + ':' + layout.id };
}

function formatTime(sec) {
  const s = Math.max(0, Math.round(sec || 0));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${m}:${String(r).padStart(2, '0')}`;
}

function starString(n) {
  let s = '';
  for (let i = 0; i < 3; i++) s += i < n ? '★' : '☆';
  return s;
}

function renderLevels() {
  const grid = $('levelGrid');
  const theme = progress.settings.theme;
  const totalStars = progress.totalStars();
  $('levelsStars').textContent = `⭐ ${totalStars}/${LAYOUTS.length * 3}`;

  const daily = dailyInfo();
  const dailyRec = progress.data.daily && progress.data.daily.date === daily.date ? progress.data.daily : null;
  $('dailySub').textContent = `${daily.layout.name} · ${daily.layout.count} tuiles · ${daily.date}`;
  $('dailyStars').textContent = dailyRec ? starString(dailyRec.stars) : starString(0);

  grid.innerHTML = '';
  LAYOUTS.forEach((layout, idx) => {
    const unlocked = progress.isUnlocked(layout.id, LAYOUTS);
    const lvl = progress.getLevel(layout.id);
    const card = document.createElement('button');
    card.type = 'button';
    card.className = 'level-card' + (unlocked ? '' : ' locked');
    card.dataset.layout = layout.id;
    card.setAttribute('aria-label', `${layout.name}${unlocked ? '' : ' (verrouillé)'}`);
    card.innerHTML =
      `<canvas class="level-preview" aria-hidden="true"></canvas>` +
      `<div class="level-name"><span>${layout.name}</span><span class="diff-badge">${layout.difficultyLabel}</span></div>` +
      `<div class="level-sub">${layout.subtitle} · ${layout.count} tuiles</div>` +
      `<div class="level-meta"><span class="level-stars">${starString(lvl.stars)}</span>` +
      `<span class="level-best">${lvl.bestScore > 0 ? `Record ${lvl.bestScore}${lvl.bestTime > 0 ? ' · ' + formatTime(lvl.bestTime) : ''}` : (unlocked ? 'À découvrir' : '')}</span></div>` +
      (unlocked ? '' : '<div class="level-lock" aria-hidden="true">🔒</div>');
    card.addEventListener('click', () => {
      if (!unlocked) {
        audio.playSfx('error');
        showToast(`Termine « ${LAYOUTS[idx - 1].name} » pour débloquer ce plateau.`);
        return;
      }
      audio.playSfx('ui');
      startLevel(layout.id);
    });
    grid.appendChild(card);
    const preview = card.querySelector('.level-preview');
    drawLayoutPreview(preview, layout, theme);
  });

  const medalRow = $('medalRow');
  medalRow.innerHTML = '';
  for (const m of progress.medals(LAYOUTS)) {
    const el = document.createElement('div');
    el.className = 'medal' + (m.earned ? ' earned' : '');
    el.title = m.desc;
    el.innerHTML = `<span class="medal-icon" aria-hidden="true">${m.icon}</span><span class="medal-text"><b>${m.name}</b><small>${m.desc}</small></span>`;
    medalRow.appendChild(el);
  }
}

// ------------------------------------------------------------------ partie
function startLevel(layoutId, opts) {
  const layout = getLayout(layoutId);
  if (!layout) return;
  const o = opts || {};
  if (!o.mode && !progress.isUnlocked(layout.id, LAYOUTS)) {
    showToast('Ce plateau est encore verrouillé.');
    return;
  }
  hideResult();
  closePause();
  if (gameCtrl) { gameCtrl.destroy(); gameCtrl = null; }
  if (tutoCtrl) { tutoCtrl.destroy(); tutoCtrl = null; }
  showScreen('game');
  board.resize();
  gameCtrl = new SolitaireGameController(app, layout, o);
  gameCtrl.start();
}

function startDaily() {
  const d = dailyInfo();
  startLevel(d.layout.id, { mode: 'daily', seed: d.seed, dailyDate: d.date });
}

function startTutorial() {
  hideResult();
  closePause();
  if (gameCtrl) { gameCtrl.destroy(); gameCtrl = null; }
  if (tutoCtrl) { tutoCtrl.destroy(); tutoCtrl = null; }
  showScreen('tutorial');
  tutoBoard.resize();
  tutoCtrl = new TutorialController(app, tutoBoard);
  tutoCtrl.start();
}

// ------------------------------------------------------------------ Riichi solo
function renderRiichiMenu() {
  const grid = $('riichiCards');
  if (!grid) return;
  $('riichiStars').textContent = `🎴 ${progress.riichiTotalStars()}/9 étoiles`;
  const tutoBtn = $('btnRiichiTutorial');
  if (tutoBtn) tutoBtn.textContent = progress.data.riichiTutorialDone ? '🎓 Revoir le tutoriel Riichi' : '🎓 Tutoriel Riichi';
  grid.innerHTML = '';
  RIICHI_LEVELS.forEach((lvl, idx) => {
    const unlocked = progress.riichiUnlocked(lvl.id);
    const rec = progress.getRiichiLevel(lvl.id);
    const card = document.createElement('button');
    card.type = 'button';
    card.className = 'riichi-card' + (unlocked ? '' : ' locked');
    card.dataset.level = lvl.id;
    card.setAttribute('aria-label', `${lvl.name} — ${lvl.difficulty}${unlocked ? '' : ' (verrouillé)'}`);
    card.innerHTML =
      `<div class="riichi-card-top"><span class="riichi-card-icon" aria-hidden="true">${lvl.icon}</span><span class="diff-badge">${lvl.difficulty}</span></div>` +
      `<div class="riichi-card-name">${lvl.name}</div>` +
      `<div class="riichi-card-desc">${lvl.desc}</div>` +
      `<div class="level-meta"><span class="level-stars">${starString(rec.stars)}</span>` +
      `<span class="level-best">${rec.bestScore > 0 ? `Record ${rec.bestScore}${rec.bestRank ? ' · ' + rec.bestRank + (rec.bestRank === 1 ? 'er' : 'e') : ''}` : (unlocked ? 'À découvrir' : '')}</span></div>` +
      (unlocked ? '' : '<div class="level-lock" aria-hidden="true">🔒</div>');
    card.addEventListener('click', () => {
      if (!unlocked) {
        audio.playSfx('error');
        showToast(`Termine « ${RIICHI_LEVELS[idx - 1].name} » avec au moins 1 étoile pour débloquer ce niveau.`);
        return;
      }
      audio.playSfx('ui');
      startRiichi(lvl.id);
    });
    grid.appendChild(card);
  });
}

function startRiichi(levelId, opts) {
  const o = opts || {};
  if (!o.force && !progress.riichiUnlocked(levelId)) {
    showToast('Ce niveau est encore verrouillé.');
    return;
  }
  hideResult();
  closePause();
  if (riichiCtrl) { riichiCtrl.destroy(); riichiCtrl = null; }
  showScreen('riichi-game');
  riichiRenderer.resize();
  riichiCtrl = new RiichiGameController(app, Object.assign({}, o, { levelId }));
  riichiCtrl.start();
}

function startRiichiTutorial() {
  hideResult();
  closePause();
  if (riichiTutoCtrl) { riichiTutoCtrl.destroy(); riichiTutoCtrl = null; }
  showScreen('riichi-tutorial');
  riichiTutoCtrl = new RiichiTutorialController(app);
  riichiTutoCtrl.start();
}

// ------------------------------------------------------------------ Multijoueur (NOSTR / PB Games SDK)
function startMultiLobby() {
  if (multiCtrl) { multiCtrl.destroy(); multiCtrl = null; }
  multiCtrl = new MultiLobbyController(app);
  multiCtrl.start();
}

function goMultiMenu() {
  closeSettings();
  hideResult();
  closePause();
  $('modalRiichi').classList.add('hidden');
  showScreen('multi');
}

function startOnlineGame(cfg) {
  if (!cfg || !cfg.net || !cfg.seats) { showToast('Configuration multijoueur invalide.'); return; }
  hideResult();
  closePause();
  if (riichiCtrl) { riichiCtrl.destroy(); riichiCtrl = null; }
  if (onlineCtrl) { onlineCtrl.destroy(); onlineCtrl = null; }
  showScreen('riichi-game');
  riichiRenderer.resize();
  onlineCtrl = new OnlineRiichiController(app, cfg);
  onlineCtrl.start();
}

// ------------------------------------------------------------------ pause
function openPause() {
  if (currentScreen !== 'game' || !gameCtrl || gameCtrl.finished) return;
  gameCtrl.pause();
  $('pauseInfo').textContent = `Partie en pause · ${gameCtrl.layout.name}`;
  $('modalPause').classList.remove('hidden');
}

function closePause() {
  $('modalPause').classList.add('hidden');
  if (currentScreen === 'game' && gameCtrl && !gameCtrl.finished) gameCtrl.resume();
}

// ------------------------------------------------------------------ résultat
function openResult(opts) {
  resultOpts = opts || {};
  const o = resultOpts;
  const starsEl = $('resultStars');
  if (o.stars == null) {
    starsEl.classList.add('hidden');
  } else {
    starsEl.classList.remove('hidden');
    let html = '';
    for (let i = 0; i < 3; i++) html += `<span class="star${i < o.stars ? ' on' : ''}">${i < o.stars ? '★' : '☆'}</span>`;
    starsEl.innerHTML = html;
  }
  $('resultTitle').textContent = o.title || '';
  $('resultSub').textContent = o.sub || '';
  const detailsEl = $('resultDetails');
  detailsEl.innerHTML = '';
  const details = o.details || [];
  if (details.length) {
    detailsEl.classList.remove('hidden');
    detailsEl.style.gridTemplateColumns = `repeat(${Math.min(3, details.length)}, 1fr)`;
    for (const d of details) {
      const el = document.createElement('div');
      el.className = 'result-detail';
      el.innerHTML = `<span>${d.label}</span><b>${d.value}</b>`;
      detailsEl.appendChild(el);
    }
  } else {
    detailsEl.classList.add('hidden');
  }
  $('btnResultNext').classList.toggle('hidden', !o.nextId);
  $('btnResultNext').textContent = o.nextLabel || '➡️ Plateau suivant';
  $('btnResultReplay').classList.toggle('hidden', !o.onReplay);
  $('btnResultLevels').textContent = o.levelsLabel || '🗺️ Plateaux';
  $('modalResult').classList.remove('hidden');
  audio.playSfx('ui');
}

function hideResult() {
  $('modalResult').classList.add('hidden');
  resultOpts = null;
}

$('btnResultNext').addEventListener('click', () => {
  const o = resultOpts;
  hideResult();
  if (o && o.nextId) startLevel(o.nextId);
});

$('btnResultReplay').addEventListener('click', () => {
  const o = resultOpts;
  hideResult();
  if (o && typeof o.onReplay === 'function') o.onReplay();
});

$('btnResultLevels').addEventListener('click', () => {
  const o = resultOpts;
  hideResult();
  if (o && typeof o.onLevels === 'function') o.onLevels();
  else goLevels();
});

// ------------------------------------------------------------------ écran bientôt
const COMING = {
  riichi: {
    icon: '🎴',
    eyebrow: 'En préparation',
    title: 'Solo Riichi',
    text: 'Le vrai mahjong japonais arrive dans une prochaine version : 136 tuiles, yaku, riichi et trois adversaires IA à trois niveaux de difficulté.',
    list: [
      'Moteur complet : pioche, défausse, chi, pon, kan, riichi, ron et tsumo',
      'Yaku, han, fu et comptage des paiements (dora, honba, bâtons riichi)',
      'IA facile, moyenne et difficile — sans vision du mur',
      'Campagne avec étoiles, médailles et déblocages',
      'Tutoriel assistant pas-à-pas et explications de score',
    ],
  },
  multi: {
    icon: '🌐',
    eyebrow: 'En préparation',
    title: 'Multijoueur NOSTR',
    text: 'Jouer à 4 entre amis avec ton identité NOSTR et le PB Games SDK de Private Browser, sans serveur Node.',
    list: [
      'Salons privés par code à 4 joueurs',
      'Authentification NOSTR par défi signé, vérifiée par l’hôte',
      'Transport par relais PHP en polling (compatible Private Browser)',
      'Classements signés avec PBGames.Scores',
      'Zaps uniquement en pourboires optionnels — jamais de pot',
    ],
  },
};

function showComing(kind) {
  const c = COMING[kind] || COMING.riichi;
  $('comingIcon').textContent = c.icon;
  $('comingEyebrow').textContent = c.eyebrow;
  $('comingTitle').textContent = c.title;
  $('comingText').textContent = c.text;
  $('comingList').innerHTML = c.list.map((li) => `<li>${li}</li>`).join('');
  showScreen('coming');
}

// ------------------------------------------------------------------ événements UI
function bindEvents() {
  $('btnHome').addEventListener('click', () => { audio.playSfx('ui'); goHome(); });
  $('btnBack').addEventListener('click', () => { audio.playSfx('ui'); goBack(); });
  $('btnSound').addEventListener('click', () => {
    const on = settings.music || settings.sfx;
    applySettings({ music: !on, sfx: !on });
    audio.unlock();
    audio.playSfx('ui');
    showToast(on ? 'Son coupé' : 'Son activé', 1400);
  });
  $('btnSettings').addEventListener('click', () => { audio.playSfx('ui'); openSettings(); });

  // classement
  $('btnLeaderboard').addEventListener('click', () => { audio.playSfx('ui'); openLeaderboard(); });
  $('btnCloseLeaderboard').addEventListener('click', () => { audio.playSfx('ui'); closeLeaderboard(); });
  $('btnLeaderboardDone').addEventListener('click', () => { audio.playSfx('ui'); closeLeaderboard(); });
  $('modalLeaderboard').addEventListener('click', (e) => { if (e.target === $('modalLeaderboard')) closeLeaderboard(); });
  $('btnRefreshLeaderboard').addEventListener('click', () => { audio.playSfx('ui'); loadLeaderboard(lbBoard); });
  document.querySelectorAll('.lb-tab').forEach((tab) => {
    tab.addEventListener('click', () => {
      audio.playSfx('ui');
      lbBoard = tab.dataset.board;
      syncLeaderboardTabs();
      loadLeaderboard(lbBoard);
    });
  });

  // accueil
  $('btnPlay').addEventListener('click', () => { audio.playSfx('ui'); goLevels(); });
  $('btnDaily').addEventListener('click', () => { audio.playSfx('ui'); startDaily(); });
  $('btnTutorial').addEventListener('click', () => { audio.playSfx('ui'); startTutorial(); });
  $('btnRiichi').addEventListener('click', () => { audio.playSfx('ui'); goRiichiMenu(); });
  $('btnRiichiTutorial').addEventListener('click', () => { audio.playSfx('ui'); startRiichiTutorial(); });
  $('btnMulti').addEventListener('click', () => { audio.playSfx('ui'); goMultiMenu(); });
  $('dailyBanner').addEventListener('click', () => { audio.playSfx('ui'); startDaily(); });

  // bientôt
  $('btnComingBack').addEventListener('click', () => { audio.playSfx('ui'); goBack(); });
  $('btnComingPlay').addEventListener('click', () => { audio.playSfx('ui'); goLevels(); });

  // réglages
  $('btnCloseSettings').addEventListener('click', () => { audio.playSfx('ui'); closeSettings(); });
  $('btnSettingsDone').addEventListener('click', () => { audio.playSfx('ui'); closeSettings(); });
  $('modalSettings').addEventListener('click', (e) => { if (e.target === $('modalSettings')) closeSettings(); });
  document.querySelectorAll('[data-theme-choice]').forEach((btn) => {
    btn.addEventListener('click', () => {
      applySettings({ theme: btn.dataset.themeChoice }, { theme: true });
      audio.playSfx('ui');
    });
  });
  $('setMusic').addEventListener('change', (e) => { applySettings({ music: e.target.checked }); audio.unlock(); audio.playSfx('ui'); });
  $('setSfx').addEventListener('change', (e) => { applySettings({ sfx: e.target.checked }); audio.unlock(); if (e.target.checked) audio.playSfx('ui'); });
  $('setMusicVol').addEventListener('input', (e) => { applySettings({ musicVol: Number(e.target.value) / 100 }); audio.unlock(); });
  $('setSfxVol').addEventListener('input', (e) => { applySettings({ sfxVol: Number(e.target.value) / 100 }); audio.unlock(); });
  $('setSfxVol').addEventListener('change', () => { audio.playSfx('ui'); });
  $('setReducedMotion').addEventListener('change', (e) => { applySettings({ reducedMotion: e.target.checked }); audio.playSfx('ui'); });
  $('setAssistant').addEventListener('change', (e) => { applySettings({ assistant: e.target.checked }); audio.playSfx('ui'); });
  $('btnResetProgress').addEventListener('click', () => {
    let ok = false;
    try { ok = window.confirm('Effacer toute la progression (plateaux, étoiles, médailles, tutoriel) ? Les réglages sont conservés.'); } catch (e) { ok = false; }
    if (!ok) return;
    progress.resetProgress();
    settings = progress.settings;
    refreshHomeStats();
    if (currentScreen === 'levels') renderLevels();
    showToast('Progression réinitialisée.');
    audio.playSfx('ui');
  });

  // pause
  $('btnResume').addEventListener('click', () => { audio.playSfx('ui'); closePause(); });
  $('btnRestartPause').addEventListener('click', () => {
    audio.playSfx('ui');
    closePause();
    if (gameCtrl) gameCtrl.restart();
  });
  $('btnTutoFromPause').addEventListener('click', () => { audio.playSfx('ui'); closePause(); startTutorial(); });
  $('btnQuitPause').addEventListener('click', () => { audio.playSfx('ui'); closePause(); goLevels(); });
  $('modalPause').addEventListener('click', (e) => { if (e.target === $('modalPause')) closePause(); });

  // déblocage audio au premier geste
  const unlock = () => {
    audio.unlock();
    document.removeEventListener('pointerdown', unlock);
    document.removeEventListener('keydown', unlock);
  };
  document.addEventListener('pointerdown', unlock);
  document.addEventListener('keydown', unlock);

  // clavier global
  document.addEventListener('keydown', (e) => {
    const settingsOpen = !$('modalSettings').classList.contains('hidden');
    const resultOpen = !$('modalResult').classList.contains('hidden');
    const pauseOpen = !$('modalPause').classList.contains('hidden');
    const riichiModalOpen = !$('modalRiichi').classList.contains('hidden');
    const lbOpen = !$('modalLeaderboard').classList.contains('hidden');
    if (e.key === 'Escape') {
      if (lbOpen) { closeLeaderboard(); e.preventDefault(); return; }
      if (settingsOpen) { closeSettings(); e.preventDefault(); return; }
      if (pauseOpen) { closePause(); e.preventDefault(); return; }
      if (riichiModalOpen) { e.preventDefault(); return; }
      if (currentScreen === 'game' && !resultOpen && gameCtrl) { openPause(); e.preventDefault(); return; }
      if (currentScreen === 'tutorial' && tutoCtrl) { tutoCtrl.onKey(e); return; }
      if (currentScreen === 'riichi' || currentScreen === 'riichi-tutorial' || currentScreen === 'multi') { goBack(); e.preventDefault(); return; }
      if (currentScreen === 'levels' || currentScreen === 'coming') { goBack(); e.preventDefault(); return; }
    }
    if (settingsOpen || resultOpen || pauseOpen || riichiModalOpen || lbOpen) return;
    if (currentScreen === 'riichi-game' && riichiCtrl) { riichiCtrl.onKey(e); return; }
    if (currentScreen === 'riichi-game' && onlineCtrl) { onlineCtrl.onKey(e); return; }
    if (currentScreen === 'game' && gameCtrl) gameCtrl.onKey(e);
    else if (currentScreen === 'tutorial' && tutoCtrl) tutoCtrl.onKey(e);
  });

  // redimensionnement
  let resizeTimer = null;
  const onResize = () => {
    bg.resize();
    if (currentScreen === 'game' && gameCtrl) board.resize();
    if (currentScreen === 'tutorial' && tutoCtrl) tutoBoard.resize();
    if (currentScreen === 'riichi-game' && (riichiCtrl || onlineCtrl)) riichiRenderer.resize();
    redrawHeroTiles();
    if (currentScreen === 'levels') {
      // redessine les aperçus après stabilisation
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(() => renderLevels(), 120);
    }
  };
  window.addEventListener('resize', onResize);
  window.addEventListener('orientationchange', () => setTimeout(onResize, 200));

  if (typeof ResizeObserver !== 'undefined') {
    const ro = new ResizeObserver(() => {
      if (currentScreen === 'game' && gameCtrl) board.resize();
      if (currentScreen === 'tutorial' && tutoCtrl) tutoBoard.resize();
      if (currentScreen === 'riichi-game' && (riichiCtrl || onlineCtrl)) riichiRenderer.resize();
    });
    ro.observe($('boardWrap'));
    ro.observe($('tutoWrap'));
    ro.observe($('riichiWrap'));
  }
}

// ------------------------------------------------------------------ boucle de rendu
function frame(now) {
  const dt = Math.min(0.05, Math.max(0, (now - lastTime) / 1000));
  lastTime = now;
  bg.draw(now, dt);
  if (currentScreen === 'game' && gameCtrl) gameCtrl.draw(now, dt);
  else if (currentScreen === 'tutorial' && tutoCtrl) tutoCtrl.draw(now, dt);
  else if (currentScreen === 'riichi-game' && riichiCtrl) riichiCtrl.draw(now, dt);
  else if (currentScreen === 'riichi-game' && onlineCtrl) onlineCtrl.draw(now, dt);
  requestAnimationFrame(frame);
}

// ------------------------------------------------------------------ démarrage
function init() {
  document.documentElement.dataset.theme = settings.theme;
  bg.setReducedMotion(settings.reducedMotion);
  document.documentElement.classList.toggle('reduced-motion', !!settings.reducedMotion);
  bg.setTheme(settings.theme);
  board.setTheme(settings.theme);
  tutoBoard.setTheme(settings.theme);
  riichiRenderer.setTheme(settings.theme);
  bindEvents();
  syncSettingsUI();
  updateSoundButton();
  refreshHomeStats();
  redrawHeroTiles();
  showScreen('home');
  requestAnimationFrame(frame);
  // prêt pour les tests / intégration PBGames plus tard
  window.__MAHJONG__ = {
    app, progress, audio, bg, board, riichiRenderer,
    getGame: () => gameCtrl,
    getTutorial: () => tutoCtrl,
    getRiichi: () => riichiCtrl,
    getRiichiTutorial: () => riichiTutoCtrl,
    getMulti: () => multiCtrl,
    getOnline: () => onlineCtrl,
  };
}

init();
