# Quiz multijoueur Nostr — plan (à valider avant de coder)

> **Statut : conception seulement, rien n'est implémenté.**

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

## 4. Format des questions et des packs

```json
{
  "pack": "culture-generale-fr-v1",
  "lang": "fr",
  "title": "Culture générale — débutant",
  "license": "CC-BY-SA",
  "author": "npub1…",
  "questions": [
    {
      "id": "q001",
      "cat": "histoire",
      "diff": 1,
      "q": "Quelle année marque la chute du mur de Berlin ?",
      "choices": ["1968", "1989", "1991", "2001"],
      "answer": 1,
      "explain": "Le mur est tombé le 9 novembre 1989.",
      "image": ""
    }
  ]
}
```

- 2 à 4 propositions, `answer` = index de la bonne réponse.
- `image` facultative (URL https), jamais obligatoire (utilisable hors ligne).
- Un pack = 100 à 1000 questions ; plusieurs packs par thème et par langue.
- `tools/validate_quiz.py` pour vérifier : ids uniques, index valide, pas de doublons de texte, difficulté 1–3.

## 5. Sécurité et anti-triche (points clés)

| Risque | Mesure |
|---|---|
| Un client lit la bonne réponse dans le réseau | L'hôte ne l'envoie qu'au reveal ; les manches contiennent juste le texte et les choix |
| L'hôte change les questions en cours de route | Pack + seed tirés à la création de la room, **empreinte SHA-256 affichée et envoyée à tous** ; le seed fixe l'ordre et le tirage |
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
- Import d'un **fichier JSON local** plus tard ; plus tard packs **Nostr signés** (NIP-23/30078) avec vérification Schnorr du pack avant chargement.
- Pas de téléchargement automatique, pas de cloud imposé.
- Correction/signalement local d'une question (erreur, ambiguïté) ; pas d'édition en ligne au départ.

## 10. Étapes de réalisation

| Étape | Contenu | Estimation |
|---|---|---|
| **0. Validation** | Ce plan, choix des règles (barème, hôte, contenu) | décision |
| **1. Données** | Format JSON, 60 questions FR/EN, `validate_quiz.py` | ~1 jour |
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

