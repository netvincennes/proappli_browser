// SPDX-License-Identifier: AGPL-3.0-or-later
// Taxi Gaga : le Paris du jeu, construit par carrés de 250 m depuis paris.json (© contributeurs OpenStreetMap, ODbL).
import * as THREE from './lib/three.module.min.js';

const CELL = 50, WALL = 20;
const key = (x, z, c) => Math.floor(x / c) * 4096 + Math.floor(z / c);
const rnd = s => { let x = Math.sin(s * 127.1) * 43758.5453; return x - Math.floor(x); };

function ring(a) {                       // décimètres relatifs -> mètres
  const out = []; let x = 0, y = 0;
  for (let i = 0; i < a.length; i += 2) { x += a[i]; y += a[i + 1]; out.push(new THREE.Vector2(x / 10, y / 10)); }
  return out;
}
const surface = r => { let s = 0; for (let i = 0, n = r.length; i < n; i++) { const a = r[i], b = r[(i + 1) % n]; s += a.x * b.y - b.x * a.y; } return s / 2; };

class Mesh3 {                            // tampon de triangles
  constructor(uv, color) { this.p = []; this.n = []; this.i = []; this.t = uv ? [] : null; this.c = color ? [] : null; }
  v(x, y, z, nx, ny, nz, u, w, c) { this.p.push(x, y, z); this.n.push(nx, ny, nz); if (this.t) this.t.push(u, w); if (this.c) this.c.push(c.r, c.g, c.b); return this.p.length / 3 - 1; }
  flat(rings, y, c) {
    const pts = rings.flat(), base = this.p.length / 3;
    for (const p of pts) this.v(p.x, y, p.y, 0, 1, 0, p.x / 12, p.y / 12, c);
    for (const f of THREE.ShapeUtils.triangulateShape(rings[0], rings.slice(1))) {
      const [a, b, d] = f.map(k => pts[k]), s = (b.x - a.x) * (d.y - a.y) - (b.y - a.y) * (d.x - a.x);
      this.i.push(base + f[0], base + f[s > 0 ? 2 : 1], base + f[s > 0 ? 1 : 2]);
    }
  }
  quad(a, b, c, d, y, col) {             // quatre points au sol, sens quelconque
    const base = this.p.length / 3, s = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
    for (const p of [a, b, c, d]) this.v(p[0], y, p[1], 0, 1, 0, 0, 0, col);
    if (s > 0) this.i.push(base, base + 2, base + 1, base, base + 3, base + 2); else this.i.push(base, base + 1, base + 2, base, base + 2, base + 3);
  }
  build(mat, order) {
    if (!this.i.length) return null;
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(this.p, 3)); g.setAttribute('normal', new THREE.Float32BufferAttribute(this.n, 3));
    if (this.t) g.setAttribute('uv', new THREE.Float32BufferAttribute(this.t, 2));
    if (this.c) g.setAttribute('color', new THREE.Float32BufferAttribute(this.c, 3));
    g.setIndex(this.i); const m = new THREE.Mesh(g, mat); if (order) m.renderOrder = order; m.matrixAutoUpdate = false; return m;
  }
}

function facade(night) {                 // 4 travées sur 4 étages : fenêtres, volets et balcons
  const c = document.createElement('canvas'); c.width = c.height = 512; const g = c.getContext('2d');
  g.fillStyle = night ? '#000' : '#fff'; g.fillRect(0, 0, 512, 512);
  for (let y = 0; y < 4; y++) {
    if (!night) { g.fillStyle = '#d9d2c4'; g.fillRect(0, y * 128 + 120, 512, 5); }
    for (let x = 0; x < 4; x++) {
      const X = x * 128 + 40, Y = y * 128 + 26, on = rnd(x * 7 + y * 13 + 3) > .52;
      if (night) { if (on) { g.fillStyle = rnd(x + y * 9) > .3 ? '#ffce7a' : '#cfe2ff'; g.fillRect(X, Y, 48, 82); g.fillStyle = '#000'; g.fillRect(X + 22, Y, 4, 82); } continue; }
      g.fillStyle = '#c9c1b2'; g.fillRect(X - 7, Y - 8, 62, 96); g.fillStyle = '#46505e'; g.fillRect(X, Y, 48, 82);
      g.fillStyle = '#7d8da0'; g.fillRect(X + 4, Y + 4, 17, 30); g.fillRect(X + 27, Y + 4, 17, 30); g.fillStyle = '#eee8dc'; g.fillRect(X + 22, Y, 4, 82); g.fillRect(X, Y + 36, 48, 3);
      if (y % 2 === 0) { g.strokeStyle = '#2c3036'; g.lineWidth = 3; g.strokeRect(X - 12, Y + 56, 72, 30); g.beginPath(); for (let k = -4; k < 60; k += 9) { g.moveTo(X + k, Y + 56); g.lineTo(X + k, Y + 86); } g.stroke(); }
    }
  }
  const t = new THREE.CanvasTexture(c); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4; return t;
}
function lattice() {
  const c = document.createElement('canvas'); c.width = c.height = 128; const g = c.getContext('2d');
  g.strokeStyle = '#fff'; g.lineWidth = 13; g.strokeRect(0, 0, 128, 128); g.lineWidth = 9; g.beginPath(); g.moveTo(0, 0); g.lineTo(128, 128); g.moveTo(128, 0); g.lineTo(0, 128); g.stroke();
  const t = new THREE.CanvasTexture(c); t.wrapS = t.wrapT = THREE.RepeatWrapping; return t;
}

function grain(base, slabs) {             // bitume ou dalles de trottoir
  const c = document.createElement('canvas'); c.width = c.height = 256; const g = c.getContext('2d'); g.fillStyle = base; g.fillRect(0, 0, 256, 256);
  for (let i = 0; i < 5200; i++) { const v = rnd(i * 1.7) > .5 ? 255 : 0; g.fillStyle = `rgba(${v},${v},${v},${.03 + rnd(i) * .07})`; g.fillRect(rnd(i + .3) * 256, rnd(i + .7) * 256, 2, 2); }
  if (slabs) { g.strokeStyle = 'rgba(90,82,70,.38)'; g.lineWidth = 2; for (let y = 0; y < 4; y++) for (let x = 0; x < 4; x++) g.strokeRect(x * 64 + (y % 2) * 32, y * 64, 64, 64); } else for (let i = 0; i < 3; i++) { g.fillStyle = 'rgba(0,0,0,.10)'; g.fillRect(rnd(i + 9) * 200, rnd(i + 5) * 200, 34 + rnd(i) * 40, 24 + rnd(i + 2) * 40); }
  const t = new THREE.CanvasTexture(c); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4; return t;
}

export class Paris {
  constructor(data, scene) {
    this.d = data; this.scene = scene; this.origin = data.origin || [48.862, 2.3212]; this.T = data.tile; this.tiles = new Map(); this.walls = new Map(); this.grid = new Map(); this.marks = new Map(); this.radius = 600;
    this.nodes = []; for (let i = 0; i < data.nodes.length; i += 2) this.nodes.push({ x: data.nodes[i] / 10, z: data.nodes[i + 1] / 10, e: [] });
    this.edges = data.edges.map(([a, b, w, one, name, line], id) => {
      const p = ring(line).map(v => [v.x, v.y]), l = [0]; for (let i = 1; i < p.length; i++) l.push(l[i - 1] + Math.hypot(p[i][0] - p[i - 1][0], p[i][1] - p[i - 1][1]));
      const e = { id, a, b, w: w / 10, one, name: name < 0 ? '' : data.names[name], p, l, len: l[l.length - 1] || .1 };
      this.nodes[a].e.push(e); this.nodes[b].e.push(e);
      const seen = new Set();
      for (let i = 1; i < p.length; i++) { const n = Math.ceil((l[i] - l[i - 1]) / 20) || 1; for (let k = 0; k <= n; k++) { const q = key(p[i - 1][0] + (p[i][0] - p[i - 1][0]) * k / n, p[i - 1][1] + (p[i][1] - p[i - 1][1]) * k / n, CELL); if (!seen.has(q)) { seen.add(q); if (!this.grid.has(q)) this.grid.set(q, []); this.grid.get(q).push(e); } } }
      return e;
    });
    this.places = data.places.map(([name, x, z]) => { const n = this.nearest(x / 10, z / 10, 6); return { name, ...this.kerb(n.e, n.s) }; });
    const lam = o => new THREE.MeshLambertMaterial(o), sol = c => lam({ color: c, depthWrite: false });
    this.m = { road: lam({ map: grain('#565a62', false), depthWrite: false }), curb: sol(0xe2ddcf), water: sol(0x4d7f92), deck: sol(0xb9b2a4), green: sol(0x7fa65a), square: sol(0xd0c6b2), mark: sol(0xf2f0e6),
      wall: lam({ map: facade(false), vertexColors: true, emissive: 0xffffff, emissiveMap: facade(true), emissiveIntensity: 0 }), roof: lam({ vertexColors: true }), rail: lam({ color: 0xc8bfae }), trunk: lam({ color: 0x6b5138 }), crown: lam({ color: 0xffffff }) };
    this.trunk = new THREE.CylinderGeometry(.16, .24, 3, 5); this.trunk.translate(0, 1.5, 0); this.crown = new THREE.IcosahedronGeometry(2.1, 1); this.crown.translate(0, 4.6, 0);
    this.ground = new THREE.Mesh(new THREE.PlaneGeometry(12000, 12000), lam({ map: grain('#c3bcae', true), depthWrite: false })); this.ground.material.map.repeat.set(3000, 3000); this.ground.rotation.x = -Math.PI / 2; this.ground.renderOrder = -20; scene.add(this.ground);
    this.markings(); this.rails(); this.landmarks();
  }
  // --- rues ---------------------------------------------------------------------------------------
  at(e, s) {                             // point et direction à s mètres du début
    s = Math.max(0, Math.min(e.len, s)); let i = 1; while (i < e.l.length - 1 && e.l[i] < s) i++;
    const a = e.p[i - 1], b = e.p[i], d = e.l[i] - e.l[i - 1] || 1, k = (s - e.l[i - 1]) / d;
    return { x: a[0] + (b[0] - a[0]) * k, z: a[1] + (b[1] - a[1]) * k, dx: (b[0] - a[0]) / d, dz: (b[1] - a[1]) / d };
  }
  kerb(e, s) { const p = this.at(e, s), o = e.w / 2 + .6; return { x: p.x - p.dz * o, z: p.z + p.dx * o, e, s, hx: p.x, hz: p.z, dx: p.dx, dz: p.dz }; }
  nearest(x, z, r = 2) {
    let best = null, bd = 1e9; const cx = Math.floor(x / CELL), cz = Math.floor(z / CELL);
    for (let R = 0; R <= r; R++) {
      for (let i = -R; i <= R; i++) for (let j = -R; j <= R; j++) {
        if (Math.max(Math.abs(i), Math.abs(j)) !== R) continue;
        for (const e of this.grid.get((cx + i) * 4096 + cz + j) || []) for (let k = 1; k < e.p.length; k++) {
          const a = e.p[k - 1], b = e.p[k], vx = b[0] - a[0], vz = b[1] - a[1], q = vx * vx + vz * vz || 1, t = Math.max(0, Math.min(1, ((x - a[0]) * vx + (z - a[1]) * vz) / q));
          const d = Math.hypot(x - a[0] - vx * t, z - a[1] - vz * t); if (d < bd) { bd = d; best = { e, s: e.l[k - 1] + Math.sqrt(q) * t, d }; }
        }
      }
      if (best && R > 0 && bd < R * CELL) break;
    }
    return best;
  }
  around(x, z, r) { const s = new Set(), c = Math.ceil(r / CELL), cx = Math.floor(x / CELL), cz = Math.floor(z / CELL); for (let i = -c; i <= c; i++) for (let j = -c; j <= c; j++) for (const e of this.grid.get((cx + i) * 4096 + cz + j) || []) s.add(e); return s; }
  route(from, to) {                      // A* ; les sens interdits comptent double, un taxi gaga s'en moque
    if (from.e === to.e) return { len: Math.abs(from.s - to.s), pts: this.cut(from.e, from.s, to.s) };
    const G = new Map(), prev = new Map(), H = [], T = to.e, tx = to.hx ?? this.at(T, to.s).x, tz = to.hz ?? this.at(T, to.s).z;
    const push = (n, g, via) => { if (g >= (G.get(n) ?? 1e9)) return; G.set(n, g); prev.set(n, via); const N = this.nodes[n]; let i = H.length; H.push([g + Math.hypot(N.x - tx, N.z - tz), n, g]); while (i) { const p = (i - 1) >> 1; if (H[p][0] <= H[i][0]) break; [H[p], H[i]] = [H[i], H[p]]; i = p; } };
    const pop = () => { const t = H[0], l = H.pop(); if (H.length) { H[0] = l; let i = 0; for (;;) { let c = 2 * i + 1; if (c >= H.length) break; if (c + 1 < H.length && H[c + 1][0] < H[c][0]) c++; if (H[i][0] <= H[c][0]) break; [H[c], H[i]] = [H[i], H[c]]; i = c; } } return t; };
    push(from.e.a, from.s * (from.e.one ? 1.6 : 1), null); push(from.e.b, from.e.len - from.s, null);
    const goal = { [T.a]: to.s, [T.b]: T.len - to.s }; let end = -1, best = 1e9;
    while (H.length) {
      const [f, n, g] = pop(); if (f >= best) break; if (g > G.get(n)) continue;
      if (n in goal && g + goal[n] < best) { best = g + goal[n]; end = n; }
      for (const e of this.nodes[n].e) push(e.a === n ? e.b : e.a, g + e.len * (e.one && e.b === n ? 1.6 : 1), [n, e]);
    }
    if (end < 0) return null;
    const parts = [this.cut(T, end === T.a ? 0 : T.len, to.s)]; let n = end, len = goal[end];
    while (prev.get(n)) { const [m, e] = prev.get(n); parts.unshift(this.cut(e, e.a === m ? 0 : e.len, e.a === m ? e.len : 0)); len += e.len; n = m; }
    parts.unshift(this.cut(from.e, from.s, n === from.e.a ? 0 : from.e.len)); len += n === from.e.a ? from.s : from.e.len - from.s;
    return { len, pts: parts.flat() };
  }
  cut(e, a, b) { const lo = Math.min(a, b), hi = Math.max(a, b), P = [this.at(e, lo)]; for (let i = 0; i < e.p.length; i++) if (e.l[i] > lo + .5 && e.l[i] < hi - .5) P.push({ x: e.p[i][0], z: e.p[i][1] }); P.push(this.at(e, hi)); return a > b ? P.reverse() : P; }
  // --- décor du sol, calculé une fois -------------------------------------------------------------
  bucket(x, z) { const k = Math.floor(x / this.T) + ',' + Math.floor(z / this.T); if (!this.marks.has(k)) this.marks.set(k, { q: [], trees: [] }); return this.marks.get(k); }
  markings() {
    for (const e of this.edges) {
      const na = this.nodes[e.a].e.length > 2 ? Math.max(...this.nodes[e.a].e.map(f => f.w)) / 2 + 1 : 0, nb = this.nodes[e.b].e.length > 2 ? Math.max(...this.nodes[e.b].e.map(f => f.w)) / 2 + 1 : 0;
      const strip = (s, l, o, w) => { const p = this.at(e, s), x = p.x - p.dz * o, z = p.z + p.dx * o, hx = p.dx * l / 2, hz = p.dz * l / 2, sx = -p.dz * w / 2, sz = p.dx * w / 2; this.bucket(p.x, p.z).q.push([[x - hx - sx, z - hz - sz], [x + hx - sx, z + hz - sz], [x + hx + sx, z + hz + sz], [x - hx + sx, z - hz + sz]]); };
      if (e.w >= 7.4) { const n = Math.max(1, Math.round(e.w / 3.5)); for (let s = na + 6; s < e.len - nb - 5; s += 7) for (let k = 1; k < n; k++) strip(s, 3, (k / n - .5) * e.w, .16); }
      if (e.w >= 7 && e.len > 34) for (const [n, s] of [[na, na + 2], [nb, e.len - nb - 2]]) if (n) for (let o = -e.w / 2 + .7; o < e.w / 2 - .3; o += 1.1) strip(s, 2.8, o, .5);
      if (e.w >= 9.5) for (let s = na + 9; s < e.len - nb - 7; s += 13) for (const side of [-1, 1]) { const p = this.at(e, s), o = side * (e.w / 2 + 2), x = p.x - p.dz * o, z = p.z + p.dx * o; if (this.free(x, z, 1.6)) this.bucket(x, z).trees.push([x, z]); }
    }
  }
  free(x, z, m) { for (const e of this.grid.get(key(x, z, CELL)) || []) for (let k = 1; k < e.p.length; k++) { const a = e.p[k - 1], b = e.p[k], vx = b[0] - a[0], vz = b[1] - a[1], q = vx * vx + vz * vz || 1, t = Math.max(0, Math.min(1, ((x - a[0]) * vx + (z - a[1]) * vz) / q)); if (Math.hypot(x - a[0] - vx * t, z - a[1] - vz * t) < e.w / 2 + m) return false; } return true; }
  wall(ax, az, bx, bz) { const n = Math.ceil(Math.hypot(bx - ax, bz - az) / 8) || 1, s = [ax, az, bx, bz], seen = new Set(); for (let k = 0; k <= n; k++) { const q = key(ax + (bx - ax) * k / n, az + (bz - az) * k / n, WALL); if (!seen.has(q)) { seen.add(q); if (!this.walls.has(q)) this.walls.set(q, []); this.walls.get(q).push(s); } } }
  rails() {
    const M = new Mesh3();
    for (const r of this.d.rails) for (let i = 2; i < r.length; i += 2) {
      const [ax, az, bx, bz] = [r[i - 2], r[i - 1], r[i], r[i + 1]].map(v => v / 10), d = Math.hypot(bx - ax, bz - az); if (d < .1) continue; this.wall(ax, az, bx, bz);
      const nx = -(bz - az) / d, nz = (bx - ax) / d, w = .25;
      for (const s of [1, -1]) { const b = M.p.length / 3; for (const [x, z, y] of [[ax, az, 0], [bx, bz, 0], [bx, bz, 1], [ax, az, 1]]) M.v(x + nx * w * s, y, z + nz * w * s, nx * s, 0, nz * s); M.i.push(...(s < 0 ? [b, b + 2, b + 1, b, b + 3, b + 2] : [b, b + 1, b + 2, b, b + 2, b + 3]).map(v => v)); }
      M.quad([ax + nx * w, az + nz * w], [bx + nx * w, bz + nz * w], [bx - nx * w, bz - nz * w], [ax - nx * w, az - nz * w], 1);
    }
    this.m.rail.side = THREE.DoubleSide; this.scene.add(M.build(this.m.rail));
  }
  curbs(K, rings) {                       // bordure de granit, sauf sur la coupe entre deux carrés
    const T = this.T, cut = (a, b) => Math.abs(a - b) < .06 && Math.abs(a / T - Math.round(a / T)) * T < .12;
    for (const r of rings) for (let i = 0; i < r.length; i++) { const a = r[i], b = r[(i + 1) % r.length], d = Math.hypot(b.x - a.x, b.y - a.y); if (d < .3 || cut(a.x, b.x) || cut(a.y, b.y)) continue; const x = -(b.y - a.y) / d * .16, y = (b.x - a.x) / d * .16; K.quad([a.x + x, a.y + y], [b.x + x, b.y + y], [b.x - x, b.y - y], [a.x - x, a.y - y], 0); }
  }
  // --- carrés de ville ----------------------------------------------------------------------------
  tile(k) {
    const G = new THREE.Group(), D = this.d, [tx, tz] = k.split(',').map(Number), white = new THREE.Color(1, 1, 1);
    for (const [n, o] of [['water', -15], ['green', -14], ['square', -13], ['deck', -12], ['road', -11]]) { if (!D[n][k]) continue; const M = new Mesh3(n === 'road'), K = new Mesh3(); for (const s of D[n][k]) { const r = s.map(ring); M.flat(r, 0); if (n === 'road') this.curbs(K, r); } const m = M.build(this.m[n], o); if (m) G.add(m); const c = n === 'road' && K.build(this.m.curb, -10); if (c) G.add(c); }
    const mk = this.marks.get(k), trees = mk ? mk.trees.slice() : [];
    if (mk) { const M = new Mesh3(); for (const q of mk.q) M.quad(...q, 0); const m = M.build(this.m.mark, -10); if (m) G.add(m); }
    for (const s of D.green[k] || []) { const r = ring(s[0]), n = Math.min(this.d.city === 'vincennes' ? 170 : 60, Math.abs(surface(r)) / 160); let x0 = 1e9, x1 = -1e9, z0 = 1e9, z1 = -1e9; for (const p of r) { x0 = Math.min(x0, p.x); x1 = Math.max(x1, p.x); z0 = Math.min(z0, p.y); z1 = Math.max(z1, p.y); }
      for (let i = 0; i < n; i++) { const x = x0 + (x1 - x0) * rnd(i * 3.1 + x0), z = z0 + (z1 - z0) * rnd(i * 5.7 + z1); let c = false; for (let a = 0, b = r.length - 1; a < r.length; b = a++) if ((r[a].y > z) !== (r[b].y > z) && x < (r[b].x - r[a].x) * (z - r[a].y) / (r[b].y - r[a].y) + r[a].x) c = !c; if (c && this.free(x, z, 1.5)) trees.push([x, z]); } }
    const W = new Mesh3(true, true), R = new Mesh3(false, true), col = new THREE.Color(), zinc = new THREE.Color(), slope = new THREE.Color();
    for (const [h10, seed, ...rings] of D.blocks[k] || []) {
      const h = h10 / 10, r = rings.map(ring), fort = seed >= 1000, old = h < 34, band = !fort && old && h > 9 ? 3 : 0, top = h - band;
      if (old) col.setHSL(.095 + rnd(seed) * .03, .28 + rnd(seed + 1) * .2, .76 + rnd(seed + 2) * .12); else col.setHSL(.57, .1, .72 + rnd(seed) * .1);
      if (fort) col.setHSL(.11, .3, .8);
      zinc.setHSL(.58, .08, .5 + rnd(seed + 4) * .12); slope.setHSL(.6, .1, .36 + rnd(seed + 5) * .08);
      r.forEach((c, n) => { if ((surface(c) > 0) !== (n === 0)) c.reverse(); let u = Math.floor(rnd(seed + n) * 4) / 4;
        for (let i = 0; i < c.length; i++) { const a = c[i], b = c[(i + 1) % c.length], d = a.distanceTo(b); if (d < .05) continue; this.wall(a.x, a.y, b.x, b.y);
          const nx = (b.y - a.y) / d, nz = -(b.x - a.x) / d, u2 = u + Math.max(1, Math.round(d / (fort ? 6 : 3))) / 4, v = top / (fort ? 25 : 12.8);
          let q = W.p.length / 3; W.v(a.x, 0, a.y, nx, 0, nz, u, 0, col); W.v(b.x, 0, b.y, nx, 0, nz, u2, 0, col); W.v(b.x, top, b.y, nx, 0, nz, u2, v, col); W.v(a.x, top, a.y, nx, 0, nz, u, v, col); W.i.push(q, q + 2, q + 1, q, q + 3, q + 2); u = u2 % 1;
          if (band) { q = R.p.length / 3; for (const [p, y] of [[a, top], [b, top], [b, h], [a, h]]) R.v(p.x, y, p.y, nx * .8, .6, nz * .8, 0, 0, slope); R.i.push(q, q + 2, q + 1, q, q + 3, q + 2); } } });
      R.flat(r, h, zinc);
    }
    for (const m of [W.build(this.m.wall), R.build(this.m.roof)]) if (m) G.add(m);
    if (trees.length) { const A = new THREE.InstancedMesh(this.trunk, this.m.trunk, trees.length), B = new THREE.InstancedMesh(this.crown, this.m.crown, trees.length), M = new THREE.Matrix4(), q = new THREE.Quaternion(), up = new THREE.Vector3(0, 1, 0);
      trees.forEach(([x, z], i) => { const s = .8 + rnd(x + z) * .6; M.compose(new THREE.Vector3(x, 0, z), q.setFromAxisAngle(up, rnd(x) * 6), new THREE.Vector3(s, s * (.9 + rnd(z) * .3), s)); A.setMatrixAt(i, M); B.setMatrixAt(i, M); B.setColorAt(i, col.setHSL(.25 + rnd(x * 3) * .06, .4, .33 + rnd(z * 3) * .12)); }); A.computeBoundingSphere(); B.computeBoundingSphere(); G.add(A, B); }
    G.userData = { x: (tx + .5) * this.T, z: (tz + .5) * this.T }; this.scene.add(G); return G;
  }
  update(x, z, max = 1) {                // construit au plus « max » carrés, les plus proches d'abord ; renvoie ce qui reste
    const c = Math.ceil(this.radius / this.T), cx = Math.floor(x / this.T), cz = Math.floor(z / this.T), todo = [];
    for (let i = -c; i <= c; i++) for (let j = -c; j <= c; j++) { const k = (cx + i) + ',' + (cz + j), d = Math.hypot((cx + i + .5) * this.T - x, (cz + j + .5) * this.T - z); if (d < this.radius + 180 && !this.tiles.has(k)) todo.push([d, k]); }
    todo.sort((a, b) => a[0] - b[0]); for (const [, k] of todo.slice(0, max)) this.tiles.set(k, this.tile(k));
    for (const g of this.tiles.values()) g.visible = Math.hypot(g.userData.x - x, g.userData.z - z) < this.radius + 180;
    return Math.max(0, todo.length - max);
  }
  hit(x, z, r) {                         // repousse un cercle hors des murs : [dx, dz, nx, nz] ou null
    let out = null, best = r; const cx = Math.floor(x / WALL), cz = Math.floor(z / WALL);
    for (let i = -1; i <= 1; i++) for (let j = -1; j <= 1; j++) for (const s of this.walls.get((cx + i) * 4096 + cz + j) || []) {
      const vx = s[2] - s[0], vz = s[3] - s[1], q = vx * vx + vz * vz, t = q ? Math.max(0, Math.min(1, ((x - s[0]) * vx + (z - s[1]) * vz) / q)) : 0, dx = x - s[0] - vx * t, dz = z - s[1] - vz * t, d = Math.hypot(dx, dz);
      if (d < best) { best = d; const k = d || 1e-6; out = [dx / k * (r - d), dz / k * (r - d), dx / k, dz / k]; }
    }
    return out;
  }
  // --- monuments, dessinés pour le jeu -------------------------------------------------------------
  geo(lat, lon) { const [a, o] = this.origin; return [(lon - o) * 111320 * Math.cos(a * Math.PI / 180), (a - lat) * 111195]; }
  ramparts() {                            // murs d'enceinte crénelés
    const M = new Mesh3(false), H = 8, m = new THREE.MeshLambertMaterial({ color: 0xd9ccae, side: THREE.DoubleSide });
    for (const r of this.d.ramparts || []) for (let i = 2; i < r.length; i += 2) { const [ax, az, bx, bz] = [r[i - 2], r[i - 1], r[i], r[i + 1]].map(v => v / 10), d = Math.hypot(bx - ax, bz - az); if (d < .3) continue; this.wall(ax, az, bx, bz); const nx = -(bz - az) / d, nz = (bx - ax) / d, slab = (s0, s1, y0, y1, w) => { const p = (s, o, y) => [ax + (bx - ax) * s / d + nx * o, y, az + (bz - az) * s / d + nz * o]; for (const q of [1, -1]) { const b = M.p.length / 3; for (const v of [p(s0, w * q, y0), p(s1, w * q, y0), p(s1, w * q, y1), p(s0, w * q, y1)]) M.v(...v, nx * q, 0, nz * q); M.i.push(b, b + 1, b + 2, b, b + 2, b + 3); } const b = M.p.length / 3; for (const v of [p(s0, w, y1), p(s1, w, y1), p(s1, -w, y1), p(s0, -w, y1)]) M.v(...v, 0, 1, 0); M.i.push(b, b + 1, b + 2, b, b + 2, b + 3); }; slab(0, d, 0, H, .9); for (let s = .4; s < d - 1; s += 2.6) slab(s, Math.min(d, s + 1.4), H, H + 1.1, .9); }
    if (M.p.length) this.scene.add(M.build(m));
  }
  boutique(data) {                        // la boutique de la maison : façade bleue, enseigne et ordinateur géant qui sourit
    for (const l of Object.values(data.shops)) for (const [x, z, deg, , , name] of l) { if (!/^Espace Informatique/.test(name)) continue; const a = deg * Math.PI / 180, G = new THREE.Group(); G.position.set(x / 10, 0, z / 10); G.rotation.y = Math.PI - a; const c = document.createElement('canvas'); c.width = 1024; c.height = 224; const g = c.getContext('2d'); g.fillStyle = '#0f4fa8'; g.fillRect(0, 0, 1024, 224); g.strokeStyle = '#ffd21f'; g.lineWidth = 12; g.strokeRect(8, 8, 1008, 208); g.fillStyle = '#fff'; g.textAlign = 'center'; g.font = '800 84px system-ui,sans-serif'; g.fillText('ESPACE INFORMATIQUE', 512, 104, 960); g.fillStyle = '#ffd21f'; g.font = '700 62px system-ui,sans-serif'; g.fillText('de Vincennes · proappli.com', 512, 180, 940); const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
      const add = (geo, mat, X, Y, Z) => { const o = new THREE.Mesh(geo, mat); o.position.set(X, Y, Z); G.add(o); return o; }, L = v => new THREE.MeshLambertMaterial({ color: v }), sign = new THREE.MeshBasicMaterial({ map: t }); add(new THREE.BoxGeometry(9.4, 2.1, .3), L(0x0b356f), 0, 5, .35); add(new THREE.PlaneGeometry(9.2, 2), sign, 0, 5, .52);
      const f = document.createElement('canvas'); f.width = 256; f.height = 192; const k = f.getContext('2d'); k.fillStyle = '#12b5e8'; k.fillRect(0, 0, 256, 192); k.fillStyle = '#fff'; k.beginPath(); k.arc(88, 74, 17, 0, 7); k.arc(168, 74, 17, 0, 7); k.fill(); k.strokeStyle = '#fff'; k.lineWidth = 13; k.lineCap = 'round'; k.beginPath(); k.arc(128, 98, 48, .35, 2.79); k.stroke(); const ft = new THREE.CanvasTexture(f); ft.colorSpace = THREE.SRGBColorSpace; add(new THREE.BoxGeometry(3.6, 2.8, .5), L(0x23272e), 0, 8, 1.2); add(new THREE.PlaneGeometry(3.2, 2.4), new THREE.MeshBasicMaterial({ map: ft }), 0, 8, 1.46); add(new THREE.BoxGeometry(.5, .5, 1.2), L(0x23272e), 0, 6.4, .6); this.scene.add(G); }
  }
  landmarks() {
    const S = this.scene, L = (c, o = {}) => new THREE.MeshLambertMaterial({ color: c, ...o }), stone = L(0xd8ccb0), gold = L(0xd9a92e, { emissive: 0x3a2600 }), iron = this.m.iron = L(0x8a6a48, { map: lattice(), alphaTest: .4, side: THREE.DoubleSide, emissive: 0xffb84d, emissiveIntensity: 0, fog: false }), ironS = this.m.ironS = L(0x7a5c3e, { emissive: 0xffb84d, emissiveIntensity: 0, fog: false });
    const put = (lat, lon, a) => { const g = new THREE.Group(), [x, z] = this.geo(lat, lon); g.position.set(x, 0, z); g.rotation.y = -a * Math.PI / 180; S.add(g); return g; };
    const box = (g, m, w, h, d, x, y, z) => { const b = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), m); b.position.set(x, y + h / 2, z); g.add(b); return b; };
    const solid = (g, x, z, w, d) => { const c = Math.cos(g.rotation.y), s = Math.sin(g.rotation.y), P = [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([i, j]) => { const u = x + i * w / 2, v = z + j * d / 2; return [g.position.x + u * c + v * s, g.position.z - u * s + v * c]; }); P.forEach((p, i) => this.wall(...p, ...P[(i + 1) % 4])); };
    this.m.glass = new THREE.MeshLambertMaterial(); this.ramparts();
    if (this.d.city === 'vincennes') {     // donjon : 52 m, quatre tourelles rondes, créneaux ; flèche de la Sainte-Chapelle
      const K = put(48.84272, 2.43468, 7), pale = L(0xe2d6ba), slate = L(0x55626e), dark = L(0x3a352d); box(K, pale, 16.5, 50, 16.5, 0, 0, 0); box(K, pale, 18, 2.4, 18, 0, 46, 0); solid(K, 0, 0, 24, 24);
      const teeth = (g, r, y, n, s) => { for (let i = 0; i < n; i++) { const a = i / n * 6.283; box(g, pale, s, 1.3, s, Math.cos(a) * r[0], y, Math.sin(a) * r[1]); } }; for (const i of [-1, 1]) for (const j of [-1, 1]) { const c = new THREE.Mesh(new THREE.CylinderGeometry(3.3, 3.5, 52, 18), pale); c.position.set(i * 8.3, 26, j * 8.3); K.add(c); const q = new THREE.Group(); q.position.set(i * 8.3, 0, j * 8.3); K.add(q); teeth(q, [3, 3], 52, 8, .9); } for (let v = -6; v <= 6; v += 2.4) for (const q of [-8.6, 8.6]) { box(K, pale, 1.3, 1.4, .8, v, 48.4, q); box(K, pale, .8, 1.4, 1.3, q, 48.4, v); } for (const y of [9, 18, 27, 36]) for (const u of [-2.6, 2.6]) for (const q of [-8.3, 8.3]) { box(K, dark, 1.1, 3, .12, u, y, q); box(K, dark, .12, 3, 1.1, q, y, u); }
      const flag = box(K, L(0x2b4fb0), 3, 1.8, .06, 1.6, 58, 0); box(K, dark, .15, 10, .15, 0, 50, 0); this.flag = flag; const H = put(48.84233, 2.43651, 7), roof = new THREE.Mesh(new THREE.CylinderGeometry(.1, 7.6, 13, 4, 1).rotateY(Math.PI / 4), slate); roof.scale.set(3.1, 1, 1); roof.position.set(0, 26.5, 0); H.add(roof); const sp = new THREE.Mesh(new THREE.ConeGeometry(1.3, 14, 8), slate); sp.position.set(0, 38, 0); H.add(sp); for (let i = -3; i <= 3; i++) for (const q of [-1, 1]) { const p = new THREE.Mesh(new THREE.ConeGeometry(.8, 6, 6), pale); p.position.set(i * 5.5, 23, q * 6.5); H.add(p); } return;
    }
    // Tour Eiffel
    const T = put(48.85826, 2.29448, 45), prof = [[0, 62, 25], [28, 47, 19], [57, 34, 15], [88, 24, 11], [115, 18, 9]], M = new Mesh3(true);
    const face = (a, b, c, d, n) => { const q = M.p.length / 3; [[a, 0, 0], [b, 1, 0], [c, 1, 2], [d, 0, 2]].forEach(([p, u, v]) => M.v(...p, ...n, u, v)); M.i.push(q, q + 1, q + 2, q, q + 2, q + 3); };
    for (let i = 1; i < prof.length; i++) for (const sx of [-1, 1]) for (const sz of [-1, 1]) { const [y0, o0, w0] = prof[i - 1], [y1, o1, w1] = prof[i], C = (y, o, w) => [[sx * o, y, sz * o], [sx * (o - w), y, sz * o], [sx * (o - w), y, sz * (o - w)], [sx * o, y, sz * (o - w)]], A = C(y0, o0, w0), B = C(y1, o1, w1); for (let k = 0; k < 4; k++) face(A[k], A[(k + 1) % 4], B[(k + 1) % 4], B[k], [sx * .7, .3, sz * .7]); }
    const spire = [[115, 17], [150, 11], [200, 7], [276, 4]]; for (let i = 1; i < spire.length; i++) { const [y0, a] = spire[i - 1], [y1, b] = spire[i], P = (y, o) => [[-o, y, -o], [o, y, -o], [o, y, o], [-o, y, o]], A = P(y0, a), B = P(y1, b); for (let k = 0; k < 4; k++) face(A[k], A[(k + 1) % 4], B[(k + 1) % 4], B[k], [[0, 0, -1], [1, 0, 0], [0, 0, 1], [-1, 0, 0]][k]); }
    T.add(M.build(iron)); box(T, ironS, 72, 5, 72, 0, 55, 0); box(T, ironS, 40, 4, 40, 0, 113, 0); box(T, ironS, 13, 6, 13, 0, 274, 0); box(T, ironS, 2, 44, 2, 0, 280, 0); for (const i of [-1, 1]) for (const j of [-1, 1]) solid(T, i * 49.5, j * 49.5, 25, 25);
    // Arc de Triomphe
    const A = put(48.87379, 2.29503, 115.5); for (const i of [-1, 1]) { box(A, stone, 15, 29, 22, i * 15, 0, 0); solid(A, i * 15, 0, 15, 22); } box(A, stone, 45, 14, 22, 0, 29, 0); box(A, L(0xc9bc9d), 47, 3, 24, 0, 43, 0); box(A, stone, 43, 5, 20, 0, 46, 0); const arch = new THREE.Mesh(new THREE.TorusGeometry(7.5, 1.2, 6, 14, Math.PI), stone); arch.position.set(0, 21.5, 10.6); A.add(arch, arch.clone().translateZ(-21.2));
    // Obélisque, pyramide, dômes, Notre-Dame
    const O = put(48.86547, 2.32112, 0); box(O, stone, 5, 4, 5, 0, 0, 0); box(O, L(0xd0a77a), 2.2, 20, 2.2, 0, 4, 0); const tip = new THREE.Mesh(new THREE.ConeGeometry(1.5, 3, 4, 1), gold); tip.position.y = 25.5; tip.rotation.y = Math.PI / 4; O.add(tip); solid(O, 0, 0, 5, 5);
    const Y = put(48.86101, 2.33586, 26), gl = new THREE.Mesh(new THREE.ConeGeometry(25, 21.6, 4, 1), L(0x9fd0e6, { transparent: true, opacity: .72, emissive: 0x5fb4d8, emissiveIntensity: .25 })); gl.position.y = 10.8; gl.rotation.y = Math.PI / 4; this.m.glass = gl.material; Y.add(gl); solid(Y, 0, 0, 35, 35);
    const dome = (lat, lon, r, y, m, H) => { const g = put(lat, lon, 0), c = new THREE.Mesh(new THREE.CylinderGeometry(r, r, y, 20), stone), s = new THREE.Mesh(new THREE.SphereGeometry(r, 20, 10, 0, 7, 0, Math.PI / 2), m); c.position.y = y / 2; s.position.y = y; s.scale.y = 1.25; g.add(c, s); box(g, m, r * .3, H, r * .3, 0, y + r * 1.2, 0); };
    dome(48.85505, 2.31258, 13, 62, gold, 28); dome(48.84622, 2.34611, 12, 58, L(0x9aa5a8), 12); dome(48.87196, 2.33158, 11, 40, L(0x5f9c86), 6); dome(48.85705, 2.33706, 7, 34, L(0x8d989c), 7);
    const N = put(48.85297, 2.34958, 116); for (const i of [-1, 1]) box(N, stone, 13, 69, 13, i * 14, 0, 0); box(N, stone, 41, 45, 13, 0, 0, .3); const rose = new THREE.Mesh(new THREE.CircleGeometry(5, 20), L(0x6a7fb0, { emissive: 0x334477 })); rose.position.set(0, 33, 7.0); N.add(rose); const sp = new THREE.Mesh(new THREE.ConeGeometry(3, 50, 8), L(0x7c8a8e)); sp.position.set(0, 71, -62); N.add(sp);
  }
}
