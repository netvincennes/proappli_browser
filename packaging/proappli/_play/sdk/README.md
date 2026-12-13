# PB Games SDK — couche commune des jeux proappli.com

Petite bibliothèque partagée par tous les jeux (« Mini Tanks », puis les suivants)
pour éviter de réécrire à chaque fois : identité, rooms, transport, classement.

Aucune dépendance, aucun build : un fichier JS et un endpoint PHP.

## Fichiers

```
_play/
  sdk/
    pbgames.js      bibliothèque client (window.PBGames)
    scores.php      stockage des scores signés (JSONL, par jeu)
  minitanks/
    index.php       jeu (lobby + arène + classement)
    signal.php      création / connexion de rooms
    relay.php       relais de messages (polling)
  scores/           données : <jeu>.jsonl (créé automatiquement)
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

### Rooms et transport

```js
const net = PBGames.Net({ signal: 'signal.php', relay: 'relay.php', pollMs: 100 });
await net.create();            // hôte : code à 6 caractères
await net.join('ABC123');      // invité
net.start(msg => { ... });     // messages de l'autre joueur (objets JSON)
await net.post({ t: 'hello' }); // envoi
await net.leave();
```

`net.start` filtre automatiquement les messages de sa propre rôle.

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

## Ajouter un jeu

1. Créer `_play/<jeu>/index.php` (page + lobby) et copier `signal.php`/`relay.php`
   ou les partager.
2. Charger `<script src="../sdk/pbgames.js"></script>`.
3. Utiliser `PBGames.Net` pour la room et `PBGames.Scores` pour le classement.
4. Côté serveur : rien à installer, `_play/scores/` doit être inscriptible.

## Limites connues (prototype)

- Relais PHP : ~200–400 ms, pas de reconnexion automatique.
- Hôte autoritaire : si l'hôte quitte, la partie s'arrête.
- Anti-triche faible : les scores sont signés par l'identité, mais un client
  modifié peut signer un score inventé. Un serveur de jeu fera foi plus tard.
- Pas de TURN/WebRTC : inutile ici puisque tout passe par le relais.
