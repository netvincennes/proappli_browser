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
.wrap{max-width:860px;margin:0 auto;padding:20px}
h1{font-size:24px;margin:0 0 4px}
h2{font-size:16px;margin:0 0 10px;color:var(--muted);font-weight:600}
p{line-height:1.5}
.muted{color:var(--muted);font-size:13px}
.card{background:var(--card);border:1px solid var(--border);border-radius:16px;padding:16px;margin:12px 0}
.row{display:flex;gap:10px;flex-wrap:wrap;align-items:center}
input{flex:1;min-width:160px;padding:10px 12px;border-radius:10px;border:1px solid var(--border);background:#0b1220;color:var(--text);font-size:15px}
button{padding:10px 14px;border-radius:10px;border:1px solid var(--border);background:#0b1220;color:var(--text);font-weight:700;cursor:pointer}
button.primary{background:var(--accent);border-color:var(--accent);color:#062033}
button:disabled{opacity:.45;cursor:not-allowed}
.code{font-family:ui-monospace,monospace;font-size:28px;letter-spacing:4px;font-weight:800;color:var(--accent)}
.status{padding:9px 12px;border-radius:10px;background:#0b1220;border:1px solid var(--border);margin:8px 0;font-size:14px}
.status.ok{border-color:var(--ok);color:var(--ok)}
.status.err{border-color:var(--err);color:var(--err)}
#log{white-space:pre-wrap;font-family:ui-monospace,monospace;font-size:12px;background:#0b1220;border:1px solid var(--border);border-radius:10px;padding:9px;max-height:120px;overflow:auto}
.chat{display:flex;gap:8px;margin-top:8px}
.hidden{display:none}
#arena{display:block;width:100%;max-width:800px;margin:0 auto;background:#0b1220;border:1px solid var(--border);border-radius:12px}
.hud{display:flex;justify-content:space-between;gap:10px;margin-top:8px;font-size:14px}
.score{font-variant-numeric:tabular-nums;font-weight:700}
.badge{display:inline-flex;align-items:center;gap:6px;padding:5px 10px;border-radius:999px;background:#0b1220;border:1px solid var(--border);font-size:12px}
.badge .dot{width:8px;height:8px;border-radius:50%;background:var(--muted)}
.badge.ok .dot{background:var(--ok)}
.badge.err .dot{background:var(--err)}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{text-align:left;padding:6px 8px;border-bottom:1px solid #24344d}
th{color:var(--muted);font-weight:600}
td.num{text-align:right;font-variant-numeric:tabular-nums}
#winner{position:relative;text-align:center;font-size:18px;font-weight:800;padding:10px;color:var(--warn)}
</style>
</head>
<body>
<div class="wrap">
<h1>💥 Mini Tanks — multijoueur</h1>
<p class="muted">Room par code, hôte autoritaire, relais PHP (fonctionne dans Private Browser). Ouvert à tous les jeux de la maison via le SDK commun : identité Nostr, rooms, transport, classement.</p>

<div class="card">
  <div class="row" style="justify-content:space-between">
    <div class="row">
      <span class="badge" id="idBadge"><span class="dot"></span><span id="idLabel">Invité</span></span>
      <button id="btnScore" class="hidden">Publier un score de test</button>
    </div>
    <span class="muted" id="netInfo">relais PHP</span>
  </div>
  <div class="row" style="margin-top:12px">
    <button class="primary" id="btnCreate">Créer une room</button>
    <input id="joinCode" maxlength="6" placeholder="Code de la room" style="text-transform:uppercase">
    <button id="btnJoin">Rejoindre</button>
    <button id="btnLeave" class="hidden">Quitter</button>
  </div>
  <div id="roomBox" class="hidden" style="margin-top:12px">
    <div class="muted">Code de la room</div>
    <div class="code" id="roomCode">------</div>
  </div>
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
  <div class="hud">
    <span class="score" id="scoreHost">🔵 Vous 0</span>
    <span class="muted" id="hud">Flèches / WASD : déplacer · Espace : tirer</span>
    <span class="score" id="scoreGuest">🟠 Adversaire 0</span>
  </div>
</div>

<div class="card">
  <h2>Classement Mini Tanks (scores signés)</h2>
  <table><thead><tr><th>#</th><th>Joueur</th><th class="num">Meilleur score</th></tr></thead>
  <tbody id="lbBody"><tr><td colspan="3" class="muted">Chargement…</td></tr></tbody></table>
  <p class="muted" style="margin:10px 0 0">Les scores sont signés par l’identité Nostr du joueur (kind 30078) et vérifiés dans le navigateur. Aucun compte, aucune télémétrie. Le serveur ne fait que stocker.</p>
</div>

<p class="muted">Multijoueur : fonctionne bien entre joueurs sur un Wi-Fi domestique classique. Aucun compte requis ; l’identité Nostr sert au classement. Prototype — relais PHP, latence d’environ 200–400 ms.</p>
</div>

<script src="../sdk/pbgames.js"></script>
<script>
(function () {
  'use strict';
  const GAME = 'minitanks';
  const $ = id => document.getElementById(id);
  const log = m => { const el = $('log'); el.textContent += (el.textContent ? '\n' : '') + m; el.scrollTop = el.scrollHeight; };
  const setStatus = (m, cls = '') => { const el = $('status'); el.textContent = m; el.className = 'status ' + cls; };

  const NET = PBGames.Net({ signal: 'signal.php', relay: 'relay.php', pollMs: 100 });
  let me = { pubkey: '', npub: '', name: '', signer: false };
  let peer = { pubkey: '', label: 'Adversaire', verified: false };
  let challenge = '', myLabel = 'Vous';
  let scoreSubmitted = false;

  // ------------------------------------------------------------- identité
  PBGames.who().then(id => {
    me = id;
    const badge = $('idBadge'), label = $('idLabel');
    if (id.pubkey) {
      myLabel = id.name || PBGames.npubShort(id.npub);
      label.textContent = myLabel;
      badge.classList.add('ok');
      badge.title = id.npub + (id.signer ? ' (signature disponible)' : ' (lecture seule)');
      if (id.signer) $('btnScore').classList.remove('hidden');
    } else {
      label.textContent = 'Invité (sans Nostr)';
      myLabel = 'Vous';
    }
  }).catch(() => {});

  // ------------------------------------------------------------ classement
  async function refreshLeaderboard() {
    const body = $('lbBody');
    try {
      const top = await PBGames.Scores.top(GAME, { best: 10 });
      if (!top.length) { body.innerHTML = '<tr><td colspan="3" class="muted">Aucun score signé pour le moment.</td></tr>'; return; }
      body.innerHTML = top.map((r, i) =>
        '<tr><td>' + (i + 1) + '</td><td>' + esc(r.name || PBGames.npubShort(r.npub)) +
        '</td><td class="num">' + r.score + '</td></tr>').join('');
    } catch (e) {
      body.innerHTML = '<tr><td colspan="3" class="muted">Classement indisponible.</td></tr>';
    }
  }
  function esc(s) { return String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])); }
  refreshLeaderboard();
  setInterval(refreshLeaderboard, 30000);

  // ---------------------------------------------------------------- état
  const canvas = $('arena'), ctx = canvas.getContext('2d');
  let game = null, keys = { up: false, down: false, left: false, right: false, shoot: false };
  let guestInput = {}, hostTimer = null, snapTimer = null, inputTimer = null;
  let netTimer = null, gameStarted = false, lastWinAt = 0;
  let inputSeq = 0, lastInputSeq = 0;

  function newGame() {
    return {
      v: 1,
      players: {
        host:  { x: 120, y: 240, a: 0,          hp: 100, score: 0, lastShot: 0 },
        guest: { x: 680, y: 240, a: Math.PI,    hp: 100, score: 0, lastShot: 0 }
      },
      bullets: [],
      winner: ''
    };
  }

  function startGame() {
    if (gameStarted) return;
    gameStarted = true;
    game = newGame();
    scoreSubmitted = false;
    $('gameCard').classList.remove('hidden');
    $('winner').classList.add('hidden');
    $('chatBox').classList.remove('hidden');
    drawGame();
    if (NET.role === 'host') {
      challenge = PBGames.randomNonce();
      hostTimer = setInterval(hostTick, 50);
      snapTimer = setInterval(sendSnapshot, 160);
      sendSnapshot();
      NET.post({ t: 'authreq', nonce: challenge, game: GAME }).catch(() => {});
    } else {
      inputTimer = setInterval(sendInput, 500);
    }
  }

  function clamp(v, a, b) { return v < a ? a : v > b ? b : v; }

  function applyInput(p, k, other, now) {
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
        owner: p === game.players.host ? 'host' : 'guest', life: 120
      });
    }
  }

  function hostTick() {
    if (!game || game.winner) return;
    const now = Date.now();
    applyInput(game.players.host, keys, game.players.guest, now);
    applyInput(game.players.guest, guestInput, game.players.host, now);
    for (const b of game.bullets) { b.x += b.dx; b.y += b.dy; b.life--; }
    game.bullets = game.bullets.filter(b => b.life > 0 && b.x > -8 && b.x < 808 && b.y > -8 && b.y < 488);
    for (const b of game.bullets.slice()) {
      const shooter = b.owner === 'host' ? game.players.host : game.players.guest;
      const target = b.owner === 'host' ? game.players.guest : game.players.host;
      if (target.hp <= 0) continue;
      if (Math.hypot(b.x - target.x, b.y - target.y) < 17) {
        target.hp -= 10;
        game.bullets = game.bullets.filter(x => x !== b);
        if (target.hp <= 0) {
          shooter.score += 1;
          if (shooter.score >= 5) {
            game.winner = b.owner;
            lastWinAt = now;
            finishMatch();
          }
          target.hp = 100;
          target.x = target === game.players.host ? 120 : 680;
          target.y = 240;
          target.a = target === game.players.host ? 0 : Math.PI;
          target.lastShot = 0;
        }
      }
    }
    drawGame();
  }

  function finishMatch() {
    const winnerName = game.winner === 'host' ? myLabel : peer.label;
    $('winner').textContent = '🏆 ' + winnerName + ' gagne ' + Math.max(game.players.host.score, game.players.guest.score) + ' – ' + Math.min(game.players.host.score, game.players.guest.score);
    $('winner').classList.remove('hidden');
    submitMyScore();
  }

  async function submitMyScore() {
    if (scoreSubmitted || !me.signer || !game) return;
    scoreSubmitted = true;
    const mine = NET.role === 'host' ? game.players.host.score : game.players.guest.score;
    if (mine <= 0) return;
    try {
      const r = await PBGames.Scores.submit(GAME, mine, { mode: '1v1', kills: mine });
      log(r && r.ok ? 'Score publié : ' + mine : 'Score non publié');
      refreshLeaderboard();
    } catch (e) {
      log('Score non publié (' + (e.message || e) + ')');
    }
  }

  // On envoie l'état des touches uniquement quand il change (+ battement 500 ms),
  // pour garder le relais PHP léger.
  function sendSnapshot() {
    if (!game || NET.role !== 'host') return;
    const r2 = o => ({ x: Math.round(o.x), y: Math.round(o.y), a: Math.round(o.a * 100) / 100, hp: o.hp, score: o.score, lastShot: o.lastShot });
    NET.post({
      t: 'snap',
      g: {
        v: 1,
        players: { host: r2(game.players.host), guest: r2(game.players.guest) },
        bullets: game.bullets.map(b => ({ x: Math.round(b.x), y: Math.round(b.y), owner: b.owner, life: b.life })),
        winner: game.winner
      }
    }).catch(() => {});
  }
  function sendInput() {
    if (NET.role !== 'guest' || !gameStarted) return;
    NET.post({ t: 'input', k: keys, s: ++inputSeq }).catch(() => {});
  }

  // ------------------------------------------------------------- rendu
  function drawTank(p, color, label, isMe) {
    ctx.save();
    ctx.translate(p.x, p.y);
    ctx.rotate(p.a);
    ctx.fillStyle = color;
    ctx.beginPath(); ctx.arc(0, 0, 15, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = '#0f172a';
    ctx.fillRect(8, -4, 20, 8);
    ctx.restore();
    ctx.fillStyle = '#e2e8f0';
    ctx.font = '11px system-ui';
    ctx.textAlign = 'center';
    ctx.fillText(label + (isMe ? ' (vous)' : ''), p.x, p.y + 32);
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
      ctx.fillStyle = b.owner === 'host' ? '#38bdf8' : '#fb923c';
      ctx.beginPath(); ctx.arc(b.x, b.y, 4, 0, Math.PI * 2); ctx.fill();
    }
    const iAmHost = NET.role === 'host';
    drawTank(game.players.host, '#38bdf8', iAmHost ? myLabel : peer.label, iAmHost && NET.role === 'host');
    drawTank(game.players.guest, '#fb923c', iAmHost ? peer.label : myLabel, !iAmHost);
    const mine = iAmHost ? game.players.host.score : game.players.guest.score;
    const theirs = iAmHost ? game.players.guest.score : game.players.host.score;
    $('scoreHost').textContent = '🔵 ' + (iAmHost ? myLabel : peer.label) + ' ' + (iAmHost ? mine : theirs);
    $('scoreGuest').textContent = '🟠 ' + (iAmHost ? peer.label : myLabel) + ' ' + (iAmHost ? theirs : mine);
  }

  // ------------------------------------------------------- réseau / messages
  NET.start(async (msg) => {
    if (!msg || typeof msg !== 'object') { log('Eux : ' + msg); return; }
    if (msg.t === 'chat') { log('Eux : ' + (msg.text || '')); return; }
    if (msg.t === 'authreq' && NET.role === 'guest') {
      try {
        const ev = await PBGames.signChallenge(msg.nonce, GAME);
        NET.post({ t: 'auth', ev }).catch(() => {});
      } catch (e) {
        NET.post({ t: 'auth', guest: true }).catch(() => {});
      }
      return;
    }
    if (msg.t === 'auth' && NET.role === 'host') {
      if (msg.ev) {
        const who = await PBGames.verifyChallenge(msg.ev, challenge, GAME, 300);
        if (who) {
          peer = { pubkey: who.pubkey, label: PBGames.npubShort(who.npub), verified: true };
          log('Identité vérifiée : ' + peer.label);
        } else {
          log('Signature d’identité invalide.');
        }
      } else {
        log('Adversaire en mode invité.');
      }
      return;
    }
    if (msg.t === 'input' && NET.role === 'host') {
      const sq = Number(msg.s) || 0;
      if (sq >= lastInputSeq) { lastInputSeq = sq; guestInput = msg.k || {}; }
      return;
    }
    if (msg.t === 'snap' && NET.role === 'guest' && msg.g) {
      const prevWinner = game && game.winner;
      game = msg.g;
      if (!gameStarted) startGame();
      drawGame();
      if (game.winner && !prevWinner) finishMatch();
      return;
    }
    if (msg.t === 'restart' && NET.role === 'guest') {
      game = newGame(); scoreSubmitted = false;
      $('winner').classList.add('hidden');
      drawGame();
    }
  }, (seen) => {
    if (seen && NET.room) { setStatus('Connecté (relais PHP).', 'ok'); $('chatBox').classList.remove('hidden'); }
  });

  // -------------------------------------------------------------- actions
  async function createRoom() {
    try {
      const code = await NET.create();
      $('roomCode').textContent = code;
      $('roomBox').classList.remove('hidden');
      $('btnLeave').classList.remove('hidden');
      $('btnCreate').disabled = true;
      setStatus('Room ' + code + ' créée. En attente d’un joueur…');
      startGame();
    } catch (e) { setStatus('Impossible de créer la room.', 'err'); }
  }

  async function joinRoom() {
    const code = ($('joinCode').value || '').trim().toUpperCase();
    try {
      await NET.join(code);
      $('roomCode').textContent = NET.room;
      $('roomBox').classList.remove('hidden');
      $('btnLeave').classList.remove('hidden');
      $('btnJoin').disabled = true;
      $('btnCreate').disabled = true;
      setStatus('Connexion à la room ' + NET.room + '…');
      setTimeout(() => { if (!gameStarted) startGame(); }, 600);
    } catch (e) { setStatus('Room introuvable ou code invalide.', 'err'); }
  }

  async function leaveRoom() {
    await NET.leave();
    [hostTimer, snapTimer, inputTimer].forEach(t => t && clearInterval(t));
    hostTimer = snapTimer = inputTimer = null;
    game = null; gameStarted = false; scoreSubmitted = false; guestInput = {}; challenge = '';
    inputSeq = 0; lastInputSeq = 0;
    peer = { pubkey: '', label: 'Adversaire', verified: false };
    $('roomBox').classList.add('hidden');
    $('btnLeave').classList.add('hidden');
    $('btnCreate').disabled = false;
    $('btnJoin').disabled = false;
    $('gameCard').classList.add('hidden');
    $('winner').classList.add('hidden');
    $('chatBox').classList.add('hidden');
    setStatus('Déconnecté.');
  }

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
  $('btnScore').addEventListener('click', async () => {
    try {
      const r = await PBGames.Scores.submit(GAME, 1, { mode: 'test' });
      log(r && r.ok ? 'Score de test envoyé.' : 'Envoi refusé.');
      refreshLeaderboard();
    } catch (e) { log('Erreur score : ' + (e.message || e)); }
  });

  // hôte : revanche avec R
  document.addEventListener('keydown', e => {
    if ((e.key === 'r' || e.key === 'R') && NET.role === 'host' && game && game.winner) {
      game = newGame(); scoreSubmitted = false;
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
    const changed = !keys[k];
    keys[k] = true;
    if (changed) sendInput();
  });
  document.addEventListener('keyup', e => {
    const k = MAP[e.key];
    if (!k) return;
    if (keys[k]) { keys[k] = false; sendInput(); }
  });

  // Diagnostic local (tests et dépannage)
  window.__mt = {
    get game() { return game; },
    get role() { return NET.role; },
    get peer() { return peer; },
    get me() { return me; },
    get verified() { return !!(peer && peer.verified); },
    get keys() { return keys; },
    get guestInput() { return guestInput; },
    get seq() { return [inputSeq, lastInputSeq]; }
  };
})();
</script>
</body>
</html>
