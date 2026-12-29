// Rendu Canvas 2D : fond animé, tuiles vectorielles, plateau, particules, aperçus.
// Aucune image externe : tout est dessiné par code pour rester net et léger.

import { KINDS, NUM_CHARS, WINDS_CHARS, DRAGON_CHARS } from '../core/tiles.js';

export const TILE_ASPECT = 1.32;
export const Z_LIFT = 0.16;

export const THEMES = {
  jade: {
    name: 'jade',
    bg1: '#051512',
    bg2: '#0d2c26',
    bg3: '#123a31',
    glow1: 'rgba(64, 190, 150, 0.22)',
    glow2: 'rgba(230, 200, 119, 0.13)',
    deco: 'rgba(230, 200, 119, 0.10)',
    petals: ['#f7b7c8', '#f9d6a3', '#a7e8cf', '#ffffff'],
    tileTop: '#fffdf6',
    tileMid: '#f5eedc',
    tileBottom: '#e3d4b4',
    tileBorder: '#b39a63',
    tileSide: '#c9b78f',
    tileSideDark: '#8e7b56',
    gold: '#e8c877',
  },
  night: {
    name: 'night',
    bg1: '#070a17',
    bg2: '#11162e',
    bg3: '#1a2144',
    glow1: 'rgba(120, 150, 255, 0.22)',
    glow2: 'rgba(190, 160, 255, 0.13)',
    deco: 'rgba(160, 185, 255, 0.11)',
    petals: ['#b9c8ff', '#d8c2ff', '#9fe6ff', '#ffffff'],
    tileTop: '#fbfbff',
    tileMid: '#eef0fb',
    tileBottom: '#d5d9ee',
    tileBorder: '#8e9ac2',
    tileSide: '#b7bfdf',
    tileSideDark: '#727ca3',
    gold: '#b9c8ff',
  },
  sakura: {
    name: 'sakura',
    bg1: '#1d0d17',
    bg2: '#3a1a2b',
    bg3: '#55283f',
    glow1: 'rgba(255, 150, 190, 0.20)',
    glow2: 'rgba(255, 220, 160, 0.13)',
    deco: 'rgba(255, 200, 220, 0.12)',
    petals: ['#ffc2d4', '#ffdf9e', '#ff9db8', '#ffffff'],
    tileTop: '#fffdf9',
    tileMid: '#fbeff0',
    tileBottom: '#ecd2d4',
    tileBorder: '#c08f9c',
    tileSide: '#d8b0b8',
    tileSideDark: '#9c6f7b',
    gold: '#ffc2d4',
  },
};

const CJK_FONT = '"Noto Serif CJK SC","Noto Serif CJK TC","Noto Serif CJK JP","Songti SC","SimSun","STSong","Microsoft YaHei","WenQuanYi Micro Hei",serif';

// ------------------------------------------------------------------ utilitaires
export function roundRectPath(ctx, x, y, w, h, r) {
  const rr = Math.max(0, Math.min(r, Math.abs(w) / 2, Math.abs(h) / 2));
  ctx.beginPath();
  ctx.moveTo(x + rr, y);
  ctx.lineTo(x + w - rr, y);
  ctx.quadraticCurveTo(x + w, y, x + w, y + rr);
  ctx.lineTo(x + w, y + h - rr);
  ctx.quadraticCurveTo(x + w, y + h, x + w - rr, y + h);
  ctx.lineTo(x + rr, y + h);
  ctx.quadraticCurveTo(x, y + h, x, y + h - rr);
  ctx.lineTo(x, y + rr);
  ctx.quadraticCurveTo(x, y, x + rr, y);
  ctx.closePath();
}

function easeOutBack(t) {
  const c1 = 1.70158;
  const c3 = c1 + 1;
  return 1 + c3 * Math.pow(t - 1, 3) + c1 * Math.pow(t - 1, 2);
}

function hexToRgba(hex, a) {
  const h = String(hex || '').replace('#', '');
  if (h.length !== 6) return `rgba(255,255,255,${a})`;
  const r = parseInt(h.slice(0, 2), 16);
  const g = parseInt(h.slice(2, 4), 16);
  const b = parseInt(h.slice(4, 6), 16);
  return `rgba(${r},${g},${b},${a})`;
}

// ------------------------------------------------------------------ dessin des faces de tuiles
const DOT_PATTERNS = {
  1: [[1, 1]],
  2: [[1, 0], [1, 2]],
  3: [[0, 0], [1, 1], [2, 2]],
  4: [[0, 0], [2, 0], [0, 2], [2, 2]],
  5: [[0, 0], [2, 0], [1, 1], [0, 2], [2, 2]],
  6: [[0, 0], [2, 0], [0, 1], [2, 1], [0, 2], [2, 2]],
  7: [[0, 0], [2, 0], [0, 1], [2, 1], [0, 2], [2, 2], [1, 1]],
  8: [[0, 0], [2, 0], [0, 1], [2, 1], [0, 2], [2, 2], [1, 0], [1, 2]],
  9: [[0, 0], [1, 0], [2, 0], [0, 1], [1, 1], [2, 1], [0, 2], [1, 2], [2, 2]],
};

function gridPoints(n) {
  const pat = DOT_PATTERNS[n] || DOT_PATTERNS[1];
  const left = 0.18, right = 0.82, top = 0.15, bottom = 0.85;
  return pat.map(([gx, gy]) => ({
    x: left + (right - left) * (gx / 2),
    y: top + (bottom - top) * (gy / 2),
    gx, gy,
  }));
}

function drawDots(ctx, num, w, h) {
  const pts = gridPoints(num);
  const r = num === 1 ? w * 0.2 : num <= 3 ? w * 0.105 : num === 9 ? w * 0.066 : w * 0.074;
  const colors = ['#1f4e9c', '#1b7a4a', '#b3261e'];
  const lights = ['#6f9be0', '#57bd86', '#ea6a5c'];
  pts.forEach((p, i) => {
    const ci = (i + num) % 3;
    const cx = p.x * w;
    const cy = p.y * h;
    // anneau extérieur
    ctx.beginPath();
    ctx.arc(cx, cy, r, 0, Math.PI * 2);
    ctx.fillStyle = colors[ci];
    ctx.fill();
    ctx.lineWidth = Math.max(1, w * 0.012);
    ctx.strokeStyle = 'rgba(20,20,30,0.35)';
    ctx.stroke();
    // disque clair intérieur
    ctx.beginPath();
    ctx.arc(cx, cy, r * 0.6, 0, Math.PI * 2);
    ctx.fillStyle = lights[ci];
    ctx.fill();
    // petit point blanc
    ctx.beginPath();
    ctx.arc(cx - r * 0.18, cy - r * 0.2, r * 0.22, 0, Math.PI * 2);
    ctx.fillStyle = 'rgba(255,255,255,0.65)';
    ctx.fill();
  });
}

function drawStick(ctx, cx, cy, sw, sh, color, light) {
  roundRectPath(ctx, cx - sw / 2, cy - sh / 2, sw, sh, sw * 0.42);
  ctx.fillStyle = color;
  ctx.fill();
  ctx.lineWidth = Math.max(1, sw * 0.1);
  ctx.strokeStyle = 'rgba(15,30,20,0.35)';
  ctx.stroke();
  // nœuds
  ctx.strokeStyle = light;
  ctx.lineWidth = Math.max(1, sw * 0.16);
  ctx.lineCap = 'round';
  for (const k of [-0.2, 0.2]) {
    ctx.beginPath();
    ctx.moveTo(cx - sw * 0.42, cy + sh * k);
    ctx.lineTo(cx + sw * 0.42, cy + sh * k);
    ctx.stroke();
  }
  // reflet
  ctx.fillStyle = 'rgba(255,255,255,0.3)';
  roundRectPath(ctx, cx - sw * 0.3, cy - sh * 0.36, sw * 0.16, sh * 0.72, sw * 0.08);
  ctx.fill();
}

function drawBamboo(ctx, num, w, h) {
  const pts = gridPoints(num);
  const green = '#1b7a4a';
  const greenLight = '#8fe0b4';
  const red = '#b3261e';
  const redLight = '#ffb3a8';
  if (num === 1) {
    // grand bambou central avec deux petites feuilles rouges
    drawStick(ctx, w * 0.5, h * 0.5, w * 0.15, h * 0.58, green, greenLight);
    ctx.save();
    ctx.translate(w * 0.5, h * 0.17);
    ctx.rotate(-0.5);
    ctx.beginPath();
    ctx.ellipse(-w * 0.16, 0, w * 0.14, w * 0.055, 0, 0, Math.PI * 2);
    ctx.fillStyle = red;
    ctx.fill();
    ctx.rotate(1.0);
    ctx.beginPath();
    ctx.ellipse(w * 0.16, 0, w * 0.14, w * 0.055, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
    return;
  }
  const stickW = num <= 3 ? w * 0.12 : w * 0.085;
  const stickH = num <= 3 ? h * 0.2 : h * 0.18;
  pts.forEach((p, i) => {
    const useRed = num >= 5 && p.gy === 1 && (i % 2 === 0 || num === 5);
    drawStick(ctx, p.x * w, p.y * h, stickW, stickH, useRed ? red : green, useRed ? redLight : greenLight);
  });
}

function drawCharTile(ctx, num, w, h) {
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.font = `bold ${Math.round(w * 0.38)}px ${CJK_FONT}`;
  ctx.fillStyle = '#1d3557';
  ctx.fillText(NUM_CHARS[num - 1], w * 0.5, h * 0.33);
  ctx.fillStyle = '#b3261e';
  ctx.fillText('萬', w * 0.5, h * 0.69);
}

function drawWind(ctx, idx, w, h) {
  ctx.save();
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  // cercle doré discret
  ctx.beginPath();
  ctx.arc(w * 0.5, h * 0.52, w * 0.32, 0, Math.PI * 2);
  ctx.strokeStyle = 'rgba(179,154,99,0.4)';
  ctx.lineWidth = Math.max(1, w * 0.018);
  ctx.stroke();
  ctx.font = `bold ${Math.round(w * 0.56)}px ${CJK_FONT}`;
  ctx.fillStyle = idx === 0 ? '#b3261e' : '#1d3557';
  ctx.fillText(WINDS_CHARS[idx], w * 0.5, h * 0.53);
  ctx.restore();
}

function drawDragon(ctx, idx, w, h) {
  ctx.save();
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  if (idx === 2) {
    // dragon rouge : 中
    ctx.font = `bold ${Math.round(w * 0.58)}px ${CJK_FONT}`;
    ctx.fillStyle = '#b3261e';
    ctx.fillText('中', w * 0.5, h * 0.53);
  } else if (idx === 1) {
    // dragon vert : 發
    ctx.font = `bold ${Math.round(w * 0.58)}px ${CJK_FONT}`;
    ctx.fillStyle = '#1b7a4a';
    ctx.fillText('發', w * 0.5, h * 0.53);
  } else {
    // dragon blanc : cadre bleu et 白
    roundRectPath(ctx, w * 0.2, h * 0.17, w * 0.6, h * 0.66, w * 0.09);
    ctx.strokeStyle = '#1f4e9c';
    ctx.lineWidth = Math.max(2, w * 0.045);
    ctx.stroke();
    roundRectPath(ctx, w * 0.28, h * 0.23, w * 0.44, h * 0.54, w * 0.05);
    ctx.strokeStyle = 'rgba(31,78,156,0.45)';
    ctx.lineWidth = Math.max(1, w * 0.018);
    ctx.stroke();
    ctx.font = `bold ${Math.round(w * 0.36)}px ${CJK_FONT}`;
    ctx.fillStyle = '#1f4e9c';
    ctx.fillText('白', w * 0.5, h * 0.52);
  }
  ctx.restore();
}

function drawFlower(ctx, idx, w, h) {
  const palettes = [
    ['#e0558b', '#ffb3cc', '#a83260'],
    ['#e6803a', '#ffd0a3', '#b05a1c'],
    ['#a45fd0', '#e0c0ff', '#74369e'],
    ['#d94a4a', '#ffb8b8', '#9e2c2c'],
  ];
  const [c, light, dark] = palettes[idx % palettes.length];
  ctx.save();
  ctx.translate(w * 0.5, h * 0.46);
  // feuilles
  ctx.fillStyle = '#2f8a58';
  ctx.beginPath();
  ctx.ellipse(-w * 0.2, h * 0.24, w * 0.15, w * 0.06, 0.5, 0, Math.PI * 2);
  ctx.fill();
  ctx.beginPath();
  ctx.ellipse(w * 0.2, h * 0.24, w * 0.15, w * 0.06, -0.5, 0, Math.PI * 2);
  ctx.fill();
  // 5 pétales
  for (let i = 0; i < 5; i++) {
    const a = -Math.PI / 2 + (i * Math.PI * 2) / 5;
    ctx.save();
    ctx.rotate(a);
    const grad = ctx.createLinearGradient(0, -h * 0.05, 0, -h * 0.34);
    grad.addColorStop(0, light);
    grad.addColorStop(1, c);
    ctx.beginPath();
    ctx.ellipse(0, -h * 0.2, w * 0.13, h * 0.135, 0, 0, Math.PI * 2);
    ctx.fillStyle = grad;
    ctx.fill();
    ctx.strokeStyle = dark;
    ctx.lineWidth = Math.max(1, w * 0.012);
    ctx.stroke();
    ctx.restore();
  }
  // cœur doré
  ctx.beginPath();
  ctx.arc(0, 0, w * 0.085, 0, Math.PI * 2);
  ctx.fillStyle = '#f2c94c';
  ctx.fill();
  ctx.strokeStyle = '#a67c2e';
  ctx.lineWidth = Math.max(1, w * 0.012);
  ctx.stroke();
  ctx.restore();
}

function drawSeason(ctx, idx, w, h) {
  ctx.save();
  ctx.translate(w * 0.5, h * 0.5);
  if (idx === 0) {
    // printemps : jeune pousse et fleur
    ctx.strokeStyle = '#2f8a58';
    ctx.lineWidth = w * 0.045;
    ctx.lineCap = 'round';
    ctx.beginPath();
    ctx.moveTo(0, h * 0.3);
    ctx.quadraticCurveTo(w * 0.04, 0, 0, -h * 0.22);
    ctx.stroke();
    ctx.fillStyle = '#2f8a58';
    ctx.beginPath();
    ctx.ellipse(-w * 0.12, -h * 0.02, w * 0.16, w * 0.07, 0.55, 0, Math.PI * 2);
    ctx.fill();
    ctx.beginPath();
    ctx.ellipse(w * 0.13, -h * 0.1, w * 0.16, w * 0.07, -0.55, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#e0558b';
    for (let i = 0; i < 5; i++) {
      const a = -Math.PI / 2 + (i * Math.PI * 2) / 5;
      ctx.beginPath();
      ctx.ellipse(Math.cos(a) * w * 0.1, -h * 0.24 + Math.sin(a) * w * 0.1, w * 0.075, w * 0.05, a, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.beginPath();
    ctx.arc(0, -h * 0.24, w * 0.05, 0, Math.PI * 2);
    ctx.fillStyle = '#f2c94c';
    ctx.fill();
  } else if (idx === 1) {
    // été : soleil
    ctx.strokeStyle = '#e6803a';
    ctx.lineWidth = w * 0.055;
    ctx.lineCap = 'round';
    for (let i = 0; i < 8; i++) {
      const a = (i * Math.PI) / 4;
      ctx.beginPath();
      ctx.moveTo(Math.cos(a) * w * 0.24, Math.sin(a) * w * 0.24);
      ctx.lineTo(Math.cos(a) * w * 0.35, Math.sin(a) * w * 0.35);
      ctx.stroke();
    }
    const g = ctx.createRadialGradient(-w * 0.05, -w * 0.05, w * 0.02, 0, 0, w * 0.22);
    g.addColorStop(0, '#ffe29a');
    g.addColorStop(1, '#e6803a');
    ctx.beginPath();
    ctx.arc(0, 0, w * 0.21, 0, Math.PI * 2);
    ctx.fillStyle = g;
    ctx.fill();
    ctx.strokeStyle = '#b05a1c';
    ctx.lineWidth = w * 0.022;
    ctx.stroke();
  } else if (idx === 2) {
    // automne : feuille d'érable
    const pts = [];
    for (let i = 0; i < 10; i++) {
      const a = -Math.PI / 2 + (i * Math.PI * 2) / 10;
      const rr = i % 2 === 0 ? w * 0.33 : w * 0.14;
      pts.push([Math.cos(a) * rr, Math.sin(a) * rr]);
    }
    ctx.beginPath();
    pts.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
    ctx.closePath();
    const g = ctx.createLinearGradient(0, -h * 0.3, 0, h * 0.3);
    g.addColorStop(0, '#e8933a');
    g.addColorStop(1, '#c24a1e');
    ctx.fillStyle = g;
    ctx.fill();
    ctx.strokeStyle = '#8e3512';
    ctx.lineWidth = w * 0.022;
    ctx.stroke();
    ctx.strokeStyle = '#7a4a1e';
    ctx.lineWidth = w * 0.04;
    ctx.lineCap = 'round';
    ctx.beginPath();
    ctx.moveTo(0, h * 0.2);
    ctx.lineTo(0, h * 0.36);
    ctx.stroke();
  } else {
    // hiver : flocon
    ctx.strokeStyle = '#3b82c4';
    ctx.lineWidth = w * 0.045;
    ctx.lineCap = 'round';
    for (let i = 0; i < 6; i++) {
      const a = (i * Math.PI) / 3;
      const dx = Math.cos(a), dy = Math.sin(a);
      ctx.beginPath();
      ctx.moveTo(0, 0);
      ctx.lineTo(dx * w * 0.34, dy * w * 0.34);
      ctx.stroke();
      const bx = dx * w * 0.2, by = dy * w * 0.2;
      for (const s of [-1, 1]) {
        ctx.beginPath();
        ctx.moveTo(bx, by);
        ctx.lineTo(bx + Math.cos(a + s * 0.9) * w * 0.11, by + Math.sin(a + s * 0.9) * w * 0.11);
        ctx.stroke();
      }
    }
    ctx.beginPath();
    ctx.arc(0, 0, w * 0.07, 0, Math.PI * 2);
    ctx.fillStyle = '#8fc4f2';
    ctx.fill();
  }
  ctx.restore();
}

function drawGlyph(ctx, kind, w, h, theme) {
  const info = KINDS[kind];
  if (!info) return;
  switch (info.group) {
    case 'dot': drawDots(ctx, info.num, w, h); break;
    case 'bamboo': drawBamboo(ctx, info.num, w, h); break;
    case 'char': drawCharTile(ctx, info.num, w, h); break;
    case 'wind': drawWind(ctx, info.num, w, h); break;
    case 'dragon': drawDragon(ctx, info.num, w, h); break;
    case 'flower': drawFlower(ctx, info.num, w, h); break;
    case 'season': drawSeason(ctx, info.num, w, h); break;
    default: break;
  }
}

/** Dessine la face complète d'une tuile dans le rectangle (0,0,w,h). */
export function drawTileFace(ctx, kind, w, h, theme) {
  ctx.save();
  // face ivoire
  roundRectPath(ctx, w * 0.025, h * 0.02, w * 0.95, h * 0.96, w * 0.13);
  const g = ctx.createLinearGradient(0, 0, 0, h);
  g.addColorStop(0, theme.tileTop);
  g.addColorStop(0.55, theme.tileMid);
  g.addColorStop(1, theme.tileBottom);
  ctx.fillStyle = g;
  ctx.fill();
  ctx.lineWidth = Math.max(1, w * 0.022);
  ctx.strokeStyle = theme.tileBorder;
  ctx.stroke();
  // liseré lumineux intérieur
  roundRectPath(ctx, w * 0.085, h * 0.07, w * 0.83, h * 0.84, w * 0.09);
  ctx.lineWidth = Math.max(1, w * 0.012);
  ctx.strokeStyle = 'rgba(255,255,255,0.55)';
  ctx.stroke();
  // léger reflet en haut
  const gl = ctx.createLinearGradient(0, 0, 0, h * 0.32);
  gl.addColorStop(0, 'rgba(255,255,255,0.45)');
  gl.addColorStop(1, 'rgba(255,255,255,0)');
  roundRectPath(ctx, w * 0.1, h * 0.085, w * 0.8, h * 0.28, w * 0.08);
  ctx.fillStyle = gl;
  ctx.fill();
  drawGlyph(ctx, kind, w, h, theme);
  ctx.restore();
}

// ------------------------------------------------------------------ fond animé
export class BackgroundRenderer {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.theme = THEMES.jade;
    this.themeName = 'jade';
    this.reducedMotion = false;
    this.w = 1;
    this.h = 1;
    this.dpr = 1;
    this.petals = [];
    this.resize();
  }

  setTheme(name) {
    this.themeName = THEMES[name] ? name : 'jade';
    this.theme = THEMES[this.themeName];
  }

  setReducedMotion(v) {
    this.reducedMotion = !!v;
    if (this.reducedMotion) this.petals = [];
    else this._initPetals();
  }

  resize() {
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const w = Math.max(1, window.innerWidth);
    const h = Math.max(1, window.innerHeight);
    this.w = w;
    this.h = h;
    this.dpr = dpr;
    this.canvas.width = Math.round(w * dpr);
    this.canvas.height = Math.round(h * dpr);
    this.canvas.style.width = w + 'px';
    this.canvas.style.height = h + 'px';
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    this._initPetals();
  }

  _initPetals() {
    if (this.reducedMotion) { this.petals = []; return; }
    const count = Math.max(8, Math.min(26, Math.round((this.w * this.h) / 65000)));
    const arr = [];
    for (let i = 0; i < count; i++) {
      arr.push({
        x: Math.random() * this.w,
        y: Math.random() * this.h,
        size: 5 + Math.random() * 9,
        speed: 12 + Math.random() * 22,
        drift: 8 + Math.random() * 18,
        phase: Math.random() * Math.PI * 2,
        rot: Math.random() * Math.PI * 2,
        vr: (Math.random() - 0.5) * 1.2,
        alpha: 0.16 + Math.random() * 0.32,
        color: Math.floor(Math.random() * 4),
      });
    }
    this.petals = arr;
  }

  draw(now, dt) {
    const ctx = this.ctx;
    const w = this.w, h = this.h;
    const th = this.theme;
    // fond dégradé
    const g = ctx.createLinearGradient(0, 0, w * 0.35, h);
    g.addColorStop(0, th.bg1);
    g.addColorStop(0.55, th.bg2);
    g.addColorStop(1, th.bg3);
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, w, h);
    // halos
    let rg = ctx.createRadialGradient(w * 0.18, h * 0.15, 10, w * 0.18, h * 0.15, Math.max(w, h) * 0.65);
    rg.addColorStop(0, th.glow1);
    rg.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = rg;
    ctx.fillRect(0, 0, w, h);
    rg = ctx.createRadialGradient(w * 0.85, h * 0.88, 10, w * 0.85, h * 0.88, Math.max(w, h) * 0.6);
    rg.addColorStop(0, th.glow2);
    rg.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = rg;
    ctx.fillRect(0, 0, w, h);
    // décor : enso et lignes de bambou stylisées
    ctx.save();
    ctx.strokeStyle = th.deco;
    ctx.lineWidth = Math.max(10, w * 0.012);
    ctx.beginPath();
    ctx.arc(w * 0.82, h * 0.16, Math.min(w, h) * 0.2, 0.3, Math.PI * 1.78);
    ctx.stroke();
    ctx.lineWidth = Math.max(2, w * 0.0022);
    for (let i = 0; i < 4; i++) {
      const bx = w * 0.04 + i * w * 0.022;
      ctx.beginPath();
      ctx.moveTo(bx, h * 0.55 + i * 18);
      ctx.quadraticCurveTo(bx + 14, h * 0.78, bx - 6, h + 20);
      ctx.stroke();
    }
    ctx.restore();
    // pétales
    if (!this.reducedMotion && dt > 0) {
      for (const p of this.petals) {
        p.y += p.speed * dt;
        p.x += Math.sin(now / 1400 + p.phase) * p.drift * dt;
        p.rot += p.vr * dt;
        if (p.y > h + 30) { p.y = -20; p.x = Math.random() * w; }
        if (p.x < -30) p.x = w + 20;
        if (p.x > w + 30) p.x = -20;
      }
    }
    for (const p of this.petals) {
      ctx.save();
      ctx.translate(p.x, p.y);
      ctx.rotate(p.rot + Math.sin(now / 900 + p.phase) * 0.3);
      ctx.globalAlpha = p.alpha;
      ctx.fillStyle = th.petals[p.color % th.petals.length];
      ctx.beginPath();
      ctx.ellipse(0, 0, p.size, p.size * 0.52, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }
  }
}

// ------------------------------------------------------------------ plateau
export class BoardRenderer {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.theme = THEMES.jade;
    this.themeName = 'jade';
    this.w = 1;
    this.h = 1;
    this.dpr = 1;
    this.layout = null;
    this.tiles = [];
    this.selectedId = null;
    this.hintIds = [];
    this.hoverId = null;
    this.cursorId = null;
    this.geom = null;
    this.sprites = new Map();
    this.particles = [];
    this.ghosts = [];
    this.appear = new Map();
    this.shake = new Map();
    this.drawOrder = [];
    this.hitOrder = [];
  }

  setTheme(name) {
    const n = THEMES[name] ? name : 'jade';
    if (n !== this.themeName) {
      this.themeName = n;
      this.theme = THEMES[n];
      this.sprites.clear();
    }
  }

  setLayout(layout) {
    this.layout = layout;
    this.ghosts = [];
    this.particles = [];
    this.appear.clear();
    this.shake.clear();
    this.selectedId = null;
    this.hintIds = [];
    this.hoverId = null;
    this.cursorId = null;
    this.computeGeometry();
  }

  setTiles(tiles) {
    this.tiles = tiles || [];
    this.drawOrder = this.tiles
      .map((t, i) => i)
      .sort((ia, ib) => {
        const a = this.tiles[ia], b = this.tiles[ib];
        return (a.z - b.z) || (a.y - b.y) || (a.x - b.x);
      });
    this.hitOrder = this.drawOrder.slice().reverse();
  }

  resize() {
    const rect = this.canvas.getBoundingClientRect();
    const w = Math.max(1, Math.round(rect.width || this.canvas.clientWidth || 300));
    const h = Math.max(1, Math.round(rect.height || this.canvas.clientHeight || 300));
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    this.w = w;
    this.h = h;
    this.dpr = dpr;
    this.canvas.width = Math.round(w * dpr);
    this.canvas.height = Math.round(h * dpr);
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    this.computeGeometry();
  }

  computeGeometry() {
    if (!this.layout || !this.w || !this.h) { this.geom = null; return; }
    const A = TILE_ASPECT;
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
    for (const p of this.layout.positions) {
      const X = p.x;
      const Y = p.y * A - p.z * Z_LIFT;
      if (X < minX) minX = X;
      if (X + 1 > maxX) maxX = X + 1;
      if (Y < minY) minY = Y;
      if (Y + A > maxY) maxY = Y + A;
    }
    const pad = Math.max(10, Math.min(this.w, this.h) * 0.035);
    const availW = Math.max(40, this.w - pad * 2);
    const availH = Math.max(40, this.h - pad * 2);
    const bw = Math.max(0.001, maxX - minX);
    const bh = Math.max(0.001, maxY - minY);
    const scale = Math.min(availW / bw, availH / bh);
    const ox = pad + (availW - bw * scale) / 2 - minX * scale;
    const oy = pad + (availH - bh * scale) / 2 - minY * scale;
    this.geom = { scale, ox, oy, tileW: scale, tileH: A * scale };
    // Les sprites dépendent de la taille : on vide le cache.
    this.sprites.clear();
  }

  tileRect(tile) {
    const g = this.geom;
    if (!g) return { x: 0, y: 0, w: 1, h: 1 };
    const left = g.ox + tile.x * g.scale;
    const top = g.oy + (tile.y * TILE_ASPECT - tile.z * Z_LIFT) * g.scale;
    return { x: left, y: top, w: g.tileW, h: g.tileH };
  }

  tileCenter(tile) {
    const r = this.tileRect(tile);
    return { x: r.x + r.w / 2, y: r.y + r.h / 2 };
  }

  getSprite(kind) {
    const g = this.geom;
    if (!g) return null;
    const pw = Math.max(8, Math.round(g.tileW * this.dpr));
    const ph = Math.max(8, Math.round(g.tileH * this.dpr));
    const key = `${kind}_${pw}_${ph}_${this.themeName}`;
    let c = this.sprites.get(key);
    if (c) return c;
    c = document.createElement('canvas');
    c.width = pw;
    c.height = ph;
    const cx = c.getContext('2d');
    drawTileFace(cx, kind, pw, ph, this.theme);
    if (this.sprites.size > 260) this.sprites.clear();
    this.sprites.set(key, c);
    return c;
  }

  hitTest(clientX, clientY) {
    if (!this.geom) return null;
    const r = this.canvas.getBoundingClientRect();
    const x = clientX - r.left;
    const y = clientY - r.top;
    if (x < 0 || y < 0 || x > r.width || y > r.height) return null;
    for (const idx of this.hitOrder) {
      const t = this.tiles[idx];
      if (!t || t.removed) continue;
      const tr = this.tileRect(t);
      if (x >= tr.x && x <= tr.x + tr.w && y >= tr.y && y <= tr.y + tr.h) return t.id;
    }
    return null;
  }

  setSelected(id) { this.selectedId = id == null ? null : id; }
  setHint(ids) { this.hintIds = Array.isArray(ids) ? ids.slice(0, 2) : []; }
  setHover(id) { this.hoverId = id == null ? null : id; }
  setCursor(id) { this.cursorId = id == null ? null : id; }

  shakeTile(id, amp) {
    if (id == null) return;
    this.shake.set(id, { start: performance.now(), dur: 340, amp: amp || Math.max(3, (this.geom ? this.geom.tileW : 40) * 0.12) });
  }

  appearTiles(ids) {
    const now = performance.now();
    for (const id of ids || []) if (id != null) this.appear.set(id, { start: now, dur: 320 });
  }

  addGhost(tile) {
    if (!tile) return;
    this.ghosts.push({ kind: tile.kind, x: tile.x, y: tile.y, z: tile.z, start: performance.now(), dur: 420 });
  }

  spawnBurst(x, y, colors, count, opts) {
    const o = opts || {};
    const n = count || 18;
    for (let i = 0; i < n; i++) {
      const a = Math.random() * Math.PI * 2;
      const sp = (o.speed || 90) * (0.35 + Math.random() * 0.9);
      this.particles.push({
        x, y,
        vx: Math.cos(a) * sp,
        vy: Math.sin(a) * sp - (o.up || 40),
        gravity: o.gravity == null ? 170 : o.gravity,
        life: (o.life || 0.75) * (0.6 + Math.random() * 0.7),
        maxLife: o.life || 0.75,
        size: (o.size || 4.5) * (0.5 + Math.random()),
        color: colors[(Math.random() * colors.length) | 0],
        rot: Math.random() * Math.PI * 2,
        vr: (Math.random() - 0.5) * 8,
        shape: o.shape || (Math.random() < 0.4 ? 'petal' : 'dot'),
      });
    }
  }

  celebrate() {
    const th = this.theme;
    const colors = [th.gold, '#ff8fb3', '#8fe0c0', '#ffffff', '#ffd27a'];
    const w = this.w, h = this.h;
    for (let i = 0; i < 4; i++) {
      this.spawnBurst(w * (0.15 + 0.23 * i), h * (0.3 + 0.08 * (i % 2)), colors, 26, { speed: 210, up: 120, gravity: 120, life: 1.4, size: 5.5 });
    }
  }

  _drawTile(ctx, tile, now) {
    const rect = this.tileRect(tile);
    let dx = 0, dy = 0;
    const sh = this.shake.get(tile.id);
    if (sh) {
      const t = (now - sh.start) / sh.dur;
      if (t >= 1) this.shake.delete(tile.id);
      else dx = Math.sin(t * Math.PI * 6) * sh.amp * (1 - t);
    }
    let sc = 1;
    const ap = this.appear.get(tile.id);
    if (ap) {
      const t = (now - ap.start) / ap.dur;
      if (t >= 1) this.appear.delete(tile.id);
      else sc = 0.7 + 0.3 * easeOutBack(Math.max(0, t));
    }
    const sprite = this.getSprite(tile.kind);
    if (!sprite) return;
    ctx.save();
    ctx.translate(rect.x + rect.w / 2 + dx, rect.y + rect.h / 2 + dy);
    ctx.scale(sc, sc);
    ctx.translate(-rect.w / 2, -rect.h / 2);
    // ombre portée
    ctx.fillStyle = 'rgba(0,0,0,0.30)';
    roundRectPath(ctx, rect.w * 0.07, rect.h * 0.06, rect.w * 0.92, rect.h * 0.94, rect.w * 0.12);
    ctx.fill();
    // épaisseur de la tuile (2 couches)
    const off = Math.max(2, rect.w * 0.06);
    ctx.fillStyle = this.theme.tileSideDark;
    roundRectPath(ctx, rect.w * 0.04, rect.h * 0.03 + off, rect.w * 0.93, rect.h * 0.95, rect.w * 0.12);
    ctx.fill();
    ctx.fillStyle = this.theme.tileSide;
    roundRectPath(ctx, rect.w * 0.03, rect.h * 0.02 + off * 0.5, rect.w * 0.94, rect.h * 0.96, rect.w * 0.12);
    ctx.fill();
    // face
    ctx.drawImage(sprite, 0, 0, rect.w, rect.h);
    ctx.restore();
  }

  _drawGhost(ctx, gh, now) {
    const t = (now - gh.start) / gh.dur;
    if (t >= 1) return false;
    const rect = this.tileRect(gh);
    const sprite = this.getSprite(gh.kind);
    if (!sprite) return false;
    const e = Math.max(0, Math.min(1, t));
    ctx.save();
    ctx.globalAlpha = Math.max(0, 1 - e);
    ctx.translate(rect.x + rect.w / 2, rect.y + rect.h / 2 - e * rect.h * 0.35);
    const s = 1 + e * 0.18;
    ctx.scale(s, s);
    ctx.shadowColor = this.theme.gold;
    ctx.shadowBlur = 22 * (1 - e);
    ctx.drawImage(sprite, -rect.w / 2, -rect.h / 2, rect.w, rect.h);
    ctx.restore();
    return true;
  }

  _ring(ctx, tile, color, width, now, pulse) {
    const r = this.tileRect(tile);
    const a = pulse ? 0.65 + 0.35 * Math.sin(now / 180) : 1;
    ctx.save();
    ctx.globalAlpha = a;
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.shadowColor = color;
    ctx.shadowBlur = 16;
    roundRectPath(ctx, r.x - 2.5, r.y - 2.5, r.w + 5, r.h + 5, r.w * 0.15);
    ctx.stroke();
    ctx.restore();
  }

  draw(now, dt) {
    const ctx = this.ctx;
    if (!ctx || !this.geom) return;
    ctx.clearRect(0, 0, this.w, this.h);
    const tiles = this.tiles;
    // tuiles restantes dans l'ordre d'affichage
    for (const idx of this.drawOrder) {
      const t = tiles[idx];
      if (t && !t.removed) this._drawTile(ctx, t, now);
    }
    // fantômes de paires retirées
    if (this.ghosts.length) {
      const keep = [];
      for (const gh of this.ghosts) {
        if (this._drawGhost(ctx, gh, now)) keep.push(gh);
      }
      this.ghosts = keep;
    }
    // contours (sélection, indice, survol, curseur clavier)
    const byId = new Map(tiles.map((t) => [t.id, t]));
    for (const id of this.hintIds) {
      const t = byId.get(id);
      if (t && !t.removed) this._ring(ctx, t, '#8ff5d6', 3.2, now, true);
    }
    if (this.hoverId != null) {
      const t = byId.get(this.hoverId);
      if (t && !t.removed && this.hoverId !== this.selectedId) this._ring(ctx, t, 'rgba(255,255,255,0.6)', 1.6, now, false);
    }
    if (this.cursorId != null) {
      const t = byId.get(this.cursorId);
      if (t && !t.removed && this.cursorId !== this.selectedId) {
        const r = this.tileRect(t);
        ctx.save();
        ctx.strokeStyle = 'rgba(255,255,255,0.85)';
        ctx.lineWidth = 2;
        ctx.setLineDash([6, 4]);
        roundRectPath(ctx, r.x - 3, r.y - 3, r.w + 6, r.h + 6, r.w * 0.15);
        ctx.stroke();
        ctx.restore();
      }
    }
    if (this.selectedId != null) {
      const t = byId.get(this.selectedId);
      if (t && !t.removed) this._ring(ctx, t, this.theme.gold, 3.4, now, false);
    }
    // particules
    if (this.particles.length) {
      const keep = [];
      for (const p of this.particles) {
        p.life -= dt;
        if (p.life <= 0) continue;
        p.vy += p.gravity * dt;
        p.x += p.vx * dt;
        p.y += p.vy * dt;
        p.rot += p.vr * dt;
        const a = Math.max(0, Math.min(1, p.life / p.maxLife));
        ctx.save();
        ctx.globalAlpha = a;
        ctx.translate(p.x, p.y);
        ctx.rotate(p.rot);
        ctx.fillStyle = p.color;
        if (p.shape === 'petal') {
          ctx.beginPath();
          ctx.ellipse(0, 0, p.size, p.size * 0.5, 0, 0, Math.PI * 2);
          ctx.fill();
        } else {
          ctx.beginPath();
          ctx.arc(0, 0, p.size * 0.6, 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.restore();
        keep.push(p);
      }
      this.particles = keep;
    }
  }
}

/** Dessine un aperçu miniature d'un plateau dans un canvas (cartes de niveaux). */
export function drawLayoutPreview(canvas, layout, themeName) {
  const theme = THEMES[themeName] || THEMES.jade;
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  const rect = canvas.getBoundingClientRect();
  const w = Math.max(40, Math.round(rect.width || 220));
  const h = Math.max(40, Math.round(rect.height || 130));
  canvas.width = Math.round(w * dpr);
  canvas.height = Math.round(h * dpr);
  const ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  if (!layout) return;
  const A = TILE_ASPECT;
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
  for (const p of layout.positions) {
    const X = p.x, Y = p.y * A - p.z * Z_LIFT;
    if (X < minX) minX = X;
    if (X + 1 > maxX) maxX = X + 1;
    if (Y < minY) minY = Y;
    if (Y + A > maxY) maxY = Y + A;
  }
  const pad = 8;
  const availW = Math.max(10, w - pad * 2), availH = Math.max(10, h - pad * 2);
  const scale = Math.min(availW / (maxX - minX), availH / (maxY - minY));
  const ox = pad + (availW - (maxX - minX) * scale) / 2 - minX * scale;
  const oy = pad + (availH - (maxY - minY) * scale) / 2 - minY * scale;
  const sorted = layout.positions.slice().sort((a, b) => (a.z - b.z) || (a.y - b.y) || (a.x - b.x));
  for (const p of sorted) {
    const left = ox + p.x * scale;
    const top = oy + (p.y * A - p.z * Z_LIFT) * scale;
    const tw = scale, th = A * scale;
    ctx.fillStyle = 'rgba(0,0,0,0.28)';
    roundRectPath(ctx, left + tw * 0.06, top + th * 0.08, tw * 0.9, th * 0.9, tw * 0.12);
    ctx.fill();
    const g = ctx.createLinearGradient(0, top, 0, top + th);
    g.addColorStop(0, theme.tileTop);
    g.addColorStop(1, theme.tileBottom);
    roundRectPath(ctx, left, top, tw, th, tw * 0.13);
    ctx.fillStyle = g;
    ctx.fill();
    ctx.strokeStyle = theme.tileBorder;
    ctx.lineWidth = Math.max(0.6, tw * 0.04);
    ctx.stroke();
  }
}

/** Aperçu d'une tuile seule (écran d'accueil). */
export function drawTilePreview(canvas, kind, themeName) {
  const theme = THEMES[themeName] || THEMES.jade;
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  const rect = canvas.getBoundingClientRect();
  const w = Math.max(20, Math.round(rect.width || 72));
  const h = Math.max(20, Math.round(rect.height || 95));
  canvas.width = Math.round(w * dpr);
  canvas.height = Math.round(h * dpr);
  const ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  // épaisseur + ombre
  const off = w * 0.06;
  ctx.fillStyle = 'rgba(0,0,0,0.32)';
  roundRectPath(ctx, w * 0.07, h * 0.06, w * 0.92, h * 0.9, w * 0.12);
  ctx.fill();
  ctx.fillStyle = theme.tileSideDark;
  roundRectPath(ctx, w * 0.04, h * 0.03 + off, w * 0.93, h * 0.93, w * 0.12);
  ctx.fill();
  ctx.fillStyle = theme.tileSide;
  roundRectPath(ctx, w * 0.03, h * 0.02 + off * 0.5, w * 0.94, h * 0.94, w * 0.12);
  ctx.fill();
  const s = document.createElement('canvas');
  s.width = Math.round(w * dpr);
  s.height = Math.round(h * dpr);
  drawTileFace(s.getContext('2d'), kind, s.width, s.height, theme);
  ctx.drawImage(s, 0, 0, w, h);
}

export { hexToRgba };
