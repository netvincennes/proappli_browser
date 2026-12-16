# Documentation technique — envoi vers un écran (TV, vidéoprojecteur)

Statut : **planification**. Rien n'est implémenté.

## Objectif
- Depuis Private Browser, envoyer en quelques clics une **adresse**, une **vidéo**, une **chaîne TV** ou un **fichier du PC** vers la TV ou le vidéoprojecteur de l'utilisateur, **quelle que soit sa marque**.
- Détecter seul les écrans présents sur le réseau local : l'utilisateur choisit dans une liste, sans rien configurer dans le cas courant.
- Piloter la lecture depuis le navigateur : lecture, pause, arrêt, volume, position.
- Cibles : Linux d'abord, Windows ensuite (détection et envoi identiques ; seule la lecture locale diffère).

## Principe
```
Page, pb://tv, fichier ──> core/ecrans/ ──> pilote du protocole ──> écran
                              │
                              └── relais local (si besoin) <── l'écran y lit le flux
```
Un écran est décrit par un modèle commun, quel que soit le protocole :
`Ecran { id, nom, protocole, adresse, capacites: {url_page, video, hls, dash, fichier, youtube, volume, position} }`.

## Protocoles

| Protocole | Appareils | Détection | Bibliothèque | Priorité |
|---|---|---|---|---|
| DLNA / UPnP AVTransport | Samsung, LG, Sony, Panasonic, nombreux projecteurs, Kodi, consoles | SSDP (`urn:schemas-upnp-org:device:MediaRenderer:1`) | `async-upnp-client` (Apache-2.0) | 1 |
| ADB | Android non certifiés (projecteurs, boîtiers), Fire TV ; mode développeur requis | port 5555, mDNS `_adb._tcp` | binaire `adb` | 1 |
| Google Cast | Chromecast, Google TV / Android TV certifiées | mDNS `_googlecast._tcp` | `pychromecast` (MIT) | 2 |
| AirPlay | Apple TV, Samsung / LG récents, certains Roku | mDNS `_airplay._tcp` | `pyatv` (MIT) | 3 |
| Roku ECP, Kodi JSON-RPC | Roku, Kodi | SSDP, port 8080 | requêtes HTTP | 4 |

Solutions de secours, si aucun protocole ne répond :
- **Deuxième écran du PC** (HDMI) : fenêtre plein écran sur l'écran choisi, lecteur local.
- **Miracast** (recopie d'écran) : beaucoup de projecteurs le reçoivent ; côté Linux, GNOME Network Displays. Recopie tout l'écran, avec une latence notable.

### Notes par protocole
- **DLNA** : `SetAVTransportURI` (avec métadonnées DIDL-Lite : titre, type MIME) puis `Play`. MP4 presque toujours lu ; HLS selon les modèles. Le type MIME annoncé compte : certains écrans refusent un flux mal typé.
- **ADB** : `am start -a android.intent.action.VIEW -d <url> -t <type>`, avec un paquet visé si présent (VLC pour la vidéo, un navigateur pour une page). Accès complet à l'appareil : ne l'utiliser que pour un écran ajouté et confirmé par l'utilisateur. Expérience acquise : outil `telecommande-projecteur` (`~/mydev/telecommande-projecteur`).
- **Google Cast** : récepteur « Default Media Receiver ». Il lit le HLS avec un lecteur web, donc exige l'en-tête CORS : la plupart des chaînes TV ne l'envoient pas, d'où le passage par le relais local. La lecture YouTube passe par l'application YouTube de l'écran (contrôleur YouTube de `pychromecast`).
- **AirPlay** : AirPlay 2 demande un appairage par code PIN, une seule fois, géré par `pyatv`. Identifiants à ranger dans le profil, chiffrés comme les autres secrets.

## Ce qu'on envoie
1. **Adresse de la page** : seulement vers un écran qui a un navigateur (ADB, certains écrans Cast).
2. **Vidéo de la page** : flux repéré parmi les chargements de la page (`resource-load-started` de WebKit : `.m3u8`, `.mpd`, `video/*`) ou dans les balises `<video>`. On propose la meilleure qualité, sinon on laisse choisir.
3. **Chaîne TV** (`pb://tv`) : flux de la chaîne, issu du module guide TV partagé.
4. **Fichier du PC** : servi par le relais local.
5. **Liens des plateformes vidéo** : voir « Étape suivante ».

## Relais local
Petit serveur HTTP lancé à la demande, arrêté à la fermeture ou après inactivité.
- Écoute sur l'adresse du PC **côté écran** (route vers l'écran), port aléatoire.
- **Ne sert que l'écran choisi** (adresse IP vérifiée) et **seulement les éléments publiés**, sous une clé aléatoire dans l'adresse.
- Prend en charge les requêtes partielles (`Range`) : avance rapide et reprise.
- **Fichiers** : envoi direct, sans copie sur l'écran.
- **Flux distants** : ajoute les en-têtes exigés par la source (`User-Agent`, `Referer`, issus de `#EXTVLCOPT` ou du site) et l'en-tête CORS pour Google Cast. Les playlists HLS sont réécrites pour que les morceaux passent aussi par le relais.
- Plus tard : conversion à la volée avec GStreamer (déjà requis par WebKitGTK) quand l'écran ne lit pas le format (MKV, HEVC, audio séparé).

Base existante : `diffusion.py` de `telecommande-projecteur` (fichiers, `Range`, accès réservé à une adresse IP, testé avec un projecteur Android).

## Interface
- Bouton **« Envoyer vers un écran »** dans la barre d'outils ; il est actif quand un écran est connu ou détecté.
- Menu : liste des écrans détectés (icône du protocole, nom), puis le choix de ce qu'on envoie (page, vidéo repérée, fichier…).
- Bouton « Envoyer » sur chaque chaîne de `pb://tv` et chaque vidéo de `pb://videos`.
- Petite **barre de contrôle** après l'envoi : lecture/pause, arrêt, volume, nom de l'écran.
- Écran par défaut mémorisé : un clic suffit les fois suivantes.

## Sécurité et vie privée
- Toute action passe par le jeton de session `pb://action/` : **un site web ne peut jamais envoyer seul vers un écran**.
- **Confirmation à la première utilisation de chaque écran** ; liste des écrans autorisés dans les réglages, avec suppression possible.
- ADB : avertir que l'accès donne le contrôle complet de l'appareil et que l'écran l'expose à tout le réseau local.
- La détection reste locale (mDNS, SSDP) : aucune requête vers l'extérieur.
- En navigation privée : pas de mémorisation des écrans ni de l'historique des envois.

## Performance et activation
Règle : **aucun coût tant que la fonction ne sert pas.**
- **Réglage « Envoi vers un écran »** dans les paramètres, **désactivé par défaut**. Désactivé : pas de bouton dans la barre d'outils, aucune bibliothèque chargée, aucune écoute réseau.
- Activé, rien ne tourne au démarrage du navigateur :
  - bibliothèques importées seulement à la première ouverture du menu (import paresseux) ;
  - détection des écrans lancée à l'ouverture du menu, limitée à quelques secondes, dans un fil séparé : l'interface ne se bloque jamais ;
  - liste des écrans gardée quelques minutes en mémoire, pour que le menu s'ouvre ensuite instantanément ;
  - relais local démarré seulement pendant un envoi, puis arrêté après quelques minutes sans lecture.
- Repérage des vidéos dans les pages : seul ajout permanent quand la fonction est active, réduit à un test de l'adresse de chaque ressource chargée (extension, type) ; il peut avoir son propre réglage.
- À mesurer à l'étape 0 : temps de démarrage du navigateur et mémoire, avec et sans la fonction ; l'écart attendu doit rester nul quand elle est désactivée.

## Dépendances
`zeroconf`, `async-upnp-client`, `pychromecast`, `pyatv` : licences libres (MIT, Apache-2.0, LGPL pour `zeroconf`), à ajouter à `THIRD_PARTY_LICENSES.md` et aux paquets. Chargement paresseux : le navigateur démarre même si une bibliothèque manque, le protocole correspondant est alors simplement absent.

## Étapes
### Étape 0 — Validation (1 sem.)
- Recenser les écrans de test : projecteur Android (ADB), au moins une TV DLNA, un Chromecast si possible.
- Vérifier si l'appli « Cast » du projecteur expose un récepteur DLNA ou AirPlay quand elle est ouverte.
- Tester la lecture MP4 et HLS sur chacun, avec et sans relais.
- Livrable : tableau de compatibilité par écran et par format.

### Étape 1 — DLNA et ADB (2 sem.)
- `core/ecrans/` : modèle `Ecran`, détection SSDP et ADB, pilotes DLNA et ADB, relais (fichiers et flux).
- Bouton et menu « Envoyer vers un écran », barre de contrôle.
- Livrable : envoi d'une vidéo de page, d'une chaîne TV et d'un fichier vers DLNA et ADB.

### Étape 2 — Google Cast (1–2 sem.)
- Pilote Cast, réécriture HLS et CORS dans le relais.
- Livrable : chaînes TV lues sur un Chromecast.

### Étape 3 — AirPlay, Roku, Kodi (2 sem.)
- Pilotes et appairage AirPlay.

### Étape 4 — Repérage des vidéos et conversion (2 sem.)
- Repérage des flux dans les pages, choix de la qualité.
- Conversion GStreamer à la volée.

## Étape suivante : liens YouTube, Odysee, CrowdBunker (à réfléchir)
Ces liens existent déjà dans Private Browser (`core/videos.py`, `core/video_subscriptions.py`, `core/alt_frontends.py`). Pistes :
- **CrowdBunker** : `_resolve_crowdbunker` renvoie déjà les flux HLS et DASH (`variants`). On envoie le HLS directement ; c'est le cas le plus simple.
- **Odysee** : l'API Odysee (`get`) donne une adresse de lecture (MP4 ou HLS) à partir du nom du contenu ; à ajouter à `_resolve_odysee`, qui ne renvoie aujourd'hui que l'adresse de la page.
- **YouTube** :
  - Google Cast : ouverture dans l'application YouTube de l'écran ; la solution la plus fiable.
  - ADB : ouverture dans l'appli de l'écran par son adresse (YouTube, ou SmartTube si présent : sans publicité).
  - DLNA, AirPlay : extraction du flux avec `yt-dlp` (déjà utilisé pour les abonnements). Limites : adresses temporaires et liées à l'adresse IP du PC (donc passage par le relais), audio et vidéo séparés au-delà du 720p (format combiné 720p, ou assemblage dans le relais).
- Envoi direct depuis `pb://videos` et depuis les abonnements.
