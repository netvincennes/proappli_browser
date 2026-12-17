"""Icônes des sites (favicons) pour la barre latérale : cache sur disque et pastille de secours.

Les icônes viennent du moteur web (WebKit ou Chromium) quand la page est visitée : aucune requête
supplémentaire. Un site jamais visité, ou sans icône, est représenté par sa première lettre dans
un rond de couleur (couleur stable, calculée à partir du nom du site).
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from urllib.parse import urlsplit

# Couleurs lisibles avec une lettre blanche (contraste suffisant).
PALETTE = ('#2563eb', '#7c3aed', '#db2777', '#dc2626', '#ea580c', '#b45309', '#15803d',
           '#0d9488', '#0891b2', '#4f46e5', '#9333ea', '#be123c', '#475569', '#166534')


def host_of(url: str) -> str:
    try:
        h = (urlsplit(url or '').hostname or '').lower()
    except ValueError:
        return ''
    return h[4:] if h.startswith('www.') else h


def letter_for(url_or_host: str, title: str = '') -> str:
    s = host_of(url_or_host) if '://' in (url_or_host or '') else (url_or_host or '')
    if (url_or_host or '').startswith('pb:'):
        return 'P'
    for c in (s or title or '?'):
        if c.isalnum():
            return c.upper()
    return '?'


def color_for(url_or_host: str) -> str:
    key = host_of(url_or_host) if '://' in (url_or_host or '') else (url_or_host or '')
    return PALETTE[int(hashlib.sha1(key.encode('utf-8')).hexdigest()[:6], 16) % len(PALETTE)]


def cache_dir(base_dir: Path) -> Path:
    return Path(base_dir) / 'favicons'


def cache_path(base_dir: Path, url: str) -> Path | None:
    h = host_of(url)
    if not h or not re.fullmatch(r'[a-z0-9.\-]{1,253}', h):
        return None
    return cache_dir(base_dir) / f'{h}.png'
