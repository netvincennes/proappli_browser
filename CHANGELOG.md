# Historique des versions

Format inspiré de [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/).

## 0.10.17-beta — 2027-01-02
- Livres protégés `.epubx` (format ouvert EPUBX 2) dans `pb://books` : Private Browser cherche parmi tous vos comptes celui qui a acheté le livre, puis l'ouvre sans rien demander. Le livre est déchiffré en mémoire seulement. Lecture à voix haute permise ; copie, impression et question à l'IA limitées à un extrait de 1 000 caractères.

## 0.10.16-beta — 2027-01-02

- **Sites Nostr, autorisations séparées :** connaître votre identité, signer, chiffrer et lire vos messages sont quatre accords différents. « Toujours » ne vaut que pour celui qui est demandé. Nouvel écran « Sites autorisés (Nostr)… » dans le menu du profil pour les retirer.
- **Messages chiffrés pour les sites :** `window.nostr` propose `nip44`, et `nip04` fonctionne aussi sur ordinateur.
- **Windows et Mac :** dans plusieurs fenêtres, des boutons, cases à cocher et listes ne réagissaient pas (par exemple « Afficher la clé »). C'est corrigé.
- Une seule question à la fois, et un refus vaut pour toute la série. Si l'onglet change de site, la réponse est abandonnée.

## 0.10.15-beta — 2027-01-02

- **Importer une clé Nostr (important) :** la clé importée crée maintenant un nouveau compte. Avant, elle remplaçait la clé du compte sélectionné. Un compte déjà présent n'est pas créé en double, et si une clé est remplacée, une copie chiffrée de l'ancienne est gardée.

## 0.10.14-beta — 2027-01-02

- **Avatars plus visibles :** vos profils ont leur visage dans « Mes adresses » (page Contacts), et les avatars sont deux fois plus grands dans Contacts et Zaps. Si une photo publiée n'existe plus, le visage calculé la remplace au lieu d'un cadre vide.
- **Taxi Gaga 1.9.1** (déjà en ligne) : camions-tremplins, panneaux absurdes, feux fantaisistes, manifestants qui barrent la rue.

## 0.10.13-beta — 2027-01-02

- **Lunettes des avatars redessinées :** verres transparents, formes bien distinctes et montures de sept couleurs. Avant, la couleur des montures ne se voyait pas : elles paraissaient toutes noires. Le reste du visage ne change pas ; les profils existants sont redessinés au démarrage.

## 0.10.12-beta — 2027-01-02

- **Nouveaux avatars Nostr :** de vrais portraits « Office Portraits » (David J. Chemla, CC0) remplacent les anciens dessins. Le visage vient du npub, sans réseau : il est le même sous Linux, Windows, Mac, Android et dans les jeux. Les profils existants changent de visage au premier démarrage. Les autres applications peuvent les reprendre librement : https://github.com/netvincennes/proappli-avatars
- **Menus plus courts :** chaque commande à un seul endroit, longues listes rangées en sous-menus.

## 0.10.11-beta — 2027-01-01

- **Français et anglais partout :** menus, fenêtres, messages, météo, jeux, courrier, musique et annonces suivent la langue choisie. Une centaine de phrases qui n'existaient qu'en anglais sont maintenant en français.
- **Prêt pour d'autres langues :** chaque langue ajoutée est un seul fichier, `data/lang/<code>.json`, créé par `python3 tools/langues.py modele es Español`. Une phrase non traduite reste en anglais.
- **Taxi Gaga 1.3.2** (déjà en ligne) : sur téléphone, joystick et klaxon à droite, flèches retirées, boutons plus clairs, klaxon plus puissant.

## 0.10.10-beta — 2026-12-31

- **Transcrire un son ou une vidéo en texte :** bouton 📝 dans Ma musique et Mes vidéos. Tout se fait sur l'ordinateur, sans Internet après une première installation de 145 Mo (français, anglais, allemand, espagnol). Le texte, avec les minutes, va dans Mes fichiers › documents et s'ouvre aussitôt. Avancement et bouton Arrêter ; des sous-titres posés à côté du fichier (.srt, .vtt) sont repris tels quels.
- **Taxi Gaga 1.3** (déjà en ligne) : six cabriolets réalistes inspirés de voitures connues, avec une plaque « TAXI GAGA » ; joystick tactile sur téléphone ; visages, mains et tenues refaits, trois musiques rapides, barrages de police, radars à écraser, manifestants, et klaxon qui dégage la route.

## 0.10.9-beta — 2026-12-31

- **Nouveau jeu Taxi Gaga** (`pb://play`) : un taxi dans les vraies rues de Paris et de Vincennes, en 3D : cinq chauffeurs, six taxis, défis, tremplins et police maladroite. Clavier, manette ou doigt, classement Nostr.

## 0.10.8-beta — 2026-12-31

- **Son des vidéos (Linux) :** une vidéo coupée ou baissée sur un site ne rend plus muette la suivante. Le système gardait un seul réglage pour toutes les vidéos.
- **Connexion par Google, Facebook ou Apple sur un site (Linux) :** la fenêtre de connexion reste liée au site, qui reçoit enfin la réponse. Avant, il ne se passait rien. Elle se ferme ensuite seule, sur tous les systèmes, avec retour à la page de départ.
- **Protection « Désactivée » (Linux) :** les cookies des autres sites sont vraiment acceptés.

## 0.10.7-beta — 2026-12-31

- **Mes fichiers › Liens partagés et envoi :** vos liens Blossom sont gardés ; on peut les copier, retrouver les anciens et supprimer un fichier du serveur. Un fichier de Mes fichiers se partage par un lien public. Raccourci vers PairDrop pour envoyer un gros fichier sans rien laisser en ligne (sous Linux, dans l'autre navigateur).
- **Mes vidéos et Ma musique :** bouton « ✕ Fermer » (ou touche Échap) pour fermer le lecteur, et 🗑 pour mettre un fichier à la corbeille, après confirmation.
- **Mac :** même numéro de version que Linux et Windows ; les « versions d'essai » numérotées s'arrêtent à l'essai 8 (0.10.6).
- **Téléchargement en cours :** un petit cercle tourne à côté de ⬇, avec le pourcentage quand il est connu. Il reste fixe si vous avez demandé moins d'animations à votre bureau (Linux).
- **Rester connecté (Linux) :** les connexions aux sites sont maintenant gardées après la fermeture ; avant, tout était oublié. Le fichier n'est lisible que par vous. Les onglets privés et « Nettoyer les données à la fermeture » effacent toujours tout.
- **Facebook, Google, TikTok, X… isolés :** en protection Standard, ils ne peuvent plus lire leurs cookies depuis les autres sites. Linux refuse tous les cookies tiers ; Windows et Mac refusent ceux des grands réseaux (tous en protection Stricte).
- **Bouton ⬇ :** il ouvre un menu avec toutes les façons de télécharger (vidéo seule en MP4 ou son en MP3 d'un clic, ou au choix vidéo, musique, images, texte, transcription, page en PDF ou complète, lien collé), la liste des téléchargements (Ctrl+J) et les cinq derniers fichiers.
- **Clic droit sur une vidéo ou une publication (réseaux sociaux) :** « Enregistrer la vidéo (MP4) », « Enregistrer la musique ou le son (MP3) » ou choisir. C'est la publication cliquée qui est prise. Le menu de Facebook sur ses vidéos ne remplace plus celui du navigateur.
- **Réseaux sociaux :** sur Facebook, Instagram, TikTok, X, Threads, Reddit, Pinterest, LinkedIn, Bluesky, Telegram et d'autres, enregistrez la publication affichée : vidéo (MP4), musique ou son (MP3), images, texte, ou tout à la fois. Les autres sites ont les mêmes choix pour la page affichée. On peut aussi coller un lien dans `pb://social`. Rien n'est enregistré depuis un onglet privé, et aucun fichier n'est remplacé.
- Si le site ne donne la vidéo qu'aux personnes connectées, un bouton permet de réessayer avec votre connexion : seuls les cookies de ce site servent, sur cet ordinateur, et leur copie est effacée ensuite.

## macOS, version d'essai 8 (0.10.6) — 30 décembre 2026

- Même code que Linux et Windows : regard extérieur et esprit critique dans le Carnet IA, fichiers `.epub` ouverts depuis le Finder, au choix.
- Pas encore essayé à la main sur un vrai Mac.

## 0.10.6-beta — 2026-12-30

- **Carnet IA, regard extérieur :** pour une question sur un livre, un projet ou une page, choisissez « Seulement d'après le texte », « Avec un regard extérieur » ou « Regard extérieur + recherche Web ». L'IA distingue ce que dit l'auteur, ce qui est admis et ce qui est discuté, avec des liens vers les pages lues.
- **Carnet IA, esprit critique :** une case à cocher, avec chacune des trois façons de répondre. L'IA sépare faits et opinions, nomme les procédés qui trompent (omission, demi-vérité, fausse urgence, autorité vague…) avec la phrase exacte, demande à qui cela profite et où vérifier, et vous laisse conclure. Une citation introuvable dans le texte est signalée. Bouton « Analyse critique… » pour un document complet dans l'Atelier.

## 0.10.5-beta — 2026-12-30

- **Livres EPUB :** Private Browser peut ouvrir les fichiers `.epub` par un double-clic. Rien ne change sans votre accord : Paramètres › « Lire les livres EPUB avec Private Browser », ou le bouton de `pb://books`.
- **YouTube (`pb://videos`, Linux) :** quand le yt-dlp du système est trop ancien, YouTube refuse les vidéos et le cadre restait blanc. Un bouton propose maintenant de mettre yt-dlp à jour pour le navigateur seul (fichier officiel, somme SHA-256 contrôlée).

## macOS, version d'essai 7 (0.10.4) — 30 décembre 2026

- Même code que Linux et Windows : podcasts, boutons clairs des vidéos, téléchargement depuis CrowdBunker.
- Pas encore essayé à la main sur un vrai Mac.

## 0.10.4-beta — 2026-12-30

- **Podcasts dans `pb://music` :** une centaine de podcasts connus classés par thème, recherche dans l'annuaire Apple Podcasts, ajout d'un flux RSS ou d'une page Apple Podcasts, liste des épisodes et lecture, avec ou sans abonnement. Les compteurs d'écoute placés devant l'adresse des épisodes sont retirés.
- **Vidéos (`pb://videos`) :** l'image et le titre lisent maintenant tous les deux la vidéo dans le navigateur. Deux boutons clairs, « ▶ Lire ici » et « ↗ Ouvrir sur YouTube, CrowdBunker… » ; une vidéo illisible n'ouvre plus un onglet toute seule.
- **CrowdBunker (`pb://videos`) :** sous Linux, la vidéo se lit maintenant dans la page (relais local) ; avant, le cadre restait noir. Sous Windows et Mac, le moteur ne lit pas ce format : un message propose de télécharger la vidéo. Le téléchargement MP4 ou MP3 depuis CrowdBunker, refusé à yt-dlp par le site, fonctionne de nouveau.
- **Radios :** Radio Courtoisie (direct) rejoint la liste ; ses six rubriques sont dans les podcasts.
- **Windows :** `yt-dlp` est maintenant installé avec le navigateur ; télécharger une vidéo n'affiche plus « yt-dlp n'est pas installé ».
- **Linux :** le paquet recommande `gstreamer1.0-libav` et `gstreamer1.0-plugins-bad` (vidéos H.264 et son AAC, par exemple sur CrowdBunker), ainsi que `yt-dlp`.

## macOS, version d'essai 6 (0.10.3) — 30 décembre 2026

- Même code que Linux et Windows : le jeu bébé s'ouvre depuis proappli.com.

## 0.10.3-beta — 2026-12-30

- **Jeux :** le jeu bébé (dès 2 ans) de `pb://play` s'ouvre maintenant depuis proappli.com, comme les autres jeux ProAppli.

## macOS, version d'essai 5 (0.10.2) — 30 décembre 2026

- Même code que Linux et Windows : étude d'un livre ou d'un projet, échange de son adresse Nostr, import des favoris, recherche dans ses sources d'actualités, JetDave et Mahjong Sakura.
- Pas encore essayé à la main sur un vrai Mac ; les essais automatiques passent sur Mac M1 et Intel.

## 0.10.2-beta — 2026-12-30

- **Jeux :** Mahjong Sakura rejoint `pb://play` : solitaire, Riichi seul ou à plusieurs, tutoriels et classement.
- **Actualités :** les flux mal formés, comme celui de L'Équipe, sont maintenant lus, sur la page et dans la recherche.
- **Catalogue :** nouvelles adresses pour L'Humanité, Clubic et Capital. Si vous y étiez déjà abonné, retirez la source puis ajoutez-la de nouveau.

## 0.10.1-beta — 2026-12-29
- **Jeux :** JetDave rejoint `pb://play`. Un garçon et son jet pack font refleurir huit mondes : 32 niveaux, 8 boss, au clavier, à la manette ou au doigt.
- **Classement :** avec un profil Nostr, JetDave et Flappy publient votre score signé et affichent les meilleurs joueurs, comme les autres jeux ProAppli. Sans profil ou sans Internet, on joue pareil.
- **Pourboire zap :** l'encart de fin de partie apparaît maintenant aussi dans JetDave, Flappy et Heal Battle.

## 0.10.0-beta — 2026-12-28
- **Étudier un livre ou un projet (Atelier) :** l'IA lit tout le texte et prépare un glossaire (termes, sigles, personnages, lieux, dates clés), un sommaire par thème, des questions dont les réponses se déplient, ou une enquête : vous cherchez la réponse vous-même, avec des extraits à lire. Les citations sont copiées du texte et se déplient pour montrer le passage. Tout s'ouvre aussi dans Tabler et Writer.
- **Quiz :** deux façons de faire. « Apprendre » : on peut réessayer, tout est expliqué, les questions ratées reviennent. « Me tester » : une seule réponse, résultat et explications à la fin.
- **Diagrammes :** les chronologies et les cartes d'idées contiennent un diagramme mermaid, affiché par Writer.
- **Messages privés :** donner son adresse devient simple. QR code, copie, message tout prêt, e-mail ; et « Coller une adresse » la retrouve dans un message entier.
- **Contacts :** vos propres comptes y sont, avec un nom ou pseudo facultatif, leur adresse et leur QR code.
- **Importer (menu Marque-pages) :** favoris de Firefox, Chrome, Chromium, Edge, Brave et Vivaldi trouvés sur l'ordinateur, ou d'un fichier HTML ; mots de passe par le fichier exporté.
- **Barre d'outils :** le bouton « Arrêter » n'apparaît que pendant le chargement d'une page.
- **Actualités :** la recherche se fait dans vos propres sources. Cochez vos abonnements, ou des sources du catalogue sans vous y abonner ; les articles s'affichent du plus pertinent au plus récent. En option, l'IA locale ajoute des mots proches et leur traduction, et la recherche peut remonter plus loin sur les sites qui le permettent.

## macOS, version d'essai 4 (0.9.1) — 28 décembre 2026

- **Correction importante :** l'essai 3 ne recevait pas le clavier : aucun texte ne pouvait être tapé.
- Mêmes nouveautés que la 0.9.1 : IA intégrée, analyse d'un livre entier, adresse des liens survolés.

## 0.9.1-beta — 2026-12-28
- **Livres :** un bouton « Analyser avec l'IA », dans « Mes livres » et pendant la lecture. Tout le livre va dans son propre projet du Carnet IA ; un livre déjà préparé s'ouvre tout de suite. Les chapitres de l'auteur sont repris par l'Atelier.

## 0.9.0-beta — 2026-12-28
- **IA intégrée :** un bouton « Installer l'IA » suffit, il n'y a plus besoin d'installer Ollama. Elle fonctionne ensuite sans Internet.
- **La même IA pour Private Browser et Proappli Office :** téléchargée une seule fois, chargée une seule fois en mémoire.
- La recherche par le sens s'installe aussi sans Ollama ; rien n'est à recalculer.
- Ollama, votre serveur et OpenRouter restent possibles.
- **Sécurité :** l'adresse d'un lien survolé s'affiche en bas de la page, avec le vrai nom du site en gras, avant de cliquer.

## macOS, version d'essai 3 (0.8.5) — 2026-12-28

- Enregistrement des vidéos en MP4 et MP3 sans rien installer (ffmpeg et yt-dlp fournis).
- Mise à jour depuis le navigateur, avec retour à l'ancienne version en cas d'échec.
- Correction : actualités, météo et transcriptions échouaient sur un Mac ordinaire (certificats de sécurité introuvables).
- Correction (Mac et Windows) : « Activer/Désactiver l'adblock » provoquait une erreur ; « Statut technique » décrivait la version Linux.
- Les fonctions sans effet sur Mac sont masquées. Liste, limites et suite prévue : `macos_technicaldoc.md`.

## 0.8.5-beta — 2026-12-27

- **Correction importante (Windows) :** le bouton ☰ n'ouvrait pas le menu. Un contrôle automatique le vérifie maintenant à chaque fabrication.
- **Transcription d'une vidéo :** sur la page d'une vidéo, le bouton 📝 enregistre le texte des sous-titres en Markdown ou en texte simple (aussi dans Fichier).
- **Recherche par le sens :** les livres sont lus en entier, plus seulement leur début. Les nouveaux livres et documents sont lus peu après leur ajout ou au démarrage suivant.
- **Atelier, longs textes :** le sommaire suit les chapitres de l'auteur quand ils existent ; les passages de chaque chapitre sont choisis par leur sens ; textes jusqu'à environ 250 000 mots ; barre de progression et temps restant.
- **Carnet IA :** taille de chaque IA installée et bouton « Supprimer », avec confirmation. Le modèle de recherche (embeddinggemma) est protégé.

## 0.8.4-beta — 2026-12-27

- Accueil : demande de soutien discrète, avec don par carte (Stripe), soutien mensuel ou bitcoin. Elle n'apparaît qu'après 3 jours ; « Plus tard » la cache 30 jours, « J'ai déjà donné » un an. Jamais en navigation privée.
- « À propos » et « Soutenir » présentent les services de l'Espace Informatique de Vincennes, qui crée le navigateur (texte local, sans suivi).

## 0.8.3-beta — 2026-12-27

- Carnet IA : « Créer un cours, un podcast, un plan… » ouvre toujours l'Atelier, même sans page web affichée, et revient à son onglet s'il est déjà ouvert.
- **Atelier : « Que voulez-vous créer ? »** Sept choix clairs (comprendre, dissertation, tutoriel, présentation, article, analyse d'un discours, fiche de révision). Pour quatre d'entre eux, l'IA guide avec des questions et c'est vous qui écrivez ; le premier jet par l'IA reste possible, à choisir. Esprit critique à la fin de chaque document, ton « Critique », longueur automatique.
- **Atelier, longs textes et gros projets :** l'IA lit tout et écrit un sommaire détaillé (`00a-plan.doc.md`, comme le mode projet de Writer), que l'on peut corriger ; puis un document par chapitre choisi, ou un seul sur l'ensemble. Un travail interrompu reprend où il s'est arrêté.
- **Atelier, dissertation guidée :** vous choisissez votre réponse et vos raisons, l'IA défend l'autre position, vous écrivez la synthèse ; les siennes ne viennent qu'après.
- Atelier : on peut noter ce que l'on pense avant de commencer ; le document montre à la fin ce que le texte confirme ou contredit.
- Atelier : passages d'un projet retrouvés par le sens, si le modèle de recherche est installé.
- Atelier, analyse d'un discours : huit procédés de plus (menace voilée, flatterie, appel à la pitié, chiffres qui habillent, mise en scène de soi, nous contre eux, formule-choc, paroles sans mesure concrète).

## 0.8.2-beta — 2026-12-26

- **Correction importante :** la 0.8.1 ne démarrait pas avec Python 3.11 ou plus ancien (Debian 12, Ubuntu 22.04). Un contrôle empêche maintenant de publier cette erreur.
- **Votre serveur d'IA :** le Carnet IA et l'Atelier peuvent utiliser un autre ordinateur (Ollama, LM Studio, llama-server). Sur Internet, l'adresse doit être en https ; la clé est gardée chiffrée.
- **Mode « Critiquer » de l'Atelier :** 24 procédés de manipulation à repérer, chacun appuyé par une phrase exacte du texte ; opinions séparées des faits ; l'autre point de vue, les intérêts, un débat, et la synthèse laissée au lecteur.
- **Atelier (`pb://studio`) :** un texte, une page web ou un projet devient un document ProAppli Writer (`.doc.md`) avec dialogues, diapositives, schémas mermaid et quiz. Formulaire : comprendre ou produire, format, public, ton, durée, techniques pour mieux retenir, esprit critique ; réglages à garder.
- Météo : les villes prédéfinies sont retirées, le bas de la page est simplifié.
- À propos : liste des sources et logiciels utilisés (« Crédits »), en fin de page.

## 0.8.1-beta — 2026-12-26

- **Contacts :** la fiche de l'auteur (npub, e-mail, téléphone, adresse) est ajoutée une seule fois dans chaque profil ; elle peut être supprimée ou modifiée.
- **Zaps :** chaque compte indique s'il est publié sur Nostr, avec le pseudo et l'adresse Lightning visibles par les autres. Seul le compte actif est vérifié automatiquement ; les autres le sont un par un, sur demande.
- **Zaps :** bouton « Copier sur mon téléphone » sur chaque compte (QR de la clé), avec les étapes pour Private Browser Android.

## 0.8.0-beta — 2026-12-26

- Images (`pb://images`) : albums (vrais dossiers), étiquettes, descriptions lues par les lecteurs d'écran, recherche, sélection multiple et visionneuse (zoom, rotation, diaporama, plein écran), sous Linux et Windows. Tout se fait au clavier.
- Images : « Chercher sur le web » trouve des images libres (Openverse, sans compte) et les enregistre dans un album avec leur auteur et leur licence. Liens vers d'autres moteurs d'images.
- Images : « Retoucher » (touche E) tourne, inverse, recadre, règle lumière, contraste et couleurs, et ajoute un texte. Une copie est enregistrée, l'original reste intact.
- Météo : explications, « Rafraîchir » et état du cache en bas de page. Vidéos : abonnements repliés par défaut. Actualités : bloc de recherche replié par défaut.
- Panneau « Favoris » (Ctrl+B) : favoris quotidiens, puis chaque projet avec ses liens et ses fichiers, puis les autres favoris. Le panneau existe maintenant aussi sous Windows.

## 0.7.1-beta — 2026-12-25

- TV en direct : les langues, les thèmes et les listes « Monde » ne montrent plus que les chaînes des pays proposés. Ces listes gardent les langues principales : français, anglais, allemand, espagnol, italien, portugais, néerlandais, russe, hébreu et langues des Philippines. La page d'un pays montre toutes les langues d'Europe.

## 0.7.0-beta — 2026-12-25

- Musique (`pb://music`) : « Ma musique » lit les fichiers du dossier `music` (tout lire, au hasard, en boucle, recherche). Vidéos : nouvel onglet « Mes vidéos » pour le dossier `videos`. Un son ou une vidéo ouvert depuis « Mes fichiers » se lance dans ces pages.
- Téléchargements rangés par type (music, videos, images, documents, books) dans « Mes fichiers ». Programmes, archives, types inconnus et navigation privée : dossier Téléchargements habituel. Réglage dans « Mes fichiers ».
- La recherche des logos de radios n'interrompt plus l'écoute.
- Carnet IA dans la barre de gauche (Ctrl+Maj+I), sous Linux et Windows : questions sur la page affichée, un projet ou tous les fichiers. Chaque numéro ouvre le passage exact.
- Ajouter à un projet la page, la vidéo ou des documents (Word, Excel, PowerPoint, PDF, HTML, EPUB…), convertis en Markdown de ProAppli Office.
- Texte des vidéos : YouTube par des sites alternatifs d'abord, CrowdBunker, PeerTube et les sites connus de yt-dlp ; Odysee donne seulement le titre et la description.
- Créer avec l'IA locale : résumé, fiche, questions fréquentes, chronologie, carte des idées, quiz, cartes à retenir, podcast à deux voix.
- Choisir l'IA : télécharger un modèle local adapté à la mémoire de l'ordinateur, ou utiliser son compte OpenRouter (clé chiffrée, jamais depuis un onglet privé).
- TV en direct : thèmes Films, Séries et Enfants ; les chaînes qui ne répondent pas sont toujours cachées.
- Lecture à voix haute : le navigateur installe lui-même Piper et ses voix (Paramètres › Voix de lecture), reconnaît la langue du livre et saute les restes de code, adresses et sommaires mal numérisés.
- Livres : rayons du Projet Gutenberg (les plus lus, romans, policiers, jeunesse…), recherche dans ce seul catalogue et « Livres suivants ».
- Quiz au format de Tabler, jouables dans `pb://quiz` et dans le jeu de quiz (« Mon quiz », solo, sans classement).

## 0.6.0-beta — 2026-12-25

- **TV en direct (`pb://tv`, onglet de `pb://videos`)** : chaînes gratuites d'Europe, des États-Unis, d'Israël et des Philippines, par langue, par thème ou du monde entier, recherche, programme (maintenant, ce soir), favoris, filtre, ajout d'une chaîne ou d'une liste IPTV (`.m3u`, `.m3u8`). Les chaînes qui ne répondent pas sont cachées.
- **Vidéos YouTube** : un clic sur une vidéo d'abonnement la lance (il ne se passait rien sous Linux) ; lecture dans la page, sans coupure (Linux).
- **Vidéos** : l'actualisation des abonnements n'interrompt plus la vidéo en cours ; ses messages s'affichent de nouveau.
- **Mes fichiers (`pb://files`, Ctrl+Maj+E)** : un vrai dossier `proappli/monapp`, choisi par l'utilisateur et commun à tous ses profils, pour les livres, liens, projets, images, vidéos, musique et pages web. Ouvrir, ajouter, renommer, déplacer, mettre à la corbeille.
- **Marque-pages en fichiers `.url`**, dans de vrais dossiers (`bookmarks/daily` pour ceux de tous les jours). Sous Linux, Private Browser peut ouvrir ces fichiers.
- **Livres** rangés avec leur vrai titre ; un fichier ajouté, renommé ou effacé à la main est pris en compte.
- **Les données existantes sont copiées et vérifiées** ; les anciennes restent en place comme sauvegarde.
- **Recherche dans tous les fichiers ou dans un projet**, par les mots et, en option, par le sens (modèle local, avec Ollama).
- **Questions à l'IA locale sur un projet**, avec la liste des fichiers utilisés.
- **Navigation privée** : marque-pages et livres n'y sont plus enregistrés.
- **Windows** : installation « pour moi » (conseillée) ou « pour tous les utilisateurs » (Program Files).

## 0.5.2-beta — 2026-12-24

- **Jeux (`pb://play`)** : ajout de **Glouton**, jeu de labyrinthe en plein écran (clavier, manette, joystick tactile, classement), et de **Heal Battle**, jeu de cartes.
- **Partie serveur** : code de Glouton dans `packaging/proappli/_play/pacman/` ; labyrinthes de [mumuy/pacman](https://github.com/mumuy/pacman) (licence MIT).

## 0.5.1-beta — 2026-12-24

- **Livres** : le bouton « Lire » de « Mes livres » ouvre de nouveau le livre ; mention « Sans lien avec Sci-Hub, Library Genesis… » en bas de la page.
- **Boutons en icônes** (livres et fichiers texte, Linux et Windows) : modifier, enregistrer, enregistrer sous, imprimer, lire, partie précédente/suivante, ajouter à Mes livres, marque-pages, affichage/code, fichier d'origine, favoris, supprimer, etc. Le texte traduit (français ou anglais selon la langue des paramètres) reste dans `title` et `aria-label`.

## 0.5.0-beta — 2026-12-24

- **Livres (`pb://books`, Ctrl+Maj+B)**, Linux et Windows :
  - recherche dans les catalogues libres (Projet Gutenberg, Wikisource, Internet Archive), dans la recherche de livres de
    ProAppli Search ou avec un autre moteur ; liens vers Amazon, Fnac, Kobo, Les Libraires, Gallica, Google Livres, WorldCat
    (rien n'est envoyé à ces sites avant le clic, aucun lien rémunéré) ;
  - boutons directs vers les formats proposés (PDF, TXT, Kindle, DAISY, MP3, lecture en ligne), avec leur taille ;
  - bibliothèque locale : favoris, dossiers, reprise de la lecture ; fichiers EPUB, TXT et HTML ; un clic sur un EPUB,
    sur n'importe quel site, l'ajoute et l'ouvre (réglable, jamais depuis un onglet privé) ; conversion en texte ou en page web ;
  - lecture simple : taille, police, couleurs, largeur ; sommaire ; impression d'une partie ou du livre entier ;
  - lecture à voix haute sans Internet : Piper si une voix est installée, sinon espeak-ng ; voix du système sous Windows ;
  - tout au clavier et avec un lecteur d'écran (raccourcis dans la page et avec F1).
- **Fichiers texte (.txt, .md, .log)**, Linux et Windows : affichés dans une page avec barre d'outils — lecture à voix haute,
  modification, enregistrer, enregistrer sous, imprimer, « Mes livres », marque-pages, affichage exact (colonnes, code), fichier d'origine.
  Le codage et les fins de ligne d'un fichier local sont gardés ; une question est posée avant de fermer un texte non enregistré.
- **Traduire et interroger une IA** sur un texte ou un livre : IA locale (Ollama, si installé), rien n'est envoyé sur Internet.
  Google Traduction seulement après confirmation ; copie du passage pour une autre IA.

## 0.4.3-beta — 2026-12-23

- **Météo (`pb://weather`) : « Mes villes »** — liste de villes enregistrées (jusqu'à 30) : un clic pour changer de ville, « ★ Enregistrer » pour ajouter la ville affichée, « × » pour en retirer une. La dernière ville choisie reste en mémoire et s'affiche à la prochaine ouverture. Stockage local dans `weather.json` (clé `saved`) ; les anciens fichiers restent lisibles.
- **Mises à jour** : si la dernière vérification a échoué (réseau, serveur), la page `pb://update` n'affiche plus « Vous avez la dernière version » : elle montre l'erreur, avec sa cause précise.
- **Partage d'une page sur Nostr** (Linux et Windows) : menu Fichier / Édition › « Partager sur Nostr » ouvre une nouvelle note dans `pb://feed` avec le titre et l'URL de la page courante (le bouton « Copier l'URL de la page » existait déjà dans Édition).

## 0.4.2-beta — 2026-12-22

- **Gestes VigiRing (bague connectée, optionnel)** : Paramètres › « Gestes VigiRing (bague) » avec deux choix
  explicites **ON — activer les gestes** et **OFF — désactiver les gestes** (sans dialogue « Valider »).
  Quand l'option est active et que le démon VigiRing tourne (socket locale `vigiring-gestures.sock`),
  les gestes agissent dans la page active : **CLIC** (tap) = Espace (lecture/pause, activer, défiler),
  **ROTATION** = Tab (élément suivant), **GRAND GESTE** = Maj+Tab (élément précédent), en partant du focus
  clavier actuel et dans l'ordre de tabulation réel de la page. Un toast discret confirme le geste. Sur `pb://music`, les cartes de webradios deviennent accessibles aux gestes :
  rotation pour passer d'une radio à l'autre, clic pour lecture/pause.
- **Menus et sous-menus lisibles dans tous les thèmes** : correction du texte blanc sur fond blanc dans les
  sous-menus (règle `menuitem:hover` limitée au libellé direct, classe `pb-menu-item` et priorité du thème
  de l'application). Testé en thème clair et sombre.

## 0.4.1-beta — 2026-12-21

- **Profil Nostr dans la barre d'outils** (Linux et Windows) : le bouton 👤 affiche le profil utilisé et permet d'en
  changer en un clic, ou de passer en **🕶 Anonyme** : aucun profil, aucune clé Nostr (rien n'est créé), les sites
  reçoivent un refus sans même demander, les jeux ProAppli ne reçoivent aucune clé. Le choix est retenu ; les pages
  internes et les jeux ouverts sont rechargés avec le nouveau profil.
- **Paquets Linux** : `python3-cryptography` est déclaré comme dépendance (le navigateur ne démarre pas sans) ;
  `websockets`, `qrcode` et `Pillow` sont recommandés.

## 0.4.0-beta — 2026-12-21

- **Flatpak** (toutes distributions Linux) : paquet `.flatpak` (runtime GNOME 51), construit et vérifié par
  GitHub Actions à chaque version. Données dans `~/.var/app/com.proappli.PrivateBrowser/`.
- **Navigateur par défaut** (Paramètres › Navigateur par défaut) : Private Browser peut ouvrir les liens et les
  fichiers HTML du système. Linux : choisi directement (xdg-settings) ; Windows : l'installeur le déclare et la
  page « Applications par défaut » s'ouvre, le choix final revenant à l'utilisateur.
- **PDF affichés dans l'onglet** au lieu d'être téléchargés. Linux : lecteur pdf.js de Mozilla intégré (sans
  JavaScript des PDF, sans contact avec aucun site), les PDF d'un site passent par un dossier temporaire privé
  effacé à la fermeture ; Windows : lecteur intégré de Chromium. Un lien « Content-Disposition: attachment » reste
  un téléchargement. Réglage séparé : Paramètres › Lire les PDF avec Private Browser.
- **Gros PDF (plus de 50 Mo, Linux)** : Private Browser propose de l'ouvrir ici, de le télécharger ou de l'ouvrir
  avec le lecteur PDF du système (jamais Private Browser lui-même). Ces fichiers sont gardés un jour dans
  `~/.cache/private-browser/pdf` (en mémoire seulement pour un onglet privé).
- **Une seule fenêtre** : un lien ou un fichier ouvert alors que le navigateur tourne déjà arrive dans un nouvel
  onglet de la fenêtre ouverte. Sous Linux, les liens et fichiers donnés au lancement sont enfin ouverts.
- **Sécurité : clé Nostr et mots de passe mail chiffrés** sur le disque (AES-256-GCM). La clé de chiffrement est dans
  le trousseau de la session (Linux) ou protégée par le compte Windows ; à défaut, dans `profile.key`, lisible par
  vous seul. Les profils existants sont convertis au premier démarrage. Une clé illisible est gardée, jamais remplacée.
- **Sécurité : proappli.com doit demander votre accord** pour connaître votre identité Nostr, comme tout autre site.
  Seuls les jeux (`/_play/`) la reçoivent sans demande ; « Toujours » n'y est proposé que pour les scores.
- **Téléchargements** (`pb://downloads`, Ctrl+J, bouton ⬇, menu Affichage) : téléchargements en cours avec
  progression, vitesse et annulation ; historique avec Ouvrir, Dossier, Réessayer et Retirer. Choix de
  l'emplacement de chaque fichier en option. Ceux des onglets privés ne sont pas gardés dans l'historique.
- **Linux** : les liens directs vers un `.zip`, un `.deb` ou un fichier binaire se téléchargent enfin ; un fichier
  incomplet (connexion coupée) est signalé comme un échec.
- **Onglets (Linux)** : Ctrl+clic, clic du milieu et le menu du clic droit ouvrent le lien dans un nouvel onglet.
- **Navigation privée** : un lien ouvert depuis un onglet privé reste dans un onglet privé (il s'ouvrait dans un
  onglet normal) ; aucun mot de passe n'est proposé à l'enregistrement dans un onglet privé.
- **Mots de passe** : lors d'un changement de mot de passe, le nouveau est enregistré pour le bon identifiant
  (et non l'ancien, sans identifiant) ; les espaces au début ou à la fin sont gardés à l'import CSV ; bouton
  **QR** pour passer un mot de passe au téléphone (affiché 30 secondes).
- **Actualités** : Disclose.tv (chaîne Telegram, via un flux RSS) ajouté aux sources proposées.
- **Jeux** : H-Shoot, shoot'em up horizontal, ajouté à `pb://play`.
- **Thème par défaut (Nordic Frost) plus lisible** : liens et boutons d'un bleu plus soutenu,
  texte secondaire et messages d'erreur plus foncés (contraste 4,5:1 minimum, niveau WCAG AA),
  contour des champs de saisie bien visible (3:1). L'allure générale ne change pas.

## 0.3.3-beta — 2026-12-18

### Accessibilité
- **Tout le navigateur au clavier**, sous Linux et sous Windows : Tab / Maj+Tab, flèches, Entrée,
  Échap, Alt. **F6 / Maj+F6** passe de la barre d'adresse aux onglets (ou favoris) puis à la page ;
  **Alt seul** ou **F10** ouvre le menu (premier élément sélectionné) ; **F1** affiche la liste des
  raccourcis (aussi dans le menu Aide). Nouveaux raccourcis : Alt+D, Alt+←/→, Alt+Début, F5,
  Ctrl+Maj+P, Ctrl+B, F3 / Maj+F3 (Windows).
- **Échap n'est plus intercepté** : il va d'abord à la page (fermer une fenêtre dans un site) ; il
  sert au navigateur seulement pour quitter le plein écran, fermer la recherche ou annuler la saisie
  dans la barre d'adresse (2ᵉ Échap : retour à la page).
- **Lecteurs d'écran (NVDA, Narrateur, Orca)** : chaque bouton a un vrai nom en français (« Page
  précédente », « Menu principal », « Protections de ce site, 3 éléments bloqués »…) au lieu du
  symbole affiché ; le titre de la fenêtre suit la page ; dans toutes les fenêtres de dialogue, les
  champs sont reliés à leur étiquette (« Nom, texte modifiable »).
- **Windows** : les boutons de la barre d'outils sont atteignables avec Tab, Entrée les active,
  ← / → passent d'un bouton à l'autre ; dans les listes, Entrée ouvre l'élément ; le texte des
  messages est lu à l'ouverture.
- **Linux** : dans les favoris, → / ← ouvrent / ferment un dossier, F2 modifie, Suppr supprime ;
  dans la liste des onglets, Entrée va à la page. Après Entrée dans la barre d'adresse, le focus
  passe à la page.
- **Pages internes** (pb://) : langue déclarée (bonne voix de synthèse) et contour de focus bien
  visible sur tous les thèmes.
- **Taille du texte, zoom et contraste** (Paramètres, ou menu Affichage) : zoom par défaut de toutes
  les pages (80 à 300 %), zoom retenu par site (jamais en navigation privée ; Ctrl+0 revient au zoom
  par défaut), option « agrandir seulement le texte » (Linux), taille minimale des caractères.
- **Thèmes « Contraste élevé — noir » et « — blanc »** (niveau WCAG AAA) : couleurs imposées dans
  toutes les pages internes, liens soulignés, focus épais ; les QR codes restent scannables.
  Bascule automatique quand Windows ou le bureau Linux passe en contraste élevé (désactivable),
  retour au thème précédent ensuite.
- **Version Windows** : l'interface (barre d'outils, onglets, menus, fenêtres) suit maintenant le
  thème choisi ; cases à cocher et listes lisibles dans les thèmes sombres.
- Les pages Zaps, Assistant de démarrage, Sauvegarde et Soutenir suivent maintenant le thème
  (elles restaient claires avec un thème sombre) ; listes déroulantes lisibles dans tous les thèmes.

## 0.3.2-beta — 2026-12-17

### Nouveautés
- **Mises à jour** (pb://update, menu Aide) : Private Browser propose une fois de prévenir quand une
  nouvelle version sort (une requête anonyme par jour au plus, vers proappli.com, désactivable).
  Les mises à jour sont **signées** (Ed25519) et vérifiées (SHA-256) : une version qui ne vient pas
  de l'éditeur est refusée. Windows : « Installer et redémarrer » installe la nouvelle version en
  silence et relance le navigateur. Linux : le paquet est téléchargé, vérifié, puis ouvert dans
  l'installeur de paquets du système.
- **Icônes des sites** devant chaque onglet et chaque favori (barre latérale sous Linux, onglets sous
  Windows, page d'accueil) ; sinon la première lettre du site dans un rond de couleur. Les icônes
  viennent des sites visités, plus d'un service extérieur (DuckDuckGo n'apprend plus vos favoris) ;
  rien n'est gardé pour les onglets privés.
- **Mots de passe** (pb://passwords, menu Affichage) : Private Browser propose d'enregistrer l'identifiant
  quand vous vous connectez à un site et remplit ensuite les champs automatiquement (sites https).
  Stockage chiffré (AES-256-GCM) sur l'ordinateur, jamais envoyé sur Internet.
  **Import** depuis Firefox, Chrome, Edge, Brave, Bitwarden et KeePassXC (CSV) ; **export** au format
  Firefox ou Chrome. Recherche, copie (effacée du presse-papiers après 30 s), suppression, liste
  « jamais pour ce site ». Disponible aussi dans la version Qt (Windows).
- **Version Qt WebEngine** (`ui_qt/`, préversion) : première interface qui fonctionne sous Windows
  (et macOS, Linux). Onglets, barre d'adresse, pages pb://, blocage des pisteurs. Installeur Windows
  construit par GitHub Actions (PyInstaller + NSIS), testé automatiquement à chaque construction.
- **Version Qt complétée** : toutes les pages pb:// (actualités, météo, musique, messages, contacts,
  zaps, vidéos, annonces, forums, mail, sauvegarde…) et toutes les fenêtres (identités, compte mail,
  historique, favoris, listes, niveau de protection, thème, DNS…) fonctionnent, grâce à une couche
  de compatibilité GTK → Qt (`ui_qt/gtk_qt.py`, `ui_qt/glib_qt.py`). Menu ☰ complet, menu du site 🛡
  avec compteur de pisteurs bloqués, onglets privés (Ctrl+Maj+P, rien sur le disque), historique,
  nettoyage d'URL et redirections vers les frontaux alternatifs, signature Nostr (NIP-07) pour les
  sites avec confirmation et identité dans les jeux, impression, export PDF, enregistrement MHTML,
  plein écran (F11 et vidéos).
- **Nouveau dans la version Qt** : gestionnaire de téléchargements, recherche dans la page (Ctrl+F),
  DNS chiffré (DoH) réellement appliqué aux pages (le domaine publicitaire bloqué par AdGuard ne se
  charge plus), autorisations des sites (position, caméra, micro, notifications) demandées à chaque
  session, position via le service de localisation de Windows. L'installeur Windows inclut ffmpeg
  (build LGPL, somme SHA-256 vérifiée) pour le téléchargement de vidéos.

### Corrections
- L'ancien installeur Windows (fichiers Linux + Python/GTK à installer) ne pouvait pas démarrer : retiré.

## 0.3.1-beta — 2026-12-16

### Nouveautés
- **Jeux (pb://play)** : nouveau jeu **1942 · Ailes du Pacifique**, shoot'em up vertical à 1 ou 2 joueurs
  (4 missions, 4 boss, clavier ou tactile), avec classement partagé.
- **Quiz** : packs par matière et par niveau, identité des joueurs.
- **Avatars** : les classements des jeux affichent les mêmes avatars que les profils Nostr du navigateur.
- **Soutenir le projet** (pb://donate) : don ponctuel ou mensuel par carte bancaire (Apple Pay, Google Pay),
  bitcoin Lightning et on-chain avec QR code, lien pour gérer ou arrêter son soutien.
  Un petit encart « Soutenir », discret et refermable, apparaît en fin de partie (au plus une fois tous les 3 jours).

### Corrections
- pb://contacts de nouveau accessible.
- Consommation CPU au repos fortement réduite sur les pages qui défilent (barres de défilement GTK).
- Nouveaux logo et icônes.

## 0.3.0-beta — 2026-12-15 (première bêta publique)

### Sécurité
- **Actions internes protégées** : les commandes `pb://action/...` (envoi de mail, publication Nostr,
  messages privés, adresse Lightning…) ne peuvent plus être déclenchées par un site web. Seules les pages
  internes du navigateur les connaissent, grâce à un jeton secret propre à chaque session.
- **Signature Nostr (NIP-07) avec confirmation** : un site doit demander l'autorisation avant de connaître
  votre clé publique et avant chaque signature. Autorisation « une fois » ou « toujours pour ce site » ;
  les actions sensibles (profil, abonnements, suppression, messages privés, relais) sont toujours confirmées.
- **Identité non exposée** : l'identité active n'est plus visible par les sites web (sauf jeux proappli.com).
- **Données dans le dossier personnel** : la version installée enregistre profils, clés et réglages dans
  `~/.local/share/private-browser` (Linux) ou `%APPDATA%\PrivateBrowser` (Windows), dossier lisible par vous seul.
- **Mail** : connexion sans chiffrement refusée (sauf passerelle locale), le mot de passe ne circule plus en clair.

### Protection
- **Blocage des pubs et pisteurs actif par défaut dans les pages** (filtres WebKit). Avant, seules les pages
  ouvertes directement étaient filtrées.

### Divers
- Licence GPL-3.0-or-later pour le navigateur, AGPL-3.0-or-later pour la partie serveur `packaging/proappli/`, MIT pour le SDK de jeux `pbgames.js`.
- README mis à jour, politique de sécurité, liste des licences tierces, modèles de signalement de bug.
- Page À propos : version affichée, liens « Signaler un bug » et « Signaler une faille ».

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
