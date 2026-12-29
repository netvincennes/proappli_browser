// Générateur pseudo-aléatoire déterministe (sans dépendance, sans Node).
// Utilisé pour les donnes, le défi du jour et les mélanges.

/** Hache une chaîne en entier 32 bits non signé (xmur3). */
export function hashString(str) {
  const s = String(str == null ? '' : str);
  let h = 1779033703 ^ s.length;
  for (let i = 0; i < s.length; i++) {
    h = Math.imul(h ^ s.charCodeAt(i), 3432918353);
    h = (h << 13) | (h >>> 19);
  }
  h = Math.imul(h ^ (h >>> 16), 2246822507);
  h = Math.imul(h ^ (h >>> 13), 3266489909);
  return (h ^ (h >>> 16)) >>> 0;
}

/** Mulberry32 : retourne une fonction () => [0,1). */
export function mulberry32(seed) {
  let a = (seed >>> 0) || 1;
  return function next() {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Normalise une graine (chaîne, nombre, fonction, ou aléatoire) en fonction RNG. */
export function makeRng(seed) {
  if (typeof seed === 'function') return seed;
  if (typeof seed === 'number' && Number.isFinite(seed)) return mulberry32(seed);
  if (typeof seed === 'string' && seed.length) return mulberry32(hashString(seed));
  let s = 0;
  try {
    if (typeof crypto !== 'undefined' && crypto.getRandomValues) {
      const b = new Uint32Array(1);
      crypto.getRandomValues(b);
      s = b[0];
    } else {
      s = (Date.now() ^ (Math.random() * 0xffffffff)) >>> 0;
    }
  } catch (e) {
    s = (Date.now() ^ (Math.random() * 0xffffffff)) >>> 0;
  }
  return mulberry32(s);
}

/** Retourne un entier dans [0, n). */
export function randInt(rng, n) {
  if (n <= 0) return 0;
  return Math.floor(rng() * n);
}

/** Copie mélangée (Fisher-Yates). */
export function shuffle(arr, rng) {
  const out = arr.slice();
  for (let i = out.length - 1; i > 0; i--) {
    const j = Math.floor(rng() * (i + 1));
    const tmp = out[i];
    out[i] = out[j];
    out[j] = tmp;
  }
  return out;
}

/** Date locale au format YYYY-MM-DD (graine du défi du jour). */
export function todayKey(date) {
  const d = date instanceof Date ? date : new Date();
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}
