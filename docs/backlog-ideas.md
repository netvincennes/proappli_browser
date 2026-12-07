# Backlog idées (pas immédiat)

## Priorité utile / réaliste
- **Listes de phishing existantes** : intégrer listes reconnues (domaines phishing/malware) en local, mise à jour optionnelle via URL miroir (même mécanisme que blocklists).
- **Redirections vers frontends alternatifs** (option par service, on/off) :
  - YouTube -> Invidious / Piped / CloudTube / FreeTube / Yattee
  - YouTube Music -> Beatbump / Hyperpipe
  - Reddit -> Redlib / Teddit
  - X/Twitter -> Nitter
  - Instagram -> Bibliogram (ou alternative active)
  Règles modifiables dans un fichier local.
- **Page actualités locale (`pb://news`)** : sélection RSS de l’utilisateur (JSON local), affichage simple, rafraîchissement manuel.
- **Page musiques locale (`pb://music`)** : webradios (liste modifiable) + liens vers alternatives YouTube Music.

## Accessibilité / UX
- **Navigation clavier complète** : raccourcis onglets, barre URL, recherche, menus, favoris, zoom.
- **Accessibilité Orca/AT-SPI** : labels GTK, ordre de focus, focus visible, annonces d’état (chargement, blocages, erreurs).

## Vie privée avancée
- **Isolation par onglet / conteneurs** : contexte WebKit séparé (cookies/stockage isolés) par onglet ou groupe.
- **Enregistrer une page complète en un seul fichier HTML** : export autonome (embarquer ressources quand possible) ; prévoir fallback (MHTML/snapshot) selon capacités WebKitGTK.

## Lourd / à cadrer
- **Bergamot Translate local** : traduction hors-ligne, langues téléchargeables par packs locaux, aucun service externe.
- **Client torrent (optionnel, sans démarrage auto)** :
  - ajout manuel uniquement
  - pas de téléchargement automatique
  - pas de DHT/seed auto par défaut
  - dossier de destination explicite
  - module séparé de l’UI navigateur
- **Assistant IA local (optionnel, plus tard)** :
  - LLM local embarqué/branché localement, sans cloud par défaut (zéro télémétrie).
  - Sélection du modèle selon la machine/RAM : petit modèle type **LFM3 (Liquid AI)** pour PC modestes ; modèle plus puissant si **16 Go RAM+** (ou plus selon perf).
  - Dossier de **skills** local (format simple, style ProAppli Talk) : outils/actions activables, prompts/consignes par compétence, faciles à auditer.
  - Intégration navigateur via couche d’abstraction (core “assistant”) pour réutiliser la même logique sur Linux/Windows/Android/macOS plus tard.
  - Permissions explicites : l’assistant ne lit/agît que sur ce que l’utilisateur autorise (page actuelle, favoris, RSS, fichiers locaux choisis, etc.).
  - Mode “réseau” désactivé par défaut ; tout traitement local d’abord.

## Principes
- Local-first, zéro compte, zéro télémétrie.
- Fonctions sensibles en option.
- Simplicité d’usage avant richesse.

## I2P (plus tard, optionnel)
- **Accès aux sites `.i2p`** : via routeur I2P local (ex. i2pd) + proxy HTTP/SOCKS configuré dans le navigateur (profil/onglet isolé).
- **Messagerie directe entre membres** : à étudier (Bote/I2P messaging ou module dédié) ; garder séparé du profil clearnet.
- **Partage de fichiers** : via services I2P existants (torrents/I2P snark ou autre) ; pas de démarrage auto, module séparé.
- **Forums/discussions** : accès aux forums I2P existants + éventuellement forum local communautaire hébergé sur I2P.
- **Principe** : I2P en option, jamais activé par défaut, identité/réseau isolés du mode normal.
