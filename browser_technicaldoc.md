# Documentation technique — Private Browser (MVP Linux)

## 1. Objet

Private Browser est un navigateur web orienté vie privée. Le projet vise un cœur applicatif réutilisable et des interfaces natives par plateforme, en s’appuyant sur la webview native du système (pas de fork Chromium embarqué).

Cette version est un **MVP Linux** (prototype fonctionnel) destiné à valider l’architecture locale-first et les briques de confidentialité.

- Projet : **Private Browser** (nom produit) / repo GitHub : `proappli_browser`
- Écosystème : Espace Informatique de Vincennes / proappli.com (projet open source)
- Statut : MVP Linux (Python + GTK3 + WebKit2GTK 4.1)
- Version actuelle du paquet : **0.1.2**

## 2. Objectifs produit

- **Vie privée par défaut** : pas de télémétrie, pas de compte, pas de collecte distante.
- **Local-first** : paramètres, favoris, historique, stats, flux RSS, radios, météo, mail (cache léger) et thèmes restent en local.
- **Blocage publicitaire/traceurs** : listes de domaines (allow/deny) + filtre WebKit (optionnel/avancé).
- **Contrôle utilisateur** : onglets privés, nettoyage global/par site, niveaux de protection, actions simples.
- **Portabilité** : logique `core/` réutilisable par contrats (formats JSON/SQLite), UI native par OS.
- **Extensions futures (optionnelles)** : Nostr, I2P, assistant IA local, partage fichiers (Blossom/torrent).

## 3. Périmètre MVP actuel (implémenté)

### Navigation / UI
- Fenêtre GTK3 + WebKit2 (WebKitGTK 4.1).
- Barre d’adresse/recherche, arrière/avant/recharger/accueil.
- Onglets normaux et onglets privés (contexte WebKit éphémère).
- Sidebar : mode Onglets ou Favoris (affichage/masquage, ajout/édition/suppression/déplacement/dossier) ; dossiers mail en sidebar quand `pb://mail` est actif.
- Sidebar Onglets : croix de fermeture par ligne (à droite du nom), touche Suppr pour fermer l’onglet sélectionné, bouton « + » agrandi pour un nouvel onglet.
- Menu hiérarchique (Fichier, Édition, Affichage, Historique, Marque-pages, Profils, Outils, Paramètres, Aide).
- Raccourcis clavier de base (Ctrl+L/T/W/R/D/P, etc.).
- Impression de page et export PDF (via WebKit print operation).
- Indicateur de chargement + bouton stop ; fermeture d’onglet stoppe le média WebKit (évite son résiduel).
- Les liens http/https cliqués depuis une page locale `pb://` s’ouvrent dans un nouvel onglet.

### Vie privée / blocage
- Blocage navigation + sous-requêtes via :
  - contrôle de politique de navigation (`decide-policy`) ;
  - règles de contenu WebKit (`UserContentFilterStore` / `UserContentManager`, **option avancée, désactivée par défaut** pour stabilité/perf) ;
  - vérification URL par listes noires/blanches.
- Niveau de protection : Standard / Strict / Off.
- HTTPS-only (forcé en mode Strict).
- Nettoyage des paramètres de tracking (`utm_*`, `fbclid`, `gclid`, etc.).
- Nettoyage données global, nettoyage par site, option “effacer à la fermeture”.
- Pages internes locales `pb://home`, `pb://news`, `pb://weather`, `pb://music`, `pb://books`, `pb://tv`, `pb://play`, `pb://mail`, `pb://dm`, `pb://forums`, `pb://feed`, `pb://videos`, `pb://ads`, `pb://contacts`, `pb://zaps`, `pb://about` (rendu HTML local, pas de dépendance distante pour le rendu).
- **TV et vidéos** : `core/iptv.py` (listes iptv-org et TVradioZap, programme xmltvfr et iptv-epg.org, vérification des flux), `ui_linux/tv_ui.py` (page), réglages dans `profiles/default/tv.json`.
  - Linux : hls.js dans la page, puis lecture directe WebKitGTK (`WEBKIT_GST_ENABLE_HLS_SUPPORT=1`), puis flux suivant. `pb://tv` et `pb://videos` sont chargées avec leur propre adresse (`_tv_show`), sinon WebKit refuse les vidéos `blob:`.
  - YouTube (Linux) : `ui_linux/media_relay.py`, protocole `pb-media://` limité à `*.googlevideo.com` et protégé par un jeton.
  - Qt/Windows : Qt WebEngine n'a pas le H.264 ; `ui_qt/tv_window.py` lit la télévision avec Qt Multimedia dans une fenêtre. YouTube y passe par le lecteur intégré de proappli.com.

### Données locales / personnalisation
- Favoris locaux (JSON), historique local (SQLite), stats domaines bloqués (SQLite).
- Flux RSS locaux (JSON) + page actualités (rafraîchissement manuel à la demande).
- Webradios locales (JSON) + page musique.
- Météo locale (`pb://weather`) : ville choisie manuellement, cache local, appel Open-Meteo uniquement à la demande (pas de géolocalisation auto).
- Thèmes visuels : 1 fichier JSON par thème, import/export depuis l’UI.
- Moteurs de recherche configurables (défaut : ProAppli Search) ; choix persisté.
- Redirections optionnelles vers frontends alternatifs (YouTube/Reddit/X/Instagram selon réglages).
- Base i18n FR/EN pour les pages locales (`core/i18n.py`, `settings.language = auto|fr|en`) ; extensible à d’autres langues.

### Pages locales (détails récents)
- `pb://home` : recherche compacte, choix moteur persistant, favoris compacts avec suppression et favicon.
- `pb://news` : cache session des articles, rechargement d’un flux en place (pas de saut de scroll), actions par icônes.
- `pb://play` : mini-jeux locaux + cartes de jeux web (échecs/cartes/bricks, Sudoku, Mario, Turbo Tails, Smash Karts, Flipper, jeu bébé, Scratch, Blockyard, etc.), section quiz Quizo par thème, mots croisés par thème.
- `pb://mail` : client mail local-first (IMAP/SMTP) **à la demande uniquement** (pas de synchro arrière-plan).
  - Cache local max 100 messages : métadonnées + aperçu 2 lignes (pas de corps/PJ sur disque).
  - Corps complet chargé à la demande.
  - HTML sanitisé ; images distantes bloquées par défaut, chargement explicite par message.
  - Suppression explicite (IMAP `\Deleted` + `EXPUNGE`) avec confirmation UI.
  - Dossiers IMAP listés dans la sidebar quand la page mail est active (chargement à la demande).
  - Les adresses mail vues/collectées alimentent le carnet local `_contacts` (best effort).
- `pb://dm` : messages privés Nostr local-first (MVP).
  - Connexion relais **à la demande** (bouton Rafraîchir dans le bloc Conversations), pas de synchro arrière-plan.
  - Lecture compatible **NIP-04** (kind 4) et **NIP-17/NIP-44** (gift wrap kind 1059).
  - Envoi en **NIP-17/NIP-44** par défaut, avec repli NIP-04.
  - Cache local des messages dans `profiles/default/nostr.db` (`_nostr_dms`) ; déduplication.
  - Affiche l’identité active, son avatar local et son QR (npub/nprofile/hex), scan QR image (best effort).
  - Conversations liées au carnet `_contacts` (nom/surnom si connu, sinon npub raccourci) + avatar local déterministe par contact.
- `pb://forums` : forums publics Nostr (MVP).
  - Notes publiques kind 1 chargées à la demande par tag `#t` (défaut `#nostrfr`, cible francophone) ; `public` = flux global.
  - Résolution des profils auteurs (kind 0) via relais (dont `purplepag.es`) puis cache local (`_nostr_profiles`) ; repli `npub` raccourci + avatar local.
  - Lien vers `https://nostrmap.fr/` pour trouver des comptes francophones.
- `pb://feed` : fil public unifié Nostr.
  - Modes : **Découvrir** (flux public récent), **Suivis** (abonnements), **Articles** (NIP-23, kind 30023), **Annonces** (NIP-99 déjà en cache).
  - Lecture libre sans abonnement ; bouton **Suivre / Ne plus suivre** sur chaque message pour construire progressivement son fil.
  - Cache local unifié `_nostr_events` (kinds 1, 6, 30023) ; articles dédoublonnés par `(pubkey, d)`.
  - Synchronisation à la demande : `{"kinds":[1,6,30023]}` (découverte), `authors=[…]` (suivis), `kinds:[30023]` (articles).
  - Abonnements partagés avec `pb://forums` dans `profiles/default/follows.json` (import initial depuis `forum_prefs.json`).
  - Actions par auteur : suivre, répondre (renvoi vers forums), réaction kind 7, ajout aux contacts.
  - Les références `nostr:npub1…/nevent1…/naddr1…` sont tronquées à l'affichage (titre complet en infobulle).
- `pb://ads` : petites annonces Nostr (**NIP-99**, kind 30402).
  - Cache local `_nostr_listings` (même `nostr.db`), lecture sans réseau.
  - Synchronisation manuelle ou automatique à la première ouverture : requête `{"kinds":[30402]}` sur les relais actifs, profils auteurs kind 0 mis en cache.
  - Champs NIP-99 : `d`, `title`, `summary`, `price` (montant/devise/fréquence), `location`, `status` (active/sold), `t` (catégories), `image`, description Markdown en `content`.
  - Publication signée par l’identité active, uniquement sur action explicite ; direct (d) généré automatiquement.
  - Édition du statut (vendu↔actif) : nouvelle version du même `d` (événement remplaçable).
  - Suppression : kind 5 avec tags `e` (id) et `a` (`30402:pubkey:d`), puis marquage local.
  - Filtres locaux : recherche texte, catégorie, tri (date, prix), « mes annonces ».
  - Les images distantes sont chargées en `loading=lazy` depuis leur hébergeur (mention affichée).
  - **Géolocalisation / proximité** :
    - tag `g` (geohash) publié à la précision choisie (2 ≈ 1 000 km/pays, 3 ≈ 150 km/région, 4 ≈ 40 km, 5 ≈ 5 km, 6 ≈ 1,2 km), plus les préfixes plus grossiers pour rester trouvable par les filtres `#g` (correspondance exacte).
    - quatre sources de position, toutes sur action explicite :
      - **ville météo** (`pb://weather`, déjà géocodée, aucun appel réseau) — bouton 🏙️ ;
      - **GeoClue2** (D-Bus système, `core/geolocation.py`) — bouton 📍 ;
      - **pays/région via IP** (`core/ipgeo.py`, ipwho.is puis ipinfo.io) — consentement explicite mémorisé (`ip_consent`), avertissement dans l'UI ;
      - saisie manuelle `lat, lon` ou geohash.
    - après une position IP : précision plafonnée à 3 (région) et rayon élargi à 100 km ; après la ville météo : précision plafonnée à 4 et rayon 25 km.
    - recherche « Autour de moi » : rayon 2/5/10/25/50/100/300 km, cellules geohash 2/3/4/5/6 envoyées en `#g` + flux récent global, puis filtre par distance **en local** (haversine, distance au plus proche point de la cellule) et tri par distance ; distances « ≈ » pour les annonces pays/région.
    - position mémorisée dans `profiles/default/ads.json` (fichier local, 0600), oubliable à tout moment ; distances calculées hors ligne.
- `pb://contacts` : liste de contacts locale.
  - Fusion avec les contacts collectés par le mail/DM (`_contacts`), enrichissement par les profils Nostr kind 0 (`_nostr_profiles`).
  - Surnom + **note libre** (« qui c’est »), modifiables via un dialogue GTK depuis la page ou depuis une annonce (＋👤).
  - Score de confiance local (0-100) avec détail : profil (0-20), ancienneté (0-15), activité notes/réactions/annonces (0-25), engagement reçu (0-25), réseau/follows (0-15).
    - `compute_local` : cache local instantané ; `refresh` : interroge les relais (profil, notes, réactions, annonces, follow list) puis met en cache (`_nostr_trust`).
    - Heuristique transparente, non globale : aucun service de réputation tiers, aucune télémétrie.
  - Actions : message (`pb://dm`), annonces de la personne (`pb://ads?author=`), recalcul du score, suppression.

### Identités / intégrations
- Gestion locale de comptes/identités (Nostr + enregistrement compte I2P local associé).
- Avatar local déterministe généré sans réseau (styles locaux).
- NIP-07 local (MVP) injecté (`window.nostr`) : `getPublicKey` / `signEvent` / `getRelays` avec clés locales (signature réelle NIP-01). Pas de `nip04`/`nip44` côté sites.
- DM/Forums Nostr : NIP-04, NIP-44, NIP-17 (MVP) pour messagerie locale ; profils kind 0 pour affichage des auteurs.
- Préparation partage fichiers : upload Blossom (best effort, sans auth Nostr réelle) et partage torrent manuel (pas de client embarqué).

## 4. Architecture

```text
private-browser/
├── core/                  # Logique réutilisable (Python, majoritairement sans UI)
│   ├── adblock.py         # Génération règles WebKit Content Filter JSON
│   ├── alt_frontends.py   # Redirections vers frontends alternatifs
│   ├── avatars.py         # Génération avatars SVG locaux (déterministes)
│   ├── blocker.py         # Normalisation domaines + décision allow/block
│   ├── blossom.py         # Upload Blossom (MVP best effort)
│   ├── bookmarks.py       # Favoris JSON
│   ├── config.py          # Settings + chemins + presets
│   ├── dns_resolver.py    # Résolveur DoH (RFC8484 JSON API)
│   ├── i18n.py            # Traductions FR/EN (pages locales), extensible
│   ├── lists.py           # Listes embarquées/cachées/mises à jour
│   ├── mail.py            # Client mail local-first (IMAP/SMTP/cache/sanitisation HTML)
│   ├── nostr.py           # Identités Nostr/I2P locales + stub NIP-07
│   ├── nostr_client.py    # Client relais Nostr (websockets, à la demande) + caches DM/forums/profils
│   ├── nostr_listings.py  # Petites annonces NIP-99 (kind 30402) : cache, sync, publication, suppression, geohash
│   ├── nostr_feed.py      # Fil public : notes/reposts/articles (kinds 1, 6, 30023), cache `_nostr_events`
│   ├── follows.py         # Abonnements locaux partagés (follows.json), import depuis forum_prefs
│   ├── geohash.py         # Encodage/décodage geohash + cellules pour recherche de proximité
│   ├── geolocation.py     # Géolocalisation système via GeoClue2 (D-Bus), sans service distant
│   ├── ipgeo.py           # Position approximative par IP (pays/région), sur action explicite
│   ├── place.py           # Résolution « ma position » : ville météo / IP / GeoClue + préfs annonces
│   ├── trust.py           # Score de confiance local (profil, notes, réactions, annonces, follows)
│   ├── privacy.py         # Nettoyage paramètres tracking URL
│   ├── radios.py          # Radios/presets JSON
│   ├── rss.py             # Flux RSS JSON + fetch/parse
│   ├── storage.py         # SQLite historique/stats (tables _history/_blocked_events)
│   ├── themes.py          # Thèmes JSON (load/import/export) + CSS GTK/pages
│   └── weather.py         # Météo Open-Meteo (à la demande) + cache local
├── ui_linux/              # Interface Linux GTK3/WebKit2
│   ├── app.py             # Application principale
│   └── __main__.py        # Point d’entrée module
├── data/
│   ├── blacklist.txt / whitelist.txt
│   ├── lists/             # Listes seed/caches
│   └── themes/*.theme.json
├── docs/                  # Backlog / idées
├── profiles/              # Données locales (créé à l’exécution, non versionné)
└── browser_technicaldoc.md
```

### 4.1 Principe de séparation (important pour la maintenance)

- `core/` contient la logique métier/données réutilisable.
- `ui_linux/` contient l’intégration plateforme (GTK/WebKit, dialogues, signaux).
- Objectif : ajouter les fonctionnalités d’abord dans le **core + contrats de données**, puis brancher l’UI.
- Portages futurs (Windows/Android/macOS) : UI native par plateforme, core réimplémenté ou partagé selon techno, mais avec **mêmes formats/contrats**.

## 5. Contrats de données (à stabiliser)

- `profiles/default/settings.json` : paramètres utilisateur.
- `profiles/default/bookmarks.json` : favoris.
- `profiles/default/feeds.json` : flux RSS.
- `profiles/default/radios.json` : radios.
- `profiles/default/books/` : `library.json` (`schema_version`, `folders`, `items`, `prefs`, `0600`) et un fichier par livre (`<id>.epub|txt|html`).
- `profiles/default/weather.json` : préférence ville météo + cache.
- `profiles/default/identities.json` : identités/comptes locaux (`nsec` chiffré par `core/secret_box.py` ; fichier écrit en `0600`).
- `profiles/default/mail.json` / secrets mail locaux (profil utilisateur, permissions restreintes).
- `profiles/default/browser.db` : SQLite (`_history`, `_blocked_events`, `_contacts`, tables mail cache `_mail_*`).
- `profiles/default/nostr.db` : cache Nostr local (`_nostr_relays`, `_nostr_dms`, `_nostr_forum_posts`, `_nostr_profiles`, `_nostr_events`, `_nostr_listings`, `_nostr_trust`).
- `profiles/default/follows.json` : abonnements Nostr partagés (fil + forums) — fichier local `0600`.
- `profiles/default/ads.json` : préférences annonces (position mémorisée `my_lat/my_lon/my_mode/my_place`, `my_accuracy`, `radius_km`, `geo_precision`, consentement `ip_consent`) — fichier local `0600`.
- `data/themes/*.theme.json` + `profiles/default/themes/*.theme.json` : thèmes.
- `data/lists/` : caches/listes de blocage.

Recommandation : ajouter un `schema_version` aux JSON lors des prochaines évolutions.

### Dossier de l'utilisateur (`proappli/monapp`)

- Trois emplacements séparés : le programme ; le dossier visible `proappli/monapp` (`core/userfiles.py`) ; la partie privée (`base_dir` : clés, mots de passe, réglages, index). **Aucun secret dans le dossier visible.**
- Emplacement noté dans `profiles/default/files.json` (`root`). Par défaut `~/proappli` ; avec `PRIVATE_BROWSER_HOME`, `<base>/proappli`. Sans choix, l'ancien rangement sert encore.
- `documents/<projet>/projet.md` (même modèle que Talk), `books/` + `library.json`, `bookmarks/**/*.url` + `.ordre.json`, `images/`, `videos/`, `music/`, `webpages/`, `databases/`.
- `setup()` copie, vérifie (SHA-256), puis seulement après note le nouveau dossier. Les originaux ne sont jamais effacés. Dossier absent (clé USB) : lecture vide, écriture refusée, rien n'est recréé.
- Un projet, pour la recherche et l'IA : `documents/<projet>` et les dossiers du même nom dans les autres rubriques.
- Index `profiles/default/index/fichiers.sqlite` (jamais dans `data/`, qui part dans les paquets) (`core/memory.py`) : FTS5 et, si Ollama a `embeddinggemma`, vecteurs (256 valeurs, tous les passages). Reconstructible : l'effacer est sans danger.
- `pb://files` (`ui_linux/files_ui.py`, GTK et Qt) : aucun programme n'est lancé depuis cette page ; types inconnus : leur dossier s'ouvre.

## 6. Composants (résumé)

- **`core/config.py`** : settings par défaut, presets DNS/recherche, flags de fonctionnalités, langue.
- **`core/blocker.py`** : normalisation domaine/URL, matching exact/sous-domaine, priorité whitelist.
- **`core/adblock.py`** : règles WebKit content-filter (domaines) à partir des listes.
- **`core/lists.py`** : chargement listes locales/embarquées/cachées + mise à jour URL.
- **`core/privacy.py`** : suppression paramètres de tracking.
- **`core/storage.py`** : historique/stats SQLite local (tables préfixées `_`) + carnet unifié `_contacts` (mail/Nostr/agenda).
- **`core/rss.py` / `core/radios.py`** : données locales + fetch RSS/radios.
- **`core/weather.py`** : géocodage/prévision Open-Meteo à la demande + cache local.
- **`core/books.py`** : `pb://books` — bibliothèque, conversion EPUB/TXT/HTML, recherche, téléchargement. Le contenu d'un livre est
  toujours réécrit par `rewrite_html` (liste blanche de balises, aucun lien externe) et chaque paragraphe reçoit un id `pN`. DRM refusé.
  Wikisource : l'export EPUB refuse les programmes, le lien s'ouvre donc dans un onglet. Archive.org : domaine public ou licence libre seulement.
- **`core/speech.py`** : lecture vocale locale (Piper, sinon espeak-ng), un paragraphe à la fois.
- **`ui_linux/text_ui.py`** : `pb://text?doc=<id>`, commun GTK/Qt. GTK intercepte la réponse `text/plain` (`text_handle_response`), Qt
  reprend le texte une fois la page brute chargée (`text_check_loaded`). Textes gardés en mémoire (`TextDoc`), écrits sur le disque
  seulement par Enregistrer. `text_source()` rend l'adresse d'origine. `Content-Disposition: attachment` reste un téléchargement.
- **`core/linktext.py`** : adresse du lien survolé (`show_link` : `mouse-target-changed` sous GTK, `linkHovered` sous Qt). Site jamais coupé, noms à lettres étrangères en `xn--`, caractères invisibles encodés ; les liens `pb://action/` ne sont pas montrés (jeton secret).
- **`core/engine.py`** : IA intégrée (llama.cpp `llama-server`, modèles GGUF). Dossier commun avec Proappli Office : `~/.local/share/proappli/ia` (Windows `%LOCALAPPDATA%\ProAppli\ia`, Mac `~/Library/Application Support/ProAppli/ia`, variable `PROAPPLI_IA` pour les essais) ; l'ancien dossier d'Office 0.3 est lu aussi. Mêmes identifiants, fichiers et sommes SHA-256 que `catalogue/ia.json` d'Office : changer les deux ensemble.
  - `serveur-<id>.json` (port, clé, pid ; lisible par l'utilisateur seul) annonce un moteur en marche : l'autre programme s'en sert au lieu d'en lancer un second. Chaque programme n'arrête que les siens. Mémoire libérée après 10 minutes sans question.
  - Fichier `.partiel` modifié depuis moins de 15 s : téléchargement en cours dans l'autre programme, refus. Il est vieilli dès que l'écriture s'arrête, pour permettre la reprise.
  - `--device` : cartes graphiques dédiées seulement (HD Graphics 520 : 8,8 jetons/s, processeur : 14,5).
  - embeddinggemma Q8 donne les mêmes vecteurs que celui d'Ollama (0,9998 et plus) : même nom dans l'index, rien à recalculer.
- **`core/ai.py`** : Ollama sur `127.0.0.1:11434` uniquement, sans proxy ; passage de 3 500 caractères au plus (PC sans carte
  graphique) ; le texte est traité comme une donnée et l'IA n'a aucun outil.
- **`ui_linux/books_ui.py`** : page, actions `pb://action/book-*`, commun GTK/Qt. Les recherches restent en mémoire (`?find=<clé>`), hors
  historique. Ne jamais écrire `from ui_linux.app import …` dans un
  module partagé : lancé par `python -m`, le programme s'appelle `__main__` et serait chargé deux fois, avec un autre jeton d'action
  (utiliser `self.sign_internal_html`). Ne pas mettre `form-action` dans la CSP : WebKitGTK annule alors tous les chargements suivants de l'onglet.
- **`core/mail.py`** : IMAP/SMTP local-first, cache léger, HTML sanitisé, suppression IMAP ; alimente `_contacts`.
- **`core/i18n.py`** : traductions FR/EN des pages locales.
- **`core/themes.py`** : thèmes JSON + génération CSS GTK/page.
- **`core/secret_box.py`** : chiffrement des secrets du profil (nsec, mots de passe mail).
- **`core/nostr.py`** : identités locales (Nostr/I2P), gestion clés/import nsec, bridge NIP-07 local.
- **`core/nostr_nip.py`** : primitives Nostr locales (NIP-19, NIP-01, schnorr/secp256k1).
- **`core/nostr_nip04.py` / `core/nostr_nip44.py` / `core/nostr_nip17.py`** : chiffrement DM Nostr (NIP-04, NIP-44 v2, NIP-17).
- **`core/nostr_client.py`** : client relais Nostr (websockets, requêtes à la demande), cache DM/forums/profils, sync profils kind 0.
- **`core/nostr_listings.py`** : petites annonces NIP-99 (kind 30402) — cache `_nostr_listings`, sync relais, publication signée, statut vendu/actif, suppression kind 5, `g` geohash.
- **`core/nostr_feed.py`** : fil public Nostr (kinds 1, 6, 30023), cache `_nostr_events`, sync découverte/suivis/articles.
- **`core/follows.py`** : abonnements locaux partagés (`follows.json`), import initial depuis les forums.
- **`core/geohash.py`** : geohash sans dépendance ; cellules pour interroger `#g`, bornes de cellule et calcul de distance (haversine).
- **`core/ipgeo.py`** : position approximative par IP (pays/région) via ipwho.is puis ipinfo.io, uniquement après consentement explicite.
- **`core/place.py`** : résolution « ma position » (ville météo, IP, GeoClue) et mise à jour des préférences annonces (précision/rayon adaptés à la source).
- **`core/geolocation.py`** : GeoClue2 via D-Bus système, niveau de précision « rue », erreurs explicites, aucun appel réseau applicatif.
- **`core/trust.py`** : score de confiance local 0-100 et cache `_nostr_trust`, calcul hors ligne ou via relais.
- **`core/avatars.py`** : avatars SVG locaux (pas de réseau).
- **`core/blossom.py`** : envoi, liste (`/list/<pubkey>`) et suppression, signés (kind 24242) ; liens gardés dans `profiles/default/blossom.json`. Page `pb://files?links=1` : `ui_linux/links_ui.py`. WebKitGTK (Ubuntu) n'a pas `RTCPeerConnection`, Qt WebEngine l'a : `WEBRTC` et `_ui_direct()`.
- **`ui_linux/app.py`** : fenêtre, onglets, menus, pages `pb://`, actions utilisateur (mail/DM/forums).

## 7. Vie privée et sécurité (état réel)

### Mesures en place
- Pas de télémétrie applicative.
- Données locales par défaut.
- Mode privé (contexte éphémère WebKit).
- Nettoyage tracking URL, nettoyage données global/par site.
- Blocage domaines + allow/deny lists.
- Mail : connexion explicite uniquement ; cache local limité ; corps/PJ non cachés sur disque ; images distantes mail bloquées par défaut.
- Annonces : position issue de la ville météo (locale, sans réseau), de GeoClue2, ou d'un service IP (ipwho.is/ipinfo.io) **uniquement après consentement explicite** ; publication arrondie en geohash, distances calculées localement.

### Limites importantes (à documenter honnêtement)
- **Pas d’anonymat** (pas un Tor Browser).
- **DoH cœur ≠ DoH imposé à WebKit** : le test DoH fonctionne côté core, mais WebKit peut continuer à utiliser le DNS système dans ce MVP.
- **Blocage domaines** : pas de filtrage cosmétique EasyList complet.
- **Nostr** : NIP-07 local MVP (signature locale réelle) mais sans politique fine de permissions par site ; NIP-04/NIP-17/NIP-44 implémentés en MVP (interop à valider en conditions réelles). Pas d’auto-sync fond.
- **I2P** : enregistrement local/préparation uniquement, pas d’intégration router/proxy WebKit active.
- **WebView système** : la sécurité dépend de la version WebKitGTK installée.
- **Mail** : MVP ; comportement de suppression selon serveur (Gmail peut archiver selon réglage IMAP du compte) ; tests réels fournisseur recommandés.
- **Clé Nostr (`nsec`)** : stockée localement dans `identities.json` (`0600`, écriture atomique), chiffrée par `core/secret_box.py` (clé dans le trousseau, DPAPI ou `profile.key`) ; pas de mot de passe principal pour l’instant.

## 8. Exécution (Linux)

### Dépendances (Linux Mint / Ubuntu)
```bash
sudo apt install python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1
```

### Lancement
```bash
cd /home/moi/private-browser
python3 -m ui_linux.app
```

## 9. Packaging / distribution (état)

- Build local validé dans ce projet : paquet Debian (`.deb`) + installeur Windows NSIS expérimental + zip source Windows.
- Version buildée : **0.1.2** (artefacts `dist/private-browser_0.1.2_*`).
- Fedora `.rpm` : script/spec à prévoir (pas construit sur cette machine au moment du dernier passage).
- Publication sur proappli.com, un dossier par usage :
  - `_resources/downloads/` : tous les installeurs (`.deb`, `.rpm`, `.flatpak`, `.exe`, `.apk`), les sommes `SHA256SUMS-….txt`
    et les annonces signées `pb-update.json` (Linux, Windows) et `pb-update-android.json`. Ne pas déplacer ce dossier :
    les navigateurs installés y cherchent leurs mises à jour.
  - `_apt/` : dépôt APT signé (Debian, Ubuntu, Mint), commun avec Proappli Office. Réservé aux `.deb`, rempli
    seulement par les scripts du projet `proappli_apt`, dont le `README.md` est la référence de cette organisation.
    La clé GPG de signature du dépôt et ces scripts sont sauvegardés dans le dépôt privé `proappli-android-signing`, dossier `apt/`.
  - `_resources/download/` (sans « s ») : ancien dossier, à ne plus utiliser.
  - Ordre : installeurs et sommes, dépôt APT, contrôle en ligne, page `desktop.php`, puis l'annonce signée en dernier.
- GitHub code source : `https://github.com/netvincennes/proappli_browser`

## 10. Roadmap (résumé)

### Priorité
- Robustesse blocage (listes, perf, stats, UX).
- Accessibilité (clavier, Orca/AT-SPI, focus visible).
- Stabilisation contrats JSON/SQLite (versions de schéma).
- Packaging Linux/Windows plus reproductible.
- Mail : tests réels fournisseurs, dossiers IMAP complets, brouillons/PJ (optionnel), diagnostics UX.

### Livres (`pb://books`), suite prévue
- Annotations et surlignages par paragraphe (les ids `pN` et `pos` servent d'ancres).
- Questions à une IA distante (l'IA locale est faite : `core/ai.py`), avec accord explicite avant tout envoi.

### Moyen terme
- DNS DoH effectif selon plateforme.
- Isolation par onglet/conteneurs.
- Export page fichier unique (HTML autonome) + fallback MHTML.
- Partage fichiers (Blossom auth réelle, torrent manuel intégré proprement).
- i18n complète des menus/dialogues GTK (base FR/EN déjà en place).

### Plus tard (optionnel)
- **Fichiers d'une application proappli.com** (comptes payants) : y accéder depuis le navigateur, pour des sauvegardes, une synchronisation ou des copier-coller manuels. Idée du 31 décembre 2026, rien n'est commencé.
- **Transcrire un fichier audio ou vidéo en texte.** Idée du 31 décembre 2026. Aujourd'hui, seuls les sous-titres déjà présents d'une vidéo sont enregistrés (`core/videotext.py`) ; il faudra une reconnaissance vocale, de préférence sur l'ordinateur.
  - Choix conseillé : `sherpa-onnx` et le modèle de ProAppli Talk (`nemo-fast-conformer-ctc-en-de-es-fr-14288-int8`, 133 Mo ; français, anglais, allemand, espagnol), avec `silero_vad` pour découper les longs fichiers.
  - Mesuré le 31 décembre 2026 (i5-6300U, 20 phrases françaises de FLEURS, 239 s) : modèle de Talk 22 fois plus vite que la lecture, 11,7 % de mots faux ; Whisper small (faster-whisper, int8) 2 fois, 15,9 % ; Whisper base 5,6 fois, 29,6 %. Whisper écrit les nombres en chiffres, ce qui compte ici comme des erreurs.
  - Whisper reste utile pour les autres langues. À mesurer : longs fichiers, musique de fond, plusieurs voix.
- **Premiers abonnements Nostr par langue.** Idée du 31 décembre 2026. Pour commencer : proposer des comptes et des tags connus dans les langues préférées de l'utilisateur, à suivre facilement.
- **Canaux NIP-29** (groupes gérés par un relais) : les lire et les gérer. Idée du 31 décembre 2026.
- **Groupes privés à deux clés.** Idée du 31 décembre 2026, à étudier avant de programmer :
  - le groupe a sa propre `nsec`, connue des seuls administrateurs ;
  - une autre clé est donnée aux membres ;
  - un administrateur publie au nom du groupe et reste anonyme par défaut, y compris pour les autres administrateurs (1 à 3 le plus souvent) : ne rien afficher qui le désigne. S'il veut un pseudo, il l'écrit lui-même à la fin du message : pas de champ à prévoir. Signature avec sa propre clé : facultative ;
  - réglage de chaque groupe, choisi par les administrateurs : les simples membres peuvent seulement lire, ou lire et écrire.
  - À trancher : comment faire respecter la lecture seule (lire et écrire demandent sans doute deux droits distincts), comment retirer un membre (une clé partagée doit être changée pour tous), comment savoir qui a écrit, et comparaison avec les spécifications Nostr existantes.
- **Assistant IA local** (désactivé par défaut, zéro télémétrie, local-first) :
  - sélection modèle selon RAM/machine (petit modèle type LFM3 ; modèle plus puissant si 16 Go+)
  - dossier de **skills** local (format simple/auditable, style ProAppli Talk)
  - permissions explicites (page active, favoris, RSS, fichiers choisis…)
  - couche d’abstraction “assistant” pour portage Linux/Windows/Android/macOS.
- NIP-07 permissions par site + UX de consentement.
- Mot de passe principal facultatif (déverrouillage au démarrage).
- DM Nostr : auto-refresh optionnel quand page ouverte, badge non lus, NIP-65 (relais destinataire), meilleure UX conversation.
- Forums Nostr : NIP-28/NIP-72, cache avatars/images distant optionnel (consentement).
- I2P optionnel (profil/réseau isolé).
- Portage Android/macOS (Android non prioritaire ; priorité à l’architecture portable).

## Carnet IA

- `core/tomd.py` : tout document en `.doc.md`, `.table.md` ou `.pres.md`. PDF : `pdftotext`, ou `tomd.pdf_reader` (QtPdf) dans la version Qt.
- `core/videotext.py` : sous-titres et description des vidéos. `core/notebook.py` : discussion citée, créations, podcast.
- `ui_linux/ask_ui.py` : panneau partagé (GTK : mode « IA » de la barre latérale ; Qt : `QDockWidget`) et `pb://quiz?p=<fichier>`.
- Sources : `documents/<projet>/sources/`. Créations : `documents/<projet>/ia/`, jamais relues comme sources.
- « Analyser avec l'IA » (`nb-book?id=`, `_ask_book`) : `books.book_markdown` écrit le livre entier dans `sources/`, en plusieurs fichiers au-delà de 2,5 millions de caractères. L'en-tête `livre:` (début du SHA-256) retrouve le projet au clic suivant.
- Regard extérieur (`core/outside.py`, choix « Répondre » de `nb-ask`, paramètre `w` : `livre`, `large`, `web`) : l'IA peut sortir du texte. Avec `web`, elle écrit deux recherches, envoyées à `websearch.php`, puis quatre pages au plus sont lues sur leur site (jamais une adresse locale, jamais depuis un onglet privé). Les pages suivent les passages dans la numérotation des sources. Le choix revient à `livre` au démarrage.
- Esprit critique (case `c` de `nb-ask`, gardée dans `discussions.json`) : `critique.ask_rules` s'ajoute à la consigne, avec les procédés de `SIGNS` ; `critique.unquoted` signale les phrases entre guillemets absentes des textes lus. `studio-open?g=analyse` ouvre l'Atelier sur l'analyse.
- Discussions : `profiles/default/index/discussions.json`. Celle de « Cette page » n'est pas enregistrée ; rien n'est ajouté depuis un onglet privé.
- Réponses de quiz : jamais de virgule dans une réponse, car Tabler coupe à chaque virgule.
- `core/ai_choice.py` : modèles conseillés selon la mémoire, compte OpenRouter. Clé chiffrée par `secret_box` dans `profiles/default/openrouter.json`. `provider.data_collection=deny`, sauf pour les modèles gratuits (avertissement affiché). La recherche par le sens et les pages Livres, Texte et Mes fichiers restent locales.

- `core/ai_server.py` : serveur de l'utilisateur. API native d'Ollama (elle seule règle `num_ctx`), sinon `/v1`. http accepté seulement vers une adresse locale ou privée ; aucune redirection suivie. Réglages : `profiles/default/serveur-ia.json`.

## Atelier (`pb://studio`)

- `core/studio.py` : réglages, consignes à l'IA, assemblage. L'IA rend du JSON ; la mise en forme (diapositives, mermaid, quiz) est écrite par ce module.
- Résultat : `documents/<projet>/ia/<titre>.doc.md`, et chaque quiz en `.table.md` à côté, appelé par `![[…]]`. Les répliques `**Nom :** …` qui suivent un bloc `slide` vont avec cette diapositive.
- Sortes de documents : `GOALS` et une fonction par sorte (`_talk`, `_essay`, `_course`, `_slides`, `_article`, `_sheet`, `_guide`). `part_count()` règle la longueur ; `STUDIO_JS` fait le même calcul.
- `core/outline.py` : au-delà de `LONG` caractères, sommaire détaillé. Dossier `documents/<projet>/ia/<titre>/` : `00a-plan.doc.md`, puis `01.doc.md`… Le plan est relu avant chaque chapitre, donc ses corrections comptent. Lectures gardées dans `index/atelier-lectures.json`.
  Chapitres de l'auteur (`chapters`) : repris s'ils couvrent 85 % du texte (3 à 40 chapitres), sinon l'IA regroupe les sujets par paquets de `MANY`. `select` combine mots rares et proximité de sens (`Memory.nearness`), le sens comptant double.
- `Memory.embed_step(model, size, scope)` : plus de limite de passages par fichier ; le début de chaque fichier passe d'abord. `files_index_later` reprend l'indexation 60 s après le démarrage ; elle attend quand l'Atelier travaille.
- `ai.embed_model()` ne renvoie que `embeddinggemma` : en changer obligerait à tout recalculer. `ai.remove` refuse les modèles de recherche.
- Transcription : `AskMixin.save_transcript` (GTK et Qt), `core/videotext.document`. Le fichier n'est créé que si des sous-titres sont trouvés.
- « L'IA guide » est le choix de départ (`st['who']`, non repris d'une session à l'autre). Dissertation guidée : `question()`, `debate()`, `syntheses()` ; état dans `st['essay']`, en mémoire seulement. Avis de départ : `compare()`.
- « Analyse » (`core/critique.py`) : la liste `SIGNS` contient les procédés à repérer. Une phrase citée par l'IA mais absente du texte est écartée (`is_quoted`). L'IA ne sort du texte que pour l'autre point de vue et le débat.
- « L'IA me guide » : plan, questions et objections seulement ; l'IA n'écrit pas le texte.
- `ui_linux/studio_ui.py` : formulaire, commun à GTK et Qt. Réglages gardés dans `profiles/default/atelier.json`.
- `tools/check_compat.py` : lancé par `build_release.py`, refuse les f-strings réservées à Python 3.12.

## Voix de lecture

- `core/speech.py` : Piper 2023.11.14-2 et voix `rhasspy/piper-voices`, sommes SHA-256 vérifiées, dans `<données>/private-browser-piper/`. Les sons écrits avec deux signes sont retirés des fiches `.onnx.json`, sinon ce Piper s'arrête.
- Sans voix Piper : espeak-ng sous Linux, voix de Windows par `speechSynthesis`.
- Réglage : `pb://books?voices=1` ; choix par langue dans `prefs.voices` de `library.json`.

## Musique et vidéos de l'utilisateur, tri des téléchargements

- `core/media_server.py` : serveur local (127.0.0.1, port libre, jeton secret, en-tête Host vérifié, `Range`), démarré à la première liste affichée ; il ne sert que les sons et vidéos du dossier `monapp`.
- `ui_linux/media_ui.py` : `media_section()` (liste et lecteur), `pb://music?p=music/x.mp3`, `pb://videos?mine=1&p=videos/x.mp4`, et `download_folder(nom, privé)` pour le tri. Option `sort` dans `files.json`.
- GTK : la lecture automatique avec du son demande une `WebsitePolicies(autoplay=ALLOW)`, donnée seulement aux pages internes chargées par `_tv_show`.
- Qt : un fichier que la page ne sait pas lire (H.264, AAC…) passe par `_ui_media_play` (fenêtre Qt Multimedia, enchaînement compris).

## Podcasts

- `core/podcasts.py` : abonnements (`profiles/default/podcasts.json`), lecture des flux (300 épisodes, 10 minutes en mémoire), `direct()` retire les compteurs d'écoute, `search()` interroge `itunes.apple.com/search` (sans clé), `resolve()` accepte un flux, une page Apple Podcasts ou un site qui annonce son flux.
- `core/podcast_catalog.py` : liste prête, copiée dans `app/src/main/assets/podcasts_presets.json` de la version Android.
- `ui_linux/podcasts_ui.py` : section de `pb://music`, `pb://music?pod=<identifiant>` (épisodes), `pb://music?podfind=<clé>` (recherche, en mémoire seulement).
- La page lit le son ; en cas d'échec, Qt passe par `_ui_tv_play`. Sous GTK, l'AAC (Radio France) demande `gstreamer1.0-libav`.

## Images

- `core/pictures.py` : albums = dossiers de `monapp/images`. Étiquettes et descriptions dans `databases/images.json`, liées à une empreinte du contenu (renommer ou déplacer ne les perd pas).
- `ui_linux/images_ui.py` : `pb://images?a=album|t=étiquette|q=mots|p=images/x.jpg` et actions `img-*`. Vignettes faites par `_ui_thumb` (GdkPixbuf ou QImageReader), servies par `core/media_server.py` avec `?px=`, gardées dans `profiles/default/thumbs`.
- `core/webimages.py` : recherche Openverse (20 par page, sans clé), téléchargement en https, type vérifié par le contenu. `pb://images?q=mots&web=1` devient `?web=<clé>` : les mots cherchés restent en mémoire. Action `img-web` ; auteur, licence et page gardés dans `source` (`images.json`).
- `core/retouch.py` (Pillow) : `pb://images?edit=<id>`, action `img-retouch`. L'aperçu utilise un canvas et les filtres CSS ; `render()` refait les mêmes calculs en pleine taille. Copie en JPEG, ou PNG si transparence, sans données EXIF.
- `core/favtree.py` : contenu du panneau « Favoris » (Ctrl+B), commun à GTK (`bm_tree`) et Qt (`FavPanel`) : `daily`, projets (`bookmarks/<projet>` et fichiers des dossiers du même nom, 100 au plus), autres dossiers. Ouverture par `fav_open`.
- La rotation ne change que l'affichage. À venir : description automatique par une IA qui sait voir, version Android.

## Enregistrer une publication (réseaux sociaux)

- `core/social.py` : sites reconnus (`NETWORKS`), `GRAB_JS` (lit la publication au milieu de l'écran, seulement à la demande), `read()` (contrôle ce que la page renvoie : même réseau, images https), `fetch_images()` (jamais une machine du réseau local, type vérifié par le contenu), `save_media()` (yt-dlp dans un dossier temporaire, puis rangement sans remplacer un fichier), `cookie_file()` (cookies de ce seul réseau, fichier 0600 effacé après usage, seulement après « Réessayer avec ma connexion »).
- `ui_linux/social_ui.py` : `download_choices()` (menu du bouton ⬇, affiché par `_show_download_menu()`), page `pb://social`, partagée GTK et Qt. Publications gardées en mémoire (10 au plus). `read_page()` sert pour les autres sites. Fichiers ajoutés à la liste des téléchargements. Chaque interface fournit `_ui_site_cookies()`.
- Clic droit : `menu_choices()` et `grab_js(point)` ; `MENU_JS` empêche seulement ces sites de remplacer le menu du navigateur sur une vidéo ou une image.
- Limites : un album Instagram ne donne que les images déjà chargées par le site ; les sites changent souvent leurs pages, les sélecteurs de `GRAB_JS` sont alors à revoir ; yt-dlp doit rester à jour.
- Tests : `tests/test_social.py`.

## Cookies : connexion gardée, réseaux isolés

- Linux : `_keep_cookies()` écrit `profiles/default/cookies.sqlite` (0600) ; sans `set_persistent_storage`, WebKitGTK oublie les cookies à la fermeture. `_apply_cookie_policy()` active ITP et refuse les cookies tiers, sauf protection « Off ».
- Windows et Mac : profil Qt nommé, donc cookies gardés ; filtre `core/cookies.py` (`allowed()`), par groupes (Google avec YouTube, Facebook avec Instagram…).
- Android : WebView refuse déjà les cookies tiers.
- Ce que cela n'empêche pas : le suivi par l'adresse IP ou l'empreinte du navigateur, et ce que Facebook ou Google voient sur leurs propres sites.
- Tests : `tests/test_cookies.py`.
