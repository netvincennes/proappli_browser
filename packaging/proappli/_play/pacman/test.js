// node test.js : joue les 12 labyrinthes avec un robot et contrôle les règles.
const assert = require('assert'), M = require('./moteur.js'), C = require('./labyrinthes.js');
let graine = 7; const hasard = () => (graine = (graine * 16807) % 2147483647) / 2147483647;
let total = 0;
for (let n = 1; n <= 24; n++) {
  const vus = {}; const m = new M(C, t => { vus[t] = (vus[t] || 0) + 1; }, hasard);
  m.chargerNiveau(n); m.vies = 1e6;
  const t = m.distances(m.joueur, false);
  for (let y = 0; y < M.H; y++) for (let x = 0; x < M.L; x++) if (m.points[y][x]) assert(t[y * M.L + x] >= 0, `niveau ${n} : point inaccessible ${x},${y}`);
  for (let x = 0; x < M.L; x++) assert.equal(m.murs[0][x] === 0, m.murs[30][x] === 0);
  for (let y = 0; y < M.H; y++) assert.equal(m.murs[y][0] === 0, m.murs[y][27] === 0);
  let s = 0, dehors = new Set(), pas = 0;
  while (m.niveau === n && s < 3600) {
    const j = m.joueur;
    if (pas++ % 4 === 0) { // robot : choisit pour la prochaine case, vers le point le plus proche, en évitant les fantômes
      const c = j.p > 0 ? m.suivante(j) : j;
      const f = m.fantomes.filter(f => f.etat === 'dehors' && !f.peur).map(f => m.distances(f, false));
      let best = null, val = 1e9;
      for (let d = 0; d < 4; d++) {
        const x = (c.x + M.DX[d] + M.L) % M.L, y = (c.y + M.DY[d] + M.H) % M.H; if (!m.ouvert(x, y)) continue;
        const dist = m.distances({ x, y }, false); let p = 1e9;
        for (let k = 0; k < dist.length; k++) if (dist[k] >= 0 && m.points[(k / M.L) | 0][k % M.L]) p = Math.min(p, dist[k]);
        const danger = f.reduce((a, t) => a + (t[y * M.L + x] < 5 ? 60 * (5 - t[y * M.L + x]) : 0), 0);
        if (p + danger < val) { val = p + danger; best = d; }
      }
      m.voulu = best;
    }
    m.maj(1 / 60); s += 1 / 60;
    if (m.niveau !== n) break;
    assert.equal(m.murs[m.joueur.y][m.joueur.x], 0, 'joueur dans un mur');
    for (const f of m.fantomes) { const v = m.murs[f.y][f.x]; assert(v !== 1 && !(f.etat === 'dehors' && v === 2), 'fantôme mal placé'); if (f.etat === 'dehors') dehors.add(f.id); }
  }
  assert.equal(m.niveau, n + 1, `niveau ${n} jamais terminé`); assert.equal(dehors.size, 4, 'fantôme jamais sorti');
  total += vus.point; console.log(`niveau ${n} : fini en ${s.toFixed(0)} s, morts ${vus.mort || 0}, fantômes mangés ${vus.fantome || 0}, fruits ${vus.fruit || 0}`);
}
const m = new M(C, null, hasard); let s = 0; while (m.etat !== 'fini' && s < 600) { m.maj(1 / 60); s += 1 / 60; }
assert.equal(m.etat, 'fini', 'sans bouger, la partie doit finir'); assert.equal(m.vies, 0);
console.log('OK', total, 'points mangés');
