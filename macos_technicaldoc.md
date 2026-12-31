# Documentation technique — version macOS

Version bêta. Depuis la 0.10.7, même numéro que Linux et Windows : plus de « version d'essai N » (l'essai 8 était la 0.10.6). Branche `macos`, fabriquée par `.github/workflows/macos.yml` (Qt WebEngine, PyInstaller, image `.dmg`).

| | Apple Silicon (M1 et suivants) | Intel |
|---|---|---|
| macOS minimum | 15 | 12 (Monterey) |
| Moteur | PySide6 6.11.3 | PySide6 6.9.3, le dernier compatible avec macOS 12 (moteur web plus ancien) |

## Vérifié sur les machines Mac de GitHub

Ouverture, pages internes, commandes du menu, Trousseau, mots de passe, voix du Mac, liens ouverts par macOS, https,
frappe réelle au clavier, enregistrement d'une vidéo locale en MP4 et MP3, mise à jour (échange, relance, retour à l'ancienne version).

## À vérifier sur un vrai Mac

- Ouverture sur un Mac M1 (sous Monterey, Mac Pro 5,1 : vérifiée le 28 décembre 2026).
- Vidéo, son, micro, caméra, plein écran, trackpad, impression.
- Transcription et enregistrement depuis YouTube : depuis GitHub, les informations reçues sont incomplètes.
- Choix comme navigateur par défaut et comme lecteur PDF (fenêtres de confirmation du système).

## Masqué sur Mac

| Fonction | Raison | Pour l'activer |
|---|---|---|
| Voix Piper (menu Paramètres) | pas de programme Piper prévu pour Mac dans `core/speech.py` | ajouter une version Mac à `_BUILDS` ; en attendant, les voix du Mac sont utilisées |
| Lire un QR depuis une image (Contacts) | aucun décodeur fourni | bibliothèque Vision de macOS, ou décodeur inclus |
| Configurer I2P | réglage enregistré, mais sans effet sur la navigation | relier le moteur au proxy I2P |
| Filtres WebKit | propres à la version Linux ; le blocage Qt se fait à chaque requête | rien à faire |
| Gestes VigiRing | expérimental, Linux seulement | non prévu |

## Limites connues

- **Signature :** l'application n'est ni signée ni notarisée par Apple ; il faut l'autoriser à la première ouverture.
- **Vidéos H.264 et AAC dans les pages :** le moteur Qt ne les lit pas. La télévision et les fichiers de l'utilisateur passent
  par une fenêtre à part ; sur les autres sites, certaines vidéos ne démarrent pas.
- **Vidéos protégées (Netflix, etc.) :** pas de module DRM.
- **Anciens documents `.doc`, `.xls`, `.ppt` :** LibreOffice doit être installé dans Applications.
- **IA intégrée :** le moteur existe pour les deux types de Mac, mais n'a pas encore été essayé sur un vrai Mac.
- **Mise à jour automatique :** prête et testée, mais l'annonce signée `pb-update.json` ne contient pas encore les fichiers Mac.
- **macOS 15 et plus :** le système peut demander l'accès au réseau local ; il ne sert qu'aux appareils et serveurs de l'utilisateur.

## Clavier muet dans l'essai 3 (corrigé dans l'essai 4)

Aucune frappe dans les champs, sur tous les Mac ; la souris marchait. L'ajout de yt-dlp (`console=True`) dans l'application
faisait écrire `LSBackgroundOnly` par PyInstaller : macOS la traitait comme un programme d'arrière-plan, sans Dock ni clavier.
Le fichier `.spec` impose maintenant `False`, et `packaging/macos/test_clavier.sh` tape réellement au clavier à chaque fabrication.
En cas de nouveau problème de saisie : `python packaging/macos/diagnostic_clavier.py ~/Desktop/clavier.txt`.

## Lancer depuis les sources (Mac Intel, macOS 12)

Python 3.12 de python.org, puis :

```
git clone -b macos https://github.com/netvincennes/proappli_browser.git && cd proappli_browser
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-qt.txt "PySide6==6.9.3" "cryptography==48.0.1"
PRIVATE_BROWSER_HOME="$HOME/pb-essai" python -m ui_qt
```

`PRIVATE_BROWSER_HOME` garde l'essai à l'écart du vrai profil.

## Reste à faire, dans l'ordre

1. Corriger ce que trouveront les essais sur de vrais Mac.
2. Compte Apple Developer, signature et notarisation.
3. Fichiers Mac dans l'annonce de mise à jour : types `macos-apple-silicon` et `macos-intel` de `tools/make_update_manifest.py`.
4. Essai de l'IA intégrée, surtout sur les vieux Mac Intel.
5. Lecture des QR, voix Piper, H.264 dans les pages (demande de fabriquer Qt WebEngine soi-même).

## Règle pour la suite

Une fonction qui ne marche pas sur Mac est masquée (`sys.platform == 'darwin'`) et notée ici. `packaging/macos/test_menus.py`
déclenche chaque commande du menu à chaque fabrication et échoue si l'une d'elles plante.
