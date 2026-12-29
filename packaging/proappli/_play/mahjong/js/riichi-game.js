// Contrôleur de partie Solo Riichi : humain (siège 0) contre 3 IA, boucle asynchrone.

import { RiichiEngine } from './core/riichi-engine.js';
import { RiichiAI } from './core/riichi-ai.js';
import { tileName, KINDS } from './core/tiles.js';
import { formatScore } from './core/riichi-rules.js';
import { drawTileFace, THEMES } from './render/render.js';

const $ = (id) => document.getElementById(id);
const SEAT_CHARS = ['東', '南', '西', '北'];

export const RIICHI_LEVELS = [
  {
    id: 'easy',
    name: 'Jardin de Sakura',
    difficulty: 'Facile',
    ai: 'easy',
    icon: '🌸',
    desc: 'IA débutante : idéale pour apprendre les bases, les yaku et les appels.',
  },
  {
    id: 'medium',
    name: 'Pont de Kyoto',
    difficulty: 'Moyen',
    ai: 'medium',
    icon: '⛩️',
    desc: 'IA solide : elle construit sa main, appelle quand c’est utile et riichi.',
  },
  {
    id: 'hard',
    name: 'Tour de l’Empereur',
    difficulty: 'Difficile',
    ai: 'hard',
    icon: '🏯',
    desc: 'IA experte : lecture des attentes, défense contre le riichi et jeu rapide.',
  },
];

export function levelById(id) {
  return RIICHI_LEVELS.find((l) => l.id === id) || RIICHI_LEVELS[0];
}

function formatDelta(n) {
  return (n > 0 ? '+' : '') + n;
}

export class RiichiGameController {
  constructor(app, opts = {}) {
    this.app = app;
    this.levelId = opts.levelId || 'easy';
    this.level = levelById(this.levelId);
    this.seed = opts.seed || ('riichi-' + Date.now() + '-' + Math.random().toString(36).slice(2));
    this.renderer = app.riichiRenderer;
    this.engine = null;
    this.ais = [null, null, null, null];
    this.destroyed = false;
    this.timers = new Map();
    this.humanResolver = null;
    this.humanWaiting = null;
    this.riichiMode = false;
    this.riichiKinds = [];
    this.keyActions = {};
    this.currentButtons = [];
    this.actionButtons = [];
    this.bannerTimer = null;
    this.tooltipTimer = null;
    this.humanRiichiWin = false;

    this._onPointerDown = this.onPointerDown.bind(this);
    this._onPointerMove = this.onPointerMove.bind(this);
    this._onPointerLeave = this.onPointerLeave.bind(this);
    this._onContextMenu = (e) => e.preventDefault();
    this._onQuit = () => this.confirmQuit();
  }

  start() {
    const eng = new RiichiEngine({ seed: this.seed });
    eng.startGame();
    for (let i = 1; i < 4; i++) eng.players[i].difficulty = this.level.ai;
    this.engine = eng;
    const aiRng = (() => {
      // RNG dédié aux décisions IA pour ne pas perturber le mur.
      let h = 2166136261 >>> 0;
      const s = this.seed + ':ai';
      for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619) >>> 0; }
      return () => {
        h = (h + 0x6d2b79f5) >>> 0;
        let t = h;
        t = Math.imul(t ^ (t >>> 15), t | 1);
        t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
        return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
      };
    })();
    for (let i = 1; i < 4; i++) this.ais[i] = new RiichiAI(this.level.ai, aiRng);

    this.renderer.setTheme(this.app.settings.theme);
    this.renderer.setEngine(eng);
    this.renderer.selectableKinds = null;
    this.renderer.selectableMode = false;
    this.renderer.riichiMode = false;
    this.renderer.highlightSelectable = false;
    this.renderer.hoverHandIndex = null;
    this.renderer.particles = [];

    const canvas = $('riichiCanvas');
    canvas.addEventListener('pointerdown', this._onPointerDown);
    canvas.addEventListener('pointermove', this._onPointerMove);
    canvas.addEventListener('pointerleave', this._onPointerLeave);
    canvas.addEventListener('contextmenu', this._onContextMenu);
    $('btnRiichiQuit').addEventListener('click', this._onQuit);

    this.hideBanner();
    this.hideTooltip();
    this.setStatus('');
    this.updateHud();
    this.loop();
  }

  // ------------------------------------------------------------------ utilitaires async
  sleep(ms) {
    return new Promise((resolve) => {
      const id = setTimeout(() => {
        this.timers.delete(id);
        resolve();
      }, ms);
      this.timers.set(id, resolve);
    });
  }

  waitHuman(kind) {
    if (kind !== undefined) this.humanWaiting = kind;
    return new Promise((resolve) => {
      this.humanResolver = resolve;
    });
  }

  finishHuman(choice) {
    if (!this.humanResolver) return;
    const r = this.humanResolver;
    this.humanResolver = null;
    this.humanWaiting = null;
    this.renderer.hoverHandIndex = null;
    this.hideTooltip();
    r(choice);
  }

  // ------------------------------------------------------------------ boucle de jeu
  async loop() {
    try {
      while (!this.destroyed) {
        const eng = this.engine;
        if (!eng) return;
        if (eng.phase === 'discard') {
          if (eng.current === 0) await this.humanTurn();
          else await this.aiTurn(eng.current);
        } else if (eng.phase === 'await_calls') {
          await this.resolveCalls();
        } else if (eng.phase === 'ended' || eng.phase === 'gameover') {
          const res = eng.handResult;
          this.renderer.selectableMode = false;
          this.renderer.selectableKinds = null;
          this.clearActions();
          this.setStatus('');
          if (res) {
            if (res.type === 'win') {
              if (res.winner === 0 && eng.players[0].riichi) this.humanRiichiWin = true;
              this.app.audio.playSfx('win');
              if (!this.app.settings.reducedMotion) this.renderer.celebrate();
            } else {
              this.app.audio.playSfx('lose');
            }
          }
          this.updateHud();
          await this.showHandResult(res);
          if (this.destroyed) return;
          if (eng.phase === 'gameover') {
            await this.showGameOver();
            return;
          }
          eng.nextHand();
          this.renderer.setEngine(eng);
          this.renderer.selectableMode = false;
          this.renderer.selectableKinds = null;
          this.renderer.hoverHandIndex = null;
          this.updateHud();
          await this.sleep(320);
        } else {
          break;
        }
      }
    } catch (err) {
      console.error('Riichi loop error', err);
      if (!this.destroyed) this.app.showToast('Erreur interne : ' + (err && err.message ? err.message : err), 4200);
    }
  }

  // ------------------------------------------------------------------ tour humain
  updateHumanSelectable() {
    const eng = this.engine;
    const pl = eng.players[0];
    if (!this.humanWaiting || this.humanWaiting.type !== 'discard') {
      this.renderer.selectableKinds = null;
      this.renderer.selectableMode = false;
      this.renderer.riichiMode = false;
      this.renderer.highlightSelectable = false;
      return;
    }
    let set;
    if (pl.riichi) {
      set = new Set(pl.drawnTile != null ? [pl.drawnTile] : []);
    } else if (this.riichiMode) {
      set = new Set(this.riichiKinds);
    } else {
      set = new Set();
      for (let k = 0; k < 34; k++) if (pl.hand[k] > 0) set.add(k);
    }
    this.renderer.selectableKinds = set;
    this.renderer.selectableMode = true;
    this.renderer.riichiMode = this.riichiMode;
    this.renderer.highlightSelectable = !!(this.riichiMode || pl.riichi);
  }

  async humanTurn() {
    const eng = this.engine;
    const pl = eng.players[0];
    this.riichiMode = false;
    this.riichiKinds = eng.getRiichiDiscards(0);
    const tsumo = eng.canTsumo(0);
    const kans = eng.getSelfKanOptions(0);

    const buttons = [];
    if (tsumo) {
      buttons.push({ label: 'Tsumo !', primary: true, key: 't', onClick: () => this.finishHuman({ action: 'tsumo', score: tsumo }) });
    }
    if (this.riichiKinds.length) {
      buttons.push({ id: 'btnRiichiToggle', label: 'Riichi', key: 'r', onClick: () => this.toggleRiichiMode() });
    }
    for (const k of kans) {
      buttons.push({ label: `Kan ${tileName(k.kind)}`, key: 'k', onClick: () => this.finishHuman({ action: 'kan', kind: k.kind, kanType: k.type }) });
    }
    this.setActions(buttons);
    this.humanWaiting = { type: 'discard' };
    this.updateHumanSelectable();
    if (pl.riichi) this.setStatus('En riichi : défaussez la tuile piochée (ou gagnez avec Tsumo).');
    else if (tsumo) this.setStatus('À vous : vous pouvez gagner (Tsumo) ou choisir une tuile à défausser.');
    else this.setStatus('À vous de jouer : choisissez une tuile à défausser.');
    this.updateHud();

    const choice = await this.waitHuman();
    this.riichiMode = false;
    this.renderer.selectableKinds = null;
    this.renderer.selectableMode = false;
    this.renderer.riichiMode = false;
    this.clearActions();
    if (this.destroyed || !choice) return;

    if (choice.action === 'tsumo') {
      const r = eng.tsumo(0, tsumo);
      if (!r.ok) this.app.showToast('Tsumo impossible.');
    } else if (choice.action === 'kan') {
      const r = eng.declareKan(0, choice.kind, choice.kanType);
      if (!r.ok) this.app.showToast('Kan impossible.');
      else { this.app.audio.playSfx('shuffle'); this.banner(`Kan : ${tileName(choice.kind)}`); }
    } else if (choice.action === 'discard') {
      const r = eng.discard(0, choice.kind, { riichi: !!choice.riichi });
      if (!r.ok) {
        this.app.showToast('Coup invalide.');
      } else {
        this.app.audio.playSfx('select');
        if (choice.riichi) { this.app.audio.playSfx('hint'); this.banner('Vous déclarez Riichi !'); }
      }
    }
    this.updateHud();
  }

  toggleRiichiMode() {
    if (!this.humanWaiting || this.humanWaiting.type !== 'discard') return;
    this.riichiMode = !this.riichiMode;
    const btn = $('btnRiichiToggle');
    if (btn) {
      btn.innerHTML = (this.riichiMode ? 'Riichi ✓' : 'Riichi') + ' <kbd>R</kbd>';
      btn.classList.toggle('btn-primary', this.riichiMode);
    }
    this.updateHumanSelectable();
    if (this.riichiMode) this.setStatus('Mode riichi : choisissez une tuile qui laisse une main en attente (entourée d’or).');
    else this.setStatus('À vous de jouer : choisissez une tuile à défausser.');
  }

  // ------------------------------------------------------------------ tour IA
  async aiTurn(p) {
    this.renderer.selectableMode = false;
    this.renderer.selectableKinds = null;
    this.clearActions();
    this.updateHud();
    await this.sleep(this.level.ai === 'hard' ? 620 : 500);
    if (this.destroyed) return;
    const eng = this.engine;
    if (eng.phase !== 'discard' || eng.current !== p) return;
    const pl = eng.players[p];
    const d = this.ais[p].decideTurn(eng, p);
    if (d.action === 'tsumo') {
      const r = eng.tsumo(p, d.score);
      if (r.ok) this.banner(`${pl.name} : Tsumo !`);
      else {
        // repli : défausse la tuile piochée
        const fb = pl.drawnTile != null ? pl.drawnTile : this.firstHandKind(pl);
        eng.discard(p, fb, {});
      }
    } else {
      const r = eng.discard(p, d.kind, { riichi: !!d.riichi });
      if (!r.ok) {
        const fb = pl.riichi && pl.drawnTile != null ? pl.drawnTile : this.firstHandKind(pl);
        eng.discard(p, fb, {});
      } else if (d.riichi) {
        this.app.audio.playSfx('hint');
        this.banner(`${pl.name} déclare Riichi !`);
      } else {
        this.app.audio.playSfx('tile');
      }
    }
    this.updateHud();
  }

  firstHandKind(pl) {
    for (let k = 0; k < 34; k++) if (pl.hand[k] > 0) return k;
    return 0;
  }

  // ------------------------------------------------------------------ appels
  async resolveCalls() {
    const eng = this.engine;
    const pending = eng.pendingCalls;
    if (!pending) return;
    const responses = {};
    for (const key of Object.keys(pending.options)) {
      const q = Number(key);
      if (q === 0) continue;
      responses[q] = this.ais[q].decideCall(eng, q, pending.options[q], pending.kind);
    }
    const humanOpts = pending.options[0];
    if (humanOpts) {
      const buttons = [];
      if (humanOpts.ron) buttons.push({ label: 'Ron !', primary: true, key: 'r', onClick: () => this.finishHuman({ type: 'ron' }) });
      if (humanOpts.pon) buttons.push({ label: 'Pon', key: 'p', onClick: () => this.finishHuman({ type: 'pon' }) });
      if (humanOpts.kan) buttons.push({ label: 'Kan', key: 'k', onClick: () => this.finishHuman({ type: 'kan' }) });
      for (const seq of (humanOpts.chi || [])) {
        buttons.push({ label: `Chi ${tileName(seq[0])} · ${tileName(seq[1])} · ${tileName(seq[2])}`, key: 'c', onClick: () => this.finishHuman({ type: 'chi', seq }) });
      }
      buttons.push({ label: 'Passer', key: ' ', onClick: () => this.finishHuman({ type: 'pass' }) });
      this.setActions(buttons);
      this.updateHumanSelectable();
      this.setStatus(`${eng.players[pending.discarder].name} jette ${tileName(pending.kind)} : à vous de choisir.`);
      this.app.audio.playSfx('hint');
      const choice = await this.waitHuman({ type: 'call' });
      this.clearActions();
      this.setStatus('');
      if (this.destroyed) return;
      responses[0] = choice || { type: 'pass' };
    } else {
      this.setStatus(`${eng.players[pending.discarder].name} jette ${tileName(pending.kind)}…`);
      await this.sleep(260);
      if (this.destroyed) return;
    }
    const res = eng.applyCallResponses(responses);
    if (res && res.ok) {
      if (res.type === 'pon') { this.app.audio.playSfx('select'); this.banner(`${eng.players[res.player].name} : Pon !`); }
      else if (res.type === 'chi') { this.app.audio.playSfx('select'); this.banner(`${eng.players[res.player].name} : Chi !`); }
      else if (res.type === 'kan') { this.app.audio.playSfx('shuffle'); this.banner(`${eng.players[res.player].name} : Kan !`); }
    }
    this.updateHud();
  }

  // ------------------------------------------------------------------ entrées pointeur / clavier
  onPointerDown(ev) {
    if (this.destroyed) return;
    if (ev.button != null && ev.button !== 0) return;
    if (!this.humanWaiting || this.humanWaiting.type !== 'discard') return;
    if (this.engine.phase !== 'discard' || this.engine.current !== 0) return;
    if (!$('modalRiichi').classList.contains('hidden')) return;
    const hit = this.renderer.handHit(ev.clientX, ev.clientY);
    if (!hit) return;
    ev.preventDefault();
    const sel = this.renderer.selectableKinds;
    if (sel && !sel.has(hit.kind)) {
      this.app.audio.playSfx('error');
      return;
    }
    this.finishHuman({ action: 'discard', kind: hit.kind, riichi: this.riichiMode });
  }

  onPointerMove(ev) {
    if (this.destroyed) return;
    if (!this.humanWaiting || this.humanWaiting.type !== 'discard') {
      this.renderer.hoverHandIndex = null;
      this.hideTooltip();
      return;
    }
    const hit = this.renderer.handHit(ev.clientX, ev.clientY);
    if (hit) {
      this.renderer.hoverHandIndex = hit.index;
      this.showTooltip(hit);
    } else {
      this.renderer.hoverHandIndex = null;
      this.hideTooltip();
    }
  }

  onPointerLeave() {
    this.renderer.hoverHandIndex = null;
    this.hideTooltip();
  }

  showTooltip(hit) {
    const tip = $('riichiTooltip');
    if (!tip || !hit) return;
    const r = hit.rect;
    const wrap = $('riichiWrap');
    tip.textContent = tileName(hit.kind);
    const maxX = Math.max(50, this.renderer.w - 50);
    tip.style.left = Math.max(50, Math.min(maxX, r.x + r.w / 2)) + 'px';
    tip.style.top = Math.max(22, r.y - 2) + 'px';
    tip.classList.remove('hidden');
  }

  hideTooltip() {
    const tip = $('riichiTooltip');
    if (tip) tip.classList.add('hidden');
  }

  onKey(ev) {
    if (this.destroyed) return;
    if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
    const tag = (ev.target && ev.target.tagName) || '';
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
    if (tag === 'BUTTON' && (ev.key === ' ' || ev.key === 'Enter')) return;
    if (!this.humanWaiting) return;
    const key = ev.key === ' ' || ev.key === 'Spacebar' ? ' ' : ev.key.toLowerCase();
    if (this.keyActions[key]) {
      ev.preventDefault();
      this.app.audio.playSfx('ui');
      this.keyActions[key]();
    }
  }

  // ------------------------------------------------------------------ boutons & HUD
  setActions(buttons) {
    this.clearActions();
    const bar = $('riichiActions');
    this.keyActions = {};
    this.currentButtons = buttons || [];
    for (const b of buttons || []) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'btn action-btn' + (b.primary ? ' btn-primary' : '');
      if (b.id) btn.id = b.id;
      const k = b.key === ' ' ? 'Espace' : String(b.key || '').toUpperCase();
      btn.innerHTML = `${b.label}${b.key ? ` <kbd>${k}</kbd>` : ''}`;
      btn.addEventListener('click', () => {
        this.app.audio.playSfx('ui');
        b.onClick();
      });
      bar.appendChild(btn);
      this.actionButtons.push(btn);
      if (b.key) this.keyActions[String(b.key).toLowerCase()] = b.onClick;
    }
  }

  clearActions() {
    const bar = $('riichiActions');
    if (bar) bar.innerHTML = '';
    this.actionButtons = [];
    this.keyActions = {};
    this.currentButtons = [];
  }

  setStatus(text) {
    const el = $('riichiStatus');
    if (el) el.textContent = text || '';
  }

  banner(text, ms) {
    const el = $('riichiBanner');
    if (!el) return;
    el.textContent = text;
    el.classList.remove('hidden');
    if (this.bannerTimer) clearTimeout(this.bannerTimer);
    this.bannerTimer = setTimeout(() => {
      this.bannerTimer = null;
      el.classList.add('hidden');
    }, ms || 2000);
  }

  hideBanner() {
    if (this.bannerTimer) { clearTimeout(this.bannerTimer); this.bannerTimer = null; }
    const el = $('riichiBanner');
    if (el) el.classList.add('hidden');
  }

  updateHud() {
    const eng = this.engine;
    if (!eng) return;
    $('riichiRound').textContent = `${eng.roundLabel()} · ${this.level.name}`;
    $('riichiSub').textContent = `${this.level.difficulty} · ${this.level.ai === 'easy' ? 'IA débutante' : this.level.ai === 'medium' ? 'IA solide' : 'IA experte'} · Vent d’Est`;
    $('riichiWall').textContent = String(eng.remainingLive());
    $('riichiHonba').textContent = String(eng.honba);
    $('riichiSticks').textContent = String(eng.riichiSticks);
    const cur = eng.players[eng.current];
    $('riichiTurn').textContent = (eng.phase === 'ended' || eng.phase === 'gameover') ? '—' : (eng.current === 0 ? 'Vous' : cur.name);
    const board = $('riichiScores');
    if (board) {
      board.innerHTML = '';
      for (const p of eng.players) {
        const chip = document.createElement('div');
        chip.className = 'riichi-player' + (p.index === 0 ? ' me' : '') + (eng.current === p.index && eng.phase !== 'ended' && eng.phase !== 'gameover' ? ' active' : '') + (p.index === eng.dealer ? ' dealer' : '');
        chip.innerHTML =
          `<span class="rp-wind">${SEAT_CHARS[p.seatWind] || '東'}</span>` +
          `<span class="rp-name">${p.name}${p.riichi ? ' <em class="rp-riichi">R</em>' : ''}</span>` +
          `<b class="rp-score">${p.score}</b>`;
        board.appendChild(chip);
      }
    }
  }

  // ------------------------------------------------------------------ résultats
  async showHandResult(res) {
    if (!res) return;
    const eng = this.engine;
    const players = eng.players;
    $('modalRiichi').classList.remove('hidden');
    const title = $('riichiResultTitle');
    const sub = $('riichiResultSub');
    const body = $('riichiResultBody');
    const actions = $('riichiResultActions');
    body.innerHTML = '';
    actions.innerHTML = '';
    title.textContent = '';
    sub.textContent = '';

    if (res.type === 'win') {
      const w = players[res.winner];
      const sc = res.score;
      title.textContent = res.winner === 0 ? 'Vous gagnez !' : `${w.name} gagne`;
      sub.textContent = `${res.roundLabel} · ${res.isTsumo ? 'Tsumo' : 'Ron'}${res.from != null ? ' sur ' + players[res.from].name : ''} · ${tileName(res.winTile)}`;
      // yaku
      const yakuList = sc.yaku.map((y) => `<span class="yaku-chip${y.dora ? ' dora' : ''}">${y.name}${y.han > 1 ? ' ×' + y.han : ''}</span>`).join('');
      const totalLine = sc.yakuman
        ? `Yakuman${sc.han > 13 ? ' ×' + Math.floor(sc.han / 13) : ''}`
        : `${sc.han} han · ${sc.fu} fu${sc.limit ? ' · ' + sc.limit : ''}`;
      const payLine = res.isTsumo
        ? (res.winner === eng.dealer ? `Tsumo donneur : ${res.payment.each} par joueur` : `Tsumo : donneur ${res.payment.dealerPay}, autres ${res.payment.otherPay}`)
        : `Ron : ${res.payment.amount}`;
      const handHtml = `<div class="riichi-section"><div class="riichi-sec-title">Main gagnante</div><div class="hand-preview" id="riichiWinHand"></div></div>`;
      const yakuHtml = `<div class="riichi-section"><div class="riichi-sec-title">Yaku</div><div class="yaku-list">${yakuList}</div><div class="riichi-total">${totalLine} · ${payLine}${res.honba ? ' · ' + res.honba + ' honba' : ''}${res.riichiSticksWon ? ' · ' + res.riichiSticksWon + ' bâton(s) riichi' : ''}</div></div>`;
      const deltasHtml = `<div class="riichi-section"><div class="riichi-sec-title">Scores</div><div class="riichi-deltas">${players.map((p) => `<div class="riichi-delta${p.index === res.winner ? ' winner' : ''}${p.index === 0 ? ' me' : ''}"><span>${p.name}</span><b>${formatDelta(res.deltas[p.index])}</b><em>${res.scores[p.index]}</em></div>`).join('')}</div></div>`;
      body.innerHTML = yakuHtml + handHtml + deltasHtml;
      const handEl = $('riichiWinHand');
      const snap = res.hands[res.winner];
      this.renderHandPreview(handEl, snap.hand, snap.melds, res.winTile);
    } else {
      title.textContent = 'Draw exhaustif';
      sub.textContent = `${res.roundLabel} · mur épuisé`;
      const tenpaiNames = res.tenpai.map((i) => players[i].name).join(', ') || 'Aucun';
      const notenNames = res.noten.map((i) => players[i].name).join(', ') || 'Aucun';
      const info = `<div class="riichi-section"><div class="riichi-sec-title">En attente (tenpai)</div><div class="riichi-line good">${tenpaiNames}</div><div class="riichi-sec-title" style="margin-top:10px">Non en attente</div><div class="riichi-line">${notenNames}</div></div>`;
      const deltasHtml = `<div class="riichi-section"><div class="riichi-sec-title">Scores</div><div class="riichi-deltas">${players.map((p) => `<div class="riichi-delta${p.index === 0 ? ' me' : ''}"><span>${p.name}</span><b>${formatDelta(res.deltas[p.index])}</b><em>${res.scores[p.index]}</em></div>`).join('')}</div></div>`;
      body.innerHTML = info + deltasHtml;
      // Afficher les mains des joueurs tenpai
      for (const i of res.tenpai) {
        const sec = document.createElement('div');
        sec.className = 'riichi-section';
        sec.innerHTML = `<div class="riichi-sec-title">${players[i].name} — tenpai</div><div class="hand-preview"></div>`;
        body.appendChild(sec);
        const hp = sec.querySelector('.hand-preview');
        const snap = res.hands[i];
        this.renderHandPreview(hp, snap.hand, snap.melds, null);
      }
    }

    return new Promise((resolve) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'btn btn-primary';
      btn.textContent = res.gameOver ? '🏆 Voir le classement' : 'Main suivante';
      btn.addEventListener('click', () => {
        this.app.audio.playSfx('ui');
        $('modalRiichi').classList.add('hidden');
        resolve();
      });
      actions.appendChild(btn);
    });
  }

  renderHandPreview(container, handCounts, melds, winTile) {
    if (!container) return;
    const theme = THEMES[this.app.settings.theme] || THEMES.jade;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const make = (kind, highlight) => {
      const c = document.createElement('canvas');
      const w = 34, h = 45;
      c.width = Math.round(w * dpr);
      c.height = Math.round(h * dpr);
      c.style.width = w + 'px';
      c.style.height = h + 'px';
      c.className = 'preview-tile' + (highlight ? ' win-tile' : '');
      drawTileFace(c.getContext('2d'), kind, c.width, c.height, theme);
      container.appendChild(c);
    };
    const list = [];
    for (let k = 0; k < 34; k++) for (let i = 0; i < (handCounts[k] || 0); i++) list.push(k);
    let highlighted = false;
    for (const k of list) {
      const hl = !highlighted && winTile != null && k === winTile;
      if (hl) highlighted = true;
      make(k, hl);
    }
    for (const m of melds || []) {
      const sep = document.createElement('span');
      sep.className = 'preview-sep';
      container.appendChild(sep);
      for (const t of m.tiles) make(t, false);
    }
  }

  async showGameOver() {
    const eng = this.engine;
    const res = eng.handResult;
    const players = eng.players;
    const ranking = res.ranking || eng.ranking();
    const humanRank = ranking.indexOf(0) + 1;
    const stars = humanRank === 1 ? 3 : humanRank === 2 ? 2 : humanRank === 3 ? 1 : 0;
    const score = players[0].score;
    const progress = this.app.progress;
    progress.recordRiichi(this.levelId, { stars, score, rank: humanRank });
    progress.recordRiichiGame({ won: humanRank === 1, hands: eng.handsPlayed, riichiWin: this.humanRiichiWin });
    if (typeof this.app.submitScore === 'function') {
      Promise.resolve(this.app.submitScore('riichi', score, { level: this.levelId, rank: humanRank, stars, hands: eng.handsPlayed })).catch(() => {});
    }

    const modal = $('modalRiichi');
    modal.classList.remove('hidden');
    $('riichiResultTitle').textContent = 'Partie terminée';
    $('riichiResultSub').textContent = `${this.level.name} · ${humanRank === 1 ? '1re' : humanRank + 'e'} place`;
    const body = $('riichiResultBody');
    body.innerHTML = '';
    // étoiles
    const starsEl = document.createElement('div');
    starsEl.className = 'result-stars';
    let sh = '';
    for (let i = 0; i < 3; i++) sh += `<span class="star${i < stars ? ' on' : ''}">${i < stars ? '★' : '☆'}</span>`;
    starsEl.innerHTML = sh;
    body.appendChild(starsEl);
    // classement
    const sec = document.createElement('div');
    sec.className = 'riichi-section';
    sec.innerHTML = '<div class="riichi-sec-title">Classement final</div>';
    const list = document.createElement('div');
    list.className = 'riichi-ranking';
    const medals = ['🥇', '🥈', '🥉', '4e'];
    ranking.forEach((pi, idx) => {
      const p = players[pi];
      const row = document.createElement('div');
      row.className = 'riichi-rank-row' + (pi === 0 ? ' me' : '');
      row.innerHTML = `<span class="rank-ico">${medals[idx]}</span><span class="rank-name">${p.name}</span><b>${p.score}</b>`;
      list.appendChild(row);
    });
    sec.appendChild(list);
    body.appendChild(sec);
    // résumé
    const sum = document.createElement('div');
    sum.className = 'riichi-section riichi-summary';
    sum.innerHTML = `<span>${eng.handsPlayed} main${eng.handsPlayed > 1 ? 's' : ''} jouée${eng.handsPlayed > 1 ? 's' : ''}</span><span>${stars} étoile${stars > 1 ? 's' : ''} gagnée${stars > 1 ? 's' : ''}</span>`;
    body.appendChild(sum);

    const actions = $('riichiResultActions');
    actions.innerHTML = '';
    return new Promise((resolve) => {
      const replay = document.createElement('button');
      replay.type = 'button';
      replay.className = 'btn btn-primary';
      replay.textContent = '🔄 Rejouer';
      replay.addEventListener('click', () => {
        this.app.audio.playSfx('ui');
        modal.classList.add('hidden');
        resolve();
        this.app.startRiichi(this.levelId);
      });
      const back = document.createElement('button');
      back.type = 'button';
      back.className = 'btn';
      back.textContent = '🗺️ Retour aux défis';
      back.addEventListener('click', () => {
        this.app.audio.playSfx('ui');
        modal.classList.add('hidden');
        resolve();
        this.app.goRiichiMenu();
      });
      actions.appendChild(replay);
      actions.appendChild(back);
    });
  }

  confirmQuit() {
    let ok = false;
    try { ok = window.confirm('Quitter la partie en cours ? La progression de cette partie ne sera pas enregistrée.'); } catch (e) { ok = false; }
    if (ok) this.app.goRiichiMenu();
  }

  // ------------------------------------------------------------------ boucle de rendu & nettoyage
  draw(now, dt) {
    this.renderer.draw(now, dt);
  }

  destroy() {
    if (this.destroyed) return;
    this.destroyed = true;
    for (const [id, resolve] of this.timers) {
      clearTimeout(id);
      try { resolve(); } catch (e) { /* ignore */ }
    }
    this.timers.clear();
    if (this.bannerTimer) { clearTimeout(this.bannerTimer); this.bannerTimer = null; }
    if (this.tooltipTimer) { clearTimeout(this.tooltipTimer); this.tooltipTimer = null; }
    if (this.humanResolver) {
      const r = this.humanResolver;
      this.humanResolver = null;
      this.humanWaiting = null;
      try { r(null); } catch (e) { /* ignore */ }
    }
    const canvas = $('riichiCanvas');
    canvas.removeEventListener('pointerdown', this._onPointerDown);
    canvas.removeEventListener('pointermove', this._onPointerMove);
    canvas.removeEventListener('pointerleave', this._onPointerLeave);
    canvas.removeEventListener('contextmenu', this._onContextMenu);
    const quit = $('btnRiichiQuit');
    if (quit) quit.removeEventListener('click', this._onQuit);
    this.clearActions();
    this.hideBanner();
    this.hideTooltip();
    $('modalRiichi').classList.add('hidden');
    this.renderer.setEngine(null);
    this.renderer.selectableMode = false;
    this.renderer.selectableKinds = null;
    this.renderer.hoverHandIndex = null;
    this.renderer.particles = [];
  }
}
