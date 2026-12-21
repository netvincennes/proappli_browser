# pdf.js dans Private Browser

Lecteur PDF de Mozilla, version 6.5.438 (build « legacy »), licence Apache 2.0 (voir LICENSE).
Source : https://github.com/mozilla/pdf.js/releases/tag/v6.5.438 (pdfjs-6.5.438-legacy-dist.zip).

Utilisé par la version Linux (WebKitGTK n'affiche pas les PDF) ; la version Windows utilise le lecteur de Qt WebEngine.

Modifications par rapport à l'archive d'origine :
- retirés : fichiers .map, pdf.sandbox.mjs (JavaScript des PDF désactivé), debugger.*, PDF d'exemple,
  toutes les langues sauf fr et en-US (locale/locale.json réduit en conséquence) ;
- web/viewer.html : connect-src limité à 'self' (le lecteur ne contacte aucun site), ajout de pb-config.js ;
- web/pb-config.js : scripts des PDF désactivés, pas de préférences gardées, liens dans un nouvel onglet.
