from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Dict, List

DEFAULT_HOME = "pb://home"
DEFAULT_ADGUARD_DOH = "https://dns.adguard-dns.com/dns-query"
DEFAULT_ADGUARD_FAMILY_DOH = "https://family.adguard-dns.com/dns-query"
DEFAULT_ADGUARD_UNFILTERED_DOH = "https://unfiltered.adguard-dns.com/dns-query"


@dataclass
class Settings:
    home_url: str = DEFAULT_HOME
    search_url: str = "https://proappli.com/websearch.php?q={query}&type=web&lang=fr&format=html"
    search_name: str = "ProAppli Search"
    doh_endpoint: str = DEFAULT_ADGUARD_DOH
    dns_blocking_enabled: bool = True
    adblock_enabled: bool = True
    downloads_ask: bool | None = None  # demander l'emplacement de chaque fichier (None : choix par défaut de l'interface)
    passwords_enabled: bool = True  # proposer d'enregistrer et remplir les mots de passe (pb://passwords)
    content_filters_enabled: bool = True  # filtres WebKit : bloquent pubs et pisteurs dans les pages (listes compilées une fois, mises en cache)
    https_only: bool = True
    private_mode: bool = False
    restore_session: bool = False
    protection_level: str = "standard"  # standard|strict|off
    clean_on_exit: bool = False
    theme_id: str = "nordic-frost"
    # Lisibilité (Paramètres › Taille du texte et zoom)
    default_zoom: float = 1.0          # zoom de toutes les pages et des nouveaux onglets
    zoom_text_only: bool = False       # agrandir le texte seulement (Linux ; Windows : page entière)
    min_font_size: int = 0             # taille minimale des caractères en pixels (0 = aucune)
    site_zoom: Dict[str, float] = field(default_factory=dict)   # zoom retenu par site (jamais en privé)
    high_contrast_auto: bool = True    # Windows : suivre le mode « Contraste élevé » du système
    theme_before_contrast: str = ""    # thème à remettre quand le système quitte le contraste élevé
    enabled_blocklists: List[str] = field(default_factory=lambda: ["ads-trackers", "phishing-local"])
    custom_blocklist_url: str = ""
    phishing_blocklist_url: str = "https://phishing.army/download/phishing_army_blocklist_extended.txt"
    # Alternative frontends (privacy redirects)
    alt_frontends_enabled: bool = False
    redirect_youtube: bool = True
    redirect_youtube_music: bool = True
    redirect_reddit: bool = True
    redirect_twitter: bool = True
    redirect_instagram: bool = False
    alt_youtube_instance: str = "https://piped.video"
    alt_youtube_music_instance: str = "https://hyperpipe.surge.sh"
    alt_reddit_instance: str = "https://redlib.catsarch.com"
    alt_twitter_instance: str = "https://nitter.net"
    alt_instagram_instance: str = ""
    # File sharing (local-first, manual)
    blossom_server_url: str = "https://blossom.primal.net"
    torrent_client_cmd: str = ""  # optional external client command; empty = manual
    i2p_enabled: bool = False
    i2p_proxy_host: str = "127.0.0.1"
    i2p_proxy_port: int = 4444
    mail_last_account: str = ""  # id of the mail account shown last (client mail local-first)
    # Video search sources remembered between sessions (youtube, crowdbunker, odysee, peertube)
    video_sources: List[str] = field(default_factory=lambda: ["youtube", "crowdbunker", "odysee", "peertube"])
    # Project donation target (public info, editable in the local donate page later)
    donation_name: str = "Proappli"
    donation_lud16: str = "proappli@blink.sv"
    donation_npub: str = "npub1jj9cn042kzz3gczm4k6j9awzl448xzprj6jnmyq9wawxzuyqz5rsh4rp34"
    donation_btc: str = "bc1ptsplky6qxd557h3r2w3khj5waje7f0wleff3exa29rgwks94u2us8hpxe8"  # on-chain (Blink) ; vide = section masquée
    # Carte bancaire (Stripe, compte Espace Informatique de Vincennes) : liens publics.
    donation_card_url: str = "https://buy.stripe.com/bJecN5dOv6xK442a7f9sk04"   # don ponctuel, montant libre
    donation_monthly_links: List[List[str]] = field(default_factory=lambda: [
        ["3", "https://buy.stripe.com/aFacN539Re0c8ki3IR9sk05"],
        ["5", "https://buy.stripe.com/9B68wPbGn09mfMKgvD9sk06"],
        ["10", "https://buy.stripe.com/5kQbJ1cKr5tGfMKgvD9sk07"],
    ])
    support_next: int = 0  # date (secondes) à partir de laquelle l'accueil propose de soutenir le projet ; 0 = pas encore fixée
    donation_portal_url: str = "https://billing.stripe.com/p/login/cNi6oHbGn9JW7ge93b9sk00"  # gérer / arrêter
    language: str = "auto"  # auto|fr|en (extensible)
    onboarding_done: bool = False  # assistant de démarrage affiché ?
    gestures_enabled: bool = False  # gestes de la bague VigiRing (optionnel, socket locale)
    update_check: str = "ask"  # ask|on|off : vérifier les nouvelles versions (pb://update), demandé une fois
    update_dismissed: str = ""  # version dont le bandeau « nouvelle version » a été fermé
    whitelist: List[str] = field(default_factory=list)
    blacklist: List[str] = field(default_factory=list)
    blocked_count: int = 0

    @classmethod
    def load(cls, path: Path) -> "Settings":
        if not path.exists():
            return cls()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return cls()
        known = {f.name for f in cls.__dataclass_fields__.values()}  # type: ignore[attr-defined]
        filtered = {k: v for k, v in data.items() if k in known}
        return cls(**filtered)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def default_config_path(base_dir: Path) -> Path:
    return base_dir / "profiles" / "default" / "settings.json"


def default_data_dir(base_dir: Path) -> Path:
    return base_dir / "data"


def list_cache_dir(base_dir: Path) -> Path:
    return base_dir / "data" / "lists"


SEARCH_ENGINES = {
    "ProAppli Search": "https://proappli.com/websearch.php?q={query}&type=web&lang=fr&format=html",
    "DuckDuckGo": "https://duckduckgo.com/?q={query}",
    "Startpage": "https://www.startpage.com/sp/search?query={query}",
    "Brave Search": "https://search.brave.com/search?q={query}",
    "Qwant": "https://www.qwant.com/?q={query}",
}


DNS_PRESETS = {
    "AdGuard (default)": DEFAULT_ADGUARD_DOH,
    "AdGuard (family)": DEFAULT_ADGUARD_FAMILY_DOH,
    "AdGuard (unfiltered)": DEFAULT_ADGUARD_UNFILTERED_DOH,
    "UncensoredDNS (anycast, unfiltered)": "https://anycast.uncensoreddns.org/dns-query",
    "UncensoredDNS (unicast, unfiltered)": "https://unicast.uncensoreddns.org/dns-query",
    "Custom": "",
}
