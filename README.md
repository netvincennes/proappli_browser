<p align="center"><img src="docs/images/banniere-claire.png" alt="Proappli Private Browser" width="600"></p>

# Private Browser (ProAppli) — bêta publique

> **Version bêta (0.3.0).** Logiciel en cours de test : attendez-vous à des bugs.
> Ne l'utilisez pas encore comme navigateur unique pour des usages sensibles (banque, données critiques).
> Vos retours sont les bienvenus : [signaler un bug](https://github.com/netvincennes/proappli_browser/issues/new/choose).

Navigateur web libre orienté vie privée, pour Linux : pas de compte, pas de télémétrie, données stockées localement.
Il intègre un client Nostr (fil, messages, petites annonces), des radios, de la météo, des vidéos et des jeux.

Licence : **GPL-3.0-or-later** (voir [LICENSE](LICENSE)) pour le navigateur.
La partie serveur de `packaging/proappli/` (jeux, relais, scores) est sous **AGPL-3.0-or-later**,
sauf le SDK de jeux `pbgames.js`, sous **MIT** pour pouvoir l'intégrer dans n'importe quel jeu.

## Fonctionnalités

- Tout local par défaut, zéro compte, pas de télémétrie.
- Onglets normaux et privés, barre d'adresse et de recherche.
- Blocage des publicités et des traqueurs (listes noires et blanches, filtres de contenu WebKit), bouclier 🛡 par site.
- Niveau de protection : Standard, Strict ou Off. HTTPS uniquement, nettoyage des paramètres de suivi dans les URL (utm, fbclid, gclid…).
- Moteur de recherche au choix (DuckDuckGo, Startpage, Brave, Qwant), DNS DoH au choix (AdGuard ou personnalisé) pour les contrôles du navigateur.
- Favoris, historique et statistiques stockés localement. Export et import en JSON ouvert. Effacement des données à la fermeture (option).
- Nostr : bouton 👤 dans la barre d'outils pour changer de profil ou rester anonyme (aucune clé), identité locale, fil public (`pb://feed`), messages privés, petites annonces NIP-99 (`pb://ads`) avec géolocalisation approximative et calcul des distances hors ligne, contacts locaux avec score de confiance.
- Livres (`pb://books`) : recherche de livres libres, bibliothèque, lecture à voix haute ; fichiers texte avec barre d'outils ; traduction et questions à une IA intégrée, qui travaille sur votre ordinateur (Ollama, votre serveur ou OpenRouter possibles).
- Radios web, vidéos (PeerTube, Odysee…), actualités RSS, météo, client mail, jeux (`pb://play`).
- Lecteur PDF intégré (pdf.js sous Linux, lecteur de Chromium sous Windows) ; peut devenir le navigateur et le lecteur PDF par défaut.

## Installation (Linux Mint, Ubuntu, Debian)

Téléchargez le `.deb` de la [dernière version](https://github.com/netvincennes/proappli_browser/releases), vérifiez sa somme SHA-256, puis :

```bash
sudo apt install ./private-browser_<version>_all.deb
```

Ou par le dépôt APT de ProAppli, pour recevoir les nouvelles versions avec les mises à jour du système : installez une fois
[proappli-depot.deb](https://proappli.com/_apt/proappli-depot.deb), puis :

```bash
sudo apt update && sudo apt install private-browser
```

Ou depuis les sources :

```bash
sudo apt install python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1
sudo apt install gstreamer1.0-libav gstreamer1.0-plugins-bad yt-dlp   # vidéos des sites, téléchargement
# facultatif, pour certaines fonctions audio et vidéo :
sudo apt install ffmpeg
python3 -m ui_linux.app
```

**Fedora** : `sudo dnf install ./private-browser-<version>-1.fc41.noarch.rpm`

**Flatpak** (toutes distributions) : `flatpak install --user ./private-browser_<version>.flatpak`
(le runtime GNOME est téléchargé depuis Flathub si besoin). Les données sont alors dans
`~/.var/app/com.proappli.PrivateBrowser/`.

**Windows 10 et 11** : `private-browser_<version>-windows-setup.exe`, installé pour votre compte seulement
(`%LOCALAPPDATA%\Programs\PrivateBrowser`, sans droits administrateur). L'installeur n'est pas encore signé :
SmartScreen affiche un avertissement (« Informations complémentaires » puis « Exécuter quand même »).
Cette version utilise **Qt WebEngine** (Chromium), car WebKitGTK n'existe que sous Linux.

## Navigateur et lecteur PDF par défaut

Menu **Paramètres › Ouvrir avec Private Browser › Navigateur par défaut** (liens et fichiers HTML) et **Paramètres › Ouvrir avec Private Browser › Lire les PDF avec
Private Browser** (choix séparé). Sous Linux (.deb, .rpm), le choix est fait directement ; sous Windows, la page
« Applications par défaut » s'ouvre et c'est vous qui validez (Windows ne permet pas à un programme de se
choisir lui-même) ; avec le Flatpak, choisissez Private Browser dans les Paramètres du système.

Un lien ou un fichier ouvert alors que le navigateur tourne déjà arrive dans un nouvel onglet de la fenêtre ouverte.
Sous Linux, un PDF de plus de 50 Mo peut être confié au lecteur PDF du système.

### Version Qt WebEngine (préversion)

```bash
pip install -r requirements-qt.txt
python -m ui_qt
```

Elle réutilise les pages internes, les réglages, les identités et les listes de blocage de la version GTK.
Déjà disponible : onglets, barre d'adresse et recherche, pages pb:// (accueil, jeux, soutien, à propos, actualités, météo…),
blocage des domaines de pistage, données dans `%APPDATA%\PrivateBrowser`. Pas encore : mail, messages privés Nostr,
signature NIP-07 pour les sites, fenêtre de réglages.
L'installeur Windows est construit par GitHub Actions (`.github/workflows/windows.yml`, PyInstaller + NSIS).

## Mots de passe

Page **pb://passwords** : enregistrement et remplissage automatique des identifiants, import depuis Firefox,
Chrome, Edge, Brave, Bitwarden ou KeePassXC (fichier CSV), export au format Firefox ou Chrome.
Les mots de passe sont chiffrés (AES-256-GCM) dans `profiles/default/passwords.enc` ; la clé est dans
`passwords.key`, lisible par vous seul. Comme Firefox sans « mot de passe principal » : quelqu'un qui copie
tout votre profil peut les lire. Rien n'est envoyé sur Internet.

Le bouton **QR** affiche un mot de passe pendant 30 secondes, pour le lire avec un téléphone.

## Téléchargements

Page **pb://downloads** (Ctrl+J) : progression des téléchargements en cours et historique, gardé dans
`profiles/default/downloads.json` sur votre ordinateur. Vider l'historique ne supprime pas les fichiers.
Les téléchargements des onglets privés n'y sont pas conservés.

## Vie privée : connexions réseau

Le navigateur n'envoie aucune télémétrie. En dehors des sites que vous visitez, il contacte uniquement :

| Fonction | Service contacté | Quand |
|---|---|---|
| DNS sécurisé (DoH) | AdGuard DNS ou le résolveur que vous choisissez | test DNS et contrôles du navigateur (les pages passent par le DNS du système) |
| Listes de blocage | source de la liste choisie | à la mise à jour des listes |
| Météo | open-meteo.com | page météo |
| Position approximative | ipinfo.io / ipwho.is | **seulement après votre accord** |
| Nostr | relais (relay.damus.io, nos.lol, relay.primal.net…) | pages Nostr (fil, messages, annonces) |
| Radios, vidéos, actualités | diffuseurs concernés | quand vous les ouvrez |
| Jeux en ligne, scores | proappli.com | pages de jeux |

Les clés privées Nostr restent sur votre machine, dans votre profil local.

**Où sont vos données ?** Version installée : `~/.local/share/private-browser/` (Linux) ou
`%APPDATA%\PrivateBrowser\` (Windows), dossier lisible par vous seul. Copie de développement : dossier `profiles/` du dépôt.
La clé Nostr (nsec) et les mots de passe mail y sont **chiffrés**. Sous Linux, la clé de chiffrement est dans le
trousseau de la session (paquet `gir1.2-secret-1`) ; sous Windows, elle est protégée par votre compte. Sans trousseau,
elle est dans `profile.key`, lisible par vous seul : quelqu'un qui copie tout le profil peut alors lire ces secrets.
Un programme lancé dans votre session peut toujours y accéder.

**Changement d'ordinateur ou réinstallation** : copier le profil ne suffit pas. Gardez la fiche de récupération
de votre clé Nostr (page de sauvegarde du navigateur) et ressaisissez vos mots de passe mail.

**Sites et Nostr (NIP-07)** : un site qui veut connaître votre clé publique ou signer en votre nom doit
vous le demander, proappli.com compris (sauf les jeux, qui reçoivent la clé publique). Les autorisations « toujours » sont dans `profiles/default/nip07_sites.json`.

## Accessibilité (clavier et lecteurs d'écran)

Tout le navigateur s'utilise au clavier, et il est compatible avec NVDA et le Narrateur (Windows)
et Orca (Linux). Raccourcis principaux (liste complète : **F1**) :

| Touche | Action |
|---|---|
| Tab / Maj+Tab | élément suivant / précédent |
| F6 / Maj+F6 | zone suivante / précédente : barre d'adresse, onglets, page |
| Alt (seul) ou F10 | menu principal (flèches, Entrée, Échap) |
| Échap | fermer ce qui est ouvert ; dans la barre d'adresse : annuler, puis revenir à la page |
| Ctrl+L ou Alt+D | barre d'adresse |
| Alt+← / Alt+→ / Alt+Début | précédente / suivante / accueil |
| Ctrl+T, Ctrl+Maj+P, Ctrl+W | nouvel onglet, onglet privé, fermer |
| Ctrl+Tab / Ctrl+Maj+Tab | onglet suivant / précédent |

Sous Linux, l'accessibilité doit être activée dans le bureau (c'est le cas dès qu'Orca est lancé).

Lisibilité : **Affichage › Zoom et lisibilité › Taille du texte, zoom et contraste** (zoom par défaut, zoom retenu par
site, taille minimale des caractères) et **Paramètres › Thème visuel** (« Contraste élevé — noir »
ou « — blanc », appliqués automatiquement si le système est en contraste élevé).

## Architecture

- `core/` : logique réutilisable (configuration, filtrage, DNS DoH, Nostr…)
- `ui_linux/` : interface GTK3 + WebKit2GTK 4.1
- `data/` : listes de blocage, thèmes, jeux et quiz fournis par défaut
- `profiles/` : profils locaux (créés à l'exécution, jamais versionnés)
- `tools/build_release.py` : construction des paquets, avec contrôle anti-fuite de clés

Documentation technique : [browser_technicaldoc.md](browser_technicaldoc.md).

## Contribuer et signaler un problème

- Bugs et idées : [GitHub Issues](https://github.com/netvincennes/proappli_browser/issues).
- **Failles de sécurité : ne les publiez pas.** Suivez [SECURITY.md](SECURITY.md).
- Historique des versions : [CHANGELOG.md](CHANGELOG.md).
- Composants tiers et leurs licences : [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).

En contribuant, vous acceptez que votre contribution soit publiée sous la licence du dossier concerné (GPL-3.0-or-later, ou AGPL-3.0-or-later pour `packaging/proappli/`).

## Limites connues de la bêta

- macOS : version bêta, non signée, avec le même numéro que Linux et Windows ; ce qui ne marche pas encore est listé dans [macos_technicaldoc.md](macos_technicaldoc.md).
- Le moteur est WebKitGTK : certains sites optimisés pour Chrome peuvent mal s'afficher.
- Pas encore de mise à jour automatique : surveillez la page des versions.
