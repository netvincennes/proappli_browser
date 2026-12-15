# Historique des versions

Format inspiré de [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/).

## [Non publié] — préparation de la bêta publique
- Licence GPL-3.0-or-later pour le navigateur, AGPL-3.0-or-later pour la partie serveur `packaging/proappli/`, MIT pour le SDK de jeux `pbgames.js`.
- README mis à jour, politique de sécurité, liste des licences tierces, modèles de signalement de bug.

## 0.2.x
- Jeux : quiz multijoueur et solo, échecs et casse-briques déplacés sur proappli.com, SDK de jeux 1.6.
- Fil Nostr unifié : notes, articles, forums et annonces dans `pb://feed`, publication depuis toutes les vues.
- Page de don (Lightning) sans aucun secret embarqué.
- Navigation : icônes de menu, correctif d'iframes YouTube qui détournaient l'onglet.

## 0.1.6
- Position des annonces via la ville météo ou l'IP (avec consentement), précision pays.

## 0.1.5
- Géolocalisation des annonces, contacts avec notes libres et score de confiance.

## 0.1.4
- Petites annonces Nostr (NIP-99), abonnements vidéo, zaps Blink.
- Plus aucun compte créé automatiquement ; assistant de démarrage ; contrôle anti-fuite de clés à la construction des paquets.

## 0.1.3
- Forums et messages privés Nostr, `pb://videos`, mail, traductions.

## 0.1.2
- Client mail, traductions, météo, jeux.

## 0.1.0
- Première version MVP : GTK / WebKit2GTK, thèmes, identités Nostr et I2P, RSS, radios.
