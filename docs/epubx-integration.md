# Intégrer EPUBX dans Private Browser — `pb://books`

**Document de préparation — 2 janvier 2027 (rév. 2 : bundle `epubx-reader` 1.1.0 avec
position CFI) — aucune modification de code n'est encore faite.**
Il décrit comment intégrer le format **EPUBX** (livre EPUB chiffré pour un compte Nostr) dans
la partie lecture et gestion des livres de Proappli Private Browser (`pb://books`).

Références :

- Spécification : <https://github.com/netvincennes/epubx/blob/main/spec/epubx-v1.md>
- Vecteurs de test : <https://github.com/netvincennes/epubx/blob/main/spec/vectors.json>
- Bibliothèques : [`epubx`](https://github.com/netvincennes/epubx/tree/main/packages/core),
  [`epubx-reader`](https://github.com/netvincennes/epubx/tree/main/packages/reader),
  [`epubx-cli`](https://github.com/netvincennes/epubx/tree/main/packages/cli)
- Exemple de lecteur (démo) : <https://netvincennes.github.io/epubx/examples/reader/>
- Guide générique d'intégration : [`docs/integration.md`](https://github.com/netvincennes/epubx/blob/main/docs/integration.md)

Les numéros de ligne cités correspondent à l'état du dépôt `private-browser` **0.10.14**
(`main`, commit `1013721`) ; ils peuvent bouger. Se repérer avec les noms de fonctions.

---

## 0. Brief pour l'implémenteur (Claude Code)

**Mission.** Intégrer la lecture et la gestion des fichiers `.epubx` dans `pb://books` de ce
dépôt, en suivant ce document. Le dépôt `netvincennes/epubx` (spécification + bibliothèques +
exemple testé) est prêt et **ne doit pas être modifié ici** : le bundle à embarquer est
`packages/reader/dist/epubx-reader.global.js` **v1.1.0** (local :
`/home/moi/my_projects/epubx/packages/reader/dist/epubx-reader.global.js`, ou GitHub raw).
Si un bug bloquant y est découvert, le signaler au lieu de forker.

**Ordre de travail.**

1. Lire ce document en entier, puis les fichiers cités (§ 3 et § 6). Repérer les points
   d'entrée par leurs noms (`Library.sync`, `add_file`, `render_books_page`, `_render_reader`,
   `_books_html`, `_books_action`, `_ui_pick_book`, `books_open_target`, `pb_sign_internal_html`).
2. **Lot 0 — spikes, avant d'écrire la page lecteur** : vérifier dans WebKitGTK *et* Qt
   WebEngine (a) `window.isSecureContext && !!(crypto && crypto.subtle)` sur une page
   `pb://books` générée par `_books_html`, (b) que epub.js s'affiche (couverture, images,
   iframe, sommaire) avec la CSP proposée au § 6.3 b, (c) le temps d'ouverture et la mémoire
   pour des `.epubx` de 0,5 Mo, 5 Mo et 15 Mo. **Rendre compte de ces trois résultats avant
   de continuer.** Si `crypto.subtle` manque en GTK, s'arrêter et proposer une des solutions
   du § 5.1 (schéma sécurisé ou repli crypto pur JS) — ne pas improviser un déchiffrement
   Python.
3. Lots 1 à 3 du § 9 (bibliothèque → page lecteur → finitions), avec les tests du § 8.
4. Mettre à jour `CHANGELOG.md` et la doc technique (`browser_technicaldoc.md`) en même temps
   que le code.

**Règles absolues.**

- Le `nsec` ne quitte **jamais** la page : ni vers Python, ni dans une URL ou une action
  `pb://action/…`, ni dans `library.json`, un journal, `_internal_uri` ou un message d'erreur.
- L'EPUB en clair n'est **jamais** écrit sur disque ni conservé après la fermeture de la page.
- La CSP de la page lecteur garde `default-src 'none'` : aucune requête réseau, aucune
  ressource externe ; le bundle EPUBX est un fichier versionné du dépôt (pas de CDN).
- Ne pas casser les livres existants (EPUB, TXT, HTML), le mode privé, ni les fonctions de la
  bibliothèque. Modifications ciblées ; ne pas toucher aux fichiers sans rapport ; ne pas
  committer `bin/`, `favicons/`, `updates.json`.
- Actions internes : garder le préfixe `pb://action/` **littéral dans le HTML initial** (il
  est signé par `pb_sign_internal_html`), comme `R.act = 'pb://action/book-'` dans
  `READER_JS` ; ne jamais construire `'pb://action/'` dynamiquement.
- `<epubx-reader>` : ne pas appeler `unlock` sur un élément `hidden` ; utiliser `err.code`
  pour traduire les erreurs (les messages de la bibliothèque sont en français) ; le composant
  gère sommaire, pages, thèmes, taille du texte, clavier et reprise `{ cfi }`.
- Style : suivre le code existant (`tr(fr, en)`, `esc()`, fonctions de `BooksMixin`), pas de
  nouvelle dépendance Python.

**Fini quand (lots 1–3).**

- [ ] Un `.epubx` s'ajoute (bouton « Ajouter un fichier », dépôt dans `books/`, double-clic
      système), s'affiche dans « Mes livres » avec cadenas et `npub` destinataire, se range
      dans un dossier, se déplace, se supprime, s'exporte à l'identique.
- [ ] `pb://books?read=<id>` sur un `.epubx` montre titre, auteur, destinataire et le champ
      `nsec` masqué ; mauvaise clé → message avec le `npub` attendu ; `nsec` invalide →
      message dédié ; fichier altéré → échec propre sans plantage.
- [ ] Bonne clé → lecture (sommaire, pages, thèmes, taille du texte), champ clé vidé ;
      « Fermer » → retour à la bibliothèque ; rouvrir → reprise à la position enregistrée.
- [ ] Parcours vérifiés en GTK **et** en Qt ; aucune requête réseau ; tests Python ajoutés et
      verts ; `CHANGELOG.md` et `browser_technicaldoc.md` à jour.

---

## 1. En bref

- Un fichier `.epubx` est un **EPUB chiffré** pour le `npub` d'un acheteur. Sans son `nsec`, il
  est illisible ; avec, il se déchiffre en local et donne un EPUB ordinaire.
- **Côté bibliothèque (Python)** : Private Browser ne déchiffre pas les `.epubx`. Il les range,
  les liste, affiche leurs métadonnées publiques (titre, auteur, destinataire, date), les
  déplace, les supprime, les exporte tels quels — comme n'importe quel livre, avec un cadenas.
- **Côté lecture (page interne `pb://books?read=…`)** : pour un `.epubx`, la page embarque le
  composant `<epubx-reader>` (bibliothèque `epubx-reader.global.js`, ~390 Ko, avec la sienne de
  chiffrement `epubx` et epub.js). L'utilisateur **tape la clé de l'acheteur** (`nsec1…`) dans
  la page ; le déchiffrement et l'affichage ont lieu dans le moteur de rendu. **La clé ne part
  jamais vers Python, ni dans une URL, ni dans `library.json`.** L'EPUB en clair n'est jamais
  écrit sur disque.
- **Ce qui ne marche pas encore pour les `.epubx`** dans cette première étape : lecture à voix
  haute Piper, « tout le livre dans le Carnet IA », impression, export TXT/HTML. Ces fonctions
  s'appuient sur le pipeline serveur `EpubBook` (chapitres convertis en HTML côté Python). Elles
  demandent une étape ultérieure (voir § 5.2 et § 10).

---

## 2. Briques EPUBX disponibles

| Brique | Fichier | Taille | Rôle |
|---|---|---:|---|
| Liseuse complète | `packages/reader/dist/epubx-reader.global.js` | ~399 Ko minifié | `epubx` + epub.js 0.3.93 + JSZip 3.10.1 + composant `<epubx-reader>` **v1.1.0** (position CFI exposée et reprise via `{ cfi }`) ; un seul script classique à inliner. |
| Cœur seul | `packages/core/dist/epubx.global.js` | ~13 Ko | `window.EpubX` : `inspectEpubx`, `decryptEpub`, `parseEpubx`… (inutile dans la page lecteur si l'on utilise `<epubx-reader>`). |
| Spécification | `spec/epubx-v1.md` | — | Format, en-tête, crypto, erreurs. |
| Vecteurs | `spec/vectors.json` | 23 Ko | 2 valides + 12 invalides, générés indépendamment. |
| Exemple | `examples/reader/` | — | Page de référence (lecteur + formulaire de clé dans un slot). |
| CLI | `packages/cli/dist/cli.mjs` | — | `epubx keygen/encrypt/inspect/decrypt` (tests, support). |

Le bundle `epubx-reader.global.js` a été vérifié : il ne contient ni `</script`, ni
`pb://action/` (utile, car Private Browser signe les actions internes par substitution de texte
dans le HTML au chargement — § 4.6). Il contient en revanche `<!--` dans une chaîne de code
(analyseur HTML de DOMPurify), sans conséquence pour le parseur `<script>` tant qu'il n'y a pas
de `</script`.

### API du composant (rappel)

```js
const reader = document.querySelector('epubx-reader');
await reader.openBytes(name, bytes);          // état « locked » : titre, auteur, npub, slot unlock
await reader.unlock(nsec);                    // déchiffre et affiche ; rejette une EpubxError sinon
reader.addEventListener('epubx:relocated', (e) => { /* e.detail = { href, label, percentage, index } */ });
reader.addEventListener('epubx:unlocked', (e) => { /* e.detail = { header, title, author, name } */ });
reader.addEventListener('epubx:closed', () => { /* … */ });
```

Codes d'erreur utiles pour les traductions : `NOT_RECIPIENT`, `INVALID_KEY`, `DECRYPT_FAILED`,
`NOT_EPUB`, `BAD_FORMAT`, `TRUNCATED`, `UNSUPPORTED_VERSION`, `RENDER_FAILED`. Les messages de
la bibliothèque sont en français ; la page peut les remplacer par un message localisé à partir
du code (`err.code`).

---

## 3. État des lieux de `pb://books` (0.10.14)

| Sujet | Fait actuel | Fichier / repère |
|---|---|---|
| Page | `pb://books` est intercepté dans `Tab.load` (GTK) et via `books` dans `ui_qt/app.py` ; le HTML est construit par `BooksMixin.render_books_page` puis chargé par `load_html(html, None)` en GTK. En Qt, `pb://` est un schéma enregistré `SecureScheme \| LocalAccessAllowed \| ContentSecurityPolicyIgnored` et les pages sont servies par `PbSchemeHandler`. | `ui_linux/app.py:1244`, `ui_linux/books_ui.py:210-224`, `ui_qt/app.py:677-718`, `ui_qt/app.py:1913-1918` |
| Code partagé GTK/Qt | Toute la logique de `pb://books` est dans `BooksMixin` (`ui_linux/books_ui.py`) ; `ui_qt/app.py` réutilise `render_books_page` et les actions via un adaptateur `gi_stub` (GLib → QTimer). **Modifier `ui_linux/books_ui.py` suffit pour les deux moteurs**, mais il faut tester les deux. | `ui_qt/app.py:634`, `ui_qt/gi_stub.py` |
| Pages | `_books_html(lang, title, body, script, extra_css='', csp='')` assemble le HTML : `<meta http-equiv="Content-Security-Policy">` (par défaut `default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'`), CSS inline, script inline, `JS_COMMON`. Le paramètre `csp` permet de remplacer la CSP pour une page. | `ui_linux/books_ui.py:758-773` |
| Bibliothèque | `Library` dans `core/books.py` : dossier `…/books`, index `library.json` (schéma 1), formats `BOOK_SUFFIXES = ('.epub', '.txt', '.html', '.htm', '.xhtml')`. `sync()` scanne le dossier, `add_file()` copie un fichier importé, `open_book()` renvoie `EpubBook`, `PlainBook` ou `HtmlBook`. | `core/books.py:39`, `:567-860`, `:497-516` |
| Livres | Un item de `library.json` : `id`, `file`, `title`, `author`, `lang`, `chapters`, `size`, `sha256`, `pos: [ch, p]`, `folder`, `favorite`, `added`, `source`, `ref`, `page`. | `core/books.py:724-731` (création dans `sync`), `:800-807` (`add_file`) |
| Lecture | `render_books_page` → `lib.open(it)` → `_render_reader` : chapitres convertis en HTML côté Python (`EpubBook`), liens `pb://books?read=<id>&ch=<n>`, position `it['pos']` enregistrée par l'action `book-pos`, voix Piper, panneau IA, impression. | `ui_linux/books_ui.py:913-974`, `:687` |
| Actions | Les boutons naviguent vers `pb://action/book-*` ; au chargement, `pb_sign_internal_html` (GTK `ui_linux/app.py:122-130`, aussi utilisé par Qt `ui_qt/app.py:118`) remplace `pb://action/` par `pb://action/<jeton secret>/` dans tout le HTML. Le JS de lecture s'appuie sur un préfixe déjà signé : `R.act = 'pb://action/book-'` puis `location.href = R.act + action + '?…'`. | `ui_linux/app.py:122-130`, `ui_linux/app.py:391-400`, `ui_linux/books_ui.py:146`, `:210-240` |
| Ajout de fichier | `book-import` → `_ui_pick_book(False, …)` (filtre `*.epub *.txt *.html *.htm *.xhtml` en GTK et Qt) → `lib.add_file(path)`. | `ui_linux/books_ui.py:640-645`, `ui_linux/app.py:13971-13989`, `ui_qt/app.py:470-477` |
| Ouverture système | Double-clic sur un `.epub` → `books_open_target(url)` (ajout à la bibliothèque + onglet `pb://books?read=…`). | `ui_linux/books_ui.py:431-444` |
| Mode privé | `private_refused()` bloque `book-get`, `book-fav`, `book-import`, `book-fetch` ; la lecture des livres locaux reste possible. | `ui_linux/books_ui.py:605-607` |
| Identité Nostr | Le navigateur a déjà des clés Nostr locales (`core/nostr_nip.py` : `nip19_decode`, `privhex_from_nsec`, `pubhex_from_npub`, `ensure_nostr_keys` ; `window.nostr` NIP-07 injecté par `install_nostr_scripts`). | `core/nostr_nip.py`, `ui_linux/app.py:876`, `core/nostr.py:379-430` |
| Crypto Python | `cryptography` 41.0.7 est installé (AES-GCM, HKDF disponibles) ; `core/nostr_nip.py` contient déjà secp256k1 en Python pur. **Non nécessaire pour l'option recommandée.** | — |

---

## 4. Architecture recommandée

### 4.1 Option A (recommandée pour la première intégration) : tout en JavaScript dans la page

```
┌─────────────────────────┐        ┌──────────────────────────────────────────────────────┐
│ Python (pb://books)     │        │ Page interne « lecteur EPUBX » (moteur de rendu)     │
│                         │        │                                                      │
│ Library : fichier       │  HTML  │  <epubx-reader> + bundle epubx-reader.global.js      │
│   livre.epubx (chiffré) │───────▶│  + octets .epubx en base64 (chiffrés) dans la page   │
│   titre, auteur, npub   │        │                                                      │
│   (en-tête public)      │        │  L'utilisateur tape le nsec                          │
│                         │        │        │                                             │
│ library.json :          │        │        ▼                                             │
│   pos / epubx_pos (CFI) │◀───────│  decryptEpub (WebCrypto) → epub.js dans une iframe   │
│                         │ action │  roue, sommaire, thèmes, progression                 │
└─────────────────────────┘  signée└──────────────────────────────────────────────────────┘
                                          nsec et EPUB en clair : jamais hors de la page
```

- **Python ne voit jamais le `nsec` ni l'EPUB en clair.** Il ne lit que l'en-tête public du
  `.epubx` (titre, auteur, destinataire, date) pour la bibliothèque.
- La page est autonome : le bundle JS est inline (pas de ressource externe, CSP réseau
  `default-src 'none'` conservée autant que possible), les octets chiffrés sont embarqués en
  base64 dans un `<script type="application/json">`.
- L'utilisateur retrouve les fonctions de la liseuse EPUBX : sommaire, pages précédente/suivante
  (boutons, flèches), thèmes clair/sépia/nuit, taille du texte, position de lecture mémorisée.
- Le fichier `.epubx` reste le fichier d'origine dans la bibliothèque : le copier, le déplacer,
  le supprimer ou le sauvegarder ne change rien au chiffrement.

### 4.2 Options écartées ou reportées

| Option | Principe | Pour | Contre | Verdict |
|---|---|---|---|---|
| **B — déchiffrement Python** | Formulaire de clé → `post`/action → Python déchiffre (cryptography + secp256k1 de `nostr_nip.py`) → cache temporaire → `EpubBook` existant | Réutilise tout le pipeline (TTS Piper, IA, impression, export, chapitres) | Le `nsec` transite dans une requête/URL ou un cache Python ; il faudrait un POST ou un canal JS→Python sûr ; l'EPUB en clair touche le disque ou la mémoire Python ; nouvelle implémentation crypto à maintenir côté Python | Non pour v1 ; à étudier pour la parité TTS/IA/impression |
| **C — JS déchiffre, Python affiche** | Le JS déchiffre puis renvoie l'EPUB en clair à Python | Meilleur des deux mondes à terme | Aucun canal JS→Python binaire simple aujourd'hui (les actions sont des GET texte) ; il faudrait un pont (schéma dédié, fichier temporaire, etc.) | Plus tard, si la parité des fonctions est demandée |

### 4.3 Parcours utilisateur cible

1. **Ajouter** : bouton « Ajouter un fichier » (filtre `*.epubx` ajouté) ou dépôt du fichier
   dans le dossier `books` → `sync()` le découvre ; le titre et l'auteur viennent de l'en-tête.
2. **Mes livres** : le livre apparaît avec un cadenas et la mention « chiffré pour
   `npub1…` » (npub tronqué ou complet au survol) ; les actions habituelles (dossier, favori,
   supprimer, copier le fichier `.epubx`) fonctionnent. L'action Lire ouvre
   `pb://books?read=<id>`.
3. **Page de lecture** : état verrouillé → titre, auteur, destinataire, champ `nsec` masqué
   (bouton Afficher), bouton « Déchiffrer et lire ». En cas d'erreur : message clair (mauvaise
   clé avec le `npub` attendu, clé invalide, fichier altéré). En cas de succès : livre affiché,
   message « déchiffré dans votre navigateur », lecture, position mémorisée.
4. **Fermer / Mes livres** : le livre se referme, la clé et le EPUB en clair sont oubliés ;
   `pb://books` se réaffiche. Rouvrir redemande la clé (pas de mémorisation du `nsec` en v1) et
   reprend à la position enregistrée.

---

## 5. Points à vérifier avant de coder (spikes)

### 5.1 WebCrypto dans les deux moteurs — **point bloquant n° 1**

`epubx` utilise `crypto.subtle` (HKDF-SHA256, AES-256-GCM), qui n'existe qu'en **contexte
sécurisé**.

- **Qt** : le schéma `pb://` est enregistré avec `QWebEngineUrlScheme.Flag.SecureScheme`
  (`ui_qt/app.py:1913-1918`) → `window.isSecureContext` devrait être vrai et `crypto.subtle`
  disponible. **À confirmer.**
- **GTK** : `tab.webview.load_html(html, None)` (WebKitGTK) donne une origine opaque
  (`null`/`about:blank`). Le statut de contexte sécurisé est incertain selon les versions de
  WebKitGTK. **À tester en premier.**

Sonde à exécuter dans une page `pb://books` générée par `_books_html` (ou une page de test
`load_html`) :

```html
<script>
  document.title = JSON.stringify({
    secure: window.isSecureContext,
    subtle: !!(window.crypto && window.crypto.subtle),
    random: !!(window.crypto && window.crypto.getRandomValues),
    origin: location.origin, href: location.href
  });
</script>
```

Résultats et solutions de repli, par ordre de préférence :

1. **`crypto.subtle` disponible** (attendu en Qt, possible en GTK) → rien à faire, l'option A
   fonctionne telle quelle.
2. **GTK sans `crypto.subtle`** :
   - a) Servir la page lecteur par un **schéma sécurisé** : enregistrer un schéma personnalisé
     (`pbx://` ou dériver des URL `pb://books/…`) via `webkit_web_context_register_uri_scheme`
     avec `webkit_security_manager_register_uri_scheme_as_secure`, ou charger la page avec une
     `base_uri` locale ; vérifier que `load_html` signe toujours les actions. C'est la solution
     la plus propre mais elle touche au chargement des onglets GTK.
   - b) **Repli cryptographique pur JS** : ajouter à `epubx` un backend sans WebCrypto pour
     HKDF/SHA-256/AES-GCM (par exemple `@noble/hashes` + `@noble/ciphers`, déjà bien éprouvés,
     ou une implémentation embarquée). Le format ne change pas ; le déchiffrement d'un livre de
     quelques Mo reste acceptable en JS. Le bundle lecteur grossit un peu (~+50 Ko).
   - c) Déchiffrement Python (option B) uniquement pour GTK : à éviter (deux chemins de clé).
3. **Ne pas** contourner en désactivant les protections du moteur.

### 5.2 CSP WebKitGTK et epub.js — **point bloquant n° 2**

La page de lecture par défaut a une CSP stricte :
`default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'`.
Pour la page EPUBX, il faut prévoir a minima :

```
default-src 'none';
img-src data: blob:;
style-src 'unsafe-inline';
script-src 'unsafe-inline';
frame-src blob: data:;
font-src data: blob:;
media-src data: blob:;
```

- epub.js crée une **iframe `srcdoc`** (elle hérite de la CSP de la page) et remplace les images
  des chapitres par des URL `blob:` ; d'où `frame-src` et `img-src blob:`.
- En Qt, `ContentSecurityPolicyIgnored` est activé pour `pb://` : la meta CSP ne devrait pas
  bloquer, mais il faut vérifier que les images de couverture et le rendu sont corrects.
- **Lien externe dans un EPUB** : par défaut un clic dans l'iframe peut naviguer dans
  l'iframe ou la page. Les navigateurs internes ouvrent les liens externes dans un nouvel
  onglet ; il faut vérifier ce comportement pour `epub.js` et, au besoin, intercepter les clics
  de liens (`href` http/https) pour ouvrir un onglet au lieu de naviguer dans la page interne.
- `default-src 'none'` reste souhaitable : aucune requête réseau ne doit partir de la page
  lecteur. Si epub.js tente un jour une requête, la CSP la bloquera (c'est voulu).

### 5.3 Taille de la page et des fichiers

- Bundle lecteur : **~399 Ko** (epub.js + JSZip + epubx-reader) ; à inliner une fois.
- Le `.epubx` est embarqué en base64 : **1,33 ×** sa taille (un livre de 2 Mo → ~2,7 Mo de
  HTML). `load_html` avec plusieurs Mo de HTML est à mesurer (temps d'ouverture, mémoire).
- Proposition v1 : **limite indicative 16 Mo** par `.epubx` (≈ 21 Mo de base64) avec un message
  clair au-delà. La plupart des EPUB font moins de 5 Mo. Si le besoin dépasse, prévoir un
  schéma de service du fichier (handler qui répond aux octets, en Qt via `PbSchemeHandler`, en
  GTK via un schéma enregistré) pour éviter le base64.
- Ne pas concaténer le bundle dans chaque page si un cache JS est possible ; en l'état, la page
  lecteur d'un `.epubx` est la seule à l'embarquer (~400 Ko + livre). `load_html` recrée la
  page à chaque ouverture ; c'est acceptable pour des livres de taille courante.

### 5.4 Échappement et signature des actions

- Le HTML de la page lecteur contient le bundle et du JSON. Vérifier après chaque mise à jour
  du bundle : absence de `</script` et de `pb://action/` (sinon les remplacements de
  `pb_sign_internal_html` ou le parseur HTML cassent le script).
- Le JSON de configuration doit être inséré dans `<script type="application/json" id="epubx-cfg">`
  avec `json.dumps(...).replace('</', '<\\/')` (même précaution que `_books_push`).
- Pour enregistrer la position, réutiliser le mécanisme existant : le préfixe signé
  `R.act = 'pb://action/book-'` est présent dans le HTML et remplacé par
  `pb://action/<jeton>/book-` au chargement ; le JS concatène ensuite `epubx-pos?id=…`.
  **Ne pas construire `'pb://action/'` dynamiquement dans le JS** (non signé → refusé).

### 5.5 Identité Nostr du navigateur (option)

`Private Browser` stocke déjà une identité Nostr locale. Deux niveaux possibles :

- **v1** : l'utilisateur colle le `nsec` de l'acheteur (comme dans la démo). Rien de plus.
- **v2 (option)** : bouton « Utiliser mon compte Nostr » si `it['recipient']` correspond au
  `npub` du profil actif. La clé ne doit être injectée que dans cette page interne (jamais dans
  les pages web ordinaires), idéalement après confirmation explicite, et jamais journalisée.
  À décider plus tard ; ne pas bloquer la v1 là-dessus.

### 5.6 i18n

`EpubxReader` et `EpubX` sont en français. Pour la version anglaise (`lang == 'en'`), la page
doit traduire ses propres libellés et peut mapper `err.code` vers des messages localisés
(`NOT_RECIPIENT`, `INVALID_KEY`, `DECRYPT_FAILED`, `NOT_EPUB`, `BAD_FORMAT`, `TRUNCATED`,
`UNSUPPORTED_VERSION`, `RENDER_FAILED`). Les libellés internes du composant (Sommaire,
Fermer, Clair/Sépia/Nuit…) sont en français pour l'instant : acceptable en v1, à passer en
paramètres/attributs plus tard si la version anglaise doit être complète.

---

## 6. Travaux détaillés

### 6.1 `core/epubx.py` (nouveau) — lecture seule de l'en-tête, sans crypto

But : donner à la bibliothèque Python les métadonnées publiques d'un `.epubx` et refuser un
fichier manifestement invalide. **Aucun déchiffrement.**

```python
"""En-tête public des fichiers EPUBX v1 (lecture seule, sans cryptographie).
Spécification : https://github.com/netvincennes/epubx/blob/main/spec/epubx-v1.md § 3-4."""

MAGIC = b'EPUBX1\r\n'
MAX_HEADER = 65536

class EpubxError(ValueError):
    pass

def read_header(path_or_bytes) -> dict:
    """Valide la signature, la longueur, le JSON et les champs obligatoires.
    Renvoie {'title', 'author', 'recipient', 'recipient_pubkey', 'created_at',
             'ephemeral_pubkey', 'nonce', 'header_len', 'cipher_len'}.
    Lève EpubxError('Ce fichier .epubx est altéré ou invalide.') sinon."""
    ...
```

Contrôles (spec § 4.2) :

1. 8 premiers octets = `EPUBX1\r\n` ; `L = uint32 BE` ; `2 ≤ L ≤ 65536` ;
   `taille ≥ 12 + L + 16`.
2. `json.loads(octets[:L].decode('utf-8'))` est un objet ;
   `format == 'epubx'`, `version == 1`, `alg == 'AES-256-GCM'`, `kdf == 'HKDF-SHA256'`,
   `curve == 'secp256k1'`.
3. `recipient` est un `npub` bech32 valide (réutiliser `core/nostr_nip.py` :
   `nip19_decode` / `pubhex_from_npub`) ; `recipient_pubkey` = 64 hex minuscules = clé publique
   décodée (cohérence `npub` ↔ hex).
4. `ephemeral_pubkey` = 66 hex minuscules commençant par `02`/`03` ; `nonce` = base64 canonique
   de 12 octets (16 caractères, `base64.b64decode(..., validate=True)` puis ré-encodage égal).
5. `title` / `author` / `created_at` : chaînes si présents (sinon ignorer).
6. Ne jamais interpréter `title`/`author` comme du HTML (l'affichage passe par `esc()`).

Tests : `tests/test_epubx.py` — vecteurs `spec/vectors.json` (valides → en-tête attendu ;
invalides → `EpubxError`) + fichier tronqué, en-tête trop grand, non-ASCII, etc. Copier
`vectors.json` dans `tests/` ou le lire depuis un chemin local (pas de téléchargement au test).

### 6.2 `core/books.py` — reconnaître et ranger les `.epubx`

| Endroit | Modification |
|---|---|
| `BOOK_SUFFIXES` (l. 39) | Ajouter `'.epubx'`. |
| `open_book(path)` (l. 497) | Si `path.suffix.lower() == '.epubx'` : renvoyer un petit objet `EpubxBook` (ou traiter en amont) avec `title`, `author`, `lang=''`, `count=1`, `toc=[]`, et une méthode `chapter()` qui lève `BookError('Livre EPUBX chiffré : ouvrez-le avec « Lire ».')` pour ne jamais tenter de le lire comme un ZIP. |
| Nouvelle fonction `_epubx_item(p)` | `read_header` → `{'title': h.title or p.stem, 'author': h.author or '', 'lang': '', 'chapters': 1, 'format': 'epubx', 'recipient': h.recipient, 'epubx_created': h.created_at}`. |
| `Library.sync()` (l. 684) | Dans la boucle `fresh` : si suffixe `.epubx`, utiliser `_epubx_item` au lieu de `open_book`/`book.chapter(0)` ; `size`, `sha256` inchangés. Un `.epubx` altéré est ignoré (`_bad`) avec un message en console, sans planter. |
| `Library.add_file()` (l. 779) | Si suffixe `.epubx` : valider avec `read_header`, `suffix = 'epubx'`, remplir `title`, `author`, `format`, `recipient`, `chapters=1`, copier le fichier tel quel. `FileExists`/doublon par `sha256` inchangé. |
| `Library.file()` (l. 643) | La regex historique `[0-9a-f]{32}\.(epub\|txt\|html)` n'a pas besoin d'epubx (nouveaux fichiers nommés `Titre.epubx` chez l'utilisateur) ; vérifier juste que `endswith(BOOK_SUFFIXES)` couvre `.epubx`. |
| `Library._target()` | Rien à changer : `suffix='epubx'` donne `Titre.epubx`. |
| `Library.move()`, `remove()`, `copy_into()` | Fonctionnent tels quels (le fichier suit, la copie préserve les champs `format`, `recipient`, `epubx_pos`). |
| Actions (books_ui.py) | Ajouter `book-epubx-pos` : `it['epubx_pos'] = _q(qs, 'cfi')[:400]`, `it['epubx_pct'] = ...` (0–100), `lib.save()`, pas de rechargement. Ne pas toucher `it['pos']` (réservé aux livres à chapitres). |
| Export | Dans `_books_row`, pour un `.epubx` : ne proposer que « Copier le fichier EPUBX » (action `book-export&as=epubx` écrivant les octets d'origine) ; masquer TXT/HTML et le bouton IA (voir § 6.4). |

`copy_into` / synchronisation USB : RAS, les champs supplémentaires du dict sont recopiés.

### 6.3 `ui_linux/books_ui.py` — page de lecture EPUBX

**a) Aiguillage.** Dans `render_books_page` :

```python
it = lib.get(_q(query, 'read'))
if it is not None:
    if str(it.get('file') or '').lower().endswith('.epubx'):
        return self._render_epubx_reader(lang, it, query)
    try:
        return self._render_reader(lang, it, query)
    ...
```

**b) Gabarit de la page.** Construire avec `_books_html` en passant une CSP dédiée :

```python
EPUBX_CSP = ("default-src 'none'; img-src data: blob:; style-src 'unsafe-inline'; "
             "script-src 'unsafe-inline'; frame-src blob: data:; font-src data: blob:; "
             "media-src data: blob:;")
```

Le corps HTML reprend les éléments de `pb://books` (lien « Mes livres », titre, auteur,
mention « Chiffré pour npub1… ») puis :

```html
<epubx-reader id="reader" hidden>
  <form slot="unlock" id="epubx-form" novalidate>
    <label for="epubx-nsec">Clé privée de l'acheteur (nsec1…)</label>
    <div class="epubx-keyrow">
      <input id="epubx-nsec" type="password" autocomplete="off" spellcheck="false" placeholder="nsec1…">
      <button type="button" id="epubx-eye" class="btn">Afficher</button>
    </div>
    <p id="epubx-error" class="note" role="alert" hidden></p>
    <button type="submit" id="epubx-go" class="btn main">Déchiffrer et lire</button>
    <p class="note">La clé reste dans cette page. Le déchiffrement a lieu dans votre navigateur ;
    le livre en clair n'est jamais enregistré.</p>
  </form>
</epubx-reader>
```

Le script de la page = **bundle EPUBX** (lu depuis un fichier du dépôt, voir § 6.3 d) +
`EPUBX_JS` (colle ci-dessous) + configuration JSON.

**c) Colle JavaScript (ordre : config → bundle → colle).** La config est dans
`<script type="application/json" id="epubx-cfg">` :

```json
{ "id": "<id du livre>", "name": "Titre.epubx", "fileB64": "<octets .epubx en base64>",
  "pos": "<CFI éventuel>", "act": "pb://action/book-", "maxBytes": 16777216,
  "t": { "errRecipient": "…", "errKey": "…", "errAuth": "…", "errGeneric": "…" } }
```

```js
(function () {
  var cfg = JSON.parse(document.getElementById('epubx-cfg').textContent);
  var reader = document.getElementById('reader');
  var form = document.getElementById('epubx-form');
  var input = document.getElementById('epubx-nsec');
  var errBox = document.getElementById('epubx-error');
  var go = document.getElementById('epubx-go');
  function showError(msg) { errBox.textContent = msg; errBox.hidden = false; }
  function hideError() { errBox.hidden = true; errBox.textContent = ''; }

  // 1. Décoder les octets chiffrés (base64 → Uint8Array) et passer à l'état verrouillé
  var bin = atob(cfg.fileB64), bytes = new Uint8Array(bin.length);
  for (var i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  cfg.fileB64 = null;
  reader.hidden = false;
  reader.openBytes(cfg.name, bytes).catch(function () {
    showError(cfg.t.errGeneric);           // en-tête refusé (fichier altéré)
  });

  // 2. Message selon le code d'erreur (les messages de la bibliothèque sont en français)
  function message(err) {
    switch (err && err.code) {
      case 'NOT_RECIPIENT': return cfg.t.errRecipient;   // contient déjà le npub attendu
      case 'INVALID_KEY': return cfg.t.errKey;
      case 'DECRYPT_FAILED': return cfg.t.errAuth;
      case 'NOT_EPUB': case 'RENDER_FAILED': return cfg.t.errGeneric;
      default: return (err && err.message) || cfg.t.errGeneric;
    }
  }

  // 3. Saisie de la clé : rien n'est envoyé à Python
  document.getElementById('epubx-eye').addEventListener('click', function () {
    var show = input.type === 'password';
    input.type = show ? 'text' : 'password';
    this.textContent = show ? 'Masquer' : 'Afficher';
  });
  input.addEventListener('input', hideError);
  form.addEventListener('submit', function (e) {
    e.preventDefault();
    var key = input.value.trim();
    if (!key) { showError(cfg.t.errKey); input.focus(); return; }
    go.disabled = true; go.classList.add('busy'); hideError();
    reader.unlock(key, { cfi: cfg.pos || undefined }).then(function () {
      input.value = '';                      // la clé ne reste pas dans le champ
      // reprise à la position enregistrée gérée par le composant (cfi ci-dessus)
    }).catch(function (err) {
      if (err && err.code !== 'RENDER_FAILED') showError(message(err));
    }).then(function () { go.disabled = false; go.classList.remove('busy'); });
  });

  // 4. Position de lecture (CFI epub.js) : action interne signée, au plus toutes les 3 s
  var pending = null, lastSent = 0;
  function flushPos() {
    if (!pending) return;
    lastSent = Date.now();
    var p = pending; pending = null;
    location.href = cfg.act + 'epubx-pos?id=' + encodeURIComponent(cfg.id) +
      '&cfi=' + encodeURIComponent(p.cfi) + '&pct=' + Math.round((p.percentage || 0) * 100);
  }
  reader.addEventListener('epubx:relocated', function (e) {
    if (!e.detail || !e.detail.cfi) return;   // cfi fourni par epubx-reader ≥ 1.1.0 (§ 6.3 d)
    pending = { cfi: e.detail.cfi, percentage: e.detail.percentage };
    if (Date.now() - lastSent > 3000) flushPos();
  });
  setInterval(flushPos, 5000);                // au plus une action toutes les 3 à 5 s
})();
```

**d) Position de lecture (CFI).** C'est déjà prévu dans **`epubx-reader` 1.1.0** (dépôt
`netvincennes/epubx`, commit `9fbd699`) :

- `epubx:relocated` fournit `detail.cfi` (`loc.start.cfi`, CFI epub.js) en plus de `href`,
  `label`, `percentage`, `index` ;
- `unlock(key, { cfi })` et `openBytes(name, bytes, { key, cfi })` acceptent une position de
  reprise ; un CFI invalide ne bloque pas l'ouverture (repli sur le début) ;
- **le composant doit être visible** (ne pas appeler `unlock` sur un élément `hidden` ou
  `display:none`) : c'est le cas dans notre page, où `<epubx-reader>` n'est affiché qu'une
  fois `openBytes` réussi.

Côté colle JS, l'enregistrement se fait par navigation d'action (comme `pos()` dans
`READER_JS`, `ui_linux/books_ui.py:146`), avec un report d'au plus 3 secondes pour ne pas
déclencher une action à chaque page tournée :

```js
var pendingCfi = null, lastSent = 0;
function savePos(cfi, pct) {
  pendingCfi = { cfi: cfi, pct: pct };
  if (Date.now() - lastSent > 3000) {
    lastSent = Date.now();
    var p = pendingCfi; pendingCfi = null;
    location.href = cfg.act + 'epubx-pos?id=' + encodeURIComponent(cfg.id) +
      '&cfi=' + encodeURIComponent(p.cfi) + '&pct=' + Math.round(p.pct * 100);
  }
}
reader.addEventListener('epubx:relocated', function (e) {
  if (e.detail && e.detail.cfi) savePos(e.detail.cfi, e.detail.percentage || 0);
});
setInterval(function () { if (pendingCfi) savePos(pendingCfi.cfi, pendingCfi.pct); }, 5000);
```

Action Python :

```python
elif action == 'book-epubx-pos':
    it['epubx_pos'] = _q(qs, 'cfi')[:400]
    it['epubx_pct'] = max(0, min(100, _int(_q(qs, 'pct'))))
    lib.save()
    # pas de _books_reload : l'action ne doit pas recharger la page de lecture
```

La navigation vers `pb://action/…` est interceptée par l'application (aucun rechargement de
l'onglet) : c'est déjà ainsi que `book-pos` fonctionne pour les livres à chapitres. Attention
toutefois : dans `_books_action`, les branches qui ne rechargent pas la page ne font rien
d'autre ; vérifier que `handle_books_action` ne déclenche pas de rechargement de `_internal_uri`
(ce n'est pas le cas aujourd'hui).

**e) Bundle EPUBX dans le dépôt.** Copier le bundle à côté du code :
`ui_linux/epubx_reader_bundle.js` (ou `core/assets/epubx-reader.global.js`) depuis
`packages/reader/dist/epubx-reader.global.js` du dépôt `netvincennes/epubx`, avec un en-tête
`/* EPUBX reader v1.1.0 — MIT — https://github.com/netvincennes/epubx — ne pas modifier */`.
Lire ce fichier une fois (cache module) et l'inliner dans le `<script>`. La source est
`/home/moi/my_projects/epubx/packages/reader/dist/epubx-reader.global.js` (ou
<https://raw.githubusercontent.com/netvincennes/epubx/main/packages/reader/dist/epubx-reader.global.js>).
Mettre à jour le bundle et sa version en même temps que la spec ; noter la version dans un
commentaire et dans le CHANGELOG. Vérifier après chaque mise à jour : pas de `</script` ni de
`pb://action/` dans le fichier.

**f) Taille.** Contrôler `len(bytes)` avant d'inliner : si > 16 Mo, afficher dans la page (sans
l'embarquer) un message « Ce livre EPUBX est trop volumineux pour la lecture intégrée (limite
16 Mo). Copiez le fichier et ouvrez-le avec une autre liseuse EPUBX. » (et laisser les actions
de fichiers habituelles).

### 6.4 `ui_linux/books_ui.py` — bibliothèque

- `_books_row` :
  - infos : ajouter pour un `.epubx` `tr('chiffré (EPUBX) pour ' + court(npub), 'encrypted (EPUBX) for ' + court(npub))` ;
  - progression : si `epubx_pct`, afficher `tr('lu jusqu’à X %', 'read up to X %')` au lieu de la partie `pos[0]+1` ;
  - bouton Lire/Continuer : `_book_link(it)` inchangé (le lien `pb://books?read=<id>` ouvre la page EPUBX) ;
  - menu « Ranger, convertir, supprimer » : pour `.epubx`, remplacer les exports TXT/HTML par
    `book-export?id=…&as=epubx` (« Copier le fichier EPUBX ») ; garder dossier, favori, supprimer ;
  - bouton IA (`_book_ai_btn`) : à masquer pour `.epubx` (aucun texte côté serveur).
- `_render_library` : textes « Ajouter un fichier (EPUB, EPUBX, TXT, HTML) » et note sur les
  formats ; la note sur le DRM peut mentionner : « Les livres EPUBX restent chiffrés : ils
  s'ouvrent avec la clé de leur acheteur. »
- `_ui_pick_book` (GTK `ui_linux/app.py:13971`, Qt `ui_qt/app.py:470`) : filtre
  `*.epubx` dans les deux moteurs.
- `books_open_target` (`books_ui.py:431`) : accepter `.epubx` en plus de `.epub` pour le
  double-clic depuis le système (et ajouter le type MIME / l'extension dans l'association
  `.epub` du packaging si elle existe — à vérifier dans `packaging/`).
- `book-export` : branche `as == 'epubx'` → copier les octets d'origine
  (`Path(path).write_bytes(lib.file(it).read_bytes())`), sans passer par `lib.open`.
- `book-fetch`, `book-get`, favoris en ligne : inchangés (pas de `.epubx` en ligne pour l'instant).

### 6.5 Gabarit `_render_epubx_reader` (pseudo-code)

```python
def _render_epubx_reader(self, lang, it, query) -> str:
    tr = lambda fr, en: _t(lang, fr, en)
    lib = self._books()
    ident, title = it['id'], it.get('title') or '?'
    p = lib.file(it)
    if p is None or not p.is_file():
        ...
    data = p.read_bytes()                       # octets CHIFFRÉS uniquement
    if len(data) > EPUBX_MAX_INLINE:
        # page d'avertissement, sans embarquer le fichier
        ...
    recipient = it.get('recipient', '')
    body = (
        f"<div class='noprint'>{self._local_nav(lang, 'books')}</div>"
        f"<h1 id='book-title'>{esc(title)}</h1>"
        f"<p class='sub'>{esc(' — '.join(x for x in (it.get('author'), tr('livre chiffré EPUBX', 'EPUBX encrypted book')) if x))}</p>"
        f"<div class='bar noprint'><div class='acts' style='margin:0'>"
        f"{self._icon_link('pb://books', 'library', tr('Mes livres', 'My books'))}</div></div>"
        "<div id='epubx-wrap' class='epubx-wrap'><epubx-reader id='reader' hidden>"
        "<form slot='unlock' id='epubx-form' novalidate>…</form></epubx-reader></div>"
        f"<script type='application/json' id='epubx-cfg'>{json.dumps(cfg).replace('</', '<\\/')}</script>"
    )
    script = EPUBX_BUNDLE + EPUBX_JS
    return self._books_html(lang, title, body, script, EPUBX_CSS, csp=EPUBX_CSP)
```

`cfg` : `id`, `name` (`p.name`), `fileB64` (`base64.b64encode(data).decode('ascii')`), `pos`
(`it.get('epubx_pos') or ''`), `act = 'pb://action/book-'` (sera signé), `t` : libellés
localisés (erreurs, boutons), éventuellement `account` (npub du profil actif pour un futur
bouton « Utiliser mon compte Nostr »).

CSS spécifique : largeur de la liseuse (`epubx-reader { display:block; --epubx-height: … }`),
mise en page du formulaire dans le slot (champ + bouton Afficher, bouton principal, message
d'erreur), fond de page. Le composant gère lui-même ses styles internes (Shadow DOM).

Structure du `<script>` final : `_books_html` place `JS_COMMON` + `script` dans un même
`<script>`. Le bundle `epubx-reader.global.js` est un script classique qui définit
`window.EpubxReader` et enregistre `<epubx-reader>` ; le placer **avant** la colle (qui utilise
`customElements`/l'élément). La config JSON doit être lue après le parse du HTML ; comme le
script est en fin de `<body>`, `document.getElementById('epubx-cfg')` est disponible.

### 6.6 Pages, titres et accessibilité

- Titre de l'onglet : `title` du livre (déjà via `_books_html`).
- URL interne : `pb://books?read=<id>` (gardée par `_internal_uri`), comme pour un EPUB.
- Clavier : le champ `nsec` a un `<label>` ; le bouton Afficher est un vrai `<button
  type="button">` ; le formulaire se soumet avec Entrée ; le composant gère flèches,
  Échap, focus dans la zone de lecture (déjà testé dans la démo : 50 contrôles).
- Mode sombre / préférences de lecture : le composant a ses propres thèmes (clair, sépia,
  nuit) ; on peut initialiser `theme="nuit"` si le thème de Private Browser est sombre
  (préférence à mapper plus tard).
- `lang` : le HTML de la page est déjà en `lang` ; l'EPUB garde sa propre langue pour la
  synthèse vocale (non disponible en v1).

---

## 7. Sécurité et vie privée — liste de contrôle

- [ ] Le `nsec` n'apparaît **jamais** dans une URL, une action `pb://action/…`, `library.json`,
      un journal, `tab._internal_uri`, le presse-papiers ou un message d'erreur.
- [ ] Le `nsec` n'est pas envoyé à Python (pas de formulaire vers le serveur, pas de
      `run_javascript` le lisant).
- [ ] L'EPUB en clair n'est **jamais** écrit sur disque ni conservé après la fermeture de la
      page ; la seule copie est en mémoire dans l'onglet.
- [ ] Le champ de clé est vidé après un déchiffrement réussi ; la page ne propose pas de
      « se souvenir de la clé » en v1.
- [ ] La CSP de la page lecteur garde `default-src 'none'` et n'autorise que le nécessaire
      (`'unsafe-inline'`, `data:`, `blob:`) ; aucune requête réseau.
- [ ] Les liens externes contenus dans un EPUB n'ouvrent pas n'importe quoi dans la page
      interne : vérifier qu'ils passent par le mécanisme d'ouverture d'onglet du navigateur
      (ou les neutraliser).
- [ ] `title`/`author` (en-tête non chiffré) sont affichés via `esc()` uniquement.
- [ ] Le mode privé continue de refuser l'import (`private_refused`) ; la lecture d'un livre
      déjà présent dans la bibliothèque reste possible.
- [ ] Le bundle embarqué est un fichier versionné du dépôt `netvincennes/epubx` (pas de CDN,
      pas de mise à jour silencieuse).
- [ ] Un `.epubx` altéré ou d'une version inconnue est refusé proprement (message, pas de
      plantage), déjà couvert par les vecteurs invalides.

---

## 8. Tests et recette

### 8.1 Tests Python (pytest)

- `read_header` sur les 2 vecteurs valides (titre, auteur, destinataire attendus) et les 12
  vecteurs invalides (`EpubxError`).
- `Library.sync()` avec un dossier temporaire contenant un `.epubx` valide, un `.epubx`
  altéré (ignoré), un `.epub` normal : le `.epubx` obtient `format='epubx'`, `recipient`,
  `title`, `author`, `chapters=1`.
- `add_file` d'un `.epubx`, `move` dans un dossier, `remove`, `copy_into` : le fichier reste
  octet pour octet identique (SHA-256), les champs `format`/`recipient`/`epubx_pos` suivent.
- Action `book-epubx-pos` : enregistre le CFI et le pourcentage, sans recharger.
- `book-export&as=epubx` : copie exacte du chiffré ; TXT/HTML refusés pour un `.epubx`.
- Rendu : `render_books_page` sur un `.epubx` renvoie la page lecteur (et non `_render_reader`),
  contient `epubx-reader`, la config base64, la CSP dédiée, et **ne contient jamais** de clé.

### 8.2 Tests navigateur (Chromium headless d'abord, puis WebKitGTK et Qt)

- Réutiliser la démarche de `tools/check_example.mjs` (dépôt epubx) : charger la page lecteur
  générée, vérifier l'état verrouillé, la mauvaise clé, la bonne clé, l'affichage de la
  couverture et d'un chapitre, les thèmes, le sommaire, les flèches, la fermeture.
- Scénarios manuels / automatisés dans l'application :
  1. Ajouter un `.epubx` (bouton et dépôt dans `books/`), vérifier la fiche et le cadenas.
  2. Ouvrir, taper la clé de démonstration → livre lisible ; vérifier que le champ est vidé.
  3. Mauvaise clé → message avec le `npub` attendu ; `nsec` invalide → message dédié.
  4. Fichier modifié d'un octet (copie de test) → message d'échec, pas de plantage.
  5. Naviguer, fermer, rouvrir → la position est reprise (CFI).
  6. Ranger dans un dossier, renommer le fichier à la main, relancer `sync()` → toujours bon.
  7. Supprimer, annuler : rien d'autre que le fichier `.epubx` n'est supprimé.
  8. Mode privé : import refusé, lecture d'un livre existant OK.
  9. GTK **et** Qt : mêmes parcours ; vérifier `crypto.subtle`, les images de couverture, la
     CSP, la taille de la page.
  10. Mesurer le temps d'ouverture pour des `.epubx` de 0,5 Mo, 5 Mo, 15 Mo ; noter la limite
      réelle retenue.

### 8.3 Vecteurs

Utiliser `spec/vectors.json` pour un test JS direct dans le moteur (décoder `file_base64`,
appeler `EpubX.decryptEpub` avec le `nsec` du vecteur et comparer à `plaintext_base64`) : c'est
le moyen le plus rapide de valider le moteur crypto de chaque WebView.

---

## 9. Découpage proposé

| Lot | Contenu | Livrable |
|---|---|---|
| **0 — Spikes** | WebCrypto + CSP + taille dans WebKitGTK et Qt (le bundle `epubx-reader` **1.1.0** est prêt : CFI de position et reprise inclus) | Compte rendu : chemin crypto retenu, CSP validée, limite de taille |
| **1 — Bibliothèque** | `core/epubx.py`, `BOOK_SUFFIXES`, `sync`, `add_file`, champs `format`/`recipient`/`epubx_pos`, exports, filtre `.epubx`, `books_open_target`, tests pytest | Les `.epubx` sont listés, rangés, exportés ; Lire ouvre la page (encore verrouillée) |
| **2 — Page lecteur** | bundle embarqué, `_render_epubx_reader`, formulaire clé, CSS, CSP, erreurs localisées, actions position | Lecture complète d'un `.epubx` dans GTK et Qt |
| **3 — Finitions** | position CFI, libellés EN, accessibilité, textes de la bibliothèque, mesure de taille, CHANGELOG / doc technique | Recette complète § 8.2 |
| **4 — Parité (plus tard)** | voix Piper, Carnet IA, impression pour les `.epubx` : soit extraire le texte côté JS et le passer à Python (pont à définir), soit déchiffrer côté Python avec un canal sûr pour la clé (option B) | Décision à prendre après usage |

Estimation indicative (hors lot 4) : lot 0 = 0,5–1 j ; lot 1 = 1–2 j ; lot 2 = 1–2 j ;
lot 3 = 0,5–1 j, selon les surprises WebKitGTK (WebCrypto/CSP).

---

## 10. Questions ouvertes

1. **WebCrypto en GTK** : si `crypto.subtle` manque, préfère-t-on le schéma sécurisé (plus
   propre mais touche au chargement des onglets) ou le repli crypto pur JS (autonome, un peu
   plus de code embarqué) ?
2. **Limite de taille** : 16 Mo convient-il, ou faut-il dès la v1 un service de fichier par
   schéma/handler pour les gros livres ?
3. **Mémorisation de la clé** : pas de mémorisation en v1 (recommandé). Souhaite-t-on plus tard
   un déverrouillage par le compte Nostr local du navigateur, avec confirmation ?
4. **Parité des fonctions** (voix, IA, impression) : nécessaire dès la première version ou
   acceptable dans un lot ultérieur ?
5. **Android / autres WebView** : réutiliser le même composant dans `proappli_browser_android`
   quand l'intégration desktop sera stabilisée.

---

## 11. Références internes (private-browser)

- `core/books.py` — `BOOK_SUFFIXES` (39), `open_book` (497), `Library` (567), `file` (643),
  `sync` (684), `add_file` (779), `remove` (818), `folder` (828).
- `ui_linux/books_ui.py` — `JS_COMMON`/`READER_JS` (100-186), `books_load` (210), `_books_push`
  (233), `_books_action` (621), `_books_html` (758), `_render_library` (807), `_books_row`
  (878), `_render_reader` (913), `books_open_target` (431).
- `ui_linux/app.py` — signature des actions (`pb_sign_internal_html`, `PB_ACTION_TOKEN` :
  108-130), `_load_html_signed` (391-400), interception `pb://books` (1244), `_ui_pick_book`
  (13971).
- `ui_qt/app.py` — `PbSchemeHandler` (677), schéma `pb` sécurisé (1913-1918), `_ui_pick_book`
  (470), `render_books_page` (634).
- `core/nostr_nip.py` — `nip19_decode` (95), `pubhex_from_npub` (271), `privhex_from_nsec` (263).
