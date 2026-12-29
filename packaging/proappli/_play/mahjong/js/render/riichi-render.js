// Rendu Canvas 2D de la table de Riichi à 4 joueurs.
// Réutilise les faces de tuiles vectorielles de render.js.

import { THEMES, drawTileFace, roundRectPath, TILE_ASPECT } from './render.js';
import { KINDS, tileName } from '../core/tiles.js';
import { sumCounts } from '../core/riichi-rules.js';

const SEAT_CHARS = ['東', '南', '西', '北'];

export class RiichiRenderer {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.themeName = 'jade';
    this.theme = THEMES.jade;
    this.w = 1;
    this.h = 1;
    this.dpr = 1;
    this.engine = null;
    this.sprites = new Map();
    this.backSprites = new Map();
    this.handRects = [];
    this.hoverHandIndex = null;
    this.selectableKinds = null; // Set<kind> ou null
    this.selectableMode = false; // vrai si c'est au joueur humain de choisir
    this.riichiMode = false;
    this.highlightSelectable = false; // entourer les tuiles jouables (mode riichi / riichi forcé)
    this.particles = [];
  }

  setTheme(name) {
    const n = THEMES[name] ? name : 'jade';
    if (n !== this.themeName) {
      this.themeName = n;
      this.theme = THEMES[n];
      this.sprites.clear();
      this.backSprites.clear();
    }
  }

  setEngine(engine) {
    this.engine = engine;
    this.hoverHandIndex = null;
  }

  resize() {
    const rect = this.canvas.getBoundingClientRect();
    const w = Math.max(1, Math.round(rect.width || this.canvas.clientWidth || 320));
    const h = Math.max(1, Math.round(rect.height || this.canvas.clientHeight || 320));
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    this.w = w;
    this.h = h;
    this.dpr = dpr;
    this.canvas.width = Math.round(w * dpr);
    this.canvas.height = Math.round(h * dpr);
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    this.sprites.clear();
    this.backSprites.clear();
  }

  getSprite(kind, w, h) {
    const pw = Math.max(8, Math.round(w * this.dpr));
    const ph = Math.max(8, Math.round(h * this.dpr));
    const key = `${kind}_${pw}_${ph}_${this.themeName}`;
    let c = this.sprites.get(key);
    if (c) return c;
    c = document.createElement('canvas');
    c.width = pw;
    c.height = ph;
    drawTileFace(c.getContext('2d'), kind, pw, ph, this.theme);
    if (this.sprites.size > 400) this.sprites.clear();
    this.sprites.set(key, c);
    return c;
  }

  getBackSprite(w, h) {
    const pw = Math.max(8, Math.round(w * this.dpr));
    const ph = Math.max(8, Math.round(h * this.dpr));
    const key = `${pw}_${ph}_${this.themeName}`;
    let c = this.backSprites.get(key);
    if (c) return c;
    c = document.createElement('canvas');
    c.width = pw;
    c.height = ph;
    const ctx = c.getContext('2d');
    const th = this.theme;
    // face arrière : jade profond et liseré doré
    roundRectPath(ctx, pw * 0.03, ph * 0.02, pw * 0.94, ph * 0.96, pw * 0.14);
    const g = ctx.createLinearGradient(0, 0, pw, ph);
    g.addColorStop(0, '#2a6b58');
    g.addColorStop(0.5, '#1a4a3e');
    g.addColorStop(1, '#0f2e28');
    ctx.fillStyle = g;
    ctx.fill();
    ctx.lineWidth = Math.max(1, pw * 0.035);
    ctx.strokeStyle = th.gold;
    ctx.stroke();
    roundRectPath(ctx, pw * 0.13, ph * 0.09, pw * 0.74, ph * 0.82, pw * 0.09);
    ctx.lineWidth = Math.max(1, pw * 0.018);
    ctx.strokeStyle = 'rgba(232,200,119,0.55)';
    ctx.stroke();
    // motif central : losange doré
    ctx.save();
    ctx.translate(pw * 0.5, ph * 0.5);
    ctx.rotate(Math.PI / 4);
    const s = pw * 0.18;
    ctx.strokeStyle = 'rgba(232,200,119,0.75)';
    ctx.lineWidth = Math.max(1, pw * 0.025);
    roundRectPath(ctx, -s, -s, s * 2, s * 2, s * 0.25);
    ctx.stroke();
    ctx.fillStyle = 'rgba(232,200,119,0.22)';
    ctx.fill();
    ctx.restore();
    if (this.backSprites.size > 60) this.backSprites.clear();
    this.backSprites.set(key, c);
    return c;
  }

  _drawTile(ctx, kind, x, y, w, h, opts = {}) {
    const faceDown = !!opts.faceDown;
    const lift = opts.lift || 0;
    const alpha = opts.alpha == null ? 1 : opts.alpha;
    ctx.save();
    if (alpha < 1) ctx.globalAlpha = alpha;
    const yy = y - lift;
    // ombre
    ctx.fillStyle = 'rgba(0,0,0,0.30)';
    roundRectPath(ctx, x + w * 0.06, yy + h * 0.07, w * 0.92, h * 0.93, w * 0.13);
    ctx.fill();
    // épaisseur
    const off = Math.max(1.5, w * 0.06);
    ctx.fillStyle = this.theme.tileSideDark;
    roundRectPath(ctx, x + w * 0.035, yy + h * 0.03 + off, w * 0.93, h * 0.94, w * 0.12);
    ctx.fill();
    ctx.fillStyle = this.theme.tileSide;
    roundRectPath(ctx, x + w * 0.025, yy + h * 0.02 + off * 0.5, w * 0.95, h * 0.95, w * 0.12);
    ctx.fill();
    const sprite = faceDown ? this.getBackSprite(w, h) : this.getSprite(kind, w, h);
    ctx.drawImage(sprite, x, yy, w, h);
    ctx.restore();
  }

  _ring(ctx, x, y, w, h, color, width, now, pulse) {
    const a = pulse ? 0.65 + 0.35 * Math.sin(now / 170) : 1;
    ctx.save();
    ctx.globalAlpha = a;
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.shadowColor = color;
    ctx.shadowBlur = 12;
    roundRectPath(ctx, x - 2, y - 2, w + 4, h + 4, w * 0.16);
    ctx.stroke();
    ctx.restore();
  }

  handHit(clientX, clientY) {
    const r = this.canvas.getBoundingClientRect();
    const x = clientX - r.left;
    const y = clientY - r.top;
    for (let i = this.handRects.length - 1; i >= 0; i--) {
      const hr = this.handRects[i];
      if (x >= hr.x && x <= hr.x + hr.w && y >= hr.y - 8 && y <= hr.y + hr.h) {
        return { index: i, kind: hr.kind, isDrawn: hr.isDrawn, rect: hr };
      }
    }
    return null;
  }

  spawnBurst(x, y, colors, count) {
    const n = count || 26;
    for (let i = 0; i < n; i++) {
      const a = Math.random() * Math.PI * 2;
      const sp = 80 + Math.random() * 170;
      this.particles.push({
        x, y,
        vx: Math.cos(a) * sp,
        vy: Math.sin(a) * sp - 70,
        gravity: 190,
        life: 0.9 + Math.random() * 0.7,
        maxLife: 1.5,
        size: 3 + Math.random() * 4,
        color: colors[(Math.random() * colors.length) | 0],
        rot: Math.random() * 6,
        vr: (Math.random() - 0.5) * 9,
      });
    }
  }

  celebrate() {
    const th = this.theme;
    const colors = [th.gold, '#ffd27a', '#ffffff', '#ff9fbd', '#8fe0c0'];
    this.spawnBurst(this.w * 0.5, this.h * 0.45, colors, 46);
    this.spawnBurst(this.w * 0.25, this.h * 0.35, colors, 24);
    this.spawnBurst(this.w * 0.75, this.h * 0.35, colors, 24);
  }

  draw(now, dt) {
    const ctx = this.ctx;
    if (!ctx) return;
    const w = this.w, h = this.h;
    ctx.clearRect(0, 0, w, h);
    const eng = this.engine;
    if (!eng) return;

    // fond de table
    const th = this.theme;
    const bg = ctx.createRadialGradient(w / 2, h * 0.46, 20, w / 2, h * 0.46, Math.max(w, h) * 0.72);
    bg.addColorStop(0, 'rgba(38, 108, 88, 0.55)');
    bg.addColorStop(0.55, 'rgba(16, 58, 48, 0.42)');
    bg.addColorStop(1, 'rgba(4, 18, 15, 0.55)');
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, w, h);
    // bord doré discret
    ctx.strokeStyle = 'rgba(232,200,119,0.14)';
    ctx.lineWidth = 1;
    roundRectPath(ctx, 4, 4, w - 8, h - 8, 16);
    ctx.stroke();

    const pl = eng.players;
    const handW = Math.max(17, Math.min(72, (w - 26) / 14.6));
    const handH = handW * TILE_ASPECT;
    const handY = h - handH - 9;
    const gap = Math.max(1, handW * 0.045);
    const dW = Math.max(11, Math.min(30, handW * 0.62));
    const dH = dW * TILE_ASPECT;
    const mW = Math.max(13, Math.min(40, handW * 0.64));
    const mH = mW * TILE_ASPECT;
    const bH = Math.max(15, Math.min(34, handW * 0.7));
    const bW = bH / TILE_ASPECT;
    const bGap = Math.max(1, bW * 0.12);

    const human = pl[0];
    const humanMelds = human.melds || [];
    const humanMeldTiles = humanMelds.reduce((s, m) => s + m.tiles.length, 0);
    const handTiles = [];
    for (let k = 0; k < 34; k++) for (let i = 0; i < human.hand[k]; i++) handTiles.push(k);
    let drawnKind = null;
    if (human.drawnTile != null) {
      const idx = handTiles.lastIndexOf(human.drawnTile);
      if (idx >= 0) { handTiles.splice(idx, 1); drawnKind = human.drawnTile; }
    }
    const totalHandW = handTiles.length * (handW + gap) + (drawnKind != null ? gap * 2.5 + handW : 0);
    const handStartX = Math.max(6, (w - totalHandW) / 2);

    const topRowW = sumCounts(pl[2].hand) * (bW + bGap);
    const topY = 7;
    const topMeldsY = topY + bH + 5;
    const humanMeldsY = handY - mH - 4;

    const centerTop = topMeldsY + ((pl[2].melds || []).length ? mH + 5 : 0);
    const centerBottom = humanMeldsY - 4;
    const cy = Math.max(centerTop + 30, Math.min(centerBottom - 30, (centerTop + centerBottom) / 2));
    const boxW = Math.min(w * 0.34, Math.max(64, 5.0 * dW));
    const boxH = Math.min(120, Math.max(46, 3.9 * dH));

    // ------------------------------------------------------------------ déchets
    const drawDiscardGrid = (p, maxCols, startXFn, startYFn) => {
      const discs = pl[p].discards || [];
      const n = discs.length;
      const rows = Math.ceil(n / maxCols);
      for (let i = 0; i < n; i++) {
        const row = Math.floor(i / maxCols);
        const col = i % maxCols;
        const x = startXFn(col, rows);
        const y = startYFn(row, rows);
        const d = discs[i];
        const isLast = eng.lastDiscard && eng.lastDiscard.player === p && i === n - 1 && !d.called;
        this._drawTile(ctx, d.kind, x, y, dW, dH, { alpha: d.called ? 0.35 : 1, lift: isLast ? 2 : 0 });
        if (isLast) this._ring(ctx, x, y - 2, dW, dH, th.gold, Math.max(1.5, dW * 0.09), now, true);
        if (d.riichi) {
          // petit reflet doré pour une tuile de déclaration riichi
          ctx.save();
          ctx.fillStyle = th.gold;
          ctx.beginPath();
          ctx.arc(x + dW * 0.5, y - 2 + dH * 0.08, Math.max(1.5, dW * 0.08), 0, Math.PI * 2);
          ctx.fill();
          ctx.restore();
        }
      }
    };
    // bas (joueur 0)
    drawDiscardGrid(0, 6,
      (col) => w / 2 - 3 * dW + col * (dW + 1),
      (row) => cy + boxH / 2 + 7 + row * (dH + 1));
    // haut (joueur 2)
    {
      const n = pl[2].discards.length;
      const rows = Math.ceil(n / 6);
      const topZoneY = cy - boxH / 2 - 7 - rows * (dH + 1);
      drawDiscardGrid(2, 6,
        (col) => w / 2 - 3 * dW + col * (dW + 1),
        (row) => topZoneY + row * (dH + 1));
    }
    // gauche (joueur 3) : 4 colonnes
    {
      const n = pl[3].discards.length;
      const rows = Math.ceil(n / 4);
      const zoneH = rows * (dH + 1);
      const startY = cy - zoneH / 2;
      const startX = w / 2 - boxW / 2 - 7 - 4 * dW;
      drawDiscardGrid(3, 4,
        (col) => startX + col * (dW + 1),
        (row) => startY + row * (dH + 1));
    }
    // droite (joueur 1)
    {
      const n = pl[1].discards.length;
      const rows = Math.ceil(n / 4);
      const zoneH = rows * (dH + 1);
      const startY = cy - zoneH / 2;
      const startX = w / 2 + boxW / 2 + 7;
      drawDiscardGrid(1, 4,
        (col) => startX + col * (dW + 1),
        (row) => startY + row * (dH + 1));
    }

    // ------------------------------------------------------------------ centre : dora & manche
    ctx.save();
    roundRectPath(ctx, w / 2 - boxW / 2, cy - boxH / 2, boxW, boxH, Math.min(14, boxW * 0.16));
    ctx.fillStyle = 'rgba(4, 18, 15, 0.42)';
    ctx.fill();
    ctx.strokeStyle = 'rgba(232,200,119,0.28)';
    ctx.lineWidth = 1;
    ctx.stroke();
    const indicators = eng.doraIndicators || [];
    const iw = Math.min(boxW * 0.26, 30, (boxW - 16) / Math.max(1, indicators.length) - 3);
    const ih = iw * TILE_ASPECT;
    const totalIW = indicators.length * iw + Math.max(0, indicators.length - 1) * 3;
    let ix = w / 2 - totalIW / 2;
    const iy = cy - ih / 2 + Math.min(6, boxH * 0.08);
    for (const ind of indicators) {
      this._drawTile(ctx, ind, ix, iy, iw, ih);
      ix += iw + 3;
    }
    ctx.fillStyle = 'rgba(246,240,226,0.78)';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    const fs = Math.max(8, Math.min(11, boxW * 0.14));
    ctx.font = `700 ${fs}px system-ui, sans-serif`;
    ctx.fillText('DORA', w / 2, cy - boxH / 2 + Math.max(8, fs * 0.9));
    ctx.font = `600 ${Math.max(9, Math.min(13, boxW * 0.16))}px system-ui, sans-serif`;
    ctx.fillStyle = th.gold;
    ctx.fillText(`${eng.roundLabel()} · Mur ${eng.remainingLive()}`, w / 2, cy + boxH / 2 - Math.max(8, fs));
    ctx.restore();

    // ------------------------------------------------------------------ adversaires : dos de tuiles & melds
    const drawBackRow = (p, x0, y0, n, horizontal, step) => {
      for (let i = 0; i < n; i++) {
        if (horizontal) this._drawTile(ctx, 0, x0 + i * (bW + bGap), y0, bW, bH, { faceDown: true });
        else this._drawTile(ctx, 0, x0, y0 + i * step, bW, bH, { faceDown: true });
      }
    };
    // haut (p2)
    {
      const n = sumCounts(pl[2].hand);
      const x0 = w / 2 - topRowW / 2;
      if (eng.current === 2 && eng.phase !== 'ended' && eng.phase !== 'gameover') {
        ctx.save();
        ctx.shadowColor = th.gold;
        ctx.shadowBlur = 16;
        roundRectPath(ctx, x0 - 6, topY - 4, topRowW + 10, bH + 8, 8);
        ctx.strokeStyle = th.gold;
        ctx.lineWidth = 1.5;
        ctx.stroke();
        ctx.restore();
      }
      drawBackRow(2, x0, topY, n, true);
      if (pl[2].riichi) this._riichiStick(ctx, x0 + topRowW + 8, topY + bH * 0.2);
    }
    // gauche (p3) & droite (p1)
    for (const side of [3, 1]) {
      const n = sumCounts(pl[side].hand);
      const step = bH * 0.62;
      const total = (n - 1) * step + bH;
      let y0 = cy - total / 2;
      y0 = Math.max(topMeldsY + 2, Math.min(h - handH - 18 - total, y0));
      const x0 = side === 3 ? 6 : w - bW - 6;
      if (eng.current === side && eng.phase !== 'ended' && eng.phase !== 'gameover') {
        ctx.save();
        ctx.shadowColor = th.gold;
        ctx.shadowBlur = 16;
        roundRectPath(ctx, x0 - 4, y0 - 4, bW + 8, total + 8, 8);
        ctx.strokeStyle = th.gold;
        ctx.lineWidth = 1.5;
        ctx.stroke();
        ctx.restore();
      }
      drawBackRow(side, x0, y0, n, false, step);
      if (pl[side].riichi) this._riichiStick(ctx, side === 3 ? x0 + bW + 4 : x0 - 18, y0 + 2);
    }

    // melds des adversaires
    const drawMeldRow = (p, x0, y0, maxWidth, rightAlign) => {
      const melds = pl[p].melds || [];
      if (!melds.length) return;
      let x = x0;
      if (rightAlign) {
        const total = melds.reduce((s, m) => s + m.tiles.length, 0);
        x = x0 - total * (mW + 1);
      }
      for (const m of melds) {
        for (let i = 0; i < m.tiles.length; i++) {
          this._drawTile(ctx, m.tiles[i], x, y0, mW, mH);
          x += mW + 1;
        }
        x += 3;
      }
    };
    // p2 sous les dos du haut
    drawMeldRow(2, w / 2 - ((pl[2].melds || []).reduce((s, m) => s + m.tiles.length, 0) * (mW + 1)) / 2, topMeldsY, w, false);
    // p1 à droite, p3 à gauche (empilés vers le bas)
    for (const side of [1, 3]) {
      let y = topMeldsY;
      const melds = pl[side].melds || [];
      for (const m of melds) {
        const total = m.tiles.length * (mW + 1);
        const x0 = side === 1 ? w - 6 - total : 6;
        for (let i = 0; i < m.tiles.length; i++) this._drawTile(ctx, m.tiles[i], x0 + i * (mW + 1), y, mW, mH);
        y += mH + 2;
      }
    }

    // melds du joueur humain (au-dessus de sa main, alignés à droite)
    if (humanMeldTiles > 0) {
      const total = humanMelds.reduce((s, m) => s + m.tiles.length, 0) * (mW + 1);
      let x = Math.min(w - 6 - total, handStartX + totalHandW - total);
      x = Math.max(6, x);
      for (const m of humanMelds) {
        for (let i = 0; i < m.tiles.length; i++) {
          this._drawTile(ctx, m.tiles[i], x, humanMeldsY, mW, mH);
          x += mW + 1;
        }
        x += 3;
      }
    }

    // ------------------------------------------------------------------ main du joueur humain
    this.handRects = [];
    if (eng.current === 0 && eng.phase === 'discard') {
      ctx.save();
      ctx.shadowColor = th.gold;
      ctx.shadowBlur = 18;
      roundRectPath(ctx, handStartX - 6, handY - 6, totalHandW + 12, handH + 12, 12);
      ctx.strokeStyle = 'rgba(232,200,119,0.55)';
      ctx.lineWidth = 1.5;
      ctx.stroke();
      ctx.restore();
    }
    let hx = handStartX;
    const sel = this.selectableKinds;
    const interactive = this.selectableMode && sel;
    for (let i = 0; i < handTiles.length; i++) {
      const k = handTiles[i];
      const selectable = !interactive || sel.has(k);
      const hovered = this.hoverHandIndex === i;
      const lift = hovered && selectable ? Math.max(4, handW * 0.12) : 0;
      this._drawTile(ctx, k, hx, handY, handW, handH, { lift, alpha: interactive && !selectable ? 0.5 : 1 });
      if (interactive && selectable && this.highlightSelectable && !hovered) {
        this._ring(ctx, hx, handY - lift, handW, handH, th.gold, Math.max(1.2, handW * 0.045), now, false);
      }
      if (hovered && selectable) {
        this._ring(ctx, hx, handY - lift, handW, handH, th.gold, Math.max(2, handW * 0.07), now, false);
      }
      this.handRects.push({ x: hx, y: handY, w: handW, h: handH, kind: k, isDrawn: false });
      hx += handW + gap;
    }
    if (drawnKind != null) {
      hx += gap * 1.5;
      const i = handTiles.length;
      const selectable = !interactive || sel.has(drawnKind);
      const hovered = this.hoverHandIndex === i;
      const lift = hovered && selectable ? Math.max(4, handW * 0.12) : 0;
      this._drawTile(ctx, drawnKind, hx, handY, handW, handH, { lift, alpha: interactive && !selectable ? 0.5 : 1 });
      if (interactive && selectable && this.highlightSelectable && !hovered) {
        this._ring(ctx, hx, handY - lift, handW, handH, th.gold, Math.max(1.2, handW * 0.045), now, false);
      }
      if (hovered && selectable) {
        this._ring(ctx, hx, handY - lift, handW, handH, th.gold, Math.max(2, handW * 0.07), now, false);
      }
      this.handRects.push({ x: hx, y: handY, w: handW, h: handH, kind: drawnKind, isDrawn: true });
    }
    if (human.riichi) this._riichiStick(ctx, Math.min(w - 30, handStartX + totalHandW + 4), handY - 18);

    // ------------------------------------------------------------------ particules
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
        ctx.fillRect(-p.size / 2, -p.size / 2, p.size, p.size * 0.6);
        ctx.restore();
        keep.push(p);
      }
      this.particles = keep;
    }
  }

  _riichiStick(ctx, x, y) {
    const th = this.theme;
    ctx.save();
    ctx.fillStyle = th.gold;
    roundRectPath(ctx, x, y, 16, 5, 2.5);
    ctx.fill();
    ctx.fillStyle = '#ffffff';
    ctx.beginPath();
    ctx.arc(x + 8, y + 2.5, 1.3, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }
}

export { tileName, KINDS, SEAT_CHARS };
