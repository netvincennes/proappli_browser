# Taxi Gaga

Jeu de taxi en 3D dans le centre de Paris, pour ordinateur et téléphone. Aucune compilation, aucun service extérieur.

- `index.html`, `jeu.js` : écrans, conduite, sauts, clients, trafic, sons.
- `monde.js` : ville, monuments, remparts, itinéraires (A*). `details.js` : voitures, passants, boutiques, plaques de rue, métro, feux tricolores fantaisistes (`FEUX` dans `lieux.js`).
- `folies.js` : tremplins, camions porte-voitures vides à sauter, objets à renverser, barrages en bois, radars (applaudis par les passants), explosions, police et barrages, manifestants, chiens, vélos, trottinettes, défis, klaxon et pouvoirs des taxis.
- `musique.js` : deux morceaux par chauffeur (`musiques/`, licence Pixabay, fichiers hors du dépôt), et trois musiques originales jouées en direct.
- `taxis.js` : les six taxis, inspirés de voitures connues, sans logo ni modèle repris.
- `chauffeurs.js` : les cinq chauffeurs, chacun avec sa voiture (`car`). `lieux.js` : destinations connues, quartiers de départ, noms des panneaux et répliques des clients.
- Grand plan (touche P, ou toucher le petit plan) : zoom, déplacement, choix d'un lieu. Panneaux de direction : `Streets.directions()` dans `details.js`, calculés par plus court chemin en respectant les sens uniques.
- `paris.json`, `vincennes.json` : rues, bâtiments, eau, jardins (`outils/carte.py`). `boutiques.json`, `boutiques-vincennes.json` : enseignes, métro, bus (`outils/boutiques.py`).
- Scores : `PBGames.ui({ game: 'taxigaga' })`, envoyés à la fin d'un « service » seulement, jamais en balade libre.
- Police : bloqué plus de 5 secondes (`held`), le taxi est arrêté (`arrest()`), puis `prison()` efface l'argent et les courses de la partie ; le record et les taxis débloqués restent.
- Règle du jeu : personne n'est blessé, la police ne tire jamais. Passants, manifestants, chiens et cyclistes s’écartent toujours.
- Après une modification, changer `?v=` dans `index.html` et dans les `import`.

## Refaire la carte

Zones : Paris `48.8455,2.2845,48.8785,2.3580` ; Vincennes `48.8290,2.4130,48.8545,2.4570`. Trois réponses Overpass à mettre dans un dossier, puis `python3 outils/carte.py DOSSIER paris` (ou `vincennes`), et `outils/boutiques.py` de la même façon (demande `shapely`, environ 2 minutes) :

- `routes.json` : `way[highway~"^(motorway|trunk|primary|secondary|tertiary|unclassified|residential|living_street|.*_link)$"]`, `out body geom`
- `decor.json` : eau, parcs, jardins, pelouses, places piétonnes (ways et relations), `out body geom`
- `bati.json` : `way[building]`, `out tags geom`

- `boutiques.json` : `shop`, `amenity` (restaurant, café, pharmacie…), hôtels, `subway_entrance`, `station`, `bus_stop`, `out center tags`

## Licences

- Code du jeu : AGPL-3.0-or-later, comme le reste de `packaging/proappli/`.
- Les quatre fichiers `.json` : © contributeurs OpenStreetMap, [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/).
- `lib/three.module.min.js` : three.js r160, MIT (`lib/LICENSE-three`).
- Idée inspirée des jeux de taxi, dont Fog City Cab de lucasmasen. Aucun code, modèle ni donnée n'en est repris.
