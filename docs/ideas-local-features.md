# Idées locales (faisables en solo)

- Tout local par défaut : réglages, favoris, historique, stats dans le profil local (SQLite/JSON).
- Zéro compte obligatoire.
- Export/import ouvert (JSON/HTML pour favoris, JSON pour réglages/historique).
- Listes de blocage embarquées + mise à jour depuis une URL miroir (statique), cache local.
- DNS/DoH au choix (AdGuard, Quad9, serveur perso, custom).
- Détection phishing/malware par listes locales embarquées (pas d’appel API externe).
- Traduction/correction locales : seulement si moteur local léger disponible; sinon à traiter comme option future.

## Limites honnêtes
- WebView = moteur système : pas d’anonymat fort ni d’anti-fingerprinting profond.
- Le DNS DoH doit être imposé au niveau réseau pour être effectif partout (étape suivante).
