# Idée plus tard — Intégration KeePassXC

Objectif : se comporter comme un client compatible KeePassXC-Browser, sans réimplémenter un gestionnaire de mots de passe.

## Principe

- KeePassXC expose un protocole chiffré (NaCl crypto_box).
- Le navigateur échange des clés, s’associe une fois, puis demande des identifiants pour l’URL réelle de la page.
- Implémentation recommandée : réutiliser la logique/protocole existant (référence : crates Rust `kpx` / `keepassxc-client`) plutôt que réécrire le chiffrement.

## Étapes MVP (quand on le fera)

1. Prototype Rust : `change-public-keys` puis `associate`.
2. Stocker la clé d’identification en lieu sûr (trousseau système si possible).
3. `get-logins` pour une URL donnée (console).
4. UI navigateur : sélection explicite par l’utilisateur, remplissage minimal.

## Sécurité

- Envoyer uniquement l’URL réelle/finale de la page à KeePassXC.
- Ne jamais contourner la confirmation KeePassXC.
- Ne garder les secrets en mémoire que le temps nécessaire (`zeroize` côté Rust).
- Ne pas exposer les identifiants au contenu de page avant action utilisateur.

## Notes

- Prévoir d’abord Linux (socket/proxy à confirmer selon distro/Flatpak).
- Fixer une version minimale KeePassXC supportée.
- Passkeys/TOTP : plus tard.
