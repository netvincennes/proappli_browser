# Mahjong Sakura — Private Browser / proappli

Jeu de mahjong **100 % web statique** : HTML, CSS et JavaScript vanilla (modules ES natifs), **sans Node.js, sans bundler, sans dépendance externe**. Jouable à la souris, au clavier et au tactile (ordinateur et smartphone). Destiné à `https://proappli.com/_play/mahjong/` et à la liste des jeux de Private Browser (`pb://play`).

## État actuel (v0.3.0)

### ✅ Mahjong solitaire
- 144 tuiles (42 types, fleurs et saisons), **6 plateaux** de 96 à 144 tuiles (Croix de Jade, Papillon, Diamant, Forteresse, Pyramide, Tortue).
- **Donnes garanties solubles** (retrait de positions libres, ordre conservé comme solution) ; le mélange reconstruit aussi une distribution soluble avec le même multiset.
- Aides : indice (H), annuler (U), mélanger (S, 3 fois), détection de blocage.
- Score, combos, chrono, étoiles, médailles, déblocage progressif, records locaux, **défi du jour** déterministe.
- **Tutoriel interactif en 5 étapes** avec Sakura.

### ✅ Solo Riichi (mahjong japonais)
- **Moteur complet** (`js/core/riichi-engine.js`, `js/core/riichi-rules.js`) : 136 tuiles, mur vivant + mur mort (14 tuiles), donneur, manche Est (4 mains + répétitions), pioche/défausse, **chi, pon, kan** (daiminkan, ankan, kakan), **riichi**, **ippatsu**, **ron/tsumo**, **dora / ura dora / kan dora**, **furiten** permanent et temporaire, draw exhaustif avec paiements tenpai/noten, honba, bâtons riichi, scores et classement final.
- **Yaku et comptage** : riichi, ippatsu, menzen tsumo, rinshan kaihou, pinfu, tanyao, yakuhai, iipeikou, ryanpeikou, sanshoku doujun, ittsuu, chanta, junchan, honroutou, toitoi, sanankou, sankantsu, shousangen, honitsu, chinitsu, chiitoitsu, sanshoku doukou, dora/ura dora ; yakuman : kokushi, suuankou, daisangen, daisuushii, shousuushii, tsuuiisou, chinroutou, ryuuiisou.
- **Fu et paiements** : fu détaillés, limites (mangan → yakuman), paiements ron/tsumo donneur/non-donneur, honba, bâtons riichi.
- **3 IA** (`js/core/riichi-ai.js`) : facile, moyenne (shanten, ukeire, appels utiles, riichi), difficile (défense contre riichi/melds ouverts, comptage des tuiles visibles). Aucune IA ne voit le mur ni les mains adverses.
- **Campagne** : 3 niveaux (Jardin de Sakura — Facile, Pont de Kyoto — Moyen, Tour de l'Empereur — Difficile), étoiles selon le classement final (1er = 3, 2e = 2, 3e = 1), déblocage progressif, records, médailles Riichi.
- **Tutoriel Riichi interactif** (`js/riichi-tutorial.js`) : 5 leçons vérifiées par le moteur de règles — attentes (cliquer toutes les tuiles gagnantes), yaku (Pinfu / Menzen tsumo), déclaration de riichi, Pon/Chi/Kan, comptage des points (2 han 20 fu tsumo = 400/700, total 1500). Médaille « Élève appliqué » à la clé.

### ✅ Multijoueur NOSTR (4 joueurs)
- **Salon** (`js/multi-lobby.js`, `relay.php`) : créer un salon (code à 6 caractères), rejoindre par code ou depuis la liste des salons ouverts, roster 4 sièges, lancement par l'hôte quand les 4 joueurs sont présents.
- **Authentification NOSTR** : l'hôte envoie un défi signé (`PBGames.signChallenge`), vérifie la signature Schnorr (`PBGames.verifyChallenge`) et affiche le npub court ou « invité ».
- **Partie en ligne** (`js/riichi-online.js`) : l'hôte (siège 0) exécute le moteur Riichi faisant autorité ; chaque joueur reçoit une **vue tournée** (son siège en bas) avec sa main et ses options uniquement ; les autres voient des dos de tuiles. Actions (défausse, Tsumo, Ron, Pon, Chi, Kan, Passer, Riichi) envoyées à l'hôte par le relais PHP en polling (`PBGames.Net`, `relay.php`, 160 ms). Même table, mêmes modales de résultat/classement que le solo.
- **Classement multijoueur** : chaque joueur publie son score final signé (`mahjong-multi`).

### ✅ PB Games SDK / NOSTR
- SDK chargé via `../sdk/pbgames.js?v=1.9.0` (`window.PBGames`, v1.9.0).
- **Classement intégré** (bouton 🏆 de la barre du haut) : onglets Solitaire (`mahjong-solitaire`), Riichi solo (`mahjong-riichi`), Multijoueur (`mahjong-multi`) via `PBGames.Scores.top()` ; identité, avatars et npub affichés.
- **Publication automatique des scores signés** : fin de partie solitaire (`mahjong-solitaire`), fin de campagne Riichi (`mahjong-riichi`), fin de partie multijoueur (`mahjong-multi`). Sans signataire NOSTR, le jeu reste jouable en invité (pas de publication).
- Endpoint de scores : `https://proappli.com/_play/sdk/scores.php` (défini par le SDK). Relais de jeu : `mahjong/relay.php` (copie adaptée du relais Mini Tanks, `MAX_PLAYERS = 4`, fichiers dans `mahjong/rooms/`).

### ✅ Commun
- **Graphismes** : tuiles vectorielles Canvas 2D (points, bambous, caractères, vents, dragons, fleurs, saisons), épaisseur 3D, ombres, reflets, surbrillances, particules, fantômes, confettis, fond animé.
- **3 thèmes** : Jade, Nuit, Sakura (CSS + Canvas).
- **Sons et musiques 100 % procéduraux** (Web Audio) : ambiances pentatoniques (accueil, plateaux, solitaire, tutoriel, Riichi), SFX synthétisés, volumes, mute.
- **Réglages** : thème, musique/volume, effets/volume, réduire les animations, assistant/conseils, réinitialisation progression.
- **Sauvegarde locale** (`localStorage`, clé `mahjong.save.v1`, rétrocompatible avec les anciennes sauvegardes).
- **Mobile** : responsive portrait/paysage, scoreboard 2×2 sur petit écran, canvas HiDPI.
- **Entrées dans ProAppli** : carte ajoutée à `_play/index.html` (catégorie « réflexion cartes plusieurs », image `images/mahjong.webp`) et entrée « Mahjong Sakura » ajoutée à la page `pb://play` (`ui_linux/app.py`, reprise par l'interface Qt).

## Lancer en local

```bash
cd /home/moi/private-browser/packaging/proappli/_play
python3 -m http.server 8765
# http://127.0.0.1:8765/mahjong/  (solo, solitaire, classement avec le vrai scores.php distant)
# tests : http://127.0.0.1:8765/mahjong/tests.html
```

Pour tester le **multijoueur** en local, il faut exécuter PHP (le relais `relay.php` et le SDK `scores.php`) :

```bash
cd /home/moi/private-browser/packaging/proappli/_play
PHP_CLI_SERVER_WORKERS=4 php -S 127.0.0.1:8766 -t .
# http://127.0.0.1:8766/mahjong/  (le relais PHP répond, scores distants via le SDK)
```

## Déploiement

Copier le dossier `mahjong/` dans `_play/` sur `proappli.com` (fichiers statiques + `relay.php` + `rooms/` accessible en écriture). Tous les chemins sont relatifs ; `../sdk/pbgames.js` pointe vers `proappli.com/_play/sdk/pbgames.js`. Le SDK résout les scores vers `proappli.com/_play/sdk/scores.php`. Vérifier après déploiement : `https://proappli.com/_play/mahjong/`, création d'un salon, publication d'un score signé depuis Private Browser, carte sur `https://proappli.com/_play/` et `pb://play`.

## Tests

- **Tests moteur + IA + rendu + progression** : `tests.html` (Chromium headless ou navigateur).
  - Dernier résultat : **62 013 assertions, 0 échec**.
  - Couvre : RNG, tuiles, plateaux, solubilité (6 plateaux × 30 graines), moteur solitaire, progression (solitaire + Riichi + tutoriels + médailles), rendu des 42 tuiles × 3 thèmes, `BoardRenderer`, règles Riichi (attentes, décomposition, yaku, fu, limites, yakuman, paiements, furiten), moteur Riichi (tsumo, ron, pon, chi, riichi, kan, draw exhaustif, donneur), IA (shanten, ukeire), **parties complètes automatiques** pour les 3 difficultés.
- **Tests d'interface** (Chromium + ChromeDriver) :
  - Solitaire complet, tutoriel, thèmes, défi du jour, pause, clavier, mobile 390 px.
  - Riichi : menu/campagne, partie complète automatique, victoire tsumo et ron humaines, invite d'appel Ron/Passer, déclaration riichi, mobile, thème Nuit.
  - **Tutoriel Riichi** : les 5 leçons validées, sauvegarde de `riichiTutorialDone`, médaille.
  - **Classement** : onglets, identité NOSTR, lignes, surbrillance du joueur, publication mockée des 3 tableaux (`mahjong-solitaire`, `mahjong-riichi`, `mahjong-multi`).
  - **Multijoueur réel** : 4 navigateurs Chromium distincts, salon créé/rejoint via `relay.php` sous PHP, parties Riichi complètes jouées automatiquement (4 mains, draws, classement final), scores cohérents, **0 erreur console**.

## Commandes

### Solitaire
| Action | Souris / tactile | Clavier |
|---|---|---|
| Sélectionner / jouer | clic / tap | flèches + Entrée/Espace |
| Indice | 💡 | H |
| Annuler | ↩️ | U |
| Mélanger | 🔀 | S |
| Pause | ⏸ | Échap ou P |

### Riichi (solo et multijoueur)
- Clic / tap sur une tuile de la main pour la défausser ; boutons contextuels **Tsumo**, **Ron**, **Pon**, **Chi**, **Kan**, **Riichi**, **Passer**.
- Raccourcis quand une action est proposée : **T** = Tsumo, **R** = Riichi/Ron, **P** = Pon, **C** = Chi, **K** = Kan, **Espace** = Passer.
- En riichi : seule la tuile piochée peut être défaussée (tsumogiri).

## Structure

```
mahjong/
  index.html
  favicon.svg
  relay.php                  relais PHP du SDK (4 joueurs, 160 ms polling)
  css/style.css
  js/
    main.js                  navigation, réglages, niveaux, classement, modales, boucle de rendu
    game-solitaire.js        contrôleur solitaire
    tutorial.js              tutoriel solitaire
    riichi-game.js           contrôleur Solo Riichi (boucle async, IA, appels, modales)
    riichi-tutorial.js       tutoriel Riichi (5 leçons)
    multi-lobby.js           salon multijoueur (PBGames.Net, auth NOSTR, lancement)
    riichi-online.js         partie Riichi en ligne (hôte autoritaire + vues tournées)
    core/
      rng.js                RNG déterministe (mulberry32)
      tiles.js              42 types, appariement, paires
      layouts.js            6 plateaux + plateau du tutoriel
      solitaire.js          moteur solitaire
      progress.js           sauvegarde, étoiles, médailles, déblocages (solitaire + Riichi)
      riichi-rules.js       agari, attentes, décomposition, yaku, fu, limites, paiements
      riichi-engine.js      moteur de partie Riichi (mur, tours, appels, riichi, scores)
      riichi-ai.js          IA 3 niveaux (shanten, ukeire, défense)
    audio/audio.js          musique et SFX procéduraux (Web Audio)
    render/
      render.js             fond animé, tuiles vectorielles, plateau solitaire, aperçus
      riichi-render.js      table de Riichi 4 joueurs (Canvas 2D)
  tests.html
  tests/tests.js
  README.md
```

## Notes et limites

- Multijoueur : l'hôte détient l'état complet et fait autorité ; les messages d'état sont ciblés par un champ `to` (chaque client n'applique que le sien), mais le relais PHP reste un canal diffusé non chiffré : un joueur techniquement curieux pourrait lire les messages destinés aux autres. C'est adapté à des parties amicales ; pour un jeu classé, il faudrait chiffrer ou déléguer à un serveur.
- Le relais PHP nettoie un joueur après 30 s sans nouvelles et supprime une room vide après 6 h. Une déconnexion en cours de partie ramène les joueurs au salon.
- Les scores ne sont publiés que si un signataire NOSTR est disponible (Private Browser ou extension NIP-07) ; sinon le jeu reste entièrement jouable en invité.
- Les zaps restent des pourboires optionnels (pas de pot, pas de commission).

## Feuille de route

| Phase | Contenu | État |
|---|---|---|
| P0 | Cadrage, direction artistique, maquettes | ✅ |
| P1 | Socle statique, Canvas, audio, sauvegarde | ✅ |
| P2 | Mahjong solitaire complet | ✅ |
| P3 | Moteur Riichi + 3 IA + campagne/progression | ✅ |
| P4 | Tutoriels solitaire + Riichi | ✅ |
| P5 | Polish graphismes, animations, sons, mobile, clavier | ✅ |
| P6 | PB Games SDK / NOSTR : scores signés, classement, salons 4 joueurs, partie en ligne | ✅ |
| P7 | Tests (62 013 assertions + UI + 4 navigateurs en ligne), README, cartes ProAppli/pb://play | ✅ ; reste la copie effective sur `proappli.com/_play/mahjong/` et la vérification en ligne |
