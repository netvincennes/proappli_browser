# Documentation technique — page locale `pb:videos` (brouillon / plan)

Statut: **planification** (étapes 0–3 prioritaires). Pas encore implémenté.

## Objectif
- Page locale de navigateur pour rechercher/lire des vidéos multi-sources, sans pistage, avec historique/abonnements locaux.
- Cibles: Linux et Windows, UI GTK + WebView.

## Contraintes actuelles du codebase (Private Browser)
- Les pages locales actuelles utilisent le schéma `pb://...` (ex. `pb://home`, `pb://news`, `pb://forums`).
- Le routage est fait dans `ui_linux/app.py` (`BrowserTab.load()` + `decide-policy`) en chargeant du HTML local via `WebKit2.WebView.load_html(...)`.
- Le schéma custom `pb://` **n'est pas enregistré** côté WebKit (commentaire dans le code: éviter les critiques WebKitGTK "register more than once"). Les liens/actions internes sont interceptés.
- Une forme `pb:videos` (sans `//`) est parsée différemment par `urlsplit` (`path='videos'`, `netloc=''`) que `pb://videos` (`netloc='videos'`). Décision MVP: `pb://videos` est la forme canonique interne; `pb:videos` est accepté et normalisé vers `pb://videos`.
- Un pont JS->Python existe déjà pour Nostr (`pbNostr` script message handler) ; un pont IPC vidéo devra rester **accessible uniquement depuis l'origine/page locale `pb:`/`pb://`**.

## Étapes prioritaires (à faire d'abord)
### Étape 0 — Validation technique (1–2 sem.)
- Tester lecture HLS/DASH/MP4/WebM dans WebKitGTK (Linux) et WebView2 (Windows), codecs réels.
- Tester enregistrement/gestion du schéma `pb:`: chargement ressources, restriction d'origine IPC, historique navigation.
- Prototyper pont IPC bidirectionnel.
- Tester appel SepiaSearch + instance Invidious depuis le cœur.
- Livrable: note de compatibilité par plateforme.

### Étape 1 — Squelette et pont (1–2 sem.)
- Page `pb:videos` + routage interne + ressources servies par gestionnaire.
- Protocole IPC versionné (`video.search`, `video.detail`, `video.stream`).
- Client réseau unique: délais, en-têtes neutres, sans cookies ni référent.
- Livrable: page ouverte, requête factice, réponse affichée.

### Étape 2 — PeerTube (2 sem.)
- Provider PeerTube (recherche/détail/chaîne/flux), modèle unifié, tests conversion JSON.
- Grille résultats + ouverture lecteur.
- Livrable: recherche/lecture PeerTube.

### Étape 3 — Lecteur (2 sem.)
- Lecteur HTML5 sans scripts tiers, alimenté par `StreamSet`.
- Qualité, sous-titres, vitesse, plein écran, reprise.
- Repli embed instance en cas d'échec.
- Livrable: lecture fiable Linux/Windows.

## Étapes suivantes (plus tard)
- 4: recherche multi-sources (PeerTube/Invidious/Piped, exécution parallèle, déduplication, health check).
- 5: stockage SQLite + abonnements/fil local + import/export JSON/OPML.
- 6: Nostr lecture seule (NIP-71 kinds 21/22).
- 7: confidentialité/paramètres (session privée sans écriture, purge cache, instances activables, chiffrement optionnel DB).
- 8: finition/tests/packaging/accessibilité.

## Modèle de données (cible)
- `Provider`: `search/getVideo/getChannel/listChannelVideos/resolveStream/health`.
- `VideoSummary` / `VideoDetail` / `StreamSet` / `Subscription`.
- Clé de déduplication: `provider:instance:id`.

## Sources v1 (prévu)
- PeerTube (API instance / SepiaSearch).
- Invidious + Piped (métadonnées/flux YouTube, sans clé) avec pool d'instances + bascule.
- Nostr lecture seule (NIP-71 kinds 21/22).
- Lien externe seulement: Odysee/Rumble/CrowdBunker (pas d'intégration API vérifiée).

## Note TikTok / Instagram (état)
- Pas de recherche/lecture intégrée pour l'instant.
- Raisons: pas d'API publique stable adaptée à une recherche côté navigateur local sans compte/scraping fragile; protections anti-bot, endpoints changeants, contraintes légales/ToS.
- Pistes futures (à valider): ouverture de liens/embeds officiels fournis par l'utilisateur, ou connecteurs dédiés séparés avec avertissement de fiabilité/confidentialité. Pas de scraping contournant les protections.

## IPC (cible)
- `video.search/detail/stream`, `sub.*`, `feed.get`, `provider.*`, `history.*`.
- Protocole versionné.
- **Sécurité**: pont accessible uniquement depuis origine locale `pb:`; bloquer appels depuis sites distants / iframes externes.

## Confidentialité (cible)
- Aucun cookie tiers, aucun référent, User-Agent générique, aucun compte requis.
- URLs de flux non mises en cache longtemps (expiration).
- Session privée: aucune écriture disque.

## Risques / points à valider
- Compatibilité réelle HLS/DASH/WebM/MP4 dans WebKitGTK/WebView2 (codecs système).
- Forme d'URL canonique `pb:videos` vs `pb://videos` + résolution chemins relatifs (préférer chemins absolus internes).
- Enregistrement schéma custom WebKitGTK sans régression (actuellement évité).
- YouTube via Invidious/Piped fragile (instances bloquées/changements API).
- Licence AGPL Invidious à valider si code embarqué (appel API moins contraignant).
