// Multijoueur Riichi 4 joueurs via PBGames.Net (relais PHP en polling) et NOSTR.
// Architecture : l'hôte (siège 0) exécute le moteur Riichi faisant autorité et envoie
// à chaque joueur une vue tournée (son siège en bas) avec sa main et ses options.
// Les autres joueurs envoient leurs actions à l'hôte et affichent la vue reçue.

import { RiichiEngine } from './core/riichi-engine.js';
import { tileName } from './core/tiles.js';
import { sumCounts, formatScore } from './core/riichi-rules.js';
import { drawTileFace, THEMES } from './render/render.js';

const $ = (id) => document.getElementById(id);
const SEAT_CHARS = ['東', '南', '西', '北'];

function sleep(ms) {
  return new Promise((res) => setTimeout(res, ms));
}

function hydrateView(v) {
  if (!v) return v;
  v.roundLabel = () => v.roundLabelText || '';
  v.remainingLive = () => v.remainingLiveCount || 0;
  return v;
}

/** Vue d'un siège : le joueur ciblé devient l'index 0 (en bas), les autres tournent. */
function makeView(engine, targetSeat) {
  const order = [0, 1, 2, 3].map((i) => (targetSeat + i) % 4);
  const players = order.map((old, screen) => {
    const p = engine.players[old];
    let hand;
    if (old === targetSeat) {
      hand = p.hand.slice();
    } else {
      hand = new Array(34).fill(0);
      hand[0] = sumCounts(p.hand);
    }
    return {
      index: screen,
      name: p.name,
      score: p.score,
      seatWind: p.seatWind,
      riichi: p.riichi,
      melds: p.melds.map((m) => ({ type: m.type, tiles: m.tiles.slice(), open: m.open, kan: m.kan })),
      discards: p.discards.map((d) => ({ kind: d.kind, tsumogiri: d.tsumogiri, riichi: d.riichi, called: d.called })),
      hand,
      drawnTile: old === targetSeat ? p.drawnTile : null,
    };
  });
  const current = (engine.current - targetSeat + 4) % 4;
  const dealer = (engine.dealer - targetSeat + 4) % 4;
  const lastDiscard = engine.lastDiscard
    ? { player: (engine.lastDiscard.player - targetSeat + 4) % 4, kind: engine.lastDiscard.kind }
    : null;
  return {
    seat: targetSeat,
    players,
    current,
    dealer,
    phase: engine.phase,
    honba: engine.honba,
    riichiSticks: engine.riichiSticks,
    doraIndicators: engine.doraIndicators.slice(),
    lastDiscard,
    roundLabelText: engine.roundLabel(),
    remainingLiveCount: engine.remainingLive(),
  };
}

/** Options proposées au joueur ciblé (uniquement pour lui). */
function makePrompt(engine, targetSeat) {
  if (engine.phase === 'discard' && engine.current === targetSeat) {
    const tsumo = engine.canTsumo(targetSeat);
    return {
      type: 'discard',
      tsumo: !!tsumo,
      riichiKinds: engine.getRiichiDiscards(targetSeat),
      kanOptions: engine.getSelfKanOptions(targetSeat),
    };
  }
  if (engine.phase === 'await_calls' && engine.pendingCalls) {
    const pc = engine.pendingCalls;
    const o = pc.options[targetSeat];
    if (o) {
      return {
        type: 'call',
        kind: pc.kind,
        discarderName: engine.players[pc.discarder].name,
        options: {
          ron: !!o.ron,
          pon: !!o.pon,
          kan: !!o.kan,
          chi: o.chi ? o.chi.map((s) => s.slice()) : [],
        },
      };
    }
  }
  return null;
}

function buildPublicResult(res, engine) {
  const players = engine.players.map((p, i) => ({
    name: p.name,
    score: res.scores ? res.scores[i] : p.score,
    seatWind: p.seatWind,
  }));
  const common = {
    type: res.type,
    roundLabel: res.roundLabel,
    honba: res.honba,
    deltas: res.deltas,
    scores: res.scores,
    players,
    gameOver: res.gameOver,
    ranking: res.ranking,
  };
  if (res.type === 'win') {
    const snap = res.hands[res.winner];
    const hands = {};
    hands[res.winner] = { hand: snap.hand.slice(), melds: snap.melds.map((m) => ({ type: m.type, tiles: m.tiles.slice(), open: m.open })) };
    return Object.assign(common, {
      winner: res.winner,
      from: res.from,
      isTsumo: res.isTsumo,
      winTile: res.winTile,
      score: res.score,
      payment: res.payment,
      riichiSticksWon: res.riichiSticksWon,
      hands,
    });
  }
  const hands = {};
  for (const i of res.tenpai) {
    const snap = res.hands[i];
    hands[i] = { hand: snap.hand.slice(), melds: snap.melds.map((m) => ({ type: m.type, tiles: m.tiles.slice(), open: m.open })) };
  }
  return Object.assign(common, { tenpai: res.tenpai, noten: res.noten, hands });
}

function buildGameOverPayload(engine) {
  const res = engine.handResult;
  const ranking = res.ranking || engine.ranking();
  return {
    type: 'gameOver',
    ranking,
    scores: engine.players.map((p) => p.score),
    players: engine.players.map((p, i) => ({ name: p.name, score: p.score, seatWind: p.seatWind })),
    handsPlayed: engine.handsPlayed,
  };
}

function formatDelta(n) {
  return (n > 0 ? '+' : '') + n;
}

export class OnlineRiichiController {
  constructor(app, cfg) {
    this.app = app;
    this.net = cfg.net;
    this.seats = cfg.seats; // [{pid,name,pubkey,picture}] index = siège
    this.mySeat = cfg.mySeat || 0;
    this.isHost = !!cfg.isHost;
    this.roomCode = cfg.roomCode || '';
    this.seed = cfg.seed || ('online-' + Date.now() + '-' + Math.random().toString(36).slice(2));
    this.renderer = app.riichiRenderer;
    this.engine = null;
    this.view = null;
    this.prompt = null;

    this.destroyed = false;
    this._actionPending = false;
    this.riichiMode = false;
    this.riichiKinds = [];
    this.inputEnabled = false;
    this.keyActions = {};
    this.currentButtons = [];
    this.bannerTimer = null;
    this.tooltipTimer = null;

    this.hostBacklog = [];
    this.hostWaiters = [];
    this.pidToSeat = new Map(this.seats.map((s, i) => [s.pid, i]));
    this._postChain = Promise.resolve();
    this.scoreSubmitted = false;

    this._onMsg = this.onMessage.bind(this);
    this._onRoster = this.onRoster.bind(this);
    this._onPointerDown = this.onPointerDown.bind(this);
    this._onPointerMove = this.onPointerMove.bind(this);
    this._onPointerLeave = this.onPointerLeave.bind(this);
    this._onContextMenu = (e) => e.preventDefault();
    this._onQuit = () => this.confirmQuit();
  }

  // ------------------------------------------------------------------ démarrage
  start() {
    this.renderer.setTheme(this.app.settings.theme);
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

    $('riichiRound').textContent = 'Multijoueur';
    $('riichiSub').textContent = `Salon ${this.roomCode}`;
    $('riichiTurn').textContent = '—';
    $('riichiActions').innerHTML = '';
    this.hideBanner();
    this.hideTooltip();

    if (this.isHost) {
      const eng = new RiichiEngine({ seed: this.seed });
      eng.startGame();
      for (let i = 0; i < 4; i++) {
        eng.players[i].name = this.seats[i].name || `Joueur ${i + 1}`;
        eng.players[i].isAI = false;
      }
      this.engine = eng;
      this.net.start(this._onMsg, this._onRoster);
      this.broadcastState();
      this.hostLoop();
    } else {
      this.setStatus('Connexion à la partie…');
      this.net.start(this._onMsg, this._onRoster);
    }
  }

  _post(msg) {
    this._postChain = this._postChain
      .then(() => this.net.post(msg))
      .catch(() => null);
    return this._postChain;
  }

  // ------------------------------------------------------------------ messages
  onMessage(msg, env) {
    if (this.destroyed || !msg || typeof msg !== 'object') return;
    if (msg.to && msg.to !== this.net.pid) return;
    if (this.isHost) {
      const pid = env && env.pid;
      const seat = this.pidToSeat.get(pid);
      if (seat == null) return;
      const ev = { msg, seat };
      for (let i = 0; i < this.hostWaiters.length; i++) {
        const w = this.hostWaiters[i];
        if (w.predicate(ev)) {
          this.hostWaiters.splice(i, 1);
          w.resolve(ev);
          return;
        }
      }
      this.hostBacklog.push(ev);
      return;
    }
    // invité
    if (msg.t === 'state') {
      this.applyRemoteState(msg.view, msg.prompt || null);
    } else if (msg.t === 'handEnd') {
      this.onGuestHandEnd(msg.result);
    } else if (msg.t === 'gameOver') {
      this.onGuestGameOver(msg);
    } else if (msg.t === 'abort') {
      this.app.showToast('Un joueur a quitté la partie.', 3200);
      this.app.goMultiMenu();
    }
  }

  onRoster(players) {
    if (this.destroyed) return;
    const ids = new Set((players || []).map((p) => p.pid));
    const missing = this.seats.some((s) => !ids.has(s.pid));
    if (missing && (this.view || this.engine)) {
      if (this.isHost) this._post({ t: 'abort', reason: 'player_left' });
      this.app.showToast('Un joueur s’est déconnecté : retour au salon.', 3200);
      this.app.goMultiMenu();
    }
  }

  // ------------------------------------------------------------------ hôte : boucle
  waitHostEvent(predicate) {
    const idx = this.hostBacklog.findIndex(predicate);
    if (idx >= 0) return Promise.resolve(this.hostBacklog.splice(idx, 1)[0]);
    return new Promise((resolve) => this.hostWaiters.push({ predicate, resolve }));
  }

  waitLocalAction() {
    return new Promise((resolve) => { this.localActionResolver = resolve; });
  }

  waitLocalCall() {
    return new Promise((resolve) => { this.localCallResolver = resolve; });
  }

  broadcastState() {
    const eng = this.engine;
    if (!eng) return;
    for (let seat = 0; seat < 4; seat++) {
      const rawView = makeView(eng, seat);
      const prompt = makePrompt(eng, seat);
      if (seat === this.mySeat) {
        this.applyLocalState(rawView, prompt);
      } else {
        this._post({ t: 'state', game: 'mahjong', to: this.seats[seat].pid, view: rawView, prompt });
      }
    }
  }

  sanitizeCall(seat, msg, options) {
    const t = msg && msg.type;
    if (t === 'ron' && options && options.ron) return { type: 'ron' };
    if (t === 'pon' && options && options.pon) return { type: 'pon' };
    if (t === 'kan' && options && options.kan) return { type: 'kan' };
    if (t === 'chi' && options && options.chi && Array.isArray(msg.seq)) {
      const seq = options.chi.find((s) => s.length === 3 && s.every((v, i) => v === msg.seq[i]));
      if (seq) return { type: 'chi', seq };
    }
    return { type: 'pass' };
  }

  applyHostAction(seat, act) {
    const eng = this.engine;
    if (!eng || eng.phase !== 'discard' || eng.current !== seat || !act) return false;
    if (act.action === 'tsumo') {
      const sc = eng.canTsumo(seat);
      if (!sc) return false;
      return !!eng.tsumo(seat, sc).ok;
    }
    if (act.action === 'kan') {
      if (act.kind == null || (act.kanType !== 'ankan' && act.kanType !== 'kakan')) return false;
      return !!eng.declareKan(seat, act.kind, act.kanType).ok;
    }
    if (act.action === 'discard') {
      if (act.kind == null) return false;
      const r = eng.discard(seat, act.kind, { riichi: !!act.riichi });
      if (r.ok) this.app.audio.playSfx(act.riichi ? 'hint' : 'select');
      return !!r.ok;
    }
    return false;
  }

  async hostLoop() {
    try {
      while (!this.destroyed) {
        const eng = this.engine;
        if (!eng) return;
        if (eng.phase === 'discard') {
          const seat = eng.current;
          this._actionPending = false;
          this.broadcastState();
          let choice = null;
          if (seat === this.mySeat) {
            choice = await this.waitLocalAction();
            if (this.destroyed) return;
            this.applyHostAction(seat, choice);
          } else {
            const ev = await this.waitHostEvent((e) => e.msg.t === 'action' && e.seat === seat);
            if (this.destroyed) return;
            this.applyHostAction(seat, ev.msg);
          }
          // Si l'action était invalide, la phase/current n'ont pas changé : on reboucle.
        } else if (eng.phase === 'await_calls') {
          const pc = eng.pendingCalls;
          const eligible = Object.keys(pc.options).map(Number);
          this._actionPending = false;
          this.broadcastState();
          const responses = {};
          const jobs = [];
          if (eligible.includes(this.mySeat)) {
            jobs.push(this.waitLocalCall().then((resp) => { responses[this.mySeat] = resp; }));
          }
          for (const seat of eligible) {
            if (seat === this.mySeat) continue;
            jobs.push(this.waitHostEvent((e) => e.msg.t === 'call' && e.seat === seat).then((ev) => {
              responses[seat] = this.sanitizeCall(seat, ev.msg, pc.options[seat]);
            }));
          }
          await Promise.all(jobs);
          if (this.destroyed) return;
          eng.applyCallResponses(responses);
        } else if (eng.phase === 'ended' || eng.phase === 'gameover') {
          const payload = buildPublicResult(eng.handResult, eng);
          this._actionPending = true;
          this.clearActionsForModal();
          const localReady = this.showResultModal(payload, true);
          this._post({ t: 'handEnd', result: payload });
          const readyJobs = [localReady];
          for (let s = 0; s < 4; s++) {
            if (s === this.mySeat) continue;
            readyJobs.push(this.waitHostEvent((e) => e.msg.t === 'ready' && e.seat === s));
          }
          await Promise.all(readyJobs);
          if (this.destroyed) return;
          if (eng.phase === 'gameover') {
            const over = buildGameOverPayload(eng);
            this._post({ t: 'gameOver', ...over });
            await this.showGameOverModal(over, true);
            return;
          }
          eng.nextHand();
          this._actionPending = false;
          await sleep(280);
        } else {
          break;
        }
      }
    } catch (err) {
      console.error('Online host loop error', err);
      if (!this.destroyed) {
        this.app.showToast('Erreur multijoueur : ' + (err && err.message ? err.message : err), 4000);
        this.app.goMultiMenu();
      }
    }
  }

  // ------------------------------------------------------------------ hôte local & invité : état affiché
  applyLocalState(rawView, prompt) {
    this.view = hydrateView(rawView);
    this.prompt = prompt || null;
    this._actionPending = false;
    this.renderer.setEngine(this.view);
    this.updateHud();
    this.updateScoreboard();
    this.applyPromptToUi();
  }

  applyRemoteState(rawView, prompt) {
    this.view = hydrateView(rawView);
    this.prompt = prompt || null;
    this._actionPending = false;
    this.riichiMode = false;
    this.renderer.setEngine(this.view);
    this.updateHud();
    this.updateScoreboard();
    this.applyPromptToUi();
  }

  applyPromptToUi() {
    const p = this.prompt;
    this.riichiMode = false;
    this.riichiKinds = [];
    this.renderer.selectableMode = false;
    this.renderer.selectableKinds = null;
    this.renderer.selectableKinds = null;
    this.renderer.highlightSelectable = false;
    this.inputEnabled = false;
    this.renderer.hoverHandIndex = null;
    this.hideTooltip();
    if (!p) {
      this.clearActions();
      const v = this.view;
      if (v && (v.phase === 'ended' || v.phase === 'gameover')) this.setStatus('Fin de la main…');
      else if (v) this.setStatus(`Au tour de ${v.players[v.current] ? v.players[v.current].name : '…'}…`);
      return;
    }
    if (p.type === 'discard') {
      this.riichiKinds = p.riichiKinds || [];
      const me = this.view.players[0];
      const buttons = [];
      if (p.tsumo) buttons.push({ label: 'Tsumo !', primary: true, key: 't', onClick: () => this.localAction({ action: 'tsumo' }) });
      if (this.riichiKinds.length) buttons.push({ id: 'btnRiichiToggle', label: 'Riichi', key: 'r', onClick: () => this.toggleRiichiMode() });
      for (const k of (p.kanOptions || [])) {
        buttons.push({ label: `Kan ${tileName(k.kind)}`, key: 'k', onClick: () => this.localAction({ action: 'kan', kind: k.kind, kanType: k.type }) });
      }
      this.setActions(buttons);
      this.inputEnabled = true;
      this.refreshSelectable();
      if (me && me.riichi) this.setStatus('En riichi : défaussez la tuile piochée (ou gagnez avec Tsumo).');
      else if (p.tsumo) this.setStatus('À vous : vous pouvez gagner (Tsumo) ou choisir une tuile à défausser.');
      else this.setStatus('À vous de jouer : choisissez une tuile à défausser.');
    } else if (p.type === 'call') {
      const o = p.options || {};
      const buttons = [];
      if (o.ron) buttons.push({ label: 'Ron !', primary: true, key: 'r', onClick: () => this.localAction({ type: 'ron' }) });
      if (o.pon) buttons.push({ label: 'Pon', key: 'p', onClick: () => this.localAction({ type: 'pon' }) });
      if (o.kan) buttons.push({ label: 'Kan', key: 'k', onClick: () => this.localAction({ type: 'kan' }) });
      for (const seq of (o.chi || [])) {
        buttons.push({ label: `Chi ${tileName(seq[0])} · ${tileName(seq[1])} · ${tileName(seq[2])}`, key: 'c', onClick: () => this.localAction({ type: 'chi', seq }) });
      }
      buttons.push({ label: 'Passer', key: ' ', onClick: () => this.localAction({ type: 'pass' }) });
      this.setActions(buttons);
      this.setStatus(`${p.discarderName || 'Un joueur'} jette ${tileName(p.kind)} : à vous de choisir.`);
      this.app.audio.playSfx('hint');
    }
  }

  refreshSelectable() {
    const p = this.prompt;
    if (!p || p.type !== 'discard') {
      this.renderer.selectableMode = false;
      this.renderer.selectableKinds = null;
      this.renderer.highlightSelectable = false;
      return;
    }
    const me = this.view.players[0];
    let set;
    if (me.riichi) {
      set = new Set(me.drawnTile != null ? [me.drawnTile] : []);
    } else if (this.riichiMode) {
      set = new Set(this.riichiKinds);
    } else {
      set = new Set();
      for (let k = 0; k < 34; k++) if (me.hand[k] > 0) set.add(k);
    }
    this.renderer.selectableKinds = set;
    this.renderer.selectableMode = true;
    this.renderer.riichiMode = this.riichiMode;
    this.renderer.highlightSelectable = !!(this.riichiMode || me.riichi);
  }

  toggleRiichiMode() {
    if (!this.prompt || this.prompt.type !== 'discard' || this._actionPending) return;
    this.riichiMode = !this.riichiMode;
    const btn = $('btnRiichiToggle');
    if (btn) {
      btn.innerHTML = (this.riichiMode ? 'Riichi ✓' : 'Riichi') + ' <kbd>R</kbd>';
      btn.classList.toggle('btn-primary', this.riichiMode);
    }
    this.refreshSelectable();
    if (this.riichiMode) this.setStatus('Mode riichi : choisissez une tuile qui laisse une main en attente (entourée d’or).');
    else this.setStatus('À vous de jouer : choisissez une tuile à défausser.');
  }

  localAction(choice) {
    if (!this.prompt || this._actionPending || this.destroyed) return;
    if (this.prompt.type === 'discard' && choice.action === 'discard') {
      const sel = this.renderer.selectableKinds;
      if (sel && !sel.has(choice.kind)) { this.app.audio.playSfx('error'); return; }
    }
    this._actionPending = true;
    this.inputEnabled = false;
    this.renderer.selectableMode = false;
    this.renderer.selectableKinds = null;
    this.renderer.highlightSelectable = false;
    this.renderer.hoverHandIndex = null;
    this.hideTooltip();
    if (this.isHost) {
      if (this.prompt.type === 'discard' && this.localActionResolver) {
        const r = this.localActionResolver;
        this.localActionResolver = null;
        r(choice);
      } else if (this.prompt.type === 'call' && this.localCallResolver) {
        const r = this.localCallResolver;
        this.localCallResolver = null;
        r(choice);
      }
      // L'hôte efface ses boutons ; le prochain état les remettra.
      this.clearActionsOnly();
    } else {
      this.clearActionsOnly();
      if (this.prompt.type === 'discard') {
        const msg = Object.assign({ t: 'action', seat: this.mySeat }, choice);
        this._post(msg);
        this.setStatus('Action envoyée…');
      } else if (this.prompt.type === 'call') {
        this._post(Object.assign({ t: 'call', seat: this.mySeat }, choice));
        this.setStatus('Réponse envoyée…');
      }
      this.app.audio.playSfx('ui');
    }
  }

  // ------------------------------------------------------------------ entrées
  onPointerDown(ev) {
    if (this.destroyed || !this.inputEnabled || !this.prompt || this.prompt.type !== 'discard' || this._actionPending) return;
    if (ev.button != null && ev.button !== 0) return;
    if (!$('modalRiichi').classList.contains('hidden')) return;
    const hit = this.renderer.handHit(ev.clientX, ev.clientY);
    if (!hit) return;
    ev.preventDefault();
    const sel = this.renderer.selectableKinds;
    if (sel && !sel.has(hit.kind)) { this.app.audio.playSfx('error'); return; }
    this.localAction({ action: 'discard', kind: hit.kind, riichi: this.riichiMode });
  }

  onPointerMove(ev) {
    if (this.destroyed) return;
    if (!this.inputEnabled || !this.prompt || this.prompt.type !== 'discard') {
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
    if (!this.prompt || this._actionPending) return;
    const key = ev.key === ' ' || ev.key === 'Spacebar' ? ' ' : ev.key.toLowerCase();
    if (this.keyActions[key]) {
      ev.preventDefault();
      this.keyActions[key]();
    }
  }

  // ------------------------------------------------------------------ UI HUD / scoreboard
  setActions(buttons) {
    this.clearActions();
    const bar = $('riichiActions');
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
      if (b.key) this.keyActions[String(b.key).toLowerCase()] = b.onClick;
    }
  }

  clearActions() {
    const bar = $('riichiActions');
    if (bar) bar.innerHTML = '';
    this.keyActions = {};
  }

  clearActionsOnly() {
    const bar = $('riichiActions');
    if (bar) bar.innerHTML = '';
    this.keyActions = {};
  }

  clearActionsForModal() {
    this.inputEnabled = false;
    this._actionPending = true;
    this.renderer.selectableMode = false;
    this.renderer.selectableKinds = null;
    this.renderer.highlightSelectable = false;
    this.renderer.hoverHandIndex = null;
    this.hideTooltip();
    this.clearActions();
  }

  setStatus(text) {
    const el = $('riichiStatus');
    if (el) el.textContent = text || '';
  }

  updateHud() {
    const v = this.view;
    if (!v) return;
    $('riichiRound').textContent = `${v.roundLabelText} · Multijoueur`;
    $('riichiSub').textContent = `Salon ${this.roomCode} · 4 joueurs`;
    $('riichiWall').textContent = String(v.remainingLiveCount);
    $('riichiHonba').textContent = String(v.honba);
    $('riichiSticks').textContent = String(v.riichiSticks);
    const active = v.phase !== 'ended' && v.phase !== 'gameover';
    $('riichiTurn').textContent = active && v.players[v.current] ? v.players[v.current].name : '—';
  }

  updateScoreboard() {
    const v = this.view;
    const board = $('riichiScores');
    if (!v || !board) return;
    board.innerHTML = '';
    const active = v.phase !== 'ended' && v.phase !== 'gameover';
    for (const p of v.players) {
      const chip = document.createElement('div');
      chip.className = 'riichi-player' + (p.index === 0 ? ' me' : '') + (active && v.current === p.index ? ' active' : '') + (v.dealer === p.index ? ' dealer' : '');
      chip.innerHTML =
        `<span class="rp-wind">${SEAT_CHARS[p.seatWind] || '東'}</span>` +
        `<span class="rp-name">${escapeHtml(p.name)}${p.riichi ? ' <em class="rp-riichi">R</em>' : ''}</span>` +
        `<b class="rp-score">${p.score}</b>`;
      board.appendChild(chip);
    }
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

  // ------------------------------------------------------------------ résultats (hôte & invité)
  showResultModal(payload, hostLocal) {
    const modal = $('modalRiichi');
    modal.classList.remove('hidden');
    const title = $('riichiResultTitle');
    const sub = $('riichiResultSub');
    const body = $('riichiResultBody');
    const actions = $('riichiResultActions');
    body.innerHTML = '';
    actions.innerHTML = '';
    const p = payload.players || [];
    const you = p[this.mySeat] ? p[this.mySeat].name : 'Vous';

    if (payload.type === 'win') {
      const sc = payload.score;
      title.textContent = payload.winner === this.mySeat ? 'Vous gagnez !' : `${p[payload.winner] ? p[payload.winner].name : 'Un joueur'} gagne`;
      sub.textContent = `${payload.roundLabel || ''} · ${payload.isTsumo ? 'Tsumo' : 'Ron'}${payload.from != null && p[payload.from] ? ' sur ' + p[payload.from].name : ''} · ${tileName(payload.winTile)}`;
      const yakuList = sc.yaku.map((y) => `<span class="yaku-chip${y.dora ? ' dora' : ''}">${escapeHtml(y.name)}${y.han > 1 ? ' ×' + y.han : ''}</span>`).join('');
      const totalLine = sc.yakuman
        ? `Yakuman${sc.han > 13 ? ' ×' + Math.floor(sc.han / 13) : ''}`
        : `${sc.han} han · ${sc.fu} fu${sc.limit ? ' · ' + sc.limit : ''}`;
      const payLine = payload.isTsumo
        ? 'Tsumo'
        : `Ron : ${payload.payment.amount}`;
      const yakuHtml = `<div class="riichi-section"><div class="riichi-sec-title">Yaku</div><div class="yaku-list">${yakuList}</div><div class="riichi-total">${escapeHtml(totalLine)} · ${escapeHtml(payLine)}${payload.honba ? ' · ' + payload.honba + ' honba' : ''}${payload.riichiSticksWon ? ' · ' + payload.riichiSticksWon + ' bâton(s) riichi' : ''}</div></div>`;
      const handHtml = '<div class="riichi-section"><div class="riichi-sec-title">Main gagnante</div><div class="hand-preview" id="riichiWinHand"></div></div>';
      const deltasHtml = `<div class="riichi-section"><div class="riichi-sec-title">Scores</div><div class="riichi-deltas">${p.map((pl, i) => `<div class="riichi-delta${i === payload.winner ? ' winner' : ''}${i === this.mySeat ? ' me' : ''}"><span>${escapeHtml(pl.name)}</span><b>${formatDelta(payload.deltas[i])}</b><em>${payload.scores[i]}</em></div>`).join('')}</div></div>`;
      body.innerHTML = yakuHtml + handHtml + deltasHtml;
      const snap = payload.hands[payload.winner];
      this.renderHandPreview($('riichiWinHand'), snap.hand, snap.melds, payload.winTile);
    } else {
      title.textContent = 'Draw exhaustif';
      sub.textContent = `${payload.roundLabel || ''} · mur épuisé`;
      const tenpaiNames = (payload.tenpai || []).map((i) => p[i].name).join(', ') || 'Aucun';
      const notenNames = (payload.noten || []).map((i) => p[i].name).join(', ') || 'Aucun';
      const info = `<div class="riichi-section"><div class="riichi-sec-title">En attente (tenpai)</div><div class="riichi-line good">${escapeHtml(tenpaiNames)}</div><div class="riichi-sec-title" style="margin-top:10px">Non en attente</div><div class="riichi-line">${escapeHtml(notenNames)}</div></div>`;
      const deltasHtml = `<div class="riichi-section"><div class="riichi-sec-title">Scores</div><div class="riichi-deltas">${p.map((pl, i) => `<div class="riichi-delta${i === this.mySeat ? ' me' : ''}"><span>${escapeHtml(pl.name)}</span><b>${formatDelta(payload.deltas[i])}</b><em>${payload.scores[i]}</em></div>`).join('')}</div></div>`;
      body.innerHTML = info + deltasHtml;
      for (const i of (payload.tenpai || [])) {
        const snap = payload.hands[i];
        if (!snap) continue;
        const sec = document.createElement('div');
        sec.className = 'riichi-section';
        sec.innerHTML = `<div class="riichi-sec-title">${escapeHtml(p[i].name)} — tenpai</div><div class="hand-preview"></div>`;
        body.appendChild(sec);
        this.renderHandPreview(sec.querySelector('.hand-preview'), snap.hand, snap.melds, null);
      }
    }

    return new Promise((resolve) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'btn btn-primary';
      btn.textContent = payload.gameOver ? '🏆 Voir le classement' : 'Main suivante';
      btn.addEventListener('click', () => {
        this.app.audio.playSfx('ui');
        modal.classList.add('hidden');
        if (!hostLocal) {
          this._post({ t: 'ready' });
          this.setStatus('En attente des autres joueurs…');
        }
        resolve();
      });
      actions.appendChild(btn);
    });
  }

  onGuestHandEnd(payload) {
    this._actionPending = true;
    this.clearActionsForModal();
    this.showResultModal(payload, false);
  }

  onGuestGameOver(over) {
    this.clearActionsForModal();
    this.showGameOverModal(over, false);
  }

  async showGameOverModal(over, hostLocal) {
    const modal = $('modalRiichi');
    modal.classList.remove('hidden');
    $('riichiResultTitle').textContent = 'Partie terminée';
    const ranking = over.ranking || [];
    const humanRank = ranking.indexOf(this.mySeat) + 1;
    $('riichiResultSub').textContent = `Multijoueur · ${humanRank === 1 ? '1re' : humanRank + 'e'} place`;
    const body = $('riichiResultBody');
    body.innerHTML = '';
    const p = over.players || [];
    const sec = document.createElement('div');
    sec.className = 'riichi-section';
    sec.innerHTML = '<div class="riichi-sec-title">Classement final</div>';
    const list = document.createElement('div');
    list.className = 'riichi-ranking';
    const medals = ['🥇', '🥈', '🥉', '4e'];
    ranking.forEach((pi, idx) => {
      const row = document.createElement('div');
      row.className = 'riichi-rank-row' + (pi === this.mySeat ? ' me' : '');
      row.innerHTML = `<span class="rank-ico">${medals[idx]}</span><span class="rank-name">${escapeHtml(p[pi] ? p[pi].name : 'Joueur')}</span><b>${over.scores[pi]}</b>`;
      list.appendChild(row);
    });
    sec.appendChild(list);
    body.appendChild(sec);
    const sum = document.createElement('div');
    sum.className = 'riichi-section riichi-summary';
    sum.innerHTML = `<span>${over.handsPlayed || 1} main${(over.handsPlayed || 1) > 1 ? 's' : ''} jouée${(over.handsPlayed || 1) > 1 ? 's' : ''}</span><span>Salon ${escapeHtml(this.roomCode)}</span>`;
    body.appendChild(sum);
    const actions = $('riichiResultActions');
    actions.innerHTML = '';

    // publier son score signé au classement multijoueur (une seule fois)
    if (!this.scoreSubmitted && typeof this.app.submitScore === 'function') {
      this.scoreSubmitted = true;
      const myScore = over.scores[this.mySeat];
      Promise.resolve(this.app.submitScore('multi', myScore, { rank: humanRank, room: this.roomCode, players: 4 })).catch(() => {});
    }

    return new Promise((resolve) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'btn btn-primary';
      btn.textContent = '🗺️ Retour au menu multijoueur';
      btn.addEventListener('click', () => {
        this.app.audio.playSfx('ui');
        modal.classList.add('hidden');
        resolve();
        this.app.goMultiMenu();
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

  // ------------------------------------------------------------------ sortie
  confirmQuit() {
    let ok = false;
    try { ok = window.confirm('Quitter la partie multijoueur ?'); } catch (e) { ok = false; }
    if (ok) this.app.goMultiMenu();
  }

  draw(now, dt) {
    this.renderer.draw(now, dt);
  }

  destroy() {
    if (this.destroyed) return;
    this.destroyed = true;
    if (this.bannerTimer) { clearTimeout(this.bannerTimer); this.bannerTimer = null; }
    if (this.tooltipTimer) { clearTimeout(this.tooltipTimer); this.tooltipTimer = null; }
    if (this.localActionResolver) { const r = this.localActionResolver; this.localActionResolver = null; r(null); }
    if (this.localCallResolver) { const r = this.localCallResolver; this.localCallResolver = null; r({ type: 'pass' }); }
    for (const w of this.hostWaiters) { try { w.resolve({ msg: { t: 'abort' }, seat: 0 }); } catch (e) { /* ignore */ } }
    this.hostWaiters = [];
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
    try { if (this.net) { this.net.stop(); this.net.leave().catch(() => {}); } } catch (e) { /* ignore */ }
    this.renderer.setEngine(null);
    this.renderer.selectableMode = false;
    this.renderer.selectableKinds = null;
    this.renderer.highlightSelectable = false;
    this.renderer.hoverHandIndex = null;
    this.renderer.particles = [];
  }
}

function escapeHtml(v) {
  return String(v == null ? '' : v).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
