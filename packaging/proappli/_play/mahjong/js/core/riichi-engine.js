// Moteur de partie Riichi japonais (4 joueurs, tour par tour, sans DOM).
// Le contrôleur (humain + IA) pilote les actions ; le moteur valide les coups,
// gère le mur, les appels, le riichi, le furiten, les scores et l'enchaînement des mains.

import { makeRng, shuffle } from './rng.js';
import {
  emptyCounts, sumCounts, getWaits, scoreHand, computePayments, isTenpai, tileLabel,
} from './riichi-rules.js';

export const PLAYER_NAMES = ['Vous', 'Hana', 'Kaito', 'Yuki'];
export const AI_NAMES = ['Hana', 'Kaito', 'Yuki'];

const MAX_KANS = 4;
const MAX_HANDS = 12; // garde-fou (répétitions du donneur)

export class RiichiEngine {
  /**
   * @param {object} opts { seed, startScore, roundLength (mains par manche, 4 = Est seul), maxHands }
   */
  constructor(opts = {}) {
    this.seed = opts.seed;
    this.rng = makeRng(opts.seed);
    this.startScore = opts.startScore == null ? 25000 : opts.startScore;
    this.roundLength = opts.roundLength == null ? 4 : opts.roundLength;
    this.maxHands = opts.maxHands == null ? MAX_HANDS : opts.maxHands;
    this.roundWind = 0; // Est uniquement
    this.dealer = 0;
    this.honba = 0;
    this.riichiSticks = 0;
    this.handsCompleted = 0;
    this.handsPlayed = 0;
    this.handNo = 1;
    this.phase = 'idle';
    this.players = [];
    this.wall = [];
    this.deadWall = [];
    this.liveIndex = 0;
    this.rinshanUsed = 0;
    this.kanCount = 0;
    this.doraIndicators = [];
    this.uraIndicators = [];
    this.current = 0;
    this.drawnTile = null; // pas utilisé (par joueur)
    this.lastDiscard = null;
    this.pendingCalls = null;
    this.handResult = null;
    this.history = [];
    this.turnCount = 0;
  }

  // ------------------------------------------------------------------ initialisation
  startGame(opts = {}) {
    this.roundWind = 0;
    this.dealer = opts.dealer == null ? 0 : opts.dealer;
    this.honba = 0;
    this.riichiSticks = 0;
    this.handsCompleted = 0;
    this.handsPlayed = 0;
    this.handNo = 1;
    this.history = [];
    this.handResult = null;
    this.players = [];
    for (let i = 0; i < 4; i++) {
      this.players.push({
        index: i,
        name: PLAYER_NAMES[i] || `Joueur ${i + 1}`,
        isAI: i !== 0,
        difficulty: 'medium',
        score: this.startScore,
        seatWind: (i - this.dealer + 4) % 4,
        hand: emptyCounts(),
        melds: [],
        discards: [],
        riichi: false,
        ippatsu: false,
        tempFuriten: false,
        riichiFuriten: false,
        drawnTile: null,
        rinshanFlag: false,
        riichiTurn: -1,
      });
    }
    this.startHand();
    return this;
  }

  seatWindOf(p) { return (p - this.dealer + 4) % 4; }
  isDealer(p) { return p === this.dealer; }
  remainingLive() { return this.wall.length - this.liveIndex; }
  roundLabel() {
    return `${['Est', 'Sud'][this.roundWind] || 'Est'} ${Math.min(this.roundLength, this.handNo)}`;
  }

  startHand() {
    // Construction du mur : 136 tuiles (34 types × 4), 122 vivantes + 14 mortes.
    const tiles = [];
    for (let k = 0; k < 34; k++) for (let i = 0; i < 4; i++) tiles.push(k);
    const shuffled = shuffle(tiles, this.rng);
    this.wall = shuffled.slice(0, 122);
    this.deadWall = shuffled.slice(122, 136);
    this.liveIndex = 0;
    this.rinshanUsed = 0;
    this.kanCount = 0;
    this.doraIndicators = [this.deadWall[0]];
    this.uraIndicators = [this.deadWall[1]];
    this.pendingCalls = null;
    this.handResult = null;
    this.lastDiscard = null;
    this.handsPlayed++;
    this.turnCount = 0;

    for (const p of this.players) {
      p.score = p.score; // conservé
      p.seatWind = this.seatWindOf(p.index);
      p.hand = emptyCounts();
      p.melds = [];
      p.discards = [];
      p.riichi = false;
      p.ippatsu = false;
      p.tempFuriten = false;
      p.riichiFuriten = false;
      p.drawnTile = null;
      p.rinshanFlag = false;
      p.riichiTurn = -1;
    }
    // Distribution : 13 tuiles à chacun.
    for (let round = 0; round < 13; round++) {
      for (let i = 0; i < 4; i++) {
        const p = (this.dealer + i) % 4;
        const t = this.wall[this.liveIndex++];
        this.players[p].hand[t]++;
      }
    }
    // Le donneur pioche sa 14e tuile.
    this.current = this.dealer;
    this.phase = 'discard';
    const t = this.wall[this.liveIndex++];
    this.players[this.dealer].hand[t]++;
    this.players[this.dealer].drawnTile = t;
    this.players[this.dealer].rinshanFlag = false;
  }

  // ------------------------------------------------------------------ pioche
  drawFor(p) {
    if (this.liveIndex >= this.wall.length) return null;
    const t = this.wall[this.liveIndex++];
    this.players[p].hand[t]++;
    this.players[p].drawnTile = t;
    return t;
  }

  beginTurn(p) {
    if (this.liveIndex >= this.wall.length) {
      return this.exhaustiveDraw();
    }
    this.current = p;
    const pl = this.players[p];
    pl.tempFuriten = false;
    pl.rinshanFlag = false;
    this.drawFor(p);
    this.phase = 'discard';
    return { type: 'draw', player: p, tile: pl.drawnTile };
  }

  // ------------------------------------------------------------------ options de victoire
  /** Score d'une victoire sur pioche (tsumo) pour le joueur p, ou null. */
  canTsumo(p) {
    if (this.phase !== 'discard' || this.current !== p) return null;
    const pl = this.players[p];
    if (pl.drawnTile == null) return null;
    return scoreHand({
      counts: pl.hand,
      melds: pl.melds,
      winTile: pl.drawnTile,
      isTsumo: true,
      isRiichi: pl.riichi,
      isIppatsu: pl.riichi && pl.ippatsu,
      isRinshan: pl.rinshanFlag,
      seatWind: pl.seatWind,
      roundWind: this.roundWind,
      doraIndicators: this.doraIndicators,
      uraIndicators: this.uraIndicators,
      isDealer: this.isDealer(p),
    });
  }

  /** Score d'un ron pour le joueur q sur la tuile kind, ou null (furiten inclus). */
  getRonScore(q, kind) {
    const pl = this.players[q];
    if (pl.riichi && pl.riichiFuriten) return null;
    if (pl.tempFuriten) return null;
    const waits = getWaits(pl.hand, pl.melds);
    if (!waits.includes(kind)) return null;
    // furiten permanent : un de ses propres déchets complète sa main
    for (const d of pl.discards) {
      if (waits.includes(d.kind)) return null;
    }
    pl.hand[kind]++;
    const score = scoreHand({
      counts: pl.hand,
      melds: pl.melds,
      winTile: kind,
      isTsumo: false,
      isRiichi: pl.riichi,
      isIppatsu: pl.riichi && pl.ippatsu,
      seatWind: pl.seatWind,
      roundWind: this.roundWind,
      doraIndicators: this.doraIndicators,
      uraIndicators: this.uraIndicators,
      isDealer: this.isDealer(q),
    });
    pl.hand[kind]--;
    return score || null;
  }

  canRiichi(p, discardKind) {
    const pl = this.players[p];
    if (pl.riichi) return false;
    if (pl.score < 1000) return false;
    if (this.remainingLive() < 4) return false;
    if (pl.melds.some((m) => m.open)) return false;
    if (pl.hand[discardKind] <= 0) return false;
    pl.hand[discardKind]--;
    const ok = getWaits(pl.hand, pl.melds).length > 0;
    pl.hand[discardKind]++;
    return ok;
  }

  getRiichiDiscards(p) {
    const pl = this.players[p];
    const out = [];
    for (let k = 0; k < 34; k++) {
      if (pl.hand[k] > 0 && this.canRiichi(p, k)) out.push(k);
    }
    return out;
  }

  /** Kans possibles sur son propre tour : [{kind, type:'ankan'|'kakan'}] */
  getSelfKanOptions(p) {
    if (this.phase !== 'discard' || this.current !== p) return [];
    const pl = this.players[p];
    if (pl.riichi) return [];
    if (this.kanCount >= MAX_KANS || this.rinshanUsed >= 4) return [];
    const out = [];
    for (let k = 0; k < 34; k++) {
      if (pl.hand[k] >= 4) out.push({ kind: k, type: 'ankan' });
    }
    for (const m of pl.melds) {
      if (m.type === 'pon' && m.open && pl.hand[m.tiles[0]] >= 1) {
        out.push({ kind: m.tiles[0], type: 'kakan' });
      }
    }
    return out;
  }

  // ------------------------------------------------------------------ défausse & appels
  buildCallOptions(discarder, kind) {
    const options = {};
    const wallEmpty = this.remainingLive() <= 0;
    for (let off = 1; off < 4; off++) {
      const q = (discarder + off) % 4;
      const pl = this.players[q];
      const o = {};
      const ron = this.getRonScore(q, kind);
      if (ron) o.ron = ron;
      if (!pl.riichi && !wallEmpty) {
        if (pl.hand[kind] >= 2) o.pon = true;
        if (pl.hand[kind] >= 3 && this.kanCount < MAX_KANS && this.rinshanUsed < 4) o.kan = true;
        if (q === (discarder + 1) % 4 && kind < 27) {
          const seqs = [];
          const n = kind % 9;
          const base = kind - n;
          if (n >= 2 && pl.hand[kind - 2] > 0 && pl.hand[kind - 1] > 0) seqs.push([kind - 2, kind - 1, kind]);
          if (n >= 1 && n <= 7 && pl.hand[kind - 1] > 0 && pl.hand[kind + 1] > 0) seqs.push([kind - 1, kind, kind + 1]);
          if (n <= 6 && pl.hand[kind + 1] > 0 && pl.hand[kind + 2] > 0) seqs.push([kind, kind + 1, kind + 2]);
          if (seqs.length) o.chi = seqs;
        }
      }
      if (Object.keys(o).length) options[q] = o;
    }
    return options;
  }

  /**
   * Le joueur p défausse kind. opts.riichi = déclarer riichi avec cette défausse.
   */
  discard(p, kind, opts = {}) {
    if (this.phase !== 'discard' || this.current !== p) return { ok: false, error: 'not_turn' };
    const pl = this.players[p];
    if (pl.hand[kind] <= 0) return { ok: false, error: 'no_tile' };
    const declaredRiichi = !!opts.riichi;
    if (pl.riichi && pl.drawnTile != null && kind !== pl.drawnTile) return { ok: false, error: 'riichi_tsumogiri' };
    if (declaredRiichi) {
      if (!this.canRiichi(p, kind)) return { ok: false, error: 'cannot_riichi' };
      pl.score -= 1000;
      this.riichiSticks += 1;
      pl.riichi = true;
      pl.riichiTurn = this.turnCount;
      pl.ippatsu = true;
    } else if (pl.riichi) {
      // Le joueur en riichi vient de défausser : l'ippatsu expire.
      pl.ippatsu = false;
    }

    pl.hand[kind]--;
    const tsumogiri = pl.drawnTile === kind;
    pl.drawnTile = null;
    pl.rinshanFlag = false;
    const rec = { kind, tsumogiri, riichi: declaredRiichi, called: false, calledBy: null, turn: this.turnCount };
    pl.discards.push(rec);
    this.lastDiscard = { player: p, kind, tsumogiri, riichi: declaredRiichi };
    this.turnCount++;
    this.history.push({ t: 'discard', p, kind, riichi: declaredRiichi });

    const options = this.buildCallOptions(p, kind);
    if (Object.keys(options).length) {
      this.pendingCalls = { discarder: p, kind, options, tsumogiri, declaredRiichi };
      this.phase = 'await_calls';
      return { ok: true, calls: true, pending: this.pendingCalls };
    }
    this.pendingCalls = null;
    this.advanceAfterNoCalls(p);
    return { ok: true, calls: false };
  }

  advanceAfterNoCalls(discarder) {
    const next = (discarder + 1) % 4;
    return this.beginTurn(next);
  }

  /**
   * Applique les réponses aux appels.
   * responses : { [playerIdx]: { type:'ron'|'pon'|'kan'|'chi'|'pass', seq? } }
   */
  applyCallResponses(responses) {
    if (this.phase !== 'await_calls' || !this.pendingCalls) return { ok: false, error: 'no_calls_pending' };
    const pending = this.pendingCalls;
    const { discarder, kind, options } = pending;
    const resp = responses || {};

    // 1) ron prioritaire (le plus proche du discateur dans l'ordre du tour)
    for (let off = 1; off < 4; off++) {
      const q = (discarder + off) % 4;
      if (resp[q] && resp[q].type === 'ron' && options[q] && options[q].ron) {
        const pl = this.players[q];
        pl.hand[kind]++;
        const score = options[q].ron;
        const res = this.settleWin(q, score, { isTsumo: false, from: discarder, winTile: kind });
        return { ok: true, type: 'ron', result: res };
      }
    }
    // Ceux qui pouvaient ronner et ne l'ont pas fait sont furiten.
    for (const key of Object.keys(options)) {
      const q = Number(key);
      if (options[q].ron && !(resp[q] && resp[q].type === 'ron')) {
        const pl = this.players[q];
        pl.tempFuriten = true;
        if (pl.riichi) pl.riichiFuriten = true;
      }
    }

    // 2) pon / kan (prioritaires sur chi), le plus proche du discateur
    for (let off = 1; off < 4; off++) {
      const q = (discarder + off) % 4;
      const r = resp[q];
      if (!r || !options[q]) continue;
      if (r.type === 'pon' && options[q].pon) {
        this.markDiscardCalled(discarder, q);
        this.clearIppatsu();
        const pl = this.players[q];
        pl.hand[kind] -= 2;
        pl.melds.push({ type: 'pon', tiles: [kind, kind, kind], open: true, kan: false, from: discarder });
        pl.drawnTile = null;
        pl.rinshanFlag = false;
        this.pendingCalls = null;
        this.current = q;
        this.phase = 'discard';
        this.history.push({ t: 'pon', p: q, kind });
        return { ok: true, type: 'pon', player: q };
      }
      if (r.type === 'kan' && options[q].kan) {
        this.markDiscardCalled(discarder, q);
        this.clearIppatsu();
        const pl = this.players[q];
        pl.hand[kind] -= 3;
        pl.melds.push({ type: 'kan', tiles: [kind, kind, kind, kind], open: true, kan: true, from: discarder });
        this.revealKanDora();
        const tile = this.drawRinshan(q);
        this.pendingCalls = null;
        this.current = q;
        this.phase = 'discard';
        this.history.push({ t: 'kan', p: q, kind, open: true });
        return { ok: true, type: 'kan', player: q, tile };
      }
    }
    // 3) chi (seulement le joueur suivant)
    const chiQ = (discarder + 1) % 4;
    const rchi = resp[chiQ];
    if (rchi && rchi.type === 'chi' && options[chiQ] && options[chiQ].chi) {
      const seq = options[chiQ].chi.find((s) => Array.isArray(rchi.seq) && s.length === 3 && s.every((v, i) => v === rchi.seq[i]));
      if (seq) {
        this.markDiscardCalled(discarder, chiQ);
        this.clearIppatsu();
        const pl = this.players[chiQ];
        // Retire les deux tuiles complémentaires de la main.
        let needKind = kind;
        for (const t of seq) {
          if (t === needKind) { needKind = -1; continue; }
          pl.hand[t]--;
        }
        pl.melds.push({ type: 'chi', tiles: seq.slice(), open: true, kan: false, from: discarder });
        pl.drawnTile = null;
        pl.rinshanFlag = false;
        this.pendingCalls = null;
        this.current = chiQ;
        this.phase = 'discard';
        this.history.push({ t: 'chi', p: chiQ, kind, seq });
        return { ok: true, type: 'chi', player: chiQ, seq };
      }
    }

    // 4) aucun appel
    this.pendingCalls = null;
    const next = (discarder + 1) % 4;
    const res = this.beginTurn(next);
    return { ok: true, type: 'none', next, result: res };
  }

  markDiscardCalled(discarder, caller) {
    const d = this.players[discarder].discards[this.players[discarder].discards.length - 1];
    if (d) { d.called = true; d.calledBy = caller; }
  }

  clearIppatsu() {
    for (const p of this.players) p.ippatsu = false;
  }

  revealKanDora() {
    this.kanCount++;
    if (this.kanCount <= MAX_KANS) {
      this.doraIndicators.push(this.deadWall[6 + (this.kanCount - 1)]);
      this.uraIndicators.push(this.deadWall[10 + (this.kanCount - 1)]);
    }
  }

  drawRinshan(p) {
    const tile = this.deadWall[2 + this.rinshanUsed];
    this.rinshanUsed++;
    this.players[p].hand[tile]++;
    this.players[p].drawnTile = tile;
    this.players[p].rinshanFlag = true;
    return tile;
  }

  // ------------------------------------------------------------------ kans sur son tour
  declareKan(p, kind, type) {
    if (this.phase !== 'discard' || this.current !== p) return { ok: false, error: 'not_turn' };
    const pl = this.players[p];
    if (pl.riichi) return { ok: false, error: 'riichi' };
    if (this.kanCount >= MAX_KANS || this.rinshanUsed >= 4) return { ok: false, error: 'max_kans' };
    if (type === 'ankan') {
      if (pl.hand[kind] < 4) return { ok: false, error: 'no_four' };
      pl.hand[kind] -= 4;
      pl.melds.push({ type: 'kan', tiles: [kind, kind, kind, kind], open: false, kan: true, from: p });
    } else if (type === 'kakan') {
      const idx = pl.melds.findIndex((m) => m.type === 'pon' && m.open && m.tiles[0] === kind);
      if (idx < 0 || pl.hand[kind] < 1) return { ok: false, error: 'no_pon' };
      pl.hand[kind] -= 1;
      const old = pl.melds[idx];
      pl.melds[idx] = { type: 'kan', tiles: [kind, kind, kind, kind], open: true, kan: true, from: old.from };
    } else {
      return { ok: false, error: 'bad_type' };
    }
    this.clearIppatsu();
    this.revealKanDora();
    const tile = this.drawRinshan(p);
    this.phase = 'discard';
    this.current = p;
    this.history.push({ t: 'kan', p, kind, open: type === 'kakan' });
    return { ok: true, tile };
  }

  // ------------------------------------------------------------------ victoire
  tsumo(p, score) {
    if (this.phase !== 'discard' || this.current !== p) return { ok: false, error: 'not_turn' };
    const s = score || this.canTsumo(p);
    if (!s) return { ok: false, error: 'no_yaku' };
    return { ok: true, result: this.settleWin(p, s, { isTsumo: true, from: null, winTile: this.players[p].drawnTile }) };
  }

  settleWin(winner, score, info) {
    const w = this.players[winner];
    const isDealer = this.isDealer(winner);
    const pay = computePayments(score, isDealer, info.isTsumo, this.honba);
    const deltas = [0, 0, 0, 0];
    if (info.isTsumo) {
      for (let q = 0; q < 4; q++) {
        if (q === winner) continue;
        const amt = isDealer ? pay.each : (q === this.dealer ? pay.dealerPay : pay.otherPay);
        deltas[q] -= amt;
        deltas[winner] += amt;
      }
    } else {
      const amt = pay.amount;
      deltas[info.from] -= amt;
      deltas[winner] += amt;
    }
    const sticksWon = this.riichiSticks;
    if (sticksWon > 0) {
      deltas[winner] += sticksWon * 1000;
      this.riichiSticks = 0;
    }
    for (let i = 0; i < 4; i++) this.players[i].score += deltas[i];

    const result = {
      type: 'win',
      winner,
      from: info.from,
      isTsumo: !!info.isTsumo,
      winTile: info.winTile,
      score,
      payment: pay,
      deltas,
      riichiSticksWon: sticksWon,
      honba: this.honba,
      roundLabel: this.roundLabel(),
      handNo: this.handNo,
      doraIndicators: this.doraIndicators.slice(),
      uraIndicators: w.riichi ? this.uraIndicators.slice() : [],
      hands: this.players.map((p) => ({ hand: p.hand.slice(), melds: p.melds.map((m) => ({ type: m.type, tiles: m.tiles.slice(), open: m.open })) })),
    };
    this.finalizeHand({ dealerKeeps: isDealer });
    result.dealerKeeps = isDealer;
    result.scores = this.players.map((p) => p.score);
    result.gameOver = this.handResult.gameOver;
    result.ranking = this.handResult.ranking;
    result.nextDealer = this.handResult.nextDealer;
    result.honbaNext = this.handResult.honba;
    this.handResult = result;
    this.history.push({ t: 'win', winner, score: { han: score.han, fu: score.fu, yaku: score.yaku.map((y) => y.name), yakuman: score.yakuman } });
    return result;
  }

  // ------------------------------------------------------------------ fin de main / manche
  finalizeHand({ dealerKeeps }) {
    let nextHonba;
    if (dealerKeeps) {
      nextHonba = this.honba + 1;
      // le donneur reste
    } else {
      this.dealer = (this.dealer + 1) % 4;
      this.handsCompleted++;
      this.handNo = this.handsCompleted + 1;
      nextHonba = 0;
      for (let i = 0; i < 4; i++) this.players[i].seatWind = this.seatWindOf(i);
    }
    this.honba = nextHonba;
    const bust = this.players.some((p) => p.score < 0);
    const gameOver = bust || this.handsCompleted >= this.roundLength || this.handsPlayed >= this.maxHands;
    this.phase = gameOver ? 'gameover' : 'ended';
    const ranking = this.players.map((p) => p.index).sort((a, b) => (this.players[b].score - this.players[a].score) || (a - b));
    this.handResult = Object.assign(this.handResult || {}, {
      dealerKeeps,
      nextDealer: this.dealer,
      honba: this.honba,
      handsCompleted: this.handsCompleted,
      gameOver,
      ranking,
      scores: this.players.map((p) => p.score),
    });
    return this.handResult;
  }

  exhaustiveDraw() {
    const label = this.roundLabel();
    const handNo = this.handNo;
    const honbaUsed = this.honba;
    const tenpai = [];
    for (let i = 0; i < 4; i++) {
      const p = this.players[i];
      if (isTenpai(p.hand, p.melds)) tenpai.push(i);
    }
    const noten = [0, 1, 2, 3].filter((i) => !tenpai.includes(i));
    const deltas = [0, 0, 0, 0];
    if (tenpai.length > 0 && tenpai.length < 4) {
      const perNoten = 3000 / noten.length;
      const perTenpai = 3000 / tenpai.length;
      for (const n of noten) deltas[n] -= perNoten;
      for (const t of tenpai) deltas[t] += perTenpai;
    }
    for (let i = 0; i < 4; i++) this.players[i].score += deltas[i];
    const dealerTenpai = tenpai.includes(this.dealer);
    const snapshotHands = this.players.map((p) => ({ hand: p.hand.slice(), melds: p.melds.map((m) => ({ type: m.type, tiles: m.tiles.slice(), open: m.open })) }));
    this.finalizeHand({ dealerKeeps: dealerTenpai });
    const result = Object.assign(this.handResult, {
      type: 'draw',
      tenpai,
      noten,
      deltas,
      roundLabel: label,
      handNo,
      honba: honbaUsed,
      dealerKeeps: dealerTenpai,
      doraIndicators: this.doraIndicators.slice(),
      hands: snapshotHands,
    });
    this.handResult = result;
    this.history.push({ t: 'draw', tenpai });
    return result;
  }

  /** Passe à la main suivante. Retourne false si la partie est terminée. */
  nextHand() {
    if (!this.handResult || !this.handResult.gameOver) {
      this.startHand();
      return true;
    }
    this.phase = 'gameover';
    return false;
  }

  /** Classement final (index triés par score décroissant). */
  ranking() {
    return this.players.map((p) => p.index).sort((a, b) => (this.players[b].score - this.players[a].score) || (a - b));
  }
}
