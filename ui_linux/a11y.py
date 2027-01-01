"""Accessibilité commune aux interfaces GTK (Linux) et Qt (Windows).

- Pages internes pb:// : langue déclarée (bonne voix pour NVDA / Orca) et contour de focus
  bien visible pour la navigation au clavier.
- Dialogues GTK : chaque champ est relié à son étiquette, pour que le lecteur d'écran
  annonce « Nom, texte modifiable » au lieu de « texte modifiable ».
- Liste des raccourcis clavier (F1).
"""
from __future__ import annotations

from core.i18n import L
import re

# Langue des pages internes qui n'en déclarent pas (mise à jour par l'application).
page_lang = 'fr'

# Contour de focus en deux couleurs : visible sur les thèmes clairs comme sombres.
FOCUS_CSS = (
    "<style id='pb-a11y'>"
    ":focus-visible{outline:3px solid #1a73e8 !important;outline-offset:2px !important;"
    "box-shadow:0 0 0 5px #fff !important}"
    "summary:focus-visible{border-radius:4px}"
    "@media (prefers-reduced-motion:reduce){*{scroll-behavior:auto !important}}"
    "</style>"
)

_HTML_TAG = re.compile(r'<html(\s[^>]*)?>', re.IGNORECASE)


def internal_html(content):
    """Ajoute la langue et le style de focus à une page interne (texte HTML)."""
    if not isinstance(content, str) or "pb-a11y" in content:
        return content
    m = _HTML_TAG.search(content[:2000])
    if m and 'lang=' not in (m.group(1) or '').lower():
        content = content[:m.start()] + f'<html lang="{page_lang}"{m.group(1) or ""}>' + content[m.end():]
    low = content[:4000].lower()
    i = low.find('</head>')
    if i >= 0:
        return content[:i] + FOCUS_CSS + content[i:]
    i = low.find('<body')
    if i >= 0:
        return content[:i] + FOCUS_CSS + content[i:]
    return content


# --- raccourcis clavier (affichés par F1) ---------------------------------------------------------
SHORTCUTS = [
    ("Navigation", [
        ("Tab / Maj+Tab", "Élément suivant / précédent"),
        ("F6 / Maj+F6", "Zone suivante / précédente : barre d'adresse, onglets, page"),
        ("Alt (seul) ou F10", "Ouvrir le menu principal (flèches pour se déplacer, Entrée pour choisir)"),
        ("Échap", "Fermer un menu ou une recherche, quitter le plein écran, arrêter le chargement"),
        ("Ctrl+L ou Alt+D", "Aller à la barre d'adresse"),
        ("Alt+← / Alt+→", "Page précédente / suivante"),
        ("Alt+Début", "Page d'accueil"),
        ("F5 ou Ctrl+R", "Recharger la page"),
    ]),
    ("Onglets", [
        ("Ctrl+T", "Nouvel onglet"),
        ("Ctrl+Maj+P", "Nouvel onglet privé"),
        ("Ctrl+W", "Fermer l'onglet"),
        ("Ctrl+clic ou clic du milieu", "Ouvrir le lien dans un nouvel onglet (Ctrl+Maj+clic : et y aller)"),
        ("Ctrl+Tab / Ctrl+Maj+Tab", "Onglet suivant / précédent"),
        ("Flèches haut / bas", "Dans la liste des onglets : changer d'onglet"),
        ("Entrée", "Dans la liste des onglets : aller à la page"),
        ("Suppr", "Dans la liste des onglets : fermer l'onglet"),
    ]),
    ("Favoris", [
        ("Ctrl+D", "Ajouter la page aux favoris"),
        ("Ctrl+B", "Afficher / masquer les favoris"),
        ("Flèches → / ←", "Ouvrir / fermer un dossier"),
        ("Entrée", "Ouvrir le favori"),
        ("F2 / Suppr", "Modifier / supprimer le favori"),
    ]),
    ("Page", [
        ("Ctrl+F", "Rechercher dans la page (F3 / Maj+F3 : suivant / précédent)"),
        ("Ctrl+ + / Ctrl+ - / Ctrl+0", "Zoom avant / arrière / normal"),
        ("Ctrl+J", "Téléchargements"),
        ("Ctrl+Maj+E", "Mes fichiers : liens, projets, recherche"),
        ("Ctrl+Maj+I", "Carnet IA : questions, résumés, quiz, podcast"),
        ("Ctrl+Maj+B", "Livres : chercher, lire, écouter"),
        ("Ctrl+Maj+L", "Dans un livre : lire à voix haute / pause"),
        ("Ctrl+Maj+flèches", "Dans un livre : partie (gauche, droite) ou paragraphe (haut, bas)"),
        ("Ctrl+P", "Imprimer"),
        ("F11", "Plein écran"),
        ("F1", "Cette aide"),
    ]),
]


def shortcuts_text() -> str:
    from core import macos
    fix = macos.label if macos.MAC else (lambda t: t)
    key = (lambda k: fix(k) if fix(k) != k else L(k)) if macos.MAC else L
    out = []
    for section, rows in SHORTCUTS:
        out.append(L(section))
        out.extend(f"  {key(k)} : {fix(L(v))}" for k, v in rows)
        out.append("")
    return "\n".join(out).strip()


# --- dialogues GTK ------------------------------------------------------------------------------
def _is_input(w, Gtk) -> bool:
    return isinstance(w, (Gtk.Entry, Gtk.ComboBox, Gtk.SpinButton, Gtk.TextView, Gtk.Scale,
                          Gtk.FileChooserButton, Gtk.Switch))


def _first_input(w, Gtk):
    """Le champ d'un widget (lui-même ou celui d'une zone de défilement / d'un cadre)."""
    if _is_input(w, Gtk):
        return w
    if isinstance(w, (Gtk.ScrolledWindow, Gtk.Frame, Gtk.Viewport)):
        child = w.get_child()
        return _first_input(child, Gtk) if child is not None else None
    return None


def _label_text(lbl) -> str:
    try:
        return (lbl.get_text() or '').strip().rstrip(':').strip()
    except Exception:
        return ''


def _bind(label, inp) -> None:
    label.set_mnemonic_widget(inp)          # relation « étiqueté par » (Orca, NVDA)
    try:
        acc = inp.get_accessible()
        text = _label_text(label)
        # une liste déroulante a d'office sa valeur pour nom (« 100 % ») : l'étiquette passe avant
        is_combo = type(inp).__name__.startswith('ComboBox')
        if acc is not None and text and (is_combo or not acc.get_name()):
            acc.set_name(text)
    except Exception:
        pass


def link_labels(widget, Gtk) -> None:
    """Relie chaque étiquette au champ qui la suit (boîtes et grilles), récursivement.

    Donne aussi un nom accessible aux champs qui n'ont qu'un texte d'exemple (placeholder)."""
    try:
        children = widget.get_children() if isinstance(widget, Gtk.Container) else []
    except Exception:
        children = []
    if isinstance(widget, Gtk.Grid):
        cells = {}
        for c in children:
            try:
                cells[(widget.child_get_property(c, 'left-attach'), widget.child_get_property(c, 'top-attach'))] = c
            except Exception:
                pass
        for (x, y), c in cells.items():
            if isinstance(c, Gtk.Label) and c.get_mnemonic_widget() is None:
                nxt = cells.get((x + 1, y))
                inp = _first_input(nxt, Gtk) if nxt is not None else None
                if inp is not None:
                    _bind(c, inp)
    elif isinstance(widget, Gtk.Box):
        for a, b in zip(children, children[1:]):
            if isinstance(a, Gtk.Label) and a.get_mnemonic_widget() is None:
                inp = _first_input(b, Gtk)
                if inp is not None:
                    _bind(a, inp)
    for c in children:
        if isinstance(c, Gtk.Entry):
            try:
                acc = c.get_accessible()
                if acc is not None and not acc.get_name():
                    ph = (c.get_placeholder_text() or '').strip()
                    if ph:
                        acc.set_name(ph)
            except Exception:
                pass
        link_labels(c, Gtk)


def patch_gtk_dialogs(Gtk) -> None:
    """Avant l'affichage de chaque dialogue : étiquettes reliées à leurs champs."""
    if getattr(Gtk.Dialog, '_pb_a11y', False):
        return
    orig_run = Gtk.Dialog.run
    orig_show_all = Gtk.Dialog.show_all

    def run(self, *a, **k):
        try:
            link_labels(self, Gtk)
        except Exception:
            pass
        return orig_run(self, *a, **k)

    def show_all(self, *a, **k):
        r = orig_show_all(self, *a, **k)
        try:
            link_labels(self, Gtk)
        except Exception:
            pass
        return r

    Gtk.Dialog.run = run
    Gtk.Dialog.show_all = show_all
    Gtk.Dialog._pb_a11y = True
