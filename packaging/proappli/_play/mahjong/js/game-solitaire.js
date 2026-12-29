// Contrôleur de partie de mahjong solitaire : entrées, HUD, score, effets, résultats.

import { SolitaireEngine, isFree } from './core/solitaire.js';
import { tileName, KINDS } from './core/tiles.js';
import { LAYOUTS } from './core/layouts.js';
import { starsForAssists } from './core/progress.js';

const $ = (id) => document.getElementById(id);

function formatTime(sec) {
  const s = Math.max(0, Math.round(sec || 0));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${m}:${String(r).padStart(2, '0')}`;
}

function vibrate(pattern) {
  try {
    if (navigator.userActivation && !navigator.userActivation.hasBeenActive) return;
    if (navigator.vibrate) navigator.vibrate(pattern);
  } catch (e) { /* ignore */ }
}

export class SolitaireGameController {
  constructor(app, layout, opts) {
    this.app = app;
    this.layout = layout;
    this.opts = opts || {};
    this.mode = this.opts.mode || 'level';
    this.dailyDate = this.opts.dailyDate || null;
    this.seed = this.opts.seed;
    this.renderer = app.board;

    this.engine = null;
    this.finished = false;
    this.paused = false;
    this.destroyed = false;

    this.score = 0;
    this.combo = 0;
    this.lastMatchAt = 0;
    this.startPerf = 0;
    this.pauseStart = 0;
    this.pausedTotal = 0;
    this.finalElapsed = 0;

    this.hintTimer = null;
    this.coachTimer = null;
    this.timerId = null;
    this.resultTimer = null;
    this.kbdId = null;
    this.pulseShuffle = false;

    // Handlers liés (pour pouvoir les retirer proprement)
    this._onPointerDown = this.onPointerDown.bind(this);
    this._onPointerMove = this.onPointerMove.bind(this);
    this._onPointerLeave = this.onPointerLeave.bind(this);
    this._onContextMenu = (e) => e.preventDefault();
    this._onHint = () => this.hint();
    this._onUndo = () => this.undo();
    this._onShuffle = () => this.shuffle();
    this._onRestart = () => this.restart();
    this._onPause = () => this.app.openPause();
  }

  start() {
    const { layout, renderer } = this;
    this.engine = SolitaireEngine.newGame(layout, { seed: this.seed, maxShuffles: 3 });
    renderer.setLayout(layout);
    renderer.setTiles(this.engine.tiles);
    renderer.setSelected(null);
    renderer.setHint([]);
    renderer.setHover(null);
    renderer.setCursor(null);

    $('gameTitle').textContent = layout.name;
    $('gameSub').textContent = this.mode === 'daily'
      ? `Défi du jour · ${this.dailyDate || ''}`
      : `${layout.difficultyLabel} · ${layout.count} tuiles · ${layout.subtitle}`;
    $('hudTime').textContent = '0:00';
    $('hudScore').textContent = '0';
    $('hudPairs').textContent = `0/${layout.pairs}`;
    $('hudCombo').textContent = '×1';
    $('comboStat').classList.remove('active');
    $('shuffleCount').textContent = String(this.engine.shufflesLeft);

    this.startPerf = performance.now();
    this.pausedTotal = 0;
    this.finalElapsed = 0;

    // Écouteurs canvas
    const canvas = $('boardCanvas');
    canvas.addEventListener('pointerdown', this._onPointerDown);
    canvas.addEventListener('pointermove', this._onPointerMove);
    canvas.addEventListener('pointerleave', this._onPointerLeave);
    canvas.addEventListener('contextmenu', this._onContextMenu);

    // Boutons
    $('btnHint').addEventListener('click', this._onHint);
    $('btnUndo').addEventListener('click', this._onUndo);
    $('btnShuffle').addEventListener('click', this._onShuffle);
    $('btnNew').addEventListener('click', this._onRestart);
    $('btnPause').addEventListener('click', this._onPause);

    this.timerId = setInterval(() => {
      if (!this.paused && !this.finished && !this.destroyed) {
        $('hudTime').textContent = formatTime(this.getElapsed());
      }
    }, 200);

    this.updateHud();
    this.hideTooltip();

    if (this.app.settings.assistant) {
      this.showCoach('Sélectionne deux tuiles identiques libres. Une tuile est libre si rien ne la recouvre et si elle n’est pas coincée entre deux voisins.', 5200);
    }
  }

  replayOpts() {
    if (this.mode === 'daily') return { mode: 'daily', seed: this.seed, dailyDate: this.dailyDate };
    return { mode: 'level' };
  }

  restart() {
    if (this.destroyed) return;
    this.app.startLevel(this.layout.id, this.replayOpts());
  }

  getElapsed() {
    if (this.finished) return this.finalElapsed;
    const now = performance.now();
    const runningPause = this.paused ? now - this.pauseStart : 0;
    return Math.max(0, (now - this.startPerf - this.pausedTotal - runningPause) / 1000);
  }

  pause() {
    if (this.finished || this.paused) return;
    this.paused = true;
    this.pauseStart = performance.now();
    this.hideTooltip();
    this.renderer.setHover(null);
  }

  resume() {
    if (!this.paused) return;
    const now = performance.now();
    this.pausedTotal += now - this.pauseStart;
    this.paused = false;
  }

  // ------------------------------------------------------------------ HUD & messages
  updateHud() {
    const e = this.engine;
    if (!e) return;
    $('hudScore').textContent = String(this.score);
    $('hudPairs').textContent = `${this.layout.pairs - e.remainingPairs}/${this.layout.pairs}`;
    $('hudCombo').textContent = `×${Math.max(1, this.combo)}`;
    $('comboStat').classList.toggle('active', this.combo >= 2);
    $('shuffleCount').textContent = String(e.shufflesLeft);
    const blocked = this.finished || this.paused;
    $('btnHint').disabled = blocked;
    $('btnUndo').disabled = blocked || e.undoStack.length === 0;
    $('btnShuffle').disabled = blocked || e.shufflesLeft <= 0;
    $('btnNew').disabled = false;
    $('btnPause').disabled = this.finished;
  }

  showCoach(text, ms) {
    if (!this.app.settings.assistant) return;
    const el = $('coach');
    $('coachText').textContent = text;
    el.classList.remove('hidden');
    if (this.coachTimer) clearTimeout(this.coachTimer);
    this.coachTimer = setTimeout(() => el.classList.add('hidden'), ms || 3600);
  }

  hideCoach() {
    if (this.coachTimer) { clearTimeout(this.coachTimer); this.coachTimer = null; }
    $('coach').classList.add('hidden');
  }

  showTooltip(id) {
    const tip = $('tooltip');
    if (id == null || this.paused || this.finished) { this.hideTooltip(); return; }
    const tile = this.engine.getTile(id);
    if (!tile) { this.hideTooltip(); return; }
    const r = this.renderer.tileRect(tile);
    tip.textContent = tileName(tile.kind);
    tip.style.left = Math.max(46, Math.min(this.renderer.w - 46, r.x + r.w / 2)) + 'px';
    tip.style.top = Math.max(20, r.y) + 'px';
    tip.classList.remove('hidden');
  }

  hideTooltip() {
    $('tooltip').classList.add('hidden');
  }

  // ------------------------------------------------------------------ entrées pointeur / clavier
  onPointerDown(ev) {
    if (this.finished || this.paused) return;
    if (!$('modalResult').classList.contains('hidden') || !$('modalPause').classList.contains('hidden') || !$('modalSettings').classList.contains('hidden')) return;
    if (ev.button != null && ev.button !== 0) return;
    const id = this.renderer.hitTest(ev.clientX, ev.clientY);
    if (id == null) return;
    ev.preventDefault();
    this.handleTileClick(id);
  }

  onPointerMove(ev) {
    if (this.finished || this.paused) { this.renderer.setHover(null); this.hideTooltip(); return; }
    const id = this.renderer.hitTest(ev.clientX, ev.clientY);
    if (id !== this.renderer.hoverId) {
      this.renderer.setHover(id);
      if (id != null) this.showTooltip(id);
      else this.hideTooltip();
    } else if (id != null) {
      this.showTooltip(id);
    }
  }

  onPointerLeave() {
    this.renderer.setHover(null);
    this.hideTooltip();
  }

  onKey(ev) {
    if (this.destroyed || this.finished) return;
    if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
    const tag = (ev.target && ev.target.tagName) || '';
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
    if (tag === 'BUTTON' && (ev.key === ' ' || ev.key === 'Enter')) return;
    const k = ev.key;
    const lower = k.length === 1 ? k.toLowerCase() : k;
    if (lower === 'h') { ev.preventDefault(); this.hint(); return; }
    if (lower === 'u') { ev.preventDefault(); this.undo(); return; }
    if (lower === 's') { ev.preventDefault(); this.shuffle(); return; }
    if (lower === 'p') { ev.preventDefault(); this.app.openPause(); return; }
    if (k === 'ArrowLeft' || k === 'ArrowRight' || k === 'ArrowUp' || k === 'ArrowDown') {
      ev.preventDefault();
      this.moveCursor(k);
      return;
    }
    if (k === 'Enter' || k === ' ') {
      if (this.kbdId != null) {
        ev.preventDefault();
        const id = this.kbdId;
        this.handleTileClick(id);
      }
    }
  }

  moveCursor(dir) {
    if (this.paused || this.finished) return;
    const free = this.engine.freeTiles();
    if (!free.length) return;
    const cur = this.kbdId != null ? this.engine.getTile(this.kbdId) : null;
    if (!cur || cur.removed || !isFree(cur, this.engine.tiles)) {
      const first = free.slice().sort((a, b) => (a.y - b.y) || (a.x - b.x))[0];
      this.kbdId = first.id;
      this.renderer.setCursor(this.kbdId);
      return;
    }
    let best = null;
    let bestScore = Infinity;
    for (const t of free) {
      if (t.id === cur.id) continue;
      const dx = t.x - cur.x;
      const dy = (t.y - cur.y) * 1.3;
      let primary = 0, secondary = 0;
      if (dir === 'ArrowLeft') { if (dx >= -0.01) continue; primary = -dx; secondary = Math.abs(dy); }
      else if (dir === 'ArrowRight') { if (dx <= 0.01) continue; primary = dx; secondary = Math.abs(dy); }
      else if (dir === 'ArrowUp') { if (dy >= -0.01) continue; primary = -dy; secondary = Math.abs(dx); }
      else { if (dy <= 0.01) continue; primary = dy; secondary = Math.abs(dx); }
      const score = primary * 3 + secondary + (Math.abs(t.z - cur.z) * 0.2);
      if (score < bestScore) { bestScore = score; best = t; }
    }
    if (best) {
      this.kbdId = best.id;
      this.renderer.setCursor(this.kbdId);
      this.showTooltip(best.id);
    }
  }

  // ------------------------------------------------------------------ actions de jeu
  clearHint() {
    if (this.hintTimer) { clearTimeout(this.hintTimer); this.hintTimer = null; }
    this.renderer.setHint([]);
  }

  handleTileClick(id) {
    if (this.finished || this.paused || this.destroyed) return;
    this.clearHint();
    const res = this.engine.select(id);
    switch (res.type) {
      case 'blocked':
        this.app.audio.playSfx('error');
        this.renderer.shakeTile(id);
        this.showCoach('Cette tuile est bloquée : elle est recouverte ou coincée entre deux voisins.', 3200);
        break;
      case 'selected':
        this.hideCoach();
        this.app.audio.playSfx('select');
        this.renderer.setSelected(res.tile.id);
        this.kbdId = res.tile.id;
        this.renderer.setCursor(null);
        break;
      case 'deselected':
        this.app.audio.playSfx('ui');
        this.renderer.setSelected(null);
        break;
      case 'mismatch':
        this.app.audio.playSfx('error');
        this.renderer.shakeTile(id);
        this.renderer.setSelected(res.tile.id);
        this.combo = 0;
        this.updateHud();
        this.showCoach('Ces deux tuiles ne vont pas ensemble. Les fleurs vont avec les fleurs, les saisons avec les saisons.', 3200);
        break;
      case 'matched':
        this.hideCoach();
        this.renderer.setSelected(null);
        this.handleMatch(res.pair, res.won);
        break;
      default:
        break;
    }
  }

  handleMatch(pair, won) {
    const now = performance.now();
    if (this.lastMatchAt && now - this.lastMatchAt < 4500) this.combo = Math.min(9, this.combo + 1);
    else this.combo = 1;
    this.lastMatchAt = now;
    const mult = Math.min(5, 1 + (this.combo - 1) * 0.25);
    this.score += Math.round(100 * mult);

    const th = this.renderer.theme;
    const colors = [th.gold, '#ffd27a', '#ffffff', th.tileTop];
    const reduced = !!this.app.settings.reducedMotion;
    for (const tile of pair) {
      const c = this.renderer.tileCenter(tile);
      this.renderer.addGhost(tile);
      if (!reduced) this.renderer.spawnBurst(c.x, c.y, colors, this.combo >= 3 ? 20 : 14, { speed: 120, up: 50, gravity: 160, life: 0.8, size: 4.2 });
    }
    this.app.audio.playSfx('match', { combo: this.combo });
    vibrate(this.combo >= 3 ? [10, 20, 10] : 10);

    if (this.kbdId === pair[0].id || this.kbdId === pair[1].id) {
      this.kbdId = null;
      this.renderer.setCursor(null);
    }
    this.hideTooltip();
    this.updateHud();

    if (won) {
      this.finish(true);
      return;
    }
    if (this.engine.isStuck()) {
      if (this.engine.shufflesLeft > 0) {
        this.showCoach('Plus aucun coup libre ! Utilise « Mélanger » pour redistribuer les tuiles restantes.', 4200);
        this.app.showToast('Plus aucun coup : pense à mélanger !', 2800);
      } else {
        this.finish(false);
      }
    }
  }

  hint() {
    if (this.finished || this.paused) return;
    this.clearHint();
    const pair = this.engine.useHint();
    if (!pair) {
      this.app.audio.playSfx('error');
      this.app.showToast('Aucune paire libre pour le moment. Essaie de mélanger ou d’annuler.');
      return;
    }
    this.score = Math.max(0, this.score - 20);
    this.combo = 0;
    this.renderer.setHint(pair.map((t) => t.id));
    this.app.audio.playSfx('hint');
    this.hintTimer = setTimeout(() => {
      this.hintTimer = null;
      this.renderer.setHint([]);
    }, 4200);
    this.updateHud();
    if (this.app.settings.assistant) this.showCoach('Voici une paire possible ! Les tuiles en surbrillance sont libres et vont ensemble.', 3000);
  }

  undo() {
    if (this.finished || this.paused) return;
    const pair = this.engine.undo();
    if (!pair) {
      this.app.audio.playSfx('error');
      this.app.showToast('Rien à annuler.');
      return;
    }
    this.clearHint();
    this.score = Math.max(0, this.score - 15);
    this.combo = 0;
    this.lastMatchAt = 0;
    this.renderer.setSelected(null);
    this.renderer.setHint([]);
    this.renderer.appearTiles(pair.map((t) => t && t.id));
    this.app.audio.playSfx('undo');
    this.updateHud();
  }

  shuffle() {
    if (this.finished || this.paused) return;
    const res = this.engine.shuffle();
    if (!res.ok) {
      this.app.audio.playSfx('error');
      if (res.reason === 'no_shuffles_left') this.app.showToast('Plus de mélange disponible.');
      else this.app.showToast('Impossible de mélanger maintenant.');
      return;
    }
    this.clearHint();
    this.score = Math.max(0, this.score - 30);
    this.combo = 0;
    this.lastMatchAt = 0;
    this.kbdId = null;
    this.renderer.setSelected(null);
    this.renderer.setHint([]);
    this.renderer.setHover(null);
    this.renderer.setCursor(null);
    this.renderer.appearTiles(this.engine.tiles.filter((t) => !t.removed).map((t) => t.id));
    this.app.audio.playSfx('shuffle');
    const th = this.renderer.theme;
    const w = this.renderer.w, h = this.renderer.h;
    for (let i = 0; i < 3; i++) {
      this.renderer.spawnBurst(w * (0.25 + 0.25 * i), h * (0.35 + 0.1 * i), [th.gold, '#ffffff', th.tileTop], 10, { speed: 70, up: 20, gravity: 60, life: 0.9, size: 3.6 });
    }
    this.app.showToast('Tuiles mélangées — une solution est garantie !', 2400);
    this.updateHud();
  }

  // ------------------------------------------------------------------ fin de partie
  finish(won) {
    if (this.finished) return;
    const elapsed = this.getElapsed();
    this.finished = true;
    this.finalElapsed = elapsed;
    if (this.timerId) { clearInterval(this.timerId); this.timerId = null; }
    this.clearHint();
    this.hideCoach();
    this.hideTooltip();
    this.renderer.setSelected(null);
    this.renderer.setHint([]);
    this.renderer.setHover(null);
    this.renderer.setCursor(null);
    $('hudTime').textContent = formatTime(this.finalElapsed);

    const e = this.engine;
    const assists = e.hintsUsed + e.undosUsed + e.shufflesUsed;
    let stars = 0;
    if (won) {
      const bonus = Math.max(0, Math.round((this.layout.parTime - this.finalElapsed) * 2));
      this.score += bonus;
      stars = starsForAssists(assists);
    }
    $('hudScore').textContent = String(this.score);

    // statistiques & progression
    const progress = this.app.progress;
    progress.recordGame({
      won,
      pairs: this.layout.pairs - e.remainingPairs,
      hints: e.hintsUsed,
      undos: e.undosUsed,
      shuffles: e.shufflesUsed,
      time: this.finalElapsed,
    });
    if (won) {
      if (this.mode === 'daily' && this.dailyDate) {
        progress.recordDaily(this.dailyDate, { stars, score: this.score, time: this.finalElapsed });
      } else {
        progress.recordLevel(this.layout.id, { stars, score: this.score, time: this.finalElapsed });
      }
      if (typeof this.app.submitScore === 'function') {
        const extra = { level: this.layout.id, stars };
        if (this.mode === 'daily' && this.dailyDate) extra.daily = this.dailyDate;
        Promise.resolve(this.app.submitScore('solitaire', this.score, extra)).catch(() => {});
      }
    }

    if (won) {
      this.app.audio.playSfx('win');
      if (!this.app.settings.reducedMotion) this.renderer.celebrate();
      vibrate([20, 40, 20]);
    } else {
      this.app.audio.playSfx('lose');
    }
    this.updateHud();

    const assistsLabel = assists === 0 ? '0 · sans faute' : String(assists);
    const details = [
      { label: 'Score', value: this.score },
      { label: 'Temps', value: formatTime(this.finalElapsed) },
      { label: won ? 'Aides' : 'Paires restantes', value: won ? assistsLabel : e.remainingPairs },
    ];

    const nextId = won && this.mode === 'level' ? progress.nextLevelId(this.layout.id, LAYOUTS) : null;
    const self = this;
    const opts = won ? {
      title: this.mode === 'daily' ? 'Défi du jour réussi !' : (stars === 3 ? 'Parfait !' : 'Bravo !'),
      sub: this.mode === 'daily'
        ? `${this.layout.name} · ${this.dailyDate || ''}`
        : `${this.layout.name} · ${formatTime(this.finalElapsed)}`,
      stars,
      details,
      nextId,
      nextLabel: '➡️ Plateau suivant',
      onReplay: () => self.app.startLevel(self.layout.id, self.replayOpts()),
      levelsLabel: '🗺️ Plateaux',
      onLevels: () => self.app.goLevels(),
    } : {
      title: 'Plus aucun coup possible',
      sub: `${this.layout.name} · il ne reste que ${e.remainingPairs} paire${e.remainingPairs > 1 ? 's' : ''} bloquée${e.remainingPairs > 1 ? 's' : ''}.`,
      stars: null,
      details,
      nextId: null,
      onReplay: () => self.app.startLevel(self.layout.id, self.replayOpts()),
      levelsLabel: '🗺️ Plateaux',
      onLevels: () => self.app.goLevels(),
    };

    this.resultTimer = setTimeout(() => {
      this.resultTimer = null;
      if (!self.destroyed) self.app.openResult(opts);
    }, won ? 700 : 480);
  }

  // ------------------------------------------------------------------ boucle & nettoyage
  draw(now, dt) {
    this.renderer.draw(now, dt);
  }

  destroy() {
    if (this.destroyed) return;
    this.destroyed = true;
    if (this.timerId) { clearInterval(this.timerId); this.timerId = null; }
    if (this.hintTimer) { clearTimeout(this.hintTimer); this.hintTimer = null; }
    if (this.coachTimer) { clearTimeout(this.coachTimer); this.coachTimer = null; }
    if (this.resultTimer) { clearTimeout(this.resultTimer); this.resultTimer = null; }
    const canvas = $('boardCanvas');
    canvas.removeEventListener('pointerdown', this._onPointerDown);
    canvas.removeEventListener('pointermove', this._onPointerMove);
    canvas.removeEventListener('pointerleave', this._onPointerLeave);
    canvas.removeEventListener('contextmenu', this._onContextMenu);
    $('btnHint').removeEventListener('click', this._onHint);
    $('btnUndo').removeEventListener('click', this._onUndo);
    $('btnShuffle').removeEventListener('click', this._onShuffle);
    $('btnNew').removeEventListener('click', this._onRestart);
    $('btnPause').removeEventListener('click', this._onPause);
    this.hideCoach();
    this.hideTooltip();
    this.renderer.setSelected(null);
    this.renderer.setHint([]);
    this.renderer.setHover(null);
    this.renderer.setCursor(null);
    this.renderer.setTiles([]);
  }
}
