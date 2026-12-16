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
.wrap{max-width:900px;margin:0 auto;padding:20px}
h1{font-size:24px;margin:0 0 4px}
h2{font-size:15px;margin:0 0 10px;color:var(--muted);font-weight:600;text-transform:uppercase;letter-spacing:.04em}
p{line-height:1.5}
.muted{color:var(--muted);font-size:13px}
.card{background:var(--card);border:1px solid var(--border);border-radius:16px;padding:16px;margin:12px 0}
.row{display:flex;gap:10px;flex-wrap:wrap;align-items:center}
input,select{min-width:150px;padding:10px 12px;border-radius:10px;border:1px solid var(--border);background:#0b1220;color:var(--text);font-size:15px}
button{padding:10px 14px;border-radius:10px;border:1px solid var(--border);background:#0b1220;color:var(--text);font-weight:700;cursor:pointer}
button.primary{background:var(--accent);border-color:var(--accent);color:#062033}
button.small{padding:5px 10px;font-size:12px}
button:disabled{opacity:.45;cursor:not-allowed}
a.btn{display:inline-block;text-decoration:none;padding:10px 14px;border-radius:10px;border:1px solid var(--border);background:#0b1220;color:var(--text);font-weight:700}
a.btn.primary{background:var(--accent);border-color:var(--accent);color:#062033}
.code{font-family:ui-monospace,monospace;font-size:26px;letter-spacing:4px;font-weight:800;color:var(--accent)}
.status{padding:9px 12px;border-radius:10px;background:#0b1220;border:1px solid var(--border);margin:8px 0;font-size:14px}
.status.ok{border-color:var(--ok);color:var(--ok)}
.status.err{border-color:var(--err);color:var(--err)}
#log{white-space:pre-wrap;font-family:ui-monospace,monospace;font-size:12px;background:#0b1220;border:1px solid var(--border);border-radius:10px;padding:9px;max-height:100px;overflow:auto}
.chat{display:flex;gap:8px;margin-top:8px}
.hidden{display:none}
#arena{display:block;width:100%;max-width:798px;margin:0 auto;background:#0b1220;border:1px solid var(--border);border-radius:12px;image-rendering:pixelated}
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
.chip.me{border-color:var(--accent)}
#scoreList{display:flex;flex-wrap:wrap;gap:8px;margin-top:8px;font-size:13px}
#scoreList .s{display:flex;gap:8px;align-items:center;background:#0b1220;border:1px solid var(--border);border-radius:14px;padding:4px 10px 4px 5px}
.who{display:flex;flex-direction:column;line-height:1.15;min-width:0}
.who b{font-size:13px;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:170px}
.npub{font-size:10px;color:var(--muted);font-family:ui-monospace,monospace}
.lbwho{display:flex;gap:8px;align-items:center}
#scoreList .pts{font-variant-numeric:tabular-nums}
</style>
</head>
<body>
<div class="wrap">
<h1>💥 Mini Tanks — multijoueur</h1>
<p class="muted">Arènes du pack de niveaux (blocs destructibles, mines, bonus), 6 joueurs max, sans mot de passe, sans ennemi IA. Rooms listées ci-dessous.</p>

<div class="card">
  <div class="row" style="justify-content:space-between">
    <span class="badge" id="idBadge"><span class="dot"></span><span id="idLabel">Invité</span></span>
    <a class="btn" href="campaign.html">🎮 Campagne solo</a>
  </div>
  <div class="row" style="margin-top:12px">
    <select id="mapSel" title="Arène"></select>
    <button class="primary" id="btnCreate">Créer une room</button>
    <input id="joinCode" maxlength="6" placeholder="Code de la room" style="text-transform:uppercase">
    <button id="btnJoin">Rejoindre</button>
    <button id="btnLeave" class="hidden">Quitter</button>
  </div>
  <div id="roomBox" class="hidden" style="margin-top:12px">
    <div class="muted">Room <span id="roomCount"></span> · <span id="mapName"></span></div>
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
  <canvas id="arena" width="798" height="494"></canvas>
  <div id="scoreList"></div>
  <div class="hud">
    <span>Flèches / WASD : déplacer · Espace : tirer</span>
    <span id="hudRole"></span>
  </div>
</div>

<div class="card">
  <h2>Classement Mini Tanks</h2>
  <table><thead><tr><th>#</th><th>Joueur</th><th class="num">Meilleur score</th></tr></thead>
  <tbody id="lbBody"><tr><td colspan="3" class="muted">Chargement…</td></tr></tbody></table>
  <p class="muted" style="margin:10px 0 0">Scores signés par l’identité Nostr (kind 30078) et vérifiés dans le navigateur.</p>
</div>

<p class="muted">Premier à 5 éliminations. L’hôte arbitre la partie (relance avec <b>R</b>). Si l’hôte quitte, la partie s’arrête.</p>
</div>

<script src="../sdk/pbgames.js?v=1.8.0"></script>
<script>
(function () {
  'use strict';
  const GAME = 'minitanks';
  const WIN_SCORE = 5;
  const T = 38, COLS = 21, ROWS = 13, WW = COLS * T, WH = ROWS * T;
  const STEEL = 1, BRICK = 2;
  const PALETTE = ['#38bdf8', '#fb923c', '#a78bfa', '#4ade80', '#f472b6', '#fbbf24'];
  const $ = id => document.getElementById(id);
  const log = m => { const el = $('log'); el.textContent += (el.textContent ? '\n' : '') + m; el.scrollTop = el.scrollHeight; };
  const setStatus = (m, cls = '') => { const el = $('status'); el.textContent = m; el.className = 'status ' + cls; };
  const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

  const NET = PBGames.Net({ api: 'relay.php', pollMs: 110 });
  let me = { pubkey: '', npub: '', name: '', signer: false };
  let myName = 'Joueur';
  let peerNames = {}, pendingAuth = {}, lastHost = '', winnerAnnounced = false;

  // ------------------------------------------------------------------ cartes
  let MAPS = [], MAP = null;
  let grid = null, brickHp = null, mines = [], bonuses = [], spawns = {};
  let brokenDirty = false, minesDirty = false, bonusDirty = false, snapCount = 0;

  fetch('maps/index.json', { cache: 'no-store' })
    .then(r => r.json())
    .then(d => {
      const groups = d.groups || [];
      MAPS = groups.flatMap(g => g.maps);
      const sel = $('mapSel');
      sel.innerHTML = '';
      for (const g of groups) {
        const og = document.createElement('optgroup');
        og.label = g.label;
        for (const m of g.maps) {
          const o = document.createElement('option');
          o.value = m.id;
          o.textContent = m.id + ' · ' + m.name;
          og.appendChild(o);
        }
        sel.appendChild(og);
      }
      const preferred = MAPS.find(m => m.id === 'D01') || MAPS[0];
      if (preferred) sel.value = preferred.id;
      log(MAPS.length + ' cartes disponibles.');
    })
    .catch(() => log('Cartes indisponibles.'));

  function mapById(id) { return MAPS.find(m => m.id === id) || MAPS[0] || null; }

  async function loadMapById(id) {
    const meta = mapById(id);
    if (!meta) throw new Error('no_map');
    const res = await fetch('maps/' + meta.id + '.json', { cache: 'no-store' });
    const def = await res.json();
    loadMap({ id: def.id, name: def.name, grid: def.grid });
    return MAP;
  }

  function loadMap(def) {
    MAP = def;
    grid = new Uint8Array(COLS * ROWS);
    brickHp = new Uint8Array(COLS * ROWS);
    mines = []; bonuses = []; spawns = {};
    for (let r = 0; r < ROWS; r++) {
      for (let c = 0; c < COLS; c++) {
        const ch = (def.grid[r] || '')[c] || '.';
        const i = r * COLS + c;
        if (ch === '#') grid[i] = STEEL;
        else if (ch === 'B' || ch === 'X') { grid[i] = BRICK; brickHp[i] = 2; }
        else if (ch === 'O') mines.push(i);
        else if ('+*>=?x'.includes(ch)) {
          const kind = { '+': 'heal', '*': 'shield', '>': 'speed', '=': 'rapid', '?': 'mystery', 'x': 'trap' }[ch];
          bonuses.push({ i, type: kind, up: true, at: 0 });
        }
        else if (ch === '@' || ch === '&') spawns[ch] = i;
      }
    }
    $('mapName').textContent = def ? (def.id + ' · ' + def.name) : '';
  }

  function solidAt(i) { return grid[i] === STEEL || grid[i] === BRICK; }
  function colRow(i) { return [i % COLS, Math.floor(i / COLS)]; }
  function centerOf(i) { const [c, r] = colRow(i); return { x: (c + 0.5) * T, y: (r + 0.5) * T }; }
  function tileOf(x, y) {
    const c = Math.floor(x / T), r = Math.floor(y / T);
    if (c < 0 || r < 0 || c >= COLS || r >= ROWS) return -1;
    return r * COLS + c;
  }

  // ------------------------------------------------------------------ identité
  PBGames.who().then(id => {
    me = id;
    const badge = $('idBadge');
    if (id.pubkey) {
      myName = id.name || 'Invité';
      badge.classList.add('ok');
      badge.title = id.npub;
      badge.innerHTML = PBGames.avatarHtml(id.pubkey, { picture: (PBGames.profile().picture || ''), size: 24 }) +
        '<span class="who"><b>' + esc(myName) + '</b><span class="npub">' + esc(PBGames.npubShort(id.npub)) + '</span></span>';
    } else {
      badge.innerHTML = '<span class="dot"></span><span class="who"><b>Invité (sans Nostr)</b></span>';
      myName = 'Invité';
    }
  }).catch(() => {});

  function nameOf(pid) {
    if (peerNames[pid]) return peerNames[pid];
    const p = NET.players.find(x => x.pid === pid);
    return (p && p.name) || 'Joueur';
  }
  function isMe(pid) { return pid === NET.pid; }
  function rosterOf(pid) { return NET.players.find(p => p.pid === pid) || {}; }
  function npubOf(pid) {
    const pk = rosterOf(pid).pubkey || '';
    return pk ? PBGames.npubEncode(pk) : '';
  }
  function avatarOf(pid, size) {
    const r = rosterOf(pid);
    return PBGames.avatarHtml(r.pubkey || pid, { picture: r.picture || '', size: size || 24 });
  }
  function shortName(n) {
    const s2 = String(n || 'Joueur');
    return s2.length > 12 ? s2.slice(0, 11) + '…' : s2;
  }

  // ------------------------------------------------------------------ classement
  async function refreshLeaderboard() {
    const body = $('lbBody');
    try {
      const top = await PBGames.Scores.top(GAME, { best: 10 });
      if (!top.length) { body.innerHTML = '<tr><td colspan="3" class="muted">Aucun score signé.</td></tr>'; return; }
      body.innerHTML = top.map((r, i) => '<tr><td>' + (i + 1) + '</td><td><span class="lbwho">' +
        PBGames.avatarHtml(r.pubkey, { picture: r.picture || '', size: 26 }) +
        '<span class="who"><b>' + esc(shortName(r.name || 'Joueur')) + '</b>' +
        '<span class="npub">' + esc(PBGames.npubShort(r.npub)) + '</span></span></span></td>' +
        '<td class="num">' + r.score + '</td></tr>').join('');
    } catch (e) {
      body.innerHTML = '<tr><td colspan="3" class="muted">Indisponible.</td></tr>';
    }
  }
  refreshLeaderboard();
  setInterval(refreshLeaderboard, 30000);

  // ------------------------------------------------------------------ rooms
  async function refreshRooms() {
    const body = $('roomsBody');
    try {
      const rooms = await NET.list();
      if (!rooms.length) { body.innerHTML = '<tr><td colspan="4" class="muted">Aucune room ouverte.</td></tr>'; return; }
      body.innerHTML = rooms.map(r => {
        const full = r.players >= r.max;
        return '<tr><td class="code" style="font-size:16px;letter-spacing:2px">' + esc(r.code) + '</td>' +
          '<td>' + r.players + '/' + r.max + '</td>' +
          '<td class="muted">' + esc((r.names || []).join(', ') || '—') + '</td>' +
          '<td style="text-align:right">' +
          (full && !NET.connected ? '<span class="muted">complète</span>'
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
  setInterval(() => { if (!NET.connected) refreshRooms(); }, 5000);

  // ------------------------------------------------------------------ état
  const canvas = $('arena'), ctx = canvas.getContext('2d');
  let game = null;                  // { players:{pid:{...}}, bullets:[], winner }
  let keys = { up: false, down: false, left: false, right: false, shoot: false };
  let remoteInputs = {}, hostTimer = null, snapTimer = null, inputTimer = null;
  let inputSeq = 0, gameStarted = false, scoreSubmitted = false;

  const R = 15;

  function freeTiles() {
    const out = [];
    for (let i = 0; i < COLS * ROWS; i++) if (!solidAt(i)) out.push(i);
    return out;
  }

  function spawnPointFor(pid, index) {
    const key = index === 0 ? '@' : index === 1 ? '&' : null;
    if (key && spawns[key] != null) return centerOf(spawns[key]);
    const free = freeTiles();
    const pick = free[Math.floor(index * free.length / Math.max(1, NET.players.length)) % free.length];
    return centerOf(pick);
  }

  function newPlayer(index, total) {
    const p = spawnPointFor(NET.players[index] ? NET.players[index].pid : '', index);
    const angle = index % 2 ? Math.PI : 0;
    return { x: p.x, y: p.y, a: angle, hp: 100, score: 0, lastShot: 0, shield: 0, speed: 0, rapid: 0, dead: 0, sx: p.x, sy: p.y };
  }

  function newGame() {
    const ids = NET.players.map(p => p.pid);
    const g = { players: {}, bullets: [], winner: '' };
    ids.forEach((pid, i) => { g.players[pid] = newPlayer(i, ids.length); });
    return g;
  }

  function syncRoster(roster) {
    if (!game || !NET.isHost) return;
    for (const pid of Object.keys(game.players)) {
      if (!roster.includes(pid)) delete game.players[pid];
    }
    roster.forEach((pid, i) => {
      if (!game.players[pid]) game.players[pid] = newPlayer(i, roster.length);
    });
  }

  function startGame() {
    if (gameStarted) return;
    gameStarted = true;
    game = newGame();
    scoreSubmitted = false; winnerAnnounced = false;
    $('gameCard').classList.remove('hidden');
    $('winner').classList.add('hidden');
    $('chatBox').classList.remove('hidden');
    draw();
    if (NET.isHost) {
      hostTimer = setInterval(hostTick, 50);
      snapTimer = setInterval(sendSnapshot, 200);
      brokenDirty = true; minesDirty = true; bonusDirty = true;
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

  function clamp(v, a, b) { return v < a ? a : v > b ? b : v; }

  function blocked(x, y) {
    const pts = [[x - R, y - R], [x + R, y - R], [x - R, y + R], [x + R, y + R], [x, y]];
    for (const [px, py] of pts) {
      const i = tileOf(px, py);
      if (i < 0 || solidAt(i)) return true;
    }
    return false;
  }

  function moveTank(p, nx, ny) {
    const sx = clamp(nx, R + 2, WW - R - 2), sy = clamp(ny, R + 2, WH - R - 2);
    if (!blocked(sx, p.y)) p.x = sx;
    if (!blocked(p.x, sy)) p.y = sy;
  }

  function applyInput(p, k, pid, now) {
    if (!p || p.dead) return;
    if (k.left) p.a -= 0.09;
    if (k.right) p.a += 0.09;
    const speed = 2.6 * (p.speed > now ? 1.4 : 1);
    const dx = Math.cos(p.a) * speed, dy = Math.sin(p.a) * speed;
    if (k.up) moveTank(p, p.x + dx, p.y + dy);
    if (k.down) moveTank(p, p.x - dx, p.y - dy);
    if (k.shoot && now - (p.lastShot || 0) > ((p.rapid || 0) > now ? 170 : 330)) {
      p.lastShot = now;
      game.bullets.push({
        x: p.x + Math.cos(p.a) * 18, y: p.y + Math.sin(p.a) * 18,
        dx: Math.cos(p.a) * 8, dy: Math.sin(p.a) * 8,
        ox: Math.cos(p.a), oy: Math.sin(p.a),
        owner: pid, life: 140
      });
    }
  }

  function damageBrick(i, by) {
    if (grid[i] !== BRICK) return;
    brickHp[i] -= 1;
    if (brickHp[i] <= 0) { grid[i] = 0; brokenDirty = true; }
    else brokenDirty = true;
  }

  function stepBullet(b, dt) {
    const nx = b.x + b.dx, ny = b.y + b.dy;
    const ix = tileOf(nx, b.y), iy = tileOf(b.x, ny);
    if (ix >= 0 && solidAt(ix)) {
      if (grid[ix] === BRICK) damageBrick(ix, b.owner);
      b.dx = -b.dx; b.life -= 4;
    } else b.x = nx;
    if (iy >= 0 && solidAt(iy)) {
      if (grid[iy] === BRICK) damageBrick(iy, b.owner);
      b.dy = -b.dy; b.life -= 4;
    } else b.y = ny;
    b.life -= 1;
  }

  function hostTick() {
    if (!game || game.winner) return;
    const now = Date.now();
    for (const pid of Object.keys(game.players)) {
      const p = game.players[pid];
      if (p.dead) {
        if (now >= p.dead) { p.dead = 0; p.hp = 100; p.x = p.sx; p.y = p.sy; }
        continue;
      }
      const k = isMe(pid) ? keys : ((remoteInputs[pid] || {}).k || {});
      applyInput(p, k, pid, now);

      // mines
      for (let m = mines.length - 1; m >= 0; m--) {
        const c = centerOf(mines[m]);
        if (Math.hypot(p.x - c.x, p.y - c.y) < 22) {
          mines.splice(m, 1); minesDirty = true;
          hurtPlayer(p, 30);
        }
      }
      // bonus
      for (const b of bonuses) {
        if (!b.up) continue;
        const c = centerOf(b.i);
        if (Math.hypot(p.x - c.x, p.y - c.y) < 22) {
          b.up = false; b.at = now + 18000; bonusDirty = true;
          const kind = b.type === 'mystery'
            ? ['heal', 'shield', 'speed', 'rapid'][Math.floor(Math.random() * 4)]
            : b.type;
          if (kind === 'heal') p.hp = Math.min(100, p.hp + 30);
          else if (kind === 'shield') p.shield = now + 3500;
          else if (kind === 'speed') p.speed = now + 6000;
          else if (kind === 'rapid') p.rapid = now + 7000;
          else if (kind === 'trap') {
            p.hp = Math.max(0, p.hp - 25);
            if (p.hp <= 0) p.dead = now + 1200;
          }
        }
      }
    }
    // obus
    for (const b of game.bullets) stepBullet(b, 1);
    game.bullets = game.bullets.filter(b => b.life > 0 && b.x > 0 && b.x < WW && b.y > 0 && b.y < WH);
    // impacts chars
    for (const b of game.bullets.slice()) {
      for (const pid of Object.keys(game.players)) {
        const p = game.players[pid];
        if (pid === b.owner || p.dead) continue;
        if (Math.hypot(b.x - p.x, b.y - p.y) < 17) {
          game.bullets = game.bullets.filter(x => x !== b);
          if (p.shield > now) { p.shield = 0; }
          else hurtPlayer(p, 20);
          if (p.hp <= 0) {
            const scorer = game.players[b.owner];
            if (scorer) {
              scorer.score += 1;
              if (scorer.score >= WIN_SCORE) { game.winner = b.owner; announceWinner(); }
            }
            p.dead = now + 1200;
          }
          break;
        }
      }
    }
    checkBonuses(now);
    draw();
  }

  function hurtPlayer(p, dmg) { p.hp = Math.max(0, p.hp - dmg); }

  function checkBonuses(now) {
    for (const b of bonuses) {
      if (!b.up && now >= b.at) { b.up = true; bonusDirty = true; }
    }
  }

  function announceWinner() {
    if (winnerAnnounced || !game || !game.winner) return;
    winnerAnnounced = true;
    const nm = nameOf(game.winner) + (isMe(game.winner) ? ' (vous)' : '');
    const scores = Object.values(game.players).map(p => p.score).sort((a, b) => b - a);
    $('winner').textContent = '🏆 ' + nm + ' gagne ' + scores[0] + ' – ' + (scores[1] || 0);
    $('winner').classList.remove('hidden');
    try { if (window.PBGames && PBGames.supportNudge) PBGames.supportNudge(); } catch (e) {}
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
    } catch (e) { log('Score non publié'); }
  }

  function brokenMask() {
    let s = '';
    for (let i = 0; i < grid.length; i++) s += grid[i] === BRICK ? '1' : '0';
    return s;
  }

  function sendSnapshot() {
    if (!game || !NET.isHost) return;
    snapCount++;
    const r2 = o => ({ x: Math.round(o.x), y: Math.round(o.y), a: Math.round(o.a * 100) / 100, hp: o.hp, score: o.score, shield: o.shield, speed: o.speed, rapid: o.rapid, dead: o.dead });
    const players = {};
    for (const pid of Object.keys(game.players)) players[pid] = r2(game.players[pid]);
    const snap = {
      t: 'snap',
      g: {
        players,
        bullets: game.bullets.map(b => ({ x: Math.round(b.x), y: Math.round(b.y), owner: b.owner, life: b.life })),
        winner: game.winner
      }
    };
    if (brokenDirty || snapCount % 25 === 1) { snap.g.brk = brokenMask(); brokenDirty = false; }
    if (minesDirty || snapCount % 25 === 1) { snap.g.mn = mines; minesDirty = false; }
    if (bonusDirty || snapCount % 25 === 1) { snap.g.bo = bonuses.map(b => ({ i: b.i, type: b.type, up: b.up, at: b.at })); bonusDirty = false; }
    NET.post(snap).catch(() => {});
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
    ctx.fillStyle = 'rgba(0,0,0,.35)';
    ctx.beginPath(); ctx.ellipse(3, 4, 16, 16, 0, 0, Math.PI * 2); ctx.fill();
    ctx.rotate(p.a);
    ctx.fillStyle = '#141c17';
    ctx.fillRect(-15, -17, 30, 7); ctx.fillRect(-15, 10, 30, 7);
    ctx.fillStyle = p.shield && p.shield > Date.now() ? '#bae6fd' : color;
    ctx.fillRect(-12, -11, 24, 22);
    ctx.fillStyle = 'rgba(255,255,255,.22)';
    ctx.fillRect(-12, -11, 24, 4);
    ctx.restore();
    ctx.save();
    ctx.translate(p.x, p.y);
    ctx.rotate(p.a);
    ctx.fillStyle = '#1a221d';
    ctx.fillRect(6, -3, 20, 6);
    ctx.restore();
    ctx.fillStyle = mine ? '#fff' : '#e2e8f0';
    ctx.font = (mine ? 'bold ' : '') + '11px system-ui';
    ctx.textAlign = 'center';
    ctx.fillText(label, p.x, p.y + 30);
    if (p.hp < 100) {
      ctx.fillStyle = '#1e293b'; ctx.fillRect(p.x - 18, p.y - 25, 36, 4);
      ctx.fillStyle = p.hp > 30 ? '#4ade80' : '#f87171';
      ctx.fillRect(p.x - 18, p.y - 25, 36 * p.hp / 100, 4);
    }
    if (p.shield && p.shield > Date.now()) {
      ctx.strokeStyle = 'rgba(125,211,252,.8)'; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(p.x, p.y, 20, 0, Math.PI * 2); ctx.stroke();
    }
  }

  function draw() {
    if (!grid) return;
    ctx.fillStyle = '#0d1521';
    ctx.fillRect(0, 0, WW, WH);
    for (let i = 0; i < grid.length; i++) {
      const t = grid[i];
      if (!t) continue;
      const [c, r] = colRow(i), x = c * T, y = r * T;
      if (t === STEEL) {
        ctx.fillStyle = '#596166'; ctx.fillRect(x, y, T, T);
        ctx.fillStyle = '#9aa3a8'; ctx.fillRect(x + 3, y + 3, T - 6, T - 6);
        ctx.fillStyle = 'rgba(255,255,255,.35)'; ctx.fillRect(x + 3, y + 3, T - 6, 3);
        ctx.fillStyle = 'rgba(0,0,0,.25)'; ctx.fillRect(x + 9, y + 9, T - 18, T - 18);
      } else {
        ctx.fillStyle = '#d1ad86'; ctx.fillRect(x, y, T, T);
        ctx.fillStyle = '#a85b3b';
        for (let row = 0; row < 4; row++) {
          const off = row % 2 ? -9 : 0;
          for (let b = 0; b < 3; b++) {
            const bx = x + off + b * 20 + 1;
            const sx = Math.max(bx, x), ex = Math.min(bx + 18, x + T);
            if (ex > sx) ctx.fillRect(sx, y + row * 9 + 1, ex - sx, 8);
          }
        }
        if (brickHp[i] < 2) {
          ctx.strokeStyle = 'rgba(0,0,0,.55)'; ctx.lineWidth = 2;
          ctx.beginPath(); ctx.moveTo(x + 8, y + 5); ctx.lineTo(x + 20, y + 18); ctx.lineTo(x + 14, y + 30); ctx.stroke();
        }
      }
    }
    // mines
    for (const m of mines) {
      const c = centerOf(m);
      ctx.fillStyle = '#22262a'; ctx.beginPath(); ctx.arc(c.x, c.y, 7, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = (Math.floor(Date.now() / 250) % 2) ? '#ff5a3c' : '#ffb347';
      ctx.beginPath(); ctx.arc(c.x, c.y, 3, 0, Math.PI * 2); ctx.fill();
    }
    // bonus
    for (const b of bonuses) {
      if (!b.up) continue;
      const c = centerOf(b.i);
      const LOOK = {
        heal: ['#4ade80', '+'], shield: ['#7dd3fc', '◈'], speed: ['#fbbf24', '»'],
        rapid: ['#f472b6', '≡'], trap: ['#f87171', '✕'], mystery: ['#f7c948', '?']
      };
      const look = LOOK[b.type] || LOOK.mystery;
      ctx.fillStyle = look[0];
      ctx.fillRect(c.x - 9, c.y - 9, 18, 18);
      ctx.fillStyle = '#0b1220';
      ctx.font = 'bold 12px system-ui'; ctx.textAlign = 'center';
      ctx.fillText(look[1], c.x, c.y + 4);
    }
    if (!game) return;
    for (const b of game.bullets) {
      ctx.fillStyle = colorFor(b.owner);
      ctx.globalAlpha = .35; ctx.beginPath(); ctx.arc(b.x, b.y, 9, 0, Math.PI * 2); ctx.fill();
      ctx.globalAlpha = 1; ctx.beginPath(); ctx.arc(b.x, b.y, 4, 0, Math.PI * 2); ctx.fill();
    }
    for (const pid of Object.keys(game.players)) {
      const p = game.players[pid];
      if (p.dead > Date.now()) continue;
      drawTank(p, colorFor(pid), shortName(nameOf(pid)) + (isMe(pid) ? ' (vous)' : ''), isMe(pid));
    }
    renderScores();
  }

  function renderScores() {
    if (!game) return;
    const rows = Object.keys(game.players)
      .map(pid => ({ pid, name: nameOf(pid), score: game.players[pid].score }))
      .sort((a, b) => b.score - a.score);
    $('scoreList').innerHTML = rows.map(r => {
      const npub = npubOf(r.pid);
      return '<span class="s">' + avatarOf(r.pid, 24) +
        '<span class="who"><b>' + esc(shortName(r.name)) + (isMe(r.pid) ? ' (vous)' : '') + '</b>' +
        (npub ? '<span class="npub">' + esc(PBGames.npubShort(npub)) + '</span>' : '') + '</span>' +
        '<b class="pts" style="color:' + colorFor(r.pid) + '">' + r.score + '</b></span>';
    }).join('');
  }

  // ------------------------------------------------------------------ réseau
  NET.start(async (msg, env) => {
    const from = (env && env.pid) || '';
    if (!msg || typeof msg !== 'object') { log(nameOf(from) + ' : ' + msg); return; }
    if (msg.t === 'chat') { log(nameOf(from) + ' : ' + (msg.text || '')); return; }
    if (msg.t === 'authreq') {
      if (msg.for !== NET.pid) return;
      try {
        const ev = await PBGames.signChallenge(msg.nonce, GAME);
        NET.post({ t: 'auth', ev }).catch(() => {});
      } catch (e) { NET.post({ t: 'auth', guest: true }).catch(() => {}); }
      return;
    }
    if (msg.t === 'auth' && NET.isHost) {
      if (msg.ev && from && pendingAuth[from]) {
        const who = await PBGames.verifyChallenge(msg.ev, pendingAuth[from], GAME, 300);
        if (who) {
          peerNames[from] = PBGames.npubShort(who.npub);
          log('Identité vérifiée : ' + peerNames[from]);
          renderPlayers();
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
      if (msg.g.brk && msg.g.brk.length === COLS * ROWS) {
        brickHp = brickHp || new Uint8Array(COLS * ROWS);
        for (let i = 0; i < msg.g.brk.length; i++) {
          grid[i] = msg.g.brk[i] === '1' ? BRICK : (grid[i] === BRICK ? 0 : grid[i]);
        }
      }
      if (msg.g.mn) mines = msg.g.mn;
      if (msg.g.bo) bonuses = msg.g.bo;
      if (!gameStarted) startGame();
      draw();
      if (game.winner && !prevWinner) announceWinner();
      return;
    }
    if (msg.t === 'restart' && !NET.isHost) {
      loadMap(MAP);
      game = newGame();
      scoreSubmitted = false; winnerAnnounced = false;
      $('winner').classList.add('hidden');
      draw();
    }
  }, (players, hostPid) => {
    renderPlayers();
    if (!NET.connected) return;
    if (gameStarted) {
      if (NET.isHost) syncRoster(players.map(p => p.pid));
      else if (game && !game.players[NET.pid]) game = newGame();
    }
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
    if (NET.isHost) {
      for (const p of players) {
        if (p.pid === NET.pid || pendingAuth[p.pid]) continue;
        const nonce = PBGames.randomNonce();
        pendingAuth[p.pid] = nonce;
        NET.post({ t: 'authreq', for: p.pid, nonce }).catch(() => {});
      }
    }
  });

  function startAsHost() {
    [hostTimer, snapTimer, inputTimer].forEach(t => t && clearInterval(t));
    inputTimer = null;
    loadMap(MAP);
    game = newGame();
    gameStarted = true;
    $('gameCard').classList.remove('hidden');
    hostTimer = setInterval(hostTick, 50);
    snapTimer = setInterval(sendSnapshot, 200);
    brokenDirty = true; minesDirty = true; bonusDirty = true;
    sendSnapshot();
    NET.post({ t: 'restart' }).catch(() => {});
    draw();
  }

  let lastRosterSig = '';
  function renderPlayers() {
    const wrap = $('players');
    if (!wrap) return;
    const sig = NET.players.map(p => p.pid + ':' + (p.name || '') + (p.host ? '*' : '')).join('|') + '#' + NET.pid;
    if (sig === lastRosterSig) return;
    lastRosterSig = sig;
    wrap.innerHTML = NET.players.map(p => {
      const name = peerNames[p.pid] || p.name || 'Joueur';
      const npub = p.pubkey ? PBGames.npubShort(PBGames.npubEncode(p.pubkey)) : '';
      const ok = p.pubkey ? ' ✓' : '';
      return '<span class="chip' + (p.pid === NET.pid ? ' me' : '') + '">' +
        PBGames.avatarHtml(p.pubkey || p.pid, { picture: p.picture || '', size: 22 }) +
        '<span class="who"><b>' + (p.host ? '👑 ' : '') + esc(shortName(name)) + ok +
        (p.pid === NET.pid ? ' (vous)' : '') + '</b>' +
        (npub ? '<span class="npub">' + esc(npub) + '</span>' : '') + '</span></span>';
    }).join('');
    $('roomCount').textContent = NET.players.length + '/' + NET.max + ' joueurs';
  }

  // ------------------------------------------------------------------ actions
  async function createRoom() {
    if (!MAPS.length) { setStatus('Cartes en cours de chargement…', 'err'); return; }
    const mapId = ($('mapSel').value || (MAPS[0] && MAPS[0].id));
    try {
      await NET.create(myName, mapId);
      await loadMapById(NET.map || mapId);
      $('roomCode').textContent = NET.room;
      $('roomBox').classList.remove('hidden');
      $('btnLeave').classList.remove('hidden');
      $('btnCreate').disabled = true; $('btnJoin').disabled = true;
      setStatus('Room ' + NET.room + ' créée sur ' + MAP.id + '. En attente de joueurs…');
      renderPlayers();
      if (MAPS.length) startGame();
    } catch (e) { setStatus('Impossible de créer la room.', 'err'); }
  }

  async function joinRoom(codeFromList) {
    const code = (codeFromList || $('joinCode').value || '').trim().toUpperCase();
    try {
      await NET.join(code, myName);
      await loadMapById(NET.map);
      $('roomCode').textContent = NET.room;
      $('roomBox').classList.remove('hidden');
      $('btnLeave').classList.remove('hidden');
      $('btnCreate').disabled = true; $('btnJoin').disabled = true;
      setStatus('Connecté à la room ' + NET.room + ' · ' + (MAP ? MAP.id : ''));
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
    stopGame();
    remoteInputs = {}; peerNames = {}; pendingAuth = {}; inputSeq = 0; lastHost = '';
    $('roomBox').classList.add('hidden');
    $('btnLeave').classList.add('hidden');
    $('btnCreate').disabled = false; $('btnJoin').disabled = false;
    $('chatBox').classList.add('hidden');
    $('players').innerHTML = '';
    setStatus('Déconnecté.');
    refreshRooms();
  }

  window.addEventListener('pagehide', () => {
    if (!NET.connected) return;
    try {
      navigator.sendBeacon('relay.php', new URLSearchParams({ action: 'leave', code: NET.room, pid: NET.pid }));
    } catch (e) {}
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

  document.addEventListener('keydown', e => {
    if ((e.key === 'r' || e.key === 'R') && NET.isHost && game && game.winner) {
      loadMap(MAP);
      game = newGame(); scoreSubmitted = false; winnerAnnounced = false;
      $('winner').classList.add('hidden');
      brokenDirty = true; minesDirty = true; bonusDirty = true;
      sendSnapshot();
      NET.post({ t: 'restart' }).catch(() => {});
    }
  });

  const MAPKEYS = { ArrowUp: 'up', ArrowDown: 'down', ArrowLeft: 'left', ArrowRight: 'right', ' ': 'shoot', w: 'up', s: 'down', a: 'left', d: 'right', W: 'up', S: 'down', A: 'left', D: 'right' };
  document.addEventListener('keydown', e => {
    const k = MAPKEYS[e.key];
    if (!k) return;
    if (e.key.startsWith('Arrow') || e.key === ' ') e.preventDefault();
    if (!keys[k]) { keys[k] = true; if (!NET.isHost) sendInput(); }
  });
  document.addEventListener('keyup', e => {
    const k = MAPKEYS[e.key];
    if (!k) return;
    if (keys[k]) { keys[k] = false; if (!NET.isHost) sendInput(); }
  });

  // Diagnostic local
  window.__mt = {
    get game() { return game; },
    get players() { return NET.players; },
    get room() { return NET.room; },
    get pid() { return NET.pid; },
    get isHost() { return NET.isHost; },
    get map() { return MAP ? MAP.id : ''; },
    get grid() { return grid; },
    get mines() { return mines; },
    get bonuses() { return bonuses; },
    get keys() { return keys; },
    get verified() { return peerNames; },
    loadMap, newGame, startGame, sendSnapshot
  };
})();
</script>
</body>
</html>
