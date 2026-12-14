# Private Browser (MVP Linux)

Navigateur web Linux orienté vie privée, prototype MVP.

## Objectifs
- **Vie privée** : pas de télémétrie, mode privé, nettoyage facile des données
- **Blocage** : DNS AdGuard (DoH) + filtrage type adblock (listes noires/blanches)
- **Nostr (base)** : injection NIP-07 prévue (squelette)

## Architecture
- `core/` : logique réutilisable (config, filtrage, DNS DoH, Nostr)
- `ui_linux/` : interface GTK4 + WebKitGTK
- `data/` : listes de blocage par défaut
- `profiles/` : profils locaux (créé à l’exécution)

## Dépendances (Linux Mint / Ubuntu)
```bash
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-webkit-6.0
```

## Lancer
```bash
python3 -m ui_linux.app
```

## Fonctionnalités MVP actuelles
- Tout local par défaut, zéro compte, pas de télémétrie.
- Onglets normaux/privés, barre URL + recherche, navigation de base.
- Blocage navigation + sous-requêtes via WebKit content filters + listes noires/blanches.
- Bouton bouclier 🛡 par site (compteur + actions rapides).
- Niveau de protection simple : Standard / Strict / Off.
- HTTPS-only, nettoyage des paramètres de tracking dans les URL (utm, fbclid, gclid...).
- Moteur de recherche au choix (DuckDuckGo, Startpage, Brave, Qwant).
- Résolveur DNS DoH au choix (AdGuard, custom) pour les tests/contrôles côté cœur.
- Listes de blocage embarquées + mise à jour d’une blocklist en ligne (cache local).
- Favoris (fichier JSON ouvert), historique local (SQLite), stats domaines bloqués (local).
- Export/import ouvert (settings/bookmarks/history JSON).
- Menu: autoriser/bloquer site, gérer listes, nettoyage global ou par site, test DNS.
- Option d’effacement des données à la fermeture.
- Nostr: identité locale placeholder + stub NIP-07 injecté (`window.nostr`).
- Petites annonces Nostr (NIP-99, kind 30402) : page `pb://ads`, publication signée, filtres locaux, statut vendu, suppression (kind 5).
- Géolocalisation des annonces : geohash `g` (précision pays → quartier), « Autour de moi » (2–300 km) via votre ville météo, GeoClue2, pays approximatif par IP (avec consentement) ou coordonnées manuelles ; distances calculées hors ligne.
- Contacts locaux (`pb://contacts`) : surnom + note libre, score de confiance local détaillé (profil, ancienneté, activité, engagement, réseau).
- Fil public Nostr (`pb://feed`) : notes, republications et articles NIP-23, mode Suivis alimenté par vos abonnements, annonces NIP-99 ; suivre un compte en un clic.

## Notes MVP
- Le blocage de requêtes s’appuie sur les listes noires/blanches du cœur (`data/blacklist.txt`, `data/whitelist.txt`).
- Le résolveur DoH AdGuard est intégré côté cœur (utilisable pour la résolution applicative / test DNS).
- WebKitGTK gère aussi le réseau interne ; le filtrage URL est appliqué via les mécanismes WebKit (content filters + policy).
- Portage futur : Windows (WebView2) et Android (WebView) en réutilisant `core/`.
