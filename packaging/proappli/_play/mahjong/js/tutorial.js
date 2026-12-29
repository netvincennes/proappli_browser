// Tutoriel interactif du mahjong solitaire : 5 étapes guidées par Sakura.

import { SolitaireEngine, isFree } from './core/solitaire.js';
import { TUTORIAL_LAYOUT, TUTORIAL_KINDS } from './core/layouts.js';
import { tileName } from './core/tiles.js';

const $ = (id) => document.getElementById(id);

function formatTime(sec) {
  const s = Math.max(0, Math.round(sec || 0));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${m}:${String(r).padStart(2, '0')}`;
}

const STEPS = [
  {
    text: 'Bienvenue ! Une tuile est libre si rien ne la recouvre et si elle n’est pas coincée entre deux voisins. Sélectionne la tuile « 1 de points » entourée d’or.',
  },
  {
    text: 'Bien joué ! Sélectionne maintenant sa jumelle juste à droite pour former une paire.',
  },
  {
    text: 'Les fleurs se marient avec les fleurs, les saisons avec les saisons, même différentes. Utilise le bouton « Indice » (ou la touche H) pour repérer une paire libre.',
  },
  {
    text: 'Une tuile peut aussi être coincée entre deux voisins. Clique sur le dragon rouge entouré d’or : il est bloqué !',
  },
  {
    text: 'À toi de jouer : termine le plateau ! Tu peux annuler une paire avec « Annuler » (U) ou demander un indice (H).',
  },
];

export class TutorialController {
  constructor(app, renderer) {
    this.app = app;
    this.renderer = renderer;
    this.engine = null;
    this.step = 0;
    this.finished = false;
    this.destroyed = false;
    this.startPerf = 0;
    this.hintTimer = null;
    this.coachTimer = null;
    this.resultTimer = null;
    this.kbdId = null;

    this.target0 = null; // 1 de points (haut gauche)
    this.target1 = null; // 1 de points (haut droite)
    this.targetBlocked = null; // dragon rouge coincé

    this._onPointerDown = this.onPointerDown.bind(this);
    this._onPointerMove = this.onPointerMove.bind(this);
    this._onPointerLeave = this.onPointerLeave.bind(this);
    this._onContextMenu = (e) => e.preventDefault();
    this._onHint = () => this.hint();
    this._onUndo = () => this.undo();
    this._onSkip = () => this.exit();
    this._onExit = () => this.exit();
  }

  start() {
    const { renderer } = this;
    this.engine = SolitaireEngine.fromFixed(TUTORIAL_LAYOUT, TUTORIAL_KINDS, { seed: 'tutoriel', maxShuffles: 0 });
    renderer.setLayout(TUTORIAL_LAYOUT);
    renderer.setTiles(this.engine.tiles);
    renderer.setSelected(null);
    renderer.setHint([]);
    renderer.setHover(null);
    renderer.setCursor(null);

    const byKey = (x, y, z) => {
      const t = this.engine.tiles.find((tt) => tt.x === x && tt.y === y && tt.z === z);
      return t ? t.id : null;
    };
    this.target0 = byKey(1, 0, 1);
    this.target1 = byKey(2, 0, 1);
    this.targetBlocked = byKey(1, 0, 0);

    this.startPerf = performance.now();
    this.step = 0;
    this.finished = false;

    const canvas = $('tutorialCanvas');
    canvas.addEventListener('pointerdown', this._onPointerDown);
    canvas.addEventListener('pointermove', this._onPointerMove);
    canvas.addEventListener('pointerleave', this._onPointerLeave);
    canvas.addEventListener('contextmenu', this._onContextMenu);
    $('btnTutoHint').addEventListener('click', this._onHint);
    $('btnTutoHintBar').addEventListener('click', this._onHint);
    $('btnTutoUndoBar').addEventListener('click', this._onUndo);
    $('btnTutoSkip').addEventListener('click', this._onSkip);
    $('btnTutoExit').addEventListener('click', this._onExit);

    this.setStep(0);
  }

  setStep(n) {
    this.step = Math.max(0, Math.min(STEPS.length - 1, n));
    $('tutoStepLabel').textContent = `Étape ${this.step + 1} sur ${STEPS.length}`;
    $('tutoText').textContent = STEPS[this.step].text;
    const dots = $('tutoDots');
    dots.innerHTML = '';
    for (let i = 0; i < STEPS.length; i++) {
      const d = document.createElement('span');
      d.className = 'dot' + (i === this.step ? ' active' : i < this.step ? ' done' : '');
      dots.appendChild(d);
    }
    this.renderer.setSelected(this.engine.selected);
    this.clearHint();
    const pulse = $('btnTutoHintBar');
    pulse.classList.toggle('pulse-target', this.step === 2);
    $('btnTutoUndoBar').disabled = this.step !== 4 || this.engine.undoStack.length === 0;
    if (this.step === 0) this.renderer.setHint([this.target0]);
    else if (this.step === 1) this.renderer.setHint([this.target1]);
    else if (this.step === 3) this.renderer.setHint([this.targetBlocked]);
  }

  clearHint() {
    if (this.hintTimer) { clearTimeout(this.hintTimer); this.hintTimer = null; }
    if (this.step !== 0 && this.step !== 1 && this.step !== 3) this.renderer.setHint([]);
  }

  // ------------------------------------------------------------------ entrées
  onPointerDown(ev) {
    if (this.finished || this.destroyed) return;
    if (ev.button != null && ev.button !== 0) return;
    if (!$('modalResult').classList.contains('hidden')) return;
    const id = this.renderer.hitTest(ev.clientX, ev.clientY);
    if (id == null) return;
    ev.preventDefault();
    this.handleClick(id);
  }

  onPointerMove(ev) {
    if (this.finished) return;
    const id = this.renderer.hitTest(ev.clientX, ev.clientY);
    if (id !== this.renderer.hoverId) {
      this.renderer.setHover(id);
      if (id != null) this.showTooltip(id);
      else this.hideTooltip();
    } else if (id != null) this.showTooltip(id);
  }

  onPointerLeave() {
    this.renderer.setHover(null);
    this.hideTooltip();
  }

  onKey(ev) {
    if (this.destroyed) return;
    if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
    const tag = (ev.target && ev.target.tagName) || '';
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
    if (tag === 'BUTTON' && (ev.key === ' ' || ev.key === 'Enter')) return;
    const k = ev.key;
    const lower = k.length === 1 ? k.toLowerCase() : k;
    if (k === 'Escape') { ev.preventDefault(); this.exit(); return; }
    if (lower === 'h') { ev.preventDefault(); this.hint(); return; }
    if (lower === 'u') { ev.preventDefault(); this.undo(); return; }
    if (k === 'ArrowLeft' || k === 'ArrowRight' || k === 'ArrowUp' || k === 'ArrowDown') {
      ev.preventDefault();
      this.moveCursor(k);
      return;
    }
    if (k === 'Enter' || k === ' ') {
      if (this.kbdId != null) { ev.preventDefault(); this.handleClick(this.kbdId); }
    }
  }

  moveCursor(dir) {
    if (this.finished) return;
    const free = this.engine.freeTiles();
    if (!free.length) return;
    const cur = this.kbdId != null ? this.engine.getTile(this.kbdId) : null;
    if (!cur || cur.removed) {
      const first = free.slice().sort((a, b) => (a.y - b.y) || (a.x - b.x))[0];
      this.kbdId = first.id;
      this.renderer.setCursor(this.kbdId);
      return;
    }
    let best = null, bestScore = Infinity;
    for (const t of free) {
      if (t.id === cur.id) continue;
      const dx = t.x - cur.x, dy = (t.y - cur.y) * 1.3;
      let primary = 0, secondary = 0;
      if (dir === 'ArrowLeft') { if (dx >= -0.01) continue; primary = -dx; secondary = Math.abs(dy); }
      else if (dir === 'ArrowRight') { if (dx <= 0.01) continue; primary = dx; secondary = Math.abs(dy); }
      else if (dir === 'ArrowUp') { if (dy >= -0.01) continue; primary = -dy; secondary = Math.abs(dx); }
      else { if (dy <= 0.01) continue; primary = dy; secondary = Math.abs(dx); }
      const score = primary * 3 + secondary + Math.abs(t.z - cur.z) * 0.2;
      if (score < bestScore) { bestScore = score; best = t; }
    }
    if (best) { this.kbdId = best.id; this.renderer.setCursor(best.id); this.showTooltip(best.id); }
  }

  showTooltip(id) {
    const tip = $('tutoTooltip');
    if (id == null || this.finished) { this.hideTooltip(); return; }
    const tile = this.engine.getTile(id);
    if (!tile) { this.hideTooltip(); return; }
    const r = this.renderer.tileRect(tile);
    tip.textContent = tileName(tile.kind);
    tip.style.left = Math.max(46, Math.min(this.renderer.w - 46, r.x + r.w / 2)) + 'px';
    tip.style.top = Math.max(20, r.y) + 'px';
    tip.classList.remove('hidden');
  }

  hideTooltip() {
    $('tutoTooltip').classList.add('hidden');
  }

  // ------------------------------------------------------------------ logique des étapes
  handleClick(id) {
    if (this.finished || this.destroyed) return;
    const e = this.engine;
    const r = this.renderer;
    const tile = e.getTile(id);
    if (!tile || tile.removed) return;

    if (this.step === 0) {
      if (id !== this.target0) {
        if (!isFree(tile, e.tiles)) {
          this.app.audio.playSfx('error');
          r.shakeTile(id);
          $('tutoText').textContent = 'Cette tuile est bloquée : elle est recouverte ou coincée. La tuile entourée d’or est libre, elle !';
        } else {
          this.app.audio.playSfx('error');
          r.shakeTile(id);
        }
        return;
      }
      const res = e.select(id);
      if (res.type === 'selected') {
        this.app.audio.playSfx('select');
        r.setSelected(id);
        r.setCursor(null);
        this.kbdId = null;
        this.setStep(1);
      }
      return;
    }

    if (this.step === 1) {
      if (id !== this.target1) {
        this.app.audio.playSfx('error');
        r.shakeTile(id);
        $('tutoText').textContent = 'Sélectionne la jumelle « 1 de points » entourée d’or, juste à droite de la première.';
        return;
      }
      // S'assure que la première tuile est bien sélectionnée.
      if (e.selected !== this.target0) {
        if (e.selected != null) e.select(e.selected);
        e.select(this.target0);
      }
      const res = e.select(id);
      if (res.type === 'matched') {
        this.app.audio.playSfx('match', { combo: 1 });
        r.setSelected(null);
        r.setCursor(null);
        this.kbdId = null;
        const th = r.theme;
        for (const t of res.pair) {
          const c = r.tileCenter(t);
          r.addGhost(t);
          r.spawnBurst(c.x, c.y, [th.gold, '#ffd27a', '#ffffff', th.tileTop], 16, { speed: 120, up: 50, gravity: 160, life: 0.8, size: 4.2 });
        }
        this.setStep(2);
      }
      return;
    }

    if (this.step === 2) {
      this.app.audio.playSfx('error');
      $('tutoText').textContent = 'Utilise le bouton « Indice » (ou la touche H) pour voir une paire possible.';
      return;
    }

    if (this.step === 3) {
      if (id !== this.targetBlocked) {
        this.app.audio.playSfx('error');
        r.shakeTile(id);
        $('tutoText').textContent = 'Clique sur le dragon rouge entouré d’or, en bas au centre : essaie de le sélectionner !';
        return;
      }
      const res = e.select(id);
      if (res.type === 'blocked') {
        this.app.audio.playSfx('error');
        r.shakeTile(id);
        this.renderer.setSelected(null);
        this.setStep(4);
        $('tutoText').textContent = 'Exact : il est coincé entre le bambou à gauche et la fleur à droite. Retire d’abord un voisin pour le libérer. À toi de terminer le plateau !';
      }
      return;
    }

    // Étape 4 : jeu libre
    this.clearHint();
    const res = e.select(id);
    switch (res.type) {
      case 'blocked':
        this.app.audio.playSfx('error');
        r.shakeTile(id);
        break;
      case 'selected':
        this.app.audio.playSfx('select');
        r.setSelected(res.tile.id);
        this.kbdId = res.tile.id;
        r.setCursor(null);
        break;
      case 'deselected':
        this.app.audio.playSfx('ui');
        r.setSelected(null);
        break;
      case 'mismatch':
        this.app.audio.playSfx('error');
        r.shakeTile(id);
        r.setSelected(res.tile.id);
        break;
      case 'matched': {
        r.setSelected(null);
        this.app.audio.playSfx('match', { combo: 1 });
        const th = r.theme;
        for (const t of res.pair) {
          const c = r.tileCenter(t);
          r.addGhost(t);
          r.spawnBurst(c.x, c.y, [th.gold, '#ffd27a', '#ffffff', th.tileTop], 14, { speed: 120, up: 50, gravity: 160, life: 0.8, size: 4.2 });
        }
        if (this.kbdId === res.pair[0].id || this.kbdId === res.pair[1].id) {
          this.kbdId = null;
          r.setCursor(null);
        }
        $('btnTutoUndoBar').disabled = e.undoStack.length === 0;
        if (res.won) this.complete();
        break;
      }
      default:
        break;
    }
  }

  hint() {
    if (this.finished || this.destroyed) return;
    const e = this.engine;
    const r = this.renderer;
    if (this.step === 0) {
      r.setHint([this.target0]);
      $('tutoText').textContent = STEPS[0].text;
      return;
    }
    if (this.step === 1) {
      r.setHint([this.target1]);
      $('tutoText').textContent = STEPS[1].text;
      return;
    }
    if (this.step === 3) {
      r.setHint([this.targetBlocked]);
      $('tutoText').textContent = STEPS[3].text;
      return;
    }
    // Étape 2 ou 4 : vrai indice
    this.clearHint();
    const pair = e.useHint();
    if (!pair) {
      this.app.audio.playSfx('error');
      $('tutoText').textContent = 'Aucune paire libre pour le moment.';
      return;
    }
    this.app.audio.playSfx('hint');
    r.setHint(pair.map((t) => t.id));
    this.hintTimer = setTimeout(() => {
      this.hintTimer = null;
      r.setHint([]);
      if (this.step === 3) r.setHint([this.targetBlocked]);
    }, 4200);
    if (this.step === 2) {
      this.setStep(3);
      // setStep remplace la surbrillance par la tuile bloquée ; on garde l'indice un instant ? Non : on montre la cible de l'étape 3.
    }
  }

  undo() {
    if (this.finished || this.destroyed || this.step !== 4) return;
    const pair = this.engine.undo();
    if (!pair) return;
    this.clearHint();
    this.renderer.setSelected(null);
    this.renderer.setHint([]);
    this.renderer.appearTiles(pair.map((t) => t && t.id));
    this.app.audio.playSfx('undo');
    $('btnTutoUndoBar').disabled = this.engine.undoStack.length === 0;
  }

  complete() {
    if (this.finished) return;
    this.finished = true;
    this.clearHint();
    this.renderer.setHint([]);
    this.renderer.setSelected(null);
    this.renderer.setHover(null);
    this.renderer.setCursor(null);
    this.hideTooltip();
    $('btnTutoHintBar').classList.remove('pulse-target');
    const elapsed = (performance.now() - this.startPerf) / 1000;
    this.app.progress.markTutorialDone();
    this.app.audio.playSfx('win');
    if (!this.app.settings.reducedMotion) this.renderer.celebrate();
    try {
      if (!navigator.userActivation || navigator.userActivation.hasBeenActive) {
        if (navigator.vibrate) navigator.vibrate([20, 40, 20]);
      }
    } catch (err) { /* ignore */ }
    const self = this;
    const opts = {
      title: 'Tutoriel terminé !',
      sub: 'Tu connais maintenant les bases du mahjong solitaire.',
      stars: null,
      details: [
        { label: 'Paires retirées', value: '6/6' },
        { label: 'Temps', value: formatTime(elapsed) },
      ],
      nextId: null,
      onReplay: () => self.app.startTutorial(),
      levelsLabel: '🗺️ Voir les plateaux',
      onLevels: () => self.app.goLevels(),
    };
    this.resultTimer = setTimeout(() => {
      self.resultTimer = null;
      if (!self.destroyed) self.app.openResult(opts);
    }, 750);
  }

  exit() {
    if (this.destroyed) return;
    this.app.goLevels();
  }

  draw(now, dt) {
    this.renderer.draw(now, dt);
  }

  destroy() {
    if (this.destroyed) return;
    this.destroyed = true;
    if (this.hintTimer) { clearTimeout(this.hintTimer); this.hintTimer = null; }
    if (this.coachTimer) { clearTimeout(this.coachTimer); this.coachTimer = null; }
    if (this.resultTimer) { clearTimeout(this.resultTimer); this.resultTimer = null; }
    const canvas = $('tutorialCanvas');
    canvas.removeEventListener('pointerdown', this._onPointerDown);
    canvas.removeEventListener('pointermove', this._onPointerMove);
    canvas.removeEventListener('pointerleave', this._onPointerLeave);
    canvas.removeEventListener('contextmenu', this._onContextMenu);
    $('btnTutoHint').removeEventListener('click', this._onHint);
    $('btnTutoHintBar').removeEventListener('click', this._onHint);
    $('btnTutoUndoBar').removeEventListener('click', this._onUndo);
    $('btnTutoSkip').removeEventListener('click', this._onSkip);
    $('btnTutoExit').removeEventListener('click', this._onExit);
    $('btnTutoHintBar').classList.remove('pulse-target');
    this.hideTooltip();
    this.renderer.setSelected(null);
    this.renderer.setHint([]);
    this.renderer.setHover(null);
    this.renderer.setCursor(null);
    this.renderer.setTiles([]);
  }
}
