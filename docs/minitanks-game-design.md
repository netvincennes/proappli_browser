# Mini Tanks — notes d'évolution (à faire plus tard)

> **Statut : notes de design, rien n'est implémenté.**
> Le jeu actuel est une arène 1–6 joueurs via relais PHP, premier à 5 éliminations.
> Ce document sert de réservoir d'idées validées, classées par mode et par progression.

---

## 1. Par mode de jeu

| Mode | Obstacles et terrain | Bonus | Ennemis | Armes et règles |
|---|---|---|---|---|
| Campagne | Blocs fixes et destructibles, mines, émetteurs de feu, clôtures rouges et bleues ; ★ portes à clé, interrupteurs, téléporteurs, ponts fragiles | Soin, bouclier, multi-tir, boosts valables pour le niveau | Chars à rebond, mortier, tir multiple, chercheur ; ★ sniper, bouclier frontal, mini-boss et boss | Canon, grenades, chercheurs, obusier ; ★ perforant, railgun |
| Survie | Arène fermée, murs destructibles ; ★ cratères persistants, zones de lave qui s'étendent | Soin, bouclier, bombe qui détruit tout, ★ caisse mystère | Vagues croissantes ; ★ kamikaze, médecin, essaims de drones | ★ Choix d'un bonus entre les vagues, score x2 |
| Contre-la-montre | Peu d'obstacles mobiles ; ★ rampes de saut, tapis roulants | Vitesse, minuteur, ★ aimant à bonus | Ennemis fixes ou lents | Chronomètre, ★ médailles bronze/argent/or, replay fantôme |
| Défense de base | Murs de la base ; pelle pour renforcer (Battle City) ; ★ tourelles déployables | Étoile, bouclier 10 s, gel des ennemis 5 s, vie en plus, grenade | Vagues venues de plusieurs entrées ; ★ éclaireurs qui appellent des renforts | ★ Réparation de la base, mines posables |
| Duel et coop (★) | ★ Arènes symétriques, miroirs, murs pivotants | ★ Bonus aléatoires au centre de la carte | Joueur contre joueur ; en coop, boss partagé | ★ Tir allié désactivé ou activé, classement |
| Puzzle (★) | ★ Blocs explosifs, miroirs, prismes, interrupteurs | Aucun ou limités | Ennemis immobiles | ★ Nombre de tirs limité, rebonds calculés |
| Roguelite (★) | ★ Salles générées, eau, boue, glace | ★ Passifs, caisses, boutique | ★ Mini-boss à chaque étage | ★ Mutations d'armes, garage, arbre de compétences |

Légende : ★ = suggestion, le reste existe dans Tank Hero ou ses cousins.

---

## 2. Par niveau — 120 niveaux, 3 mondes de 40

| Tranche | Thème | Obstacles | Bonus | Ennemis | Armes |
|---|---|---|---|---|---|
| 1 à 10 | Tutoriel, monde 1 métallique | Blocs fixes, premiers blocs destructibles | Soin simple | Char bleu lent (1 PV) | Canon seul |
| 11 à 25 | Monde 1 avancé | Murs à rebonds, mines | Bouclier, vitesse | Jaune rapide, ★ éclaireur | Grenades |
| 26 à 40 | Fin du monde 1 | Émetteurs de feu, ★ portes à clé | Multi-tir, ★ aimant | Tir multiple (3 PV) | Chercheurs ; ★ mini-boss |
| 41 à 60 | Monde 2, table en bois et liège | Blocs de liège, ★ eau peu profonde, ★ boue | ★ Munitions spéciales | Mortier (5 PV) | Obusier |
| 61 à 80 | Monde 2 avancé | ★ Ponts fragiles, ★ interrupteurs, téléporteurs | ★ Mode fantôme 3 s, ★ drone allié | Mortier à mines (5 PV), ★ sniper | ★ Obus perforant |
| 81 à 100 | Monde 3 en briques | Briques, clôtures rouges et bleues, ★ lave, ★ miroirs | ★ Gel du temps local, ★ lance-flammes | ★ Char bouclier, ★ furtif, ★ médecin | ★ Railgun, ★ EMP |
| 101 à 119 | Épreuves finales | ★ Brouillard, ★ vent, ★ plateformes mobiles | Bonus rares, ★ caisse mystère | ★ Convois, ★ artillerie qui marque le sol | Toutes les armes |
| 120 | Boss final | ★ Arène à phases, murs qui se brisent | ★ Soin entre les phases | ★ Boss à points faibles et phases | Arsenal complet |

---

## 3. Malus et finitions (hors niveau fixe)

- **Malus ★** : commandes inversées, rechargement lent, bonus piégé, aimant à obus.
  À introduire à partir du monde 2 en campagne, et de façon aléatoire en survie.
- **Finitions ★** : fissures progressives des murs, traces de chenilles, caméra qui tremble,
  météo dynamique. Elles servent à tous les modes.

---

## 4. Ce qui existe réellement dans Tank Hero et ses cousins

« Tank Hero » désigne plusieurs jeux. Le plus connu est celui de Clapfoot (2010) :
120 niveaux sur 3 mondes, 3 modes (Campagne, Survie, Contre-la-montre), 6 armes et
6 types de chars IA. Il existe aussi *Tank Hero: Laser Wars* et *Tank Hero: The Fight Begins*,
avec des systèmes différents. Les listes ci-dessus mélangent donc l'existant, des classiques
comme Battle City, et des suggestions. Aucune liste officielle exhaustive n'a été trouvée.

**Décors et obstacles**
- Blocs fixes indestructibles et blocs destructibles (apparaissent vers le milieu de chaque monde).
- Monde 1 métallique ; monde 2 table en bois avec blocs en liège ; monde 3 briques, même durabilité.
- Les murs servent d'abris et de surfaces de rebond ; les armes courbes tirent par-dessus.
- Mines terrestres (explosent au contact), émetteurs de feu à intervalles réguliers.
- *Laser Wars* : clôtures rouges qui blessent, clôtures bleues infranchissables.

**Armes du joueur (Clapfoot)**
- Canon standard, grenades, missiles à tête chercheuse, obusier (tire par-dessus les murs).
- Tir dispersé, tir à tête chercheuse.
- Limite de 3 projectiles simultanés pour grenades, chercheurs et obusier.

**Ennemis (sources divergentes)**
- NamuWiki : bleu (rebond lent, 1 PV), jaune (rebond rapide, 1 PV), rouge (mortier, 5 PV),
  cramoisi (mortier + mines, 5 PV), orange (tir multiple, 3 PV).
- LDPlayer : jaune (rapide), bleu (simple), rouge (lance-grenades), noir (chercheur), vert (normal).
- *Laser Wars* : gros chars à barre de vie énorme.

**Bonus**
- *Laser Wars* : boosts d'arme et boucliers, valables seulement pour le niveau en cours.
- *The Fight Begins* : x2 tir, barrage, PV+, critique, vitesse d'attaque, sentinelles.
- Meta-progression : munitions, armure, puces, robots assistants, améliorables.
- Battle City : étoile (puissance de tir), bouclier 10 s, minuteur (gel 5 s), vie en plus,
  grenade (détruit tous les ennemis), pelle (renforce la base).

---

## 5. Idées étendues

**Terrain et obstacles** — eau profonde (bloque les chars, les tirs passent), eau peu profonde
(ralentit), boue (ralentit + traces), glace (dérapage), sable mouvant / herbe haute (camouflage),
buissons destructibles cachant des bonus, ponts fragiles, murs à brèche (referme après 10 s),
blocs explosifs à réaction en chaîne, blocs à pression, portes à clé et clés colorées,
téléporteurs jumelés, tapis roulants, rampes de saut, trous et pointes, miroirs et prismes,
murs pivotants/mobiles, brouillard de guerre, tempête de sable, nuit avec lampe torche,
gravité inversée, vent qui dévie les projectiles, lave et acide, champs magnétiques,
tourelles neutres ou piratables, radars, projecteurs de détection.

**Bonus** — soin, bouclier, vitesse, multi-tir, tir perforant, rebond supplémentaire,
munitions limitées + caisses de ravitaillement, mode fantôme 3 s, gel du temps local,
bulles de ralentissement, aimant à bonus, drone allié, clone-leurre, hologramme,
mines posables, fumigènes, fusée éclairante, réparation progressive, blindage réactif,
tir chargé, laser continu, lance-flammes, foudre en chaîne, EMP, brouilleur radar,
camouflage temporaire, double dégâts, vampirisme, score x2, rotation de tourelle accélérée,
caisse mystère.

**Malus** — commandes inversées, rechargement lent, écran flou, tir désactivé quelques secondes,
aimant à obus ennemis, bonus piégé, brûlure ou poison.

**Ennemis supplémentaires** — sniper à laser de visée, kamikaze, char-mine, char médecin,
char bouclier frontal, char invisible/furtif/téléporteur, artillerie qui marque le sol,
convois, essaims de mini-drones, tourelles de bunker, hélicoptères, chars amphibies,
éclaireur qui appelle des renforts, mini-boss à phases, boss géant à points faibles,
boss-labyrinthe, boss-train, ennemis adaptatifs qui punissent le camping.

**Armes et munitions** — obus perforant, explosif de zone, incendiaire/napalm, fragmentation,
rebonds multiples, courbe, guidé souris, rafale, shotgun, railgun à charge, obus gel,
électrique paralysant, fumée, colle, mine à retardement, lance-roquettes longue portée,
tourelles déployables, arbre de compétences qui change le comportement d'une arme.

**Modes et mécaniques** — survie par vagues avec choix de bonus entre les vagues,
contre-la-montre, défense de base, escorte de convoi, duel local/online, coop à deux,
niveaux procéduraux, éditeur de niveaux partagé, puzzle (ordre de tir, rebonds),
défis quotidiens, classements, replays fantômes, objectifs secondaires (zéro dégât,
une seule balle, sans bonus), garage (peintures, chenilles, tourelles, passifs, classes),
météo dynamique.

**Ambiance et finitions** — destructibilité progressive, cratères persistants, traces de chenilles,
retours sonores par arme, caméra tremblante, narration légère (commandant, rivaux récurrents).

---

## 6. Faisabilité avec notre moteur actuel

| Bloc | Où ça tourne | Effort |
|---|---|---|
| Campagne, survie, contre-la-montre, puzzle | **100 % client**, aucun réseau | Contenu = données de niveau |
| Progression, déblocages, médailles | **local** (JSON dans le profil), export signé optionnel | Faible |
| Duel 1–6 joueurs (arène actuelle), classement | **relais PHP** existant | Déjà là |
| Fantômes / replays, défis quotidiens (seed + classement) | relais PHP (fichiers de runs signés) | Moyen |
| Coop avec ennemis IA synchronisés, survie multijoueur | **serveur autoritaire** (VPS + WebSocket) | Élevé |
| Éditeur de niveaux partagé, procédural massif, ennemis adaptatifs | hors de portée pour l'instant | Très élevé |

Conséquences de conception à retenir dès maintenant :

1. **Un niveau est une donnée, pas du code.** Format visé (JSON) :
   `{ id, world, grid: [...], theme, spawns: [{type, x, y, hp}], items: [{type, x, y}],
   objectives: {kill_all|reach|survive|time}, par_time, rewards }`.
   Un éditeur devient alors possible sans toucher au moteur.
2. **Séparer simulation et rendu** (déjà fait dans la page actuelle, à formaliser en modules)
   pour rejouer un niveau en test et générer un fantôme.
3. **Progression locale d'abord** : pas de compte, pas de cloud, un fichier de sauvegarde
   dans le profil PB. Le classement Nostr reste optionnel et séparé.
4. **Fantôme = trace compressée** : positions + angle à 10 Hz, ~30–60 Ko par run.
5. **Le multijoueur actuel reste l'arène** ; la campagne ne dépend jamais du réseau.

---

## 7. Premier lot jouable proposé (ordre de valeur)

1. **Campagne locale, 10 niveaux** : grille de tuiles, blocs destructibles, canon + grenade,
   3 ennemis IA (bleu lent, jaune rapide, tireur multiple), sauvegarde de progression.
2. **Survie par vagues** dans l'arène, avec choix d'un bonus entre deux vagues.
3. **Contre-la-montre + fantôme + classement signé** (réutilise le SDK).
4. **Duel enrichi** : armes ramassables (multi-tir, bouclier, vitesse) dans l'arène 6 joueurs.
5. **Monde 2 et 3**, boss de fin de monde, météo, malus.

Chaque lot est jouable seul et n'invalide pas les précédents.

---

## 8. Table de design prête à prototyper

| Nom | Type | Effet | Durée | Rareté | Coût |
|---|---|---|---|---|---|
| Soin | bonus | +30 PV, plafonné à 100 | instantané | commun | facile |
| Bouclier | bonus | annule les dégâts | 5 s | commun | facile |
| Vitesse | bonus | déplacement ×1,4 | 8 s | commun | facile |
| Multi-tir | bonus | 3 projectiles en éventail | 10 s | rare | moyen |
| Perforant | bonus | traverse 1 ennemi | 10 s | rare | moyen |
| Aimant | bonus | attire les bonus à 120 px | 15 s | commun | facile |
| Gel | bonus | ennemis immobiles | 4 s | rare | moyen |
| Caisse mystère | bonus | effet aléatoire parmi 6 | instantané | épique | facile |
| Mine | arme | posée au sol, explose au contact | 20 s | commun | moyen |
| Drone allié | bonus | suit le joueur, tir lent | 15 s | épique | moyen |
| Railgun | arme | tir chargé 1 s, traverse tout | — | épique | moyen |
| EMP | arme | désactive les ennemis | 3 s | rare | moyen |
| Sniper ennemi | ennemi | laser de visée 1 s puis tir rapide | — | — | moyen |
| Kamikaze | ennemi | fonce et explose | — | — | facile |
| Médecin | ennemi | soigne les alliés proches | — | — | moyen |
| Char bouclier | ennemi | bouclier frontal, vulnérable de dos | — | — | difficile |

---

## 9. Pack de niveaux

Voir `docs/minitanks-levels.md` : 158 niveaux reçus (120 campagne, 5 survie, 10 contre-la-montre,
8 défense, 5 duels, 10 puzzles), validateur `tools/validate_levels.py`, corrections et règles de tuiles.

## 10. Références

- Tank Hero (Clapfoot, 2010) — App Store : https://apps.apple.com/gb/app/tank-hero/id438314348
- Tank Hero: Laser Wars — https://www.pocketgamer.com/tank-hero-laser-wars/review/
- Tank Hero: The Fight Begins — https://apps.apple.com/us/app/tank-hero-the-fight-begins/id1481316255
- Guides : ldplayer.net, gamingonphone.com, namu.wiki, steemit (review Tank Hero)
- Battle City (bonus classiques) — https://github.com/ErfanMohammdpour/battle-city-tank-game
