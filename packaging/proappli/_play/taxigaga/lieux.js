// SPDX-License-Identifier: AGPL-3.0-or-later
// Taxi Gaga : destinations connues (positions © contributeurs OpenStreetMap, ODbL) et répliques des clients selon le lieu.
const FR = (navigator.language || 'fr').toLowerCase().startsWith('fr'), T = (f, e) => FR ? f : e;
export const LIEUX = {
  paris: {
    pouvoir: [['Palais de l’Élysée', 48.8704, 2.3168], ['Assemblée nationale', 48.8616, 2.3183], ['Hôtel de Matignon', 48.8545, 2.3205], ['Sénat', 48.8489, 2.3370], ['Hôtel de Ville', 48.8567, 2.3515], ['Préfecture de police', 48.8546, 2.3467], ['Institut de France', 48.85761, 2.33588]],
    hopital: [['Hôpital Necker', 48.84602, 2.31327], ['Hôtel-Dieu', 48.8545, 2.3488]],
    table: [['Le Fouquet’s', 48.87143, 2.3012], ['Maxim’s', 48.86731, 2.32223], ['Café de Flore', 48.85414, 2.33263], ['Les Deux Magots', 48.85407, 2.33306], ['Brasserie Lipp', 48.85375, 2.33241], ['Bouillon Chartier', 48.87194, 2.34301], ['Le Procope', 48.85306, 2.33875], ['Café de la Paix', 48.87077, 2.3317], ['La Tour d’Argent', 48.84983, 2.35491], ['Le Grand Véfour', 48.86616, 2.33792], ['Bouillon Julien', 48.87054, 2.35322], ['Berthillon', 48.85171, 2.35672]],
    spectacle: [['L’Olympia', 48.87024, 2.32836], ['Le Grand Rex', 48.87053, 2.34765], ['Crazy Horse', 48.86596, 2.30172], ['Le Lido', 48.87243, 2.30087], ['Comédie-Française', 48.8636, 2.3361], ['Théâtre du Châtelet', 48.8578, 2.34626], ['Théâtre des Champs-Élysées', 48.86582, 2.3029], ['Opéra Garnier', 48.8712, 2.3318], ['Folies Bergère', 48.8742, 2.3450]],
    loisir: [['Musée Grévin', 48.8718, 2.3423], ['Aquarium de Paris', 48.86222, 2.29097], ['Jardin des Tuileries', 48.8648, 2.3290], ['Jardin du Luxembourg', 48.8478, 2.3400], ['Bateaux-Mouches', 48.8640, 2.3060], ['Shakespeare and Company', 48.85257, 2.34711]],
    musee: [['Musée de l’Orangerie', 48.86377, 2.32266], ['Petit Palais', 48.86677, 2.31577], ['Palais de Tokyo', 48.86411, 2.29641], ['Musée Rodin', 48.8553, 2.3158], ['Musée du quai Branly', 48.8609, 2.2978], ['Bourse de Commerce', 48.86282, 2.34282]],
    magasin: [['Galeries Lafayette', 48.87366, 2.3322], ['Le Printemps', 48.8740, 2.3283], ['Le Bon Marché', 48.8508, 2.3241], ['La Samaritaine', 48.8590, 2.3423]],
    palace: [['Le Ritz', 48.86797, 2.32884], ['Hôtel de Crillon', 48.86761, 2.32135], ['Le Meurice', 48.86528, 2.32822], ['Plaza Athénée', 48.86638, 2.30416], ['Hôtel George V', 48.86878, 2.30068]] },
  vincennes: {
    hopital: [['Hôpital Bégin', 48.84546, 2.42802]],
    spectacle: [['La Cartoucherie', 48.83466, 2.44896], ['Théâtre du Soleil', 48.83635, 2.44996], ['Espace Sorano', 48.8499, 2.4358]],
    loisir: [['Médiathèque Cœur de Ville', 48.8484, 2.43935], ['INSEP', 48.83382, 2.45507], ['Lac des Minimes', 48.8370, 2.4545], ['Temple Grec', 48.83002, 2.41568]],
    pouvoir: [['Mairie de Vincennes', 48.8476, 2.4398]] } };
// Quartiers de départ du menu : [clé, lieu connu, nom affiché, nom anglais].
export const QUARTIERS = {
  paris: [['eiffel', 'Tour Eiffel', 'Tour Eiffel', 'Eiffel Tower'], ['champs', 'Champs-Élysées', 'Champs-Élysées'], ['opera', 'Opéra Garnier', 'Opéra'], ['louvre', 'Musée du Louvre', 'Louvre'], ['halles', 'Les Halles', 'Les Halles'], ['notredame', 'Notre-Dame', 'Notre-Dame'], ['germain', 'Saint-Germain-des-Prés', 'Saint-Germain-des-Prés'], ['latin', 'La Sorbonne', 'Quartier latin', 'Latin Quarter'], ['invalides', 'Les Invalides', 'Invalides']],
  vincennes: [['mande', 'Mairie de Saint-Mandé', 'Saint-Mandé, mairie', 'Saint-Mandé, town hall'], ['lacmande', 'Lac de Saint-Mandé', 'Saint-Mandé, lac', 'Saint-Mandé, lake'], ['centre', 'Mairie de Vincennes', 'Vincennes, centre-ville', 'Vincennes, town centre'], ['chateau', 'Château de Vincennes', 'Château', 'Castle'], ['boutique', 'Espace Informatique de Vincennes', 'Espace Informatique'], ['minimes', 'Lac des Minimes', 'Lac des Minimes'], ['floral', 'Parc floral', 'Parc floral'], ['zoo', 'Parc zoologique', 'Zoo']] };
// Panneaux de direction : vert pour une ville ou un quartier, blanc pour le local, marron pour un monument (par défaut).
export const PANNEAUX = { 'Mairie de Vincennes': ['Vincennes centre', 'v'], 'Mairie de Saint-Mandé': ['Saint-Mandé centre', 'v'], 'Espace Informatique de Vincennes': ['Espace Informatique', 'b'], 'Gare de Vincennes (RER)': ['Gare RER', 'b'], 'Métro Bérault': ['Métro Bérault', 'b'], 'Métro Saint-Mandé': ['Métro Saint-Mandé', 'b'], 'Gare Saint-Lazare': ['Gare St-Lazare', 'b'], 'Champs-Élysées': ['Champs-Élysées', 'v'], 'Saint-Germain-des-Prés': ['St-Germain-des-Prés', 'v'], 'Les Halles': ['Les Halles', 'v'], 'Grands Boulevards': ['Grands Boulevards', 'v'], 'Châtelet': ['Châtelet', 'v'] };
// Panneaux absurdes : i = interdit (rond rouge), o = obligatoire ou réservé (rond bleu), d = danger (triangle).
export const ABSURDES = [
  ['i', '🛸', T('Interdit aux ovnis', 'No UFOs')], ['o', '🛺', T('Camions à 3 roues uniquement', '3-wheeled lorries only')], ['i', '🧍', T('Interdit aux voitures avec des humains', 'No cars containing humans')], ['o', '🎩', T('Réservé aux ministres et députés', 'Ministers and MPs only')],
  ['i', '🦹', T('Interdit aux voleurs', 'No thieves')], ['o', '💰', T('Réservé aux riches', 'Rich people only')], ['i', '🐌', T('Escargots : 300 km/h maximum', 'Snails: 300 km/h maximum')], ['d', '🥖', T('Chute de baguettes', 'Falling baguettes')],
  ['i', '🧛', T('Interdit aux vampires avant 18 h', 'No vampires before 6 pm')], ['o', '🦄', T('Voie des licornes', 'Unicorn lane')], ['d', '🐦', T('Pigeons susceptibles', 'Touchy pigeons')], ['i', '🤔', T('Interdit de réfléchir', 'No thinking')],
  ['o', '🩰', T('Marche arrière en tutu obligatoire', 'Reverse in a tutu only')], ['i', '🪧', T('Interdit de lire ce panneau', 'Do not read this sign')], ['d', '🧀', T('Fromage non tenu en laisse', 'Cheese off the lead')], ['i', '🦖', T('Dinosaures : livraisons seulement', 'Dinosaurs: deliveries only')],
  ['o', '😴', T('Réservé aux gens en pyjama', 'Pyjama wearers only')], ['d', '👵', T('Mamies à grande vitesse', 'High-speed grannies')], ['i', '☁️', T('Nuages : stationnement interdit', 'Clouds: no parking')], ['o', '👑', T('Rois et reines, sur rendez-vous', 'Kings and queens by appointment')],
  ['i', '🧜', T('Interdit aux sirènes à vélo', 'No mermaids on bicycles')], ['d', '❓', T('Danger, mais on a oublié lequel', 'Danger, but we forgot which')], ['i', '🚕', T('Interdit aux taxis raisonnables', 'No sensible taxis')], ['o', '🐧', T('Priorité aux pingouins', 'Penguins have priority')]];
export const DITS = {
  pouvoir: [T('Je vote dans cinq minutes. Pour quoi ? On verra !', 'I vote in five minutes. On what? We’ll see!'), T('Discrétion absolue. Klaxonnez quand même.', 'Absolute discretion. But do honk.'), T('J’ai oublié mon discours dans le grille-pain !', 'I left my speech in the toaster!')],
  hopital: [T('Ma sœur accouche ! Et c’est moi qui respire mal !', 'My sister is having a baby! And I’m the one hyperventilating!'), T('J’ai promis des chouquettes à toute l’équipe de nuit !', 'I promised pastries to the whole night shift!')],
  table: [T('Ma réservation date de 1998, ne traînons pas.', 'I booked in 1998, let’s not dawdle.'), T('J’ai si faim que votre volant a l’air bon.', 'I’m so hungry your steering wheel looks tasty.')],
  spectacle: [T('Je monte sur scène dans trois minutes, et je suis le rideau !', 'I’m on stage in three minutes, and I play the curtain!'), T('J’ai perdu une plume. Et mes répliques.', 'I lost a feather. And my lines.')],
  loisir: [T('C’est mon jour de repos, alors plus vite !', 'It’s my day off, so faster!'), T('Mon poisson rouge m’attend là-bas.', 'My goldfish is waiting for me there.')],
  musee: [T('J’ai un tableau à rendre. Ne posez pas de questions.', 'I’m returning a painting. Ask no questions.'), T('Freinez avec délicatesse, je suis une œuvre d’art.', 'Brake gently, I’m a work of art.')],
  magasin: [T('Les soldes ferment ! Écrasez tout, sauf les gens !', 'The sale is ending! Crush everything, except people!'), T('Il me faut une chaussette. Une seule.', 'I need a sock. Just one.')],
  palace: [T('Passez par la porte de service, je suis une célébrité. Du quartier.', 'Use the back door, I’m a celebrity. Locally.'), T('Mon caniche a sa propre suite.', 'My poodle has his own suite.')] };
export function addPlaces(city) {
  const have = new Set(city.places.map(p => p.name)); for (const [c, l] of Object.entries(LIEUX[city.d.city || 'paris'] || {})) for (const [name, la, lo] of l) { const old = city.places.find(p => p.name === name); if (old) { old.c = c; continue; } const [x, z] = city.geo(la, lo), n = city.nearest(x, z, 6); if (n && !have.has(name)) city.places.push({ name, c, ...city.kerb(n.e, n.s) }); }
}
