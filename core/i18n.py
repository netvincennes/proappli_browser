from __future__ import annotations

import html as _html
import json
import locale
import os
import re
from pathlib import Path
from typing import Any, Dict

SUPPORTED_LANGS = ["fr", "en"]
DEFAULT_LANG = "fr"
LANG_NAMES = {"fr": "Français", "en": "English"}


# Autres langues : un fichier data/lang/<code>.json par langue (tools/langues.py), clé = phrase française.
# Le programme ne connaît que « fr » et « en » ; une autre langue se pose sur l'anglais, qui reste affiché là où une phrase manque.
LANG_DIR = Path(__file__).resolve().parents[1] / "data" / "lang"
# Phrases écrites une seule fois dans le code : L("français {0}"), et texte des pages internes (page()).
# data/lang/en.json les donne en anglais ; data/lang/fr.json donne en français celles qui sont écrites en anglais.
_extra: Dict[str, str] = {}      # langue ajoutée
_patterns: list = []
_base: Dict[str, str] = {}       # français ou anglais
_base_patterns: list = []
_code = ""


def languages() -> Dict[str, str]:
    """Langues proposées : {code: nom}."""
    out = dict(LANG_NAMES)
    for p in sorted(LANG_DIR.glob("*.json")):
        try:
            out.setdefault(p.stem, json.loads(p.read_text(encoding="utf-8")).get("_name") or p.stem)
        except (OSError, ValueError, AttributeError):
            pass
    return out


_HOLE = re.compile(r"(\{\d\}|%[sd])")


def _load(code: str):
    """Phrases d'un fichier de langue, et modèles de celles qui contiennent une valeur ({0}, %s)."""
    try:
        words = {k: v for k, v in json.loads((LANG_DIR / (code + ".json")).read_text(encoding="utf-8")).items() if isinstance(v, str) and v and k != "_name"}
    except (OSError, ValueError, AttributeError):
        return {}, []
    patterns = []
    for k, v in words.items():
        if _HOLE.search(k):
            rx = "".join("(.*?)" if _HOLE.fullmatch(x) else re.escape(x) for x in _HOLE.split(k))
            patterns.append((len(_HOLE.sub("", k)), re.compile(rx, re.S), v))
    patterns.sort(key=lambda x: -x[0])                  # la phrase la plus précise d'abord
    return words, patterns


def _find(words, patterns, text: str, least: int = 0):
    """Traduction de text, ou None. least : nombre de lettres fixes exigé d'un modèle."""
    if text in words:
        return words[text]
    for n, rx, v in patterns:
        if n < least:
            break
        m = rx.fullmatch(text)
        if m:
            g, seq = m.groups(), iter(m.groups())
            return _HOLE.sub(lambda h: next(seq, h[0]) if h[0][0] == "%" else g[int(h[0][1])] if int(h[0][1]) < len(g) else h[0], v)
    return None


def L(text: str) -> str:
    """Phrase du programme dans la langue affichée ; inchangée si sa traduction manque."""
    if not _code:
        use("fr")
    if _extra:
        r = _find(_extra, _patterns, text)
        if r is not None:
            return r
    r = _find(_base, _base_patterns, text)
    return text if r is None else r


_NODE = re.compile(r"""(?is)<(script|style|textarea|pre|code)\b.*?</\1\s*>|<!--.*?-->|<[^<>]*>|[^<]+""")
_ATTR = re.compile(r"""(\s(?:placeholder|title|aria-label|alt)=)(?:'([^']*)'|"([^"]*)")""")


def page(content: str) -> str:
    """Page interne écrite en français, affichée dans une autre langue : traduit les textes et les bulles d'aide connus."""
    if _code in ("", "fr"):
        return content

    def word(raw):
        t = re.sub(r"\s+", " ", _html.unescape(raw)).strip()
        if len(t) < 2:
            return None
        r = _find(_extra, _patterns, t, 15) if _extra else None
        return r if r is not None else _find(_base, _base_patterns, t, 15)

    def attr(m):
        r = word(m[2] if m[2] is not None else m[3])
        return m[0] if r is None else m[1] + '"' + _html.escape(r) + '"'

    def node(m):
        s = m[0]
        if s[0] == "<":
            return s if m[1] or s[1:2] in "!/" else _ATTR.sub(attr, s)
        r = word(s)
        return s if r is None else s[:len(s) - len(s.lstrip())] + _html.escape(r, quote=False) + s[len(s.rstrip()):]
    return _NODE.sub(node, content)


def use(code: str) -> str:
    """Choisit la langue affichée ; renvoie « fr » ou « en », la langue de base des pages."""
    global _extra, _patterns, _base, _base_patterns, _code
    if code == _code:
        return "fr" if code == "fr" else "en"
    _extra, _patterns = _load(code) if code not in SUPPORTED_LANGS else ({}, [])
    _base, _base_patterns = _load("fr" if code == "fr" else "en")
    _code = code
    return "fr" if code == "fr" else "en"


def current() -> str:
    return _code or "fr"


def translate(fr: str, en: str) -> str:
    """Phrase dans la langue ajoutée ; l'anglais si elle n'y est pas."""
    if not _extra:
        return en
    r = _find(_extra, _patterns, fr)
    return en if r is None else r


def pick(lang: str | None, fr: str, en: str) -> str:
    """fr ou en selon la langue de la page, ou la traduction de la langue ajoutée."""
    return fr if lang != "en" else translate(fr, en)


def detect_lang() -> str:
    try:
        loc = (locale.getlocale()[0] or locale.getdefaultlocale()[0] or os.environ.get("LANG", "") or "").lower()
    except Exception:
        loc = (os.environ.get("LANG", "") or "").lower()
    short = loc[:2]
    if short in languages():
        return short
    return "fr"


def normalize_lang(lang: str | None) -> str:
    v = (lang or "").strip().lower()
    if v in SUPPORTED_LANGS:
        return v
    # allow en_US etc.
    short = v.split("_")[0].split("-")[0]
    if short in SUPPORTED_LANGS:
        return short
    return "en" if short and (LANG_DIR / (short + ".json")).is_file() else DEFAULT_LANG


STRINGS: Dict[str, Dict[str, str]] = {
    # Nav / common
    "nav.home": {"fr": "Accueil", "en": "Home"},
    "nav.news": {"fr": "Actualités", "en": "News"},
    "nav.weather": {"fr": "Météo", "en": "Weather"},
    "nav.files": {"fr": "Mes fichiers", "en": "My files"},
    "nav.books": {"fr": "Livres", "en": "Books"},
    "nav.images": {"fr": "Images", "en": "Images"},
    "nav.music": {"fr": "Musique", "en": "Music"},
    "nav.play": {"fr": "Jeux", "en": "Games"},
    "nav.mail": {"fr": "Mail", "en": "Mail"},
    "nav.dm": {"fr": "DM", "en": "DM"},
    "nav.forums": {"fr": "Forums", "en": "Forums"},
    "nav.videos": {"fr": "Vidéos", "en": "Videos"},
    "nav.ads": {"fr": "Annonces", "en": "Classifieds"},
    "nav.contacts": {"fr": "Contacts", "en": "Contacts"},
    "nav.feed": {"fr": "Fil", "en": "Feed"},
    "nav.zaps": {"fr": "Zaps / Lightning", "en": "Zaps / Lightning"},
    "nav.about": {"fr": "À propos", "en": "About"},
    "nav.office": {"fr": "Office", "en": "Office"},
    "lang.label": {"fr": "Langue", "en": "Language"},
    "lang.switch_to": {"fr": "English", "en": "Français"},
    "common.loading": {"fr": "Chargement...", "en": "Loading..."},
    "common.loading_short": {"fr": "Chargement…", "en": "Loading…"},
    "common.error": {"fr": "Erreur", "en": "Error"},
    "common.cancel": {"fr": "Annuler", "en": "Cancel"},
    "common.save": {"fr": "Enregistrer", "en": "Save"},
    "common.delete": {"fr": "Supprimer", "en": "Delete"},
    "common.add": {"fr": "Ajouter", "en": "Add"},
    "common.open": {"fr": "Ouvrir", "en": "Open"},
    "common.refresh": {"fr": "Rafraîchir", "en": "Refresh"},
    "common.back": {"fr": "Retour", "en": "Back"},
    "common.name_optional": {"fr": "Nom (optionnel)", "en": "Name (optional)"},
    "common.url": {"fr": "URL", "en": "URL"},

    # Home
    "home.title": {"fr": "Private Browser", "en": "Private Browser"},
    "home.subtitle": {"fr": "Page d'accueil locale. Privé par défaut. Pas de compte. Pas de télémétrie.",
                      "en": "Local home page. Private by default. No account. No telemetry."},
    "home.search_title": {"fr": "Recherche web", "en": "Web search"},
    "home.search_label": {"fr": "Rechercher", "en": "Search"},
    "home.search_placeholder": {"fr": "Tapez votre recherche...", "en": "Type your search..."},
    "home.engine_label": {"fr": "Moteur", "en": "Engine"},
    "home.search_button": {"fr": "Rechercher", "en": "Search"},
    "home.search_note": {"fr": "Par défaut : ProAppli Search. Vous pouvez aussi utiliser Qwant, DuckDuckGo, Brave Search, Startpage.",
                         "en": "Default: ProAppli Search. You can also use Qwant, DuckDuckGo, Brave Search, Startpage."},
    "home.bookmarks": {"fr": "Favoris", "en": "Bookmarks"},
    "home.no_bookmarks": {"fr": "Aucun favori. Ajoutez-en un avec ★ ou le formulaire.", "en": "No bookmarks. Add one with ★ or the form."},
    "home.add_bookmark": {"fr": "Ajouter un favori", "en": "Add a bookmark"},
    "home.bookmark_title": {"fr": "Titre (optionnel)", "en": "Title (optional)"},
    "home.bookmark_url": {"fr": "URL", "en": "URL"},
    "home.bookmark_add_btn": {"fr": "Ajouter", "en": "Add"},
    "home.bookmark_tip": {"fr": "Astuce : le bouton ★ affiche/masque les favoris dans la barre latérale.",
                          "en": "Tip: the ★ button shows/hides bookmarks in the sidebar."},
    "home.remove": {"fr": "Supprimer", "en": "Remove"},

    # News
    "news.title": {"fr": "Actualités", "en": "News"},
    "news.intro": {"fr": "Page locale. Les flux RSS sont chargés à la demande. Les articles déjà chargés restent en mémoire (cache local de session) jusqu’à fermeture du navigateur. Fichier local : {path}",
                   "en": "Local page. RSS feeds are loaded on demand. Already loaded articles stay in memory (local session cache) until the browser is closed. Local file: {path}"},
    "news.refresh_all": {"fr": "Rafraîchir tous les flux", "en": "Refresh all feeds"},
    "news.add_source": {"fr": "Ajouter une source RSS", "en": "Add an RSS source"},
    "news.feed_name_placeholder": {"fr": "Ex: FranceSoir", "en": "Ex: FranceSoir"},
    "news.feed_url": {"fr": "URL du flux RSS", "en": "RSS feed URL"},
    "news.reload_feed": {"fr": "Recharger ce flux", "en": "Reload this feed"},
    "news.delete_feed": {"fr": "Supprimer ce flux", "en": "Delete this feed"},
    "news.loading_feed": {"fr": "Chargement de ce flux…", "en": "Loading this feed…"},
    "news.refreshing": {"fr": "Actualisation…", "en": "Refreshing…"},
    "news.no_source": {"fr": "Aucune source configurée.", "en": "No source configured."},
    "news.not_loaded": {"fr": "Pas encore chargé. Cliquez sur “Recharger ce flux”.", "en": "Not loaded yet. Click “Reload this feed”."},
    "news.no_article": {"fr": "Aucun article.", "en": "No articles."},

    # Weather
    "weather.title": {"fr": "Météo", "en": "Weather"},
    "weather.intro": {"fr": "Page locale. La météo est chargée à la demande via Open-Meteo (pas de clé API). La ville choisie est mémorisée localement. Fichier local : {path}",
                      "en": "Local page. Weather is loaded on demand via Open-Meteo (no API key). The chosen city is saved locally. Local file: {path}"},
    "weather.city_label": {"fr": "Ville", "en": "City"},
    "weather.city_placeholder": {"fr": "Ex: Paris, Bruxelles, Montréal...", "en": "Ex: Paris, Brussels, Montreal..."},
    "weather.show": {"fr": "Afficher la météo", "en": "Show weather"},
    "weather.refresh": {"fr": "Actualiser", "en": "Refresh"},
    "weather.quick_cities": {"fr": "Villes rapides :", "en": "Quick cities:"},
    "weather.empty_title": {"fr": "Choisissez une ville", "en": "Choose a city"},
    "weather.empty_text": {"fr": "Aucune position automatique : vous gardez le contrôle. Entrez une ville puis cliquez sur “Afficher la météo”.",
                           "en": "No automatic location: you stay in control. Enter a city then click “Show weather”."},
    "weather.feels_like": {"fr": "Ressenti", "en": "Feels like"},
    "weather.max_min": {"fr": "Max / Min", "en": "Max / Min"},
    "weather.air": {"fr": "Air", "en": "Air"},
    "weather.humidity": {"fr": "Humidité", "en": "Humidity"},
    "weather.wind": {"fr": "Vent", "en": "Wind"},
    "weather.air_quality": {"fr": "Qualité de l’air", "en": "Air quality"},
    "weather.next_hours": {"fr": "Prochaines heures", "en": "Next hours"},
    "weather.next_days": {"fr": "Prévisions 7 jours", "en": "7-day forecast"},
    "weather.source": {"fr": "Source : Open-Meteo (prévision + géocodage + qualité de l’air), requête envoyée uniquement quand vous demandez la météo.",
                       "en": "Source: Open-Meteo (forecast + geocoding + air quality), request sent only when you ask for weather."},
    "weather.loading": {"fr": "Chargement de la météo…", "en": "Loading weather…"},
    "weather.error": {"fr": "Erreur météo :", "en": "Weather error:"},
    "weather.now": {"fr": "Maintenant", "en": "Now"},

    # Music
    "music.title": {"fr": "Musique / Webradios", "en": "Music / Web radios"},
    "music.intro": {"fr": "Page locale. Une seule radio peut jouer à la fois. Fichier local : {path}",
                    "en": "Local page. Only one radio can play at a time. Local file: {path}"},
    "music.my_radios": {"fr": "Mes webradios", "en": "My web radios"},
    "music.play_hint": {"fr": "Cliquez sur lecture. Si vous lancez une autre radio, la précédente s'arrête automatiquement.",
                        "en": "Click play. If you start another radio, the previous one stops automatically."},
    "music.none": {"fr": "Aucune webradio. Ajoutez-en depuis la liste.", "en": "No web radio. Add one from the list."},
    "music.add_title": {"fr": "Ajouter une webradio (liste prête)", "en": "Add a web radio (ready-made list)"},
    "music.choose": {"fr": "Choisir une webradio (FR, UK, US, IT, ES, IL...)", "en": "Choose a web radio (FR, UK, US, IT, ES, IL...)"},
    "music.choose_placeholder": {"fr": "-- Choisir une webradio --", "en": "-- Choose a web radio --"},
    "music.already_added": {"fr": "(déjà ajoutée)", "en": "(already added)"},
    "music.add_btn": {"fr": "Ajouter", "en": "Add"},
    "music.hint_hls": {"fr": "Astuce : certaines radios utilisent des flux M3U8/HLS qui peuvent dépendre du support WebKit de votre système.",
                       "en": "Tip: some radios use M3U8/HLS streams that may depend on your system's WebKit support."},
    "music.add_manual": {"fr": "Ajouter une webradio manuellement", "en": "Add a web radio manually"},
    "music.name": {"fr": "Nom", "en": "Name"},
    "music.stream_url": {"fr": "URL du flux audio", "en": "Audio stream URL"},

    # Play
    "play.title": {"fr": "Jeux", "en": "Games"},
    "play.intro": {"fr": "Mini-jeux locaux (hors ligne) et jeux web (connexion Internet nécessaire).",
                   "en": "Local mini-games (offline) and web games (internet connection required)."},
    "play.local": {"fr": "Jeux locaux", "en": "Local games"},
    "play.local_hint": {"fr": "Fonctionnent sans Internet, directement dans Private Browser.", "en": "Work offline, directly inside Private Browser."},
    "play.web": {"fr": "Jeux web", "en": "Web games"},
    "play.web_hint": {"fr": "Liens vers des jeux en ligne (ouverts dans un onglet).", "en": "Links to online games (opened in a tab)."},
    "play.fullscreen_tip": {"fr": "Astuce : le bouton ⛶ de la barre d'outils (ou F11) met n'importe quel jeu en plein écran.",
                            "en": "Tip: the ⛶ toolbar button (or F11) puts any game in fullscreen."},
    "play.crosswords": {"fr": "Mots croisés par thème", "en": "Crosswords by theme"},
    "play.crosswords_hint": {"fr": "Grilles de mots croisés en ligne sur mots-croises.app, classées par thème.",
                             "en": "Online crossword puzzles on mots-croises.app, organized by theme."},
    "play.flappy_desc": {"fr": "Mini-jeu local hors ligne. Touchez/clic/espace pour voler.",
                         "en": "Local offline mini-game. Tap/click/space to fly."},
    "play.snake_desc": {"fr": "Mini-jeu local hors ligne. Flèches ou glisser pour diriger.",
                        "en": "Local offline mini-game. Arrows or swipe to steer."},
    "play.open": {"fr": "Ouvrir", "en": "Open"},

    # Mail
    "mail.title": {"fr": "Messagerie", "en": "Mail"},
    "mail.subtitle": {"fr": "IMAP / SMTP, à la demande. Aucune synchronisation en arrière-plan.",
                      "en": "IMAP / SMTP, on demand. No background synchronization."},
    "mail.loading": {"fr": "Connexion au serveur en cours…", "en": "Connecting to server…"},
    "mail.loading_full": {"fr": "Chargement du message complet…", "en": "Loading full message…"},
    "mail.loading_delete": {"fr": "Suppression du message en cours…", "en": "Deleting message…"},
    "mail.only_action": {"fr": "— uniquement le temps de cette action.", "en": "— only for the duration of this action."},
    "mail.no_account": {"fr": "Aucun compte mail configuré", "en": "No mail account configured"},
    "mail.no_account_hint": {"fr": "Ajoutez un compte IMAP / SMTP. Les 100 derniers messages seront gardés en aperçu local (date, expéditeur, destinataires, sujet, 2 lignes) pour une ouverture rapide.",
                             "en": "Add an IMAP / SMTP account. The last 100 messages are kept as a local preview (date, sender, recipients, subject, 2 lines) for fast opening."},
    "mail.configure": {"fr": "Configurer un compte", "en": "Configure an account"},
    "mail.refresh": {"fr": "↻ Rafraîchir", "en": "↻ Refresh"},
    "mail.compose": {"fr": "✎ Nouveau message", "en": "✎ New message"},
    "mail.accounts": {"fr": "⚙ Comptes", "en": "⚙ Accounts"},
    "mail.clear_cache": {"fr": "✕ Vider le cache", "en": "✕ Clear cache"},
    "mail.cache_info": {"fr": "Cache local : {count} message(s) · au plus {limit} · dernière actualisation : {last} · aucune connexion automatique.",
                        "en": "Local cache: {count} message(s) · at most {limit} · last refresh: {last} · no automatic connection."},
    "mail.privacy_title": {"fr": "Confidentialité", "en": "Privacy"},
    "mail.privacy_text": {"fr": "Le cache local ne contient que la date, l'expéditeur, les destinataires, le sujet et un aperçu de 2 lignes des 100 derniers messages. Le contenu complet d'un message n'est chargé que quand vous le demandez, et il est affiché en texte brut : aucune image distante ni traceur n'est chargé. Le mot de passe reste dans votre profil local, dans un fichier réservé à votre utilisateur.",
                          "en": "The local cache contains only date, sender, recipients, subject and a 2-line preview of the last 100 messages. Full message content is loaded only when you ask for it, and is shown as plain text: no remote images or trackers are loaded. The password stays in your local profile, in a user-only file."},
    "mail.empty_cache": {"fr": "Aucun message en cache. Cliquez sur « ↻ Rafraîchir » pour charger les {limit} derniers messages du serveur.",
                         "en": "No cached messages. Click “↻ Refresh” to load the last {limit} messages from the server."},
    "mail.back_to_list": {"fr": "← Retour à la liste", "en": "← Back to list"},
    "mail.reply": {"fr": "↩ Répondre", "en": "↩ Reply"},
    "mail.delete": {"fr": "🗑 Supprimer", "en": "🗑 Delete"},
    "mail.delete_confirm_title": {"fr": "Supprimer ce message ?", "en": "Delete this message?"},
    "mail.delete_confirm_text": {"fr": "Il sera supprimé du serveur IMAP et retiré du cache local. Cette action est irréversible.",
                                 "en": "It will be deleted from the IMAP server and removed from local cache. This action cannot be undone."},
    "mail.delete_confirm_btn": {"fr": "Supprimer définitivement", "en": "Delete permanently"},
    "mail.load_full": {"fr": "Charger le message complet", "en": "Load full message"},
    "mail.load_full_hint": {"fr": "Seul ce message est téléchargé, à la demande.", "en": "Only this message is downloaded, on demand."},
    "mail.show_images": {"fr": "Afficher les images de ce message", "en": "Show images for this message"},
    "mail.hide_images": {"fr": "Masquer les images", "en": "Hide images"},
    "mail.images_blocked": {"fr": "🖼️ {n} image(s)/contenu(s) distant(s) bloqué(s) pour protéger votre vie privée.", "en": "🖼️ {n} remote image(s)/content blocked to protect your privacy."},
    "mail.images_allowed": {"fr": "Images distantes autorisées pour ce message uniquement.", "en": "Remote images allowed for this message only."},
    "mail.html_safe": {"fr": "Affichage HTML (scripts et contenus actifs supprimés). Aucune image distante chargée.", "en": "HTML display (scripts and active content removed). No remote images loaded."},
    "mail.show_plain": {"fr": "Afficher la version texte brut", "en": "Show plain text version"},
    "mail.no_text": {"fr": "(message sans texte affichable)", "en": "(message with no displayable text)"},
    "mail.no_preview": {"fr": "(aucun aperçu)", "en": "(no preview)"},
    "mail.no_subject": {"fr": "(sans objet)", "en": "(no subject)"},
    "mail.attachments": {"fr": "Pièces jointes (non téléchargées) :", "en": "Attachments (not downloaded):"},
    "mail.from": {"fr": "De", "en": "From"},
    "mail.to": {"fr": "À", "en": "To"},
    "mail.date": {"fr": "Date", "en": "Date"},
    "mail.compose_title": {"fr": "Nouveau message", "en": "New message"},
    "mail.send": {"fr": "Envoyer", "en": "Send"},
    "mail.sending": {"fr": "Envoi en cours…", "en": "Sending…"},
    "mail.send_wait": {"fr": "⏳ Envoi du message en cours, veuillez patienter…", "en": "⏳ Sending message, please wait…"},
    "mail.cc": {"fr": "Cc", "en": "Cc"},
    "mail.subject": {"fr": "Sujet", "en": "Subject"},
    "mail.message": {"fr": "Message", "en": "Message"},
    "mail.to_placeholder": {"fr": "destinataire@example.org", "en": "recipient@example.org"},
    "mail.cc_placeholder": {"fr": "copie (optionnel)", "en": "copy (optional)"},
    "mail.never": {"fr": "jamais", "en": "never"},

    # Generic UI / menu
    "menu.file": {"fr": "Fichier", "en": "File"},
    "menu.edit": {"fr": "Édition", "en": "Edit"},
    "menu.view": {"fr": "Affichage", "en": "View"},
    "menu.history": {"fr": "Historique", "en": "History"},
    "menu.bookmarks": {"fr": "Marque-pages", "en": "Bookmarks"},
    "menu.profiles": {"fr": "Profils", "en": "Profiles"},
    "menu.tools": {"fr": "Outils", "en": "Tools"},
    "menu.settings": {"fr": "Paramètres", "en": "Settings"},
    "menu.help": {"fr": "Aide", "en": "Help"},
    "menu.quit": {"fr": "Quitter", "en": "Quit"},
}


def t(lang: str | None, key: str, **kwargs: Any) -> str:
    lang = normalize_lang(lang)
    entry = STRINGS.get(key)
    if not entry:
        text = key
    else:
        text = entry.get(lang) or entry.get(DEFAULT_LANG) or entry.get("en") or key
        if lang == "en" and _extra and entry.get("fr"):
            # {n} du catalogue de la page : gardé tel quel
            text = _extra.get(entry["fr"], text)
    if kwargs:
        try:
            return text.format(**kwargs)
        except Exception:
            return text
    return text
