# Composants tiers

Private Browser est distribué sous **GPL-3.0-or-later**. Il utilise ou distribue les composants suivants.

## Dépendances du système (non incluses dans le paquet .deb)

| Composant | Licence | Rôle |
|---|---|---|
| Python 3 | PSF License | langage |
| PyGObject | LGPL-2.1-or-later | liaison Python ↔ GTK |
| GTK 3 | LGPL-2.1-or-later | interface |
| WebKitGTK 4.1 | LGPL-2.1 / BSD-2-Clause | moteur web |

## Composants inclus dans certains paquets

| Composant | Licence | Où | Code source |
|---|---|---|---|
| FFmpeg (build LGPL de BtbN) | LGPL-3.0-or-later | installeur Windows (`bin/ffmpeg.exe`) et `bin/ffmpeg` facultatif sous Linux | https://ffmpeg.org/download.html · https://github.com/BtbN/FFmpeg-Builds |

Le texte de la licence FFmpeg est fourni dans `bin/FFMPEG-LICENSE.txt`.

## Contenus fournis dans `data/`

| Contenu | Licence | Remarque |
|---|---|---|
| Listes de blocage `data/*.txt`, `data/lists/` | GPL-3.0-or-later (listes du projet) | listes de départ écrites pour le projet |
| Packs de quiz `data/quiz/` | CC-BY-SA | voir l'en-tête de chaque pack |
| Thèmes `data/themes/` | GPL-3.0-or-later | « catppuccin-mocha » reprend la palette Catppuccin (MIT) |
| Niveaux Mini Tanks `data/games/levels/` | GPL-3.0-or-later | générés avec l'assistant IA Perplexity, puis vérifiés et corrigés pour le projet (`tools/validate_levels.py`, `tools/fix_levels.py`) |

## Services externes

Les listes de blocage téléchargées (par exemple phishing.army), les relais Nostr, les radios et les sources vidéo ou RSS
appartiennent à leurs éditeurs respectifs. Le navigateur se contente de s'y connecter et ne les redistribue pas.
