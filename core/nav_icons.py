"""Icônes SVG du menu commun des pages locales pb:// (aucune ressource externe).

Trait en currentColor : elles suivent la couleur du thème actif.
Pour ajouter une page : une entrée ici + un link() dans _local_nav + nav.<clé> dans i18n.
"""

_PATHS = {
    "home": "<path d='M3 11.5 12 4l9 7.5'/><path d='M5.5 9.8V20h13V9.8'/><path d='M10 20v-6h4v6'/>",
    "office": "<rect x='3' y='7.5' width='18' height='12.5' rx='2'/><path d='M9 7.5V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2.5'/><path d='M3 13h18'/>",
    "news": "<path d='M4 5h13v13a2 2 0 0 0 2 2H6a2 2 0 0 1-2-2z'/><path d='M17 9h4v9a2 2 0 0 1-4 0'/><path d='M7 8.5h7M7 12h7M7 15.5h4'/>",
    "weather": "<path d='M8 3v1.5M3.2 5.2l1.1 1.1M1.5 10H3M12.8 5.2l-1.1 1.1'/><path d='M4.9 12A3.7 3.7 0 1 1 11.6 9'/><path d='M9 20h8.5a3.5 3.5 0 0 0 .4-7A5.2 5.2 0 0 0 8 14.1 3 3 0 0 0 9 20z'/>",
    "books": "<path d='M12 6.5C10 4.8 7 4.3 3 4.5v14c4-.2 7 .3 9 2 2-1.7 5-2.2 9-2v-14c-4-.2-7 .3-9 2z'/><path d='M12 6.5v14'/>",
    "images": "<rect x='3' y='4' width='18' height='16' rx='2'/><circle cx='8.5' cy='9.5' r='1.8'/><path d='M21 16l-5-5L5 20'/>",
    "music": "<circle cx='6.5' cy='17.5' r='2.5'/><circle cx='17.5' cy='15.5' r='2.5'/><path d='M9 17.5V6l11-2v11.5'/>",
    "play": "<path d='M7.5 7h9A5 5 0 0 1 21.4 11l.6 4.4a2.5 2.5 0 0 1-4.4 1.9L15.8 15H8.2l-1.8 2.3A2.5 2.5 0 0 1 2 15.4L2.6 11A5 5 0 0 1 7.5 7z'/><path d='M8 9.5v3M6.5 11h3M15 12h.01M17.5 10h.01'/>",
    "mail": "<rect x='3' y='5' width='18' height='14' rx='2'/><path d='m3.5 7 8.5 6.5L20.5 7'/>",
    "dm": "<path d='M4 4.5h16a1 1 0 0 1 1 1V16a1 1 0 0 1-1 1h-8.5L7 21v-4H4a1 1 0 0 1-1-1V5.5a1 1 0 0 1 1-1z'/><path d='M8 10.8h.01M12 10.8h.01M16 10.8h.01'/>",
    "forums": "<circle cx='9' cy='8' r='3.5'/><path d='M2.5 20a6.5 6.5 0 0 1 13 0'/><path d='M15.5 4.8a3.5 3.5 0 0 1 0 6.4M18 14.4a6.5 6.5 0 0 1 3.5 5.6'/>",
    "videos": "<rect x='2.5' y='5' width='19' height='14' rx='3'/><path d='m10 9 5 3-5 3z'/>",
    "ads": "<path d='M20.6 13.4 13.4 20.6a2 2 0 0 1-2.8 0l-7.2-7.2a2 2 0 0 1-.6-1.4V4.6a1.6 1.6 0 0 1 1.6-1.6h7.4a2 2 0 0 1 1.4.6l7.2 7.2a2 2 0 0 1 .2 2.6z'/><circle cx='8' cy='8' r='1.4'/>",
    "contacts": "<path d='M6 4.5h10.5a2 2 0 0 1 2 2v13H8a2 2 0 0 1-2-2z'/><path d='M6 17.5h12.5'/><circle cx='11' cy='10.5' r='2.2'/><path d='M7.8 15.6a3.2 3.2 0 0 1 6.4 0'/><path d='M3 7.5h2M3 12h2M3 16.5h2'/>",
    "files": "<path d='M3 6.5a1.5 1.5 0 0 1 1.5-1.5h5l2 2.5h8A1.5 1.5 0 0 1 21 9v9a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 18z'/>",
    "feed": "<path d='M5 6.5h15M5 12h15M5 17.5h10'/><circle cx='2.6' cy='6.5' r='1.1'/><circle cx='2.6' cy='12' r='1.1'/><circle cx='2.6' cy='17.5' r='1.1'/>",
    "zaps": "<path d='M13 2 4 14h7l-1 8 10-12h-7z'/>",
    "about": "<circle cx='12' cy='12' r='9'/><path d='M12 11v5.5M12 7.6h.01'/>",
}


def nav_icon(key: str) -> str:
    return ("<svg viewBox='0 0 24 24' width='22' height='22' fill='none' stroke='currentColor' "
            "stroke-width='1.8' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'>"
            + _PATHS[key] + "</svg>")
