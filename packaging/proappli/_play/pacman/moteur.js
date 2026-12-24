/* Glouton — règles du jeu, sans affichage. Licence MIT (voir LICENSE). */
(function (racine) {
  'use strict';
  const L = 28, H = 31, DX = [1, 0, -1, 0], DY = [0, 1, 0, -1];
  const PORTE = { x: 13, y: 11 }, MAISON = { x: 13, y: 14 };
  const PHASES = [7, 20, 7, 20, 5, 20, 5, Infinity]; // dispersion, chasse, dispersion…
  const mod = (a, n) => ((a % n) + n) % n;

  class Moteur {
    constructor(cartes, signal, hasard) {
      this.cartes = cartes; this.signal = signal || (() => {}); this.hasard = hasard || Math.random;
      this.nouvelle();
    }
    nouvelle() {
      this.score = 0; this.vies = 3; this.bonusVie = false; this.niveau = 0;
      this.chargerNiveau(1);
    }
    chargerNiveau(n) {
      this.niveau = n;
      this.carte = this.cartes[(n - 1) % this.cartes.length];
      this.murs = this.carte.murs.map(r => Array.from(r, Number));
      this.points = this.murs.map(r => r.map(v => (v === 0 ? 1 : 0)));
      this.carte.super.forEach(([x, y]) => { this.points[y][x] = 2; });
      this.reste = this.points.flat().filter(Boolean).length;
      this.manges = 0; this.fruit = null;
      this.coins = [[26, 1], [1, 1], [26, 29], [1, 29]].map(([x, y]) => this.proche(x, y));
      this.placer();
    }
    placer() {
      const d = this.proche(13, 23);
      this.joueur = { x: d.x, y: d.y, dir: 2, p: 0, arret: true };
      this.voulu = null; this.peur = 0; this.serie = 0; this.gel = 0;
      this.phase = 0; this.tPhase = PHASES[0]; this.temps = 0;
      this.fantomes = [0, 1, 2, 3].map(i => ({ id: i, x: 12 + i, y: 14, dir: 3, p: 0, etat: 'maison', sortie: [0, 2, 5, 8][i], peur: false }));
      this.etat = 'pret'; this.t = 2;
    }
    ouvert(x, y, maison) {
      const v = this.murs[mod(y, H)][mod(x, L)];
      return v === 0 || (maison && v === 2);
    }
    proche(x, y) {
      let m = null, best = 1e9;
      for (let j = 0; j < H; j++) for (let i = 0; i < L; i++) {
        const d = Math.abs(i - x) + Math.abs(j - y);
        if (d < best && this.murs[j][i] === 0) { best = d; m = { x: i, y: j }; }
      }
      return m;
    }
    distances(cible, maison) {
      const t = new Int16Array(L * H).fill(-1), file = [cible.y * L + cible.x];
      t[file[0]] = 0;
      for (let k = 0; k < file.length; k++) {
        const c = file[k], x = c % L, y = (c / L) | 0;
        for (let d = 0; d < 4; d++) {
          if (!this.ouvert(x + DX[d], y + DY[d], maison)) continue;
          const n = mod(y + DY[d], H) * L + mod(x + DX[d], L);
          if (t[n] < 0) { t[n] = t[c] + 1; file.push(n); }
        }
      }
      return t;
    }
    pos(a) { return { x: a.x + DX[a.dir] * a.p, y: a.y + DY[a.dir] * a.p }; }
    suivante(a) { return { x: mod(a.x + DX[a.dir], L), y: mod(a.y + DY[a.dir], H) }; }
    demiTour(a) {
      if (a.p > 0) { const s = this.suivante(a); a.x = s.x; a.y = s.y; a.p = 1 - a.p; }
      a.dir = (a.dir + 2) % 4;
    }
    diriger(d) {
      this.voulu = d;
      const j = this.joueur;
      if (this.etat === 'jeu' && j.p > 0 && d === (j.dir + 2) % 4) this.demiTour(j);
    }
    avancer(a, dist, choisir, arrive) {
      while (dist > 1e-9) {
        if (a.p === 0 && !choisir(a)) return false;
        const pas = Math.min(dist, 1 - a.p);
        a.p += pas; dist -= pas;
        if (a.p > 1 - 1e-6) { const s = this.suivante(a); a.x = s.x; a.y = s.y; a.p = 0; if (arrive) arrive(a); }
      }
      return true;
    }
    maj(dt) {
      if (this.etat === 'fini') return;
      if (this.etat !== 'jeu') {
        this.t -= dt;
        if (this.t > 0) return;
        if (this.etat === 'pret') { this.etat = 'jeu'; this.signal('depart'); }
        else if (this.etat === 'gagne') { this.chargerNiveau(this.niveau + 1); this.signal('niveau', this.niveau); }
        else if (this.etat === 'mort') {
          this.vies--;
          if (this.vies > 0) { this.placer(); this.signal('vie', this.vies); }
          else { this.etat = 'fini'; this.signal('fin', this.score); }
        }
        return;
      }
      if (this.gel > 0) { this.gel -= dt; return; }
      this.temps += dt;
      if (this.peur > 0) {
        this.peur -= dt;
        if (this.peur <= 0) { this.peur = 0; this.fantomes.forEach(f => { f.peur = false; }); this.signal('finPeur'); }
      } else if ((this.tPhase -= dt) <= 0) {
        this.phase++; this.tPhase = PHASES[this.phase];
        this.fantomes.forEach(f => { if (f.etat === 'dehors') this.demiTour(f); });
      }
      if (this.fruit && (this.fruit.t -= dt) <= 0) this.fruit = null;

      const j = this.joueur;
      j.arret = !this.avancer(j, dt * Math.min(9.6, 8 + 0.15 * this.niveau), a => {
        if (this.voulu !== null && this.ouvert(a.x + DX[this.voulu], a.y + DY[this.voulu])) a.dir = this.voulu;
        return this.ouvert(a.x + DX[a.dir], a.y + DY[a.dir]);
      }, a => this.manger(a));
      if (j.p > 0.55) this.manger(this.suivante(j));
      if (this.etat !== 'jeu') return;
      this.toucher();
      for (const f of this.fantomes) this.majFantome(f, dt);
      this.toucher();
    }
    ajouter(n) {
      this.score += n;
      if (!this.bonusVie && this.score >= 10000) { this.bonusVie = true; this.vies++; this.signal('bonusVie', this.vies); }
    }
    manger(c) {
      const v = this.points[c.y][c.x];
      if (this.fruit && this.fruit.x === c.x && this.fruit.y === c.y) {
        const n = Math.min(5000, 100 * this.niveau); this.fruit = null; this.ajouter(n);
        this.signal('fruit', { x: c.x, y: c.y, n });
      }
      if (!v) return;
      this.points[c.y][c.x] = 0; this.reste--; this.manges++;
      this.ajouter(v === 2 ? 50 : 10);
      this.signal(v === 2 ? 'super' : 'point', c);
      if (v === 2) {
        this.peur = this.dureePeur = Math.max(2, 7.5 - 0.45 * this.niveau); this.serie = 0;
        for (const f of this.fantomes) if (f.etat !== 'yeux') { f.peur = true; if (f.etat === 'dehors') this.demiTour(f); }
      }
      if (this.manges === 70 || this.manges === 170) this.fruit = Object.assign(this.proche(13, 17), { t: 9.5 });
      if (this.reste === 0) { this.etat = 'gagne'; this.t = 2; this.signal('gagne', this.niveau); }
    }
    cible(f) {
      const j = this.joueur;
      if (f.etat === 'yeux') return MAISON;
      if (f.etat === 'sort') return PORTE;
      if (this.phase % 2 === 0) return this.coins[f.id];
      const devant = n => ({ x: j.x + DX[j.dir] * n, y: j.y + DY[j.dir] * n });
      if (f.id === 1) { const c = devant(4); return this.proche(c.x, c.y); }
      if (f.id === 2) { const c = devant(2), r = this.fantomes[0]; return this.proche(2 * c.x - r.x, 2 * c.y - r.y); }
      if (f.id === 3 && Math.abs(f.x - j.x) + Math.abs(f.y - j.y) < 8) return this.coins[3];
      return j;
    }
    majFantome(f, dt) {
      if (f.etat === 'maison') { if (this.temps >= f.sortie) f.etat = 'sort'; else return; }
      const v = f.etat === 'yeux' ? 17 : f.peur ? 4.6 : f.etat === 'sort' ? 5 : Math.min(9.7, 7.1 + 0.22 * this.niveau);
      this.avancer(f, dt * v, a => {
        if (a.etat === 'sort' && a.x === PORTE.x && a.y === PORTE.y) a.etat = 'dehors';
        if (a.etat === 'yeux' && a.x === MAISON.x && a.y === MAISON.y) { a.etat = 'sort'; a.peur = false; }
        const maison = a.etat !== 'dehors';
        let choix = [0, 1, 2, 3].filter(d => this.ouvert(a.x + DX[d], a.y + DY[d], maison));
        if (!maison && choix.length > 1) choix = choix.filter(d => d !== (a.dir + 2) % 4);
        if (!choix.length) return false;
        if (a.peur && !maison) a.dir = choix[(this.hasard() * choix.length) | 0];
        else {
          const t = this.distances(this.cible(a), maison);
          const val = d => { const n = t[mod(a.y + DY[d], H) * L + mod(a.x + DX[d], L)]; return n < 0 ? 9999 : n; };
          a.dir = choix.reduce((m, d) => (val(d) < val(m) ? d : m));
        }
        return true;
      });
    }
    toucher() {
      if (this.etat !== 'jeu') return;
      const p = this.pos(this.joueur);
      for (const f of this.fantomes) {
        if (f.etat === 'yeux' || f.etat === 'maison') continue;
        const q = this.pos(f);
        if (Math.hypot(p.x - q.x, p.y - q.y) > 0.75) continue;
        if (f.peur) {
          f.peur = false; f.etat = 'yeux'; this.serie++;
          const n = 100 * 2 ** this.serie; this.ajouter(n); this.gel = 0.35;
          this.signal('fantome', { x: q.x, y: q.y, n });
        } else { this.etat = 'mort'; this.t = 1.6; this.signal('mort', f.id); return; }
      }
    }
  }
  Moteur.L = L; Moteur.H = H; Moteur.DX = DX; Moteur.DY = DY;
  if (typeof module !== 'undefined') module.exports = Moteur; else racine.Moteur = Moteur;
})(this);
