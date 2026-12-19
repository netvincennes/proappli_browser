# Politique de sécurité

Private Browser est en **bêta**. Seule la dernière version publiée reçoit des correctifs de sécurité.

## Signaler une faille

**N'ouvrez pas d'issue publique pour une faille de sécurité.**

Utilisez le signalement privé de GitHub : onglet **Security** du dépôt, puis **Report a vulnerability**.
Vous pouvez aussi écrire à contact@proappli.com, avec « SECURITE » dans l'objet.

Merci d'indiquer :
- la version (page `pb://about`) et le système ;
- les étapes pour reproduire la faille et son impact ;
- si possible une page de démonstration minimale.

Vous recevrez un accusé de réception sous 7 jours. Une fois le correctif publié, nous vous créditerons si vous le souhaitez.

## Points particulièrement sensibles

- Stockage des clés privées Nostr et des mots de passe de messagerie.
- Pages internes `pb://` : un site web ne doit jamais pouvoir les ouvrir ni leur envoyer de commandes.
- Signature Nostr (`window.nostr`, NIP-07) demandée par un site.
- Contournement du blocage, de HTTPS uniquement ou du mode privé.

## Limites connues de la bêta

- Clé privée Nostr et mots de passe mail sont chiffrés, mais un programme lancé dans la même session peut demander
  la clé au trousseau. Sans trousseau (Linux), la clé est dans le profil (`profile.key`, droits 0600).
- Les jeux de proappli.com partagent leur domaine avec des sites de clients : après un clic, une page de ce domaine
  pourrait ouvrir un jeu et y lire votre clé publique (jamais la clé privée, ni signer sans votre accord).
- Le DNS sécurisé (DoH) sert aux contrôles du navigateur ; WebKitGTK utilise le DNS du système pour charger les pages.

