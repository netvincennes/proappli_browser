// Moteur audio 100 % procédural (Web Audio API) : aucune ressource externe.
// Musique pentatonique douce (cordes pincées + nappes) et effets synthétisés.

const SCALE = [293.66, 329.63, 369.99, 440.0, 493.88, 587.33, 659.25, 739.99, 880.0, 987.77]; // D majeur pentatonique
const BASS = [146.83, 123.47, 110.0, 146.83]; // D3, B2, A2, D3
const CHORDS = [
  [146.83, 220.0, 293.66],
  [123.47, 185.0, 246.94],
  [110.0, 164.81, 220.0],
  [146.83, 220.0, 329.63],
];

const MODES = {
  menu: { bpm: 60, density: 0.3, dur: 1.9, pad: 0.042, pluck: 0.095 },
  levels: { bpm: 64, density: 0.34, dur: 1.8, pad: 0.04, pluck: 0.09 },
  solitaire: { bpm: 70, density: 0.4, dur: 1.7, pad: 0.04, pluck: 0.085 },
  tutorial: { bpm: 64, density: 0.28, dur: 1.8, pad: 0.038, pluck: 0.085 },
  riichi: { bpm: 78, density: 0.44, dur: 1.5, pad: 0.035, pluck: 0.08 },
};

function rand() { return Math.random(); }

export class AudioEngine {
  constructor(settings) {
    this.settings = Object.assign({ music: true, sfx: true, musicVol: 0.5, sfxVol: 0.7 }, settings || {});
    this.ctx = null;
    this.master = null;
    this.musicBus = null;
    this.sfxBus = null;
    this.mode = 'menu';
    this.timer = null;
    this.nextTime = 0;
    this.step = 0;
    this.bar = 0;
    this.melodyIdx = 4;
    this.unlocked = false;
    this._noiseBuffer = null;
  }

  ensure() {
    if (this.ctx) {
      if (this.ctx.state === 'suspended') this.ctx.resume().catch(() => {});
      return true;
    }
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return false;
      this.ctx = new AC();
      this.master = this.ctx.createGain();
      this.master.gain.value = 0.85;
      this.master.connect(this.ctx.destination);
      this.musicBus = this.ctx.createGain();
      this.musicBus.connect(this.master);
      this.sfxBus = this.ctx.createGain();
      this.sfxBus.connect(this.master);
      this._applyVolumes(true);
      if (this.ctx.state === 'suspended') this.ctx.resume().catch(() => {});
      return true;
    } catch (e) {
      this.ctx = null;
      return false;
    }
  }

  _applyVolumes(immediate) {
    if (!this.ctx) return;
    const t = this.ctx.currentTime;
    const mVol = this.settings.music ? Math.max(0, Math.min(1, Number(this.settings.musicVol))) * 0.6 : 0;
    const sVol = this.settings.sfx ? Math.max(0, Math.min(1, Number(this.settings.sfxVol))) * 0.95 : 0;
    if (immediate) {
      this.musicBus.gain.value = mVol;
      this.sfxBus.gain.value = sVol;
    } else {
      this.musicBus.gain.setTargetAtTime(mVol, t, 0.05);
      this.sfxBus.gain.setTargetAtTime(sVol, t, 0.03);
    }
  }

  applySettings(settings) {
    const prevMusic = this.settings.music;
    this.settings = Object.assign({}, this.settings, settings || {});
    if (!this.ctx) return;
    this._applyVolumes(false);
    if (this.settings.music && !prevMusic) {
      if (this.unlocked) this.setMode(this.mode);
    } else if (!this.settings.music) {
      this._stopScheduler();
    }
  }

  /** À appeler sur un geste utilisateur (clic, touche) pour débloquer l'audio. */
  unlock() {
    if (!this.ensure()) return;
    this.unlocked = true;
    if (this.settings.music && !this.timer) this._startScheduler();
  }

  setMode(mode) {
    this.mode = MODES[mode] ? mode : 'menu';
    if (!this.ctx || !this.unlocked || !this.settings.music) return;
    this._stopScheduler();
    this._startScheduler();
  }

  _stopScheduler() {
    if (this.timer) {
      clearInterval(this.timer);
      this.timer = null;
    }
  }

  _startScheduler() {
    if (!this.ctx || !this.settings.music) return;
    this._stopScheduler();
    this.step = 0;
    this.bar = 0;
    this.nextTime = this.ctx.currentTime + 0.12;
    this._schedule();
    this.timer = setInterval(() => this._schedule(), 160);
  }

  _schedule() {
    if (!this.ctx || !this.settings.music) return;
    const cfg = MODES[this.mode] || MODES.menu;
    const stepDur = 30 / cfg.bpm; // croche (1/2 temps)
    const horizon = this.ctx.currentTime + 0.75;
    let guard = 0;
    while (this.nextTime < horizon && guard++ < 32) {
      this._scheduleStep(this.step, this.bar, this.nextTime, cfg, stepDur);
      this.nextTime += stepDur;
      this.step++;
      if (this.step >= 8) {
        this.step = 0;
        this.bar++;
      }
    }
  }

  _scheduleStep(step, bar, t, cfg, stepDur) {
    // Nappe toutes les 2 mesures.
    if (step === 0 && bar % 2 === 0) {
      const chord = CHORDS[Math.floor(bar / 2) % CHORDS.length];
      const barDur = stepDur * 8;
      for (const f of chord) this._pad(f, t, barDur * 2, cfg.pad);
      this._bass(BASS[Math.floor(bar / 2) % BASS.length], t, barDur * 2, 0.055);
    }
    // Mélodie aléatoire douce.
    if (rand() < cfg.density) {
      const move = Math.floor(rand() * 5) - 2; // -2..+2
      this.melodyIdx = Math.max(0, Math.min(SCALE.length - 1, this.melodyIdx + move));
      if (rand() < 0.18) this.melodyIdx = Math.floor(rand() * SCALE.length);
      const f = SCALE[this.melodyIdx];
      const vel = cfg.pluck * (0.75 + rand() * 0.5);
      this._pluck(f, t, cfg.dur * (0.8 + rand() * 0.4), vel);
      // Ocassionnellement une note d'harmonie à la quinte/octave.
      if (rand() < 0.22) this._pluck(f * 2, t + stepDur * 0.5, cfg.dur * 0.7, vel * 0.45);
    }
  }

  _pluck(freq, t, dur, gain) {
    if (!this.ctx) return;
    try {
      const ctx = this.ctx;
      const o1 = ctx.createOscillator();
      o1.type = 'triangle';
      o1.frequency.value = freq;
      const o2 = ctx.createOscillator();
      o2.type = 'sine';
      o2.frequency.value = freq * 2.002;
      const g = ctx.createGain();
      g.gain.setValueAtTime(0.0001, t);
      g.gain.exponentialRampToValueAtTime(Math.max(0.0002, gain), t + 0.012);
      g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
      const g2 = ctx.createGain();
      g2.gain.value = 0.28;
      const filt = ctx.createBiquadFilter();
      filt.type = 'lowpass';
      filt.frequency.setValueAtTime(Math.min(6000, freq * 6), t);
      filt.frequency.exponentialRampToValueAtTime(Math.max(500, freq * 2), t + dur);
      filt.Q.value = 0.7;
      o1.connect(g);
      o2.connect(g2);
      g2.connect(g);
      g.connect(filt);
      filt.connect(this.musicBus);
      o1.start(t);
      o2.start(t);
      o1.stop(t + dur + 0.05);
      o2.stop(t + dur + 0.05);
    } catch (e) { /* ignore */ }
  }

  _pad(freq, t, dur, gain) {
    if (!this.ctx) return;
    try {
      const ctx = this.ctx;
      const o = ctx.createOscillator();
      o.type = 'sine';
      o.frequency.value = freq;
      const o2 = ctx.createOscillator();
      o2.type = 'triangle';
      o2.frequency.value = freq * 2;
      const g = ctx.createGain();
      g.gain.setValueAtTime(0.0001, t);
      g.gain.linearRampToValueAtTime(gain, t + Math.min(1.4, dur * 0.3));
      g.gain.setValueAtTime(gain, t + dur * 0.65);
      g.gain.linearRampToValueAtTime(0.0001, t + dur + 0.8);
      const g2 = ctx.createGain();
      g2.gain.value = 0.12;
      const filt = ctx.createBiquadFilter();
      filt.type = 'lowpass';
      filt.frequency.value = 800;
      o.connect(g);
      o2.connect(g2);
      g2.connect(g);
      g.connect(filt);
      filt.connect(this.musicBus);
      o.start(t);
      o2.start(t);
      o.stop(t + dur + 0.9);
      o2.stop(t + dur + 0.9);
    } catch (e) { /* ignore */ }
  }

  _bass(freq, t, dur, gain) {
    if (!this.ctx) return;
    try {
      const ctx = this.ctx;
      const o = ctx.createOscillator();
      o.type = 'sine';
      o.frequency.value = freq;
      const g = ctx.createGain();
      g.gain.setValueAtTime(0.0001, t);
      g.gain.linearRampToValueAtTime(gain, t + 0.4);
      g.gain.setValueAtTime(gain, t + dur * 0.6);
      g.gain.linearRampToValueAtTime(0.0001, t + dur + 0.6);
      o.connect(g);
      g.connect(this.musicBus);
      o.start(t);
      o.stop(t + dur + 0.7);
    } catch (e) { /* ignore */ }
  }

  // ------------------------------------------------------------------ SFX
  _tone(freq, { type = 'sine', dur = 0.15, gain = 0.12, slideTo = 0, delay = 0, attack = 0.005 } = {}) {
    if (!this.ctx) return;
    try {
      const ctx = this.ctx;
      const t = ctx.currentTime + delay;
      const o = ctx.createOscillator();
      o.type = type;
      o.frequency.setValueAtTime(freq, t);
      if (slideTo > 0) o.frequency.exponentialRampToValueAtTime(slideTo, t + dur);
      const g = ctx.createGain();
      g.gain.setValueAtTime(0.0001, t);
      g.gain.exponentialRampToValueAtTime(Math.max(0.0002, gain), t + attack);
      g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
      o.connect(g);
      g.connect(this.sfxBus);
      o.start(t);
      o.stop(t + dur + 0.05);
    } catch (e) { /* ignore */ }
  }

  _chime(freq, delay, dur, gain) {
    this._tone(freq, { type: 'sine', dur, gain, delay });
    this._tone(freq * 2, { type: 'sine', dur: dur * 0.6, gain: gain * 0.35, delay });
  }

  _noise(dur, gain, fStart, fEnd) {
    if (!this.ctx) return;
    try {
      const ctx = this.ctx;
      if (!this._noiseBuffer) {
        const len = Math.floor(ctx.sampleRate * 0.6);
        const buf = ctx.createBuffer(1, len, ctx.sampleRate);
        const d = buf.getChannelData(0);
        for (let i = 0; i < len; i++) d[i] = Math.random() * 2 - 1;
        this._noiseBuffer = buf;
      }
      const t = ctx.currentTime;
      const src = ctx.createBufferSource();
      src.buffer = this._noiseBuffer;
      const filt = ctx.createBiquadFilter();
      filt.type = 'bandpass';
      filt.Q.value = 1.2;
      filt.frequency.setValueAtTime(fStart || 800, t);
      filt.frequency.exponentialRampToValueAtTime(fEnd || 2400, t + dur);
      const g = ctx.createGain();
      g.gain.setValueAtTime(0.0001, t);
      g.gain.exponentialRampToValueAtTime(gain, t + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
      src.connect(filt);
      filt.connect(g);
      g.connect(this.sfxBus);
      src.start(t);
      src.stop(t + dur + 0.05);
    } catch (e) { /* ignore */ }
  }

  playSfx(name, opt) {
    if (!this.settings.sfx) return;
    if (!this.ensure()) return;
    if (!this.unlocked) this.unlocked = true;
    const o = opt || {};
    switch (name) {
      case 'ui':
        this._tone(720, { type: 'sine', dur: 0.06, gain: 0.06, slideTo: 900 });
        break;
      case 'select':
        this._tone(560, { type: 'triangle', dur: 0.09, gain: 0.11, slideTo: 520 });
        break;
      case 'match': {
        const p = 1 + Math.min(4, Math.max(0, (o.combo || 1) - 1)) * 0.055;
        this._chime(880 * p, 0, 0.55, 0.12);
        this._chime(1174.66 * p, 0.085, 0.6, 0.1);
        this._chime(1760 * p, 0.16, 0.45, 0.05);
        break;
      }
      case 'error':
        this._tone(160, { type: 'sawtooth', dur: 0.18, gain: 0.1, slideTo: 105 });
        break;
      case 'hint':
        this._chime(1046.5, 0, 0.35, 0.085);
        this._chime(1318.5, 0.07, 0.35, 0.075);
        this._chime(1568, 0.14, 0.4, 0.065);
        break;
      case 'undo':
        this._tone(440, { type: 'triangle', dur: 0.13, gain: 0.1, slideTo: 330 });
        break;
      case 'shuffle':
        this._noise(0.38, 0.11, 500, 2600);
        break;
      case 'win': {
        const notes = [587.33, 739.99, 880, 1174.66, 1318.51, 1760];
        notes.forEach((f, i) => this._chime(f, i * 0.1, 0.9, 0.11));
        this._tone(146.83, { type: 'sine', dur: 1.8, gain: 0.08, delay: 0.05 });
        break;
      }
      case 'lose': {
        const notes = [392, 329.63, 293.66, 220];
        notes.forEach((f, i) => this._tone(f, { type: 'triangle', dur: 0.45, gain: 0.09, delay: i * 0.16 }));
        break;
      }
      case 'star':
        this._chime(1318.5, 0, 0.3, 0.08);
        break;
      case 'tile':
        this._tone(420, { type: 'triangle', dur: 0.05, gain: 0.07, slideTo: 380 });
        break;
      default:
        this._tone(700, { type: 'sine', dur: 0.06, gain: 0.06 });
    }
  }
}
