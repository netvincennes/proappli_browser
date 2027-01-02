"""Sources et bibliothèques citées à la fin de pb://about (licences : voir THIRD_PARTY_LICENSES.md)."""
from __future__ import annotations

import html

# (titre fr, titre en, [(nom, adresse, rôle fr, rôle en, licence ou '')])
SECTIONS = [
    ("Données et services en ligne", "Online data and services", [
        ("Open-Meteo", "https://open-meteo.com/", "météo, qualité de l’air et recherche de villes", "weather, air quality and city search", "CC BY 4.0"),
        ("Openverse", "https://openverse.org/", "recherche d’images libres (la licence est indiquée sur chaque image)", "free image search (each image shows its own licence)", ""),
        ("Project Gutenberg", "https://www.gutenberg.org/", "livres libres", "free books", ""),
        ("Internet Archive", "https://archive.org/", "livres libres", "free books", ""),
        ("Wikisource", "https://wikisource.org/", "livres libres", "free books", ""),
        ("iptv-org", "https://github.com/iptv-org/iptv", "listes publiques de chaînes de télévision", "public TV channel lists", ""),
        ("Free-TV", "https://github.com/Free-TV/IPTV", "liste de chaînes gratuites", "free channel list", ""),
        ("XMLTV Fr", "https://xmltvfr.fr/", "programme de télévision", "TV programme", ""),
        ("Phishing Army", "https://phishing.army/", "liste de sites d’hameçonnage", "phishing site list", ""),
        ("OpenRouter", "https://openrouter.ai/", "IA à distance, seulement avec votre compte", "remote AI, only with your own account", ""),
    ]),
    ("Bibliothèques et logiciels", "Libraries and software", [
        ("Python", "https://www.python.org/", "langage", "language", "PSF"),
        ("GTK 3 / PyGObject", "https://www.gtk.org/", "interface (Linux)", "interface (Linux)", "LGPL-2.1+"),
        ("WebKitGTK", "https://webkitgtk.org/", "moteur web (Linux)", "web engine (Linux)", "LGPL-2.1 / BSD"),
        ("Qt WebEngine / PySide6", "https://www.qt.io/", "interface et moteur web (Windows)", "interface and web engine (Windows)", "LGPL-3.0"),
        ("cryptography", "https://cryptography.io/", "chiffrement", "encryption", "Apache-2.0 / BSD"),
        ("Pillow", "https://python-pillow.org/", "images", "images", "HPND"),
        ("qrcode", "https://github.com/lincolnloop/python-qrcode", "QR codes", "QR codes", "BSD"),
        ("websockets", "https://github.com/python-websockets/websockets", "connexion aux relais Nostr", "Nostr relay connections", "BSD"),
        ("pdf.js", "https://github.com/mozilla/pdf.js", "lecteur PDF", "PDF reader", "Apache-2.0"),
        ("hls.js", "https://github.com/video-dev/hls.js", "TV en direct", "live TV", "Apache-2.0"),
        ("FFmpeg", "https://ffmpeg.org/", "audio et vidéo", "audio and video", "LGPL-3.0+"),
        ("Piper", "https://github.com/rhasspy/piper", "voix de lecture", "reading voices", "MIT"),
        ("sherpa-onnx", "https://github.com/k2-fsa/sherpa-onnx", "transcription des sons et vidéos", "audio and video transcription", "Apache 2.0"),
        ("NVIDIA NeMo FastConformer", "https://catalog.ngc.nvidia.com/orgs/nvidia/teams/nemo/models/stt_multilingual_fastconformer_hybrid_large_pc_blend_eu", "modèle de transcription", "transcription model", "NVIDIA NGC Terms of Use"),
        ("eSpeak NG", "https://github.com/espeak-ng/espeak-ng", "voix de secours", "fallback voice", "GPL-3.0+"),
        ("llama.cpp", "https://github.com/ggml-org/llama.cpp", "moteur de l’IA intégrée", "engine of the built-in AI", "MIT"),
        ("Gemma, EmbeddingGemma", "https://ai.google.dev/gemma/terms", "IA intégrée et recherche par le sens", "built-in AI and search by meaning", "Gemma Terms"),
        ("LFM3 (Liquid AI)", "https://www.liquid.ai/lfm-license", "IA intégrée légère", "light built-in AI", "LFM Open License"),
        ("Ollama", "https://ollama.com/", "autre IA locale, facultative", "other local AI, optional", "MIT"),
        ("Office Portraits (ProAppli)", "https://github.com/netvincennes/proappli-avatars", "visages des profils Nostr, conçus par David J. Chemla avec l’aide d’une IA", "faces of Nostr profiles, designed by David J. Chemla with the help of an AI", "CC0 1.0"),
        ("DiceBear", "https://www.dicebear.com/", "méthode de calcul des visages", "method used to compute the faces", "MIT"),
        ("mumuy/pacman", "https://github.com/mumuy/pacman", "labyrinthes du jeu Glouton", "mazes of the Glouton game", "MIT"),
        ("PyInstaller", "https://github.com/pyinstaller/pyinstaller", "installeur Windows", "Windows installer", "GPL-2.0+ avec exception"),
    ]),
]


def html_box(lang: str = "fr") -> str:
    en, e = lang == "en", html.escape
    out = ["<div class='box' id='credits'><h2>" + ("Credits" if en else "Crédits") + "</h2><p class='note'>"
           + ("The sources and free software this browser relies on. Thank you to their authors." if en else
              "Les sources et logiciels libres sur lesquels ce navigateur s’appuie. Merci à leurs auteurs.") + "</p>"]
    for fr_t, en_t, items in SECTIONS:
        out.append("<h3>" + e(en_t if en else fr_t) + "</h3><ul>")
        for name, url, fr_r, en_r, lic in items:
            if en:
                lic = lic.replace("avec exception", "with exception")
            out.append("<li><a href='" + e(url, quote=True) + "'>" + e(name) + "</a> : " + e(en_r if en else fr_r)
                       + (" <span class='note'>(" + e(lic) + ")</span>" if lic else "") + "</li>")
        out.append("</ul>")
    out.append("</div>")
    return "".join(out)
