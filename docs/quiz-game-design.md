# Quiz multijoueur Nostr — plan (à valider avant de coder)

> **Statut : première version en ligne** (`https://proappli.com/_play/quiz/`) — packs `.table.md` bilingues, solo et multijoueur avec chrono, scores signés (général + par pack). Décisions validées : chrono simultané, bonus de rapidité, packs bilingues, marques globales et par pack, hébergement `_play/quiz/`.

## 1. Objectif & principes

- Quiz **2 à 6 joueurs** sur le modèle « tout le monde répond en même temps » (type Kahoot), plus un **mode solo**.
- **Aucun compte** : identité Nostr (npub, pseudo, avatar) pour le classement, mode invité accepté.
- **Local-first** : banque de questions = fichiers JSON fournis avec l'app, chargés à la demande ; aucun serveur de jeu.
- Multijoueur transporté par le **relais PHP existant** (`relay.php`, polling ~110 ms, rooms 6 joueurs), déjà utilisé par Mini Tanks.
- **FR/EN** dès le départ, interface très simple (gros boutons, chrono lisible, feedback immédiat).
- Scores signés par le joueur et vérifiés dans le navigateur (déjà en place dans le SDK).

## 2. Modes

| Mode | Description |
|---|---|
| Solo | Entraînement, N questions, score publié |
| Partie à plusieurs (room) | 2–6 joueurs, 10–15 questions, chrono 10–20 s chacune |
| Duel 1v1 (plus tard) | Même moteur, room à 2, manche plus courte |
| Défi asynchrone (plus tard) | Même pack, même seed, comparaison des scores sans temps réel |

## 3. Déroulement d'une manche (hôte = arbitre)

```
lobby ── start ──► question (sans la bonne réponse, envoyée à tous)
                        │
              chaque joueur envoie son choix (index + position) avant le chrono
                        │
                        ▼
                    reveal (bonne réponse + explication + points)
                        │
                        ▼
                 question suivante … puis podium final
```

- L'hôte ne transmet **jamais** la bonne réponse avant le reveal.
- Les joueurs n'envoient qu'un **index de réponse** (+ temps de réponse) ; l'hôte calcule les points.
- Le classement de la manche est affiché en direct ; à la fin, chaque joueur **signe son propre score** (kind 30078, jeu `quiz`).

### Barème (à valider)
- Bonne réponse : 100 × difficulté (facile 1, moyen 2, difficile 3)
- Bonus de rapidité : jusqu'à +50 proportionnel au temps restant
- Série de bonnes réponses : +10 par série (à partir de 2)
- Mauvaise réponse : 0 (pas de malus)

## 4. Format des questions et des packs — **`.table.md` (comme Writer / Tabler / Presenter)**

Pas de nouveau format : on réutilise exactement le format **`.table.md` de quiz** de l'écosystème
ProAppli (celui que Tabler édite et que Writer/Presenter intègrent par transclusion
`![[fichier.table.md]]`). Un seul fichier sert donc à la fois de banque de questions pour le jeu
et de ressource pédagogique dans ProAppli Office.

```markdown
---
type: quiz
title: Quiz — Culture générale (débutant)
lang: fr
categorie: culture-generale
difficulte: 1
auteur: npub1…
licence: CC-BY-SA
---
| id | type | question | options | correcte | explication |
|---|---|---|---|---|---|
| 1 | qcm_simple | Quelle année marque la chute du mur de Berlin ? | 1968,1989,1991,2001 | 1989 | Le mur est tombé le 9 novembre 1989. |
| 2 | qcm_simple | Combien de joueurs dans une équipe de football ? | 9,10,11,12 | 11 | Onze joueurs, dont le gardien. |
```

### Règles de lecture (communes à PB et au jeu)
- **Frontmatter** entre `---` : `type: quiz` obligatoire ; `title` ; optionnels `lang` (`fr`/`en`),
  `categorie`, `difficulte` (1 à 3), `auteur`, `licence`.
- **Tableau Markdown** : première ligne = en-têtes, deuxième = séparateur `|---|`, puis une ligne
  par question. Colonnes reconnues **par leur nom d'en-tête** (l'ordre est libre) :
  `id`, `type`, `question`, `options`, `correcte`, `explication`
  + optionnelles : `categorie`, `difficulte`, `image` (URL https), `langue`.
- `options` : séparées par des **virgules** (comme aujourd'hui dans Tabler). Pour une virgule
  dans une option, l'écrire `\,` (échappement) — le parseur le gère sans casser les quiz existants.
- `correcte` : **texte exact** de la bonne option (comme dans `writer_view.php` /
  `presenter_view.php`).
- `type` : `qcm_simple` aujourd'hui. Types réservés plus tard : `vrai_faux`, `qcm_multiple`,
  `texte` — un type inconnu est ignoré avec un avertissement (pas d'erreur bloquante).
- `explication` : affichée au reveal ; le Markdown en ligne simple (gras, code, liens http) est
  rendu, le reste est échappé.
- Un fichier = un **pack** ; l'identifiant du pack = le nom du fichier sans `.table.md`.
- **Empreinte** du pack = SHA-256 du contenu du fichier (affichée dans la room et envoyée aux
  joueurs pour figer les questions, voir §5).

### Compatibilité
- Les quiz existants générés par `writer_generate_formation.php` / Tabler se chargent tels quels.
- Les colonnes optionnelles (`categorie`, `difficulte`, `image`, `langue`) sont ignorées par
  Writer/Tabler/Presenter et utilisées par le jeu (filtres, barème, image de question).
- Le jeu pourra aussi lire un `.doc.md` contenant des blocs de quiz, plus tard, sans changer le
  format de référence.

## 5. Sécurité et anti-triche (points clés)

| Risque | Mesure |
|---|---|
| Un client lit la bonne réponse dans le réseau | L'hôte ne l'envoie qu'au reveal ; les manches contiennent juste le texte et les choix |
| L'hôte change les questions en cours de route | Pack `.table.md` + seed tirés à la création de la room, **empreinte SHA-256 du fichier affichée et envoyée à tous** ; le seed fixe l'ordre et le tirage |
| Un joueur envoie plusieurs réponses | Une seule réponse retenue par joueur et par manche (première valide, avec numéro de séquence) |
| L'hôte est aussi joueur et connaît les réponses | En partie **amicale**, accepté. En partie **classée**, options à trancher (voir §11) : hôte non joueur, ou arbitrage par le service PHP, ou joueur-hôte avec mention |
| Scores faux | Chaque joueur signe son score avec sa clé ; l'hôte ne peut pas signer à sa place ; le mur vérifie la signature Schnorr |
| Spam / paquets trop gros | Limites : 6 joueurs, messages < 2 Ko, 1 réponse par manche, chrono serveur-borné côté hôte |

Le vrai plafond du relais PHP : ~200–400 ms de latence et 6 joueurs. C'est adapté à un quiz **par manches** (pas de réflexe au centième de seconde), surtout avec une fenêtre de réponse de 10–20 s.

## 6. Multijoueur : messages prévus (au-dessus de `relay.php`)

- `state` (hôte → tous) : `{phase: lobby|question|reveal|end, index, total, scores}`
- `question` (hôte → tous) : `{index, id, q, choices, cat, diff, ends_at}` — **sans** `answer`
- `answer` (joueur → hôte) : `{index, choice, t_ms, seq}` — une fois par manche
- `reveal` (hôte → tous) : `{index, answer, explain, gains:{pid:points}, scores}`
- `end` (hôte → tous) : `{podium, par_joueur}`

L'hôte tourne à 2 Hz pour le chrono et envoie l'état aux transitions ; le polling 110 ms suffit largement.

## 7. Interface (UX simple)

- **Grands boutons colorés** A / B / C / D (couleurs distinctes), tactiles sur mobile.
- **Chrono circulaire** en haut, barre de progression des questions (3/10).
- Après chaque réponse : **vert/rouge immédiat** sur le bouton choisi, la bonne réponse s'affiche, explication courte, points gagnés.
- **Classement latéral** : avatar, pseudo, score, npub court (jamais sur les boutons).
- Fin : podium, récapitulatif question par question, bouton **Rejouer** (hôte).
- Pas de compte requis, pas de pub, mode invité possible.

## 8. Identité, avatars et classement (SDK existant)

- `PBGames.who()` / `PBGames.profile()` / `PBGames.avatarHtml()` (photo + sceau npub ou identicon).
- Rooms : `PBGames.Net({api:'relay.php'})` — créer/rejoindre par code à 6 caractères, sans mot de passe, liste des rooms.
- Scores : `PBGames.Scores.submit('quiz', score, {pack, correct, total, mode, joueurs})` ; mur `top('quiz')`.
- Deux murs prévus : **général** et **par pack** (via le champ `pack` de l'événement signé).
- Vérification d'identité : challenge/réponse `PBGames.verifyChallenge` (déjà utilisé par Mini Tanks).

## 9. Contenu et modération

- Packs **embarqués** dans l'app (libres de droits) : au départ 2 packs FR + 1 pack EN (ex. 60 questions chacun) écrits à la main.
- Import d'un **fichier `.table.md` local** plus tard ; plus tard packs **Nostr signés** (NIP-23/30078) avec vérification Schnorr du pack avant chargement. Les packs fournis sont des `.table.md` édités avec Tabler.
- Pas de téléchargement automatique, pas de cloud imposé.
- Correction/signalement local d'une question (erreur, ambiguïté) ; pas d'édition en ligne au départ.

## 10. Étapes de réalisation

| Étape | Contenu | Estimation |
|---|---|---|
| **0. Validation** | Ce plan, choix des règles (barème, hôte, contenu, format `.table.md` retenu) | décision |
| **1. Données** | Packs `.table.md` (format ProAppli), 60 questions FR/EN, `tools/validate_quiz.py` (mêmes contrôles que le validateur de niveaux) | ~1 jour |
| **2. Solo** | Page `pb://play/quiz` (ou `_play/quiz/`) : manches, chrono, feedback, score, SDK identité + mur | ~2 jours |
| **3. Multijoueur** | Rooms, lobby, host, manches synchronisées, reveal, podium, scores | ~3–4 jours |
| **4. Finitions** | Packs supplémentaires, image dans les questions, mode défi, i18n, tests réels 2–6 joueurs | ~2–3 jours |
| **5. Plus tard** | Application dédiée quiz, arbitrage serveur pour le classé | séparé |

## 11. Décisions à prendre avant de coder

1. **Rythme** : toutes les questions en même temps (chrono, type Kahoot) — recommandé — ou tour par tour ?
2. **Hôte** : l'hôte joue aussi (simple, amical) ou l'hôte est arbitre et ne joue pas (plus juste pour un classement) ?
3. **Classement** : un seul mur `quiz` ou un mur par pack en plus du général ?
4. **Contenu de départ** : combien de questions, thèmes (culture générale, histoire, sciences, géographie, cinéma…), nombre de propositions (3 ou 4) ?
5. **Langue des packs** : FR + EN séparés, ou questions bilingues dans un même pack ?
6. **Où l'héberger** : `https://proappli.com/_play/quiz/` comme Mini Tanks, et une carte dans `pb://play` ?
7. **Score** : point par bonne réponse + bonus rapidité, ou plus simple (juste nombre de bonnes réponses) ?

## 12. Encourager la création du compte Nostr et l'adoption de Private Browser

Objectif produit : chaque partie doit **montrer clairement ce qu'apporte un profil Nostr** et
**proposer de le créer en un clic**, sans jamais bloquer le jeu ni forcer.

### Ce qu'on dit clairement (FR / EN)
> **Créez votre profil Nostr — gratuit, sans e-mail ni mot de passe, stocké sur votre appareil.**
> - Votre pseudo, votre avatar et vos scores signés apparaissent au **classement public**.
> - La **même identité** sert dans tous les jeux ProAppli (Mini Tanks, échecs, bridge, briques, quiz).
> - Aucune publicité, aucune télémétrie, rien n'est envoyé sans votre action.
> - Vous jouez déjà en invité : le profil ajoute le classement, les défis entre amis et les messages privés.

### Où on le montre (points de contact)
| Moment | Message / action |
|---|---|
| Panneau de jeu (coin) quand on est invité | Encart « Créer mon profil Nostr » avec les 3 avantages + bouton **Créer mon profil en 1 clic** |
| Fin de partie solo | Carte récap : « Score non publié — créez votre profil pour apparaître au classement » + bouton |
| Mur des scores (vide ou non) | Ligne « Vous n'apparaissez pas encore au classement » + bouton |
| Salle d'attente multijoueur | « Invité — votre pseudo sera générique ; créez un profil pour votre avatar et votre npub » |
| Écran de podium | Rappel doux une fois : « Rejouez avec un profil pour signer vos scores » |
| Première visite dans Private Browser | Assistant `pb://welcome` déjà en place (Nostr → Lightning Blink → e-mail) |

### Deux contextes, deux parcours
- **Dans Private Browser** (le cas cible) : le bouton ouvre `pb://welcome`, l'assistant crée le
  profil (nom, avatar généré, npub/sceau), puis propose Lightning et l'e-mail. Retour immédiat au jeu.
- **Dans un navigateur externe** (sans Private Browser) : le bouton mène à la page de
  téléchargement `https://proappli.com/appli/webpages/desktop.php`, avec une phrase qui explique
  que le profil se crée dans Private Browser, localement, et rappelle les avantages de PB
  (sans pub, sans télémétrie, local-first, jeux et outils ProAppli réunis).

### Règles d'éthique (pas de piège)
- Le mode invité reste **toujours** jouable et complet.
- Pas de compte obligatoire, pas de blocage, pas de publicité, pas de fausse urgence.
- Les avantages sont factuels : classement, avatar, identité commune, absence de pub/télémétrie.
- Aucune mesure de conversion côté serveur (pas de télémétrie) ; on peut seulement compter
  localement les parties avec/sans profil pour le débogage.

### Mise en œuvre technique
- Le SDK (`PBGames.ui`) affiche déjà avatar + pseudo + npub court. On y ajoute un encart
  **invité** avec les avantages et le bouton contextuel (pb://welcome dans PB, page de
  téléchargement ailleurs).
- Le quiz réutilise ce même panneau, plus les encarts de fin de partie et de podium.

