# Documentation technique — version macOS

Version d'essai. Branche `macos`, fabriquée par `.github/workflows/macos.yml` (Qt WebEngine, PyInstaller, image `.dmg`).

| | Apple Silicon (M1 et suivants) | Intel |
|---|---|---|
| macOS minimum | 15 | 12 (Monterey) |
| Moteur | PySide6 6.11.3 | PySide6 6.9.3, le dernier compatible avec macOS 12 (moteur web plus ancien) |

## Vérifié sur les machines Mac de GitHub

Ouverture, pages internes, commandes du menu, Trousseau, mots de passe, voix du Mac, liens ouverts par macOS, https,
enregistrement d'une vidéo locale en MP4 et MP3, mise à jour (échange, relance, retour à l'ancienne version).

## À vérifier sur un vrai Mac

- Ouverture sous Monterey (Mac Intel) et sur un Mac M1.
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
- **IA locale :** Ollama est à installer séparément.
- **Mise à jour automatique :** prête et testée, mais l'annonce signée `pb-update.json` ne contient pas encore les fichiers Mac.
- **macOS 15 et plus :** le système peut demander l'accès au réseau local ; il ne sert qu'aux appareils et serveurs de l'utilisateur.

## Reste à faire, dans l'ordre

1. Corriger ce que trouveront les essais sur de vrais Mac.
2. Compte Apple Developer, signature et notarisation.
3. Fichiers Mac dans l'annonce de mise à jour : types `macos-apple-silicon` et `macos-intel` de `tools/make_update_manifest.py`.
4. IA locale intégrée, sans Ollama.
5. Lecture des QR, voix Piper, H.264 dans les pages (demande de fabriquer Qt WebEngine soi-même).

## Règle pour la suite

Une fonction qui ne marche pas sur Mac est masquée (`sys.platform == 'darwin'`) et notée ici. `packaging/macos/test_menus.py`
déclenche chaque commande du menu à chaque fabrication et échoue si l'une d'elles plante.
