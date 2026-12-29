// Salon multijoueur : création / join d'un salon via PBGames.Net, liste des salons,
// authentification NOSTR par défi signé (hôte vérificateur), lancement de la partie.

import { RIICHI_LEVELS } from './riichi-game.js';

const $ = (id) => document.getElementById(id);

function esc(v) {
  return String(v == null ? '' : v).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

function pb() {
  return (typeof window !== 'undefined' && window.PBGames) ? window.PBGames : null;
}

export class MultiLobbyController {
  constructor(app) {
    this.app = app;
    this.net = null;
    this.roomCode = '';
    this.players = [];
    this.hostPid = '';
    this.myPid = '';
    this.verified = {};
    this.challenged = new Set();
    this.authNonce = '';
    this.signing = false;
    this.handoff = false;
    this.destroyed = false;
    this.roomsTimer = null;

    this._onCreate = () => this.createRoom();
    this._onJoin = () => this.joinRoom($('multiCodeInput').value);
    this._onLeave = () => this.leaveRoom();
    this._onStart = () => this.startGame();
    this._onRefresh = () => this.refreshRooms();
    this._onCodeKey = (e) => { if (e.key === 'Enter') this.joinRoom($('multiCodeInput').value); };
  }

  start() {
    $('btnCreateRoom').addEventListener('click', this._onCreate);
    $('btnJoinRoom').addEventListener('click', this._onJoin);
    $('btnLeaveRoom').addEventListener('click', this._onLeave);
    $('btnStartOnline').addEventListener('click', this._onStart);
    $('btnRefreshRooms').addEventListener('click', this._onRefresh);
    $('multiCodeInput').addEventListener('keydown', this._onCodeKey);
    $('multiCodeInput').value = '';
    $('multiEntry').classList.remove('hidden');
    $('multiRoom').classList.add('hidden');
    $('multiStatus').textContent = '';
    this.renderIdentity();
    this.refreshRooms();
    if (this.roomsTimer) clearInterval(this.roomsTimer);
    this.roomsTimer = setInterval(() => {
      if (!this.destroyed && !this.net) this.refreshRooms();
    }, 5000);
  }

  displayName() {
    const P = pb();
    let prof = null;
    try { prof = P && P.profile ? P.profile() : null; } catch (e) { prof = null; }
    if (prof && prof.name) return String(prof.name).slice(0, 20);
    return 'Joueur' + Math.floor(100 + Math.random() * 900);
  }

  renderIdentity() {
    const el = $('multiIdBadge');
    if (!el) return;
    const P = pb();
    if (!P) { el.textContent = '👤 SDK absent'; return; }
    let prof = null;
    try { prof = P.profile ? P.profile() : null; } catch (e) { prof = null; }
    if (prof && (prof.pubkey || prof.name)) {
      const av = P.avatarHtml ? P.avatarHtml(prof.pubkey || prof.name, { picture: prof.picture || '', size: 22 }) : '';
      el.innerHTML = av + ' <span>' + esc(prof.name || 'Joueur') + '</span>';
    } else {
      el.textContent = '👤 Invité';
    }
  }

  isHost() {
    return !!(this.net && this.net.isHost);
  }

  // ------------------------------------------------------------------ salons ouverts
  async refreshRooms() {
    const box = $('multiRoomsList');
    if (!box || this.destroyed) return;
    const P = pb();
    if (!P || !P.Net) {
      box.innerHTML = '<div class="lb-loading">SDK PB Games indisponible.</div>';
      return;
    }
    try {
      const net = P.Net({ api: 'relay.php', pollMs: 160 });
      const rooms = await net.list();
      if (this.destroyed) return;
      if (!rooms || !rooms.length) {
        box.innerHTML = '<div class="lb-loading">Aucun salon ouvert pour le moment.<br><span>Créez-en un et partagez son code à vos amis !</span></div>';
        return;
      }
      box.innerHTML = '';
      for (const r of rooms.slice(0, 8)) {
        const row = document.createElement('div');
        row.className = 'multi-room-item';
        const full = Number(r.players) >= Number(r.max || 4);
        row.innerHTML =
          `<span class="code">${esc(r.code)}</span>` +
          `<span class="names">${esc((r.names || []).join(', ') || 'Joueurs')}</span>` +
          `<span class="mp-tag">${r.players}/${r.max || 4}</span>`;
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'btn small';
        btn.textContent = full ? 'Complet' : 'Rejoindre';
        btn.disabled = full;
        btn.addEventListener('click', () => {
          this.app.audio.playSfx('ui');
          $('multiCodeInput').value = r.code;
          this.joinRoom(r.code);
        });
        row.appendChild(btn);
        box.appendChild(row);
      }
    } catch (e) {
      if (!this.destroyed) box.innerHTML = '<div class="lb-loading">Salons indisponibles (le relais PHP répond-il ?).</div>';
    }
  }

  // ------------------------------------------------------------------ créer / rejoindre
  async createRoom() {
    const P = pb();
    if (!P || !P.Net) { this.app.showToast('SDK PB Games indisponible.'); return; }
    if (this.net) await this.leaveRoom(true);
    try {
      this.app.audio.playSfx('ui');
      const name = this.displayName();
      this.net = P.Net({ api: 'relay.php', pollMs: 160, name });
      await this.net.create(name);
      this.roomCode = this.net.room;
      this.enterRoom();
    } catch (e) {
      this.net = null;
      this.app.showToast('Impossible de créer le salon (' + (e && e.message ? e.message : e) + ').', 3000);
    }
  }

  async joinRoom(codeRaw) {
    const P = pb();
    if (!P || !P.Net) { this.app.showToast('SDK PB Games indisponible.'); return; }
    const code = String(codeRaw || '').trim().toUpperCase();
    if (!/^[A-Z0-9]{6}$/.test(code)) { this.app.showToast('Code de salon invalide (6 caractères).'); this.app.audio.playSfx('error'); return; }
    if (this.net) await this.leaveRoom(true);
    try {
      this.app.audio.playSfx('ui');
      const name = this.displayName();
      this.net = P.Net({ api: 'relay.php', pollMs: 160, name });
      await this.net.join(code, name);
      this.roomCode = this.net.room;
      $('multiCodeInput').value = '';
      this.enterRoom();
    } catch (e) {
      this.net = null;
      const msg = e && e.code === 'full' ? 'Salon complet (4 joueurs max).' : e && e.code === 'not_found' ? 'Salon introuvable.' : 'Impossible de rejoindre le salon.';
      this.app.showToast(msg);
      this.app.audio.playSfx('error');
    }
  }

  enterRoom() {
    if (this.roomsTimer) { clearInterval(this.roomsTimer); this.roomsTimer = null; }
    $('multiEntry').classList.add('hidden');
    $('multiRoom').classList.remove('hidden');
    this.authNonce = '';
    this.challenged = new Set();
    this.verified = {};
    this.handoff = false;
    $('multiCode').textContent = this.roomCode;
    this.updateRoster(this.net.players || [], this.net.host || '', this.net.pid || '', this.net.max || 4);
    this.net.start(
      (msg, env) => this.onMessage(msg, env),
      (players, host, myPid, max) => this.updateRoster(players, host, myPid, max)
    );
  }

  // ------------------------------------------------------------------ roster & auth
  updateRoster(players, host, myPid, max) {
    if (this.destroyed) return;
    this.players = players || [];
    this.hostPid = host || '';
    this.myPid = myPid || '';
    this.updateRoomUI();
    if (this.isHost()) this.challengeNewPlayers();
  }

  challengeNewPlayers() {
    const P = pb();
    if (!P || !P.randomNonce) return;
    if (!this.authNonce) this.authNonce = P.randomNonce();
    const fresh = this.players.filter((p) => p.pid !== this.myPid && !this.challenged.has(p.pid));
    if (!fresh.length) return;
    for (const p of fresh) this.challenged.add(p.pid);
    this.net.post({ t: 'authreq', game: 'mahjong', nonce: this.authNonce }).catch(() => {});
  }

  onMessage(msg, env) {
    if (this.destroyed || !msg || typeof msg !== 'object' || this.handoff) return;
    const P = pb();
    if (msg.t === 'authreq') {
      // invité : signer le défi
      if (this.signing) return;
      this.signing = true;
      (async () => {
        try {
          if (P && P.signChallenge) {
            const ev = await P.signChallenge(msg.nonce, 'mahjong');
            await this.net.post({ t: 'auth', ev });
          } else {
            await this.net.post({ t: 'auth', guest: true });
          }
        } catch (e) {
          try { await this.net.post({ t: 'auth', guest: true }); } catch (e2) { /* ignore */ }
        } finally {
          this.signing = false;
        }
      })();
    } else if (msg.t === 'auth') {
      // hôte : vérifier la signature
      const pid = env && env.pid;
      if (!pid || !this.isHost()) return;
      (async () => {
        let label = 'invité';
        let ok = false;
        if (msg.ev && P && P.verifyChallenge) {
          try {
            const res = await P.verifyChallenge(msg.ev, this.authNonce, 'mahjong', 300);
            if (res && res.pubkey) {
              ok = true;
              label = res.npub && P.npubShort ? P.npubShort(res.npub) : 'NOSTR ✓';
            }
          } catch (e) { /* invalide */ }
        }
        this.verified[pid] = { label, ok };
        this.updateRoomUI();
        this.net.post({ t: 'verified', pid, label, ok }).catch(() => {});
      })();
    } else if (msg.t === 'verified') {
      if (msg.pid) {
        this.verified[msg.pid] = { label: msg.label || 'invité', ok: !!msg.ok };
        this.updateRoomUI();
      }
    } else if (msg.t === 'start') {
      if (!this.isHost() && Array.isArray(msg.seats) && msg.seats.some((s) => s.pid === this.myPid)) {
        this.startAsGuest(msg.seats);
      }
    }
  }

  // ------------------------------------------------------------------ affichage salon
  updateRoomUI() {
    if (this.destroyed) return;
    const box = $('multiPlayers');
    if (!box) return;
    const byPid = new Map(this.players.map((p) => [p.pid, p]));
    const order = [];
    if (this.hostPid && byPid.has(this.hostPid)) order.push(byPid.get(this.hostPid));
    for (const p of this.players) if (p.pid !== this.hostPid) order.push(p);
    while (order.length < 4) order.push(null);
    box.innerHTML = '';
    const P = pb();
    order.forEach((p, idx) => {
      const div = document.createElement('div');
      div.className = 'multi-player' + (p ? '' : ' empty') + (p && p.pid === this.myPid ? ' me' : '');
      if (!p) {
        div.innerHTML = `<span>Siège ${idx + 1} · en attente…</span>`;
      } else {
        const av = P && P.avatarHtml ? P.avatarHtml(p.pubkey || p.name || ('j' + idx), { picture: p.picture || '', size: 24 }) : '';
        const v = this.verified[p.pid];
        const tags = [];
        if (p.pid === this.hostPid || p.host) tags.push('<span class="mp-tag host">Hôte</span>');
        if (v) tags.push(`<span class="mp-tag ${v.ok ? 'ok' : ''}">${esc(v.label)}</span>`);
        else if (p.pubkey) tags.push('<span class="mp-tag">NOSTR</span>');
        div.innerHTML = av + `<span class="mp-name">${esc(p.name || 'Joueur')}${p.pid === this.myPid ? ' (vous)' : ''}</span>` + tags.join('');
      }
      box.appendChild(div);
    });
    const n = this.players.length;
    const host = this.isHost();
    const status = $('multiStatus');
    const wait = $('multiWait');
    const startBtn = $('btnStartOnline');
    if (n < 4) {
      status.textContent = `${n}/4 joueurs dans le salon — partage le code ${this.roomCode} à tes amis.`;
    } else if (!host) {
      status.textContent = '4/4 joueurs — en attente du lancement par l’hôte.';
    } else {
      status.textContent = '4/4 joueurs — tout le monde est prêt, lance la partie !';
    }
    startBtn.disabled = !(host && n === 4);
    startBtn.textContent = host ? '▶️ Lancer la partie' : '⏳ En attente de l’hôte';
    if (wait) wait.textContent = host ? (n === 4 ? 'La partie démarre en Riichi 4 joueurs.' : 'Il faut 4 joueurs pour lancer la partie.') : 'L’hôte lance la partie quand tout le monde est là.';
  }

  // ------------------------------------------------------------------ lancement
  seatsFromRoster() {
    const byPid = new Map(this.players.map((p) => [p.pid, p]));
    const host = byPid.get(this.hostPid) || this.players.find((p) => p.host) || this.players[0];
    const others = this.players.filter((p) => p.pid !== host.pid);
    return [host].concat(others).map((p, idx) => ({
      pid: p.pid,
      name: p.name || ('Joueur ' + (idx + 1)),
      pubkey: p.pubkey || '',
      picture: p.picture || '',
      host: idx === 0,
    }));
  }

  handoffNet() {
    const net = this.net;
    this.handoff = true;
    this.net = null;
    if (net) net.stop();
    return net;
  }

  async startGame() {
    if (!this.isHost() || this.players.length !== 4) return;
    const seats = this.seatsFromRoster();
    if (seats.length !== 4 || seats.some((s) => !s.pid)) { this.app.showToast('Il faut 4 joueurs pour lancer la partie.'); return; }
    this.app.audio.playSfx('ui');
    const net = this.net;
    try {
      await net.post({ t: 'start', game: 'mahjong', seats, roomCode: this.roomCode, hostPid: this.myPid });
    } catch (e) { this.app.showToast('Impossible de lancer la partie (réseau).'); return; }
    if (this.destroyed || this.handoff) return;
    const handed = this.handoffNet();
    this.app.startOnlineGame({ net: handed, seats, mySeat: 0, isHost: true, roomCode: this.roomCode });
  }

  startAsGuest(seats) {
    const mySeat = seats.findIndex((s) => s.pid === this.myPid);
    if (mySeat < 0) return;
    const net = this.handoffNet();
    this.app.startOnlineGame({ net, seats, mySeat, isHost: false, roomCode: this.roomCode || '' });
  }

  // ------------------------------------------------------------------ quitter
  async leaveRoom(silent) {
    const net = this.net;
    this.net = null;
    this.roomCode = '';
    this.players = [];
    this.hostPid = '';
    this.verified = {};
    this.challenged = new Set();
    this.authNonce = '';
    if (net) {
      net.stop();
      try { await net.leave(); } catch (e) { /* ignore */ }
    }
    if (!this.destroyed) {
      $('multiEntry').classList.remove('hidden');
      $('multiRoom').classList.add('hidden');
      if (!silent) this.app.audio.playSfx('ui');
      this.refreshRooms();
      if (!this.roomsTimer) {
        this.roomsTimer = setInterval(() => {
          if (!this.destroyed && !this.net) this.refreshRooms();
        }, 5000);
      }
    }
  }

  destroy() {
    if (this.destroyed) return;
    this.destroyed = true;
    if (this.roomsTimer) { clearInterval(this.roomsTimer); this.roomsTimer = null; }
    $('btnCreateRoom').removeEventListener('click', this._onCreate);
    $('btnJoinRoom').removeEventListener('click', this._onJoin);
    $('btnLeaveRoom').removeEventListener('click', this._onLeave);
    $('btnStartOnline').removeEventListener('click', this._onStart);
    $('btnRefreshRooms').removeEventListener('click', this._onRefresh);
    $('multiCodeInput').removeEventListener('keydown', this._onCodeKey);
    if (this.net && !this.handoff) {
      try { this.net.stop(); this.net.leave().catch(() => {}); } catch (e) { /* ignore */ }
    }
    this.net = null;
  }
}
