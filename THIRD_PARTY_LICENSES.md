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
| FFmpeg 8.1.4 (sans composant GPL) et LAME 3.100 | LGPL-2.1-or-later ; LGPL-2.0-or-later (LAME) | application Mac (`bin/ffmpeg`, `bin/ffprobe`), fabriqués par `packaging/macos/build_tools.sh` | https://ffmpeg.org/releases/ffmpeg-8.1.4.tar.xz · https://lame.sourceforge.io |
| yt-dlp et yt-dlp-ejs | Unlicense (yt-dlp-ejs : avec éléments MIT et ISC) | application Mac (`Contents/MacOS/yt-dlp`) et installeur Windows (`yt-dlp.exe`) | https://github.com/yt-dlp/yt-dlp · https://github.com/yt-dlp/ejs |
| certifi (certificats racine de Mozilla) | MPL-2.0 | application Mac (`certifi/cacert.pem`) | https://github.com/certifi/python-certifi |
| quickjs-ng 0.19.0 | MIT | application Mac (`bin/qjs`) et installeur Windows (`bin/qjs.exe`), utilisé par yt-dlp | https://github.com/quickjs-ng/quickjs |
| Qt 6 / Qt WebEngine (Chromium) | LGPL-3.0 (Qt) ; licences BSD et autres (Chromium) | installeur Windows (version Qt) | https://download.qt.io/official_releases/qt/ · https://chromium.googlesource.com |
| PySide6 | LGPL-3.0 | installeur Windows (version Qt) | https://code.qt.io/cgit/pyside/pyside-setup.git |
| Python 3 (embarqué par PyInstaller) | PSF License | installeur Windows | https://www.python.org/downloads/source/ |
| cryptography, Pillow, qrcode, websockets | Apache-2.0 / BSD, HPND, BSD, BSD | installeur Windows | https://pypi.org |
| Chargeur PyInstaller | GPL-2.0 avec exception de distribution | installeur Windows | https://github.com/pyinstaller/pyinstaller |
| pdf.js 6.5.438 (Mozilla, build « legacy », allégé) | Apache-2.0 | paquets Linux (`ui_linux/pdfjs/`, lecteur PDF) | https://github.com/mozilla/pdf.js · modifications listées dans `ui_linux/pdfjs/README-PB.md` |
| hls.js 1.7.5 (non modifié, sans le lien vers sa carte de source) | Apache-2.0 | paquets Linux (`ui_linux/hlsjs/`, TV en direct et vidéos) | https://github.com/video-dev/hls.js |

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

## Avatars Nostr

- **Office Portraits** (https://github.com/netvincennes/proappli-avatars) : dessins conçus et dirigés par David J. Chemla (proappli.com), réalisés avec l'aide d'une IA. CC0 1.0, texte dans `data/avatars/LICENSE`.
- **DiceBear 11** (https://www.dicebear.com/) : méthode de calcul des visages, refaite dans `core/avatars.py` et `pbgames.js`. MIT, © Florian Körner, texte dans `data/avatars/LICENSE-DiceBear`.
