# Intégrer EPUBX (v2, lecture par `nsec` ou par signataire) dans Private Browser — `pb://books`

> **État au 2027-01-02 (Claude Code).** Lecture EPUBX v2 faite sur ordinateur, plus simplement que prévu ci-dessous : `core/epubx.py` déchiffre en mémoire
> et la liseuse existante de `pb://books` affiche le livre. Il n'y a donc ni liseuse JavaScript, ni CSP spéciale, ni clé transmise à la page.
> Le compte acheteur est cherché parmi **tous** les comptes locaux. Décision de l'utilisateur : **v1 abandonnée**. Le pont NIP-44 (lot 2b) est fait.
> Reste à faire : Android, puis signataire distant NIP-46 réglé par compte.

**Document de préparation — 2 janvier 2027, rév. 3 — aucune modification de code n'est encore faite.**
Il décrit comment intégrer le format **EPUBX** (livre EPUB chiffré pour un compte Nostr) dans la
partie lecture et gestion des livres de Proappli Private Browser (`pb://books`), y compris la
**lecture sans saisie du `nsec`** par signataire Nostr (compte Nostr du navigateur via NIP-44,
ou signataire distant NIP-46).

Références :

- Spécifications : [EPUBX v2](https://github.com/netvincennes/epubx/blob/main/spec/epubx-v2.md) ·
  [EPUBX v1](https://github.com/netvincennes/epubx/blob/main/spec/epubx-v1.md)
- Vecteurs de test : [v2](https://github.com/netvincennes/epubx/blob/main/spec/vectors-v2.json) ·
  [v1](https://github.com/netvincennes/epubx/blob/main/spec/vectors.json)
- Bibliothèques : [`epubx`](https://github.com/netvincennes/epubx/tree/main/packages/core) 2.x,
  [`epubx-reader`](https://github.com/netvincennes/epubx/tree/main/packages/reader) 1.2.x,
  [`epubx-cli`](https://github.com/netvincennes/epubx/tree/main/packages/cli) 2.x
- Exemple de lecteur (démo, avec les trois modes d'ouverture) :
  <https://netvincennes.github.io/epubx/examples/reader/>
- Guide générique d'intégration :
  [`docs/integration.md`](https://github.com/netvincennes/epubx/blob/main/docs/integration.md)

Les numéros de ligne cités datent de `private-browser` 0.10.15 (`main`) ; ils peuvent bouger :
se repérer avec les **noms de fonctions**.

---

## 0. Brief pour l'implémenteur (Claude Code)

**Mission.** Intégrer la lecture et la gestion des fichiers `.epubx` dans `pb://books`, en
suivant ce document. Le dépôt `netvincennes/epubx` (spécifications + bibliothèques + exemple
testé) est prêt et **ne doit pas être modifié ici** : le bundle à embarquer est
`packages/reader/dist/epubx-reader.global.js` **v1.2.0** (local :
`/home/moi/my_projects/epubx/packages/reader/dist/epubx-reader.global.js`, ou GitHub raw
`https://raw.githubusercontent.com/netvincennes/epubx/main/packages/reader/dist/epubx-reader.global.js`).
Si un bug bloquant y est découvert, le signaler au lieu de forker.

**Ce que la version 2 d'EPUBX apporte** (et qui change la page lecteur par rapport à un simple
champ `nsec`) :

- les nouveaux `.epubx` sont en **EPUBX v2** : clé de contenu aléatoire + slots `ecdh` (lisible
  avec le `nsec`) et `nip44` (lisible par un signataire Nostr NIP-44, **sans `nsec`**) ;
- le composant `<epubx-reader>` expose `unlock(key)` (nsec) **et** `unlockWithSigner(signer)`
  (signataire : `window.nostr` du navigateur, ou client NIP-46 `Nip46Signer` inclus dans le
  bundle) ;
- Private Browser n'a aujourd'hui **pas** `nip44.decrypt` dans son pont `window.nostr` : le lot
  « signataire du navigateur » consiste à l'ajouter (Python `core/nostr_nip44.py` existe déjà) ;
- les anciens `.epubx` v1 restent lisibles avec le `nsec` uniquement.

**Trois modes d'ouverture à proposer dans la page, dans cet ordre de priorité :**

1. **Signataire du navigateur (recommandé)** — bouton « Ouvrir avec mon compte Nostr » : actif
   si le signataire du navigateur est disponible et correspond à l'acheteur. Aucun `nsec` saisi
   dans la page ; le déchiffrement NIP-44 est fait par le pont interne (`window.nostr.nip44`).
2. **Clé privée (`nsec`)** — champ mot de passe, pour les fichiers v1 et pour les comptes qui ne
   sont pas celui du navigateur. Fallback toujours disponible.
3. **Signataire distant (NIP-46, `bunker://…`)** — champ URI optionnel, traité par
   `Nip46Signer` du bundle ; nécessite `connect-src wss:` dans la CSP de la page lecteur.

**Ordre de travail.**

1. Lire ce document, puis repérer les points d'entrée par leurs noms (`Library.sync`,
   `add_file`, `render_books_page`, `_render_reader`, `_books_html`, `_books_action`,
   `_ui_pick_book`, `books_open_target`, `handle_nostr_bridge`, `_active_nostr_keypair`,
   `pb_sign_internal_html`).
2. **Lot 0 — spikes, avant d'écrire la page lecteur** : vérifier dans WebKitGTK *et* Qt
   WebEngine (a) `window.isSecureContext && !!(crypto && crypto.subtle)` sur une page
   `pb://books` (le déchiffrement v2/NIP-44 utilise WebCrypto), (b) que epub.js s'affiche
   (couverture, images, iframe, sommaire) avec la CSP proposée au § 6.3, (c) le temps d'ouverture
   pour des `.epubx` de 0,5 Mo, 5 Mo et 15 Mo, (d) si le mode NIP-46 est retenu, qu'une
   connexion `wss://` fonctionne depuis la page. **Rendre compte de ces résultats avant de
   continuer.** Si `crypto.subtle` manque en GTK, s'arrêter et proposer une solution du § 5.1
   (schéma sécurisé ou repli crypto pur JS) — ne pas improviser un déchiffrement Python.
3. Lots dans l'ordre : **1** bibliothèque Python → **2** page lecteur (nsec + signataire de
   test simulé) → **2b** pont `window.nostr.nip44` + bouton « mon compte Nostr » → **2c**
   signataire distant NIP-46 → **3** finitions. Les lots 2b et 2c sont indépendants ; 2b est
   le plus sûr et le plus utile (pas de réseau).
4. Tests du § 8, puis `CHANGELOG.md` et `browser_technicaldoc.md`.

**Règles absolues.**

- Le `nsec` ne quitte **jamais** le champ de la page : ni vers Python (hors pont signataire),
  ni dans une URL ou une action `pb://action/…`, ni dans `library.json`, un journal,
  `_internal_uri` ou un message d'erreur. Avec le signataire du navigateur, le `nsec` reste
  dans Python (identité active) et n'est jamais envoyé à la page.
- L'EPUB en clair n'est **jamais** écrit sur disque ni conservé après la fermeture de la page.
- La CSP de la page lecteur garde `default-src 'none'` (aucune ressource externe, aucun CDN,
  aucun appel réseau) ; `connect-src wss:` n'est ajouté que pour le mode NIP-46.
- Ne pas casser les livres existants (EPUB, TXT, HTML), le mode privé, ni les fonctions de la
  bibliothèque. Modifications ciblées ; ne pas toucher aux fichiers sans rapport ; ne pas
  committer `bin/`, `favicons/`, `updates.json`.
- Actions internes : garder le préfixe `pb://action/` **littéral dans le HTML initial** (signé
  par `pb_sign_internal_html`), comme `R.act = 'pb://action/book-'` dans `READER_JS` ; ne jamais
  construire `'pb://action/'` dynamiquement. Le bundle EPUBX v1.2.0 ne contient ni `</script`
  ni `pb://action/`.
- `<epubx-reader>` : ne pas appeler `unlock`/`unlockWithSigner` sur un élément `hidden` ;
  traduire les erreurs par `err.code` (les messages de la bibliothèque sont en français) ; le
  composant gère sommaire, pages, thèmes, taille du texte, clavier, reprise `{ cfi }`.
- Pont Nostr : `nip44.encrypt/decrypt` ne doit être accordé aux pages web qu'après confirmation
  de l'utilisateur (comme `signEvent`), et sans confirmation pour les pages internes `pb://`
  (elles sont générées par le navigateur). Le mode anonyme continue de refuser.
- Style : suivre le code existant (`tr(fr, en)`, `esc()`, fonctions de `BooksMixin`), pas de
  nouvelle dépendance Python.

**Fini quand.**

- [ ] Un `.epubx` (v1 ou v2) s'ajoute (bouton « Ajouter un fichier », dépôt dans `books/`,
      double-clic système), s'affiche dans « Mes livres » avec cadenas et `npub` destinataire,
      se range dans un dossier, se déplace, se supprime, s'exporte à l'identique.
- [ ] `pb://books?read=<id>` sur un `.epubx` montre titre, auteur, destinataire, le champ `nsec`
      masqué et les options signataire ; mauvaise clé → message avec le `npub` attendu ;
      `nsec` invalide → message dédié ; fichier altéré → échec propre.
- [ ] Lecture réussie avec : (a) le `nsec` de l'acheteur, (b) le signataire du navigateur
      (`window.nostr.nip44`) sans saisie de clé, (c) si le lot 2c est fait, un signataire
      distant `bunker://…` ; dans tous les cas champ clé vidé, « Fermer » → bibliothèque,
      rouvrir → reprise à la position (CFI).
- [ ] Parcours vérifiés en GTK **et** en Qt ; aucune requête réseau hors NIP-46 ; tests Python
      ajoutés et verts ; `CHANGELOG.md` et `browser_technicaldoc.md` à jour.

---

## 1. En bref

- Un fichier `.epubx` est un **EPUB chiffré** pour le `npub` d'un acheteur. En v2 (format par
  défaut), une clé de contenu aléatoire (CEK) chiffre l'EPUB en AES-256-GCM ; l'en-tête JSON
  (titre, auteur, destinataire, nonce, `key_slots`) est en clair mais authentifié (AAD).
- **Côté bibliothèque (Python)** : Private Browser ne déchiffre pas les `.epubx`. Il les range,
  les liste, affiche leurs métadonnées publiques (titre, auteur, destinataire, version, types
  de slots), les déplace, les supprime, les exporte tels quels — comme n'importe quel livre,
  avec un cadenas.
- **Côté lecture (page interne `pb://books?read=…`)** : pour un `.epubx`, la page embarque le
  composant `<epubx-reader>` (bundle `epubx-reader.global.js` v1.2.0, ~420 Ko, qui contient
  `epubx` + epub.js + JSZip + le client NIP-46). L'utilisateur ouvre le livre :
  - **avec son `nsec`** (champ mot de passe) : la page déchiffre localement, hors-ligne ;
  - **avec le signataire du navigateur** (`window.nostr.nip44.decrypt`, pont interne) : le
    `nsec` reste dans l'identité active Python, la page ne reçoit que la clé de contenu ;
  - **avec un signataire distant NIP-46** (`bunker://…`) : le signataire (application mobile,
    service bunker) approuve, la page reçoit la clé de contenu via les relais.
- **Python ne voit jamais l'EPUB en clair** ; il ne reçoit jamais le `nsec` saisi dans la page.
  Seul le pont signataire utilise l'identité active du navigateur (déjà stockée par
  Private Browser) pour répondre à `nip44.decrypt` sur une page interne.
- **Non disponible dans cette première étape** pour les `.epubx` : lecture à voix haute Piper,
  « tout le livre dans le Carnet IA », impression, export TXT/HTML (ces fonctions s'appuient
  sur le pipeline serveur `EpubBook`). Voir § 4.2 et § 9 (lot 4).

---

## 2. Briques EPUBX disponibles

| Brique | Fichier | Taille | Rôle |
|---|---|---:|---|
| Liseuse complète | `packages/reader/dist/epubx-reader.global.js` | ~420 Ko minifié | `epubx` 2.x + epub.js 0.3.93 + JSZip 3.10.1 + `<epubx-reader>` 1.2.0 + `Nip46Signer` ; un seul script classique à inliner. |
| Cœur seul | `packages/core/dist/epubx.global.js` | ~26 Ko | `window.EpubX` : `inspectEpubx`, `parseEpubx`, `decryptEpub`, `decryptEpubWithSigner`, `nip44Decrypt`… (inutile dans la page lecteur si l'on utilise `<epubx-reader>`). |
| Spécification v2 | `spec/epubx-v2.md` | — | Slots `ecdh` / `nip44`, NIP-44, procédures nsec et signataire, sécurité. |
| Spécification v1 | `spec/epubx-v1.md` | — | Ancien format, toujours lisible. |
| Vecteurs v2 | `spec/vectors-v2.json` | 53 Ko | 3 valides (complet, signataire seul, nsec seul) + 19 invalides. |
| Vecteurs v1 | `spec/vectors.json` | 23 Ko | 2 valides + 12 invalides. |
| Exemple | `examples/reader/` | — | Page de référence avec les trois modes d'ouverture et un fichier v2 d'exemple. |

Le bundle `epubx-reader.global.js` v1.2.0 a été vérifié : il ne contient ni `</script`, ni
`pb://action/` (utile, car Private Browser signe les actions internes par substitution de texte
dans le HTML au chargement — § 5.4). Il contient `<!--` dans une chaîne (analyseur HTML de
DOMPurify), sans conséquence pour le parseur `<script>`.

### API du composant (rappel)

```js
const reader = document.querySelector('epubx-reader');
await reader.openBytes(name, bytes);                 // état « locked » : titre, auteur, npub, slot unlock
await reader.unlock(nsec, { cfi });                  // déchiffre avec le nsec (v1/v2) ; method: 'nsec'
await reader.unlockWithSigner(signer, { cfi });      // v2 avec slot nip44 ; method: 'signer'
// signer = window.nostr (NIP-07 : getPublicKey + nip44.decrypt) ou new Nip46Signer(bunkerUri)
reader.addEventListener('epubx:relocated', (e) => { /* e.detail = { href, label, percentage, index, cfi } */ });
reader.addEventListener('epubx:unlocked', (e) => { /* e.detail = { header, title, author, name, method } */ });
reader.addEventListener('epubx:closed', () => { /* … */ });
```

Codes d'erreur à traduire (`err.code`) : `NOT_RECIPIENT`, `INVALID_KEY`, `DECRYPT_FAILED`,
`NOT_EPUB`, `BAD_FORMAT`, `TRUNCATED`, `UNSUPPORTED_VERSION`, `UNSUPPORTED_KEY_SLOT`,
`SIGNER_NOT_SUPPORTED` (fichier v1 ou sans slot `nip44`), `SIGNER_ERROR` (refus, délai,
signataire absent), `NIP44_ERROR`, `RENDER_FAILED`.

---

## 3. État des lieux de `pb://books` (0.10.15)

| Sujet | Fait actuel | Repères |
|---|---|---|
| Page | `pb://books` est intercepté dans `Tab.load` (GTK) et via `books` dans `ui_qt/app.py` ; le HTML est construit par `BooksMixin.render_books_page` puis chargé par `load_html(html, None)` en GTK. En Qt, `pb://` est un schéma enregistré `SecureScheme \| LocalAccessAllowed \| ContentSecurityPolicyIgnored`, pages servies par `PbSchemeHandler`. | `ui_linux/app.py` (branche `pb://books`), `ui_linux/books_ui.py:books_load`, `ui_qt/app.py` (`PbSchemeHandler`, enregistrement du schéma `pb`) |
| Code partagé GTK/Qt | Toute la logique `pb://books` est dans `BooksMixin` (`ui_linux/books_ui.py`) ; `ui_qt/app.py` réutilise `render_books_page` et les actions via `gi_stub` (GLib → QTimer). **Modifier `ui_linux/books_ui.py` suffit pour les deux moteurs**, mais il faut tester les deux. | `ui_qt/app.py` (mapping `books`), `ui_qt/gi_stub.py` |
| Pages | `_books_html(lang, title, body, script, extra_css='', csp='')` assemble le HTML : meta CSP (défaut `default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'`), CSS inline, script inline, `JS_COMMON`. Le paramètre `csp` remplace la CSP pour une page. | `ui_linux/books_ui.py:_books_html` |
| Bibliothèque | `Library` (`core/books.py`) : dossier `…/books`, index `library.json` (schéma 1), formats `BOOK_SUFFIXES = ('.epub', '.txt', '.html', '.htm', '.xhtml')`. `sync()` scanne le dossier, `add_file()` copie un fichier importé, `open_book()` renvoie `EpubBook`, `PlainBook` ou `HtmlBook`. | `core/books.py` : `BOOK_SUFFIXES`, `Library.sync`, `add_file`, `open_book` |
| Livres | Un item de `library.json` : `id`, `file`, `title`, `author`, `lang`, `chapters`, `size`, `sha256`, `pos: [ch, p]`, `folder`, `favorite`, `added`, `source`, `ref`, `page`. | `core/books.py` (`Library.sync`, `add_file`) |
| Lecture | `render_books_page` → `lib.open(it)` → `_render_reader` : chapitres convertis en HTML côté Python (`EpubBook`), liens `pb://books?read=<id>&ch=<n>`, position `it['pos']`, voix Piper, panneau IA, impression. | `ui_linux/books_ui.py:_render_reader`, action `book-pos` |
| Actions | Les boutons naviguent vers `pb://action/book-*` ; au chargement, `pb_sign_internal_html` (GTK ; aussi utilisé par Qt) remplace `pb://action/` par `pb://action/<jeton secret>/` dans tout le HTML. Le JS de lecture s'appuie sur un préfixe déjà signé : `R.act = 'pb://action/book-'` puis `location.href = R.act + action + '?…'`. | `ui_linux/app.py:pb_sign_internal_html`, `ui_linux/books_ui.py:JS_COMMON/READER_JS`, `_books_action` |
| Ajout / ouverture système | `book-import` → `_ui_pick_book(False, …)` (filtre `*.epub *.txt *.html *.htm *.xhtml` en GTK et Qt) → `lib.add_file(path)`. Double-clic `.epub` → `books_open_target(url)` (ajout + onglet `pb://books?read=…`). | `ui_linux/app.py:_ui_pick_book`, `ui_qt/app.py:_ui_pick_book`, `ui_linux/books_ui.py:books_open_target` |
| Mode privé | `private_refused()` bloque `book-get`, `book-fav`, `book-import`, `book-fetch` ; la lecture des livres locaux reste possible. | `ui_linux/books_ui.py:handle_books_action` |
| Identité Nostr | Clés locales : `core/nostr_nip.py` (`ensure_nostr_keys`, `normalize_pubkey_hex`, `pubhex_from_npub`, `sign_event`…), `core/nostr_nip44.py` (`encrypt(privhex_sender, pubhex_recipient, plaintext)`, `decrypt(privhex_recipient, pubhex_sender, payload_b64)`), `_active_nostr_keypair()` (sk, pk hex). `window.nostr` est injecté par `NIP07_STUB_JS` (`core/nostr.py`) et relié à Python par `handle_nostr_bridge` (`ui_linux/app.py`, partagé Qt). | `core/nostr.py:NIP07_STUB_JS`, `ui_linux/app.py:handle_nostr_bridge`, `_active_nostr_keypair` |
| **Pont Nostr actuel** | `window.nostr` expose `getPublicKey()`, `signEvent(event)`, `getRelays()`, `nip04.encrypt/decrypt` (ces deux derniers **non implémentés** côté Python). **`window.nostr.nip44` n'existe pas encore.** `handle_nostr_bridge` cite `nip44.encrypt/decrypt` dans sa liste « mode anonyme » mais ne les traite pas. `core/nostr_nip44.py` est prêt et déjà utilisé par les messages privés (NIP-17). | `core/nostr.py`, `ui_linux/app.py:handle_nostr_bridge` |
| Crypto Python | `cryptography` 41.0.7 est installé ; **non nécessaire** pour l'option recommandée (tout le déchiffrement reste en JS). | — |

---

## 4. Architecture recommandée

### 4.1 Option A (recommandée) : tout le déchiffrement en JavaScript dans la page

```
┌──────────────────────────┐        ┌────────────────────────────────────────────────────────┐
│ Python (pb://books)      │        │ Page interne « lecteur EPUBX » (moteur de rendu)       │
│                          │        │                                                        │
│ Library : livre.epubx    │  HTML  │  <epubx-reader> + bundle epubx-reader.global.js 1.2.0  │
│   (chiffré, v1 ou v2)    │───────▶│  + octets .epubx en base64 (chiffrés) dans la page     │
│   titre, auteur, npub    │        │                                                        │
│   (en-tête public)       │        │  ① bouton « Mon compte Nostr » → unlockWithSigner(window.nostr)
│                          │        │       └─ window.nostr.nip44.decrypt → pont Python        │
│ library.json :           │        │          (core/nostr_nip44.py, identité active)         │
│   pos / epubx_pos (CFI)  │◀───────│  ② champ nsec → unlock(key)  (v1/v2, hors-ligne)        │
│                          │ action │  ③ bunker:// → Nip46Signer → unlockWithSigner(signer)   │
└──────────────────────────┘ signée └────────────────────────────────────────────────────────┘
                                        le livre en clair et la CEK ne quittent pas la page
```

- **Python ne lit jamais le contenu du livre** et ne voit jamais le `nsec` saisi dans la page.
  Il lit seulement l'en-tête public (titre, auteur, destinataire, version, types de slots) pour
  la bibliothèque, et fournit les octets du `.epubx` (chiffrés) à la page.
- **Signataire du navigateur** : la page appelle `window.nostr.nip44.decrypt(sender_pubkey,
  ciphertext)` ; le pont interne (à compléter, § 6.6) fait le déchiffrement NIP-44 avec
  l'identité active de Private Browser et renvoie seulement le texte en clair (la CEK
  enveloppée `epubx:v2:cek:<hex>`). Le `nsec` de l'identité active ne sort pas de Python.
- **Signataire distant** : le bundle contient `Nip46Signer` ; la page se connecte aux relais de
  l'URI `bunker://…` (CSP `connect-src wss:`), le signataire distant approuve, la CEK revient
  dans la page. Aucune clé privée n'est impliquée côté navigateur.
- **`nsec`** : la page le garde en mémoire le temps du déchiffrement, vide le champ après
  succès. Aucun stockage.
- Le fichier `.epubx` reste le fichier d'origine dans la bibliothèque : copier, déplacer,
  supprimer ou sauvegarder ne change rien au chiffrement.

### 4.2 Options écartées ou reportées

| Option | Principe | Pour | Contre | Verdict |
|---|---|---|---|---|
| **B — déchiffrement Python** | Formulaire → Python déchiffre (cryptography + secp256k1 de `nostr_nip.py`) → cache temporaire → `EpubBook` existant | Réutilise tout le pipeline (TTS Piper, IA, impression, export, chapitres) | Le `nsec` devrait transiter vers Python ou la page ; l'EPUB en clair toucherait le disque ou la mémoire Python ; double implémentation crypto | Non pour v1 ; à étudier pour la parité TTS/IA/impression (lot 4) |
| **C — JS déchiffre, Python affiche** | Le JS déchiffre puis renvoie l'EPUB en clair à Python | Meilleur des deux mondes à terme | Pas de canal JS→Python binaire simple (actions = GET texte) | Plus tard, si la parité des fonctions est demandée |

### 4.3 Parcours utilisateur cible

1. **Ajouter** : bouton « Ajouter un fichier » (filtre `*.epubx` ajouté) ou dépôt dans
   `books/` → `sync()` le découvre ; titre/auteur viennent de l'en-tête.
2. **Mes livres** : le livre apparaît avec un cadenas et « chiffré pour `npub1…` » ; les actions
   habituelles (dossier, favori, supprimer, copier le fichier `.epubx`) fonctionnent. L'action
   Lire ouvre `pb://books?read=<id>`.
3. **Page de lecture, état verrouillé** : titre, auteur, destinataire, puis :
   - bouton **« Ouvrir avec mon compte Nostr »** (si `window.nostr.nip44` est disponible) ;
   - champ **`nsec`** masqué (bouton Afficher) + « Déchiffrer et lire » ;
   - section repliable **« Signataire distant (NIP-46) »** : champ `bunker://…` + bouton.
4. **Après approbation / saisie** : livre affiché (sommaire, pages, thèmes), mention
   « Déchiffré dans votre navigateur » ; la position (CFI) est enregistrée.
5. **Fermer / Mes livres** : le livre se referme, la clé et le EPUB en clair sont oubliés ;
   rouvrir redemande le déverrouillage (aucune mémorisation du `nsec`) et reprend à la position.

---

## 5. Points à vérifier avant de coder (spikes)

### 5.1 WebCrypto dans les deux moteurs — **point bloquant n° 1**

`epubx` (v2 et NIP-44) utilise `crypto.subtle` (AES-GCM, HKDF, HMAC, SHA-256), qui n'existe
qu'en **contexte sécurisé**.

- **Qt** : le schéma `pb://` est enregistré avec `QWebEngineUrlScheme.Flag.SecureScheme` → en
  principe `isSecureContext` vrai et `crypto.subtle` disponible. **À confirmer.**
- **GTK** : `tab.webview.load_html(html, None)` (WebKitGTK) donne une origine opaque ; le
  statut de contexte sécurisé est incertain selon la version de WebKitGTK. **À tester en
  premier.**

Sonde à exécuter dans une page `pb://books` (ou une page de test `load_html`) :

```html
<script>
  document.title = JSON.stringify({
    secure: window.isSecureContext,
    subtle: !!(window.crypto && window.crypto.subtle),
    random: !!(window.crypto && window.crypto.getRandomValues)
  });
</script>
```

Solutions de repli, par ordre de préférence :

1. **`crypto.subtle` disponible** → rien à faire.
2. **GTK sans `crypto.subtle`** : (a) servir la page lecteur par un **schéma sécurisé**
   (`webkit_web_context_register_uri_scheme` + `webkit_security_manager_register_uri_scheme_as_secure`,
   ou dériver des URL `pb://books/…`), en vérifiant que `load_html` signe toujours les actions ;
   ou (b) ajouter à `epubx` un **repli crypto pur JS** (HKDF/SHA-256/HMAC/AES-GCM via
   `@noble/hashes` + `@noble/ciphers`, ChaCha20 déjà en JS) — le format ne change pas, le
   bundle grossit d'environ 50 Ko ; ou (c) en dernier recours, déchiffrement Python (option B)
   pour GTK seulement — à éviter (deux chemins de clé).
3. **Ne pas** désactiver les protections du moteur.

### 5.2 CSP WebKitGTK, epub.js et NIP-46 — **point bloquant n° 2**

La page de lecture par défaut a une CSP stricte (`default-src 'none'; img-src data:; …`). Pour
la page EPUBX, prévoir :

```
default-src 'none';
img-src data: blob:;
style-src 'unsafe-inline';
script-src 'unsafe-inline';
frame-src blob: data:;
font-src data: blob:;
media-src data: blob:;
/* connect-src wss:;  ← uniquement si le signataire distant NIP-46 est proposé */
```

- epub.js crée une **iframe `srcdoc`** (hérite de la CSP de la page) et remplace les images
  des chapitres par des URL `blob:` → `frame-src` et `img-src blob:`.
- En Qt, `ContentSecurityPolicyIgnored` est activé pour `pb://` : la meta CSP ne devrait pas
  bloquer ; vérifier tout de même le rendu (couverture, images).
- **Lien externe dans un EPUB** : un clic dans l'iframe peut naviguer dans l'iframe ou la page.
  Vérifier le comportement et, au besoin, intercepter les liens `http(s)` pour ouvrir un onglet.
- **NIP-46** : sans `connect-src wss:` (ou la liste exacte des relais), la connexion WebSocket
  est bloquée par la CSP. Ne l'ajouter que si le mode est retenu ; la CSP réseau reste sinon
  totalement fermée. Vérifier aussi que le moteur autorise `new WebSocket('wss://…')` depuis
  une page interne (WebKitGTK et Qt WebEngine).
- `default-src 'none'` reste souhaitable : aucune requête réseau ne doit partir de la page
  lecteur (hors NIP-46).

### 5.3 Taille de la page et des fichiers

- Bundle lecteur : **~420 Ko** (epub.js + JSZip + epubx 2.x + Nip46Signer) ; à inliner une fois.
- Le `.epubx` est embarqué en base64 : **1,33 ×** sa taille (un livre de 2 Mo → ~2,7 Mo de HTML).
  `load_html` avec plusieurs Mo de HTML est à mesurer (temps d'ouverture, mémoire).
- Proposition v1 : **limite indicative 16 Mo** par `.epubx` (≈ 21 Mo de base64), avec un message
  clair au-delà (page d'avertissement sans embarquer le fichier). Au-delà, prévoir un schéma de
  service du fichier (handler qui répond aux octets, en Qt via `PbSchemeHandler`, en GTK via un
  schéma enregistré) pour éviter le base64.

### 5.4 Échappement et signature des actions

- Le HTML de la page lecteur contient le bundle et du JSON. Après chaque mise à jour du bundle,
  vérifier l'absence de `</script` et de `pb://action/` (`grep -c` sur le fichier).
- Le JSON de configuration doit être inséré dans `<script type="application/json" id="epubx-cfg">`
  avec `json.dumps(...).replace('</', '<\\/')` (même précaution que `_books_push`).
- Pour enregistrer la position, réutiliser le mécanisme existant : le préfixe signé
  `R.act = 'pb://action/book-'` est présent dans le HTML et remplacé par
  `pb://action/<jeton>/book-` au chargement ; le JS concatène ensuite `epubx-pos?id=…`.
  **Ne pas construire `'pb://action/'` dynamiquement dans le JS** (non signé → refusé).

### 5.5 Signataire du navigateur : ajouter `nip44` au pont `window.nostr`

Aujourd'hui `window.nostr` (injecté par `NIP07_STUB_JS`, `core/nostr.py`) n'a pas de `nip44` et
`handle_nostr_bridge` (`ui_linux/app.py`) ne traite pas `nip44.*`. Or `core/nostr_nip44.py`
fournit déjà `encrypt(privhex_sender, pubhex_recipient, plaintext)` et
`decrypt(privhex_recipient, pubhex_sender, payload_b64)`. Le travail est donc limité à :

1. **`NIP07_STUB_JS`** (`core/nostr.py`) : ajouter, à côté de `nip04` :

   ```js
   nip44: {
     async encrypt(pubkey, plaintext) { return await callNative('nip44.encrypt', {pubkey, plaintext}); },
     async decrypt(pubkey, ciphertext) { return await callNative('nip44.decrypt', {pubkey, ciphertext}); }
   }
   ```

   (Le pont existant `callNative` → `window.webkit.messageHandlers.pbNostr` / `__pbNostr:` →
   `handle_nostr_bridge` fonctionne déjà pour GTK et Qt.)

2. **`handle_nostr_bridge`** (`ui_linux/app.py`) : traiter `nip44.encrypt` et `nip44.decrypt` :

   ```python
   if method in ('nip44.encrypt', 'nip44.decrypt'):
       key = 'plaintext' if method == 'nip44.encrypt' else 'ciphertext'
       pub, text = params.get('pubkey'), params.get(key)
       if not isinstance(pub, str) or not isinstance(text, str):
           raise RuntimeError(L('Paramètres NIP-44 invalides'))
       # pages internes pb:// : le navigateur agit pour lui-même (pas de confirmation) ;
       # sites web : demander l'accord de l'utilisateur, comme pour signEvent.
       if site != 'pb' and not self._nip07_ask(
               site, L("déchiffrer un message NIP-44") if method == 'nip44.decrypt' else L("chiffrer un message NIP-44"),
               L("Le site pourra lire ou chiffrer des messages en votre nom (NIP-44)."),
               allow_always=self._nip07_can_remember(site)):
           raise RuntimeError(L('Refusé par l’utilisateur'))
       other = pub.strip().lower()
       try:
           from core.nostr_nip import pubhex_from_npub, normalize_pubkey_hex
           if other.startswith('npub'):
               other = pubhex_from_npub(other)
           other = normalize_pubkey_hex(other)          # hex x-only 64 attendu par nostr_nip44
       except Exception as e:
           raise RuntimeError(L('Clé publique invalide') + ' : ' + str(e))
       ident, sk, pk = self._active_nostr_keypair()
       from core.nostr_nip44 import encrypt as n44_encrypt, decrypt as n44_decrypt
       try:
           if method == 'nip44.encrypt':
               return n44_encrypt(sk, other, text)
           return n44_decrypt(sk, other, text)
       except Exception as e:
           raise RuntimeError(L('NIP-44 a échoué') + ' : ' + str(e)[:120])
   ```

   Vérifier la forme exacte de `sk` retourné par `_active_nostr_keypair()` (hex 64) et que
   `normalize_pubkey_hex` accepte bien la clé du slot (`sender_pubkey`, 64 hex x-only). Les
   pages `pb://` sont générées par le navigateur : pour elles, `getPublicKey` et `signEvent`
   sont déjà accordés sans demande (sauf kinds sensibles) ; appliquer la même politique à
   `nip44.decrypt` sur `site == 'pb'` est raisonnable, ou demander une confirmation unique si
   vous préférez. Ne jamais accorder `nip44.*` au mode anonyme (le contrôle existant le refuse
   déjà).

3. **Côté page** : le bouton « Ouvrir avec mon compte Nostr » (voir § 6.3) appelle
   `reader.unlockWithSigner(window.nostr, { cfi })`. Le composant vérifie d'abord que la clé
   publique du signataire (`getPublicKey()`, déjà accordée pour `pb`) est celle de l'acheteur ;
   il n'appelle `nip44.decrypt` que dans ce cas. Le signataire ne reçoit que la clé éphémère
   `sender_pubkey` et la charge NIP-44 (220 caractères) : le pont ne voit jamais le livre.

4. **Bénéfice** : aucun `nsec` saisi dans la page, aucun accès réseau, fonctionne pour tout
   fichier v2 avec slot `nip44` (le cas par défaut). C'est le mode à privilégier pour un
   acheteur qui utilise son propre compte Nostr dans Private Browser.

### 5.6 Signataire distant NIP-46 (optionnel, lot 2c)

- Le bundle expose `EpubxReader.Nip46Signer` et `EpubxReader.parseBunkerUri`. La page crée
  `new EpubxReader.Nip46Signer(uri)` à partir du champ `bunker://…`, puis appelle
  `reader.unlockWithSigner(signer, { cfi })` et ferme `signer.close()` dans tous les cas.
- La CSP de la page lecteur doit alors autoriser `connect-src wss:` (ou les relais) ; le reste
  de la page reste sans réseau.
- Le client gère : clé cliente éphémère, abonnement `kind: 24133`, requêtes NIP-44 signées
  (Schnorr), `connect` (avec `secret` et permission `nip44_decrypt`), `get_public_key`,
  `nip44_decrypt`, délais (120 s pour l'approbation initiale, 60 s ensuite) et erreurs
  (`SIGNER_ERROR` : refus, relais injoignable, pas de réponse).
- **Sécurité** : ne jamais journaliser l'URI `bunker://` (elle contient le secret de
  connexion) ni l'afficher après usage ; ne pas la stocker dans `library.json`. Les relais
  voient la connexion (clés publiques, horaires, volumes), pas le contenu NIP-44.
- Ce mode est indépendant du pont `window.nostr` (§ 5.5) : on peut le livrer après, ou l'omettre
  si la CSP sans réseau est préférée. Le signataire du navigateur couvre le cas courant.

### 5.7 i18n

Les libellés de `<epubx-reader>` sont en français (Sommaire, Fermer, Clair/Sépia/Nuit…). Pour
`lang == 'en'`, traduire les libellés de la page et mapper les codes d'erreur :
`NOT_RECIPIENT` (message avec le `npub` attendu), `INVALID_KEY`, `DECRYPT_FAILED`, `NOT_EPUB`,
`BAD_FORMAT`, `TRUNCATED`, `UNSUPPORTED_VERSION`, `UNSUPPORTED_KEY_SLOT`,
`SIGNER_NOT_SUPPORTED`, `SIGNER_ERROR`, `NIP44_ERROR`, `RENDER_FAILED`. Une traduction complète
des libellés internes du composant pourra être ajoutée plus tard (attributs/paramètres).

---

## 6. Travaux détaillés

### 6.1 `core/epubx.py` (nouveau) — lecture seule de l'en-tête, sans crypto

But : donner à la bibliothèque Python les métadonnées publiques d'un `.epubx` **v1 ou v2** et
refuser un fichier manifestement invalide. **Aucun déchiffrement.**

```python
"""En-tête public des fichiers EPUBX v1 et v2 (lecture seule, sans cryptographie).
Spécifications : spec/epubx-v1.md et spec/epubx-v2.md (dépôt netvincennes/epubx)."""

class EpubxError(ValueError):
    pass

def read_header(path_or_bytes) -> dict:
    """Renvoie {'version': 1|2, 'title', 'author', 'recipient', 'recipient_pubkey',
                'created_at', 'slots': ['nip44', 'ecdh', ...] | [],
                'lire_nsec': True, 'lire_signataire': bool, 'size': ...}.
    Lève EpubxError si le fichier est tronqué, altéré ou d'une version non prise en charge."""
```

Contrôles :

1. Signature `EPUBX1\r\n` ou `EPUBX2\r\n` (une signature `EPUBX<n>` inconnue → erreur « version
   non prise en charge ») ; `L = uint32 BE` ; `2 ≤ L ≤ 65536` ; `taille ≥ 12 + L + 16`.
2. JSON UTF-8 strict, objet ; `format == 'epubx'` ; `version` = 1 ou 2 et cohérent avec la
   signature ; `alg == 'AES-256-GCM'` ; `curve == 'secp256k1'` ; pour v1, `kdf == 'HKDF-SHA256'`.
3. `recipient` / `recipient_pubkey` : `npub` bech32 valide (réutiliser `core/nostr_nip.py` :
   `nip19_decode`, `pubhex_from_npub`), 64 hex minuscules, cohérence, point valide.
4. `nonce` : base64 canonique de 12 octets (décoder avec `base64.b64decode(..., validate=True)`
   puis vérifier `b64encode(décodé) == chaîne`).
5. v1 : `ephemeral_pubkey` compressé valide (préfixe 02/03, point sur la courbe).
6. v2 : `key_slots` tableau de 1 à 16 objets ; type `ecdh` : `ephemeral_pubkey` valide,
   `nonce` canonique 12 octets, `wrapped_key` canonique 48 octets ; type `nip44` :
   `sender_pubkey` 64 hex point valide, `ciphertext` base64 canonique de 99 à 4096 octets avec
   premier octet `0x02` ; types inconnus : ignorés (mais `type` chaîne exigé). Un slot connu
   mal formé → erreur.
7. Champs optionnels `created_at`, `title`, `author` : chaînes si présents.
8. `slots` renvoyés = types **connus** présents (`['nip44', 'ecdh']`, etc.) ;
   `lire_nsec = bool(slots)` (v1 : vrai) ; `lire_signataire = (version == 2 and 'nip44' in slots)`.

Tests : `tests/test_epubx.py` — lire les 3 vecteurs valides v2 et 2 valides v1 (titre, auteur,
destinataire, version, slots) et les invalides v2 (mêmes attentes que `test/vectors-v2.test.mjs`) ;
copier les vecteurs dans `tests/fixtures/` ou les lire depuis un chemin local.

### 6.2 `core/books.py` — reconnaître et ranger les `.epubx`

| Endroit | Modification |
|---|---|
| `BOOK_SUFFIXES` | Ajouter `'.epubx'`. |
| `open_book(path)` | Si suffixe `.epubx` : renvoyer un petit objet `EpubxBook` (ou traiter en amont) avec `title`, `author`, `lang=''`, `count=1`, `toc=[]`, et `chapter()` qui lève `BookError('Livre EPUBX chiffré : ouvrez-le avec « Lire ».')` pour ne jamais tenter de le lire comme un ZIP. |
| Nouvelle fonction `_epubx_item(p)` | `epubx.read_header(p)` → `{'title': h['title'] or p.stem, 'author': h['author'] or '', 'lang': '', 'chapters': 1, 'format': 'epubx', 'epubx_version': h['version'], 'recipient': h['recipient'], 'epubx_slots': h['slots'], 'epubx_signataire': h['lire_signataire']}`. |
| `Library.sync()` | Dans la boucle des fichiers nouveaux : si suffixe `.epubx`, utiliser `_epubx_item` au lieu de `open_book`/`book.chapter(0)` ; `size`, `sha256` inchangés. Un `.epubx` invalide est ignoré (`_bad`) avec un message en console, sans planter. |
| `Library.add_file()` | Si suffixe `.epubx` : valider avec `read_header`, `suffix = 'epubx'`, remplir les mêmes champs, copier le fichier tel quel. Doublon par `sha256` inchangé. |
| `Library.file()` | La regex historique `[0-9a-f]{32}\.(epub\|txt\|html)` n'a pas besoin d'epubx (nouveaux fichiers nommés `Titre.epubx`) ; vérifier que `endswith(BOOK_SUFFIXES)` couvre `.epubx`. |
| `Library._target()`, `move()`, `remove()`, `copy_into()` | Fonctionnent tels quels (le fichier suit, la copie préserve `format`, `recipient`, `epubx_pos`, `epubx_pct`…). |
| Actions (`books_ui.py`) | Ajouter `book-epubx-pos` : `it['epubx_pos'] = _q(qs, 'cfi')[:400]`, `it['epubx_pct'] = max(0, min(100, _int(_q(qs, 'pct'))))`, `lib.save()`, **sans recharger la page**. Ne pas toucher `it['pos']`. |
| Export | Pour un `.epubx` : proposer « Copier le fichier EPUBX » (`book-export&as=epubx` = octets d'origine) ; masquer TXT/HTML et le bouton IA (aucun texte côté serveur). |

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

**b) CSP de la page lecteur.**

```python
EPUBX_CSP = ("default-src 'none'; img-src data: blob:; style-src 'unsafe-inline'; "
             "script-src 'unsafe-inline'; frame-src blob: data:; font-src data: blob:; "
             "media-src data: blob:;")
# + " connect-src wss:;" uniquement si le signataire distant NIP-46 est proposé (lot 2c)
```

**c) Corps HTML** (dans le slot `unlock`, trois zones ; la page reprend le style existant) :

```html
<epubx-reader id="reader" hidden>
  <form slot="unlock" id="epubx-form" novalidate>
    <button type="button" id="epubx-nip07" class="btn main" hidden>Ouvrir avec mon compte Nostr</button>
    <p id="epubx-nip07-note" class="note" hidden>Le déchiffrement est fait par le signataire du navigateur ; votre clé privée n'est pas saisie dans la page.</p>

    <label for="epubx-nsec">Clé privée de l'acheteur (nsec1…)</label>
    <div class="epubx-keyrow">
      <input id="epubx-nsec" type="password" autocomplete="off" spellcheck="false" placeholder="nsec1…">
      <button type="button" id="epubx-eye" class="btn">Afficher</button>
    </div>
    <p id="epubx-error" class="note" role="alert" hidden></p>
    <button type="submit" id="epubx-go" class="btn main">Déchiffrer et lire</button>

    <details id="epubx-remote" hidden> <!-- affiché si le lot 2c est fait -->
      <summary>Signataire distant (NIP-46, bunker://…)</summary>
      <label for="epubx-bunker">URI du signataire distant</label>
      <input id="epubx-bunker" type="text" autocomplete="off" spellcheck="false" placeholder="bunker://…?relay=wss://…">
      <button type="button" id="epubx-remote-go" class="btn">Se connecter au signataire distant</button>
    </details>
    <p class="note">Le livre est déchiffré dans cette page ; la clé et le livre en clair ne sont jamais enregistrés.</p>
  </form>
</epubx-reader>
<script type="application/json" id="epubx-cfg">…</script>
```

**d) Configuration et colle JavaScript.** Config JSON (échappée avec `replace('</', '<\\/')`) :

```json
{ "id": "<id>", "name": "Titre.epubx", "fileB64": "<octets .epubx en base64>",
  "pos": "<CFI éventuel>", "act": "pb://action/book-", "remote": false,
  "t": { "errRecipient": "…", "errKey": "…", "errAuth": "…", "errSigner": "…", "errGeneric": "…" } }
```

Colle (placée après le bundle dans le même `<script>`) :

```js
(function () {
  var cfg = JSON.parse(document.getElementById('epubx-cfg').textContent);
  var reader = document.getElementById('reader');
  var form = document.getElementById('epubx-form');
  var input = document.getElementById('epubx-nsec');
  var errBox = document.getElementById('epubx-error');
  var go = document.getElementById('epubx-go');
  var btnNip07 = document.getElementById('epubx-nip07');
  var error = null;

  function showError(msg) { error = msg; errBox.textContent = msg; errBox.hidden = false; }
  function hideError() { error = null; errBox.hidden = true; errBox.textContent = ''; }
  function message(e) {
    switch (e && e.code) {
      case 'NOT_RECIPIENT': return e.message;            // contient le npub attendu
      case 'INVALID_KEY': return cfg.t.errKey;
      case 'DECRYPT_FAILED': case 'NOT_EPUB': return cfg.t.errAuth;
      case 'SIGNER_ERROR': case 'SIGNER_NOT_SUPPORTED': return cfg.t.errSigner;
      default: return (e && e.message) || cfg.t.errGeneric;
    }
  }
  function showBook() { try { document.getElementById('book-title').scrollIntoView(); } catch (e) {} }

  // 1. Décoder les octets CHIFFRÉS (base64) et passer à l'état verrouillé
  var bin = atob(cfg.fileB64), bytes = new Uint8Array(bin.length);
  for (var i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  cfg.fileB64 = null;
  reader.hidden = false;
  reader.openBytes(cfg.name, bytes).catch(function () { showError(cfg.t.errGeneric); });

  // 2. Signataire du navigateur (window.nostr NIP-44) : bouton visible s'il est disponible
  var hasNip44 = !!(window.nostr && typeof window.nostr.getPublicKey === 'function'
                    && window.nostr.nip44 && typeof window.nostr.nip44.decrypt === 'function');
  if (btnNip07 && hasNip44) {
    btnNip07.hidden = false;
    document.getElementById('epubx-nip07-note').hidden = false;
  }
  function finish() {
    go.disabled = false; btnNip07.disabled = false;
    var rgo = document.getElementById('epubx-remote-go'); if (rgo) rgo.disabled = false;
  }
  function busy(label) {
    hideError(); go.disabled = true; btnNip07.disabled = true;
    var rgo = document.getElementById('epubx-remote-go'); if (rgo) rgo.disabled = true;
    go.textContent = label || cfg.t.wait || 'Déchiffrement…';
  }
  function ok() { input.value = ''; showBook(); }

  if (btnNip07) btnNip07.addEventListener('click', function () {
    busy(cfg.t.waitSigner || 'En attente du signataire…');
    reader.unlockWithSigner(window.nostr, { cfi: cfg.pos || undefined })
      .then(ok).catch(function (e) { if (e && e.code !== 'RENDER_FAILED') showError(message(e)); })
      .then(finish);
  });

  // 3. Clé privée (nsec) : v1 et v2
  document.getElementById('epubx-eye').addEventListener('click', function () {
    var show = input.type === 'password';
    input.type = show ? 'text' : 'password';
    this.textContent = show ? (cfg.t.hide || 'Masquer') : (cfg.t.show || 'Afficher');
  });
  input.addEventListener('input', hideError);
  form.addEventListener('submit', function (e) {
    e.preventDefault();
    var key = input.value.trim();
    if (!key) { showError(cfg.t.errKey); input.focus(); return; }
    busy();
    reader.unlock(key, { cfi: cfg.pos || undefined }).then(ok)
      .catch(function (e) { if (e && e.code !== 'RENDER_FAILED') showError(message(e)); })
      .then(finish);
  });

  // 4. Signataire distant NIP-46 (lot 2c) : Nip46Signer du bundle
  var rgo = document.getElementById('epubx-remote-go');
  if (rgo && cfg.remote) {
    rgo.addEventListener('click', function () {
      var uri = document.getElementById('epubx-bunker').value.trim();
      if (!uri) { showError(cfg.t.errBunker || 'Collez une URI bunker://…'); return; }
      var signer;
      try { signer = new EpubxReader.Nip46Signer(uri); }
      catch (e) { showError((e && e.message) || cfg.t.errSigner); return; }
      busy(cfg.t.waitSigner || 'En attente du signataire…');
      reader.unlockWithSigner(signer, { cfi: cfg.pos || undefined })
        .then(ok).catch(function (e) { if (e && e.code !== 'RENDER_FAILED') showError(message(e)); })
        .then(function () { try { signer.close(); } catch (e) {} finish(); });
    });
  }

  // 5. Position de lecture (CFI epub.js) : action interne signée, au plus toutes les 3 s
  var pending = null, lastSent = 0;
  function flushPos() {
    if (!pending) return;
    lastSent = Date.now();
    var p = pending; pending = null;
    location.href = cfg.act + 'epubx-pos?id=' + encodeURIComponent(cfg.id) +
      '&cfi=' + encodeURIComponent(p.cfi) + '&pct=' + Math.round((p.percentage || 0) * 100);
  }
  reader.addEventListener('epubx:relocated', function (e) {
    if (!e.detail || !e.detail.cfi) return;      // CFI fourni par epubx-reader ≥ 1.1.0
    pending = { cfi: e.detail.cfi, percentage: e.detail.percentage };
    if (Date.now() - lastSent > 3000) flushPos();
  });
  setInterval(flushPos, 5000);

  // 6. Fermer → retour à la bibliothèque
  reader.addEventListener('epubx:closed', function () { location.href = 'pb://books'; });
})();
```

Remarques :

- **Reprise de position** : `unlock(key, { cfi })` et `unlockWithSigner(signer, { cfi })`
  existent depuis `epubx-reader` 1.1.0 ; un CFI invalide est ignoré (reprise au début). Le
  composant doit être visible (non `hidden`) au moment de l'appel — c'est le cas ici.
- **Bouton NIP-07** : affiché uniquement si `window.nostr.nip44.decrypt` existe (après le lot
  2b). Si l'identité active du navigateur n'est pas celle de l'acheteur, le composant renvoie
  `NOT_RECIPIENT` (message avec le `npub` attendu) sans appeler `nip44.decrypt`.
- **Bunker** : bloc `details` affiché seulement si `cfg.remote` est vrai (et la CSP contient
  `connect-src wss:`). Ne jamais journaliser l'URI ni la laisser dans le DOM après usage.
- **Échec `RENDER_FAILED`** : le composant affiche déjà le message dans la zone de lecture.

**e) Bundle EPUBX dans le dépôt.** Copier
`packages/reader/dist/epubx-reader.global.js` (v1.2.0) dans le dépôt, par exemple
`ui_linux/epubx_reader_bundle.js`, avec un en-tête :

```js
/* EPUBX reader v1.2.0 — MIT — https://github.com/netvincennes/epubx — ne pas modifier */
```

Le lire une fois (cache module) et l'inliner dans le `<script>` avant la colle. Mettre à jour
le bundle et sa version en même temps que la spec ; vérifier après chaque mise à jour :
`grep -c '</script'` et `grep -c 'pb://action/'` doivent renvoyer 0 (c'est le cas de la
1.2.0). Taille : ~420 Ko.

**f) Taille.** Contrôler la taille des octets avant d'inliner : au-delà de **16 Mo**, afficher
une page d'avertissement (sans embarquer le fichier) : « Ce livre EPUBX est trop volumineux
pour la lecture intégrée (limite 16 Mo). Copiez le fichier et ouvrez-le avec une autre liseuse
EPUBX. »

### 6.4 `ui_linux/books_ui.py` — bibliothèque

- `_books_row` :
  - infos : pour un `.epubx`, ajouter `tr('chiffré (EPUBX) pour ' + court(npub), 'encrypted (EPUBX) for ' + court(npub))` ;
  - progression : si `epubx_pct`, afficher `tr('lu jusqu’à X %', 'read up to X %')` au lieu de la partie `pos[0]+1` ;
  - bouton Lire/Continuer : `_book_link(it)` inchangé (ouvre la page EPUBX) ;
  - menu « Ranger, convertir, supprimer » : pour `.epubx`, remplacer les exports TXT/HTML par
    `book-export?id=…&as=epubx` (« Copier le fichier EPUBX ») ; garder dossier, favori,
    supprimer ; masquer le bouton IA (`_book_ai_btn`) pour `.epubx`.
- `_render_library` : textes « Ajouter un fichier (EPUB, EPUBX, TXT, HTML) » et note sur les
  formats ; mention « Les livres EPUBX restent chiffrés : ils s'ouvrent avec la clé ou le
  signataire de leur acheteur. »
- `_ui_pick_book` (GTK `ui_linux/app.py`, Qt `ui_qt/app.py`) : ajouter `*.epubx` aux filtres
  dans les deux moteurs.
- `books_open_target` : accepter `.epubx` en plus de `.epub` pour le double-clic système (et
  l'association de fichiers du packaging si elle existe).
- `book-export` : branche `as == 'epubx'` → copier les octets d'origine
  (`Path(path).write_bytes(lib.file(it).read_bytes())`), sans `lib.open`.

### 6.5 Gabarit `_render_epubx_reader` (pseudo-code)

```python
def _render_epubx_reader(self, lang, it, query) -> str:
    tr = lambda fr, en: _t(lang, fr, en)
    lib = self._books()
    ident, title = it['id'], it.get('title') or '?'
    p = lib.file(it)
    if p is None or not p.is_file():
        ...
    data = p.read_bytes()                      # octets CHIFFRÉS uniquement
    if len(data) > EPUBX_MAX_INLINE:           # 16 Mo
        return self._render_epubx_too_big(lang, it)
    remote = EPUBX_REMOTE_SIGNER             # True si le lot 2c est livré
    cfg = {
        'id': ident, 'name': p.name,
        'fileB64': base64.b64encode(data).decode('ascii'),
        'pos': it.get('epubx_pos') or '',
        'act': 'pb://action/book-',            # sera signé par pb_sign_internal_html
        'remote': remote,
        't': { 'errRecipient': tr(...), 'errKey': tr(...), 'errAuth': tr(...),
               'errSigner': tr(...), 'errGeneric': tr(...), 'show': tr('Afficher', 'Show'),
               'hide': tr('Masquer', 'Hide'), 'wait': tr('Déchiffrement…', 'Decrypting…'),
               'waitSigner': tr('En attente du signataire…', 'Waiting for the signer…') },
    }
    body = ( ... nav, h1, auteur, <epubx-reader> + form a 3 zones ... 
             f"<script type='application/json' id='epubx-cfg'>{json.dumps(cfg).replace('</', '<\\/')}</script>" )
    csp = EPUBX_CSP + (" connect-src wss:;" if remote else "")
    return self._books_html(lang, title, body, EPUBX_BUNDLE + EPUBX_JS, EPUBX_CSS, csp=csp)
```

`EPUBX_BUNDLE` = contenu du fichier bundle (cache module) ; `EPUBX_JS` = colle du § 6.3 d
(constante). `_books_html` place `JS_COMMON` + `script` dans un même `<script>` : le bundle
(script classique qui enregistre `<epubx-reader>` et expose `EpubxReader`) doit précéder la
colle. La config JSON est lue en fin de `<body>`.

### 6.6 Pont `window.nostr.nip44` (lot 2b) — détail

Voir § 5.5 pour le code. Points d'attention :

- `NIP07_STUB_JS` est dans `core/nostr.py` ; `window.nostr` y est construit avec `pubkey`,
  `canSign`, `callNative`. Ajouter `nip44` à côté de `nip04`.
- `handle_nostr_bridge` (`ui_linux/app.py`) est utilisé par GTK et par Qt (`ui_qt/app.py` route
  les messages `__pbNostr:` vers `gtkapp.BrowserTab._on_nostr_script_message`).
- Le contrôle « mode anonyme » de `handle_nostr_bridge` cite déjà `nip44.encrypt`,
  `nip44.decrypt` : rien à ajouter pour le refus anonyme.
- Confirmation : pour `site != 'pb'`, réutiliser `self._nip07_ask(...)` (comme `signEvent`),
  avec un libellé clair ; pour `site == 'pb'` (pages internes générées par le navigateur),
  réponse directe. Le paramètre `canSign` du stub doit rester respecté (pas de clé → erreur).
- Vérifier les conversions : `pubkey` reçu = `sender_pubkey` du slot (64 hex x-only) ; accepter
  aussi `npub1…` ; `plaintext`/`ciphertext` sont des chaînes ; `nip44.decrypt` peut lever
  `ValueError` (MAC, version, longueur) → la convertir en `RuntimeError` pour que la promesse
  JS échoue proprement (le composant renvoie alors `SIGNER_ERROR`).
- Test unitaire Python : `nip44_encrypt(sk, other_pub, texte)` puis re-déchiffrement, et
  **vecteurs NIP-44** (ou au minimum un aller-retour avec `core/nostr_nip44.py`).
- Test navigateur : sur la page EPUBX, le bouton « Ouvrir avec mon compte Nostr » apparaît,
  ouvre le livre sans saisie de `nsec` ; vérifier que `window.nostr.nip44.decrypt` n'est pas
  disponible sur une page web externe sans confirmation.

### 6.7 Pages, titres et accessibilité

- Titre de l'onglet : `title` du livre (`_books_html`) ; URL interne `pb://books?read=<id>`.
- Clavier : le champ `nsec` a un `<label>` ; boutons `type="button"` ; Entrée soumet le
  formulaire ; le composant gère flèches, Échap, focus dans la zone de lecture (testé).
- Thème : le composant a ses thèmes clair/sépia/nuit ; possibilité d'initialiser
  `theme="nuit"` selon le thème de Private Browser (plus tard).
- Traduire les messages d'erreur par `err.code` ; le libellé `NOT_RECIPIENT` contient le `npub`
  attendu (l'afficher tel quel ou le reformuler).

---

## 7. Sécurité et vie privée — liste de contrôle

- [ ] Le `nsec` n'apparaît **jamais** dans une URL, une action `pb://action/…`, `library.json`,
      un journal, `tab._internal_uri`, le presse-papiers ou un message d'erreur.
- [ ] Le `nsec` saisi dans la page n'est **pas** envoyé à Python (seul le pont `window.nostr`
      utilise l'identité active, côté Python, sans l'exposer).
- [ ] L'EPUB en clair n'est **jamais** écrit sur disque ni conservé après la fermeture de la
      page ; la seule copie est en mémoire dans l'onglet.
- [ ] Le champ de clé est vidé après un déchiffrement réussi ; pas de « se souvenir de la clé ».
- [ ] La CSP de la page lecteur garde `default-src 'none'` ; `connect-src wss:` uniquement si
      le signataire distant est proposé ; aucune ressource externe, aucun CDN.
- [ ] L'URI `bunker://` (et son secret) n'est ni journalisée, ni stockée dans `library.json`,
      ni affichée après usage.
- [ ] `window.nostr.nip44.decrypt` : pages internes `pb://` seulement en direct ; sites web
      avec confirmation ; jamais en mode anonyme.
- [ ] Les liens externes contenus dans un EPUB n'ouvrent pas n'importe quoi dans la page
      interne (vérifier / neutraliser).
- [ ] `title`/`author` (en-tête non chiffré) affichés via `esc()` uniquement.
- [ ] Le mode privé continue de refuser l'import (`private_refused`) ; lecture locale possible.
- [ ] Le bundle embarqué est un fichier versionné du dépôt `netvincennes/epubx` (pas de CDN,
      pas de mise à jour silencieuse) ; `</script` et `pb://action/` absents.
- [ ] Un `.epubx` altéré ou d'une version inconnue est refusé proprement (vecteurs invalides).

---

## 8. Tests et recette

### 8.1 Tests Python (pytest)

- `read_header` : vecteurs valides v1 (2) et v2 (3) → version, titre, auteur, destinataire,
  slots ; vecteurs invalides v1 et v2 → `EpubxError` ; fichier tronqué, en-tête trop grand,
  JSON invalide.
- `Library.sync()` avec un dossier temporaire contenant un `.epubx` v2, un `.epubx` altéré
  (ignoré), un `.epub` normal : champs `format='epubx'`, `recipient`, `epubx_version`,
  `epubx_slots`, `epubx_signataire`, `chapters=1`.
- `add_file` d'un `.epubx`, `move`, `remove`, `copy_into` : fichier identique (SHA-256), champs
  `format`/`recipient`/`epubx_pos` conservés.
- Action `book-epubx-pos` : enregistre CFI et pourcentage sans recharger.
- `book-export&as=epubx` : copie exacte du chiffré ; TXT/HTML refusés pour un `.epubx`.
- Rendu : `render_books_page` sur un `.epubx` renvoie la page lecteur (pas `_render_reader`),
  contient `epubx-reader`, la config base64, la CSP dédiée, et **ne contient jamais** de clé.
- Pont : `nip44.encrypt/decrypt` aller-retour ; `site == 'pb'` sans confirmation ; `site` web
  avec `_nip07_ask` ; anonyme refusé.

### 8.2 Tests navigateur (Chromium headless d'abord, puis WebKitGTK et Qt)

- S'inspirer de `tools/check_example.mjs` (dépôt epubx) : état verrouillé, mauvaise clé, bonne
  clé, couverture, chapitre, thèmes, sommaire, flèches, position, fermeture.
- Scénarios dans l'application :
  1. Ajouter un `.epubx` (bouton et dépôt dans `books/`), vérifier la fiche et le cadenas.
  2. Ouvrir, taper la clé → livre lisible ; champ vidé ; rouvrir → position reprise.
  3. Bouton « Ouvrir avec mon compte Nostr » (lot 2b) : livre ouvert sans saisie ; vérifier
     qu'aucun `nsec` n'apparaît dans la page ; avec un compte qui n'est pas l'acheteur →
     message avec le `npub` attendu.
  4. Signataire distant NIP-46 (lot 2c) : avec un relais + bunker simulés en local
     (`ws://127.0.0.1`), ouvrir depuis le champ `bunker://…` ; URI invalide → message clair.
  5. Mauvaise clé → message ; `nsec` invalide → message ; fichier modifié d'un octet → échec
     propre, pas de plantage.
  6. Fichier v1 : lisible avec le `nsec`, pas avec un signataire (`SIGNER_NOT_SUPPORTED`).
  7. Ranger dans un dossier, renommer le fichier à la main, relancer `sync()`.
  8. Supprimer : rien d'autre que le `.epubx` n'est supprimé.
  9. Mode privé : import refusé, lecture d'un livre existant OK.
  10. GTK **et** Qt : mêmes parcours ; vérifier `crypto.subtle`, couverture, CSP, temps
      d'ouverture pour 0,5 Mo / 5 Mo / 15 Mo ; noter la limite réelle retenue.

### 8.3 Vecteurs

Pour valider rapidement le moteur crypto de chaque WebView, exécuter `spec/vectors-v2.json`
dans la page (décoder `file_base64`, `EpubX.decryptEpub` avec le `nsec` du vecteur, et
`EpubX.decryptEpubWithSigner` avec un signataire construit sur `signer_private_key_hex` via
`EpubX.nip44Decrypt`) : c'est le test le plus direct du couple WebCrypto + NIP-44 du moteur.

---

## 9. Découpage proposé

| Lot | Contenu | Livrable |
|---|---|---|
| **0 — Spikes** | WebCrypto + CSP + taille dans WebKitGTK et Qt ; connexion `wss://` depuis une page interne (si NIP-46) ; le bundle `epubx-reader` **1.2.0** est prêt (v2, `unlockWithSigner`, `Nip46Signer`, CFI) | Compte rendu : chemin crypto retenu, CSP validée, limite de taille |
| **1 — Bibliothèque** | `core/epubx.py` (v1 + v2), `BOOK_SUFFIXES`, `sync`, `add_file`, champs `format`/`recipient`/`epubx_version`/`epubx_slots`/`epubx_pos`, exports, filtre `.epubx`, `books_open_target`, tests pytest | Les `.epubx` sont listés, rangés, exportés ; Lire ouvre la page (verrouillée) |
| **2 — Page lecteur** | bundle embarqué, `_render_epubx_reader`, formulaire (nsec), CSP, position, erreurs localisées, fermeture → bibliothèque | Lecture d'un `.epubx` v1/v2 avec le `nsec`, GTK et Qt |
| **2b — Signataire du navigateur** | `window.nostr.nip44.encrypt/decrypt` (stub JS + `handle_nostr_bridge` via `core/nostr_nip44.py`), bouton « Ouvrir avec mon compte Nostr » (affiché si `window.nostr.nip44`), styles | Lecture sans `nsec` avec le compte Nostr du navigateur |
| **2c — Signataire distant NIP-46** | `connect-src wss:` sur la page lecteur, champ `bunker://…`, `Nip46Signer` du bundle, gestion des erreurs | Lecture avec un signataire distant (optionnel) |
| **3 — Finitions** | libellés EN, accessibilité, textes bibliothèque, mesure de taille, `CHANGELOG.md`, `browser_technicaldoc.md` | Recette complète § 8.2 |
| **4 — Parité (plus tard)** | voix Piper, Carnet IA, impression pour les `.epubx` : extraire le texte côté JS et le passer à Python (pont à définir), ou déchiffrer côté Python avec un canal sûr (option B) | Décision après usage |

Estimation indicative (lots 0–3) : lot 0 = 0,5–1 j ; lot 1 = 1–2 j ; lot 2 = 1–2 j ;
lot 2b = 0,5–1 j (pont Python + bouton) ; lot 2c = 0,5–1 j ; lot 3 = 0,5–1 j, selon les
surprises WebKitGTK (WebCrypto/CSP).

---

## 10. Questions ouvertes

1. **WebCrypto en GTK** : si `crypto.subtle` manque, préférer le schéma sécurisé (plus propre
   mais touche au chargement des onglets) ou le repli crypto pur JS (autonome, ~+50 Ko) ?
2. **Limite de taille** : 16 Mo convient-il, ou faut-il dès la v1 un service de fichier par
   schéma/handler pour les gros livres ?
3. **Signataire du navigateur** : `nip44.decrypt` accordé sans confirmation aux pages internes
   `pb://` (recommandé) ou avec une confirmation unique ? (La page lecteur est générée par le
   navigateur ; les sites web gardent la confirmation.)
4. **Signataire distant NIP-46** : à livrer dans la foulée (lot 2c, `connect-src wss:`) ou
   après, selon l'appétence pour l'ouverture réseau de la page lecteur ?
5. **Mémorisation de la clé** : aucune en v1 (recommandé) ; le mode « mon compte Nostr »
   couvre le cas de l'acheteur qui utilise son propre compte sans rien mémoriser.
6. **Parité des fonctions** (voix, IA, impression) : lot 4, après première utilisation.
7. **Android / autres WebView** : réutiliser `<epubx-reader>` + le pont signataire dans
   `proappli_browser_android` quand l'intégration desktop sera stabilisée.

---

## 11. Références internes (private-browser, 0.10.15)

- `core/books.py` — `BOOK_SUFFIXES`, `open_book`, `Library` (`file`, `sync`, `add_file`,
  `move`, `remove`, `copy_into`, `folder`).
- `ui_linux/books_ui.py` — `JS_COMMON` / `READER_JS`, `books_load`, `_books_push`,
  `handle_books_action`, `_books_action` (action `book-pos`…), `_books_html`, `_render_library`,
  `_books_row`, `_render_reader`, `books_open_target`.
- `ui_linux/app.py` — `pb_sign_internal_html`, `PB_ACTION_TOKEN`, `_load_html_signed`,
  interception `pb://books`, `_ui_pick_book`, `handle_nostr_bridge` (vers ~3390),
  `_active_nostr_keypair` (vers ~3211).
- `ui_qt/app.py` — `PbSchemeHandler`, schéma `pb` sécurisé (`SecureScheme`,
  `ContentSecurityPolicyIgnored`), `_ui_pick_book` (vers ~470), mapping `books` vers
  `render_books_page`, routage `__pbNostr:` vers `_on_nostr_script_message`.
- `core/nostr.py` — `NIP07_STUB_JS` (`window.nostr` : `getPublicKey`, `signEvent`, `getRelays`,
  `nip04` ; **à compléter avec `nip44`**).
- `core/nostr_nip44.py` — `encrypt(privhex_sender, pubhex_recipient, plaintext)`,
  `decrypt(privhex_recipient, pubhex_sender, payload_b64)`.
- `core/nostr_nip.py` — `nip19_decode`, `pubhex_from_npub`, `normalize_pubkey_hex`,
  `privhex_from_nsec`, `ensure_nostr_keys`.
