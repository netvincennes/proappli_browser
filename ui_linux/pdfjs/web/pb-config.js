// Réglages de Private Browser pour pdf.js (fichier ajouté, absent de la version d'origine).
// Pas de JavaScript venant des PDF, pas de préférences gardées entre les documents,
// liens du document ouverts dans un nouvel onglet.
document.addEventListener("webviewerloaded", function () {
  // WebKitGTK peut lancer le lecteur avant d'avoir appliqué viewer.css (protocole pb-pdf://) :
  // pdf.js exige alors un conteneur en position absolue. On le pose en attendant la feuille de style.
  var c = document.getElementById("viewerContainer");
  if (c && getComputedStyle(c).position !== "absolute") {
    c.style.position = "absolute";
  }
  var o = window.PDFViewerApplicationOptions;
  if (!o) return;
  o.set("enableScripting", false);
  o.set("disablePreferences", true);
  o.set("externalLinkTarget", 2);
});
