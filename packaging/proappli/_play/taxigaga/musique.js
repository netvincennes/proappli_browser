// SPDX-License-Identifier: AGPL-3.0-or-later
// Taxi Gaga : les musiques de chaque chauffeur (fichiers du dossier musiques/, licence Pixabay, voir musiques/LISEZMOI.md),
// et trois musiques originales jouées en direct, qui servent aussi de secours quand un fichier manque.
// Une mesure = 16 pas. Mélodie en notes MIDI (8 par mesure, 0 = silence) ; elle accélère quand la police arrive.
const m = [0, 3, 7], M = [0, 4, 7], hz = n => 440 * 2 ** ((n - 69) / 12);
export const TITRES = [
  { id: 'musette', nom: 'Musette turbo', bpm: 184, lead: 'accordeon',
    ch: [[45, m], [45, m], [50, m], [45, m], [52, M], [52, M], [45, m], [52, M], [45, m], [45, m], [50, m], [50, m], [52, M], [52, M], [45, m], [45, m]],
    mel: [[76, 0, 77, 76, 72, 0, 69, 0], [72, 74, 76, 0, 81, 0, 76, 0], [77, 0, 79, 77, 74, 0, 69, 0], [72, 0, 71, 72, 76, 0, 72, 0], [71, 0, 74, 71, 68, 0, 64, 0], [71, 74, 77, 76, 74, 71, 68, 71], [69, 0, 72, 76, 81, 0, 80, 81], [83, 81, 80, 76, 74, 71, 68, 64], [81, 80, 81, 83, 84, 83, 81, 76], [81, 0, 84, 0, 81, 76, 72, 69], [74, 73, 74, 77, 81, 77, 74, 69], [77, 0, 81, 0, 77, 74, 69, 65], [76, 75, 76, 80, 83, 80, 76, 71], [86, 0, 83, 80, 76, 74, 71, 68], [69, 72, 76, 81, 84, 81, 76, 72], [81, 0, 76, 0, 69, 0, 0, 0]],
    kick: 'x...x...x...x...', snare: '....x.......x..x', hat: '..x...x...x...x.', bass: 'r.......f.......', comp: '....x.......x...' },
  { id: 'periph', nom: 'Périph’ de nuit', bpm: 174, lead: 'synthe', arp: true,
    ch: [[40, m], [40, m], [36, M], [36, M], [43, M], [43, M], [38, M], [35, m]],
    mel: [[83, 0, 0, 83, 0, 81, 79, 0], [76, 0, 79, 0, 83, 0, 81, 79], [79, 0, 0, 79, 0, 76, 74, 0], [72, 0, 76, 0, 79, 0, 76, 74], [86, 0, 0, 86, 0, 83, 81, 0], [79, 0, 83, 0, 86, 0, 88, 86], [81, 0, 0, 81, 0, 78, 81, 0], [83, 81, 78, 74, 78, 81, 83, 86]],
    kick: 'x.........x.....', snare: '....x..x.x..x..x', hat: 'x.x.x.x.x.x.x.xx', bass: 'r..r..r.r..r.o.o', comp: '..x...x...x...x.' },
  { id: 'garage', nom: 'Garage Pigalle', bpm: 196, lead: 'guitare', boogie: [0, 4, 7, 9, 10, 9, 7, 4],
    ch: [[40, M], [40, M], [40, M], [40, M], [45, M], [45, M], [40, M], [40, M], [47, M], [45, M], [40, M], [47, M]],
    mel: [[76, 0, 79, 80, 83, 0, 80, 0], [76, 79, 80, 83, 85, 83, 80, 79], [88, 0, 88, 85, 83, 0, 80, 0], [79, 80, 76, 0, 71, 74, 76, 0], [81, 0, 84, 85, 88, 0, 85, 0], [81, 84, 85, 88, 90, 88, 85, 84], [76, 0, 79, 80, 83, 0, 80, 0], [88, 87, 86, 85, 83, 80, 79, 76], [83, 0, 87, 0, 90, 0, 87, 83], [81, 0, 85, 0, 88, 0, 85, 81], [88, 85, 83, 80, 79, 76, 74, 71], [71, 74, 75, 78, 83, 0, 83, 0]],
    kick: 'x.....x.x.......', snare: '....x.......x...', hat: 'x.x.x.x.x.x.x.x.', bass: '', comp: 'x...x...x...x...' }];

export class Musique {
  constructor(ctx, out, noise) { this.c = ctx; this.noise = noise; const k = ctx.createDynamicsCompressor(); k.threshold.value = -18; k.ratio.value = 5; k.connect(out); this.out = k; this.next = ctx.currentTime + .2; this.i = 0; this.t = TITRES[0]; }
  set(id) { const t = TITRES.find(o => o.id === id) || TITRES[Math.floor(Math.random() * TITRES.length)]; if (t !== this.t) { this.t = t; this.i = 0; } return t; }
  voice(f, t, d, v, type, cut = 6000, det = 0) { const c = this.c, o = c.createOscillator(), g = c.createGain(), l = c.createBiquadFilter(); o.type = type; o.frequency.value = f; o.detune.value = det; l.type = 'lowpass'; l.frequency.setValueAtTime(cut, t); l.frequency.exponentialRampToValueAtTime(Math.max(200, cut * .45), t + d); g.gain.setValueAtTime(.0001, t); g.gain.linearRampToValueAtTime(v, t + .008); g.gain.setValueAtTime(v * .85, t + d * .55); g.gain.exponentialRampToValueAtTime(.001, t + d); o.connect(l); l.connect(g); g.connect(this.out); o.start(t); o.stop(t + d + .02); }
  hiss(t, d, v, hp) { const c = this.c, s = c.createBufferSource(), f = c.createBiquadFilter(), g = c.createGain(); s.buffer = this.noise; f.type = 'highpass'; f.frequency.value = hp; g.gain.setValueAtTime(v, t); g.gain.exponentialRampToValueAtTime(.001, t + d); s.connect(f); f.connect(g); g.connect(this.out); s.start(t, Math.random() * .5, d + .02); }
  thump(t) { const c = this.c, o = c.createOscillator(), g = c.createGain(); o.frequency.setValueAtTime(165, t); o.frequency.exponentialRampToValueAtTime(46, t + .1); g.gain.setValueAtTime(1, t); g.gain.exponentialRampToValueAtTime(.001, t + .17); o.connect(g); g.connect(this.out); o.start(t); o.stop(t + .19); }
  play(on, hot) {                         // à appeler souvent : prépare le prochain tiers de seconde
    const now = this.c.currentTime; if (!on) { this.next = Math.max(this.next, now + .06); return; } if (this.next < now) this.next = now + .03;
    while (this.next < now + .35) { const s = 60 / (this.t.bpm * (hot ? 1.1 : 1)) / 4; this.step(this.next, s, hot); this.next += s; this.i++; }
  }
  step(t, s, hot) {
    const T = this.t, k = this.i % 16, bar = Math.floor(this.i / 16), [root, q] = T.ch[bar % T.ch.length], x = p => p[k] === 'x', fill = bar % 8 === 7 && k >= 8;
    if (x(T.kick) || (hot && k % 4 === 0)) this.thump(t); if (x(T.snare) || (fill && k % 2 === 0)) { this.hiss(t, .13, .5, 1400); this.voice(190, t, .07, .3, 'triangle'); } if (x(T.hat) || hot) this.hiss(t, .035, k % 4 === 2 ? .2 : .11, 7500); if (bar % 8 === 0 && k === 0) this.hiss(t, .9, .22, 5000);
    if (T.boogie) { if (k % 2 === 0) this.voice(hz(root + T.boogie[k / 2]), t, s * 1.8, .5, 'sawtooth', 900); } else { const b = T.bass[k]; if (b && b !== '.') this.voice(hz(root + (b === 'f' ? -5 : b === 'o' ? 12 : 0)), t, s * (T.arp ? 1.6 : 3), .6, T.arp ? 'sawtooth' : 'triangle', T.arp ? 700 : 2000); }
    if (x(T.comp)) for (const n of q) this.voice(hz(root + 12 + n), t, s * (T.arp ? 1.5 : 1.2), .13, 'sawtooth', T.boogie ? 2600 : 1900); if (T.arp) this.voice(hz(root + 24 + [...q, 12][this.i % 4]), t, s * .9, .09, 'square', 3200);
    if (k % 2 === 0 && (T.boogie || bar % 32 < 24 || k < 8)) { const n = T.mel[bar % T.mel.length][k / 2]; if (n) { const d = s * 2.1, f = hz(n); if (T.lead === 'accordeon') { this.voice(f, t, d, .17, 'square', 3200, -7); this.voice(f, t, d, .17, 'sawtooth', 3600, 8); if (bar % 16 > 7) this.voice(f / 2, t, d, .1, 'square', 2200); } else if (T.lead === 'synthe') { this.voice(f, t, d * 1.2, .16, 'sawtooth', 5200, -11); this.voice(f, t, d * 1.2, .16, 'sawtooth', 5200, 11); } else { this.voice(f, t, d, .2, 'sawtooth', 4200, 0); this.voice(f * 1.5, t, d, .08, 'square', 2600, 5); } } }
  }
}

// Deux morceaux par chauffeur : [fichier, titre, auteur].
export const PISTES = {
  malik: [['malik-1', '80s Vice Synthwave', 'Osynthw'], ['malik-2', 'Cyberpunk', 'AlexGuz']],
  linh: [['linh-1', 'Byte Blast', 'ZTMusic'], ['linh-2', 'Against Villainous Robot', '']],
  gerard: [['gerard-1', 'Surf Rock Summer', 'BFCMUSIC'], ['gerard-2', 'Surf Rock', 'Abydos_Music']],
  samira: [['samira-1', 'Verona Soprano', 'JuliusH'], ['samira-2', 'Cherubino, Noces de Figaro', 'Anneliese Von Koenig']],
  josette: [['josette-1', 'Rock And Roll', 'bearstockmusic'], ['josette-2', 'Hard Rock Drive', 'bearstockmusic']] };
export class Platine extends Musique {
  constructor(ctx, out, noise) {
    super(ctx, out, noise); const a = this.a = new Audio(), g = ctx.createGain(); g.gain.value = 1.5; a.preload = 'auto'; ctx.createMediaElementSource(a).connect(g); g.connect(out); this.disc = null; this.bad = false; this.ext = a.canPlayType('audio/ogg; codecs=opus') ? '.ogg' : '.mp3';
    a.addEventListener('ended', () => { if (this.list) this.load(this.list[(this.list.indexOf(this.disc) + 1) % this.list.length]); }); a.addEventListener('error', () => { this.bad = true; });
  }
  load(p) { this.disc = p; this.bad = false; this.a.src = 'musiques/' + p[0] + this.ext + '?v=1.5.0'; }
  choose(titre, driver) {                 // musique du chauffeur, sauf si un morceau précis est demandé
    if (TITRES.some(t => t.id === titre)) { this.disc = this.list = null; this.a.pause(); return this.set(titre).nom; }
    const l = PISTES[driver]; if (this.list !== l) { this.list = l; this.load(l[Math.floor(Math.random() * l.length)]); } return this.disc[1] + (this.disc[2] && ' – ' + this.disc[2]);
  }
  play(on, hot) { const a = this.a; if (!this.disc || this.bad) return super.play(on, hot); this.next = this.c.currentTime + .06; a.playbackRate = hot ? 1.08 : 1; if (on && a.paused) a.play().catch(() => {}); else if (!on && !a.paused) a.pause(); }
}
