/* Private Browser — PB Games SDK (partagé par tous les jeux)
 *
 * SPDX-License-Identifier: MIT
 * Copyright (c) 2026 ProAppli contributors — voir LICENSE-MIT
 *
 * Fournit, sans dépendance externe :
 *   - auth   : identité Nostr (NIP-07 / pont Private Browser), challenge/réponse
 *   - rooms  : création / connexion de rooms (signal.php)
 *   - net    : transport abstrait (relais PHP par défaut, polling)
 *   - scores : envoi et lecture de scores signés + vérification Schnorr BIP-340
 *
 * Aucun compte, aucune télémétrie. Les scores sont signés par le joueur ;
 * le serveur ne fait que stocker, la vérification se fait dans le navigateur.
 */
(function () {
  'use strict';

  // ------------------------------------------------------------------ bech32
  const CHARSET = 'qpzry9x8gf2tvdw0s3jn54khce6mua7l';
  function bech32Polymod(values) {
    const GEN = [0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3];
    let chk = 1;
    for (const v of values) {
      const b = chk >> 25;
      chk = ((chk & 0x1ffffff) << 5) ^ v;
      for (let i = 0; i < 5; i++) if ((b >> i) & 1) chk ^= GEN[i];
    }
    return chk;
  }
  function bech32HrpExpand(hrp) {
    const out = [];
    for (const c of hrp) out.push(c.charCodeAt(0) >> 5);
    out.push(0);
    for (const c of hrp) out.push(c.charCodeAt(0) & 31);
    return out;
  }
  function convertBits(data, from, to, pad) {
    let acc = 0, bits = 0, out = [];
    const maxv = (1 << to) - 1;
    for (let v of data) {
      acc = (acc << from) | v;
      bits += from;
      while (bits >= to) { bits -= to; out.push((acc >> bits) & maxv); }
    }
    if (pad) { if (bits > 0) out.push((acc << (to - bits)) & maxv); }
    else if (bits >= from || ((acc << (to - bits)) & maxv)) throw new Error('bech32 padding');
    return out;
  }
  function hexToBytes(hex) {
    const a = new Uint8Array(hex.length >> 1);
    for (let i = 0; i < a.length; i++) a[i] = parseInt(hex.slice(i * 2, i * 2 + 2), 16);
    return a;
  }
  function bytesToHex(b) {
    let s = '';
    for (const x of b) s += x.toString(16).padStart(2, '0');
    return s;
  }
  function npubEncode(pubhex) {
    try {
      const data = convertBits(hexToBytes(pubhex), 8, 5, true);
      const hrp = 'npub';
      const values = bech32HrpExpand(hrp).concat(data).concat([0, 0, 0, 0, 0, 0]);
      const pm = bech32Polymod(values) ^ 1;
      const chk = [];
      for (let i = 0; i < 6; i++) chk.push((pm >> (5 * (5 - i))) & 31);
      return hrp + '1' + data.concat(chk).map(x => CHARSET[x]).join('');
    } catch (e) { return ''; }
  }
  function npubShort(npub) {
    if (!npub || npub.length < 16) return npub || '';
    return npub.slice(0, 10) + '…' + npub.slice(-4);
  }

  // ------------------------------------------------------- SHA-256 (sync)
  const SHA_K = new Uint32Array([
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2
  ]);
  function rotr(x, n) { return ((x >>> n) | (x << (32 - n))) >>> 0; }
  function sha256(bytes) {
    const H = new Uint32Array([0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19]);
    const len = bytes.length;
    const blocks = Math.ceil((len + 9) / 64);
    const padded = new Uint8Array(blocks * 64);
    padded.set(bytes);
    padded[len] = 0x80;
    const dv = new DataView(padded.buffer);
    const bits = len * 8;
    dv.setUint32(blocks * 64 - 8, Math.floor(bits / 4294967296));
    dv.setUint32(blocks * 64 - 4, bits >>> 0);
    const w = new Uint32Array(64);
    for (let i = 0; i < blocks; i++) {
      const off = i * 64;
      for (let t = 0; t < 16; t++) w[t] = dv.getUint32(off + t * 4);
      for (let t = 16; t < 64; t++) {
        const s0 = rotr(w[t - 15], 7) ^ rotr(w[t - 15], 18) ^ (w[t - 15] >>> 3);
        const s1 = rotr(w[t - 2], 17) ^ rotr(w[t - 2], 19) ^ (w[t - 2] >>> 10);
        w[t] = (w[t - 16] + s0 + w[t - 7] + s1) >>> 0;
      }
      let a = H[0], b = H[1], c = H[2], d = H[3], e = H[4], f = H[5], g = H[6], h = H[7];
      for (let t = 0; t < 64; t++) {
        const S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
        const ch = (e & f) ^ (~e & g);
        const t1 = (h + S1 + ch + SHA_K[t] + w[t]) >>> 0;
        const S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
        const maj = (a & b) ^ (a & c) ^ (b & c);
        const t2 = (S0 + maj) >>> 0;
        h = g; g = f; f = e; e = (d + t1) >>> 0;
        d = c; c = b; b = a; a = (t1 + t2) >>> 0;
      }
      H[0] = (H[0] + a) >>> 0; H[1] = (H[1] + b) >>> 0; H[2] = (H[2] + c) >>> 0; H[3] = (H[3] + d) >>> 0;
      H[4] = (H[4] + e) >>> 0; H[5] = (H[5] + f) >>> 0; H[6] = (H[6] + g) >>> 0; H[7] = (H[7] + h) >>> 0;
    }
    const out = new Uint8Array(32);
    const odv = new DataView(out.buffer);
    for (let i = 0; i < 8; i++) odv.setUint32(i * 4, H[i]);
    return out;
  }
  function concatBytes(list) {
    let n = 0;
    for (const a of list) n += a.length;
    const out = new Uint8Array(n);
    let off = 0;
    for (const a of list) { out.set(a, off); off += a.length; }
    return out;
  }
  function taggedPrefix(name) {
    const h = sha256(new TextEncoder().encode(name));
    return concatBytes([h, h]);
  }
  const CHALLENGE_PREFIX = taggedPrefix('BIP0340/challenge');

  // ------------------------------------------------- secp256k1 / BIP-340
  const P = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2Fn;
  const N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141n;
  const GX = 0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798n;
  const GY = 0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8n;
  const G = [GX, GY];

  function mod(a, m) { const r = a % m; return r >= 0n ? r : r + m; }
  function inv(a, m) {
    let oldR = mod(a, m), r = m, oldS = 1n, s = 0n;
    while (r !== 0n) {
      const q = oldR / r;
      const t = oldR - q * r; oldR = r; r = t;
      const u = oldS - q * s; oldS = s; s = u;
    }
    if (oldR !== 1n) throw new Error('not invertible');
    return mod(oldS, m);
  }
  function powMod(b, e, m) { let r = 1n; b = mod(b, m); while (e > 0n) { if (e & 1n) r = r * b % m; b = b * b % m; e >>= 1n; } return r; }
  function ptAdd(p, q) {
    if (!p) return q;
    if (!q) return p;
    if (p[0] === q[0]) {
      if (mod(p[1] + q[1], P) === 0n) return null;
      const l = mod(3n * p[0] * p[0] * inv(2n * p[1], P), P);
      const x = mod(l * l - 2n * p[0], P);
      return [x, mod(l * (p[0] - x) - p[1], P)];
    }
    const l = mod((q[1] - p[1]) * inv(q[0] - p[0], P), P);
    const x = mod(l * l - p[0] - q[0], P);
    return [x, mod(l * (p[0] - x) - p[1], P)];
  }
  function ptMul(k, p) {
    let r = null, addend = p, e = k;
    while (e > 0n) { if (e & 1n) r = ptAdd(r, addend); addend = ptAdd(addend, addend); e >>= 1n; }
    return r;
  }
  function liftX(x) {
    if (x >= P) return null;
    const c = mod(x * x * x + 7n, P);
    const y = powMod(c, (P + 1n) / 4n, P);
    if (mod(y * y, P) !== c) return null;
    return [x, (y & 1n) === 0n ? y : P - y];
  }
  function bigFromBytes(b) { let v = 0n; for (const x of b) v = (v << 8n) | BigInt(x); return v; }
  function schnorrVerify(pubHex, msgHex, sigHex) {
    try {
      if (!pubHex || pubHex.length !== 64 || !sigHex || sigHex.length !== 128) return false;
      if (!msgHex || msgHex.length !== 64) return false;
      const pkBytes = hexToBytes(pubHex);
      const pk = liftX(bigFromBytes(pkBytes));
      if (!pk) return false;
      const rxBytes = hexToBytes(sigHex.slice(0, 64));
      const s = bigFromBytes(hexToBytes(sigHex.slice(64)));
      if (s >= N) return false;
      if (bigFromBytes(rxBytes) >= P) return false;
      const e = mod(bigFromBytes(sha256(concatBytes([CHALLENGE_PREFIX, rxBytes, pkBytes, hexToBytes(msgHex)]))), N);
      const R = ptAdd(ptMul(s, G), ptMul(mod(N - e, N), pk));
      if (!R) return false;
      if (R[1] & 1n) return false;
      return R[0] === bigFromBytes(rxBytes);
    } catch (e) { return false; }
  }

  // ------------------------------------------------------------ event utils
  function sha256Hex(text) {
    return bytesToHex(sha256(new TextEncoder().encode(text)));
  }
  function eventSerial(ev) {
    return JSON.stringify([0, ev.pubkey, ev.created_at, ev.kind, ev.tags || [], ev.content || '']);
  }
  function eventId(ev) { return sha256Hex(eventSerial(ev)); }

  const V_CACHE_KEY = 'pbgames.verified.v1';
  function readCache() {
    try { return JSON.parse(localStorage.getItem(V_CACHE_KEY) || '{}'); } catch (e) { return {}; }
  }
  function writeCache(c) {
    try {
      const keys = Object.keys(c);
      if (keys.length > 800) for (const k of keys.slice(0, keys.length - 800)) delete c[k];
      localStorage.setItem(V_CACHE_KEY, JSON.stringify(c));
    } catch (e) { /* quota */ }
  }

  async function verifyEvent(ev) {
    if (!ev || !ev.pubkey || !ev.sig || !ev.id) return false;
    const cache = readCache();
    if (cache[ev.id] === 1) return true;
    const id = eventId(ev);
    if (id !== ev.id) return false;
    const ok = schnorrVerify(ev.pubkey, id, ev.sig);
    if (ok) { cache[ev.id] = 1; writeCache(cache); }
    return ok;
  }

  // ------------------------------------------------------------------ auth
  function hasSigner() { return !!(window.nostr && typeof window.nostr.signEvent === 'function'); }

  async function who() {
    const out = { pubkey: '', npub: '', name: window.__pb_identity_name || '', signer: hasSigner() };
    try {
      if (out.signer) out.pubkey = await window.nostr.getPublicKey();
      else if (window.__pb_nostr_pubkey_hex) out.pubkey = window.__pb_nostr_pubkey_hex;
    } catch (e) { /* pas de clé */ }
    if (out.pubkey) out.npub = npubEncode(out.pubkey);
    return out;
  }

  function randomNonce() {
    const b = new Uint8Array(16);
    crypto.getRandomValues(b);
    return bytesToHex(b);
  }

  async function signChallenge(nonce, game) {
    if (!hasSigner()) throw new Error('signer_unavailable');
    return await window.nostr.signEvent({
      kind: 22242,
      created_at: Math.floor(Date.now() / 1000),
      tags: [['challenge', nonce], ['game', game || 'pbgames']],
      content: 'pbgames-auth'
    });
  }

  async function verifyChallenge(ev, nonce, game, maxAgeSec) {
    if (!ev || Number(ev.kind) !== 22242) return null;
    const tags = ev.tags || [];
    const has = (name, value) => tags.some(t => Array.isArray(t) && t[0] === name && (value === undefined || t[1] === value));
    if (!has('challenge', nonce)) return null;
    if (game && !has('game', game)) return null;
    const now = Math.floor(Date.now() / 1000);
    const age = Math.abs(now - Number(ev.created_at || 0));
    if (age > (maxAgeSec || 300)) return null;
    if (!(await verifyEvent(ev))) return null;
    return { pubkey: ev.pubkey, npub: npubEncode(ev.pubkey) };
  }

  // ------------------------------------------------------------------ net
  // Rooms multi-joueurs (jusqu'à 6) + relais de messages, en polling PHP.
  function makeNet(opts) {
    const cfg = Object.assign({ api: 'relay.php', pollMs: 110, name: '' }, opts || {});
    let room = '', pid = '', host = '', players = [], max = 6, mapId = '', lastId = 0, timer = null;
    let onMessage = null, onRoster = null;

    function newPid() {
      const b = new Uint8Array(8);
      crypto.getRandomValues(b);
      return bytesToHex(b);
    }

    async function api(action, params) {
      const body = new URLSearchParams(Object.assign({ action }, params || {}));
      let res;
      try {
        res = await fetch(cfg.api, { method: 'POST', body, cache: 'no-store' });
      } catch (e) {
        return { ok: false, error: 'network' };
      }
      let data = null;
      try { data = await res.json(); } catch (e) { return { ok: false, error: 'bad_json', status: res.status }; }
      if (!data || typeof data !== 'object') data = { ok: false, error: 'bad_payload' };
      data.status = res.status;
      return data;
    }

    function setRoster(res) {
      if (Array.isArray(res.players)) players = res.players;
      if (typeof res.host === 'string') host = res.host;
      if (typeof res.map === 'string' && res.map) mapId = res.map;
      if (res.max) max = Number(res.max) || max;
      if (onRoster) onRoster(players, host, pid, max);
    }

    const net = {
      get room() { return room; },
      get pid() { return pid; },
      get players() { return players; },
      get host() { return host; },
      get max() { return max; },
      get isHost() { return !!pid && host === pid; },
      get map() { return mapId; },
      get me() { return players.find(p => p.pid === pid) || null; },
      get connected() { return !!room; },

      async create(name, map) {
        pid = pid || newPid();
        const prof = profile();
        const r = await api('create', { pid, name: name || cfg.name, map: map || '',
          pubkey: prof.pubkey || '', picture: prof.picture || '' });
        if (!r.ok) throw new Error(r.error || 'create_failed');
        room = r.code;
        lastId = 0;
        setRoster(r);
        return room;
      },

      async join(code, name) {
        const c = String(code || '').trim().toUpperCase();
        if (!/^[A-Z0-9]{6}$/.test(c)) throw new Error('bad_code');
        pid = pid || newPid();
        const prof = profile();
        const r = await api('join', { code: c, pid, name: name || cfg.name,
          pubkey: prof.pubkey || '', picture: prof.picture || '' });
        if (!r.ok) {
          const err = new Error(r.error || 'join_failed');
          err.code = r.error;
          throw err;
        }
        room = c;
        lastId = 0;
        setRoster(r);
        return room;
      },

      async post(payload) {
        if (!room) return null;
        const data = typeof payload === 'string' ? payload : JSON.stringify(payload);
        return await api('post', { code: room, pid, data });
      },

      async pollOnce() {
        if (!room) return null;
        const r = await api('poll', { code: room, pid, since: String(lastId) });
        if (!r.ok) {
          if (r.error === 'room_gone') {
            room = ''; players = []; host = ''; net.stop();
            if (onRoster) onRoster([], '', pid, max);
          }
          return r;
        }
        for (const m of (r.messages || [])) {
          const id = Number(m.id) || 0;
          if (id > lastId) lastId = id;
          let msg = m.data;
          try { msg = JSON.parse(m.data); } catch (e) { /* texte brut */ }
          if (onMessage) onMessage(msg, m);
        }
        setRoster(r);
        return r;
      },

      start(handler, rosterHandler) {
        onMessage = handler || null;
        onRoster = rosterHandler || null;
        if (timer) clearInterval(timer);
        timer = setInterval(() => { net.pollOnce().catch(() => {}); }, cfg.pollMs);
        net.pollOnce().catch(() => {});
      },

      stop() {
        if (timer) clearInterval(timer);
        timer = null;
        onMessage = null;
        onRoster = null;
      },

      async leave() {
        net.stop();
        if (room) { await api('leave', { code: room, pid }).catch(() => {}); }
        room = ''; players = []; host = ''; lastId = 0;
      },

      async list() {
        const r = await api('list');
        return (r && r.rooms) || [];
      }
    };
    return net;
  }

  // --------------------------------------------------------------- scores
  function makeScores(opts) {
    const cfg = Object.assign({ endpoint: scoresEndpoint() }, opts || {});

    async function post(ev) {
      const q = new URLSearchParams({ action: 'post', event: JSON.stringify(ev) });
      const res = await fetch(cfg.endpoint + '?' + q.toString(), { cache: 'no-store' });
      try { return await res.json(); } catch (e) { return { ok: false, error: 'bad_json' }; }
    }

    const scores = {
      async submit(game, score, extra) {
        if (!hasSigner()) throw new Error('signer_unavailable');
        const content = Object.assign({ game, score: Number(score) }, extra || {});
        const prof = profile();
        const name = String(prof.name || window.__pb_identity_name || '').slice(0, 40);
        const pic = String(prof.picture || '');
        const tags = [['d', game], ['game', game]];
        if (name) tags.push(['name', name]);
        if (/^https?:\/\//i.test(pic)) tags.push(['picture', pic.slice(0, 300)]);
        if (extra && extra.pack) tags.push(['pack', String(extra.pack).slice(0, 60)]);
        const ev = {
          kind: 30078,
          created_at: Math.floor(Date.now() / 1000),
          tags,
          content: JSON.stringify(content)
        };
        const signed = await window.nostr.signEvent(ev);
        if (!signed || !signed.sig) throw new Error('sign_failed');
        return await post(signed);
      },
      async list(game, limit) {
        const q = new URLSearchParams({ action: 'list', game, limit: String(limit || 200) });
        const res = await fetch(cfg.endpoint + '?' + q.toString(), { cache: 'no-store' });
        let data = null;
        try { data = await res.json(); } catch (e) { return []; }
        return (data && data.events) || [];
      },
      async top(game, opts2) {
        const o = Object.assign({ limit: 200, best: 5, pack: '' }, opts2 || {});
        const events = await scores.list(game, o.limit);
        const byPub = new Map();
        for (const ev of events) {
          if (!ev || ev.kind !== 30078) continue;
          let content = null;
          try { content = JSON.parse(ev.content || '{}'); } catch (e) { continue; }
          if (!content || content.game !== game) continue;
          if (o.pack) {
            const pt = (ev.tags || []).find(t => Array.isArray(t) && t[0] === 'pack');
            const ep = content.pack || (pt && pt[1]) || '';
            if (ep !== o.pack) continue;
          }
          const score = Number(content.score);
          if (!isFinite(score) || score < 0) continue;
          if (!(await verifyEvent(ev))) continue;
          const nameTag = (ev.tags || []).find(t => Array.isArray(t) && t[0] === 'name');
          const name = (nameTag && nameTag[1]) || '';
          const picTag = (ev.tags || []).find(t => Array.isArray(t) && t[0] === 'picture');
          const picture = (picTag && /^https?:\/\//i.test(picTag[1] || '') && picTag[1]) || '';
          const cur = byPub.get(ev.pubkey);
          if (!cur || score > cur.score) {
            byPub.set(ev.pubkey, {
              pubkey: ev.pubkey,
              npub: npubEncode(ev.pubkey),
              name,
              picture,
              score,
              at: ev.created_at,
              verified: true
            });
          }
        }
        return Array.from(byPub.values()).sort((a, b) => b.score - a.score).slice(0, o.best);
      }
    };
    return scores;
  }


  // ---------------------------------------------------------------- avatars
  // Avatars générés localement (aucun réseau). identicon() reste pour compatibilité.
  function hash32(str) {
    let h = 2166136261 >>> 0;
    const s = String(str || '');
    for (let i = 0; i < s.length; i++) {
      h ^= s.charCodeAt(i);
      h = Math.imul(h, 16777619) >>> 0;
    }
    return h >>> 0;
  }

  function identicon(seed, size) {
    const h = hash32(seed || 'anon');
    const hue = h % 360;
    let rects = '';
    for (let y = 0; y < 5; y++) {
      for (let x = 0; x < 3; x++) {
        if (hash32(seed + ':' + x + ':' + y) & 1) {
          rects += '<rect x="' + (x * 20) + '" y="' + (y * 20) + '" width="20" height="20"/>';
          if (x < 2) rects += '<rect x="' + ((4 - x) * 20) + '" y="' + (y * 20) + '" width="20" height="20"/>';
        }
      }
    }
    const svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">' +
      '<rect width="100" height="100" fill="hsl(' + hue + ',32%,92%)"/>' +
      '<g fill="hsl(' + hue + ',52%,44%)">' + rects + '</g></svg>';
    return 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);
  }

  // Avatar « Open Peeps » : le même dessin que le navigateur Private Browser crée pour
  // chaque profil Nostr (core/avatars.py, graine = npub). Même calcul, même SVG.
  const PEEPS_PAL = [
    ['#FDE68A', '#1F2937', '#F59E0B', '#FFF7ED'], ['#BFDBFE', '#1E3A8A', '#60A5FA', '#EFF6FF'],
    ['#FBCFE8', '#831843', '#F472B6', '#FDF2F8'], ['#BBF7D0', '#14532D', '#34D399', '#F0FDF4'],
    ['#DDD6FE', '#4C1D95', '#A78BFA', '#F5F3FF'], ['#FED7AA', '#7C2D12', '#FB923C', '#FFF7ED'],
    ['#E5E7EB', '#111827', '#9CA3AF', '#F9FAFB'], ['#99F6E4', '#134E4A', '#2DD4BF', '#F0FDFA']];
  const PEEPS_SKIN = ['#F5D0C5', '#EAC2A2', '#D8A37A', '#C68E6A', '#F2D6C9'];
  const peepsCache = {};
  function openPeepsSvg(seed) {
    const d = sha256(new TextEncoder().encode('open-peeps:' + seed));
    const pick = (i, n) => d[i % d.length] % n;
    const pal = PEEPS_PAL[pick(0, PEEPS_PAL.length)];
    const bg = pal[3], ink = pal[1], accent = pal[2], paper = pal[0];
    const skin = PEEPS_SKIN[pick(2, PEEPS_SKIN.length)];
    const P = ["<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 128 128' width='128' height='128'>" +
      "<rect width='128' height='128' rx='24' fill='" + bg + "'/>"];
    P.push("<path d='M34 126 C34 96 46 86 64 86 C82 86 94 96 94 126Z' fill='" + accent + "'/>");
    P.push("<path d='M50 86 L64 110 L78 86' fill='none' stroke='" + paper + "' stroke-width='2'/>");
    P.push("<circle cx='64' cy='54' r='24' fill='" + skin + "' stroke='" + ink + "' stroke-width='2'/>");
    const hair = pick(4, 4);
    if (hair === 0) P.push("<path d='M42 50 C42 34 52 28 64 28 C76 28 86 34 86 50' fill='none' stroke='" + ink + "' stroke-width='4' stroke-linecap='round'/>");
    else if (hair === 1) P.push("<path d='M41 56 C41 34 52 26 64 26 C76 26 87 34 87 56 C83 40 74 36 64 36 C54 36 45 40 41 56Z' fill='" + ink + "'/>");
    else if (hair === 2) {
      P.push("<path d='M44 44 C50 28 78 28 84 44' fill='none' stroke='" + ink + "' stroke-width='5' stroke-linecap='round'/>");
      P.push("<circle cx='40' cy='52' r='5' fill='none' stroke='" + ink + "' stroke-width='2'/><circle cx='88' cy='52' r='5' fill='none' stroke='" + ink + "' stroke-width='2'/>");
    } else P.push("<path d='M40 52 C40 30 52 24 64 24 C76 24 88 30 88 52' fill='" + ink + "'/>");
    const eye = pick(5, 3);
    if (eye === 0) P.push("<circle cx='56' cy='56' r='2.5' fill='" + ink + "'/><circle cx='72' cy='56' r='2.5' fill='" + ink + "'/>");
    else if (eye === 1) P.push("<path d='M52 56 Q56 52 60 56' fill='none' stroke='" + ink + "' stroke-width='2'/><path d='M68 56 Q72 52 76 56' fill='none' stroke='" + ink + "' stroke-width='2'/>");
    else P.push("<circle cx='56' cy='56' r='3' fill='none' stroke='" + ink + "' stroke-width='2'/><circle cx='72' cy='56' r='3' fill='none' stroke='" + ink + "' stroke-width='2'/>");
    P.push("<path d='M64 58 L61 66 L66 66' fill='none' stroke='" + ink + "' stroke-width='1.8' stroke-linejoin='round'/>");
    const smile = 64 + pick(6, 6);
    P.push("<path d='M56 72 Q64 " + (smile + 10) + " 72 72' fill='none' stroke='" + ink + "' stroke-width='2' stroke-linecap='round'/>");
    P.push('</svg>');
    return P.join('');
  }
  /** Avatar Nostr calculé (data: URI). Graine : le npub, comme dans le navigateur. */
  function nostrAvatar(pubkeyOrSeed) {
    let seed = String(pubkeyOrSeed || 'anon');
    if (/^[a-f0-9]{64}$/i.test(seed)) { try { seed = npubEncode(seed.toLowerCase()); } catch (e) {} }
    if (!peepsCache[seed]) peepsCache[seed] = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(openPeepsSvg(seed));
    return peepsCache[seed];
  }

  function escapeAttr(v) {
    return String(v == null ? '' : v).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  function profile() {
    const p = window.__pb_profile;
    if (p && typeof p === 'object') return p;
    return {
      pubkey: window.__pb_nostr_pubkey_hex || '',
      npub: '',
      name: window.__pb_identity_name || '',
      picture: '', avatar: '', seal: ''
    };
  }

  /** HTML d'un avatar : photo publiée si elle existe, sinon avatar Nostr calculé ; + sceau npub en petit. */
  function avatarHtml(pubkey, opts) {
    const o = opts || {};
    const size = Math.max(16, Number(o.size) || 28);
    const seed = pubkey || o.name || 'anon';
    const pic = String(o.picture || '').trim();
    const hasPic = /^https?:\/\//i.test(pic);
    const seal = nostrAvatar(seed);
    const radius = Math.round(size / 3);
    const main = hasPic ? pic : seal;
    const img = '<img src="' + escapeAttr(main) + '" alt="" loading="lazy" ' +
      'style="width:' + size + 'px;height:' + size + 'px;border-radius:' + radius + 'px;object-fit:cover;background:#0b1220;border:1px solid rgba(148,163,184,.35)">';
    if (!hasPic) return '<span class="pb-av" style="display:inline-flex;flex:0 0 auto">' + img + '</span>';
    const badgeSize = Math.max(14, Math.round(size / 2.4));
    return '<span class="pb-av" style="position:relative;display:inline-flex;flex:0 0 auto">' + img +
      '<img src="' + escapeAttr(seal) + '" alt="" title="sceau calculé depuis le npub" ' +
      'style="position:absolute;right:-4px;bottom:-4px;width:' + badgeSize + 'px;height:' + badgeSize +
      'px;border-radius:50%;border:2px solid #1e293b;background:#fff">' +
      '</span>';
  }


  // ------------------------------------------------------- interface jeu
  function scoresEndpoint() {
    return 'https://proappli.com/_play/sdk/scores.php';
  }

  const UI_STYLE = `
.pbgu{position:fixed;right:12px;bottom:12px;z-index:2147483000;font:13px/1.35 system-ui,-apple-system,Segoe UI,sans-serif;color:#e2e8f0;max-width:300px}
.pbgu-card{background:#111c2e;border:1px solid #2c3e57;border-radius:14px;box-shadow:0 8px 24px rgba(0,0,0,.45);padding:7px 9px;display:flex;align-items:center;gap:8px}
.pbgu-who{display:flex;flex-direction:column;min-width:0;flex:1;line-height:1.15}
.pbgu-who b{font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:140px}
.pbgu-npub{font-size:10px;color:#94a3b8;font-family:ui-monospace,monospace}
.pbgu-btn{background:#1e293b;border:1px solid #334155;color:#e2e8f0;border-radius:9px;padding:5px 8px;font:600 12px system-ui;cursor:pointer}
.pbgu-btn:hover{border-color:#38bdf8}
.pbgu-panel{display:none;margin-top:8px;background:#111c2e;border:1px solid #2c3e57;border-radius:14px;box-shadow:0 8px 24px rgba(0,0,0,.45);padding:10px;max-height:320px;overflow:auto}
.pbgu-panel.open{display:block}
.pbgu-row{display:flex;align-items:center;gap:8px;padding:4px 0;border-bottom:1px solid rgba(148,163,184,.12)}
.pbgu-row:last-child{border-bottom:0}
.pbgu-rank{width:16px;color:#94a3b8;font-size:11px;text-align:center}
.pbgu-pts{margin-left:auto;font-weight:700;font-variant-numeric:tabular-nums}
.pbgu-title{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:#94a3b8;margin:0 0 6px}
.pbgu-msg{font-size:11px;color:#94a3b8;margin-top:6px}
.pbgu-cta{position:relative;margin-top:8px;background:#111c2e;border:1px solid #2c3e57;border-left:4px solid #38bdf8;border-radius:14px;box-shadow:0 8px 24px rgba(0,0,0,.45);padding:10px 30px 10px 12px;max-width:300px}
.pbgu-cta[hidden]{display:none}
.pbgu-cta b{font-size:13px;display:block;margin-bottom:3px}
.pbgu-cta-x{position:absolute;top:5px;right:6px;width:24px;height:24px;border:0;border-radius:7px;background:transparent;color:#94a3b8;font:18px/1 system-ui;cursor:pointer}
.pbgu-cta-x:hover{background:#1e293b;color:#e2e8f0}
.pbgu-npub.pbgu-lien{cursor:pointer;text-decoration:underline dotted}
.pbgu-cta p{margin:0 0 6px;font-size:12px;color:#cbd5e1}
.pbgu-cta ul{margin:0 0 8px 16px;padding:0;font-size:11px;color:#94a3b8}
.pbgu-cta li{margin:2px 0}
.pbgu-cta-btn{display:inline-block;background:#38bdf8;color:#062033;font-weight:700;text-decoration:none;border-radius:9px;padding:7px 11px;font-size:12px;margin-bottom:6px}
.pbgu-cta-btn:hover{filter:brightness(1.08)}
.pbgu-cta-note{font-size:11px;color:#94a3b8}
`;

  // ------------------------------------------------------- helpers communs
  function isInPrivateBrowser() {
    try {
      return !!(window.__pb_profile) || !!(window.nostr && (window.nostr._isPrivateBrowser || window.nostr._isPrivateBrowserStub));
    } catch (e) { return false; }
  }
  function langFr() {
    try { return (navigator.language || 'fr').toLowerCase().startsWith('fr'); } catch (e) { return true; }
  }
  function ensureStyle(id, css) {
    try {
      if (document.getElementById(id)) return;
      const st = document.createElement('style');
      st.id = id;
      st.textContent = css;
      document.documentElement.appendChild(st);
    } catch (e) {}
  }

  // ------------------------------------------------------- installation de Private Browser
  // Au démarrage d'un jeu dans un navigateur ordinaire : proposer d'installer Private Browser.
  // Jamais affiché dans Private Browser (détection __pb_profile / window.nostr._isPrivateBrowser).
  const INSTALL_CSS = `
.pbgi{position:fixed;inset:0;z-index:2147483002;display:flex;align-items:center;justify-content:center;padding:16px;background:rgba(4,10,20,.72);-webkit-backdrop-filter:blur(3px);backdrop-filter:blur(3px);font:14px/1.45 system-ui,-apple-system,Segoe UI,sans-serif;color:#e2e8f0}
.pbgi-box{position:relative;width:min(440px,100%);max-height:92vh;overflow:auto;background:#111c2e;border:1px solid #2c3e57;border-radius:18px;box-shadow:0 20px 60px rgba(0,0,0,.6);padding:22px 20px 16px;text-align:center}
.pbgi-x{position:absolute;top:8px;right:10px;width:28px;height:28px;border:0;border-radius:8px;background:transparent;color:#94a3b8;font:20px/1 system-ui;cursor:pointer}
.pbgi-x:hover{background:#1e293b;color:#e2e8f0}
.pbgi-ico{font-size:40px;line-height:1;margin-bottom:6px}
.pbgi-box h2{margin:0 0 8px;font-size:19px;font-weight:750}
.pbgi-box p{margin:0 0 10px;color:#cbd5e1;font-size:13px}
.pbgi-box ul{text-align:left;margin:0 0 14px 18px;padding:0;color:#94a3b8;font-size:12px}
.pbgi-box li{margin:3px 0}
.pbgi-install{display:inline-block;background:#38bdf8;color:#062033;font-weight:700;text-decoration:none;border-radius:11px;padding:10px 16px;font-size:14px}
.pbgi-install:hover{filter:brightness(1.08)}
.pbgi-skip{display:block;width:100%;margin-top:10px;background:transparent;border:1px solid #334155;color:#cbd5e1;border-radius:10px;padding:8px 10px;font:600 12px system-ui;cursor:pointer}
.pbgi-skip:hover{border-color:#38bdf8}
.pbgi-note{margin-top:8px!important;font-size:11px!important;color:#7f93b0!important}
`;
  const INSTALL_SEEN_KEY = 'pbgames.install.vu';
  function installPrompt() {
    if (isInPrivateBrowser()) return false;
    try { if (sessionStorage.getItem(INSTALL_SEEN_KEY)) return false; } catch (e) {}
    if (document.querySelector('.pbgi')) return false;
    const fr = langFr();
    const txt = (f, e) => (fr ? f : e);
    ensureStyle('pbgames-install-style', INSTALL_CSS);
    const over = document.createElement('div');
    over.className = 'pbgi';
    over.setAttribute('role', 'dialog');
    over.setAttribute('aria-modal', 'true');
    over.innerHTML =
      '<div class="pbgi-box">' +
        '<button class="pbgi-x" type="button" aria-label="' + escapeAttr(txt('Fermer', 'Close')) + '" title="' + escapeAttr(txt('Fermer', 'Close')) + '">×</button>' +
        '<div class="pbgi-ico" aria-hidden="true">🎮</div>' +
        '<h2>' + escapeAttr(txt('Installez Private Browser (gratuit)', 'Install Private Browser (free)')) + '</h2>' +
        '<p>' + escapeAttr(txt('Pour enregistrer vos scores avec votre pseudo, votre npub et votre avatar, et retrouver tous les jeux ProAppli dans un navigateur sans pub ni pistage.', 'To save your scores with your nickname, npub and avatar, and find all ProAppli games in a browser with no ads or tracking.')) + '</p>' +
        '<ul>' +
          '<li>' + escapeAttr(txt('Gratuit, open source, sans publicité ni pistage', 'Free, open source, no ads or tracking')) + '</li>' +
          '<li>' + escapeAttr(txt('Profil Nostr créé sur votre appareil, sans e-mail ni mot de passe', 'Nostr profile created on your device, no email or password')) + '</li>' +
          '<li>' + escapeAttr(txt('Windows, Linux, macOS', 'Windows, Linux, macOS')) + '</li>' +
        '</ul>' +
        '<a class="pbgi-install" href="https://proappli.com/appli/webpages/desktop.php" target="_blank" rel="noopener">⬇️ ' + escapeAttr(txt('Installer Private Browser', 'Install Private Browser')) + '</a>' +
        '<button class="pbgi-skip" type="button">' + escapeAttr(txt('Continuer sans installer', 'Continue without installing')) + '</button>' +
        '<p class="pbgi-note">' + escapeAttr(txt('Déjà installé ? Ouvrez le jeu depuis Private Browser (pb://play).', 'Already installed? Open the game from Private Browser (pb://play).')) + '</p>' +
      '</div>';
    const close = () => {
      try { sessionStorage.setItem(INSTALL_SEEN_KEY, '1'); } catch (e) {}
      over.remove();
    };
    over.querySelector('.pbgi-x').addEventListener('click', close);
    over.querySelector('.pbgi-skip').addEventListener('click', close);
    over.querySelector('.pbgi-install').addEventListener('click', () => setTimeout(close, 150));
    over.addEventListener('click', (ev) => { if (ev.target === over) close(); });
    document.addEventListener('keydown', function onKey(ev) {
      if (ev.key === 'Escape' && document.querySelector('.pbgi')) { close(); document.removeEventListener('keydown', onKey); }
    });
    document.documentElement.appendChild(over);
    return true;
  }
  function scheduleInstallPrompt() {
    try {
      if (isInPrivateBrowser()) return;
      const run = () => { try { installPrompt(); } catch (e) {} };
      if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => setTimeout(run, 500));
      else setTimeout(run, 500);
    } catch (e) {}
  }
  scheduleInstallPrompt();

  // ------------------------------------------------------- pourboire zap
  // Encart « pourboire zap » affiché à la fin d'une partie (appelé par les jeux ou par ui.submit()).
  // Fermable ; réapparaît à la partie suivante. Dans Private Browser : page pb://donate (zap public en 1 clic).
  function supportNudge() {
    if (document.querySelector('.pbgs')) return false;
    const fr = langFr();
    const txt = (f, e) => (fr ? f : e);
    const inPB = isInPrivateBrowser();
    const zapHref = inPB ? 'pb://donate' : 'https://proappli.com/_play/soutenir.html#zap';
    const moreHref = inPB ? 'pb://donate' : 'https://proappli.com/_play/soutenir.html';
    const box = document.createElement('div');
    box.className = 'pbgs';
    box.setAttribute('role', 'dialog');
    box.style.cssText = 'position:fixed;left:12px;bottom:12px;z-index:2147483001;max-width:300px;background:#111c2e;color:#e2e8f0;' +
      'border:1px solid #2c3e57;border-left:4px solid #facc15;border-radius:14px;box-shadow:0 8px 24px rgba(0,0,0,.45);' +
      'padding:10px 32px 10px 12px;font:13px/1.4 system-ui,-apple-system,Segoe UI,sans-serif';
    box.innerHTML =
      '<button type="button" aria-label="' + escapeAttr(txt('Fermer', 'Close')) + '" style="position:absolute;top:5px;right:6px;width:24px;height:24px;border:0;border-radius:7px;background:transparent;color:#94a3b8;font:18px/1 system-ui;cursor:pointer">×</button>' +
      '<b style="display:block;margin-bottom:3px">⚡ ' + escapeAttr(txt('Un petit pourboire zap ?', 'A little zap tip?')) + '</b>' +
      '<span style="font-size:12px;color:#cbd5e1">' + escapeAttr(txt('Ce jeu est gratuit, sans pub ni pistage. S’il vous a plu, envoyez un petit zap Lightning à ProAppli : instantané et sans engagement.', 'This game is free, with no ads or tracking. If you enjoyed it, send ProAppli a small Lightning zap: instant and with no commitment.')) + '</span><br>' +
      '<a href="' + zapHref + '" target="_blank" rel="noopener" style="display:inline-block;margin-top:7px;background:#facc15;color:#2a1f00;font-weight:700;text-decoration:none;border-radius:9px;padding:6px 11px;font-size:12px">⚡ ' +
      escapeAttr(txt('Envoyer un pourboire zap', 'Send a zap tip')) + '</a>' +
      ' <a href="' + moreHref + '" target="_blank" rel="noopener" style="font-size:11px;color:#93c5fd;margin-left:6px">' +
      escapeAttr(txt('Autres moyens', 'Other ways')) + '</a>';
    box.querySelector('button').addEventListener('click', () => box.remove());
    document.documentElement.appendChild(box);
    return true;
  }

  /** Petit panneau commun : identité (avatar, pseudo, npub court) + mur des scores. */
  function makeGameUI(opts) {
    const cfg = Object.assign({ game: 'game', best: 5, endpoint: '' }, opts || {});
    const fr = (() => { try { return (navigator.language || 'fr').toLowerCase().startsWith('fr'); } catch (e) { return true; } })();
    const txt = (f, e) => (fr ? f : e);
    const scores = makeScores({ endpoint: cfg.endpoint || scoresEndpoint() });
    const prof = profile();
    const esc = escapeAttr;

    const style = document.createElement('style');
    style.textContent = UI_STYLE;
    document.documentElement.appendChild(style);

    // L'encart « Créez votre profil Nostr » se ferme ; le choix est retenu 30 jours.
    const CTA_KEY = 'pbgames.cta.ferme';
    const ctaFerme = () => { try { return Date.now() - Number(localStorage.getItem(CTA_KEY) || 0) < 30 * 864e5; } catch (e) { return false; } };
    const inPB = (() => { try { return !!(window.__pb_profile) || !!(window.nostr && window.nostr._isPrivateBrowser); } catch (e) { return false; } })();
    const canPublish = inPB ? (!!prof.pubkey && window.__pb_nostr_can_sign !== false) : hasSigner();
    let ctaHtml = '';
    if (!canPublish) {
      const ctaBtn = inPB
        ? '<a class="pbgu-cta-btn" href="pb://welcome">' + esc(txt('Créer mon profil en 1 clic', 'Create my profile in one click')) + '</a>'
        : '<a class="pbgu-cta-btn" href="https://proappli.com/appli/webpages/desktop.php" target="_blank" rel="noopener">' + esc(txt('Installer Private Browser (gratuit)', 'Install Private Browser (free)')) + '</a>' +
          '<div class="pbgu-cta-note">' + esc(txt('Le profil Nostr se crée dans Private Browser, sur votre ordinateur, sans e-mail ni mot de passe.', 'Your Nostr profile is created inside Private Browser, on your computer, with no email or password.')) + '</div>';
      ctaHtml =
        '<div class="pbgu-cta"' + (ctaFerme() ? ' hidden' : '') + '>' +
          '<button class="pbgu-cta-x" type="button" title="' + esc(txt('Fermer', 'Close')) + '" aria-label="' + esc(txt('Fermer', 'Close')) + '">×</button>' +
          '<b>' + esc(txt('Créez votre profil Nostr', 'Create your Nostr profile')) + '</b>' +
          '<p>' + esc(txt('Gratuit, sans e-mail ni mot de passe, stocké sur votre appareil. Vos scores signés apparaissent au classement avec votre pseudo et votre avatar.',
                          'Free, no email or password, stored on your device. Your signed scores appear on the leaderboard with your nickname and avatar.')) + '</p>' +
          '<ul>' +
            '<li>' + esc(txt('Classement public de tous les jeux ProAppli', 'Public leaderboard across all ProAppli games')) + '</li>' +
            '<li>' + esc(txt('Même identité : Mini Tanks, échecs, bridge, briques, quiz…', 'Same identity: Mini Tanks, chess, bridge, bricks, quiz…')) + '</li>' +
            '<li>' + esc(txt('Sans compte, sans pub, sans télémétrie', 'No account, no ads, no telemetry')) + '</li>' +
          '</ul>' +
          ctaBtn +
        '</div>';
    }
    const wrap = document.createElement('div');
    wrap.className = 'pbgu';
    wrap.innerHTML =
      '<div class="pbgu-card">' +
        '<span class="pbgu-av">' + (prof.pubkey || prof.name ? avatarHtml(prof.pubkey || prof.name, { picture: prof.picture || '', size: 26 }) : '') + '</span>' +
        '<span class="pbgu-who"><b></b><span class="pbgu-npub"></span></span>' +
        '<button class="pbgu-btn" data-act="lb" title="' + esc(txt('Classement', 'Leaderboard')) + '">🏆</button>' +
      '</div>' +
      '<div class="pbgu-panel"><div class="pbgu-title"></div><div class="pbgu-rows"></div><div class="pbgu-msg"></div></div>' +
      ctaHtml;
    document.documentElement.appendChild(wrap);

    const nmEl = wrap.querySelector('.pbgu-who b');
    const npEl = wrap.querySelector('.pbgu-npub');
    const panel = wrap.querySelector('.pbgu-panel');
    const rowsEl = wrap.querySelector('.pbgu-rows');
    const msgEl = wrap.querySelector('.pbgu-msg');
    const titleEl = wrap.querySelector('.pbgu-title');

    const myNpub = prof.npub || (prof.pubkey ? npubEncode(prof.pubkey) : '');
    nmEl.textContent = prof.name || txt('Invité', 'Guest');
    npEl.textContent = myNpub ? npubShort(myNpub) : txt('sans profil Nostr', 'no Nostr profile');
    titleEl.textContent = txt('Meilleurs scores', 'Top scores');

    const cta = wrap.querySelector('.pbgu-cta');
    if (cta) {
      cta.querySelector('.pbgu-cta-x').addEventListener('click', () => {
        cta.hidden = true;
        try { localStorage.setItem(CTA_KEY, String(Date.now())); } catch (e) { /* stockage refusé : fermé pour cette page */ }
      });
      // « sans profil Nostr » rouvre l'encart
      npEl.classList.add('pbgu-lien');
      npEl.title = txt('Pourquoi créer un profil ?', 'Why create a profile?');
      npEl.addEventListener('click', () => { cta.hidden = !cta.hidden; });
    }

    async function refresh() {
      if (!panel.classList.contains('open')) return;
      try {
        const top = await scores.top(cfg.game, { best: cfg.best });
        if (!top.length) {
          rowsEl.innerHTML = '<div class="pbgu-msg">' + esc(txt('Aucun score publié pour le moment.', 'No score published yet.')) + '</div>';
          return;
        }
        rowsEl.innerHTML = top.map((r, i) =>
          '<div class="pbgu-row"><span class="pbgu-rank">' + (i + 1) + '</span>' +
          avatarHtml(r.pubkey, { picture: r.picture || '', size: 24 }) +
          '<span class="pbgu-who"><b>' + esc(r.name || txt('Joueur', 'Player')) + '</b>' +
          '<span class="pbgu-npub">' + esc(npubShort(r.npub)) + '</span></span>' +
          '<span class="pbgu-pts">' + esc(r.score) + '</span></div>').join('');
      } catch (e) {
        rowsEl.innerHTML = '<div class="pbgu-msg">' + esc(txt('Classement indisponible.', 'Leaderboard unavailable.')) + '</div>';
      }
    }

    wrap.querySelector('[data-act="lb"]').addEventListener('click', () => {
      panel.classList.toggle('open');
      if (panel.classList.contains('open')) refresh();
    });

    return {
      game: cfg.game,
      profile: prof,
      async submit(score, extra) {
        try { supportNudge(); } catch (e) {}
        const n = Number(score);
        if (!isFinite(n)) return { ok: false };
        if (!canPublish) {
          msgEl.textContent = txt('Créez votre profil Nostr pour publier votre score et apparaître au classement.', 'Create your Nostr profile to publish your score and appear on the leaderboard.');
          return { ok: false, error: 'no_signer' };
        }
        try {
          const r = await scores.submit(cfg.game, n, Object.assign({ mode: 'solo' }, extra || {}));
          if (r && r.ok) {
            msgEl.textContent = txt('Score publié : ', 'Score published: ') + n;
            refresh();
          } else {
            msgEl.textContent = txt('Score non publié.', 'Score not published.');
          }
          return r;
        } catch (e) {
          msgEl.textContent = txt('Score non publié (', 'Score not published (') + (e.message || e) + ')';
          return { ok: false, error: String(e.message || e) };
        }
      },
      refresh,
      open() { panel.classList.add('open'); refresh(); }
    };
  }


  window.PBGames = {
    version: '1.9.0',
    npubEncode, npubShort,
    schnorrVerify, verifyEvent, eventId,
    who, hasSigner, randomNonce, signChallenge, verifyChallenge,
    profile, avatarHtml, identicon, nostrAvatar, openPeepsSvg, supportNudge, installPrompt, isInPrivateBrowser, ui: makeGameUI,
    Net: makeNet, makeNet,
    Scores: makeScores(), makeScores,
    utils: { hexToBytes, bytesToHex, mod, sha256 }
  };
})();
