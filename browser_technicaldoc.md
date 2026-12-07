# Documentation technique — Private Browser (MVP Linux)

## 1. Objet

Private Browser est un navigateur web orienté vie privée. Le projet vise un cœur applicatif réutilisable et des interfaces natives par plateforme, en s’appuyant sur la webview native du système (pas de fork Chromium embarqué).

Cette version est un **MVP Linux** (prototype fonctionnel de base) destiné à valider l’architecture.

## 2. Objectifs produit

- **Vie privée par défaut** : pas de télémétrie, pas de collecte distante.
- **Blocage publicitaire/traceurs** : DNS AdGuard (DoH) + filtrage type adblock (listes noires/blanches).
- **Contrôle utilisateur** : mode privé, nettoyage simple des données, listes modifiables.
- **Nostr** : intégration future/préparée via NIP-07 (`window.nostr`).
- **Portabilité** : logique cœur en Python pur, UI spécifique à chaque OS.

## 3. Périmètre MVP Linux

Inclus :
- Fenêtre GTK3 + WebKit2 (WebKitGTK 4.1).
- Navigation : barre d’adresse/recherche, arrière, avant, rechargement, accueil.
- Onglets (normaux et privés).
- Mode privé : contexte WebKit éphémère (pas de persistance cookies/cache côté contexte éphémère).
- Blocage navigation + sous-requêtes via :
  - règles de contenu WebKit (`UserContentFilterStore` / `UserContentManager`) ;
  - contrôle de politique de navigation (`decide-policy`) ;
  - vérification d’URL par listes noires/blanches.
- Menu : activation/désactivation adblock, rechargement listes/filtres, nettoyage données, sauvegarde paramètres.
- Résolveur DoH AdGuard dans le cœur (module réutilisable).
- Stub NIP-07 injecté dans les pages (`window.nostr`).

Non inclus (à faire) :
- Intégration DNS système/DoH au niveau réseau WebKit (WebKitGTK utilise le résolveur système).
- Filtrage cosmétique (masquage d’éléments) type EasyList cosmetic rules.
- Signature Nostr réelle (NIP-07 complet, gestion de clé sécurisée, permissions par site).
- Gestion fine des permissions site (caméra, micro, notifications).
- Téléchargements, favoris, historique persistant, gestionnaire de profils avancé.

## 4. Architecture

```text
private-browser/
├── core/                  # Logique réutilisable (Python pur)
│   ├── config.py          # Modèle de configuration + chargement/sauvegarde JSON
│   ├── blocker.py         # Normalisation domaines + décisions blocage (allow/block)
│   ├── adblock.py         # Génération de règles WebKit Content Filter JSON
│   ├── dns_resolver.py    # Résolveur DoH (RFC8484 JSON API)
│   └── nostr.py           # Identité Nostr (squelette) + script NIP-07 stub
├── ui_linux/              # Interface Linux
│   ├── app.py             # Application GTK3/WebKit2
│   └── __main__.py        # Point d’entrée module
├── data/
│   ├── blacklist.txt      # Domaines bloqués
│   └── whitelist.txt      # Domaines autorisés (prioritaires)
├── profiles/              # Données locales (créé à l’exécution)
└── browser_technicaldoc.md
```

### 4.1 Principe de séparation

- `core/` ne dépend pas de GTK/WebKit. Il est destiné à être réutilisé par les futures UI Windows/Android.
- `ui_linux/` contient uniquement l’intégration plateforme (fenêtre, webview, signaux, menus).

## 5. Composants

### 5.1 `core/config.py`

- `Settings` (dataclass) : paramètres persistants.
- Valeurs par défaut :
  - page d’accueil : DuckDuckGo ;
  - endpoint DoH : AdGuard (`https://dns.adguard-dns.com/dns-query`) ;
  - blocage DNS/adblock activé.
- Sauvegarde : `profiles/default/settings.json`.

### 5.2 `core/blocker.py`

Responsabilité : décider si une URL/hôte est autorisé.

- Normalise les entrées (URL, domaine, format ABP simplifié `||domain^`, format hosts).
- Règle de correspondance : domaine exact ou sous-domaine.
- Priorité : **whitelist > blacklist**.
- API principale : `Blocker.check_url(url) -> BlockDecision`.

### 5.3 `core/adblock.py`

Génère des règles JSON compatibles WebKit Content Blockers à partir des listes.

- Règles `ignore-previous-rules` pour la whitelist.
- Règles `block` pour la blacklist.
- Les règles sont compilées par `WebKit2.UserContentFilterStore` puis appliquées au `UserContentManager` de chaque onglet.

Limite MVP : règles basées sur domaines (pas de règles cosmétiques, pas de syntaxe ABP complète).

### 5.4 `core/dns_resolver.py`

Résolveur DNS-over-HTTPS minimal (API JSON).

- Requête `A` vers endpoint DoH configurable.
- Détecte les réponses bloquées typiques (`0.0.0.0` / `::`).
- Usage prévu : contrôle applicatif, diagnostics, et réutilisation par futures UI.

Limite MVP : non branché dans la pile réseau WebKitGTK.

### 5.5 `core/nostr.py`

Prépare l’intégration Nostr.

- Stockage local d’identité (`profiles/default/nostr.json`).
- Injection d’un stub `window.nostr` (NIP-07) au démarrage des documents :
  - `getPublicKey()` lit `window.__pb_nostr_pubkey` (si présent) ;
  - `signEvent()` est un stub non signé (à remplacer par pont natif).

Sécurité à traiter avant production : stockage de clé chiffré, confirmation utilisateur à la signature, permissions par origine.

### 5.6 `ui_linux/app.py`

Application GTK3/WebKit2.

- `BrowserTab` : encapsule un `WebKit2.WebView`, son `UserContentManager`, les signaux.
- `PrivateBrowser` : fenêtre principale, notebook d’onglets, barre d’outils, statut, menu.
- Contexte normal : persistant (`WebKit2.WebContext` + `WebsiteDataManager`).
- Contexte privé : `WebKit2.WebContext.new_ephemeral()`.

Flux de blocage UI :
1. `decide-policy` (navigation principale) : bloque avant chargement si domaine blacklisté.
2. `UserContentFilter` : bloque les sous-requêtes correspondantes (scripts/images/iframes, selon règles).
3. `resource-load-started` : vérification best-effort pour comptage/diagnostic.

## 6. Données et configuration

### 6.1 Fichiers

- `data/blacklist.txt` : domaines bloqués (1 par ligne, `#` commentaire, format hosts accepté).
- `data/whitelist.txt` : exceptions.
- `profiles/default/settings.json` : paramètres utilisateur.
- `~/.config/private-browser/content-filters/` : cache des filtres compilés WebKit.

### 6.2 Nettoyage des données

Le menu "Clear browsing data" efface (profil normal) :
- cookies ;
- cache disque ;
- local storage ;
- session storage ;
- IndexedDB ;
- offline application cache.

Les onglets privés utilisent un contexte éphémère : leurs données ne sont pas persistées par ce contexte.

## 7. Vie privée et sécurité

Mesures MVP :
- Politique cookies : refus des cookies tiers (`NO_THIRD_PARTY`) pour le contexte normal.
- JavaScript clipboard access désactivé.
- Lecture média automatique limitée (geste utilisateur requis).
- Pas de télémétrie applicative.
- Listes de blocage locales.

Risques/limites connus :
- Le DNS réel du système peut encore résoudre/observer les domaines (DoH cœur non imposé à WebKitGTK).
- Le blocage est basé sur domaines, pas sur règles adblock complètes.
- Le stub Nostr ne signe pas cryptographiquement.
- Pas de sandbox applicative additionnelle au-delà de WebKitGTK.

## 8. Exécution

### Dépendances (Linux Mint / Ubuntu)

```bash
sudo apt install python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1
```

### Lancement

```bash
cd /home/moi/private-browser
python3 -m ui_linux.app
```

## 9. Portage prévu

### Windows
- UI/hôte : WebView2 (C#/.NET ou Python mince).
- Réutilisation : `core/` (blocker, config, DNS DoH, Nostr).

### Android
- UI/hôte : Kotlin + Android WebView.
- Réutilisation : logique `core/` portée (module Python embarqué) ou réimplémentée avec contrats identiques.

Contrat à stabiliser :
- format des listes ;
- format settings JSON ;
- API de décision blocage ;
- interface NIP-07/native bridge.

## 10. Fonctionnalités ajoutées après le premier squelette

- Bouton bouclier par site (compteur + actions rapides).
- Autoriser/bloquer le site courant, gestion listes, nettoyage données par site.
- Niveau de protection simple : Standard / Strict / Off.
- HTTPS-only (et forcé en mode Strict).
- Nettoyage des paramètres de tracking courants dans les URL (`utm_*`, `fbclid`, `gclid`, etc.).
- Moteur de recherche sélectionnable (DuckDuckGo, Startpage, Brave, Qwant).
- Mise à jour d’une blocklist en ligne (URL hosts/domaines, cache local).
- Listes locales intégrées (seed) + cache `data/lists/`.
- Option “effacer les données à la fermeture”.

## 11. Prochaines étapes recommandées

1. **Blocage plus robuste** : support EasyList complet/cosmétique, mises à jour signées/versionnées, stats par domaine.
2. **DNS AdGuard effectif** : imposer DoH au niveau réseau (proxy local DoH ou backend spécifique) selon plateforme.
3. **NIP-07 réel** : génération/import nsec/npub, chiffrement local, signature, demande de permission par site.
4. **UX sécurité** : indicateur HTTPS/certificat, panneau site plus détaillé, permissions caméra/micro.
5. **Tests** : tests unitaires `core/`, tests manuels UI, profils de test.
6. **Packaging** : paquet Debian/AppImage pour Linux.
