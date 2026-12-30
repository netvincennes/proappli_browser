from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Dict, List


def radios_path(base_dir: Path) -> Path:
    return base_dir / "profiles" / "default" / "radios.json"


def preset_radios() -> List[Dict[str, str]]:
    # Curated ready-made list (user can add from dropdown). Streams are public endpoints;
    # availability can change over time.
    return [
        # FR
        {"country": "FR", "name": "FIP", "url": "https://icecast.radiofrance.fr/fip-midfi.mp3"},
        {"country": "FR", "name": "France Inter", "url": "https://icecast.radiofrance.fr/franceinter-midfi.mp3"},
        {"country": "FR", "name": "France Info", "url": "https://icecast.radiofrance.fr/franceinfo-midfi.mp3"},
        {"country": "FR", "name": "France Culture", "url": "https://icecast.radiofrance.fr/franceculture-midfi.mp3"},
        {"country": "FR", "name": "France Musique", "url": "https://icecast.radiofrance.fr/francemusique-midfi.mp3"},
        {"country": "FR", "name": "Mouv'", "url": "https://icecast.radiofrance.fr/mouv-midfi.mp3"},
        {"country": "FR", "name": "FIP Rock", "url": "https://icecast.radiofrance.fr/fiprock-midfi.mp3"},
        {"country": "FR", "name": "FIP Jazz", "url": "https://icecast.radiofrance.fr/fipjazz-midfi.mp3"},
        {"country": "FR", "name": "FIP Groove", "url": "https://icecast.radiofrance.fr/fipgroove-midfi.mp3"},
        {"country": "FR", "name": "FIP Monde", "url": "https://icecast.radiofrance.fr/fipworld-midfi.mp3"},
        {"country": "FR", "name": "FIP Nouveautés", "url": "https://icecast.radiofrance.fr/fipnouveautes-midfi.mp3"},
        {"country": "FR", "name": "FIP Electro", "url": "https://icecast.radiofrance.fr/fipelectro-midfi.mp3"},
        {"country": "FR", "name": "FIP Reggae", "url": "https://icecast.radiofrance.fr/fipreggae-midfi.mp3"},
        {"country": "FR", "name": "FIP Pop", "url": "https://icecast.radiofrance.fr/fippop-midfi.mp3"},
        {"country": "FR", "name": "FIP Metal", "url": "https://icecast.radiofrance.fr/fipmetal-midfi.mp3"},
        {"country": "FR", "name": "FIP Hip-Hop", "url": "https://icecast.radiofrance.fr/fiphiphop-midfi.mp3"},
        {"country": "FR", "name": "FIP Sacré Français", "url": "https://icecast.radiofrance.fr/fipsacrefrancais-midfi.mp3"},
        {"country": "FR", "name": "Radio Classique", "url": "https://radioclassique.ice.infomaniak.ch/radioclassique-high.mp3"},
        {"country": "FR", "name": "TSF Jazz", "url": "https://tsfjazz.ice.infomaniak.ch/tsfjazz-high.mp3"},
        {"country": "FR", "name": "Jazz Radio", "url": "https://jazzradio.ice.infomaniak.ch/jazzradio-high.mp3"},
        {"country": "FR", "name": "Nostalgie", "url": "https://scdn.nrjaudio.fm/audio1/fr/30601/mp3_128.mp3"},
        {"country": "FR", "name": "NRJ", "url": "https://scdn.nrjaudio.fm/audio1/fr/30001/mp3_128.mp3"},
        {"country": "FR", "name": "Chérie FM", "url": "https://scdn.nrjaudio.fm/audio1/fr/30201/mp3_128.mp3"},
        {"country": "FR", "name": "Rire & Chansons", "url": "https://scdn.nrjaudio.fm/audio1/fr/30401/mp3_128.mp3"},
        {"country": "FR", "name": "Fun Radio", "url": "https://streaming.radio.funradio.fr/fun-1-44-128"},
        {"country": "FR", "name": "RTL", "url": "https://streaming.radio.rtl.fr/rtl-1-44-128"},
        {"country": "FR", "name": "RTL2", "url": "https://streaming.radio.rtl2.fr/rtl2-1-44-128"},
        {"country": "FR", "name": "Europe 1", "url": "https://stream.europe1.fr/europe1.mp3"},
        {"country": "FR", "name": "Europe 2", "url": "https://europe2.lmn.fm/europe2.mp3"},
        {"country": "FR", "name": "RFM", "url": "https://stream.rfm.fr/rfm.mp3"},
        {"country": "FR", "name": "Skyrock", "url": "https://icecast.skyrock.net/s/natio_mp3_128k"},
        {"country": "FR", "name": "OUI FM", "url": "https://ouifm.ice.infomaniak.ch/ouifm-high.mp3"},
        {"country": "FR", "name": "OUI FM Rock", "url": "https://ouifmrock.ice.infomaniak.ch/ouifmrock-128.mp3"},
        {"country": "FR", "name": "Contact FM", "url": "https://radio-contact.ice.infomaniak.ch/radio-contact-high.mp3"},
        {"country": "FR", "name": "Virgin Radio FR", "url": "https://streaming.radio.virginradio.fr/virgin-1-44-128"},
        {"country": "FR", "name": "Sud Radio", "url": "https://start-sud.ice.infomaniak.ch/start-sud-high.mp3"},
        {"country": "FR", "name": "Radio Courtoisie", "url": "https://ice.creacast.com/radio-courtoisie"},
        {"country": "FR", "name": "Radio FG", "url": "https://radiofg.impek.com/fg"},
        {"country": "FR", "name": "Latina", "url": "https://start-latina.ice.infomaniak.ch/start-latina-high.mp3"},

        # UK
        {"country": "UK", "name": "BBC Radio 1", "url": "http://stream.live.vc.bbcmedia.co.uk/bbc_radio_one"},
        {"country": "UK", "name": "BBC Radio 2", "url": "http://stream.live.vc.bbcmedia.co.uk/bbc_radio_two"},
        {"country": "UK", "name": "BBC Radio 3", "url": "http://stream.live.vc.bbcmedia.co.uk/bbc_radio_three"},
        {"country": "UK", "name": "BBC Radio 4", "url": "http://stream.live.vc.bbcmedia.co.uk/bbc_radio_fourfm"},
        {"country": "UK", "name": "BBC Radio 4 Extra", "url": "http://stream.live.vc.bbcmedia.co.uk/bbc_radio_four_extra"},
        {"country": "UK", "name": "BBC Radio 5 Live", "url": "http://stream.live.vc.bbcmedia.co.uk/bbc_radio_five_live"},
        {"country": "UK", "name": "BBC 6 Music", "url": "http://stream.live.vc.bbcmedia.co.uk/bbc_6music"},
        {"country": "UK", "name": "BBC World Service", "url": "http://stream.live.vc.bbcmedia.co.uk/bbc_world_service"},
        {"country": "UK", "name": "BBC Radio Scotland", "url": "http://stream.live.vc.bbcmedia.co.uk/bbc_radio_scotland_fm"},
        {"country": "UK", "name": "BBC Radio Ulster", "url": "http://stream.live.vc.bbcmedia.co.uk/bbc_radio_ulster"},
        {"country": "UK", "name": "Classic FM UK", "url": "https://media-ice.musicradio.com/ClassicFMMP3"},
        {"country": "UK", "name": "LBC UK", "url": "https://media-ice.musicradio.com/LBCUKMP3"},
        {"country": "UK", "name": "Capital FM UK", "url": "https://media-ice.musicradio.com/CapitalMP3"},
        {"country": "UK", "name": "Heart UK", "url": "https://media-ice.musicradio.com/HeartUKMP3"},
        {"country": "UK", "name": "Smooth Radio UK", "url": "https://media-ice.musicradio.com/SmoothUKMP3"},
        {"country": "UK", "name": "TalkSport", "url": "https://radio.talksport.com/stream"},
        {"country": "UK", "name": "Jazz FM UK", "url": "https://stream-al.planetradio.co.uk/jazz.mp3"},

        # US
        {"country": "US", "name": "KEXP 90.3 Seattle", "url": "https://kexp-mp3-128.streamguys1.com/kexp128.mp3"},
        {"country": "US", "name": "KCRW Los Angeles", "url": "https://kcrw.streamguys1.com/kcrw_192k_mp3_on_air"},
        {"country": "US", "name": "WNYC FM New York", "url": "https://fm939.wnyc.org/wnycfm"},
        {"country": "US", "name": "WQXR Classical NY", "url": "https://stream.wqxr.org/wqxr"},
        {"country": "US", "name": "Jazz24", "url": "https://live.amperwave.net/direct/ppm-jazz24mp3-ibc1"},
        {"country": "US", "name": "KNKX Jazz", "url": "https://live.amperwave.net/direct/ppm-knkxmp3-ibc1"},
        {"country": "US", "name": "WBGO Jazz", "url": "https://wbgo.streamguys1.com/wbgo128"},
        {"country": "US", "name": "WFMU", "url": "https://stream0.wfmu.org/freeform-128k"},
        {"country": "US", "name": "KUTX Austin", "url": "https://kut.streamguys1.com/kutx-free.aac"},
        {"country": "US", "name": "NPR Program Stream", "url": "https://npr-ice.streamguys1.com/live.mp3"},
        {"country": "US", "name": "Radio Paradise Main", "url": "https://stream.radioparadise.com/mp3-192"},
        {"country": "US", "name": "Radio Paradise Mellow", "url": "https://stream.radioparadise.com/mellow-192"},
        {"country": "US", "name": "Radio Paradise Rock", "url": "https://stream.radioparadise.com/rock-192"},
        {"country": "US", "name": "Radio Paradise World", "url": "https://stream.radioparadise.com/world-etc-192"},
        {"country": "US", "name": "SomaFM Groove Salad", "url": "https://ice1.somafm.com/groovesalad-128-mp3"},
        {"country": "US", "name": "SomaFM Drone Zone", "url": "https://ice1.somafm.com/dronezone-128-mp3"},
        {"country": "US", "name": "SomaFM Indie Pop Rocks", "url": "https://ice1.somafm.com/indiepop-128-mp3"},
        {"country": "US", "name": "SomaFM DEF CON Radio", "url": "https://ice1.somafm.com/defcon-128-mp3"},
        {"country": "US", "name": "SomaFM Secret Agent", "url": "https://ice1.somafm.com/secretagent-128-mp3"},
        {"country": "US", "name": "SomaFM Lush", "url": "https://ice1.somafm.com/lush-128-mp3"},
        {"country": "US", "name": "SomaFM Space Station", "url": "https://ice1.somafm.com/spacestation-128-mp3"},
        {"country": "US", "name": "SomaFM Beat Blender", "url": "https://ice1.somafm.com/beatblender-128-mp3"},
        {"country": "US", "name": "181.FM The Buzz", "url": "https://listen.181fm.com/181-buzz_128k.mp3"},
        {"country": "US", "name": "181.FM Awesome 80s", "url": "https://listen.181fm.com/181-awesome80s_128k.mp3"},

        # IT
        {"country": "IT", "name": "RAI Radio 1", "url": "https://icestreaming.rai.it/1.mp3"},
        {"country": "IT", "name": "RAI Radio 2", "url": "https://icestreaming.rai.it/2.mp3"},
        {"country": "IT", "name": "RAI Radio 3", "url": "https://icestreaming.rai.it/3.mp3"},
        {"country": "IT", "name": "RAI Radio 3 Classica", "url": "https://icestreaming.rai.it/5.mp3"},
        {"country": "IT", "name": "RAI Radio Kids", "url": "https://icestreaming.rai.it/11.mp3"},
        {"country": "IT", "name": "RAI Isoradio", "url": "https://icestreaming.rai.it/6.mp3"},
        {"country": "IT", "name": "RAI Gr Parlamento", "url": "https://icestreaming.rai.it/7.mp3"},
        {"country": "IT", "name": "Radio 105", "url": "https://icecast.unitedradio.it/Radio105.mp3"},
        {"country": "IT", "name": "Virgin Radio Italia", "url": "https://icecast.unitedradio.it/Virgin.mp3"},
        {"country": "IT", "name": "R101", "url": "https://icecast.unitedradio.it/R101FM.mp3"},
        {"country": "IT", "name": "Radio Monte Carlo", "url": "https://icecast.unitedradio.it/RMC.mp3"},
        {"country": "IT", "name": "RTL 102.5", "url": "https://streamingv2.shoutcast.com/rtl-1025"},
        {"country": "IT", "name": "Radio Italia", "url": "https://radioitaliasmi.akamaized.net/hls/live/2093120/RISMI/stream01/streamPlaylist.m3u8"},
        {"country": "IT", "name": "Radio Deejay", "url": "https://radiodeejay-lh.akamaihd.net/i/RadioDeejay_Live_1@189857/master.m3u8"},

        # ES
        {"country": "ES", "name": "RNE Radio Nacional", "url": "https://rne.rtveradio.cires21.com/rne.mp3"},
        {"country": "ES", "name": "RNE Radio Clásica", "url": "https://rne.rtveradio.cires21.com/radioclasica.mp3"},
        {"country": "ES", "name": "RNE Radio 3", "url": "https://rne.rtveradio.cires21.com/radio3.mp3"},
        {"country": "ES", "name": "RNE Radio 5", "url": "https://rne.rtveradio.cires21.com/radio5.mp3"},
        {"country": "ES", "name": "RNE Radio Exterior", "url": "https://rne.rtveradio.cires21.com/radioexterior.mp3"},
        {"country": "ES", "name": "LOS40", "url": "https://playerservices.streamtheworld.com/api/livestream-redirect/LOS40.mp3"},
        {"country": "ES", "name": "LOS40 Classic", "url": "https://playerservices.streamtheworld.com/api/livestream-redirect/LOS40_CLASSIC.mp3"},
        {"country": "ES", "name": "Cadena SER", "url": "https://playerservices.streamtheworld.com/api/livestream-redirect/CADENASER.mp3"},
        {"country": "ES", "name": "Cadena Dial", "url": "https://playerservices.streamtheworld.com/api/livestream-redirect/CADENADIAL.mp3"},
        {"country": "ES", "name": "COPE", "url": "https://flucast09-o-cloud.flumotion.com/cope/net1.mp3"},
        {"country": "ES", "name": "Onda Cero", "url": "https://atres-live.ondacero.es/live/ondacero/master.m3u8"},
        {"country": "ES", "name": "Europa FM", "url": "https://atres-live.europafm.com/live/europafm/master.m3u8"},

        # IL
        {"country": "IL", "name": "Kan 88", "url": "https://kan88.media.kan.org.il/hls/live/2024814/2024814/kan88_mp3/chunklist.m3u8"},
        {"country": "IL", "name": "Kan Gimel", "url": "https://kangimmel.media.kan.org.il/hls/live/2024813/2024813/kangimmel_mp3/chunklist.m3u8"},
        {"country": "IL", "name": "Kan Bet", "url": "https://kanbet.media.kan.org.il/hls/live/2024811/2024811/kanbet_mp3/chunklist.m3u8"},
        {"country": "IL", "name": "Kan Kol HaMusica", "url": "https://kankolhamusica.media.kan.org.il/hls/live/2024817/2024817/kankolhamusica_mp3/chunklist.m3u8"},
        {"country": "IL", "name": "Kan Makan", "url": "https://kanmakan.media.kan.org.il/hls/live/2024815/2024815/kanmakan_mp3/chunklist.m3u8"},
        {"country": "IL", "name": "Galgalatz", "url": "https://glzwizzlv.bynetcdn.com/glglz_mp3"},
        {"country": "IL", "name": "Galei Zahal", "url": "https://glzwizzlv.bynetcdn.com/glz_mp3"},
        {"country": "IL", "name": "Eco 99 FM", "url": "https://eco01.livecdn.biz/ecolive/99fm/icecast.audio"},
        {"country": "IL", "name": "103 FM", "url": "https://103fm.live.streamgates.net/103fm_live/1multix/icecast.audio"},
        {"country": "IL", "name": "Radio Tel Aviv 102 FM", "url": "https://102.livecdn.biz/102fm_aac"},
    ]


def default_radios() -> List[Dict[str, str]]:
    return [
        {"name": "FIP", "url": "https://icecast.radiofrance.fr/fip-midfi.mp3", "country": "FR"},
        {"name": "France Inter", "url": "https://icecast.radiofrance.fr/franceinter-midfi.mp3", "country": "FR"},
        {"name": "Radio Paradise (Main)", "url": "https://stream.radioparadise.com/mp3-192", "country": "US"},
    ]


def _normalize(items) -> List[Dict[str, str]]:
    out = []
    seen = set()
    if isinstance(items, list):
        for row in items:
            if not isinstance(row, dict):
                continue
            name = str(row.get("name", "")).strip()
            url = str(row.get("url", "")).strip()
            if not url:
                continue
            if not url.startswith(("http://", "https://")):
                continue
            key = url.lower()
            if key in seen:
                continue
            seen.add(key)
            logo = str(row.get("logo", "")).strip()
            country = str(row.get("country", "")).strip().upper()
            # Migrate old labels like "FR - FIP" to name "FIP" + country "FR".
            if not country:
                m = re.match(r"^([A-Z]{2})\s*-\s*(.+)$", name or "")
                if m:
                    country = m.group(1)
                    name = m.group(2).strip()
            out.append({
                "name": name or url,
                "url": url,
                "country": country,
                "favorite": bool(row.get("favorite", False)),
                "logo": logo,
                "logo_checked": bool(row.get("logo_checked", False)),
            })
    return out


def _is_image_url(url: str) -> bool:
    u = (url or "").strip().lower()
    if not u.startswith(("http://", "https://")):
        return False
    if any(u.split("?")[0].endswith(ext) for ext in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".ico")):
        return True
    return ("favicon" in u) or ("logo" in u and "wikipedia.org/wiki/" not in u)


def _valid_image(url: str, timeout: float = 4.0) -> bool:
    if not _is_image_url(url):
        return False
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "image/*,*/*;q=0.8"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ctype = (resp.headers.get("Content-Type") or "").lower()
            chunk = resp.read(2048)
        return bool(chunk) and (ctype.startswith("image/") or _is_image_url(url))
    except Exception:
        return False


def _ddg_icon(host: str) -> str:
    host = (host or "").strip().lower()
    if host.startswith("www."):
        host = host[4:]
    if not host:
        return ""
    return "https://icons.duckduckgo.com/ip3/" + host + ".ico"


def fetch_radio_logo(name: str, stream_url: str = "", timeout: float = 8.0) -> str:
    """Find a working station logo (Radio Browser favicon, else site icon)."""
    name = (name or "").strip()
    if not name:
        return ""
    url = "https://de1.api.radio-browser.info/json/stations/search?" + urllib.parse.urlencode({
        "name": name,
        "limit": "20",
        "hidebroken": "true",
    })
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "PrivateBrowser/0.1", "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception:
        return ""
    if not isinstance(data, list):
        return ""

    exact = name.lower().strip()
    exacts, close, others = [], [], []
    for st in data:
        if not isinstance(st, dict):
            continue
        nm = str(st.get("name") or "").strip().lower()
        if nm == exact:
            exacts.append(st)
        elif nm.startswith(exact) or nm.endswith(exact) or (exact in nm and len(nm) <= len(exact) + 4):
            close.append(st)
        else:
            others.append(st)

    ordered = exacts + close
    # 1) Try a working favicon from an exact/close match only (avoid wrong stations).
    for st in ordered[:6]:
        fav = str(st.get("favicon") or "").strip()
        if fav and _valid_image(fav):
            return fav
    # 2) Fall back to the site icon of the best matching station.
    chosen = (ordered + [None])[0]
    host = ""
    if isinstance(chosen, dict):
        home = str(chosen.get("homepage") or "").strip()
        stream = str(chosen.get("url_resolved") or chosen.get("url") or "").strip()
        for cand in (home, stream):
            try:
                host = urllib.parse.urlsplit(cand).netloc
            except Exception:
                host = ""
            if host:
                break
    if not host and stream_url:
        try:
            host = urllib.parse.urlsplit(stream_url).netloc
        except Exception:
            host = ""
    icon = _ddg_icon(host)
    if icon and _valid_image(icon):
        return icon
    return ""


def toggle_radio_favorite(base_dir: Path, url: str) -> bool:
    target = (url or "").strip().lower()
    radios = load_radios(base_dir)
    state = False
    for r in radios:
        if str(r.get("url") or "").lower() == target:
            r["favorite"] = not bool(r.get("favorite"))
            state = bool(r["favorite"])
            break
    save_radios(base_dir, radios)
    return state


def set_radio_logo_checked(base_dir: Path, url: str) -> None:
    target = (url or "").strip().lower()
    radios = load_radios(base_dir)
    changed = False
    for r in radios:
        if str(r.get("url") or "").lower() == target:
            r["logo_checked"] = True
            changed = True
            break
    if changed:
        save_radios(base_dir, radios)


def set_radio_logo(base_dir: Path, url: str, logo: str) -> None:
    target = (url or "").strip().lower()
    logo = (logo or "").strip()
    if not logo:
        return
    radios = load_radios(base_dir)
    changed = False
    for r in radios:
        if str(r.get("url") or "").lower() == target:
            r["logo"] = logo
            changed = True
            break
    if changed:
        save_radios(base_dir, radios)


def load_radios(base_dir: Path) -> List[Dict[str, str]]:
    path = radios_path(base_dir)
    if not path.exists():
        radios = default_radios()
        save_radios(base_dir, radios)
        return radios
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        out = _normalize(data)
        return out or default_radios()
    except Exception:
        return default_radios()


def save_radios(base_dir: Path, radios: List[Dict[str, str]]) -> None:
    path = radios_path(base_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    clean = _normalize(radios)
    path.write_text(json.dumps(clean, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def add_radio(base_dir: Path, name: str, url: str, country: str = "") -> None:
    radios = load_radios(base_dir)
    name = (name or "").strip()
    url = (url or "").strip()
    country = (country or "").strip().upper()
    if not url.startswith(("http://", "https://")):
        return
    if any(r.get("url", "").lower() == url.lower() for r in radios):
        return
    radios.append({"name": name or url, "url": url, "country": country})
    save_radios(base_dir, radios)


def remove_radio(base_dir: Path, url: str) -> None:
    url = (url or "").strip().lower()
    radios = load_radios(base_dir)
    radios = [r for r in radios if r.get("url", "").lower() != url]
    save_radios(base_dir, radios)
