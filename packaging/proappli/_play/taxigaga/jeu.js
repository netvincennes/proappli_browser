// SPDX-License-Identifier: AGPL-3.0-or-later
// Taxi Gaga : conduite, clients, trafic, sons et écrans. Jeu original de ProAppli ; three.js (MIT) et OpenStreetMap (ODbL).
import * as THREE from './lib/three.module.min.js';
import { Paris } from './monde.js?v=1.0.0';

const $ = id => document.getElementById(id), FR = (navigator.language || 'fr').toLowerCase().startsWith('fr'), T = (f, e) => FR ? f : e;
const pick = a => a[Math.floor(Math.random() * a.length)], clamp = (v, a, b) => Math.max(a, Math.min(b, v)), money = n => Math.round(n).toLocaleString(FR ? 'fr-FR' : 'en-GB') + ' €';
document.documentElement.lang = FR ? 'fr' : 'en';
const CARS = [
  { id: 'gaga', name: T('La Gaga', 'The Gaga'), info: T('équilibrée', 'balanced'), color: 0xffcf1a, acc: 11, max: 39, grip: 9, need: 0 },
  { id: 'puce', name: T('La Puce', 'The Flea'), info: T('vive en ville', 'nimble'), color: 0xff6f91, acc: 13.5, max: 35, grip: 11.5, need: 1500 },
  { id: 'fusee', name: T('La Fusée', 'The Rocket'), info: T('rapide, glissante', 'fast, slippery'), color: 0x4fd1c5, acc: 13, max: 50, grip: 7, need: 5000 }];
const SKIES = { jour: [T('Jour', 'Day'), 0x9fcbe8, 2.1, 1.5, 0xfff4e0, 0], soir: [T('Coucher de soleil', 'Sunset'), 0xf0a67c, 1.5, 1.5, 0xffb070, .35], nuit: [T('Nuit', 'Night'), 0x121a33, .75, .35, 0x9fb4ff, 1], pluie: [T('Pluie', 'Rain'), 0x8a949e, 1.6, .6, 0xdfe6ee, .25] };
const QUAL = { leger: [T('Légers', 'Light'), 380, .7, 14], normal: [T('Normaux', 'Normal'), 620, 1, 26], beau: [T('Beaux', 'High'), 950, 1.5, 36] };
const phone = matchMedia('(pointer:coarse)').matches;
let save = { best: 0, total: 0, rides: 0, car: 'gaga', sky: 'jour', q: phone ? 'leger' : 'normal', son: true, musique: true };
try { save = { ...save, ...JSON.parse(localStorage.getItem('taxigaga') || '{}') }; } catch { /* premier lancement */ }
const keep = () => { try { localStorage.setItem('taxigaga', JSON.stringify(save)); } catch { /* stockage refusé */ } };
const say = t => { $('annonce').textContent = ''; setTimeout(() => { $('annonce').textContent = t; }, 60); };
const ui = window.PBGames && PBGames.ui ? PBGames.ui({ game: 'taxigaga', best: 10 }) : null;

// --- scène ------------------------------------------------------------------------------------------
let renderer;
try { renderer = new THREE.WebGLRenderer({ canvas: $('vue'), antialias: true, powerPreference: 'high-performance' }); } catch { renderer = null; }
const scene = new THREE.Scene(), cam = new THREE.PerspectiveCamera(64, 1, .3, 5000), hemi = new THREE.HemisphereLight(0xffffff, 0x8d8a80, 2), sun = new THREE.DirectionalLight(0xffffff, 1.5);
scene.add(hemi, sun); scene.fog = new THREE.Fog(0x9fcbe8, 200, 700); scene.background = new THREE.Color(0x9fcbe8);
let city = null, rain = null;
function size() { if (!renderer) return; renderer.setPixelRatio(Math.min(devicePixelRatio || 1, QUAL[save.q][2] > 1 ? 2 : 1.5) * Math.min(1, QUAL[save.q][2])); renderer.setSize(innerWidth, innerHeight, false); cam.aspect = innerWidth / innerHeight; cam.updateProjectionMatrix(); }
addEventListener('resize', size);
function sky() {
  const [, c, h, s, sc, night] = SKIES[save.sky], R = QUAL[save.q][1]; hemi.intensity = h; sun.intensity = s; sun.color.set(sc); sun.position.set(-.6, save.sky === 'soir' ? .35 : 1, .5); scene.background.set(c); scene.fog.color.set(c); scene.fog.near = R * .35; scene.fog.far = R;
  if (city) { city.radius = R; city.m.wall.emissiveIntensity = night; city.m.iron.emissiveIntensity = city.m.ironS.emissiveIntensity = night * .8; city.m.glass.emissiveIntensity = .2 + night * .7; }
  if (rain) { scene.remove(rain); rain = null; }
  if (save.sky === 'pluie') { const p = []; for (let i = 0; i < 900; i++) { const x = (Math.random() - .5) * 60, y = Math.random() * 25, z = (Math.random() - .5) * 60; p.push(x, y, z, x, y + .7, z); } const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(p, 3)); rain = new THREE.LineSegments(g, new THREE.LineBasicMaterial({ color: 0xd5e2ee, transparent: true, opacity: .4 })); rain.frustumCulled = false; scene.add(rain); }
}

// --- voitures ---------------------------------------------------------------------------------------
const lam = (c, o = {}) => new THREE.MeshLambertMaterial({ color: c, ...o });
function hull(len, wid, prof) {          // profil de côté [z, y], extrudé en largeur
  const s = new THREE.Shape(prof.map(([z, y]) => new THREE.Vector2(z * len / 2, y))), g = new THREE.ExtrudeGeometry(s, { depth: wid - .16, bevelEnabled: true, bevelSize: .08, bevelThickness: .08, bevelSegments: 2 }); g.translate(0, 0, -(wid - .16) / 2); g.rotateY(Math.PI / 2); return g;
}
const BODY = [[-1, .35], [1, .35], [1, .78], [.86, .92], [.42, .98], [-.55, .98], [-.96, .9], [-1, .7]], CAB = [[-.62, .95], [.42, .95], [.14, 1.45], [-.36, 1.47]];
const wheelG = new THREE.CylinderGeometry(.34, .34, .24, 14).rotateZ(Math.PI / 2), hubG = new THREE.CylinderGeometry(.17, .17, .26, 8).rotateZ(Math.PI / 2);
function makeTaxi(def) {
  const g = new THREE.Group(), body = new THREE.Group(), paint = lam(def.color), dark = lam(0x1d232d), small = def.id === 'puce', len = small ? 3.6 : def.id === 'fusee' ? 4.7 : 4.4, B = new THREE.Mesh(hull(len, 1.8, BODY), paint), C = new THREE.Mesh(hull(len, 1.55, CAB), dark);
  if (small) C.scale.y = 1.12, C.position.y = -.08; if (def.id === 'fusee') B.scale.y = C.scale.y = .92;
  const roof = new THREE.Mesh(new THREE.BoxGeometry(1.5, .07, len * .25), paint); roof.position.set(0, small ? 1.6 : def.id === 'fusee' ? 1.4 : 1.52, len * .055);
  const cv = document.createElement('canvas'); cv.width = 128; cv.height = 40; const x = cv.getContext('2d'); x.fillStyle = '#fff6c8'; x.fillRect(0, 0, 128, 40); x.fillStyle = '#111'; x.font = '900 30px system-ui'; x.textAlign = 'center'; x.fillText('GAGA', 64, 31);
  const sign = new THREE.Mesh(new THREE.BoxGeometry(.9, .28, .3), new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(cv) })); sign.position.set(0, roof.position.y + .18, len * .055);
  const lamp = (c, X, z) => { const m = new THREE.Mesh(new THREE.BoxGeometry(.38, .16, .08), new THREE.MeshBasicMaterial({ color: c })); m.position.set(X, .72, z); body.add(m); return m; };
  lamp(0xfffbe0, -.62, -len / 2 - .06); lamp(0xfffbe0, .62, -len / 2 - .06); const rear = [lamp(0x8a1010, -.62, len / 2 + .06), lamp(0x8a1010, .62, len / 2 + .06)];
  for (const s of [-1, 1]) for (let i = 0; i < 12; i++) if (i % 2) { const k = new THREE.Mesh(new THREE.BoxGeometry(.03, .12, len / 14), dark); k.position.set(s * .99, .84, (i - 5.5) * len / 14); body.add(k); }
  body.add(B, C, roof, sign); g.add(body);
  const wheels = [[-.86, -len * .31], [.86, -len * .31], [-.86, len * .3], [.86, len * .3]].map(([X, z]) => { const w = new THREE.Group(), r = new THREE.Group(); r.add(new THREE.Mesh(wheelG, dark), new THREE.Mesh(hubG, lam(0xc9ced6))); w.add(r); w.position.set(X, .34, z); w.userData.r = r; g.add(w); return w; });
  const sh = new THREE.Mesh(new THREE.PlaneGeometry(2.1, len + .4), new THREE.MeshBasicMaterial({ color: 0, transparent: true, opacity: .3, depthWrite: false })); sh.rotation.x = -Math.PI / 2; sh.position.y = .03; g.add(sh);
  g.userData = { body, wheels, rear }; return g;
}
const N = 36, M4 = new THREE.Matrix4(), Q = new THREE.Quaternion(), V = new THREE.Vector3(), ONE = new THREE.Vector3(1, 1, 1), UP = new THREE.Vector3(0, 1, 0);
const inst = (g, m) => { const i = new THREE.InstancedMesh(g, m, N); i.frustumCulled = false; scene.add(i); return i; };
const wheelsG = (() => { const p = [], n = [], ix = []; for (const [x, z] of [[-.82, -1.35], [.82, -1.35], [-.82, 1.3], [.82, 1.3]]) { const w = wheelG.clone().translate(x, .34, z), b = p.length / 3; p.push(...w.attributes.position.array); n.push(...w.attributes.normal.array); ix.push(...[...w.index.array].map(i => i + b)); } const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(p, 3)); g.setAttribute('normal', new THREE.Float32BufferAttribute(n, 3)); g.setIndex(ix); return g; })();
const tBody = inst(hull(4.2, 1.75, BODY), lam(0xffffff)), tCab = inst(hull(4.2, 1.5, CAB), lam(0x222a35)), tWheel = inst(wheelsG, lam(0x15181d)), traffic = [], PAINT = [0xf4f4f2, 0x23262b, 0x8d949c, 0x9b2d2d, 0x2d4f86, 0x5a6b58, 0xc7b89a, 0x3a3f47];

// --- état -------------------------------------------------------------------------------------------
let car = null, def = CARS[0], state = 'menu', mode = 'service', camMode = 0, clock = 0, cash = 0, rides = 0, streak = 0, fare = null, clients = [], route = null, routeAt = 0, near = null, drift = 0, combo = 0, shake = 0, bestTip = 0;
const P = { x: 0, z: 0, a: 0, vx: 0, vz: 0, st: 0, f: 0, l: 0, spin: 0 }, keys = {}, touch = {};
const ribbon = new THREE.Mesh(new THREE.BufferGeometry(), new THREE.MeshBasicMaterial({ color: 0xffd21f, transparent: true, opacity: .55, depthWrite: false, fog: true })); ribbon.renderOrder = -5; ribbon.frustumCulled = false; scene.add(ribbon);
const beam = new THREE.Mesh(new THREE.CylinderGeometry(4, 4, 60, 24, 1, true), new THREE.MeshBasicMaterial({ color: 0xffd21f, transparent: true, opacity: .28, side: THREE.DoubleSide, depthWrite: false, fog: false })); beam.position.y = 30; beam.visible = false; scene.add(beam);

function person(color, ringColor) {
  const g = new THREE.Group(), skin = lam(pick([0xf1c7a5, 0xc68b5e, 0x8a5a3a, 0xe0ac86, 0x5d3b27])), coat = lam(color), add = (geo, m, x, y, z) => { const o = new THREE.Mesh(geo, m); o.position.set(x, y, z); g.add(o); return o; };
  add(new THREE.CylinderGeometry(.2, .3, .85, 8), coat, 0, 1.1, 0); add(new THREE.CylinderGeometry(.09, .08, .75, 6), lam(0x2b3040), -.12, .37, 0); add(new THREE.CylinderGeometry(.09, .08, .75, 6), lam(0x2b3040), .12, .37, 0); add(new THREE.SphereGeometry(.2, 10, 8), skin, 0, 1.72, 0);
  if (Math.random() < .5) add(new THREE.CylinderGeometry(.24, .22, .08, 10), lam(pick([0xb3261e, 0x22304f, 0x222222])), .04, 1.9, 0);
  const arm = new THREE.Group(); arm.position.set(.26, 1.42, 0); const a = new THREE.Mesh(new THREE.CylinderGeometry(.06, .06, .65, 6), coat); a.position.y = .32; arm.add(a); g.add(arm); g.userData.arm = arm;
  const r = new THREE.Mesh(new THREE.TorusGeometry(6, .2, 6, 36), new THREE.MeshBasicMaterial({ color: ringColor })); r.rotation.x = Math.PI / 2; r.position.y = .1; g.add(r); const d = new THREE.Mesh(new THREE.OctahedronGeometry(.55), new THREE.MeshBasicMaterial({ color: ringColor })); d.position.y = 3.6; g.add(d); g.userData.gem = d; return g;
}
const WHO = [T('Une mamie pressée', 'A granny in a hurry'), T('Un mime', 'A mime'), T('Une star incognito', 'A star in disguise'), T('Un boulanger', 'A baker'), T('Un touriste perdu', 'A lost tourist'), T('Une danseuse du cabaret', 'A cabaret dancer'), T('Un détective', 'A detective'), T('Une cheffe étoilée', 'A top chef'), T('Un étudiant en retard', 'A late student'), T('Un accordéoniste', 'An accordion player'), T('Une championne d’échecs', 'A chess champion'), T('Un poète', 'A poet')];
const HELLO = [T('Vite, mon soufflé retombe !', 'Quick, my soufflé is sinking!'), T('Suivez ce pigeon ! Non, je plaisante.', 'Follow that pigeon! Just kidding.'), T('Je vous fais confiance… enfin, presque.', 'I trust you… well, almost.'), T('Mon chat m’attend pour dîner.', 'My cat is waiting for dinner.'), T('On m’a dit que vous étiez gaga. Parfait.', 'They told me you were gaga. Perfect.'), T('J’ai un rendez-vous et une baguette tiède.', 'I have a date and a warm baguette.')];
const OUCH = [T('Aïe ! Ma baguette !', 'Ouch! My baguette!'), T('C’était un mur, ça ?', 'Was that a wall?'), T('Je préférais le métro !', 'I liked the metro better!'), T('Mon chapeau !', 'My hat!')], WOW = [T('Encore ! Encore !', 'Again! Again!'), T('Quelle glissade !', 'What a slide!'), T('Oh là là !', 'Ooh là là!')], BYE = [T('Merci, gardez la monnaie !', 'Thanks, keep the change!'), T('Je me sens vivant !', 'I feel alive!'), T('Plus vite que le métro !', 'Faster than the metro!')];

function shout(t, ms = 1300) { const c = $('cri'); c.textContent = t; c.classList.add('on'); clearTimeout(c.t); c.t = setTimeout(() => c.classList.remove('on'), ms); }
function talk(t) { const c = $('dit'); c.textContent = '« ' + t + ' »'; c.classList.add('on'); clearTimeout(c.t); c.t = setTimeout(() => c.classList.remove('on'), 3800); }

// --- sons, tous fabriqués par le navigateur ------------------------------------------------------------
const A = { ctx: null };
function audio() {
  if (A.ctx) { A.ctx.resume(); return; } const C = window.AudioContext || window.webkitAudioContext; if (!C) return; const c = A.ctx = new C(); A.out = c.createGain(); A.out.gain.value = save.son ? .5 : 0; A.out.connect(c.destination);
  const lp = c.createBiquadFilter(); lp.type = 'lowpass'; lp.frequency.value = 500; A.lp = lp; A.eng = c.createGain(); A.eng.gain.value = 0; lp.connect(A.eng); A.eng.connect(A.out); A.o = [1, 1.51].map((k, i) => { const o = c.createOscillator(); o.type = i ? 'square' : 'sawtooth'; o.frequency.value = 40 * k; o.connect(lp); o.start(); return o; });
  const b = c.createBuffer(1, c.sampleRate, c.sampleRate), d = b.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1; A.noise = b; const n = c.createBufferSource(), bp = c.createBiquadFilter(); n.buffer = b; n.loop = true; bp.type = 'bandpass'; bp.frequency.value = 1500; bp.Q.value = 3; A.skid = c.createGain(); A.skid.gain.value = 0; n.connect(bp); bp.connect(A.skid); A.skid.connect(A.out); n.start();
  A.mus = c.createGain(); A.mus.gain.value = save.musique ? .16 : 0; A.mus.connect(A.out); A.next = c.currentTime + .3; A.step = 0; setInterval(waltz, 120);
}
function note(f, t, d, v, type = 'triangle', to = A.out) { const c = A.ctx, o = c.createOscillator(), g = c.createGain(); o.type = type; o.frequency.value = f; g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(v, t + .015); g.gain.exponentialRampToValueAtTime(.001, t + d); o.connect(g); g.connect(to); o.start(t); o.stop(t + d + .05); }
const CH = [[57, 60, 64], [57, 60, 64], [62, 65, 69], [62, 65, 69], [64, 68, 71], [64, 68, 74], [57, 60, 64], [64, 68, 71]], hz = m => 440 * 2 ** ((m - 69) / 12); let mel = 76;
function waltz() { if (!A.ctx || !save.musique || !save.son || state !== 'jeu') { if (A.ctx) A.next = Math.max(A.next, A.ctx.currentTime + .1); return; } while (A.next < A.ctx.currentTime + .4) { const i = A.step, ch = CH[Math.floor(i / 6) % 8], b = i % 6, t = A.next, s = .15; if (b === 0) note(hz(ch[0] - 12), t, .4, .9, 'triangle', A.mus); if (b === 2 || b === 4) for (const n of ch) note(hz(n), t, .16, .28, 'sawtooth', A.mus); if (Math.random() < .72) { const c = [...ch, ch[0] + 12, ch[1] + 12, ch[2] + 12].map(n => n + 12); mel = c.reduce((a, n) => Math.abs(n - mel + (Math.random() * 8 - 4)) < Math.abs(a - mel) ? n : a, pick(c)); note(hz(mel), t, .28, .5, 'square', A.mus); note(hz(mel) * 1.006, t, .28, .4, 'sawtooth', A.mus); } A.next += s; A.step++; } }
const jingle = l => { if (A.ctx) l.forEach((n, i) => note(hz(n), A.ctx.currentTime + i * .09, .3, .35, 'square')); };
function bang(v) { if (!A.ctx) return; const c = A.ctx, s = c.createBufferSource(), g = c.createGain(), f = c.createBiquadFilter(); s.buffer = A.noise; f.type = 'lowpass'; f.frequency.value = 700; g.gain.setValueAtTime(v, c.currentTime); g.gain.exponentialRampToValueAtTime(.001, c.currentTime + .3); s.connect(f); f.connect(g); g.connect(A.out); s.start(0, Math.random() * .5, .32); }
function horn() { if (A.ctx) for (const f of [392, 494]) note(f, A.ctx.currentTime, .45, .3, 'sawtooth'); for (const t of traffic) if (Math.hypot(t.x - P.x, t.z - P.z) < 30) t.flee = 2; }
function volumes() { if (A.ctx) { A.out.gain.value = save.son ? .5 : 0; A.mus.gain.value = save.musique ? .16 : 0; } }

// --- clients et courses ------------------------------------------------------------------------------
function randomKerb(x, z, a, b) { for (let i = 0; i < 80; i++) { const r = a + Math.random() * (b - a), t = Math.random() * 6.283, n = city.nearest(x + Math.sin(t) * r, z + Math.cos(t) * r, 1); if (n && n.e.len > 25 && n.d < 60) { const s = clamp(n.s, 10, n.e.len - 10), k = city.kerb(n.e, s), d = Math.hypot(k.x - x, k.z - z); if (d > a * .7 && d < b * 1.3) return k; } } return null; }
const KIND = [[0x5be37a, 350, 800], [0xffd21f, 800, 1600], [0xff5a4d, 1600, 3200]];
function newClient(i, first) {
  const k = randomKerb(P.x, P.z, first ? 40 : 110, first ? 90 : 330); if (!k) return; const kind = clients.filter(c => c.kind === 0).length ? Math.floor(Math.random() * 3) : 0, g = person(pick([0xc0392b, 0x2e86ab, 0x8e44ad, 0x27ae60, 0xe67e22, 0x34495e]), KIND[kind][0]); g.position.set(k.x, 0, k.z); scene.add(g); clients.push({ ...k, kind, g, who: pick(WHO), t: Math.random() * 6 });
}
function drop(c) { scene.remove(c.g); clients = clients.filter(o => o !== c); }
function destination(kind) {
  const [, a, b] = KIND[kind], ok = city.places.filter(p => { const d = Math.hypot(p.x - P.x, p.z - P.z); return d > a * .75 && d < b * .85; }); if (ok.length && Math.random() < .75) return pick(ok);
  const k = randomKerb(P.x, P.z, a * .7, b * .75); return k && { ...k, name: k.e.name || T('Une petite rue', 'A little street') };
}
function board(c) {
  const to = destination(c.kind); if (!to) return; drop(c); clients.slice().forEach(drop); const r = city.route(city.nearest(P.x, P.z), to), len = r ? r.len : 600;
  fare = { who: c.who, to, len, t: 0, par: len / 15 + 7, mood: 60, base: 5 + len / 100 * 1.7, hits: 0, style: 0 }; route = r; routeAt = 0; if (mode === 'service') clock += len / (30 + rides * .6) + 3; beam.position.set(to.x, 30, to.z); beam.visible = true; jingle([72, 76, 79]); shout(to.name, 1900); talk(pick(HELLO)); say(T('Client à bord, direction ', 'Passenger on board, going to ') + to.name);
}
function deliver() {
  const f = fare, quick = clamp(1.6 - f.t / f.par, 0, 1), tip = f.base * (f.mood / 100) * .5 + f.style + f.base * quick * .6; streak = f.mood >= 45 && f.t < f.par * 1.7 ? Math.min(streak + 1, 10) : 0; const mult = 1 + streak * .1, won = Math.round((f.base + tip) * mult);
  cash += won; rides++; bestTip = Math.max(bestTip, Math.round(tip)); fare = null; route = null; beam.visible = false; ribbon.geometry.setDrawRange(0, 0); if (mode === 'service') clock += Math.max(5, 11 - rides * .4) + quick * 13; jingle([72, 76, 79, 84, 88]);
  const word = quick > .75 ? T('GAGA !', 'GAGA!') : quick > .4 ? T('Super !', 'Great!') : quick > 0 ? T('Pas mal', 'Not bad') : T('Enfin…', 'At last…'); shout(word + ' +' + won + ' €', 1900); talk(f.mood < 35 ? T('Plus jamais ça !', 'Never again!') : pick(BYE)); say(T('Course terminée, plus ', 'Ride done, plus ') + won + ' euros'); for (let i = 0; i < 3; i++) newClient(i);
}

// --- trafic ------------------------------------------------------------------------------------------
function spawn(t, far) {
  for (let i = 0; i < 25; i++) { const a = Math.random() * 6.283, r = far + Math.random() * 170, n = city.nearest(P.x + Math.sin(a) * r, P.z + Math.cos(a) * r, 1); if (!n || n.e.w < 7 || n.e.len < 30) continue; const p = city.at(n.e, n.s); if (Math.hypot(p.x - P.x, p.z - P.z) < far * .8 || traffic.some(o => o !== t && Math.hypot(o.x - p.x, o.z - p.z) < 14)) continue; Object.assign(t, { jam: 0, e: n.e, s: n.s, dir: n.e.one || Math.random() < .5 ? 1 : -1, v: 6, want: 8 + Math.random() * 5, lane: Math.random(), x: p.x, z: p.z, a: 0, hit: 0, flee: 0, ok: true, first: true }); return; }
  t.ok = false;
}
function cars(dt) {
  const n = QUAL[save.q][3]; traffic.length = Math.min(traffic.length, n); while (traffic.length < n) { const t = {}; traffic.push(t); spawn(t, 60); tBody.setColorAt(traffic.length - 1, new THREE.Color(pick(PAINT))); tBody.instanceColor.needsUpdate = true; }
  traffic.forEach((t, i) => {
    const d = Math.hypot(t.x - P.x, t.z - P.z); if (!t.ok || d > 330 || t.hit > 3) { spawn(t, 150); if (!t.ok) { t.x = P.x + 999; t.z = P.z; return; } }
    if (t.hit) { t.hit += dt; t.x += t.kx * dt; t.z += t.kz * dt; t.a += t.ks * dt; const k = Math.exp(-2.2 * dt); t.kx *= k; t.kz *= k; t.ks *= k; const h = city.hit(t.x, t.z, 1); if (h) { t.x += h[0]; t.z += h[1]; t.kx *= .5; t.kz *= .5; } }
    else {
      let go = t.want + (t.flee > 0 ? 5 : 0); t.flee -= dt; const fx = Math.sin(t.a), fz = -Math.cos(t.a); for (const o of t.jam > 3 ? [P] : [P, ...traffic]) if (o !== t) { const x = o.x - t.x, z = o.z - t.z, f = x * fx + z * fz; if (f > 0 && f < 11 && Math.abs(x * fz - z * fx) < 1.7) go = Math.min(go, Math.max(0, (f - 5.5) * 1.6)); }
      const end = t.dir > 0 ? t.e.len - t.s : t.s; if (end < 14) go = Math.min(go, 6); t.v += clamp(go - t.v, -14 * dt, 4 * dt); t.jam = t.v < .6 ? (t.jam || 0) + dt : t.jam > 3 ? t.jam + dt : 0; if (t.jam > 6) t.jam = 0; // un bouchon se défait seul
      t.s += t.dir * t.v * dt;
      if (t.s < 0 || t.s > t.e.len) { const node = t.s < 0 ? t.e.a : t.e.b, over = t.s < 0 ? -t.s : t.s - t.e.len, all = city.nodes[node].e.filter(e => !e.one || e.a === node), o = all.filter(e => e !== t.e); const e = pick(o.length ? o : all.length ? all : [t.e]); t.e = e; t.dir = e.a === node ? 1 : -1; t.s = t.dir > 0 ? over : e.len - over; }
      const p = city.at(t.e, t.s), dx = p.dx * t.dir, dz = p.dz * t.dir, w = t.e.w, o = t.e.one ? (Math.floor(t.lane * Math.max(1, Math.floor(w / 3.4))) + .5) / Math.max(1, Math.floor(w / 3.4)) * w - w / 2 : w / 4, x = p.x - dz * o, z = p.z + dx * o, k = t.first ? 1 : 1 - Math.exp(-5 * dt); t.x += (x - t.x) * k; t.z += (z - t.z) * k; let da = Math.atan2(dx, -dz) - t.a; da = Math.atan2(Math.sin(da), Math.cos(da)); t.a += da * (t.first ? 1 : 1 - Math.exp(-6 * dt)); t.first = false;
    }
    const x = t.x - P.x, z = t.z - P.z, D = Math.hypot(x, z), rel = Math.hypot(P.vx - fxv(t), P.vz - fzv(t));
    if (D < 2.7 && D > .01) { const nx = x / D, nz = z / D, im = P.vx * nx + P.vz * nz; P.x -= nx * (2.7 - D); P.z -= nz * (2.7 - D); if (im > 2) { if (!t.hit || t.hit > .4) { crash(im, true); t.hit = .01; t.kx = nx * im * .9 + P.vx * .2; t.kz = nz * im * .9 + P.vz * .2; t.ks = (Math.random() - .5) * im * .5; } P.vx -= nx * im * .8; P.vz -= nz * im * .8; } }
    else if (D < 3.9 && rel > 13 && !t.hit && !(t.close > clock0 - 3)) { t.close = clock0; style(2, T('Ça frôle !', 'Close shave!')); }
    M4.compose(V.set(t.x, 0, t.z), Q.setFromAxisAngle(UP, -t.a), ONE); for (const m of [tBody, tCab, tWheel]) m.setMatrixAt(i, M4);
  });
  for (const m of [tBody, tCab, tWheel]) { m.count = traffic.length; m.instanceMatrix.needsUpdate = true; }
}
const fxv = t => t.hit ? t.kx : Math.sin(t.a) * t.v, fzv = t => t.hit ? t.kz : -Math.cos(t.a) * t.v; let clock0 = 0, began = 0;
function style(n, word) { if (!fare) return; fare.style += n; fare.mood = Math.min(100, fare.mood + n * 2.5); shout(word + ' +' + n + ' €', 800); if (Math.random() < .3) talk(pick(WOW)); }
function crash(v, soft) { bang(clamp(v / 22, .08, .9)); shake = Math.min(.6, v / 30); drift = 0; if (fare && v > 5) { fare.mood = Math.max(0, fare.mood - v * (soft ? .8 : 1.1)); fare.hits++; if (Math.random() < .5) talk(pick(OUCH)); } }

// --- conduite ----------------------------------------------------------------------------------------
function input() {
  let g = keys.KeyW || keys.ArrowUp || touch.da ? 1 : 0, b = keys.KeyS || keys.ArrowDown || touch.df ? 1 : 0, s = (keys.KeyD || keys.ArrowRight || touch.dd ? 1 : 0) - (keys.KeyA || keys.ArrowLeft || touch.dg ? 1 : 0), h = keys.Space || touch.dh ? 1 : 0;
  const pad = navigator.getGamepads ? [...navigator.getGamepads()].find(p => p && p.mapping === 'standard') : null;
  if (pad) { const v = i => pad.buttons[i] ? pad.buttons[i].value : 0, x = pad.axes[0]; g = Math.max(g, v(7)); b = Math.max(b, v(6)); if (Math.abs(x) > .14) s = x; if (v(14)) s = -1; if (v(15)) s = 1; h = h || v(0); for (const [i, f] of [[2, horn], [3, view], [8, bigMap], [9, pause]]) { const on = v(i) > .5; if (on && !input['b' + i]) f(); input['b' + i] = on; } }
  return { g, b, s, h };
}
function drive(dt) {
  const k = state === 'jeu' ? input() : { g: 0, b: 1, s: 0, h: 0 }, wet = save.sky === 'pluie' ? .72 : 1, fx = Math.sin(P.a), fz = -Math.cos(P.a); let f = P.vx * fx + P.vz * fz, l = -P.vx * fz + P.vz * fx; const v = Math.hypot(P.vx, P.vz);
  P.st += clamp(k.s - P.st, -5.5 * dt, 5.5 * dt); if (!k.s) P.st *= Math.exp(-7 * dt);
  if (k.g) f += def.acc * k.g * Math.max(0, 1 - (f / def.max) ** 2) * dt * (k.h ? .5 : 1); if (k.b) f = f > .5 ? Math.max(0, f - 21 * k.b * wet * dt) : Math.max(-9, f - 7 * k.b * dt); if (!k.g && !k.b) f -= Math.sign(f) * Math.min(Math.abs(f), (1.2 + f * f * .003) * dt);
  if (state !== 'jeu') f *= Math.exp(-3 * dt); if (k.h && f > 0) f = Math.max(0, f - 6 * dt);
  const grip = def.grip * wet * (k.h ? .16 : Math.abs(l) > 4 ? .55 : 1); const l0 = l; l *= Math.exp(-grip * dt * .62); if (f > 1) f = Math.min(Math.max(f, def.max), Math.sqrt(f * f + (l0 * l0 - l * l) * .55));
  const lock = .55 / (1 + Math.abs(f) * .045), yaw = clamp(f / 2.6 * Math.tan(P.st * lock), -2.3, 2.3) * (k.h && f > 5 ? 1.5 : 1); P.a += yaw * dt;
  const nx = Math.sin(P.a), nz = -Math.cos(P.a); // la vitesse garde son cap : l'arrière glisse, puis l'adhérence la redresse
  const wx = fx * f - fz * l, wz = fz * f + fx * l, nf = wx * nx + wz * nz, nl = -wx * nz + wz * nx, top = Math.min(1, def.max * 1.1 / (Math.hypot(wx, wz) || 1)); P.vx = wx * top; P.vz = wz * top; P.x += P.vx * dt; P.z += P.vz * dt; P.f = nf; P.l = nl;
  for (const o of [1.25, -1.25, 0]) { const h = city.hit(P.x + nx * o, P.z + nz * o, .95); if (!h) continue; P.x += h[0]; P.z += h[1]; const im = -(P.vx * h[2] + P.vz * h[3]); if (im > 0) { P.vx += h[2] * im * 1.25; P.vz += h[3] * im * 1.25; P.vx *= .985; P.vz *= .985; if (o) P.a += (o > 0 ? 1 : -1) * clamp((h[2] * -nz + h[3] * nx) * im * .02, -.05, .05); if (im > 3 && clock0 - (P.hitAt || -9) > .35) { P.hitAt = clock0; crash(im); } } }
  if (Math.abs(P.l) > 3.6 && v > 8) { drift += dt; if (drift > .9) { combo++; drift = -.5; style(1 + Math.min(combo, 4), T('Glissade !', 'Drift!')); } } else { drift = Math.max(0, drift - dt * 2); if (v < 5 || Math.abs(P.l) < 1) combo = Math.max(0, combo - dt); }
  if (A.ctx) { const r = Math.abs(P.f) / def.max, gear = (r * 4.2) % 1, F = 42 + gear * 75 + r * 45, t = A.ctx.currentTime; A.o[0].frequency.setTargetAtTime(F, t, .05); A.o[1].frequency.setTargetAtTime(F * 1.51, t, .05); A.lp.frequency.setTargetAtTime(300 + r * 900 + k.g * 350, t, .08); A.eng.gain.setTargetAtTime(state === 'jeu' ? .07 + k.g * .06 : 0, t, .1); A.skid.gain.setTargetAtTime(state === 'jeu' && v > 5 ? clamp((Math.abs(P.l) - 2.4) * .05, 0, .2) : 0, t, .05); }
  const u = car.userData; P.roll = (P.roll || 0) + (clamp(-yaw * f * .006, -.09, .09) - (P.roll || 0)) * Math.min(1, 9 * dt); P.pitch = (P.pitch || 0) + ((k.b && f > 2 ? -.035 : k.g && f < def.max * .7 ? .025 : 0) - (P.pitch || 0)) * Math.min(1, 7 * dt); u.body.rotation.set(P.pitch, 0, P.roll); u.wheels.forEach((w, i) => { if (i < 2) w.rotation.y = -P.st * .45; w.userData.r.rotation.x -= f / .34 * dt; }); for (const r of u.rear) r.material.color.set(k.b ? 0xff2a1a : 0x8a1010);
}
function camera(dt) {
  const v = Math.hypot(P.vx, P.vz), modes = [[7.2, 2.9, 1.3], [12, 6.2, 1], [-.35, 1.32, 1.25]], [back, up, look] = modes[camMode]; let da = P.a - (P.ca ?? P.a); da = Math.atan2(Math.sin(da), Math.cos(da)); P.ca = (P.ca ?? P.a) + da * (camMode === 2 ? 1 : 1 - Math.exp(-6.5 * dt)); const s = Math.sin(P.ca), c = -Math.cos(P.ca), sh = shake * (Math.random() - .5); shake *= Math.exp(-7 * dt);
  cam.position.set(P.x - s * back + sh, up + sh, P.z - c * back); cam.lookAt(P.x + s * 9, look, P.z + c * 9); const fov = 62 + clamp(v, 0, 45) * .42; if (Math.abs(cam.fov - fov) > .2) { cam.fov += (fov - cam.fov) * Math.min(1, 5 * dt); cam.updateProjectionMatrix(); } car.visible = camMode !== 2;
}
const view = () => { camMode = (camMode + 1) % 3; };

// --- plan et GPS --------------------------------------------------------------------------------------
const mc = document.querySelector('#plan canvas').getContext('2d');
function drawRibbon() {
  if (!route || state !== 'jeu') { ribbon.geometry.setDrawRange(0, 0); return; } const p = [], ix = []; let left = 260, last = { x: P.x + Math.sin(P.a) * 3, z: P.z - Math.cos(P.a) * 3 };
  const quad = (a, b) => { const d = Math.hypot(b.x - a.x, b.z - a.z); if (d < .3) return; const nx = -(b.z - a.z) / d * .55, nz = (b.x - a.x) / d * .55, i = p.length / 3; p.push(a.x + nx, 0, a.z + nz, a.x - nx, 0, a.z - nz, b.x + nx, 0, b.z + nz, b.x - nx, 0, b.z - nz); ix.push(i, i + 2, i + 1, i + 1, i + 2, i + 3); };
  for (const q of route.pts.slice(1)) { quad(last, q); left -= Math.hypot(q.x - last.x, q.z - last.z); last = q; if (left < 0) break; } ribbon.material.side = THREE.DoubleSide; ribbon.geometry.dispose(); const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(p, 3)); g.setIndex(ix); ribbon.geometry = g;
}
function minimap() {
  const W = 380, R = 230, k = W / 2 / R; mc.setTransform(1, 0, 0, 1, 0, 0); mc.fillStyle = '#26303f'; mc.fillRect(0, 0, W, W); mc.translate(W / 2, W * .62); mc.rotate(-P.a); mc.scale(k, k); mc.translate(-P.x, -P.z); mc.lineCap = mc.lineJoin = 'round'; mc.strokeStyle = '#8391a8';
  for (const e of city.around(P.x, P.z, R * 1.35)) { mc.lineWidth = e.w; mc.beginPath(); e.p.forEach((q, i) => i ? mc.lineTo(q[0], q[1]) : mc.moveTo(q[0], q[1])); mc.stroke(); }
  if (route) { mc.strokeStyle = '#ffd21f'; mc.lineWidth = 8; mc.beginPath(); route.pts.forEach((q, i) => i ? mc.lineTo(q.x, q.z) : mc.moveTo(q.x, q.z)); mc.stroke(); }
  const dot = (x, z, c) => { const d = Math.hypot(x - P.x, z - P.z), m = Math.min(1, R * .84 / d); mc.fillStyle = c; mc.strokeStyle = '#fff'; mc.lineWidth = 3; mc.beginPath(); mc.arc(P.x + (x - P.x) * m, P.z + (z - P.z) * m, 13, 0, 7); mc.fill(); mc.stroke(); };
  mc.fillStyle = '#cdd5e2'; for (const t of traffic) mc.fillRect(t.x - 2.5, t.z - 2.5, 5, 5); if (fare) dot(fare.to.x, fare.to.z, '#ff5a4d'); for (const c of clients) dot(c.x, c.z, '#' + KIND[c.kind][0].toString(16).padStart(6, '0'));
  mc.setTransform(1, 0, 0, 1, W / 2, W * .62); mc.fillStyle = '#fff'; mc.strokeStyle = '#000'; mc.lineWidth = 3; mc.beginPath(); mc.moveTo(0, -17); mc.lineTo(12, 14); mc.lineTo(0, 7); mc.lineTo(-12, 14); mc.closePath(); mc.stroke(); mc.fill();
}
function bigMap() {
  const g = $('grand'); if (!g.hidden) { g.hidden = true; if (state === 'plan') state = 'jeu'; return; } if (state !== 'jeu') return; state = 'plan'; g.hidden = false; const c = g.firstElementChild, [x0, y0, x1, y1] = city.d.box.map(v => v / 10), s = Math.min(innerWidth * .97 / (x1 - x0), innerHeight * .93 / (y1 - y0)), r = Math.min(2, devicePixelRatio || 1); c.width = (x1 - x0) * s * r; c.height = (y1 - y0) * s * r; c.style.width = (x1 - x0) * s + 'px'; const m = c.getContext('2d'); m.fillStyle = '#26303f'; m.fillRect(0, 0, c.width, c.height); m.setTransform(s * r, 0, 0, s * r, -x0 * s * r, -y0 * s * r);
  const fill = (n, col) => { m.fillStyle = col; for (const t of Object.values(city.d[n])) for (const sh of t) { m.beginPath(); let x = 0, y = 0; const a = sh[0]; for (let i = 0; i < a.length; i += 2) { x += a[i]; y += a[i + 1]; i ? m.lineTo(x / 10, y / 10) : m.moveTo(x / 10, y / 10); } m.fill(); } }; fill('green', '#3f5f43'); fill('water', '#3f7fa8'); m.strokeStyle = '#aeb9ca'; for (const e of city.edges) { m.lineWidth = e.w; m.beginPath(); e.p.forEach((q, i) => i ? m.lineTo(q[0], q[1]) : m.moveTo(q[0], q[1])); m.stroke(); }
  if (route) { m.strokeStyle = '#ffd21f'; m.lineWidth = 16; m.beginPath(); route.pts.forEach((q, i) => i ? m.lineTo(q.x, q.z) : m.moveTo(q.x, q.z)); m.stroke(); } const px = 1 / s; m.font = `600 ${12 * px}px system-ui`; m.textAlign = 'center'; m.lineWidth = 3 * px; for (const p of city.places) { m.strokeStyle = '#141923'; m.fillStyle = '#ffe89a'; m.strokeText(p.name, p.x, p.z); m.fillText(p.name, p.x, p.z); }
  const dot = (x, z, col, r2) => { m.fillStyle = col; m.strokeStyle = '#fff'; m.lineWidth = 2 * px; m.beginPath(); m.arc(x, z, r2 * px, 0, 7); m.fill(); m.stroke(); }; for (const c2 of clients) dot(c2.x, c2.z, '#5be37a', 6); if (fare) dot(fare.to.x, fare.to.z, '#ff5a4d', 9); dot(P.x, P.z, '#ffd21f', 9);
}

// --- déroulement ---------------------------------------------------------------------------------------
function hud() {
  $('temps').hidden = mode !== 'service'; $('temps').textContent = clock.toFixed(clock < 10 ? 1 : 0); $('temps').classList.toggle('vite', clock < 10); $('gain').firstChild.data = money(cash); $('gain').lastElementChild.textContent = streak ? T('série ×', 'streak ×') + (1 + streak * .1).toFixed(1) : ''; $('vit').firstChild.data = Math.round(Math.abs(P.f) * 3.6); $('rue').textContent = near && near.d < 25 ? near.e.name : '';
  const [b, s, h] = $('course').children; h.hidden = !fare; if (fare) { const d = route ? route.len : fare.len; b.textContent = fare.to.name; s.textContent = `${fare.who} · ${d > 950 ? (d / 1000).toFixed(1) + ' km' : Math.round(d / 10) * 10 + ' m'}`; h.firstElementChild.style.width = fare.mood + '%'; h.firstElementChild.style.background = fare.mood > 55 ? '#6fdc7c' : fare.mood > 28 ? '#ffd21f' : '#ff5a4d'; }
  else { b.textContent = T('Trouvez un client', 'Find a passenger'); s.textContent = rides > 1 || clock0 - began > 9 ? '' : T('Arrêtez-vous dans son cercle : vert, course courte ; rouge, longue et bien payée.', 'Stop inside the ring: green for a short ride, red for a long, well-paid one.'); }
}
function tick(dt) {
  clock0 += dt; if (mode === 'service' && state === 'jeu') { const b = Math.ceil(clock); clock -= dt; if (clock < 6 && Math.ceil(clock) !== b && A.ctx) note(880, A.ctx.currentTime, .12, .3, 'square'); if (clock <= 0) { clock = 0; return over(); } }
  const v = Math.hypot(P.vx, P.vz);
  if (fare) { fare.t += dt; if (Math.hypot(fare.to.x - P.x, fare.to.z - P.z) < 13 && v < 3.5) deliver(); else if (clock0 > routeAt) { routeAt = clock0 + .5; const n = city.nearest(P.x, P.z, 3); if (n) route = city.route(n, fare.to); drawRibbon(); } }
  else { for (const c of clients.slice()) { const d = Math.hypot(c.x - P.x, c.z - P.z); if (d < 11 && v < 3) { board(c); break; } if (d > 480) drop(c); } while (!fare && clients.length < 3) { const n = clients.length; newClient(n); if (clients.length === n) break; } }
  for (const c of clients) { c.t += dt; c.g.userData.arm.rotation.z = -.4 + Math.sin(c.t * 7) * .5; c.g.userData.gem.rotation.y = c.t * 2; c.g.userData.gem.position.y = 3.6 + Math.sin(c.t * 3) * .2; c.g.rotation.y = Math.atan2(P.x - c.x, P.z - c.z); } beam.material.opacity = .2 + Math.sin(clock0 * 4) * .08;
}
let last = 0, acc = 0, frame = 0, slow = 0;
function loop(now) {
  requestAnimationFrame(loop); const dt = Math.min(.1, (now - last) / 1000 || 0); last = now; if (!city || !car) return; frame++;
  if (state === 'jeu' || state === 'fin') { acc += dt; while (acc >= 1 / 120) { drive(1 / 120); acc -= 1 / 120; } cars(dt); if (state === 'jeu') tick(dt); car.position.set(P.x, 0, P.z); car.rotation.y = -P.a; camera(dt); if (frame % 6 === 0) near = city.nearest(P.x, P.z, 1); if (frame % 3 === 0 && state !== 'fin') { minimap(); hud(); }
    if (state === 'jeu') { slow = dt > .045 ? slow + 1 : Math.max(0, slow - 1); if (slow > 150 && save.q !== 'leger') { save.q = save.q === 'beau' ? 'normal' : 'leger'; slow = 0; size(); sky(); shout(T('Graphismes allégés', 'Lighter graphics'), 900); } } }
  else if (state === 'menu') { const t = now / 9000, r = 210; cam.position.set(P.x + Math.sin(t) * r, 95, P.z + Math.cos(t) * r); cam.lookAt(P.x, 28, P.z); }
  if (state === 'pause' || state === 'plan') input(); city.update(P.x, P.z, 1); if (rain) { rain.position.set(cam.position.x, -((now / 28) % 25) + cam.position.y - 8, cam.position.z); } sun.target.position.set(0, 0, 0); renderer.render(scene, cam);
}
function place(x, z) { const n = city.nearest(x, z, 6), p = city.at(n.e, clamp(n.s, 8, Math.max(8, n.e.len - 8))), o = n.e.one ? 0 : n.e.w / 4; Object.assign(P, { x: p.x - p.dz * o, z: p.z + p.dx * o, a: Math.atan2(p.dx, -p.dz), vx: 0, vz: 0, st: 0, f: 0, l: 0, ca: undefined }); }
const unstick = () => { if (state !== 'jeu') return; place(P.x, P.z); if (mode === 'service') clock = Math.max(1, clock - 3); };
async function start(m) {
  audio(); mode = m; def = CARS.find(c => c.id === save.car) || CARS[0]; if (car) scene.remove(car); car = makeTaxi(def); scene.add(car); sky(); size(); clients.slice().forEach(drop); traffic.length = 0; fare = route = null; beam.visible = false; cash = rides = streak = combo = bestTip = 0; clock = 75; camMode = 0; const s = pick(city.places); place(s.x, s.z); $('menu').hidden = true; $('hud').hidden = false; document.documentElement.classList.add('joue'); document.querySelectorAll('.pbgs').forEach(e => e.remove());
  state = 'charge'; shout(T('En voiture !', 'All aboard!'), 1500); while (city.update(P.x, P.z, 3) > 6) await new Promise(r => setTimeout(r)); newClient(0, true); newClient(1); newClient(2); state = 'jeu'; began = clock0; hud(); say(T('C’est parti. Trouvez un client.', 'Go. Find a passenger.'));
}
function pause() { if (state === 'plan') return bigMap(); if (state === 'jeu') { state = 'pause'; quiet(); show(`<h2>${T('Pause', 'Paused')}</h2><div class="l"><button class="btn p" data-a="go">${T('Reprendre', 'Resume')}</button><button class="btn" data-a="aide">${T('Commandes', 'Controls')}</button><button class="btn" data-a="stop">${mode === 'service' ? T('Terminer le service', 'End the shift') : T('Arrêter', 'Stop')}</button></div>${sounds()}`); } else if (state === 'pause') resume(); }
function resume() { $('menu').hidden = true; state = 'jeu'; }
function quiet() { if (A.ctx) { A.eng.gain.value = A.skid.gain.value = 0; } }
async function over() {
  if (state === 'fin') return; state = 'fin'; quiet(); $('hud').hidden = true; document.documentElement.classList.remove('joue'); ribbon.geometry.setDrawRange(0, 0); const score = Math.round(cash), rec = mode === 'service' && score > save.best; if (rec) save.best = score; save.total += score; save.rides += rides; const open = CARS.filter(c => c.need && save.total >= c.need && save.total - score < c.need); keep(); jingle(rec ? [72, 76, 79, 84, 79, 84] : [79, 76, 72]);
  show(`<h2>${mode === 'service' ? T('Fin du service', 'End of shift') : T('Fin de la balade', 'End of the drive')}</h2><div id="score">${money(score)}</div>${rec ? `<p><b>${T('Nouveau record personnel !', 'New personal best!')}</b></p>` : ''}<table><tr><td>${T('Courses', 'Rides')}</td><td>${rides}</td></tr><tr><td>${T('Meilleur pourboire', 'Best tip')}</td><td>${money(bestTip)}</td></tr><tr><td>${T('Votre record', 'Your best')}</td><td>${money(save.best)}</td></tr></table>${open.map(c => `<p>🎉 ${T('Nouveau taxi disponible : ', 'New cab unlocked: ')}<b>${c.name}</b></p>`).join('')}<p id="publie" role="status"></p><div class="l"><button class="btn p" data-a="service">${T('Rejouer', 'Play again')}</button><button class="btn" data-a="menu">${T('Menu', 'Menu')}</button><button class="btn" data-a="scores">🏆 ${T('Classement', 'Leaderboard')}</button></div>`);
  if (mode === 'service' && score > 0 && ui) { const r = await ui.submit(score, { mode: 'service', courses: rides }), p = $('publie'); if (p) p.textContent = r && r.ok ? T('Score publié au classement Nostr.', 'Score posted to the Nostr leaderboard.') : r && r.error === 'no_signer' ? T('Score gardé ici. Avec un profil Nostr dans Private Browser, il irait au classement.', 'Score kept here. With a Nostr profile in Private Browser it would go on the leaderboard.') : T('Le classement ne répond pas : le score est gardé ici.', 'The leaderboard is not answering: the score is kept here.'); }
}

// --- écrans -----------------------------------------------------------------------------------------------
const opt = (name, list, cur) => `<fieldset><legend>${name}</legend><div class="g">${list.map(([v, t, small, off]) => `<button type="button" class="btn" data-o="${v}" aria-pressed="${v.split(':')[1] === cur}"${off ? ' disabled' : ''}>${t}${small ? `<small>${small}</small>` : ''}</button>`).join('')}</div></fieldset>`;
const sounds = () => `<div class="g"><button type="button" class="btn" data-o="son" aria-pressed="${save.son}">${T('Sons', 'Sounds')}</button><button type="button" class="btn" data-o="musique" aria-pressed="${save.musique}">${T('Musique', 'Music')}</button></div>`;
function show(h) { const m = $('menu'); m.innerHTML = `<div class="carte" role="dialog" aria-modal="true">${h}</div>`; m.hidden = false; const b = m.querySelector('.p') || m.querySelector('button'); if (b) b.focus(); }
function menu() {
  state = 'menu'; $('hud').hidden = true; document.documentElement.classList.remove('joue'); if (car) car.visible = false;
  show(`<h1>Taxi Gaga</h1><div class="damier"></div><p>${T('Prenez des clients, foncez dans les vraies rues de Paris, déposez-les vite et avec style. Chaque course ajoute du temps.', 'Pick up passengers, race through the real streets of Paris, drop them off fast and with style. Every ride adds time.')}</p><div class="l"><button class="btn p" data-a="service">${T('Prendre le volant', 'Start the shift')}</button><button class="btn" data-a="balade">${T('Balade libre', 'Free drive')}</button><button class="btn" data-a="aide">${T('Commandes', 'Controls')}</button><button class="btn" data-a="scores">🏆 ${T('Classement', 'Leaderboard')}</button></div>${save.best ? `<p>${T('Votre record : ', 'Your best: ')}<b>${money(save.best)}</b></p>` : ''}${opt(T('Taxi', 'Cab'), CARS.map(c => ['car:' + c.id, c.name, save.total >= c.need ? c.info : T('dès ', 'from ') + money(c.need) + T(' gagnés', ' earned'), save.total < c.need]), save.car)}${opt(T('Ciel', 'Sky'), Object.entries(SKIES).map(([k, v]) => ['sky:' + k, v[0]]), save.sky)}${opt(T('Graphismes', 'Graphics'), Object.entries(QUAL).map(([k, v]) => ['q:' + k, v[0]]), save.q)}${sounds()}<p class="credit">${T('Plan', 'Map')} : <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap</a> (ODbL). three.js (MIT). ${T('Idée inspirée des jeux de taxi, dont', 'Inspired by taxi games, including')} <a href="https://github.com/lucasmasen/fog-city-cab" target="_blank" rel="noopener">Fog City Cab</a>.</p>`);
}
function help(back) { const r = (k, t) => `<tr><td>${k}</td><td>${t}</td></tr>`, K = s => s.split(' ').map(x => `<kbd>${x}</kbd>`).join(' '); show(`<h2>${T('Commandes', 'Controls')}</h2><table>${r(K('↑ ↓ ← →') + (FR ? ' / ' + K('Z S Q D') : ' / ' + K('W S A D')), T('Conduire, freiner, reculer', 'Drive, brake, reverse'))}${r(K(T('Espace', 'Space')), T('Frein à main : glissade', 'Handbrake: drift'))}${r(K('E'), T('Klaxon', 'Horn'))}${r(K('C'), T('Changer de vue', 'Change view'))}${r(K('P'), T('Grand plan de Paris', 'Big map of Paris'))}${r(K('R'), T('Se remettre sur la route (3 secondes)', 'Back on the road (3 seconds)'))}${r(K('N'), T('Couper le son', 'Mute'))}${r(K(T('Échap', 'Esc')), T('Pause', 'Pause'))}</table><p>${T('Manette : gâchettes, stick gauche, A pour glisser, X klaxon, Y vue. Sur téléphone, des boutons apparaissent à l’écran.', 'Gamepad: triggers, left stick, A to drift, X horn, Y view. On a phone, buttons appear on screen.')}</p><p>${T('Glissades et frôlements amusent le client et grossissent le pourboire. Les chocs le fâchent.', 'Drifts and close shaves delight passengers and raise the tip. Crashes annoy them.')}</p><div class="l"><button class="btn p" data-a="${back}">${T('Retour', 'Back')}</button></div>`); }
$('menu').addEventListener('click', e => {
  const b = e.target.closest('button'); if (!b || b.disabled) return; const a = b.dataset.a, o = b.dataset.o;
  if (o) { const [k, v] = o.split(':'); save[k] = v || !save[k]; keep(); volumes(); if (k === 'sky' || k === 'q') { size(); sky(); } b.closest('.g').querySelectorAll('.btn').forEach(x => { if (v) x.setAttribute('aria-pressed', x === b); }); if (!v) b.setAttribute('aria-pressed', save[k]); return; }
  if (a === 'service' || a === 'balade') start(a); else if (a === 'go') resume(); else if (a === 'aide') help(state === 'pause' ? 'pause' : 'menu'); else if (a === 'pause') { state = 'jeu'; pause(); } else if (a === 'stop') over(); else if (a === 'menu') menu(); else if (a === 'scores' && ui) ui.open();
});
addEventListener('keydown', e => {
  if (e.ctrlKey || e.altKey || e.metaKey) return; if (state === 'jeu' && ['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'Space'].includes(e.code)) { e.preventDefault(); if (document.activeElement) document.activeElement.blur(); } keys[e.code] = true; if (e.repeat) return;
  if (e.code === 'Escape') pause(); else if (state === 'jeu' || state === 'plan') { if (e.key.toLowerCase() === 'p') bigMap(); else if (e.code === 'KeyC') view(); else if (e.code === 'KeyE') horn(); else if (e.code === 'KeyR') unstick(); else if (e.code === 'KeyN') { save.son = !save.son; keep(); volumes(); } }
});
addEventListener('keyup', e => { keys[e.code] = false; }); addEventListener('blur', () => { for (const k in keys) keys[k] = false; for (const k in touch) touch[k] = false; if (state === 'jeu') pause(); }); document.addEventListener('visibilitychange', () => { if (document.hidden && state === 'jeu') pause(); });
addEventListener('touchstart', () => { $('doigts').hidden = false; document.documentElement.classList.add('tact'); }, { once: true, passive: true });
for (const [id, t] of [['dg', T('Gauche', 'Left')], ['dd', T('Droite', 'Right')], ['df', T('Freiner', 'Brake')], ['da', T('Accélérer', 'Accelerate')], ['dh', T('Glisser', 'Drift')], ['dk', T('Klaxon', 'Horn')]]) { const b = $(id); b.setAttribute('aria-label', t); b.addEventListener('pointerdown', e => { e.preventDefault(); b.setPointerCapture(e.pointerId); touch[id] = true; b.classList.add('on'); if (id === 'dk') horn(); }); for (const n of ['pointerup', 'pointercancel']) b.addEventListener(n, () => { touch[id] = false; b.classList.remove('on'); }); }
$('pauseb').setAttribute('aria-label', T('Pause', 'Pause')); $('pauseb').addEventListener('click', pause); $('grand').addEventListener('click', bigMap);

(async () => {
  if (!renderer) { show(`<h2>${T('La 3D n’est pas disponible', '3D is not available')}</h2><p>${T('Ce jeu a besoin de WebGL. Vérifiez que l’accélération graphique est activée, puis rechargez la page.', 'This game needs WebGL. Check that graphics acceleration is on, then reload the page.')}</p>`); return; }
  show(`<h1>Taxi Gaga</h1><div class="damier"></div><p role="status">${T('Construction de Paris…', 'Building Paris…')}</p><div id="barre"><i></i></div>`);
  try { const r = await fetch('paris.json?v=1.0.0'); if (!r.ok) throw new Error(r.status); const d = await r.json(); $('barre').firstElementChild.style.width = '55%'; await new Promise(s => setTimeout(s, 30)); city = new Paris(d, scene); }
  catch (e) { console.error(e); show(`<h2>${T('Paris n’a pas pu être chargé', 'Paris could not be loaded')}</h2><p>${T('Vérifiez votre connexion, puis réessayez.', 'Check your connection, then try again.')}</p><div class="l"><button class="btn p" onclick="location.reload()">${T('Réessayer', 'Try again')}</button></div>`); return; }
  car = makeTaxi(def); scene.add(car); const p = city.places[1]; place(p.x, p.z); [P.x, P.z] = city.geo(48.87379, 2.29503); size(); sky(); let left = 9, n = 0; while (left > 0 && n++ < 14) { left = city.update(P.x, P.z, 2); $('barre').firstElementChild.style.width = 60 + n * 3 + '%'; await new Promise(s => setTimeout(s)); }
  requestAnimationFrame(loop); menu(); window.__taxi = { P, city, get s() { return { state, mode, clock, cash, rides, fare, clients, route, traffic, near }; }, set clock(v) { clock = v; }, keys, renderer };
})();
