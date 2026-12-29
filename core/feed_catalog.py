from __future__ import annotations

"""Built-in RSS/Atom feed catalog (optional sources).

These feeds are NOT subscribed automatically. The user picks the ones they want
from the News page. Some URLs may change or close over time; failures are shown
per feed by the News loader.
"""

from typing import Dict, List

# Each entry: name, url, category
FEED_CATALOG: List[Dict[str, str]] = [
    # --- Actualité générale FR ---
    {"name": "Le Monde – À la une", "url": "https://www.lemonde.fr/rss/une.xml", "category": "Actualité générale FR"},
    {"name": "Le Monde – International", "url": "https://www.lemonde.fr/international/rss_full.xml", "category": "Actualité générale FR"},
    {"name": "Le Monde – Idées", "url": "https://www.lemonde.fr/idees/rss_full.xml", "category": "Actualité générale FR"},
    {"name": "Le Figaro – Actualités", "url": "https://www.lefigaro.fr/rss/figaro_actualites.xml", "category": "Actualité générale FR"},
    {"name": "Le Figaro – Politique", "url": "https://www.lefigaro.fr/rss/figaro_politique.xml", "category": "Actualité générale FR"},
    {"name": "Libération", "url": "https://www.liberation.fr/arc/outboundfeeds/rss-all/collection/accueil-une/?outputType=xml", "category": "Actualité générale FR"},
    {"name": "franceinfo", "url": "https://www.francetvinfo.fr/titres.rss", "category": "Actualité générale FR"},
    {"name": "France 24 (FR)", "url": "https://www.france24.com/fr/rss", "category": "Actualité générale FR"},
    {"name": "RFI", "url": "https://www.rfi.fr/fr/rss", "category": "Actualité générale FR"},
    {"name": "Le Parisien", "url": "https://feeds.leparisien.fr/leparisien/rss", "category": "Actualité générale FR"},
    {"name": "20 Minutes", "url": "https://www.20minutes.fr/feeds/rss-une.xml", "category": "Actualité générale FR"},
    {"name": "L'Humanité", "url": "https://www.humanite.fr/feed", "category": "Actualité générale FR"},
    {"name": "Mediapart", "url": "https://www.mediapart.fr/articles/feed", "category": "Actualité générale FR"},
    {"name": "Le Monde diplomatique", "url": "https://www.monde-diplomatique.fr/rss", "category": "Actualité générale FR"},
    {"name": "L'Express", "url": "https://www.lexpress.fr/rss/alaune.xml", "category": "Actualité générale FR"},
    {"name": "Marianne", "url": "https://www.marianne.net/rss.xml", "category": "Actualité générale FR"},

    # --- Médias indépendants et alternatifs FR ---
    {"name": "Reporterre", "url": "https://reporterre.net/spip.php?page=backend", "category": "Médias indépendants FR"},
    {"name": "Basta!", "url": "https://basta.media/spip.php?page=backend", "category": "Médias indépendants FR"},
    {"name": "Acrimed", "url": "https://www.acrimed.org/spip.php?page=backend", "category": "Médias indépendants FR"},
    {"name": "Les-Crises", "url": "https://www.les-crises.fr/feed/", "category": "Médias indépendants FR"},
    {"name": "Réseau International", "url": "https://reseauinternational.net/feed/", "category": "Médias indépendants FR"},
    {"name": "Contrepoints", "url": "https://www.contrepoints.org/feed", "category": "Médias indépendants FR"},
    {"name": "Politis", "url": "https://www.politis.fr/feed/", "category": "Médias indépendants FR"},
    {"name": "La Quadrature du Net", "url": "https://www.laquadrature.net/feed/", "category": "Médias indépendants FR"},

    # --- Actualité générale EN ---
    {"name": "BBC News – Home", "url": "https://feeds.bbci.co.uk/news/rss.xml", "category": "Actualité générale EN"},
    {"name": "BBC News – World", "url": "https://feeds.bbci.co.uk/news/world/rss.xml", "category": "Actualité générale EN"},
    {"name": "The Guardian – World", "url": "https://www.theguardian.com/world/rss", "category": "Actualité générale EN"},
    {"name": "NYT – Home", "url": "https://rss.nytimes.com/services/xml/rss/nyt/HomePage.xml", "category": "Actualité générale EN"},
    {"name": "NYT – World", "url": "https://rss.nytimes.com/services/xml/rss/nyt/World.xml", "category": "Actualité générale EN"},
    {"name": "Al Jazeera", "url": "https://www.aljazeera.com/xml/rss/all.xml", "category": "Actualité générale EN"},
    {"name": "NPR", "url": "https://feeds.npr.org/1001/rss.xml", "category": "Actualité générale EN"},
    {"name": "Deutsche Welle", "url": "https://rss.dw.com/xml/rss-en-all", "category": "Actualité générale EN"},
    {"name": "France 24 (EN)", "url": "https://www.france24.com/en/rss", "category": "Actualité générale EN"},
    {"name": "Le Monde (EN)", "url": "https://www.lemonde.fr/en/rss/une.xml", "category": "Actualité générale EN"},
    {"name": "Washington Post – World", "url": "https://feeds.washingtonpost.com/rss/world", "category": "Actualité générale EN"},
    {"name": "Reuters (via Google News)", "url": "https://news.google.com/rss/search?q=when:24h+site:reuters.com&ceid=US:en&hl=en-US&gl=US", "category": "Actualité générale EN"},
    {"name": "ProPublica", "url": "https://feeds.propublica.org/propublica/main", "category": "Actualité générale EN"},

    # --- Médias indépendants et alternatifs EN ---
    {"name": "The Intercept", "url": "https://theintercept.com/feed/?rss", "category": "Médias indépendants EN"},
    {"name": "Democracy Now!", "url": "https://www.democracynow.org/democracynow.rss", "category": "Médias indépendants EN"},
    {"name": "Consortium News", "url": "https://consortiumnews.com/feed/", "category": "Médias indépendants EN"},
    {"name": "The Grayzone", "url": "https://thegrayzone.com/feed/", "category": "Médias indépendants EN"},
    {"name": "ZeroHedge", "url": "https://feeds.feedburner.com/zerohedge/feed", "category": "Médias indépendants EN"},
    {"name": "Declassified UK", "url": "https://www.declassifieduk.org/feed/", "category": "Médias indépendants EN"},
    {"name": "Racket (Matt Taibbi)", "url": "https://www.racket.news/feed", "category": "Médias indépendants EN"},
    {"name": "Glenn Greenwald", "url": "https://greenwald.substack.com/feed", "category": "Médias indépendants EN"},
    {"name": "Responsible Statecraft", "url": "https://responsiblestatecraft.org/feed/", "category": "Médias indépendants EN"},
    {"name": "Spiked", "url": "https://www.spiked-online.com/feed/", "category": "Médias indépendants EN"},
    {"name": "UnHerd", "url": "https://unherd.com/feed/", "category": "Médias indépendants EN"},
    {"name": "Disclose.tv (Telegram)", "url": "https://proappli.com/rss_from_telegram.php?page=disclosetv", "category": "Médias indépendants EN"},

    # --- Tech FR ---
    {"name": "Numerama", "url": "https://www.numerama.com/feed/", "category": "Tech FR"},
    {"name": "Korben", "url": "https://korben.info/feed", "category": "Tech FR"},
    {"name": "Next (ex-Next INpact)", "url": "https://next.ink/feed/", "category": "Tech FR"},
    {"name": "Frandroid", "url": "https://www.frandroid.com/feed", "category": "Tech FR"},
    {"name": "Clubic", "url": "https://www.clubic.com/feed/rss", "category": "Tech FR"},
    {"name": "Les Numériques", "url": "https://www.lesnumeriques.com/rss.xml", "category": "Tech FR"},
    {"name": "ZATAZ", "url": "https://www.zataz.com/feed/", "category": "Tech FR"},
    {"name": "Framablog", "url": "https://framablog.org/feed/", "category": "Tech FR"},
    {"name": "Developpez.com", "url": "https://www.developpez.com/index/rss", "category": "Tech FR"},
    {"name": "01net", "url": "https://www.01net.com/feed/", "category": "Tech FR"},

    # --- Tech, dev et sécurité EN ---
    {"name": "The Verge", "url": "https://www.theverge.com/rss/index.xml", "category": "Tech, dev et sécurité EN"},
    {"name": "Ars Technica", "url": "https://feeds.arstechnica.com/arstechnica/index", "category": "Tech, dev et sécurité EN"},
    {"name": "Hacker News", "url": "https://news.ycombinator.com/rss", "category": "Tech, dev et sécurité EN"},
    {"name": "TechCrunch", "url": "https://techcrunch.com/feed/", "category": "Tech, dev et sécurité EN"},
    {"name": "Wired", "url": "https://www.wired.com/feed/rss", "category": "Tech, dev et sécurité EN"},
    {"name": "Engadget", "url": "https://www.engadget.com/rss.xml", "category": "Tech, dev et sécurité EN"},
    {"name": "The Hacker News", "url": "https://feeds.feedburner.com/TheHackersNews", "category": "Tech, dev et sécurité EN"},
    {"name": "Slashdot", "url": "http://rss.slashdot.org/Slashdot/slashdotMain", "category": "Tech, dev et sécurité EN"},
    {"name": "Krebs on Security", "url": "https://krebsonsecurity.com/feed/", "category": "Tech, dev et sécurité EN"},
    {"name": "BleepingComputer", "url": "https://www.bleepingcomputer.com/feed/", "category": "Tech, dev et sécurité EN"},
    {"name": "The Register", "url": "https://www.theregister.com/headlines.atom", "category": "Tech, dev et sécurité EN"},
    {"name": "EFF", "url": "https://www.eff.org/rss/updates.xml", "category": "Tech, dev et sécurité EN"},
    {"name": "Schneier on Security", "url": "https://www.schneier.com/feed/atom/", "category": "Tech, dev et sécurité EN"},
    {"name": "Lobsters", "url": "https://lobste.rs/rss", "category": "Tech, dev et sécurité EN"},
    {"name": "DEV Community", "url": "https://dev.to/feed", "category": "Tech, dev et sécurité EN"},
    {"name": "Simon Willison", "url": "https://simonwillison.net/atom/everything/", "category": "Tech, dev et sécurité EN"},
    {"name": "MIT Technology Review", "url": "https://www.technologyreview.com/feed/", "category": "Tech, dev et sécurité EN"},
    {"name": "GitHub Blog", "url": "https://github.blog/feed/", "category": "Tech, dev et sécurité EN"},

    # --- Science ---
    {"name": "Nature", "url": "https://www.nature.com/nature.rss", "category": "Science"},
    {"name": "ScienceDaily", "url": "https://www.sciencedaily.com/rss/all.xml", "category": "Science"},
    {"name": "NASA", "url": "https://www.nasa.gov/feed/", "category": "Science"},
    {"name": "Quanta Magazine", "url": "https://api.quantamagazine.org/feed/", "category": "Science"},
    {"name": "New Scientist", "url": "https://www.newscientist.com/feed/home/", "category": "Science"},
    {"name": "arXiv cs.AI", "url": "https://rss.arxiv.org/rss/cs.AI", "category": "Science"},
    {"name": "Futura-Sciences", "url": "https://www.futura-sciences.com/rss/actualites.xml", "category": "Science"},
    {"name": "Sciences et Avenir", "url": "https://www.sciencesetavenir.fr/rss.xml", "category": "Science"},
    {"name": "CNRS Le journal", "url": "https://lejournal.cnrs.fr/rss", "category": "Science"},
    {"name": "The Conversation (FR)", "url": "https://theconversation.com/fr/articles.atom", "category": "Science"},
    {"name": "The Conversation (EN)", "url": "https://theconversation.com/global/articles.atom", "category": "Science"},

    # --- Économie et finance ---
    {"name": "Bloomberg – Markets", "url": "https://feeds.bloomberg.com/markets/news.rss", "category": "Économie et finance"},
    {"name": "Financial Times", "url": "https://www.ft.com/rss/home", "category": "Économie et finance"},
    {"name": "CNBC", "url": "https://www.cnbc.com/id/100003114/device/rss/rss.html", "category": "Économie et finance"},
    {"name": "Réserve fédérale", "url": "https://www.federalreserve.gov/feeds/press_all.xml", "category": "Économie et finance"},
    {"name": "BCE (presse)", "url": "https://www.ecb.europa.eu/rss/press.html", "category": "Économie et finance"},
    {"name": "Wolf Street", "url": "https://wolfstreet.com/feed/", "category": "Économie et finance"},
    {"name": "Capital", "url": "https://feed.prismamediadigital.com/v1/cap/rss", "category": "Économie et finance"},
    {"name": "Les Échos", "url": "https://www.lesechos.fr/rss/rss_une.xml", "category": "Économie et finance"},

    # --- Sport, jeux et culture ---
    {"name": "L'Équipe", "url": "https://dwh.lequipe.fr/api/edito/rss?path=/", "category": "Sport, jeux et culture"},
    {"name": "BBC Sport", "url": "https://feeds.bbci.co.uk/sport/rss.xml", "category": "Sport, jeux et culture"},
    {"name": "ESPN", "url": "https://www.espn.com/espn/rss/news", "category": "Sport, jeux et culture"},
    {"name": "IGN", "url": "https://feeds.feedburner.com/ign/all", "category": "Sport, jeux et culture"},
    {"name": "Pitchfork", "url": "https://pitchfork.com/feed/feed-news/rss", "category": "Sport, jeux et culture"},
]


def catalog_categories() -> List[str]:
    seen = []
    for item in FEED_CATALOG:
        cat = item.get("category") or "Autres"
        if cat not in seen:
            seen.append(cat)
    return seen


def catalog_by_category() -> Dict[str, List[Dict[str, str]]]:
    out: Dict[str, List[Dict[str, str]]] = {}
    for item in FEED_CATALOG:
        cat = item.get("category") or "Autres"
        out.setdefault(cat, []).append(item)
    return out


def catalog_feed_urls(category: str = "") -> List[str]:
    cat = (category or "").strip()
    return [item["url"] for item in FEED_CATALOG if not cat or item.get("category") == cat]
