# PB Games SDK — couche commune des jeux proappli.com

Petite bibliothèque partagée par tous les jeux (« Mini Tanks », puis les suivants)
pour éviter de réécrire à chaque fois : identité, rooms, transport, classement.

Aucune dépendance, aucun build : un fichier JS et un endpoint PHP.

**Licence** : `pbgames.js` et cette documentation sont sous **MIT** (voir [LICENSE-MIT](LICENSE-MIT)) :
vous pouvez l'intégrer librement dans vos propres jeux, même fermés.
Le code serveur (`scores.php`, relais) reste sous AGPL-3.0-or-later, comme le reste de `packaging/proappli/`.

## Fichiers

```
_play/
  sdk/
    pbgames.js      bibliothèque client (window.PBGames)
    scores.php      stockage des scores signés (JSONL, par jeu)
  minitanks/
    index.php       jeu (lobby + liste des rooms + arène + classement)
    relay.php       rooms (6 joueurs max) + relais de messages (polling)
  scores/           données : <jeu>.jsonl (créé automatiquement)
  minitanks/rooms/  données des rooms (fichiers JSON, purge auto)
```

## Pourquoi le relais PHP et pas WebSocket

L'hébergement est mutualisé (PHP-FPM) et le WebKit de Private Browser n'expose
pas `RTCPeerConnection`. Le transport par polling PHP fonctionne partout, sans
Node.js, sans port à ouvrir, sans WebRTC. Latence observée : ~200–400 ms.

## API

### Identité (`PBGames.who()`, `PBGames.Scores`)

```js
const me = await PBGames.who();
// { pubkey, npub, name, signer }
```

- `signer` = un signataire NIP-07 est disponible (Private Browser l'expose via
  son pont interne, Firefox/Chrome via une extension).
- Sans signataire, le jeu reste jouable en « invité », mais pas de score.

Vérification d'un événement (Schnorr BIP-340, pur JS) :

```js
await PBGames.verifyEvent(ev);      // true/false (sha256 + Schnorr BIP-340 inclus)
```

### Rooms et transport (jusqu'à 6 joueurs, sans mot de passe)

```js
const net = PBGames.Net({ api: 'relay.php', pollMs: 110, name: 'Mon pseudo' });
await net.create();               // hôte : code à 6 caractères
await net.join('ABC123');        // joueur
const rooms = await net.list();  // [{ code, players, max, created, names }]

net.start((msg, env) => {
  // msg = charge utile JSON émise par un autre joueur
  // env.pid = pid de l'expéditeur (identifiant de session, 16 hex)
}, (players, hostPid, myPid, max) => {
  // liste des joueurs : [{ pid, name, host, verified }]
});

net.isHost;        // vrai si je suis l'hôte
net.players;       // roster courant
await net.post({ t: 'hello' });
await net.leave();
```

- Un seul endpoint : `relay.php` (actions `create`, `join`, `poll`, `post`, `leave`, `list`).
- **6 joueurs maximum** par room, réglé côté serveur (`MAX_PLAYERS`).
- Un joueur sans nouvelles pendant 30 s est retiré ; l'hôte est promu automatiquement.
- Pas de mot de passe : les rooms sont publiques et listées avec leur nombre de joueurs.
- `net.start` filtre automatiquement les messages envoyés par soi-même.

### Authentification par Nostr (hôte = vérificateur)

```js
// hôte
const nonce = PBGames.randomNonce();
net.post({ t: 'authreq', nonce, game: 'minitanks' });

// invité
const ev = await PBGames.signChallenge(nonce, 'minitanks'); // kind 22242
net.post({ t: 'auth', ev });

// hôte
const who = await PBGames.verifyChallenge(ev, nonce, 'minitanks', 300);
// { pubkey, npub } ou null
```

Pas de serveur d'authentification : l'hôte vérifie la signature, le nonce est
à usage unique, la fenêtre temporelle est de 5 minutes.

### Identité affichée (pseudo, avatars, npub)

```js
const me = PBGames.profile();          // { pubkey, npub, name, picture, avatar, seal }
PBGames.avatarHtml(pubkey, { picture, size: 26 });  // <img> prêt à insérer
```

- **Avatar généré** : portrait « Office Portraits » calculé depuis le npub, le même que dans Private Browser.
  Les dessins (`office-portraits.json`, à côté de `pbgames.js`) se chargent au premier avatar demandé ; une
  silhouette grise les précède et se remplace toute seule.
- **Photo publiée** : si `picture` (URL http/https) existe, elle est affichée, avec le
  sceau npub en petit par-dessus — donc **deux images** quand une photo existe.
- **Pseudo** : `profile().name`, sinon le pseudo fourni à la room, sinon « Joueur ».
- **npub** : à afficher en petit (`PBGames.npubShort`), jamais sur le rendu du jeu.

Private Browser injecte `window.__pb_profile` (nom, photo publiée, avatar généré, npub)
à chaque page ; le relais stocke `pubkey` et `picture` par joueur, et les scores
transportent le pseudo et la photo dans des tags signés (`name`, `picture`).

### Classement

```js
await PBGames.Scores.submit('monjeu', 42, { mode: '1v1' });
const top = await PBGames.Scores.top('monjeu', { best: 10 });
// [{ pubkey, npub, name, score, at, verified }]
```

- Événement Nostr `kind 30078`, tags `d` et `game`, contenu JSON `{game, score}`.
- Le serveur **ne vérifie pas** les signatures : il stocke seulement.
- La vérification (sha256 de l'id + Schnorr BIP-340) se fait dans le navigateur,
  avec cache `localStorage` des événements déjà vérifiés.
- Limites : contenu ≤ 2000 octets, 1500 événements conservés par jeu, un score
  par événement, meilleur score par `pubkey` affiché.

## Intégrer identité + scores dans un jeu (2 lignes)

```html
<script src="https://proappli.com/_play/sdk/pbgames.js?v=1.9.0"></script>
<script>
  window.__ui = PBGames.ui({ game: 'chess', best: 5 });
  // à la fin d'une partie :
  window.__ui.submit(score, { mode: 'solo' });
</script>
```

`PBGames.ui({game})` ajoute un petit panneau (avatar + pseudo + npub court, bouton 🏆) et le mur
des meilleurs scores (avatars, pseudos, npub court, score). Le point d'entrée des scores et le
CORS sont déjà configurés. Les jeux locaux (`pb://play/chess`, `pb://play/pingouins`) utilisent
ce mécanisme ; `multijoueur` se branche avec `PBGames.Net` (mêmes rooms/relais que Mini Tanks).


### Invite d'installation et pourboire zap (v1.9.0+)

- **Au démarrage** : dès que `pbgames.js` est chargé dans un navigateur ordinaire (hors
  Private Browser), `PBGames.installPrompt()` affiche une invitation à installer Private Browser
  avec le lien `https://proappli.com/appli/webpages/desktop.php`. Elle est fermable et n'est
  affichée qu'une fois par session ; elle n'apparaît jamais dans Private Browser
  (`PBGames.isInPrivateBrowser()`).
- **À la fin d'une partie** : `PBGames.supportNudge()` (appelé par `PBGames.ui().submit()` et
  par les jeux qui l'invoquent directement) affiche un encart « pourboire zap » avec un bouton
  vers `pb://donate` dans Private Browser, ou vers
  `https://proappli.com/_play/soutenir.html#zap` sur le web.

## Ajouter un jeu

1. Créer `_play/<jeu>/index.php` (page + lobby) et réutiliser `relay.php`
   (un seul endpoint : rooms + relais).
2. Charger `<script src="../sdk/pbgames.js"></script>`.
3. Utiliser `PBGames.Net` pour la room et `PBGames.Scores` pour le classement.
4. Côté serveur : rien à installer, `_play/scores/` doit être inscriptible.

## Limites connues (prototype)

- Relais PHP : ~200–400 ms, pas de reconnexion automatique.
- Hôte autoritaire : si l'hôte quitte, la partie s'arrête.
- Anti-triche faible : les scores sont signés par l'identité, mais un client
  modifié peut signer un score inventé. Un serveur de jeu fera foi plus tard.
- Pas de TURN/WebRTC : inutile ici puisque tout passe par le relais.
