// Tutoriel Riichi interactif : 5 leçons avec Sakura (attentes, yaku, riichi, appels, points).
// Les réponses sont vérifiées par le moteur de règles (pas de texte figé).

import {
  getWaits, countsFromTiles, scoreHand, computePayments, formatScore,
} from './core/riichi-rules.js';
import { tileName } from './core/tiles.js';
import { drawTileFace, THEMES } from './render/render.js';

const $ = (id) => document.getElementById(id);

function tileCanvas(kind, theme, cls) {
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  const w = 40, h = 53;
  const c = document.createElement('canvas');
  c.width = Math.round(w * dpr);
  c.height = Math.round(h * dpr);
  c.style.width = w + 'px';
  c.style.height = h + 'px';
  c.className = 'tuto-tile' + (cls ? ' ' + cls : '');
  drawTileFace(c.getContext('2d'), kind, c.width, c.height, theme);
  return c;
}

function handElement(kinds, theme, highlightKinds) {
  const wrap = document.createElement('div');
  wrap.className = 'tuto-hand';
  const hl = (highlightKinds || []).slice();
  for (const k of kinds) {
    let cls = '';
    const idx = hl.indexOf(k);
    if (idx >= 0) { cls = 'win-tile'; hl.splice(idx, 1); }
    wrap.appendChild(tileCanvas(k, theme, cls));
  }
  return wrap;
}

function yakuNames(score) {
  return score ? score.yaku.map((y) => y.name) : [];
}

export class RiichiTutorialController {
  constructor(app) {
    this.app = app;
    this.step = 0;
    this.solved = false;
    this.destroyed = false;
    this.selected = new Set();
    this.lessons = this.buildLessons();

    this._onNext = () => this.next();
    this._onSkip = () => this.exit();
    this._onExit = () => this.exit();
  }

  get theme() {
    return THEMES[this.app.settings.theme] || THEMES.jade;
  }

  // ------------------------------------------------------------------ données des leçons
  buildLessons() {
    // Leçon 0 : attentes
    const tenpaiHand = [18, 19, 20, 21, 22, 23, 6, 7, 8, 10, 11, 13, 13];
    const waits = getWaits(countsFromTiles(tenpaiHand), []);
    const waitSet = new Set(waits);

    // Leçon 1 : yaku (pinfu tsumo)
    const winTiles = [18, 19, 20, 21, 22, 23, 6, 7, 8, 10, 11, 12, 13, 13];
    const winScore = scoreHand({
      counts: countsFromTiles(winTiles), winTile: 12, isTsumo: true,
      seatWind: 1, roundWind: 0, isDealer: false,
    });
    const winPay = computePayments(winScore, false, true, 0);

    // Leçon 2 : riichi
    const riichiTiles14 = [18, 19, 20, 21, 22, 23, 6, 7, 8, 10, 11, 13, 13, 15]; // + 7s
    const afterDiscard = riichiTiles14.filter((t, i) => !(t === 15 && i === riichiTiles14.length - 1));
    const riichiWaits = getWaits(countsFromTiles(afterDiscard), []);
    // Leçon 3 : appels (pon sur 5p = kind 4)
    const discardKind = 4;
    // Leçon 4 : points = même pinfu tsumo que leçon 1 (2 han 20 fu non-donneur)
    return [
      {
        id: 'waits',
        coach: 'Bienvenue dans le Riichi ! Ici, on ne garde que les tuiles 1 à 9 des trois familles, plus les vents et les dragons. Objectif : 4 combinaisons + 1 paire, et surtout au moins un yaku.',
        title: 'Leçon 1 · Les attentes',
        question: 'Voici une main de 13 tuiles : 123m 456m 789p 23s 55s. Clique sur toutes les tuiles qui la complètent, puis valide.',
        hand: tenpaiHand,
        type: 'multi',
        choices: [9, 12, 15, 13],
        correct: waitSet,
        validate(selected) {
          return selected.size === waitSet.size && [...selected].every((k) => waitSet.has(k));
        },
        feedbackGood: `Exact ! Les tuiles gagnantes sont ${waits.map((k) => tileName(k)).join(' et ')} : elles complètent la suite 2-3 de bambous.`,
        feedbackBad: 'Pas tout à fait : il y a exactement deux tuiles différentes qui complètent cette main. Vérifie la suite 2-3 de bambous.',
        extra: 'Une main en attente (tenpai) n’est pas encore gagnante : il faut tirer ou prendre une tuile qui la complète.',
      },
      {
        id: 'yaku',
        coach: 'Pour gagner, il faut un yaku : une figure reconnue. Sans yaku, même une main complète ne rapporte rien.',
        title: 'Leçon 2 · Les yaku',
        question: 'Cette main fermée gagne sur pioche (tsumo) avec le 4 de bambous. Quel yaku, parmi ces propositions, est présent ?',
        hand: winTiles,
        highlight: [12],
        type: 'single',
        choices: ['Pinfu', 'Yakuhai (dragon)', 'Toitoi', 'Chiitoitsu'],
        correct: 'Pinfu',
        validate(choice) {
          return yakuNames(winScore).includes(choice);
        },
        feedbackGood: `Oui ! ${formatScore(winScore)}. Tu gagnes donc aussi grâce à Menzen tsumo (main fermée + pioche).`,
        feedbackBad: 'Non : regarde la main. Elle est entièrement composée de suites, avec une paire de 5 de bambous non value et une attente à deux côtés : c’est Pinfu.',
        extra: `Détail : ${winScore.yaku.map((y) => y.name + ' ' + y.han + ' han').join(', ')} · ${winScore.fu} fu. En tsumo non-donneur : ${winPay.dealerPay} + 2 × ${winPay.otherPay} = ${winPay.total} points.`,
      },
      {
        id: 'riichi',
        coach: 'Le riichi est l’annonce phare du mahjong japonais : on parie 1000 points pour gagner plus.',
        title: 'Leçon 3 · Déclarer Riichi',
        question: 'Main fermée (aucun appel), vous venez de piocher le 7 de bambous. Pouvez-vous déclarer Riichi en le jetant ?',
        hand: riichiTiles14,
        highlight: [15],
        type: 'single',
        choices: ['Oui', 'Non'],
        correct: 'Oui',
        validate(choice) {
          // Vérifié par le moteur : après avoir jeté le 7s, la main est-elle en attente ?
          return (choice === 'Oui') === (riichiWaits.length > 0);
        },
        feedbackGood: `Oui ! Après avoir jeté le 7 de bambous, ta main reste en attente (${riichiWaits.map((k) => tileName(k)).join(', ')}) et tu es fermé : tu peux déclarer Riichi.`,
        feedbackBad: 'Mais si ! Tu es fermé, tu as au moins 1000 points, il reste assez de tuiles au mur, et après avoir jeté le 7 de bambous ta main attend 1s ou 4s.',
        extra: 'Le Riichi coûte 1000 points (bâton au centre), ajoute +1 han, donne droit à l’ura dora et à l’ippatsu si tu gagnes dans le tour qui suit. Ensuite tu dois jeter chaque tuile piochée.',
      },
      {
        id: 'calls',
        coach: 'Les appels accélèrent la main mais t’obligent à un yaku visible, car ta main devient ouverte.',
        title: 'Leçon 4 · Pon, Chi, Kan',
        question: 'Un adversaire jette le 5 de points. Pour faire un PON, quelles tuiles dois-tu avoir en main ?',
        hand: [4],
        highlight: [4],
        type: 'choiceTiles',
        choices: [[4, 4], [3, 5], [4, 5]],
        correct: [4, 4],
        validate(choice) {
          return choice[0] === choice[1];
        },
        feedbackGood: 'Exact : le Pon se fait avec deux tuiles identiques (un brelan) et peut être appelé sur n’importe quel adversaire.',
        feedbackBad: 'Non : le Pon demande deux tuiles identiques. Deux tuiles voisines forment un Chi.',
        extra: 'Chi = suite de trois tuiles, seulement sur le joueur juste avant toi. Pon = trois tuiles identiques, sur n’importe qui. Kan = quatre tuiles identiques (avec une pioche de remplacement).',
      },
      {
        id: 'score',
        coach: 'Le score dépend des han (valeur des yaku) et des fu (valeur des combinaisons). Plus tu as de han, plus tu grimpes vers les limites.',
        title: 'Leçon 5 · Compter les points',
        question: 'Cette main (2 han, 20 fu) est gagnée par tsumo alors que tu n’es pas donneur. Combien reçois-tu au total ?',
        hand: winTiles,
        highlight: [12],
        type: 'single',
        choices: [1000, 1500, 2000, 2700],
        correct: 1500,
        validate(choice) {
          return Number(choice) === winPay.total;
        },
        feedbackGood: `Oui ! Le donneur paie ${winPay.dealerPay}, les deux autres paient ${winPay.otherPay} chacun, soit ${winPay.total} points au total.`,
        feedbackBad: 'Non : en tsumo non-donneur, le donneur paie le double des autres joueurs.',
        extra: `Ici : ${winScore.han} han, ${winScore.fu} fu → base ${winScore.base}. Paiement : donneur ${winPay.dealerPay} + 2 × ${winPay.otherPay} = ${winPay.total}. À partir de 5 han (ou 4 han 40 fu / 3 han 70 fu), on atteint Mangan et ses limites.`,
      },
    ];
  }

  // ------------------------------------------------------------------ cycle de vie
  start() {
    $('btnRiichiTutoNext').addEventListener('click', this._onNext);
    $('btnRiichiTutoSkip').addEventListener('click', this._onSkip);
    $('btnRiichiTutoExit').addEventListener('click', this._onExit);
    this.render();
  }

  exit() {
    if (this.destroyed) return;
    this.app.goRiichiMenu();
  }

  next() {
    if (this.solved) {
      this.app.audio.playSfx('ui');
      if (this.step >= this.lessons.length - 1) {
        this.complete();
        return;
      }
      this.step++;
      this.render();
    }
  }

  complete() {
    this.app.progress.markRiichiTutorialDone();
    this.app.audio.playSfx('win');
    try {
      if ((!navigator.userActivation || navigator.userActivation.hasBeenActive) && navigator.vibrate) navigator.vibrate([20, 40, 20]);
    } catch (e) { /* ignore */ }
    this.app.showToast('🎓 Tutoriel Riichi terminé — médaille « Élève appliqué » !', 3600);
    this.app.goRiichiMenu();
  }

  setSolved(ok, feedbackHtml) {
    const fb = $('riichiTutoFeedback');
    if (fb) {
      if (feedbackHtml !== undefined) fb.innerHTML = feedbackHtml;
      fb.classList.remove('hidden', 'good', 'bad');
      fb.classList.add(ok ? 'good' : 'bad');
    }
    if (ok) {
      this.solved = true;
      const btn = $('btnRiichiTutoNext');
      btn.disabled = false;
      btn.textContent = this.step >= this.lessons.length - 1 ? '🎉 Terminer' : 'Suivant →';
    }
  }

  render() {
    const L = this.lessons[this.step];
    this.solved = false;
    this.selected = new Set();
    const theme = this.theme;
    $('riichiTutoStep').textContent = `Étape ${this.step + 1} sur ${this.lessons.length}`;
    $('riichiTutoCoach').textContent = L.coach;
    const dots = $('riichiTutoDots');
    dots.innerHTML = '';
    for (let i = 0; i < this.lessons.length; i++) {
      const d = document.createElement('span');
      d.className = 'dot' + (i === this.step ? ' active' : i < this.step ? ' done' : '');
      dots.appendChild(d);
    }
    const next = $('btnRiichiTutoNext');
    next.disabled = true;
    next.textContent = 'Suivant →';

    const content = $('riichiTutoContent');
    content.innerHTML = '';

    const title = document.createElement('h3');
    title.className = 'tuto-title';
    title.textContent = L.title;
    content.appendChild(title);

    // main / tuile de départ
    const handWrap = document.createElement('div');
    handWrap.className = 'tuto-hand-wrap';
    if (L.id === 'calls') {
      handWrap.innerHTML = '<p class="tuto-mini-label">Tuile jetée par l’adversaire</p>';
      const h = handElement(L.hand, theme, L.highlight);
      handWrap.appendChild(h);
    } else {
      handWrap.appendChild(handElement(L.hand, theme, L.highlight));
      if (L.id === 'riichi') {
        const lbl = document.createElement('p');
        lbl.className = 'tuto-mini-label';
        lbl.textContent = 'Tuile entourée = 7 de bambous, la tuile que tu viens de piocher';
        handWrap.appendChild(lbl);
      } else if (L.highlight && L.highlight.length) {
        const lbl = document.createElement('p');
        lbl.className = 'tuto-mini-label';
        lbl.textContent = 'Tuile entourée = tuile gagnante';
        handWrap.appendChild(lbl);
      }
    }
    content.appendChild(handWrap);

    const q = document.createElement('p');
    q.className = 'tuto-question';
    q.textContent = L.question;
    content.appendChild(q);

    const choices = document.createElement('div');
    choices.className = L.type === 'multi' ? 'tuto-choice-grid multi' : 'tuto-choice-grid';
    content.appendChild(choices);

    const fb = document.createElement('div');
    fb.id = 'riichiTutoFeedback';
    fb.className = 'tuto-feedback hidden';
    content.appendChild(fb);

    if (L.type === 'multi' || L.type === 'choiceTiles') {
      // boutons à sélection multiple / tuiles
      const buttons = [];
      L.choices.forEach((choice) => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'tuto-choice';
        if (L.type === 'choiceTiles') {
          const tilesEl = document.createElement('span');
          tilesEl.className = 'tuto-choice-tiles';
          for (const k of choice) tilesEl.appendChild(tileCanvas(k, theme));
          btn.appendChild(tilesEl);
          const small = document.createElement('small');
          small.textContent = choice.map((k) => tileName(k)).join(' + ');
          btn.appendChild(small);
        } else {
          btn.appendChild(tileCanvas(choice, theme));
          const small = document.createElement('small');
          small.textContent = tileName(choice);
          btn.appendChild(small);
        }
        buttons.push({ btn, choice });
        btn.addEventListener('click', () => {
          if (this.solved) return;
          this.app.audio.playSfx('ui');
          if (L.type === 'choiceTiles') {
            // sélection unique pour les tuiles
            buttons.forEach((b) => b.btn.classList.remove('selected'));
            btn.classList.add('selected');
            this.selected = choice;
            this.validateChoice(choice);
          } else {
            const key = choice;
            if (this.selected.has(key)) { this.selected.delete(key); btn.classList.remove('selected'); }
            else { this.selected.add(key); btn.classList.add('selected'); }
            if (this.selected.size > 0) this.validateMulti();
          }
        });
        choices.appendChild(btn);
      });
      if (L.type === 'multi') {
        const val = document.createElement('button');
        val.type = 'button';
        val.className = 'btn btn-primary tuto-validate';
        val.textContent = 'Valider';
        val.addEventListener('click', () => {
          if (this.solved) return;
          this.app.audio.playSfx('ui');
          this.validateMulti();
        });
        content.appendChild(val);
        this._multiButtons = buttons;
        this._multiValidateBtn = val;
      } else {
        this._multiButtons = null;
      }
    } else {
      // choix unique (texte ou nombre)
      for (const choice of L.choices) {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'tuto-choice tuto-choice-text';
        btn.textContent = String(choice);
        btn.addEventListener('click', () => {
          if (this.solved) return;
          this.app.audio.playSfx('ui');
          this.validateChoice(choice);
          if (!this.solved) {
            btn.classList.add('wrong');
          }
        });
        choices.appendChild(btn);
      }
    }
  }

  validateMulti() {
    const L = this.lessons[this.step];
    if (this.selected.size === 0) return;
    const ok = L.validate(this.selected);
    if (ok) {
      this.app.audio.playSfx('match');
      for (const { btn, choice } of this._multiButtons) {
        btn.disabled = true;
        btn.classList.remove('wrong');
        btn.classList.add(L.correct.has(choice) ? 'correct' : 'neutral');
      }
      const fb = $('riichiTutoFeedback');
      fb.innerHTML = `<b>✓ ${L.feedbackGood}</b><br><span>${L.extra}</span>`;
      this.setSolved(true);
    } else {
      this.app.audio.playSfx('error');
      for (const { btn, choice } of this._multiButtons) {
        if (this.selected.has(choice)) btn.classList.add('wrong');
      }
      const fb = $('riichiTutoFeedback');
      fb.innerHTML = `<b>✗ ${L.feedbackBad}</b>`;
      fb.classList.remove('hidden', 'good', 'bad');
      fb.classList.add('bad');
    }
  }

  validateChoice(choice) {
    const L = this.lessons[this.step];
    const ok = L.validate(choice);
    if (ok) {
      this.app.audio.playSfx('match');
      const fb = $('riichiTutoFeedback');
      fb.innerHTML = `<b>✓ ${L.feedbackGood}</b><br><span>${L.extra}</span>`;
      this.setSolved(true, fb.innerHTML);
      if (L.type === 'choiceTiles' && this._multiButtons) {
        for (const b of this._multiButtons) {
          b.btn.disabled = true;
          if (b.choice === L.correct || (b.choice[0] === b.choice[1])) b.btn.classList.add('correct');
        }
      } else if (L.type === 'single') {
        document.querySelectorAll('#riichiTutoContent .tuto-choice').forEach((b) => {
          b.disabled = true;
          if (String(b.textContent) === String(L.correct)) b.classList.add('correct');
        });
      }
    } else {
      this.app.audio.playSfx('error');
      const fb = $('riichiTutoFeedback');
      fb.innerHTML = `<b>✗ ${L.feedbackBad}</b>`;
      fb.classList.remove('hidden', 'good', 'bad');
      fb.classList.add('bad');
    }
  }

  destroy() {
    if (this.destroyed) return;
    this.destroyed = true;
    $('btnRiichiTutoNext').removeEventListener('click', this._onNext);
    $('btnRiichiTutoSkip').removeEventListener('click', this._onSkip);
    $('btnRiichiTutoExit').removeEventListener('click', this._onExit);
  }
}
