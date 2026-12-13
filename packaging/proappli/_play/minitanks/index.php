<?php
declare(strict_types=1);
header('Content-Type: text/html; charset=utf-8');
?>
<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Mini Tanks — multijoueur (Private Browser)</title>
<style>
:root{--bg:#0f172a;--card:#1e293b;--border:#334155;--text:#e2e8f0;--muted:#94a3b8;--accent:#38bdf8;--ok:#4ade80;--err:#f87171;--warn:#fbbf24}
*{box-sizing:border-box}
body{margin:0;font-family:system-ui,-apple-system,Segoe UI,sans-serif;background:var(--bg);color:var(--text)}
.wrap{max-width:880px;margin:0 auto;padding:20px}
h1{font-size:24px;margin:0 0 4px}
h2{font-size:15px;margin:0 0 10px;color:var(--muted);font-weight:600;text-transform:uppercase;letter-spacing:.04em}
p{line-height:1.5}
.muted{color:var(--muted);font-size:13px}
.card{background:var(--card);border:1px solid var(--border);border-radius:16px;padding:16px;margin:12px 0}
.row{display:flex;gap:10px;flex-wrap:wrap;align-items:center}
input{flex:1;min-width:150px;padding:10px 12px;border-radius:10px;border:1px solid var(--border);background:#0b1220;color:var(--text);font-size:15px}
button{padding:10px 14px;border-radius:10px;border:1px solid var(--border);background:#0b1220;color:var(--text);font-weight:700;cursor:pointer}
button.primary{background:var(--accent);border-color:var(--accent);color:#062033}
a.btn{display:inline-block;text-decoration:none;padding:10px 14px;border-radius:10px;border:1px solid var(--border);background:#0b1220;color:var(--text);font-weight:700}
a.btn.primary{background:var(--accent);border-color:var(--accent);color:#062033}
button.small{padding:5px 10px;font-size:12px}
button:disabled{opacity:.45;cursor:not-allowed}
.code{font-family:ui-monospace,monospace;font-size:26px;letter-spacing:4px;font-weight:800;color:var(--accent)}
.status{padding:9px 12px;border-radius:10px;background:#0b1220;border:1px solid var(--border);margin:8px 0;font-size:14px}
.status.ok{border-color:var(--ok);color:var(--ok)}
.status.err{border-color:var(--err);color:var(--err)}
#log{white-space:pre-wrap;font-family:ui-monospace,monospace;font-size:12px;background:#0b1220;border:1px solid var(--border);border-radius:10px;padding:9px;max-height:110px;overflow:auto}
.chat{display:flex;gap:8px;margin-top:8px}
.hidden{display:none}
#arena{display:block;width:100%;max-width:800px;margin:0 auto;background:#0b1220;border:1px solid var(--border);border-radius:12px}
.hud{display:flex;justify-content:space-between;gap:10px;margin-top:8px;font-size:13px;color:var(--muted)}
.badge{display:inline-flex;align-items:center;gap:6px;padding:5px 10px;border-radius:999px;background:#0b1220;border:1px solid var(--border);font-size:12px}
.badge .dot{width:8px;height:8px;border-radius:50%;background:var(--muted)}
.badge.ok .dot{background:var(--ok)}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{text-align:left;padding:7px 8px;border-bottom:1px solid #24344d}
th{color:var(--muted);font-weight:600}
td.num{text-align:right;font-variant-numeric:tabular-nums}
#winner{text-align:center;font-size:17px;font-weight:800;padding:10px;color:var(--warn)}
#players{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}
.chip{display:inline-flex;align-items:center;gap:6px;padding:4px 9px;border-radius:999px;background:#0b1220;border:1px solid var(--border);font-size:12px}
.chip .dot{width:8px;height:8px;border-radius:50%}
.chip.me{border-color:var(--accent)}
#scoreList{display:flex;flex-wrap:wrap;gap:8px;margin-top:8px;font-size:13px}
#scoreList .s{display:flex;gap:6px;align-items:center;background:#0b1220;border:1px solid var(--border);border-radius:999px;padding:3px 10px}
#scoreList .s b{font-variant-numeric:tabular-nums}
</style>
</head>
<body>
<div class="wrap">
<h1>💥 Mini Tanks — multijoueur</h1>
<p class="muted">Jusqu’à 6 joueurs par room, sans mot de passe. Rooms ouvertes listées ci-dessous. Identité Nostr pour le classement, mode invité possible.</p>

<div class="card">
  <div class="row" style="justify-content:space-between">
    <span class="badge" id="idBadge"><span class="dot"></span><span id="idLabel">Invité</span></span>
    <span class="muted">relais PHP · 6 joueurs max</span>
  </div>
  <div class="row" style="margin-top:12px">
    <a class="btn primary" href="campaign.html">🎮 Campagne solo</a>
    <button class="primary" id="btnCreate">Créer une room</button>
    <input id="joinCode" maxlength="6" placeholder="Code de la room" style="text-transform:uppercase">
    <button id="btnJoin">Rejoindre</button>
    <button id="btnLeave" class="hidden">Quitter</button>
  </div>
  <div id="roomBox" class="hidden" style="margin-top:12px">
    <div class="muted">Room <span id="roomCount"></span></div>
    <div class="code" id="roomCode">------</div>
    <div id="players"></div>
  </div>
</div>

<div class="card" id="roomsCard">
  <h2>Rooms ouvertes</h2>
  <table>
    <thead><tr><th>Room</th><th>Joueurs</th><th>Qui</th><th></th></tr></thead>
    <tbody id="roomsBody"><tr><td colspan="4" class="muted">Recherche…</td></tr></tbody>
  </table>
</div>

<div class="card">
  <div id="status" class="status">Déconnecté.</div>
  <div id="winner" class="hidden"></div>
  <div id="log"></div>
  <div class="chat hidden" id="chatBox">
    <input id="chatInput" placeholder="Message…" maxlength="200">
    <button id="btnSend">Envoyer</button>
  </div>
</div>

<div class="card hidden" id="gameCard">
  <canvas id="arena" width="800" height="480"></canvas>
  <div id="scoreList"></div>
  <div class="hud">
    <span id="hud">Flèches / WASD : déplacer · Espace : tirer</span>
    <span id="hudRole"></span>
  </div>
</div>

<div class="card">
  <h2>Classement Mini Tanks</h2>
  <table><thead><tr><th>#</th><th>Joueur</th><th class="num">Meilleur score</th></tr></thead>
  <tbody id="lbBody"><tr><td colspan="3" class="muted">Chargement…</td></tr></tbody></table>
  <p class="muted" style="margin:10px 0 0">Scores signés par l’identité Nostr (kind 30078) et vérifiés dans le navigateur. Aucun compte, aucune télémétrie.</p>
</div>

<p class="muted">Premier à 5 éliminations. L’hôte (premier joueur) arbitre la partie et peut relancer avec <b>R</b>. Si l’hôte quitte, la partie s’arrête.</p>
</div>

<script src="../sdk/pbgames.js?v=1.1.0"></script>
<script>
(function () {
  'use strict';
  const GAME = 'minitanks';
  const WIN_SCORE = 5;
  const PALETTE = ['#38bdf8', '#fb923c', '#a78bfa', '#4ade80', '#f472b6', '#fbbf24'];
  const $ = id => document.getElementById(id);
  const log = m => { const el = $('log'); el.textContent += (el.textContent ? '\n' : '') + m; el.scrollTop = el.scrollHeight; };
  const setStatus = (m, cls = '') => { const el = $('status'); el.textContent = m; el.className = 'status ' + cls; };
  const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

  const NET = PBGames.Net({ api: 'relay.php', pollMs: 110 });
  let me = { pubkey: '', npub: '', name: '', signer: false };
  let myName = 'Joueur';
  let peerNames = {};      // pid -> nom vérifié (après challenge Nostr)
  let pendingAuth = {};    // pid -> nonce
  let winnerAnnounced = false;
  let lastHost = '';

  // ------------------------------------------------------------- identité
  PBGames.who().then(id => {
    me = id;
    const badge = $('idBadge'), label = $('idLabel');
    if (id.pubkey) {
      myName = id.name || PBGames.npubShort(id.npub);
      label.textContent = myName;
      badge.classList.add('ok');
      badge.title = id.npub + (id.signer ? ' (signature disponible)' : ' (lecture seule)');
    } else {
      label.textContent = 'Invité (sans Nostr)';
      myName = 'Invité';
    }
  }).catch(() => {});

  function nameOf(pid) {
    if (peerNames[pid]) return peerNames[pid];
    const p = NET.players.find(x => x.pid === pid);
    if (p && p.name) return p.name;
    return 'Joueur';
  }
  function isMe(pid) { return pid === NET.pid; }

  // ------------------------------------------------------------- classement
  async function refreshLeaderboard() {
    const body = $('lbBody');
    try {
      const top = await PBGames.Scores.top(GAME, { best: 10 });
      if (!top.length) { body.innerHTML = '<tr><td colspan="3" class="muted">Aucun score signé pour le moment.</td></tr>'; return; }
      body.innerHTML = top.map((r, i) => '<tr><td>' + (i + 1) + '</td><td>' +
        esc(r.name || PBGames.npubShort(r.npub)) + '</td><td class="num">' + r.score + '</td></tr>').join('');
    } catch (e) {
      body.innerHTML = '<tr><td colspan="3" class="muted">Classement indisponible.</td></tr>';
    }
  }
  refreshLeaderboard();
  setInterval(refreshLeaderboard, 30000);

  // ---------------------------------------------------------- liste des rooms
  async function refreshRooms() {
    const body = $('roomsBody');
    try {
      const rooms = await NET.list();
      if (!rooms.length) {
        body.innerHTML = '<tr><td colspan="4" class="muted">Aucune room ouverte. Créez la vôtre.</td></tr>';
        return;
      }
      body.innerHTML = rooms.map(r => {
        const full = r.players >= r.max;
        return '<tr><td class="code" style="font-size:16px;letter-spacing:2px">' + esc(r.code) + '</td>' +
          '<td>' + r.players + '/' + r.max + '</td>' +
          '<td class="muted">' + esc((r.names || []).join(', ') || '—') + '</td>' +
          '<td style="text-align:right">' +
          (full && !NET.connected
            ? '<span class="muted">complète</span>'
            : '<button class="small" data-code="' + esc(r.code) + '">Rejoindre</button>') +
          '</td></tr>';
      }).join('');
      body.querySelectorAll('button[data-code]').forEach(b => {
        b.addEventListener('click', () => joinRoom(b.getAttribute('data-code')));
      });
    } catch (e) {
      body.innerHTML = '<tr><td colspan="4" class="muted">Liste indisponible.</td></tr>';
    }
  }
  refreshRooms();
  setInterval(() => { if (!NET.connected) refreshRooms(); }, 4000);

  // ------------------------------------------------------------- état du jeu
  const canvas = $('arena'), ctx = canvas.getContext('2d');
  let game = null;                       // { players: { pid: {...} }, bullets: [], winner }
  let keys = { up: false, down: false, left: false, right: false, shoot: false };
  let remoteInputs = {};                 // pid -> keys (hôte uniquement)
  let hostTimer = null, snapTimer = null, inputTimer = null;
  let inputSeq = 0, gameStarted = false, scoreSubmitted = false;

  function newPlayer(index, total) {
    const a = (index / Math.max(1, total)) * Math.PI * 2;
    return {
      x: Math.round(400 + Math.cos(a) * 190),
      y: Math.round(240 + Math.sin(a) * 120),
      a: Math.round((a + Math.PI) * 100) / 100,
      hp: 100, score: 0, lastShot: 0
    };
  }

  function newGame(roster) {
    const ids = roster.length ? roster.slice() : [NET.pid];
    const g = { players: {}, bullets: [], winner: '' };
    ids.forEach((pid, i) => { g.players[pid] = newPlayer(i, ids.length); });
    return g;
  }

  function syncRoster(roster) {
    if (!game || !NET.isHost) return;
    const ids = roster.slice();
    // Retirer les joueurs partis
    for (const pid of Object.keys(game.players)) {
      if (!ids.includes(pid)) delete game.players[pid];
    }
    // Ajouter les nouveaux
    for (const pid of ids) {
      if (!game.players[pid]) game.players[pid] = newPlayer(Object.keys(game.players).length, ids.length);
    }
  }

  function startGame() {
    if (gameStarted) return;
    gameStarted = true;
    game = newGame(NET.players.map(p => p.pid));
    scoreSubmitted = false; winnerAnnounced = false;
    $('gameCard').classList.remove('hidden');
    $('winner').classList.add('hidden');
    $('chatBox').classList.remove('hidden');
    drawGame();
    if (NET.isHost) {
      hostTimer = setInterval(hostTick, 50);
      snapTimer = setInterval(sendSnapshot, 160);
      sendSnapshot();
    } else {
      inputTimer = setInterval(sendInput, 500);
    }
  }

  function stopGame() {
    [hostTimer, snapTimer, inputTimer].forEach(t => t && clearInterval(t));
    hostTimer = snapTimer = inputTimer = null;
    gameStarted = false; game = null;
    $('gameCard').classList.add('hidden');
    $('winner').classList.add('hidden');
  }

  function startAsHost() {
    [hostTimer, snapTimer, inputTimer].forEach(t => t && clearInterval(t));
    inputTimer = null;
    game = newGame(NET.players.map(p => p.pid));
    scoreSubmitted = false; winnerAnnounced = false;
    gameStarted = true;
    $('gameCard').classList.remove('hidden');
    $('winner').classList.add('hidden');
    hostTimer = setInterval(hostTick, 50);
    snapTimer = setInterval(sendSnapshot, 160);
    sendSnapshot();
    NET.post({ t: 'restart' }).catch(() => {});
    drawGame();
  }

  function clamp(v, a, b) { return v < a ? a : v > b ? b : v; }

  function applyInput(p, k, pid, now) {
    if (!p || p.hp <= 0) return;
    if (k.left) p.a -= 0.09;
    if (k.right) p.a += 0.09;
    const dx = Math.cos(p.a) * 2.6, dy = Math.sin(p.a) * 2.6;
    if (k.up) { p.x += dx; p.y += dy; }
    if (k.down) { p.x -= dx; p.y -= dy; }
    p.x = clamp(p.x, 22, 778); p.y = clamp(p.y, 22, 458);
    if (k.shoot && now - (p.lastShot || 0) > 330) {
      p.lastShot = now;
      game.bullets.push({
        x: p.x + Math.cos(p.a) * 18, y: p.y + Math.sin(p.a) * 18,
        dx: Math.cos(p.a) * 8, dy: Math.sin(p.a) * 8,
        owner: pid, life: 120
      });
    }
  }

  function hostTick() {
    if (!game || game.winner) return;
    const now = Date.now();
    for (const pid of Object.keys(game.players)) {
      const k = isMe(pid) ? keys : ((remoteInputs[pid] || {}).k || {});
      applyInput(game.players[pid], k, pid, now);
    }
    for (const b of game.bullets) { b.x += b.dx; b.y += b.dy; b.life--; }
    game.bullets = game.bullets.filter(b => b.life > 0 && b.x > -8 && b.x < 808 && b.y > -8 && b.y < 488);
    for (const b of game.bullets.slice()) {
      for (const pid of Object.keys(game.players)) {
        if (pid === b.owner) continue;
        const t = game.players[pid];
        if (t.hp <= 0) continue;
        if (Math.hypot(b.x - t.x, b.y - t.y) < 17) {
          t.hp -= 10;
          game.bullets = game.bullets.filter(x => x !== b);
          if (t.hp <= 0) {
            const scorer = game.players[b.owner];
            if (scorer) scorer.score += 1;
            if (scorer && scorer.score >= WIN_SCORE) {
              game.winner = b.owner;
              announceWinner();
            }
            t.hp = 100;
            const idx = Object.keys(game.players).indexOf(pid);
            const spawn = newPlayer(idx, Object.keys(game.players).length);
            t.x = spawn.x; t.y = spawn.y; t.a = spawn.a; t.lastShot = 0;
          }
          break;
        }
      }
    }
    drawGame();
  }

  function announceWinner() {
    if (winnerAnnounced || !game || !game.winner) return;
    winnerAnnounced = true;
    const winnerName = nameOf(game.winner) + (isMe(game.winner) ? ' (vous)' : '');
    const scores = Object.values(game.players).map(p => p.score).sort((a, b) => b - a);
    $('winner').textContent = '🏆 ' + winnerName + ' gagne ' + scores[0] + ' – ' + (scores[1] || 0);
    $('winner').classList.remove('hidden');
    submitMyScore();
  }

  async function submitMyScore() {
    if (scoreSubmitted || !me.signer || !game) return;
    scoreSubmitted = true;
    const mine = (game.players[NET.pid] || {}).score || 0;
    if (mine <= 0) return;
    try {
      const r = await PBGames.Scores.submit(GAME, mine, { mode: 'room', kills: mine });
      log(r && r.ok ? 'Score publié : ' + mine : 'Score non publié');
      refreshLeaderboard();
    } catch (e) {
      log('Score non publié (' + (e.message || e) + ')');
    }
  }

  function sendSnapshot() {
    if (!game || !NET.isHost) return;
    const r2 = o => ({ x: Math.round(o.x), y: Math.round(o.y), a: Math.round(o.a * 100) / 100, hp: o.hp, score: o.score, lastShot: o.lastShot });
    const players = {};
    for (const pid of Object.keys(game.players)) players[pid] = r2(game.players[pid]);
    NET.post({
      t: 'snap',
      g: {
        players,
        bullets: game.bullets.map(b => ({ x: Math.round(b.x), y: Math.round(b.y), owner: b.owner, life: b.life })),
        winner: game.winner
      }
    }).catch(() => {});
  }

  function sendInput() {
    if (NET.isHost || !gameStarted) return;
    NET.post({ t: 'input', k: keys, s: ++inputSeq }).catch(() => {});
  }

  // ------------------------------------------------------------------ rendu
  function colorFor(pid) {
    const idx = Object.keys(game.players).indexOf(pid);
    return PALETTE[idx % PALETTE.length];
  }

  function drawTank(p, color, label, mine) {
    ctx.save();
    ctx.translate(p.x, p.y);
    ctx.rotate(p.a);
    ctx.fillStyle = color;
    ctx.beginPath(); ctx.arc(0, 0, 15, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = '#0f172a';
    ctx.fillRect(8, -4, 20, 8);
    ctx.restore();
    ctx.fillStyle = mine ? '#ffffff' : '#e2e8f0';
    ctx.font = (mine ? 'bold ' : '') + '11px system-ui';
    ctx.textAlign = 'center';
    ctx.fillText(label, p.x, p.y + 32);
    ctx.fillStyle = '#1e293b';
    ctx.fillRect(p.x - 20, p.y - 27, 40, 5);
    ctx.fillStyle = p.hp > 30 ? '#4ade80' : '#f87171';
    ctx.fillRect(p.x - 20, p.y - 27, 40 * Math.max(0, p.hp) / 100, 5);
  }

  function drawGame() {
    if (!ctx || !game) return;
    ctx.fillStyle = '#0b1220';
    ctx.fillRect(0, 0, 800, 480);
    ctx.strokeStyle = '#16233a';
    ctx.lineWidth = 1;
    for (let x = 0; x <= 800; x += 40) { ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, 480); ctx.stroke(); }
    for (let y = 0; y <= 480; y += 40) { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(800, y); ctx.stroke(); }
    for (const b of game.bullets) {
      ctx.fillStyle = colorFor(b.owner);
      ctx.beginPath(); ctx.arc(b.x, b.y, 4, 0, Math.PI * 2); ctx.fill();
    }
    for (const pid of Object.keys(game.players)) {
      const p = game.players[pid];
      const label = nameOf(pid) + (isMe(pid) ? ' (vous)' : '');
      drawTank(p, colorFor(pid), label, isMe(pid));
    }
    renderScores();
  }

  function renderScores() {
    const rows = Object.keys(game.players)
      .map(pid => ({ pid, name: nameOf(pid), score: game.players[pid].score }))
      .sort((a, b) => b.score - a.score);
    $('scoreList').innerHTML = rows.map(r =>
      '<span class="s"><span class="dot" style="width:8px;height:8px;border-radius:50%;background:' + colorFor(r.pid) + '"></span>' +
      esc(r.name) + (isMe(r.pid) ? ' (vous)' : '') + ' <b>' + r.score + '</b></span>').join('');
  }

  // ------------------------------------------------------- réseau / messages
  NET.start(async (msg, env) => {
    const from = (env && env.pid) || '';
    if (!msg || typeof msg !== 'object') { log(nameOf(from) + ' : ' + msg); return; }
    if (msg.t === 'chat') { log(nameOf(from) + ' : ' + (msg.text || '')); return; }
    if (msg.t === 'authreq') {
      if (msg.for !== NET.pid) return;
      try {
        const ev = await PBGames.signChallenge(msg.nonce, GAME);
        NET.post({ t: 'auth', ev }).catch(() => {});
      } catch (e) {
        NET.post({ t: 'auth', guest: true }).catch(() => {});
      }
      return;
    }
    if (msg.t === 'auth' && NET.isHost) {
      if (msg.ev && from && pendingAuth[from]) {
        const who = await PBGames.verifyChallenge(msg.ev, pendingAuth[from], GAME, 300);
        if (who) {
          peerNames[from] = PBGames.npubShort(who.npub);
          log('Identité vérifiée : ' + peerNames[from]);
          renderPlayers();
        } else {
          log('Signature d’identité invalide.');
        }
      }
      return;
    }
    if (msg.t === 'input' && NET.isHost && from) {
      const sq = Number(msg.s) || 0;
      const cur = remoteInputs[from];
      if (!cur || sq >= cur.s) remoteInputs[from] = { k: msg.k || {}, s: sq };
      return;
    }
    if (msg.t === 'snap' && !NET.isHost && msg.g) {
      const prevWinner = game && game.winner;
      game = msg.g;
      if (!gameStarted) startGame();
      drawGame();
      if (game.winner && !prevWinner) announceWinner();
      return;
    }
    if (msg.t === 'restart' && !NET.isHost) {
      game = newGame(NET.players.map(p => p.pid));
      scoreSubmitted = false; winnerAnnounced = false;
      $('winner').classList.add('hidden');
      drawGame();
    }
  }, (players, hostPid) => {
    renderPlayers();
    if (!NET.connected) return;
    if (gameStarted) {
      if (NET.isHost) syncRoster(players.map(p => p.pid));
      else if (game && game.players && !game.players[NET.pid]) {
        game = newGame(players.map(p => p.pid));
      }
    }
    // Changement d'hôte : la partie est arbitrée par l'hôte, elle s'arrête ou repart.
    if (hostPid && lastHost && hostPid !== lastHost && gameStarted) {
      if (NET.isHost) {
        log('Vous êtes le nouvel hôte : la partie repart.');
        startAsHost();
      } else {
        log('L’hôte a quitté : la partie s’arrête.');
        setStatus('L’hôte a quitté.', 'err');
        stopGame();
      }
    }
    if (hostPid) lastHost = hostPid;
    // L'hôte demande une preuve d'identité aux nouveaux joueurs.
    if (NET.isHost) {
      for (const p of players) {
        if (p.pid === NET.pid || pendingAuth[p.pid]) continue;
        const nonce = PBGames.randomNonce();
        pendingAuth[p.pid] = nonce;
        NET.post({ t: 'authreq', for: p.pid, nonce }).catch(() => {});
      }
    }
  });

  let lastRosterSig = '';
  function renderPlayers() {
    const wrap = $('players');
    if (!wrap) return;
    const sig = NET.players.map(p => p.pid + ':' + (p.name || '') + (p.host ? '*' : '')).join('|') + '#' + NET.pid;
    if (sig === lastRosterSig) return;
    lastRosterSig = sig;
    wrap.innerHTML = NET.players.map(p => {
      const name = peerNames[p.pid] || p.name || 'Joueur';
      return '<span class="chip' + (p.pid === NET.pid ? ' me' : '') + '">' +
        (p.host ? '👑 ' : '') + esc(name) + (p.pid === NET.pid ? ' (vous)' : '') + '</span>';
    }).join('');
    $('roomCount').textContent = NET.players.length + '/' + NET.max + ' joueurs';
  }

  // ---------------------------------------------------------------- actions
  async function createRoom() {
    try {
      await NET.create(myName);
      $('roomCode').textContent = NET.room;
      $('roomBox').classList.remove('hidden');
      $('btnLeave').classList.remove('hidden');
      $('btnCreate').disabled = true;
      $('btnJoin').disabled = true;
      setStatus('Room ' + NET.room + ' créée. En attente de joueurs… (max ' + NET.max + ')');
      renderPlayers();
      startGame();
    } catch (e) { setStatus('Impossible de créer la room.', 'err'); }
  }

  async function joinRoom(codeFromList) {
    const code = (codeFromList || $('joinCode').value || '').trim().toUpperCase();
    try {
      await NET.join(code, myName);
      $('roomCode').textContent = NET.room;
      $('roomBox').classList.remove('hidden');
      $('btnLeave').classList.remove('hidden');
      $('btnCreate').disabled = true;
      $('btnJoin').disabled = true;
      setStatus('Connecté à la room ' + NET.room + '.');
      renderPlayers();
      setTimeout(() => { if (!gameStarted) startGame(); }, 400);
    } catch (e) {
      if (e.code === 'full') setStatus('Room complète (' + NET.max + ' joueurs).', 'err');
      else if (e.code === 'not_found') setStatus('Room introuvable.', 'err');
      else setStatus('Connexion impossible.', 'err');
    }
  }

  async function leaveRoom() {
    await NET.leave();
    [hostTimer, snapTimer, inputTimer].forEach(t => t && clearInterval(t));
    hostTimer = snapTimer = inputTimer = null;
    game = null; gameStarted = false; scoreSubmitted = false; winnerAnnounced = false;
    remoteInputs = {}; peerNames = {}; pendingAuth = {}; inputSeq = 0;
    $('roomBox').classList.add('hidden');
    $('btnLeave').classList.add('hidden');
    $('btnCreate').disabled = false;
    $('btnJoin').disabled = false;
    $('gameCard').classList.add('hidden');
    $('winner').classList.add('hidden');
    $('chatBox').classList.add('hidden');
    $('players').innerHTML = '';
    setStatus('Déconnecté.');
    refreshRooms();
  }

  window.addEventListener('pagehide', () => {
    if (!NET.connected) return;
    try {
      const body = new URLSearchParams({ action: 'leave', code: NET.room, pid: NET.pid });
      navigator.sendBeacon('relay.php', body);
    } catch (e) { /* ignore */ }
  });

  $('btnCreate').addEventListener('click', () => createRoom());
  $('btnJoin').addEventListener('click', () => joinRoom());
  $('joinCode').addEventListener('keydown', e => { if (e.key === 'Enter') joinRoom(); });
  $('btnLeave').addEventListener('click', () => leaveRoom());
  $('btnSend').addEventListener('click', () => {
    const v = ($('chatInput').value || '').trim();
    if (!v) return;
    NET.post({ t: 'chat', text: v }).catch(() => {});
    log('Moi : ' + v);
    $('chatInput').value = '';
  });
  $('chatInput').addEventListener('keydown', e => { if (e.key === 'Enter') $('btnSend').click(); });

  // hôte : revanche avec R
  document.addEventListener('keydown', e => {
    if ((e.key === 'r' || e.key === 'R') && NET.isHost && game && game.winner) {
      game = newGame(NET.players.map(p => p.pid));
      scoreSubmitted = false; winnerAnnounced = false;
      $('winner').classList.add('hidden');
      sendSnapshot();
      NET.post({ t: 'restart' }).catch(() => {});
    }
  });

  const MAP = { ArrowUp: 'up', ArrowDown: 'down', ArrowLeft: 'left', ArrowRight: 'right', ' ': 'shoot', w: 'up', s: 'down', a: 'left', d: 'right', W: 'up', S: 'down', A: 'left', D: 'right' };
  document.addEventListener('keydown', e => {
    const k = MAP[e.key];
    if (!k) return;
    if (e.key.startsWith('Arrow') || e.key === ' ') e.preventDefault();
    if (!keys[k]) { keys[k] = true; if (!NET.isHost) sendInput(); }
  });
  document.addEventListener('keyup', e => {
    const k = MAP[e.key];
    if (!k) return;
    if (keys[k]) { keys[k] = false; if (!NET.isHost) sendInput(); }
  });

  // Diagnostic local
  window.__mt = {
    get game() { return game; },
    get players() { return NET.players; },
    get host() { return NET.host; },
    get pid() { return NET.pid; },
    get room() { return NET.room; },
    get isHost() { return NET.isHost; },
    get keys() { return keys; },
    get verified() { return peerNames; },
    get remoteInputs() { return remoteInputs; },
    get seqs() { return { inputSeq, pendingAuth: Object.keys(pendingAuth) }; }
  };
})();
</script>
</body>
</html>
