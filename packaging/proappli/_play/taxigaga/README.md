# Taxi Gaga

Jeu de taxi en 3D dans le centre de Paris, pour ordinateur et téléphone. Aucune compilation, aucun service extérieur.

- `index.html`, `jeu.js` : écrans, conduite, clients, trafic, sons. `monde.js` : ville, monuments, itinéraires (A*).
- `paris.json` : rues, bâtiments, eau et jardins. Fabriqué par `outils/carte.py`.
- Scores : `PBGames.ui({ game: 'taxigaga' })`, envoyés à la fin d'un « service » seulement, jamais en balade libre.

## Refaire la carte

Zone : `48.8455,2.2845,48.8785,2.3580`. Trois réponses Overpass à mettre dans un dossier, puis `python3 outils/carte.py DOSSIER` (demande `shapely`, environ 2 minutes) :

- `routes.json` : `way[highway~"^(motorway|trunk|primary|secondary|tertiary|unclassified|residential|living_street|.*_link)$"]`, `out body geom`
- `decor.json` : eau, parcs, jardins, pelouses, places piétonnes (ways et relations), `out body geom`
- `bati.json` : `way[building]`, `out tags geom`

## Licences

- Code du jeu : AGPL-3.0-or-later, comme le reste de `packaging/proappli/`.
- `paris.json` : © contributeurs OpenStreetMap, [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/).
- `lib/three.module.min.js` : three.js r160, MIT (`lib/LICENSE-three`).
- Idée inspirée des jeux de taxi, dont Fog City Cab de lucasmasen. Aucun code, modèle ni donnée n'en est repris.
