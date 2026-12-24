# Glouton

Jeu de labyrinthe dans l'esprit de Pac-Man, en ligne sur https://proappli.com/_play/pacman/

- Les 12 labyrinthes viennent de [mumuy/pacman](https://github.com/mumuy/pacman) (Haole Zheng, licence MIT).
- Le moteur, le dessin, les sons et les commandes ont été réécrits. Aucun fichier son ni police : tout est généré.
- `labyrinthes.js` : les cartes ; `moteur.js` : les règles, sans affichage (testable avec Node) ; `index.html` : affichage et commandes.
- Test : `node test.js`

Commandes : flèches, ZQSD ou WASD, joystick tactile ou doigt (glisser), manette. Espace ou P : pause. F : plein écran. M : son.

Pac-Man est une marque de Bandai Namco. Ce jeu n'a aucun lien avec cette société.
