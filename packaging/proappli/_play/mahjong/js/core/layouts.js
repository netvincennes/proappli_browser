// Plateaux du mahjong solitaire.
// Chaque couche est une grille ASCII : '#' = tuile, '.' = vide.
// dx/dy décalent la couche en unités de tuile (les demi-tuiles créent le décalage classique).
// z est la hauteur de la couche (0 = base).

const RAW_LAYOUTS = [
  {
    id: 'croix',
    name: 'Croix de Jade',
    subtitle: 'Une croix équilibrée pour se lancer',
    difficulty: 1,
    difficultyLabel: 'Facile',
    parTime: 210,
    layers: [
      {
        z: 0, dx: 0, dy: 0,
        rows: [
          '..########..',
          '..########..',
          '..########..',
          '############',
          '############',
          '..########..',
          '..########..',
          '..########..',
        ],
      },
      { z: 1, dx: 4, dy: 2, rows: ['####', '####', '####', '####'] },
      { z: 2, dx: 5, dy: 2, rows: ['##', '##', '##', '##'] },
    ],
  },
  {
    id: 'papillon',
    name: 'Papillon',
    subtitle: 'Deux ailes et un corps central',
    difficulty: 2,
    difficultyLabel: 'Moyen',
    parTime: 260,
    layers: [
      {
        z: 0, dx: 0, dy: 0,
        rows: ['.####.', '######', '######', '######', '.#####', '..####', '...###', '....##'],
      },
      {
        z: 0, dx: 10, dy: 0,
        rows: ['.####.', '######', '######', '######', '.#####', '..####', '...###', '....##'],
      },
      { z: 0, dx: 7, dy: 0, rows: ['##', '##', '##', '##', '##', '##', '##', '##'] },
      { z: 1, dx: 1.5, dy: 2, rows: ['##', '##', '##', '##'] },
      { z: 1, dx: 11.5, dy: 2, rows: ['##', '##', '##', '##'] },
      { z: 1, dx: 7, dy: 3, rows: ['##', '##'] },
      { z: 2, dx: 1.5, dy: 3, rows: ['##', '##'] },
      { z: 2, dx: 11.5, dy: 3, rows: ['##', '##'] },
      { z: 2, dx: 7, dy: 3, rows: ['##', '##'] },
    ],
  },
  {
    id: 'diamant',
    name: 'Diamant',
    subtitle: 'Un écrin de tuiles à facettes',
    difficulty: 2,
    difficultyLabel: 'Moyen',
    parTime: 260,
    layers: [
      {
        z: 0, dx: 0, dy: 0,
        rows: [
          '..######..',
          '.########.',
          '##########',
          '##########',
          '##########',
          '##########',
          '.########.',
          '..######..',
        ],
      },
      { z: 1, dx: 1, dy: 2, rows: ['########', '########', '########', '########'] },
      { z: 2, dx: 3, dy: 1.5, rows: ['####', '####', '####', '####', '####'] },
    ],
  },
  {
    id: 'forteresse',
    name: 'Forteresse',
    subtitle: 'Un anneau de remparts et quatre tours',
    difficulty: 3,
    difficultyLabel: 'Difficile',
    parTime: 280,
    layers: [
      {
        z: 0, dx: 0, dy: 0,
        rows: [
          '############',
          '############',
          '###..##..###',
          '###..##..###',
          '###..##..###',
          '###..##..###',
          '############',
          '############',
        ],
      },
      {
        z: 1, dx: 3, dy: 1,
        rows: ['######', '######', '##....##', '##....##', '######', '######'],
      },
      { z: 2, dx: 5, dy: 3, rows: ['##', '##'] },
      { z: 1, dx: 1, dy: 1, rows: ['#'] },
      { z: 1, dx: 10, dy: 1, rows: ['#'] },
      { z: 1, dx: 1, dy: 6, rows: ['#'] },
      { z: 1, dx: 10, dy: 6, rows: ['#'] },
    ],
  },
  {
    id: 'pyramide',
    name: 'Pyramide',
    subtitle: 'Trois paliers jusqu’au sommet',
    difficulty: 3,
    difficultyLabel: 'Difficile',
    parTime: 320,
    layers: [
      { z: 0, dx: 0, dy: 0, rows: Array.from({ length: 8 }, () => '############') },
      { z: 1, dx: 2, dy: 2, rows: Array.from({ length: 4 }, () => '########') },
      { z: 2, dx: 4, dy: 2, rows: Array.from({ length: 4 }, () => '####') },
    ],
  },
  {
    id: 'tortue',
    name: 'Tortue',
    subtitle: 'Le grand classique à quatre étages',
    difficulty: 4,
    difficultyLabel: 'Expert',
    parTime: 360,
    layers: [
      {
        z: 0, dx: 0, dy: 0,
        rows: [
          '..########..',
          '.##########.',
          '############',
          '############',
          '############',
          '############',
          '.##########.',
          '..########..',
        ],
      },
      { z: 1, dx: 2, dy: 2, rows: Array.from({ length: 4 }, () => '########') },
      { z: 2, dx: 4, dy: 2, rows: Array.from({ length: 4 }, () => '####') },
      { z: 3, dx: 3, dy: 3, rows: ['######', '######'] },
    ],
  },
];

/** Construit la liste des positions {x,y,z} d'un plateau brut. */
export function buildPositions(layers) {
  const positions = [];
  for (const layer of layers) {
    const z = Number(layer.z) || 0;
    const dx = Number(layer.dx) || 0;
    const dy = Number(layer.dy) || 0;
    layer.rows.forEach((row, r) => {
      for (let c = 0; c < row.length; c++) {
        if (row[c] === '#') {
          positions.push({ x: dx + c, y: dy + r, z });
        }
      }
    });
  }
  return positions;
}

function buildLayout(raw) {
  const positions = buildPositions(raw.layers);
  // Détection de doublons exacts (même x,y,z).
  const seen = new Set();
  for (const p of positions) {
    const key = `${p.x}|${p.y}|${p.z}`;
    if (seen.has(key)) throw new Error(`Plateau ${raw.id} : position en double ${key}`);
    seen.add(key);
  }
  return Object.freeze(Object.assign({}, raw, {
    positions,
    count: positions.length,
    pairs: positions.length / 2,
  }));
}

export const LAYOUTS = RAW_LAYOUTS.map(buildLayout);
export const LAYOUT_BY_ID = Object.fromEntries(LAYOUTS.map((l) => [l.id, l]));

export function getLayout(id) {
  return LAYOUT_BY_ID[id] || null;
}

/** Bornes du plateau en unités de tuile (x, y, z). */
export function layoutBounds(layout) {
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity, maxZ = 0;
  for (const p of layout.positions) {
    if (p.x < minX) minX = p.x;
    if (p.x > maxX) maxX = p.x;
    if (p.y < minY) minY = p.y;
    if (p.y > maxY) maxY = p.y;
    if (p.z > maxZ) maxZ = p.z;
  }
  return { minX, maxX: maxX + 1, minY, maxY: maxY + 1, maxZ };
}

// Plateau fixe du tutoriel : 12 tuiles (6 paires), avec des tuiles libres, couvertes et coincées.
export const TUTORIAL_LAYOUT = Object.freeze({
  id: 'tutoriel',
  name: 'Leçon',
  subtitle: 'Apprendre les bases',
  difficulty: 0,
  difficultyLabel: 'Tutoriel',
  parTime: 0,
  positions: [
    // z = 0 : rangée 0 puis rangée 1
    { x: 0, y: 0, z: 0 }, { x: 1, y: 0, z: 0 }, { x: 2, y: 0, z: 0 }, { x: 3, y: 0, z: 0 },
    { x: 0, y: 1, z: 0 }, { x: 1, y: 1, z: 0 }, { x: 2, y: 1, z: 0 }, { x: 3, y: 1, z: 0 },
    // z = 1 : 2×2 au centre
    { x: 1, y: 0, z: 1 }, { x: 2, y: 0, z: 1 },
    { x: 1, y: 1, z: 1 }, { x: 2, y: 1, z: 1 },
  ],
  count: 12,
  pairs: 6,
});

// Types fixés du tutoriel (indexés par clé "x,y,z").
export const TUTORIAL_KINDS = {
  '1,0,1': 0, '2,0,1': 0,       // 1 de points (paire du haut)
  '1,1,1': 1, '2,1,1': 1,       // 2 de points (paire du haut)
  '0,0,0': 9, '0,1,0': 9,       // 1 de bambou (colonne gauche)
  '3,0,0': 10, '3,1,0': 10,     // 2 de bambou (colonne droite)
  '1,0,0': 33, '1,1,0': 33,     // dragons rouges (coincés)
  '2,0,0': 34, '2,1,0': 35,     // fleurs (appariées par groupe)
};
