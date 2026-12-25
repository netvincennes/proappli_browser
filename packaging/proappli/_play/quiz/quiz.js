/* Quiz ProAppli — multijoueur & solo, identité Nostr et scores signés (PB Games SDK). */
(function () {
  'use strict';
  const $ = id => document.getElementById(id);
  const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

  const I18N = {
    fr: {
      myQuiz: 'Mon quiz (fichier .table.md)', badQuiz: 'Ce fichier ne contient pas de question à choix.', mineReady: 'Votre quiz est prêt : {n} question(s). Il reste sur votre appareil, sans classement.', mineSolo: 'Votre quiz se joue seulement en solo.', brand: 'Quiz', title: 'Quiz multijoueur', pack: 'Thème', subject: 'Matière', level: 'Niveau', all: 'Toutes', allLevels: 'Tous', pseudo: 'Pseudo', anon: 'Anonyme', pseudoHint: 'facultatif', nostrId: 'Votre identité Nostr',
      intro: 'Répondez en même temps que les autres, avec chrono et bonus de rapidité. Créez votre profil Nostr pour apparaître au classement.',
      solo: 'Partie solo', createRoom: 'Créer une room', joinRoom: 'Rejoindre',
      wallGlobal: 'Classement général', wallPack: 'Classement du pack',
      lobby: 'Salle d’attente', shareCode: 'Partagez ce code :', start: 'Démarrer', leave: 'Quitter',
      next: 'Suivant', endTitle: 'Partie terminée', replay: 'Rejouer',
      loading: 'Chargement des packs…', noPack: 'Aucun pack disponible.', chooseCode: 'Entrez un code de room (6 caractères).',
      waitingHost: 'En attente du démarrage par l’hôte…', roomCreated: 'Room créée. Les autres joueurs rejoignent avec le code.',
      host: 'hôte', you: 'vous', correct: 'Bonne réponse', wrong: 'Mauvaise réponse', noAnswer: 'Pas de réponse',
      points: 'points', answer: 'Réponse', question: 'Question', timeUp: 'Temps écoulé',
      emptyWall: 'Aucun score publié pour l’instant.', player: 'Joueur', guest: 'Anonyme',
      published: 'Score publié au classement.', notPublished: 'Score non publié (profil Nostr en lecture seule ou absent).',
      hostLeft: 'L’hôte a quitté la partie.', packTitle: 'Quiz', startHint: 'En attente de joueurs…',
      answerGiven: 'Réponse envoyée. En attente des autres…', joinHint: 'Partagez le code ci-dessus.'
    },
    en: {
      myQuiz: 'My quiz (.table.md file)', badQuiz: 'This file has no multiple-choice question.', mineReady: 'Your quiz is ready: {n} question(s). It stays on your device, with no leaderboard.', mineSolo: 'Your quiz can only be played solo.', brand: 'Quiz', title: 'Multiplayer quiz', pack: 'Topic', subject: 'Subject', level: 'Level', all: 'All', allLevels: 'All', pseudo: 'Nickname', anon: 'Anonymous', pseudoHint: 'optional', nostrId: 'Your Nostr identity',
      intro: 'Answer at the same time as everyone else, with a timer and speed bonus. Create your Nostr profile to appear on the leaderboard.',
      solo: 'Solo game', createRoom: 'Create a room', joinRoom: 'Join',
      wallGlobal: 'Global leaderboard', wallPack: 'Pack leaderboard',
      lobby: 'Lobby', shareCode: 'Share this code:', start: 'Start', leave: 'Leave',
      next: 'Next', endTitle: 'Game over', replay: 'Play again',
      loading: 'Loading packs…', noPack: 'No pack available.', chooseCode: 'Enter a room code (6 characters).',
      waitingHost: 'Waiting for the host to start…', roomCreated: 'Room created. Other players join with the code.',
      host: 'host', you: 'you', correct: 'Correct', wrong: 'Wrong answer', noAnswer: 'No answer',
      points: 'points', answer: 'Answer', question: 'Question', timeUp: 'Time is up',
      emptyWall: 'No score published yet.', player: 'Player', guest: 'Anonymous',
      published: 'Score published on the leaderboard.', notPublished: 'Score not published (read-only or missing Nostr profile).',
      hostLeft: 'The host left the game.', packTitle: 'Quiz', startHint: 'Waiting for players…',
      answerGiven: 'Answer sent. Waiting for the others…', joinHint: 'Share the code above.'
    }
  };
  let L = 'fr';
  const T = k => (I18N[L] && I18N[L][k]) || (I18N.fr[k] || k);

  const S = {
    packs: [], pack: null, mode: null, qs: [], qi: -1, phase: 'home',
    me: { pid: 'me', name: '', pubkey: '', picture: '' },
    players: [], hostPid: '', myPid: 'me', scores: {}, correct: {}, streak: {}, answers: {},
    cur: null, locked: false, selected: null, qStart: 0, dur: 15000, timer: null,
    lastMsg: null, ended: false, endQuery: ''
  };

  // ------------------------------------------------------------------ utils
  function shuffle(arr) {
    for (let i = arr.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [arr[i], arr[j]] = [arr[j], arr[i]];
    }
    return arr;
  }
  async function sha256Hex(text) {
    try {
      const buf = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
      return Array.from(new Uint8Array(buf)).map(b => b.toString(16).padStart(2, '0')).join('');
    } catch (e) { return ''; }
  }
  function toast(msg, ms) {
    const el = $('toast');
    el.textContent = msg;
    el.classList.remove('hidden');
    clearTimeout(toast._t);
    toast._t = setTimeout(() => el.classList.add('hidden'), ms || 2600);
  }
  function show(id) {
    ['home', 'lobby', 'game', 'end'].forEach(x => $(x).classList.toggle('hidden', x !== id));
    S.phase = id;
  }
  function canPublish() {
    const inPB = !!window.__pb_profile || !!(window.nostr && window.nostr._isPrivateBrowser);
    const prof = PBGames.profile();
    return inPB ? (!!prof.pubkey && window.__pb_nostr_can_sign !== false) : PBGames.hasSigner();
  }

  // ---------------------------------------------------------------- parsing
  function splitRow(line) {
    return line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map(c => c.trim());
  }
  function splitOptions(cell) {
    const out = [];
    let cur = '';
    for (let i = 0; i < cell.length; i++) {
      const ch = cell[i];
      if (ch === '\\' && cell[i + 1] === ',') { cur += ','; i++; continue; }
      if (ch === ',') { out.push(cur.trim()); cur = ''; }
      else cur += ch;
    }
    out.push(cur.trim());
    return out.filter(Boolean);
  }
  function parseTableMd(text) {
    const meta = {};
    let body = text;
    const m = text.match(/^---\s*\r?\n([\s\S]*?)\r?\n---\s*\r?\n/);
    if (m) {
      m[1].split(/\r?\n/).forEach(line => {
        const i = line.indexOf(':');
        if (i > 0) meta[line.slice(0, i).trim()] = line.slice(i + 1).trim();
      });
      body = text.slice(m[0].length);
    }
    const rows = body.split(/\r?\n/).filter(l => l.trim().startsWith('|'));
    if (rows.length < 3) return { meta, questions: [] };
    const header = splitRow(rows[0]);
    const questions = [];
    for (const line of rows.slice(2)) {
      const cells = splitRow(line);
      if (!cells.some(Boolean)) continue;
      const r = {};
      header.forEach((h, i) => { r[h] = cells[i] || ''; });
      if (!r.question || !r.options) continue;
      const q = {
        id: r.id || String(questions.length + 1),
        type: r.type || 'qcm_simple',
        q: r.question, options: splitOptions(r.options), answerText: r.correcte || '', explain: r.explication || '',
        q_en: r.question_en || r.question,
        options_en: r.options_en ? splitOptions(r.options_en) : null,
        answerText_en: r.correcte_en || r.correcte || '',
        explain_en: r.explication_en || r.explication || '',
        diff: parseInt(r.difficulte || meta.difficulte || '1', 10) || 1,
        cat: r.categorie || meta.categorie || '', img: r.image || ''
      };
      q.answer = q.options.indexOf(q.answerText);
      if (q.answer < 0) continue;
      if (q.options_en && q.answerText_en) q.answer_en = q.options_en.indexOf(q.answerText_en);
      if (!q.options_en || q.answer_en === undefined || q.answer_en < 0) {
        q.options_en = q.options; q.answer_en = q.answer;
      }
      questions.push(q);
    }
    return { meta, questions };
  }
  function locQuestion(q) {
    if (L === 'en') return { text: q.q_en || q.q, options: q.options_en || q.options, answer: q.answer_en, explain: q.explain_en || q.explain };
    return { text: q.q, options: q.options, answer: q.answer, explain: q.explain };
  }
  function curQuestion() {
    if (S.cur) return S.cur;
    return S.qs[S.qi] || null;
  }

  // ------------------------------------------------------------- chargement
  // Matières et niveaux connus (ordre d'affichage) ; une valeur inconnue s'affiche telle quelle.
  const MATIERES = {
    'premiers-secours': ['Premiers secours', 'First aid'], histoire: ['Histoire', 'History'],
    geographie: ['Géographie', 'Geography'], maths: ['Mathématiques', 'Maths'], sciences: ['Sciences', 'Science'],
    biologie: ['Biologie (SVT)', 'Biology'], physique: ['Physique', 'Physics'], chimie: ['Chimie', 'Chemistry'],
    logique: ['Logique', 'Logic'], 'culture-generale': ['Culture générale', 'General knowledge']
  };
  const NIVEAUX = {
    primaire: ['Primaire (CM1-CM2)', 'Primary (age 9-11)'], college: ['Collège (6e-3e)', 'Middle school (age 11-15)'],
    lycee: ['Lycée (2de-Tle)', 'High school (age 15-18)'], tous: ['Tout public', 'Everyone']
  };
  const nomDe = (table, k) => (table[k] ? table[k][L === 'en' ? 1 : 0] : k);
  // L'index décrit les packs ; un pack n'est téléchargé qu'au moment d'y jouer.
  async function loadPacks() {
    try {
      const idx = await (await fetch('packs/index.json', { cache: 'no-store' })).json();
      S.packs = (idx.packs || []).map(e => ({
        id: e.id, file: e.file, questions: null, hash: '',
        meta: { title: e.title || e.id, title_en: e.title_en || '', matiere: e.matiere || '', niveau: e.niveau || '' }
      }));
    } catch (e) {
      $('homeMsg').textContent = 'Erreur de chargement des packs.';
    }
    S.pack = S.packs[0] || null;
    renderFilters();
    renderPackSelect();
    refreshWalls();
  }
  async function ensurePack(p) {
    if (!p) return null;
    if (p.questions) return p;
    const text = await (await fetch('packs/' + p.file, { cache: 'no-store' })).text();
    const parsed = parseTableMd(text);
    p.meta = Object.assign({}, p.meta, parsed.meta);
    p.questions = parsed.questions;
    p.hash = await sha256Hex(text);
    return p;
  }
  // Quiz de l'utilisateur (Tabler, Private Browser) : lu ici, jamais envoyé ; solo et sans classement.
  async function openMine(file) {
    if (!file) return;
    const parsed = file.size < 2000000 ? parseTableMd((await file.text()).replace(/^\uFEFF/, '')) : { questions: [] };
    if (!parsed.questions.length) { $('homeMsg').textContent = T('badQuiz'); return; }
    $('subjectSel').value = ''; $('levelSel').value = '';
    S.packs = S.packs.filter(p => !p.mine);
    S.pack = { id: 'mon-quiz', mine: true, questions: parsed.questions, hash: '', meta: { title: '📄 ' + (parsed.meta.title || file.name) } };
    S.packs.unshift(S.pack);
    renderPackSelect();
    refreshWalls();
    $('homeMsg').textContent = T('mineReady').replace('{n}', parsed.questions.length);
    $('btnSolo').focus();
  }
  function filteredPacks() {
    const m = $('subjectSel').value, n = $('levelSel').value;
    return S.packs.filter(p => (!m || p.meta.matiere === m) && (!n || p.meta.niveau === n));
  }
  function renderFilters() {
    const keep = (sel, html) => { const v = sel.value; sel.innerHTML = html; sel.value = v; if (sel.value !== v) sel.value = ''; };
    const ordre = (table, vals) => Object.keys(table).filter(k => vals.has(k)).concat([...vals].filter(k => !table[k]));
    const m = new Set(S.packs.map(p => p.meta.matiere).filter(Boolean));
    const n = new Set(S.packs.map(p => p.meta.niveau).filter(Boolean));
    keep($('subjectSel'), '<option value="">' + esc(T('all')) + '</option>' +
      ordre(MATIERES, m).map(k => '<option value="' + esc(k) + '">' + esc(nomDe(MATIERES, k)) + '</option>').join(''));
    keep($('levelSel'), '<option value="">' + esc(T('allLevels')) + '</option>' +
      ordre(NIVEAUX, n).map(k => '<option value="' + esc(k) + '">' + esc(nomDe(NIVEAUX, k)) + '</option>').join(''));
  }
  function packTitle(pack) {
    if (!pack) return '';
    return (L === 'en' && pack.meta.title_en) || pack.meta.title || pack.id;
  }
  function renderPackSelect() {
    const sel = $('packSel');
    const list = filteredPacks();
    sel.innerHTML = list.map(p => '<option value="' + esc(p.id) + '">' + esc(packTitle(p)) + '</option>').join('');
    if (!S.pack || !list.includes(S.pack)) S.pack = list[0] || null;
    if (S.pack) sel.value = S.pack.id;
    $('lobbyMsg').textContent = '';
  }

  // ------------------------------------------------------------ classements
  function wallRows(rows) {
    if (!rows || !rows.length) return '<span class="muted">' + esc(T('emptyWall')) + '</span>';
    return rows.map((r, i) =>
      '<div class="wrow"><span class="wrank">' + (i + 1) + '</span>' +
      PBGames.avatarHtml(r.pubkey, { picture: r.picture || '', size: 26 }) +
      '<span class="wname"><b>' + esc(r.name || T('player')) + '</b><span class="wnpub">' + esc(PBGames.npubShort(r.npub)) + '</span></span>' +
      '<span class="wpts">' + esc(r.score) + '</span></div>').join('');
  }
  async function refreshWalls() {
    if (!window.PBGames) return;
    try {
      const g = await PBGames.Scores.top('quiz', { best: 5 });
      $('wallGlobal').innerHTML = wallRows(g);
    } catch (e) { $('wallGlobal').innerHTML = '<span class="muted">—</span>'; }
    try {
      const pk = S.pack && !S.pack.mine ? S.pack.id : '';
      const p = pk ? await PBGames.Scores.top('quiz', { best: 5, pack: pk }) : [];
      $('wallPack').innerHTML = wallRows(p);
    } catch (e) { $('wallPack').innerHTML = '<span class="muted">—</span>'; }
  }

  // -------------------------------------------------------------- interface
  function applyLang() {
    document.documentElement.lang = L;
    document.querySelectorAll('[data-i18n]').forEach(el => {
      const k = el.getAttribute('data-i18n');
      if (T(k)) el.textContent = T(k);
    });
    $('langFr').classList.toggle('on', L === 'fr');
    $('langEn').classList.toggle('on', L === 'en');
    renderIdentity();
    if (S.packs.length) { renderFilters(); renderPackSelect(); }
    if (S.phase === 'game' && S.cur) renderQuestionView();
    if (S.phase === 'lobby') renderLobbyPlayers();
  }
  // Identité : avec Nostr on garde pseudo, photo et avatar calculé depuis la clé publique ;
  // sans Nostr, le joueur est anonyme ou prend un pseudo tapé, avec un avatar neutre (son initiale),
  // pour qu'un pseudo tapé ne puisse pas passer pour une identité Nostr.
  const PSEUDO_KEY = 'quiz.pseudo';
  function hasNostr() { return /^[a-f0-9]{64}$/.test(S.me.pubkey || ''); }
  function typedPseudo() {
    try { return (localStorage.getItem(PSEUDO_KEY) || '').replace(/\s+/g, ' ').trim().slice(0, 24); } catch (e) { return ''; }
  }
  function myName() {
    if (hasNostr()) return S.me.name || (S.me.npub ? PBGames.npubShort(S.me.npub) : T('player'));
    return typedPseudo() || T('anon');
  }
  function plainAvatar(name, size) {
    const initial = (String(name || '').trim()[0] || '?').toUpperCase();
    return '<span class="pb-av anon" title="' + esc(T('anon')) + '" style="display:inline-flex;align-items:center;justify-content:center;flex:0 0 auto;width:' + size +
      'px;height:' + size + 'px;border-radius:' + Math.round(size / 3) + 'px;background:#334155;color:#cbd5e1;font-weight:800;font-size:' +
      Math.round(size * 0.5) + 'px;border:1px solid rgba(148,163,184,.35)">' + esc(initial) + '</span>';
  }
  function playerAvatar(p, size) {
    if (p && /^[a-f0-9]{64}$/.test(p.pubkey || '')) return PBGames.avatarHtml(p.pubkey, { picture: p.picture || '', size: size });
    return plainAvatar(p && p.name, size);
  }
  function renderIdentity() {
    const box = $('identity');
    if (!box) return;
    if (hasNostr()) {
      box.innerHTML = '<span class="muted">' + esc(T('nostrId')) + '</span> ' + playerAvatar(S.me, 26) + ' <b>' + esc(myName()) + '</b>';
      return;
    }
    const cur = typedPseudo();
    box.innerHTML = '<label for="pseudoIn">' + esc(T('pseudo')) + '</label> ' + plainAvatar(cur || T('anon'), 26) +
      ' <input id="pseudoIn" maxlength="24" autocomplete="nickname" placeholder="' + esc(T('anon') + ' (' + T('pseudoHint') + ')') + '" value="' + esc(cur) + '">';
    $('pseudoIn').addEventListener('change', e => {
      try { localStorage.setItem(PSEUDO_KEY, e.target.value.replace(/\s+/g, ' ').trim().slice(0, 24)); } catch (er) {}
      renderIdentity();
    });
  }
  function playerInfo(pid) {
    if (S.mode === 'solo' || pid === 'me') {
      return { pid: pid, name: myName(), pubkey: hasNostr() ? S.me.pubkey : '', picture: hasNostr() ? (S.me.picture || '') : '' };
    }
    const p = (NET.players || []).find(x => x.pid === pid) || {};
    return { pid: pid, name: p.name || T('guest'), pubkey: p.pubkey || '', picture: p.picture || '', host: !!p.host };
  }
  function scoreLineHtml() {
    const pids = S.players.map(p => p.pid);
    return pids.map(pid => {
      const p = playerInfo(pid);
      return '<span class="s">' + playerAvatar(p, 22) +
        '<b>' + esc(p.name) + '</b><span class="wpts">' + (S.scores[pid] || 0) + '</span></span>';
    }).join('');
  }

  // ------------------------------------------------------------------ solo
  async function startSolo() {
    if (!S.pack) { toast(T('noPack')); return; }
    try { await ensurePack(S.pack); } catch (e) { toast(T('noPack')); return; }
    if (!S.pack.questions || !S.pack.questions.length) { toast(T('noPack')); return; }
    S.mode = 'solo'; S.myPid = 'me';
    S.qs = shuffle(S.pack.questions.slice()).slice(0, Math.min(10, S.pack.questions.length));
    S.qi = -1; S.scores = { me: 0 }; S.correct = { me: 0 }; S.streak = { me: 0 };
    S.players = [{ pid: 'me' }];
    S.ended = false;
    show('game');
    nextQuestion();
  }

  // ------------------------------------------------------------ multijoueur
  const NET = PBGames.Net({ api: 'relay.php', pollMs: 110 });
  let netHandlerInstalled = false;
  function installNet() {
    if (netHandlerInstalled) return;
    netHandlerInstalled = true;
    NET.start(onNetMessage, (players, hostPid, myPid) => {
      if (!NET.connected) return;
      if (S.mode === 'host' || S.mode === 'guest') {
        S.players = players;
        S.hostPid = hostPid;
        if (S.mode === 'guest' && S.phase === 'game' && !players.some(p => p.host)) {
          toast(T('hostLeft'));
        }
        if (S.phase === 'lobby') renderLobbyPlayers();
        if (S.phase === 'game' && S.cur) { renderScoreline(); }
      }
    });
  }
  async function createRoom() {
    if (!S.pack) { toast(T('noPack')); return; }
    if (S.pack.mine) { toast(T('mineSolo')); return; }
    try {
      installNet();
      await NET.create(myName());
      S.mode = 'host'; S.myPid = NET.pid; S.room = NET.room; S.players = NET.players; S.hostPid = S.hostPid || NET.host;
      $('roomCode').textContent = S.room;
      $('lobbyMsg').textContent = T('roomCreated');
      show('lobby');
      renderLobbyPlayers();
    } catch (e) {
      $('homeMsg').textContent = 'Impossible de créer la room.';
    }
  }
  async function joinRoom() {
    const code = ($('joinCode').value || '').trim().toUpperCase();
    if (!/^[A-Z0-9]{6}$/.test(code)) { $('homeMsg').textContent = T('chooseCode'); return; }
    try {
      installNet();
      await NET.join(code, myName());
      S.mode = 'guest'; S.myPid = NET.pid; S.room = NET.room; S.players = NET.players;
      $('roomCode').textContent = S.room;
      $('lobbyMsg').textContent = T('waitingHost');
      show('lobby');
      renderLobbyPlayers();
    } catch (e) {
      $('homeMsg').textContent = (e && e.code === 'not_found') ? 'Room introuvable.' : 'Connexion impossible.';
    }
  }
  async function leaveRoom() {
    try { await NET.leave(); } catch (e) {}
    resetLocal();
    show('home');
  }
  function resetLocal() {
    stopTimer();
    S.mode = null; S.qs = []; S.qi = -1; S.cur = null; S.answers = {}; S.scores = {}; S.correct = {}; S.streak = {};
    S.ended = false; S.locked = false; S.selected = null;
  }
  function renderLobbyPlayers() {
    if (!NET.connected) return;
    $('lobbyPlayers').innerHTML = (NET.players || []).map(p =>
      '<span class="chip' + (p.pid === NET.pid ? ' me' : '') + '">' +
      playerAvatar(p, 22) +
      '<b>' + (p.host ? '👑 ' : '') + esc(p.name || T('guest')) + (p.pid === NET.pid ? ' (' + T('you') + ')' : '') + '</b></span>').join('');
    $('btnStart').style.display = S.mode === 'host' ? '' : 'none';
  }
  async function hostStart() {
    if (S.mode !== 'host' || !S.pack) return;
    try { await ensurePack(S.pack); } catch (e) { toast(T('noPack')); return; }
    if (!S.pack.questions || !S.pack.questions.length) { toast(T('noPack')); return; }
    S.qs = shuffle(S.pack.questions.slice()).slice(0, Math.min(10, S.pack.questions.length));
    S.qi = -1; S.answers = {};
    const ids = (NET.players || []).map(p => p.pid);
    S.players = (NET.players || []).slice();
    ids.forEach(pid => { S.scores[pid] = 0; S.correct[pid] = 0; S.streak[pid] = 0; });
    S.myPid = NET.pid;
    S.ended = false;
    NET.post({ t: 'start', pack: S.pack.id, n: S.qs.length, title: S.pack.meta.title, title_en: S.pack.meta.title_en || '' }).catch(() => {});
    show('game');
    nextQuestion();
  }

  // ------------------------------------------------------------ manches
  function nextQuestion() {
    if (S.mode !== 'solo' && S.mode !== 'host') return;
    S.qi++;
    if (S.qi >= S.qs.length) { endGame(); return; }
    const q = S.qs[S.qi];
    S.cur = q;
    S.answers = {};
    S.locked = false; S.selected = null;
    S.dur = 15000;
    S.qStart = Date.now();
    if (S.mode === 'host') {
      NET.post({
        t: 'q', i: S.qi, n: S.qs.length, id: q.id,
        q: q.q, q_en: q.q_en, opts: q.options, opts_en: q.options_en,
        diff: q.diff, cat: q.cat, img: q.img || '', dur: S.dur, pack: S.pack.id
      }).catch(() => {});
    }
    $('reveal').classList.add('hidden');
    renderQuestionView();
    startTimer();
  }
  function renderQuestionView() {
    const q = curQuestion();
    if (!q) return;
    const lq = locQuestion(q);
    $('qProgress').textContent = T('question') + ' ' + (S.qi + 1) + '/' + S.qs.length;
    $('qText').textContent = lq.text;
    $('qChoices').innerHTML = lq.options.map((opt, i) =>
      '<button class="choice c' + i + '" data-i="' + i + '"><span class="letter">' + 'ABCDEF'[i] + '</span><span>' + esc(opt) + '</span></button>').join('');
    $('qChoices').querySelectorAll('button').forEach(b => b.addEventListener('click', () => choose(parseInt(b.getAttribute('data-i'), 10))));
    if (S.locked) $('qChoices').querySelectorAll('button').forEach(b => b.disabled = true);
    renderScoreline();
  }
  function renderScoreline() {
    $('scoreline').innerHTML = scoreLineHtml();
  }
  function startTimer() {
    stopTimer();
    const bar = $('chronoBar');
    const tick = () => {
      const left = Math.max(0, S.dur - (Date.now() - S.qStart));
      bar.style.width = Math.round(100 * left / S.dur) + '%';
      $('qTime').textContent = Math.ceil(left / 1000) + 's';
      if (left <= 0) {
        stopTimer();
        if (S.mode === 'solo') { if (!S.locked) { S.locked = true; revealSolo(false); } }
        else if (S.mode === 'host') { finishQuestion(); }
        else { lockChoices(); }
      }
    };
    tick();
    S.timer = setInterval(tick, 100);
  }
  function stopTimer() { if (S.timer) clearInterval(S.timer); S.timer = null; }
  function lockChoices() {
    $('qChoices').querySelectorAll('button').forEach(b => b.disabled = true);
  }

  function choose(i) {
    if (S.locked || S.phase !== 'game') return;
    if (S.mode === 'guest') {
      S.locked = true; S.selected = i;
      const ms = Date.now() - S.qStart;
      $('qChoices').querySelectorAll('button').forEach((b, k) => { b.classList.toggle('sel', k === i); b.disabled = true; });
      NET.post({ t: 'a', i: S.qi, c: i, ms: Math.max(0, Math.min(S.dur, ms)) }).catch(() => {});
      $('reveal').classList.remove('hidden');
      $('revealTitle').textContent = T('answerGiven');
      $('revealExplain').textContent = '';
      $('btnNext').classList.add('hidden');
      return;
    }
    // solo ou hôte
    S.locked = true; S.selected = i;
    const ms = Math.max(0, Math.min(S.dur, Date.now() - S.qStart));
    $('qChoices').querySelectorAll('button').forEach((b, k) => { b.classList.toggle('sel', k === i); b.disabled = true; });
    if (S.mode === 'solo') {
      computeSoloAnswer(i, ms);
      return;
    }
    // hôte : enregistre sa réponse puis attend les autres / le chrono
    S.answers[S.myPid] = { c: i, ms: ms };
    const ids = S.players.map(p => p.pid);
    if (ids.every(pid => S.answers[pid])) setTimeout(() => finishQuestion(), 350);
  }

  function scoreFor(q, ms, pid) {
    const base = 100 * (q.diff || 1);
    const speed = Math.round(50 * Math.max(0, Math.min(1, 1 - ms / S.dur)));
    S.streak[pid] = (S.streak[pid] || 0) + 1;
    const series = S.streak[pid] >= 2 ? Math.min(50, 10 * (S.streak[pid] - 1)) : 0;
    return base + speed + series;
  }

  function computeSoloAnswer(choice, ms) {
    const q = S.qs[S.qi];
    const ok = choice === q.answer;
    let gain = 0;
    if (ok) { gain = scoreFor(q, ms, 'me'); S.correct.me = (S.correct.me || 0) + 1; }
    else { S.streak.me = 0; }
    S.scores.me = (S.scores.me || 0) + gain;
    revealView({ ans: q.answer, explain: q.explain, explain_en: q.explain_en || '', gains: { me: gain } });
  }

  function finishQuestion() {
    if (S.mode !== 'host' || S.phase !== 'game' || S.ended) return;
    if (S.revealing) return;
    S.revealing = true;
    stopTimer();
    const q = S.qs[S.qi];
    const gains = {};
    for (const p of S.players) {
      const pid = p.pid;
      const a = S.answers[pid];
      let g = 0;
      if (a && a.c === q.answer) { g = scoreFor(q, a.ms || 0, pid); S.correct[pid] = (S.correct[pid] || 0) + 1; }
      else { S.streak[pid] = 0; }
      gains[pid] = g;
      S.scores[pid] = (S.scores[pid] || 0) + g;
    }
    NET.post({ t: 'r', i: S.qi, ans: q.answer, explain: q.explain, explain_en: q.explain_en || '', gains: gains, scores: S.scores, correct: S.correct }).catch(() => {});
    revealView({ ans: q.answer, explain: q.explain, explain_en: q.explain_en || '', gains: gains, host: true });
  }

  function revealView(data) {
    S.locked = true;
    lockChoices();
    $('reveal').classList.remove('hidden');
    const q = curQuestion();
    const lq = q ? locQuestion(q) : null;
    const myPid = S.myPid;
    // Solo et invité retiennent leur choix localement ; l'hôte le range avec les réponses reçues.
    const myChoice = (S.mode === 'solo' || S.mode === 'guest') ? S.selected : ((S.answers[myPid] || {}).c);
    const gain = (data.gains && data.gains[myPid]) || 0;
    const correctIs = data.ans;
    $('qChoices').querySelectorAll('button').forEach((b, k) => {
      b.disabled = true;
      if (k === correctIs) b.classList.add('correct');
      if (myChoice !== undefined && myChoice !== null && k === myChoice && k !== correctIs) b.classList.add('wrong');
    });
    let title = T('wrong');
    if (myChoice === undefined || myChoice === null) title = T('noAnswer');
    if (gain > 0) title = '✅ ' + T('correct') + ' +' + gain + ' ' + T('points');
    else if (myChoice === correctIs) title = '✅ ' + T('correct');
    $('revealTitle').textContent = title;
    $('revealExplain').textContent = (L === 'en' ? (data.explain_en || data.explain) : data.explain) || '';
    const canNext = (S.mode === 'solo' || S.mode === 'host');
    $('btnNext').classList.toggle('hidden', !canNext);
    renderScoreline();
  }

  // ------------------------------------------------------------ fin de partie
  async function endGame() {
    if (S.ended) return;
    S.ended = true;
    stopTimer();
    if (S.mode === 'host') {
      NET.post({ t: 'end', scores: S.scores, correct: S.correct }).catch(() => {});
    }
    showEnd();
  }
  async function showEnd() {
    const pids = Object.keys(S.scores && Object.keys(S.scores).length ? S.scores : { me: 0 });
    const list = (S.players.length ? S.players.map(p => p.pid) : pids);
    const rows = list.map(pid => ({ pid: pid, score: S.scores[pid] || 0, correct: S.correct[pid] || 0, info: playerInfo(pid) }))
      .sort((a, b) => b.score - a.score);
    $('podium').innerHTML = rows.map((r, i) =>
      '<div class="prow' + (i === 0 ? ' first' : '') + '"><span class="rank">' + (i === 0 ? '🏆' : (i + 1)) + '</span>' +
      playerAvatar(r.info, 34) +
      '<span class="wname"><b>' + esc(r.info.name) + (r.pid === S.myPid ? ' (' + T('you') + ')' : '') + '</b>' +
      '<span class="wnpub">' + (r.info.pubkey ? esc(PBGames.npubShort(PBGames.npubEncode(r.info.pubkey))) : '') + '</span></span>' +
      '<span class="wpts">' + r.score + '</span></div>').join('');
    show('end');
    try { if (window.PBGames && PBGames.supportNudge) PBGames.supportNudge(); } catch (e) {}
    const myScore = S.scores[S.myPid] || 0;
    const myCorrect = S.correct[S.myPid] || 0;
    $('endMsg').textContent = '';
    if (myScore <= 0 || (S.pack && S.pack.mine)) return;
    if (!canPublish()) { $('endMsg').textContent = T('notPublished'); return; }
    try {
      const r = await PBGames.Scores.submit('quiz', myScore, {
        mode: S.mode === 'solo' ? 'solo' : 'multi', pack: S.pack ? S.pack.id : '',
        correct: myCorrect, total: S.qs.length || (S.cur ? 0 : 0)
      });
      $('endMsg').textContent = (r && r.ok) ? T('published') : T('notPublished');
      refreshWalls();
    } catch (e) {
      $('endMsg').textContent = T('notPublished');
    }
  }

  // ------------------------------------------------------------ messages
  function onNetMessage(msg, env) {
    if (!msg || typeof msg !== 'object') return;
    const from = (env && env.pid) || '';
    if (msg.t === 'a' && S.mode === 'host' && S.phase === 'game' && !S.revealing) {
      if (msg.i !== S.qi) return;
      if (!S.players.some(p => p.pid === from)) return;
      if (S.answers[from]) return;
      const c = Number(msg.c);
      if (!(c >= 0)) return;
      S.answers[from] = { c: c, ms: Math.max(0, Math.min(S.dur, Number(msg.ms) || 0)) };
      const ids = S.players.map(p => p.pid);
      if (ids.every(pid => S.answers[pid])) setTimeout(() => finishQuestion(), 350);
      return;
    }
    if (S.mode !== 'guest') return;
    if (msg.t === 'start') {
      resetLocalForGuest();
      S.mode = 'guest';
      S.qs = new Array(msg.n || 10);
      S.pack = S.packs.find(p => p.id === msg.pack) || S.pack;
      S.qi = -1;
      S.players = (NET.players || []).slice();
      Object.keys(S.scores).forEach(k => delete S.scores[k]);
      (NET.players || []).forEach(p => { S.scores[p.pid] = 0; S.correct[p.pid] = 0; S.streak[p.pid] = 0; });
      S.myPid = NET.pid;
      S.ended = false; S.revealing = false;
      show('game');
      return;
    }
    if (msg.t === 'q') {
      S.qi = msg.i;
      S.qs[msg.i] = {
        id: msg.id, q: msg.q, q_en: msg.q_en || msg.q,
        options: msg.opts, options_en: msg.opts_en || msg.opts,
        answer: -1, answer_en: -1, explain: '', explain_en: '',
        diff: msg.diff || 1, cat: msg.cat || ''
      };
      S.cur = S.qs[msg.i];
      S.qi = msg.i;
      S.locked = false; S.selected = null;
      S.dur = msg.dur || 15000;
      S.qStart = Date.now();
      S.players = (NET.players || []).slice();
      S.myPid = NET.pid;
      // le total réel est mémorisé pour l'affichage
      S.qsLen = msg.n || S.qs.length;
      $('reveal').classList.add('hidden');
      $('revealTitle').textContent = '';
      // affichage adapté (les options arrivent dans l'ordre FR/EN du pack)
      S.cur = {
        id: msg.id, q: msg.q, q_en: msg.q_en || msg.q,
        options: msg.opts, options_en: msg.opts_en || msg.opts,
        answer: -1, answer_en: -1, explain: '', explain_en: '',
        diff: msg.diff || 1, cat: msg.cat || ''
      };
      const optEn = L === 'en' ? (msg.opts_en || msg.opts) : msg.opts;
      // S.cur.options / options_en conservés ; locQuestion choisit selon L
      $('qText').textContent = L === 'en' ? (msg.q_en || msg.q) : msg.q;
      $('qProgress').textContent = T('question') + ' ' + (msg.i + 1) + '/' + (msg.n || '');
      $('qChoices').innerHTML = optEn.map((opt, i) =>
        '<button class="choice c' + i + '" data-i="' + i + '"><span class="letter">' + 'ABCDEF'[i] + '</span><span>' + esc(opt) + '</span></button>').join('');
      $('qChoices').querySelectorAll('button').forEach(b => b.addEventListener('click', () => choose(parseInt(b.getAttribute('data-i'), 10))));
      renderScoreline();
      startTimer();
      return;
    }
    if (msg.t === 'r') {
      S.revealing = true;
      if (msg.scores) S.scores = msg.scores;
      if (msg.correct) S.correct = msg.correct;
      revealView({ ans: msg.ans, explain: msg.explain, explain_en: msg.explain_en || '', gains: msg.gains || {} });
      return;
    }
    if (msg.t === 'end') {
      if (msg.scores) S.scores = msg.scores;
      if (msg.correct) S.correct = msg.correct;
      S.ended = true;
      stopTimer();
      showEnd();
      return;
    }
  }
  function resetLocalForGuest() {
    stopTimer();
    S.revealing = false;
  }

  // ------------------------------------------------------------ init
  function init() {
    try {
      const prof = PBGames.profile();
      S.me = { pid: 'me', name: prof.name || '', pubkey: prof.pubkey || '', picture: prof.picture || '', npub: prof.npub || '' };
    } catch (e) {}
    const nav = (navigator.language || 'fr').toLowerCase();
    L = nav.startsWith('fr') ? 'fr' : 'en';
    document.querySelectorAll('[data-i18n]').forEach(el => {
      const k = el.getAttribute('data-i18n');
      if (T(k)) el.textContent = T(k);
    });
    $('langFr').classList.toggle('on', L === 'fr');
    $('langEn').classList.toggle('on', L === 'en');
    $('homeMsg').textContent = T('loading');
    loadPacks().then(() => { $('homeMsg').textContent = ''; applyLang(); });
    $('langFr').addEventListener('click', () => { L = 'fr'; applyLang(); refreshWalls(); });
    $('langEn').addEventListener('click', () => { L = 'en'; applyLang(); refreshWalls(); });
    ['subjectSel', 'levelSel'].forEach(id => $(id).addEventListener('change', () => { renderPackSelect(); refreshWalls(); }));
    $('packSel').addEventListener('change', () => {
      S.pack = S.packs.find(p => p.id === $('packSel').value) || null;
      refreshWalls();
    });
    $('myFile').addEventListener('change', e => openMine(e.target.files[0]));
    $('btnSolo').addEventListener('click', startSolo);
    $('btnCreateRoom').addEventListener('click', createRoom);
    $('btnJoinRoom').addEventListener('click', joinRoom);
    $('joinCode').addEventListener('keydown', e => { if (e.key === 'Enter') joinRoom(); });
    $('btnStart').addEventListener('click', hostStart);
    $('btnLeave').addEventListener('click', leaveRoom);
    $('btnNext').addEventListener('click', () => {
      if (S.mode === 'solo') { S.revealing = false; nextQuestion(); }
      else if (S.mode === 'host') { S.revealing = false; nextQuestion(); }
    });
    $('btnReplay').addEventListener('click', async () => {
      try { await NET.leave(); } catch (e) {}
      resetLocal();
      S.revealing = false;
      show('home');
      refreshWalls();
    });
    window.addEventListener('pagehide', () => {
      if (NET.connected) {
        try { navigator.sendBeacon('relay.php', new URLSearchParams({ action: 'leave', code: NET.room, pid: NET.pid })); } catch (e) {}
      }
    });
    // accroche de diagnostic / tests
    window.__quiz = {
      get phase() { return S.phase; }, get pack() { return S.pack; }, get packs() { return S.packs; },
      get scores() { return S.scores; }, get qi() { return S.qi; }, get cur() { return S.cur; },
      get players() { return S.players; }, get mode() { return S.mode; }, get locked() { return S.locked; },
      parseTableMd, startSolo, choose, createRoom, joinRoom, hostStart, nextQuestion, finishQuestion,
      setLang(l) { L = l; applyLang(); }
    };
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
