"""Cookies : gardés sur l'ordinateur pour rester connecté, mais illisibles par Facebook, Google… depuis les autres sites.

Linux (WebKitGTK) : la protection du moteur (ITP) refuse tous les cookies tiers. Windows et Mac (Qt) : règle ci-dessous."""
from __future__ import annotations

# Un même groupe garde ses cookies d'un de ses sites à l'autre (connexion Google sur YouTube, Facebook sur Messenger…).
GROUPS = {
    'Google': ('google', 'youtube.com', 'youtube-nocookie.com', 'gmail.com', 'googleusercontent.com', 'googleapis.com', 'gstatic.com', 'googlevideo.com', 'ytimg.com', 'ggpht.com', 'doubleclick.net',
               'google-analytics.com', 'googletagmanager.com', 'googlesyndication.com', 'googleadservices.com', 'recaptcha.net'),
    'Meta': ('facebook.com', 'facebook.net', 'fbcdn.net', 'fbsbx.com', 'fb.com', 'messenger.com', 'instagram.com', 'cdninstagram.com', 'threads.net', 'threads.com', 'whatsapp.com', 'meta.com'),
    'TikTok': ('tiktok.com', 'tiktokcdn.com', 'tiktokv.com', 'ttwstatic.com', 'byteoversea.com'),
    'X': ('x.com', 'twitter.com', 'twimg.com', 't.co'),
    'Microsoft': ('microsoft.com', 'live.com', 'bing.com', 'linkedin.com', 'licdn.com', 'clarity.ms', 'microsoftonline.com', 'office.com', 'msn.com'),
    'Amazon': ('amazon-adsystem.com',),
    'Pinterest': ('pinterest.com', 'pinimg.com'),
    'Snapchat': ('snapchat.com', 'sc-static.net'),
}


def group(host: str) -> str:
    h = str(host or '').lower().strip('.')
    parts = h.split('.')
    # google.com, google.fr, google.co.uk… : « google » suivi seulement d'un domaine national ou .com
    if 'google' in parts:
        i = len(parts) - 1 - parts[::-1].index('google')
        end = parts[i + 1:]
        if end and (end == ['com'] or (len(end[-1]) == 2 and (len(end) == 1 or end[0] in ('co', 'com') and len(end) == 2))):
            return 'Google'
    return next((n for n, ds in GROUPS.items() if any('.' in d and (h == d or h.endswith('.' + d)) for d in ds)), '')


def allowed(first: str, origin: str, third_party: bool, level: str) -> bool:
    """origin peut-il lire ou poser un cookie quand la page visitée est first ?"""
    if not third_party or level == 'off':
        return True
    g = group(origin)
    if g and g == group(first):
        return True
    return not g and level != 'strict'
