# Discussion en direct (WebRTC + Nostr) : préparation

Rien n'est encore programmé. Ordre décidé le 19 décembre 2026 : discussion écrite, appels audio puis vidéo, partage d'écran en lecture seule, fichiers.

## Normes Nostr (vérifiées le 31 décembre 2026)

| Besoin | Norme | État |
|---|---|---|
| Messages écrits | NIP-17 (kind 1059, chiffrement NIP-44) | officielle, déjà dans `core/nostr_nip17.py` |
| Appels audio et vidéo | NIP-AC, proposition 2301 : kinds 25050 (appel), 25051 (réponse), 25052 (ICE), 25053 (fin), 25054 (refus), 25055 (renégociation), emballés en kind 21059 | brouillon ouvert, écrit d'après Amethyst ; peut changer |
| Fichiers et données en direct | proposition 2461 (kind 21600), aussi nommée NIP-AC | brouillon ouvert, kind provisoire |
| Petits fichiers en ligne | Blossom (BUD-01, BUD-02) | fait : `core/blossom.py` |

La proposition 2301 est réservée aux appels : ne pas l'utiliser pour les fichiers. NIP-100 (proposition 363) est l'ancienne version, non compatible.

## Moteurs

- Windows et Mac (Qt WebEngine) : `RTCPeerConnection` présent.
- Linux (WebKitGTK d'Ubuntu) : absent, même avec `enable_webrtc`. Piste : une fenêtre d'appel Qt WebEngine, commune aux trois systèmes.
- Android (WebView) : à vérifier.

## À prévoir

- Un appel direct montre l'adresse IP à l'autre personne : le dire, et n'accepter que les contacts par défaut.
- Certains réseaux bloquent la connexion directe : il faudra un relais TURN.
