# Mini Tanks — pack de niveaux : réception, contrôle, adaptations

> **Statut** : pack reçu (158 niveaux), outil de contrôle écrit, **aucun niveau n'est encore jouable**.
> Ce document dit ce qui est utilisable tel quel, ce qui est à corriger, et ce qu'il faut figer
> avant de coder le moteur.

## 1. Ce qui a été reçu

| Bloc | Nombre | Remarque |
|---|---|---|
| Campagne | 120 | 3 mondes de 40, 8 gabarits de décor |
| Survie | 5 | plan de 10 vagues identique d'une arène à l'autre |
| Contre-la-montre | 10 | 3 points de passage + arrivée, médailles or/argent/bronze |
| Défense de base | 8 | base `H`, 6 à 20 vagues |
| Duel | 5 | arènes symétriques, caisse centrale |
| Puzzle | 10 | tirs limités, rebonds, interrupteur |
| **Total** | **158** | grilles 21 × 13 |

C'est une **base de conception solide** : les layouts sont lisibles, la progression des ennemis
est cohérente, et le format « une grille de caractères » est exactement ce qu'il faut pour un
moteur de tuiles. Ce ne sont pas encore des niveaux jouables : il manque les règles de tuiles,
l'IA, et l'équilibrage.

## 2. Outil de contrôle

`tools/validate_levels.py` — aucune dépendance.

```bash
python3 tools/validate_levels.py data/games/levels/tank_levels.json
```

Il vérifie :
- structure du JSON, identifiants uniques, doublons de grille ;
- 21 × 13, bords fermés, caractères inconnus ;
- un seul `@` (et `&` en duel), ennemis présents, `E` en survie/défense, `H` en défense,
  `N` et `C` en contre-la-montre ;
- paires clé/porte et téléporteurs, porte sans clé ni interrupteur ;
- **accessibilité** : arrivée et points de passage atteignables, ennemis accessibles ou
  à portée de tir, mine collée au départ ;
- accès uniquement via un bloc destructible (signalé `INFO` : c'est une « brèche »).

Un échantillon de 10 niveaux est fourni (`data/games/levels/sample.json`) et passe sans
erreur ni avertissement. Le pack complet est sur le disque : `data/games/levels/tank_levels.json` (158 niveaux, extrait
de la conversation) et `tank_levels.fixed.json` (corrigé). Contrôle : **0 erreur**, 13
avertissements (doublons de grille).

## 3. Ce que la lecture du pack révèle déjà

| Constat | Gravité | Proposition |
|---|---|---|
| Doublons exacts : `C001` = `C009`, `C002` = `C010`, `P01` = `P03`, `P04` = `P06` | moyenne | varier les ennemis et un obstacle, ou supprimer |
| Mondes 1 « Rivière et ponts » (`C006`, `C014`, `C022`, `C030`) : **aucun `P`** alors que l'indice parle du pont fragile | moyenne | remplacer un `.` de la ligne d'eau par `P` |
| Forteresses à clé (`C007`, `C015`, `C023`, `C031`, `C039`…) : la porte `D` ouvre sur une salle **vide** | forte | mettre un bonus + un ennemi à l'intérieur, sinon retirer `K`/`D` |
| `C012` (et `C004`, `C020`, `C028`…) : la « brèche » `B` est **inutile**, un chemin existe par le couloir gauche | info | vérifié par tracé : 65 cases, sans casser de bloc. Garder `B` comme leurre ou le supprimer |
| `D05` : miroirs non symétriques (`\` à droite au lieu de `/`) | faible | corriger pour l'équité du duel |
| Survie : l'indice annonce un mini-boss aux vagues 5 et 10, les vagues ne contiennent que des chars | moyenne | vague 5 : `9` renforcé ; vague 10 : `b` |
| `T01`–`T10` : médailles de 67 s à 40 s, non calibrées sur une vitesse de char réelle | moyenne | mesurer après intégration, viser or = 1,15 × temps d'un run propre |
| `X` (blocs explosifs), `Z` (tourelles), `T`/`Y` (téléporteurs) : déclarés, **jamais placés** | faible | soit les placer (monde 3), soit les retirer de la légende |
| `R` (clôture rouge) et `U` (bleue) arrivent au monde 3, sauf `C039` (monde 1) | faible | cohérent ou à déplacer |
| `C120` : `x` (bonus piégé) collé au boss | faible | déplacer, sinon punition gratuite |

## 4. Adaptations proposées, par gabarit

- **Anneaux** : garder la boucle, ajouter un ennemi *à l'intérieur* de l'anneau pour que percer
  le `B` ait un intérêt (sinon le joueur contourne toujours).
- **Village** : les maisons sont des coques vides ; y cacher un bonus par maison (2–3 max),
  sinon les `B` des portes ne servent qu'à ralentir.
- **Forêt** : `G` doit vraiment cacher (invisibilité au-delà de 3 cases) ; sinon c'est un mur
  décoratif. Prévoir un ennemi furtif qui utilise le même couvert.
- **Couloirs piégés** : le serpentin est bon ; ajouter une **seconde sortie** pour éviter le
  aller-retour obligatoire, et placer le `F` en bout de ligne droite, pas au milieu.
- **Diamant** : les ouvertures décalées fonctionnent ; mettre le bonus au centre du diamant,
  protégé par deux `B`.
- **Rivière** : un seul `P` par traversée, et un gué visible (`M` boue) comme alternative lente.
- **Forteresse** : clé à l'extérieur, porte à l'intérieur, récompense derrière ; l'interrupteur
  `S` doit ouvrir les `U` **et** rester visible depuis l'extérieur.
- **Miroirs** : les miroirs ne servent que si les tirs ricochent ; prévoir 2 tirs « gratuits »
  pour apprendre, sinon le puzzle devient opaque.
- **Boss** : trois phases lisibles (blindage frontal → tourelle → charge), avec `B` destructibles
  comme seuls abris ; ajouter un soin entre deux phases.

## 5. Règles de tuiles à figer avant intégration

| Tuile | Char | Char | Tir | Effet |
|---|---|---|---|---|
| mur | `#` | bloqué | rebond | indestructible |
| bloc | `B` | bloqué | détruit (2 tirs) | métal/liège/brique = même durabilité |
| eau | `W` | bloqué | passe | — |
| boue | `M` | ralenti 60 % | passe | traces |
| glace | `I` | glisse | passe | inertie 0,3 s |
| herbe | `G` | passe | passe | invisible au-delà de 3 cases |
| lave | `L` | passe | passe | 15 PV/s |
| pont | `P` | passe | passe | devient `W` après un passage |
| mine | `O` | passe | explose | 25 dégâts, une fois |
| feu | `F` | passe | passe | flamme 1 s toutes les 2 s, 15 dégâts |
| clôture rouge | `R` | passe | passe | 10 PV/s |
| clôture bleue | `U` | bloqué | passe | — |
| porte | `D` | bloqué | détruit par tir | s'ouvre avec `K` ou `S` |
| clé | `K` | ramassable | — | ouvre un `D` |
| interrupteur | `S` | passe | activé par tir | ouvre `D` et `U` |
| téléporteurs | `T`/`Y` | passe | passe | échange les positions |
| explosif | `X` | bloqué | explose | chaîne 3×3, 40 dégâts |
| miroir | `/` `\` | bloqué | renvoie à 90° | — |
| tourelle | `Z` | bloqué | — | neutre, se retourne après 2 tirs |
| base | `H` | bloqué | — | 3 PV, perdu si détruite |

Ennemis (proposition de base, à équilibrer) :

| Char | Type | PV | Vitesse | Cadence | Note |
|---|---|---|---|---|---|
| `1` | bleu | 1 | 1,0 | 1,5 s | tir à rebond |
| `2` | jaune | 1 | 1,5 | 1,5 s | rebond rapide |
| `3` | orange | 3 | 1,0 | 1,2 s | tir triple |
| `4` | rouge | 5 | 0,8 | 2,0 s | mortier |
| `5` | cramoisi | 5 | 0,8 | 2,0 s | mortier + mines |
| `6` | chercheur | 2 | 1,0 | 2,5 s | missile guidé |
| `7` | sniper | 2 | 0,9 | 3,0 s | laser de visée 1 s |
| `8` | kamikaze | 1 | 2,0 | — | explose au contact |
| `9` | bouclier | 4 | 0,9 | 2,0 s | bouclier frontal |
| `m` | médecin | 2 | 1,0 | — | soigne 1 PV/2 s |
| `g` | furtif | 2 | 1,2 | 2,0 s | invisible hors 2 cases |
| `a` | artillerie | 3 | 0,6 | 3,0 s | marque le sol |
| `b` | boss | 30 | 0,7 | 1,5 s | 3 phases |

## 6. Campagne jouable (prototype)

`packaging/proappli/_play/minitanks/campaign.html` — généré par `tools/build_campaign.py` à partir
du **moteur du jeu local** (`data/games/play-minitanks.html`) et de `data/games/levels/world1.json`.

Repris du moteur d'origine : chenilles et impacts sur les tanks, fumée quand un char est abîmé,
fissures des briques, particules d'explosion, onde de choc, tremblement de caméra, traces de
chenilles, halos d'obus, sons WebAudio, viseur automatique, IA de recherche de chemin, HUD,
contrôles clavier/manette/tactiles, menu et écrans de fin.

Ajouté pour le pack :
- grille **21 × 13** (tuile 38 px, 798 × 494) ;
- tuiles `B` (destructible), `#` (acier), `W`, `G`, `M` (boue, −38 % de vitesse), `I` (glace),
  `L` (lave, dégâts continus), `P` (pont fragile → eau), `D` (porte) ;
- entités : mines `O`, émetteurs de feu `F`, clôtures `R`, clés `K`, interrupteurs `S` ;
- progression sauvegardée localement (`localStorage`, clé `minitanks.campaign`) ;
- **120 niveaux de campagne** (3 mondes), écran de fin de série.

Vérifié dans Private Browser : chargement, 12 niveaux, apparition des ennemis, déplacement,
tir et particules, mine (−24 PV), lave (−16 PV/s), clé qui ouvre la porte, pont qui cède.

## 7. Corrections automatiques du pack

`tools/fix_levels.py` : pour chaque niveau dont l'arrivée ou un point de passage est
inaccessible, cherche le chemin qui traverse le moins de murs (0-1 BFS) et ouvre ces murs.

| Niveau | Ouvertures | Raison |
|---|---|---|
| T06 | (2,5) et (2,3) | arrivée inaccessible |
| T07–T10 | (10,3) | arrivée inaccessible |

Résultat : **0 erreur** de validation sur les 158 niveaux. L'original n'est pas modifié.

## 8. Prochaine étape

1. **Multijoueur** : charger les mêmes cartes (duel D01–D05, puis campagne), blocs
   destructibles et bonus, sans ennemis IA au départ (voir la réponse sur les performances).
2. **Survie et défense** : vagues, base `H`.
3. **Contre-la-montre** : points `C`, arrivée `N`, médailles, fantôme.
4. **Modes restants** : puzzles (tirs limités), duels symétriques comme mode à part.
