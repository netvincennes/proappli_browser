from __future__ import annotations

import hashlib
import json
import fnmatch
import sys
import threading
import re
import time
import datetime
from pathlib import Path
from urllib.parse import urlencode, urlparse
import os as _os

# Barres de défilement classiques plutôt que flottantes : avec les barres flottantes de GTK,
# toute page qui défile fait tourner le processeur (~18 % mesurés) même quand rien ne bouge.
# Mesure : tools/mesure_perf.py. Doit être réglé avant le chargement de GTK ; l'utilisateur
# peut forcer l'autre choix en lançant avec GTK_OVERLAY_SCROLLING=1.
_os.environ.setdefault("GTK_OVERLAY_SCROLLING", "0")

import gi

# Lecture des flux HLS (.m3u8, télévision en direct) : désactivée par défaut dans WebKitGTK récent.
_os.environ.setdefault('WEBKIT_GST_ENABLE_HLS_SUPPORT', '1')
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, WebKit2  # noqa: E402
try:
    gi.require_version('Rsvg', '2.0')
    from gi.repository import Rsvg  # noqa: E402
except Exception:  # pragma: no cover
    Rsvg = None
import cairo  # noqa: E402

import os  # noqa: E402
import secrets as _secrets  # noqa: E402
import shutil as _shutil  # noqa: E402

APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))


def _sync_shipped_data(src: Path, dst: Path) -> None:
    """Copie les données fournies (listes, thèmes, jeux, quiz) vers le dossier utilisateur.

    Les fichiers absents sont copiés. Les jeux, thèmes et quiz sont mis à jour quand la version
    installée est plus récente ; les listes de l'utilisateur ne sont jamais écrasées.
    """
    if not src.is_dir():
        return
    for f in src.rglob('*'):
        if not f.is_file() or '__pycache__' in f.parts:
            continue
        rel = f.relative_to(src)
        out = dst / rel
        try:
            refresh = rel.parts[0] in ('games', 'themes', 'quiz')
            if out.exists() and not (refresh and f.stat().st_mtime > out.stat().st_mtime):
                continue
            out.parent.mkdir(parents=True, exist_ok=True)
            _shutil.copy2(f, out)
        except OSError:
            pass


def _resolve_user_dir(app_dir: Path) -> Path:
    """Dossier où sont écrits profils, clés, réglages et caches.

    - Copie de développement (dépôt git, inscriptible, sans marqueur .installed) : le dossier du code.
    - Version installée (.deb, .rpm, Windows) : ~/.local/share/private-browser ou %APPDATA%\\PrivateBrowser,
      propre à chaque utilisateur, lisible par lui seul.
    """
    env = (os.environ.get('PRIVATE_BROWSER_HOME') or '').strip()
    if env:
        d = Path(env).expanduser()
    elif not (app_dir / '.installed').exists() and os.access(str(app_dir), os.W_OK):
        return app_dir
    elif os.name == 'nt':
        d = Path(os.environ.get('APPDATA') or (Path.home() / 'AppData' / 'Roaming')) / 'PrivateBrowser'
    elif sys.platform == 'darwin':
        from core.macos import user_dir
        d = user_dir()
        first = Path.home() / '.local' / 'share' / 'private-browser'      # dossier du premier essai Mac
        if first.is_dir() and not d.exists():
            try:
                d.parent.mkdir(parents=True, exist_ok=True)
                os.rename(first, d)
            except OSError:
                pass
    else:
        d = Path(os.environ.get('XDG_DATA_HOME') or (Path.home() / '.local' / 'share')) / 'private-browser'
    for sub in ('', 'profiles'):
        (d / sub).mkdir(parents=True, exist_ok=True)
        if os.name != 'nt':
            try:
                os.chmod(str(d / sub), 0o700)
            except OSError:
                pass
    _sync_shipped_data(app_dir / 'data', d / 'data')
    return d


BASE_DIR = _resolve_user_dir(APP_DIR)

# Jeton secret de la session : seules les pages internes (pb://) le connaissent.
# Un site web ne peut donc pas déclencher une action pb://action/... (envoi de mail, publication Nostr…).
PB_ACTION_TOKEN = _secrets.token_urlsafe(18)
PB_ACTION_PREFIX = 'pb://action/'
PB_SIGNED_PREFIX = PB_ACTION_PREFIX + PB_ACTION_TOKEN + '/'


def pb_strip_action_token(url: str) -> str:
    """Retire le jeton d'une adresse d'action (chemins internes déjà validés)."""
    u = url or ''
    if u.startswith(PB_SIGNED_PREFIX):
        return PB_ACTION_PREFIX + u[len(PB_SIGNED_PREFIX):]
    return u


def pb_sign_internal_html(content):
    if isinstance(content, str):
        content = content.replace(PB_ACTION_PREFIX, PB_SIGNED_PREFIX)
        try:  # langue + contour de focus visible (clavier, lecteurs d'écran)
            content = i18n.page(a11y.internal_html(content))
        except Exception:
            pass
        return content
    return content


# Pages autorisées à voir l'identité Nostr active sans demande : les jeux ProAppli seulement.
# proappli.com héberge aussi les sites de clients : le reste du domaine doit demander, comme tout site.
NIP07_TRUSTED_PATTERNS = ['https://proappli.com/_play/*', 'https://www.proappli.com/_play/*']
NIP07_SHARED_HOSTS = {'proappli.com', 'www.proappli.com'}
# Types d'événements Nostr toujours confirmés, même pour un site autorisé :
# profil, contacts, suppression, liste de relais, messages privés.
NIP07_ALWAYS_CONFIRM_KINDS = {0, 3, 4, 5, 14, 1059, 10002, 13194}

from core import linktext  # noqa: E402
from core.adblock import rules_json  # noqa: E402
from core.blocker import Blocker, domain_from_url, load_list_file, save_list_file  # noqa: E402
from core.bookmarks import add_bookmark, as_dicts, bookmarks_path, dissolve_folder, load_bookmarks, move_bookmark, remove_bookmark, update_bookmark  # noqa: E402
from core.config import Settings, SEARCH_ENGINES, DNS_PRESETS, default_config_path, default_data_dir, list_cache_dir  # noqa: E402
from core.lists import ensure_builtin_lists, load_enabled_lists, update_list_from_url  # noqa: E402
from core.storage import add_blocked_event, add_history, blocked_stats, clear_blocked_events, clear_history, init_db, list_history  # noqa: E402
from core.dns_resolver import DohResolver  # noqa: E402
from core.nostr import (  # noqa: E402
    ANON_ID,
    NIP07_STUB_JS,
    is_anonymous,
    create_identity,
    get_active_identity,
    load_identity_store,
    remove_identity,
    save_identity_store,
    set_active_identity,
    upsert_identity,
)
from core.avatars import DEFAULT_AVATAR_STYLE, generate_avatar, render_avatar_svg  # noqa: E402
from core.privacy import clean_url  # noqa: E402
from ui_linux.books_ui import BooksMixin  # noqa: E402
from ui_linux.ask_ui import AskMixin  # noqa: E402
from ui_linux.studio_ui import StudioMixin  # noqa: E402
from ui_linux.study_ui import StudyMixin  # noqa: E402
from ui_linux.share_ui import ShareMixin  # noqa: E402
from ui_linux.media_ui import MEDIA_CSS, MediaMixin  # noqa: E402
from ui_linux.images_ui import ImagesMixin  # noqa: E402
from ui_linux.news_ui import NewsSearchMixin  # noqa: E402
from ui_linux.podcasts_ui import POD_CSS, PodcastsMixin  # noqa: E402
from ui_linux.social_ui import SocialMixin  # noqa: E402
from ui_linux.links_ui import LinksMixin  # noqa: E402
from ui_linux.files_ui import FilesMixin  # noqa: E402
from ui_linux.tv_ui import HLS_JS, TvMixin  # noqa: E402
from ui_linux.downloads_ui import DownloadsMixin  # noqa: E402
from ui_linux.passwords_ui import PASSWORDS_JS, PasswordsMixin  # noqa: E402
from ui_linux.updates_ui import UpdatesMixin, _downloads_dir  # noqa: E402
from ui_linux.pdf_view import PdfViewMixin  # noqa: E402
from ui_linux.text_ui import TextViewMixin  # noqa: E402
from ui_linux import a11y  # noqa: E402
from ui_linux.gestures import GESTURES_JS, GestureClient  # noqa: E402

if not getattr(sys.modules.get('gi'), '_pb_stub', False):   # vrai GTK (pas la version Qt)
    a11y.patch_gtk_dialogs(Gtk)
from core import __version__ as APP_VERSION  # noqa: E402
from core.alt_frontends import redirect_url, youtube_alt_targets, is_youtube_url  # noqa: E402
from core import blossom  # noqa: E402
from core.rss import feeds_path, load_feeds, save_feeds, add_feed, remove_feed, fetch_feed  # noqa: E402
from core.themes import get_theme, list_themes, import_theme_file, export_theme, gtk_css, page_css  # noqa: E402
from core import i18n  # noqa: E402
from core.i18n import L, t as i18n_t, pick as i18n_pick, normalize_lang, detect_lang  # noqa: E402
from core.radios import radios_path, load_radios, preset_radios, add_radio, remove_radio, fetch_radio_logo, set_radio_logo, set_radio_logo_checked  # noqa: E402
from core.nav_icons import nav_icon  # noqa: E402
from core.weather import (  # noqa: E402
    age_minutes,
    aqi_label,
    build_snapshot,
    daily_rows,
    geocode,
    hourly_window,
    load_prefs as load_weather_prefs,
    prefs_path as weather_prefs_path,
    pretty_place,
    save_prefs as save_weather_prefs,
    snapshot_is_fresh,
    weather_label,
)
from urllib.parse import parse_qs, quote, unquote, urlsplit
import html

# Barre de navigation commune aux pages locales (mêmes liens que les autres pages pb://).
# Use self._local_nav(lang) in render methods (bilingual FR/EN, extensible).
LOCAL_NAV = ""

MAIL_PAGE_CSS = """
.mail-head{display:flex;justify-content:space-between;align-items:end;gap:10px;margin:6px 0 12px}
.mail-head h1{margin:0}
.mail-bar{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:6px 0 12px}
.mail-bar a.btn{display:inline-block;margin:0;padding:9px 14px;border-radius:var(--btn-radius);border:1px solid var(--border);
  background:var(--surface2);color:var(--accent);text-decoration:none;font-weight:600;box-shadow:var(--shadow)}
.mail-bar a.btn:hover{border-color:var(--accent);text-decoration:none}
.mail-bar a.btn.primary{background:var(--accent);color:var(--accent-text);border-color:var(--accent)}
.mail-tabs{display:flex;gap:8px;flex-wrap:wrap;margin:0 0 12px}
.mail-tabs a{display:inline-block;padding:7px 12px;border-radius:999px;border:1px solid var(--border);background:var(--surface2);color:var(--accent);text-decoration:none;font-size:13px}
.mail-tabs a.active{background:var(--accent);color:var(--accent-text);border-color:var(--accent)}
.mail-status{padding:10px 14px;border-radius:12px;border:1px solid var(--border);background:var(--surface2);margin:0 0 12px;white-space:pre-line}
.mail-status.ok{border-color:var(--accent)}
.mail-status.err{border-color:var(--danger)}
.mail-list{display:flex;flex-direction:column;gap:8px}
.mail-row{display:grid;grid-template-columns:118px 1fr;gap:12px;padding:12px 14px;border:1px solid var(--border);border-radius:14px;
  background:var(--surface2);text-decoration:none;color:var(--text);transition:border-color .12s ease,transform .12s ease}
.mail-row:hover{border-color:var(--accent);transform:translateY(-1px);text-decoration:none}
.mail-row.unread{border-left:4px solid var(--accent)}
.mail-date{color:var(--muted);font-size:12px;padding-top:3px;white-space:nowrap}
.mail-from{font-size:14px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.mail-row.unread .mail-from,.mail-row.unread .mail-subject{font-weight:800}
.mail-subject{font-size:16px;font-weight:600;margin:2px 0}
.mail-snippet{color:var(--muted);font-size:13px;white-space:pre-line;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.mail-meta{display:grid;grid-template-columns:max-content 1fr;gap:4px 12px;font-size:14px;margin:8px 0 14px}
.mail-meta dt{color:var(--muted)}
.mail-meta dd{margin:0;word-break:break-word}
.mail-body{white-space:pre-wrap;word-break:break-word;line-height:1.55;background:var(--surface2);border:1px solid var(--border);
  border-radius:12px;padding:14px;font-family:var(--font-ui)}
.mail-body-html{white-space:normal;background:#fff;color:#1f1f1f;overflow-x:auto}
.mail-body-html img{max-width:100%;height:auto}
.mail-compose label{display:block;color:var(--muted);font-size:13px;margin-top:6px}
.mail-compose textarea{width:100%;min-height:220px;resize:vertical;padding:10px;border-radius:var(--btn-radius);
  border:var(--border-width) solid var(--border);box-sizing:border-box;margin:4px 0 10px;background:var(--surface2);color:var(--text);font-family:var(--font-ui)}
.mail-compose-actions{display:flex;gap:12px;align-items:center;flex-wrap:wrap}
@media (max-width:600px){.mail-row{grid-template-columns:1fr}.mail-date{padding-top:0}}
"""

# Linux : PulseAudio et PipeWire gardent un seul volume et un seul « muet » pour toutes les vidéos, et les imposent à la suivante
# au moment où elle démarre : une vidéo coupée sur un site rendait muette la vidéo d'un autre. On remet ce que la page a demandé.
SOUND_JS = r"""
(function(){var P=HTMLMediaElement.prototype,all=new WeakMap(),play=P.play;
function st(e){var x=all.get(e);if(!x){x={volume:1,muted:e.defaultMuted,settle:Infinity,tries:0,t:0};all.set(e,x);
 e.addEventListener('emptied',function(){x.settle=Infinity;x.tries=0});
 e.addEventListener('playing',function(){if(x.settle===Infinity){x.settle=performance.now()+1000;later(e,x)}});
 e.addEventListener('volumechange',function(){if(performance.now()<x.settle)later(e,x);else{x.volume=e.volume;x.muted=e.muted}})}return x}
function later(e,x){clearTimeout(x.t);x.t=setTimeout(function(){if(x.tries>5||(Math.abs(e.volume-x.volume)<.005&&e.muted===x.muted))return;x.tries++;set.volume.call(e,x.volume);set.muted.call(e,x.muted)},120)}
var set={};['volume','muted'].forEach(function(k){var d=Object.getOwnPropertyDescriptor(P,k);set[k]=d.set;
 Object.defineProperty(P,k,{configurable:true,enumerable:d.enumerable,get:d.get,set:function(v){var x=st(this);d.set.call(this,v);x[k]=k==='muted'?!!v:+v}})});
P.play=function(){st(this);return play.apply(this,arguments)};
addEventListener('loadstart',function(ev){if(ev.target instanceof HTMLMediaElement)st(ev.target)},true);
addEventListener('play',function(ev){if(ev.target instanceof HTMLMediaElement)st(ev.target)},true);
})();
"""

CLICK_FEEDBACK_JS = r"""
(function(){
  if (window.__pbClickFeedback) return;
  window.__pbClickFeedback = true;
  const msgs = [
    {e:'🐢', t:'Ça arrive...'},
    {e:'🚀', t:'Décollage...'},
    {e:'🦆', t:'En route...'},
    {e:'☕', t:'Un instant...'},
    {e:'🐌', t:'Patience...'},
    {e:'🎈', t:'C’est parti !'},
    {e:'🛸', t:'Connexion...'},
    {e:'🐇', t:'On fonce...'}
  ];
  function ensure(){
    let el = document.getElementById('__pb_loading_badge');
    if(el) return el;
    el = document.createElement('div');
    el.id='__pb_loading_badge';
    el.setAttribute('aria-live','polite');
    el.style.cssText='position:fixed;right:16px;bottom:16px;z-index:2147483647;background:rgba(20,20,24,.92);color:#fff;padding:10px 14px;border-radius:999px;font:14px/1.2 system-ui,sans-serif;box-shadow:0 8px 24px rgba(0,0,0,.25);display:none;align-items:center;gap:10px;pointer-events:none;backdrop-filter:blur(6px);max-width:80vw';
    el.innerHTML='<span id="__pb_loading_emoji" style="display:inline-block;font-size:20px">🐢</span><span id="__pb_loading_text">Chargement...</span><span style="display:inline-flex;gap:4px;margin-left:4px"><span style="width:6px;height:6px;border-radius:50%;background:#fff;opacity:.35;animation:__pb_b 1s infinite 0s"></span><span style="width:6px;height:6px;border-radius:50%;background:#fff;opacity:.35;animation:__pb_b 1s infinite .2s"></span><span style="width:6px;height:6px;border-radius:50%;background:#fff;opacity:.35;animation:__pb_b 1s infinite .4s"></span></span>';
    const st = document.createElement('style');
    st.textContent='@keyframes __pb_b{0%,80%,100%{transform:translateY(0);opacity:.25}40%{transform:translateY(-5px);opacity:1}}@keyframes __pb_wob{0%,100%{transform:rotate(-10deg) scale(1)}50%{transform:rotate(10deg) scale(1.18)}}';
    (document.documentElement||document.body||document).appendChild(st);
    (document.body||document.documentElement).appendChild(el);
    return el;
  }
  function show(msg){
    try{
      const el = ensure();
      const m = msg || msgs[Math.floor(Math.random()*msgs.length)];
      const em = document.getElementById('__pb_loading_emoji');
      const tx = document.getElementById('__pb_loading_text');
      if(em){ em.textContent=m.e; em.style.animation='__pb_wob .6s ease-in-out infinite'; }
      if(tx) tx.textContent=m.t;
      el.style.display='flex';
      clearTimeout(window.__pbLoadingHideTimer);
      window.__pbLoadingHideTimer = setTimeout(hide, 8000);
    }catch(e){}
  }
  function hide(){
    try{
      const el = document.getElementById('__pb_loading_badge');
      if(el) el.style.display='none';
      clearTimeout(window.__pbLoadingHideTimer);
    }catch(e){}
  }
  function navTarget(target){
    const a = target && target.closest ? target.closest('a[href]') : null;
    if(!a) return null;
    const href = (a.getAttribute('href') || '').trim();
    if(!href || href.startsWith('#') || href.toLowerCase().startsWith('javascript:') || href.toLowerCase().startsWith('mailto:') || href.toLowerCase().startsWith('tel:')) return null;
    return a;
  }
  document.addEventListener('click', function(e){
    if(e.defaultPrevented || e.button !== 0) return;
    if(e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    try{
      const a = navTarget(e.target);
      if(a){ show(); return; }
      const btn = e.target && e.target.closest ? e.target.closest('button,input[type="submit"],input[type="button"]') : null;
      if(btn){ show({e:'✨', t:'Action en cours...'}); }
    }catch(err){}
  }, true);
  document.addEventListener('submit', function(){ show({e:'📨', t:'Envoi...'}); }, true);
  window.addEventListener('beforeunload', function(){ show(); });
  window.addEventListener('pageshow', hide);
  document.addEventListener('DOMContentLoaded', hide);
})();
"""




def _user_data_dir() -> Path:
    return Path(GLib.get_user_config_dir()) / "private-browser"


def _filter_store_dir() -> Path:
    p = _user_data_dir() / "content-filters"
    p.mkdir(parents=True, exist_ok=True)
    return p


class BrowserTab:
    def __init__(self, app: "PrivateBrowser", private: bool = False, context=None, opener=None):
        self.app = app
        self.popup = opener is not None     # fenêtre ouverte par un site (connexion Google…) : reste liée à sa page de départ
        self.private = private
        self.blocked_requests = 0
        self._internal_uri = ""

        self._link_tab = False      # ouvert par un lien et encore vide (voir _dl_started)
        if private:
            # Lien ouvert depuis un onglet privé : même session privée que lui.
            self.context = context or WebKit2.WebContext.new_ephemeral()
            if context is None:
                self.context.connect('download-started', app._dl_started, True)
                app.pdf_install_scheme(self.context)
                app.media_relay().install(self.context)
        else:
            self.context = app.web_context
        try:
            self.context.set_cache_model(WebKit2.CacheModel.DOCUMENT_VIEWER)
        except Exception:
            pass
        # pb:// pages are handled directly in decide-policy/load() for reliability.
        # Avoid registering the custom scheme to prevent WebKitGTK "register more than once" criticals.

        # WebKitGTK needs context at construction time for custom schemes (pb://).
        # Fenêtre d'un site : même moteur que sa page (window.opener), mais ses propres scripts et messages.
        self.webview = (WebKit2.WebView(related_view=opener, user_content_manager=WebKit2.UserContentManager()) if opener is not None
                        else WebKit2.WebView.new_with_context(self.context))
        if opener is not None:
            self.webview.connect('close', lambda *_a: GLib.idle_add(app.close_popup, self, opener) and None)
        # Toute page interne chargée par load_html reçoit le jeton secret dans ses liens d'action.
        _orig_load_html = self.webview.load_html

        def _load_html_signed(content, base_uri=None, _orig=_orig_load_html, _tab=self):
            content = pb_sign_internal_html(content)
            # Jeux locaux (SDK PBGames) : profil actif mis à disposition de la page interne.
            if isinstance(content, str) and ('PBGames' in content or '__pb_profile' in content):
                try:
                    ident_js = _tab.app.nip07_script().split('(function', 1)[0].replace('</', '<\\/')
                    content = content.replace('<head>', '<head><script>' + ident_js + '</script>', 1)
                except Exception:
                    pass
            return _orig(content, base_uri)
        self.webview.load_html = _load_html_signed
        self.content_manager = self.webview.get_user_content_manager()
        self._nostr_scripts = []
        self.install_nostr_scripts()
        try:
            self.content_manager.register_script_message_handler('pbNostr')
            self.content_manager.connect('script-message-received::pbNostr', self._on_nostr_script_message)
        except Exception:
            pass
        # Mots de passe : page principale des sites seulement (l'origine est vérifiée côté navigateur).
        self.content_manager.add_script(WebKit2.UserScript(
            PASSWORDS_JS,
            WebKit2.UserContentInjectedFrames.TOP_FRAME,
            WebKit2.UserScriptInjectionTime.START,
            None,
            None,
        ))
        try:
            self.content_manager.register_script_message_handler('pbPasswords')
            self.content_manager.connect('script-message-received::pbPasswords', self._on_pw_script_message)
        except Exception:
            pass
        try:
            self.content_manager.register_script_message_handler('pbVideos')
            self.content_manager.connect('script-message-received::pbVideos', self._on_videos_script_message)
        except Exception:
            pass
        feedback_script = WebKit2.UserScript(
            re.sub(r"(t:')([^']+)'", lambda m: m[1] + L(m[2]).replace("'", '’') + "'", CLICK_FEEDBACK_JS),
            WebKit2.UserContentInjectedFrames.ALL_FRAMES,
            WebKit2.UserScriptInjectionTime.START,
            None,
            None,
        )
        self.content_manager.add_script(feedback_script)
        self.content_manager.add_script(WebKit2.UserScript(SOUND_JS, WebKit2.UserContentInjectedFrames.ALL_FRAMES, WebKit2.UserScriptInjectionTime.START, None, None))
        from core.social import MENU_JS
        self.content_manager.add_script(WebKit2.UserScript(MENU_JS, WebKit2.UserContentInjectedFrames.TOP_FRAME, WebKit2.UserScriptInjectionTime.START, None, None))
        # Gestes VigiRing (optionnel) : fonction JS disponible dans chaque page.
        try:
            self.content_manager.add_script(WebKit2.UserScript(
                GESTURES_JS,
                WebKit2.UserContentInjectedFrames.TOP_FRAME,
                WebKit2.UserScriptInjectionTime.START,
                None,
                None,
            ))
        except Exception:
            pass

        settings = self.webview.get_settings()
        settings.set_enable_developer_extras(False)
        settings.set_enable_smooth_scrolling(True)
        settings.set_enable_javascript(True)
        settings.set_javascript_can_access_clipboard(False)
        settings.set_media_playback_requires_user_gesture(True)      # levé sur pb://videos et pb://tv, voir load()
        self.app._apply_text_settings(settings)
        try:
            settings.set_enable_webrtc(True)
        except Exception:
            pass
        try:
            settings.set_enable_site_specific_quirks(True)
        except Exception:
            pass

        self.webview.connect("load-changed", self._on_load_changed)
        self.webview.connect("notify::estimated-load-progress", self._on_progress_changed)
        self.webview.connect("notify::uri", self._on_uri_changed)
        self.webview.connect("notify::title", self._on_title_changed)
        self.webview.connect("notify::favicon", self._on_favicon_changed)
        self.favicon = None   # GdkPixbuf 16 px de la page, ou None
        self.webview.connect("decide-policy", self._on_decide_policy)
        self.webview.connect("create", self._on_create)
        self.webview.connect("context-menu", self._on_context_menu)
        self.webview.connect("mouse-target-changed", lambda _v, hit, _m: self.app.show_link(hit.get_link_uri() if hit.context_is_link() else ''))
        self.webview.connect("leave-notify-event", lambda *_a: self.app.show_link('') or False)
        self.webview.connect("resource-load-started", self._on_resource_load_started)
        try:
            self.webview.connect("run-file-chooser", self._on_run_file_chooser)
        except Exception:
            pass

        self.app.register_tab(self)

        self.scrolled = Gtk.ScrolledWindow()
        self.scrolled.add(self.webview)
        self.scrolled.show_all()

    def _on_pb_scheme(self, request, *args):
        # args tolerated for binding variants (user_data)
        if not hasattr(request, 'get_uri'):
            # some bindings pass (request, user_data) differently
            if args and hasattr(args[0], 'get_uri'):
                request = args[0]
        uri = request.get_uri() or "pb://home"
        path = (request.get_path() or "").lstrip("/")
        # parse query from URI
        query = ""
        if "?" in uri:
            query = uri.split("?", 1)[1]

        if path == "blocked":
            html = b"<html><body style='font-family:sans-serif'><h2>Blocked by Private Browser</h2><p>This request was blocked by your privacy rules.</p></body></html>"
            ctype = "text/html; charset=utf-8"
        elif path in ("home", ""):
            html = self.app.render_home_page().encode("utf-8")
            ctype = "text/html; charset=utf-8"
        elif path == "news":
            html = self.app.render_news_page().encode("utf-8")
            ctype = "text/html; charset=utf-8"
        elif path == "weather":
            html = self.app.render_weather_page().encode("utf-8")
            ctype = "text/html; charset=utf-8"
        elif path == "music":
            html = self.app.render_music_page().encode("utf-8")
            ctype = "text/html; charset=utf-8"
        elif path == "mail":
            html = self.app.render_mail_page().encode("utf-8")
            ctype = "text/html; charset=utf-8"
        elif path == "about":
            lang = "en" if "lang=en" in query else "fr"
            html = self.app.render_about_page(lang=lang).encode("utf-8")
            ctype = "text/html; charset=utf-8"
        elif path.startswith("action/"):
            # handle actions via page that redirects back
            self.app.handle_home_action(uri)
            html = b"<html><head><meta http-equiv='refresh' content='0;url=pb://home'></head><body>OK</body></html>"
            ctype = "text/html; charset=utf-8"
        else:
            html = b"<html><body style='font-family:sans-serif'><h2>Private Browser</h2><p>Unknown internal page.</p></body></html>"
            ctype = "text/html; charset=utf-8"

        stream = Gio.MemoryInputStream.new_from_data(html, None)
        request.finish(stream, len(html), ctype)

    def _on_nostr_script_message(self, _content_manager, js_result):
        try:
            # WebKit2 GTK bindings vary: try common accessors.
            try:
                value = js_result.get_js_value()
            except Exception:
                value = js_result
            msg = None
            try:
                msg = value.to_string()
            except Exception:
                try:
                    msg = js_result.to_string()
                except Exception:
                    msg = str(value)
            data = json.loads(msg)
        except Exception:
            return
        req_id = str((data or {}).get('id') or '')
        method = str((data or {}).get('method') or (data or {}).get('cmd') or '')
        params = (data or {}).get('params') or {}
        if not req_id:
            return
        app, site, since = self.app, self.app._nip07_site(self), time.monotonic()

        def answer():
            if app._nip07_site(self) != site:
                return      # l'onglet a changé de site : cette demande n'existe plus
            try:
                result = app.handle_nostr_bridge(method, params, tab=self, since=since)
                js = f"window.__pb_nostr_resolve({json.dumps(req_id)}, {json.dumps(json.dumps(result, ensure_ascii=False))});"
            except Exception as e:
                js = f"window.__pb_nostr_reject({json.dumps(req_id)}, {json.dumps(str(e))});"
            if app._nip07_site(self) != site:
                return      # changé pendant la question : la réponse ne va pas à une autre page
            try:
                self.webview.run_javascript(js, None, None, None)
            except Exception:
                pass
        app._nip07_in_turn(answer)

    def _on_pw_script_message(self, _content_manager, js_result):
        try:
            try:
                value = js_result.get_js_value()
            except Exception:
                value = js_result
            data = json.loads(value.to_string())
        except Exception:
            return
        if str((data or {}).get('t') or '') == 'save' and self.private:
            return      # onglet privé : aucune trace
        # Origine réelle de la page affichée (jamais celle annoncée par le script).
        page = self.webview.get_uri() or ''
        if self._source_is_internal() or not page.startswith(('http://', 'https://')):
            return
        kind = str((data or {}).get('t') or '')
        if kind == 'query':
            js = self.app.passwords_fill_js(page)
            if js:
                try:
                    self.webview.run_javascript(js, None, None, None)
                except Exception:
                    pass
        elif kind == 'save':
            user = str(data.get('u') or '')[:300]
            pw = str(data.get('p') or '')[:1000]
            action = str(data.get('a') or '')[:500]
            user = self.app.passwords_resolve_user(page, user, pw, str(data.get('o') or '')[:1000])
            mode = self.app.passwords_on_submit(page, user, pw, action)
            if mode and not getattr(self, '_pw_prompting', False):
                self._pw_prompting = True
                GLib.idle_add(self._pw_prompt, page, user, pw, action, mode)

    def _pw_prompt(self, page, user, pw, action, mode):
        from core.passwords import origin_of
        host = (urlparse(origin_of(page)).hostname or page)
        try:
            dlg = Gtk.MessageDialog(transient_for=self.app, flags=0, message_type=Gtk.MessageType.QUESTION,
                                    buttons=Gtk.ButtonsType.NONE,
                                    text=(L("Mettre à jour le mot de passe pour ") if mode == 'update'
                                          else L("Enregistrer le mot de passe pour ")) + host + " ?")
            dlg.format_secondary_text((L("Identifiant : ") + user if user else L("Sans identifiant")) +
                                      L("\n\nIl sera chiffré sur cet ordinateur (pb://passwords)."))
            dlg.add_button(L("Jamais pour ce site"), 1)
            dlg.add_button(L("Pas maintenant"), Gtk.ResponseType.CANCEL)
            dlg.add_button(L("Mettre à jour") if mode == 'update' else L("Enregistrer"), Gtk.ResponseType.OK)
            dlg.set_default_response(Gtk.ResponseType.OK)
            r = dlg.run()
            dlg.destroy()
            if r == Gtk.ResponseType.OK:
                self.app.passwords_save(page, user, pw, action)
            elif r == 1:
                self.app.passwords_never(page)
        except Exception as exc:
            print('mots de passe :', exc, file=sys.stderr)
        finally:
            self._pw_prompting = False
        return False

    def _on_videos_script_message(self, _content_manager, js_result):
        try:
            try:
                value = js_result.get_js_value()
            except Exception:
                value = js_result
            msg = None
            try:
                msg = value.to_string()
            except Exception:
                try:
                    msg = js_result.to_string()
                except Exception:
                    msg = str(value)
            data = json.loads(msg)
        except Exception:
            return
        req_id = str((data or {}).get('id') or '')
        method = str((data or {}).get('method') or (data or {}).get('cmd') or '')
        params = (data or {}).get('params') or {}
        if not req_id:
            return
        # Security: only allow from local pb://videos page.
        uri = str(getattr(self, '_internal_uri', '') or '')
        if not uri.startswith('pb://videos'):
            real = ''
            try:
                real = self.webview.get_uri() or ''
            except Exception:
                real = ''
            if not (real.startswith('about:') and uri.startswith('pb://videos')):
                js = f"window.__pb_videos_reject({json.dumps(req_id)}, {json.dumps('pbVideos bridge only available on pb://videos')});"
                try:
                    self.webview.run_javascript(js, None, None, None)
                except Exception:
                    pass
                return

        def work():
            try:
                result = self.app.handle_videos_bridge(method, params)
                if not isinstance(result, dict):
                    result = {"result": result}
                payload = dict(result)
                payload["id"] = req_id
                payload["ok"] = True
                js = f"window.__pb_videos_response({json.dumps(payload, ensure_ascii=False)});"
            except Exception as e:
                js = f"window.__pb_videos_reject({json.dumps(req_id)}, {json.dumps(str(e))});"
            def done():
                try:
                    self.webview.run_javascript(js, None, None, None)
                except Exception:
                    pass
                return False
            GLib.idle_add(done)

        threading.Thread(target=work, daemon=True).start()

    def _on_resource_load_started(self, _webview, resource, request):
        try:
            url = request.get_uri() or ""
        except Exception:
            url = ""
        if not url or not self.app.settings.adblock_enabled:
            return
        try:
            if resource.is_main_frame():
                return
        except Exception:
            pass
        # proactive metric check; actual blocking is done by content filter
        self.app.should_allow(url, self, count=True, record_only=True)

    def _on_create(self, _webview, nav):
        """window.open() d'une page : nouvel onglet lié à elle, seulement après un geste de l'utilisateur (pas de fenêtres surgissantes)."""
        url = nav.get_request().get_uri() or ''
        if nav.is_user_gesture() and (url in ('', 'about:blank') or url.startswith(('http://', 'https://'))) and self.app.should_allow(url, self, count=False):
            return self.app.new_tab('', private=self.private, context=self.context if self.private else None, opener=self.webview).webview
        return None

    def _open_link_tab(self, url: str, background: bool = False) -> None:
        """Lien d'une page ouvert dans un nouvel onglet (privé si celui-ci est privé)."""
        tab = self.app.new_tab(url, private=self.private, background=background,
                               context=self.context if self.private else None)
        tab._link_tab = True

    def _on_context_menu(self, _webview, menu, _event, hit):
        """« Ouvrir le lien dans une nouvelle fenêtre » devient « dans un nouvel onglet »."""
        targets = {
            WebKit2.ContextMenuAction.OPEN_LINK_IN_NEW_WINDOW: (L('Ouvrir le lien dans un nouvel onglet'), hit.get_link_uri),
            WebKit2.ContextMenuAction.OPEN_IMAGE_IN_NEW_WINDOW: (L("Ouvrir l'image dans un nouvel onglet"), hit.get_image_uri),
            WebKit2.ContextMenuAction.OPEN_VIDEO_IN_NEW_WINDOW: (L('Ouvrir la vidéo dans un nouvel onglet'), hit.get_media_uri),
            WebKit2.ContextMenuAction.OPEN_AUDIO_IN_NEW_WINDOW: (L("Ouvrir l'audio dans un nouvel onglet"), hit.get_media_uri),
            WebKit2.ContextMenuAction.OPEN_FRAME_IN_NEW_WINDOW: ('', None),
        }
        for pos, item in enumerate(list(menu.get_items())):
            if item.get_stock_action() not in targets:
                continue
            label, getter = targets[item.get_stock_action()]
            menu.remove(item)
            url = (getter() or '') if getter else ''
            internal = (url.startswith('pb://') and not url.startswith(PB_ACTION_PREFIX) and self._source_is_internal())
            if not (url.startswith(('http://', 'https://')) or internal):
                continue
            action = Gio.SimpleAction.new('pb-open-tab', None)
            action.connect('activate', lambda *_a, u=url: self._open_link_tab(clean_url(u), background=True))
            menu.insert(WebKit2.ContextMenuItem.new_from_gaction(action, label, None), pos)
        # Réseau social : enregistrer la publication cliquée, en haut du menu.
        choices = [] if hit.context_is_editable() else self.app.menu_choices(self._menu_point(menu, _event))
        for pos, (label, run) in enumerate(choices):
            action = Gio.SimpleAction.new('pb-social-' + str(pos), None)
            action.connect('activate', lambda *_a, r=run: r())
            menu.insert(WebKit2.ContextMenuItem.new_from_gaction(action, label, None), pos)
        if choices:
            menu.insert(WebKit2.ContextMenuItem.new_separator(), len(choices))
        return False

    def _menu_point(self, menu, event):
        """Endroit du clic droit, en pixels de la page ; None au clavier."""
        try:
            event = menu.get_event() or event
        except AttributeError:
            pass
        try:
            ok, x, y = event.get_coords()
            zoom = self.webview.get_zoom_level() or 1
            return (x / zoom, y / zoom) if ok else None
        except (AttributeError, TypeError, ValueError):
            return None

    def _on_decide_policy(self, webview, decision, decision_type):
        if decision_type == WebKit2.PolicyDecisionType.RESPONSE:
            # Fichier que le moteur ne sait pas afficher (.zip, .deb, binaire…) : téléchargement.
            resp = decision.get_response()
            # PDF : affiché avec pdf.js dans l'onglet au lieu d'être téléchargé.
            if resp is not None and resp.get_status_code() not in (204, 205) and self.app.pdf_handle_response(self, decision):
                return True
            if self.app.text_handle_response(self, decision):     # .txt : page avec barre d'outils
                return True
            if resp is not None and not decision.is_mime_type_supported() and resp.get_status_code() not in (204, 205):
                decision.download()
                return True
            return False
        if decision_type == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            # Ctrl+clic ou clic du milieu : nouvel onglet en arrière-plan (au premier plan avec Maj).
            nav = decision.get_navigation_action()
            mods = nav.get_modifiers()
            if (nav.get_navigation_type() == WebKit2.NavigationType.LINK_CLICKED
                    and (nav.get_mouse_button() == 2 or mods & Gdk.ModifierType.CONTROL_MASK)):
                url = nav.get_request().get_uri() or ''
                background = not mods & Gdk.ModifierType.SHIFT_MASK
                if url.startswith(('http://', 'https://')):
                    decision.ignore()
                    if self.app.should_allow(url, self, count=True):
                        self._open_link_tab(redirect_url(clean_url(url), self.app.settings).url, background)
                    return True
                if url.startswith('pb://') and not url.startswith(PB_ACTION_PREFIX):
                    decision.ignore()
                    safe = self._accept_pb_navigation(url, nav)
                    if safe:
                        self._open_link_tab(safe, background)
                    return True
        if decision_type == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            nav = decision.get_navigation_action()
            req = nav.get_request()
            url = req.get_uri() or ""

            # Page vidéo ou TV que le navigateur vient de préparer lui-même (load_html avec sa propre adresse).
            if url in ('pb://tv', 'pb://videos', 'pb://music') and getattr(self, '_tv_html', '') == url:
                self._tv_html = ''
                try:        # sans cela, WebKit ne laisse commencer seules que les vidéos muettes
                    decision.use_with_policies(WebKit2.WebsitePolicies(autoplay=WebKit2.AutoplayPolicy.ALLOW))
                    return True
                except (AttributeError, TypeError):     # WebKit2GTK < 2.30
                    return False
            # Lecteur PDF (pb-pdf://) : jamais ouvert par un site web.
            if url.startswith("pb-pdf://") and not self.app.pdf_navigation_ok(self, url):
                decision.ignore()
                return True

            # Handle internal pb:// pages/actions reliably (even if scheme handler fails)
            if url.startswith("pb://"):
                decision.ignore()
                # Keep internal actions/navigation in same tab.
                # (External http/https links from pb:// pages open in a new tab below.)
                safe = self._accept_pb_navigation(url, nav)
                if safe:
                    self.load(safe)
                return True

            # Clean tracking params / apply privacy redirects on main-frame navigations
            # WebKitGTK 4.1 n'a pas is_main_frame() : le chargement d'une iframe arrive ici avec le type OTHER,
            # comme un load_uri(). On ne réécrit OTHER que si c'est bien l'adresse demandée pour l'onglet,
            # sinon une vidéo intégrée (ex. /embed/ID?si=...) remplaçait toute la page (erreur 153 YouTube).
            is_main = (nav.get_navigation_type() != WebKit2.NavigationType.OTHER
                       or (webview.get_uri() or "") == url)
            if is_main and not self.popup and url.startswith(("http://", "https://")):
                cleaned = clean_url(url)
                rr = redirect_url(cleaned, self.app.settings)
                target = rr.url
                nav_types = [WebKit2.NavigationType.LINK_CLICKED,
                             WebKit2.NavigationType.FORM_SUBMITTED,
                             WebKit2.NavigationType.OTHER,
                             WebKit2.NavigationType.BACK_FORWARD]
                if hasattr(WebKit2.NavigationType, 'TYPED'):
                    nav_types.append(WebKit2.NavigationType.TYPED)
                is_link_click = nav.get_navigation_type() == WebKit2.NavigationType.LINK_CLICKED
                cur_internal = (getattr(self, '_internal_uri', '') or '')
                # User preference: links clicked from local pb:// pages open in a new tab.
                if is_link_click and cur_internal.startswith('pb://') and target.startswith(('http://', 'https://')):
                    decision.ignore()
                    self._open_link_tab(target)
                    return True
                if target != url and nav.get_navigation_type() in tuple(nav_types):
                    if getattr(self, '_last_redirect_target', None) != target:
                        self._last_redirect_target = target
                        decision.ignore()
                        self.load(target)
                        return True
            if not self.app.should_allow(url, self, count=True):
                decision.ignore()
                self.app.update_status()
                return True
        elif decision_type == WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION:
            nav = decision.get_navigation_action()
            req = nav.get_request()
            url = req.get_uri() or ""
            if url.startswith("pb://"):
                decision.ignore()
                safe = self._accept_pb_navigation(url, nav)
                if safe and safe.startswith(PB_ACTION_PREFIX):
                    self.app.handle_home_action(safe)
                elif safe:
                    self._open_link_tab(safe)
                return True
            allowed = self.app.should_allow(url, self, count=False)
            if allowed and nav.get_navigation_type() != WebKit2.NavigationType.LINK_CLICKED and not str(self._internal_uri or '').startswith('pb://'):
                decision.use()          # window.open() : voir _on_create
                return True
            if url and allowed:
                self._open_link_tab(clean_url(url))
            decision.ignore()
            return True
        return False

    def install_nostr_scripts(self) -> None:
        """window.nostr (NIP-07) pour les pages chargées ensuite. Rappelé quand le profil Nostr change."""
        for s in self._nostr_scripts:
            try:
                self.content_manager.remove_script(s)
            except Exception:
                pass
        # 1) Sites ProAppli de confiance (jeux, scores) : identité active exposée (aucune en mode anonyme).
        trusted_script = WebKit2.UserScript(
            self.app.nip07_script(),
            WebKit2.UserContentInjectedFrames.TOP_FRAME,   # pas dans un cadre : la page autour pourrait le lire
            WebKit2.UserScriptInjectionTime.START,
            NIP07_TRUSTED_PATTERNS,
            None,
        )
        # 2) Tous les autres sites : window.nostr sans identité ; la clé publique et chaque
        #    signature passent par une demande d'autorisation (page principale seulement).
        public_script = WebKit2.UserScript(
            self.app.nip07_script(expose_identity=False),
            WebKit2.UserContentInjectedFrames.TOP_FRAME,
            WebKit2.UserScriptInjectionTime.START,
            None,
            NIP07_TRUSTED_PATTERNS,
        )
        self._nostr_scripts = [trusted_script, public_script]
        for s in self._nostr_scripts:
            self.content_manager.add_script(s)

    def _source_is_internal(self) -> bool:
        """Vrai si l'onglet affiche une page interne (pb://), pas un site web."""
        real = self.webview.get_uri() or ''
        return (self._internal_uri or '').startswith('pb://') and not real.startswith(('http://', 'https://', 'file://'))

    def _accept_pb_navigation(self, url: str, nav=None):
        """Filtre les adresses pb:// demandées par le contenu d'une page.

        - Action (pb://action/...) : acceptée seulement avec le jeton secret des pages internes.
        - Page interne : acceptée depuis une page interne ; depuis un site web, seulement sur
          clic de l'utilisateur et sans paramètres (ex. lien « Créer mon profil » vers pb://welcome).
        """
        if url.startswith(PB_SIGNED_PREFIX):
            return pb_strip_action_token(url)
        if url.startswith(PB_ACTION_PREFIX):
            print('[sécurité] action pb:// refusée (sans jeton) :', url[:120], file=sys.stderr)
            return None
        if self._source_is_internal():
            return url
        clicked = False
        try:
            clicked = nav is not None and nav.get_navigation_type() == WebKit2.NavigationType.LINK_CLICKED
        except Exception:
            clicked = False
        if clicked and '?' not in url and '#' not in url:
            return url
        print('[sécurité] navigation pb:// refusée depuis un site web :', url[:120], file=sys.stderr)
        return None

    def _on_load_changed(self, webview, event):
        if event == WebKit2.LoadEvent.STARTED:
            self.blocked_requests = 0
            # Pages vidéo du navigateur : la lecture suit un clic, mais commence après la recherche du flux.
            ours = str(self.uri or '').startswith(('pb://videos', 'pb://tv', 'pb://music'))
            webview.get_settings().set_media_playback_requires_user_gesture(not ours)
            try:
                self.app.set_loading_state(self, True, 0)
            except Exception:
                pass
        if event == WebKit2.LoadEvent.COMMITTED:
            self._link_tab = False
            self.app._apply_zoom(self)     # zoom du site (ou zoom par défaut)
            try:
                self.app.set_loading_state(self, True, 20)
            except Exception:
                pass
            if not self.private:
                try:
                    add_history(self.app.base_dir, self.uri, self.title)
                except Exception:
                    pass
        if event == WebKit2.LoadEvent.FINISHED:
            try:
                self.app.set_loading_state(self, False, 100)
            except Exception:
                pass
        self.app.update_status()
        self.app.sync_url_entry(self)

    def _on_uri_changed(self, *_args):
        self.app.sync_url_entry(self)
        self.app.update_status()

    def _on_title_changed(self, *_args):
        self.app.update_tab_label(self)

    def _on_favicon_changed(self, *_args):
        pix = None
        try:
            surf = self.webview.get_favicon()
            if surf is not None and surf.get_width() > 0:
                pix = Gdk.pixbuf_get_from_surface(surf, 0, 0, surf.get_width(), surf.get_height())
        except Exception:
            pix = None
        self.favicon = pix.scale_simple(16, 16, GdkPixbuf.InterpType.BILINEAR) if pix else None
        if pix is not None and not self.private:
            # Gardée pour les favoris (même site), en 32 px.
            try:
                from core.favicons import cache_path
                p = cache_path(self.app.base_dir, self.webview.get_uri() or '')
                if p is not None:
                    p.parent.mkdir(parents=True, exist_ok=True)
                    pix.scale_simple(32, 32, GdkPixbuf.InterpType.BILINEAR).savev(str(p), 'png', [], [])
                    self.app._favicon_cache.pop(p.name, None)
            except Exception:
                pass
        try:
            self.app._refresh_tabs_sidebar()
        except Exception:
            pass

    def _on_progress_changed(self, webview, *_args):
        try:
            p = float(webview.get_estimated_load_progress() or 0.0) * 100.0
            self.app.set_loading_state(self, True, int(p))
        except Exception:
            pass

    def _on_run_file_chooser(self, _webview, request):
        # Support HTML file inputs in WebKitGTK.
        try:
            try:
                title = request.get_title() or L("Choisir un fichier")
            except Exception:
                title = L("Choisir un fichier")
            try:
                select_multiple = bool(request.get_select_multiple())
            except Exception:
                select_multiple = False
            try:
                action = Gtk.FileChooserAction.OPEN
            except Exception:
                action = Gtk.FileChooserAction.OPEN
            dialog = Gtk.FileChooserDialog(title=title, parent=self.app, action=action)
            dialog.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
            try:
                dialog.set_select_multiple(select_multiple)
            except Exception:
                pass
            # Accept filter if provided
            try:
                filt = request.get_mime_types_filter()
                if filt:
                    gfilter = Gtk.FileFilter()
                    for m in (filt.get_mime_types() or []):
                        gfilter.add_mime_type(m)
                    for p in (filt.get_patterns() or []):
                        gfilter.add_pattern(p)
                    gfilter.set_name(L("Fichiers acceptés"))
                    dialog.add_filter(gfilter)
            except Exception:
                pass
            allf = Gtk.FileFilter(); allf.set_name(L("Tous les fichiers")); allf.add_pattern("*")
            dialog.add_filter(allf)
            resp = dialog.run()
            files = dialog.get_filenames() if resp == Gtk.ResponseType.OK else []
            dialog.destroy()
            if files:
                uris = [Gio.File.new_for_path(f).get_uri() for f in files]
                try:
                    request.select_files(uris)
                except Exception:
                    # older bindings
                    request.select_files(uris)
            else:
                try:
                    request.cancel()
                except Exception:
                    pass
            return True
        except Exception as e:
            print('file chooser error:', e)
            try:
                request.cancel()
            except Exception:
                pass
            return True

    def _stop_media(self):
        # Stop/mute web media (webradios/videos) when leaving a page/tab.
        js = r"""
        try {
          document.querySelectorAll('audio,video').forEach(function(m){
            try { m.pause(); } catch(e) {}
            try { m.removeAttribute('src'); m.load(); } catch(e) {}
          });
        } catch(e) {}
        """
        try:
            self.webview.run_javascript(js, None, None, None)
        except Exception:
            pass
        # Also ask WebKit to stop playback where available.
        try:
            if hasattr(self.webview, 'try_close'):
                pass
        except Exception:
            pass

    def load(self, url: str):
        u = pb_strip_action_token((url or "").strip())
        ul = u.lower().rstrip('/')
        if ul == "pb://home":
            self._internal_uri = "pb://home"
            self.webview.load_html(self.app.render_home_page(), None)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul.startswith("pb://news?find=") and self.app.news_find_load(self, u):
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul == "pb://news" or ul.startswith("pb://news?find="):
            self._internal_uri = "pb://news"
            # Show the last persisted refresh if available; otherwise auto-load once.
            try:
                has_cache = bool(self.app.news_cache) or self.app.news_cache_available()
            except Exception:
                has_cache = False
            self.webview.load_html(self.app.render_news_page(loading=not has_cache), None)
            if not has_cache:
                self.app.load_news_async(self)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul.startswith("pb://news?refresh") or ul.startswith("pb://news?load"):
            self._internal_uri = "pb://news"
            # optional: feed=<url> to refresh only one source
            try:
                from urllib.parse import urlsplit, parse_qs
                q = parse_qs(urlsplit(u).query)
                only = (q.get('feed', [''])[0] or '').strip()
            except Exception:
                only = ''
            self.webview.load_html(self.app.render_news_page(loading=True, loading_feed=only), None)
            self.app.load_news_async(self, only_url=only)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul == "pb://weather":
            self._internal_uri = "pb://weather"
            prefs = load_weather_prefs(self.app.base_dir)
            has_city = bool(str(prefs.get('query') or '').strip() or prefs.get('latitude') is not None)
            snap = None
            try:
                snap = self.app.weather_cache.get('current')
            except Exception:
                snap = None
            if not has_city:
                # Aucun appel réseau tant que l'utilisateur n'a pas choisi de ville.
                self.webview.load_html(self.app.render_weather_page(), None)
            elif snap and snapshot_is_fresh(snap):
                # Cache chaud : rendu instantané, aucun appel réseau.
                self.webview.load_html(self.app.render_weather_page(), None)
            else:
                self.webview.load_html(self.app.render_weather_page(loading=True), None)
                self.app.load_weather_async(self)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul.startswith("pb://weather?refresh"):
            self._internal_uri = "pb://weather"
            self.webview.load_html(self.app.render_weather_page(loading=True), None)
            self.app.load_weather_async(self)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul.startswith("pb://music?pod"):
            from urllib.parse import parse_qs, urlsplit
            page = self.app.podcast_query(parse_qs(urlsplit(ul).query))
            if page is not None:
                self._internal_uri = ul
                self.webview.load_html(page, None)
                GLib.idle_add(self.app.sync_url_entry, self)
                return
        if ul == "pb://music" or ul.startswith("pb://music?"):
            from urllib.parse import parse_qs, urlsplit
            self._internal_uri = "pb://music"
            play = (parse_qs(urlsplit(u).query).get("p") or [""])[0]
            if play:        # avec sa propre adresse, sinon WebKit refuse de commencer la lecture tout seul
                self.app._tv_show(self, self.app.render_music_page(play), 'pb://music')
            else:
                self.webview.load_html(self.app.render_music_page(), None)
            try:
                if not play and self.app._radios_need_logos() and not getattr(self.app, '_radio_fetching', False):
                    GLib.idle_add(self.app._radio_fetch_logos_async)
            except Exception:
                pass
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul.startswith("pb://about"):
            lang = "en" if "lang=en" in ul else "fr" if "lang=fr" in ul else self.app._effective_lang()
            self._internal_uri = f"pb://about?lang={lang}"
            self.webview.load_html(self.app.render_about_page(lang=lang, credits="credits=1" in ul, company="entreprise=1" in ul), None)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul == "pb://backup" or ul.startswith("pb://backup?"):
            lang = "en" if "lang=en" in ul else (self.app._effective_lang() or "fr")
            self._internal_uri = "pb://backup"
            self.webview.load_html(self.app.render_backup_page(lang=lang), None)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul == "pb://backup/qr" or ul.startswith("pb://backup/qr?"):
            lang = "en" if "lang=en" in ul else (self.app._effective_lang() or "fr")
            self._internal_uri = "pb://backup/qr"
            from urllib.parse import urlsplit, parse_qs
            iid = (parse_qs(urlsplit(u).query).get('id') or [''])[0]
            self.webview.load_html(self.app.render_backup_qr_page(lang=lang, ident_id=iid), None)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul == "pb://backup/print" or ul.startswith("pb://backup/print?"):
            lang = "en" if "lang=en" in ul else (self.app._effective_lang() or "fr")
            self._internal_uri = "pb://backup/print"
            self.webview.load_html(self.app.render_backup_print_page(lang=lang), None)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul == "pb://update" or ul.startswith("pb://update?"):
            lang = self.app._effective_lang() or "fr"
            self._internal_uri = "pb://update"
            self.webview.load_html(self.app.render_update_page(lang=lang), None)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul == "pb://passwords" or ul.startswith("pb://passwords?"):
            from urllib.parse import parse_qs as _pqs, urlsplit as _us
            lang = self.app._effective_lang() or "fr"
            self._internal_uri = "pb://passwords"
            self.webview.load_html(self.app.render_passwords_page(lang=lang, query=_pqs(_us(u).query)), None)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul.startswith("pb://text?"):
            self.app.text_load(self, u)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul == "pb://tv" or ul.startswith("pb://tv?"):
            self.app.tv_load(self, u)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul == "pb://studio" or ul.startswith("pb://studio?"):
            self.app.studio_load(self, u)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul == "pb://social" or ul.startswith("pb://social?"):
            self.app.social_load(self, u)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul == "pb://import":
            self.app.import_load(self, u)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul.startswith("pb://etude?"):
            self.app.study_load(self, u)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul.startswith("pb://quiz?"):
            from urllib.parse import parse_qs, urlsplit
            self._internal_uri = u
            self.webview.load_html(self.app.render_quiz_page(self.app._effective_lang() or 'fr', (parse_qs(urlsplit(u).query).get('p') or [''])[0]), None)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul == "pb://files" or ul.startswith("pb://files?"):
            self.app.files_load(self, u)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul == "pb://images" or ul.startswith("pb://images?"):
            self.app.images_load(self, u)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul == "pb://books" or ul.startswith("pb://books?"):
            self.app.books_load(self, u)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul == "pb://downloads" or ul.startswith("pb://downloads?"):
            self._internal_uri = "pb://downloads"
            self.webview.load_html(self.app.render_downloads_page(lang=self.app._effective_lang() or "fr"), None)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul == "pb://donate" or ul.startswith("pb://donate?"):
            lang = "en" if "lang=en" in ul else (self.app._effective_lang() or "fr")
            self._internal_uri = "pb://donate"
            self.webview.load_html(self.app.render_donate_page(lang=lang), None)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul == "pb://dm" or ul.startswith("pb://dm?"):
            lang = "en" if "lang=en" in ul else (self.app._effective_lang() or "fr")
            self._internal_uri = "pb://dm"
            q = self.app._nostr_parse_query(u)
            self.webview.load_html(self.app.render_dm_page(lang=lang, query=q), None)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul == "pb://contacts" or ul.startswith("pb://contacts?"):
            lang = "en" if "lang=en" in ul else (self.app._effective_lang() or "fr")
            self._internal_uri = "pb://contacts"
            q = {}
            try:
                from urllib.parse import urlsplit, parse_qs
                raw = parse_qs(urlsplit(u).query, keep_blank_values=True)
                for k in ('ok', 'msg', 'all', 'account', 'qr'):
                    if raw.get(k):
                        q[k] = raw[k][0]
            except Exception:
                q = {}
            self.webview.load_html(self.app.render_contacts_page(lang=lang, query=q), None)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if (ul == "pb://forums" or ul.startswith("pb://forums?")
                or ul == "pb://ads" or ul.startswith("pb://ads?") or ul == "pb:ads" or ul.startswith("pb:ads?")
                or ul == "pb://feed" or ul.startswith("pb://feed?") or ul == "pb:feed" or ul.startswith("pb:feed?")):
            lang = "en" if "lang=en" in ul else (self.app._effective_lang() or "fr")
            self._internal_uri = "pb://feed"
            q = {}
            try:
                from urllib.parse import urlsplit, parse_qs
                raw = parse_qs(urlsplit(u).query, keep_blank_values=True)
                for k in ('mode', 'q', 'tag', 'sort', 'mine', 'ok', 'msg', 'refresh', 'near', 'radius', 'located',
                          'compose', 'author', 'channel', 'reply_to', 'reply_pubkey', 'root_id', 'attach_url',
                          'attach_wait', 'd', 'status'):
                    if raw.get(k):
                        q[k] = raw[k][0]
            except Exception:
                q = {}
            low = ul.lower()
            mode = str(q.get('mode') or '').strip().lower()
            if low.startswith("pb://forums") and mode not in ('discover', 'following', 'articles', 'forums', 'ads'):
                q['mode'] = 'forums'
                mode = 'forums'
            elif (low.startswith("pb://ads") or low.startswith("pb:ads")) and mode not in ('discover', 'following', 'articles', 'forums', 'ads'):
                q['mode'] = 'ads'
                mode = 'ads'
            if mode == 'ads':
                filtered = bool(q.get('q') or q.get('tag') or q.get('mine'))
                if q.get('refresh') or (not filtered and self.app._ads_cache_empty()):
                    self.webview.load_html(
                        self.app.render_feed_unified(lang=lang, query={k: v for k, v in q.items() if k != 'refresh'}, loading=True),
                        None,
                    )
                    GLib.idle_add(self.app._nostr_refresh_ads_async, dict(q))
                else:
                    self.webview.load_html(self.app.render_feed_unified(lang=lang, query=q), None)
            elif mode == 'forums':
                if q.get('refresh'):
                    channel = q.get('channel') or 'public'
                    self.webview.load_html(
                        self.app.render_feed_unified(lang=lang, query={k: v for k, v in q.items() if k != 'refresh'}, loading=True),
                        None,
                    )
                    GLib.idle_add(self.app._nostr_refresh_forums_async, channel)
                else:
                    self.webview.load_html(self.app.render_feed_unified(lang=lang, query=q), None)
            else:
                filtered = bool(q.get('tag') or q.get('q'))
                if q.get('refresh') or (not filtered and self.app._feed_needs_sync(q)):
                    self.webview.load_html(
                        self.app.render_feed_unified(lang=lang, query={k: v for k, v in q.items() if k != 'refresh'}, loading=True),
                        None,
                    )
                    GLib.idle_add(self.app._nostr_refresh_feed_async, dict(q))
                else:
                    self.webview.load_html(self.app.render_feed_unified(lang=lang, query=q), None)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul == "pb://videos" or ul.startswith("pb://videos?") or ul.startswith("pb://videos/") or ul == "pb:videos" or ul.startswith("pb:videos?") or ul.startswith("pb:videos/"):
            from urllib.parse import parse_qs, urlsplit    # load() les importe plus bas : noms locaux ici aussi
            lang = "en" if "lang=en" in ul else (self.app._effective_lang() or "fr")
            self._internal_uri = "pb://videos"
            q = {}
            try:
                raw = parse_qs(urlsplit(u).query, keep_blank_values=True)
                for k in ('q','query','sub_ok','sub_msg','refresh','mine','p'):
                    if raw.get(k):
                        q[k] = raw[k][0]
            except Exception:
                q = {}
            if q.get('mine'):
                self._internal_uri = 'pb://videos?mine=1'
                self.app._tv_show(self, self.app.render_my_videos(lang, q.get('p', '')), 'pb://videos')
            elif q.get('refresh') == 'subs':
                self.app._tv_show(self, self.app.render_videos_page(lang=lang, query={k:v for k,v in q.items() if k!='refresh'}, loading_subs=True), 'pb://videos')
                self.app._videos_refresh_subs_async()
            else:
                auto = False
                try:
                    auto = not q.get('sub_ok') and self.app._videos_autorefresh_due()
                except Exception:
                    auto = False
                if auto:
                    self.app._tv_show(self, self.app.render_videos_page(lang=lang, query=q, loading_subs=True), 'pb://videos')
                    GLib.idle_add(self.app._videos_refresh_subs_async)
                else:
                    self.app._tv_show(self, self.app.render_videos_page(lang=lang, query=q), 'pb://videos')
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul == "pb://zaps" or ul.startswith("pb://zaps?") or ul == "pb:zaps" or ul.startswith("pb:zaps?"):
            lang = "en" if "lang=en" in ul else (self.app._effective_lang() or "fr")
            self._internal_uri = "pb://zaps"
            q = {}
            try:
                from urllib.parse import urlsplit, parse_qs
                raw = parse_qs(urlsplit(u).query, keep_blank_values=True)
                for k in ('ok','msg'):
                    if raw.get(k):
                        q[k] = raw[k][0]
            except Exception:
                q = {}
            self.webview.load_html(self.app.render_zaps_page(lang=lang, query=q), None)
            act = self.app._active_identity()      # le profil actif seulement ; les autres, sur demande
            if act is not None and act.id not in (getattr(self.app, '_zap_pub', None) or {}):
                self.app._zaps_check_published(act.id, lang)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul == "pb://welcome" or ul.startswith("pb://welcome?"):
            lang = "en" if "lang=en" in ul else (self.app._effective_lang() or "fr")
            self._internal_uri = "pb://welcome"
            q = {}
            try:
                from urllib.parse import urlsplit, parse_qs
                raw = parse_qs(urlsplit(u).query, keep_blank_values=True)
                for k in ('ok', 'msg'):
                    if raw.get(k):
                        q[k] = raw[k][0]
            except Exception:
                q = {}
            self.webview.load_html(self.app.render_welcome_page(lang=lang, query=q), None)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul == "pb://play":
            self._internal_uri = "pb://play"
            self.webview.load_html(self.app.render_play_page(), None)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul.startswith("pb://play/"):
            game = ul[len("pb://play/"):]
            if game.strip('/').lower() in ('chess', 'echecs'):
                self._internal_uri = ""
                self.webview.load_uri("https://proappli.com/_play/chess/")
                GLib.idle_add(self.app.sync_url_entry, self)
                return
            html = self.app.render_local_game_page(game)
            if html:
                self._internal_uri = "pb://play/" + game
                self.webview.load_html(html, None)
                GLib.idle_add(self.app.sync_url_entry, self)
                return
        if ul == "pb://mail" or ul.startswith("pb://mail?"):
            self._internal_uri = "pb://mail"
            # Page locale : aucune connexion réseau sauf action explicite (refresh / message complet / suppression).
            mq = self.app._mail_parse_query(u)
            if mq.get("refresh") or (mq.get("full") and mq.get("read")) or (mq.get("delete") == "1" and mq.get("read")):
                kind = "refresh"
                if mq.get("full") and mq.get("read"):
                    kind = "full"
                if mq.get("delete") == "1" and mq.get("read"):
                    kind = "delete"
                self.webview.load_html(self.app.render_mail_page(mq, loading=True), None)
                self.app.load_mail_async(self, kind, mq)
            else:
                self.webview.load_html(self.app.render_mail_page(mq), None)
            GLib.idle_add(self.app.sync_url_entry, self)
            GLib.idle_add(self.app._refresh_sidebar)
            return
        if ul.startswith("pb://action/"):
            self.app.handle_home_action(u)
            return
        self._internal_uri = ""
        self.webview.load_uri(u)

    @property
    def uri(self) -> str:
        real = self.webview.get_uri() or ""
        if real.startswith('pb-pdf://'):
            return self.app.pdf_display_uri(real)
        if real in ('pb://tv', 'pb://videos', 'pb://music') and self._internal_uri.startswith('pb://'):
            return self._internal_uri       # pages chargées avec leur propre adresse (vidéo hls.js)
        if real and not real.startswith('about:'):
            self._internal_uri = ""
            return real
        if self._internal_uri.startswith('pb://text?'):
            return self.app.text_source(self._internal_uri) or self._internal_uri
        return self._internal_uri or real

    @property
    def title(self) -> str:
        t = self.webview.get_title() or ""
        if t:
            return t
        if self._internal_uri:
            return self._internal_uri
        return self.uri or "New Tab"

    def apply_content_filter(self, filt):
        try:
            self.content_manager.remove_all_filters()
        except Exception:
            pass
        if filt is not None:
            try:
                self.content_manager.add_filter(filt)
            except Exception:
                pass


def _mark_menu_items(menu):
    """Marque tous les éléments (y compris sous-menus) pour un style lisible dans tous les thèmes."""
    try:
        for item in menu.get_children():
            if isinstance(item, Gtk.MenuItem):
                try:
                    item.get_style_context().add_class('pb-menu-item')
                except Exception:
                    pass
                sub = item.get_submenu()
                if sub is not None:
                    _mark_menu_items(sub)
    except Exception:
        pass


def _popup_menu(menu, widget=None):
    try:
        _mark_menu_items(menu)
        menu.show_all()
        ev = Gtk.get_current_event()
        by_keyboard = ev is None or ev.type in (Gdk.EventType.KEY_PRESS, Gdk.EventType.KEY_RELEASE)
        if widget is not None:
            menu.popup_at_widget(widget, Gdk.Gravity.SOUTH, Gdk.Gravity.NORTH_WEST, None)
        else:
            menu.popup_at_pointer(None)
        if by_keyboard:   # au clavier : le premier élément est annoncé par le lecteur d'écran
            menu.select_first(False)
    except Exception:
        try:
            menu.popup(None, None, None, None, 3, Gtk.get_current_event_time())
        except Exception:
            pass


class AskPanel:
    """Vue web du carnet IA, dans la barre latérale. Ses liens s'ouvrent dans un onglet ; ses actions portent le jeton secret."""

    def __init__(self, app: "PrivateBrowser"):
        self.app = app
        self.view = WebKit2.WebView.new_with_context(app.web_context)
        s = self.view.get_settings()
        s.set_enable_developer_extras(False)
        s.set_javascript_can_access_clipboard(False)
        app._apply_text_settings(s)
        self.view.connect('decide-policy', self._policy)
        self.view.connect('context-menu', lambda *_a: False)
        self.view.connect('mouse-target-changed', lambda _v, hit, _m: app.show_link(hit.get_link_uri() if hit.context_is_link() else ''))
        self.view.connect('leave-notify-event', lambda *_a: app.show_link('') or False)
        self.box = Gtk.ScrolledWindow()
        self.box.add(self.view)
        self.box.show_all()
        app.sidebar_stack.add_named(self.box, 'ai')

    def _policy(self, _view, decision, kind):
        if kind not in (WebKit2.PolicyDecisionType.NAVIGATION_ACTION, WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION):
            return False
        url = decision.get_navigation_action().get_request().get_uri() or ''
        if url in ('', 'about:blank'):
            return False
        decision.ignore()
        if url.startswith(PB_SIGNED_PREFIX):
            GLib.idle_add(lambda: self.app.handle_home_action(url) and False)
        elif url.startswith(('http://', 'https://', 'pb://')) and not url.startswith(PB_ACTION_PREFIX):
            GLib.idle_add(lambda: self.app.open_url_in_new_tab(url) and False)
        return True

    def visible(self) -> bool:
        return getattr(self.app, '_sidebar_mode', '') == 'ai' and self.app.sidebar.get_visible()

    def load_html(self, html: str) -> None:
        self.view.load_html(pb_sign_internal_html(html), None)

    def run_javascript(self, js: str) -> None:
        self.view.run_javascript(js, None, None, None)

    def focus(self) -> None:
        self.view.grab_focus()


def blossom_upload_file(server, path, sk, pk):
    """Envoi Blossom ; le lien est gardé dans pb://files?links=1."""
    res = blossom.upload_file(server, path, sk, pk)
    if res.ok and res.url:
        name = Path(path).name
        name = {'pb_dm_': L('Image (message privé)'), 'pb_forum_': 'Image (forum)', 'pb_share_': L('Image partagée')}.get(name[:name.rfind('_') + 1], name)
        try:
            blossom.remember(BASE_DIR, [{'url': res.url, 'name': name, 'size': res.size, 'ts': int(time.time()), 'pk': pk}])
        except OSError as e:
            print('blossom list:', repr(e))
    return res


class PrivateBrowser(TvMixin, MediaMixin, PodcastsMixin, SocialMixin, LinksMixin, ImagesMixin, NewsSearchMixin, ShareMixin, StudyMixin, StudioMixin, AskMixin, FilesMixin, BooksMixin, TextViewMixin, PasswordsMixin, DownloadsMixin, UpdatesMixin, PdfViewMixin, Gtk.Window):
    def _effective_lang(self):
        lang = (getattr(self.settings, 'language', 'auto') or 'auto').strip().lower()
        if lang == 'auto':
            lang = detect_lang()
        return i18n.use(lang if lang in i18n.languages() else normalize_lang(lang))         # « fr » ou « en » ; une autre langue se pose sur l'anglais

    def _is_mail_context(self):
        try:
            tab = self.current_tab()
            uri = (getattr(tab, '_internal_uri', '') or getattr(tab, 'uri', '') or '')
            return uri.startswith('pb://mail')
        except Exception:
            return False

    def _mail_sidebar_account(self):
        try:
            mail = self._mail()
            q = self._mail_parse_query((getattr(self.current_tab(), '_internal_uri', '') or getattr(self.current_tab(), 'uri', '') or ''))
            account, accounts = self._mail_account(q.get('account', ''))
            return account, accounts
        except Exception:
            return None, []

    def _refresh_mail_sidebar(self):
        lb = getattr(self, 'mail_folder_listbox', None)
        boxwrap = getattr(self, 'mail_sidebar_box', None)
        if lb is None:
            return
        for row in list(lb.get_children()):
            lb.remove(row)
        if not self._is_mail_context():
            if boxwrap is not None:
                boxwrap.hide()
            return
        if boxwrap is not None:
            boxwrap.show_all()
        account, _accounts = self._mail_sidebar_account()
        if account is None:
            row = Gtk.ListBoxRow(); row.add(Gtk.Label(label=L('Aucun compte mail'), xalign=0)); lb.add(row); lb.show_all(); return
        folders = []
        try:
            st = (getattr(self, 'mail_status', {}) or {}).get(account.id, {})
            folders = st.get('folders') or []
        except Exception:
            folders = []
        if not folders:
            folders = ['INBOX']
        for name in folders:
            row = Gtk.ListBoxRow()
            row._pb_mail_folder = name
            row._pb_mail_account = account.id
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            icon = '📥' if name.upper() == 'INBOX' else ('📤' if 'sent' in name.lower() or 'envoy' in name.lower() else ('🗑️' if 'trash' in name.lower() or 'corbeille' in name.lower() or 'deleted' in name.lower() or 'supprim' in name.lower() else ('📨' if 'spam' in name.lower() or 'junk' in name.lower() or 'indesirable' in name.lower() else ('📝' if 'draft' in name.lower() or 'brouillon' in name.lower() else '📁'))))
            box.pack_start(Gtk.Label(label=icon, xalign=0), False, False, 0)
            box.pack_start(Gtk.Label(label=name, xalign=0, ellipsize=3), True, True, 0)
            row.add(box)
            lb.add(row)
        lb.show_all()

    def _on_mail_folder_activated(self, _listbox, row):
        folder = getattr(row, '_pb_mail_folder', '') or ''
        account_id = getattr(row, '_pb_mail_account', '') or ''
        if not folder:
            return
        # For now only INBOX is fully supported by cache/UI; still open mail page for selected account.
        # Keep action explicit: selecting a folder just opens mail page (INBOX content) and stores selection.
        try:
            st = self.mail_status.setdefault(account_id, {})
            st['selected_folder'] = folder
        except Exception:
            pass
        self.open_url('pb://mail?account=' + quote(str(account_id or ''), safe=''))

    def _mail_refresh_folders_async(self):
        mail = self._mail()
        account, _accounts = self._mail_sidebar_account()
        if account is None:
            return
        tab = self.current_tab()
        def work():
            ok = False
            msg = ''
            folders = []
            try:
                password = mail.get_secret(self.base_dir, account.id)
                if not password:
                    raise mail.MailError(L("Mot de passe absent pour ce compte."))
                folders = mail.list_folders(account, password)
                ok = True
                msg = ''
            except Exception as e:
                msg = str(e)
            def done():
                st = self.mail_status.setdefault(account.id, {})
                if ok:
                    st['folders'] = folders
                    st['folders_loaded_at'] = time.time()
                else:
                    st['message'] = msg
                    st['ok'] = False
                self._refresh_mail_sidebar()
                return False
            GLib.idle_add(done)
        threading.Thread(target=work, daemon=True).start()


    @property
    def ui_lang(self):
        return self._effective_lang()

    def t(self, key, **kwargs):
        return i18n_t(getattr(self, 'settings', None) and self._effective_lang() or 'fr', key, **kwargs)

    def _play_prefs_path(self):
        return self.base_dir / "profiles" / "default" / "play.json"

    def _load_play_prefs(self) -> dict:
        path = self._play_prefs_path()
        try:
            if path.exists():
                data = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    data.setdefault("hidden_games", [])
                    data.setdefault("hidden_quiz", [])
                    data.setdefault("hidden_crosswords", [])
                    data.setdefault("custom_games", [])
                    return data
        except Exception:
            pass
        return {"hidden_games": [], "hidden_quiz": [], "hidden_crosswords": [], "custom_games": []}

    def _save_play_prefs(self, prefs: dict) -> None:
        path = self._play_prefs_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(prefs, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    def _play_hide(self, kind: str, url: str) -> None:
        url = (url or "").strip()
        if not url:
            return
        prefs = self._load_play_prefs()
        key = {"game": "hidden_games", "quiz": "hidden_quiz", "crossword": "hidden_crosswords"}.get(kind)
        if not key:
            return
        items = prefs.get(key) or []
        if url not in items:
            items.append(url)
        prefs[key] = items
        self._save_play_prefs(prefs)

    def _play_reset(self) -> None:
        prefs = self._load_play_prefs()
        prefs["hidden_games"] = []
        prefs["hidden_quiz"] = []
        prefs["hidden_crosswords"] = []
        # keep custom games; they can be hidden/removed individually
        self._save_play_prefs(prefs)

    def _play_add_game(self, name: str, url: str) -> None:
        name = (name or "").strip()
        url = (url or "").strip()
        if not url:
            return
        if not url.startswith(("http://", "https://", "pb://")):
            url = "https://" + url
        if not name:
            name = url
        prefs = self._load_play_prefs()
        custom = prefs.get("custom_games") or []
        # avoid duplicates by URL
        if not any((g.get("url") or "") == url for g in custom):
            custom.append({"name": name, "url": url})
        prefs["custom_games"] = custom
        # if it was hidden before, unhide
        prefs["hidden_games"] = [u for u in (prefs.get("hidden_games") or []) if u != url]
        self._save_play_prefs(prefs)

    def _play_remove_custom_game(self, url: str) -> None:
        url = (url or "").strip()
        if not url:
            return
        prefs = self._load_play_prefs()
        prefs["custom_games"] = [g for g in (prefs.get("custom_games") or []) if (g.get("url") or "") != url]
        prefs["hidden_games"] = [u for u in (prefs.get("hidden_games") or []) if u != url]
        self._save_play_prefs(prefs)

    # --- Nostr forum prefs (local) ---
    def _forum_prefs_path(self):
        return self.base_dir / "profiles" / "default" / "forum_prefs.json"

    def _load_forum_prefs(self) -> dict:
        path = self._forum_prefs_path()
        data = {"channels": ["nostrfr"], "follows": []}
        try:
            if path.exists():
                raw = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    data.update({k: raw.get(k) for k in ("channels", "follows") if k in raw})
        except Exception:
            pass
        chans = []
        for c in (data.get('channels') or []):
            c = str(c or '').strip().lstrip('#').lower()
            if c and c not in chans:
                chans.append(c)
        if not chans:
            chans = ['nostrfr']
        follows = []
        try:
            from core import follows as _follows
            follows = _follows.list_follows(self.base_dir)
        except Exception:
            follows = []
        return {"channels": chans[:100], "follows": follows[:500]}

    def _save_forum_prefs(self, prefs: dict) -> None:
        path = self._forum_prefs_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"channels": [str(c) for c in (prefs.get('channels') or []) if str(c).strip()]}
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    def _forum_add_channel(self, channel: str) -> dict:
        prefs = self._load_forum_prefs()
        c = (channel or '').strip().lstrip('#').lower()
        if c and c not in prefs['channels']:
            prefs['channels'].append(c)
        self._save_forum_prefs(prefs)
        return prefs

    def _forum_remove_channel(self, channel: str) -> dict:
        prefs = self._load_forum_prefs()
        c = (channel or '').strip().lstrip('#').lower()
        prefs['channels'] = [x for x in prefs['channels'] if x != c] or ['nostrfr']
        self._save_forum_prefs(prefs)
        return prefs

    def _forum_add_follow(self, pubkey: str, label: str = '') -> dict:
        pk = str(pubkey or '').strip()
        try:
            from core.nostr_client import normalize_pubkey
            pk = normalize_pubkey(pk)
        except Exception:
            pk = pk.lower()
        try:
            from core import follows as fl
            fl.add_follow(self.base_dir, pk, label=label)
        except Exception:
            pass
        return self._load_forum_prefs()

    def _forum_remove_follow(self, pubkey: str) -> dict:
        pk = str(pubkey or '').strip().lower()
        try:
            from core import follows as fl
            fl.remove_follow(self.base_dir, pk)
        except Exception:
            pass
        return self._load_forum_prefs()

    # --- Nostr DM / Forums (MVP) ---
    NOSTR_QUERY_KEYS = ("peer", "compose", "to", "msg", "text", "channel", "refresh", "sent", "error", "ok", "attach_url", "attach_wait")

    def _nostr_parse_query(self, url):
        try:
            from urllib.parse import urlsplit, parse_qs
            parts = urlsplit(url)
            raw = parse_qs(parts.query, keep_blank_values=True)
            q = {}
            for key in self.NOSTR_QUERY_KEYS:
                values = raw.get(key)
                if values:
                    q[key] = values[0]
        except Exception:
            return {}
        return {k: v for k, v in q.items() if k in self.NOSTR_QUERY_KEYS}

    def _nostr_ctx(self):
        from core import nostr_client
        ident = self._active_identity()
        keys = {"npub": "", "nsec": "", "privhex": "", "pubhex": ""}
        if ident:
            try:
                from core.nostr import ensure_real_nostr_keys, save_identity_store, unlock_identity, upsert_identity
                if ident.nsec_locked and not unlock_identity(self.base_dir, ident):
                    try:        # lecture seule, sans jamais créer une autre clé
                        keys = nostr_client.ensure_keys_for_identity(ident.npub, '') if ident.npub else keys
                    except Exception:
                        pass
                    return nostr_client, ident, keys
                ensure_real_nostr_keys(ident)
                # validate stored keys before using; a broken placeholder/malformed npub must not break DM/forums
                npub0 = getattr(ident, 'npub', '') or ''
                nsec0 = getattr(ident, 'nsec', '') or ''
                try:
                    keys = nostr_client.ensure_keys_for_identity(npub0, nsec0)
                except Exception:
                    # recover by regenerating/repairing from nsec if possible, else fresh local key
                    keys = nostr_client.ensure_keys_for_identity('', nsec0)
                if keys.get('npub') != (ident.npub or '') or keys.get('nsec') != (ident.nsec or ''):
                    ident.npub, ident.nsec = keys.get('npub',''), keys.get('nsec','')
                    try:
                        upsert_identity(self.identity_store, ident)
                        save_identity_store(self.base_dir, self.identity_store)
                    except Exception:
                        pass
            except Exception:
                # last-resort: generate local key so UI still works
                try:
                    keys = nostr_client.ensure_keys_for_identity('', '')
                except Exception:
                    keys = {"npub": "", "nsec": "", "privhex": "", "pubhex": ""}
        return nostr_client, ident, keys

    def _nostr_set_status(self, kind, ok, message):
        if not hasattr(self, 'nostr_status'):
            self.nostr_status = {}
        self.nostr_status[kind] = {"ok": bool(ok), "message": str(message or ''), "at": time.time()}

    def _nostr_refresh_dm_async(self, peer=''):
        tab = self.current_tab()
        def work():
            ok=False; msg=''
            try:
                nc, ident, keys = self._nostr_ctx()
                if not keys.get('privhex') or not keys.get('pubhex'):
                    raise RuntimeError(L('Aucune clé Nostr active'))
                res = nc.sync_dms(self.base_dir, keys['privhex'], keys['pubhex'], limit=100)
                ok=True
                msg = L(f"DM synchronisés ({res.get('count',0)} événements).")
            except Exception as e:
                msg = str(e)
            def done():
                self._nostr_set_status('dm', ok, msg)
                try:
                    if tab and getattr(tab, '_internal_uri','').startswith('pb://dm'):
                        tab.webview.load_html(self.render_dm_page(query={'peer':peer}), None)
                except Exception:
                    pass
                return False
            GLib.idle_add(done)
        threading.Thread(target=work, daemon=True).start()

    def _nostr_send_dm_async(self, to_value, text, peer=''):
        tab = self.current_tab()
        def work():
            ok=False; msg=''
            try:
                nc, ident, keys = self._nostr_ctx()
                if not keys.get('privhex') or not keys.get('pubhex'):
                    raise RuntimeError(L('Aucune clé Nostr active'))
                res = nc.send_dm(self.base_dir, keys['privhex'], keys['pubhex'], to_value, text)
                oks = [r for r in (res.get('results') or []) if r.get('ok')]
                if oks:
                    ok=True
                    msg = L(f"Message envoyé ({len(oks)} relais).")
                else:
                    reasons = '; '.join(str(r.get('reason') or r.get('url')) for r in (res.get('results') or [])[:3])
                    msg = L("Échec d'envoi. ") + (reasons or '')
            except Exception as e:
                msg = str(e)
            def done():
                self._nostr_set_status('dm', ok, msg)
                try:
                    if tab and getattr(tab, '_internal_uri','').startswith('pb://dm'):
                        q = {'peer': (peer or to_value or '')}
                        tab.webview.load_html(self.render_dm_page(query=q), None)
                except Exception:
                    pass
                return False
            GLib.idle_add(done)
        threading.Thread(target=work, daemon=True).start()

    def _dm_zap_dialog(self, peer_value):
        from core import nostr_client as nc
        peer = str(peer_value or '').strip().lower()
        if peer.startswith('npub'):
            try:
                from core.nostr_nip import pubhex_from_npub
                peer = pubhex_from_npub(peer)
            except Exception:
                self._message("Zap", L("Identifiant Nostr invalide."))
                return
        if len(peer) != 64:
            self._message("Zap", L("Contact invalide pour un zap."))
            return
        try:
            prof = nc.get_profiles(self.base_dir, [peer]).get(peer, {}) or {}
            name = (prof.get('display_name') or prof.get('name') or '').strip() or (peer[:12] + '…')
            lud16 = nc.get_profile_lud16(self.base_dir, peer)
        except Exception:
            name = peer[:12] + '…'
            lud16 = ''
        if not lud16:
            self._message("Zap", L("Ce contact n'a pas d'adresse Lightning publique (lud16) dans son profil Nostr. Demandez-lui de publier son profil avec une adresse Lightning."))
            return
        try:
            _nc, ident, keys = self._nostr_ctx()
        except Exception:
            keys = {}
        if not (keys or {}).get('privhex'):
            self._message("Zap", L("Aucune clé privée Nostr active : impossible de signer le zap."))
            return

        dialog = Gtk.Dialog(title="Zapper " + name, transient_for=self, flags=0)
        dialog.add_button(L("Annuler"), Gtk.ResponseType.CANCEL)
        dialog.add_button(L("Demander la facture"), Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(10)
        box.set_spacing(8)
        info = Gtk.Label(label=(
            L(f"Destinataire : {name}\n"
            f"Adresse Lightning : {lud16}\n\n"
            "Choisissez le montant. Le wallet du destinataire va générer une facture, "
            "et vous la paierez avec votre wallet (Blink, Wallet of Satoshi, Phoenix…).")
        ))
        info.set_xalign(0)
        info.set_line_wrap(True)
        box.pack_start(info, False, False, 0)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row.pack_start(Gtk.Label(label=L("Montant (sats)")), False, False, 0)
        spin = Gtk.SpinButton.new_with_range(1, 1_000_000, 1)
        spin.set_value(21)
        row.pack_start(spin, False, False, 0)
        box.pack_start(row, False, False, 0)
        comment = Gtk.Entry()
        comment.set_placeholder_text(L("Commentaire (optionnel)"))
        box.pack_start(comment, False, False, 0)
        dialog.show_all()
        resp = dialog.run()
        amount = int(spin.get_value_as_int())
        text = comment.get_text().strip()
        dialog.destroy()
        if resp != Gtk.ResponseType.OK:
            return
        self._dm_zap_prepare_async(peer, lud16, amount, text, name, keys)

    def _dm_zap_prepare_async(self, peer, lud16, amount, comment, name, keys):
        def work():
            try:
                from core import zaps
                res = zaps.prepare_zap(
                    lud16,
                    (keys or {}).get('privhex', ''),
                    (keys or {}).get('pubhex', ''),
                    peer,
                    amount,
                    comment or '',
                )
                GLib.idle_add(lambda r=res: self._show_zap_invoice_dialog(r, name))
            except Exception as e:
                GLib.idle_add(lambda err=str(e): self._message("Zap", err))
        threading.Thread(target=work, daemon=True).start()

    def _show_zap_invoice_dialog(self, res, name):
        pr = str((res or {}).get('invoice') or '')
        if not pr:
            self._message("Zap", L("Aucune facture reçue."))
            return
        amount = int((res or {}).get('amount_sats') or 0)
        lud16 = str((res or {}).get('lud16') or '')
        dialog = Gtk.Dialog(title=L("Facture de zap"), transient_for=self, flags=0)
        dialog.add_button(L("Fermer"), Gtk.ResponseType.CLOSE)
        dialog.add_button(L("Copier la facture"), 100)
        box = dialog.get_content_area()
        box.set_border_width(10)
        box.set_spacing(8)
        info = Gtk.Label(label=(
            L(f"Facture de {amount} sats générée par le wallet de {name}\n"
            f"Adresse : {lud16}\n\n"
            "Payez cette facture avec votre wallet (Blink, Wallet of Satoshi, Phoenix…), "
            "en scannant le QR ou en copiant la facture. Le zap sera publié après paiement.")
        ))
        info.set_xalign(0)
        info.set_line_wrap(True)
        box.pack_start(info, False, False, 0)
        try:
            import qrcode
            from io import BytesIO
            img = qrcode.make(pr)
            buf = BytesIO()
            img.save(buf, format='PNG')
            data = buf.getvalue()
            loader = GdkPixbuf.PixbufLoader.new()
            loader.write(data)
            loader.close()
            pix = loader.get_pixbuf()
            if pix:
                max_side = 300
                w, h = pix.get_width(), pix.get_height()
                if w > max_side or h > max_side:
                    ratio = min(max_side / float(w), max_side / float(h))
                    pix = pix.scale_simple(
                        max(1, int(w * ratio)),
                        max(1, int(h * ratio)),
                        GdkPixbuf.InterpType.BILINEAR,
                    )
                image = Gtk.Image.new_from_pixbuf(pix)
                image.set_pixel_size(max_side)
                box.pack_start(image, False, False, 0)
        except Exception:
            pass
        entry = Gtk.Entry()
        entry.set_text(pr)
        entry.set_editable(False)
        entry.set_width_chars(56)
        box.pack_start(entry, False, False, 0)
        dialog.show_all()
        while True:
            r = dialog.run()
            if r == 100:
                try:
                    cb = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
                    cb.set_text(pr, -1)
                    cb.store()
                except Exception:
                    pass
                continue
            break
        dialog.destroy()

    def _forum_attach_image(self, channel: str = 'nostrfr'):
        chooser = Gtk.FileChooserDialog(title=L("Joindre une image (max 300px)"), parent=self, action=Gtk.FileChooserAction.OPEN)
        chooser.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
        f = Gtk.FileFilter()
        f.set_name(L("Images"))
        for m in ("image/png", "image/jpeg", "image/gif", "image/webp"):
            f.add_mime_type(m)
        chooser.add_filter(f)
        r = chooser.run()
        filename = chooser.get_filename()
        chooser.destroy()
        if r != Gtk.ResponseType.OK or not filename:
            return
        try:
            from PIL import Image
            img = Image.open(filename)
            img.thumbnail((300, 300))
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGB")
            import tempfile
            import hashlib
            out = Path(tempfile.gettempdir()) / ("pb_forum_" + hashlib.sha256((filename + str(time.time())).encode("utf-8")).hexdigest()[:12] + ".png")
            img.save(out, format="PNG")
        except Exception as e:
            self._message("Image", L(f"Impossible de préparer l’image : {e}"))
            return
        server = getattr(self.settings, 'blossom_server_url', '') or 'https://blossom.primal.net'
        try:
            _nc, _ident, keys = self._nostr_ctx()
        except Exception:
            keys = {}
        sk = str((keys or {}).get('privhex') or '')
        pk = str((keys or {}).get('pubhex') or '')
        self.open_url('pb://forums?channel=' + quote(channel or 'nostrfr', safe='') + '&attach_wait=1')
        def work():
            res = blossom_upload_file(server, out, sk, pk)
            def done():
                if getattr(res, 'ok', False) and getattr(res, 'url', ''):
                    self.open_url('pb://forums?channel=' + quote(channel or 'nostrfr', safe='') +
                                  '&attach_url=' + quote(res.url, safe=''))
                else:
                    self._message("Blossom", getattr(res, 'message', 'Échec de l’envoi.'))
                return False
            GLib.idle_add(done)
        threading.Thread(target=work, daemon=True).start()

    def _dm_attach_image(self, peer: str = ''):
        peer = (peer or '').strip()
        chooser = Gtk.FileChooserDialog(title=L("Joindre une image au message (max 300px)"), parent=self, action=Gtk.FileChooserAction.OPEN)
        chooser.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
        f = Gtk.FileFilter()
        f.set_name(L("Images"))
        for m in ("image/png", "image/jpeg", "image/gif", "image/webp"):
            f.add_mime_type(m)
        chooser.add_filter(f)
        r = chooser.run()
        filename = chooser.get_filename()
        chooser.destroy()
        if r != Gtk.ResponseType.OK or not filename:
            return
        try:
            from PIL import Image
            img = Image.open(filename)
            img.thumbnail((300, 300))
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGB")
            import tempfile
            import hashlib
            out = Path(tempfile.gettempdir()) / ("pb_dm_" + hashlib.sha256((filename + str(time.time())).encode("utf-8")).hexdigest()[:12] + ".png")
            img.save(out, format="PNG")
        except Exception as e:
            self._message("Image", L(f"Impossible de préparer l’image : {e}"))
            return
        server = getattr(self.settings, 'blossom_server_url', '') or 'https://blossom.primal.net'
        try:
            _nc, _ident, keys = self._nostr_ctx()
        except Exception:
            keys = {}
        sk = str((keys or {}).get('privhex') or '')
        pk = str((keys or {}).get('pubhex') or '')
        self.open_url('pb://dm?peer=' + quote(peer, safe='') + '&attach_wait=1')
        def work():
            res = blossom_upload_file(server, out, sk, pk)
            def done():
                if getattr(res, 'ok', False) and getattr(res, 'url', ''):
                    self.open_url('pb://dm?peer=' + quote(peer, safe='') + '&attach_url=' + quote(res.url, safe=''))
                else:
                    self._message("Blossom", getattr(res, 'message', 'Échec de l’envoi.'))
                return False
            GLib.idle_add(done)
        threading.Thread(target=work, daemon=True).start()

    def _nostr_refresh_forums_async(self, channel='public'):
        tab = self.current_tab()
        def work():
            ok=False; msg=''
            try:
                nc, ident, keys = self._nostr_ctx()
                res = nc.sync_forum_posts(self.base_dir, channel=channel or 'public', limit=100)
                ok=True
                msg = L(f"Forum synchronisé ({res.get('count',0)} événements).")
            except Exception as e:
                msg = str(e)
            def done():
                self._nostr_set_status('forums', ok, msg)
                try:
                    if tab and getattr(tab, '_internal_uri','').startswith('pb://feed'):
                        tab.webview.load_html(self.render_feed_unified(query={'mode': 'forums', 'channel':channel or 'public'}), None)
                except Exception:
                    pass
                return False
            GLib.idle_add(done)
        threading.Thread(target=work, daemon=True).start()

    def _ads_cache_empty(self) -> bool:
        try:
            from core import nostr_listings as nl
            return nl.count_listings(self.base_dir) == 0
        except Exception:
            return True

    def _ads_reload(self, query=None, loading=False):
        tab = self.current_tab()
        if not tab:
            return
        try:
            tab._internal_uri = 'pb://feed'
            tab.webview.load_html(self.render_feed_unified(query=dict(query or {}, mode='ads'), loading=loading), None)
        except Exception:
            pass

    def _nostr_refresh_ads_async(self, query=None):
        q = {k: v for k, v in dict(query or {}).items() if k != 'refresh'}

        def work():
            ok = False
            msg = ''
            try:
                from core import nostr_listings as nl
                if q.get('near'):
                    prefs = nl.load_ads_prefs(self.base_dir)
                    lat = float(prefs.get('my_lat'))
                    lon = float(prefs.get('my_lon'))
                    radius = float(q.get('radius') or prefs.get('radius_km') or 10)
                    res = nl.sync_near(self.base_dir, lat, lon, radius_km=radius)
                    nearby = len(nl.list_listings(
                        self.base_dir, near=(lat, lon), radius_km=radius, sort='distance', limit=1000
                    ))
                    ok = True
                    msg = (
                        L(f"Annonces à proximité synchronisées ({res.get('count', 0)} événements, "
                        f"{nearby} à moins de {int(radius)} km).")
                    )
                else:
                    res = nl.sync_listings(self.base_dir, limit=150)
                    ok = True
                    msg = (
                        L(f"Annonces synchronisées ({res.get('count', 0)} événements, "
                        f"{nl.count_listings(self.base_dir)} en cache).")
                    )
            except Exception as e:
                msg = str(e)

            def done():
                self._nostr_set_status('ads', ok, msg)
                self._ads_reload(q)
                return False
            GLib.idle_add(done)
        threading.Thread(target=work, daemon=True).start()

    def _feed_needs_sync(self, q=None) -> bool:
        try:
            from core import nostr_feed as nf
            from core import follows as fl
            mode = str((q or {}).get('mode') or '').strip().lower()
            if mode == 'ads':
                return False
            if mode == 'articles':
                return nf.count_events(self.base_dir, [nf.KIND_ARTICLE]) == 0
            if mode == 'following' or (not mode and fl.count(self.base_dir)):
                authors = fl.list_pubkeys(self.base_dir)
                if not authors:
                    return False
                return len(nf.list_events(self.base_dir, authors=authors, limit=1)) == 0
            return nf.count_events(self.base_dir) == 0
        except Exception:
            return False

    def _feed_reload(self, query=None, loading: bool = False):
        tab = self.current_tab()
        if not tab:
            return
        try:
            tab._internal_uri = 'pb://feed'
            tab.webview.load_html(self.render_feed_unified(query=dict(query or {}), loading=loading), None)
        except Exception:
            pass

    def _nostr_refresh_feed_async(self, query=None):
        q = {k: v for k, v in dict(query or {}).items() if k != 'refresh'}
        mode = str(q.get('mode') or '').strip().lower()
        tag = str(q.get('tag') or '').strip()

        def work():
            ok = False
            msg = ''
            try:
                from core import nostr_feed as nf
                from core import follows as fl
                if mode == 'following' or (not mode and fl.count(self.base_dir)):
                    authors = fl.list_pubkeys(self.base_dir)
                    if not authors:
                        raise RuntimeError(L('Vous ne suivez aucun compte pour le moment.'))
                    res = nf.sync_following(self.base_dir, authors, limit=200)
                    msg = L(f"Fil des abonnements synchronisé ({res.get('count', 0)} événements).")
                elif mode == 'articles':
                    res = nf.sync_articles(self.base_dir, limit=60)
                    msg = L(f"Articles synchronisés ({res.get('count', 0)} événements).")
                else:
                    res = nf.sync_discover(self.base_dir, limit=150, tag=tag)
                    msg = L(f"Fil public synchronisé ({res.get('count', 0)} événements).")
                ok = True
            except Exception as e:
                msg = str(e)

            def done():
                self._nostr_set_status('feed', ok, msg)
                self._feed_reload(q)
                return False
            GLib.idle_add(done)
        threading.Thread(target=work, daemon=True).start()

    def _ads_locate_async(self, next_url: str, mode: str = 'geoclue'):
        """Géolocalisation (GeoClue, ou IP en repli explicite) puis retour à next_url."""
        def work():
            ok = False
            msg = ''
            try:
                from core import place
                pos = place.resolve(self.base_dir, mode=mode)
                prefs = place.apply(self.base_dir, pos, mode=mode)
                from core import nostr_listings as nl
                nl.save_ads_prefs(self.base_dir, prefs)
                ok = True
                acc = float(pos.get('accuracy') or 0)
                if acc >= 1000:
                    acc_txt = f"±{int(round(acc / 1000))} km"
                else:
                    acc_txt = f"±{int(round(acc))} m"
                place_txt = str(pos.get('place') or '')
                if mode == 'weather':
                    msg = L(f"Position basée sur votre ville météo ({place_txt or 'ville'}, {acc_txt}).")
                elif mode == 'ip':
                    msg = L(f"Position approximative enregistrée ({place_txt or 'via IP'}, {acc_txt}, service IP).")
                else:
                    msg = L(f"Position enregistrée localement ({acc_txt}).")
            except Exception as e:
                msg = str(e)
                if mode == 'geoclue':
                    msg += L(" Essayez « Ma ville météo », « Pays via IP » ou la saisie manuelle.")
                elif mode == 'ip':
                    msg += L(" Vous pouvez utiliser votre ville météo ou la saisie manuelle.")

            def done():
                self._nostr_set_status('ads', ok, msg)
                target = next_url if ok else 'pb://ads'
                sep = '&' if '?' in target else '?'
                self.open_url(target + sep + 'ok=' + ('1' if ok else '0') + '&msg=' + quote(msg, safe=''))
                return False
            GLib.idle_add(done)
        threading.Thread(target=work, daemon=True).start()

    def _nostr_publish_listing_async(self, fields, query=None):
        q = {k: v for k, v in dict(query or {}).items() if k != 'refresh'}

        def work():
            ok = False
            msg = ''
            try:
                from core import nostr_listings as nl
                nc, ident, keys = self._nostr_ctx()
                if not keys.get('privhex') or not keys.get('pubhex'):
                    raise RuntimeError(L('Aucune clé Nostr active'))
                res = nl.publish_listing(self.base_dir, keys['privhex'], keys['pubhex'], fields)
                oks = [r for r in (res.get('results') or []) if r.get('ok')]
                ok = bool(oks)
                if ok:
                    msg = L(f"Annonce publiée ({len(oks)} relais).")
                else:
                    reasons = '; '.join(str(r.get('reason') or r.get('url')) for r in (res.get('results') or [])[:3])
                    msg = L("Échec de publication. ") + (reasons or '')
            except Exception as e:
                msg = str(e)

            def done():
                self._nostr_set_status('ads', ok, msg)
                self._ads_reload(q)
                return False
            GLib.idle_add(done)
        threading.Thread(target=work, daemon=True).start()

    def _nostr_listing_action_async(self, action, listing_d, status='', query=None):
        """Supprime (kind 5) ou change le statut (active/sold) d'une annonce publiée."""
        q = {k: v for k, v in dict(query or {}).items() if k != 'refresh'}
        d = str(listing_d or '').strip()

        def work():
            ok = False
            msg = ''
            try:
                from core import nostr_listings as nl
                nc, ident, keys = self._nostr_ctx()
                if not keys.get('privhex') or not keys.get('pubhex'):
                    raise RuntimeError(L('Aucune clé Nostr active'))
                listing = nl.get_listing(self.base_dir, keys['pubhex'], d)
                if not listing:
                    raise RuntimeError(L('Annonce introuvable localement (synchronisez d’abord).'))
                if action == 'delete':
                    res = nl.delete_listing(self.base_dir, keys['privhex'], keys['pubhex'], listing)
                else:
                    res = nl.set_listing_status(self.base_dir, keys['privhex'], keys['pubhex'], listing, status or 'active')
                oks = [r for r in (res.get('results') or []) if r.get('ok')]
                ok = bool(oks)
                if action == 'delete':
                    msg = L(f"Annonce supprimée ({len(oks)} relais).") if ok else L("Échec de la suppression.")
                else:
                    msg = (L("Annonce marquée vendue.") if status == 'sold' else L("Annonce réactivée.")) if ok else L("Échec du changement de statut.")
            except Exception as e:
                msg = str(e)

            def done():
                self._nostr_set_status('ads', ok, msg)
                self._ads_reload(q)
                return False
            GLib.idle_add(done)
        threading.Thread(target=work, daemon=True).start()

    def _contact_edit_dialog(self, pubkey: str, hint: str = "") -> bool:
        """Dialogue GTK : surnom + note libre pour un contact Nostr."""
        from core.storage import get_contact_by_pubkey, set_contact_details
        from core import nostr_client as nc
        pk = str(pubkey or "").strip().lower()
        if not pk:
            return False
        contact = get_contact_by_pubkey(self.base_dir, pk) or {}
        prof = {}
        try:
            prof = nc.get_profiles(self.base_dir, [pk]).get(pk, {}) or {}
        except Exception:
            prof = {}
        preset = hint or str(contact.get('nickname') or contact.get('display_name') or '').strip()
        if not preset:
            preset = str(prof.get('display_name') or prof.get('name') or '').strip()
        npub = str(contact.get('nostr_npub') or '').strip()
        if not npub:
            try:
                from core.nostr_nip import nip19_encode
                npub = nip19_encode('npub', bytes.fromhex(pk))
            except Exception:
                npub = ''

        dialog = Gtk.Dialog(title=L("Contact Nostr"), transient_for=self, flags=0)
        dialog.add_button(L("Annuler"), Gtk.ResponseType.CANCEL)
        dialog.add_button(L("Enregistrer"), Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(10)
        box.set_spacing(8)
        grid = Gtk.Grid(column_spacing=8, row_spacing=8)
        name_entry = Gtk.Entry()
        name_entry.set_text(preset)
        name_entry.set_placeholder_text(L("Surnom (ex: Marcel le réparateur)"))
        npub_label = Gtk.Label(label=npub or pk)
        npub_label.set_selectable(True)
        try:
            npub_label.set_ellipsize(3)
        except Exception:
            pass
        note_view = Gtk.TextView()
        note_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        note_view.get_buffer().set_text(str(contact.get('notes') or ''))
        scroller = Gtk.ScrolledWindow()
        scroller.set_min_content_height(110)
        scroller.add(note_view)
        grid.attach(Gtk.Label(label=L("Compte")), 0, 0, 1, 1)
        grid.attach(npub_label, 1, 0, 1, 1)
        grid.attach(Gtk.Label(label=L("Surnom")), 0, 1, 1, 1)
        grid.attach(name_entry, 1, 1, 1, 1)
        box.pack_start(grid, False, False, 0)
        box.pack_start(Gtk.Label(label=L("Note libre (pour vous souvenir qui c’est)")), False, False, 0)
        box.pack_start(scroller, True, True, 0)
        box.pack_start(Gtk.Label(label=L("Tout reste local. Le score de confiance se calcule depuis les données publiques.")), False, False, 0)
        dialog.set_default_size(520, 360)
        dialog.show_all()
        resp = dialog.run()
        name = name_entry.get_text().strip()
        buf = note_view.get_buffer()
        note = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), True).strip()
        dialog.destroy()
        if resp != Gtk.ResponseType.OK:
            return False
        set_contact_details(self.base_dir, pk, nickname=name, notes=note, npub=npub)
        return True

    def _trust_refresh_async(self, pubkeys, limit: int = 25):
        keys = []
        for p in (pubkeys or []):
            p = str(p or "").strip().lower()
            if p and p not in keys:
                keys.append(p)
        keys = keys[:max(1, int(limit or 25))]

        def work():
            from core import trust
            ok = 0
            errors = []
            for pk in keys:
                try:
                    trust.refresh(self.base_dir, pk)
                    ok += 1
                except Exception as e:
                    errors.append(str(e))
            msg = L(f"Scores recalculés ({ok} compte(s)).")
            if errors:
                msg += L(f" {len(errors)} échec(s).")
            tab = self.current_tab()

            def done():
                self._nostr_set_status('contacts', ok > 0, msg)
                try:
                    if tab and getattr(tab, '_internal_uri', '').startswith('pb://contacts'):
                        tab.webview.load_html(self.render_contacts_page(), None)
                except Exception:
                    pass
                return False
            GLib.idle_add(done)
        threading.Thread(target=work, daemon=True).start()

    def _confirm_ip_locate(self) -> bool:
        """Consentement explicite avant d'envoyer l'IP à un service tiers."""
        dlg = Gtk.MessageDialog(
            transient_for=self, flags=0,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.OK_CANCEL,
            text=L("Localiser approximativement par adresse IP ?"),
        )
        dlg.format_secondary_text(
            L("Votre adresse IP sera envoyée à un service tiers (ipwho.is, puis ipinfo.io en secours) "
            "pour obtenir une position approximative (pays / région).\n\n"
            "Vous pouvez aussi utiliser votre ville météo (pb://weather), la géolocalisation système, "
            "ou saisir des coordonnées vous-même. La position obtenue reste stockée localement.")
        )
        resp = dlg.run()
        dlg.destroy()
        return resp == Gtk.ResponseType.OK

    def _nostr_post_forum_async(self, text, channel='public', reply_to='', root_id='', reply_pubkey=''):
        tab = self.current_tab()
        def work():
            ok=False; msg=''
            try:
                nc, ident, keys = self._nostr_ctx()
                if not keys.get('privhex') or not keys.get('pubhex'):
                    raise RuntimeError(L('Aucune clé Nostr active'))
                res = nc.publish_forum_post(self.base_dir, keys['privhex'], keys['pubhex'], text, channel=channel or 'public', reply_to=reply_to, root_id=root_id, reply_pubkey=reply_pubkey)
                oks = [r for r in (res.get('results') or []) if r.get('ok')]
                if oks:
                    ok=True
                    msg = L(f"Message publié ({len(oks)} relais).")
                else:
                    reasons = '; '.join(str(r.get('reason') or r.get('url')) for r in (res.get('results') or [])[:3])
                    msg = L("Échec de publication. ") + (reasons or '')
            except Exception as e:
                msg = str(e)
            def done():
                self._nostr_set_status('forums', ok, msg)
                try:
                    if tab and getattr(tab, '_internal_uri','').startswith('pb://feed'):
                        tab.webview.load_html(self.render_feed_unified(query={'mode': 'forums', 'channel':channel or 'public'}), None)
                except Exception:
                    pass
                return False
            GLib.idle_add(done)
        threading.Thread(target=work, daemon=True).start()

    def _nostr_publish_feed_async(self, kind, text, title='', summary='', image='', reply_to='', reply_pubkey='', root_id='', mode='following'):
        tab = self.current_tab()
        def work():
            ok = False; msg = ''
            try:
                nc, ident, keys = self._nostr_ctx()
                if not keys.get('privhex') or not keys.get('pubhex'):
                    raise RuntimeError(L('Aucune clé Nostr active'))
                if kind == 'article' and not reply_to:
                    res = nc.publish_article(self.base_dir, keys['privhex'], keys['pubhex'], title=title, summary=summary, content=text, image=image)
                else:
                    res = nc.publish_forum_post(self.base_dir, keys['privhex'], keys['pubhex'], text, channel='public', reply_to=reply_to, root_id=root_id, reply_pubkey=reply_pubkey)
                oks = [r for r in (res.get('results') or []) if r.get('ok')]
                ok = bool(oks)
                if ok:
                    msg = (L(f"Article publié ({len(oks)} relais).") if kind == 'article' and not reply_to else L(f"Message publié ({len(oks)} relais)."))
                else:
                    reasons = '; '.join(str(r.get('reason') or r.get('url')) for r in (res.get('results') or [])[:3])
                    msg = L("Échec de publication. ") + (reasons or '')
            except Exception as e:
                msg = str(e)
            def done():
                self._nostr_set_status('feed', ok, msg)
                try:
                    if tab and getattr(tab, '_internal_uri', '').startswith('pb://feed'):
                        q = {'mode': ('forums' if reply_to else mode), 'ok': '1' if ok else '0', 'msg': msg}
                        tab.webview.load_html(self.render_feed_unified(query=q), None)
                except Exception:
                    pass
                return False
            GLib.idle_add(done)
        threading.Thread(target=work, daemon=True).start()

    def _nostr_react_forum_async(self, event_id, target_pubkey, content, channel='public'):
        tab = self.current_tab()
        def work():
            ok=False; msg=''
            try:
                nc, ident, keys = self._nostr_ctx()
                if not keys.get('privhex') or not keys.get('pubhex'):
                    raise RuntimeError(L('Aucune clé Nostr active'))
                res = nc.publish_reaction(self.base_dir, keys['privhex'], keys['pubhex'], event_id, target_pubkey, content=content)
                oks = [r for r in (res.get('results') or []) if r.get('ok')]
                ok = bool(oks)
                msg = L(f"Réaction envoyée ({len(oks)} relais).") if ok else L("Échec d'envoi de la réaction.")
            except Exception as e:
                msg = str(e)
            def done():
                self._nostr_set_status('forums', ok, msg)
                try:
                    if tab and getattr(tab, '_internal_uri','').startswith('pb://feed'):
                        tab.webview.load_html(self.render_feed_unified(query={'mode': 'forums', 'channel':channel or 'public'}), None)
                except Exception:
                    pass
                return False
            GLib.idle_add(done)
        threading.Thread(target=work, daemon=True).start()

    def _nostr_repost_forum_async(self, event_id, channel='public'):
        tab = self.current_tab()
        def work():
            ok=False; msg=''
            try:
                nc, ident, keys = self._nostr_ctx()
                if not keys.get('privhex') or not keys.get('pubhex'):
                    raise RuntimeError(L('Aucune clé Nostr active'))
                target = nc.get_forum_event(self.base_dir, event_id) or {'id': event_id}
                res = nc.publish_repost(self.base_dir, keys['privhex'], keys['pubhex'], target, channel=channel or 'public')
                oks = [r for r in (res.get('results') or []) if r.get('ok')]
                ok = bool(oks)
                msg = L(f"Message republié ({len(oks)} relais).") if ok else L("Échec de republication.")
            except Exception as e:
                msg = str(e)
            def done():
                self._nostr_set_status('forums', ok, msg)
                try:
                    if tab and getattr(tab, '_internal_uri','').startswith('pb://feed'):
                        tab.webview.load_html(self.render_feed_unified(query={'mode': 'forums', 'channel':channel or 'public'}), None)
                except Exception:
                    pass
                return False
            GLib.idle_add(done)
        threading.Thread(target=work, daemon=True).start()

    def _nostr_publish_profile_async(self):
        tab = self.current_tab()
        def work():
            ok=False; msg=''
            try:
                nc, ident, keys = self._nostr_ctx()
                if not keys.get('privhex') or not keys.get('pubhex'):
                    raise RuntimeError(L('Aucune clé Nostr active'))
                ident = self._active_identity()
                lud16 = (getattr(ident, 'lud16', '') or '').strip()
                meta = {}
                if lud16:
                    meta['lud16'] = lud16
                else:
                    # Publish empty? we keep simple: publish without lud16 only if user had it; but allow explicit remove by including empty not possible.
                    # If no lud16, still publish basic profile metadata (name) so button is useful.
                    pass
                name = (getattr(ident, 'name', '') or '').strip()
                if name:
                    meta.setdefault('name', name)
                    meta.setdefault('display_name', name)
                if not meta.get('lud16') and not lud16:
                    # still allow publish of name-only profile
                    meta.setdefault('name', name or 'Private Browser user')
                res = nc.publish_profile_metadata(self.base_dir, keys['privhex'], keys['pubhex'], meta)
                oks = [r for r in (res.get('results') or []) if r.get('ok')]
                ok = bool(oks)
                if ok:
                    msg = L(f"Profil Nostr publié ({len(oks)} relais).") + (L(" Adresse Lightning incluse.") if lud16 else "")
                else:
                    reasons = [str(r.get('reason') or '') for r in (res.get('results') or []) if r.get('reason')]
                    msg = L("Échec de publication du profil.") + ((" " + reasons[0]) if reasons else "")
            except Exception as e:
                msg = str(e)
            def done():
                self._nostr_set_status('zaps', ok, msg)
                try:
                    if tab and getattr(tab, '_internal_uri','').startswith('pb://zaps'):
                        tab.webview.load_html(self.render_zaps_page(query={'ok':'1' if ok else '0','msg':msg}), None)
                        if ok:
                            self._zaps_check_published(ident.id, self._effective_lang() or 'fr')
                except Exception:
                    pass
                return False
            GLib.idle_add(done)
        threading.Thread(target=work, daemon=True).start()

    def _videos_autorefresh_due(self, max_age_sec: int = 1800) -> bool:
        """True when subscriptions exist and the local cache is old/missing."""
        try:
            from core import video_subscriptions as vsub
            subs = vsub.load_subscriptions(self.base_dir)
            if not subs:
                return False
            data = vsub.load_latest_cache(self.base_dir)
            fetched = str(data.get('fetched_at') or '')
            if not fetched:
                return True
            import datetime as _dt
            try:
                dt = _dt.datetime.strptime(fetched, '%Y-%m-%dT%H:%M:%S%z')
            except Exception:
                return True
            age = (time.time() - dt.timestamp())
            return age > max_age_sec
        except Exception:
            return False

    def _videos_subscribe_async(self, channel_url, platform='', name='', instance='', account_name='', video_channel_name=''):
        tab = self.current_tab()
        def work():
            ok=False; msg=''
            try:
                from core import video_subscriptions as vsub
                sub = vsub.resolve_subscription(url=channel_url, platform=platform, instance=instance,
                                                account_name=account_name, channel_name=video_channel_name,
                                                display_name=name)
                if name:
                    sub['name'] = name
                vsub.add_subscription(self.base_dir, sub)
                ok = True
                msg = L('Abonnement ajouté : ') + (sub.get('name') or sub.get('url') or '')
            except Exception as e:
                msg = str(e)
            def done():
                try:
                    if tab and getattr(tab, '_internal_uri','').startswith('pb://videos'):
                        self._tv_show(tab, self.render_videos_page(query={'sub_ok':'1' if ok else '0','sub_msg':msg}), 'pb://videos')
                    else:
                        self.open_url('pb://videos?sub_ok=' + ('1' if ok else '0') + '&sub_msg=' + quote(msg))
                except Exception:
                    pass
                return False
            GLib.idle_add(done)
        threading.Thread(target=work, daemon=True).start()

    def _radios_need_logos(self) -> bool:
        try:
            return any(
                (not str(r.get('logo') or '').strip()) and (not bool(r.get('logo_checked')))
                for r in load_radios(self.base_dir)
            )
        except Exception:
            return False

    def _radio_fetch_logos_async(self, items=None, force: bool = False):
        if getattr(self, '_radio_fetching', False):
            return
        self._radio_fetching = True
        targets = []
        if items is not None:
            targets = [(str(n or ''), str(u or '')) for n, u in items if n and u]
        else:
            try:
                for r in load_radios(self.base_dir):
                    if not str(r.get('logo') or '').strip() and (force or not bool(r.get('logo_checked'))):
                        targets.append((str(r.get('name') or ''), str(r.get('url') or '')))
            except Exception:
                targets = []
        if not targets:
            self._radio_fetching = False
            self._message("Logos", L("Aucun logo à rechercher. Ajoutez d’abord des radios aux favoris."))
            return

        def work():
            found = 0
            try:
                for name, url in targets:
                    logo = fetch_radio_logo(name, url)
                    if logo:
                        set_radio_logo(self.base_dir, url, logo)
                        found += 1
                    else:
                        try:
                            set_radio_logo_checked(self.base_dir, url)
                        except Exception:
                            pass
            except Exception:
                pass
            def done():
                self._radio_fetching = False
                try:
                    tab = self.current_tab()
                    if tab and getattr(tab, '_internal_uri', '').startswith('pb://music') and '?pod' not in tab._internal_uri:
                        # Pas de rechargement si l'utilisateur écoute déjà quelque chose ou écrit dans la page.
                        def fresh(idle, tab=tab):
                            if idle and getattr(tab, '_internal_uri', '').startswith('pb://music') and '?pod' not in tab._internal_uri:
                                tab.webview.load_html(self.render_music_page(), None)
                        self._ui_eval(tab, "[].every.call(document.querySelectorAll('audio'),function(a){return a.paused&&!a.currentTime})"
                                           "&&!/^(INPUT|SELECT)$/.test((document.activeElement||{}).tagName)?'1':''", fresh)
                except Exception:
                    pass
                if found == 0:
                    try:
                        self._message("Logos", L("Aucun logo trouvé pour ces radios."))
                    except Exception:
                        pass
                return False
            GLib.idle_add(done)
        threading.Thread(target=work, daemon=True).start()

    def _videos_download_dialog(self, url: str, fmt: str = 'mp4'):
        import os, tempfile, shutil
        from pathlib import Path as _P
        url = (url or '').strip()
        if not url:
            self._message(L("Téléchargement"), L("Aucune adresse vidéo."))
            return
        fmt = 'mp3' if fmt == 'mp3' else 'mp4'
        default_dir = os.path.expanduser('~/Music' if fmt == 'mp3' else '~/Videos')
        if not os.path.isdir(default_dir):
            default_dir = os.path.expanduser('~')
        mine = self.download_folder('x.' + fmt)
        if mine.name in ('music', 'videos'):
            default_dir = str(mine)
        chooser = Gtk.FileChooserDialog(
            title=(L("Choisir le dossier pour le MP3") if fmt == 'mp3' else L("Choisir le dossier pour le MP4")),
            parent=self, action=Gtk.FileChooserAction.SELECT_FOLDER)
        chooser.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
        try:
            chooser.set_current_folder(default_dir)
        except Exception:
            pass
        r = chooser.run()
        folder = chooser.get_filename()
        chooser.destroy()
        if r != Gtk.ResponseType.OK or not folder:
            return

        def end(msg):
            self._dl_wait(-1)
            self._message(L("Téléchargement"), msg)
            return False

        def work():
            try:
                from core.videos import download_media
                res = download_media(url, fmt, folder)
                msg = L("Téléchargement terminé : ") + str(res.get('path') or folder)
            except Exception as e:
                msg = str(e)
            GLib.idle_add(end, msg)
        self._dl_wait(1)
        threading.Thread(target=work, daemon=True).start()

    def media_relay(self):
        if getattr(self, '_media_relay', None) is None:
            from ui_linux.media_relay import MediaRelay
            self._media_relay = MediaRelay()
        return self._media_relay

    def _videos_refresh_subs_async(self):
        if getattr(self, '_videos_refreshing', False):
            return
        self._videos_refreshing = True
        tab = self.current_tab()
        def work():
            ok=False; msg=''
            try:
                from core import video_subscriptions as vsub
                data = vsub.fetch_all_latest(self.base_dir, limit_per_channel=5, max_channels=30)
                ok = not (data.get('errors')) or (data.get('count',0) > 0)
                errs = data.get('errors') or []
                msg = L(f"{data.get('count',0)} vidéo(s) récupérée(s) depuis {data.get('subs',0)} abonnement(s).")
                if errs:
                    names = ', '.join(str((e or {}).get('name') or '?') for e in errs[:3])
                    msg += f" — {len(errs)} erreur(s): {names}."
                    # show first error detail briefly
                    first = str((errs[0] or {}).get('error') or '')
                    if first:
                        msg += " " + first[:220]
            except Exception as e:
                msg = str(e)
            def done():
                self._videos_refreshing = False
                try:
                    if tab and getattr(tab, '_internal_uri','').startswith('pb://videos'):
                        # Ne pas redessiner la page pendant une lecture ou une recherche : cela coupait la vidéo.
                        target = 'pb://videos?' + urlencode({'sub_ok': '1' if ok else '0', 'sub_msg': msg[:300]})
                        self._files_js(tab._internal_uri, "(function(){var w=document.getElementById('player-wrap'),s=document.getElementById('status'),"
                                       "q=[].some.call(document.querySelectorAll('#q,#suburl'),function(x){return x.value||document.activeElement===x});"
                                       "if((w&&w.classList.contains('active'))||q){if(s&&!(w&&w.classList.contains('active')))s.textContent="
                                       + json.dumps(msg[:300]).replace('</', '<\\/') + "}else location.href=" + json.dumps(target) + "})()")
                except Exception:
                    pass
                return False
            GLib.idle_add(done)
        threading.Thread(target=work, daemon=True).start()

    def _nostr_qr_data_uri(self, value: str) -> str:
        value = (value or '').strip()
        if not value:
            return ''
        try:
            import io, base64, qrcode
            qr = qrcode.QRCode(border=1, box_size=6)
            qr.add_data(value)
            qr.make(fit=True)
            img = qr.make_image(fill_color="black", back_color="white").convert('RGB')
            buf = io.BytesIO()
            img.save(buf, format='PNG')
            return 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode('ascii')
        except Exception:
            return ''

    def _nostr_avatar_info(self, peer: str, size: int = 40) -> dict:
        """Return main avatar (published picture or npub drawing) + deterministic npub seal."""
        peer = (peer or '').strip()
        if not peer:
            return {'main': '', 'seal': '', 'has_picture': False, 'npub': ''}
        npub = peer
        pk = peer.lower()
        try:
            if len(peer) == 64:
                from core.nostr_nip import nip19_encode
                npub = nip19_encode('npub', bytes.fromhex(peer))
        except Exception:
            npub = peer
        pic = ''
        try:
            from core import nostr_client as nc
            prof = (nc.get_profiles(self.base_dir, [pk]).get(pk, {}) or {}) if len(pk) == 64 else {}
            pic = str(prof.get('picture') or '').strip()
            if not pic.startswith(('http://', 'https://')):
                pic = ''
        except Exception:
            pic = ''
        seal = ''
        try:
            import base64
            from core.avatars import render_avatar_svg, DEFAULT_AVATAR_STYLE
            svg = render_avatar_svg(npub or peer, DEFAULT_AVATAR_STYLE)
            seal = 'data:image/svg+xml;base64,' + base64.b64encode(svg.encode('utf-8')).decode('ascii')
        except Exception:
            seal = ''
        return {'main': pic or seal, 'seal': seal, 'has_picture': bool(pic), 'npub': npub}

    def _nostr_avatar_html(self, peer: str, size: int = 40, css: str = '') -> str:
        info = self._nostr_avatar_info(peer, size)
        main = info.get('main') or ''
        seal = info.get('seal') or ''
        if not main:
            return "<div class='pb-avatar-ph' style='width:%dpx;height:%dpx;border-radius:12px;border:1px solid var(--border);background:var(--surface2);display:flex;align-items:center;justify-content:center'>👤</div>" % (size, size)
        # Photo publiée devenue introuvable : on montre le visage calculé plutôt qu'un cadre vide.
        fallback = (" onerror=\"this.onerror=null;var s=this.parentNode.querySelector('.pb-seal');if(s){this.src=s.src;s.remove()}\""
                    if info.get('has_picture') and seal else '')
        img = f"<img src='{html.escape(main, quote=True)}' alt=''{fallback} style='flex:0 0 auto;width:{size}px;height:{size}px;border-radius:12px;border:1px solid var(--border);background:var(--surface);object-fit:cover;{css}'>"
        if info.get('has_picture') and seal:
            badge = f"<img class='pb-seal' src='{html.escape(seal, quote=True)}' alt='sceau npub' title='Sceau calculé depuis le npub' style='position:absolute;right:-5px;bottom:-5px;width:{max(16, size//3)}px;height:{max(16, size//3)}px;border-radius:50%;border:2px solid var(--surface);background:#fff'>"
            return f"<span style='position:relative;display:inline-flex;flex:0 0 auto;align-self:flex-start'>{img}{badge}</span>"
        return img

    def _nostr_peer_avatar_data_uri(self, peer: str, size: int = 40) -> str:
        return (self._nostr_avatar_info(peer, size) or {}).get('main', '')

    def _nostr_decode_qr_image(self, path: str) -> str:
        # Best-effort decode. pyzbar/zbarimg may not be installed.
        path = (path or '').strip()
        if not path:
            return ''
        # try pyzbar
        try:
            from PIL import Image
            from pyzbar.pyzbar import decode as zdecode
            img = Image.open(path)
            res = zdecode(img)
            if res:
                return (res[0].data or b'').decode('utf-8', errors='ignore').strip()
        except Exception:
            pass
        # try zbarimg binary
        try:
            import subprocess
            r = subprocess.run(['zbarimg', '--quiet', '--raw', path], capture_output=True, text=True, timeout=10)
            out = (r.stdout or '').strip()
            if out:
                return out.splitlines()[0].strip()
        except Exception:
            pass
        return ''

    def _nostr_scan_qr_dialog(self):
        dialog = Gtk.FileChooserDialog(title=L("Scanner/importer un QR Nostr (image)"), parent=self, action=Gtk.FileChooserAction.OPEN)
        dialog.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
        try:
            f = Gtk.FileFilter(); f.set_name(L("Images")); 
            for p in ["*.png","*.jpg","*.jpeg","*.webp","*.bmp"]:
                f.add_pattern(p)
            dialog.add_filter(f)
            allf = Gtk.FileFilter(); allf.set_name(L("Tous les fichiers")); allf.add_pattern("*"); dialog.add_filter(allf)
        except Exception:
            pass
        resp = dialog.run()
        filename = dialog.get_filename() if resp == Gtk.ResponseType.OK else ''
        dialog.destroy()
        if not filename:
            return ''
        decoded = self._nostr_decode_qr_image(filename)
        if decoded:
            return decoded
        self._message("QR Nostr", L("Impossible de décoder ce QR automatiquement sur ce système (décodeur QR non installé).\n\nCopiez/collez plutôt le npub, nprofile ou la clé hex du contact."))
        return ''

    def _linkify_text(self, text: str, tag_base: str = 'pb://forums?channel=') -> str:
        import re, html as _html
        raw = str(text or '')
        # Decode common HTML entities from remote content (e.g. &#x27;, &amp;).
        # Decode first, then escape once for safe HTML text rendering.
        try:
            raw = _html.unescape(raw)
        except Exception:
            pass
        # Escape for text nodes (keep UTF-8 apostrophes readable; attrs use quote=True below).
        s = raw.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')
        # Références Nostr (nostr:npub1…, nostr:nevent1…) : tronquées pour rester lisibles.
        def repl_nostr(m):
            full = m.group(0)
            if len(full) <= 26:
                return full
            return f"<span title='{full}'>nostr:{full[6:12]}…{full[-4:]}</span>"
        s = re.sub(r'nostr:[a-z0-9]{20,}', repl_nostr, s)
        # URLs (match on escaped text, then unescape once for href/label)
        def repl(m):
            url = _html.unescape(m.group(0))
            href = html.escape(url, quote=True)
            label = html.escape(url)
            return f'<a href="{href}" target="_blank" rel="noopener noreferrer">{label}</a>'
        s = re.sub(r'https?://[^\s<>"\']+', repl, s)
        # hashtags (#nostrfr) -> pb://forums?channel=... (must start with a letter to avoid HTML entity fragments)
        def repl_tag(m):
            tag = m.group(1)
            href = tag_base + quote(tag.lower(), safe='')
            return f'<a href="{href}">#{html.escape(tag)}</a>'
        s = re.sub(r'(?<![\w/])#([A-Za-z][A-Za-z0-9_\-]{1,63})', repl_tag, s)
        return s


    def _local_footer(self, lang=None) -> str:
        lang = normalize_lang(lang or getattr(self.settings, 'language', None) or 'fr')
        text = L("Créé par l'Espace Informatique de Vincennes : dépannage, formation, sites web")
        if lang == "en":
            text = "Made by Espace Informatique de Vincennes: IT support, training, websites"
        donate = i18n_pick(lang, "Soutenir le projet", "Support the project")
        return (f"<footer class='pb-footer' style='margin-top:24px;padding-top:10px;border-top:1px solid var(--border);font-size:11px;color:var(--muted);text-align:center'>"
                f"<a href='pb://donate' style='color:var(--accent);text-decoration:none'>{html.escape(donate)}</a>"
                f" · <a href='pb://about?lang={lang}&amp;entreprise=1' style='color:inherit'>{html.escape(text)}</a></footer>")

    # Pour les modules partagés : « from ui_linux.app import … » chargerait une deuxième copie du programme
    # (lancé par python -m, il s'appelle __main__), avec un autre jeton : toutes les actions seraient refusées.
    sign_internal_html = staticmethod(pb_sign_internal_html)

    def _local_nav(self, lang=None, active=""):
        """Menu commun des pages pb:// : icônes seules, nom en infobulle et pour les lecteurs d'écran."""
        lang = normalize_lang(lang or self._effective_lang())
        codes = list(i18n.languages().items())                  # le bouton passe à la langue suivante
        now = i18n.current() if lang == 'en' and i18n.current() != 'fr' else lang
        other, other_name = codes[([c for c, _n in codes].index(now) + 1) % len(codes)]

        def link(key, href):
            label = html.escape(i18n_t(lang, 'nav.' + key), quote=True)
            current = " aria-current='page'" if key == active else ""
            return f"<a class='navicon' href='{href}' title='{label}' aria-label='{label}'{current}>{nav_icon(key)}</a>"

        office = html.escape(i18n_t(lang, 'nav.office'), quote=True)
        return ("<nav class='topnav'>"
                + link('home', 'pb://home') +
                "<details class='navmenu'>"
                f"<summary class='navicon' title='{office}' aria-label='{office}'>{nav_icon('office')}</summary>"
                "<div class='navdrop'>"
                "<a href='https://proappli.com/writer.php'>Writer</a>"
                "<a href='https://proappli.com/tabler.php'>Tabler</a>"
                "<a href='https://proappli.com/presenter.php'>Presenter</a>"
                "<a href='https://proappli.com/organizer.php'>Organizer</a>"
                "<a href='https://proappli.com/quicktasks.php'>QuickTasks</a>"
                "</div></details>"
                + link('news', 'pb://news')
                + link('weather', 'pb://weather')
                + link('files', 'pb://files')
                + link('books', 'pb://books')
                + link('images', 'pb://images')
                + link('music', 'pb://music')
                + link('play', 'pb://play')
                + link('mail', 'pb://mail')
                + link('dm', 'pb://dm')
                + link('feed', 'pb://feed')
                + link('contacts', 'pb://contacts')
                + link('videos', 'pb://videos')
                + link('zaps', 'pb://zaps')
                + link('about', f'pb://about?lang={lang}') +
                f"<a class='navicon navlang' href='pb://action/set-lang?lang={other}' title='{other_name}' aria-label='{other_name}'>{other.upper()}</a>"
                "</nav>")

    def __init__(self, start_urls=None):
        super().__init__(title="Private Browser")
        self.set_default_size(1200, 800)

        self.base_dir = BASE_DIR
        self.config_path = default_config_path(self.base_dir)
        self.data_dir = default_data_dir(self.base_dir)
        self.settings = Settings.load(self.config_path)
        # migrate default home to local favorites page
        if not self.settings.home_url or self.settings.home_url in ("https://duckduckgo.com/", "https://duckduckgo.com"):
            self.settings.home_url = "pb://home"
        # migrate default search to ProAppli Search (independent project search)
        if getattr(self.settings, "search_name", "") == "DuckDuckGo" and "duckduckgo.com" in getattr(self.settings, "search_url", ""):
            self.settings.search_name = "ProAppli Search"
            self.settings.search_url = SEARCH_ENGINES.get("ProAppli Search", self.settings.search_url)
        # adresse publique du projet (jamais de secret ici : lud16 + npub publics)
        if not (getattr(self.settings, "donation_npub", "") or "").strip():
            try:
                self.settings.donation_npub = "npub1jj9cn042kzz3gczm4k6j9awzl448xzprj6jnmyq9wawxzuyqz5rsh4rp34"
            except Exception:
                pass
        self._apply_protection_level_to_flags()
        self._ensure_default_lists()
        self.identity_store = load_identity_store(self.base_dir)
        self._ensure_default_identities()
        self.identity = get_active_identity(self.identity_store)

        self.blocker = self._build_blocker()
        init_db(self.base_dir)

        data_manager = WebKit2.WebsiteDataManager()
        self.web_context = WebKit2.WebContext.new_with_website_data_manager(data_manager)
        try:   # icônes des sites pour la barre latérale (jamais pour les onglets privés)
            self.web_context.set_favicon_database_directory(str(self.base_dir / 'favicons' / 'webkit'))
        except Exception:
            pass
        self.web_context.connect('download-started', self._dl_started, False)
        self.pdf_install_scheme(self.web_context)      # lecteur PDF (pdf.js)
        self.media_relay().install(self.web_context)   # vidéos YouTube dans pb://videos
        self.connect('delete-event', lambda *_: not self.downloads_confirm_quit())
        self.cookie_manager = self.web_context.get_cookie_manager()
        self._keep_cookies()
        self._apply_cookie_policy()
        # pb:// scheme will be registered per-context when tabs are created

        self.filter_store = None
        self.filter_store_enabled = bool(getattr(self.settings, 'content_filters_enabled', False))  # advanced; can be slow
        self.content_filter = None
        self._filter_identifier = "adblock-default"
        self._tabs: list[BrowserTab] = []
        self.news_cache: dict[str, dict] = {}
        self.weather_cache: dict[str, object] = {}
        # Messagerie : rien n'est actif tant que l'utilisateur n'ouvre pas pb://mail.
        self.mail_status: dict[str, dict] = {}
        self.mail_full: dict[tuple, dict] = {}   # corps complets chargés à la demande (mémoire de session uniquement)
        self._fs_mode = False
        self._gesture_client = None

        self._build_ui()
        self._apply_gestures_setting()
        try:
            self.connect("destroy", lambda *_: self._gesture_client and self._gesture_client.stop())
        except Exception:
            pass
        # Build content filters only when explicitly enabled (can be slow/unstable on some systems)
        if self.filter_store_enabled:
            try:
                self.filter_store = WebKit2.UserContentFilterStore.new(str(_filter_store_dir()))
                self._build_content_filter()
            except Exception as e:
                print('content filter disabled:', e)
                self.filter_store_enabled = False
                self.filter_store = None
        start_url = self.settings.home_url
        try:
            if not self.identity_store.identities and not getattr(self.settings, 'onboarding_done', False):
                start_url = "pb://welcome"
        except Exception:
            pass
        if start_urls:
            # Lancé avec des liens ou des fichiers (navigateur par défaut, double-clic sur un .html…).
            for u in start_urls:
                self.books_open_target(u) or self.new_tab(u)
        else:
            self.new_tab(start_url)
            if start_url != "pb://welcome" and self.files_first_run():
                self.new_tab("pb://files")      # proposé une seule fois
        self.start_update_check()
        self.files_index_later()

    def open_from_launcher(self, targets):
        """Adresses transmises par une autre copie du programme : nouveaux onglets dans cette fenêtre."""
        for u in (targets or [self.settings.home_url]):
            self.books_open_target(u) or self.new_tab(u)
        try:
            self.deiconify()
        except Exception:
            pass
        self.present()

    def _active_nostr_keypair(self):
        ident = self._active_identity()
        if not ident:
            raise RuntimeError(L('Aucune identité Nostr active'))
        from core.nostr_nip import ensure_nostr_keys
        from core.nostr import ensure_real_nostr_keys, save_identity_store, unlock_identity, upsert_identity
        if ident.nsec_locked and not unlock_identity(self.base_dir, ident):
            raise RuntimeError(L('Clé Nostr verrouillée : déverrouillez le trousseau de la session.'))
        changed = False
        try:
            changed = ensure_real_nostr_keys(ident)
        except Exception:
            changed = False
        npub, nsec, sk, pk = ensure_nostr_keys(ident.npub or '', ident.nsec or '')
        if (npub != (ident.npub or '')) or (nsec != (ident.nsec or '')):
            ident.npub, ident.nsec = npub, nsec
            changed = True
        if changed:
            try:
                upsert_identity(self.identity_store, ident)
                save_identity_store(self.base_dir, self.identity_store)
            except Exception:
                pass
        if not sk or not pk:
            raise RuntimeError(L('Clé Nostr privée indisponible'))
        return ident, sk, pk

    def handle_videos_bridge(self, method: str, params: dict):
        """Local IPC for pb://videos (step 1/2 skeleton). Network only via core provider code."""
        params = params or {}
        version = 1
        from core import videos as pv
        # Accept both JS short names and dotted names.
        _aliases = {
            'search_videos': 'video.search',
            'resolve_stream': 'video.stream',
            'video_detail': 'video.detail',
            'update_ytdlp': 'video.update_ytdlp',
            'media_support': 'video.media_support',
            'save_sources': 'video.set_sources',
            'get_sources': 'video.get_sources',
        }
        method = _aliases.get(method, method)
        if method == 'video.search':
            q = str(params.get('query') or params.get('q') or '').strip()
            page = int(params.get('page') or 1)
            provider = str(params.get('provider') or 'all')
            if not q:
                return {"version": version, "ok": True, "items": [], "page": page, "note": L("Requête vide.")}
            return pv.search_videos(q, page=page, limit=18, provider=provider)
        if method == 'video.detail':
            ref = params.get('ref') or {}
            return pv.get_video_detail(ref)
        if method == 'video.stream':
            ref = params.get('ref') or {}
            return pv.resolve_stream(ref)
        if method == 'video.update_ytdlp':
            from core import ytdlp_update
            return {"version": version, "ok": True, "ytdlp": ytdlp_update.install()}
        if method in ('video.get_sources', 'video.set_sources'):
            allowed = ['youtube', 'crowdbunker', 'odysee', 'peertube']
            current = [s for s in (getattr(self.settings, 'video_sources', None) or []) if s in allowed]
            if method == 'video.get_sources':
                return {"version": version, "ok": True, "sources": current or allowed}
            raw = params.get('sources') or []
            if isinstance(raw, str):
                raw = [x.strip() for x in raw.split(',') if x.strip()]
            chosen = [x for x in allowed if x in set(raw)]
            if not chosen:
                chosen = list(allowed)
            try:
                self.settings.video_sources = chosen
                self._save_settings_quiet()
            except Exception:
                pass
            return {"version": version, "ok": True, "sources": chosen}
        if method == 'video.media_support':
            hls = False
            dash = False
            try:
                import gi
                gi.require_version('Gst', '1.0')
                from gi.repository import Gst
                Gst.init(None)
                reg = Gst.Registry.get()
                hls = bool(reg.find_feature('hlsdemux', 'GstElementFactory'))
                dash = bool(reg.find_feature('dashdemux', 'GstElementFactory'))
            except Exception:
                pass
            bits = ['MP4/WebM (HTML5)']
            if hls:
                bits.append('HLS')
            if dash:
                bits.append('DASH')
            return {"version": version, "ok": True, "support": {
                "mp4": True, "hls": hls, "dash": dash,
                "summary": L("Lecture disponible : ") + ', '.join(bits) + ".",
            }}
        if method == 'video.providers':
            return {"version": version, "ok": True, "items": [
                {"id": "youtube", "name": "YouTube (yt-dlp)", "enabled": True},
                {"id": "crowdbunker", "name": L("CrowdBunker (API locale/à la demande)"), "enabled": True},
                {"id": "peertube", "name": "PeerTube (SepiaSearch)", "enabled": True},
            ]}
        raise RuntimeError(L('Méthode vidéo non supportée: ') + method)

    # ------------------------------------------------------------ NIP-07 : autorisations par site
    _nip07_queue = None
    _nip07_refused = None

    def _nip07_in_turn(self, job) -> None:
        """Une demande à la fois : un site qui en envoie cinquante n'ouvre pas cinquante fenêtres."""
        if self._nip07_queue is not None:
            if len(self._nip07_queue) < 500:
                self._nip07_queue.append(job)
            return
        self._nip07_queue = [job]
        try:
            while self._nip07_queue:
                self._nip07_queue.pop(0)()
        finally:
            self._nip07_queue = None

    def _nip07_site(self, tab) -> str:
        if tab is None:
            return ''
        try:
            if tab._source_is_internal():
                return 'pb'
            return (urlparse(tab.webview.get_uri() or '').hostname or '').lower()
        except Exception:
            return ''

    def _nip07_ask(self, site: str, right: str, what: str, detail: str = '', allow_always: bool = True, since: float = 0.0) -> bool:
        """Fenêtre de confirmation. « Toujours » mémorise ce seul droit pour ce site (sauf actions sensibles)."""
        from core import nostr_perms
        if allow_always and nostr_perms.allowed(self.base_dir, site, right):
            return True
        if self._nip07_refused is None:
            self._nip07_refused = {}
        if since and since < self._nip07_refused.get((site, right), 0.0):
            return False        # demandé avant le refus : la réponse vaut pour toute la série
        dlg = Gtk.MessageDialog(transient_for=self, flags=0, message_type=Gtk.MessageType.QUESTION,
                                buttons=Gtk.ButtonsType.NONE,
                                text=L(f"Le site « {site or 'inconnu'} » demande : {what}"))
        dlg.format_secondary_text(
            (detail + "\n\n" if detail else "")
            + L("Votre clé privée ne quitte jamais Private Browser. Refusez si vous ne connaissez pas ce site."))
        dlg.add_button(L("Refuser"), Gtk.ResponseType.CANCEL)
        dlg.add_button(L("Autoriser une fois"), Gtk.ResponseType.OK)
        if allow_always:
            dlg.add_button(L("Toujours pour ce site"), Gtk.ResponseType.ACCEPT)
        dlg.set_default_response(Gtk.ResponseType.CANCEL)
        resp = dlg.run()
        dlg.destroy()
        if resp == Gtk.ResponseType.ACCEPT:
            try:
                nostr_perms.allow(self.base_dir, site, right)
            except OSError:
                pass
        elif resp != Gtk.ResponseType.OK:
            self._nip07_refused[(site, right)] = time.monotonic()
        return resp in (Gtk.ResponseType.OK, Gtk.ResponseType.ACCEPT)

    def _nip07_trusted_site(self, site: str) -> bool:
        # Les jeux ProAppli reçoivent la clé publique dans la page (NIP07_TRUSTED_PATTERNS), sans passer ici.
        # L'adresse de l'onglet ne suffit pas : une page peut la changer sur son propre domaine.
        return site == 'pb'

    @staticmethod
    def _nip07_can_remember(site: str, ev: dict | None = None) -> bool:
        """« Toujours » est proposé, sauf sur un domaine partagé avec des sites de clients :
        là, seulement pour un score de jeu ou l'identification d'un joueur."""
        if site not in NIP07_SHARED_HOSTS:
            return True
        if not ev:
            return False
        kind = str(ev.get('kind'))
        if kind == '22242':
            return ev.get('content') == 'pbgames-auth'
        tags = ev.get('tags') if isinstance(ev.get('tags'), list) else []
        return kind == '30078' and any(isinstance(t, list) and t[:1] == ['game'] for t in tags)

    def handle_nostr_bridge(self, method: str, params: dict, tab=None, since: float = 0.0):
        method = (method or '').strip()
        params = params or {}
        site = self._nip07_site(tab)
        if is_anonymous(self.identity_store) and method in ('getPublicKey', 'signEvent', 'nip04.encrypt',
                                                            'nip04.decrypt', 'nip44.encrypt', 'nip44.decrypt'):
            raise RuntimeError(L('Mode anonyme : aucun profil Nostr partagé'))
        if method == 'getPublicKey':
            if not self._nip07_trusted_site(site) and not self._nip07_ask(
                    site, 'identity', L("connaître votre identité Nostr (clé publique)"),
                    L("Le site pourra reconnaître votre profil Nostr d'une visite à l'autre."),
                    allow_always=self._nip07_can_remember(site), since=since):
                raise RuntimeError(L('Refusé par l’utilisateur'))
            ident, sk, pk = self._active_nostr_keypair()
            if not pk:
                raise RuntimeError(L('Aucune identité Nostr configurée'))
            return pk
        if method == 'signEvent':
            ev = params.get('event') or {}
            if not isinstance(ev, dict):
                raise RuntimeError(L('Événement Nostr invalide'))
            try:
                kind = int(ev.get('kind'))
            except Exception:
                raise RuntimeError(L('Événement Nostr invalide (kind)'))
            sensitive = kind in NIP07_ALWAYS_CONFIRM_KINDS
            # Pages internes : signature directe (l'utilisateur agit dans le navigateur lui-même),
            # sauf actions sensibles. Tout site web : confirmation.
            if site != 'pb' or sensitive:
                content = str(ev.get('content') or '')
                excerpt = content[:400] + ('…' if len(content) > 400 else '')
                labels = {0: L('modifier votre profil Nostr'), 1: L('publier une note en votre nom'),
                          3: L('remplacer votre liste d’abonnements'), 4: L('envoyer un message privé'),
                          5: L('supprimer des publications'), 7: L('réagir à une publication'),
                          10002: L('modifier votre liste de relais'), 9734: L('préparer un zap (paiement)'),
                          22242: 'vous connecter (authentification relais)'}
                what = L('signer en votre nom : ') + labels.get(kind, f'un événement de type {kind}')
                if not self._nip07_ask(site, 'sign', what, (L('Contenu : ') + excerpt) if excerpt else '',
                                       allow_always=not sensitive and self._nip07_can_remember(site, ev), since=since):
                    raise RuntimeError(L('Signature refusée par l’utilisateur'))
            ident, sk, pk = self._active_nostr_keypair()
            # Never trust remote pubkey
            ev['pubkey'] = pk
            from core.nostr_nip import sign_event
            signed = sign_event(ev, sk, pk)
            return signed
        from core.nostr_perms import METHODS
        right = METHODS.get(method, '')
        if right in ('encrypt', 'decrypt'):
            from core import nostr_nip04, nostr_nip44
            from core.nostr_nip import nip19_encode, pubhex_from_any
            try:
                peer = pubhex_from_any(str(params.get('pubkey') or ''))
                npub = nip19_encode('npub', bytes.fromhex(peer))
            except Exception:
                raise RuntimeError(L('Clé publique invalide'))
            reading = right == 'decrypt'
            if site != 'pb' and not self._nip07_ask(
                    site, right, L('lire un message privé') if reading else L('chiffrer un message privé'),
                    L('Correspondant : ') + npub[:14] + '…' + npub[-6:]
                    + ('\n\n' + L('« Toujours » laissera ce site lire vos messages privés sans vous redemander.') if reading else ''),
                    allow_always=self._nip07_can_remember(site), since=since):
                raise RuntimeError(L('Refusé par l’utilisateur'))
            ident, sk, pk = self._active_nostr_keypair()
            box = nostr_nip04 if method.startswith('nip04') else nostr_nip44
            try:
                if reading:
                    return box.decrypt(sk, peer, str(params.get('ciphertext') or ''))
                return box.encrypt(sk, peer, str(params.get('plaintext') or ''))
            except Exception:
                raise RuntimeError(L('Message illisible avec ce profil') if reading else L('Chiffrement impossible'))
        raise RuntimeError(L('Méthode Nostr non supportée: ') + method)

    def _active_identity(self):
        ident = get_active_identity(self.identity_store)
        self.identity = ident
        return ident

    # --- profil Nostr (bouton de la barre d'outils) ---
    def _profile_button_state(self):
        """(texte du bouton, nom pour les lecteurs d'écran / infobulle)."""
        store = self.identity_store
        if is_anonymous(store) or not store.identities:
            return "🕶", L("Profil Nostr : anonyme (aucune clé exposée)")
        ident = get_active_identity(store)
        name = ((ident.label if ident else "") or L("Profil")).strip()
        short = name if len(name) <= 14 else name[:13] + "…"
        return f"👤 {short}", L(f"Profil Nostr : {name}")

    def _refresh_profile_button(self) -> None:
        btn = getattr(self, 'profile_btn', None)
        if btn is None:
            return
        text, name = self._profile_button_state()
        try:
            btn.set_label(text)
            btn.set_tooltip_text(name + L(" — cliquer pour changer"))
            self._a11y_name(btn, name)
        except Exception:
            pass

    def _show_profile_menu(self, button):
        menu = Gtk.Menu()
        store = self.identity_store
        anon = is_anonymous(store) or not store.identities
        current = None if anon else get_active_identity(store)

        def add(label, cb):
            item = Gtk.MenuItem(label=label)
            item.connect("activate", lambda *_: cb())
            item.show()
            menu.append(item)

        for ident in store.identities:
            npub = ident.npub or ""
            short = (npub[:12] + "…" + npub[-4:]) if len(npub) > 20 else npub
            mark = "✓ " if current is not None and ident.id == current.id else "    "
            add(f"{mark}{ident.label or 'Profil'}  ({short})", lambda i=ident.id: self._set_nostr_profile(i))
        add(("✓ " if anon else "    ") + L("🕶 Anonyme : aucun profil, aucune clé exposée"),
            lambda: self._set_nostr_profile(ANON_ID))
        sep = Gtk.SeparatorMenuItem()
        sep.show()
        menu.append(sep)
        add(L("Créer ou importer un profil…"), lambda: self.open_url_in_new_tab('pb://welcome'))
        add(L("Gérer les identités…"), self._show_identities_dialog)
        add(L("Sites autorisés (Nostr)…"), self._show_nostr_sites_dialog)
        _popup_menu(menu, button)

    def _show_nostr_sites_dialog(self) -> None:
        """Ce que chaque site peut faire sans redemander, et un bouton pour le retirer."""
        from core import nostr_perms
        names = {'identity': L('connaître votre identité'), 'sign': L('publier et signer en votre nom'),
                 'encrypt': L('chiffrer un message privé'), 'decrypt': L('lire vos messages privés')}
        dlg = Gtk.Dialog(title=L("Sites autorisés (Nostr)"), transient_for=self, flags=0)
        dlg.add_button(L("Fermer"), Gtk.ResponseType.CLOSE)
        box = dlg.get_content_area()
        box.set_border_width(12)
        box.set_spacing(8)
        perms = nostr_perms.load(self.base_dir)
        box.pack_start(Gtk.Label(label=L("Ces sites ne vous redemandent pas ces autorisations :") if perms
                                 else L("Aucun site autorisé : chaque demande vous est posée."), xalign=0), False, False, 0)

        def remove(btn, site, label):
            nostr_perms.revoke(self.base_dir, site)
            btn.set_sensitive(False)
            label.set_text(site + ' : ' + L('autorisation retirée'))
        for site, rights in sorted(perms.items()):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            label = Gtk.Label(label=site + ' : ' + ', '.join(names[r] for r in nostr_perms.RIGHTS if r in rights), xalign=0)
            btn = Gtk.Button(label=L("Retirer"))
            self._a11y_name(btn, L("Retirer") + ' ' + site)
            btn.connect("clicked", remove, site, label)
            row.pack_start(label, True, True, 0)
            row.pack_start(btn, False, False, 0)
            box.pack_start(row, False, False, 0)
        dlg.show_all()
        dlg.run()
        dlg.destroy()

    def _set_nostr_profile(self, ident_id: str) -> None:
        """Change le profil Nostr utilisé partout (ou passe en mode anonyme)."""
        set_active_identity(self.identity_store, ident_id)
        try:
            save_identity_store(self.base_dir, self.identity_store)
        except Exception as e:
            print('identity save failed:', e)
        self._active_identity()
        self._refresh_profile_button()
        self._nostr_profile_changed()

    def _nostr_profile_changed(self) -> None:
        """window.nostr refait dans chaque onglet ; les pages internes et les jeux ProAppli sont rechargés."""
        for tab in list(self._tabs):
            try:
                tab.install_nostr_scripts()
                uri = tab.uri or ''
                if uri.startswith('pb://') or any(fnmatch.fnmatch(uri, p) for p in NIP07_TRUSTED_PATTERNS):
                    tab.load(uri) if uri.startswith('pb://') else tab.webview.reload()
            except Exception as e:
                print('nostr refresh failed:', e)

    def _ensure_default_identities(self):
        """Aucun compte n'est créé automatiquement.

        On s'assure seulement que les profils déjà présents ont leur avatar.
        La création ou l'import du profil Nostr se fait via l'assistant de démarrage
        (pb://welcome) ou la page Zaps.
        """
        if not self.identity_store.identities:
            return
        changed = False
        for ident in self.identity_store.identities:
            # Dessin absent, d'avant la 0.10.12 ou d'une ancienne version du style : on le refait.
            try:
                seed = f"{ident.npub or ident.id}"
                old = self.base_dir / ident.avatar_path
                if (ident.avatar_path.endswith(f'-{DEFAULT_AVATAR_STYLE}.svg') and old.is_file()
                        and old.read_text(encoding='utf-8') == render_avatar_svg(seed)):
                    continue
                path = str(generate_avatar(self.base_dir, ident.id, seed).relative_to(self.base_dir))
                changed = changed or path != ident.avatar_path
                ident.avatar_path = path
            except Exception:
                pass
        if changed:
            try:
                save_identity_store(self.base_dir, self.identity_store)
            except Exception:
                pass

    def nip07_script(self, expose_identity: bool = True) -> str:
        if not expose_identity:
            # Aucun identifiant dans la page : la clé publique est demandée au navigateur, avec accord.
            return ('window.__pb_nostr_pubkey_hex = "";\n'
                    'window.__pb_nostr_can_sign = true;\n'
                    'window.__pb_identity_name = "";\n'
                    'window.__pb_profile = null;\n' + NIP07_STUB_JS)
        ident = self._active_identity()
        pubhex = ""
        can_sign = False
        name = (((ident.label) if ident else "") or "")
        try:
            from core.nostr_nip import ensure_nostr_keys
            from core.nostr import ensure_real_nostr_keys, save_identity_store, upsert_identity
            if ident:
                try:
                    changed = ensure_real_nostr_keys(ident)
                except Exception:
                    changed = False
                npub, nsec, sk, pk = ensure_nostr_keys(ident.npub or '', ident.nsec or '')
                if (npub != (ident.npub or '')) or (nsec != (ident.nsec or '')):
                    ident.npub, ident.nsec = npub, nsec
                    changed = True
                if changed:
                    try:
                        upsert_identity(self.identity_store, ident)
                        save_identity_store(self.base_dir, self.identity_store)
                    except Exception:
                        pass
                pubhex = pk or ""
                can_sign = bool(sk)
        except Exception:
            pubhex = ""
            can_sign = False
        pubkey = (pubhex or "").replace("\\", "\\\\").replace('"', '\\"')
        name = name.replace("\\", "\\\\").replace('"', '\\"')
        # Profil de l'identité active : nom, photo publiée, avatar généré, npub.
        profile = {"pubkey": pubhex or "", "npub": "", "name": (ident.label or "") if ident else "",
                   "picture": "", "avatar": "", "seal": ""}
        try:
            if ident is not None:
                profile["npub"] = ident.npub or ""
                info = self._nostr_avatar_info(ident.npub or "", 64)
                profile["avatar"] = info.get("main", "") or ""
                profile["seal"] = info.get("seal", "") or ""
                profile["picture"] = info.get("main", "") if info.get("has_picture") else ""
        except Exception:
            pass
        profile_js = json.dumps(profile, ensure_ascii=False).replace("</", "<\\/")
        return (
            f'window.__pb_nostr_pubkey_hex = "{pubkey}";\n'
            f'window.__pb_nostr_can_sign = {"true" if can_sign else "false"};\n'
            f'window.__pb_identity_name = "{name}";\n'
            f'window.__pb_profile = {profile_js};\n'
            + NIP07_STUB_JS
        )

    def _ensure_default_lists(self):
        self.data_dir.mkdir(parents=True, exist_ok=True)
        for name in ("blacklist.txt", "whitelist.txt"):
            p = self.data_dir / name
            if not p.exists():
                p.write_text("", encoding="utf-8")

    def _all_block_domains(self):
        ensure_builtin_lists(list_cache_dir(self.base_dir))
        list_domains = load_enabled_lists(list_cache_dir(self.base_dir), self.settings.enabled_blocklists)
        bl = load_list_file(self.data_dir / "blacklist.txt") + self.settings.blacklist + list_domains
        wl = load_list_file(self.data_dir / "whitelist.txt") + self.settings.whitelist
        return bl, wl

    def _apply_cookie_policy(self):
        if getattr(self, 'web_context', None) is None:      # avant la création du moteur, ou version Qt (core.cookies)
            return
        try:
            level = (self.settings.protection_level or "standard").lower()
            # ITP : Facebook, Google… ne lisent pas leurs cookies depuis les autres sites.
            self.web_context.get_website_data_manager().set_itp_enabled(level != "off")
            self.cookie_manager.set_accept_policy(WebKit2.CookieAcceptPolicy.ALWAYS if level == "off" else WebKit2.CookieAcceptPolicy.NO_THIRD_PARTY)
        except Exception as e:
            print('cookie policy:', repr(e))

    def _keep_cookies(self) -> None:
        """Onglets normaux : rester connecté après la fermeture. Fichier lisible par l'utilisateur seul ; sans cela WebKitGTK oublie tout."""
        path = Path(self.base_dir) / 'profiles' / 'default' / 'cookies.sqlite'
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            os.close(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600))
            os.chmod(path, 0o600)
            self.cookie_manager.set_persistent_storage(str(path), WebKit2.CookiePersistentStorage.SQLITE)
        except Exception as e:
            print('cookies non gardés :', repr(e))

    def _apply_protection_level_to_flags(self):
        level = (self.settings.protection_level or "standard").lower()
        if level == "off":
            self.settings.adblock_enabled = False
        elif level == "strict":
            self.settings.adblock_enabled = True
            self.settings.https_only = True
        else:
            self.settings.protection_level = "standard"
            self.settings.adblock_enabled = True
        try:
            self._apply_cookie_policy()
        except Exception:
            pass

    def _build_blocker(self) -> Blocker:
        bl, wl = self._all_block_domains()
        return Blocker.from_lists(bl, wl)

    def register_tab(self, tab: BrowserTab):
        self._tabs.append(tab)
        if self.filter_store_enabled and self.content_filter is not None and self.settings.adblock_enabled:
            tab.apply_content_filter(self.content_filter)

    def _build_content_filter(self):
        if not self.filter_store_enabled or self.filter_store is None:
            self.content_filter = None
            return
        rules = rules_json(self.blocker.blacklist, self.blocker.whitelist)
        source_bytes = GLib.Bytes.new(rules.encode("utf-8"))
        try:
            self.filter_store.save(self._filter_identifier, source_bytes, None, self._on_filter_saved)
        except Exception as e:
            print("filter save error:", e)
            self.content_filter = None

    def _on_filter_saved(self, store, result):
        try:
            store.save_finish(result)
        except Exception:
            pass
        try:
            store.load(self._filter_identifier, None, self._on_filter_loaded)
        except Exception as e:
            print("filter load error:", e)

    def _on_filter_loaded(self, store, result):
        if not self.filter_store_enabled:
            self.content_filter = None
            return
        try:
            filt = store.load_finish(result)
        except Exception as e:
            print("filter load finish error:", e)
            filt = None
        self.content_filter = filt
        if self.settings.adblock_enabled and filt is not None:
            for tab in self._tabs:
                tab.apply_content_filter(filt)
        self.update_status()

    def _rebuild_blocker_and_filters(self):
        self.blocker = self._build_blocker()
        self._build_content_filter()
        self.update_status()

    def _build_ui(self):
        self._apply_theme()
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.add(vbox)

        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.toolbar = toolbar
        toolbar.set_border_width(4)
        vbox.pack_start(toolbar, False, False, 0)

        back_btn = Gtk.Button.new_from_icon_name("go-previous-symbolic", Gtk.IconSize.BUTTON)
        back_btn.set_tooltip_text(L("Page précédente (Alt+←)"))
        back_btn.get_accessible().set_name(L("Page précédente"))
        back_btn.connect("clicked", self._go_back)
        toolbar.pack_start(back_btn, False, False, 0)

        fwd_btn = Gtk.Button.new_from_icon_name("go-next-symbolic", Gtk.IconSize.BUTTON)
        fwd_btn.set_tooltip_text(L("Page suivante (Alt+→)"))
        fwd_btn.get_accessible().set_name(L("Page suivante"))
        fwd_btn.connect("clicked", lambda *_: self.current_webview().go_forward())
        toolbar.pack_start(fwd_btn, False, False, 0)

        reload_btn = Gtk.Button.new_from_icon_name("view-refresh-symbolic", Gtk.IconSize.BUTTON)
        reload_btn.set_tooltip_text(L("Recharger (F5)"))
        reload_btn.get_accessible().set_name(L("Recharger"))
        reload_btn.connect("clicked", lambda *_: self.current_webview().reload())
        toolbar.pack_start(reload_btn, False, False, 0)

        home_btn = Gtk.Button.new_from_icon_name("go-home-symbolic", Gtk.IconSize.BUTTON)
        home_btn.set_tooltip_text(L("Accueil (Alt+Début)"))
        home_btn.get_accessible().set_name(L("Accueil"))
        home_btn.connect("clicked", lambda *_: self.open_url(self.settings.home_url or "pb://home"))
        toolbar.pack_start(home_btn, False, False, 0)

        self.shield_btn = Gtk.Button(label="🛡 0")
        self.shield_btn.set_tooltip_text(L("Protections de ce site"))
        self._a11y_name(self.shield_btn, L("Protections de ce site, 0 élément bloqué"))
        self.shield_btn.connect("clicked", self._show_site_menu)
        toolbar.pack_start(self.shield_btn, False, False, 0)

        # Profil Nostr : choisir l'identité utilisée, ou rester anonyme (aucune clé exposée).
        self.profile_btn = Gtk.Button(label="👤")
        self.profile_btn.connect("clicked", self._show_profile_menu)
        toolbar.pack_start(self.profile_btn, False, False, 0)
        self._refresh_profile_button()

        self.yt_alt_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        self.yt_alt_label = Gtk.Label(label=L("Vidéo:"))
        self.yt_alt_box.pack_start(self.yt_alt_label, False, False, 2)
        self.yt_alt_buttons_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        self.yt_alt_box.pack_start(self.yt_alt_buttons_box, False, False, 0)
        toolbar.pack_start(self.yt_alt_box, False, False, 0)
        self.yt_alt_box.set_no_show_all(True)
        self.yt_alt_box.hide()

        self.url_entry = Gtk.Entry()
        self.url_entry.set_placeholder_text(L("Rechercher ou saisir une adresse"))
        self._a11y_name(self.url_entry, L("Barre d'adresse"))
        self.url_entry.connect("activate", self._on_url_activate)
        self.url_entry.connect("key-press-event", self._on_url_entry_key)
        stop_btn = Gtk.Button.new_from_icon_name("process-stop-symbolic", Gtk.IconSize.BUTTON)
        stop_btn.set_tooltip_text(L("Arrêter le chargement"))
        try:
            stop_btn.get_accessible().set_name(L("Arrêter le chargement"))
        except Exception:
            pass
        stop_btn.connect("clicked", self._stop_loading)
        stop_btn.set_no_show_all(True)      # visible seulement pendant un chargement
        self.stop_btn = stop_btn
        toolbar.pack_start(stop_btn, False, False, 0)
        toolbar.pack_start(self.url_entry, True, True, 0)

        new_tab_btn = Gtk.Button.new_from_icon_name("tab-new-symbolic", Gtk.IconSize.BUTTON)
        new_tab_btn.set_tooltip_text(L("Nouvel onglet (Ctrl+T)"))
        try:
            new_tab_btn.get_accessible().set_name(L("Nouvel onglet"))
        except Exception:
            pass
        new_tab_btn.connect("clicked", lambda *_: self.new_tab(self.settings.home_url))
        toolbar.pack_start(new_tab_btn, False, False, 0)

        # Visible seulement sur la page d'une vidéo.
        self.transcript_btn = Gtk.Button(label="📝")
        self.transcript_btn.set_tooltip_text(L("Enregistrer la transcription de la vidéo"))
        self._a11y_name(self.transcript_btn, L("Enregistrer la transcription de la vidéo"))
        self.transcript_btn.connect("clicked", lambda *_: self.save_transcript())
        self.transcript_btn.set_no_show_all(True)
        toolbar.pack_start(self.transcript_btn, False, False, 0)

        self.dl_btn = Gtk.Button(label="⬇")
        self.dl_btn.set_tooltip_text(L("Télécharger : vidéo, musique, images, texte, page ; liste des téléchargements"))
        self._a11y_name(self.dl_btn, L("Téléchargements"))
        self.dl_btn.connect("clicked", lambda b: self._show_download_menu(b))
        toolbar.pack_start(self.dl_btn, False, False, 0)

        priv_btn = Gtk.Button.new_from_icon_name("security-high-symbolic", Gtk.IconSize.BUTTON)
        priv_btn.set_tooltip_text(L("Nouvel onglet privé (Ctrl+Maj+P)"))
        try:
            priv_btn.get_accessible().set_name(L("Nouvel onglet privé"))
        except Exception:
            pass
        priv_btn.connect("clicked", lambda *_: self.new_tab(self.settings.home_url, private=True))
        toolbar.pack_start(priv_btn, False, False, 0)

        bm_btn = Gtk.Button(label="★")
        bm_btn.set_tooltip_text(L("Afficher/masquer les favoris (Ctrl+B)"))
        try:
            bm_btn.get_accessible().set_name(L("Afficher ou masquer les favoris"))
        except Exception:
            pass
        bm_btn.connect("clicked", lambda *_: self._toggle_bookmarks_sidebar())
        toolbar.pack_start(bm_btn, False, False, 0)

        menu_btn = Gtk.Button.new_from_icon_name("open-menu-symbolic", Gtk.IconSize.BUTTON)
        menu_btn.set_tooltip_text(L("Menu (Alt ou F10)"))
        try:
            menu_btn.get_accessible().set_name(L("Menu principal"))
        except Exception:
            pass
        menu_btn.connect("clicked", self._show_menu)
        self.menu_btn = menu_btn
        toolbar.pack_start(menu_btn, False, False, 0)

        fs_btn = Gtk.Button.new_from_icon_name("view-fullscreen-symbolic", Gtk.IconSize.BUTTON)
        fs_btn.set_tooltip_text(L("Plein écran (F11) — utile pour les jeux"))
        try:
            fs_btn.get_accessible().set_name(L("Plein écran"))
        except Exception:
            pass
        fs_btn.connect("clicked", lambda *_: self.set_game_fullscreen(not self._fs_mode))
        toolbar.pack_start(fs_btn, False, False, 0)

        # Main content: sidebar (onglets OU favoris) + notebook on right
        main_h = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        vbox.pack_start(main_h, True, True, 0)

        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.sidebar = sidebar
        sidebar.set_size_request(240, -1)
        sidebar.set_border_width(4)
        main_h.pack_start(sidebar, False, False, 0)

        side_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        sidebar.pack_start(side_header, False, False, 0)
        self.side_tabs_btn = Gtk.ToggleButton(label=L("Onglets"))
        self.side_bm_btn = Gtk.ToggleButton(label=L("Favoris"))
        self.side_ai_btn = Gtk.ToggleButton(label="IA")
        self.side_ai_btn.set_tooltip_text(L("Carnet IA : questions, résumés, quiz (Ctrl+Maj+I)"))
        self._a11y_name(self.side_ai_btn, L("Carnet IA"))
        try:
            self.side_tabs_btn.set_name("pb-side-tabs")
            self.side_bm_btn.set_name("pb-side-bookmarks")
            self.side_ai_btn.set_name("pb-side-ai")
        except Exception:
            pass
        self.side_tabs_btn.set_active(True)
        self.side_bm_btn.set_active(False)
        self.side_tabs_btn.connect("toggled", self._on_sidebar_mode_toggled, "tabs")
        self.side_bm_btn.connect("toggled", self._on_sidebar_mode_toggled, "bookmarks")
        side_header.pack_start(self.side_tabs_btn, True, True, 0)
        self.side_ai_btn.connect("toggled", self._on_sidebar_mode_toggled, "ai")
        side_header.pack_start(self.side_bm_btn, True, True, 0)
        side_header.pack_start(self.side_ai_btn, True, True, 0)

        self.sidebar_stack = Gtk.Stack()
        self.sidebar_stack.set_transition_type(Gtk.StackTransitionType.NONE)
        sidebar.pack_start(self.sidebar_stack, True, True, 0)

        # --- Tabs view ---
        tabs_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.tab_store = Gtk.ListStore(str, int, GdkPixbuf.Pixbuf)  # title, page_index, icône
        self.tab_list = Gtk.TreeView(model=self.tab_store)
        self.tab_list.set_headers_visible(False)
        self.tab_list.set_name("pb-tab-list")
        self._a11y_name(self.tab_list, L("Onglets ouverts"))
        renderer = Gtk.CellRendererText()
        renderer.set_property("ellipsize", 3)
        col = Gtk.TreeViewColumn("Tab")
        icon_r = Gtk.CellRendererPixbuf()
        icon_r.set_padding(4, 0)
        col.pack_start(icon_r, False)
        col.add_attribute(icon_r, "pixbuf", 2)
        col.pack_start(renderer, True)
        col.add_attribute(renderer, "text", 0)
        col.set_expand(True)
        self.tab_list.append_column(col)

        # Petite croix de fermeture alignée à droite de chaque onglet.
        close_renderer = Gtk.CellRendererPixbuf()
        close_renderer.set_property("icon-name", "window-close-symbolic")
        try:
            close_renderer.set_property("stock-size", Gtk.IconSize.MENU)
        except Exception:
            pass
        close_col = Gtk.TreeViewColumn("", close_renderer)
        close_col.set_sizing(Gtk.TreeViewColumnSizing.FIXED)
        close_col.set_fixed_width(30)
        close_col.set_clickable(False)
        self.tab_list.append_column(close_col)

        self.tab_list.connect("cursor-changed", self._on_sidebar_select)
        self.tab_list.connect("button-press-event", self._on_tab_list_button)
        self.tab_list.connect("key-press-event", self._on_tab_list_key)

        tab_scroll = Gtk.ScrolledWindow()
        tab_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        tab_scroll.add(self.tab_list)
        tabs_box.pack_start(tab_scroll, True, True, 0)

        tab_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        tabs_box.pack_start(tab_btns, False, False, 0)
        side_new = Gtk.Button(label="+")
        side_new.set_tooltip_text(L("Nouvel onglet (Ctrl+T)"))
        side_new.set_size_request(-1, 38)
        try:
            side_new.get_style_context().add_class("sidebar-newtab")
        except Exception:
            pass
        try:
            side_new.get_accessible().set_name(L("Nouvel onglet"))
        except Exception:
            pass
        side_new.connect("clicked", lambda *_: self.new_tab(self.settings.home_url))
        tab_btns.pack_start(side_new, True, True, 0)
        self.sidebar_stack.add_named(tabs_box, "tabs")

        # --- Bookmarks view ---
        bm_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        # columns: display, url (empty for folder), kind ('folder'/'bookmark'), folder_name
        self.bm_store = Gtk.TreeStore(str, str, str, str, GdkPixbuf.Pixbuf)  # …, icône
        self.bm_tree = Gtk.TreeView(model=self.bm_store)
        self.bm_tree.set_headers_visible(False)
        self._a11y_name(self.bm_tree, L("Favoris"))
        renderer2 = Gtk.CellRendererText()
        renderer2.set_property("ellipsize", 3)
        col2 = Gtk.TreeViewColumn(L("Favori"))
        icon_r2 = Gtk.CellRendererPixbuf()
        icon_r2.set_padding(4, 0)
        col2.pack_start(icon_r2, False)
        col2.add_attribute(icon_r2, "pixbuf", 4)
        col2.pack_start(renderer2, True)
        col2.add_attribute(renderer2, "text", 0)
        self.bm_tree.set_tooltip_column(1)
        self.bm_tree.append_column(col2)
        self.bm_tree.connect("row-activated", self._on_bookmark_activated)
        self.bm_tree.connect("key-press-event", self._on_bm_tree_key)

        bm_scroll = Gtk.ScrolledWindow()
        bm_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        bm_scroll.add(self.bm_tree)
        bm_box.pack_start(bm_scroll, True, True, 0)

        bm_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        bm_box.pack_start(bm_btns, False, False, 0)
        for label, tip, cb in [
            ("＋", L("Ajouter la page actuelle (dans le dossier ou le projet choisi)"), self._add_bookmark_here),
            ("✎", L("Modifier le favori (F2)"), self._edit_selected_bookmark),
            ("🗑", L("Supprimer le favori (Suppr)"), self._delete_selected_bookmark),
            ("↑", L("Monter le favori"), lambda *_: self._move_selected_bookmark(-1)),
            ("↓", L("Descendre le favori"), lambda *_: self._move_selected_bookmark(1)),
            ("📁", L("Dossier / classer"), self._new_bookmark_folder),
        ]:
            b = Gtk.Button(label=label)
            b.set_tooltip_text(tip)
            self._a11y_name(b, tip)
            b.connect("clicked", cb)
            bm_btns.pack_start(b, True, True, 0)
        bm_close = Gtk.Button(label=L("Fermer favoris"))
        bm_close.set_tooltip_text(L("Fermer les favoris et revenir aux onglets"))
        bm_close.connect("clicked", lambda *_: self._set_sidebar_mode("tabs"))
        bm_box.pack_start(bm_close, False, False, 0)

        self.sidebar_stack.add_named(bm_box, "bookmarks")
        self._sidebar_mode = "tabs"
        self.sidebar_stack.set_visible_child_name("tabs")

        # --- Mail folders view (shown when viewing pb://mail) ---
        mail_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        mail_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        mail_box.pack_start(mail_hdr, False, False, 0)
        self.mail_sidebar_label = Gtk.Label(label=L("Dossiers mail"), xalign=0)
        mail_hdr.pack_start(self.mail_sidebar_label, True, True, 0)
        mail_refresh = Gtk.Button(label="↻")
        mail_refresh.set_tooltip_text(L("Rafraîchir les dossiers"))
        self._a11y_name(mail_refresh, L("Rafraîchir les dossiers mail"))
        mail_refresh.connect("clicked", lambda *_: self._mail_refresh_folders_async())
        mail_hdr.pack_start(mail_refresh, False, False, 0)
        self.mail_folder_listbox = Gtk.ListBox()
        self.mail_folder_listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self._a11y_name(self.mail_folder_listbox, L("Dossiers mail"))
        self.mail_folder_listbox.connect("row-activated", self._on_mail_folder_activated)
        mail_scroll = Gtk.ScrolledWindow()
        mail_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        mail_scroll.add(self.mail_folder_listbox)
        mail_box.pack_start(mail_scroll, True, True, 0)
        self.mail_sidebar_box = mail_box
        self.mail_sidebar_box.set_no_show_all(True)
        sidebar.pack_start(self.mail_sidebar_box, False, True, 0)
        self.mail_sidebar_box.hide()

        self.notebook = Gtk.Notebook()
        self.notebook.set_scrollable(True)
        self.notebook.set_show_tabs(False)  # vertical sidebar is used instead
        self.notebook.connect("switch-page", lambda *_: GLib.idle_add(self._on_tab_switched))
        # Mode plein écran (jeux) : la page occupe toute la fenêtre, avec un bouton flottant pour en sortir.
        self.content_overlay = Gtk.Overlay()
        self.content_overlay.add(self.notebook)
        self.fs_exit_revealer = Gtk.Revealer()
        self.fs_exit_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_LEFT)
        self.fs_exit_revealer.set_reveal_child(False)
        self.fs_exit_revealer.set_halign(Gtk.Align.END)
        self.fs_exit_revealer.set_valign(Gtk.Align.START)
        self.fs_exit_revealer.set_margin_top(10)
        self.fs_exit_revealer.set_margin_end(14)
        fs_exit_btn = Gtk.Button(label=L("✕ Quitter le plein écran (F11)"))
        fs_exit_btn.set_tooltip_text(L("Revenir à l'affichage normal"))
        fs_exit_btn.connect("clicked", lambda *_: self.set_game_fullscreen(False))
        self.fs_exit_revealer.add(fs_exit_btn)
        self.content_overlay.add_overlay(self.fs_exit_revealer)
        try:
            self.content_overlay.set_overlay_pass_through(self.fs_exit_revealer, True)
        except Exception:
            pass
        # Adresse du lien survolé, en bas de la page : on voit où il mène avant de cliquer.
        self.link_label = Gtk.Label()
        self.link_label.set_name('pb-link')
        self.link_label.set_ellipsize(3)            # Pango.EllipsizeMode.END : fenêtre très étroite
        self.link_label.set_valign(Gtk.Align.END)
        self.link_label.set_halign(Gtk.Align.START)
        self.link_label.set_no_show_all(True)
        css = Gtk.CssProvider()
        css.load_from_data(b"#pb-link{background:#1b2a4a;color:#fff;padding:4px 10px;font-size:13px}")
        self.link_label.get_style_context().add_provider(css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.content_overlay.add_overlay(self.link_label)
        self.content_overlay.set_overlay_pass_through(self.link_label, True)
        main_h.pack_start(self.content_overlay, True, True, 0)
        self._refresh_sidebar()

        self.status = Gtk.Label(label=L("Prêt"))
        self.status.set_selectable(True)     # lisible au clavier (Tab) par les lecteurs d'écran
        self.status.set_can_focus(False)
        self.status.set_xalign(0)
        self.status.set_margin_start(6)
        self.status.set_margin_end(6)
        self.status.set_margin_top(2)
        self.status.set_margin_bottom(2)
        vbox.pack_start(self.status, False, False, 0)

        # Petit indicateur visible pendant les chargements (évite les clics répétés).
        self.loading_revealer = Gtk.Revealer()
        self.loading_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_UP)
        self.loading_revealer.set_reveal_child(False)
        loading_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        loading_box.set_margin_start(8)
        loading_box.set_margin_end(8)
        loading_box.set_margin_bottom(4)
        self.loading_spinner = Gtk.Spinner()
        self.loading_label = Gtk.Label(label="")
        self.loading_label.set_xalign(0)
        loading_box.pack_start(self.loading_spinner, False, False, 0)
        loading_box.pack_start(self.loading_label, True, True, 0)
        self.loading_revealer.add(loading_box)
        vbox.pack_start(self.loading_revealer, False, False, 0)
        self._loading_msgs = [
            ("🐢", L("Ça arrive, on charge la page...")),
            ("🚀", L("Décollage en cours...")),
            ("🦆", L("La page traverse le réseau...")),
            ("☕", L("Petite pause café pendant le chargement...")),
            ("🛸", L("Contact avec le serveur...")),
            ("🐇", L("On fonce récupérer la page...")),
            ("🎈", L("Presque là...")),
        ]
        self._loading_msg_index = 0
        self._loading_timer_id = None

        # Keyboard shortcuts (basic accessibility/navigation)
        accel = Gtk.AccelGroup()
        self.add_accel_group(accel)

        def add_accel(key, cb, ctrl=True, shift=False, alt=False):
            mod = Gdk.ModifierType.CONTROL_MASK if ctrl else Gdk.ModifierType(0)
            if shift:
                mod |= Gdk.ModifierType.SHIFT_MASK
            if alt:
                mod |= Gdk.ModifierType.MOD1_MASK
            accel.connect(Gdk.keyval_from_name(key), mod, Gtk.AccelFlags.VISIBLE, lambda *_: (cb(), True))

        add_accel('l', self._focus_url_entry)
        # Échap n'est pas un raccourci global : il doit d'abord fermer ce qui est ouvert dans la page.
        self.connect("key-press-event", self._on_window_key_press)
        self.connect("key-release-event", self._on_window_key_release)
        self.connect_after("key-press-event", self._on_window_key_after)
        self.connect("focus-out-event", lambda *_: setattr(self, '_alt_alone', False))
        self._watch_desktop_contrast()
        add_accel('F11', lambda: self.set_game_fullscreen(not self._fs_mode), ctrl=False)
        add_accel('t', lambda: self.new_tab(self.settings.home_url))
        add_accel('w', self._close_current_tab)
        add_accel('r', lambda: self.current_webview().reload())
        add_accel('f', self._focus_url_entry)
        add_accel('d', self._focus_url_entry, ctrl=False, alt=True)
        add_accel('Left', self._go_back, ctrl=False, alt=True)
        add_accel('Right', lambda: self.current_webview().go_forward(), ctrl=False, alt=True)
        add_accel('Home', lambda: self.open_url(self.settings.home_url or "pb://home"), ctrl=False, alt=True)
        add_accel('F5', lambda: self.current_webview().reload(), ctrl=False)
        add_accel('F6', lambda: self._cycle_focus_zone(1), ctrl=False)
        add_accel('F6', lambda: self._cycle_focus_zone(-1), ctrl=False, shift=True)
        add_accel('F10', self._show_menu_from_keyboard, ctrl=False)
        add_accel('F1', self._show_shortcuts, ctrl=False)
        add_accel('b', self._toggle_bookmarks_sidebar)
        add_accel('p', lambda: self.new_tab(self.settings.home_url, private=True), shift=True)
        add_accel('b', lambda: self.new_tab('pb://books'), shift=True)
        add_accel('e', lambda: self.new_tab('pb://files'), shift=True)
        add_accel('i', self.toggle_ask, shift=True)
        add_accel('d', self._add_bookmark_current)
        add_accel('p', self._print_page)
        add_accel('j', self._show_downloads)
        add_accel('h', lambda: self.open_url(self.settings.home_url))
        add_accel('Tab', self._next_tab, ctrl=True, shift=False)
        add_accel('ISO_Left_Tab', self._prev_tab, ctrl=True, shift=True)
        add_accel('plus', lambda: self._adjust_zoom(0.1))
        add_accel('equal', lambda: self._adjust_zoom(0.1))
        add_accel('KP_Add', lambda: self._adjust_zoom(0.1))
        add_accel('KP_Subtract', lambda: self._adjust_zoom(-0.1))
        add_accel('minus', lambda: self._adjust_zoom(-0.1))
        add_accel('0', self._reset_zoom)

    def current_tab(self) -> BrowserTab | None:
        page = self.notebook.get_current_page()
        if page < 0:
            return None
        widget = self.notebook.get_nth_page(page)
        return getattr(widget, "_pb_tab", None)

    def current_webview(self) -> WebKit2.WebView:
        tab = self.current_tab()
        if tab:
            return tab.webview
        self.new_tab(self.settings.home_url)
        return self.current_tab().webview  # type: ignore

    def _on_escape(self, *_args):
        if self._fs_mode:
            self.set_game_fullscreen(False)
            return
        self._stop_loading()

    # --- accessibilité clavier / lecteurs d'écran -------------------------------------------------
    @staticmethod
    def _a11y_name(widget, name: str, description: str = ''):
        """Nom lu par le lecteur d'écran (Orca, NVDA) pour un widget."""
        try:
            acc = widget.get_accessible()
            if acc is not None:
                acc.set_name(name)
                if description:
                    acc.set_description(description)
        except Exception:
            pass

    def _focus_url_entry(self):
        if self._fs_mode:
            self.set_game_fullscreen(False)
        self.url_entry.grab_focus()
        self.url_entry.select_region(0, -1)

    def _focus_page(self):
        tab = self.current_tab()
        if tab is not None:
            tab.webview.grab_focus()

    def _focus_sidebar(self) -> bool:
        if self._is_mail_context() and self.mail_sidebar_box.get_visible():
            rows = self.mail_folder_listbox.get_children()
            if rows:
                row = self.mail_folder_listbox.get_selected_row() or rows[0]
                row.grab_focus()
                return True
        if not self.sidebar.get_visible():
            return False
        if getattr(self, "_sidebar_mode", "tabs") == "ai":
            self._ui_ask_panel().focus()
        elif getattr(self, "_sidebar_mode", "tabs") == "bookmarks":
            self.bm_tree.grab_focus()
            if self.bm_tree.get_cursor()[0] is None and len(self.bm_store):
                self.bm_tree.set_cursor(Gtk.TreePath(0))
        else:
            self.tab_list.grab_focus()
            cur = self.notebook.get_current_page()
            if 0 <= cur < len(self.tab_store):
                self.tab_list.set_cursor(Gtk.TreePath(cur))
        return True

    def _focus_zone(self) -> int:
        """0 = barre d'outils, 1 = barre latérale, 2 = page."""
        w = self.get_focus()
        if w is None:
            return 2
        if w.is_ancestor(self.sidebar) or w is self.sidebar:
            return 1
        if w.is_ancestor(self.toolbar) or w is self.toolbar:
            return 0
        return 2

    def _cycle_focus_zone(self, direction: int = 1):
        """F6 / Maj+F6 : barre d'adresse → onglets (ou favoris) → page → barre d'adresse."""
        if self._fs_mode:
            self._focus_page()
            return
        zone = self._focus_zone()
        for step in (1, 2, 3):
            nxt = (zone + direction * step) % 3
            if nxt == 0:
                self._focus_url_entry()
                return
            if nxt == 1 and self._focus_sidebar():
                return
            if nxt == 2:
                self._focus_page()
                return

    def _show_menu_from_keyboard(self):
        if self._fs_mode:
            self.set_game_fullscreen(False)
        self._show_menu(getattr(self, 'menu_btn', None))

    def _show_shortcuts(self):
        self._message(L("Raccourcis clavier"), a11y.shortcuts_text())

    def _on_window_key_press(self, _win, event):
        key = event.keyval
        mods = event.state & Gtk.accelerator_get_default_mod_mask()
        # Alt seul (appuyé puis relâché) ouvre le menu, comme sous Windows.
        if key in (Gdk.KEY_Alt_L, Gdk.KEY_Alt_R) and not (mods & ~Gdk.ModifierType.MOD1_MASK):
            self._alt_alone = True
            return False
        self._alt_alone = False
        if key == Gdk.KEY_Escape and not mods and self._fs_mode:
            self.set_game_fullscreen(False)
            return True
        return False

    def _on_window_key_release(self, _win, event):
        if event.keyval in (Gdk.KEY_Alt_L, Gdk.KEY_Alt_R) and getattr(self, '_alt_alone', False):
            self._alt_alone = False
            self._show_menu_from_keyboard()
            return True
        self._alt_alone = False
        return False

    def _on_window_key_after(self, _win, event):
        """Échap que la page n'a pas utilisé : arrêter le chargement."""
        if event.keyval == Gdk.KEY_Escape and not (event.state & Gtk.accelerator_get_default_mod_mask()):
            self._on_escape()
            return True
        return False

    def _on_url_entry_key(self, entry, event):
        if event.keyval != Gdk.KEY_Escape:
            return False
        tab = self.current_tab()
        current = (getattr(tab, '_internal_uri', '') or tab.uri) if tab else ''
        if entry.get_text() != current:
            entry.set_text(current or '')       # 1er Échap : annule la saisie
            entry.select_region(0, -1)
        else:
            self._focus_page()                  # 2e Échap : retour à la page
        return True

    def _on_bm_tree_key(self, tree, event):
        """Flèches → / ← : ouvrir / fermer un dossier ; Suppr : supprimer ; F2 : modifier."""
        key = event.keyval
        if event.state & Gtk.accelerator_get_default_mod_mask():
            return False
        path, _col = tree.get_cursor()
        if path is None:
            return False
        it = self.bm_store.get_iter(path)
        is_folder = self.bm_store.iter_has_child(it)
        if key == Gdk.KEY_Right and is_folder:
            if not tree.row_expanded(path):
                tree.expand_row(path, False)
            elif self.bm_store.iter_has_child(it):
                child = path.copy()
                child.down()
                tree.set_cursor(child)
            return True
        if key == Gdk.KEY_Left:
            if is_folder and tree.row_expanded(path):
                tree.collapse_row(path)
            elif path.get_depth() > 1:
                parent = path.copy()
                parent.up()
                tree.set_cursor(parent)
            return True
        if key in (Gdk.KEY_Delete, Gdk.KEY_KP_Delete):
            self._delete_selected_bookmark()
            return True
        if key == Gdk.KEY_F2:
            self._edit_selected_bookmark()
            return True
        return False

    def _update_window_title(self):
        tab = self.current_tab()
        title = (tab.title or '').strip() if tab else ''
        prefix = L('Onglet privé — ') if (tab and tab.private) else ''
        try:
            if title == 'Private Browser':
                title = ''
            self.set_title(prefix + (title + ' — ' if title else '') + 'Private Browser')
        except Exception:
            pass

    def set_game_fullscreen(self, on: bool):
        """Plein écran du navigateur : la page occupe toute la fenêtre (barres masquées)."""
        on = bool(on)
        if on == self._fs_mode:
            return
        self._fs_mode = on
        try:
            if on:
                for widget in (self.toolbar, self.sidebar, self.status):
                    widget.hide()
                self.fullscreen()
            else:
                self.unfullscreen()
                for widget in (self.toolbar, self.sidebar, self.status):
                    widget.show()
        except Exception as exc:
            print('fullscreen error:', exc)
        try:
            self.fs_exit_revealer.set_reveal_child(on)
        except Exception:
            pass

    def _stop_loading(self, *_args):
        tab = self.current_tab()
        if not tab:
            return
        try:
            tab.webview.stop_loading()
        except Exception:
            pass
        try:
            self.set_loading_state(tab, False, 100)
        except Exception:
            pass
        self.update_status()

    def _go_back(self, *_args):
        tab = self.current_tab()
        if not tab:
            return
        try:
            if tab.webview.can_go_back():
                tab.webview.go_back()
                return
        except Exception:
            pass
        # Fallback for internal pb:// pages (load_html history can be inconsistent).
        if (tab._internal_uri or '').startswith('pb://') and tab._internal_uri != 'pb://home':
            tab.load('pb://home')

    def new_tab(self, url: str, private: bool = False, background: bool = False, context=None, opener=None):
        tab = BrowserTab(self, private=private, context=context, opener=opener)
        tab.scrolled._pb_tab = tab
        label = Gtk.Label(label=(L("🔒 Private Tab") if private else "New Tab"))
        idx = self.notebook.append_page(tab.scrolled, label)
        self.notebook.show_all()
        if not background:
            self.notebook.set_current_page(idx)
        self._refresh_sidebar()
        if opener is None:          # sinon la page de départ choisit elle-même l'adresse
            tab.load(self._normalize_url(url))
        return tab

    def close_popup(self, tab, opener) -> bool:
        """Le site ferme sa fenêtre (connexion terminée) : retour à la page de départ."""
        if tab in self._tabs:
            shown = tab is self.current_tab()
            self.close_tab(tab)
            back = next((t for t in self._tabs if t.webview is opener), None)
            if shown and back is not None:
                self.notebook.set_current_page(self.notebook.page_num(back.scrolled))
        return False

    def close_tab(self, tab: BrowserTab):
        if not self.text_confirm_close(tab):
            return
        # Stop media/network activity before dropping the tab (prevents audio continuing after close).
        try:
            tab._stop_media()
        except Exception:
            pass
        try:
            tab.webview.stop_loading()
        except Exception:
            pass
        try:
            tab.webview.try_close()
        except Exception:
            pass
        try:
            tab.webview.load_uri("about:blank")
        except Exception:
            pass
        try:
            if hasattr(tab.webview, "set_is_muted"):
                tab.webview.set_is_muted(True)
        except Exception:
            pass
        for i in range(self.notebook.get_n_pages()):
            page = self.notebook.get_nth_page(i)
            if getattr(page, "_pb_tab", None) is tab:
                self.notebook.remove_page(i)
                try:
                    self._tabs.remove(tab)
                except ValueError:
                    pass
                break
        try:
            tab.webview.destroy()
        except Exception:
            pass
        try:
            tab.scrolled.destroy()
        except Exception:
            pass
        if self.notebook.get_n_pages() == 0:
            self.new_tab(self.settings.home_url)
        self._refresh_sidebar()

    def update_tab_label(self, tab: BrowserTab):
        self._refresh_sidebar()
        if tab is self.current_tab():
            self._update_window_title()

    def _normalize_url(self, text: str) -> str:
        t = (text or "").strip()
        if not t:
            return self.settings.home_url
        if " " in t or ("." not in t and ":" not in t):
            from urllib.parse import quote_plus

            return self.settings.search_url.format(query=quote_plus(t))
        if t.startswith("http://"):
            if self.settings.https_only:
                t = "https://" + t[len("http://"):]
            t = clean_url(t)
        elif t.startswith(("https://",)):
            t = clean_url(t)
        elif t.startswith(("about:", "file:", "pb:")):
            # Canonicalize pb:videos (spec form) to pb://videos (current internal form).
            tl = t.lower()
            if tl == 'pb:videos' or tl.startswith('pb:videos?') or tl.startswith('pb:videos#') or tl.startswith('pb:videos/'):
                rest = t[len('pb:videos'):]
                if rest.startswith('/'):
                    return 'pb://videos' + rest
                return 'pb://videos' + rest
            return t
        else:
            t = clean_url("https://" + t)

        # Do not redirect on manual URL entry by default; redirects happen on link clicks.
        # This avoids breaking embeds/sites the user explicitly asked for.
        return t

    def open_url(self, url: str):
        tab = self.current_tab()
        if tab:
            tab.load(self._normalize_url(url))

    def _ui_show_tab(self, tab) -> bool:
        """Passe à cet onglet ; False s'il n'est plus là."""
        for i in range(self.notebook.get_n_pages()):
            if getattr(self.notebook.get_nth_page(i), '_pb_tab', None) is tab:
                self.notebook.set_current_page(i)
                return True
        return False

    def open_url_in_new_tab(self, url: str):
        tab = self.current_tab()
        if tab is not None:
            tab._open_link_tab(url)     # reste privé si l'onglet actuel est privé
        else:
            self.new_tab(url)

    # --- téléchargements (page et historique : ui_linux.downloads_ui) ---
    def _show_downloads(self, *_args):
        for i in range(self.notebook.get_n_pages()):
            tab = getattr(self.notebook.get_nth_page(i), '_pb_tab', None)
            if tab is not None and (tab._internal_uri or '') == 'pb://downloads':
                self.notebook.set_current_page(i)
                tab.load('pb://downloads')
                return
        self.new_tab('pb://downloads')

    def _dl_button_update(self, active) -> None:
        self.dl_btn.set_label(self._dl_button_text(active))
        n = len(active) + getattr(self, '_dl_waiting', 0)
        name = L('Téléchargements') + (f', {n} en cours' if n else '')
        if name != getattr(self, '_dl_name', ''):       # le nom lu par Orca ne change pas à chaque tour du cercle
            self._dl_name = name
            self._a11y_name(self.dl_btn, name)

    def _dl_animated(self) -> bool:
        s = Gtk.Settings.get_default()      # « Réduire les animations » du bureau
        return s is None or bool(s.get_property('gtk-enable-animations'))

    def _dl_open_path(self, path) -> None:
        Gio.AppInfo.launch_default_for_uri(path.as_uri(), None)

    def _dl_start_url(self, url: str) -> None:
        self.web_context.download_uri(url)

    def _dl_ask_path(self, name: str, private: bool = False):
        chooser = Gtk.FileChooserDialog(title=L("Enregistrer le fichier"), parent=self, action=Gtk.FileChooserAction.SAVE)
        chooser.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_SAVE, Gtk.ResponseType.OK)
        chooser.set_do_overwrite_confirmation(True)
        chooser.set_current_folder(str(self.download_folder(name, private)))
        chooser.set_current_name(name)
        r = chooser.run()
        path = chooser.get_filename()
        chooser.destroy()
        return path if r == Gtk.ResponseType.OK and path else None

    def _dl_started(self, _context, download, private: bool) -> None:
        from core import downloads as dlmod
        if self.text_take_download(download):
            return
        if self.pdf_take_download(download):
            return      # PDF téléchargé seulement pour être affiché (dossier temporaire)
        state = {'item': None}

        def total():
            resp = download.get_response()
            return int(resp.get_content_length()) if resp is not None else 0

        def decide(dl, suggested):
            view = dl.get_web_view()
            for tab in list(self._tabs):
                # Onglet ouvert par ce lien et resté vide : inutile de le garder.
                if tab.webview is view and tab._link_tab and len(self._tabs) > 1:
                    tab._link_tab = False
                    GLib.idle_add(lambda t=tab: (self.close_tab(t), False)[1])
            name = dlmod.safe_name(suggested)
            if self.downloads_ask():
                path = self._dl_ask_path(name, private)
                if not path:
                    dl.cancel()
                    return True
                dl.set_allow_overwrite(True)        # remplacement confirmé dans la fenêtre
            else:
                path = str(dlmod.unique_path(self.download_folder(name, private), name))
            state['item'] = self.dl_begin(dl.get_request().get_uri() or '', path, dl.cancel, private=private, total=total())
            dl.set_destination(GLib.filename_to_uri(path, None))
            return True

        def received(dl, _length):
            if state['item'] is not None:
                self.dl_progress(state['item'], dl.get_received_data_length(), total())

        def failed(_dl, error):
            if state['item'] is not None:
                cancelled = error.matches(WebKit2.DownloadError.quark(), WebKit2.DownloadError.CANCELLED_BY_USER)
                self.dl_end(state['item'], dlmod.CANCELLED if cancelled else dlmod.FAILED, '' if cancelled else error.message)

        def finished(_dl):      # émis aussi après un échec : dl_end ignore alors cet appel
            it = state['item']
            if it is None or it.state != dlmod.ACTIVE:
                return
            # Connexion coupée : WebKit annonce quand même « terminé ». On compare avec la taille annoncée.
            size, expected = _dl.get_received_data_length(), total()
            try:
                encoded = bool(download.get_response().get_http_headers().get_one('Content-Encoding'))
            except Exception:
                encoded = False
            if expected > 0 and size < expected and not encoded:
                self.dl_end(it, dlmod.FAILED, 'fichier incomplet' if self._effective_lang() != 'en' else 'incomplete file')
            else:
                self.dl_end(it, dlmod.DONE)

        download.connect('decide-destination', decide)
        download.connect('received-data', received)
        download.connect('failed', failed)
        download.connect('finished', finished)

    def _on_url_activate(self, _entry):
        self.open_url(self.url_entry.get_text())
        self._focus_page()   # comme les autres navigateurs : on continue dans la page

    def _ui_transcript_state(self, busy: bool) -> None:
        self.transcript_btn.set_label("⏳" if busy else "📝")
        self.transcript_btn.set_sensitive(not busy)

    def _update_yt_alt_buttons(self, url: str):
        box = getattr(self, 'yt_alt_box', None)
        inner = getattr(self, 'yt_alt_buttons_box', None)
        if box is None or inner is None:
            return
        # clear previous buttons
        for child in list(inner.get_children()):
            try:
                inner.remove(child)
                child.destroy()
            except Exception:
                pass
        targets = []
        try:
            if is_youtube_url(url or ''):
                targets = youtube_alt_targets(url or '', self.settings)
        except Exception:
            targets = []
        # Don't show the current host as redundant? keep all; user can choose.
        if not targets:
            box.hide()
            return
        # Avoid showing buttons when only one target
        if len(targets) <= 1:
            box.hide()
            return
        cur = (url or '').strip()
        for label, target in targets:
            if target == cur:
                continue
            b = Gtk.Button(label=label)
            b.set_tooltip_text(target)
            b.connect('clicked', lambda _b, u=target: self.open_url(u))
            inner.pack_start(b, False, False, 0)
        inner.show_all()
        box.show_all()

    def sync_url_entry(self, tab: BrowserTab):
        cur = self.current_tab()
        if cur is tab:
            self.url_entry.set_text(tab.uri)
            self._update_yt_alt_buttons(tab.uri)
            from core.videotext import is_video
            self.transcript_btn.set_visible(is_video(tab.uri or ''))

    def should_allow(self, url: str, tab: BrowserTab, count: bool = True, record_only: bool = False) -> bool:
        if not url or url.startswith(("about:", "data:", "blob:", "pb:", "file:")):
            return True
        if not self.settings.adblock_enabled:
            return True
        decision = self.blocker.check_url(url)
        if decision.blocked:
            if count:
                tab.blocked_requests += 1
                self.settings.blocked_count += 1
                try:
                    add_blocked_event(self.base_dir, domain_from_url(url), url=url, reason=decision.reason)
                except Exception:
                    pass
            # record_only used for subresource metric path: content filter does the real block
            return False if not record_only else True
        return True

    def _tick_loading_message(self):
        try:
            if not self.loading_revealer.get_reveal_child():
                self._loading_timer_id = None
                return False
            emoji, msg = self._loading_msgs[self._loading_msg_index % len(self._loading_msgs)]
            self._loading_msg_index += 1
            tab = self.current_tab()
            host = domain_from_url(tab.uri) if tab else ""
            suffix = f" ({host})" if host and host != '-' else ""
            self.loading_label.set_text(f"{emoji}  {msg}{suffix}")
        except Exception:
            pass
        return True

    def _show_stop(self, on: bool) -> None:
        """Bouton « Arrêter » : seulement si le chargement dure, pour ne pas clignoter à chaque page."""
        timer, self._stop_timer = getattr(self, '_stop_timer', None), None
        if timer:
            GLib.source_remove(timer)
        if not on:
            if self.stop_btn.is_focus():        # le clavier ne se retrouve pas nulle part
                self.current_webview().grab_focus()
            self.stop_btn.hide()
        elif not self.stop_btn.get_visible():
            def show():
                self._stop_timer = None
                self.stop_btn.show()
                return False
            self._stop_timer = GLib.timeout_add(250, show)

    def set_loading_state(self, tab: BrowserTab, loading: bool, progress: int = 0):
        try:
            cur = self.current_tab()
            if cur is not tab:
                return
            self._show_stop(loading)
            if loading:
                if not self.loading_revealer.get_reveal_child():
                    self.loading_revealer.set_reveal_child(True)
                    self.loading_spinner.start()
                    # show first message immediately
                    self._loading_msg_index = 0
                    self._tick_loading_message()
                    if self._loading_timer_id is None:
                        self._loading_timer_id = GLib.timeout_add(900, self._tick_loading_message)
                try:
                    self.url_entry.set_progress_fraction(max(0.0, min(1.0, float(progress) / 100.0)))
                except Exception:
                    pass
            else:
                self.loading_revealer.set_reveal_child(False)
                self.loading_spinner.stop()
                try:
                    self.url_entry.set_progress_fraction(0.0)
                except Exception:
                    pass
                if self._loading_timer_id is not None:
                    try:
                        GLib.source_remove(self._loading_timer_id)
                    except Exception:
                        pass
                    self._loading_timer_id = None
        except Exception:
            pass

    def update_status(self):
        tab = self.current_tab()
        if not tab:
            return
        priv = "PRIVATE" if tab.private else "normal"
        dns = "AdGuard DoH" if self.settings.dns_blocking_enabled else "DNS off"
        ab = "on" if self.settings.adblock_enabled else "off"
        filt = "filter:on" if (self.content_filter is not None and self.settings.adblock_enabled) else "filter:off"
        host = domain_from_url(tab.uri)
        host = host or "-"
        try:
            self.shield_btn.set_label(f"🛡 {tab.blocked_requests}")
            self.shield_btn.set_tooltip_text(L(f"Bloqués sur cet onglet : {tab.blocked_requests}. Cliquer pour les réglages du site."))
            n = tab.blocked_requests
            self._a11y_name(self.shield_btn, L(f"Protections de ce site, {n} élément{'s' if n > 1 else ''} bloqué{'s' if n > 1 else ''}"))
        except Exception:
            pass
        self._update_window_title()
        self.status.set_text(
            f"Mode: {priv} | DNS: {dns} | Adblock: {ab} ({filt}) | Site: {host} | Blocked tab: {tab.blocked_requests} | Total: {self.settings.blocked_count}"
        )

    def _show_menu(self, button):
        _popup_menu(self._main_menu(), button)

    def _main_menu(self):
        menu = Gtk.Menu()
        on_mac = sys.platform == 'darwin'       # commandes sans effet sur Mac, masquées : voir macos_technicaldoc.md

        def add_item(parent, label, cb):
            item = Gtk.MenuItem(label=label)
            item.connect("activate", lambda *_: cb())
            item.show()
            parent.append(item)

        def add_submenu(parent, label):
            item = Gtk.MenuItem(label=label)
            sub = Gtk.Menu()
            item.set_submenu(sub)
            item.show()
            parent.append(item)
            return sub

        # Fichier
        m_file = add_submenu(menu, L("Fichier"))
        add_item(m_file, L("Nouvel onglet"), lambda: self.new_tab(self.settings.home_url))
        add_item(m_file, L("Nouvel onglet privé"), lambda: self.new_tab(self.settings.home_url, private=True))
        add_item(m_file, L("Ouvrir l'accueil (favoris)"), lambda: self.open_url('pb://home'))
        add_item(m_file, L("Imprimer..."), self._print_page)
        add_item(m_file, L("Exporter en PDF..."), self._export_page_pdf)
        add_item(m_file, L("Enregistrer la page (snapshot MHTML)..."), self._save_page_snapshot)
        add_item(m_file, L("Enregistrer la transcription de la vidéo..."), self.save_transcript)
        add_item(m_file, L("Télécharger la vidéo, la musique, les images ou le texte..."), self.save_social)
        add_item(m_file, L("Partager sur Nostr (nouvelle note)..."), self._share_page_nostr)
        add_item(m_file, L("Fermer l'onglet"), self._close_current_tab)
        add_item(m_file, L("Quitter"), self._quit)

        # Édition
        m_edit = add_submenu(menu, L("Édition"))
        add_item(m_edit, L("Copier l'URL de la page"), self._copy_current_url)
        add_item(m_edit, L("Définir la page actuelle comme accueil"), self._set_home_current)

        # Affichage
        m_view = add_submenu(menu, L("Affichage"))
        add_item(m_view, L("Recharger la page"), lambda: self.current_webview().reload())
        add_item(m_view, L("Aller à l'accueil"), lambda: self.open_url(self.settings.home_url))
        m_discover = add_submenu(m_view, L("Découvrir"))
        add_item(m_discover, L("Page actualités (RSS)"), lambda: self.open_url('pb://news'))
        add_item(m_discover, L("Page météo"), lambda: self.open_url('pb://weather'))
        add_item(m_discover, L("TV en direct (pb://tv)"), lambda: self.open_url('pb://tv'))
        add_item(m_discover, L("Page musique (radios)"), lambda: self.open_url('pb://music'))
        add_item(m_discover, L("Vidéos (pb://videos, expérimental)"), lambda: self.open_url('pb://videos'))
        add_item(m_discover, L("Images : albums, étiquettes, diaporama"), lambda: self.open_url('pb://images'))
        add_item(m_discover, L("Livres : chercher, lire, écouter (Ctrl+Maj+B)"), lambda: self.open_url('pb://books'))
        add_item(m_discover, L("Page jeux (Play)"), lambda: self.open_url('pb://play'))
        m_mine = add_submenu(m_view, L("Mes fichiers et IA"))
        add_item(m_mine, L("Mes fichiers : liens, projets, recherche (Ctrl+Maj+E)"), lambda: self.open_url('pb://files'))
        add_item(m_mine, L("Carnet IA : questions, résumés, quiz, podcast (Ctrl+Maj+I)"), lambda: self.toggle_ask(True))
        add_item(m_mine, L("Atelier : créer un cours, un podcast ou un plan avec l’IA"), lambda: self.open_url('pb://studio'))
        add_item(m_mine, L("Téléchargements (Ctrl+J)"), self._show_downloads)
        add_item(m_mine, L("Mots de passe (importer, exporter)"), lambda: self.open_url('pb://passwords'))
        m_talk = add_submenu(m_view, L("Communiquer"))
        add_item(m_talk, L("Page messagerie (Mail)"), lambda: self.open_url('pb://mail'))
        add_item(m_talk, L("DM Nostr (messages privés)"), lambda: self.open_url('pb://dm'))
        add_item(m_talk, L("Forums Nostr (publics)"), lambda: self.open_url('pb://forums'))
        add_item(m_talk, L("Fil public Nostr (notes, articles, abonnements)"), lambda: self.open_url('pb://feed'))
        add_item(m_talk, L("Petites annonces Nostr (NIP-99)"), lambda: self.open_url('pb://ads'))
        add_item(m_talk, L("Contacts (notes + score de confiance)"), lambda: self.open_url('pb://contacts'))
        add_item(m_view, L("Plein écran (F11)"), lambda: self.set_game_fullscreen(not self._fs_mode))
        m_zoom = add_submenu(m_view, L("Zoom et lisibilité"))
        add_item(m_zoom, L("Zoom avant (Ctrl+)"), lambda: self._adjust_zoom(0.1))
        add_item(m_zoom, L("Zoom arrière (Ctrl-)"), lambda: self._adjust_zoom(-0.1))
        add_item(m_zoom, L("Zoom par défaut (Ctrl+0)"), lambda: self._reset_zoom())
        add_item(m_zoom, L("Taille du texte, zoom et contraste..."), self._readability_dialog)

        # Historique
        m_hist = add_submenu(menu, L("Historique"))
        add_item(m_hist, L("Afficher l'historique..."), self._show_history)
        add_item(m_hist, L("Effacer historique et stats de blocage"), self._clear_history_stats)

        # Marque-pages
        m_bm = add_submenu(menu, L("Marque-pages"))
        add_item(m_bm, L("Ajouter la page actuelle"), self._add_bookmark_current)
        add_item(m_bm, L("Gérer les marque-pages..."), self._manage_bookmarks)
        add_item(m_bm, L("Importer favoris et mots de passe..."), lambda: self.open_url('pb://import'))
        add_item(m_bm, L("Ouvrir le fichier des marque-pages (JSON)"), self._open_bookmarks_file)

        # Profils
        m_profiles = add_submenu(menu, L("Profils"))
        add_item(m_profiles, L("Identités / comptes (Nostr + I2P)..."), self._show_identities_dialog)
        add_item(m_profiles, L("Créer un compte (Nostr + I2P + avatar)..."), self._create_identity_dialog)
        add_item(m_profiles, L("Ouvrir le dossier du profil"), self._open_profile_folder)
        add_item(m_profiles, L("Exporter paramètres/marque-pages/historique..."), self._export_data)

        # Outils
        m_tools = add_submenu(menu, L("Outils"))
        m_block = add_submenu(m_tools, L("Blocage et filtres"))
        add_item(m_block, L("Autoriser ce site (liste blanche)"), self._allow_current_site)
        add_item(m_block, L("Bloquer ce site (liste noire)"), self._block_current_site)
        add_item(m_block, L("Gérer les listes blocage/autorisation..."), self._manage_lists)
        add_item(m_block, L("Mettre à jour la blocklist en ligne..."), self._update_blocklists)
        add_item(m_block, L("Mettre à jour liste phishing (URL)..."), self._update_phishing_list)
        add_item(m_block, L("Recharger listes/filtres"), self._rebuild_blocker_and_filters)
        add_item(m_block, L("Voir les domaines bloqués (stats)"), self._show_blocked_stats)
        if not on_mac:
            add_item(m_block, L("Activer/désactiver filtres WebKit (avancé)"), self._toggle_content_filter_store)
        m_adv = add_submenu(m_tools, L("Réseau et fichiers avancés"))
        add_item(m_adv, L("Redirections frontends alternatifs (on/off)..."), self._toggle_alt_frontends)
        add_item(m_adv, L("Tester le résolveur DNS (site courant)"), self._test_doh_current_site)
        add_item(m_adv, L("Ouvrir le fichier des flux RSS (JSON)"), self._open_feeds_file)
        add_item(m_adv, L("Ouvrir le fichier radios (JSON)"), self._open_radios_file)
        if not on_mac:
            add_item(m_adv, L("Configurer I2P (local, optionnel)..."), self._configure_i2p)
        m_send = add_submenu(m_tools, L("Partager un fichier"))
        add_item(m_send, L("Partager un petit fichier (Blossom)..."), self._share_file_blossom)
        add_item(m_send, L("Partager une petite image (Blossom, max 300px)..."), self._share_image_blossom)
        add_item(m_send, L("Partager un gros fichier (Torrent, manuel)..."), self._share_file_torrent)
        add_item(m_tools, L("Nettoyer les données de ce site"), self._clear_data_for_current_site)
        add_item(m_tools, L("Nettoyer les données de navigation (global)"), self._clear_data)

        # Paramètres
        m_settings = add_submenu(menu, self.t('menu.settings'))
        m_safe = add_submenu(m_settings, L("Sécurité et vie privée"))
        add_item(m_safe, L("Niveau de protection (Standard/Strict/Off)"), self._set_protection_level)
        add_item(m_safe, L("Activer/Désactiver l'adblock"), self._toggle_adblock)
        add_item(m_safe, L("Activer/Désactiver HTTPS-only"), self._toggle_https_only)
        add_item(m_safe, L("Choisir le résolveur DNS (DoH)"), self._choose_dns_resolver)
        add_item(m_safe, L("Nettoyer les données à la fermeture (on/off)"), self._toggle_clean_on_exit)
        add_item(m_settings, L("Thème visuel..."), self._choose_theme)
        if not on_mac:
            add_item(m_settings, L("Voix de lecture (belles voix Piper)..."), lambda: self.open_url_in_new_tab('pb://books?voices=1'))
        add_item(m_settings, L("Choisir le moteur de recherche"), self._choose_search_engine)
        m_open = add_submenu(m_settings, L("Ouvrir avec Private Browser"))
        add_item(m_open, L("Navigateur par défaut (liens et fichiers HTML)..."), self._default_browser_dialog)
        add_item(m_open, L("Lire les PDF avec Private Browser..."), self._default_pdf_dialog)
        add_item(m_open, L("Lire les livres EPUB avec Private Browser..."), self._default_epub_dialog)
        # Expérimental, GTK seulement : absent de la version Qt (Windows, macOS).
        with_gestures = not getattr(sys.modules.get('gi'), '_pb_stub', False)
        m_gest = add_submenu(m_settings, L("Gestes VigiRing (bague)")) if with_gestures else None
        gestures_on = bool(getattr(self.settings, "gestures_enabled", False))

        def add_gesture_choice(label, enabled):
            item = Gtk.CheckMenuItem(label=label)
            item.set_draw_as_radio(True)
            item.set_active(enabled == gestures_on)
            item.connect("activate", lambda *_: self._set_gestures(enabled))
            item.show()
            m_gest.append(item)

        if with_gestures:
            add_gesture_choice(L("ON — activer les gestes"), True)
            add_gesture_choice(L("OFF — désactiver les gestes"), False)
        add_item(m_settings, L("Comptes mail (IMAP / SMTP)..."), self._mail_account_dialog)
        add_item(m_settings, L("Enregistrer les paramètres"), self._save_settings)

        # Aide
        m_help = add_submenu(menu, L("Aide"))
        add_item(m_help, L("Raccourcis clavier (F1)"), self._show_shortcuts)
        add_item(m_help, L("Esprit du projet (FR/EN)"), lambda: self.open_url('pb://about?lang=fr'))
        add_item(m_help, L("About / Project vision (EN)"), lambda: self.open_url('pb://about?lang=en'))
        add_item(m_help, L("Assistant de démarrage (Nostr, Lightning, e-mail)"), lambda: self.open_url('pb://welcome'))
        add_item(m_help, L("Mises à jour"), lambda: self.open_url('pb://update'))
        add_item(m_help, L("Soutenir le projet"), lambda: self.open_url('pb://donate'))
        add_item(m_help, L("Statut technique"), self._show_about)
        return menu

    def _show_site_menu(self, button):
        host = self._current_host() or "this site"
        menu = Gtk.Menu()

        def add(label, cb):
            item = Gtk.MenuItem(label=label)
            item.connect("activate", lambda *_: cb())
            item.show()
            menu.append(item)

        add(L(f"Allow {host}"), self._allow_current_site)
        add(L(f"Block {host}"), self._block_current_site)
        add(L("Manage block/allow lists..."), self._manage_lists)
        add(L("Clear data for this site"), self._clear_data_for_current_site)
        add(L("Test AdGuard DoH (current site)"), self._test_doh_current_site)
        _popup_menu(menu, button)

    def _show_download_menu(self, button):
        menu = Gtk.Menu()
        for choice in self.download_choices():
            item = Gtk.MenuItem(label=choice[0]) if choice else Gtk.SeparatorMenuItem()
            if choice:
                item.connect("activate", lambda *_a, cb=choice[1]: cb())
            item.show()
            menu.append(item)
        _popup_menu(menu, button)

    def _show_bookmarks_menu(self, button):
        menu = Gtk.Menu()

        def add(label, cb):
            item = Gtk.MenuItem(label=label)
            item.connect("activate", lambda *_: cb())
            item.show()
            menu.append(item)

        add(L("Add current page to bookmarks"), self._add_bookmark_current)
        add(L("Manage bookmarks..."), self._manage_bookmarks)

        bookmarks = load_bookmarks(self.base_dir)[:12]
        if bookmarks:
            sep = Gtk.SeparatorMenuItem()
            sep.show()
            menu.append(sep)
            for bm in bookmarks:
                label = bm.title[:40] + ("…" if len(bm.title) > 40 else "")
                item = Gtk.MenuItem(label=label)
                url = bm.url
                item.connect("activate", lambda *_a, u=url: self.open_url(u))
                item.show()
                menu.append(item)

        sep2 = Gtk.SeparatorMenuItem()
        sep2.show()
        menu.append(sep2)
        add(L("Open bookmarks file (JSON)"), self._open_bookmarks_file)
        _popup_menu(menu, button)

    def _current_host(self) -> str:
        tab = self.current_tab()
        return domain_from_url(tab.uri) if tab else ""

    def _allow_current_site(self):
        host = self._current_host()
        if not host:
            return
        wl = load_list_file(self.data_dir / "whitelist.txt")
        if host not in wl:
            wl.append(host)
        bl = [d for d in load_list_file(self.data_dir / "blacklist.txt") if d != host]
        save_list_file(self.data_dir / "whitelist.txt", wl, "# Domain whitelist (one domain per line). Overrides blacklist.")
        save_list_file(self.data_dir / "blacklist.txt", bl, "# Domain blacklist (one domain per line). Subdomains are matched.")
        self._rebuild_blocker_and_filters()
        self._message(L("Site allowed"), f"{host} was added to whitelist.")

    def _block_current_site(self):
        host = self._current_host()
        if not host:
            return
        bl = load_list_file(self.data_dir / "blacklist.txt")
        if host not in bl:
            bl.append(host)
        wl = [d for d in load_list_file(self.data_dir / "whitelist.txt") if d != host]
        save_list_file(self.data_dir / "blacklist.txt", bl, "# Domain blacklist (one domain per line). Subdomains are matched.")
        save_list_file(self.data_dir / "whitelist.txt", wl, "# Domain whitelist (one domain per line). Overrides blacklist.")
        self._rebuild_blocker_and_filters()
        self._message(L("Site blocked"), f"{host} was added to blacklist.")

    def _manage_lists(self):
        dialog = Gtk.Dialog(title=L("Block/Allow lists"), transient_for=self, flags=0)
        dialog.add_button(L("Cancel"), Gtk.ResponseType.CANCEL)
        dialog.add_button(L("Save"), Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_spacing(6)
        box.set_border_width(8)

        box.pack_start(Gtk.Label(label=L("Blacklist (one domain per line)")), False, False, 0)
        bl_buf = Gtk.TextBuffer()
        bl_buf.set_text("\n".join(load_list_file(self.data_dir / "blacklist.txt")))
        bl_view = Gtk.TextView(buffer=bl_buf)
        bl_scroll = Gtk.ScrolledWindow()
        bl_scroll.set_min_content_height(150)
        bl_scroll.add(bl_view)
        box.pack_start(bl_scroll, True, True, 0)

        box.pack_start(Gtk.Label(label=L("Whitelist (one domain per line)")), False, False, 0)
        wl_buf = Gtk.TextBuffer()
        wl_buf.set_text("\n".join(load_list_file(self.data_dir / "whitelist.txt")))
        wl_view = Gtk.TextView(buffer=wl_buf)
        wl_scroll = Gtk.ScrolledWindow()
        wl_scroll.set_min_content_height(120)
        wl_scroll.add(wl_view)
        box.pack_start(wl_scroll, True, True, 0)

        dialog.show_all()
        resp = dialog.run()
        if resp == Gtk.ResponseType.OK:
            bl_text = bl_buf.get_text(bl_buf.get_start_iter(), bl_buf.get_end_iter(), True)
            wl_text = wl_buf.get_text(wl_buf.get_start_iter(), wl_buf.get_end_iter(), True)
            save_list_file(self.data_dir / "blacklist.txt", bl_text.splitlines(), "# Domain blacklist (one domain per line). Subdomains are matched.")
            save_list_file(self.data_dir / "whitelist.txt", wl_text.splitlines(), "# Domain whitelist (one domain per line). Overrides blacklist.")
            self._rebuild_blocker_and_filters()
        dialog.destroy()

    def _toggle_adblock(self):
        self.settings.adblock_enabled = not self.settings.adblock_enabled
        if self.settings.adblock_enabled:
            if self.content_filter is not None:
                for tab in self._tabs:
                    tab.apply_content_filter(self.content_filter)
            else:
                self._build_content_filter()
        else:
            for tab in self._tabs:
                tab.apply_content_filter(None)
        self.update_status()

    def _default_browser_dialog(self):
        """Paramètres › Navigateur par défaut : liens http/https et fichiers HTML."""
        from core import default_browser as dfb
        title = L("Navigateur par défaut")
        try:
            if dfb.status().get('is_default'):
                self._message(title, L("Private Browser est déjà votre navigateur par défaut."))
                return
            ok, msg = dfb.make_default()
        except Exception as e:
            ok, msg = False, L(f"Erreur : {e}")
        self._message(title, msg)

    def _default_pdf_dialog(self):
        """Paramètres › Lire les PDF avec Private Browser (choix séparé du navigateur par défaut)."""
        from core import default_browser as dfb
        title = L("Lecteur PDF")
        try:
            if dfb.status().get('pdf_default'):
                self._message(title, L("Private Browser ouvre déjà vos fichiers PDF."))
                return
            ok, msg = dfb.make_pdf_default()
        except Exception as e:
            ok, msg = False, L(f"Erreur : {e}")
        self._message(title, msg)

    def _default_epub_dialog(self):
        """Paramètres › Lire les livres EPUB avec Private Browser (choix séparé, jamais imposé)."""
        from core import default_browser as dfb
        title = self._tf("Livres EPUB", "EPUB books")
        try:
            if dfb.status().get('epub_default'):
                self._message(title, self._tf("Private Browser ouvre déjà vos livres EPUB.", "Private Browser already opens your EPUB books."))
                return
            ok, msg = dfb.make_epub_default()
        except Exception as e:
            ok, msg = False, L(f"Erreur : {e}")
        self._message(title, msg)

    def _toggle_https_only(self):
        self.settings.https_only = not self.settings.https_only
        self.update_status()
        state = "ON" if self.settings.https_only else "OFF"
        self._message("HTTPS-only mode", f"HTTPS-only is now {state}. HTTP pages will be upgraded to HTTPS when possible.")

    def _set_home_current(self):
        tab = self.current_tab()
        if not tab or not tab.uri:
            return
        self.settings.home_url = tab.uri
        self._save_settings_quiet()
        self._message(L("Home page set"), L(f"Home page is now:\n{self.settings.home_url}"))

    SUPPORT_FIRST, SUPPORT_LATER, SUPPORT_DONE = 3 * 86400, 30 * 86400, 365 * 86400

    def support_banner_html(self, lang: str) -> str:
        """Demande de soutien sur l'accueil : jamais les 3 premiers jours, ni en navigation privée."""
        s = self.settings
        if getattr(s, 'private_mode', False):
            return ''
        now = int(time.time())
        due = int(getattr(s, 'support_next', 0) or 0)
        if not due:
            s.support_next = now + self.SUPPORT_FIRST
            self._save_settings_quiet()
            return ''
        if now < due:
            return ''

        def tr(fr, en):
            return html.escape(i18n_pick(lang, fr, en))

        import re as _re
        card = (getattr(s, 'donation_card_url', '') or '').strip()
        give = ''
        if _re.match(r"^https://[^\s'\"<>]+$", card):
            give = (f"<a class='sup-btn main' href='{html.escape(card, quote=True)}' rel='noopener'>"
                    + tr('Faire un don par carte', 'Donate by card') + "</a>")
        return ("<section class='support' aria-label='" + tr('Soutenir le projet', 'Support the project') + "'><p><strong>"
                + tr('Private Browser est gratuit et sans publicité.', 'Private Browser is free and has no ads.') + "</strong> "
                + tr('S’il vous est utile, un petit don nous aide à continuer.', 'If you find it useful, a small donation helps us keep going.')
                + "</p><div class='sup-row'>" + give
                + "<a class='sup-btn' href='pb://donate'>" + tr('Chaque mois ou en bitcoin', 'Monthly or in bitcoin') + "</a>"
                + "<a class='sup-btn quiet' href='pb://action/support-later'>" + tr('Plus tard', 'Later') + "</a>"
                + "<a class='sup-btn quiet' href='pb://action/support-done'>" + tr('J’ai déjà donné', 'I already donated') + "</a>"
                + "</div></section>")

    def handle_support_action(self, action: str) -> bool:
        if action not in ('support-later', 'support-done'):
            return False
        self.settings.support_next = int(time.time()) + (self.SUPPORT_DONE if action == 'support-done' else self.SUPPORT_LATER)
        if not getattr(self.settings, 'private_mode', False):
            self._save_settings_quiet()
        self.open_url('pb://home')
        return True

    def render_home_page(self) -> str:
        lang = self._effective_lang()
        bookmarks = load_bookmarks(self.base_dir)
        cards = []
        for bm in bookmarks:
            title = html.escape(bm.title or bm.url)
            open_url = "pb://action/open?url=" + quote(bm.url, safe="")
            del_url = "pb://action/remove-bookmark?url=" + quote(bm.url, safe="")
            host_name = domain_from_url(bm.url) or bm.url
            host = html.escape(host_name)
            # Icône gardée lors des visites (aucun service extérieur), sinon lettre dans un rond.
            favicon_img = self._favicon_html(bm.url, bm.title or '')
            cards.append(
                "<div class='card'>"
                f"<a class='open' href='{open_url}' title='{html.escape(bm.url, quote=True)}'>"
                f"<div class='title'>{favicon_img}<span class='ttext'>{title}</span></div>"
                f"<div class='host'>{host}</div>"
                "</a>"
                f"<a class='del' href='{del_url}' title='{html.escape(i18n_t(lang,'home.remove'), quote=True)}' aria-label='{html.escape(i18n_t(lang,'home.remove'), quote=True)}'>×</a>"
                "</div>"
            )
        cards_html = "\n".join(cards) if cards else f"<p class='empty'>{html.escape(i18n_t(lang,'home.no_bookmarks'))}</p>"

        engine_options = []
        for name, url in SEARCH_ENGINES.items():
            sel = " selected" if url == self.settings.search_url else ""
            engine_options.append(f"<option value='{html.escape(name, quote=True)}'{sel}>{html.escape(name)}</option>")
        engine_opts_html = "".join(engine_options)

        home_css = """
.home-search{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:10px 0 16px}
.home-search input[type=text]{flex:1 1 260px;min-width:180px;margin:0}
.home-search select{width:auto;max-width:220px;margin:0;padding:10px 10px;font-size:13px}
.home-search button{margin:0;padding:10px 14px}
.fav-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:10px;margin-top:10px}
.card{position:relative;background:var(--surface2);border:1px solid var(--border);border-radius:12px;padding:10px 30px 10px 10px;min-height:52px}
.card:hover{border-color:var(--accent)}
.card .open{display:block;color:inherit;text-decoration:none}
.card .title{font-weight:600;font-size:14px;line-height:1.25;display:flex;align-items:center;gap:8px}
.card .ttext{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.card .host{font-size:12px;color:var(--muted);margin-top:4px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;padding-left:24px}
.card .favicon{width:16px;height:16px;flex:0 0 16px;border-radius:3px;background:var(--surface);object-fit:contain}
.card .del{position:absolute;top:6px;right:8px;color:var(--muted);text-decoration:none;font-size:18px;line-height:1;padding:2px 4px}
.card .del:hover{color:#d33}
.add-fav{display:flex;gap:8px;flex-wrap:wrap;align-items:end;margin-top:8px}
.add-fav .field{flex:1 1 180px}
.add-fav input{margin:0}
.add-fav label{font-size:12px;color:var(--muted);display:block;margin:0 0 4px}
.add-fav button{margin:0;padding:10px 14px}
.support{background:var(--surface);border:1px solid var(--accent);border-radius:12px;padding:12px 14px;margin:0 0 16px}
.support p{margin:0 0 10px;line-height:1.45}
.sup-row{display:flex;gap:8px;flex-wrap:wrap}
.sup-btn{padding:8px 12px;border-radius:10px;border:1px solid var(--border);background:var(--surface2);color:var(--text);text-decoration:none;font-weight:600;font-size:14px}
.sup-btn.main{background:var(--accent);border-color:var(--accent);color:var(--accent-text)}
.sup-btn.quiet{background:transparent;border-color:transparent;font-weight:400;text-decoration:underline}
.home-note{margin-top:18px;color:var(--muted);font-size:13px}
"""

        return """<!doctype html>
<html>
<head>
<meta charset='utf-8'>
<meta name='viewport' content='width=device-width, initial-scale=1'>
<title>""" + html.escape(i18n_t(lang,'home.title')) + """</title>
""" + self._page_style() + """
<style>""" + home_css + """</style>
</head>
<body>
  <div class='wrap'>
    """ + self._local_nav(lang, 'home') + self.update_banner_html(lang) + """

    <form method='GET' action='pb://action/search' class='home-search'>
      <input type='text' name='q' placeholder='""" + html.escape(i18n_t(lang,'home.search_placeholder'), quote=True) + """' autofocus aria-label='""" + html.escape(i18n_t(lang,'home.search_label'), quote=True) + """'>
      <select name='engine' aria-label='""" + html.escape(i18n_t(lang,'home.engine_label'), quote=True) + """' title='""" + html.escape(i18n_t(lang,'home.engine_label'), quote=True) + """' onchange='this.form.submit()'>""" + engine_opts_html + """</select>
      <button type='submit'>""" + html.escape(i18n_t(lang,'home.search_button')) + """</button>
    </form>
    """ + self.support_banner_html(lang) + """

    <div class='box'>
      <h2 style='margin-bottom:6px'>""" + html.escape(i18n_t(lang,'home.bookmarks')) + """</h2>
      <div class='fav-grid'>""" + cards_html + """</div>
      <form method='GET' action='pb://action/add-bookmark' class='add-fav' style='margin-top:14px'>
        <div class='field'><label>""" + html.escape(i18n_t(lang,'home.bookmark_title')) + """</label><input type='text' name='title' placeholder='Exemple'></div>
        <div class='field'><label>""" + html.escape(i18n_t(lang,'home.bookmark_url')) + """</label><input type='text' name='url' placeholder='https://example.com'></div>
        <div><label>&nbsp;</label><button type='submit'>""" + html.escape(i18n_t(lang,'home.bookmark_add_btn')) + """</button></div>
      </form>
    </div>

    <p class='home-note'>""" + html.escape(i18n_t(lang,'home.subtitle')) + """</p>
  """ + self._local_footer(lang) + """
  </div>
</body>
</html>"""

    def render_dm_page(self, lang: str = "fr", query=None, loading=False) -> str:
        lang = "en" if (lang or self._effective_lang()) == "en" else "fr"
        q = dict(query or {})
        from core import nostr_client as nc
        ident = self._active_identity()
        keys = {"npub":"", "pubhex":""}
        try:
            _nc, _ident, k = self._nostr_ctx()
            keys = k or keys
        except Exception:
            pass
        npub = html.escape((getattr(ident, "npub", "") or keys.get("npub") or "—"))
        name = html.escape((getattr(ident, "label", "") or "—"))
        peer = (q.get('peer') or q.get('to') or '').strip()
        status = (getattr(self, 'nostr_status', {}) or {}).get('dm') or {}
        peers = []
        messages = []
        contacts = {}
        try:
            peers = nc.list_dm_peers(self.base_dir)
        except Exception:
            peers = []
        if not peer and peers:
            peer = str(peers[0].get('peer') or '')
        if peer:
            try:
                messages = nc.list_dms(self.base_dir, peer, limit=200)
            except Exception:
                messages = []
        try:
            from core.storage import get_contacts_by_pubkeys
            pubkeys = [str(it.get('peer') or '') for it in peers]
            if peer:
                pubkeys.append(peer)
            contacts = get_contacts_by_pubkeys(self.base_dir, pubkeys)
        except Exception:
            contacts = {}
        all_contacts = []
        try:
            from core.storage import list_contacts
            all_contacts = [c for c in list_contacts(self.base_dir, limit=300, only_contacts=True) if str(c.get('nostr_pubkey') or '').strip()]
        except Exception:
            all_contacts = []
        def fmt_ts(ts):
            try:
                return time.strftime('%d/%m %H:%M', time.localtime(int(ts))) if ts else ''
            except Exception:
                return ''
        def short(v, n=18):
            v = str(v or '')
            return v if len(v) <= n else v[:n] + '…'
        def npub_for(pk):
            pk = str(pk or '').strip().lower()
            if len(pk) == 64:
                try:
                    from core.nostr_nip import nip19_encode
                    return nip19_encode('npub', bytes.fromhex(pk))
                except Exception:
                    pass
            return pk

        def contact_label(pk):
            pk = str(pk or '').strip().lower()
            c = contacts.get(pk) or {}
            label = str(c.get('nickname') or c.get('display_name') or c.get('name') or '').strip()
            if label:
                return label
            try:
                from core.nostr_nip import nip19_encode
                return short(nip19_encode('npub', bytes.fromhex(pk)), 22)
            except Exception:
                return short(pk, 22)
        if lang == "en":
            title = "DM"
            intro = "Nostr private messages (NIP-04 + NIP-17/NIP-44) via relays. Local cache only."
            id_title = "Active Nostr identity"
            conv_title = "Conversations"
            conv_empty = "No conversations yet. Click Refresh."
            compose_title = "New / reply"
            to_label = "Recipient (npub, nprofile or hex pubkey)"
            msg_label = "Message"
            btn = "Send"
            refresh = "Refresh"
            loading_txt = "Syncing / sending..."
            status_title = "Status"
        else:
            title = "DM"
            intro = "Messages privés Nostr (NIP-04 + NIP-17/NIP-44) via relais. Cache local uniquement."
            id_title = "Identité Nostr active"
            conv_title = "Conversations"
            conv_empty = "Aucune conversation pour l’instant. Cliquez sur Rafraîchir."
            compose_title = "Nouveau message / répondre"
            to_label = "Destinataire (npub, nprofile ou clé publique hex)"
            msg_label = "Message"
            btn = "Envoyer"
            refresh = "Rafraîchir"
            loading_txt = "Synchronisation / envoi..."
            status_title = "Statut"
        status_html = ''
        if loading:
            status_html = f"<div class='mail-status'>⏳ <strong>{html.escape(loading_txt)}</strong></div>"
        elif status.get('message'):
            cls = 'ok' if status.get('ok') else 'err'
            status_html = f"<div class='mail-status {cls}'>{html.escape(str(status.get('message')))}</div>"
        peer_items = []
        for it in peers:
            ppeer = str(it.get('peer') or '')
            sel = ' style="border-color:var(--accent);"' if ppeer == peer else ''
            av_html = self._nostr_avatar_html(ppeer, 36)
            peer_items.append(
                f"<a class='dm-peer' href='pb://dm?peer={quote(ppeer, safe='')}'{sel}>"
                f"{av_html}"
                f"<div style='min-width:0'>"
                f"<div class='dm-peer-name'>{html.escape(contact_label(ppeer))}</div>"
                f"<div class='dm-peer-last'>{html.escape(short(it.get('last_content') or '', 42))}</div>"
                f"</div></a>"
            )
        peers_html = "\n".join(peer_items) if peer_items else f"<div class='dm-msg'><span class='note'>{html.escape(conv_empty)}</span></div>"

        peer_avatar_html = ''
        if peer:
            avp_html = self._nostr_avatar_html(peer, 40)
            try:
                _peer_lud16 = nc.get_profile_lud16(self.base_dir, peer)
            except Exception:
                _peer_lud16 = ''
            _zap_btn = ''
            if _peer_lud16:
                _zap_btn = f"<a class='btn' style='margin-left:auto' href='pb://action/dm-zap?peer={quote(peer, safe='')}' title='{html.escape(_peer_lud16, quote=True)}'>⚡ {html.escape('Zapper' if lang!='en' else 'Zap')}</a>"
            else:
                _zap_btn = f"<span class='note' style='margin-left:auto'>{html.escape('Pas d’adresse Lightning' if lang!='en' else 'No Lightning address')}</span>"
            peer_avatar_html = f"<div style='display:flex;gap:10px;align-items:center;margin:6px 0 10px 0'>{avp_html}<div style='min-width:0'><div style='font-weight:700;word-break:break-all'>{html.escape(contact_label(peer))}</div><div class='note' style='word-break:break-all'>{html.escape(npub_for(peer))}</div></div>{_zap_btn}</div>"

        msg_html = []
        for m in messages:
            out = str(m.get('direction') or '') == 'out'
            who = 'Moi' if out else short(m.get('pubkey') or peer, 16)
            cls = 'out' if out else 'in'
            avm = ''
            if not out:
                avs = self._nostr_peer_avatar_data_uri(peer, 28)
                avm = f"<img src='{avs}' alt='' style='width:24px;height:24px;border-radius:8px;border:1px solid var(--border);vertical-align:middle;margin-right:6px'/>" if avs else ""
            _content = str(m.get('content') or '')
            import re as _re
            _links = [u for u in _re.findall(r'https?://[^\s<>"\']+', _content) if u]
            _img_urls = _re.findall(r'https?://[^\s<>"\']+\.(?:png|jpe?g|gif|webp)(?:\?[^\s<>"\']*)?', _content, _re.I)
            _img_html = "".join(
                f"<div style='margin-top:8px'><img src='{html.escape(u, quote=True)}' style='max-width:300px;max-height:300px;border-radius:10px;border:1px solid var(--border);background:#fff' loading='lazy' alt=''></div>"
                for u in _img_urls[:2]
            )
            _feed_btn = ''
            if _links:
                _feed_btn = (
                    f"<div style='margin-top:6px'><a class='mini-btn' href='pb://action/subscribe-feed?url={quote(_links[0], safe='')}"
                    f"&back=dm&peer={quote(peer, safe='')}' title='{html.escape('Chercher le flux RSS de ce lien' if lang!='en' else 'Find this link RSS feed', quote=True)}'>📡 RSS</a></div>"
                )
            msg_html.append(
                f"<div class='dm-bubble {cls}'>"
                f"<div class='dm-meta'>{avm}{html.escape(who)} · {html.escape(fmt_ts(m.get('created_at')))}</div>"
                f"<div class='dm-text'>{html.escape(_content)}</div>"
                f"{_img_html}"
                f"{_feed_btn}"
                f"</div>"
            )
        thread_html = peer_avatar_html + ("\n".join(msg_html) if msg_html else f"<div class='dm-msg'><span class='note'>{html.escape('Sélectionnez une conversation ou envoyez un message.' if lang!='en' else 'Select a conversation or send a message.')}</span></div>")
        peer_val = html.escape(peer, quote=True)
        attach_url = str(q.get('attach_url') or '').strip()
        attach_value = html.escape(attach_url, quote=False)
        attach_html = ''
        if attach_url:
            attach_html = (
                "<div class='note' style='margin-top:6px'>Lien Blossom (public) : <a href='" + html.escape(attach_url, quote=True) +
                "' target='_blank' rel='noopener noreferrer'>" + html.escape(attach_url) + "</a></div>"
                "<div style='margin-top:6px'><img src='" + html.escape(attach_url, quote=True) +
                "' style='max-width:300px;max-height:300px;border-radius:10px;border:1px solid var(--border);background:#fff' alt=''></div>"
            )
        attach_wait_html = ''
        if str(q.get('attach_wait') or '') in ('1', 'true', 'yes'):
            attach_wait_html = "<div class='notice'>⏳ " + html.escape(
                i18n_pick(lang, 'Envoi de l’image en cours… (quelques secondes)', 'Uploading the image… (a few seconds)')
            ) + "</div>"
        _seen = set()
        _opts = []
        for _c in all_contacts:
            _pk = str(_c.get('nostr_pubkey') or '').strip().lower()
            if not _pk or _pk in _seen:
                continue
            _seen.add(_pk)
            _label = str(_c.get('nickname') or _c.get('display_name') or _c.get('name') or '').strip() or (_pk[:12] + '…')
            _sel = " selected" if _pk == (peer or '').strip().lower() else ""
            _np = npub_for(_pk)
            _opts.append(f"<option value='{html.escape(_pk, quote=True)}' data-npub='{html.escape(_np, quote=True)}'{_sel}>{html.escape(_label)}</option>")
        contact_options = ''.join(_opts[:200])
        contact_picker_js = """<script>
function pbDmAttach(){
  var inp = document.querySelector("input[name='to']");
  var v = inp ? inp.value.trim() : '';
  if (!v) { alert('Choisissez un contact ou collez un identifiant.'); return; }
  location.href = 'pb://action/dm-attach-image?peer=' + encodeURIComponent(v);
}
(function(){
  var sel = document.getElementById('dm_contact_pick');
  if (!sel) return;
  function update(){
    var inp = document.querySelector("input[name='to']");
    if (inp && sel.value) { inp.value = sel.value; }
    var prev = document.getElementById('dm_pick_preview');
    if (prev) {
      var opt = sel.options[sel.selectedIndex];
      prev.textContent = (sel.value && opt) ? (opt.text + ' — ' + (opt.dataset.npub || sel.value)) : '';
    }
  }
  sel.addEventListener('change', update);
  update();
})();
</script>"""
        # QR for my profile (local, no network)
        my_npub = (keys.get('npub') or getattr(ident, 'npub', '') or '')
        my_qr = self._nostr_qr_data_uri('nostr:' + my_npub if my_npub else '')
        qr_img = f"<img src='{my_qr}' alt='QR npub' style='width:180px;height:180px;border-radius:12px;border:1px solid var(--border);background:#fff;padding:6px'/>" if my_qr else "<div class='note'>QR indisponible</div>"
        qr_title = i18n_pick(lang, 'Mon QR (profil)', 'My profile QR')
        qr_note = i18n_pick(lang, 'Ce QR contient votre profil. Pour ajouter un contact à partir d’un QR code, utilisez « Lire un QR (image) » dans la page Contacts.', 'This QR contains your profile. To add a contact from a QR code, use “Read a QR (image)” on the Contacts page.')

        no_contacts_html = ''
        if not all_contacts:
            no_contacts_html = (
                "<div class='notice'>" + html.escape(
                    i18n_pick(lang, 'Pour écrire à quelqu’un, ajoutez-le d’abord à vos contacts (npub, pseudo, prénom, nom). Ensuite il apparaîtra dans la liste.', 'To write to someone, first add them to your contacts (npub, nickname, first name, last name). Then they will appear in the list.')
                ) + f" <a class='mini-btn' href='pb://contacts'>{html.escape('Ajouter un contact' if lang!='en' else 'Add a contact')}</a></div>"
            )

        # Avatar
        avatar_img = ""
        try:
            av = self._avatar_pixbuf(ident, 96) if ident else None
            if av is not None:
                import base64, tempfile
                # save pixbuf to temp png bytes via GdkPixbuf
                ok, buf = av.save_to_bufferv('png', [], [])
                if ok and buf:
                    b64 = base64.b64encode(bytes(buf)).decode('ascii')
                    avatar_img = f"<img src='data:image/png;base64,{b64}' alt='avatar' style='width:96px;height:96px;border-radius:18px;border:1px solid var(--border);background:var(--surface2);object-fit:cover'/>"
        except Exception:
            avatar_img = ""
        if not avatar_img:
            avatar_img = "<div style='width:96px;height:96px;border-radius:18px;border:1px solid var(--border);background:var(--surface2);display:flex;align-items:center;justify-content:center;font-size:32px'>👤</div>" 
        return f"""<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'>
<title>{html.escape(title)}</title>{self._page_style()}
<style>
.dm-grid{{display:grid;grid-template-columns:320px 1fr;gap:16px}}
.dm-peer{{display:flex;gap:10px;align-items:center;padding:10px 12px;border:1px solid var(--border);border-radius:10px;background:var(--surface2);margin:8px 0;text-decoration:none;color:var(--text)}}
.dm-peer:hover{{border-color:var(--accent);text-decoration:none}}
.dm-peer-name{{font-weight:700;font-size:13px;word-break:break-all}}
.dm-peer-last{{font-size:12px;color:var(--muted);margin-top:4px}}
.dm-thread{{min-height:220px;max-height:50vh;overflow:auto;padding:4px}}
.dm-bubble{{max-width:85%;padding:10px 12px;border:1px solid var(--border);border-radius:12px;margin:8px 0;background:var(--surface2)}}
.dm-bubble.out{{margin-left:auto;background:rgba(90,140,255,.12)}}
.dm-meta{{font-size:11px;color:var(--muted);margin-bottom:4px}}
.dm-text{{white-space:pre-wrap;word-break:break-word}}
.dm-compose input,.dm-compose textarea{{width:100%;box-sizing:border-box;padding:10px 12px;border-radius:10px;border:1px solid var(--border);background:var(--bg);color:var(--text);margin-top:6px}}
.dm-compose textarea{{min-height:110px;resize:vertical}}
.dm-actions{{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}}
.btn{{display:inline-block;padding:10px 14px;border-radius:10px;border:1px solid var(--border);background:var(--surface2);color:var(--text);text-decoration:none;font-weight:700;cursor:pointer}}
.btn.primary{{background:var(--accent);color:#fff;border-color:var(--accent)}}
.mail-status{{padding:10px 12px;border-radius:10px;margin:10px 0;background:var(--surface2);border:1px solid var(--border)}}
.mail-status.err{{border-color:#d66}}
.mail-status.ok{{border-color:#6a6}}
.dm-conv-head{{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:8px}}
.dm-conv-head h2{{margin:0}}
@media (max-width:900px){{.dm-grid{{grid-template-columns:1fr}} .dm-bubble{{max-width:100%}}}}
</style></head><body><div class='wrap'>
{self._local_nav(lang, 'dm')}
<h1>{html.escape(title)}</h1>
<p class='note'>{html.escape(intro)}</p>
{status_html}
<div class='box'>
  <h2>{html.escape(id_title)}</h2>
  <div style='display:flex;gap:16px;flex-wrap:wrap;align-items:flex-start'>
    <div style='display:flex;gap:14px;align-items:flex-start;flex:1;min-width:280px'>
      <div>{avatar_img}</div>
      <div style='min-width:0'>
        <p style='margin-top:0'><strong>{name}</strong><br><code style='word-break:break-all'>{npub}</code></p>
        <p class='note'>NIP-07 + NIP-04/NIP-17 (NIP-44). Relais: {html.escape(', '.join(nc.DEFAULT_RELAYS[:2]))}…</p>
      </div>
    </div>
    <div>
      <div style='font-weight:700;margin-bottom:6px'>{html.escape(qr_title)}</div>
      {qr_img}
      {self.share_buttons(my_npub, 'btn', 'dm') if my_npub else ''}
      <div class='note' style='max-width:220px;margin-top:8px'>{html.escape(qr_note)}</div>
      <div class='note' style='max-width:220px;margin-top:8px'>{('Comptes francophones : ' if lang!='en' else 'French-speaking accounts: ')}<a href='https://nostrmap.fr/'>nostrmap.fr</a></div>
    </div>
  </div>
</div>
<div class='dm-grid'>
  <div class='box'>
    <div class='dm-conv-head'>
      <h2>{html.escape(conv_title)}</h2>
      <a class='btn' href='pb://action/dm-sync?peer={quote(peer, safe="")}'>↻ {html.escape(refresh)}</a>
    </div>
    {peers_html}
  </div>
  <div class='box'>
    <h2>{html.escape(compose_title)}</h2>
    <div class='dm-thread'>{thread_html}</div>
    {no_contacts_html}
    <p>{html.escape('Écrire à une nouvelle personne : copiez le message où elle donne son adresse, puis' if lang!='en' else 'Write to someone new: copy the message with their address, then')} {self.paste_button('dm', 'btn')}</p>
    {attach_wait_html}
    <form method='GET' action='pb://action/dm-send' class='dm-compose' style='margin-top:12px'>
      <label>{html.escape('Choisir un contact' if lang!='en' else 'Choose a contact')}<select id='dm_contact_pick'><option value=''>—</option>{contact_options}</select></label>
      <div class='note' id='dm_pick_preview' style='margin-top:4px'></div>
      <p class='note'>{html.escape('Les noms et avatars viennent de vos contacts.' if lang!='en' else 'Names and avatars come from your contacts.')} <a href='pb://contacts'>{html.escape('Ajouter un contact' if lang!='en' else 'Add a contact')}</a>.</p>
      <details style='margin-top:8px'>
        <summary>{html.escape('Ou coller un identifiant (npub / nprofile / hex)' if lang!='en' else 'Or paste an identifier (npub / nprofile / hex)')}</summary>
        <label>{html.escape(to_label)}<input type='text' name='to' value='{peer_val}' placeholder='npub1... / nprofile1... / hex'></label>
      </details>
      <div style='height:10px'></div>
      <label>{html.escape(msg_label)}<textarea name='msg' placeholder='...'>{attach_value}</textarea></label>
      {attach_html}
      <div class='dm-actions'>
        <button class='btn primary' type='submit'>{html.escape(btn)}</button>
        <button class='btn' type='button' onclick='pbDmAttach()'>📷 {html.escape('Image (Blossom)')}</button>
      </div>
    </form>
  </div>
</div>
</div>
{self._local_footer(lang)}
{contact_picker_js}
</body></html>"""

    def render_backup_page(self, lang: str = "fr", query=None) -> str:
        lang = "en" if (lang or self._effective_lang()) == "en" else "fr"
        ident = self._active_identity()

        def tr(fr, en):
            return i18n_pick(lang, fr, en)

        title = tr("Sauvegarder mon profil", "Back up my profile")
        if ident is None:
            body = (
                "<div class='card'><h2>" + html.escape(tr("Aucun profil actif", "No active profile")) + "</h2>"
                "<p>" + html.escape(tr("Créez ou activez un profil dans la page Zaps, puis revenez ici.", "Create or activate a profile on the Zaps page, then come back here.")) + "</p>"
                "<p><a class='btn primary' href='pb://zaps'>" + html.escape(tr("Aller à la page Zaps", "Go to Zaps")) + "</a></p></div>"
            )
        else:
            name = (getattr(ident, 'name', '') or tr('Mon profil', 'My profile'))
            npub = (getattr(ident, 'npub', '') or '')
            nsec = (getattr(ident, 'nsec', '') or '')
            done = (getattr(ident, 'backup_done_at', '') or '').strip()
            done_txt = ''
            if done:
                try:
                    done_txt = time.strftime('%d/%m/%Y %H:%M', time.strptime(done, '%Y-%m-%dT%H:%M:%S%z'))
                except Exception:
                    done_txt = done
            warn = (
                "<div class='notice warn'>⚠ " + html.escape(tr(
                    "Sans sauvegarde, votre profil peut être perdu si l’ordinateur tombe en panne.",
                    "Without a backup, your profile can be lost if the computer breaks."
                )) + "</div>"
            ) if not done else (
                "<div class='notice ok'>✅ " + html.escape(tr("Dernière sauvegarde : ", "Last backup: ")) + html.escape(done_txt) + "</div>"
            )
            nsec_block = ""
            if nsec:
                nsec_block = f"""
                <details class='card'>
                  <summary><strong>{html.escape(tr('Afficher ma clé de secours', 'Show my recovery key'))}</strong></summary>
                  <p class='small' style='color:color-mix(in srgb, var(--danger) 70%, var(--text))'>{html.escape(tr('Ne montrez cette clé à personne. Elle permet de récupérer votre profil.', 'Never show this key to anyone. It is used to recover your profile.'))}</p>
                  <div class='addr'><code id='backup-secret'>{html.escape(nsec)}</code>
                  <button class='btn' type='button' onclick="pbCopyText('backup-secret')">{html.escape(tr('Copier', 'Copy'))}</button></div>
                </details>"""
            else:
                nsec_block = (
                    "<div class='notice warn'>" + html.escape(tr(
                        "Ce profil n’a pas de clé privée locale. Utilisez la sauvegarde de votre autre application.",
                        "This profile has no local private key. Use your other app's backup."
                    )) + "</div>"
                )
            body = f"""
            {warn}
            <div class='card'>
              <h2>{html.escape(tr('1. Mon profil', '1. My profile'))}</h2>
              <p><strong>{html.escape(name)}</strong></p>
              <div class='addr'><code id='backup-npub'>{html.escape(npub or '—')}</code>
                <button class='btn' type='button' onclick="pbCopyText('backup-npub')">{html.escape(tr('Copier mon adresse publique', 'Copy my public address'))}</button>
              </div>
              <p><a class='btn primary' href='pb://backup/print'>{html.escape(tr('🖨️ Imprimer ma fiche de récupération', '🖨️ Print my recovery sheet'))}</a>
                 <a class='btn' href='pb://backup/qr'>{html.escape(tr('📱 Afficher le QR de récupération', '📱 Show recovery QR'))}</a></p>
              <p class='small'>{html.escape(tr('Gardez cette feuille dans un endroit sûr, comme un passeport.', 'Keep this sheet somewhere safe, like a passport.'))}</p>
            </div>

            {nsec_block}

            <div class='card'>
              <h2>{html.escape(tr('2. J’ai sauvegardé', '2. I have backed up'))}</h2>
              <p><a class='btn' href='pb://action/backup-mark-done'>{html.escape(tr('J’ai imprimé ou noté ma fiche', 'I printed or wrote down my sheet'))}</a></p>
            </div>

            <div class='card'>
              <h2>{html.escape(tr('3. Mes autres comptes', '3. My other accounts'))}</h2>
              <ul>
                <li>{html.escape(tr('Blink / Wallet of Satoshi : sauvegardez vos 12 mots dans l’application.', 'Blink / Wallet of Satoshi: back up your 12 words in the app.'))}</li>
                <li>{html.escape(tr('Email : notez votre mot de passe d’application.', 'Email: write down your app password.'))}</li>
                <li>{html.escape(tr('Mots de passe des sites : bientôt avec KeePassXC.', 'Website passwords: coming with KeePassXC.'))}</li>
              </ul>
            </div>

            <div class='card'>
              <h2>{html.escape(tr('4. Enregistrer dans KeePassXC', '4. Save in KeePassXC'))}</h2>
              <p>{html.escape(tr('Exportez une entrée CSV que vous pouvez importer dans KeePassXC.', 'Export a CSV entry you can import into KeePassXC.'))}</p>
              <p><a class='btn primary' href='pb://action/backup-export-csv'>{html.escape(tr('Exporter pour KeePassXC (CSV)', 'Export for KeePassXC (CSV)'))}</a></p>
              <p class='small'>{html.escape(tr('Dans KeePassXC : Base de données → Importer → CSV. Puis supprimez le fichier CSV.', 'In KeePassXC: Database → Import → CSV. Then delete the CSV file.'))}</p>
              <p class='small'>{html.escape(tr('Envoyer sur mon téléphone :', 'Send to my phone:'))}
                <a href='https://web.localsend.org/' target='_blank' rel='noopener noreferrer'>LocalSend</a> ·
                <a href='https://pairdrop.net/' target='_blank' rel='noopener noreferrer'>PairDrop</a>
              </p>
              <p class='small'>{html.escape(tr('Ouvrez le même site sur l’ordinateur et le téléphone, envoyez le fichier, importez-le dans KeePassXC, puis supprimez-le. Préférez LocalSend sur un Wi-Fi de confiance ; le CSV est en clair.', 'Open the same site on the computer and phone, send the file, import it into KeePassXC, then delete it. Prefer LocalSend on a trusted Wi-Fi; the CSV is plaintext.'))}</p>
            </div>
            """
        copy_js = """<script>
function pbCopyText(id){
  var el=document.getElementById(id); if(!el) return;
  var t=(el.textContent||'').trim();
  try{
    if(navigator.clipboard && navigator.clipboard.writeText){ navigator.clipboard.writeText(t); }
    else{ var ta=document.createElement('textarea'); ta.value=t; document.body.appendChild(ta); ta.select(); try{document.execCommand('copy');}catch(e){} document.body.removeChild(ta); }
  }catch(e){}
}
</script>"""
        return f"""<!doctype html>
<html lang="{html.escape(lang)}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>{self._page_style()}
<style>
body{{margin:0;font-family:sans-serif;background:var(--bg);color:var(--text)}}
.wrap{{max-width:900px;margin:0 auto;padding:24px}}
.card{{background:var(--surface);border:1px solid var(--border);border-radius:16px;padding:20px;box-shadow:0 6px 20px rgba(0,0,0,.04);margin-bottom:14px}}
h1{{margin:0 0 10px;font-size:28px}} h2{{margin:0 0 10px;font-size:19px}}
p,li{{line-height:1.6}} .small{{font-size:13px;color:var(--muted)}}
.notice{{padding:10px 12px;border-radius:10px;margin:10px 0;border:1px solid var(--border);background:var(--surface2)}}
.notice.warn{{background:color-mix(in srgb, #f59e0b 14%, var(--surface));border-color:color-mix(in srgb, #f59e0b 45%, var(--surface))}}
.notice.ok{{background:color-mix(in srgb, #16a34a 14%, var(--surface));border-color:color-mix(in srgb, #16a34a 45%, var(--surface));color:color-mix(in srgb, #16a34a 70%, var(--text))}}
.addr{{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:10px 0}}
.addr code{{background:var(--surface2);padding:10px 12px;border-radius:10px;word-break:break-all;font-size:15px}}
.btn{{display:inline-block;padding:12px 16px;border-radius:12px;border:1px solid var(--border);background:var(--surface2);color:var(--text);text-decoration:none;font-weight:700;font-size:15px;cursor:pointer}}
.btn.primary{{background:var(--accent);border-color:var(--accent);color:var(--accent-text)}}
details.card summary{{cursor:pointer;font-size:18px}}
</style></head><body><div class="wrap">
{self._local_nav(lang)}
<h1>💾 {html.escape(title)}</h1>
{body}
{self._local_footer(lang)}
</div>
{copy_js}
</body></html>"""

    def render_backup_print_page(self, lang: str = "fr") -> str:
        lang = "en" if (lang or self._effective_lang()) == "en" else "fr"
        ident = self._active_identity()

        def tr(fr, en):
            return i18n_pick(lang, fr, en)

        if ident is None:
            return "<html><body><p>No active profile.</p></body></html>"
        name = (getattr(ident, 'name', '') or '')
        npub = (getattr(ident, 'npub', '') or '')
        nsec = (getattr(ident, 'nsec', '') or '')
        qr = self._nostr_qr_data_uri(nsec or npub)
        qr_html = f"<div class='qr'><img src='{qr}' alt='QR' style='width:190px;height:190px'><div class='small'>{html.escape(tr('QR de secours (secret)', 'Recovery QR (secret)'))}</div></div>" if qr else ""
        return f"""<!doctype html>
<html lang="{html.escape(lang)}"><head><meta charset="utf-8"><title>{html.escape(tr('Fiche de récupération — Private Browser', 'Recovery sheet — Private Browser'))}</title>
<style>
body{{font-family:Georgia,serif;color:#000;background:#fff;margin:28px;line-height:1.5}}
h1{{font-size:24px;margin:0 0 6px}} h2{{font-size:16px;margin:18px 0 6px}}
.box{{border:2px solid #000;border-radius:10px;padding:12px;margin:10px 0}}
code{{font-family:monospace;font-size:14px;word-break:break-all}}
.small{{font-size:12px;color:#333}}
.qr{{margin-top:10px;text-align:center}}
.warn{{border:1px dashed #000;padding:10px;border-radius:8px;margin-top:14px}}
.noprint{{margin:18px 0}}
@media print{{.noprint{{display:none}} body{{margin:0}}}}
</style></head><body>
<h1>{html.escape(tr('Fiche de récupération — Private Browser', 'Recovery sheet — Private Browser'))}</h1>
<div class="small">{html.escape(time.strftime('%d/%m/%Y %H:%M'))}</div>

<h2>{html.escape(tr('Profil', 'Profile'))}</h2>
<div class="box"><strong>{html.escape(name)}</strong></div>

<h2>{html.escape(tr('Adresse publique (npub)', 'Public address (npub)'))}</h2>
<div class="box"><code>{html.escape(npub or '—')}</code></div>

<h2>{html.escape(tr('Clé de secours (nsec) — SECRET', 'Recovery key (nsec) — SECRET'))}</h2>
<div class="box"><code>{html.escape(nsec or '—')}</code></div>
{qr_html}

<div class="warn small">
{html.escape(tr('Gardez cette feuille dans un endroit sûr (coffre, tiroir fermé). Ne la montrez à personne. Elle permet de retrouver votre profil Nostr.', 'Keep this sheet somewhere safe (safe, locked drawer). Do not show it to anyone. It is used to recover your Nostr profile.'))}
</div>

<div class="noprint"><button onclick="window.print()" style="padding:12px 18px;font-size:16px">{html.escape(tr('Imprimer', 'Print'))}</button></div>
</body></html>"""

    def render_backup_qr_page(self, lang: str = "fr", ident_id: str = "") -> str:
        lang = "en" if (lang or self._effective_lang()) == "en" else "fr"
        ident = next((x for x in self.identity_store.identities if x.id == ident_id), None) if ident_id else self._active_identity()

        def tr(fr, en):
            return i18n_pick(lang, fr, en)

        if ident is None or not (getattr(ident, 'nsec', '') or '').strip():
            return "<html><body><p>No local private key.</p></body></html>"
        nsec = ident.nsec
        npub = (getattr(ident, 'npub', '') or '')
        qr = self._nostr_qr_data_uri(nsec)
        return f"""<!doctype html>
<html lang="{html.escape(lang)}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(tr('QR de récupération', 'Recovery QR'))}</title>{self._page_style()}
<style>
body{{margin:0;font-family:sans-serif;background:var(--bg);color:var(--text)}}
.wrap{{max-width:720px;margin:0 auto;padding:24px}}
.card{{background:var(--surface);border:1px solid var(--border);border-radius:16px;padding:20px;box-shadow:0 6px 20px rgba(0,0,0,.04);margin-bottom:14px;text-align:center}}
.qr{{display:inline-block;padding:10px;background:#fff;border:1px solid #d9deea;border-radius:14px}}
.warn{{background:color-mix(in srgb, #f59e0b 14%, var(--surface));border:1px solid color-mix(in srgb, #f59e0b 45%, var(--surface));border-radius:10px;padding:10px 12px;text-align:left;margin:10px 0}}
.small{{font-size:13px;color:var(--muted);text-align:left}}
code{{background:var(--surface2);padding:8px 10px;border-radius:8px;word-break:break-all;display:block;text-align:left;margin-top:8px}}
.btn{{display:inline-block;padding:10px 14px;border-radius:10px;border:1px solid var(--border);background:var(--surface2);color:var(--text);text-decoration:none;font-weight:600}}
</style></head><body><div class="wrap">
{self._local_nav(lang)}
<div class="card">
  <h1>{html.escape(tr('QR de récupération', 'Recovery QR'))} : {html.escape(getattr(ident, 'name', '') or tr('Sans nom', 'Unnamed'))}</h1>
  <div class="warn">{html.escape(tr('Ce QR contient votre clé de secours. Ne le montrez à personne et ne prenez pas de capture d’écran.', 'This QR contains your recovery key. Do not show it to anyone and do not take a screenshot.'))}</div>
  <div class="qr"><img src="{qr}" alt="QR" style="width:320px;height:320px"></div>
  <p class="small" style="margin-top:14px"><strong>{html.escape(tr('Pour utiliser ce compte dans Private Browser sur votre téléphone :', 'To use this account in Private Browser on your phone:'))}</strong><br>
  {html.escape(tr('1. Ouvrez Private Browser sur le téléphone, puis le menu et « Identité Nostr ».', '1. Open Private Browser on the phone, then the menu and “Identité Nostr”.'))}<br>
  {html.escape(tr('2. Descendez à « Importer une clé » et touchez « Scanner un QR code ».', '2. Scroll to “Importer une clé” and tap “Scanner un QR code”.'))}<br>
  {html.escape(tr('3. Visez ce QR, donnez un nom au compte, puis validez l’import.', '3. Point at this QR, name the account, then confirm the import.'))}<br>
  {html.escape(tr('4. Fermez cette page.', '4. Close this page.'))}</p>
  <p class="small"><strong>{html.escape(tr('Pour garder une copie dans KeePass :', 'To keep a copy in KeePass:'))}</strong><br>
  {html.escape(tr('1. Scannez ce QR avec l’appareil photo du téléphone.', '1. Scan this QR with the phone camera.'))}<br>
  {html.escape(tr('2. Copiez le texte obtenu.', '2. Copy the resulting text.'))}<br>
  {html.escape(tr('3. Ouvrez KeePass sur le téléphone, créez une entrée « Private Browser », collez la clé dans le mot de passe.', '3. Open KeePass on the phone, create a “Private Browser” entry, paste the key into the password field.'))}<br>
  {html.escape(tr('4. Supprimez le texte du presse-papiers et ne gardez pas de photo du QR.', '4. Clear the clipboard and do not keep a photo of the QR.'))}</p>
  <p class="small">{html.escape(tr('Adresse publique (npub), pour vérification :', 'Public address (npub), for verification:'))}<code>{html.escape(npub)}</code></p>
  <p><a class="btn" href="pb://backup">{html.escape(tr('Retour', 'Back'))}</a></p>
</div>
{self._local_footer(lang)}
</div></body></html>"""

    def render_donate_page(self, lang: str = "fr", query=None) -> str:
        lang = "en" if (lang or self._effective_lang()) == "en" else "fr"
        name = (getattr(self.settings, "donation_name", "") or "Proappli").strip()
        lud16 = (getattr(self.settings, "donation_lud16", "") or "").strip()
        npub = (getattr(self.settings, "donation_npub", "") or "").strip()
        import re as _re
        from core import company

        def _https(v):
            v = (v or "").strip()
            return v if _re.match(r"^https://[^\s'\"<>]+$", v) else ""

        card_url = _https(getattr(self.settings, "donation_card_url", ""))
        monthly = []
        for item in (getattr(self.settings, "donation_monthly_links", None) or []):
            try:
                amt, url = str(item[0]).strip(), _https(item[1])
            except Exception:
                continue
            if url and _re.match(r"^\d{1,4}([.,]\d{1,2})?$", amt):
                monthly.append((amt, url))
        portal_url = _https(getattr(self.settings, "donation_portal_url", ""))
        btc = (getattr(self.settings, "donation_btc", "") or "").strip()
        if not _re.match(r"^(bc1[02-9ac-hj-np-z]{8,87}|[13][1-9A-HJ-NP-Za-km-z]{25,34})$", btc):
            btc = ""

        def tr(fr, en):
            return i18n_pick(lang, fr, en)

        title = tr("Soutenir " + name, "Support " + name)
        intro = tr(
            "Private Browser est un projet open source, local-first et sans publicité. "
            "Votre soutien aide à financer l’hébergement, le nom de domaine, le développement et les outils du projet.",
            "Private Browser is an open-source, local-first project with no ads. "
            "Your support helps fund hosting, the domain name, development and project tools.",
        )
        qr = self._nostr_qr_data_uri(lud16) if lud16 else ""
        qr_html = (
            f"<img src='{qr}' alt='QR {html.escape(lud16, quote=True)}' style='width:190px;height:190px;border-radius:14px;border:1px solid var(--border);background:var(--surface);padding:8px'/>"
            if qr else "<div class='note'>QR indisponible</div>"
        )
        zap_html = ""
        if npub:
            zap_html = (
                f"<div style='margin-top:12px'>"
                f"<a class='btn primary' href='pb://action/zap?peer={quote(npub, safe='')}'>{html.escape(tr('⚡ Faire un zap public au projet', '⚡ Send a public zap'))}</a>"
                f"</div>"
            )
        else:
            zap_html = (
                f"<div class='note' style='margin-top:12px'>"
                + html.escape(tr(
                    "Le zap Nostr sera disponible dès que le profil Nostr du projet sera publié.",
                    "Nostr zaps will be available once the project Nostr profile is published.",
                ))
                + "</div>"
            )

        npub_html = ""
        if npub:
            npub_html = (
                f"<div class='addr' style='margin-top:10px'>"
                f"<span class='note'>{html.escape(tr('Profil public du projet :', 'Project public profile:'))}</span>"
                f"<code id='donate-npub'>{html.escape(npub)}</code>"
                f"<button class='btn' type='button' onclick=\"pbDonateCopy('donate-npub')\">{html.escape(tr('Copier le npub', 'Copy npub'))}</button>"
                f"</div>"
                f"<p class='note'>{html.escape(tr('Ces informations sont publiques : adresse Lightning et npub. Aucune clé privée, aucun mot de passe, aucun secret n’est affiché ni nécessaire pour donner.', 'This information is public: Lightning address and npub. No private key, password or secret is shown or needed to donate.'))}</p>"
            )

        card_btns = ""
        if card_url:
            card_btns += (f"<a class='btn primary' href='{html.escape(card_url, quote=True)}' rel='noopener'>"
                          f"{html.escape(tr('💳 Faire un don (montant libre)', '💳 Donate (any amount)'))}</a> ")
        monthly_btns = "".join(
            f"<a class='btn primary' href='{html.escape(url, quote=True)}' rel='noopener'>"
            f"{html.escape(tr(f'🔁 {amt} € / mois', f'🔁 €{amt} / month'))}</a> "
            for amt, url in monthly)
        card_html = ""
        if card_btns or monthly_btns:
            portal = ""
            if monthly_btns and portal_url:
                portal = (f" <a href='{html.escape(portal_url, quote=True)}' rel='noopener'>"
                          f"{html.escape(tr('Gérer ou arrêter mon soutien', 'Manage or stop my support'))}</a>")
            card_html = (
                "<div class='card'>"
                f"<h2>{html.escape(tr('Carte bancaire, Apple Pay, Google Pay', 'Card, Apple Pay, Google Pay'))}</h2>"
                + (f"<h3>{html.escape(tr('Soutien mensuel', 'Monthly support'))}</h3>"
                   f"<p class='note'>{html.escape(tr('Le plus utile : un petit montant régulier permet de prévoir l’hébergement et le développement.', 'Most helpful: a small regular amount lets us plan hosting and development.'))}</p>"
                   f"<div class='addr'>{monthly_btns}</div>" if monthly_btns else "")
                + (f"<h3>{html.escape(tr('Don ponctuel', 'One-off donation'))}</h3>"
                   f"<div class='addr'>{card_btns}</div>" if card_btns else "")
                + "<ul>"
                f"<li>{html.escape(tr('Le paiement se fait sur la page sécurisée de Stripe : Private Browser ne voit jamais votre carte.', 'Payment happens on Stripe’s secure page: Private Browser never sees your card.'))}</li>"
                + (f"<li>{html.escape(tr('Le soutien mensuel s’arrête quand vous voulez, en un clic.', 'Monthly support can be stopped whenever you like, in one click.'))}{portal}</li>" if monthly_btns else "")
                + "</ul></div>"
            )

        btc_html = ""
        if btc:
            btc_qr = self._nostr_qr_data_uri("bitcoin:" + btc)
            btc_qr_html = (f"<img src='{btc_qr}' alt='QR bitcoin' style='width:190px;height:190px;border-radius:14px;"
                           "border:1px solid var(--border);background:var(--surface);padding:8px'/>") if btc_qr else ""
            btc_html = (
                "<div class='card'>"
                f"<h2>{html.escape(tr('Don en bitcoin (on-chain)', 'Bitcoin donation (on-chain)'))}</h2>"
                f"<p>{html.escape(tr('Pour un montant plus important ou depuis un wallet sans Lightning. Les frais de réseau sont payés par l’envoyeur.', 'For a larger amount or from a wallet without Lightning. Network fees are paid by the sender.'))}</p>"
                "<div class='addr'>"
                f"<code id='donate-btc'>{html.escape(btc)}</code>"
                f"<button class='btn' type='button' onclick=\"pbDonateCopy('donate-btc')\">{html.escape(tr('Copier l’adresse', 'Copy address'))}</button>"
                "</div>"
                f"<div class='qr'>{btc_qr_html}<div class='note'>{html.escape(tr('Scannez avec votre wallet Bitcoin.', 'Scan with your Bitcoin wallet.'))}</div></div>"
                "</div>"
            )

        copy_js = """<script>
function pbDonateCopy(id){
  var el=document.getElementById(id||'donate-addr');
  if(!el) return;
  var t=el.textContent.trim();
  try{
    if(navigator.clipboard && navigator.clipboard.writeText){ navigator.clipboard.writeText(t); }
    else{
      var ta=document.createElement('textarea'); ta.value=t; document.body.appendChild(ta); ta.select();
      try{ document.execCommand('copy'); }catch(e){}
      document.body.removeChild(ta);
    }
    var s=document.getElementById('donate-copy-status');
    if(s){ s.textContent='OK'; setTimeout(function(){ s.textContent=''; }, 2000); }
  }catch(e){}
}
</script>"""

        return f"""<!doctype html>
<html lang="{html.escape(lang)}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(title)}</title>
  {self._page_style()}
  <style>
    body{{margin:0;font-family:sans-serif;background:var(--bg);color:var(--text)}}
    .wrap{{max-width:900px;margin:0 auto;padding:24px}}
    .card{{background:var(--surface);border:1px solid var(--border);border-radius:16px;padding:20px;box-shadow:0 6px 20px rgba(0,0,0,.04);margin-bottom:14px}}
    h1{{margin:0 0 8px;font-size:28px}} h2{{margin:0 0 10px;font-size:18px}}
    p,li{{line-height:1.55}} .muted{{color:var(--muted)}}
    .addr{{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:12px 0}}
    .addr code{{background:var(--surface2);padding:10px 12px;border-radius:10px;font-size:16px;word-break:break-all}}
    .btn{{display:inline-block;padding:10px 14px;border-radius:10px;border:1px solid var(--border);background:var(--surface2);color:var(--text);text-decoration:none;font-weight:600;cursor:pointer}}
    .btn.primary{{background:var(--accent);border-color:var(--accent);color:var(--accent-text)}}
    .qr{{display:flex;gap:18px;align-items:center;flex-wrap:wrap;margin-top:12px}}
    .note{{font-size:13px;color:var(--muted)}}
    ul{{margin:8px 0 0 20px;padding:0}}
  </style>
</head>
<body>
<div class="wrap">
  {self._local_nav(lang)}
  <div class="card">
    <h1>💙 {html.escape(title)}</h1>
    <p class="muted">{html.escape(intro)}</p>
  </div>

  {card_html}

  <div class="card">
    <h2>Bitcoin</h2>
    <p class="note">{html.escape(tr('En Lightning (instantané, frais minimes) ou sur la chaîne Bitcoin. Un don discret ou un zap public, au choix.', 'Over Lightning (instant, tiny fees) or on the Bitcoin chain. A discreet donation or a public zap, your choice.'))}</p>
  </div>

  <div class="card">
    <h2>{html.escape(tr('Don discret (Lightning)', 'Discreet donation (Lightning)'))}</h2>
    <p>{html.escape(tr('Envoyez le montant de votre choix à cette adresse Lightning. Rien n’est publié sur Nostr : le montant et votre identité ne sont pas rendus publics.', 'Send any amount to this Lightning address. Nothing is published on Nostr: the amount and your identity are not made public.'))}</p>
    <ul>
      <li>{html.escape(tr('Aucun montant publié sur Nostr.', 'No amount published on Nostr.'))}</li>
      <li>{html.escape(tr('Aucun lien avec votre profil Nostr.', 'No link to your Nostr profile.'))}</li>
    </ul>
    <div class="addr">
      <code id="donate-addr">{html.escape(lud16 or '—')}</code>
      <button class="btn" type="button" onclick="pbDonateCopy('donate-addr')">{html.escape(tr('Copier l’adresse', 'Copy address'))}</button>
      <span id="donate-copy-status" class="note"></span>
    </div>
    <div class="qr">
      {qr_html}
      <div class="note">
        {html.escape(tr('Scannez ce QR code avec votre wallet Lightning (Blink, Wallet of Satoshi, Phoenix…).', 'Scan this QR code with your Lightning wallet (Blink, Wallet of Satoshi, Phoenix…).'))}
      </div>
    </div>
  </div>

  {btc_html}

  <div class="card">
    <h2>{html.escape(tr('Don public (Zap Nostr)', 'Public donation (Nostr zap)'))}</h2>
    <p>{html.escape(tr('Un zap est un paiement Lightning signé par votre compte Nostr. Le montant et votre npub sont publiés : c’est un soutien visible et remercié publiquement.', 'A zap is a Lightning payment signed by your Nostr account. The amount and your npub are published: it is a visible, publicly acknowledged show of support.'))}</p>
    <ul>
      <li>{html.escape(tr('Signé par votre compte Nostr actif.', 'Signed by your active Nostr account.'))}</li>
      <li>{html.escape(tr('Montant et expéditeur publics sur Nostr.', 'Amount and sender public on Nostr.'))}</li>
      <li>{html.escape(tr('Vous payez ensuite la facture avec votre wallet Lightning.', 'You then pay the invoice with your Lightning wallet.'))}</li>
    </ul>
    {zap_html}
    {npub_html}
  </div>

  <div class="card">
    <h2>{html.escape(tr('Ce que votre soutien finance', 'What your support funds'))}</h2>
    <ul>
      <li>{html.escape(tr('L’hébergement du site et des services du projet.', 'Hosting for the project website and services.'))}</li>
      <li>{html.escape(tr('Le nom de domaine et les outils de développement.', 'The domain name and development tools.'))}</li>
      <li>{html.escape(tr('Le temps de développement et les tests sur de vraies machines.', 'Development time and testing on real machines.'))}</li>
      <li>{html.escape(tr('Les actions de l’Espace Informatique de Vincennes autour du logiciel libre.', 'Espace Informatique de Vincennes activities around free software.'))}</li>
    </ul>
    <p class="note" style="margin-top:10px">{html.escape(tr('Merci ! Chaque petit don aide concrètement le projet.', 'Thank you! Every small donation concretely helps the project.'))}</p>
  </div>
  {company.html_box(lang, 'card')}
  {self._local_footer(lang)}
</div>
{copy_js}
</body>
</html>"""

    # --- le profil est-il publié sur Nostr ? ------------------------------------------------------
    def _zaps_pub_html(self, ident, lang: str = "fr") -> str:
        def tr(fr, en):
            return i18n_pick(lang, fr, en)
        st = (getattr(self, '_zap_pub', None) or {}).get(ident.id)
        e = html.escape
        if not st:
            return e(tr("Publication : pas encore vérifiée.", "Publication: not checked yet."))
        if st.get('wait'):
            return e(tr("Vérification en cours…", "Checking…"))
        if not st.get('answered'):
            return "⚠️ " + e(tr("Vérification impossible : aucun serveur Nostr n’a répondu. Réessayez plus tard.",
                               "Could not check: no Nostr server answered. Try again later."))
        if not st.get('found'):
            return "<strong>❌ " + e(tr("Pas publié", "Not published")) + "</strong> : " + e(tr(
                "les autres ne voient ni votre pseudo ni votre adresse Lightning.",
                "others see neither your nickname nor your Lightning address."))
        when = time.strftime(i18n_pick(lang, '%d/%m/%Y', '%Y-%m-%d'), time.localtime(st['created_at']))
        out = ("<strong>✅ " + e(tr("Publié", "Published")) + "</strong> " + e(tr(f"le {when}", f"on {when}"))
               + " · " + e(tr("pseudo", "nickname")) + " <strong>" + e(st.get('name') or '—') + "</strong> · Lightning <code>"
               + e(st.get('lud16') or '—') + "</code> · "
               + e(tr(f"trouvé sur {st['having']} serveur(s) sur {st['answered']}",
                      f"found on {st['having']} of {st['answered']} server(s)")))
        local = ((getattr(ident, 'name', '') or '').strip(), (getattr(ident, 'lud16', '') or '').strip())
        if (local[0] and local[0] != st.get('name')) or (local[1] and local[1] != st.get('lud16')):
            out += "<br>⚠️ " + e(tr(
                "C’est différent de ce qui est enregistré ici. Pour le mettre à jour : activez ce profil, puis « Publier le profil sur Nostr ».",
                "This differs from what is saved here. To update it: activate this profile, then “Publish profile on Nostr”."))
        return out

    def _zaps_check_published(self, ident_id: str, lang: str = "fr") -> None:
        """Vérifie un seul compte (jamais plusieurs dans la même demande) et met la page à jour sans la recharger."""
        ident = next((x for x in self.identity_store.identities if x.id == ident_id), None)
        if ident is None:
            return
        states = self._zap_pub = getattr(self, '_zap_pub', None) or {}
        if (states.get(ident_id) or {}).get('wait'):
            return
        states[ident_id] = {'wait': True}

        def show():
            js = ("(function(){var e=document.getElementById(" + json.dumps('pub-' + ident_id) + ");if(e)e.innerHTML="
                  + json.dumps(self._zaps_pub_html(ident, lang)).replace('</', '<\\/') + ";})();")
            for t in list(getattr(self, '_tabs', [])):
                if str(getattr(t, '_internal_uri', '') or '').startswith('pb://zaps'):
                    try:
                        t.webview.run_javascript(js, None, None, None)
                    except Exception:
                        pass
            return False

        def work():
            try:
                from core import nostr_client as nc
                st = nc.check_published(self.base_dir, ident.npub)
            except Exception:
                st = {'answered': 0}

            def done():
                states[ident_id] = st
                show()
                GLib.timeout_add(1500, show)      # si la page finissait encore de se charger
                return False
            GLib.idle_add(done)
        show()
        threading.Thread(target=work, daemon=True).start()

    def render_zaps_page(self, lang: str = "fr", query=None) -> str:
        from core.avatars import render_avatar_svg, DEFAULT_AVATAR_STYLE
        import urllib.parse as _u
        lang = "en" if (lang or self._effective_lang()) == "en" else "fr"
        q = dict(query or {})
        ident = self._active_identity()
        identities = list(getattr(self.identity_store, 'identities', []) or [])
        msg = str(q.get("msg") or "")
        ok = str(q.get("ok") or "")
        status = (getattr(self, "nostr_status", {}) or {}).get("zaps", {})
        status_msg = str(status.get("message") or status.get("msg") or "")
        status_ok = bool(status.get("ok"))

        def tr(fr, en):
            return i18n_pick(lang, fr, en)

        def avatar_data_uri(ident_obj):
            try:
                # Single rule: avatar = deterministic drawing from the npub.
                seed = f"{getattr(ident_obj, 'npub', '') or getattr(ident_obj, 'id', '')}"
                svg = render_avatar_svg(seed, DEFAULT_AVATAR_STYLE)
                return "data:image/svg+xml;utf8," + _u.quote(svg)
            except Exception:
                return ""

        title = tr("Recevoir des zaps (Lightning)", "Receive zaps (Lightning)")
        intro = tr(
            "Le moyen le plus simple pour recevoir des petits pourboires (zaps) avec votre profil Nostr. 3 étapes, sans réglage compliqué.",
            "The simplest way to receive small tips (zaps) with your Nostr profile. 3 steps, no complicated setup."
        )

        msg_html = ""
        if msg:
            cls = "ok" if ok == "1" else "err"
            msg_html = f"<div class='notice {cls}'>" + html.escape(msg) + "</div>"
        elif status_msg:
            cls = "ok" if status_ok else "err"
            msg_html = f"<div class='notice {cls}'>" + html.escape(status_msg) + "</div>"

        # --- Identity section (kept, but simple) ---
        ident_cards = []
        if not identities:
            no_ident = tr("Aucun profil Nostr sur cet appareil.", "No Nostr profile on this device.")
            create_lbl = tr("Créer mon profil (1 clic)", "Create my profile (1 click)")
            manage_lbl = tr("Importer un profil existant", "Import an existing profile")
            ident_cards.append(f"""
              <div class='notice err'>{html.escape(no_ident)}</div>
              <div class='row'>
                <a class='btn primary' href='pb://action/zaps-create-identity'>{html.escape(create_lbl)}</a>
                <a class='btn' href='pb://action/zaps-open-identities'>{html.escape(manage_lbl)}</a>
              </div>
            """)
        else:
            for it in identities:
                is_active = bool(ident and it.id == ident.id)
                av = avatar_data_uri(it)
                try:
                    from core.nostr_nip import pubhex_from_npub
                    _pk = pubhex_from_npub(getattr(it, 'npub', '') or '')
                    avatar_html = self._nostr_avatar_html(_pk, 112) if _pk else (f"<img class='avatar' src=\"{av}\" alt='' width='112' height='112'>" if av else "<div class='avatar ph'></div>")
                except Exception:
                    avatar_html = f"<img class='avatar' src=\"{av}\" alt='' width='112' height='112'>" if av else "<div class='avatar ph'></div>"
                npub = getattr(it, 'npub', '') or '—'
                lud16v = (getattr(it, 'lud16', '') or '').strip()
                has_lud16 = bool(lud16v)
                badge = f"<span class='badge {'ok' if has_lud16 else 'warn'}'>{html.escape(tr('Adresse Lightning prête', 'Lightning address ready') if has_lud16 else tr('Pas encore d’adresse Lightning', 'No Lightning address yet'))}</span>"
                active_badge = f"<span class='badge active'>{html.escape(tr('Profil actif', 'Active profile'))}</span>" if is_active else ""
                switch_btn = "" if is_active else f"<a class='btn smallbtn' href='pb://action/zaps-switch-identity?id={html.escape(_u.quote(it.id, safe=''), quote=True)}'>{html.escape(tr('Activer ce profil', 'Activate this profile'))}</a>"
                qr_btn = f"""<a class='btn smallbtn' href='pb://backup/qr?id={html.escape(_u.quote(it.id, safe=''), quote=True)}' aria-label="{html.escape(tr('Copier sur mon téléphone : ', 'Copy to my phone: ') + (getattr(it, 'name', '') or ''), quote=True)}">📱 {html.escape(tr('Copier sur mon téléphone', 'Copy to my phone'))}</a>""" if (getattr(it, 'nsec', '') or '').strip() else ''
                ident_cards.append(f"""
                <div class='idcard {'is-active' if is_active else ''}'>
                  {avatar_html}
                  <div class='idmeta'>
                    <div class='idname'>{html.escape(getattr(it,'name','') or tr('Sans nom','Unnamed'))} {active_badge} {badge}</div>
                    <div class='small muted'>Nostr : <code>{html.escape(npub)}</code></div>
                    <div class='small muted'>Lightning : <code>{html.escape(lud16v or '—')}</code></div>
                  </div>
                  <div class='idactions'>{switch_btn}</div>
                  <div class='idpub'>
                    <div class='small' id='pub-{html.escape(it.id, quote=True)}' role='status' aria-live='polite'>{self._zaps_pub_html(it, lang)}</div>
                    <div class='row' style='margin-top:6px'>
                      <a class='btn smallbtn' href='pb://action/zaps-check?id={html.escape(_u.quote(it.id, safe=''), quote=True)}' aria-label="{html.escape(tr('Vérifier la publication de ', 'Check publication of ') + (getattr(it, 'name', '') or ''), quote=True)}">🔎 {html.escape(tr('Vérifier la publication', 'Check publication'))}</a>
                      {qr_btn}
                    </div>
                  </div>
                </div>""")
            ident_cards.append(f"""
              <div class='row' style='margin-top:10px'>
                <a class='btn' href='pb://action/zaps-create-identity'>{html.escape(tr('Créer un autre profil', 'Create another profile'))}</a>
                <a class='btn' href='pb://action/zaps-open-identities'>{html.escape(tr('Gérer / importer des profils', 'Manage / import profiles'))}</a>
              </div>""")

        # --- Main simple flow for active identity ---
        receive_html = ""
        if ident is None:
            receive_html = f"<p class='muted'>{html.escape(tr('Créez ou activez un profil ci-dessus, puis revenez ici.', 'Create or activate a profile above, then come back here.'))}</p>"
        else:
            lud16 = (getattr(ident, "lud16", "") or "")
            name = (getattr(ident, 'name', '') or tr('Mon profil', 'My profile'))
            # Step 2: get lightning address (Blink recommended, but any works)
            blink_btn = tr("Ouvrir Blink (recommandé, simple)", "Open Blink (recommended, simple)")
            already_lbl = tr("Vous avez déjà une adresse Lightning ?", "Already have a Lightning address?")
            already_text = tr(
                "Parfait : collez-la ci-dessous. Cela fonctionne avec Blink, Wallet of Satoshi, Phoenix, Breez, Alby ou tout autre wallet qui fournit une adresse du type nom@domaine.",
                "Great: paste it below. This works with Blink, Wallet of Satoshi, Phoenix, Breez, Alby, or any wallet that gives an address like name@domain."
            )
            addr_label = tr("Votre adresse Lightning", "Your Lightning address")
            addr_ph = tr("ex: prenom@blink.sv", "e.g. name@blink.sv")
            save_btn = tr("Enregistrer", "Save")
            save_publish_btn = tr("Enregistrer et publier", "Save and publish")
            publish_note = tr("Un seul clic : l’adresse est enregistrée sur cet appareil et publiée sur votre profil Nostr pour que les autres puissent vous envoyer des zaps. L'adresse est publique (c’est normal).", "One click: the address is saved on this device and published on your Nostr profile so others can send you zaps. The address is public (that’s normal).")
            test_note = tr("Test : demandez à quelqu’un d’envoyer un petit zap à votre profil Nostr. L’argent arrive dans votre wallet.", "Test: ask someone to send a small zap to your Nostr profile. The money arrives in your wallet.")

            other_wallets = tr("Autres wallets (utilisateurs avancés)", "Other wallets (advanced users)")
            other_wallets_note = tr("Si vous utilisez déjà un autre wallet, gardez-le : collez simplement son adresse Lightning ci-dessus.", "If you already use another wallet, keep it: just paste its Lightning address above.")

            receive_html = f"""
            <div class='step'>
              <div class='stepn'>1</div>
              <div class='stepb'>
                <div class='stept'>{html.escape(tr('Votre profil', 'Your profile'))}</div>
                <div class='small muted'>{html.escape(tr('Profil actif :', 'Active profile:'))} <strong>{html.escape(name)}</strong></div>
              </div>
            </div>

            <div class='step'>
              <div class='stepn'>2</div>
              <div class='stepb'>
                <div class='stept'>{html.escape(tr('Obtenir une adresse Lightning (simple)', 'Get a Lightning address (simple)'))}</div>
                <p class='small muted' style='margin:6px 0'>{html.escape(tr("Recommandé pour débuter : Blink (simple, adresse du type prenom@blink.sv).", "Recommended for beginners: Blink (simple, address like name@blink.sv)."))}</p>
                <div class='row' style='margin:8px 0'>
                  <a class='btn primary' href='https://www.blink.sv/' target='_blank' rel='noopener noreferrer'>{html.escape(blink_btn)}</a>
                </div>
                <div class='small muted' style='margin:8px 0'>
                  <div><strong>{html.escape(tr('Comment faire dans Blink :', 'How to do it in Blink:'))}</strong></div>
                  <ol style='margin:6px 0 0 18px;padding:0'>
                    <li>{html.escape(tr('Installez Blink et créez un compte (mode « sans garde »).', 'Install Blink and create an account (self-custodial mode).'))}</li>
                    <li>{html.escape(tr('Ouvrez les réglages, puis « Adresse Lightning » (Lightning address).', 'Open settings, then “Lightning address”.'))}</li>
                    <li>{html.escape(tr('Touchez « Modifier », choisissez un nom (ex. prenom), validez.', 'Tap “Edit”, choose a name (e.g. firstname), confirm.'))}</li>
                    <li>{html.escape(tr('Votre adresse devient nom@blink.sv : collez-la à l’étape 3.', 'Your address becomes name@blink.sv: paste it in step 3.'))}</li>
                  </ol>
                  <div style='margin-top:6px'>{html.escape(tr('Aucun email n’est nécessaire : l’adresse Lightning est votre nom d’utilisateur suivi de @blink.sv.', 'No email is needed: the Lightning address is your username followed by @blink.sv.'))}</div>
                </div>
                <details class='small' style='margin-top:8px'>
                  <summary>{html.escape(already_lbl)}</summary>
                  <p style='margin:8px 0'>{html.escape(already_text)}</p>
                  <p class='muted'>{html.escape(other_wallets_note)}</p>
                  <ul class='links'>
                    <li><a href='https://www.walletofsatoshi.com/' target='_blank' rel='noopener noreferrer'>Wallet of Satoshi</a></li>
                    <li><a href='https://phoenix.acinq.co/' target='_blank' rel='noopener noreferrer'>Phoenix</a></li>
                    <li><a href='https://breez.technology/' target='_blank' rel='noopener noreferrer'>Breez</a></li>
                    <li><a href='https://getalby.com/' target='_blank' rel='noopener noreferrer'>Alby</a></li>
                  </ul>
                </details>
              </div>
            </div>

            <div class='step'>
              <div class='stepn'>3</div>
              <div class='stepb'>
                <div class='stept'>{html.escape(tr('Coller votre adresse et publier', 'Paste your address and publish'))}</div>
                <form method='GET' action='pb://action/zaps-save-publish' style='margin-top:8px'>
                  <label for='lud16'>{html.escape(addr_label)}</label>
                  <input type='text' id='lud16' name='lud16' value="{html.escape(lud16, quote=True)}" placeholder="{html.escape(addr_ph, quote=True)}" inputmode='email' autocomplete='off' spellcheck='false'>
                  <div class='row'>
                    <button class='btn primary' type='submit'>{html.escape(save_publish_btn)}</button>
                  </div>
                </form>
                <p class='small' style='margin-top:10px'>{html.escape(publish_note)}</p>
                <p class='small oktext'>✅ {html.escape(test_note)}</p>
              </div>
            </div>
            """

        backup_warn_html = ""
        if ident is not None and not (getattr(ident, 'backup_done_at', '') or '').strip():
            backup_warn_html = (
                "<div class='notice warn'>⚠ " + html.escape(tr(
                    'Sauvegardez votre clé de secours pour ne pas perdre votre profil si l’ordinateur tombe en panne.',
                    'Back up your recovery key so you do not lose your profile if the computer breaks.'
                )) + " <a href='pb://backup'>" + html.escape(tr('Sauvegarder maintenant', 'Back up now')) + "</a></div>"
            )
        publish_profile_btn_html = ""
        if ident is not None:
            publish_profile_btn_html = f"""
              <div class='row' style='margin-top:10px'>
                <a class='btn' href='pb://action/zaps-publish-profile'>{html.escape(tr('Publier le profil sur Nostr (nom + adresse)', 'Publish profile on Nostr (name + address)'))}</a>
              </div>
              <p class='small muted' style='margin-top:6px'>{html.escape(tr('Publie votre pseudo et votre adresse Lightning sur votre profil public.', 'Publishes your nickname and Lightning address on your public profile.'))}</p>
            """

        safety = [
            tr("Commencez avec de petits montants.", "Start with small amounts."),
            tr("Votre clé privée Nostr reste sur cet appareil. Ne la partagez jamais.", "Your Nostr private key stays on this device. Never share it."),
            tr("L’adresse Lightning est publique (normal pour recevoir des zaps).", "The Lightning address is public (normal for receiving zaps)."),
            tr("Plus tard (envoi de zaps) : une confirmation sera demandée avant chaque paiement.", "Later (sending zaps): confirmation will be asked before each payment."),
        ]
        safety_html = "".join(f"<li>{html.escape(x)}</li>" for x in safety)

        return f"""<!doctype html>
<html lang="{html.escape(lang)}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(title)}</title>
  {self._page_style()}
  <style>
    body{{margin:0;font-family:sans-serif;background:var(--bg);color:var(--text)}}
    .wrap{{max-width:980px;margin:0 auto;padding:24px}}
    .card{{background:var(--surface);border:1px solid var(--border);border-radius:16px;padding:18px;box-shadow:0 6px 20px rgba(0,0,0,.04);margin-bottom:14px}}
    h1{{margin:0 0 8px;font-size:28px}} h2{{margin:0 0 10px;font-size:18px}}
    p,li{{line-height:1.55}} .muted{{color:var(--muted)}}
    .notice{{padding:10px 12px;border-radius:10px;margin:10px 0;border:1px solid var(--border);background:var(--surface2)}}
    .notice.ok{{background:color-mix(in srgb, #16a34a 14%, var(--surface));border-color:color-mix(in srgb, #16a34a 45%, var(--surface));color:color-mix(in srgb, #16a34a 70%, var(--text))}}
    .notice.err{{background:color-mix(in srgb, var(--danger) 12%, var(--surface));border-color:color-mix(in srgb, var(--danger) 40%, var(--surface));color:color-mix(in srgb, var(--danger) 70%, var(--text))}}
    .warn{{background:color-mix(in srgb, #f59e0b 14%, var(--surface));border:1px solid color-mix(in srgb, #f59e0b 45%, var(--surface));border-radius:10px;padding:10px 12px}}
    label{{display:block;font-weight:600;margin:10px 0 6px}}
    input[type=text]{{width:100%;max-width:520px;padding:12px 14px;border:1px solid var(--border);border-radius:10px;font-size:16px}}
    .row{{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-top:10px}}
    .btn{{display:inline-block;padding:10px 14px;border-radius:10px;border:1px solid var(--border);background:var(--surface2);color:var(--text);text-decoration:none;font-weight:600}}
    .btn.primary{{background:var(--accent);border-color:var(--accent);color:var(--accent-text)}}
    .btn.smallbtn{{padding:6px 10px;font-size:13px}}
    .small{{font-size:13px;color:var(--muted)}}
    ul.links{{margin:8px 0 0 20px;padding:0}}
    .idcard{{display:flex;flex-wrap:wrap;gap:12px;align-items:center;padding:12px;border:1px solid var(--border);border-radius:12px;margin:10px 0;background:var(--surface)}}
    .idcard .idmeta{{flex:1 1 260px}}
    .idpub{{flex:1 0 100%;border-top:1px solid var(--border);padding-top:8px;overflow-wrap:anywhere}}
    .idcard.is-active{{border-color:var(--accent);background:color-mix(in srgb, var(--accent) 10%, var(--surface))}}
    .avatar{{width:112px;height:112px;border-radius:14px;border:1px solid var(--border);background:var(--surface);flex:0 0 auto}}
    .avatar.ph{{background:var(--surface2)}}
    .idmeta{{flex:1;min-width:0}}
    .idname{{font-weight:700;margin-bottom:4px}}
    .idactions{{flex:0 0 auto}}
    .badge{{display:inline-block;font-size:12px;padding:3px 8px;border-radius:999px;border:1px solid var(--border);margin-left:6px;background:var(--surface2);color:var(--text)}}
    .badge.ok{{background:color-mix(in srgb, #16a34a 14%, var(--surface));border-color:color-mix(in srgb, #16a34a 45%, var(--surface));color:color-mix(in srgb, #16a34a 70%, var(--text))}}
    .badge.warn{{background:color-mix(in srgb, #ea580c 12%, var(--surface));border-color:color-mix(in srgb, #ea580c 40%, var(--surface));color:color-mix(in srgb, #ea580c 70%, var(--text))}}
    .badge.active{{background:color-mix(in srgb, var(--accent) 10%, var(--surface));border-color:color-mix(in srgb, var(--accent) 45%, var(--surface));color:var(--accent)}}
    code{{background:var(--surface2);padding:2px 6px;border-radius:6px;word-break:break-all}}
    .step{{display:flex;gap:14px;align-items:flex-start;padding:14px 0;border-bottom:1px solid var(--border)}}
    .step:last-child{{border-bottom:0;padding-bottom:0}}
    .stepn{{width:30px;height:30px;border-radius:999px;background:var(--accent);color:var(--accent-text);display:flex;align-items:center;justify-content:center;font-weight:700;flex:0 0 auto}}
    .stepb{{flex:1;min-width:0}}
    .stept{{font-weight:700;font-size:16px;margin-bottom:2px}}
    .oktext{{color:color-mix(in srgb, #16a34a 70%, var(--text))}}
    details.card summary{{cursor:pointer}}
    .kv{{display:flex;gap:10px;align-items:flex-start;margin:8px 0;flex-wrap:wrap}}
    .kv .k{{min-width:220px;color:var(--muted);font-weight:600}}
    .kv .v{{word-break:break-all}}
  </style>
</head>
<body>
<div class="wrap">
  {self._local_nav(lang, active='zaps')}
  <div class="card">
    <h1>⚡ {html.escape(title)}</h1>
    <p class="muted">{html.escape(intro)}</p>
    {msg_html}
    {backup_warn_html}
  </div>

  <div class="card">
    <h2>{html.escape(tr('Votre profil', 'Your profile'))}</h2>
    {''.join(ident_cards)}
    {publish_profile_btn_html}
    <div class='row' style='margin-top:10px'>
      <a class='btn' href='pb://backup'>💾 {html.escape(tr('Sauvegarder mon profil', 'Back up my profile'))}</a>
    </div>
  </div>

  <div class="card">
    <h2>{html.escape(tr('Recevoir des zaps', 'Receive zaps'))}</h2>
    {receive_html}
  </div>


  <div class="card">
    <h2>{html.escape(tr('Conseils de sécurité', 'Safety tips'))}</h2>
    <ul>{safety_html}</ul>
  </div>
  {self._local_footer(lang)}
</div>
</body>
</html>"""


    def render_welcome_page(self, lang: str = "fr", query=None) -> str:
        """Assistant de démarrage : profil Nostr, adresse Lightning (Blink), e-mail."""
        lang = "en" if (lang or self._effective_lang()) == "en" else "fr"
        q = dict(query or {})
        msg = str(q.get("msg") or "")
        ok = str(q.get("ok") or "")

        def tr(fr, en):
            return i18n_pick(lang, fr, en)

        ident = self._active_identity()

        msg_html = ""
        if msg:
            cls = "ok" if ok == "1" else "err"
            color = ("color-mix(in srgb, #16a34a 70%, var(--text))" if cls == "ok"
                     else "color-mix(in srgb, var(--danger) 70%, var(--text))")
            bg = ("color-mix(in srgb, #16a34a 14%, var(--surface))" if cls == "ok"
                  else "color-mix(in srgb, var(--danger) 12%, var(--surface))")
            msg_html = f"<div class='notice' style='background:{bg};color:{color}'>{html.escape(msg)}</div>"

        # ---- Étape 1 : identité Nostr
        if ident is None:
            step1_body = f"""
              <p class='muted'>{html.escape(tr(
                "Tout Private Browser fonctionne sans compte : navigation, flux RSS, radios, favoris, jeux. Une identité Nostr, créée et stockée sur cet appareil, sans e-mail ni mot de passe, débloque en plus : contacts, messages privés, publications, zaps (pourboires Lightning), avatars et classements des jeux.",
                "All of Private Browser works without an account: browsing, RSS feeds, radios, bookmarks, games. A Nostr identity, created and stored on this device with no email or password, additionally unlocks: contacts, private messages, posts, zaps (Lightning tips), avatars and game leaderboards."
              ))}</p>
              <div class='row'>
                <a class='btn primary' href='pb://action/zaps-create-identity?next=pb://welcome'>{html.escape(tr("Créer mon profil Nostr", "Create my Nostr profile"))}</a>
                <a class='btn' href='pb://action/zaps-open-identities?next=pb://welcome'>{html.escape(tr("J’ai déjà une clé (nsec)", "I already have a key (nsec)"))}</a>
              </div>
              <p class='small muted'>{html.escape(tr(
                "Vous pourrez le faire plus tard depuis la page ⚡ Zaps ou le menu Aide → Assistant de démarrage.",
                "You can also do this later from the ⚡ Zaps page or Help menu → Setup assistant."
              ))}</p>"""
            step1_badge = f"<span class='badge warn'>{html.escape(tr('à faire', 'to do'))}</span>"
        else:
            name = getattr(ident, "name", "") or tr("Mon profil", "My profile")
            npub = getattr(ident, "npub", "") or "—"
            avatar_html = ""
            try:
                from core.nostr_nip import pubhex_from_npub
                pk = pubhex_from_npub(npub)
                if pk:
                    avatar_html = self._nostr_avatar_html(pk, 52)
            except Exception:
                avatar_html = ""
            warn = ""
            if not (getattr(ident, "backup_done_at", "") or "").strip():
                warn = (f"<div class='notice' style='background:color-mix(in srgb, #ea580c 12%, var(--surface));color:color-mix(in srgb, #ea580c 70%, var(--text))'>⚠ "
                        + html.escape(tr("Notez votre clé de secours pour ne pas perdre ce profil.",
                                         "Write down your recovery key so you do not lose this profile."))
                        + f" <a href='pb://backup'>{html.escape(tr('Sauvegarder', 'Back up'))}</a></div>")
            step1_body = f"""
              <div class='idcard is-active'>
                {avatar_html}
                <div class='idmeta'>
                  <div class='idname'>{html.escape(name)} <span class='badge ok'>{html.escape(tr('profil prêt', 'profile ready'))}</span></div>
                  <div class='small muted'>Nostr : <code>{html.escape(npub)}</code></div>
                </div>
              </div>
              {warn}
              <div class='row'>
                <a class='btn' href='pb://action/zaps-open-identities?next=pb://welcome'>{html.escape(tr("Gérer / importer des profils", "Manage / import profiles"))}</a>
                <a class='btn' href='pb://backup'>💾 {html.escape(tr("Sauvegarder ma clé", "Back up my key"))}</a>
              </div>"""
            step1_badge = f"<span class='badge ok'>{html.escape(tr('fait', 'done'))}</span>"

        # ---- Étape 2 : adresse Lightning (Blink)
        if ident is None:
            step2_body = f"<p class='muted'>{html.escape(tr('Disponible après l’étape 1 : une adresse Lightning se rattache à votre profil Nostr.', 'Available after step 1: a Lightning address is linked to your Nostr profile.'))}</p>"
            step2_badge = f"<span class='badge'>{html.escape(tr('plus tard', 'later'))}</span>"
        else:
            lud16 = (getattr(ident, "lud16", "") or "").strip()
            ready = bool(lud16)
            step2_badge = (f"<span class='badge ok'>{html.escape(tr('fait', 'done'))}</span>" if ready
                           else f"<span class='badge warn'>{html.escape(tr('à faire', 'to do'))}</span>")
            step2_body = f"""
              <p class='muted'>{html.escape(tr(
                "Pour recevoir des zaps (pourboires) et être payé en Lightning, il faut une adresse de type nom@blink.sv. Blink est le plus simple pour débuter : créez un compte, choisissez une adresse Lightning (Réglages → Adresse Lightning), puis collez-la ici.",
                "To receive zaps (tips) and get paid over Lightning, you need an address like name@blink.sv. Blink is the simplest to start: create an account, choose a Lightning address (Settings → Lightning address), then paste it here."
              ))}</p>
              <div class='row'>
                <a class='btn' href='https://www.blink.sv/' target='_blank' rel='noopener noreferrer'>⚡ {html.escape(tr("Ouvrir Blink (blink.sv)", "Open Blink (blink.sv)"))}</a>
                <a class='btn' href='pb://zaps'>{html.escape(tr("Guide détaillé Zaps", "Detailed Zaps guide"))}</a>
              </div>
              <form method='GET' action='pb://action/zaps-save-publish' style='margin-top:10px'>
                <input type='hidden' name='next' value='pb://welcome'>
                <label for='welcome-lud16'>{html.escape(tr("Votre adresse Lightning", "Your Lightning address"))}</label>
                <input type='text' id='welcome-lud16' name='lud16' value="{html.escape(lud16, quote=True)}" placeholder='prenom@blink.sv' inputmode='email' autocomplete='off' spellcheck='false'>
                <div class='row'>
                  <button class='btn primary' type='submit'>{html.escape(tr("Enregistrer et publier sur mon profil", "Save and publish on my profile"))}</button>
                  <span class='small muted'>{html.escape(tr("L’adresse est publique : c’est normal, elle sert à recevoir.", "The address is public: that is normal, it is used to receive."))}</span>
                </div>
              </form>"""

        # ---- Étape 3 : e-mail
        step3_body = f"""
          <p class='muted'>{html.escape(tr(
            "Private Browser peut relever et envoyer vos e-mails (IMAP/SMTP) depuis la page Messagerie, sans les confier à un troisième service. L’assistant reconnaît les principaux fournisseurs (Gmail, Outlook, Free, Orange, OVH, etc.) et règle les serveurs à votre place.",
            "Private Browser can fetch and send your email (IMAP/SMTP) from the Mail page, without handing it to a third service. The assistant knows the main providers (Gmail, Outlook, Free, Orange, OVH, etc.) and fills in the servers for you."
          ))}</p>
          <div class='row'>
            <a class='btn primary' href='pb://action/mail-config'>{html.escape(tr("Configurer un compte e-mail", "Configure an email account"))}</a>
            <a class='btn' href='pb://mail'>{html.escape(tr("Ouvrir la messagerie", "Open mail"))}</a>
          </div>
          <p class='small muted'>{html.escape(tr("Facultatif : vous pouvez passer cette étape et la reprendre plus tard.", "Optional: you can skip this step and do it later."))}</p>"""

        done_btn = html.escape(tr("Terminer et commencer à naviguer", "Finish and start browsing"))
        skip_btn = html.escape(tr("Plus tard", "Later"))

        return f"""<!doctype html>
<html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(tr("Bienvenue dans Private Browser", "Welcome to Private Browser"))}</title>
{self._page_style()}
<style>
  :root{{--card:var(--surface)}}
  body{{margin:0;background:var(--bg);color:var(--text);font-family:system-ui,-apple-system,Segoe UI,sans-serif;line-height:1.5}}
  .wrap{{max-width:860px;margin:0 auto;padding:20px 16px 48px}}
  .card{{background:var(--card);border:1px solid var(--border);border-radius:14px;padding:18px 20px;margin:14px 0}}
  h1{{margin:0 0 6px;font-size:26px}} h2{{margin:0;font-size:18px}}
  .muted{{color:var(--muted)}} .small{{font-size:13px;color:var(--muted)}}
  label{{display:block;font-weight:600;margin:10px 0 6px}}
  input[type=text]{{width:100%;max-width:520px;padding:12px 14px;border:1px solid var(--border);border-radius:10px;font-size:16px}}
  .row{{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-top:10px}}
  .btn{{display:inline-block;padding:10px 14px;border-radius:10px;border:1px solid var(--border);background:var(--surface2);color:var(--text);text-decoration:none;font-weight:600}}
  .btn.primary{{background:var(--accent);border-color:var(--accent);color:var(--accent-text)}}
  .step{{display:flex;gap:14px;align-items:flex-start;padding:16px 0;border-bottom:1px solid var(--border)}}
  .step:last-child{{border-bottom:0}}
  .stepn{{width:32px;height:32px;border-radius:999px;background:var(--accent);color:var(--accent-text);display:flex;align-items:center;justify-content:center;font-weight:700;flex:0 0 auto}}
  .stepb{{flex:1;min-width:0}} .stept{{font-weight:700;font-size:17px;display:flex;gap:8px;align-items:center;flex-wrap:wrap}}
  .idcard{{display:flex;gap:12px;align-items:center;padding:12px;border:1px solid var(--accent);border-radius:12px;margin:8px 0;background:color-mix(in srgb, var(--accent) 10%, var(--surface))}}
  .idmeta{{flex:1;min-width:0}} .idname{{font-weight:700}}
  .badge{{display:inline-block;font-size:12px;padding:2px 8px;border-radius:999px;border:1px solid var(--border);background:var(--surface2);color:var(--text)}}
  .badge.ok{{background:color-mix(in srgb, #16a34a 14%, var(--surface));border-color:color-mix(in srgb, #16a34a 45%, var(--surface));color:color-mix(in srgb, #16a34a 70%, var(--text))}} .badge.warn{{background:color-mix(in srgb, #ea580c 12%, var(--surface));border-color:color-mix(in srgb, #ea580c 40%, var(--surface));color:color-mix(in srgb, #ea580c 70%, var(--text))}}
  .notice{{padding:10px 12px;border-radius:10px;margin:10px 0;font-size:14px}}
  code{{background:var(--surface2);padding:2px 6px;border-radius:6px;word-break:break-all;font-size:13px}}
  .nav, .footer{{font-size:13px;color:var(--muted)}}
  .footer{{margin-top:20px;text-align:center}}
</style></head>
<body><div class="wrap">
  <div class="card">
    <h1>👋 {html.escape(tr("Bienvenue dans Private Browser", "Welcome to Private Browser"))}</h1>
    <p class="muted">{html.escape(tr(
      "Trois étapes faciles, toutes facultatives, pour débloquer toutes les fonctions. Vous pouvez tout laisser de côté et y revenir quand vous voulez (menu Aide → Assistant de démarrage).",
      "Three easy steps, all optional, to unlock every feature. You can skip everything and come back any time (Help menu → Setup assistant)."
    ))}</p>
    {msg_html}
  </div>
  <div class="card">
    <div class="step">
      <div class="stepn">1</div>
      <div class="stepb">
        <div class="stept">{html.escape(tr("Profil Nostr", "Nostr profile"))} {step1_badge}</div>
        {step1_body}
      </div>
    </div>
    <div class="step">
      <div class="stepn">2</div>
      <div class="stepb">
        <div class="stept">{html.escape(tr("Adresse Lightning (Blink)", "Lightning address (Blink)"))} {step2_badge}</div>
        {step2_body}
      </div>
    </div>
    <div class="step">
      <div class="stepn">3</div>
      <div class="stepb">
        <div class="stept">{html.escape(tr("Adresses e-mail", "Email addresses"))}</div>
        {step3_body}
      </div>
    </div>
  </div>
  <div class="row" style="justify-content:center">
    <a class="btn primary" href="pb://action/welcome-done">{done_btn}</a>
    <a class="btn" href="pb://action/welcome-done">{skip_btn}</a>
  </div>
  {self._local_footer(lang)}
</div></body></html>"""

    def render_videos_page(self, lang: str = "fr", query=None, loading_subs: bool = False) -> str:
        own = {k: (v[0] if isinstance(v, list) else v) for k, v in (query or {}).items()}
        if own.get('mine'):
            return self.render_my_videos(lang, own.get('p', ''))
        relay, hls_js = '', ''
        if self.TV_IN_PAGE and HLS_JS.is_file():
            relay = f'pb-media://v/?k={self.media_relay().token}&u='
            hls_js = '<script>' + HLS_JS.read_text(encoding='utf-8') + '</script>'
        from core import video_subscriptions as vsub
        from urllib.parse import quote as _q
        lang = "en" if (lang or self._effective_lang()) == "en" else "fr"
        q = dict(query or {})
        initial_q = html.escape(str(q.get('q') or q.get('query') or ''), quote=True)
        sub_ok = str(q.get('sub_ok') or '')
        sub_msg = str(q.get('sub_msg') or '')
        subs = []
        latest = {'items': [], 'errors': [], 'count': 0, 'subs': 0, 'fetched_at': ''}
        try:
            subs = vsub.load_subscriptions(self.base_dir)
            latest = vsub.load_latest_cache(self.base_dir)
        except Exception:
            subs = []

        title = i18n_pick(lang, "Vidéos", "Videos")
        intro = (i18n_pick(lang, "Recherchez des vidéos et suivez vos chaînes.", "Search videos and follow your channels."))
        lbl_search = i18n_pick(lang, "Rechercher une vidéo...", "Search videos...")
        lbl_search_btn = i18n_pick(lang, "Rechercher", "Search")
        lbl_test = i18n_pick(lang, "Test support média", "Media support test")
        lbl_ready = i18n_pick(lang, "Prêt.", "Ready.")
        lbl_sources = (i18n_pick(lang, "Sources : YouTube, CrowdBunker, Odysee, PeerTube. Abonnements récupérés localement à la demande.", "Sources: YouTube, CrowdBunker, Odysee, PeerTube. Subscriptions fetched locally on demand."))
        lbl_log = i18n_pick(lang, "Journal IPC", "IPC log")
        lbl_player = i18n_pick(lang, "Lecteur", "Player")
        lbl_fullscreen = i18n_pick(lang, "Plein écran", "Fullscreen")
        lbl_exit_fullscreen = i18n_pick(lang, "Quitter le plein écran", "Exit fullscreen")
        lbl_close = i18n_pick(lang, "Fermer", "Close")
        lbl_results = i18n_pick(lang, "Résultats", "Results")
        lbl_no_results = i18n_pick(lang, "Aucun résultat.", "No results.")
        lbl_resolving = i18n_pick(lang, "Résolution du flux…", "Resolving stream…")
        lbl_no_stream = i18n_pick(lang, "Aucun flux exploitable retourné.", "No playable stream returned.")
        lbl_embed = i18n_pick(lang, "Pas de flux direct lisible. Ouvrir l’embed", "No direct playable stream. Open embed")
        lbl_no_decoder = (i18n_pick(lang, "Cette vidéo ne peut pas être lue ici. S’il manque un décodeur (Ubuntu, Debian), tapez dans un terminal : sudo apt install gstreamer1.0-libav gstreamer1.0-plugins-bad, puis relancez le navigateur.", "This video cannot play here. If a decoder is missing (Ubuntu, Debian), type in a terminal: sudo apt install gstreamer1.0-libav gstreamer1.0-plugins-bad, then restart the browser."))
        lbl_save_first = i18n_pick(lang, "Les vidéos CrowdBunker ne peuvent pas être lues dans cette version (Windows, Mac). Cliquez sur « ⬇ MP4 » ci-dessus pour enregistrer la vidéo et la regarder.", "CrowdBunker videos cannot play in this version (Windows, Mac). Click “⬇ MP4” above to save the video and watch it.")
        lbl_yt_old = (i18n_pick(lang, "YouTube refuse cette vidéo : le programme yt-dlp de cet ordinateur est trop ancien.", "YouTube refuses this video: yt-dlp on this computer is too old."))
        lbl_yt_update = i18n_pick(lang, "Mettre à jour yt-dlp (3 Mo) et relire", "Update yt-dlp (3 MB) and play again")
        lbl_yt_busy = i18n_pick(lang, "Mise à jour de yt-dlp…", "Updating yt-dlp…")
        lbl_play_here = i18n_pick(lang, "Lire ici", "Play here")
        lbl_open_on = i18n_pick(lang, "Ouvrir sur ", "Open on ")
        lbl_open_site = i18n_pick(lang, "Ouvrir le site de la vidéo", "Open the video’s website")
        lbl_how = (i18n_pick(lang, "Cliquez sur l’image ou le titre d’une vidéo pour la lire ici. « ↗ Ouvrir sur… » ouvre son site dans un nouvel onglet.", "Click a video’s picture or title to play it here. “↗ Open on…” opens its website in a new tab."))
        lbl_playing = i18n_pick(lang, "Lecture en cours (flux localement résolu).", "Playing (stream resolved locally).")

        # Subscriptions HTML
        sub_notice = ""
        if sub_msg:
            cls = 'ok' if sub_ok == '1' else 'err'
            sub_notice = f"<div class='v-notice {cls}'>" + html.escape(sub_msg) + "</div>"
        if loading_subs:
            sub_notice += f"<div class='v-notice'>" + html.escape(i18n_pick(lang, "Récupération des dernières vidéos...", "Fetching latest videos...")) + "</div>"
        # show last refresh errors (helpful for debugging e.g. outdated yt-dlp)
        cache_errors = list((latest or {}).get('errors') or [])
        if cache_errors and not loading_subs:
            err_lines = []
            for e in cache_errors[:5]:
                name = html.escape(str((e or {}).get('name') or ''))
                err = html.escape(str((e or {}).get('error') or ''))
                err_lines.append(f"<li><strong>{name}</strong> : <span style='white-space:pre-wrap'>{err}</span></li>")
            hint = ''
            joined = ' '.join(str((e or {}).get('error') or '') for e in cache_errors).lower()
            if '403' in joined or 'yt-dlp' in joined or 'unable to download json metadata' in joined:
                hint = "<div class='v-muted' style='margin-top:8px'>" + html.escape(
                    i18n_pick(lang, "Conseil : CrowdBunker/YouTube dépendent de yt-dlp. Si vous voyez 403, mettez yt-dlp à jour (ex: python3 -m pip install -U yt-dlp) puis relancez l'actualisation.", "Tip: CrowdBunker/YouTube depend on yt-dlp. If you see 403, update yt-dlp (e.g. python3 -m pip install -U yt-dlp) then refresh again.")
                ) + "</div>"
            sub_notice += "<div class='v-notice err'><div><strong>" + html.escape(i18n_pick(lang, "Erreurs lors de la dernière actualisation :", "Errors during last refresh:")) + "</strong></div><ul style='margin:8px 0 0 18px;padding:0'>" + ''.join(err_lines) + "</ul>" + hint + "</div>"

        import re as _re
        import datetime as _dt

        def _clean_name(v):
            v = str(v or '').strip()
            v = _re.sub(r'^[=\-\s]+', '', v)
            v = _re.sub(r'[=\-\s]+$', '', v)
            return v.strip() or str(v or '')

        def _fmt_date(v):
            v = str(v or '').strip()
            if not v:
                return ''
            try:
                dt = _dt.datetime.fromisoformat(v.replace('Z', '+00:00'))
                return dt.strftime('%d/%m/%Y')
            except Exception:
                pass
            try:
                dt = _dt.datetime.strptime(v[:10], '%Y-%m-%d')
                return dt.strftime('%d/%m/%Y')
            except Exception:
                return v[:10]

        subs_rows = []
        for ssub in subs:
            sname = html.escape(_clean_name(ssub.get('name') or ssub.get('url') or ''))
            splat = html.escape(str(ssub.get('platform') or ''))
            surl = str(ssub.get('url') or '')
            sid = html.escape(str(ssub.get('id') or ''), quote=True)
            link = f"<a href='{html.escape(surl, quote=True)}' target='_blank' rel='noopener noreferrer'>{sname}</a>" if surl else sname
            subs_rows.append(
                f"<span class='sub-pill' title='{html.escape(surl, quote=True)}'>"
                f"<span class='sub-plat'>{splat}</span>{link}"
                f"<a class='sub-x' href='pb://action/videos-unsubscribe?id={sid}' title='{html.escape('Se désabonner' if lang!='en' else 'Unsubscribe', quote=True)}'>×</a>"
                f"</span>"
            )
        subs_list_html = ''.join(subs_rows) if subs_rows else f"<p class='v-muted'>{html.escape('Aucun abonnement pour le moment.' if lang!='en' else 'No subscriptions yet.')}</p>"

        latest_items = list((latest or {}).get('items') or [])[:40]
        latest_html_items = []
        for it in latest_items:
            t = html.escape(str(it.get('title') or it.get('url') or ''))
            u = html.escape(str(it.get('url') or ''), quote=True)
            ch = html.escape(_clean_name(it.get('channel') or it.get('subscription_name') or ''))
            plat = html.escape(str(it.get('platform') or ''))
            pub = html.escape(_fmt_date(it.get('published') or ''))
            thumb = str(it.get('thumbnail') or '')
            thumb_html = f"<img class='v-thumb' src='{html.escape(thumb, quote=True)}' loading='lazy' alt=''>" if thumb.startswith(('https://','http://')) else "<div class='v-thumb-placeholder'>vidéo</div>"
            # play action: for youtube/odysee open source in new tab (no direct local stream resolver yet), for peertube try resolve if we have enough info
            play_btn = ''
            if str(it.get('platform')) == 'peertube' and it.get('url'):
                # open source page for now; peertube search results support play in results area
                pass
            meta = " · ".join([x for x in [plat, ch, pub] if x])
            raw_u = str(it.get('url') or '')
            dl_links = ''
            if raw_u:
                q_u = quote(raw_u, safe='')
                site = {'youtube': 'YouTube', 'crowdbunker': 'CrowdBunker', 'odysee': 'Odysee', 'peertube': 'PeerTube'}.get(str(it.get('platform') or '').lower()) or urlsplit(raw_u).hostname or ''
                dl_links = (
                    f"<div class='v-row v-main'><button class='v-btn small primary' type='button' data-sub-url='{u}' data-sub-platform='{plat}' data-sub-title='{t}' aria-label='{html.escape(lbl_play_here)} : {t}'>▶ {html.escape(lbl_play_here)}</button>"
                    f"<a class='v-btn small' href='{u}' target='_blank' rel='noopener noreferrer'>↗ {html.escape(lbl_open_on + site)}</a></div>"
                    f"<div class='v-row' style='margin-top:6px'>"
                    f"<a class='v-btn small' href='pb://action/videos-download?fmt=mp4&url={q_u}'>⬇ MP4</a>"
                    f"<a class='v-btn small' href='pb://action/videos-download?fmt=mp3&url={q_u}'>🎵 MP3</a>"
                    f"</div>"
                )
            latest_html_items.append(f"""
            <div class='v-card sub-card'>
              <button class='v-thumb-btn' type='button' data-sub-url='{u}' data-sub-platform='{plat}' data-sub-title='{t}' tabindex='-1' aria-hidden='true'>{thumb_html}</button>
              <div class='v-title'><button class='v-name' type='button' data-sub-url='{u}' data-sub-platform='{plat}' data-sub-title='{t}' title='{t}'><span>{t}</span></button></div>
              <div class='v-meta'>{meta}</div>
              {dl_links}
            </div>""")
        latest_html = ''.join(latest_html_items) if latest_html_items else f"<p class='v-muted' id='subs-empty'>{html.escape('Aucune vidéo chargée. Cliquez sur “Rafraîchir les abonnements”.' if lang!='en' else 'No videos loaded. Click “Refresh subscriptions”.')}</p>"
        fetched_at = html.escape(str((latest or {}).get('fetched_at') or ''))

        add_lbl = i18n_pick(lang, "Ajouter une chaîne (URL)", "Add a channel (URL)")
        add_ph = i18n_pick(lang, "https://www.youtube.com/@chaine ou /channel/UC..., https://odysee.com/@Nom:ID, https://crowdbunker.com/@Nom, PeerTube...", "https://www.youtube.com/@channel or /channel/UC..., https://odysee.com/@Name:ID, https://crowdbunker.com/@Name, PeerTube...")
        add_btn = i18n_pick(lang, "S'abonner", "Subscribe")
        refresh_lbl = i18n_pick(lang, "Rafraîchir les abonnements", "Refresh subscriptions")
        subs_title = i18n_pick(lang, "Abonnements", "Subscriptions")
        latest_title = i18n_pick(lang, "Dernières vidéos des abonnements", "Latest from subscriptions")
        subs_help = (i18n_pick(lang, "Collez l’URL d’une chaîne YouTube, PeerTube, Odysee ou CrowdBunker.", "Paste a YouTube, PeerTube, Odysee or CrowdBunker channel URL."))
        platform_lbl = i18n_pick(lang, "Plateforme", "Platform")

        _allowed_src = ('youtube', 'crowdbunker', 'odysee', 'peertube')
        saved_sources = [x for x in (getattr(self.settings, 'video_sources', None) or []) if x in _allowed_src]
        if not saved_sources:
            saved_sources = list(_allowed_src)
        def _chk(name):
            return ' checked' if name in saved_sources else ''

        return f"""<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'>
<title>{html.escape(title)}</title>
<base href="https://proappli.com/">
{self._page_style()}
<style>
.v-box{{background:var(--surface);border:1px solid var(--border);border-radius:14px;padding:16px;margin-bottom:14px;box-shadow:0 2px 10px rgba(0,0,0,.03)}}
.v-box h2{{font-size:16px;margin:0}}
.v-muted{{color:var(--muted);font-size:13px}}
.v-input{{width:100%;box-sizing:border-box;padding:10px 12px;border-radius:10px;border:1px solid var(--border);background:var(--bg);color:var(--text)}}
.v-btn{{display:inline-flex;align-items:center;justify-content:center;gap:6px;padding:9px 13px;border-radius:10px;border:1px solid var(--border);background:var(--surface2);color:var(--text);text-decoration:none;font-weight:700;cursor:pointer;font-size:13px}}
.v-btn:hover{{border-color:var(--accent);text-decoration:none}}
.v-btn.primary{{background:var(--accent);color:#fff;border-color:var(--accent)}}
.v-btn.small{{padding:6px 10px;font-size:12px}}
.tabs2{{display:flex;gap:8px;margin:0 0 14px}}.tabs2 a{{text-decoration:none}}.tabs2 a[aria-current]{{background:var(--accent);color:var(--accent-text,#fff);border-color:var(--accent)}}
.v-row{{display:flex;gap:8px;flex-wrap:wrap;align-items:center}}
.v-results{{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:14px}}
.v-card{{display:flex;flex-direction:column;border:1px solid var(--border);border-radius:14px;background:var(--surface2);padding:10px;transition:transform .12s ease,box-shadow .12s ease,border-color .12s ease}}
.v-card:hover{{border-color:var(--accent);transform:translateY(-2px);box-shadow:0 8px 22px rgba(0,0,0,.08)}}
.v-thumb-btn{{display:block;padding:0;margin:0;border:0;background:none;width:100%;cursor:pointer;text-align:left}}
.v-thumb{{width:100%;aspect-ratio:16/9;object-fit:cover;border-radius:10px;background:#0002;border:1px solid var(--border);display:block}}
.v-thumb-placeholder{{display:flex;align-items:center;justify-content:center;color:#888;font-size:12px;aspect-ratio:16/9;border-radius:10px;background:#0002;border:1px solid var(--border)}}
.v-title{{font-weight:700;margin:8px 0 4px 0;font-size:14px;line-height:1.35;min-height:2.7em}}
.v-name span{{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}}
.v-name{{border:0;background:none;padding:0;margin:0;color:inherit;font:inherit;text-align:left;cursor:pointer}}
.v-name:hover{{text-decoration:underline}}
.v-main{{margin-top:8px}}
.v-thumb-btn{{position:relative}}
.v-thumb-btn::after{{content:'▶';position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);width:46px;height:46px;line-height:46px;text-align:center;border-radius:50%;background:rgba(0,0,0,.65);color:#fff;font-size:20px}}
.v-meta{{font-size:12px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.v-search-row{{gap:10px}}
.v-search-row .v-input{{flex:1;min-width:220px}}
.srcopt{{display:inline-flex;align-items:center;gap:5px;font-size:12px;padding:5px 9px;border:1px solid var(--border);border-radius:999px;background:var(--surface2);cursor:pointer;user-select:none}}
.srcopt input{{margin:0}}
.v-select{{max-width:140px}}
.sub-pills{{display:flex;flex-wrap:wrap;gap:6px;margin:10px 0}}
.sub-pill{{display:inline-flex;align-items:center;gap:6px;max-width:100%;padding:5px 10px;border-radius:999px;border:1px solid var(--border);background:var(--surface2);font-size:12px}}
.sub-pill a{{color:inherit;text-decoration:none;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:220px}}
.sub-plat{{font-size:10px;letter-spacing:.04em;text-transform:uppercase;color:var(--muted);flex:0 0 auto}}
.sub-x{{margin-left:2px;color:var(--muted);text-decoration:none;font-weight:700;line-height:1}}
.sub-x:hover{{color:#b42318;text-decoration:none}}
.sub-form{{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:8px}}
.sub-form .v-input{{flex:1;min-width:240px}}
.v-player-wrap{{display:none;margin-bottom:16px}}
.v-player-wrap.active{{display:block}}
.v-player{{position:relative}}
.v-fs-close{{position:absolute;top:10px;right:10px;z-index:99999;display:none;align-items:center;justify-content:center;width:42px;height:42px;border-radius:999px;border:1px solid rgba(255,255,255,.35);background:rgba(0,0,0,.7);color:#fff;font-size:20px;line-height:1;cursor:pointer}}
.v-player:fullscreen .v-fs-close,.v-player:-webkit-full-screen .v-fs-close{{display:flex}}
#embed-wrap{{position:relative;width:100%;aspect-ratio:16/9;background:#000;display:none}}
#embed-frame{{position:absolute;inset:0;width:100%;height:100%;border:0}}
.v-player video{{width:100%;max-height:56vh;background:#000;border-radius:12px}}
.v-player:fullscreen,.v-player:-webkit-full-screen{{background:#000;padding:0;border-radius:0}}
.v-player:fullscreen video,.v-player:-webkit-full-screen video{{max-height:100vh;height:100vh;width:100vw;border-radius:0}}
.v-notice{{padding:10px 12px;border-radius:10px;margin:10px 0;border:1px solid var(--border);background:var(--surface2)}}
.v-notice.ok{{background:#ecfdf5;border-color:#a7f3d0;color:#065f46}}
.v-notice.err{{background:#fef2f2;border-color:#fecaca;color:#991b1b}}
.v-debug summary{{cursor:pointer;font-weight:700}}
.v-fold summary{{cursor:pointer}}.v-fold summary h2{{display:inline}}
pre.v-log{{white-space:pre-wrap;word-break:break-word;font-size:12px;background:var(--surface2);border:1px solid var(--border);padding:10px;border-radius:10px;max-height:220px;overflow:auto}}
@media (max-width:700px){{.v-results{{grid-template-columns:repeat(auto-fill,minmax(160px,1fr))}}}}
</style></head><body><div class='wrap'>
{self._local_nav(lang, 'videos')}
{self.video_tabs(lang, False)}
<h1>{html.escape(title)}</h1>
<p class='v-muted' style='margin-top:-4px'>{html.escape(intro)}</p>
{sub_notice}

<details class='v-box v-fold' id='subs-fold'>
  <summary><h2>{html.escape(subs_title)} ({len(subs)})</h2></summary>
  <p class='v-muted' style='margin:8px 0 0 0'>{html.escape(subs_help)}</p>
  <div class='sub-pills'>{subs_list_html}</div>
  <form method='GET' action='pb://action/videos-subscribe' class='sub-form'>
    <input id='suburl' class='v-input' type='text' name='channel_url' placeholder='{html.escape(add_ph, quote=True)}' spellcheck='false'>
    <select id='platform' class='v-input v-select' name='platform'>
      <option value=''>Auto</option>
      <option value='youtube'>YouTube</option>
      <option value='peertube'>PeerTube</option>
      <option value='odysee'>Odysee</option>
      <option value='crowdbunker'>CrowdBunker</option>
    </select>
    <button class='v-btn primary' type='submit'>{html.escape(add_btn)}</button>
  </form>
</details>

<div class='v-box'>
  <div class='v-row' style='justify-content:space-between'>
    <h2>{html.escape(latest_title)}</h2>
    <span class='v-row'><span class='v-muted'>{fetched_at}</span><a class='v-btn small' href='pb://action/videos-refresh-subs'>↻ {html.escape(refresh_lbl)}</a></span>
  </div>
  <div class='v-results' style='margin-top:12px'>{latest_html}</div>
</div>

<div class='v-box'>
  <div class='v-row v-search-row'>
    <input id='q' class='v-input' value='{initial_q}' placeholder='{html.escape(lbl_search, quote=True)}'>
    <button class='v-btn primary' id='btn-search'>{html.escape(lbl_search_btn)}</button>
  </div>
  <div class='v-row' id='src-box' style='margin-top:10px'>
    <span class='v-muted'>{html.escape('Sources :' if lang!='en' else 'Sources:')}</span>
    <label class='srcopt'><input type='checkbox' class='src' value='youtube'{_chk('youtube')}> YouTube</label>
    <label class='srcopt'><input type='checkbox' class='src' value='crowdbunker'{_chk('crowdbunker')}> CrowdBunker</label>
    <label class='srcopt'><input type='checkbox' class='src' value='odysee'{_chk('odysee')}> Odysee</label>
    <label class='srcopt'><input type='checkbox' class='src' value='peertube'{_chk('peertube')}> PeerTube</label>
    <button class='v-btn small' id='btn-src-all' type='button'>{html.escape('Tout' if lang!='en' else 'All')}</button>
  </div>
  <p class='v-muted' id='status' style='margin:10px 0 0 0'>{html.escape(lbl_ready)}</p>
</div>

<div class='v-box'>
  <div id='player-wrap' class='v-player-wrap'>
    <div class='v-row' style='justify-content:space-between;margin-bottom:8px'>
      <h2 style='margin:0' id='player-title-wrap'><span id='player-title'>{html.escape(lbl_player)}</span></h2>
      <div class='v-row'>
        <a class='v-btn small' id='btn-open-site' target='_blank' rel='noopener noreferrer' hidden></a>
        <button class='v-btn small' id='btn-fullscreen' type='button'>{html.escape(lbl_fullscreen)}</button>
        <button class='v-btn small' type='button' onclick="pbDownload('mp4')">⬇ MP4</button>
        <button class='v-btn small' type='button' onclick="pbDownload('mp3')">🎵 MP3</button>
        <button class='v-btn small' id='btn-close-player' type='button'>✕ {html.escape(lbl_close)}</button>
      </div>
    </div>
    <div class='v-player' id='player-box'>
      <video id='player' controls playsinline></video>
      <div id='embed-wrap'><iframe id='embed-frame' allow='autoplay; fullscreen; encrypted-media; picture-in-picture' allowfullscreen></iframe></div>
      <button id='btn-exit-fs' class='v-fs-close' type='button' title='{html.escape('Fermer le plein écran' if lang!='en' else 'Close fullscreen', quote=True)}' aria-label='{html.escape('Fermer le plein écran' if lang!='en' else 'Close fullscreen', quote=True)}'>✕</button>
    </div>
    <p class='v-muted' id='player-meta'></p>
  </div>
  <h2 id='results-title'>{html.escape(lbl_results)}</h2>
  <p class='v-muted'>{html.escape(lbl_how)}</p>
  <div id='results' class='v-results'></div>
</div>

<details class='v-box v-debug'>
  <summary>{html.escape('Debug / Avancé' if lang!='en' else 'Debug / Advanced')}</summary>
  <p class='v-muted'>{html.escape(lbl_sources)}</p>
  <p class='v-muted'{' hidden' if sys.platform == 'darwin' else ''}>{html.escape('Le MP3 et la fusion MP4 nécessitent ffmpeg (sudo apt install ffmpeg).' if lang!='en' else 'MP3 and MP4 merging require ffmpeg (sudo apt install ffmpeg).')}</p>
  <div class='v-row' style='margin:8px 0'>
    <button class='v-btn small' id='btn-test'>{html.escape(lbl_test)}</button>
  </div>
  <pre class='v-log' id='log'></pre>
</details>
</div>
{hls_js}
<script>
const PBV = (() => {{
  const pending = new Map();
  let seq = 0;
  function log(msg) {{
    const el = document.getElementById('log');
    const line = '[' + new Date().toLocaleTimeString() + '] ' + msg;
    el.textContent = (el.textContent ? el.textContent + '\\n' : '') + line;
    el.scrollTop = el.scrollHeight;
  }}
  function onResponse(payload) {{
    log('<= ' + JSON.stringify(payload).slice(0, 500));
    const id = payload && payload.id;
    if (id && pending.has(id)) {{
      const p = pending.get(id);
      pending.delete(id);
      if (payload.ok) p.resolve(payload); else p.reject(payload.error || {{message:'Unknown error'}});
    }}
  }}
  function send(cmd, params) {{
    const id = 'v' + (++seq) + '-' + Date.now();
    const payload = {{id, cmd, params: params || {{}}}};
    log('=> ' + JSON.stringify(payload));
    return new Promise((resolve, reject) => {{
      pending.set(id, {{resolve, reject}});
      try {{
        const msg = JSON.stringify(payload);
        if (window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.pbVideos) {{
          window.webkit.messageHandlers.pbVideos.postMessage(msg);
        }} else {{
          console.debug('__pbVideos:' + msg);   // version Qt WebEngine
        }}
      }} catch (e) {{
        pending.delete(id);
        reject({{message:String(e)}});
      }}
    }});
  }}
  window.__pb_videos_response = onResponse;
  window.__pb_videos_reject = (id, message) => onResponse({{id, ok:false, error:{{message}}}});
  return {{send, log}};
}})();

const statusEl = document.getElementById('status');
const resultsEl = document.getElementById('results');
const qEl = document.getElementById('q');
const playerWrap = document.getElementById('player-wrap');
const player = document.getElementById('player');
const playerTitle = document.getElementById('player-title');
const playerBox = document.getElementById('player-box');
const siteLink = document.getElementById('btn-open-site');
function siteName(url, provider) {{
  const known = {{youtube:'YouTube', crowdbunker:'CrowdBunker', odysee:'Odysee', peertube:'PeerTube'}}[String(provider||'').toLowerCase()];
  if (known) return known;
  try {{ return new URL(url).hostname.replace(/^www[.]/, ''); }} catch (e) {{ return ''; }}
}}
function showSite(url, provider) {{
  siteLink.hidden = !/^https?:/i.test(url || '');
  if (siteLink.hidden) {{ siteLink.removeAttribute('href'); return; }}
  siteLink.href = url;
  siteLink.textContent = '↗ ' + {json.dumps(lbl_open_on)} + siteName(url, provider);
}}
const playerMeta = document.getElementById('player-meta');
let currentSourceUrl = '';
function pbDownload(fmt) {{
  if (!currentSourceUrl) return;
  location.href = 'pb://action/videos-download?fmt=' + encodeURIComponent(fmt) + '&url=' + encodeURIComponent(currentSourceUrl);
}}
const fullscreenBtn = document.getElementById('btn-fullscreen');
const closePlayerBtn = document.getElementById('btn-close-player');
const LBL_FULLSCREEN = {json.dumps(lbl_fullscreen)};
const LBL_EXIT_FULLSCREEN = {json.dumps(lbl_exit_fullscreen)};

function setStatus(msg) {{ statusEl.textContent = msg; }}
function esc(s) {{ return String(s ?? '').replace(/[&<>"']/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c])); }}
function fmtDur(sec) {{
  sec = Number(sec||0); if (!sec) return '';
  const h = Math.floor(sec/3600), m = Math.floor((sec%3600)/60), s = Math.floor(sec%60);
  return h ? (h+':'+String(m).padStart(2,'0')+':'+String(s).padStart(2,'0')) : (m+':'+String(s).padStart(2,'0'));
}}
function fmtDate(v) {{
  if (!v) return '';
  try {{
    const d = new Date(v);
    if (!isNaN(d.getTime())) return d.toLocaleDateString('fr-FR', {{day:'2-digit', month:'2-digit', year:'numeric'}});
  }} catch(e) {{}}
  return String(v).slice(0,10);
}}
function cleanName(v) {{
  return String(v||'').replace(/^[=\\s-]+|[=\\s-]+$/g, '');
}}

let hlsPlayer = null;
function dropHls() {{ if (hlsPlayer) {{ hlsPlayer.destroy(); hlsPlayer = null; }} }}
function hideEmbed() {{
  const w = document.getElementById('embed-wrap');
  const f = document.getElementById('embed-frame');
  if (f) f.src = 'about:blank';
  if (w) w.style.display = 'none';
  player.style.display = '';
}}
function showEmbed(url) {{
  const w = document.getElementById('embed-wrap');
  const f = document.getElementById('embed-frame');
  dropHls();
  try {{ player.pause(); }} catch (e) {{}}
  player.removeAttribute('src');
  player.load();
  player.style.display = 'none';
  if (f) f.src = url;
  if (w) w.style.display = 'block';
}}
async function exitFullscreenIfAny() {{
  try {{
    if (document.fullscreenElement) {{ await document.exitFullscreen(); return; }}
    if (document.webkitFullscreenElement) {{ await document.webkitExitFullscreen(); return; }}
    if (player && player.webkitExitFullscreen) {{ player.webkitExitFullscreen(); return; }}
  }} catch (e) {{}}
}}
function closePlayer() {{
  dropHls();
  try {{ player.pause(); }} catch (e) {{}}
  player.removeAttribute('src');
  player.load();
  hideEmbed();
  playerWrap.classList.remove('active');
  playerTitle.textContent = {json.dumps(lbl_player)};
  showSite('');
  playerMeta.textContent = '';
}}
function syncFullscreenUi() {{
  const box = document.getElementById('player-box');
  const active = !!(document.fullscreenElement || document.webkitFullscreenElement);
  fullscreenBtn.textContent = active ? LBL_EXIT_FULLSCREEN : LBL_FULLSCREEN;
  fullscreenBtn.onclick = async () => {{
    try {{
      if (document.fullscreenElement) {{ await document.exitFullscreen(); return; }}
      if (document.webkitFullscreenElement) {{ await document.webkitExitFullscreen(); return; }}
      if (box.requestFullscreen) await box.requestFullscreen();
      else if (box.webkitRequestFullscreen) box.webkitRequestFullscreen();
      else if (player.webkitEnterFullscreen) player.webkitEnterFullscreen();
    }} catch (e) {{ PBV.log('fullscreen error: ' + e); }}
  }};
}}
document.addEventListener('fullscreenchange', syncFullscreenUi);
document.addEventListener('webkitfullscreenchange', syncFullscreenUi);
closePlayerBtn.addEventListener('click', async () => {{ await exitFullscreenIfAny(); closePlayer(); }});
const exitFsBtn = document.getElementById('btn-exit-fs');
if (exitFsBtn) exitFsBtn.addEventListener('click', async () => {{ await exitFullscreenIfAny(); closePlayer(); }});
document.addEventListener('keydown', (e) => {{
  if (e.key === 'Escape' && playerWrap.classList.contains('active')) {{
    // Some WebKit builds do not exit fullscreen on Escape; force close.
    if (document.fullscreenElement || document.webkitFullscreenElement) exitFullscreenIfAny();
    else closePlayer();
  }}
}});
syncFullscreenUi();

function subscribeUrlForItem(it) {{
  const p = String(it.provider || '');
  if (p === 'peertube') {{
    const ref = it.ref || {{}};
    const instance = ref.instance || '';
    // prefer video channel name from url; fallback to account
    let vchan = '';
    try {{
      const u = new URL(it.url || '');
      const parts = (u.pathname || '').split('/');
      const idx = parts.indexOf('video-channels');
      if (idx >= 0 && parts[idx+1]) vchan = parts[idx+1];
    }} catch(e) {{}}
    const params = new URLSearchParams();
    params.set('platform','peertube');
    if (instance) params.set('instance', instance);
    if (vchan) params.set('video_channel_name', vchan);
    else if (ref.accountName) params.set('account_name', ref.accountName);
    if (it.channel) params.set('name', it.channel);
    if (it.url) params.set('channel_url', it.url);
    return 'pb://action/videos-subscribe?' + params.toString();
  }}
  // YouTube/Odysee not returned by current PeerTube search, but keep generic
  if (it.channel_url) {{
    const params = new URLSearchParams();
    params.set('channel_url', it.channel_url);
    if (p) params.set('platform', p);
    if (it.channel) params.set('name', it.channel);
    return 'pb://action/videos-subscribe?' + params.toString();
  }}
  return '';
}}

function renderResults(items) {{
  resultsEl.innerHTML = '';
  if (!items || !items.length) {{
    resultsEl.innerHTML = '<p class="v-muted">' + {json.dumps(lbl_no_results)} + '</p>';
    return;
  }}
  for (const it of items) {{
    const card = document.createElement('div');
    card.className = 'v-card';
    const meta = [cleanName(it.channel), fmtDur(it.durationSec), it.publishedAt ? fmtDate(it.publishedAt) : ''].filter(Boolean).join(' · ');
    const refJson = esc(JSON.stringify(it.ref || {{}}));
    const subUrl = subscribeUrlForItem(it);
    const subBtn = subUrl ? `<a class="v-btn small" href="${{esc(subUrl)}}">{'S’abonner' if lang!='en' else 'Subscribe'}</a>` : '';
    const play = `data-play-ref="${{refJson}}" data-title="${{esc(it.title||'')}}" data-source-url="${{esc(it.url||'')}}"`;
    const sourceLink = it.url ? `<a class="v-btn small" href="${{esc(it.url)}}" target="_blank" rel="noopener noreferrer">↗ {html.escape(lbl_open_on)}${{esc(siteName(it.url, it.provider))}}</a>` : '';
    const dlLinks = it.url ? `<a class="v-btn small" href="pb://action/videos-download?fmt=mp4&url=${{encodeURIComponent(it.url)}}">⬇ MP4</a><a class="v-btn small" href="pb://action/videos-download?fmt=mp3&url=${{encodeURIComponent(it.url)}}">🎵 MP3</a>` : '';
    card.innerHTML = `
      <button class="v-thumb-btn" type="button" ${{play}} tabindex="-1" aria-hidden="true">
        ${{it.thumbnail ? `<img class="v-thumb" src="${{esc(it.thumbnail)}}" loading="lazy" alt="">` : `<div class="v-thumb-placeholder">PeerTube</div>`}}
      </button>
      <div class="v-title"><button class="v-name" type="button" ${{play}} title="${{esc(it.title||'')}}"><span>${{esc(it.title||'(sans titre)')}}</span></button></div>
      <div class="v-meta">${{esc(meta)}}</div>
      <div class="v-row v-main"><button class="v-btn small primary" type="button" ${{play}} aria-label="{html.escape(lbl_play_here)} : ${{esc(it.title||'')}}">▶ {html.escape(lbl_play_here)}</button>${{sourceLink}}</div>
      <div class="v-row" style="margin-top:6px">${{subBtn}}${{dlLinks}}</div>
    `;
    for (const playBtn of card.querySelectorAll('[data-play-ref]')) {{
      playBtn.addEventListener('click', async () => {{
        const ref = JSON.parse(playBtn.getAttribute('data-play-ref') || '{{}}');
        await playRef(ref, playBtn.getAttribute('data-title') || '', playBtn.getAttribute('data-source-url') || '');
      }});
    }}
    resultsEl.appendChild(card);
  }}
}}

function noDecoder(src) {{
  const why = {json.dumps(lbl_no_decoder)};
  playerMeta.innerHTML = esc(why) + (src ? ' <a href="' + esc(src) + '" target="_blank" rel="noopener noreferrer">' + {json.dumps(lbl_open_site)} + '</a>' : '');
  setStatus(why);
  playerWrap.scrollIntoView({{behavior:'smooth', block:'start'}});
}}

function offerUpdate(ref, title, sourceUrl) {{
  hideEmbed(); dropHls();
  player.removeAttribute('src'); player.load();
  playerBox.hidden = true;
  setStatus({json.dumps(lbl_yt_old)});
  playerMeta.textContent = {json.dumps(lbl_yt_old)} + ' ';
  const b = document.createElement('button');
  b.type = 'button'; b.className = 'v-btn small primary'; b.id = 'btn-ytdlp';
  b.textContent = {json.dumps(lbl_yt_update)};
  b.addEventListener('click', async () => {{
    b.disabled = true; setStatus({json.dumps(lbl_yt_busy)}); b.textContent = {json.dumps(lbl_yt_busy)};
    try {{ await PBV.send('update_ytdlp', {{}}); await playRef(ref, title, sourceUrl); }}
    catch (e) {{ b.disabled = false; b.textContent = {json.dumps(lbl_yt_update)}; setStatus((e && e.message) || String(e)); playerMeta.firstChild.textContent = ((e && e.message) || String(e)) + ' '; }}
  }});
  playerMeta.appendChild(b);
  playerWrap.scrollIntoView({{behavior:'smooth', block:'start'}});
}}

async function playRef(ref, title, sourceUrl) {{
  try {{
    setStatus({json.dumps(lbl_resolving)});
    playerWrap.classList.add('active');
    playerTitle.textContent = title || {json.dumps(lbl_player)};
    currentSourceUrl = sourceUrl || '';
    playerMeta.textContent = '';
    hideEmbed();
    dropHls();
    player.removeAttribute('src');
    player.load();
    showSite(sourceUrl, ref && ref.provider);
    playerBox.hidden = false;
    const res = await PBV.send('resolve_stream', {{ ref, quality: 'best' }});
    if (res && res.sourceUrl) {{ currentSourceUrl = res.sourceUrl; showSite(res.sourceUrl, ref && ref.provider); }}
    const variants = (res.variants || []).filter(v => v && v.url);
    const relay = {json.dumps(relay)};
    const hls = !!(relay && ref && (ref.provider === 'youtube' || ref.provider === 'crowdbunker') && window.Hls && Hls.isSupported());
    // Sous Linux, le lecteur /embed de CrowdBunker arrête la page (WebKitGTK) : lecture par le relais, sinon un message.
    if (relay && ref && ref.provider === 'crowdbunker') res.embedUrl = '';
    const playable = variants.filter(v => /mp4|webm|ogg/i.test(String(v.mime||'')) || (hls && /mpegurl/i.test(String(v.mime||''))));
    if (hls) playable.sort((a, b) => /mpegurl/i.test(b.mime) - /mpegurl/i.test(a.mime));
    if ({json.dumps(type(self)._ui_tv_play is not TvMixin._ui_tv_play)} && ref && ref.provider === 'crowdbunker' && !player.canPlayType('video/mp4; codecs="avc1.640015"')) {{
      playerMeta.textContent = {json.dumps(lbl_save_first)};
      setStatus({json.dumps(lbl_save_first)});
      playerBox.hidden = true;
      playerWrap.scrollIntoView({{behavior:'smooth', block:'start'}});
      return;
    }}
    if (!playable.length) {{
      if (res.ytdlpOld) {{ offerUpdate(ref, title, sourceUrl); return; }}
      // Prefer an embedded player (YouTube, Odysee, CrowdBunker) over a failed HLS attempt.
      if (res.embedUrl) {{
        showEmbed(res.embedUrl);
        playerMeta.textContent = {json.dumps('Lecture via le lecteur intégré.' if lang!='en' else 'Playing via the embedded player.')};
        setStatus({json.dumps('Lecture via le lecteur intégré.' if lang!='en' else 'Playing via the embedded player.')});
        playerWrap.scrollIntoView({{behavior:'smooth', block:'start'}});
        return;
      }}
      const src = res.sourceUrl || sourceUrl || '';
      if (relay && ref && ref.provider === 'crowdbunker' && variants.length) {{ noDecoder(src); return; }}
      playerMeta.innerHTML = {json.dumps(lbl_no_stream)}
        + (src ? ' <a href="' + esc(src) + '" target="_blank" rel="noopener noreferrer">' + {json.dumps(lbl_open_site)} + '</a>' : '');
      setStatus({json.dumps(lbl_no_stream)});
      return;
    }}
    hideEmbed();
    const chosen = hls ? playable[0] : playable.find(v => /mp4/i.test(String(v.mime||''))) || playable[0];
    player.onerror = () => {{
      if (!player.getAttribute('src')) return;
      if (res.ytdlpOld) {{ offerUpdate(ref, title, sourceUrl); return; }}
      if (res.embedUrl) {{ showEmbed(res.embedUrl); return; }}
      const src = res.sourceUrl || sourceUrl || '';
      playerMeta.innerHTML = {json.dumps('Lecture impossible dans l’aperçu.' if lang!='en' else 'Cannot play in the preview.')}
        + (src ? ' <a href="' + esc(src) + '" target="_blank" rel="noopener noreferrer">' + {json.dumps(lbl_open_site)} + '</a>' : '');
      setStatus({json.dumps('Lecture impossible dans l’aperçu.' if lang!='en' else 'Cannot play in the preview.')});
    }};
    if (hls && /mpegurl/i.test(chosen.mime)) {{
      const h = hlsPlayer = new Hls({{ xhrSetup: (x, u) => {{
        const at = relay + encodeURIComponent(u), set = x.setRequestHeader.bind(x);
        x.open('GET', at, true);
        x.setRequestHeader = (k, v) => k === 'Range' ? x.open('GET', at + '&r=' + encodeURIComponent(v), true) : set(k, v);
      }} }});
      let again = 1;
      h.on(Hls.Events.ERROR, (e, d) => {{
        if (h !== hlsPlayer || !d.fatal) return;
        if (d.type === Hls.ErrorTypes.MEDIA_ERROR && again--) h.recoverMediaError();
        else if (res.embedUrl) showEmbed(res.embedUrl);
        else {{ dropHls(); noDecoder(res.sourceUrl || sourceUrl || ''); }}
      }});
      h.loadSource(chosen.url);
      h.attachMedia(player);
    }} else player.src = chosen.url;
    player.play().catch(()=>{{}});
    const q = chosen.quality ? (' · ' + chosen.quality) : '';
    playerMeta.textContent = {json.dumps(lbl_playing)} + q;
    setStatus({json.dumps(lbl_playing)});
    playerWrap.scrollIntoView({{behavior:'smooth', block:'start'}});
  }} catch (e) {{
    const msg = (e && e.message) ? e.message : JSON.stringify(e);
    setStatus('Erreur: ' + msg);
    playerMeta.textContent = 'Erreur: ' + msg;
  }}
}}

document.getElementById('btn-test').addEventListener('click', async () => {{
  try {{
    setStatus('Test…');
    const res = await PBV.send('media_support', {{}});
    setStatus((res.support && res.support.summary) ? res.support.summary : 'OK');
  }} catch (e) {{
    setStatus('Erreur: ' + ((e && e.message) || JSON.stringify(e)));
  }}
}});

function refForSubscription(url, platform) {{
  try {{
    const u = new URL(url);
    if (platform === 'crowdbunker') {{
      const parts = (u.pathname || '').split('/').filter(Boolean);
      const vid = (parts[0] === 'v' && parts[1]) ? parts[1] : '';
      return {{ provider: 'crowdbunker', id: vid, url }};
    }}
    if (platform === 'peertube') {{
      const parts = (u.pathname || '').split('/').filter(Boolean);
      return {{ provider: 'peertube', instance: u.hostname, id: parts[parts.length-1] || '', url }};
    }}
    if (platform === 'odysee') {{
      const segs = (u.pathname || '').split('/').filter(Boolean);
      const seg = decodeURIComponent(segs[segs.length-1] || '');
      const i = seg.indexOf(':');
      return {{ provider: 'odysee', name: i >= 0 ? seg.slice(0, i) : seg, id: i >= 0 ? seg.slice(i+1) : '', url }};
    }}
    if (platform === 'youtube') {{
      const parts = (u.pathname || '').split('/').filter(Boolean);
      const id = u.searchParams.get('v') || (u.hostname === 'youtu.be' ? parts[0] : /^(shorts|live|embed)$/.test(parts[0] || '') ? parts[1] : '') || '';
      return {{ provider: 'youtube', id, url }};
    }}
    return {{ provider: platform, url }};
  }} catch (e) {{
    return {{ provider: platform, url }};
  }}
}}
document.querySelectorAll('[data-sub-url]').forEach(btn => {{
  btn.addEventListener('click', () => {{
    const url = btn.getAttribute('data-sub-url') || '';
    const plat = (btn.getAttribute('data-sub-platform') || '').toLowerCase();
    const title = btn.getAttribute('data-sub-title') || '';
    if (!url) return;
    playRef(refForSubscription(url, plat), title, url);
  }});
}});

function selectedSources() {{
  return Array.from(document.querySelectorAll('input.src:checked')).map(x => x.value);
}}
function saveSources() {{
  const sources = selectedSources();
  PBV.send('save_sources', {{ sources }}).catch(() => {{}});
}}
document.querySelectorAll('input.src').forEach(cb => cb.addEventListener('change', saveSources));
const allSrcBtn = document.getElementById('btn-src-all');
if (allSrcBtn) allSrcBtn.addEventListener('click', () => {{
  document.querySelectorAll('input.src').forEach(cb => {{ cb.checked = true; }});
  saveSources();
}});

async function doSearch() {{
  const q = qEl.value.trim();
  if (!q) return;
  const sel = selectedSources();
  if (!sel.length) {{
    setStatus({json.dumps('Sélectionnez au moins une source.' if lang!='en' else 'Select at least one source.')});
    return;
  }}
  const provider = sel.join(',');
  try {{
    setStatus('Recherche…');
    resultsEl.innerHTML = '';
    let res = await PBV.send('search_videos', {{ query: q, q, limit: 12, page: 0, provider }});
    let usedProvider = provider;
    if (((res.items || []).length === 0) && provider !== 'all') {{
      setStatus({json.dumps('Aucun résultat avec les sources choisies — recherche élargie…' if lang!='en' else 'No result with the selected sources — searching all sources…')});
      res = await PBV.send('search_videos', {{ query: q, q, limit: 12, page: 0, provider: 'all' }});
      usedProvider = 'all';
    }}
    renderResults(res.items || []);
    const n = (res.items || []).length;
    const note = res.note ? (' — ' + res.note) : '';
    setStatus(n + ' résultat(s)' + note + (usedProvider === 'all' && provider !== 'all' ? ' (toutes sources)' : ''));
  }} catch (e) {{
    setStatus('Erreur: ' + ((e && e.message) || JSON.stringify(e)));
  }}
}}
document.getElementById('btn-search').addEventListener('click', doSearch);
qEl.addEventListener('keydown', (e) => {{ if (e.key === 'Enter') {{ e.preventDefault(); doSearch(); }} }});
if (qEl.value.trim()) {{ doSearch(); }}
</script>
{self._local_footer(lang)}
</body></html>"""
    def render_forums_page(self, lang: str = "fr", query=None, loading=False) -> str:

        lang = "en" if (lang or self._effective_lang()) == "en" else "fr"
        q = dict(query or {})
        from core import nostr_client as nc
        ident = self._active_identity()
        keys = {"npub":"", "pubhex":""}
        try:
            _nc, _ident, k = self._nostr_ctx()
            keys = k or keys
        except Exception:
            pass
        npub = html.escape((getattr(ident, "npub", "") or keys.get("npub") or "—"))
        name = html.escape((getattr(ident, "label", "") or "—"))
        channel = (q.get('channel') or 'nostrfr').strip().lstrip('#').lower() or 'nostrfr'
        attach_url = str(q.get('attach_url') or '').strip()
        attach_value = html.escape(attach_url, quote=False)
        attach_html = ''
        if attach_url:
            attach_html = (
                "<div class='note' style='margin-top:6px'>Lien Blossom (public) : <a href='" + html.escape(attach_url, quote=True) +
                "' target='_blank' rel='noopener noreferrer'>" + html.escape(attach_url) + "</a></div>"
                "<div style='margin-top:6px'><img src='" + html.escape(attach_url, quote=True) +
                "' style='max-width:300px;max-height:300px;border-radius:10px;border:1px solid var(--border);background:#fff' alt=''></div>"
            )
        attach_wait_html = ''
        if str(q.get('attach_wait') or '') in ('1', 'true', 'yes'):
            attach_wait_html = "<div class='notice'>⏳ " + html.escape(
                i18n_pick(lang, 'Envoi de l’image en cours… (quelques secondes)', 'Uploading the image… (a few seconds)')
            ) + "</div>"
        reply_to = str(q.get('reply_to') or '').strip()
        reply_pubkey = str(q.get('reply_pubkey') or '').strip().lower()
        root_id = str(q.get('root_id') or reply_to).strip()
        status = (getattr(self, 'nostr_status', {}) or {}).get('forums') or {}
        prefs = self._load_forum_prefs()
        saved_channels = prefs.get('channels') or ['nostrfr']
        follows = prefs.get('follows') or []
        posts = []
        profiles = {}
        contacts = {}
        reactions = {}
        try:
            posts = nc.list_forum_posts(self.base_dir, channel=channel, limit=200)
        except Exception:
            posts = []
        try:
            pubkeys = [str(m.get('pubkey') or '') for m in posts]
            pubkeys += [str(f.get('pubkey') or '') for f in follows]
            if reply_pubkey:
                pubkeys.append(reply_pubkey)
            profiles = nc.get_profiles(self.base_dir, pubkeys)
        except Exception:
            profiles = {}
        try:
            from core.storage import get_contacts_by_pubkeys
            pubkeys = [str(m.get('pubkey') or '') for m in posts]
            pubkeys += [str(f.get('pubkey') or '') for f in follows]
            if reply_pubkey:
                pubkeys.append(reply_pubkey)
            contacts = get_contacts_by_pubkeys(self.base_dir, pubkeys)
        except Exception:
            contacts = {}
        try:
            reactions = nc.list_reactions_for_posts(self.base_dir, [str(m.get('id') or '') for m in posts])
        except Exception:
            reactions = {}
        forum_lud16 = {}
        try:
            _fpks = list({str(m.get('pubkey') or '').strip().lower() for m in posts if str(m.get('pubkey') or '').strip()})
            forum_lud16 = {k: nc.get_profile_lud16(self.base_dir, k) for k in _fpks}
        except Exception:
            forum_lud16 = {}
        my_pubhex = str(keys.get('pubhex') or '').strip().lower()

        def fmt_ts(ts):
            try:
                return time.strftime('%d/%m %H:%M', time.localtime(int(ts))) if ts else ''
            except Exception:
                return ''
        def short(v, n=18):
            v = str(v or '')
            return v if len(v) <= n else v[:n] + '…'
        def profile_name(pk):
            pk = str(pk or '').strip().lower()
            c = contacts.get(pk) or {}
            nm = str(c.get('nickname') or c.get('display_name') or '').strip()
            if nm:
                return nm
            p = profiles.get(pk) or {}
            nm = str(p.get('display_name') or p.get('name') or '').strip()
            if nm:
                return nm
            try:
                from core.nostr_nip import nip19_encode
                np = nip19_encode('npub', bytes.fromhex(pk))
                return short(np, 18)
            except Exception:
                return short(pk, 18)

        if lang == "en":
            title = "Forums"
            intro = "Public Nostr posts (kind 1) via relays. Local cache only."
            id_title = "Active Nostr identity"
            channels_title = "Channels / keywords"
            compose_title = "Publish a public message"
            chan_label = "Channel / topic (tag t), without #. Use 'public' for global feed."
            msg_label = "Message"
            btn = "Publish"
            refresh = "Refresh"
            loading_txt = "Syncing / publishing..."
            empty = "No posts loaded yet. Click Refresh."
            add_label = "Add"
            remove_label = "Remove"
            follow_title = "Followed accounts"
            follow_label = "Account (npub, nprofile or hex)"
            follow_btn = "Follow"
            reply_label = "Reply"
            repost_label = "Repost"
            like_label = "Like"
            replying_to = "Replying to"
            cancel_reply = "Cancel reply"
            followed_empty = "No followed accounts yet."
            channels_empty = "No saved channels yet."
            publish_ok = "Publish"
        else:
            title = "Forums"
            intro = "Messages publics Nostr (kind 1) via relais. Cache local uniquement."
            id_title = "Identité Nostr active"
            channels_title = "Canaux / mots-clés"
            compose_title = "Publier un message public"
            chan_label = "Canal / sujet (tag t), sans #. 'public' = flux global."
            msg_label = "Message"
            btn = "Publier"
            refresh = "Rafraîchir"
            loading_txt = "Synchronisation / publication..."
            empty = "Aucun message chargé. Cliquez sur Rafraîchir."
            add_label = "Ajouter"
            remove_label = "Supprimer"
            follow_title = "Comptes suivis"
            follow_label = "Compte (npub, nprofile ou hex)"
            follow_btn = "Suivre"
            reply_label = "Répondre"
            repost_label = "Republier"
            like_label = "J'aime"
            replying_to = "Réponse à"
            cancel_reply = "Annuler la réponse"
            followed_empty = "Aucun compte suivi pour l’instant."
            channels_empty = "Aucun canal enregistré."
            publish_ok = "Publier"

        status_html = ''
        if loading:
            status_html = f"<div class='mail-status'>⏳ <strong>{html.escape(loading_txt)}</strong></div>"
        elif status.get('message'):
            cls = 'ok' if status.get('ok') else 'err'
            status_html = f"<div class='mail-status {cls}'>{html.escape(str(status.get('message')))}</div>"

        # Saved channels list
        chan_items = []
        for c in saved_channels:
            cesc = html.escape(c)
            active = " style='font-weight:700'" if c == channel else ""
            chan_items.append(
                f"<div class='list-row'>"
                f"<a href='pb://forums?channel={quote(c, safe='')}'{active}>#{cesc}</a>"
                f"<a class='mini-btn danger' href='pb://action/forum-channel-remove?channel={quote(c, safe='')}&current={quote(channel, safe='')}' title='{html.escape(remove_label)}'>✕</a>"
                f"</div>"
            )
        channels_html = "".join(chan_items) if chan_items else f"<div class='note'>{html.escape(channels_empty)}</div>"

        # Followed accounts list
        follow_items = []
        for f in follows:
            pk = str(f.get('pubkey') or '').strip().lower()
            if not pk:
                continue
            label = str(f.get('label') or '').strip() or profile_name(pk)
            follow_items.append(
                f"<div class='list-row'>"
                f"<span style='min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap'>👤 {html.escape(label)}</span>"
                f"<span style='display:flex;gap:6px;flex:0 0 auto'>"
                f"<a class='mini-btn' href='pb://forums?author={quote(pk, safe='')}&channel={quote(channel, safe='')}' title='Voir'>↗</a>"
                f"<a class='mini-btn danger' href='pb://action/forum-follow-remove?pubkey={quote(pk, safe='')}&channel={quote(channel, safe='')}' title='{html.escape(remove_label)}'>✕</a>"
                f"</span></div>"
            )
        follows_html = "".join(follow_items) if follow_items else f"<div class='note'>{html.escape(followed_empty)}</div>"

        # Posts
        post_html = []
        for m in posts[-200:]:
            pk = str(m.get('pubkey') or '').strip().lower()
            who = profile_name(pk) if pk else short(m.get('pubkey') or '', 20)
            eid = str(m.get('id') or '')
            kind = int(m.get('kind') or 1)
            is_reply = bool(str(m.get('reply_to') or '').strip())
            reply_meta = ''
            if is_reply:
                reply_meta = f"<span class='note'> · {html.escape(reply_label.lower())}</span>"
            kind_label = ''
            content_text = str(m.get('content') or '')
            if kind == 6:
                kind_label = f"<span class='note'> · {html.escape('repost' if lang=='en' else 'republication')}</span>"
                # try to show reposted content if JSON
                try:
                    inner = json.loads(content_text) if content_text.strip().startswith('{') else None
                    if isinstance(inner, dict):
                        inner_pk = str(inner.get('pubkey') or '').strip().lower()
                        inner_who = profile_name(inner_pk) if inner_pk else short(inner_pk, 18)
                        inner_txt = str(inner.get('content') or '')
                        content_text = f"↻ {inner_who}: {inner_txt}" if inner_txt else f"↻ {inner_who}"
                except Exception:
                    pass
            body = self._linkify_text(content_text)
            import re as _re
            _ext_links = [u for u in _re.findall(r'https?://[^\s<>"\']+', content_text) if u]
            _img_urls = _re.findall(r'https?://[^\s<>"\']+\.(?:png|jpe?g|gif|webp)(?:\?[^\s<>"\']*)?', content_text, _re.I)
            _img_html = "".join(
                f"<div style='margin-top:8px'><img src='{html.escape(u, quote=True)}' style='max-width:300px;max-height:300px;border-radius:10px;border:1px solid var(--border);background:#fff' loading='lazy' alt=''></div>"
                for u in _img_urls[:2]
            )
            _feed_btn = ""
            if _ext_links:
                _feed_btn = (
                    f"<a class='mini-btn' href='pb://action/subscribe-feed?url={quote(_ext_links[0], safe='')}"
                    f"&back=forums&channel={quote(channel, safe='')}' title='{html.escape('Chercher le flux RSS de ce lien' if lang!='en' else 'Find this link RSS feed', quote=True)}'>📡 RSS</a>"
                )
            react = reactions.get(eid) or {'counts': {}, 'total': 0, 'pubkeys': []}
            counts = react.get('counts') or {}
            react_summary = ' '.join(f"{html.escape(k)} {int(v)}" for k, v in list(counts.items())[:6])
            if react_summary:
                react_summary = f"<div class='forum-react-summary'>{react_summary}</div>"
            # action links
            react_emojis = ['❤️', '👍', '😂', '😮', '😢', '🔥']
            react_links = []
            for emo in react_emojis:
                react_links.append(
                    f"<a class='mini-btn' href='pb://action/forum-react?event_id={quote(eid, safe='')}&pubkey={quote(pk, safe='')}&content={quote(emo, safe='')}&channel={quote(channel, safe='')}' title='{html.escape(emo)}'>{html.escape(emo)}</a>"
                )
            _forum_zap = ""
            if pk and pk != my_pubhex and forum_lud16.get(pk):
                _forum_zap = f"<a class='mini-btn' href='pb://action/zap?peer={quote(pk, safe='')}' title='{html.escape(forum_lud16.get(pk) or '', quote=True)}'>⚡</a>"
            action_html = (
                f"<div class='forum-actions'>"
                f"<a class='mini-btn' href='pb://action/forum-react?event_id={quote(eid, safe='')}&pubkey={quote(pk, safe='')}&content={quote('+', safe='')}&channel={quote(channel, safe='')}'>{html.escape(like_label)}</a>"
                + "".join(react_links) +
                f"<a class='mini-btn' href='pb://forums?channel={quote(channel, safe='')}&reply_to={quote(eid, safe='')}&reply_pubkey={quote(pk, safe='')}&root_id={quote(str(m.get('root_id') or eid), safe='')}'>{html.escape(reply_label)}</a>"
                f"<a class='mini-btn' href='pb://action/forum-repost?event_id={quote(eid, safe='')}&channel={quote(channel, safe='')}'>{html.escape(repost_label)}</a>"
                f"<a class='mini-btn' href='pb://action/forum-follow-add?account={quote(pk, safe='')}&channel={quote(channel, safe='')}' title='{html.escape(follow_btn)}'>＋👤</a>"
                f"{_forum_zap}"
                f"{_feed_btn}"
                f"</div>"
            )
            post_html.append(
                f"<div class='forum-item'>"
                f"<div class='forum-meta'><strong>{html.escape(who)}</strong> · {html.escape(fmt_ts(m.get('created_at')))}{reply_meta}{kind_label}</div>"
                f"<div class='forum-text'>{body}</div>"
                f"{_img_html}"
                f"{react_summary}"
                f"{action_html}"
                f"</div>"
            )
        posts_html = "\n".join(post_html) if post_html else f"<div class='forum-item'><span class='note'>{html.escape(empty)}</span></div>"

        channel_val = html.escape(channel, quote=True)
        reply_banner = ''
        if reply_to:
            reply_who = profile_name(reply_pubkey) if reply_pubkey else short(reply_to, 18)
            reply_banner = (
                f"<div class='mail-status' style='margin-top:0'>↩ {html.escape(replying_to)} <strong>{html.escape(reply_who)}</strong> "
                f"<span class='note'>({html.escape(short(reply_to, 16))})</span> "
                f"<a class='mini-btn' href='pb://forums?channel={quote(channel, safe='')}'>{html.escape(cancel_reply)}</a></div>"
            )

        return f"""<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'>
<title>{html.escape(title)}</title>{self._page_style()}
<style>
.forum-grid{{display:grid;grid-template-columns:320px 1fr;gap:16px}}
.forum-thread{{min-height:220px;max-height:55vh;overflow:auto;padding:4px}}
.forum-item{{padding:10px 12px;border:1px solid var(--border);border-radius:10px;background:var(--surface2);margin:8px 0}}
.forum-meta{{font-size:11px;color:var(--muted);margin-bottom:4px;word-break:break-all}}
.forum-text{{white-space:pre-wrap;word-break:break-word}}
.forum-text a{{color:var(--accent)}}
.forum-actions{{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px;align-items:center}}
.forum-react-summary{{margin-top:6px;font-size:12px;color:var(--muted)}}
.forum-compose input,.forum-compose textarea,.forum-compose select{{width:100%;box-sizing:border-box;padding:10px 12px;border-radius:10px;border:1px solid var(--border);background:var(--bg);color:var(--text);margin-top:6px}}
.forum-compose textarea{{min-height:120px;resize:vertical}}
.btn{{display:inline-block;padding:10px 14px;border-radius:10px;border:1px solid var(--border);background:var(--surface2);color:var(--text);text-decoration:none;font-weight:700;cursor:pointer}}
.btn.primary{{background:var(--accent);color:#fff;border-color:var(--accent)}}
.mini-btn{{display:inline-block;padding:4px 8px;border-radius:8px;border:1px solid var(--border);background:var(--surface);color:var(--text);text-decoration:none;font-size:12px;line-height:1.4}}
.mini-btn:hover{{border-color:var(--accent);text-decoration:none}}
.mini-btn.danger{{color:#b44}}
.list-row{{display:flex;gap:8px;align-items:center;justify-content:space-between;padding:6px 0;border-bottom:1px solid var(--border)}}
.list-row:last-child{{border-bottom:none}}
.mail-status{{padding:10px 12px;border-radius:10px;margin:10px 0;background:var(--surface2);border:1px solid var(--border)}}
.mail-status.err{{border-color:#d66}}
.mail-status.ok{{border-color:#6a6}}
@media (max-width:900px){{.forum-grid{{grid-template-columns:1fr}}}}
</style></head><body><div class='wrap'>
{self._local_nav(lang, 'forums')}
<h1>{html.escape(title)}</h1>
<p class='note'>{html.escape(intro)}</p>
{status_html}
<div class='box'>
  <h2>{html.escape(id_title)}</h2>
  <p><strong>{name}</strong><br><code style='word-break:break-all'>{npub}</code></p>
  <p class='note'>Kind 1 public notes. Relais: {html.escape(', '.join(nc.DEFAULT_RELAYS[:2]))}…</p>
</div>
<div class='forum-grid'>
  <div class='box'>
    <h2>{html.escape(channels_title)}</h2>
    <form method='GET' action='pb://action/forum-channel-add' class='forum-compose' style='margin-bottom:10px'>
      <input type='hidden' name='current' value='{channel_val}'>
      <label>{html.escape(chan_label)}<input type='text' name='channel' value='{channel_val}' placeholder='nostrfr'></label>
      <div style='margin-top:10px;display:flex;gap:8px;flex-wrap:wrap'>
        <button class='btn' type='submit'>{html.escape(add_label)}</button>
        <a class='btn' href='pb://action/forum-sync?channel={quote(channel, safe="")}'>↻ {html.escape(refresh)}</a>
      </div>
    </form>
    <div style='margin:10px 0'>{channels_html}</div>
    <p class='note' style='margin-top:12px'>Exemples : <a href='pb://forums?channel=nostrfr'>#nostrfr</a>, <a href='pb://forums?channel=fr'>#fr</a>, <a href='pb://forums?channel=nostr'>#nostr</a>, <a href='pb://forums?channel=public'>public</a></p>

    <h2 style='margin-top:18px'>{html.escape(follow_title)}</h2>
    <form method='GET' action='pb://action/forum-follow-add' class='forum-compose' style='margin-bottom:10px'>
      <input type='hidden' name='channel' value='{channel_val}'>
      <label>{html.escape(follow_label)}<input type='text' name='account' placeholder='npub1... / nprofile1... / hex'></label>
      <div style='margin-top:10px'><button class='btn' type='submit'>{html.escape(follow_btn)}</button></div>
    </form>
    <div>{follows_html}</div>
    <p class='note' style='margin-top:12px'>{('Trouver des comptes francophones : ' if lang!='en' else 'Find French-speaking accounts: ')}<a href='https://nostrmap.fr/'>nostrmap.fr</a></p>
  </div>
  <div class='box' id='forum-compose'>
    <h2>{html.escape(compose_title)}</h2>
    {reply_banner}
    <div class='forum-thread'>{posts_html}</div>
    {attach_wait_html}
    <form method='GET' action='pb://action/forum-post' class='forum-compose' style='margin-top:12px'>
      <input type='hidden' name='channel' value='{channel_val}'>
      <input type='hidden' name='reply_to' value='{html.escape(reply_to, quote=True)}'>
      <input type='hidden' name='reply_pubkey' value='{html.escape(reply_pubkey, quote=True)}'>
      <input type='hidden' name='root_id' value='{html.escape(root_id, quote=True)}'>
      <label>{html.escape(msg_label)}<textarea name='msg' placeholder='...'>{attach_value}</textarea></label>
      {attach_html}
      <div style='margin-top:10px;display:flex;gap:8px;flex-wrap:wrap;align-items:center'>
        <button class='btn primary' type='submit'>{html.escape(btn)}</button>
        <a class='btn' href='pb://action/forum-attach-image?channel={quote(channel, safe='')}'>📷 {html.escape('Image (Blossom)' if lang!='en' else 'Image (Blossom)')}</a>
        <span class='note'>{html.escape('redimensionnée à 300px max' if lang!='en' else 'resized to max 300px')}</span>
      </div>
    </form>
  </div>
</div>
{self._local_footer(lang)}
</div></body></html>"""
    def _feed_tabs_html(self, lang: str, active: str) -> str:
        def tr(fr, en):
            return i18n_pick(lang, fr, en)
        def tab(key, label, href):
            on = (key == active)
            st = ("background:var(--accent);color:var(--accent-text);border-color:var(--accent);" if on else
                  "background:var(--surface2);color:var(--text);border-color:var(--border);")
            return (f"<a href='{href}' style='display:inline-block;padding:8px 14px;border-radius:999px;border:1px solid;"
                    f"text-decoration:none;font-weight:700;font-size:13px;{st}'" + (" aria-current='page'" if on else "") +
                    f">{html.escape(label)}</a>")
        items = [
            tab('discover', tr('Découvrir', 'Discover'), 'pb://feed?mode=discover'),
            tab('following', tr('Suivis', 'Following'), 'pb://feed?mode=following'),
            tab('articles', tr('Articles', 'Articles'), 'pb://feed?mode=articles'),
            tab('forums', tr('Forums', 'Forums'), 'pb://feed?mode=forums'),
            tab('ads', tr('Annonces', 'Listings'), 'pb://feed?mode=ads'),
        ]
        return "<div style='display:flex;gap:8px;flex-wrap:wrap;margin:10px 0 14px;align-items:center'>" + "".join(items) + "</div>"

    def _wrap_feed_html(self, page: str, lang: str, mode: str) -> str:
        # Tous les liens forums/annonces restent dans le fil unifié.
        page = page.replace('pb://forums?', 'pb://feed?mode=forums&')
        page = page.replace("pb://forums'", "pb://feed?mode=forums'")
        page = page.replace('pb://forums"', 'pb://feed?mode=forums"')
        page = page.replace('pb://ads?', 'pb://feed?mode=ads&')
        page = page.replace("pb://ads'", "pb://feed?mode=ads'")
        page = page.replace('pb://ads"', 'pb://feed?mode=ads"')
        active = mode if mode in ('discover', 'following', 'articles', 'forums', 'ads') else ''
        if not active:
            try:
                from core import follows as _fl
                active = 'following' if _fl.list_follows(self.base_dir) else 'discover'
            except Exception:
                active = 'discover'
        tabs = self._feed_tabs_html(lang, active)
        if '</nav>' in page:
            page = page.replace('</nav>', '</nav>' + tabs, 1)
        else:
            page = tabs + page
        if mode in ('forums', 'ads'):
            st = "display:inline-block;padding:8px 14px;border-radius:10px;border:1px solid var(--border);background:var(--surface2);color:var(--text);text-decoration:none;font-weight:700;font-size:13px"
            bar = ("<div style='display:flex;gap:8px;flex-wrap:wrap;margin:0 0 12px'>"
                   f"<a href='pb://feed?mode=following#composer' style='{st}'>✍️ Écrire une note / un article</a>"
                   f"<a href='pb://feed?mode=forums#forum-compose' style='{st}'>💬 Écrire sur les forums</a>"
                   f"<a href='pb://feed?mode=ads&compose=1' style='{st}'>🏷️ Publier une annonce</a>"
                   "</div>")
            page = page.replace(tabs, tabs + bar, 1)
        return page

    def render_feed_unified(self, lang: str = "fr", query=None, loading: bool = False) -> str:
        """Page unique pb://feed : Fil, Forums (filtres complets) et Annonces (filtres complets)."""
        q = dict(query or {})
        mode = str(q.get('mode') or '').strip().lower()
        if mode == 'forums':
            return self._wrap_feed_html(self.render_forums_page(lang=lang, query=q, loading=loading), lang, 'forums')
        if mode == 'ads':
            return self._wrap_feed_html(self.render_ads_page(lang=lang, query=q, loading=loading), lang, 'ads')
        return self._wrap_feed_html(self.render_feed_page(lang=lang, query=q, loading=loading), lang, mode)

    def render_feed_page(self, lang: str = "fr", query=None, loading: bool = False) -> str:
        """Fil public Nostr : notes, republications, articles NIP-23, annonces, abonnements."""
        lang = "en" if (lang or self._effective_lang()) == "en" else "fr"
        q = dict(query or {})
        prefill_msg = str(q.get("msg") or "").strip()
        from core import nostr_client as nc
        from core import nostr_feed as nf
        from core import follows as fl

        def tr(fr, en):
            return i18n_pick(lang, fr, en)

        def short(v, n=18):
            v = str(v or '')
            return v if len(v) <= n else v[:n] + '…'

        try:
            _nc, _ident, keys = self._nostr_ctx()
        except Exception:
            keys = {"npub": "", "pubhex": ""}
        my_pub = str(keys.get("pubhex") or "").strip().lower()

        followed = fl.list_follows(self.base_dir)
        follow_set = {f["pubkey"] for f in followed}
        mode = str(q.get("mode") or "").strip().lower()
        if mode not in ("discover", "following", "articles", "ads"):
            mode = "following" if followed else "discover"
        tag = str(q.get("tag") or "").strip().lstrip("#").lower()
        search = str(q.get("q") or "").strip()
        reply_to = str(q.get("reply_to") or "").strip()
        reply_pubkey = str(q.get("reply_pubkey") or "").strip().lower()
        root_id = str(q.get("root_id") or reply_to).strip() or reply_to

        items = []
        if mode == "ads":
            from core import nostr_listings as nl
            try:
                items = nl.list_listings(self.base_dir, search=search, category=tag, limit=60)
            except Exception:
                items = []
        else:
            kinds = [nf.KIND_ARTICLE] if mode == "articles" else list(nf.FEED_KINDS)
            authors = [f["pubkey"] for f in followed] if mode == "following" else None
            if mode == "following" and not authors:
                items = []
            else:
                try:
                    items = nf.list_events(
                        self.base_dir, authors=authors, kinds=kinds,
                        tag=tag, search=search, limit=100,
                    )
                except Exception:
                    items = []

        profiles = {}
        try:
            profiles = nc.get_profiles(self.base_dir, [str(x.get("pubkey") or "") for x in items])
        except Exception:
            profiles = {}
        contacts = {}
        try:
            from core.storage import get_contacts_by_pubkeys
            contacts = get_contacts_by_pubkeys(self.base_dir, [str(x.get("pubkey") or "") for x in items])
        except Exception:
            contacts = {}

        def author_name(pk):
            pk = str(pk or '').strip().lower()
            c = contacts.get(pk) or {}
            nm = str(c.get('nickname') or c.get('display_name') or '').strip()
            if nm:
                return nm
            p = profiles.get(pk) or {}
            nm = str(p.get('display_name') or p.get('name') or '').strip()
            if nm:
                return nm
            try:
                from core.nostr_nip import nip19_encode
                return short(nip19_encode('npub', bytes.fromhex(pk)), 18)
            except Exception:
                return short(pk, 16)

        def fmt_ts(ts):
            try:
                return time.strftime('%d/%m %H:%M', time.localtime(int(ts))) if ts else ''
            except Exception:
                return ''

        def kind_label(kind):
            return {
                1: tr('note', 'note'),
                6: tr('republication', 'repost'),
                30023: tr('article', 'article'),
            }.get(int(kind or 0), tr('message', 'post'))

        def base_qs():
            parts = ["mode=" + quote(mode, safe='')]
            if tag:
                parts.append("tag=" + quote(tag, safe=''))
            if search:
                parts.append("q=" + quote(search, safe=''))
            return "&".join(parts)

        status = (getattr(self, 'nostr_status', {}) or {}).get('feed') or {}
        msg = str(q.get('msg') or '') or str(status.get('message') or '')
        ok_flag = q.get('ok')
        if ok_flag is None:
            ok_flag = '1' if status.get('ok') else '0'
        status_html = ''
        if loading:
            status_html = f"<div class='notice'>{html.escape(tr('Synchronisation des relais Nostr…', 'Syncing Nostr relays…'))}</div>"
        elif msg:
            cls = 'ok' if str(ok_flag) == '1' else 'err'
            status_html = f"<div class='notice {cls}'>{html.escape(msg)}</div>"

        counts = {}
        try:
            counts['discover'] = len(nf.list_events(self.base_dir, limit=500))
            counts['articles'] = len(nf.list_events(self.base_dir, kinds=[nf.KIND_ARTICLE], limit=500))
            from core import nostr_listings as _nl
            counts['ads'] = _nl.count_listings(self.base_dir)
        except Exception:
            counts = {'discover': 0, 'articles': 0, 'ads': 0}

        def chip(m, label, n=None):
            active = ' active' if m == mode else ''
            extra = (f" <span class='fd-count'>{int(n)}</span>" if n is not None else '')
            return f"<a class='fd-chip{active}' href='pb://feed?mode={m}'>" + html.escape(label) + extra + "</a>"

        chips_html = (
            chip('discover', tr('Découvrir', 'Discover'), counts.get('discover', 0))
            + chip('following', tr('Suivis', 'Following'), len(followed))
            + chip('articles', tr('Articles', 'Articles'), counts.get('articles', 0))
            + chip('ads', tr('Annonces', 'Listings'), counts.get('ads', 0))
        )

        cards = []
        for it in items:
            pk = str(it.get('pubkey') or '').strip().lower()
            kind = int(it.get('kind') or 1)
            eid = str(it.get('id') or '')
            created = int(it.get('created_at') or 0)
            content = str(it.get('content') or '')
            if mode == 'ads':
                price = ''
                try:
                    from core import nostr_listings as nl2
                    price = nl2.format_price(it, lang)
                except Exception:
                    price = ''
                location = str(it.get('location') or '')
                img = ''
                try:
                    imgs = [im for im in (it.get('images') or []) if str(im.get('url') or '').startswith(('https://', 'http://'))]
                    img = str(imgs[0].get('url') or '') if imgs else ''
                except Exception:
                    img = ''
                thumb = (f"<img class='fd-ad-img' src='{html.escape(img, quote=True)}' loading='lazy' alt=''>" if img else '')
                meta_bits = []
                if price:
                    meta_bits.append(f"<span class='fd-price'>{html.escape(price)}</span>")
                if location:
                    meta_bits.append('📍 ' + html.escape(location))
                meta_bits.append(html.escape(author_name(pk)))
                cards.append(
                    "<article class='fd-card'>"
                    f"{thumb}"
                    "<div class='fd-body'>"
                    f"<div class='fd-head'><strong>{html.escape(str(it.get('title') or tr('Sans titre', 'Untitled')))}</strong></div>"
                    f"<div class='fd-meta'>{' · '.join(meta_bits)}</div>"
                    + (f"<div class='fd-text'>{self._linkify_text(str(it.get('summary') or ''), tag_base='pb://ads?tag=')}</div>" if it.get('summary') else '')
                    + "<div class='fd-actions'>"
                    + f"<a class='mini-btn' href='pb://ads?author={quote(pk, safe='')}'>{html.escape(tr('Voir l’annonce', 'View listing'))}</a>"
                    + f"<a class='mini-btn' href='pb://action/contact-edit?pubkey={quote(pk, safe='')}'>＋👤</a>"
                    + "</div></div></article>"
                )
                continue

            meta = nf.article_meta(it) if kind == nf.KIND_ARTICLE else {}
            if kind == nf.KIND_REPOST and content.strip().startswith('{'):
                try:
                    inner = json.loads(content)
                    inner_pk = str(inner.get('pubkey') or '').strip().lower()
                    inner_txt = str(inner.get('content') or '')
                    who_inner = author_name(inner_pk) if inner_pk else short(inner_pk)
                    content = f"🔁 {who_inner} : {inner_txt}" if inner_txt else f"🔁 {who_inner}"
                except Exception:
                    pass
            body_html = self._linkify_text(content, tag_base='pb://feed?tag=')
            if kind == nf.KIND_ARTICLE:
                art_title = meta.get('title') or tr('Article sans titre', 'Untitled article')
                art_summary = meta.get('summary') or ''
                art_img = meta.get('image') or ''
                img_html = (
                    f"<img class='fd-art-img' src='{html.escape(art_img, quote=True)}' loading='lazy' alt=''>"
                    if art_img.startswith(('https://', 'http://')) else ''
                )
                body_block = (
                    f"<h3 class='fd-title'>{html.escape(art_title)}</h3>"
                    + (f"<p class='fd-summary'>{html.escape(art_summary)}</p>" if art_summary else '')
                    + img_html
                    + f"<details class='fd-details'><summary>{html.escape(tr('Lire l’article', 'Read the article'))}</summary>"
                      f"<div class='fd-text'>{body_html}</div></details>"
                )
            else:
                body_block = f"<div class='fd-text'>{body_html}</div>"

            if pk in follow_set:
                follow_btn = (
                    f"<a class='mini-btn' href='pb://action/feed-unfollow?pubkey={quote(pk, safe='')}&{base_qs()}'>"
                    + html.escape(tr('Ne plus suivre', 'Unfollow')) + "</a>"
                )
            else:
                follow_btn = (
                    f"<a class='mini-btn' href='pb://action/feed-follow?pubkey={quote(pk, safe='')}&{base_qs()}'>"
                    + html.escape(tr('Suivre', 'Follow')) + "</a>"
                )
            reply_btn = (
                f"<a class='mini-btn' href='pb://feed?mode=forums&reply_to={quote(eid, safe='')}&reply_pubkey={quote(pk, safe='')}&root_id={quote(eid, safe='')}'>"
                + html.escape(tr('Répondre', 'Reply')) + "</a>"
                if eid and kind in (nf.KIND_NOTE, nf.KIND_ARTICLE) else ''
            )
            react_btn = (
                f"<a class='mini-btn' href='pb://action/forum-react?event_id={quote(eid, safe='')}&pubkey={quote(pk, safe='')}&content=%2B&channel=public&back=feed'>"
                + html.escape(tr('J’aime', 'Like')) + "</a>"
                if eid else ''
            )
            cards.append(
                "<article class='fd-card'>"
                "<div class='fd-avatar'>" + self._nostr_avatar_html(pk, 38) + "</div>"
                "<div class='fd-body'>"
                f"<div class='fd-head'><strong>{html.escape(author_name(pk))}</strong>"
                f"<span class='fd-kind'>{html.escape(kind_label(kind))}</span>"
                f"<span class='fd-time'>{html.escape(fmt_ts(created))}</span></div>"
                f"{body_block}"
                f"<div class='fd-actions'>{follow_btn}{reply_btn}{react_btn}"
                f"<a class='mini-btn' href='pb://action/contact-edit?pubkey={quote(pk, safe='')}' title='{html.escape(tr('Ajouter aux contacts', 'Add to contacts'), quote=True)}'>＋👤</a></div>"
                "</div></article>"
            )

        if cards:
            list_html = "<div class='fd-list'>" + "".join(cards) + "</div>"
        else:
            sync_href = f"pb://feed?{base_qs()}&refresh=1"
            if mode == 'following' and not followed:
                empty_txt = tr(
                    "Vous ne suivez encore aucun compte. Parcourez « Découvrir », puis cliquez sur « Suivre » : votre fil se construit petit à petit.",
                    "You don’t follow anyone yet. Browse “Discover”, then click “Follow”: your feed grows little by little.",
                )
                actions = (
                    f"<a class='btn primary' href='pb://feed?mode=discover'>{html.escape(tr('Parcourir Découvrir', 'Browse Discover'))}</a>"
                )
            elif mode == 'following':
                empty_txt = tr(
                    "Aucun message récent de vos abonnements. Synchronisez pour interroger les relais.",
                    "No recent posts from your follows. Sync to query relays.",
                )
                actions = f"<a class='btn primary' href='{sync_href}'>{html.escape(tr('🌐 Synchroniser', '🌐 Sync'))}</a>"
            elif mode == 'ads':
                empty_txt = tr(
                    "Aucune annonce en cache. La page Annonces permet de synchroniser et de chercher par proximité.",
                    "No listings cached. The Listings page lets you sync and search nearby.",
                )
                actions = f"<a class='btn primary' href='pb://ads'>{html.escape(tr('Ouvrir les annonces', 'Open listings'))}</a>"
            else:
                empty_txt = tr(
                    "Rien en cache pour ce mode. Lancez une synchronisation des relais Nostr.",
                    "Nothing cached for this mode. Sync Nostr relays.",
                )
                actions = f"<a class='btn primary' href='{sync_href}'>{html.escape(tr('🌐 Synchroniser', '🌐 Sync'))}</a>"
            list_html = (
                "<div class='box fd-empty'>"
                f"<p class='note'>{html.escape(empty_txt)}</p>"
                f"<div class='fd-actions'>{actions}</div>"
                "</div>"
            )

        css = """
.fd-chips{display:flex;gap:8px;flex-wrap:wrap;margin:6px 0 14px}
.fd-chip{display:inline-flex;align-items:center;gap:6px;padding:8px 12px;border-radius:999px;border:1px solid var(--border);background:var(--surface2);color:var(--text);text-decoration:none;font-weight:600;font-size:13px}
.fd-chip:hover{border-color:var(--accent);text-decoration:none}
.fd-chip.active{background:var(--accent);color:var(--accent-text);border-color:var(--accent)}
.fd-count{font-size:11px;font-weight:700;opacity:.8}
.fd-toolbar{display:flex;gap:8px;flex-wrap:wrap;align-items:end;margin-bottom:8px}
.fd-toolbar .f{flex:1 1 180px}
.fd-toolbar input[type=text],.fd-toolbar select{margin:0}
.fd-list{display:flex;flex-direction:column;gap:10px}
.fd-card{display:flex;gap:12px;padding:12px;background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);box-shadow:var(--shadow)}
.fd-avatar{flex:0 0 auto}
.fd-body{flex:1;min-width:0}
.fd-head{display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-size:13px}
.fd-kind{font-size:10px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted);border:1px solid var(--border);border-radius:999px;padding:1px 7px}
.fd-time{font-size:11px;color:var(--muted);margin-left:auto}
.fd-text{margin-top:6px;white-space:pre-wrap;word-break:break-word;font-size:14px}
.fd-text a{color:var(--accent)}
.fd-title{margin:6px 0 2px;font-size:17px}
.fd-summary{margin:0 0 6px;color:var(--muted);font-size:13px}
.fd-art-img{max-width:100%;border-radius:10px;border:1px solid var(--border);margin:6px 0;display:block}
.fd-details{margin-top:6px;font-size:13px}
.fd-details summary{cursor:pointer;color:var(--accent)}
.fd-actions{display:flex;gap:6px;flex-wrap:wrap;margin-top:10px}
.fd-ad-img{width:84px;height:84px;object-fit:cover;border-radius:10px;border:1px solid var(--border);flex:0 0 auto}
.fd-price{font-weight:800;color:var(--accent)}
.fd-meta{font-size:11px;color:var(--muted);margin-top:4px;word-break:break-word}
.fd-empty .fd-actions{margin-top:10px}
.notice{padding:10px 12px;border-radius:10px;margin:10px 0;background:var(--surface2);border:1px solid var(--border)}
.notice.err{border-color:var(--danger)}
.notice.ok{border-color:#6a6}
.mini-btn{display:inline-block;padding:5px 9px;border-radius:8px;border:1px solid var(--border);background:var(--surface2);color:var(--text);text-decoration:none;font-size:12px}
.mini-btn:hover{border-color:var(--accent);text-decoration:none}
.btn{display:inline-block;padding:9px 14px;border-radius:10px;border:1px solid var(--border);background:var(--surface2);color:var(--text);text-decoration:none;font-weight:600;font-size:13px}
.btn.primary{background:var(--accent);color:var(--accent-text);border-color:var(--accent)}
"""

        css += """
.forum-compose input,.forum-compose textarea,.forum-compose select{width:100%;box-sizing:border-box;padding:10px 12px;border-radius:10px;border:1px solid var(--border);background:var(--bg);color:var(--text);margin-top:6px}
.forum-compose textarea{min-height:100px;resize:vertical}
.forum-compose label{display:block;margin-top:8px;font-size:13px;color:var(--muted)}
"""

        is_reply = bool(reply_to)
        reply_banner = ''
        if is_reply:
            reply_banner = ("<div class='notice ok'>↩️ " + html.escape(tr('Réponse à un message de ', 'Reply to a message by ')) +
                            "<strong>" + html.escape(author_name(reply_pubkey)) + "</strong>" +
                            " · <a href='pb://feed?mode=" + html.escape(mode, quote=True) + "'>" + html.escape(tr('annuler', 'cancel')) + "</a></div>")
        reply_fields = ''
        if is_reply:
            reply_fields = (f"<input type='hidden' name='reply_to' value='{html.escape(reply_to, quote=True)}'>"
                            f"<input type='hidden' name='reply_pubkey' value='{html.escape(reply_pubkey, quote=True)}'>"
                            f"<input type='hidden' name='root_id' value='{html.escape(root_id, quote=True)}'>")
        kind_select = ''
        art_fields = ''
        if not is_reply:
            kind_select = ("<label for='fp-kind'>" + html.escape(tr('Type de message', 'Message type')) + "</label>"
                           "<select id='fp-kind' name='kind' onchange='pbToggleKind()'>"
                           "<option value='note'>" + html.escape(tr('Note (message court)', 'Note (short message)')) + "</option>"
                           "<option value='article'>" + html.escape(tr('Article (NIP-23)', 'Article (NIP-23)')) + "</option>"
                           "<option value='ads'>" + html.escape(tr('Annonce (NIP-99)', 'Listing (NIP-99)')) + "</option>"
                           "</select>")
            art_fields = ("<div id='fp-art' style='display:none'>"
                          "<label>" + html.escape(tr('Titre', 'Title')) + "</label><input type='text' name='title' placeholder='...'>"
                          "<label>" + html.escape(tr('Résumé', 'Summary')) + "</label><input type='text' name='summary' placeholder='...'>"
                          "<label>" + html.escape(tr('Image (URL)', 'Image (URL)')) + "</label><input type='text' name='image' placeholder='https://...'>"
                          "</div>")
        composer_html = ("<div class='box' id='composer' style='margin-bottom:12px'>"
                         "<h2>" + html.escape(tr('✍️ Écrire', '✍️ Write')) + "</h2>" + reply_banner +
                         "<form method='GET' action='pb://action/feed-publish' class='forum-compose' style='margin-top:8px'>"
                         f"<input type='hidden' name='mode' value='{html.escape(mode, quote=True)}'>" +
                         reply_fields + kind_select + art_fields +
                         "<label for='fp-msg'>" + html.escape(tr('Message', 'Message')) + "</label>"
                         "<textarea id='fp-msg' name='msg' required placeholder='" + html.escape(tr('Écrivez ici…', 'Write here…'), quote=True) + "'>" + html.escape(prefill_msg) + "</textarea>"
                         "<div class='row' style='margin-top:8px'>"
                         "<button class='btn primary' type='submit'>" + html.escape(tr('Publier', 'Publish')) + "</button>"
                         "<a class='mini-btn' href='pb://feed?mode=ads&compose=1'>" + html.escape(tr('🏷️ Publier une annonce', '🏷️ Publish a listing')) + "</a>"
                         "</div></form>"
                         "<script>function pbToggleKind(){var k=document.getElementById('fp-kind');var a=document.getElementById('fp-art');if(k&&k.value==='ads'){location.href='pb://feed?mode=ads&compose=1';return;}if(k&&a)a.style.display=(k.value==='article')?'block':'none';}</script>"
                         "</div>")

        title = tr("Fil", "Feed")
        intro = tr(
            "Contenu public Nostr : notes, republications, articles et annonces. Lisez librement dans « Découvrir », puis suivez les comptes qui vous intéressent pour construire votre fil.",
            "Public Nostr content: notes, reposts, articles and listings. Read freely in “Discover”, then follow accounts you like to build your feed.",
        )
        following_note = ''
        if followed:
            following_note = f"<span class='note'>· {len(followed)} {html.escape(tr('abonnement(s)', 'follow(s)'))}</span>"

        return f"""<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'>
<title>{html.escape(title)}</title>{self._page_style(css)}</head><body><div class='wrap'>
{self._local_nav(lang, 'feed')}
<h1>{html.escape(title)} <span class='note'>Nostr</span> {following_note}</h1>
<p class='note'>{html.escape(intro)}</p>
{status_html}
{composer_html}
<div class='box'>
  <div class='fd-toolbar'>
    <form method='GET' action='pb://feed' style='display:contents'>
      <input type='hidden' name='mode' value='{html.escape(mode, quote=True)}'>
      <div class='f'><label for='fd-q'>{html.escape(tr('Rechercher', 'Search'))}</label>
        <input id='fd-q' type='text' name='q' value='{html.escape(search, quote=True)}' placeholder='{html.escape(tr('mot-clé, sujet…', 'keyword, topic…'), quote=True)}'></div>
      <div class='f'><label for='fd-tag'>{html.escape(tr('Mot-clé (tag t)', 'Hashtag (t tag)'))}</label>
        <input id='fd-tag' type='text' name='tag' value='{html.escape(tag, quote=True)}' placeholder='nostrfr'></div>
      <div><button class='chip' type='submit' style='cursor:pointer'>🔎 {html.escape(tr('Filtrer', 'Filter'))}</button></div>
    </form>
    <a class='chip' href='pb://feed?{base_qs()}&refresh=1' title='{html.escape(tr('Interroger les relais Nostr', 'Query Nostr relays'), quote=True)}'>🌐 {html.escape(tr('Synchroniser', 'Sync'))}</a>
  </div>
  <p class='note' style='margin:6px 0 0'>{html.escape(tr(
      '« Filtrer » cherche dans le cache local ; « Synchroniser » interroge les relais.',
      '“Filter” searches the local cache; “Sync” queries relays.'))}</p>
</div>
{list_html}
{self._local_footer(lang)}
</div></body></html>"""

    def render_ads_page(self, lang: str = "fr", query=None, loading: bool = False) -> str:
        """Petites annonces Nostr (NIP-99, kind 30402) : cache local, publication explicite."""
        lang = "en" if (lang or self._effective_lang()) == "en" else "fr"
        q = dict(query or {})
        from core import nostr_client as nc
        from core import nostr_listings as nl

        def tr(fr, en):
            return i18n_pick(lang, fr, en)

        ident = self._active_identity()
        try:
            _nc, _ident, keys = self._nostr_ctx()
        except Exception:
            keys = {"npub": "", "pubhex": ""}
        my_pub = str(keys.get("pubhex") or "").strip().lower()
        npub = html.escape((getattr(ident, "npub", "") or keys.get("npub") or "—"))
        id_name = html.escape((getattr(ident, "label", "") or "—"))

        search = str(q.get('q') or '').strip()
        tag = str(q.get('tag') or '').strip().lstrip('#').lower()
        sort = str(q.get('sort') or '').strip()
        mine = str(q.get('mine') or '') in ('1', 'true', 'yes')
        author_filter = str(q.get('author') or '').strip().lower()

        prefs = nl.load_ads_prefs(self.base_dir)
        my_lat = my_lon = None
        try:
            if prefs.get('my_lat') is not None and prefs.get('my_lon') is not None:
                my_lat = float(prefs.get('my_lat'))
                my_lon = float(prefs.get('my_lon'))
        except (TypeError, ValueError):
            my_lat = my_lon = None
        try:
            radius = float(q.get('radius') or prefs.get('radius_km') or 10)
        except (TypeError, ValueError):
            radius = 10.0
        if radius not in (2.0, 5.0, 10.0, 25.0, 50.0, 100.0, 300.0):
            radius = 10.0
        my_mode = str(prefs.get('my_mode') or '').strip().lower()
        my_place = str(prefs.get('my_place') or '').strip()
        if not my_place:
            my_place = ', '.join([x for x in (str(prefs.get('my_city') or ''), str(prefs.get('my_country') or '')) if x])
        weather_city = ''
        try:
            from core import weather as _weather
            _wp = _weather.load_prefs(self.base_dir)
            if _wp.get('latitude') is not None and _wp.get('longitude') is not None:
                weather_city = str(_wp.get('label') or _wp.get('query') or '').strip()
        except Exception:
            weather_city = ''
        weather_city_short = weather_city.split(',')[0].strip() if weather_city else ''
        near_wanted = str(q.get('near') or '') in ('1', 'true', 'yes')
        near = bool(near_wanted and my_lat is not None and my_lon is not None)
        if not sort:
            sort = 'distance' if near else 'recent'
        if sort not in ('recent', 'price', 'price-desc', 'title', 'distance'):
            sort = 'recent'
        if sort == 'distance' and not near:
            sort = 'recent'
        try:
            geo_precision = int(q.get('geo_precision') or prefs.get('geo_precision') or (3 if my_mode == 'ip' else 5))
        except (TypeError, ValueError):
            geo_precision = 5
        if geo_precision not in (2, 3, 4, 5, 6):
            geo_precision = 5
        compose_open = str(q.get('compose') or '') in ('1', 'true', 'yes') or str(q.get('located') or '') in ('1', 'true', 'yes')
        coords_value = ''
        if my_lat is not None and my_lon is not None:
            coords_value = ("%.5f, %.5f" % (my_lat, my_lon)).replace('.', '.')
        geo_choices = (
            (2, tr('~1 000 km (pays)', '~1,000 km (country)')),
            (3, tr('~150 km (région)', '~150 km (region)')),
            (4, tr('~40 km (zone)', '~40 km (area)')),
            (5, tr('~5 km (ville)', '~5 km (city)')),
            (6, tr('~1 km (quartier)', '~1 km (neighbourhood)')),
        )
        geo_prec_opts = "".join(
            f"<option value='{p}'" + (" selected" if p == geo_precision else "") + f">{html.escape(lbl)}</option>"
            for p, lbl in geo_choices
        )
        forget_link = ''
        if my_lat is not None:
            forget_link = (
                "<a href='pb://action/ads-forget-position'>"
                + html.escape(tr('Oublier la position enregistrée', 'Forget saved position'))
                + "</a>"
            )
        weather_near_chip = ''
        weather_compose_chip = ''
        if weather_city_short:
            weather_near_chip = (
                f"<a class='chip' href='pb://action/ads-locate?target=near&mode=weather&radius={radius:g}' "
                f"title='{html.escape(tr('Utiliser votre ville météo', 'Use your weather city'), quote=True)}'>"
                f"🏙️ {html.escape(weather_city_short)}</a>"
            )
            weather_compose_chip = (
                f"<a class='chip' href='pb://action/ads-locate?target=compose&mode=weather&radius={radius:g}' "
                f"title='{html.escape(tr('Utiliser votre ville météo', 'Use your weather city'), quote=True)}'>"
                f"🏙️ {html.escape(weather_city_short)}</a>"
            )
        ip_near_chip = (
            f"<a class='chip' href='pb://action/ads-locate?target=near&mode=ip&radius={radius:g}' "
            f"title='{html.escape(tr('Pays approximatif via adresse IP (service tiers)', 'Approximate country via IP (third party)'), quote=True)}'>"
            f"🌍 {html.escape(tr('Pays via IP', 'Country via IP'))}</a>"
        )
        ip_compose_chip = (
            f"<a class='chip' href='pb://action/ads-locate?target=compose&mode=ip&radius={radius:g}' "
            f"title='{html.escape(tr('Pays approximatif via adresse IP (service tiers)', 'Approximate country via IP (third party)'), quote=True)}'>"
            f"🌍 {html.escape(tr('Pays via IP', 'Country via IP'))}</a>"
        )

        items = []
        cats = []
        try:
            items = nl.list_listings(
                self.base_dir, search=search, category=tag,
                author=(author_filter or (my_pub if mine else '')), sort=sort, limit=300,
                near=(my_lat, my_lon) if near else None,
                radius_km=radius if near else None,
            )
        except Exception:
            items = []
        if mine and not my_pub:
            items = []
        try:
            cats = nl.categories(self.base_dir)
        except Exception:
            cats = []
        try:
            cached_total = nl.count_listings(self.base_dir)
        except Exception:
            cached_total = len(items)

        profiles = {}
        try:
            profiles = nc.get_profiles(self.base_dir, [str(x.get('pubkey') or '') for x in items])
        except Exception:
            profiles = {}
        ads_lud16 = {}
        try:
            _apks = list({str(x.get('pubkey') or '').strip().lower() for x in items if str(x.get('pubkey') or '').strip()})
            ads_lud16 = {k: nc.get_profile_lud16(self.base_dir, k) for k in _apks}
        except Exception:
            ads_lud16 = {}
        contacts = {}
        try:
            from core.storage import get_contacts_by_pubkeys
            contacts = get_contacts_by_pubkeys(self.base_dir, [str(x.get('pubkey') or '') for x in items])
        except Exception:
            contacts = {}

        def short(v, n=18):
            v = str(v or '')
            return v if len(v) <= n else v[:n] + '…'

        def author_name(pk):
            pk = str(pk or '').strip().lower()
            c = contacts.get(pk) or {}
            nm = str(c.get('nickname') or c.get('display_name') or '').strip()
            if nm:
                return nm
            p = profiles.get(pk) or {}
            nm = str(p.get('display_name') or p.get('name') or '').strip()
            if nm:
                return nm
            try:
                from core.nostr_nip import nip19_encode
                return short(nip19_encode('npub', bytes.fromhex(pk)), 18)
            except Exception:
                return short(pk, 16)

        def fmt_when(ts):
            try:
                return time.strftime('%d/%m/%Y', time.localtime(int(ts))) if ts else ''
            except Exception:
                return ''

        author_notice = ''
        if author_filter:
            aname = author_name(author_filter)
            _author_zap = ''
            try:
                _alud = nc.get_profile_lud16(self.base_dir, author_filter)
                if _alud:
                    _author_zap = f" · <a href='pb://action/zap?peer={quote(author_filter, safe='')}' title='{html.escape(_alud, quote=True)}'>⚡ {html.escape(tr('Zapper', 'Zap'))}</a>"
            except Exception:
                _author_zap = ''
            author_notice = (
                f"<div class='notice'>👤 {html.escape(tr('Annonces de ', 'Listings by '))}<strong>{html.escape(aname)}</strong>"
                f" · <a href='pb://action/contact-edit?pubkey={quote(author_filter, safe='')}&name={quote(aname, safe='')}'>"
                + html.escape(tr('Ajouter / modifier le contact', 'Add / edit contact'))
                + f"</a> · <a href='pb://ads'>" + html.escape(tr('Voir toutes les annonces', 'See all listings')) + "</a>"
                + _author_zap + "</div>"
            )
        try:
            from core import trust as _trust
            scores = _trust.get_cached_many(self.base_dir, [str(x.get('pubkey') or '') for x in items])
        except Exception:
            scores = {}

        status = (getattr(self, 'nostr_status', {}) or {}).get('ads') or {}
        status_msg = str(status.get('message') or '')
        msg = str(q.get('msg') or '') or status_msg
        ok_flag = q.get('ok')
        if ok_flag is None:
            ok_flag = '1' if status.get('ok') else '0'
        status_html = ''
        if loading:
            status_html = f"<div class='notice'>{html.escape(tr('Synchronisation des annonces…', 'Syncing listings…'))}</div>"
        elif msg:
            cls = 'ok' if str(ok_flag) == '1' else 'err'
            status_html = f"<div class='notice {cls}'>{html.escape(msg)}</div>"

        near_banner = ''
        if near:
            acc_txt = ''
            try:
                acc = float(prefs.get('my_accuracy') or 0)
                if acc >= 1000:
                    acc_txt = tr(f" · ±{int(round(acc / 1000))} km", f" · ±{int(round(acc / 1000))} km")
                elif acc > 0:
                    acc_txt = tr(f" · ±{int(round(acc))} m", f" · ±{int(round(acc))} m")
            except (TypeError, ValueError):
                acc_txt = ''
            place_txt = f" ({html.escape(my_place)})" if my_place else ''
            if my_mode == 'weather':
                extra_note = tr(
                    'Position basée sur votre ville météo (centre-ville) : distances approximatives.',
                    'Position based on your weather city (city centre): distances are approximate.',
                )
            elif my_mode == 'ip':
                extra_note = tr(
                    'Position approximative via adresse IP : distances indicatives.',
                    'Approximate position from IP address: distances are indicative.',
                )
            else:
                extra_note = tr(
                    'Position mémorisée localement, distances calculées hors ligne.',
                    'Position stored locally, distances computed offline.',
                )
            near_banner = (
                "<div class='notice ok'>📍 "
                + html.escape(tr(
                    f"Annonces à moins de {nl.format_distance(radius, lang)} de votre position",
                    f"Listings within {nl.format_distance(radius, lang)} of your position",
                ))
                + place_txt + html.escape(acc_txt) + ". "
                + f"<span class='note'>{html.escape(extra_note)}</span>"
                + f" <a class='chip' href='pb://ads?q={quote(search, safe='')}&tag={quote(tag, safe='')}'>"
                + html.escape(tr('Désactiver', 'Disable')) + "</a>"
                + " <a class='chip' href='pb://action/ads-forget-position'>"
                + html.escape(tr('Oublier ma position', 'Forget my position')) + "</a></div>"
            )
        elif near_wanted and my_lat is None:
            near_banner = (
                "<div class='notice err'>"
                + html.escape(tr(
                    "Aucune position enregistrée : utilisez « Autour de moi » (système), votre ville météo ou « Pays via IP ».",
                    "No saved position: use “Near me” (system), your weather city or “Country via IP”.",
                ))
                + "</div>"
            )

        # --- Filtres ---
        tag_options = ["<option value=''>" + html.escape(tr('Toutes catégories', 'All categories')) + "</option>"]
        for c, n in cats[:40]:
            sel = " selected" if c == tag else ""
            tag_options.append(
                f"<option value='{html.escape(c, quote=True)}'{sel}>#{html.escape(c)} ({int(n)})</option>"
            )
        sort_options = []
        for val, label in (
            ('recent', tr('Plus récentes', 'Newest')),
            ('price', tr('Prix croissant', 'Price: low to high')),
            ('price-desc', tr('Prix décroissant', 'Price: high to low')),
            ('title', tr('Titre (A→Z)', 'Title (A→Z)')),
        ):
            sel = " selected" if val == sort else ""
            sort_options.append(f"<option value='{val}'{sel}>{html.escape(label)}</option>")
        if near:
            sel = " selected" if sort == 'distance' else ""
            sort_options.insert(0, f"<option value='distance'{sel}>{html.escape(tr('Distance', 'Distance'))}</option>")
        mine_val = "<input type='hidden' name='mine' value='1'>" if mine else ""
        near_val = "<input type='hidden' name='near' value='1'>" if near else ""
        author_val = f"<input type='hidden' name='author' value='{html.escape(author_filter, quote=True)}'>" if author_filter else ""

        extra_qs = ("&mine=1" if mine else "") + ("&near=1&radius=%g" % radius if near else "")
        if author_filter:
            extra_qs += "&author=" + quote(author_filter, safe='')
        scope_link = (
            f"<a class='chip' href='pb://ads?q={quote(search, safe='')}&tag={quote(tag, safe='')}&sort={quote(sort, safe='')}{extra_qs}'>"
            + html.escape(tr('Toutes les annonces', 'All listings')) + "</a>"
            if mine else
            f"<a class='chip' href='pb://ads?mine=1&q={quote(search, safe='')}&tag={quote(tag, safe='')}{('&near=1&radius=%g' % radius) if near else ''}'>"
            + html.escape(tr('Mes annonces', 'My listings')) + "</a>"
        )
        current_url = f"pb://ads?q={quote(search, safe='')}&tag={quote(tag, safe='')}&sort={quote(sort, safe='')}" + extra_qs
        radius_options = []
        for r in (2, 5, 10, 25, 50, 100, 300):
            sel = " selected" if float(r) == radius else ""
            radius_options.append(f"<option value='{r}'{sel}>{nl.format_distance(r, lang)}</option>")

        # --- Cartes ---
        cards = []
        for it in items:
            pk = str(it.get('pubkey') or '').strip().lower()
            own = bool(my_pub) and pk == my_pub
            title = str(it.get('title') or '').strip() or tr('Sans titre', 'Untitled')
            summary = str(it.get('summary') or '').strip()
            content = str(it.get('content') or '').strip()
            location = str(it.get('location') or '').strip()
            price_txt = nl.format_price(it, lang)
            sold = str(it.get('status') or '') == 'sold'
            imgs = [im for im in (it.get('images') or []) if str(im.get('url') or '').startswith(('https://', 'http://'))]
            thumb = str(imgs[0].get('url') or '') if imgs else ''
            media = (
                f"<img class='ad-thumb' src='{html.escape(thumb, quote=True)}' loading='lazy' alt=''>"
                if thumb else ""
            )
            media_html = f"<div class='ad-media'>{media}</div>" if media else ""
            title_prefix = '' if thumb else '🏷️ '
            if not summary:
                plain = ' '.join(content.split())
                summary = (plain[:180] + '…') if len(plain) > 180 else plain
            meta_bits = []
            dist_km = it.get('_dist_km')
            if dist_km is not None:
                d_txt = nl.format_distance(dist_km, lang)
                if it.get('_dist_approx'):
                    d_txt = "≈ " + d_txt
                meta_bits.append("📏 " + html.escape(d_txt))
            if location:
                meta_bits.append("📍 " + html.escape(location))
            meta_bits.append("🕒 " + html.escape(fmt_when(it.get('created_at'))))
            meta_bits.append(html.escape(author_name(pk)))
            cached_score = (scores.get(pk) or {}).get('score')
            if cached_score is not None:
                meta_bits.append(
                    f"<span title='{html.escape(tr('Score de confiance local', 'Local trust score'))}'>⭐ {int(cached_score)}/100</span>"
                )
            cat_links = " ".join(
                f"<a class='ad-tag' href='pb://ads?tag={quote(str(c), safe='')}'>{html.escape(str(c))}</a>"
                for c in (it.get('categories') or [])[:5]
            )
            extra_imgs = ""
            if len(imgs) > 1:
                extra_imgs = "<div class='ad-gallery'>" + "".join(
                    f"<img src='{html.escape(str(im.get('url')), quote=True)}' loading='lazy' alt=''>"
                    for im in imgs[1:6]
                ) + "</div>"
            detail = ""
            if content or extra_imgs or cat_links:
                detail = (
                    "<details class='ad-details'>"
                    f"<summary>{html.escape(tr('Détails', 'Details'))}</summary>"
                    f"<div class='ad-content'>{self._linkify_text(content, tag_base='pb://ads?tag=')}</div>"
                    f"{extra_imgs}"
                    + (f"<div class='ad-tags'>{cat_links}</div>" if cat_links else "")
                    + "</details>"
                )
            dm_href = "pb://dm?peer=" + quote(pk, safe='')
            own_actions = ""
            if own:
                qs_base = f"&d={quote(str(it.get('d') or ''), safe='')}&q={quote(search, safe='')}&tag={quote(tag, safe='')}&sort={quote(sort, safe='')}"
                if sold:
                    own_actions += f"<a class='mini-btn' href='pb://action/ads-status?status=active{qs_base}'>{html.escape(tr('Réactiver', 'Reactivate'))}</a>"
                else:
                    own_actions += f"<a class='mini-btn' href='pb://action/ads-status?status=sold{qs_base}'>{html.escape(tr('Marquer vendue', 'Mark as sold'))}</a>"
                own_actions += f"<a class='mini-btn danger' href='pb://action/ads-delete?d={quote(str(it.get('d') or ''), safe='')}&q={quote(search, safe='')}&tag={quote(tag, safe='')}&sort={quote(sort, safe='')}'>{html.escape(tr('Supprimer', 'Delete'))}</a>"
            badge = f"<span class='ad-sold'>{html.escape(tr('Vendue', 'Sold'))}</span>" if sold else ""
            price_html = f"<span class='ad-price'>{html.escape(price_txt)}</span>" if price_txt else f"<span class='ad-price muted'>{html.escape(tr('Prix libre', 'No price'))}</span>"
            cards.append(
                "<article class='ad-card'>"
                f"{media_html}"
                "<div class='ad-body'>"
                f"<div class='ad-head'>{price_html}{badge}</div>"
                f"<h3 class='ad-title'>{title_prefix}{html.escape(title)}</h3>"
                f"<div class='ad-meta'>{' · '.join(meta_bits)}</div>"
                + (f"<p class='ad-summary'>{html.escape(summary)}</p>" if summary else "")
                + detail +
                f"<div class='ad-actions'><a class='mini-btn' href='{dm_href}'>{html.escape(tr('Contacter', 'Contact'))}</a>"
                + (f"<a class='mini-btn' href='pb://action/zap?peer={quote(pk, safe='')}' title='{html.escape(ads_lud16.get(pk) or '', quote=True)}'>⚡ {html.escape(tr('Zapper', 'Zap'))}</a>" if (not own and ads_lud16.get(pk)) else "")
                + (f"<a class='mini-btn' href='pb://feed?mode=forums&reply_to={quote(str(it.get('id') or ''), safe='')}&reply_pubkey={quote(pk, safe='')}&root_id={quote(str(it.get('id') or ''), safe='')}'>{html.escape(tr('Répondre', 'Reply'))}</a>" if it.get('id') else "")
                + f"<a class='mini-btn' href='pb://action/contact-edit?pubkey={quote(pk, safe='')}' title='{html.escape(tr('Ajouter aux contacts', 'Add to contacts'), quote=True)}'>＋👤</a>"
                f"{own_actions}</div>"
                "</div></article>"
            )
        if cards:
            grid_html = "<div class='ad-grid'>" + "".join(cards) + "</div>"
        else:
            sync_href = (
                f"pb://ads?refresh=1&q={quote(search, safe='')}&tag={quote(tag, safe='')}"
                f"&sort={quote(sort, safe='')}{extra_qs}"
            )
            buttons = []
            if near:
                empty_txt = tr(
                    f"Aucune annonce à moins de {nl.format_distance(radius, lang)} de votre position"
                    + (f" ({my_place})" if my_place else "")
                    + ". Les annonces publiées ici sont peut-être plus loin, ou pas encore "
                      "synchronisées depuis les relais.",
                    f"No listings within {nl.format_distance(radius, lang)} of your position"
                    + (f" ({my_place})" if my_place else "")
                    + ". Listings here may be farther away, or not synced from relays yet.",
                )
                if radius < 300:
                    buttons.append(
                        f"<a class='btn primary' href='pb://ads?near=1&sort=distance&radius=300"
                        f"&q={quote(search, safe='')}&tag={quote(tag, safe='')}&refresh=1'>"
                        + html.escape(tr('Élargir à 300 km et synchroniser', 'Widen to 300 km and sync')) + "</a>"
                    )
                buttons.append(
                    f"<a class='btn' href='pb://ads?q={quote(search, safe='')}&tag={quote(tag, safe='')}'>"
                    + html.escape(tr('Voir toutes les annonces', 'See all listings')) + "</a>"
                )
                buttons.append(
                    f"<a class='btn' href='{sync_href}'>"
                    + html.escape(tr('🌐 Synchroniser à nouveau', '🌐 Sync again')) + "</a>"
                )
            elif search or tag or mine or author_filter:
                empty_txt = tr(
                    "Aucune annonce ne correspond à cette recherche. Le filtre s’applique "
                    "aux annonces déjà chargées : élargissez les critères ou synchronisez les relais.",
                    "No listing matches this search. The filter applies to already loaded "
                    "listings: widen the criteria or sync relays.",
                )
                buttons.append(
                    f"<a class='btn primary' href='pb://ads'>" + html.escape(tr('Effacer les filtres', 'Clear filters')) + "</a>"
                )
                buttons.append(
                    f"<a class='btn' href='{sync_href}'>" + html.escape(tr('🌐 Synchroniser', '🌐 Sync')) + "</a>"
                )
            else:
                empty_txt = tr(
                    "Aucune annonce en cache pour l’instant. Cliquez sur « Synchroniser » pour "
                    "interroger les relais Nostr (kind 30402).",
                    "No listings cached yet. Click “Sync” to query Nostr relays (kind 30402).",
                )
                buttons.append(
                    f"<a class='btn primary' href='pb://ads?refresh=1'>"
                    + html.escape(tr('🌐 Synchroniser les annonces', '🌐 Sync listings')) + "</a>"
                )
            grid_html = (
                "<div class='box ad-empty'>"
                f"<p class='note'>{html.escape(empty_txt)}</p>"
                "<div class='ad-empty-actions'>" + "".join(buttons) + "</div>"
                "</div>"
            )
        # Sans résultat, on remonte le message (et ses actions) au-dessus du
        # formulaire de publication, sinon il passe inaperçu.
        empty_top = '' if cards else grid_html
        if not cards:
            grid_html = ''

        # --- Formulaire de publication ---
        currency_opts = "<option value=''>—</option>" + "".join(
            f"<option value='{c}'" + (" selected" if c == 'EUR' else "") + f">{c}</option>"
            for c in nl.CURRENCIES
        )
        freq_labels = {
            '': tr('Paiement unique', 'One-time'),
            'hour': tr('Par heure', 'Per hour'),
            'day': tr('Par jour', 'Per day'),
            'week': tr('Par semaine', 'Per week'),
            'month': tr('Par mois', 'Per month'),
            'year': tr('Par an', 'Per year'),
        }
        freq_opts = "".join(f"<option value='{v}'>{html.escape(lbl)}</option>" for v, lbl in freq_labels.items())

        intro = tr(
            "Petites annonces publiques sur Nostr (NIP-99, kind 30402). Publier est explicite : rien ne part sans clic. Le cache reste local.",
            "Public classifieds on Nostr (NIP-99, kind 30402). Publishing is explicit: nothing leaves without a click. Cache stays local."
        )
        title = tr("Petites annonces", "Classifieds")

        ident_hint = ''
        if not my_pub:
            ident_hint = (
                f"<p class='notice err'>{html.escape(tr('Aucune identité Nostr active : créez-en une sur ', 'No active Nostr identity: create one on '))}"
                "<a href='pb://zaps'>pb://zaps</a>.</p>"
            )

        css = """
.ad-toolbar{display:flex;gap:8px;flex-wrap:wrap;align-items:end}
.ad-toolbar .f{flex:1 1 160px;min-width:140px}
.ad-toolbar label{margin:0 0 4px}
.ad-toolbar input[type=text],.ad-toolbar select{margin:0}
.chip{display:inline-block;padding:6px 10px;border-radius:999px;border:1px solid var(--border);background:var(--surface2);color:var(--text);text-decoration:none;font-size:12px}
.chip:hover{border-color:var(--accent)}
.ad-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:14px}
.ad-card{display:flex;flex-direction:column;background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);overflow:hidden;box-shadow:var(--shadow)}
.ad-media{aspect-ratio:4/3;background:var(--surface2);display:flex;align-items:center;justify-content:center;border-bottom:1px solid var(--border)}
.ad-thumb{width:100%;height:100%;object-fit:cover;display:block}
.ad-thumb-empty{font-size:42px;opacity:.55}
.ad-body{padding:12px;display:flex;flex-direction:column;gap:6px;flex:1}
.ad-head{display:flex;align-items:center;justify-content:space-between;gap:8px}
.ad-price{font-weight:800;font-size:18px;color:var(--accent)}
.ad-price.muted{font-weight:500;font-size:13px;color:var(--muted)}
.ad-sold{font-size:11px;font-weight:700;padding:3px 8px;border-radius:999px;background:var(--surface2);border:1px solid var(--danger);color:var(--danger)}
.ad-title{margin:0;font-size:16px;line-height:1.3;word-break:break-word}
.ad-meta{font-size:11px;color:var(--muted);word-break:break-word}
.ad-summary{margin:0;font-size:13px;color:var(--text);word-break:break-word}
.ad-details{margin-top:2px;font-size:13px}
.ad-details summary{cursor:pointer;color:var(--muted)}
.ad-content{margin-top:8px;white-space:pre-wrap;word-break:break-word}
.ad-content a{color:var(--accent)}
.ad-gallery{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px}
.ad-gallery img{width:72px;height:72px;object-fit:cover;border-radius:8px;border:1px solid var(--border)}
.ad-tags{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px}
.ad-tag{font-size:11px;padding:3px 8px;border-radius:999px;background:var(--surface2);border:1px solid var(--border);color:var(--muted);text-decoration:none}
.ad-actions{display:flex;gap:6px;flex-wrap:wrap;margin-top:auto;padding-top:8px}
.mini-btn{display:inline-block;padding:5px 9px;border-radius:8px;border:1px solid var(--border);background:var(--surface2);color:var(--text);text-decoration:none;font-size:12px;line-height:1.4}
.mini-btn:hover{border-color:var(--accent);text-decoration:none}
.mini-btn.danger{color:var(--danger)}
.notice{padding:10px 12px;border-radius:10px;margin:10px 0;background:var(--surface2);border:1px solid var(--border)}
.notice.err{border-color:var(--danger)}
.notice.ok{border-color:#6a6}
.ad-form .row{display:flex;gap:10px;flex-wrap:wrap}
.ad-form .row>div{flex:1 1 150px}
.ad-form input[type=text],.ad-form select,.ad-form textarea{width:100%;box-sizing:border-box;padding:10px 12px;border-radius:10px;border:1px solid var(--border);background:var(--bg);color:var(--text)}
.ad-form textarea{min-height:130px;resize:vertical}
.ad-form .btn{display:inline-block;padding:10px 14px;border-radius:10px;border:1px solid var(--accent);background:var(--accent);color:var(--accent-text);text-decoration:none;font-weight:700;cursor:pointer}
.ad-empty-actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}
.btn{display:inline-block;padding:9px 14px;border-radius:10px;border:1px solid var(--border);background:var(--surface2);color:var(--text);text-decoration:none;font-weight:600;font-size:13px}
.btn:hover{border-color:var(--accent);text-decoration:none}
.btn.primary{background:var(--accent);color:var(--accent-text);border-color:var(--accent)}
.ad-count{font-size:12px;color:var(--muted);margin:4px 0 10px}
.ad-geo{display:flex;gap:8px;flex-wrap:wrap;align-items:end;margin-top:10px;padding-top:10px;border-top:1px solid var(--border)}
.ad-geo .f{flex:1 1 120px}
.ad-geo input[type=text],.ad-geo select{margin:0}
@media (max-width:700px){.ad-grid{grid-template-columns:1fr}}
"""

        return f"""<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'>
<title>{html.escape(title)}</title>{self._page_style(css)}</head><body><div class='wrap'>
{self._local_nav(lang, 'ads')}
<h1>{html.escape(title)} <span class='note'>NIP-99</span></h1>
<p class='note'>{html.escape(intro)}</p>
{status_html}
{near_banner}
{author_notice}
<div class='box'>
  <div class='ad-toolbar'>
    <form method='GET' action='pb://ads' style='display:contents'>
      {mine_val}
      {near_val}
      {author_val}
      <div class='f'><label for='ads-q'>{html.escape(tr('Rechercher', 'Search'))}</label>
        <input id='ads-q' type='text' name='q' value='{html.escape(search, quote=True)}' placeholder='{html.escape(tr('vélo, appartement, service…', 'bike, flat, service…'), quote=True)}'></div>
      <div class='f'><label for='ads-tag'>{html.escape(tr('Catégorie', 'Category'))}</label>
        <select id='ads-tag' name='tag'>{''.join(tag_options)}</select></div>
      <div class='f'><label for='ads-sort'>{html.escape(tr('Tri', 'Sort'))}</label>
        <select id='ads-sort' name='sort'>{''.join(sort_options)}</select></div>
      <div><button class='chip' type='submit' style='cursor:pointer'>🔎 {html.escape(tr('Filtrer', 'Filter'))}</button></div>
    </form>
    <div style='display:flex;gap:6px;flex-wrap:wrap;align-items:center'>
      {scope_link}
      <form method='GET' action='pb://action/ads-near' style='display:inline-flex;gap:6px;align-items:center;margin:0'>
        <select name='radius' onchange='this.form.submit()' style='width:auto;margin:0' title='{html.escape(tr('Rayon de recherche', 'Search radius'), quote=True)}'>{''.join(radius_options)}</select>
        <button class='chip' type='submit' style='cursor:pointer'>📍 {html.escape(tr('Autour de moi', 'Near me'))}</button>
      </form>
      {weather_near_chip}
      {ip_near_chip}
      <a class='chip' href='pb://feed?mode=ads&compose=1'>➕ {html.escape(tr('Publier une annonce', 'Publish a listing'))}</a>
      <a class='chip' href='pb://ads?refresh=1&q={quote(search, safe='')}&tag={quote(tag, safe='')}&sort={quote(sort, safe='')}{extra_qs}' title='{html.escape(tr('Interroger les relais Nostr (réseau)', 'Query Nostr relays (network)'), quote=True)}'>🌐 {html.escape(tr('Synchroniser', 'Sync'))}</a>
    </div>
  </div>
  <p class='ad-count'>{html.escape(tr('Annonces affichées : ', 'Listings shown: '))}{len(items)}{(' / ' + str(cached_total) + html.escape(tr(' en cache', ' cached'))) if cached_total > len(items) else ''}
    {('· ' + html.escape(tr('triées par distance', 'sorted by distance'))) if near and sort == 'distance' else ''}</p>
  <p class='note' style='margin:0'>{html.escape(tr(
      '« Filtrer » s’applique aux annonces déjà chargées, hors ligne. « Synchroniser » interroge les relais Nostr.',
      '“Filter” applies to already loaded listings, offline. “Sync” queries Nostr relays.'))}</p>
</div>
{empty_top}

<details class='box ad-form' id='ads-compose'{' open' if compose_open else ''}>
  <summary style='cursor:pointer;font-weight:700'>➕ {html.escape(tr('Publier une annonce', 'Publish a listing'))}</summary>
  {ident_hint}
  <form method='GET' action='pb://action/ads-publish' style='margin-top:12px'>
    <label>{html.escape(tr('Titre', 'Title'))} *</label>
    <input type='text' name='title' maxlength='140' required placeholder='{html.escape(tr('Vélo de ville, appartement 2 pièces, cours de maths…', 'City bike, 2-room flat, maths lessons…'), quote=True)}'>
    <div class='row'>
      <div><label>{html.escape(tr('Prix', 'Price'))}</label><input type='text' name='price' inputmode='decimal' placeholder='0'></div>
      <div><label>{html.escape(tr('Devise', 'Currency'))}</label><select name='currency'>{currency_opts}</select></div>
      <div><label>{html.escape(tr('Fréquence', 'Frequency'))}</label><select name='frequency'>{freq_opts}</select></div>
    </div>
    <div class='row'>
      <div><label>{html.escape(tr('Lieu', 'Location'))}</label><input type='text' name='location' placeholder='{html.escape(tr('Vincennes, 94300', 'Paris, FR'), quote=True)}'></div>
      <div><label>{html.escape(tr('Catégories (séparées par des virgules)', 'Categories (comma separated)'))}</label><input type='text' name='categories' placeholder='{html.escape(tr('vélo, sport', 'bike, sports'), quote=True)}'></div>
    </div>
    <div class='ad-geo'>
      <div class='f'>
        <label for='ads-coords'>{html.escape(tr('Position (latitude, longitude)', 'Position (latitude, longitude)'))}</label>
        <input id='ads-coords' type='text' name='coords' value='{html.escape(coords_value, quote=True)}' placeholder='48.8566, 2.3522'>
      </div>
      <div class='f'>
        <label for='ads-geoprec'>{html.escape(tr('Précision publiée', 'Published precision'))}</label>
        <select id='ads-geoprec' name='geo_precision'>{geo_prec_opts}</select>
      </div>
      <div style='flex:0 0 auto;display:flex;gap:6px;flex-wrap:wrap'>
        <a class='chip' href='pb://action/ads-locate?target=compose&mode=geoclue&radius={radius:g}' title='{html.escape(tr('Utiliser la géolocalisation du système', 'Use system geolocation'), quote=True)}'>📍 {html.escape(tr('Ma position', 'My position'))}</a>
        {weather_compose_chip}
        {ip_compose_chip}
      </div>
    </div>
    <p class='note'>{html.escape(tr(
        'La position est arrondie en geohash avant publication : elle n’est jamais envoyée en clair par le navigateur. Choisissez une précision large si vous vendez depuis chez vous. Sources possibles : ville météo (pb://weather), géolocalisation système, ou pays approximatif via IP (service tiers).',
        'Your position is rounded to a geohash before publishing: the browser never sends it raw. Choose a coarse precision if you sell from home. Possible sources: weather city (pb://weather), system geolocation, or approximate country via IP (third party).'))}
      {forget_link}</p>
    <label>{html.escape(tr('Image (URL https, optionnel)', 'Image (https URL, optional)'))}</label>
    <input type='text' name='image' placeholder='https://…'>
    <label>{html.escape(tr('Résumé court', 'Short summary'))}</label>
    <input type='text' name='summary' maxlength='200' placeholder='{html.escape(tr('Une phrase pour donner envie.', 'One sentence to catch interest.'), quote=True)}'>
    <label>{html.escape(tr('Description', 'Description'))} *</label>
    <textarea name='content' required placeholder='{html.escape(tr('État, dimensions, conditions, contact…', 'Condition, size, terms, contact…'), quote=True)}'></textarea>
    <p class='note'>{html.escape(tr('L’annonce est signée par votre identité Nostr active et publiée sur vos relais. Les images distantes sont chargées depuis leur hébergeur.', 'The listing is signed with your active Nostr identity and published to your relays. Remote images load from their host.'))}</p>
    <button class='btn' type='submit'>{html.escape(tr('Publier l’annonce', 'Publish listing'))}</button>
  </form>
</details>

{grid_html}
{self._local_footer(lang)}
</div>
<script>
document.getElementById('ads-tag').addEventListener('change', function(){{ this.form.submit(); }});
document.getElementById('ads-sort').addEventListener('change', function(){{ this.form.submit(); }});
</script>
</body></html>"""

    def render_contacts_page(self, lang: str = "fr", query=None) -> str:
        """Liste de contacts locale : surnom, note libre, score de confiance local."""
        lang = "en" if (lang or self._effective_lang()) == "en" else "fr"
        q = dict(query or {})
        from core import trust
        from core.storage import list_contacts

        def tr(fr, en):
            return i18n_pick(lang, fr, en)

        def short(v, n=20):
            v = str(v or '')
            return v if len(v) <= n else v[:n] + '…'

        show_all = str(q.get('all') or '').strip().lower() in ('1', 'true', 'yes')
        account_val = html.escape(str(q.get('account') or '').strip(), quote=True)
        contacts = []
        try:
            contacts = list_contacts(self.base_dir, limit=500, only_contacts=not show_all)
        except Exception:
            contacts = []
        nostr_contacts = [c for c in contacts if str(c.get('nostr_pubkey') or '').strip()]
        pubkeys = [str(c.get('nostr_pubkey') or '') for c in nostr_contacts]

        scores = {}
        try:
            scores = trust.get_cached_many(self.base_dir, pubkeys)
        except Exception:
            scores = {}
        for c in nostr_contacts:
            pk = str(c.get('nostr_pubkey') or '').lower()
            if pk not in scores:
                try:
                    scores[pk] = trust.compute_local(self.base_dir, pk)
                except Exception:
                    scores[pk] = {'score': 0, 'components': {}, 'stats': {}, 'source': 'local'}

        profiles = {}
        lud16_map = {}
        try:
            from core import nostr_client as nc
            profiles = nc.get_profiles(self.base_dir, pubkeys)
            lud16_map = {pk: nc.get_profile_lud16(self.base_dir, pk) for pk in pubkeys}
        except Exception:
            profiles = {}

        status = (getattr(self, 'nostr_status', {}) or {}).get('contacts') or {}
        msg = str(q.get('msg') or '') or str(status.get('message') or '')
        ok_flag = q.get('ok')
        if ok_flag is None:
            ok_flag = '1' if status.get('ok') else '0'
        status_html = ''
        if msg:
            cls = 'ok' if str(ok_flag) == '1' else 'err'
            status_html = f"<div class='notice {cls}'>{html.escape(msg)}</div>"

        def contact_name(c, pk):
            nm = str(c.get('nickname') or c.get('display_name') or '').strip()
            if nm:
                return nm
            p = profiles.get(pk) or {}
            nm = str(p.get('display_name') or p.get('name') or '').strip()
            if nm:
                return nm
            return short(pk, 16)

        rows = []
        for c in nostr_contacts:
            pk = str(c.get('nostr_pubkey') or '').lower()
            name = contact_name(c, pk)
            note = str(c.get('notes') or '').strip()
            npub = str(c.get('nostr_npub') or '').strip()
            if not npub:
                try:
                    from core.nostr_nip import nip19_encode
                    npub = nip19_encode('npub', bytes.fromhex(pk))
                except Exception:
                    npub = ''
            data = scores.get(pk) or {}
            score = int(data.get('score') or 0)
            comp = data.get('components') or {}
            stats = data.get('stats') or {}
            src = str(data.get('source') or 'local')
            badge_cls = 'ok' if score >= 70 else ('mid' if score >= 40 else 'low')
            comp_txt = " · ".join(
                f"{html.escape(k)} {int(v)}"
                for k, v in (
                    (tr('profil', 'profile'), comp.get('profil', 0)),
                    (tr('ancienneté', 'age'), comp.get('anciennete', 0)),
                    (tr('activité', 'activity'), comp.get('activite', 0)),
                    (tr('engagement', 'engagement'), comp.get('engagement', 0)),
                    (tr('réseau', 'network'), comp.get('reseau', 0)),
                )
            )
            stats_txt = tr(
                f"{int(stats.get('notes') or 0)} publications · {int(stats.get('reactions_received') or 0)} réactions reçues · "
                f"{int(stats.get('listings') or 0)} annonces · {int(stats.get('follows') or 0)} suivis",
                f"{int(stats.get('notes') or 0)} posts · {int(stats.get('reactions_received') or 0)} reactions received · "
                f"{int(stats.get('listings') or 0)} listings · {int(stats.get('follows') or 0)} follows",
            )
            note_html = f"<div class='ct-note'>{html.escape(note)}</div>" if note else (
                f"<div class='ct-note muted'>{html.escape(tr('Aucune note : cliquez sur Modifier pour vous souvenir qui c’est.', 'No note yet: click Edit to remember who this is.'))}</div>"
            )
            _av_html = self._nostr_avatar_html(pk, 88)
            rows.append(
                "<div class='ct-card'>"
                + _av_html +
                "<div class='ct-main'>"
                f"<div class='ct-head'><strong>{html.escape(name)}</strong>"
                f"<span class='ct-score {badge_cls}' title='{html.escape(tr('Score de confiance local', 'Local trust score'))}'>{score}/100 · {html.escape(trust.label_for(score, lang))}</span></div>"
                f"{note_html}"
                f"<div class='ct-meta'><code>{html.escape(short(npub, 26))}</code> · {html.escape(str(c.get('source') or 'nostr'))}"
                f" · {html.escape(str(c.get('last_seen_at') or '')[:10])}</div>"
                "<div class='ct-actions'>"
                f"<a class='mini-btn' href='pb://action/contact-edit?pubkey={quote(pk, safe='')}'>{html.escape(tr('Modifier', 'Edit'))}</a>"
                f"<a class='mini-btn' href='pb://dm?peer={quote(pk, safe='')}'>{html.escape(tr('Message', 'Message'))}</a>"
                f"<a class='mini-btn' href='pb://contacts?qr={quote(pk, safe='')}'>{html.escape(tr('Adresse et QR', 'Address and QR'))}</a>"
                + (f"<a class='mini-btn' href='pb://action/dm-zap?peer={quote(pk, safe='')}' title='{html.escape(lud16_map.get(pk) or '', quote=True)}'>{html.escape(tr('⚡ Zapper', '⚡ Zap'))}</a>" if lud16_map.get(pk) else "")
                + f"<a class='mini-btn' href='pb://ads?author={quote(pk, safe='')}'>{html.escape(tr('Annonces', 'Listings'))}</a>"
                f"<a class='mini-btn' href='pb://action/trust-refresh?pubkey={quote(pk, safe='')}'>{html.escape(tr('↻ Score', '↻ Score'))}</a>"
                f"<a class='mini-btn danger' href='pb://action/contact-delete?pubkey={quote(pk, safe='')}'>{html.escape(tr('Supprimer', 'Delete'))}</a>"
                "</div>"
                f"<details class='ct-details'><summary>{html.escape(tr('Détail du score', 'Score breakdown'))}</summary>"
                f"<div>{comp_txt}</div><div class='note'>{html.escape(stats_txt)}</div>"
                f"<div class='note'>{html.escape(tr('Source : ', 'Source: '))}{html.escape(src)}</div></details>"
                "</div></div>"
            )
        if rows:
            list_html = "<div class='ct-list'>" + "".join(rows) + "</div>"
        else:
            list_html = (
                "<div class='box'><p class='note'>"
                + html.escape(tr(
                    "Aucun contact pour l’instant. Ajoutez un compte avec son npub, ou cliquez sur ＋👤 depuis une annonce.",
                    "No contacts yet. Add an account with its npub, or click ＋👤 from a listing.",
                ))
                + "</p></div>"
            )

        css = """
.ct-list{display:flex;flex-direction:column;gap:10px}
.ct-card{display:flex;gap:12px;padding:12px;background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);box-shadow:var(--shadow)}
.ct-avatar{width:88px;height:88px;border-radius:12px;border:1px solid var(--border);background:var(--surface2);flex:0 0 auto;object-fit:cover}
.ct-avatar-ph{display:flex;align-items:center;justify-content:center;font-size:20px}
.ct-main{flex:1;min-width:0}
.ct-head{display:flex;align-items:center;gap:8px;justify-content:space-between;flex-wrap:wrap}
.ct-note{font-size:13px;margin-top:4px;white-space:pre-wrap;word-break:break-word}
.ct-note.muted{color:var(--muted)}
.ct-meta{font-size:11px;color:var(--muted);margin-top:4px;word-break:break-all}
.ct-actions{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px}
.ct-score{font-size:11px;font-weight:700;padding:3px 8px;border-radius:999px;border:1px solid var(--border);background:var(--surface2)}
.ct-score.ok{border-color:#6a6;color:#3a7d3a}
.ct-score.mid{border-color:#c9a227;color:#8a6d0b}
.ct-score.low{border-color:var(--danger);color:var(--danger)}
.ct-details{margin-top:6px;font-size:12px;color:var(--muted)}
.ct-details summary{cursor:pointer}
.ct-form .row{display:flex;gap:10px;flex-wrap:wrap}
.ct-form .row>div{flex:1 1 160px}
.ct-form input[type=text],.ct-form textarea{width:100%;box-sizing:border-box;padding:10px 12px;border-radius:10px;border:1px solid var(--border);background:var(--bg);color:var(--text)}
.ct-form textarea{min-height:80px;resize:vertical}
.ct-form .btn{display:inline-block;padding:10px 14px;border-radius:10px;border:1px solid var(--accent);background:var(--accent);color:var(--accent-text);text-decoration:none;font-weight:700;cursor:pointer}
.notice{padding:10px 12px;border-radius:10px;margin:10px 0;background:var(--surface2);border:1px solid var(--border)}
.notice.err{border-color:var(--danger)}
.notice.ok{border-color:#6a6}
.mini-btn{display:inline-block;padding:5px 9px;border-radius:8px;border:1px solid var(--border);background:var(--surface2);color:var(--text);text-decoration:none;font-size:12px}
.mini-btn.danger{color:var(--danger)}
"""

        title = tr("Contacts", "Contacts")
        return f"""<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'>
<title>{html.escape(title)}</title>{self._page_style(css)}</head><body><div class='wrap'>
{self._local_nav(lang, 'contacts')}
<h1>{html.escape(title)}</h1>
<p class='note'>{html.escape(tr(
    "Votre liste de contacts reste locale. La note libre vous rappelle qui est la personne. Le score de confiance est une heuristique locale calculée à partir de données publiques (profil, publications, réactions, annonces, suivis).",
    "Your contact list stays local. The free-form note reminds you who the person is. The trust score is a local heuristic computed from public data (profile, posts, reactions, listings, follows).",
))}</p>
{status_html}
{self.contact_address_html(q['qr']) if q.get('qr') else ''}
{self.my_addresses_html()}
<p class='note'>{html.escape(tr(
    'Vos contacts sont ceux que vous avez ajoutés ou modifiés. Les profils simplement rencontrés sur Nostr (forums, messages privés, annonces) sont mis en cache mais ne figurent pas ici.',
    'Your contacts are the ones you added or edited. Profiles merely seen on Nostr (forums, DMs, listings) are cached but are not listed here.',
))} {('<a href="pb://contacts">' + html.escape(tr('Voir seulement mes contacts', 'Show only my contacts')) + '</a>') if show_all else ('<a href="pb://contacts?all=1">' + html.escape(tr('Voir aussi les profils rencontrés', 'Also show seen profiles')) + '</a>')}</p>
<div class='box ct-form' id='ajouter'>
<h2>{html.escape(tr('Ajouter un contact', 'Add a contact'))}</h2>
<p>{html.escape(tr('Vous avez reçu un message avec une adresse ? Copiez-le en entier, puis :', 'Did you receive a message with an address? Copy all of it, then:'))} {self.paste_button('contacts', 'btn')}</p>
<form method='GET' action='pb://action/contact-add'>
  <div class='row'>
    <div><label>{html.escape(tr('Compte (npub, nprofile ou hex)', 'Account (npub, nprofile or hex)'))}</label>
      <input type='text' name='account' value='{account_val}' placeholder='npub1…'>
      <a class='mini-btn' style='margin-top:6px;display:{'none' if sys.platform == 'darwin' else 'inline-block'}' href='pb://action/contact-scan-qr'>📷 {html.escape(tr('Lire un QR (image)', 'Read a QR (image)'))}</a>
      <div class='note'>{html.escape(tr('Choisissez une capture d’écran ou une photo contenant le QR code du contact (npub).', 'Pick a screenshot or photo containing the contact QR code (npub).'))}</div>
    </div>
    <div><label>{html.escape(tr('Pseudo local (optionnel)', 'Local nickname (optional)'))}</label><input type='text' name='pseudo' placeholder='Marcel'></div>
  </div>
  <p class='note'>{html.escape(tr('Le pseudo public est celui que le contact a publié sur Nostr. Ce champ est votre étiquette locale, visible seulement par vous. Laissez-le vide pour afficher le pseudo public.', 'The public nickname is the one the contact published on Nostr. This field is your local label, visible only to you. Leave it empty to show the public nickname.'))}</p>
  <div class='row'>
    <div><label>{html.escape(tr('Prénom (optionnel)', 'First name (optional)'))}</label><input type='text' name='first_name' placeholder='Marcel'></div>
    <div><label>{html.escape(tr('Nom (optionnel)', 'Last name (optional)'))}</label><input type='text' name='last_name' placeholder='Dupont'></div>
  </div>
  <label>{html.escape(tr('Note libre (pour vous souvenir)', 'Free note (to remember)'))}</label>
  <textarea name='note' placeholder='{html.escape(tr('Rencontré à la brocante, vend des vélos, à rappeler en septembre…', 'Met at the flea market, sells bikes, follow up in September…'), quote=True)}'></textarea>
  <div style='margin-top:10px'><button class='btn' type='submit'>{html.escape(tr('Ajouter', 'Add'))}</button></div>
</form>
</div>
<h2>{html.escape(tr('Liste', 'List'))} <span class='note'>({len(nostr_contacts)})</span></h2>
{list_html}
{self._local_footer(lang)}
</div></body></html>"""

    def render_about_page(self, lang: str = "fr", credits: bool = False, company: bool = False) -> str:
        lang = "en" if lang == "en" else "fr"
        common_style = self._page_style()
        from core.credits import html_box
        from core import company as firm
        credits_box = firm.html_box(lang) + html_box(lang)
        go = "<script>document.getElementById('credits').scrollIntoView();</script>" if credits else ""
        if company:
            go = "<script>document.getElementById('entreprise').scrollIntoView();</script>"
        if lang == "en":
            body = f"""<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'>
<title>About Private Browser</title>{common_style}</head><body><div class='wrap'>
<p class='lang'><a href='pb://about?lang=fr'>Français</a> <a href='pb://about?lang=en'>English</a></p>
""" + self._local_nav(lang, 'about') + _about_logo_h1() + """
<p class='note'>Version """ + APP_VERSION + """ (beta) · <a href='https://github.com/netvincennes/proappli_browser/issues/new/choose'>Report a bug</a> · <a href='https://github.com/netvincennes/proappli_browser/security/advisories/new'>Report a security issue (private)</a></p>
<p class='note'>A simple, local-first, privacy-oriented web browser — no account, no telemetry.</p>

<div class='box'><h2>Spirit</h2>
<ul>
<li><strong>Privacy by default</strong>: no account, no telemetry, no tracking by the browser itself.</li>
<li><strong>Local-first</strong>: settings, favorites, history, contacts and caches stay on your device.</li>
<li><strong>Simple and understandable</strong>: clear controls, no dark patterns, the user stays in control.</li>
<li><strong>Pragmatic</strong>: the system web engine (WebKitGTK) plus protection and tooling layers around it.</li>
</ul></div>

<div class='box'><h2>Current features</h2>
<h3>Browsing and protection</h3>
<ul>
<li>Tabs and private tabs; Tabs/Favorites sidebar with a close cross per tab and a larger + button.</li>
<li>Ad/tracker blocking: local block/allow lists, WebKit content filters, Standard/Strict/Off levels.</li>
<li>HTTPS-only, tracking-parameter cleaning (utm, fbclid, gclid…), configurable AdGuard DoH resolver.</li>
<li>Favorites, local history, JSON export/import, global or per-site cleanup, clear on exit.</li>
<li>Optional alternative frontends (YouTube/Piped, Reddit/Redlib, X/Nitter…).</li>
</ul>
<h3>Local pages (pb://)</h3>
<ul>
<li><code>pb://home</code> home and favorites; <code>pb://news</code> RSS feeds and public Telegram channels.</li>
<li><code>pb://weather</code> Open-Meteo weather on demand (chosen city, local cache).</li>
<li>AI notebook (Ctrl+Shift+I, left sidebar): questions about the page or a project with exact passages, summaries, quizzes, podcast; everything stays on the computer.</li>
<li><code>pb://files</code> your files folder: links, projects, books, images; search and questions to the local AI.</li>
<li><code>pb://books</code> find, store, read, listen to and print free books (EPUB, TXT, HTML).</li>
<li><code>pb://music</code> web radios; <code>pb://play</code> local and web games.</li>
<li><code>pb://mail</code> local-first IMAP/SMTP client, connection on demand, sanitized HTML.</li>
<li><code>pb://tv</code> live TV by country, programme, your own IPTV streams.</li>
<li><code>pb://videos</code> multi-source search (YouTube, CrowdBunker, Odysee, PeerTube) and channel subscriptions.</li>
</ul>
<h3>Nostr and Lightning</h3>
<ul>
<li>Local identities, NIP-07 (<code>window.nostr</code>), private messages NIP-04 / NIP-44 / NIP-17.</li>
<li>Public forums (kind 1), saved channels and followed accounts.</li>
<li>Unified public feed (<code>pb://feed</code>): notes, reposts, <strong>NIP-23</strong> articles and listings; follow accounts you like to build your own feed.</li>
<li><strong>NIP-99</strong> classified listings (kind 30402): price, categories, sold status, images, deletion.</li>
<li>Proximity search: position from your weather city, GeoClue, or approximate country via IP (with consent); distances computed offline.</li>
<li>Lightning zaps via a <code>lud16</code> address (e.g. Blink) and kind 0 profile publishing.</li>
<li>Local contacts with free-form notes and a local trust score computed from public data.</li>
</ul>
</div>

<div class='box'><h2>Recent additions</h2>
<ul>
<li>Nostr listings with geolocation and “Near me” search (2–300 km).</li>
<li>Contacts: free-form “who is this” note + detailed local trust score (profile, age, activity, engagement, network).</li>
<li>Videos: channel subscriptions and multi-source player.</li>
<li>Public “Discover / Following” feed with subscriptions shared between the feed and forums.</li>
<li>Sidebar: close a tab from its cross, Delete key, larger + button.</li>
</ul></div>

<div class='box'><h2>What can leave your device</h2>
<p class='note'>The browser sends nothing “on its own”: each network call matches an action or a page you open.</p>
<ul>
<li><strong>Weather</strong>: Open-Meteo, only when you display a city.</li>
<li><strong>Feeds and radios</strong>: the addresses you added.</li>
<li><strong>Nostr</strong>: the configured relays, to read and publish (notes, messages, listings).</li>
<li><strong>IP geolocation</strong>: ipwho.is then ipinfo.io, only after your explicit consent.</li>
<li><strong>Mail</strong>: your IMAP/SMTP server, on demand.</li>
<li><strong>Videos</strong>: the platforms queried when you search or play.</li>
<li><strong>GeoClue</strong>: the system’s local geolocation service, with no network call of its own.</li>
</ul></div>

<div class='box warn'><h2>Limits (important)</h2>
<ul>
<li><strong>Not anonymity</strong>: this browser blocks, cleans and compartmentalizes; it does not make you anonymous against advanced tracking or fingerprinting.</li>
<li><strong>System engine</strong>: security depends on the installed WebKitGTK version.</li>
<li><strong>DNS</strong>: the DoH resolver exists in the core, but WebKit may still use the system DNS.</li>
<li><strong>Blocking</strong>: domain rules for now, not full cosmetic filtering (EasyList).</li>
<li><strong>Nostr</strong>: local NIP-07 without fine per-site permissions; no background sync.</li>
<li><strong>Geolocation</strong>: GeoClue needs a position provider; IP-based position is approximate (country/region).</li>
<li><strong>Trust score</strong>: a local, indicative heuristic — not a global reputation or a guarantee.</li>
<li><strong>I2P</strong>: local preparation only, no router/proxy wired into WebKit.</li>
</ul></div>

<div class='box'><h2>Project / integrations</h2>
<p>Open-source project by <strong>Espace Informatique de Vincennes</strong>, within the <strong>proappli.com</strong> ecosystem (local, simple, privacy-respecting tools).</p>
<p>Planned or possible integrations: <strong>KeePassXC</strong>, independent <strong>ProAppli Search</strong> engine (<code>proappli.com/websearch.php</code>), Franco-Swiss sovereign cloud, <strong>ProAppli Talk</strong> (local-AI assistant), <strong>ProAppli Office</strong>, and later optional <strong>I2P</strong> access in an isolated profile.</p>
<p>Source code: <a href='https://github.com/netvincennes/proappli_browser'>github.com/netvincennes/proappli_browser</a> · Ecosystem: <a href='https://proappli.com'>proappli.com</a> · <a href='pb://donate'>Support the project</a> · <a href='https://github.com/netvincennes/proappli_browser/issues/new/choose'>Report a bug</a></p>
<p class='note'>Page updated in December 2026. The project favors local control, open formats, and features a solo developer can maintain safely.</p>
</div>

""" + credits_box + self._local_footer(lang) + """
</div>""" + go + """</body></html>"""
        else:
            body = f"""<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'>
<title>À propos de Private Browser</title>{common_style}</head><body><div class='wrap'>
<p class='lang'><a href='pb://about?lang=fr'>Français</a> <a href='pb://about?lang=en'>English</a></p>
""" + self._local_nav(lang, 'about') + _about_logo_h1() + """
<p class='note'>Version """ + APP_VERSION + """ (bêta) · <a href='https://github.com/netvincennes/proappli_browser/issues/new/choose'>Signaler un bug</a> · <a href='https://github.com/netvincennes/proappli_browser/security/advisories/new'>Signaler une faille (privé)</a></p>
<p class='note'>Un navigateur web simple, local d’abord, orienté vie privée — sans compte, sans télémétrie.</p>

<div class='box'><h2>Esprit</h2>
<ul>
<li><strong>Vie privée par défaut</strong> : pas de compte, pas de télémétrie, pas de pistage par le navigateur.</li>
<li><strong>Local d’abord</strong> : réglages, favoris, historique, contacts et caches restent sur votre appareil.</li>
<li><strong>Simple et compréhensible</strong> : contrôles clairs, pas de pièges, l’utilisateur garde la main.</li>
<li><strong>Pragmatique</strong> : moteur web du système (WebKitGTK) + couches de protection et d’outils autour.</li>
</ul></div>

<div class='box'><h2>Fonctionnalités actuelles</h2>
<h3>Navigation et protection</h3>
<ul>
<li>Onglets et onglets privés ; barre latérale Onglets/Favoris avec croix de fermeture par onglet et bouton + agrandi.</li>
<li>Blocage pubs/traceurs : listes noires/blanches locales, filtres de contenu WebKit, niveaux Standard/Strict/Off.</li>
<li>HTTPS-only, nettoyage des paramètres de pistage (utm, fbclid, gclid…), résolveur DoH AdGuard configurable.</li>
<li>Favoris, historique local, export/import JSON, nettoyage global ou par site, effacement à la fermeture.</li>
<li>Frontends alternatifs optionnels (YouTube/Piped, Reddit/Redlib, X/Nitter…).</li>
</ul>
<h3>Pages locales (pb://)</h3>
<ul>
<li><code>pb://home</code> accueil et favoris ; <code>pb://news</code> flux RSS et chaînes Telegram publiques.</li>
<li><code>pb://weather</code> météo Open-Meteo à la demande (ville choisie, cache local).</li>
<li>Carnet IA (Ctrl+Maj+I, barre de gauche) : questions sur la page ou un projet avec les passages exacts, résumés, quiz, podcast ; tout reste sur l’ordinateur.</li>
<li><code>pb://files</code> votre dossier : liens, projets, livres, images ; recherche et questions à l’IA locale.</li>
<li><code>pb://books</code> chercher, ranger, lire, écouter et imprimer des livres libres (EPUB, TXT, HTML).</li>
<li><code>pb://music</code> webradios ; <code>pb://play</code> jeux locaux et web.</li>
<li><code>pb://mail</code> client IMAP/SMTP local-first, connexion à la demande, HTML assaini.</li>
<li><code>pb://tv</code> TV en direct par pays, programme, vos propres flux IPTV.</li>
<li><code>pb://videos</code> recherche multi-sources (YouTube, CrowdBunker, Odysee, PeerTube) et abonnements de chaînes.</li>
</ul>
<h3>Nostr et Lightning</h3>
<ul>
<li>Identités locales, NIP-07 (<code>window.nostr</code>), messages privés NIP-04 / NIP-44 / NIP-17.</li>
<li>Forums publics (kind 1), canaux enregistrés et comptes suivis.</li>
<li>Fil public unifié (<code>pb://feed</code>) : notes, republications, articles <strong>NIP-23</strong> et annonces ; suivez les comptes qui vous intéressent pour composer votre fil.</li>
<li>Petites annonces <strong>NIP-99</strong> (kind 30402) : prix, catégories, statut vendu, images, suppression.</li>
<li>Recherche par proximité : position issue de votre ville météo, de GeoClue, ou du pays approximatif par IP (avec consentement) ; distances calculées hors ligne.</li>
<li>Zaps Lightning via une adresse <code>lud16</code> (ex. Blink) et publication du profil kind 0.</li>
<li>Contacts locaux avec surnom et note libre, plus un score de confiance local calculé depuis les données publiques.</li>
</ul>
</div>

<div class='box'><h2>Nouveautés récentes</h2>
<ul>
<li>Annonces Nostr avec géolocalisation et recherche « Autour de moi » (2–300 km).</li>
<li>Contacts : note libre « qui c’est » + score de confiance détaillé (profil, ancienneté, activité, engagement, réseau).</li>
<li>Vidéos : abonnements de chaînes et lecteur multi-sources.</li>
<li>Fil public « Découvrir / Suivis » avec abonnements partagés entre le fil et les forums.</li>
<li>Barre latérale : fermeture d’un onglet par sa croix, touche Suppr, bouton + agrandi.</li>
</ul></div>

<div class='box'><h2>Ce qui peut sortir de l’appareil</h2>
<p class='note'>Le navigateur n’envoie rien « pour lui-même » : chaque appel réseau correspond à une action ou à une page que vous ouvrez.</p>
<ul>
<li><strong>Météo</strong> : Open-Meteo, uniquement quand vous affichez une ville.</li>
<li><strong>Flux et radios</strong> : les adresses que vous avez ajoutées.</li>
<li><strong>Nostr</strong> : les relais configurés, pour lire et publier (notes, messages, annonces).</li>
<li><strong>Géolocalisation par IP</strong> : ipwho.is puis ipinfo.io, uniquement après votre accord explicite.</li>
<li><strong>Mail</strong> : votre serveur IMAP/SMTP, à la demande.</li>
<li><strong>Vidéos</strong> : les plateformes interrogées quand vous lancez une recherche ou une lecture.</li>
<li><strong>GeoClue</strong> : service de géolocalisation local du système, sans appel réseau propre au navigateur.</li>
</ul></div>

<div class='box warn'><h2>Limites (importantes)</h2>
<ul>
<li><strong>Pas d’anonymat</strong> : ce navigateur bloque, nettoie et cloisonne ; il ne rend pas anonyme face au pistage avancé ou au fingerprinting.</li>
<li><strong>Moteur système</strong> : la sécurité dépend de la version de WebKitGTK installée.</li>
<li><strong>DNS</strong> : le résolveur DoH existe côté cœur, mais WebKit peut encore utiliser le DNS du système.</li>
<li><strong>Blocage</strong> : règles par domaine, pas encore de filtrage cosmétique complet (EasyList).</li>
<li><strong>Nostr</strong> : NIP-07 local sans politique fine de permissions par site ; pas de synchronisation en arrière-plan.</li>
<li><strong>Géolocalisation</strong> : GeoClue dépend d’un fournisseur de position ; la position par IP est approximative (pays/région).</li>
<li><strong>Score de confiance</strong> : heuristique locale et indicative, pas une réputation globale ni une garantie.</li>
<li><strong>I2P</strong> : préparation locale uniquement, pas de routeur/proxy intégré à WebKit.</li>
</ul></div>

<div class='box'><h2>Projet / intégrations</h2>
<p>Projet open source de <strong>l’Espace Informatique de Vincennes</strong>, dans l’écosystème <strong>proappli.com</strong> (outils locaux, simples, respectueux de la vie privée).</p>
<p>Intégrations prévues ou possibles : <strong>KeePassXC</strong>, moteur de recherche indépendant <strong>ProAppli Search</strong> (<code>proappli.com/websearch.php</code>), cloud souverain franco-suisse, <strong>ProAppli Talk</strong> (assistant avec IA locale), <strong>ProAppli Office</strong>, et plus tard accès <strong>I2P</strong> optionnel dans un profil isolé.</p>
<p>Code source : <a href='https://github.com/netvincennes/proappli_browser'>github.com/netvincennes/proappli_browser</a> · Écosystème : <a href='https://proappli.com'>proappli.com</a> · <a href='pb://donate'>Soutenir le projet</a> · <a href='https://github.com/netvincennes/proappli_browser/issues/new/choose'>Signaler un bug</a></p>
<p class='note'>Page mise à jour en décembre 2026. Le projet privilégie le contrôle local, les formats ouverts, et des fonctions qu’un développeur solo peut maintenir de façon sûre.</p>
</div>

""" + credits_box + self._local_footer(lang) + """
</div>""" + go + """</body></html>"""
        return body

    def _news_feed_id(self, url: str) -> str:
        return hashlib.sha1((url or "").strip().lower().encode("utf-8", "ignore")).hexdigest()[:12]

    def _news_items_html(self, items) -> str:
        lis = []
        for it in (items or []):
            t = html.escape(html.unescape(str((it or {}).get('title') or '')))
            u = html.escape(str((it or {}).get('url') or ''))
            if t and u:
                lis.append(f"<li><a href='{u}'>{t}</a></li>")
        return "<ul>" + "".join(lis) + "</ul>" if lis else ""

    def _news_section_html(self, feed: dict, items_html: str = "", loading: bool = False, error: str = "", lang: str = None, ts: float = 0) -> str:
        lang = normalize_lang(lang or self._effective_lang())
        name = html.escape(html.unescape(str(feed.get('name', '') or feed.get('url', ''))))
        url = feed.get('url', '')
        esc_url = html.escape(url)
        feed_id = self._news_feed_id(url)
        remove = "pb://action/remove-feed?url=" + quote(url, safe='')
        refresh = "pb://action/reload-feed?url=" + quote(url, safe='')
        reload_label = html.escape(i18n_t(lang, 'news.reload_feed'), quote=True)
        delete_label = html.escape(i18n_t(lang, 'news.delete_feed'), quote=True)
        if loading:
            inner = "<p class='note'>" + html.escape(i18n_t(lang, 'news.loading_feed')) + "</p>"
        elif error and items_html:
            inner = (items_html + "<p class='note'>⚠ " + html.escape(i18n_t(lang, 'common.error')) +
                     " : " + html.escape(error) + "</p>")
        elif error:
            inner = f"<p class='note'>{html.escape(i18n_t(lang, 'common.error'))} : {html.escape(error)}</p>"
        elif items_html:
            inner = items_html
        else:
            inner = "<p class='note'>" + html.escape(i18n_t(lang, 'news.not_loaded')) + "</p>"
        try:
            last_txt = time.strftime('%d/%m/%Y %H:%M', time.localtime(float(ts))) if ts else ''
        except Exception:
            last_txt = ''
        if last_txt:
            last_txt = (i18n_pick(lang, 'Dernière actualisation : ', 'Last refreshed: ')) + last_txt
        else:
            last_txt = (i18n_pick(lang, 'Jamais actualisé', 'Not refreshed yet'))
        return (
            f"<div class='box' id='feed-{feed_id}'>"
            f"<div class='row'><div><h2>{name}</h2><p class='note'>{esc_url} · {html.escape(last_txt)}</p></div>"
            f"<div style='display:flex;gap:8px;align-items:center;flex-shrink:0'>"
            f"<a class='pb-reload-feed' href='{refresh}' title='{reload_label}' aria-label='{reload_label}' "
            f"style='display:inline-flex;align-items:center;justify-content:center;width:34px;height:34px;border:1px solid var(--border);"
            f"border-radius:10px;background:var(--surface2);color:var(--accent);text-decoration:none;font-size:18px;line-height:1'>&#8635;</a>"
            f"<a class='del pb-delete-feed' href='{remove}' title='{delete_label}' aria-label='{delete_label}' "
            f"style='display:inline-flex;align-items:center;justify-content:center;width:34px;height:34px;border:1px solid #e8caca;"
            f"border-radius:10px;background:#fff8f8;color:#b42318;text-decoration:none;font-size:16px;line-height:1'>&#128465;</a>"
            f"</div></div>"
            f"<div class='feed-body'>{inner}</div>"
            "</div>"
        )

    def news_cache_available(self) -> bool:
        try:
            from core.rss import load_news_cache
            for entry in (load_news_cache(self.base_dir) or {}).values():
                if (entry or {}).get('items'):
                    return True
        except Exception:
            pass
        return False

    def render_news_page(self, loading: bool = False, sections_html: str = "", loading_feed: str = "") -> str:
        lang = self._effective_lang()
        feeds = load_feeds(self.base_dir)
        path = html.escape(str(feeds_path(self.base_dir)))
        title = i18n_t(lang, 'news.title')
        refresh_label = html.escape(i18n_t(lang, 'news.refresh_all'), quote=True)
        # Restore the last successful fetch from disk so the page is not empty after a restart.
        try:
            from core.rss import load_news_cache
            for _k, _entry in (load_news_cache(self.base_dir) or {}).items():
                if _k in self.news_cache:
                    continue
                _items = (_entry or {}).get('items') or []
                _html = self._news_items_html(_items)
                if _html:
                    self.news_cache[_k] = {
                        "html": _html,
                        "error": "",
                        "ts": float((_entry or {}).get('ts') or 0),
                    }
        except Exception:
            pass

        try:
            from core.feed_catalog import catalog_by_category
            _cat_map = catalog_by_category()
        except Exception:
            _cat_map = {}
        _last_ts = 0.0
        for _f in feeds:
            _c = self.news_cache.get((_f.get('url') or '').strip().lower()) or {}
            try:
                _last_ts = max(_last_ts, float(_c.get('ts') or 0))
            except Exception:
                pass
        if _last_ts:
            _last_refresh_txt = (i18n_pick(lang, 'Dernière actualisation : ', 'Last refreshed: ')) + time.strftime('%d/%m/%Y %H:%M', time.localtime(_last_ts))
        else:
            _last_refresh_txt = (i18n_pick(lang, 'Aucune actualisation enregistrée', 'No refresh recorded yet'))
        _subscribed = {str(f.get('url') or '').lower() for f in feeds}
        _cat_blocks = []
        for _cat, _items in _cat_map.items():
            _rows = []
            for _f in _items:
                _u = str(_f.get('url') or '')
                _n = str(_f.get('name') or _u)
                if _u.lower() in _subscribed:
                    _act = "<span class='note'>" + html.escape(i18n_pick(lang, 'Abonné', 'Subscribed')) + "</span>"
                else:
                    _act = ("<a class='mini-btn' href='pb://action/add-feed?name=" + quote(_n, safe='') +
                            "&url=" + quote(_u, safe='') + "'>" + html.escape(i18n_pick(lang, "S'abonner", 'Subscribe')) + "</a>")
                _rows.append(
                    "<div class='cat-row'><div class='cat-meta'><strong>" + html.escape(_n) + "</strong>" +
                    "<div class='note' style='word-break:break-all'>" + html.escape(_u) + "</div></div>" + _act + "</div>"
                )
            _bulk = ("<div style='margin:8px 0'><a class='mini-btn' href='pb://action/news-catalog-add?category=" +
                     quote(_cat, safe='') + "'>" + html.escape(i18n_pick(lang, 'Tout ajouter', 'Add all')) + "</a></div>")
            _cat_blocks.append(
                "<details class='cat'><summary>" + html.escape(_cat) + " (" + str(len(_items)) + ")</summary>" +
                _bulk + "".join(_rows) + "</details>"
            )
        catalog_html = ("<div class='box'><h2>" + html.escape(i18n_pick(lang, 'Catalogue de sources', 'Source catalog')) + "</h2>" +
                        "<p class='note'>" + html.escape(
                            i18n_pick(lang, 'Flux connus, classés par thème. Abonnez-vous à ceux qui vous intéressent ; vous pouvez toujours ajouter un flux personnalisé plus bas. Certains flux peuvent avoir changé ou fermé : un message d’erreur s’affichera à la place des articles.', 'Known feeds by topic. Subscribe to the ones you like; you can still add a custom feed below. Some feeds may have changed or closed: an error message will appear instead of articles.')
                        ) + "</p>" +
                        "<input type='text' id='cat-filter' placeholder='" + html.escape(i18n_pick(lang, 'Filtrer les sources…', 'Filter sources…'), quote=True) + "' style='max-width:420px'>" +
                        "<div id='cat-list'>" + "".join(_cat_blocks) + "</div></div>")
        catalog_css = """<style>
.cat{margin:8px 0;border:1px solid var(--border);border-radius:10px;padding:8px 10px;background:var(--surface2)}
.cat summary{cursor:pointer;font-weight:700}
.cat-row{display:flex;gap:10px;align-items:center;justify-content:space-between;padding:6px 0;border-bottom:1px solid var(--border)}
.cat-row:last-child{border-bottom:0}
.cat-meta{min-width:0}
.mini-btn{display:inline-block;padding:4px 8px;border-radius:8px;border:1px solid var(--border);background:var(--surface);color:var(--text);text-decoration:none;font-size:12px;line-height:1.4}
.mini-btn:hover{border-color:var(--accent);text-decoration:none}
</style>
<script>
(function(){
  var inp=document.getElementById('cat-filter');
  if(!inp) return;
  inp.addEventListener('input', function(){
    var q=(this.value||'').toLowerCase();
    document.querySelectorAll('#cat-list .cat-row').forEach(function(row){
      row.style.display = (!q || row.textContent.toLowerCase().indexOf(q)>=0) ? '' : 'none';
    });
  });
})();
</script>"""
        if sections_html:
            body = sections_html
        else:
            rows = []
            loading_key = (loading_feed or '').strip().lower()
            for feed in feeds:
                url = feed.get('url', '')
                cached = self.news_cache.get((url or '').strip().lower())
                items_html = cached.get('html', '') if isinstance(cached, dict) else ''
                err = cached.get('error', '') if isinstance(cached, dict) else ''
                is_loading = bool(loading and (not loading_key or loading_key == (url or '').strip().lower()))
                # Keep cached titles visible during refresh; show loading only when nothing cached yet.
                show_loading = is_loading and not items_html
                show_err = '' if is_loading else err
                rows.append(self._news_section_html(feed, items_html=items_html, loading=show_loading, error=show_err, lang=lang, ts=float((cached or {}).get('ts') or 0)))
                if is_loading and items_html:
                    rows[-1] = rows[-1].replace("<div class='feed-body'>", "<div class='feed-body'><p class='note'>" + html.escape(i18n_t(lang,'news.refreshing')) + "</p>", 1)
            body = "\n".join(rows) if rows else "<div class='box'><p>" + html.escape(i18n_t(lang,'news.no_source')) + "</p></div>"

        return """<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'><title>""" + html.escape(title) + """</title>
""" + self._page_style() + catalog_css + """
</head>
<body><div class='wrap'>
""" + self._local_nav(lang, 'news') + """
<h1 style='display:flex;align-items:center;gap:10px;margin-bottom:10px'>""" + html.escape(title) + """ <a href='pb://news?refresh=1' title='""" + refresh_label + """' aria-label='""" + refresh_label + """' style='display:inline-flex;align-items:center;justify-content:center;width:34px;height:34px;border:1px solid var(--border);border-radius:10px;background:var(--surface2);color:var(--accent);text-decoration:none;font-size:18px;line-height:1'>&#8635;</a></h1>
<p class='note' style='margin:-4px 0 12px 0'>""" + html.escape(_last_refresh_txt) + """</p>

<details class='box' id='news-search'>
  <summary style='cursor:pointer'><h2 style='display:inline'>""" + html.escape(i18n_pick(lang, 'Rechercher dans l’actualité', 'Search the news')) + """</h2></summary>
  """ + self.news_search_form() + """
  <p class='note' style='margin-top:8px'>""" + html.escape(
      i18n_pick(lang, 'La recherche dans vos sources se fait sur cet ordinateur : vos mots ne partent nulle part. Les autres choix ouvrent un site dans un nouvel onglet.', 'Searching your sources happens on this computer: your words go nowhere. The other choices open a website in a new tab.')
  ) + """</p>
</details>

""" + body + """

<div class='box'>
  <h2>""" + html.escape(i18n_pick(lang, 'S’abonner à un flux', 'Subscribe to a feed')) + """</h2>
  <form method='GET' action='pb://action/subscribe-feed'>
    <input type='hidden' name='back' value='news'>
    <label>""" + html.escape(i18n_pick(lang, 'Adresse d’un site, d’un article ou d’une chaîne Telegram', 'Site, article or Telegram channel URL')) + """</label>
    <input type='text' name='url' placeholder='https://site.fr/article ou https://t.me/s/chaine'>
    <button type='submit'>""" + html.escape(i18n_pick(lang, 'S’abonner', 'Subscribe')) + """</button>
  </form>
  <p class='note' style='margin-top:8px'>""" + html.escape(
      i18n_pick(lang, 'Private Browser cherche automatiquement le flux RSS/Atom de la page. Pratique aussi pour une source citée dans un post Nostr.', 'Private Browser automatically finds the page RSS/Atom feed. Also useful for a source linked in a Nostr post.')
  ) + """</p>
</div>

<div class='box'>
  <h2>""" + html.escape(i18n_t(lang,'news.add_source')) + """</h2>
  <p class='note' style='margin-top:0'>""" + html.escape(
      i18n_pick(lang, 'Flux RSS ou chaîne Telegram publique (ex. @chaine ou https://t.me/s/chaine).', 'RSS feed or public Telegram channel (e.g. @channel or https://t.me/s/channel).')
  ) + """</p>
  <form method='GET' action='pb://action/add-feed'>
    <label>""" + html.escape(i18n_t(lang,'common.name_optional')) + """</label>
    <input type='text' name='name' placeholder='""" + html.escape(i18n_t(lang,'news.feed_name_placeholder'), quote=True) + """'>
    <label>""" + html.escape(i18n_t(lang,'news.feed_url')) + """</label>
    <input type='text' name='url' placeholder='https://example.com/rss.xml ou https://t.me/s/chaine'>
    <button type='submit'>""" + html.escape(i18n_t(lang,'common.add')) + """</button>
  </form>
</div>

""" + catalog_html + """

<p class='note' style='margin-top:18px'>""" + html.escape(i18n_t(lang,'news.intro', path=path)) + """</p>
</div>""" + self._local_footer(lang) + """
</body></html>"""

    def _subscribe_feed_async(self, url: str, back: str = 'news', channel: str = '', peer: str = ''):
        tab = self.current_tab()
        def work():
            ok = False
            msg = ''
            try:
                from core.rss import discover_feed, add_feed
                if not url:
                    raise RuntimeError(L('Adresse vide.'))
                feed = discover_feed(url)
                if not feed:
                    raise RuntimeError(L('Aucun flux RSS/Atom détecté pour cette adresse. Vous pouvez ajouter le flux manuellement ci-dessous.'))
                add_feed(self.base_dir, feed, feed)
                ok = True
                msg = L('Abonnement ajouté : ') + feed
            except Exception as e:
                msg = str(e)
            def done():
                if back == 'forums':
                    self._nostr_set_status('forums', ok, msg)
                    try:
                        if tab and getattr(tab, '_internal_uri', '').startswith('pb://feed'):
                            tab.webview.load_html(self.render_feed_unified(query={'mode': 'forums', 'channel': channel or 'nostrfr'}), None)
                    except Exception:
                        pass
                elif back == 'dm':
                    self._nostr_set_status('dm', ok, msg)
                    try:
                        if tab and getattr(tab, '_internal_uri', '').startswith('pb://dm'):
                            tab.webview.load_html(self.render_dm_page(query={'peer': peer}), None)
                    except Exception:
                        pass
                else:
                    try:
                        self._message(L('Flux RSS'), msg)
                    except Exception:
                        pass
                    try:
                        if tab:
                            tab.load('pb://news')
                    except Exception:
                        pass
                return False
            GLib.idle_add(done)
        threading.Thread(target=work, daemon=True).start()

    def load_news_async(self, tab, only_url: str = ""):
        feeds = load_feeds(self.base_dir)
        only_key = (only_url or '').strip().lower()

        def work():
            for feed in feeds:
                url = feed.get('url', '')
                key = (url or '').strip().lower()
                if only_key and key != only_key:
                    continue
                ts = time.time()
                try:
                    items = fetch_feed(url, limit=7, timeout=6.0)
                    if items:
                        lis = []
                        for it in items:
                            t = html.escape(html.unescape(it.get('title', '')))
                            u = html.escape(it.get('url', ''))
                            lis.append(f"<li><a href='{u}'>{t}</a></li>")
                        items_html = "<ul>" + "".join(lis) + "</ul>"
                        err = ""
                        try:
                            from core.rss import save_news_cache_entry
                            save_news_cache_entry(self.base_dir, url, items, ts)
                        except Exception:
                            pass
                    else:
                        items_html = "<p class='note'>" + html.escape(i18n_t(self._effective_lang(), 'news.no_article')) + "</p>"
                        err = ""
                except Exception as e:
                    # Keep the last successful list visible and show the refresh error as a note.
                    items_html = ""
                    ts = 0.0
                    try:
                        from core.rss import load_news_cache
                        _disk = (load_news_cache(self.base_dir) or {}).get(key) or {}
                        _items = _disk.get('items') or []
                        items_html = self._news_items_html(_items)
                        ts = float(_disk.get('ts') or 0)
                    except Exception:
                        pass
                    err = str(e)
                self.news_cache[key] = {
                    "html": items_html,
                    "error": err,
                    "ts": ts,
                }
                # Progressive update: replace only this feed section in the DOM.
                GLib.idle_add(self._apply_news_feed_html, tab, url)
            # Final sync only for full refresh: a single-feed in-place reload must not jump scroll.
            if not only_key:
                GLib.idle_add(self._apply_news_html, tab)

        threading.Thread(target=work, daemon=True).start()

    def _set_news_feed_loading(self, tab, feed_url: str):
        """Show a small loading indicator inside one feed box without reloading the page."""
        try:
            fid = self._news_feed_id(feed_url)
            refreshing = json.dumps(i18n_t(self._effective_lang(), 'news.refreshing'))
            js = """(function(){
  var el=document.getElementById('feed-%s');
  if(!el) return;
  var body=el.querySelector('.feed-body');
  if(body && !body.querySelector('.pb-feed-loading')){
    var p=document.createElement('p'); p.className='note pb-feed-loading'; p.textContent=%s;
    body.insertBefore(p, body.firstChild);
  }
  var btn=el.querySelector('a.pb-reload-feed');
  if(btn){ btn.style.opacity='0.5'; btn.style.pointerEvents='none'; }
})();""" % (fid, refreshing)
            try:
                tab.webview.evaluate_javascript(js, -1, None, None, None, None, None)
            except Exception:
                try:
                    tab.webview.run_javascript(js, None, None, None)
                except Exception:
                    pass
        except Exception:
            pass

    def _apply_news_feed_html(self, tab, feed_url: str):
        try:
            if not tab or not getattr(tab, 'uri', '').startswith('pb://news'):
                return False
            feed = None
            for f in load_feeds(self.base_dir):
                if (f.get('url', '').strip().lower() == (feed_url or '').strip().lower()):
                    feed = f
                    break
            if not feed:
                return False
            cached = self.news_cache.get((feed_url or '').strip().lower(), {})
            section = self._news_section_html(feed, items_html=cached.get('html', ''), error=cached.get('error', ''), lang=self._effective_lang(), ts=float((cached or {}).get('ts') or 0))
            fid = self._news_feed_id(feed_url)
            js = "(function(){var el=document.getElementById('feed-%s'); if(el){el.outerHTML=%s;}})();" % (fid, json.dumps(section))
            try:
                tab.webview.evaluate_javascript(js, -1, None, None, None, None, None)
            except Exception:
                try:
                    tab.webview.run_javascript(js, None, None, None)
                except Exception:
                    pass
        except Exception:
            pass
        return False

    def _apply_news_html(self, tab):
        try:
            if tab and getattr(tab, 'uri', '').startswith('pb://news'):
                tab.webview.load_html(self.render_news_page(loading=False), None)
        except Exception:
            pass
        return False

    # ---------- Météo locale (pb://weather, Open-Meteo sans clé) ----------

    @staticmethod
    def _wx_temp(value, unit: str = "°C") -> str:
        try:
            return f"{float(value):.0f}{unit}"
        except (TypeError, ValueError):
            return "–"

    @staticmethod
    def _wx_day(iso_date: str) -> str:
        names = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
        try:
            return names[datetime.date.fromisoformat(str(iso_date)).weekday()]
        except Exception:
            return str(iso_date)

    @staticmethod
    def _wx_hour(iso_ts: str) -> str:
        s = str(iso_ts or "")
        return (s[11:13] + "h") if len(s) >= 13 else s

    def render_weather_page(self, loading: bool = False) -> str:
        lang = self._effective_lang()
        prefs = load_weather_prefs(self.base_dir)
        query = str(prefs.get("query") or "").strip()
        place = str(prefs.get("label") or query or "").strip()
        has_city = bool(query or prefs.get("latitude") is not None)
        snap = self.weather_cache.get("current")
        snap = snap if isinstance(snap, dict) else None
        err = str(self.weather_cache.get("error") or "")
        path = html.escape(str(weather_prefs_path(self.base_dir)))

        css = """
.wx-hero{position:relative;overflow:hidden;border-radius:18px;padding:26px 26px 22px;margin:6px 0 18px;
  background:linear-gradient(135deg, color-mix(in srgb, var(--accent) 28%, var(--surface)) 0%, var(--surface) 45%, color-mix(in srgb, #7dd3fc 18%, var(--surface2)) 100%);
  border:1px solid color-mix(in srgb, var(--accent) 28%, var(--border)); box-shadow:0 10px 30px rgba(0,0,0,.08)}
.wx-hero-top{display:flex;justify-content:space-between;gap:18px;align-items:flex-start;flex-wrap:wrap}
.wx-place{font-size:14px;color:var(--muted);letter-spacing:.2px}
.wx-place strong{color:var(--text);font-size:16px}
.wx-temp{font-size:68px;line-height:.95;font-weight:800;letter-spacing:-2px;margin:10px 0 6px}
.wx-cond{font-size:18px;color:var(--text);display:flex;align-items:center;gap:8px}
.wx-cond small{color:var(--muted);font-size:13px}
.wx-icon{font-size:86px;line-height:1;filter:drop-shadow(0 8px 18px rgba(0,0,0,.12))}
.wx-meta{display:flex;gap:10px;flex-wrap:wrap;margin-top:14px}
.wx-pill{background:color-mix(in srgb, var(--surface2) 82%, transparent);border:1px solid var(--border);backdrop-filter:blur(4px);
  padding:8px 12px;border-radius:999px;font-size:13px;color:var(--text)}
.wx-pill span{color:var(--muted)}
.wx-stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;margin-top:14px}
.wx-stat{background:color-mix(in srgb, var(--surface2) 88%, transparent);border:1px solid var(--border);border-radius:14px;padding:12px 14px}
.wx-stat .k{color:var(--muted);font-size:12px;margin-bottom:4px}
.wx-stat .v{font-weight:700;font-size:20px}
.wx-section-title{display:flex;justify-content:space-between;align-items:end;gap:10px;margin:0 0 10px}
.wx-section-title h2{margin:0}
.wx-hours{display:flex;gap:10px;overflow-x:auto;padding:4px 2px 8px}
.wx-hour{flex:0 0 78px;text-align:center;background:linear-gradient(180deg,var(--surface2),var(--surface));
  border:1px solid var(--border);border-radius:14px;padding:10px 6px;min-height:96px}
.wx-hour .t{font-size:12px;color:var(--muted);margin-bottom:6px}
.wx-hour .i{font-size:22px;line-height:1.2;margin:4px 0}
.wx-hour .v{font-weight:700;font-size:16px}
.wx-hour .p{font-size:11px;color:#3b9ddd;margin-top:6px}
.wx-days{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}
.wx-day{background:linear-gradient(180deg,var(--surface2),var(--surface));border:1px solid var(--border);border-radius:16px;padding:14px;text-align:center}
.wx-day .name{font-weight:700}
.wx-day .date{font-size:12px;color:var(--muted);margin-top:2px}
.wx-day .ic{font-size:38px;line-height:1.2;margin:10px 0}
.wx-day .range{font-size:18px;font-weight:700}
.wx-day .range .min{color:var(--muted);font-weight:600}
.wx-day .lbl{font-size:12px;color:var(--muted);margin-top:6px;min-height:16px}
.wx-day .rain{font-size:12px;color:#3b9ddd;margin-top:6px}
.wx-search{display:flex;gap:10px;flex-wrap:wrap;align-items:end}
.wx-search .field{flex:1 1 260px}
.wx-chips{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}
.wx-chip{display:inline-block;padding:8px 12px;border-radius:999px;border:1px solid var(--border);background:var(--surface2);color:var(--text);font-size:13px}
.wx-chip:hover{border-color:var(--accent);text-decoration:none}
.wx-chip.cur{border-color:var(--accent);background:color-mix(in srgb, var(--accent) 16%, var(--surface2));font-weight:700}
.wx-chip a{color:inherit;text-decoration:none}.wx-chip .wx-del{opacity:.6;margin-left:4px;padding:0 4px}.wx-chip .wx-del:hover{opacity:1;color:#d33}
.wx-empty{padding:28px 10px;text-align:center}
.wx-empty .big{font-size:54px;line-height:1.1;margin-bottom:10px}
.wx-note{color:var(--muted)}
@media (max-width:700px){.wx-temp{font-size:56px}.wx-icon{font-size:72px}}
"""

        parts = []
        if err and has_city:
            parts.append("<div class='box warn'><strong>Erreur météo :</strong> " + html.escape(err) + "</div>")

        if snap:
            fc = snap.get("forecast") or {}
            air = snap.get("air") or {}
            cur = fc.get("current") or {}
            cur_units = fc.get("current_units") or {}
            daily = fc.get("daily") or {}
            unit = str(cur_units.get("temperature_2m") or "°C")
            label, icon = weather_label(cur.get("weather_code"))
            place = place or str(snap.get("label") or "")
            wind_unit = str(cur_units.get("wind_speed_10m") or "km/h")
            aqi_val = (air.get("current") or {}).get("european_aqi")
            pm25 = (air.get("current") or {}).get("pm2_5")
            aqi_text, aqi_color = aqi_label(aqi_val)

            tmax0 = (daily.get("temperature_2m_max") or [None])[0]
            tmin0 = (daily.get("temperature_2m_min") or [None])[0]
            meta = []
            if tmax0 is not None and tmin0 is not None:
                meta.append("<div class='wx-pill'><span>Max / Min </span><strong>" + self._wx_temp(tmax0, unit) + " / " + self._wx_temp(tmin0, unit) + "</strong></div>")
            feels = cur.get("apparent_temperature")
            if feels is not None:
                meta.append("<div class='wx-pill'><span>Ressenti </span><strong>" + self._wx_temp(feels, unit) + "</strong></div>")
            if aqi_text:
                meta.append("<div class='wx-pill'><span>Air </span><strong style='color:" + aqi_color + "'>" + html.escape(aqi_text) + "</strong></div>")

            stats = []
            hum = cur.get("relative_humidity_2m")
            if hum is not None:
                stats.append(("Humidité", f"{float(hum):.0f} %", "💧"))
            wind = cur.get("wind_speed_10m")
            if wind is not None:
                stats.append(("Vent", f"{float(wind):.0f} {html.escape(wind_unit)}", "🌬️"))
            if feels is not None:
                stats.append(("Ressenti", self._wx_temp(feels, unit), "🌡️"))
            if pm25 is not None:
                stats.append(("PM2.5", f"{float(pm25):.0f} µg/m³", "🫧"))
            if aqi_text and aqi_val is not None:
                stats.append(("Qualité de l’air", "<span style='color:" + aqi_color + "'>" + html.escape(aqi_text) + " · " + f"{float(aqi_val):.0f}" + "</span>", "🍃"))
            # pad to keep grid nice
            stats_html = "".join(
                "<div class='wx-stat'><div class='k'>" + e + " " + html.escape(k) + "</div><div class='v'>" + v + "</div></div>"
                for k, v, e in stats
            )

            hours = []
            for h in hourly_window(fc, 12):
                p = h.get("precip")
                p_html = ("<div class='p'>💧 " + f"{float(p):.0f}%" + "</div>") if isinstance(p, (int, float)) and p > 0 else "<div class='p' style='opacity:.35'> </div>"
                # approximate icon by code is not in hourly; use temp only / simple dot
                hours.append(
                    "<div class='wx-hour'>"
                    "<div class='t'>" + html.escape(self._wx_hour(h.get("time") or "")) + "</div>"
                    "<div class='i'>🕒</div>"
                    "<div class='v'>" + self._wx_temp(h.get("temp"), unit) + "</div>"
                    + p_html + "</div>"
                )
            hours_html = "".join(hours)

            days = []
            for i, d in enumerate(daily_rows(fc)):
                lbl, ic = weather_label(d.get("code"))
                day = str(d.get("date") or "")
                nice = "Aujourd’hui" if i == 0 else self._wx_day(day).capitalize()
                date_txt = (day[8:10] + "/" + day[5:7]) if len(day) >= 10 else day
                p = d.get("precip")
                p_html = ("<div class='rain'>💧 Pluie " + f"{float(p):.0f}%" + "</div>") if isinstance(p, (int, float)) and p > 0 else "<div class='rain' style='opacity:.0'>.</div>"
                days.append(
                    "<div class='wx-day'>"
                    "<div class='name'>" + html.escape(nice) + "</div>"
                    "<div class='date'>" + html.escape(date_txt) + "</div>"
                    "<div class='ic' title='" + html.escape(lbl) + "'>" + ic + "</div>"
                    "<div class='range'>" + self._wx_temp(d.get("tmax"), unit) + " <span class='min'>/ " + self._wx_temp(d.get("tmin"), unit) + "</span></div>"
                    "<div class='lbl'>" + html.escape(lbl) + "</div>"
                    + p_html + "</div>"
                )
            days_html = "".join(days)

            parts.append(
                "<div class='wx-hero'>"
                "  <div class='wx-hero-top'>"
                "    <div>"
                "      <div class='wx-place'>Météo locale · <strong>" + html.escape(place) + "</strong></div>"
                "      <div class='wx-temp'>" + self._wx_temp(cur.get("temperature_2m"), unit) + "</div>"
                "      <div class='wx-cond'>" + icon + " <span>" + html.escape(label) + "</span>" + (" <small>· actualisation…</small>" if loading else "") + "</div>"
                "      <div class='wx-meta'>" + "".join(meta) + "</div>"
                "    </div>"
                "    <div class='wx-icon' aria-hidden='true'>" + icon + "</div>"
                "  </div>"
                "  <div class='wx-stats'>" + stats_html + "</div>"
                "</div>"
            )
            if hours_html:
                parts.append(
                    "<div class='box'>"
                    "<div class='wx-section-title'><h2>Prochaines heures</h2><span class='note'>Température et risque de pluie</span></div>"
                    "<div class='wx-hours'>" + hours_html + "</div>"
                    "</div>"
                )
            if days_html:
                parts.append(
                    "<div class='box'>"
                    "<div class='wx-section-title'><h2>Prévisions</h2><span class='note'>Prochains jours</span></div>"
                    "<div class='wx-days'>" + days_html + "</div>"
                    "</div>"
                )
        elif loading and has_city:
            parts.append(
                "<div class='wx-hero'><div class='wx-empty'><div class='big'>🌤️</div><h2>Récupération des prévisions…</h2>"
                "<p class='wx-note'>Chargement de la météo pour <strong>" + html.escape(place or query) + "</strong>.</p></div></div>"
            )
        elif not has_city:
            parts.append(
                "<div class='wx-hero'><div class='wx-empty'><div class='big'>🌦️</div><h2>Votre météo, en local</h2>"
                "<p class='wx-note'>Choisissez une ville pour afficher les prévisions. Aucun appel réseau n’est fait avant votre choix.</p></div></div>"
            )
        else:
            parts.append(
                "<div class='wx-hero'><div class='wx-empty'><div class='big'>🌍</div><h2>Prêt à afficher la météo</h2>"
                "<p class='wx-note'>Ville sélectionnée : <strong>" + html.escape(place or query) + "</strong>. Cliquez sur Rafraîchir.</p></div></div>"
            )

        from core import weather as _wx
        saved = list(prefs.get("saved") or [])
        cur_lat, cur_lon = prefs.get("latitude"), prefs.get("longitude")
        saved_links = []
        for i, c in enumerate(saved):
            p_url = ("pb://action/weather-set-place?name=" + quote(str(c["name"]), safe="")
                     + "&lat=" + str(c["latitude"]) + "&lon=" + str(c["longitude"]))
            is_cur = cur_lat is not None and _wx.same_place(c, cur_lat, cur_lon)
            short = str(c["name"]).split(",")[0]
            saved_links.append(
                "<span class='wx-chip" + (" cur" if is_cur else "") + "'>"
                "<a href='" + html.escape(p_url) + "' title='" + html.escape(str(c["name"]), quote=True) + "'"
                + (" aria-current='true'" if is_cur else "") + ">" + ("★ " if is_cur else "") + html.escape(short) + "</a>"
                " <a class='wx-del' href='pb://action/weather-del-place?i=" + str(i) + "' title='Retirer cette ville' "
                "aria-label='Retirer " + html.escape(short, quote=True) + "'>×</a></span>")
        can_save = (cur_lat is not None and cur_lon is not None and bool(place)
                    and not any(_wx.same_place(c, cur_lat, cur_lon) for c in saved))
        save_btn = ("<a href='pb://action/weather-save-place'><button type='button'>★ Enregistrer « "
                    + html.escape(place.split(",")[0]) + " »</button></a>") if can_save else ""
        mine_html = (
            "<div class='box'>"
            "<div class='wx-section-title'><h2>Mes villes</h2><span class='note'>Un clic pour changer de ville · la dernière ville choisie est conservée</span></div>"
            + ("<div class='wx-chips'>" + "".join(saved_links) + "</div>" if saved_links else
               "<p class='note'>Aucune ville enregistrée. Affichez une ville puis cliquez sur « Enregistrer ».</p>")
            + ("<p style='margin-top:12px'>" + save_btn + "</p>" if save_btn else "")
            + "</div>")

        age_txt = ""
        if snap:
            age_txt = "Cache local : mis à jour il y a " + str(age_minutes(snap)) + " min."

        return """<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'><title>Météo</title>
""" + self._page_style() + """
<style>""" + css + """</style>
</head>
<body><div class='wrap'>
""" + self._local_nav(lang, 'weather') + """
<div class='wx-section-title' style='margin-top:6px'>
  <h1 style='margin:0'>Météo</h1>
</div>

""" + "\n".join(parts) + """

""" + mine_html + """

<div class='box'>
  <div class='wx-section-title'><h2>Ajouter ou changer de ville</h2><span class='note'>Recherche locale enregistrée sur cet appareil</span></div>
  <form method='GET' action='pb://action/weather-set-city'>
    <div class='wx-search'>
      <div class='field'>
        <label>Ville ou code postal</label>
        <input type='text' name='city' value='""" + html.escape(query, quote=True) + """' placeholder='Ex : Rennes, Montréal, Tunis…'>
      </div>
      <div><button type='submit'>Afficher la météo</button></div>
    </div>
  </form>
</div>

<div class='box'>
  <h2>Confidentialité</h2>
  <p class='note'>La requête météo contacte Open-Meteo (IP visible par ce service, comme tout site web). Pas de compte, pas de clé API, pas de géolocalisation automatique, pas de traqueur ajouté par le navigateur. La ville choisie et le cache restent dans votre profil local.</p>
</div>

<div class='box' id='wx-data'>
  <p style='margin-top:0'><a href='pb://weather?refresh=1'><button>Rafraîchir</button></a></p>
  <p class='note' style='margin-bottom:0'>""" + html.escape(age_txt) + """ <span style='opacity:.7'>·</span> Fichier : """ + path + """ <span style='opacity:.7'>·</span> <a href='pb://about?credits=1'>Sources et crédits</a></p>
</div>

""" + self._local_footer(self._effective_lang()) + """
</div></body></html>"""

    def load_weather_async(self, tab):
        def work():
            err = ""
            try:
                prefs = load_weather_prefs(self.base_dir)
                query = str(prefs.get("query") or "").strip()
                lat = prefs.get("latitude")
                lon = prefs.get("longitude")
                label = str(prefs.get("label") or "").strip()
                resolved = str(prefs.get("resolved_query") or "").strip()
                need_geocode = lat is None or lon is None or (query and resolved != query)
                if need_geocode:
                    if not query:
                        raise ValueError(L("Choisissez une ville pour afficher la météo."))
                    result = geocode(query)
                    if not result:
                        raise ValueError(L("Ville introuvable : ") + query)
                    lat = float(result.get("latitude"))
                    lon = float(result.get("longitude"))
                    label = pretty_place(result)
                    prefs.update({
                        "latitude": lat,
                        "longitude": lon,
                        "label": label,
                        "resolved_query": query,
                    })
                    save_weather_prefs(self.base_dir, prefs)
                snap = build_snapshot(float(lat), float(lon), label or query)
                self.weather_cache["current"] = snap
            except Exception as e:
                err = str(e) or L("Erreur inconnue")
            self.weather_cache["error"] = err
            GLib.idle_add(self._apply_weather_html, tab)

        threading.Thread(target=work, daemon=True).start()

    def _apply_weather_html(self, tab):
        try:
            if tab and getattr(tab, 'uri', '').startswith('pb://weather'):
                tab.webview.load_html(self.render_weather_page(), None)
        except Exception:
            pass
        return False

    def render_local_game_page(self, game: str) -> str | None:
        game = (game or '').strip().lower()
        mapping = {
            'flappy': '__flappy__',
            'minitanks': 'play-minitanks.html',
            'mini-tanks': 'play-minitanks.html',
            'pingouins': 'play-pingouins.html',
            'penguins': 'play-pingouins.html',
        }
        if game not in mapping:
            return None
        name = mapping[game]
        if name == '__flappy__':
            return self.render_flappy_page()
        if not name:
            return None
        candidates = [
            self.base_dir / 'data' / 'games' / name,
            Path('/home/moi/mydev/play') / name,
        ]
        for path in candidates:
            try:
                if path.exists():
                    return path.read_text(encoding='utf-8', errors='replace')
            except Exception:
                continue
        return "<!doctype html><html><head><meta charset='utf-8'><title>Jeu introuvable</title></head><body><p>Jeu introuvable.</p>" + self._local_footer(self._effective_lang()) + "</body></html>"

    def render_flappy_page(self) -> str:
        lang = self._effective_lang()
        return """<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'>
<title>Flappy</title>
<style>
:root{color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;background:#0f1a2a;color:#fff;font-family:system-ui,-apple-system,sans-serif}
.wrap{min-height:100vh;display:flex;align-items:center;justify-content:center;padding:12px}
.shell{width:min(96vw,560px);max-width:100%}
.topbar{display:flex;justify-content:space-between;align-items:center;gap:10px;margin:0 0 8px}
.topbar .name{font:700 18px/1.2 system-ui,sans-serif}
.topbar .actions{display:flex;gap:8px;flex-wrap:wrap}
.topbar a,.topbar button{border:1px solid #445a74;background:#22344d;color:#fff;border-radius:10px;padding:10px 12px;font:700 13px system-ui,sans-serif;cursor:pointer;text-decoration:none}
.topbar button.primary{background:#e5a72c;color:#182334;border-color:#e5a72c}
.panel{display:flex;justify-content:space-between;gap:8px;margin-bottom:8px}
.stat{flex:1;background:#1c2d43;border:1px solid #344a64;border-radius:12px;padding:8px;text-align:center;min-width:0}
.stat small{display:block;color:#aabbd0;font-size:11px}
.stat strong{font-size:20px;color:#fff}
canvas{display:block;width:min(100%, calc(100vh - 230px), 520px);max-width:100%;height:auto;aspect-ratio:1/1;border-radius:16px;border:3px solid #344a64;background:#80d9ef;touch-action:manipulation;box-shadow:0 10px 28px #0006;margin:0 auto}
.controls{display:flex;gap:8px;margin-top:10px}
.controls button{flex:1;border:0;border-radius:11px;padding:11px 8px;background:#263c58;color:#fff;font-weight:700;font-size:14px;cursor:pointer;min-width:0}
.controls button.primary{background:#e5a72c;color:#182334}
.hint{font-size:12px;color:#aabbd0;margin-top:8px;text-align:center}
body.vol ~ .pbgu,body.vol ~ .pbgs{display:none!important}
@media (max-height:700px){.hint{display:none} canvas{width:min(100%, calc(100vh - 190px), 520px);}}
</style></head><body>
<div class='wrap'><div class='shell'>
  <div class='topbar'>
    <div class='name'>🐤 ProAppli Flappy</div>
    <div class='actions'>
      <a href='pb://play'>Retour aux jeux</a>
      <button type='button' id='fsBtn' class='primary'>Plein écran</button>
    </div>
  </div>
  <div class="panel">
    <div class="stat"><small>SCORE</small><strong id="score">0</strong></div>
    <div class="stat"><small>NIVEAU</small><strong id="level">1</strong></div>
    <div class="stat"><small>RECORD</small><strong id="best">0</strong></div>
  </div>
  <canvas id="game" width="480" height="480"></canvas>
  <div class="controls">
    <button class="primary" id="start">JOUER</button>
    <button id="pause">PAUSE</button>
    <button id="sound">SON : ON</button>
  </div>
  <div class="hint">Espace / ↑ / clic / toucher pour voler.</div>
</div></div>
<!-- Classement commun et pourboire zap : facultatifs, Flappy reste jouable sans Internet. -->
<script async id="pbg" src="https://proappli.com/_play/sdk/pbgames.js?v=1.9.0"></script>
<script>
(() => {
"use strict";
const $ = id => document.getElementById(id);
const canvas = $("game");
const fsBtn = $("fsBtn");
if(!canvas) return;
const ctx = canvas.getContext("2d");
const W = 480, H = 480;
let bird, pipes, score, level, best, frame;
let running = false, started = false, paused = false;
let soundOn = true;
let lastTime = 0, spawnTimer = 0;
let audio;
let ui = null;
function initUi(){
  if(ui || !window.PBGames || !PBGames.ui) return;
  ui = PBGames.ui({ game: "flappy", best: 5 });
  if(innerWidth<900 || innerHeight<600){ const e=document.querySelector(".pbgu-cta"); if(e) e.hidden=true; }
}
$("pbg").addEventListener("load", initUi); initUi();
try { best = Number(localStorage.getItem("proappliFlappyBest") || 0); } catch(e) { best = 0; }
$("best").textContent = best;
function isFullscreen(){ return !!(document.fullscreenElement || document.webkitFullscreenElement); }
function syncFsUi(){ if(fsBtn) fsBtn.textContent = isFullscreen() ? 'Quitter le plein écran' : 'Plein écran'; }
async function toggleFs(){
  try{
    if(isFullscreen()){
      if(document.exitFullscreen) await document.exitFullscreen();
      else if(document.webkitExitFullscreen) document.webkitExitFullscreen();
    } else {
      const el = document.documentElement;
      if(el.requestFullscreen) await el.requestFullscreen();
      else if(el.webkitRequestFullscreen) el.webkitRequestFullscreen();
    }
  }catch(e){}
  syncFsUi();
}
document.addEventListener('fullscreenchange', syncFsUi);
document.addEventListener('webkitfullscreenchange', syncFsUi);
if(fsBtn) fsBtn.addEventListener('click', (e)=>{ e.preventDefault(); toggleFs(); });
function sound(freq=500,duration=.07,type="sine"){
  if(!soundOn)return;
  try{
    audio ||= new (window.AudioContext||window.webkitAudioContext)();
    if(audio.state==="suspended")audio.resume();
    const osc=audio.createOscillator();
    const gain=audio.createGain();
    osc.type=type;osc.frequency.value=freq;
    gain.gain.setValueAtTime(.07,audio.currentTime);
    gain.gain.exponentialRampToValueAtTime(.001,audio.currentTime+duration);
    osc.connect(gain);gain.connect(audio.destination);
    osc.start();osc.stop(audio.currentTime+duration);
  }catch(e){}
}
function reset(){
  bird={x:105,y:Math.round(H*0.42),vy:0,r:15};
  pipes=[];score=0;level=1;frame=0;spawnTimer=0;
  $("score").textContent=0; $("level").textContent=1;
  started=true;running=true;paused=false;
  document.body.classList.add("vol");
  $("start").textContent="RECOMMENCER"; $("pause").textContent="PAUSE";
  lastTime=0;
}
function flap(){
  if(!started || !running){ reset(); }
  if(paused)return;
  bird.vy=-6.1;
  sound(560,.06);
}
function spawnPipe(){
  const gap=Math.max(120,160-level*4);
  const margin=45, ground=45;
  const space = H - ground - margin - gap;
  const top = margin + Math.random() * Math.max(40, space);
  pipes.push({x:W+10,top,gap,passed:false});
}
function endGame(){
  if(!running) return;
  running=false; sound(140,.3,"sawtooth"); document.body.classList.remove("vol");
  if(ui && score>0) Promise.resolve(ui.submit(score,{mode:"solo",level})).catch(()=>{});
  if(score>best){ best=score; try { localStorage.setItem("proappliFlappyBest",best); } catch(e) {} $("best").textContent=best; }
}
function update(dt){
  if(!running||paused)return;
  const step=Math.min(dt/16.67,2.5);
  frame+=step;
  const speed=2.7+level*.24;
  bird.vy+=.34*step; bird.y+=bird.vy*step;
  if(frame-spawnTimer>Math.max(58,94-level*2)){ spawnPipe(); spawnTimer=frame; }
  for(const p of pipes){
    p.x-=speed*step;
    if(!p.passed && p.x+65<bird.x){ p.passed=true; score++; $("score").textContent=score; sound(820,.08);
      const newLevel=Math.floor(score/10)+1; if(newLevel!==level){ level=newLevel; $("level").textContent=level; sound(1000,.15); } }
    const birdLeft=bird.x-bird.r, birdRight=bird.x+bird.r;
    const pipeLeft=p.x, pipeRight=p.x+65;
    const horizontal=birdRight>pipeLeft && birdLeft<pipeRight;
    const outsideGap=bird.y-bird.r<p.top || bird.y+bird.r>p.top+p.gap;
    if(horizontal&&outsideGap)endGame();
  }
  pipes=pipes.filter(p=>p.x>-80);
  if(bird.y-bird.r<0 || bird.y+bird.r>H-45)endGame();
}
function roundedRect(x,y,w,h,r,color){ ctx.fillStyle=color; if(ctx.roundRect){ ctx.beginPath(); ctx.roundRect(x,y,w,h,r); ctx.fill(); } else { ctx.fillRect(x,y,w,h); } }
function drawBackground(){
  const sky=ctx.createLinearGradient(0,0,0,H); sky.addColorStop(0,"#72d6ef"); sky.addColorStop(1,"#d1f4e8");
  ctx.fillStyle=sky;ctx.fillRect(0,0,W,H);
  ctx.fillStyle="#ffffff99";
  for(let i=0;i<5;i++){ const x=(i*113-frame*.25)%(W+120)-20; const y=75+(i%3)*75;
    ctx.beginPath(); ctx.arc(x,y,18,0,Math.PI*2); ctx.arc(x+22,y-8,23,0,Math.PI*2); ctx.arc(x+45,y,17,0,Math.PI*2); ctx.fill(); }
  ctx.fillStyle="#b6df70"; ctx.fillRect(0,H-45,W,45);
  ctx.fillStyle="#79bd50"; ctx.fillRect(0,H-45,W,7);
  for(let x=0;x<W;x+=25){ ctx.fillStyle="#83c957"; ctx.fillRect(x,H-30,13,3); }
}
function drawPipe(p){
  const x=p.x,w=65,bottomY=p.top+p.gap;
  const gradient=ctx.createLinearGradient(x,0,x+w,0);
  gradient.addColorStop(0,"#168b46"); gradient.addColorStop(.35,"#52d76c"); gradient.addColorStop(1,"#08743b");
  ctx.fillStyle=gradient;
  ctx.fillRect(x,0,w,Math.max(0,p.top-16));
  ctx.fillRect(x,bottomY+16,w,Math.max(0,H-45-bottomY-16));
  roundedRect(x-5,p.top-22,w+10,22,5,"#168b46");
  roundedRect(x-5,bottomY,w+10,22,5,"#168b46");
  ctx.fillStyle="#ffffff35";
  ctx.fillRect(x+10,0,7,Math.max(0,p.top-22));
  ctx.fillRect(x+10,bottomY+22,7,Math.max(0,H-bottomY-67));
}
function drawBird(){
  ctx.save(); ctx.translate(bird.x,bird.y); ctx.rotate(Math.min(.55,Math.max(-.45,bird.vy*.055)));
  ctx.fillStyle="#ffc83d"; ctx.beginPath();ctx.ellipse(0,0,19,15,0,0,Math.PI*2);ctx.fill();
  ctx.fillStyle="#f3a927"; ctx.beginPath();ctx.ellipse(-5,5,10,7,-.3,0,0,Math.PI*2);ctx.fill();
  ctx.fillStyle="white"; ctx.beginPath();ctx.arc(8,-6,6,0,Math.PI*2);ctx.fill();
  ctx.fillStyle="#17283c"; ctx.beginPath();ctx.arc(10,-6,2.5,0,Math.PI*2);ctx.fill();
  ctx.fillStyle="#f17c32"; ctx.beginPath();ctx.moveTo(16,0);ctx.lineTo(29,4);ctx.lineTo(16,8);ctx.closePath();ctx.fill();
  ctx.restore();
}
function overlayText(title,subtitle){
  ctx.fillStyle="#10243c99"; ctx.fillRect(0,0,W,H);
  ctx.textAlign="center"; ctx.fillStyle="white";
  ctx.font="bold 34px system-ui"; ctx.fillText(title,W/2,H/2-20);
  ctx.font="16px system-ui"; ctx.fillText(subtitle,W/2,H/2+18);
}
function draw(){
  drawBackground();
  for(const p of pipes)drawPipe(p);
  if(bird)drawBird();
  if(!started){ overlayText("PROAPPLI FLAPPY","Touchez pour jouer"); }
  else if(paused){ overlayText("PAUSE","Appuyez sur REPRENDRE"); }
  else if(!running){ overlayText("PARTIE TERMINÉE","Score : "+score+" — Touchez pour rejouer"); }
}
function loop(time){
  if(!lastTime)lastTime=time;
  const dt=Math.min(time-lastTime,40); lastTime=time;
  update(dt); draw(); requestAnimationFrame(loop);
}
function action(){
  if(!started || !running){ reset(); flap(); } else { flap(); }
}
$("start").addEventListener("click",(e)=>{ e.preventDefault(); if(!started||!running){ reset(); } bird.vy=-6.1; sound(560,.06); });
$("pause").addEventListener("click",(e)=>{ e.preventDefault(); if(!started||!running)return; paused=!paused; $("pause").textContent=paused?"REPRENDRE":"PAUSE"; if(!paused)lastTime=0; draw(); });
$("sound").addEventListener("click",(e)=>{ e.preventDefault(); soundOn=!soundOn; $("sound").textContent="SON : "+(soundOn?"ON":"OFF"); });
canvas.addEventListener("pointerdown",e=>{ e.preventDefault(); action(); });
window.addEventListener("keydown",e=>{ if(["Space","ArrowUp"].includes(e.code)){ e.preventDefault(); action(); } });
reset(); started=false; running=false; document.body.classList.remove("vol"); draw(); requestAnimationFrame(loop);
})();
</script>
""" + self._local_footer(self._effective_lang()) + """
</body></html>"""

    def render_play_page(self) -> str:
        lang = self._effective_lang()
        prefs = self._load_play_prefs()
        hidden_games = set(prefs.get("hidden_games") or [])
        hidden_quiz = set(prefs.get("hidden_quiz") or [])
        hidden_cross = set(prefs.get("hidden_crosswords") or [])
        custom_games = prefs.get("custom_games") or []

        games = [
            {
                "name": "Flappy",
                "url": "pb://play/flappy",
                "desc": "Jeu intégré",
                "icon": "🐦",
                "bg": "linear-gradient(180deg,#7fd3ff,#bff0ff 55%,#f7f2cc 55%,#f7f2cc 100%)",
                "art": "☁  ▮  ☁",
                "local": True,
            },
                        {
                "name": "Échecs",
                "url": "https://proappli.com/_play/chess/",
                "desc": "Jeu en ligne · identité Nostr, classement",
                "icon": "♟️",
                "bg": "linear-gradient(135deg,#c47a2c,#f0b36a)",
                "art": "♞ ♟ ♜",
            },
            {
                "name": "Taxi Gaga",
                "url": "https://proappli.com/_play/taxigaga/",
                "desc": "Taxi déjanté dans les vraies rues de Paris et de Vincennes : tremplins, défis, police gaffeuse. Classement Nostr.",
                "icon": "🚕",
                "bg": "linear-gradient(135deg,#1b2130,#e0a800)",
                "art": "🚕 🗼 🥖",
            },
            {
                "name": "Mahjong Sakura",
                "url": "https://proappli.com/_play/mahjong/",
                "desc": "Solitaire, Riichi contre IA, multijoueur Nostr à 4. Tutoriel et classement.",
                "icon": "🀄",
                "bg": "linear-gradient(135deg,#0d2c26,#1f6b58)",
                "art": "🀄 🀄 🀄",
            },
            {
                "name": "Glouton",
                "url": "https://proappli.com/_play/pacman/",
                "desc": "Labyrinthe dans l'esprit de Pac-Man : clavier, manette ou doigt.",
                "icon": "👻",
                "bg": "linear-gradient(135deg,#0b1040,#2746d8)",
                "art": "ᗧ · · ·",
            },
            {
                "name": "JetDave",
                "url": "https://proappli.com/_play/jetdave/",
                "desc": "Plateforme et jet pack : 32 niveaux, 8 boss. Clavier, manette ou doigt.",
                "icon": "🧑‍🚀",
                "bg": "linear-gradient(135deg,#2b1238,#e0662a)",
                "art": "🌱 🔥 🌸",
            },
            {
                "name": "Heal Battle",
                "url": "https://proappli.com/healbattle/webpages/",
                "desc": "Jeu de cartes : remèdes contre problèmes.",
                "icon": "🌿",
                "bg": "linear-gradient(135deg,#1b4332,#52b788)",
                "art": "🫂 🃏 🌿",
            },
            {
                "name": "Jeu de cartes",
                "url": "https://proappli.com/play-cards.html",
                "desc": "Jeu de cartes en ligne.",
                "icon": "🃏",
                "bg": "linear-gradient(135deg,#5a2430,#c45a6a)",
                "art": "♠ ♥ ♦ ♣",
            },
            {
                "name": "Quiz",
                "url": "https://proappli.com/_play/quiz/",
                "desc": "Quiz multijoueur Nostr : chrono, bonus, classement",
                "icon": "🧠",
                "bg": "linear-gradient(135deg,#3a2d5c,#3f7ac8)",
                "art": "A B C D",
            },
            {
                "name": "1942",
                "url": "https://proappli.com/_play/1942/",
                "desc": "Shoot\'em up vertical 1 ou 2 joueurs, 4 missions, 4 boss. Clavier ou tactile.",
                "icon": "✈️",
                "bg": "linear-gradient(135deg,#0f2f4a,#2f7fb5)",
                "art": "✈ 💥 ✈",
            },
            {
                "name": "H-Shoot",
                "url": "https://proappli.com/_play/hshoot/index.php",
                "desc": "Shoot'em up horizontal : tir chargé, bombes, boss. Clavier ou tactile.",
                "icon": "🚀",
                "bg": "linear-gradient(135deg,#0a0f2e,#5a2a8a)",
                "art": "🚀 ━━ 👾",
            },
            {
                "name": "Casse-briques",
                "url": "https://proappli.com/_play/bricks.html",
                "desc": "Détruisez tous les blocs.",
                "icon": "🧱",
                "bg": "linear-gradient(135deg,#3a2d5c,#7a6ad8)",
                "art": "▦ ▦ ▦",
            },
            {
                "name": "Mini-Bridge",
                "url": "https://proappli.com/play-bridge.html",
                "desc": "Apprendre le bridge, identité Nostr et classement",
                "icon": "♥",
                "bg": "linear-gradient(135deg,#1e3a2f,#3f8a6a)",
                "art": "♠ ♥ ♦ ♣",
            },
            {
                "name": "Mini Tanks",
                "url": "https://proappli.com/_play/minitanks/",
                "desc": "Multijoueur, identité Nostr, classement",
                "icon": "💥",
                "bg": "linear-gradient(135deg,#4a4a2a,#8a8a52)",
                "art": "■ 💥 ■",
            },
            {
                "name": "Mini Tanks Campagne",
                "url": "https://proappli.com/_play/minitanks/campaign.html",
                "desc": "Solo, 12 niveaux, explosions",
                "icon": "🎮",
                "bg": "linear-gradient(135deg,#2a4a3a,#528a6a)",
                "art": "▣ 🎮 ▣",
            },
            {
                "name": "Pingouins",
                "url": "pb://play/pingouins",
                "desc": "Jeu intégré",
                "icon": "🐧",
                "bg": "linear-gradient(135deg,#1f4f7a,#7fc6e8)",
                "art": "🐧 ❄ 🐧",
                "local": True,
            },
            {
                "name": "Classic Game Zone",
                "url": "https://classicgamezone.com/games",
                "desc": "Collection de jeux classiques.",
                "icon": "🕹️",
                "bg": "linear-gradient(135deg,#1f3b5a,#4aa3d8)",
                "art": "◀ ▶ ▲ ▼",
            },
            {
                "name": "Sudoku",
                "url": "https://baresudoku.com/fr/",
                "desc": "Grilles de sudoku en ligne.",
                "icon": "🔢",
                "bg": "linear-gradient(135deg,#4a3a1f,#d8a84a)",
                "art": "1 2 3 4 5 6 7 8 9",
            },
            {
                "name": "Super Mario",
                "url": "https://mario.game/fr/games/adventure",
                "desc": "Aventure de plates-formes.",
                "icon": "🍄",
                "bg": "linear-gradient(135deg,#7a1f2d,#e0552a)",
                "art": "🍄 ⭐ 🏰",
            },
            {
                "name": "Turbo Tails",
                "url": "https://turbo-tails.vercel.app/",
                "desc": "Course de karting.",
                "icon": "🏎️",
                "bg": "linear-gradient(135deg,#5a2a12,#e07a2a)",
                "art": "🏁 🏎️ 🏁",
            },
            {
                "name": "Smash Karts",
                "url": "https://smashkarts.io/",
                "desc": "Course de karting multijoueur.",
                "icon": "🚗",
                "bg": "linear-gradient(135deg,#123b5a,#2a86d8)",
                "art": "🚗 💥 🏆",
            },
            {
                "name": "Flipper",
                "url": "https://playboardgames.org/fr/play/pinball",
                "desc": "S'ouvre directement en plein écran.",
                "icon": "🎱",
                "bg": "linear-gradient(135deg,#2a1a5a,#8a4ad8)",
                "art": "● ⬤ ●",
                # Le site n'a pas de mode plein écran propre : le navigateur fournit le sien.
                "fullscreen": True,
            },
            {
                "name": "Jeu bébé (2 ans)",
                "url": "https://proappli.com/_play/babydrag/",
                "desc": "Glisser-déposer pour les tout-petits.",
                "icon": "🧸",
                "bg": "linear-gradient(135deg,#2f6b4f,#7fcf9a)",
                "art": "🧸 🎈 🐭",
            },
            {
                "name": "Scratch",
                "url": "https://scratch.mit.edu/",
                "desc": "Créer et explorer des projets Scratch.",
                "icon": "🐱",
                "bg": "linear-gradient(135deg,#4c97ff,#f9a825)",
                "art": "<> 🐱",
            },
            {
                "name": "Blockyard",
                "url": "https://blockyard.gg/",
                "desc": "Jeu de construction en ligne.",
                "icon": "🏗️",
                "bg": "linear-gradient(135deg,#3e5c3a,#8fb36a)",
                "art": "▣ ▦ ▣",
            },
            {
                "name": "Marble Descent",
                "url": "https://1beebe.github.io/marble-descent/",
                "desc": "Guidez la bille dans la descente.",
                "icon": "🔮",
                "bg": "linear-gradient(135deg,#35506a,#7aa6c2)",
                "art": "● ↘ ●",
            },
        ]
        # Custom games added by the user
        for cg in custom_games:
            u = (cg.get("url") or "").strip()
            if not u:
                continue
            games.append({
                "name": (cg.get("name") or u).strip() or u,
                "url": u,
                "desc": "Jeu ajouté",
                "icon": "🎮",
                "bg": "linear-gradient(135deg,#4a4a5a,#8a8aa0)",
                "art": "＋ 🎮",
                "custom": True,
            })
        games = [g for g in games if (g.get("url") or "") not in hidden_games]
        # Mots croisés : un lien par thème, vers le site mots-croises.app.
        crosswords = [
            ("Animaux", "animaux"), ("Cuisine", "cuisine"), ("Sport", "sport"), ("Musique", "musique"),
            ("Mythologie", "mythologie"), ("Harry Potter", "harry-potter"), ("Disney", "disney"),
            ("Cinéma", "cinema"), ("Manga", "manga"), ("Jeux vidéo", "jeux-video"), ("Noël", "noel"),
            ("Halloween", "halloween"), ("Géographie", "geographie"), ("Espace", "espace"),
            ("Histoire", "histoire"), ("Sciences", "sciences"),
        ]
        crosswords_html = "".join(
            "<span class='chip-wrap'>"
            "<a href='https://mots-croises.app/themes/" + slug + "' title='Mots croisés thème " + html.escape(name, quote=True) + "'>"
            + html.escape(name) + "</a>"
            "<a class='chip-x' href='pb://action/play-hide?kind=crossword&url=" + quote("https://mots-croises.app/themes/" + slug, safe='') + "' title='Masquer'>×</a>"
            "</span>"
            for name, slug in crosswords
            if ("https://mots-croises.app/themes/" + slug) not in hidden_cross
        ) or "<p class='note'>Aucun thème affiché.</p>"

        quiz_themes = [
            ("Culture générale", "https://quizo.fr/quiz/culture-generale/"),
            ("Géographie", "https://quizo.fr/quiz/geographie/"),
            ("Histoire", "https://quizo.fr/quiz/histoire/"),
            ("Cinéma", "https://quizo.fr/quiz/cinema/"),
            ("Séries", "https://quizo.fr/quiz/series/"),
            ("Jeux vidéo", "https://quizo.fr/quiz/jeux-video/"),
            ("Sport", "https://quizo.fr/quiz/sport/"),
            ("Football", "https://quizo.fr/quiz/football/"),
            ("Cyclisme", "https://quizo.fr/quiz/cyclisme/"),
            ("Musique", "https://quizo.fr/quiz/musique/"),
            ("Animaux", "https://quizo.fr/quiz/animaux/"),
            ("Sciences", "https://quizo.fr/quiz/sciences/"),
            ("Code de la route", "https://quizo.fr/quiz/code-de-la-route/"),
            ("Français", "https://quizo.fr/quiz/francais/"),
            ("Anglais", "https://quizo.fr/quiz/anglais/"),
            ("Enfants", "https://quizo.fr/quiz/enfants/"),
            ("Métiers", "https://quizo.fr/quiz/metier/"),
            ("Brevet", "https://quizo.fr/quiz/brevet/"),
            ("Manga & Anime", "https://quizo.fr/quiz/manga/"),
            ("Types de quiz", "https://quizo.fr/thematiques/#sec-type-de-quiz"),
        ]
        quiz_html = "".join(
            "<span class='chip-wrap'>"
            "<a href='" + html.escape(url, quote=True) + "' title='Quiz " + html.escape(name, quote=True) + "'>" + html.escape(name) + "</a>"
            "<a class='chip-x' href='pb://action/play-hide?kind=quiz&url=" + quote(url, safe='') + "' title='Masquer'>×</a>"
            "</span>"
            for name, url in quiz_themes
            if url not in hidden_quiz
        ) or "<p class='note'>Aucun thème affiché.</p>"

        cards = []
        for g in games:
            if g.get("fullscreen"):
                # Démarrage direct en plein écran (mode plein écran du navigateur, F11 pour sortir).
                eu = html.escape("pb://action/open-fullscreen?url=" + quote(g["url"], safe=""), quote=True)
            else:
                eu = html.escape(g["url"], quote=True)
            is_flappy = False
            local_attr = ""
            tag = "a"
            href_attr = " href='" + eu + "'"
            close = "</a>"
            hide_href = "pb://action/play-hide?kind=game&url=" + quote(g.get("url", ""), safe='')
            cards.append(
                "<div class='game-card-wrap'>"
                "<" + tag + href_attr + local_attr + " class='game-card' title='" + html.escape(g["name"]) + "'>"
                "<div class='thumb' style=\"background:" + g["bg"] + "\">"
                "<div class='thumb-art'>" + html.escape(g["art"]) + "</div>"
                "<div class='thumb-icon'>" + html.escape(g["icon"]) + "</div>"
                "</div>"
                "<div class='meta'>"
                "<div class='title'>" + html.escape(g["name"]) + "</div>"
                "<div class='desc'>" + html.escape(g["desc"]) + "</div>"
                "</div>"
                + close +
                "<a class='hide-x' href='" + hide_href + "' title='Masquer'>×</a>"
                "</div>"
            )
        games_html = "\n".join(cards) if cards else "<p class='note'>Aucun jeu affiché. Utilisez Réinitialiser pour tout remettre.</p>"



        play_css = """
.play-top{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;margin:0 0 8px}
.play-top h1{margin:0}
.play-reset{display:inline-block;padding:8px 12px;border-radius:10px;border:1px solid var(--border);background:var(--surface2);color:var(--text);text-decoration:none;font-size:13px;font-weight:600}
.play-reset:hover{border-color:var(--accent);text-decoration:none}
.game-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,170px));gap:16px;margin:12px 0;align-items:start}
.game-card-wrap{position:relative;width:170px}
.game-card{display:block;width:170px;text-decoration:none;color:var(--text);background:var(--surface2);border:1px solid var(--border);border-radius:18px;overflow:hidden;box-shadow:0 6px 18px rgba(0,0,0,.06);transition:transform .12s ease,border-color .12s ease}
.game-card:hover{transform:translateY(-3px);border-color:var(--accent);text-decoration:none}
.game-card .thumb{position:relative;aspect-ratio:1/1;display:flex;align-items:center;justify-content:center;color:#fff;overflow:hidden}
.game-card .thumb-art{font-size:26px;letter-spacing:4px;opacity:.35;font-weight:700;text-align:center;padding:10px}
.game-card .thumb-icon{position:absolute;right:10px;bottom:8px;font-size:40px;line-height:1;filter:drop-shadow(0 6px 10px rgba(0,0,0,.25))}
.game-card .meta{padding:10px 12px 12px}
.game-card .title{font-size:16px;font-weight:700;margin:0 0 4px;color:var(--text);line-height:1.2}
.game-card .desc{font-size:12px;color:var(--muted);line-height:1.35}
button.game-card{width:170px;padding:0;text-align:left;font:inherit}
.hide-x{position:absolute;top:8px;right:8px;z-index:2;width:24px;height:24px;border-radius:999px;background:rgba(0,0,0,.45);color:#fff;text-decoration:none;display:flex;align-items:center;justify-content:center;font-size:16px;line-height:1}
.hide-x:hover{background:#c33;color:#fff;text-decoration:none}
.play-chips{display:flex;flex-wrap:wrap;gap:10px;margin:10px 0}
.chip-wrap{display:inline-flex;align-items:center;gap:4px;padding:4px 8px 4px 12px;border-radius:999px;border:1px solid var(--border);background:var(--surface2)}
.chip-wrap a:first-child{color:var(--accent);text-decoration:none;font-weight:600;font-size:14px}
.chip-x{color:var(--muted);text-decoration:none;font-size:16px;line-height:1;padding:2px 4px}
.add-game-form{display:flex;flex-wrap:wrap;gap:8px;align-items:end;margin-top:8px}
.add-game-form label{display:block;font-size:12px;color:var(--muted);margin-bottom:4px}
.add-game-form input{padding:10px 12px;border-radius:10px;border:1px solid var(--border);background:var(--bg);color:var(--text);min-width:180px}
.add-game-form .grow{flex:1 1 220px}
.add-game-form button{padding:10px 14px;border-radius:10px;border:0;background:var(--accent);color:#fff;font-weight:700;cursor:pointer}
@media (max-width:520px){.game-grid{grid-template-columns:repeat(auto-fill,minmax(145px,145px));gap:12px}.game-card-wrap,.game-card,button.game-card{width:145px}.game-card .title{font-size:15px}}
"""
        return """<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'><title>Jeux</title>
""" + self._page_style() + """
<style>""" + play_css + """</style>
</head>
<body><div class='wrap'>
""" + self._local_nav(lang, 'play') + """
<div class='play-top'>
  <h1>Jeux</h1>
  <a class='play-reset' href='pb://action/play-reset'>Réinitialiser jeux et thèmes</a>
</div>
<p class='note'>Mini-jeux locaux (hors ligne) et jeux web (connexion Internet nécessaire). Clique sur × pour masquer un jeu ou un thème.</p>
<div class='box'>
  <h2>Jeux</h2>
  <p class='note'>Jeux intégrés et jeux web. Les jeux web ont besoin d’une connexion Internet.</p>
  <div class='game-grid'>
""" + games_html + """
  </div>
  <h3 style='margin-top:16px'>Ajouter un jeu</h3>
  <form method='GET' action='pb://action/play-add' class='add-game-form'>
    <div><label>Nom</label><input type='text' name='name' placeholder='Nom du jeu'></div>
    <div class='grow'><label>URL</label><input type='text' name='url' placeholder='https://...'></div>
    <div><button type='submit'>Ajouter</button></div>
  </form>
</div>

<div class='box'>
  <h2>Quiz par thème</h2>
  <p class='note'>Quiz en ligne sur quizo.fr, classés par thème.</p>
  <div class='play-chips'>
""" + quiz_html + """
  </div>
  <p class='note' style='margin-top:10px'>Liste complète : <a href='https://quizo.fr/thematiques/'>quizo.fr/thematiques</a></p>
</div>

<div class='box'>
  <h2>Mots croisés par thème</h2>
  <p class='note'>Grilles de mots croisés en ligne sur mots-croises.app, classées par thème.</p>
  <div class='play-chips'>
""" + crosswords_html + """
  </div>
</div>
""" + self._local_footer(self._effective_lang()) + """
</div></body></html>"""

    def render_music_page(self, play: str = '') -> str:
        lang = self._effective_lang()
        self._books()
        mine, mine_js = self.media_section('music', play)
        radios = load_radios(self.base_dir)
        presets = preset_radios()
        path = html.escape(str(radios_path(self.base_dir)))

        cards = []
        def _flag_emoji(cc):
            cc = str(cc or '').strip().upper()
            if cc == 'UK':
                cc = 'GB'
            if len(cc) != 2 or not cc.isalpha():
                return ''
            try:
                return ''.join(chr(0x1F1E6 + ord(ch) - 65) for ch in cc)
            except Exception:
                return ''

        for r in radios:
            name_raw = r.get('name', '') or ''
            name = html.escape(name_raw)
            country = str(r.get('country') or '').strip().upper()
            flag = _flag_emoji(country)
            flag_html = f"<span class='radio-flag' title='{html.escape(country, quote=True)}'>{flag}</span>" if flag else ""
            url = r.get('url', '')
            esc_url = html.escape(url, quote=True)
            remove = "pb://action/remove-radio?url=" + quote(url, safe='')
            logo = str(r.get('logo') or '').strip()
            initial = html.escape((name_raw.strip() or '?')[:1].upper())
            if logo:
                logo_html = (
                    "<span class='radio-logo-wrap'>"
                    "<span class='radio-logo radio-logo-ph'>" + initial + "</span>"
                    "<img class='radio-logo radio-logo-img' src='" + html.escape(logo, quote=True) + "' alt='' loading='lazy' onerror=\"this.remove()\">"
                    "</span>"
                )
            else:
                logo_html = "<div class='radio-logo radio-logo-ph'>" + initial + "</div>"
            cards.append(
                "<div class='radio-card' tabindex='0' data-pb-toggle-audio='1'>"
                "<div class='radio-top'>"
                "<div class='radio-head'>" + logo_html + "<div class='radio-name'>" + name + "</div></div>"
                "<div class='radio-actions'>" + flag_html +
                "<a class='radio-del' href='" + remove + "' title='Supprimer'>×</a>"
                "</div></div>"
                "<audio controls preload='none' src='" + esc_url + "'></audio>"
                "</div>"
            )
        current_html = "<div class='radio-grid'>\n" + "\n".join(cards) + "\n</div>" if cards else "<div class='box'><p class='note'>Aucune webradio. Ajoutez-en depuis la liste.</p></div>"

        current_urls = {r.get('url', '').lower() for r in radios}
        options = ["<option value=''>-- Choisir une webradio --</option>"]
        last_country = None
        for r in presets:
            country = r.get('country', 'Other')
            name = r.get('name', '')
            url = r.get('url', '')
            if country != last_country:
                if last_country is not None:
                    options.append("</optgroup>")
                options.append("<optgroup label='" + html.escape(country) + "'>")
                last_country = country
            label = f"{country} - {name}"
            if url.lower() in current_urls:
                label += " (déjà ajoutée)"
            options.append("<option value='" + html.escape(url) + "'>" + html.escape(label) + "</option>")
        if last_country is not None:
            options.append("</optgroup>")
        options_html = "".join(options)

        extra_css = """
.radio-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:12px;margin:10px 0 16px}
.radio-card{background:var(--surface2);border:1px solid var(--border);border-radius:14px;padding:12px;min-width:0}
.radio-top{display:flex;align-items:flex-start;justify-content:space-between;gap:8px;margin-bottom:8px}
.radio-name{font-weight:700;font-size:14px;line-height:1.3;word-break:break-word}
.radio-del{color:var(--muted);text-decoration:none;font-size:18px;line-height:1;padding:0 2px}
.radio-del:hover{color:#c33;text-decoration:none}
.radio-fav{color:var(--muted);text-decoration:none;font-size:18px;line-height:1;padding:0 2px}
.radio-fav.is-fav{color:#e0a800}
.radio-fav:hover{text-decoration:none;color:#e0a800}
.radio-head{display:flex;gap:10px;align-items:center;min-width:0}
.radio-logo{width:48px;height:48px;object-fit:contain;border-radius:10px;border:1px solid var(--border);background:#fff;flex:0 0 auto}
.radio-logo-ph{display:flex;align-items:center;justify-content:center;font-weight:800;color:var(--muted);background:var(--surface);font-size:20px}
.radio-logo-wrap{position:relative;width:48px;height:48px;flex:0 0 auto}
.radio-logo-img{position:absolute;inset:0;width:48px;height:48px;background:#fff}
.radio-actions{display:flex;gap:6px;align-items:center;flex:0 0 auto}
.radio-flag{font-size:20px;line-height:1}
.radio-card audio{width:100%;height:36px}
.music-alt{width:100%;border-collapse:collapse;font-size:14px}
.music-alt th{text-align:left;font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted);padding:8px 10px;border-bottom:1px solid var(--border)}
.music-alt td{padding:9px 10px;border-bottom:1px solid var(--border);vertical-align:top}
.music-alt tr:last-child td{border-bottom:0}
.music-alt td:first-child{font-weight:700;white-space:nowrap}
.music-alt td:last-child{white-space:nowrap}
.music-alt a{color:var(--accent);text-decoration:none}
.music-alt a:hover{text-decoration:underline}
@media (max-width:700px){.music-alt td:first-child,.music-alt td:last-child{white-space:normal}}
"""
        return """<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'><title>Musique</title>
""" + self._page_style(extra_css + MEDIA_CSS + POD_CSS) + """
</head>
<body><div class='wrap'>
""" + self._local_nav(lang, 'music') + """
<h1>Musique</h1>
""" + mine + """
<div class='box'>
  <div style='display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap'>
    <h2 style='margin:0'>Mes webradios</h2>
    <a class='radio-fav' style='font-size:13px;color:var(--accent);text-decoration:none' href='pb://action/radio-fetch-logos'>🔎 Chercher les logos</a>
  </div>
  <p class='note'>Les logos sont récupérés à la demande via l’annuaire Radio Browser, puis mis en cache localement.</p>
  """ + current_html + """
</div>

""" + self.podcasts_section() + """

<div class='box'>
  <h2>Ajouter une webradio (liste prête)</h2>
  <form method='GET' action='pb://action/add-radio'>
    <label>Choisir une webradio (FR, UK, US, IT, ES, IL...)</label>
    <select name='url'>
      """ + options_html + """
    </select>
    <button type='submit'>Ajouter</button>
  </form>
  <p class='note'>Astuce : certaines radios utilisent des flux M3U8/HLS qui peuvent dépendre du support WebKit de votre système.</p>
</div>

<div class='box'>
  <h2>Ajouter manuellement</h2>
  <form method='GET' action='pb://action/add-radio'>
    <label>Nom</label>
    <input type='text' name='name' placeholder='Nom de la radio'>
    <label>URL du flux audio</label>
    <input type='text' name='url' placeholder='https://.../stream.mp3'>
    <button type='submit'>Ajouter</button>
  </form>
</div>

<div class='box'>
  <h2>Music web</h2>
  <div style='overflow-x:auto'>
    <table class='music-alt'>
      <thead><tr><th>Site</th><th>Description</th><th>URL</th></tr></thead>
      <tbody>
        <tr><td>Jamendo</td><td>Artistes indépendants, écoute et téléchargement légaux</td><td><a href='https://www.jamendo.com' target='_blank' rel='noopener noreferrer'>jamendo.com</a></td></tr>
        <tr><td>Dogmazic</td><td>Musique libre francophone, 35 licences</td><td><a href='https://dogmazic.net' target='_blank' rel='noopener noreferrer'>dogmazic.net</a></td></tr>
        <tr><td>ccMixter</td><td>Compositions Creative Commons réutilisables</td><td><a href='https://ccmixter.org' target='_blank' rel='noopener noreferrer'>ccmixter.org</a></td></tr>
        <tr><td>Free Music Archive</td><td>Archive de musique libre</td><td><a href='https://freemusicarchive.org' target='_blank' rel='noopener noreferrer'>freemusicarchive.org</a></td></tr>
        <tr><td>Internet Archive (audio)</td><td>Musique libre et domaine public</td><td><a href='https://archive.org/details/audio' target='_blank' rel='noopener noreferrer'>archive.org/details/audio</a></td></tr>
        <tr><td>Musopen</td><td>Classique et domaine public</td><td><a href='https://musopen.org' target='_blank' rel='noopener noreferrer'>musopen.org</a></td></tr>
        <tr><td>Au Bout du Fil</td><td>Musiques libres de droits, sous conditions</td><td><a href='https://www.auboutdufil.com' target='_blank' rel='noopener noreferrer'>auboutdufil.com</a></td></tr>
        <tr><td>Pixabay Music</td><td>Musiques libres de droits, sans inscription</td><td><a href='https://pixabay.com/music/' target='_blank' rel='noopener noreferrer'>pixabay.com/music</a></td></tr>
        <tr><td>Ziklibrenbib</td><td>Sélections de musique libre pour médiathèques</td><td><a href='https://ziklibrenbib.fr' target='_blank' rel='noopener noreferrer'>ziklibrenbib.fr</a></td></tr>
        <tr><td>Bandcamp</td><td>Écoute avant achat, artiste payé directement</td><td><a href='https://bandcamp.com' target='_blank' rel='noopener noreferrer'>bandcamp.com</a></td></tr>
        <tr><td>SoundCloud</td><td>Créateurs émergents, téléchargement selon l’artiste</td><td><a href='https://soundcloud.com' target='_blank' rel='noopener noreferrer'>soundcloud.com</a></td></tr>
        <tr><td>Audiomack</td><td>Streaming à la demande, peu de pub</td><td><a href='https://audiomack.com' target='_blank' rel='noopener noreferrer'>audiomack.com</a></td></tr>
        <tr><td>YouTube Music</td><td>Streaming musical (redirige vers Hyperpipe si activé)</td><td><a href='https://music.youtube.com' target='_blank' rel='noopener noreferrer'>music.youtube.com</a></td></tr>
        <tr><td>YouTube</td><td>Vidéos et musique (redirige vers Piped si activé)</td><td><a href='https://www.youtube.com' target='_blank' rel='noopener noreferrer'>youtube.com</a></td></tr>
      </tbody>
    </table>
  </div>
</div>

</div>
<script>
document.addEventListener('play', function(e){
  var t = e.target;
  if(!t || t.tagName !== 'AUDIO') return;
  document.querySelectorAll('audio').forEach(function(a){
    if(a !== t){
      try { a.pause(); a.currentTime = 0; } catch(err) {}
    }
  });
}, true);
</script>
""" + self._local_footer(self._effective_lang()) + """
<script>""" + "document.addEventListener('click',function(e){var b=e.target.closest('button[data-go]');if(b)location.href=b.dataset.go});" + mine_js + """</script></body></html>"""

    def handle_home_action(self, url: str):
        url = pb_strip_action_token(url)
        try:
            from urllib.parse import urlsplit
            parsed = urlsplit(url)
        except Exception:
            return
        if (parsed.scheme or '') != 'pb' or (parsed.netloc or '') != 'action':
            return
        action = (parsed.path or '').lstrip('/')
        qs = parse_qs(parsed.query or '')
        if self.handle_update_action(action, qs) or self.handle_support_action(action):
            return
        if self.handle_passwords_action(action, qs):
            return
        if self.handle_downloads_action(action, qs):
            return
        if self.handle_tv_action(action, qs):
            return
        if self.handle_media_action(action, qs) or self.handle_podcast_action(action, qs) or self.handle_social_action(action, qs) or self.handle_images_action(action, qs):
            return
        if self.handle_share_action(action, qs) or self.handle_studio_action(action, qs) or self.handle_study_action(action, qs) or self.handle_ask_action(action, qs):
            return
        if self.handle_files_action(action, qs) or self.handle_links_action(action, qs):
            return
        if self.handle_books_action(action, qs):
            return
        if self.handle_text_action(action, qs):
            return
        if action == 'mail-config':
            try:
                self._mail_account_dialog((qs.get('account', [''])[0] or ''))
            except Exception as exc:
                self._message(L("Compte mail"), str(exc))
            return
        if action == 'mail-clear-cache':
            try:
                self._mail().clear_cache(self.base_dir, (qs.get('account', [''])[0] or '') or None)
                self.mail_full = {}
            except Exception:
                pass
            self.open_url('pb://mail')
            return
        if action == 'mail-delete':
            self._mail_delete_async(qs)
            return
        if action == 'mail-send':
            self._mail_send_async(qs)
            return
        if action == 'open-fullscreen':
            # Ouvre une page (jeu) directement en plein écran, sans dépendre d'un bouton du site.
            target = (qs.get('url', [''])[0] or '').strip()
            if target.startswith(('http://', 'https://')):
                self.open_url(target)
                GLib.idle_add(self.set_game_fullscreen, True)
            return
        if action == 'play-hide':
            kind = (qs.get('kind', [''])[0] or '').strip()
            urlv = (qs.get('url', [''])[0] or '').strip()
            self._play_hide(kind, urlv)
            self.open_url('pb://play')
            return
        if action == 'play-reset':
            self._play_reset()
            self.open_url('pb://play')
            return
        if action == 'play-add':
            name = (qs.get('name', [''])[0] or '').strip()
            urlv = (qs.get('url', [''])[0] or '').strip()
            self._play_add_game(name, urlv)
            self.open_url('pb://play')
            return
        if action == 'play-remove-custom':
            urlv = (qs.get('url', [''])[0] or '').strip()
            self._play_remove_custom_game(urlv)
            self.open_url('pb://play')
            return
        if action == 'add-bookmark':
            if self.private_refused():
                return
            bm_url = (qs.get('url', [''])[0] or '').strip()
            title = (qs.get('title', [''])[0] or '').strip() or bm_url
            if bm_url:
                if not bm_url.startswith(('http://', 'https://', 'file:', 'pb:')):
                    bm_url = 'https://' + bm_url
                add_bookmark(self.base_dir, title, bm_url)
            self.open_url('pb://home')
            return
        if action == 'remove-bookmark':
            bm_url = (qs.get('url', [''])[0] or '').strip()
            if bm_url:
                remove_bookmark(self.base_dir, bm_url)
                self._refresh_bookmarks_sidebar()
            self.open_url('pb://home')
            return
        if action == 'subscribe-feed':
            url = (qs.get('url', [''])[0] or '').strip()
            back = (qs.get('back', [''])[0] or 'news').strip().lower()
            channel = (qs.get('channel', [''])[0] or '').strip()
            peer = (qs.get('peer', [''])[0] or '').strip()
            self._subscribe_feed_async(url, back=back, channel=channel, peer=peer)
            return
        if action == 'news-search':
            q = (qs.get('q', [''])[0] or '').strip()
            src = (qs.get('src', [''])[0] or 'news').strip().lower()
            if not q:
                self.open_url('pb://news')
                return
            if src == 'mine':
                self.news_find(qs)
                return
            if src == 'wordpress':
                url = 'https://wordpress.com/read/search?q=' + quote(q, safe='')
                self.open_url_in_new_tab(url)
                return
            if src == 'mastodon':
                tag = q.lstrip('#').strip().replace(' ', '')
                if not tag:
                    self.open_url('pb://news')
                    return
                url = 'https://mastodon.social/tags/' + quote(tag, safe='')
                self.open_url_in_new_tab(url)
                return
            typ = 'web' if src == 'web' else 'news'
            lang = (getattr(self.settings, 'language', None) or self._effective_lang() or 'fr')
            if lang not in ('fr', 'en'):
                lang = 'fr'
            url = ('https://proappli.com/websearch.php?q=' + quote(q, safe='') +
                   '&type=' + typ + '&lang=' + lang + '&format=html')
            self.open_url_in_new_tab(url)
            return
        if action == 'backup-export-csv':
            import os
            ident = self._active_identity()
            if ident is None or not (getattr(ident, 'nsec', '') or '').strip():
                self._message(L("Sauvegarde"), L("Aucune clé privée locale à exporter."))
                return
            chooser = Gtk.FileChooserDialog(title=L("Exporter pour KeePassXC (CSV)"), parent=self, action=Gtk.FileChooserAction.SAVE)
            chooser.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_SAVE, Gtk.ResponseType.OK)
            chooser.set_current_name("private-browser-recovery.csv")
            try:
                chooser.set_current_folder(os.path.expanduser("~"))
            except Exception:
                pass
            r = chooser.run()
            filename = chooser.get_filename()
            chooser.destroy()
            if r != Gtk.ResponseType.OK or not filename:
                return
            if not filename.lower().endswith('.csv'):
                filename += '.csv'
            try:
                import csv
                npub = (getattr(ident, 'npub', '') or '')
                name = (getattr(ident, 'name', '') or '')
                with open(filename, 'w', encoding='utf-8', newline='') as fh:
                    w = csv.writer(fh)
                    w.writerow(["Group", L("Title"), "Username", "Password", "URL", "Notes"])
                    w.writerow([
                        "Private Browser",
                        L("Private Browser — Clé de récupération"),
                        name or npub,
                        ident.nsec,
                        "",
                        "npub: " + npub + "\nProfil: " + name + L("\nConservez cette clé hors ligne. Importez ce fichier dans KeePassXC puis supprimez-le."),
                    ])
                try:
                    os.chmod(filename, 0o600)
                except Exception:
                    pass
                self._message(L("Sauvegarde"), L("Fichier créé : ") + filename + L("\n\nDans KeePassXC : Base de données → Importer → CSV, puis supprimez le fichier CSV."))
            except Exception as e:
                self._message(L("Sauvegarde"), str(e))
            return
        if action == 'backup-mark-done':
            try:
                ident = self._active_identity()
                if ident is not None:
                    ident.backup_done_at = time.strftime('%Y-%m-%dT%H:%M:%S%z')
                    upsert_identity(self.identity_store, ident)
                    save_identity_store(self.base_dir, self.identity_store)
            except Exception:
                pass
            self.open_url('pb://backup')
            return
        if action == 'news-catalog-add':
            cat = (qs.get('category', [''])[0] or '').strip()
            try:
                from core.feed_catalog import catalog_by_category
                for item in catalog_by_category().get(cat, []):
                    add_feed(self.base_dir, item.get('name') or item.get('url'), item.get('url') or '')
            except Exception:
                pass
            self.open_url('pb://news')
            return
        if action == 'add-feed':
            feed_url = (qs.get('url', [''])[0] or '').strip()
            name = (qs.get('name', [''])[0] or '').strip() or feed_url
            if feed_url:
                if feed_url.startswith('@'):
                    feed_url = 'https://t.me/s/' + feed_url[1:]
                elif not feed_url.startswith(('http://', 'https://')):
                    feed_url = 'https://' + feed_url
                add_feed(self.base_dir, name, feed_url)
            # keep existing loaded sections in memory; show page and let user refresh new feed only
            self.open_url('pb://news')
            return
        if action == 'reload-feed':
            feed_url = (qs.get('url', [''])[0] or '').strip()
            tab = self.current_tab()
            if feed_url and tab and hasattr(tab, 'uri') and tab.uri.startswith('pb://news'):
                # Refresh only this feed in-place (no full page reload / no scroll jump).
                self._set_news_feed_loading(tab, feed_url)
                self.load_news_async(tab, only_url=feed_url)
            else:
                self.open_url('pb://news?refresh=1&feed=' + quote(feed_url, safe=''))
            return
        if action == 'remove-feed':
            feed_url = (qs.get('url', [''])[0] or '').strip()
            if feed_url:
                remove_feed(self.base_dir, feed_url)
                try:
                    self.news_cache.pop(feed_url.strip().lower(), None)
                except Exception:
                    pass
            self.open_url('pb://news')
            return
        if action == 'add-radio':
            radio_url = (qs.get('url', [''])[0] or '').strip()
            name = (qs.get('name', [''])[0] or '').strip()
            country = ''
            if radio_url:
                if not radio_url.startswith(('http://', 'https://')):
                    radio_url = 'https://' + radio_url
                for r in preset_radios():
                    if r.get('url', '') == radio_url:
                        country = str(r.get('country') or '').upper()
                        if not name:
                            name = str(r.get('name') or '')
                        break
                add_radio(self.base_dir, name or radio_url, radio_url, country=country)
            self.open_url('pb://music')
            return
        if action == 'remove-radio':
            radio_url = (qs.get('url', [''])[0] or '').strip()
            if radio_url:
                remove_radio(self.base_dir, radio_url)
            self.open_url('pb://music')
            return
        if action == 'radio-fetch-logos':
            self._radio_fetch_logos_async(force=True)
            return
        if action == 'open':
            bm_url = (qs.get('url', [''])[0] or '').strip()
            if bm_url:
                self.open_url(bm_url)
            return
        if action == 'set-lang':
            lang = (qs.get('lang', [''])[0] or '').strip().lower()
            if lang not in i18n.languages():
                lang = 'fr'
            self.settings.language = lang
            i18n.use(lang)
            self._save_settings_quiet()
            # reload current internal page so language applies immediately
            tab = self.current_tab()
            uri = (getattr(tab, 'uri', '') or '') if tab else ''
            if uri.startswith('pb://'):
                self.open_url(uri.split('?')[0] + ('?lang=' + lang if uri.startswith('pb://about') else ('' if '?' not in uri else '?' + uri.split('?',1)[1])))
            else:
                self.open_url('pb://home')
            return
        if action == 'welcome-done':
            try:
                self.settings.onboarding_done = True
                self._save_settings_quiet()
            except Exception:
                pass
            self.open_url(self.settings.home_url or 'pb://home')
            return
        if action in ('zaps-save-lud16', 'zaps-save-publish'):
            nxt = (qs.get('next', [''])[0] or '').strip()
            if not nxt.startswith('pb://'):
                nxt = 'pb://zaps'
            def _zback(ok_flag, message):
                self.open_url(nxt + ('?ok=1' if ok_flag else '?ok=0') + '&msg=' + quote(message))
            lud16 = (qs.get('lud16', [''])[0] or '').strip()
            ident = self._active_identity()
            if ident is None:
                _zback(False, L('Aucune identité Nostr active.'))
                return
            if action == 'zaps-save-publish' and not lud16:
                _zback(False, L("Saisissez votre adresse Lightning (exemple : prenom@blink.sv)."))
                return
            if lud16 and (('@' not in lud16) or (' ' in lud16) or ('/' in lud16) or len(lud16) > 200 or lud16.count('@') != 1):
                _zback(False, L("Cette adresse Lightning ne semble pas valide. Exemple : prenom@blink.sv"))
                return
            if lud16:
                local, domain = lud16.split('@', 1)
                if not local or not domain or '.' not in domain:
                    _zback(False, L("Cette adresse Lightning ne semble pas valide. Exemple : prenom@blink.sv"))
                    return
            ident.lud16 = lud16
            try:
                upsert_identity(self.identity_store, ident)
                save_identity_store(self.base_dir, self.identity_store)
                if action == 'zaps-save-publish':
                    _zback(True, L('Adresse enregistrée. Publication sur Nostr…'))
                    self._nostr_publish_profile_async()
                else:
                    msg = L('Adresse Lightning enregistrée localement.') if lud16 else L('Adresse Lightning supprimée localement.')
                    _zback(True, msg)
            except Exception as e:
                _zback(False, str(e))
            return
        if action == 'zaps-check':
            self._zaps_check_published((qs.get('id', [''])[0] or '').strip(), self._effective_lang() or 'fr')
            return
        if action == 'zaps-publish-profile':
            self._nostr_publish_profile_async()
            return
        if action == 'zaps-open-identities':
            nxt = (qs.get('next', [''])[0] or '').strip()
            if not nxt.startswith('pb://'):
                nxt = 'pb://zaps'
            try:
                self._show_identities_dialog()
            except Exception as e:
                self._message('Nostr', str(e))
            self.open_url(nxt)
            return
        if action == 'zaps-create-identity':
            nxt = (qs.get('next', [''])[0] or '').strip()
            if not nxt.startswith('pb://'):
                nxt = 'pb://zaps'
            try:
                self._create_identity_dialog()
            except Exception as e:
                self._message('Nostr', str(e))
            self.open_url(nxt)
            return
        if action == 'zaps-switch-identity':
            ident_id = (qs.get('id', [''])[0] or '').strip()
            if ident_id:
                try:
                    ident = next((x for x in self.identity_store.identities if x.id == ident_id), None)
                    if ident:
                        self.identity_store.active_id = ident.id
                        upsert_identity(self.identity_store, ident)
                        save_identity_store(self.base_dir, self.identity_store)
                        self.identity = ident
                except Exception:
                    pass
            self.open_url('pb://zaps')
            return
        if action == 'videos-subscribe':
            channel_url = (qs.get('channel_url', [''])[0] or qs.get('url', [''])[0] or '').strip()
            platform = (qs.get('platform', [''])[0] or '').strip().lower()
            name = (qs.get('name', [''])[0] or '').strip()
            instance = (qs.get('instance', [''])[0] or '').strip()
            channel_id = (qs.get('channel_id', [''])[0] or '').strip()
            account_name = (qs.get('account_name', [''])[0] or '').strip()
            video_channel_name = (qs.get('video_channel_name', [''])[0] or '').strip()
            self._videos_subscribe_async(channel_url, platform, name, instance, account_name, video_channel_name)
            return
        if action == 'videos-unsubscribe':
            sub_id = (qs.get('id', [''])[0] or '').strip()
            feed_url = (qs.get('feed_url', [''])[0] or '').strip()
            try:
                from core import video_subscriptions as vsub
                vsub.remove_subscription(self.base_dir, sub_id=sub_id, feed_url=feed_url)
                self.open_url('pb://videos?sub_ok=1&sub_msg=' + quote(L('Abonnement supprimé.')))
            except Exception as e:
                self.open_url('pb://videos?sub_ok=0&sub_msg=' + quote(str(e)))
            return
        if action == 'videos-refresh-subs':
            self._videos_refresh_subs_async()
            return
        if action == 'videos-download':
            url = (qs.get('url', [''])[0] or '').strip()
            fmt = (qs.get('fmt', [''])[0] or 'mp4').strip().lower()
            self._videos_download_dialog(url, fmt)
            return
        if action == 'search':
            q = (qs.get('q', [''])[0] or '').strip()
            engine = (qs.get('engine', [''])[0] or '').strip()
            # Save selected engine whenever provided (so changing the dropdown persists immediately).
            if engine:
                for name, url in SEARCH_ENGINES.items():
                    if name == engine:
                        self.settings.search_name = name
                        self.settings.search_url = url
                        self._save_settings_quiet()
                        break
            if not q:
                self.open_url('pb://home')
                return
            target = self.settings.search_url
            from urllib.parse import quote_plus
            self.open_url(target.format(query=quote_plus(q)))
            return
        if action == 'weather-set-city':
            city = (qs.get('city', [''])[0] or '').strip()
            prefs = load_weather_prefs(self.base_dir)
            prefs.update({
                'query': city,
                'label': '',
                'latitude': None,
                'longitude': None,
                'resolved_query': '',
            })
            save_weather_prefs(self.base_dir, prefs)
            try:
                self.weather_cache.pop('current', None)
            except Exception:
                pass
            self.weather_cache['error'] = ''
            if city:
                self.open_url('pb://weather?refresh=1')
            else:
                self.open_url('pb://weather')
            return
        if action == 'dm-scan-qr':
            decoded = ''
            try:
                decoded = self._nostr_scan_qr_dialog()
            except Exception:
                decoded = ''
            if decoded:
                # keep as-is (npub/nprofile/nostr:/hex) - send/normalize handles it
                self.open_url('pb://dm?peer=' + quote(decoded.strip(), safe=''))
            else:
                self.open_url('pb://dm')
            return
        if action == 'dm-sync':
            peer = (qs.get('peer', [''])[0] or '').strip()
            tab = self.current_tab()
            if tab:
                tab._internal_uri = 'pb://dm'
                tab.webview.load_html(self.render_dm_page(query={'peer': peer}, loading=True), None)
            self._nostr_refresh_dm_async(peer=peer)
            return
        if action == 'dm-attach-image':
            peer = (qs.get('peer', [''])[0] or '').strip()
            self._dm_attach_image(peer)
            return
        if action == 'dm-send':
            to = (qs.get('to', [''])[0] or '').strip()
            msg = (qs.get('msg', [''])[0] or '').strip()
            if not to or not msg:
                self._nostr_set_status('dm', False, L('Destinataire et message requis.'))
                self.open_url('pb://dm' + ('?peer=' + quote(to, safe='') if to else ''))
                return
            tab = self.current_tab()
            if tab:
                tab._internal_uri = 'pb://dm'
                tab.webview.load_html(self.render_dm_page(query={'peer': to, 'to': to}, loading=True), None)
            self._nostr_send_dm_async(to, msg, peer=to)
            return
        if action in ('dm-zap', 'zap'):
            peer = (qs.get('peer', [''])[0] or qs.get('pubkey', [''])[0] or '').strip()
            try:
                self._dm_zap_dialog(peer)
            except Exception as e:
                self._message('Zap', str(e))
            return
        if action == 'forum-attach-image':
            channel = (qs.get('channel', [''])[0] or 'nostrfr').strip().lstrip('#').lower() or 'nostrfr'
            self._forum_attach_image(channel)
            return
        if action == 'forum-sync':
            channel = (qs.get('channel', [''])[0] or 'nostrfr').strip().lstrip('#').lower() or 'nostrfr'
            tab = self.current_tab()
            if tab:
                tab._internal_uri = 'pb://feed'
                tab.webview.load_html(self.render_feed_unified(query={'mode': 'forums', 'channel': channel}, loading=True), None)
            self._nostr_refresh_forums_async(channel=channel)
            return
        if action == 'forum-channel-add':
            channel = (qs.get('channel', [''])[0] or '').strip().lstrip('#').lower()
            current = (qs.get('current', [''])[0] or channel or 'nostrfr').strip().lstrip('#').lower() or 'nostrfr'
            if channel:
                self._forum_add_channel(channel)
                current = channel
            self.open_url('pb://forums?channel=' + quote(current, safe=''))
            return
        if action == 'forum-channel-remove':
            channel = (qs.get('channel', [''])[0] or '').strip().lstrip('#').lower()
            current = (qs.get('current', [''])[0] or 'nostrfr').strip().lstrip('#').lower() or 'nostrfr'
            if channel:
                prefs = self._forum_remove_channel(channel)
                if current == channel:
                    current = (prefs.get('channels') or ['nostrfr'])[0]
            self.open_url('pb://forums?channel=' + quote(current, safe=''))
            return
        if action == 'forum-follow-add':
            account = (qs.get('account', [''])[0] or '').strip()
            channel = (qs.get('channel', [''])[0] or 'nostrfr').strip().lstrip('#').lower() or 'nostrfr'
            label = (qs.get('label', [''])[0] or '').strip()
            if account:
                try:
                    self._forum_add_follow(account, label=label)
                except Exception as e:
                    self._nostr_set_status('forums', False, L(f'Compte invalide: {e}'))
            self.open_url('pb://forums?channel=' + quote(channel, safe=''))
            return
        if action == 'forum-follow-remove':
            pubkey = (qs.get('pubkey', [''])[0] or '').strip()
            channel = (qs.get('channel', [''])[0] or 'nostrfr').strip().lstrip('#').lower() or 'nostrfr'
            if pubkey:
                self._forum_remove_follow(pubkey)
            self.open_url('pb://forums?channel=' + quote(channel, safe=''))
            return
        if action == 'forum-react':
            event_id = (qs.get('event_id', [''])[0] or '').strip()
            pubkey = (qs.get('pubkey', [''])[0] or '').strip()
            content = (qs.get('content', [''])[0] or '+').strip() or '+'
            channel = (qs.get('channel', [''])[0] or 'nostrfr').strip().lstrip('#').lower() or 'nostrfr'
            if not event_id:
                self.open_url('pb://forums?channel=' + quote(channel, safe=''))
                return
            tab = self.current_tab()
            if tab:
                tab._internal_uri = 'pb://feed'
                tab.webview.load_html(self.render_feed_unified(query={'mode': 'forums', 'channel': channel}, loading=True), None)
            self._nostr_react_forum_async(event_id, pubkey, content, channel=channel)
            return
        if action == 'forum-repost':
            event_id = (qs.get('event_id', [''])[0] or '').strip()
            channel = (qs.get('channel', [''])[0] or 'nostrfr').strip().lstrip('#').lower() or 'nostrfr'
            if not event_id:
                self.open_url('pb://forums?channel=' + quote(channel, safe=''))
                return
            tab = self.current_tab()
            if tab:
                tab._internal_uri = 'pb://feed'
                tab.webview.load_html(self.render_feed_unified(query={'mode': 'forums', 'channel': channel}, loading=True), None)
            self._nostr_repost_forum_async(event_id, channel=channel)
            return
        if action == 'forum-post':
            channel = (qs.get('channel', [''])[0] or 'nostrfr').strip().lstrip('#').lower() or 'nostrfr'
            msg = (qs.get('msg', [''])[0] or '').strip()
            reply_to = (qs.get('reply_to', [''])[0] or '').strip()
            reply_pubkey = (qs.get('reply_pubkey', [''])[0] or '').strip()
            root_id = (qs.get('root_id', [''])[0] or '').strip()
            if not msg:
                self._nostr_set_status('forums', False, L('Message requis.'))
                q = 'pb://forums?channel=' + quote(channel, safe='')
                if reply_to:
                    q += '&reply_to=' + quote(reply_to, safe='') + '&reply_pubkey=' + quote(reply_pubkey, safe='') + '&root_id=' + quote(root_id or reply_to, safe='')
                self.open_url(q)
                return
            tab = self.current_tab()
            if tab:
                tab._internal_uri = 'pb://feed'
                tab.webview.load_html(self.render_feed_unified(query={'mode': 'forums', 'channel': channel}, loading=True), None)
            self._nostr_post_forum_async(msg, channel=channel, reply_to=reply_to, root_id=root_id, reply_pubkey=reply_pubkey)
            return
        if action == 'feed-publish':
            kind = (qs.get('kind', [''])[0] or L('note')).strip().lower()
            msg = (qs.get('msg', [''])[0] or '').strip()
            title = (qs.get('title', [''])[0] or '').strip()
            summary = (qs.get('summary', [''])[0] or '').strip()
            image = (qs.get('image', [''])[0] or '').strip()
            reply_to = (qs.get('reply_to', [''])[0] or '').strip()
            reply_pubkey = (qs.get('reply_pubkey', [''])[0] or '').strip().lower()
            root_id = (qs.get('root_id', [''])[0] or '').strip() or reply_to
            back_mode = (qs.get('mode', [''])[0] or 'following').strip().lower()
            if back_mode not in ('discover', 'following', 'articles', 'forums', 'ads'):
                back_mode = 'following'
            if kind == 'article' and not reply_to and not title:
                self.open_url('pb://feed?mode=articles&ok=0&msg=' + quote(L('Titre requis pour un article.')))
                return
            if not msg:
                self.open_url('pb://feed?mode=' + quote(back_mode, safe='') + '&ok=0&msg=' + quote(L('Message requis.')))
                return
            tab = self.current_tab()
            if tab:
                tab._internal_uri = 'pb://feed'
                tab.webview.load_html(self.render_feed_unified(query={'mode': 'forums' if reply_to else back_mode}, loading=True), None)
            self._nostr_publish_feed_async(kind, msg, title=title, summary=summary, image=image, reply_to=reply_to,
                                           reply_pubkey=reply_pubkey, root_id=root_id, mode=back_mode)
            return
        if action == 'contact-scan-qr':
            decoded = ''
            try:
                decoded = self._nostr_scan_qr_dialog()
            except Exception:
                decoded = ''
            if decoded:
                self.open_url('pb://contacts?account=' + quote(decoded.strip(), safe=''))
            else:
                self.open_url('pb://contacts')
            return
        if action == 'feed-sync':
            q = {}
            for k in ('mode', 'tag', 'q'):
                v = (qs.get(k, [''])[0] or '').strip()
                if v:
                    q[k] = v
            tab = self.current_tab()
            if tab:
                tab._internal_uri = 'pb://feed'
                tab.webview.load_html(self.render_feed_unified(query=q, loading=True), None)
            self._nostr_refresh_feed_async(q)
            return
        if action in ('feed-follow', 'feed-unfollow'):
            account = (qs.get('pubkey', [''])[0] or '').strip()
            q = {}
            for k in ('mode', 'tag', 'q'):
                v = (qs.get(k, [''])[0] or '').strip()
                if v:
                    q[k] = v
            if not account:
                self.open_url('pb://feed')
                return
            try:
                from core import nostr_client as nc_ctx
                pk = nc_ctx.normalize_pubkey(account)
            except Exception:
                pk = account.lower()
            try:
                from core import follows as fl
                if action == 'feed-follow':
                    fl.add_follow(self.base_dir, pk)
                else:
                    fl.remove_follow(self.base_dir, pk)
            except Exception as e:
                self._message(L('Abonnements'), str(e))
            self._feed_reload(q)
            return
        if action == 'contact-add':
            account = (qs.get('account', [''])[0] or '').strip()
            pseudo = (qs.get('pseudo', [''])[0] or '').strip()
            first_name = (qs.get('first_name', [''])[0] or '').strip()
            last_name = (qs.get('last_name', [''])[0] or '').strip()
            name = pseudo or (qs.get('name', [''])[0] or '').strip()
            note = (qs.get('note', [''])[0] or '').strip()
            if not account:
                self.open_url('pb://contacts?ok=0&msg=' + quote(L('Compte requis (npub, nprofile ou hex).'), safe=''))
                return
            try:
                from core import nostr_client as nc
                pk = nc.normalize_pubkey(account)
            except Exception as e:
                self.open_url('pb://contacts?ok=0&msg=' + quote(L(f'Compte invalide : {e}'), safe=''))
                return
            npub = ''
            try:
                from core.nostr_nip import nip19_encode
                npub = nip19_encode('npub', bytes.fromhex(pk))
            except Exception:
                npub = ''
            display = ''
            try:
                from core import nostr_client as nc
                prof = nc.get_profiles(self.base_dir, [pk]).get(pk, {}) or {}
                display = str(prof.get('display_name') or prof.get('name') or '').strip()
            except Exception:
                display = ''
            full_name = (first_name + ' ' + last_name).strip()
            nickname = name or full_name
            display_name = full_name or display or nickname
            from core.storage import set_contact_details
            set_contact_details(self.base_dir, pk, nickname=nickname or None, notes=note, npub=npub,
                                display_name=(display_name or None))
            self.open_url('pb://contacts?ok=1&msg=' + quote(L('Contact ajouté.'), safe=''))
            return
        if action == 'contact-edit':
            pk = (qs.get('pubkey', [''])[0] or '').strip()
            hint = (qs.get('name', [''])[0] or '').strip()
            saved = False
            try:
                saved = self._contact_edit_dialog(pk, hint=hint)
            except Exception as e:
                self._message(L('Contact'), str(e))
            if saved:
                tab = self.current_tab()
                uri = getattr(tab, '_internal_uri', '') if tab else ''
                try:
                    if (uri or '').startswith('pb://contacts'):
                        tab.webview.load_html(self.render_contacts_page(query={'ok': '1', 'msg': L('Contact enregistré.')}), None)
                    elif (uri or '').startswith('pb://feed'):
                        tab.webview.load_html(self.render_feed_unified(query={'mode': 'ads'}), None)
                except Exception:
                    pass
            return
        if action == 'contact-delete':
            pk = (qs.get('pubkey', [''])[0] or '').strip()
            ok = False
            try:
                from core.storage import delete_contact_by_pubkey
                ok = delete_contact_by_pubkey(self.base_dir, pk)
            except Exception as e:
                self.open_url('pb://contacts?ok=0&msg=' + quote(str(e), safe=''))
                return
            self.open_url('pb://contacts?ok=1&msg=' + quote(L('Contact supprimé.') if ok else L('Contact introuvable.'), safe=''))
            return
        if action == 'trust-refresh':
            pk = (qs.get('pubkey', [''])[0] or '').strip()
            if pk:
                keys = [pk]
            else:
                keys = []
                try:
                    from core.storage import list_contacts
                    keys = [str(c.get('nostr_pubkey') or '') for c in list_contacts(self.base_dir, limit=100) if str(c.get('nostr_pubkey') or '').strip()]
                except Exception:
                    keys = []
            if not keys:
                self.open_url('pb://contacts?ok=0&msg=' + quote(L('Aucun contact Nostr à recalculer.'), safe=''))
                return
            self._nostr_set_status('contacts', True, L('Calcul des scores de confiance…'))
            tab = self.current_tab()
            if tab:
                tab._internal_uri = 'pb://contacts'
                tab.webview.load_html(self.render_contacts_page(), None)
            self._trust_refresh_async(keys)
            return
        if action == 'ads-sync':
            q = {}
            for k in ('q', 'tag', 'sort', 'mine'):
                v = (qs.get(k, [''])[0] or '').strip()
                if v:
                    q[k] = v
            tab = self.current_tab()
            if tab:
                tab._internal_uri = 'pb://feed'
                tab.webview.load_html(self.render_feed_unified(query=dict(q, mode='ads'), loading=True), None)
            self._nostr_refresh_ads_async(q)
            return
        if action == 'ads-locate':
            target = (qs.get('target', [''])[0] or 'near').strip()
            radius_q = (qs.get('radius', [''])[0] or '').strip()
            mode = (qs.get('mode', [''])[0] or 'geoclue').strip().lower()
            if mode not in ('ip', 'geoclue', 'weather'):
                mode = 'geoclue'
            if mode == 'ip':
                from core import nostr_listings as _nl
                _prefs = _nl.load_ads_prefs(self.base_dir)
                if not bool(_prefs.get('ip_consent')):
                    if not self._confirm_ip_locate():
                        self.open_url('pb://ads')
                        return
                    _prefs['ip_consent'] = True
                    _nl.save_ads_prefs(self.base_dir, _prefs)
            if target == 'compose':
                nxt = 'pb://ads?located=1&compose=1'
                if radius_q:
                    nxt += '&radius=' + quote(radius_q, safe='')
            else:
                nxt = 'pb://ads?near=1&sort=distance&refresh=1'
                if radius_q:
                    nxt += '&radius=' + quote(radius_q, safe='')
            tab = self.current_tab()
            if tab:
                tab._internal_uri = 'pb://feed'
                label = L('Recherche de votre position (IP)…') if mode == 'ip' else (
                    L('Utilisation de votre ville météo…') if mode == 'weather' else L('Recherche de votre position…')
                )
                tab.webview.load_html(
                    self.render_feed_unified(query={'mode': 'ads', 'ok': '1', 'msg': label}, loading=True),
                    None,
                )
            self._ads_locate_async(nxt, mode=mode)
            return
        if action == 'ads-near':
            radius_q = (qs.get('radius', [''])[0] or '').strip()
            from core import nostr_listings as nl
            prefs = nl.load_ads_prefs(self.base_dir)
            try:
                have = prefs.get('my_lat') is not None and prefs.get('my_lon') is not None
                age = time.time() - float(prefs.get('my_at') or 0)
            except (TypeError, ValueError):
                have, age = False, 0.0
            nxt = 'pb://ads?near=1&sort=distance&refresh=1'
            if radius_q:
                nxt += '&radius=' + quote(radius_q, safe='')
            if have and age < 3600:
                self.open_url(nxt)
                return
            tab = self.current_tab()
            if tab:
                tab._internal_uri = 'pb://feed'
                tab.webview.load_html(
                    self.render_feed_unified(query={'mode': 'ads', 'ok': '1', 'msg': L('Recherche de votre position…')}, loading=True),
                    None,
                )
            self._ads_locate_async(nxt)
            return
        if action == 'ads-forget-position':
            from core import nostr_listings as nl
            prefs = nl.load_ads_prefs(self.base_dir)
            for k in ('my_lat', 'my_lon', 'my_accuracy', 'my_at', 'my_mode', 'my_place', 'my_city', 'my_country', 'my_country_code', 'my_region'):
                prefs.pop(k, None)
            nl.save_ads_prefs(self.base_dir, prefs)
            self.open_url('pb://ads?ok=1&msg=' + quote(L('Position oubliée (elle reste dans les annonces déjà publiées).'), safe=''))
            return
        if action == 'ads-publish':
            def ads_field(name):
                return (qs.get(name, [''])[0] or '').strip()
            image = ads_field('image')
            coords = ads_field('coords')
            geohash_in = ads_field('geohash')
            try:
                geo_precision = int(ads_field('geo_precision') or 5)
            except ValueError:
                geo_precision = 5
            if geo_precision not in (2, 3, 4, 5, 6):
                geo_precision = 5
            lat = lon = None
            if coords:
                import re as _re
                nums = _re.findall(r'-?\d+(?:[.,]\d+)?', coords)
                if len(nums) >= 2:
                    try:
                        lat = float(nums[0].replace(',', '.'))
                        lon = float(nums[1].replace(',', '.'))
                    except ValueError:
                        lat = lon = None
            fields = {
                'title': ads_field('title'),
                'summary': ads_field('summary'),
                'content': ads_field('content'),
                'price': ads_field('price'),
                'currency': ads_field('currency'),
                'frequency': ads_field('frequency'),
                'location': ads_field('location'),
                'categories': ads_field('categories'),
                'images': [image] if image else [],
                'status': 'active',
                'geohash': geohash_in,
                'lat': lat,
                'lon': lon,
                'geo_precision': geo_precision,
            }
            err = ''
            if not fields['title'] or not fields['content']:
                err = L('Titre et description sont requis.')
            elif image and not image.startswith(('https://', 'http://')):
                err = "L'URL de l'image doit commencer par https://."
            elif coords and (lat is None or lon is None):
                err = L('Position invalide. Format attendu : 48.8566, 2.3522')
            elif lat is not None and not (-90.0 <= lat <= 90.0):
                err = L('Latitude invalide (entre -90 et 90).')
            elif lon is not None and not (-180.0 <= lon <= 180.0):
                err = L('Longitude invalide (entre -180 et 180).')
            elif geohash_in:
                from core import geohash as _gh
                if not _gh.is_geohash(geohash_in):
                    err = L('Geohash invalide (exemple : u09tv).')
            if err:
                self._nostr_set_status('ads', False, err)
                self.open_url('pb://ads?ok=0&msg=' + quote(err, safe='') + '&compose=1')
                return
            try:
                from core import nostr_listings as nl
                prefs = nl.load_ads_prefs(self.base_dir)
                prefs['geo_precision'] = geo_precision
                if lat is not None and lon is not None:
                    prefs['my_lat'] = lat
                    prefs['my_lon'] = lon
                    prefs['my_at'] = int(time.time())
                nl.save_ads_prefs(self.base_dir, prefs)
            except Exception:
                pass
            tab = self.current_tab()
            if tab:
                tab._internal_uri = 'pb://feed'
                tab.webview.load_html(self.render_feed_unified(query={'mode': 'ads'}, loading=True), None)
            self._nostr_publish_listing_async(fields)
            return
        if action in ('ads-delete', 'ads-status'):
            listing_d = (qs.get('d', [''])[0] or '').strip()
            q = {}
            for k in ('q', 'tag', 'sort', 'mine'):
                v = (qs.get(k, [''])[0] or '').strip()
                if v:
                    q[k] = v
            status = (qs.get('status', [''])[0] or '').strip().lower()
            if not listing_d:
                self.open_url('pb://ads')
                return
            tab = self.current_tab()
            if tab:
                tab._internal_uri = 'pb://feed'
                tab.webview.load_html(self.render_feed_unified(query=dict(q, mode='ads'), loading=True), None)
            self._nostr_listing_action_async(
                'delete' if action == 'ads-delete' else 'status',
                listing_d,
                status=status or 'sold',
                query=q,
            )
            return
        if action in ('weather-save-place', 'weather-del-place'):
            from core import weather as _wx
            prefs = load_weather_prefs(self.base_dir)
            if action == 'weather-save-place':
                changed = _wx.save_current_place(prefs)
            else:
                try:
                    changed = _wx.remove_saved_place(prefs, int(qs.get('i', [''])[0]))
                except (TypeError, ValueError):
                    changed = False
            if changed:
                save_weather_prefs(self.base_dir, prefs)
            self.open_url('pb://weather')
            return
        if action == 'weather-set-place':
            name = (qs.get('name', [''])[0] or '').strip()
            try:
                lat = float(qs.get('lat', [''])[0])
                lon = float(qs.get('lon', [''])[0])
            except (TypeError, ValueError):
                lat = lon = None
            if name and lat is not None and lon is not None:
                prefs = load_weather_prefs(self.base_dir)
                prefs.update({
                    'query': name,
                    'label': name,
                    'latitude': lat,
                    'longitude': lon,
                    'resolved_query': name,
                })
                save_weather_prefs(self.base_dir, prefs)
                try:
                    self.weather_cache.pop('current', None)
                except Exception:
                    pass
                self.weather_cache['error'] = ''
                self.open_url('pb://weather?refresh=1')
            return

    def _set_protection_level(self):
        dialog = Gtk.Dialog(title=L("Protection level"), transient_for=self, flags=0)
        dialog.add_button(L("Cancel"), Gtk.ResponseType.CANCEL)
        dialog.add_button(L("Apply"), Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(10)
        box.set_spacing(8)
        combo = Gtk.ComboBoxText()
        for level in ["standard", "strict", "off"]:
            combo.append(level, level.capitalize())
        combo.set_active_id(self.settings.protection_level if self.settings.protection_level in {"standard","strict","off"} else "standard")
        box.pack_start(Gtk.Label(label=L("Choose protection level:")), False, False, 0)
        box.pack_start(combo, False, False, 0)
        box.pack_start(Gtk.Label(label=L("Standard: block ads/trackers.\nStrict: block + HTTPS-only.\nOff: no blocking.")), False, False, 0)
        dialog.show_all()
        resp = dialog.run()
        level = combo.get_active_id() or "standard"
        dialog.destroy()
        if resp != Gtk.ResponseType.OK:
            return
        self.settings.protection_level = level
        if level == "off":
            self.settings.adblock_enabled = False
        elif level == "standard":
            self.settings.adblock_enabled = True
        elif level == "strict":
            self.settings.adblock_enabled = True
            self.settings.https_only = True
        self._rebuild_blocker_and_filters()
        self._save_settings_quiet()
        self._message(L("Protection level"), L(f"Protection level set to: {level.capitalize()}"))

    def _choose_search_engine(self):
        dialog = Gtk.Dialog(title=L("Search engine"), transient_for=self, flags=0)
        dialog.add_button(L("Cancel"), Gtk.ResponseType.CANCEL)
        dialog.add_button(L("Apply"), Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(10)
        box.set_spacing(8)
        combo = Gtk.ComboBoxText()
        for name in SEARCH_ENGINES.keys():
            combo.append(name, name)
        combo.set_active_id(self.settings.search_name if self.settings.search_name in SEARCH_ENGINES else "ProAppli Search")
        box.pack_start(Gtk.Label(label=L("Default search engine:")), False, False, 0)
        box.pack_start(combo, False, False, 0)
        dialog.show_all()
        resp = dialog.run()
        name = combo.get_active_id() or "ProAppli Search"
        dialog.destroy()
        if resp != Gtk.ResponseType.OK:
            return
        self.settings.search_name = name
        self.settings.search_url = SEARCH_ENGINES.get(name, SEARCH_ENGINES["ProAppli Search"])
        self._save_settings_quiet()
        self._message(L("Search engine"), L(f"Default search engine: {name}"))

    def _update_blocklists(self):
        # Use configured URL or ask user.
        dialog = Gtk.Dialog(title=L("Update blocklist"), transient_for=self, flags=0)
        dialog.add_button(L("Cancel"), Gtk.ResponseType.CANCEL)
        dialog.add_button(L("Update"), Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(10)
        box.set_spacing(8)
        box.pack_start(Gtk.Label(label=L("Blocklist URL (hosts or ABP domain rules):")), False, False, 0)
        entry = Gtk.Entry()
        entry.set_text(self.settings.custom_blocklist_url or "https://raw.githubusercontent.com/StevenBlack/hosts/master/hosts")
        entry.set_width_chars(60)
        box.pack_start(entry, False, False, 0)
        box.pack_start(Gtk.Label(label=L("The list is downloaded and cached locally.")), False, False, 0)
        dialog.show_all()
        resp = dialog.run()
        url = entry.get_text().strip()
        dialog.destroy()
        if resp != Gtk.ResponseType.OK or not url:
            return
        self.settings.custom_blocklist_url = url

        def work():
            try:
                cache = list_cache_dir(self.base_dir) / "custom-online.txt"
                count, src = update_list_from_url(url, cache)
                if "custom-online" not in self.settings.enabled_blocklists:
                    self.settings.enabled_blocklists.append("custom-online")
                GLib.idle_add(self._after_blocklist_update, count, src, None)
            except Exception as e:
                GLib.idle_add(self._after_blocklist_update, 0, url, str(e))

        threading.Thread(target=work, daemon=True).start()
        self._message(L("Updating blocklist"), L("Downloading blocklist in background. You will be notified when done."))

    def _after_blocklist_update(self, count, src, err):
        if err:
            self._message(L("Blocklist update failed"), f"{src}\n\n{err}")
            return False
        self._rebuild_blocker_and_filters()
        self._save_settings_quiet()
        self._message(L("Blocklist updated"), L(f"Loaded {count} domains from:\n{src}"))
        return False

    def _choose_dns_resolver(self):
        dialog = Gtk.Dialog(title="DNS resolver (DoH)", transient_for=self, flags=0)
        dialog.add_button(L("Cancel"), Gtk.ResponseType.CANCEL)
        dialog.add_button(L("Apply"), Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(10)
        box.set_spacing(8)

        combo = Gtk.ComboBoxText()
        for name in DNS_PRESETS.keys():
            combo.append(name, name)
        # select custom if current not preset
        current = self.settings.doh_endpoint
        preset_name = "Custom"
        for name, url in DNS_PRESETS.items():
            if url and url == current:
                preset_name = name
                break
        if current and preset_name == "Custom":
            pass
        combo.set_active_id(preset_name)
        box.pack_start(Gtk.Label(label="DNS over HTTPS endpoint:"), False, False, 0)
        box.pack_start(combo, False, False, 0)

        entry = Gtk.Entry()
        entry.set_text(current)
        entry.set_placeholder_text("https://dns.example.com/dns-query")
        box.pack_start(Gtk.Label(label=L("Custom endpoint (used when Custom is selected):")), False, False, 0)
        box.pack_start(entry, False, False, 0)
        dialog.show_all()
        resp = dialog.run()
        selected = combo.get_active_id() or "Custom"
        custom = entry.get_text().strip()
        dialog.destroy()
        if resp != Gtk.ResponseType.OK:
            return
        if selected == "Custom":
            if custom:
                self.settings.doh_endpoint = custom
        else:
            url = DNS_PRESETS.get(selected, "")
            if url:
                self.settings.doh_endpoint = url
            elif custom:
                self.settings.doh_endpoint = custom
        self._save_settings_quiet()
        self._message("DNS resolver", f"DoH endpoint set to:\n{self.settings.doh_endpoint}\n\nNote: used by core DNS test/checks. WebKit network DNS integration is a next step (system resolver still used by WebKit in this MVP).")

    def _show_blocked_stats(self):
        rows = blocked_stats(self.base_dir, limit=100)
        if not rows:
            self._message(L("Blocked domains"), L("No blocked requests recorded yet."))
            return
        lines = [L("Top blocked domains (local stats):"), ""]
        for host, count in rows[:50]:
            lines.append(f"{count:>5}  {host}")
        self._message(L("Blocked domains"), "\n".join(lines))

    def _show_history(self):
        dialog = Gtk.Dialog(title=L("History (local)"), transient_for=self, flags=0)
        dialog.add_button(L("Close"), Gtk.ResponseType.CLOSE)
        dialog.add_button(L("Clear history"), Gtk.ResponseType.REJECT)
        dialog.add_button(L("Open selected"), Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(8)
        box.set_spacing(6)

        store = Gtk.ListStore(str, str, str)  # when, title, url
        for when, title, url in list_history(self.base_dir, limit=300):
            store.append([when, title, url])
        tree = Gtk.TreeView(model=store)
        tree.set_headers_visible(True)
        for i, col_title in enumerate([L("When"), L("Title"), "URL"]):
            renderer = Gtk.CellRendererText()
            col = Gtk.TreeViewColumn(col_title, renderer, text=i)
            col.set_resizable(True)
            col.set_expand(i == 2)
            tree.append_column(col)
        scroll = Gtk.ScrolledWindow()
        scroll.set_min_content_height(260)
        scroll.set_min_content_width(760)
        scroll.add(tree)
        box.pack_start(scroll, True, True, 0)
        box.pack_start(Gtk.Label(label=L("History is stored locally (SQLite). Private tabs are not recorded.")), False, False, 0)
        dialog.show_all()
        while True:
            resp = dialog.run()
            sel = tree.get_selection()
            model, it = sel.get_selected()
            if resp == Gtk.ResponseType.OK and it is not None:
                url = model[it][2]
                dialog.destroy()
                self.open_url(url)
                return
            if resp == Gtk.ResponseType.REJECT:
                clear_history(self.base_dir)
                model.clear()
                continue
            break
        dialog.destroy()

    def _export_data(self):
        dialog = Gtk.Dialog(title=L("Export data"), transient_for=self, flags=0)
        dialog.add_button(L("Cancel"), Gtk.ResponseType.CANCEL)
        dialog.add_button(L("Export"), Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(10)
        box.set_spacing(8)
        folder = str(self.base_dir / "exports")
        box.pack_start(Gtk.Label(label=L("Export folder:")), False, False, 0)
        entry = Gtk.Entry()
        entry.set_text(folder)
        box.pack_start(entry, False, False, 0)
        box.pack_start(Gtk.Label(label=L("Exports settings.json, bookmarks.json and history.json (open formats).")), False, False, 0)
        dialog.show_all()
        resp = dialog.run()
        out_dir = Path(entry.get_text().strip() or folder)
        dialog.destroy()
        if resp != Gtk.ResponseType.OK:
            return
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / "settings.json").write_text((self.base_dir / "profiles" / "default" / "settings.json").read_text(encoding="utf-8") if (self.base_dir / "profiles" / "default" / "settings.json").exists() else "{}", encoding="utf-8")
            (out_dir / "bookmarks.json").write_text(json.dumps(as_dicts(load_bookmarks(self.base_dir)), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            hist = [{"visited_at": a, "title": b, "url": c} for a, b, c in list_history(self.base_dir, limit=5000)]
            (out_dir / "history.json").write_text(json.dumps(hist, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            self._message(L("Export complete"), L(f"Exported to:\n{out_dir}"))
        except Exception as e:
            self._message(L("Export failed"), str(e))

    def _test_doh_current_site(self):
        host = self._current_host()
        if not host:
            self._message("DNS test", L("No site loaded."))
            return
        endpoint = self.settings.doh_endpoint

        def work():
            res = DohResolver(endpoint).resolve(host)
            GLib.idle_add(self._message, L("AdGuard DoH test"), f"Host: {host}\nEndpoint: {endpoint}\nSource: {res.source}\nBlocked: {res.blocked}\nAddresses: {', '.join(res.addresses) or '(none)'}")

        threading.Thread(target=work, daemon=True).start()

    def _clear_data_for_current_site(self):
        host = self._current_host()
        if not host:
            self._message(L("Clear site data"), L("No site loaded."))
            return
        manager = self.web_context.get_website_data_manager()
        types = (
            WebKit2.WebsiteDataTypes.COOKIES
            | WebKit2.WebsiteDataTypes.DISK_CACHE
            | WebKit2.WebsiteDataTypes.LOCAL_STORAGE
            | WebKit2.WebsiteDataTypes.SESSION_STORAGE
            | WebKit2.WebsiteDataTypes.INDEXEDDB_DATABASES
            | WebKit2.WebsiteDataTypes.OFFLINE_APPLICATION_CACHE
        )

        def on_fetch(mgr, result):
            try:
                records = mgr.fetch_finish(result)
            except Exception as e:
                self._message(L("Clear site data"), L(f"Could not fetch site data: {e}"))
                return
            matched = []
            for rec in records:
                try:
                    name = rec.get_name() or ""
                except Exception:
                    name = ""
                if name == host or name.endswith('.' + host):
                    matched.append(rec)
            if not matched:
                self._message(L("Clear site data"), L(f"No stored data found for {host}."))
                return
            try:
                mgr.remove(types, matched, None, self._on_site_data_removed, host)
            except Exception as e:
                self._message(L("Clear site data"), L(f"Could not remove site data: {e}"))

        try:
            manager.fetch(types, None, on_fetch)
        except Exception as e:
            # fallback
            self._message(L("Clear site data"), L(f"Per-site clear unavailable ({e}). Use global clear from menu."))

    def _on_site_data_removed(self, mgr, result, host):
        try:
            mgr.remove_finish(result)
            self._message(L("Clear site data"), L(f"Stored data cleared for {host}."))
        except Exception as e:
            self._message(L("Clear site data"), L(f"Could not clear data for {host}: {e}"))

    def _show_nostr_identity(self):
        # Backward-compatible entry point now opens identity manager.
        self._show_identities_dialog()

    def _avatar_pixbuf(self, ident, size: int = 48):
        """Load (or generate) the avatar of an identity as a GdkPixbuf.Pixbuf."""
        try:
            # Single rule: avatar = deterministic drawing from the npub.
            try:
                from core.avatars import render_avatar_svg
                svg = render_avatar_svg(f"{ident.npub or ident.id}", DEFAULT_AVATAR_STYLE)
                loader = GdkPixbuf.PixbufLoader.new()
                loader.write(svg.encode("utf-8"))
                loader.close()
                pix = loader.get_pixbuf()
                if pix is not None:
                    return pix
            except Exception:
                pass
            path = None
            if ident.avatar_path:
                cand = self.base_dir / ident.avatar_path
                if cand.exists():
                    path = cand
            if path is None:
                path = generate_avatar(
                    self.base_dir,
                    ident.id,
                    f"{ident.npub or ident.id}",
                    DEFAULT_AVATAR_STYLE,
                )
                ident.avatar_path = str(path.relative_to(self.base_dir))
                upsert_identity(self.identity_store, ident)
                save_identity_store(self.base_dir, self.identity_store)
            if Rsvg is not None:
                handle = Rsvg.Handle.new_from_file(str(path))
                dim = handle.get_dimensions()
                ratio = float(size) / float(max(dim.width, dim.height, 1))
                surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
                ctx = cairo.Context(surface)
                ctx.scale(ratio, ratio)
                handle.render_cairo(ctx)
                pixbuf = Gdk.pixbuf_get_from_surface(surface, 0, 0, size, size)
                if pixbuf:
                    return pixbuf
            # Fallback: GdkPixbuf (may lack SVG support on some systems)
            return GdkPixbuf.Pixbuf.new_from_file_at_size(str(path), size, size)
        except Exception:
            return None

    def _create_identity_dialog(self):
        dialog = Gtk.Dialog(title=L("Créer un compte (Nostr + I2P)"), transient_for=self, flags=0)
        dialog.add_button(L("Cancel"), Gtk.ResponseType.CANCEL)
        dialog.add_button(L("Créer"), Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(10)
        box.set_spacing(8)

        name_entry = Gtk.Entry()
        name_entry.set_placeholder_text(L("Nom (ex: Camille)"))
        role_entry = Gtk.Entry()
        role_entry.set_placeholder_text(L("Rôle / libellé (ex: perso, famille, anonyme)"))
        preview = Gtk.Image()
        preview.set_pixel_size(64)

        # Pre-generate the Nostr keys so the avatar preview is already based on the final npub.
        pre_npub = ""
        pre_nsec = ""
        try:
            from core.nostr_nip import keypair_nip19
            pre_nsec, pre_npub, _sk, _pk = keypair_nip19()
        except Exception:
            pre_npub = ""
            pre_nsec = ""

        def _update_preview(*_args):
            # Avatar derived from the npub (unique identity), not the nickname.
            try:
                seed = pre_npub or "preview"
                svg = render_avatar_svg(seed, DEFAULT_AVATAR_STYLE)
                loader = GdkPixbuf.PixbufLoader.new()
                loader.write(svg.encode("utf-8"))
                loader.close()
                pix = loader.get_pixbuf()
                if pix:
                    preview.set_from_pixbuf(pix)
            except Exception:
                pass

        _update_preview()

        grid = Gtk.Grid(column_spacing=8, row_spacing=8)
        grid.attach(Gtk.Label(label=L("Nom")), 0, 0, 1, 1)
        grid.attach(name_entry, 1, 0, 1, 1)
        grid.attach(Gtk.Label(label=L("Rôle")), 0, 1, 1, 1)
        grid.attach(role_entry, 1, 1, 1, 1)
        grid.attach(Gtk.Label(label=L("Aperçu avatar")), 0, 2, 1, 1)
        grid.attach(preview, 1, 2, 1, 1)
        box.pack_start(grid, False, False, 0)
        box.pack_start(Gtk.Label(label=L("Crée simultanément: identité Nostr locale + compte I2P local (enregistrement).\nAvatar généré localement (sans réseau).")), False, False, 0)
        dialog.show_all()
        resp = dialog.run()
        name = name_entry.get_text().strip()
        role = role_entry.get_text().strip()
        style = DEFAULT_AVATAR_STYLE
        dialog.destroy()
        if resp != Gtk.ResponseType.OK:
            return
        if not name:
            self._message(L("Compte"), L("Nom requis."))
            return
        ident = create_identity(name=name, role=role, avatar_style=style)
        if pre_npub and pre_nsec:
            ident.npub = pre_npub
            ident.nsec = pre_nsec
        try:
            p = generate_avatar(self.base_dir, ident.id, f"{ident.npub or ident.id}", style)
            ident.avatar_path = str(p.relative_to(self.base_dir))
        except Exception:
            ident.avatar_path = ""
        upsert_identity(self.identity_store, ident)
        self.identity_store.active_id = ident.id
        save_identity_store(self.base_dir, self.identity_store)
        self.identity = ident
        self._message(L("Compte créé"), f"{ident.label}\n\nNostr: {ident.npub}\nI2P: {ident.i2p_name} ({'créé' if ident.i2p_created else 'non créé'})\nAvatar: {ident.avatar_path or '(non généré)'}")

    def _show_identities_dialog(self):
        dialog = Gtk.Dialog(title=L("Identités / comptes (Nostr + I2P)"), transient_for=self, flags=0)
        dialog.add_button(L("Fermer"), Gtk.ResponseType.CLOSE)
        dialog.add_button(L("Activer"), Gtk.ResponseType.OK)
        dialog.add_button(L("Copier npub"), 100)
        dialog.add_button(L("Importer nsec"), 101)
        dialog.add_button(L("Modifier"), 102)
        dialog.add_button(L("Supprimer"), Gtk.ResponseType.REJECT)
        box = dialog.get_content_area()
        box.set_border_width(8)
        box.set_spacing(6)

        # id, label, npub, i2p, avatar_path, active, pixbuf, style
        store = Gtk.ListStore(str, str, str, str, str, str, GdkPixbuf.Pixbuf, str)
        def refill():
            store.clear()
            active = get_active_identity(self.identity_store)
            for ident in self.identity_store.identities:
                pix = self._avatar_pixbuf(ident, 48)
                is_active = bool(active and ident.id == active.id)
                store.append([
                    ident.id,
                    ident.label,
                    ident.npub,
                    (ident.i2p_destination[:24] + '...') if ident.i2p_destination else '',
                    ident.avatar_path,
                    '✓' if is_active else '',
                    pix,
                    ident.avatar_style,
                ])
        refill()
        tree = Gtk.TreeView(model=store)
        tree.set_headers_visible(True)
        tree.set_rules_hint(True)
        try:
            tree.set_tooltip_column(4)
        except Exception:
            pass
        # Avatar column (image)
        col_pix = Gtk.TreeViewColumn("Avatar", Gtk.CellRendererPixbuf(), pixbuf=6)
        col_pix.set_resizable(False)
        tree.append_column(col_pix)
        for col_title, src, expand in [("Actif", 5, False), (L("Compte"), 1, True), ("Nostr (npub)", 2, True), ("I2P destination", 3, True)]:
            renderer = Gtk.CellRendererText()
            if col_title == "Actif":
                renderer.set_property("foreground", "#1a9a4a")
                renderer.set_property("weight", 700)
                renderer.set_property("scale", 1.4)
                renderer.set_property("xalign", 0.5)
            renderer.set_property("ellipsize", 3)
            col = Gtk.TreeViewColumn(col_title, renderer, text=src)
            col.set_resizable(True)
            col.set_expand(expand)
            if col_title == "Actif":
                col.set_min_width(60)
            tree.append_column(col)

        # Large preview of the selected account
        preview_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        big_image = Gtk.Image()
        big_image.set_pixel_size(128)
        big_label = Gtk.Label(label="")
        big_label.set_xalign(0)
        preview_box.pack_start(big_image, False, False, 0)
        preview_box.pack_start(big_label, True, True, 0)
        box.pack_start(preview_box, False, False, 0)

        def _on_sel_changed(sel):
            model, it = sel.get_selected()
            if it is None:
                return
            ident_id = model[it][0]
            ident = next((x for x in self.identity_store.identities if x.id == ident_id), None)
            if not ident:
                return
            pix = self._avatar_pixbuf(ident, 128)
            if pix:
                big_image.set_from_pixbuf(pix)
            big_label.set_text(
                f"{ident.label}\n"
                f"Nostr npub : {ident.npub or '-'}\n"
                f"Avatar : {Path(ident.avatar_path).name if ident.avatar_path else '(non généré)'}  ·  style {ident.avatar_style}\n"
                f"Dossier : {self.base_dir / 'profiles' / 'default' / 'avatars'}"
            )
        tree.get_selection().connect("changed", _on_sel_changed)
        scroll = Gtk.ScrolledWindow()
        scroll.set_min_content_height(260)
        scroll.set_min_content_width(900)
        scroll.add(tree)
        box.pack_start(scroll, True, True, 0)
        box.pack_start(Gtk.Label(label=L("Local uniquement. Nostr = vraie clé locale (npub/nsec) + NIP-07 getPublicKey/signEvent (MVP). I2P = compte local appairé (destination placeholder; intégration router i2pd à brancher).")), False, False, 0)
        dialog.show_all()

        while True:
            resp = dialog.run()
            sel = tree.get_selection()
            model, it = sel.get_selected()
            if it is None and resp in (Gtk.ResponseType.OK, Gtk.ResponseType.APPLY, Gtk.ResponseType.REJECT, 102):
                continue
            if resp == Gtk.ResponseType.OK and it is not None:
                ident_id = model[it][0]
                set_active_identity(self.identity_store, ident_id)
                save_identity_store(self.base_dir, self.identity_store)
                self.identity = get_active_identity(self.identity_store)
                self._message(L("Compte actif"), L(f"Compte actif: {self.identity.label if self.identity else '-'}"))
                refill()
                continue
            if resp == 103 and it is not None:
                ident_id = model[it][0]
                ident = next((x for x in self.identity_store.identities if x.id == ident_id), None)
                if ident:
                    try:
                        p = generate_avatar(self.base_dir, ident.id, f"{ident.npub or ident.id}", DEFAULT_AVATAR_STYLE)
                        ident.avatar_path = str(p.relative_to(self.base_dir))
                        upsert_identity(self.identity_store, ident)
                        save_identity_store(self.base_dir, self.identity_store)
                        refill()
                        for row in store:
                            if row[0] == ident_id:
                                tree.get_selection().select_iter(row.iter)
                                break
                    except Exception:
                        pass
                continue
            if resp == 102 and it is not None:
                ident_id = model[it][0]
                ident = next((x for x in self.identity_store.identities if x.id == ident_id), None)
                if ident:
                    dlg = Gtk.Dialog(title=L("Modifier le profil"), transient_for=dialog, flags=0)
                    dlg.add_button(L("Annuler"), Gtk.ResponseType.CANCEL)
                    dlg.add_button(L("Enregistrer"), Gtk.ResponseType.OK)
                    area = dlg.get_content_area()
                    area.set_border_width(10)
                    area.set_spacing(8)
                    name_entry = Gtk.Entry()
                    name_entry.set_text(ident.name or "")
                    role_entry = Gtk.Entry()
                    role_entry.set_text(ident.role or "")
                    area.pack_start(Gtk.Label(label=L("Nom / pseudo (publié sur Nostr)")), False, False, 0)
                    area.pack_start(name_entry, False, False, 0)
                    area.pack_start(Gtk.Label(label=L("Rôle (local, non publié)")), False, False, 0)
                    area.pack_start(role_entry, False, False, 0)
                    dlg.show_all()
                    r = dlg.run()
                    new_name = name_entry.get_text().strip()
                    new_role = role_entry.get_text().strip()
                    dlg.destroy()
                    if r == Gtk.ResponseType.OK and new_name:
                        changed = (new_name != ident.name) or (new_role != (ident.role or ""))
                        if changed:
                            ident.name = new_name
                            ident.role = new_role
                            upsert_identity(self.identity_store, ident)
                            save_identity_store(self.base_dir, self.identity_store)
                            refill()
                            try:
                                for row in store:
                                    if row[0] == ident_id:
                                        tree.get_selection().select_iter(row.iter)
                                        break
                            except Exception:
                                pass
                continue
            if resp == Gtk.ResponseType.APPLY and it is not None:
                ident_id = model[it][0]
                ident = next((x for x in self.identity_store.identities if x.id == ident_id), None)
                if ident:
                    # Nouveau tirage aléatoire du même style
                    ident.avatar_style = DEFAULT_AVATAR_STYLE
                    nonce = hashlib.sha256((ident.id + datetime.datetime.now().isoformat()).encode("utf-8")).hexdigest()[:8]
                    try:
                        p = generate_avatar(self.base_dir, ident.id, f"{ident.npub or ident.id}|{nonce}", DEFAULT_AVATAR_STYLE)
                        ident.avatar_path = str(p.relative_to(self.base_dir))
                    except Exception:
                        pass
                    upsert_identity(self.identity_store, ident)
                    save_identity_store(self.base_dir, self.identity_store)
                    refill()
                    # keep selection + refresh preview
                    try:
                        for row in store:
                            if row[0] == ident_id:
                                tree.get_selection().select_iter(row.iter)
                                break
                    except Exception:
                        pass
                continue
            if resp == 100 and it is not None:
                ident_id = model[it][0]
                ident = next((x for x in self.identity_store.identities if x.id == ident_id), None)
                if ident:
                    npub = (ident.npub or '').strip()
                    if not npub:
                        self._message("Nostr", L("Aucun npub disponible pour ce compte."))
                    else:
                        try:
                            cb = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
                            cb.set_text(npub, -1)
                            cb.store()
                        except Exception:
                            pass
                        self._message("Nostr", L("npub copié dans le presse-papiers.\n\n") + npub)
                continue
            if resp == 101:
                d2 = Gtk.Dialog(title=L("Importer une clé Nostr (nsec)"), transient_for=dialog, flags=0)
                d2.add_button(L("Annuler"), Gtk.ResponseType.CANCEL)
                d2.add_button(L("Importer"), Gtk.ResponseType.OK)
                b2 = d2.get_content_area(); b2.set_border_width(8); b2.set_spacing(6)
                b2.pack_start(Gtk.Label(label=L("Collez votre clé privée Nostr (nsec1...) depuis votre téléphone.\nUn nouveau compte est ajouté ; vos comptes actuels ne changent pas."), xalign=0), False, False, 0)
                e = Gtk.Entry()
                e.set_visibility(False)
                e.set_placeholder_text("nsec1...")
                e.set_width_chars(60)
                b2.pack_start(e, False, False, 0)
                name_e = Gtk.Entry()
                name_e.set_placeholder_text(L("Nom du compte (facultatif)"))
                b2.pack_start(name_e, False, False, 0)
                show = Gtk.CheckButton(label=L("Afficher la clé"))
                show.connect("toggled", lambda w: e.set_visibility(w.get_active()))
                b2.pack_start(show, False, False, 0)
                d2.show_all()
                r2 = d2.run()
                val = (e.get_text() or '').strip()
                new_name = (name_e.get_text() or '').strip()
                d2.destroy()
                if r2 == Gtk.ResponseType.OK and val:
                    try:
                        from core.nostr import import_identity
                        ident, added = import_identity(self.identity_store, val, new_name)
                        save_identity_store(self.base_dir, self.identity_store)
                        refill()
                        try:
                            for row in store:
                                if row[0] == ident.id:
                                    tree.get_selection().select_iter(row.iter)
                                    break
                        except Exception:
                            pass
                        self._message(L("Nostr importé"), (L("Nouveau compte ajouté. Vos autres comptes n'ont pas changé.\nPour l'utiliser, choisissez « Activer ».")
                                                          if added else L("Ce compte est déjà sur cet ordinateur.")) + "\n\nnpub : " + ident.npub)
                    except Exception as ex:
                        self._message(L("Import Nostr impossible"), L("La clé n'a pas pu être importée.\n\nVérifiez que c'est bien un nsec valide (nsec1...).\n\nDétail: ") + str(ex))
                continue
            if resp == Gtk.ResponseType.REJECT and it is not None:
                ident_id = model[it][0]
                if len(self.identity_store.identities) <= 1:
                    self._message(L("Suppression"), L("Impossible de supprimer le dernier compte."))
                    continue
                remove_identity(self.identity_store, ident_id)
                save_identity_store(self.base_dir, self.identity_store)
                self.identity = get_active_identity(self.identity_store)
                refill()
                continue
            break
        dialog.destroy()

    def _clear_data(self):
        manager = self.web_context.get_website_data_manager()
        types = (
            WebKit2.WebsiteDataTypes.COOKIES
            | WebKit2.WebsiteDataTypes.DISK_CACHE
            | WebKit2.WebsiteDataTypes.LOCAL_STORAGE
            | WebKit2.WebsiteDataTypes.SESSION_STORAGE
            | WebKit2.WebsiteDataTypes.INDEXEDDB_DATABASES
            | WebKit2.WebsiteDataTypes.OFFLINE_APPLICATION_CACHE
        )
        manager.clear(types, 0, None, None, None)
        try:
            self._mail().clear_cache(self.base_dir)   # aperçus mail seulement (comptes conservés)
        except Exception:
            pass
        self.downloads_clear_history()
        self.settings.blocked_count = 0
        for tab in self._tabs:
            tab.blocked_requests = 0
        self.update_status()
        self._message(L("Browsing data cleared"), L("Cookies, cache and site storage were cleared for the normal profile.\nThe local mail preview cache was cleared too (mail accounts are kept)."))

    def _clear_history_stats(self):
        try:
            clear_history(self.base_dir)
            clear_blocked_events(self.base_dir)
        except Exception:
            pass
        self.downloads_clear_history()
        self._message(L("History cleared"), L("Local history and blocked-domain stats were cleared."))

    def _save_settings(self):
        self.settings.save(self.config_path)
        self.update_status()
        self._message(L("Settings saved"), str(self.config_path))

    def _show_about(self):
        self._message(
            "Private Browser (MVP Linux)",
            "Privacy-first browser prototype.\n"
            f"DNS endpoint (core): {self.settings.doh_endpoint}\n"
            "Adblock: WebKit content filter + URL policy checks\n"
            "Nostr: NIP-07 stub injected (key wiring pending)\n"
            f"Config: {self.config_path}",
        )

    def _add_bookmark_current(self, *_args):
        tab = self.current_tab()
        if not tab or not tab.uri or self.private_refused():
            return
        add_bookmark(self.base_dir, tab.title, tab.uri)
        self._refresh_bookmarks_sidebar()
        self.update_status()

    def _add_bookmark_here(self, *_args):
        """Bouton du panneau : range la page dans le dossier ou le projet de la ligne choisie."""
        tab, sel = self.current_tab(), self._selected_bookmark()
        if not tab or not tab.uri or self.private_refused():
            return
        add_bookmark(self.base_dir, tab.title, tab.uri, sel['folder'] if sel else '')
        self._refresh_bookmarks_sidebar()
        self.update_status()

    def _manage_bookmarks(self):
        dialog = Gtk.Dialog(title=L("Bookmarks"), transient_for=self, flags=0)
        dialog.add_button(L("Close"), Gtk.ResponseType.CLOSE)
        dialog.add_button(L("Delete selected"), Gtk.ResponseType.APPLY)
        dialog.add_button(L("Open selected"), Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(8)
        box.set_spacing(6)

        store = Gtk.ListStore(str, str)  # title, url
        for bm in load_bookmarks(self.base_dir):
            store.append([bm.title, bm.url])

        tree = Gtk.TreeView(model=store)
        tree.set_headers_visible(True)
        for i, col_title in enumerate([L("Title"), "URL"]):
            renderer = Gtk.CellRendererText()
            col = Gtk.TreeViewColumn(col_title, renderer, text=i)
            col.set_resizable(True)
            col.set_expand(i == 1)
            tree.append_column(col)

        scroll = Gtk.ScrolledWindow()
        scroll.set_min_content_height(260)
        scroll.set_min_content_width(700)
        scroll.add(tree)
        box.pack_start(scroll, True, True, 0)

        path = bookmarks_path(self.base_dir)
        box.pack_start(Gtk.Label(label=L(f"File: {path}")), False, False, 0)
        dialog.show_all()

        while True:
            resp = dialog.run()
            sel = tree.get_selection()
            model, it = sel.get_selected()
            if resp == Gtk.ResponseType.OK and it is not None:
                url = model[it][1]
                dialog.destroy()
                self.open_url(url)
                return
            if resp == Gtk.ResponseType.APPLY and it is not None:
                url = model[it][1]
                remove_bookmark(self.base_dir, url)
                model.remove(it)
                continue
            break
        dialog.destroy()

    def _open_bookmarks_file(self):
        path = bookmarks_path(self.base_dir)
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("[]\n", encoding="utf-8")
        try:
            Gtk.show_uri_on_window(self, path.as_uri(), GLib.get_current_time())
        except Exception:
            self._message(L("Bookmarks file"), str(path))

    def _close_current_tab(self):
        tab = self.current_tab()
        if tab:
            self.close_tab(tab)

    def _copy_current_url(self):
        tab = self.current_tab()
        if not tab or not tab.uri:
            return
        clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        clipboard.set_text(tab.uri, -1)
        clipboard.store()
        self.update_status()

    def _share_page_nostr(self):
        """Ouvre une nouvelle note dans le fil avec le titre et l'URL de la page courante."""
        tab = self.current_tab()
        if not tab or not (tab.uri or '').startswith(('http://', 'https://')):
            self._message(L("Partager sur Nostr"), L("Aucune page web à partager."))
            return
        title = (getattr(tab, 'title', '') or '').strip()
        text = (title + "\n" + tab.uri) if title and title != tab.uri else tab.uri
        self.open_url('pb://feed?compose=1&msg=' + quote(text, safe=''))

    def _open_profile_folder(self):
        folder = self.base_dir / "profiles" / "default"
        folder.mkdir(parents=True, exist_ok=True)
        try:
            Gtk.show_uri_on_window(self, folder.as_uri(), GLib.get_current_time())
        except Exception:
            self._message(L("Profile folder"), str(folder))

    def _save_page_snapshot(self):
        tab = self.current_tab()
        if not tab or self.book_locked_refused():
            return
        dialog = Gtk.FileChooserDialog(title=L("Save page snapshot (MHTML)"), parent=self, action=Gtk.FileChooserAction.SAVE)
        dialog.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_SAVE, Gtk.ResponseType.OK)
        dialog.set_current_name("page.mhtml")
        resp = dialog.run()
        filename = dialog.get_filename()
        dialog.destroy()
        if resp != Gtk.ResponseType.OK or not filename:
            return
        try:
            gfile = Gio.File.new_for_path(filename)
            tab.webview.save_to_file(gfile, WebKit2.SaveMode.MHTML, None, self._on_saved_page, filename)
        except Exception as e:
            self._message(L("Save page failed"), str(e))

    def _on_saved_page(self, webview, result, filename):
        try:
            webview.save_to_file_finish(result)
            self._message(L("Page saved"), L(f"Saved snapshot to:\n{filename}\n\nNote: this is an MHTML web archive (single file)."))
        except Exception as e:
            self._message(L("Save page failed"), str(e))

    def _print_page(self):
        tab = self.current_tab()
        if not tab:
            return
        try:
            op = WebKit2.PrintOperation.new(tab.webview)
            op.run_dialog(self)
        except Exception as e:
            self._message(L("Print"), L(f"Print failed: {e}"))

    def _export_page_pdf(self):
        tab = self.current_tab()
        if not tab:
            return
        dialog = Gtk.FileChooserDialog(title=L("Exporter en PDF"), parent=self, action=Gtk.FileChooserAction.SAVE)
        dialog.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_SAVE, Gtk.ResponseType.OK)
        dialog.set_current_name("page.pdf")
        resp = dialog.run()
        filename = dialog.get_filename()
        dialog.destroy()
        if resp != Gtk.ResponseType.OK or not filename:
            return
        if not filename.lower().endswith('.pdf'):
            filename += '.pdf'
        try:
            op = WebKit2.PrintOperation.new(tab.webview)
            settings = Gtk.PrintSettings()
            settings.set(Gtk.PRINT_SETTINGS_OUTPUT_FILE_FORMAT, 'pdf')
            settings.set(Gtk.PRINT_SETTINGS_OUTPUT_URI, Path(filename).resolve().as_uri())
            settings.set(Gtk.PRINT_SETTINGS_PRINTER, 'Print to File')
            try:
                op.set_print_settings(settings)
            except Exception:
                pass
            # print() exports using settings; no dialog needed
            op.print_()
            self._message(L("Export PDF"), L(f"Export PDF lancé vers:\n{filename}\n\nSi le fichier est vide/absent, utilise Imprimer... puis 'Print to File'."))
        except Exception as e:
            self._message(L("Export PDF"), f"PDF export failed: {e}")

    def _toggle_alt_frontends(self):
        self.settings.alt_frontends_enabled = not self.settings.alt_frontends_enabled
        self._save_settings_quiet()
        state = "ON" if self.settings.alt_frontends_enabled else "OFF"
        self._message(L("Alternative frontends"), f"Redirects to privacy frontends: {state}\n\nYouTube -> {self.settings.alt_youtube_instance}\nYouTube Music -> {self.settings.alt_youtube_music_instance}\nReddit -> {self.settings.alt_reddit_instance}\nX/Twitter -> {self.settings.alt_twitter_instance}\nInstagram -> {self.settings.alt_instagram_instance or '(disabled)'}")

    def _update_phishing_list(self):
        dialog = Gtk.Dialog(title=L("Update phishing list"), transient_for=self, flags=0)
        dialog.add_button(L("Cancel"), Gtk.ResponseType.CANCEL)
        dialog.add_button(L("Update"), Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(10)
        box.set_spacing(8)
        box.pack_start(Gtk.Label(label=L("Phishing blocklist URL (hosts/domains):")), False, False, 0)
        entry = Gtk.Entry()
        entry.set_text(self.settings.phishing_blocklist_url or "https://phishing.army/download/phishing_army_blocklist_extended.txt")
        entry.set_width_chars(70)
        box.pack_start(entry, False, False, 0)
        dialog.show_all()
        resp = dialog.run()
        url = entry.get_text().strip()
        dialog.destroy()
        if resp != Gtk.ResponseType.OK or not url:
            return
        self.settings.phishing_blocklist_url = url

        def work():
            try:
                cache = list_cache_dir(self.base_dir) / "phishing-online.txt"
                count, src = update_list_from_url(url, cache)
                if "phishing-online" not in self.settings.enabled_blocklists:
                    self.settings.enabled_blocklists.append("phishing-online")
                GLib.idle_add(self._after_blocklist_update, count, src, None)
            except Exception as e:
                GLib.idle_add(self._after_blocklist_update, 0, url, str(e))
        threading.Thread(target=work, daemon=True).start()
        self._message(L("Updating phishing list"), L("Downloading phishing list in background."))

    def _open_feeds_file(self):
        path = feeds_path(self.base_dir)
        if not path.exists():
            load_feeds(self.base_dir)
        try:
            Gtk.show_uri_on_window(self, path.as_uri(), GLib.get_current_time())
        except Exception:
            self._message(L("Feeds file"), str(path))

    def _open_radios_file(self):
        path = radios_path(self.base_dir)
        if not path.exists():
            load_radios(self.base_dir)
        try:
            Gtk.show_uri_on_window(self, path.as_uri(), GLib.get_current_time())
        except Exception:
            self._message(L("Radios file"), str(path))

    def _share_file_blossom(self):
        # Small-file share via Blossom (manual). Real Nostr-auth upload can be added later.
        dialog = Gtk.Dialog(title=L("Partager un petit fichier (Blossom)"), transient_for=self, flags=0)
        dialog.add_button(L("Cancel"), Gtk.ResponseType.CANCEL)
        dialog.add_button(L("Choisir fichier..."), Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(10)
        box.set_spacing(8)
        box.pack_start(Gtk.Label(label=L("Serveur Blossom:")), False, False, 0)
        entry = Gtk.Entry()
        entry.set_text(getattr(self.settings, 'blossom_server_url', '') or 'https://blossom.primal.net')
        entry.set_width_chars(60)
        box.pack_start(entry, False, False, 0)
        box.pack_start(Gtk.Label(label=L("Lien public, non chiffré. Vous retrouverez vos liens dans Mes fichiers › Liens partagés.")), False, False, 0)
        dialog.show_all()
        resp = dialog.run()
        server = entry.get_text().strip()
        dialog.destroy()
        if resp != Gtk.ResponseType.OK:
            return
        self.settings.blossom_server_url = server
        self._save_settings_quiet()
        chooser = Gtk.FileChooserDialog(title=L("Choisir un fichier à partager (Blossom)"), parent=self, action=Gtk.FileChooserAction.OPEN)
        chooser.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
        r2 = chooser.run()
        filename = chooser.get_filename()
        chooser.destroy()
        if r2 != Gtk.ResponseType.OK or not filename:
            return

        try:
            _nc, _ident, _keys = self._nostr_ctx()
        except Exception:
            _keys = {}
        _sk = str((_keys or {}).get('privhex') or '')
        _pk = str((_keys or {}).get('pubhex') or '')

        def work():
            res = blossom_upload_file(server, Path(filename), _sk, _pk)
            GLib.idle_add(self._message, "Blossom", (f"OK\nURL: {res.url}\n\n{res.message}" if res.ok else L(f"Échec\n{res.message}")))

        threading.Thread(target=work, daemon=True).start()
        self._message("Blossom", L("Upload lancé en arrière-plan."))

    def _share_image_blossom(self):
        chooser = Gtk.FileChooserDialog(title=L("Choisir une petite image (max 300px)"), parent=self, action=Gtk.FileChooserAction.OPEN)
        chooser.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
        f = Gtk.FileFilter()
        f.set_name(L("Images"))
        for m in ("image/png", "image/jpeg", "image/gif", "image/webp"):
            f.add_mime_type(m)
        chooser.add_filter(f)
        r = chooser.run()
        filename = chooser.get_filename()
        chooser.destroy()
        if r != Gtk.ResponseType.OK or not filename:
            return
        try:
            from PIL import Image
            img = Image.open(filename)
            img.thumbnail((300, 300))
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGB")
            import tempfile
            import hashlib
            out = Path(tempfile.gettempdir()) / ("pb_share_" + hashlib.sha256((filename + str(time.time())).encode("utf-8")).hexdigest()[:12] + ".png")
            img.save(out, format="PNG")
        except Exception as e:
            self._message("Image", L(f"Impossible de préparer l’image : {e}"))
            return
        server = getattr(self.settings, 'blossom_server_url', '') or 'https://blossom.primal.net'
        try:
            _nc, _ident, keys = self._nostr_ctx()
        except Exception:
            keys = {}
        sk = str((keys or {}).get('privhex') or '')
        pk = str((keys or {}).get('pubhex') or '')
        def work():
            res = blossom_upload_file(server, out, sk, pk)
            GLib.idle_add(self._show_blossom_result, res)
        threading.Thread(target=work, daemon=True).start()
        self._message("Blossom", L("Envoi de l’image en arrière-plan…"))

    def _show_blossom_result(self, res):
        dialog = Gtk.Dialog(title=L("Image partagée (Blossom)"), transient_for=self, flags=0)
        dialog.add_button(L("Fermer"), Gtk.ResponseType.CLOSE)
        if getattr(res, 'ok', False) and getattr(res, 'url', ''):
            dialog.add_button(L("Copier le lien"), 100)
        box = dialog.get_content_area()
        box.set_border_width(10)
        box.set_spacing(8)
        if getattr(res, 'ok', False) and getattr(res, 'url', ''):
            info = Gtk.Label(label=(
                L("Image envoyée.\n\nCollez ce lien dans un message (forum ou message privé) :\n"
                f"{res.url}\n\nTaille : {getattr(res, 'size', 0)} octets")
            ))
            info.set_xalign(0)
            info.set_line_wrap(True)
            box.pack_start(info, False, False, 0)
            entry = Gtk.Entry()
            entry.set_text(res.url)
            entry.set_editable(False)
            entry.set_width_chars(60)
            box.pack_start(entry, False, False, 0)
        else:
            info = Gtk.Label(label=getattr(res, 'message', 'Échec de l’envoi.'))
            info.set_xalign(0)
            info.set_line_wrap(True)
            box.pack_start(info, False, False, 0)
        dialog.show_all()
        while True:
            r = dialog.run()
            if r == 100:
                try:
                    cb = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
                    cb.set_text(getattr(res, 'url', ''), -1)
                    cb.store()
                except Exception:
                    pass
                continue
            break
        dialog.destroy()

    def _share_file_torrent(self):
        # Large files: manual torrent workflow (no auto-start). We open/create handoff.
        dialog = Gtk.Dialog(title=L("Partager un gros fichier (Torrent, manuel)"), transient_for=self, flags=0)
        dialog.add_button(L("Fermer"), Gtk.ResponseType.CLOSE)
        dialog.add_button(L("Choisir fichier..."), Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(10)
        box.set_spacing(8)
        box.pack_start(Gtk.Label(label=L("Mode MVP (local, manuel):\n- aucun démarrage auto\n- pas de DHT/seed auto par défaut\n- pas de client torrent embarqué pour l'instant")), False, False, 0)
        box.pack_start(Gtk.Label(label=L("Commande client torrent (optionnelle, ex: transmission-gtk %s) :")), False, False, 0)
        cmd_entry = Gtk.Entry()
        cmd_entry.set_text(getattr(self.settings, 'torrent_client_cmd', '') or '')
        box.pack_start(cmd_entry, False, False, 0)
        box.pack_start(Gtk.Label(label=L("Si vide: le navigateur affichera le chemin du fichier à ajouter manuellement dans votre client torrent.")), False, False, 0)
        dialog.show_all()
        resp = dialog.run()
        self.settings.torrent_client_cmd = cmd_entry.get_text().strip()
        self._save_settings_quiet()
        dialog.destroy()
        if resp != Gtk.ResponseType.OK:
            return
        chooser = Gtk.FileChooserDialog(title=L("Choisir un gros fichier à partager (torrent manuel)"), parent=self, action=Gtk.FileChooserAction.OPEN)
        chooser.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
        r2 = chooser.run()
        filename = chooser.get_filename()
        chooser.destroy()
        if r2 != Gtk.ResponseType.OK or not filename:
            return
        cmd = (self.settings.torrent_client_cmd or '').strip()
        if cmd:
            try:
                import shlex, subprocess
                if '%s' in cmd:
                    argv = [a.replace('%s', filename) for a in shlex.split(cmd)]
                else:
                    argv = shlex.split(cmd) + [filename]
                subprocess.Popen(argv)
                self._message("Torrent", L(f"Client lancé (manuel).\nFichier: {filename}"))
                return
            except Exception as e:
                self._message("Torrent", L(f"Impossible de lancer la commande:\n{e}\n\nFichier: {filename}"))
                return
        self._message(L("Torrent (manuel)"), L(f"Aucun client configuré.\n\nAjoutez ce fichier manuellement dans votre client torrent (création de .torrent / magnet selon votre client):\n{filename}"))

    def _configure_i2p(self):
        ident = self._active_identity()
        dialog = Gtk.Dialog(title="I2P (optionnel, local)", transient_for=self, flags=0)
        dialog.add_button(L("Cancel"), Gtk.ResponseType.CANCEL)
        dialog.add_button(L("Enregistrer"), Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(10)
        box.set_spacing(8)
        box.pack_start(Gtk.Label(label=L("Configuration I2P locale (préparation). Le navigateur n'impose pas encore le proxy I2P dans WebKit.")), False, False, 0)

        enabled = Gtk.CheckButton(label=L("Activer le mode I2P (préférence locale)"))
        enabled.set_active(bool(getattr(self.settings, 'i2p_enabled', False)))
        host = Gtk.Entry(); host.set_text(str(getattr(self.settings, 'i2p_proxy_host', '127.0.0.1')))
        port = Gtk.Entry(); port.set_text(str(getattr(self.settings, 'i2p_proxy_port', 4444)))

        grid = Gtk.Grid(column_spacing=8, row_spacing=8)
        grid.attach(enabled, 0, 0, 2, 1)
        grid.attach(Gtk.Label(label="Proxy host"), 0, 1, 1, 1)
        grid.attach(host, 1, 1, 1, 1)
        grid.attach(Gtk.Label(label="Proxy port"), 0, 2, 1, 1)
        grid.attach(port, 1, 2, 1, 1)
        box.pack_start(grid, False, False, 0)

        info = L("(aucun compte actif)")
        if ident:
            info = L(f"Compte actif: {ident.label}\nI2P name: {ident.i2p_name}\nI2P destination (local placeholder): {ident.i2p_destination}\nCréé: {'oui' if ident.i2p_created else 'non'}")
        box.pack_start(Gtk.Label(label=info), False, False, 0)
        box.pack_start(Gtk.Label(label=L("Note: création I2P réelle via i2pd/router à intégrer ensuite (SAM/I2CP). Pour l'instant: compte local appairé créé automatiquement.")), False, False, 0)
        dialog.show_all()
        resp = dialog.run()
        if resp == Gtk.ResponseType.OK:
            self.settings.i2p_enabled = bool(enabled.get_active())
            self.settings.i2p_proxy_host = host.get_text().strip() or '127.0.0.1'
            try:
                self.settings.i2p_proxy_port = int(port.get_text().strip() or '4444')
            except Exception:
                self.settings.i2p_proxy_port = 4444
            self._save_settings_quiet()
        dialog.destroy()

    def _toggle_content_filter_store(self):
        # WebKit content filters can be heavy/unstable on some systems.
        self.filter_store_enabled = not self.filter_store_enabled
        self.settings.content_filters_enabled = bool(self.filter_store_enabled)
        self._save_settings_quiet()
        if self.filter_store_enabled and self.filter_store is None:
            try:
                self.filter_store = WebKit2.UserContentFilterStore.new(str(_filter_store_dir()))
            except Exception as e:
                self.filter_store_enabled = False
                self.settings.content_filters_enabled = False
                self._save_settings_quiet()
                self.filter_store = None
                self._message(L("WebKit filters"), L(f"Could not enable WebKit content filters:\n{e}"))
                return
        if self.filter_store_enabled:
            self._build_content_filter()
            self._message(L("WebKit filters"), L("WebKit content filters: ON (advanced).\nIf the browser becomes slow or unstable, turn this OFF.\nDomain blocking still works when OFF."))
        else:
            self.content_filter = None
            for tab in self._tabs:
                try:
                    tab.apply_content_filter(None)
                except Exception:
                    pass
            self._message(L("WebKit filters"), L("WebKit content filters: OFF.\nDomain-based blocking remains active."))

    # --- zoom et taille du texte ------------------------------------------------------------------
    ZOOM_STEPS = (0.5, 0.67, 0.75, 0.8, 0.9, 1.0, 1.1, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0)

    def _zoom_host(self, tab) -> str:
        """Site dont le zoom est retenu (http/https, jamais en navigation privée)."""
        if tab is None or tab.private:
            return ''
        uri = tab.uri or ''
        return domain_from_url(uri) if uri.startswith(('http://', 'https://')) else ''

    def _zoom_for(self, tab) -> float:
        z = self.settings.site_zoom.get(self._zoom_host(tab)) if self._zoom_host(tab) else None
        try:
            return max(0.3, min(5.0, float(z if z else self.settings.default_zoom or 1.0)))
        except (TypeError, ValueError):
            return 1.0

    def _apply_zoom(self, tab):
        try:
            z = self._zoom_for(tab)
            if abs(tab.webview.get_zoom_level() - z) > 0.001:
                tab.webview.set_zoom_level(z)
        except Exception:
            pass

    def show_link(self, url: str) -> None:
        """Montre l'adresse du lien survolé ; '' la cache. La bulle s'écarte si la souris est à sa place."""
        label = getattr(self, 'link_label', None)
        if label is None:
            return
        before, site, after = linktext.shown(url, self._effective_lang() or 'fr')
        if not before:
            label.hide()
            return
        mark = GLib.markup_escape_text
        label.set_markup(f'<span foreground="#ffffff">{mark(before)}<b>{mark(site)}</b>{mark(after)}</span>')     # le thème impose sa couleur aux textes
        x, y = self.content_overlay.get_pointer()
        near = y > self.content_overlay.get_allocated_height() - 60 and x < self.content_overlay.get_allocated_width() / 2
        label.set_halign(Gtk.Align.END if near else Gtk.Align.START)
        label.show()

    def _announce(self, text: str):
        """Message court dans la barre d'état (zoom, etc.)."""
        try:
            self.status.set_text(text)
        except Exception:
            pass

    def _set_zoom(self, tab, level: float):
        level = max(self.ZOOM_STEPS[0], min(self.ZOOM_STEPS[-1], level))
        tab.webview.set_zoom_level(level)
        host = self._zoom_host(tab)
        if host:
            if abs(level - float(self.settings.default_zoom or 1.0)) < 0.001:
                self.settings.site_zoom.pop(host, None)
            else:
                self.settings.site_zoom[host] = round(level, 2)
            self._save_settings_quiet()
        self._announce(f"Zoom {round(level * 100)} %" + (L(f" pour {host}") if host else ""))

    def _adjust_zoom(self, delta: float):
        tab = self.current_tab()
        if tab is None:
            return
        try:
            cur = tab.webview.get_zoom_level()
        except Exception:
            cur = 1.0
        if delta > 0:
            nxt = next((z for z in self.ZOOM_STEPS if z > cur + 0.001), self.ZOOM_STEPS[-1])
        else:
            nxt = next((z for z in reversed(self.ZOOM_STEPS) if z < cur - 0.001), self.ZOOM_STEPS[0])
        self._set_zoom(tab, nxt)

    def _reset_zoom(self):
        """Ctrl+0 : revenir au zoom par défaut (celui des paramètres)."""
        tab = self.current_tab()
        if tab is not None:
            self._set_zoom(tab, float(self.settings.default_zoom or 1.0))

    def _apply_text_settings(self, wk_settings):
        """Réglages WebKit : texte seul agrandi, taille minimale des caractères."""
        try:
            wk_settings.set_zoom_text_only(bool(self.settings.zoom_text_only))
        except Exception:
            pass
        try:
            wk_settings.set_minimum_font_size(int(self.settings.min_font_size or 0))
        except Exception:
            pass

    def _apply_readability_all(self):
        for tab in list(self._tabs):
            try:
                self._apply_text_settings(tab.webview.get_settings())
                self._apply_zoom(tab)
            except Exception:
                pass

    def _readability_dialog(self):
        """Paramètres › Taille du texte et zoom."""
        st = self.settings
        dialog = Gtk.Dialog(title=L("Taille du texte, zoom et contraste"), transient_for=self, flags=0)
        dialog.add_button(L("Annuler"), Gtk.ResponseType.CANCEL)
        dialog.add_button(L("Enregistrer"), Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(12)
        box.set_spacing(8)

        zoom_values = [0.8, 0.9, 1.0, 1.1, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0]
        zoom_lbl = Gtk.Label(label=L("Zoom par défaut de toutes les pages"), xalign=0)
        zoom_cb = Gtk.ComboBoxText()
        for z in zoom_values:
            zoom_cb.append_text(f"{round(z * 100)} %")
        cur = float(st.default_zoom or 1.0)
        zoom_cb.set_active(min(range(len(zoom_values)), key=lambda i: abs(zoom_values[i] - cur)))
        box.pack_start(zoom_lbl, False, False, 0)
        box.pack_start(zoom_cb, False, False, 0)

        text_only = Gtk.CheckButton(label=L("Agrandir seulement le texte (pas les images ni la mise en page)"))
        text_only.set_active(bool(st.zoom_text_only))
        box.pack_start(text_only, False, False, 0)
        if 'ui_qt' in type(self).__module__ or getattr(sys.modules.get('gi'), '_pb_stub', False):
            note = Gtk.Label(label=L("Sous Windows, la page entière est agrandie."), xalign=0)
            box.pack_start(note, False, False, 0)

        font_values = [0, 12, 14, 16, 18, 20, 24]
        font_lbl = Gtk.Label(label=L("Taille minimale des caractères"), xalign=0)
        font_cb = Gtk.ComboBoxText()
        for v in font_values:
            font_cb.append_text(L("Aucune") if v == 0 else f"{v} pixels")
        mf = int(st.min_font_size or 0)
        font_cb.set_active(min(range(len(font_values)), key=lambda i: abs(font_values[i] - mf)))
        box.pack_start(font_lbl, False, False, 0)
        box.pack_start(font_cb, False, False, 0)

        follow_hc = Gtk.CheckButton(label=L("Suivre le mode « Contraste élevé » du système "
                                          "(thème contraste élevé automatique)"))
        follow_hc.set_active(bool(getattr(st, 'high_contrast_auto', True)))
        box.pack_start(follow_hc, False, False, 0)

        n = len(st.site_zoom)
        forget = Gtk.CheckButton(label=L(f"Oublier le zoom retenu pour chaque site ({n} site{'s' if n > 1 else ''})"))
        forget.set_sensitive(n > 0)
        box.pack_start(forget, False, False, 0)
        hint = Gtk.Label(label=L("Ctrl+ et Ctrl- changent le zoom du site affiché, qui est retenu. "
                               "Ctrl+0 revient au zoom par défaut.\n"
                               "Les menus et les fenêtres suivent la taille du texte du système "
                               "(Accessibilité › Taille du texte)."), xalign=0)
        hint.set_line_wrap(True)
        box.pack_start(hint, False, False, 0)

        dialog.show_all()
        resp = dialog.run()
        if resp == Gtk.ResponseType.OK:
            i = zoom_cb.get_active()
            if 0 <= i < len(zoom_values):
                st.default_zoom = zoom_values[i]
            st.zoom_text_only = bool(text_only.get_active())
            j = font_cb.get_active()
            if 0 <= j < len(font_values):
                st.min_font_size = font_values[j]
            if forget.get_active():
                st.site_zoom = {}
            st.high_contrast_auto = bool(follow_hc.get_active())
            self._save_settings_quiet()
            self._apply_readability_all()
            self._announce(L(f"Zoom par défaut {round(st.default_zoom * 100)} %"))
        dialog.destroy()

    def _next_tab(self):
        n = self.notebook.get_n_pages()
        if n <= 0:
            return
        cur = self.notebook.get_current_page()
        self.notebook.set_current_page((cur + 1) % n)

    def _prev_tab(self):
        n = self.notebook.get_n_pages()
        if n <= 0:
            return
        cur = self.notebook.get_current_page()
        self.notebook.set_current_page((cur - 1) % n)

    def _on_sidebar_mode_toggled(self, btn, mode):
        """Onglets, Favoris ou IA : un seul bouton enfoncé à la fois."""
        buttons = {"tabs": self.side_tabs_btn, "bookmarks": self.side_bm_btn, "ai": self.side_ai_btn}
        if not btn.get_active():
            if not any(b.get_active() for b in buttons.values()):
                btn.set_active(True)        # toujours une vue choisie
            return
        self._sidebar_mode = mode
        for name, other in buttons.items():
            if name != mode and other.get_active():
                other.set_active(False)
        if mode == "ai":
            self._ui_ask_panel()            # créé au premier usage
        self.sidebar.set_size_request(380 if mode == "ai" else 240, -1)
        self.sidebar_stack.set_visible_child_name(mode)
        if mode == "ai":
            self._nb_say(focus='nq')
        elif mode == "tabs":
            self._refresh_tabs_sidebar()
        else:
            self._refresh_bookmarks_sidebar()

        try:
            self._apply_sidebar_mode_style()
        except Exception:
            pass

    # --- Carnet IA (ui_linux.ask_ui) : vue web dans la barre latérale ---
    def _ui_ask_panel(self):
        if getattr(self, '_ask_view', None) is None:
            self._ask_view = AskPanel(self)
        return self._ask_view

    def _ui_ask_show(self, show: bool) -> None:
        self._set_sidebar_mode("ai" if show else "tabs")

    def _ui_page_js(self, js: str, then) -> None:
        view = self.current_webview()

        def done(v, result, *_a):
            try:
                text = v.run_javascript_finish(result).get_js_value().to_string()
            except Exception as e:
                print('page text:', repr(e))
                text = ''
            then(text)
        view.run_javascript(js, None, done, None)

    def _ui_site_cookies(self, url: str, then) -> None:
        """Cookies de ce site (onglets normaux seulement) : then([{name, value, domain, path, secure}])."""
        def done(manager, result, *_a):
            try:
                rows = [{'name': c.get_name(), 'value': c.get_value(), 'domain': c.get_domain(), 'path': c.get_path(), 'secure': c.get_secure()}
                        for c in manager.get_cookies_finish(result)]
            except Exception as e:
                print('site cookies:', repr(e))
                rows = []
            then(rows)
        self.cookie_manager.get_cookies(url, None, done)

    def _apply_sidebar_mode_style(self):
        stack = getattr(self, 'sidebar_stack', None)
        if stack is None:
            return
        # reset
        for name in ('sidebar-tabs', 'sidebar-bookmarks'):
            try:
                stack.get_style_context().remove_class(name)
            except Exception:
                pass
        mode = getattr(self, '_sidebar_mode', 'tabs')
        cls = 'sidebar-bookmarks' if mode == 'bookmarks' else 'sidebar-tabs'
        try:
            stack.get_style_context().add_class(cls)
        except Exception:
            pass
        # mail panel tint
        mail_box = getattr(self, 'mail_sidebar_box', None)
        if mail_box is not None:
            try:
                ctx = mail_box.get_style_context()
                if self._is_mail_context():
                    ctx.add_class('sidebar-mail')
                else:
                    ctx.remove_class('sidebar-mail')
            except Exception:
                pass

    def _set_sidebar_mode(self, mode: str):
        {"bookmarks": self.side_bm_btn, "ai": self.side_ai_btn}.get(mode, self.side_tabs_btn).set_active(True)

    def _toggle_bookmarks_sidebar(self):
        if getattr(self, "_sidebar_mode", "tabs") == "bookmarks":
            self._set_sidebar_mode("tabs")
        else:
            self._set_sidebar_mode("bookmarks")

    def _refresh_sidebar(self):
        # Refresh whichever view is active; keep tabs list in sync too.
        try:
            self._refresh_tabs_sidebar()
        except Exception:
            pass
        try:
            if getattr(self, "_sidebar_mode", "tabs") == "bookmarks":
                self._refresh_bookmarks_sidebar()
        except Exception:
            pass
        try:
            self._apply_sidebar_mode_style()
        except Exception:
            pass

    _favicon_cache: dict = {}

    def _favicon_html(self, url: str, title: str = '') -> str:
        import base64 as _b64
        from core.favicons import cache_path, color_for, letter_for
        p = cache_path(self.base_dir, url)
        if p is not None and p.is_file() and p.stat().st_size < 64 * 1024:
            data = _b64.b64encode(p.read_bytes()).decode('ascii')
            return f"<img class='favicon' src='data:image/png;base64,{data}' alt='' width='16' height='16'>"
        return (f"<span class='favicon' aria-hidden='true' style='display:inline-flex;align-items:center;"
                f"justify-content:center;border-radius:50%;background:{color_for(url)};color:#fff;"
                f"font:700 10px/1 sans-serif'>{html.escape(letter_for(url, title))}</span>")

    def _site_icon(self, url: str, title: str = '', cached: bool = True):
        """Icône 16 px du site : favicon en cache, sinon première lettre dans un rond de couleur."""
        from core.favicons import cache_path, color_for, letter_for
        p = cache_path(self.base_dir, url) if cached else None
        key = p.name if p is not None else None
        if key and key in self._favicon_cache:
            return self._favicon_cache[key]
        pix = None
        if p is not None and p.is_file():
            try:
                pix = GdkPixbuf.Pixbuf.new_from_file_at_size(str(p), 16, 16)
            except Exception:
                pix = None
        if pix is None:
            lk = 'letter:' + letter_for(url, title) + color_for(url)
            if lk in self._favicon_cache:
                pix = self._favicon_cache[lk]
            else:
                pix = self._letter_icon(letter_for(url, title), color_for(url))
                self._favicon_cache[lk] = pix
            return pix
        self._favicon_cache[key] = pix
        return pix

    @staticmethod
    def _letter_icon(letter: str, color: str, size: int = 16):
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
        cr = cairo.Context(surf)
        rgba = Gdk.RGBA()
        rgba.parse(color)
        cr.set_source_rgb(rgba.red, rgba.green, rgba.blue)
        cr.arc(size / 2, size / 2, size / 2, 0, 6.2832)
        cr.fill()
        cr.set_source_rgb(1, 1, 1)
        cr.select_font_face('Sans', cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(size * 0.62)
        ext = cr.text_extents(letter)
        cr.move_to(size / 2 - ext.x_bearing - ext.width / 2, size / 2 - ext.y_bearing - ext.height / 2)
        cr.show_text(letter)
        surf.flush()
        return Gdk.pixbuf_get_from_surface(surf, 0, 0, size, size)

    def _refresh_tabs_sidebar(self):
        if not hasattr(self, 'tab_store'):
            return
        self._updating_sidebar = True
        try:
            self.tab_store.clear()
            for i in range(self.notebook.get_n_pages()):
                page = self.notebook.get_nth_page(i)
                tab = getattr(page, '_pb_tab', None)
                if not tab:
                    continue
                prefix = '🔒 ' if tab.private else ''
                title = prefix + (tab.title[:40] or tab.uri[:40] or 'New Tab')
                icon = getattr(tab, 'favicon', None) or self._site_icon(tab.uri or '', tab.title or '', cached=not tab.private)
                self.tab_store.append([title, i, icon])
            cur = self.notebook.get_current_page()
            if 0 <= cur < len(self.tab_store):
                try:
                    self.tab_list.set_cursor(Gtk.TreePath(cur))
                except Exception:
                    pass
        except Exception:
            pass
        finally:
            self._updating_sidebar = False

    def _on_sidebar_select(self, tree):
        if getattr(self, '_updating_sidebar', False):
            return
        model, it = tree.get_selection().get_selected()
        if it is None:
            return
        idx = int(model[it][1])
        if 0 <= idx < self.notebook.get_n_pages() and idx != self.notebook.get_current_page():
            self.notebook.set_current_page(idx)

    def _close_tab_at(self, idx: int):
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            return
        if idx < 0 or idx >= self.notebook.get_n_pages():
            return
        page = self.notebook.get_nth_page(idx)
        tab = getattr(page, '_pb_tab', None)
        if tab is not None:
            self.close_tab(tab)

    def _on_tab_list_button(self, tree, event):
        """Clic sur la petite croix (colonne de droite) : ferme l'onglet de la ligne."""
        if event.button != 1:
            return False
        try:
            info = tree.get_path_at_pos(int(event.x), int(event.y))
        except Exception:
            return False
        if not info:
            return False
        try:
            path, column = info[0], info[1]
            cols = tree.get_columns()
            if not cols or column is not cols[-1]:
                return False
            self._close_tab_at(int(path.get_indices()[0]))
        except Exception:
            return False
        return True

    def _on_tab_list_key(self, tree, event):
        """Delete/Retour arrière sur la liste : ferme l'onglet sélectionné."""
        try:
            keyval = event.keyval
        except Exception:
            return False
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_ISO_Enter):
            self._focus_page()
            return True
        if keyval not in (Gdk.KEY_Delete, Gdk.KEY_KP_Delete, Gdk.KEY_BackSpace):
            return False
        model, it = tree.get_selection().get_selected()
        if it is not None:
            self._close_tab_at(int(model[it][1]))
        return True

    def _refresh_bookmarks_sidebar(self):
        """Favoris quotidiens, projets (liens et fichiers), puis autres favoris."""
        if not hasattr(self, 'bm_store'):
            return
        from core import favtree
        # Au départ les projets sont fermés ; ensuite, ce que l'utilisateur a ouvert ou fermé est gardé.
        state = {}
        self.bm_store.foreach(lambda model, path, it: state.update(
            {(model[it][2], model[it][3], model[it][0]): self.bm_tree.row_expanded(path)}) if model[it][2] in favtree.GROUPS else None)
        sel = self._selected_bookmark()
        chosen = sel and (sel['kind'], sel['folder'], sel['url'], sel['display'])
        self.bm_store.clear()

        def add(parent, rows):
            for n in rows:
                it = self.bm_store.append(parent, [n['label'], n['url'], n['kind'], n['folder'],
                                                   self._site_icon(n['url'], n['label']) if n['kind'] == 'bookmark' else None])
                add(it, n['children'])
                path = self.bm_store.get_path(it)
                if n['kind'] in favtree.GROUPS and state.get((n['kind'], n['folder'], n['label']), n['kind'] != 'project'):
                    self.bm_tree.expand_to_path(path)
                    self.bm_tree.expand_row(path, False)
        add(None, favtree.build(self.base_dir, self._tf))
        if chosen:
            def again(model, path, it):
                if (model[it][2], model[it][3], model[it][1], model[it][0]) == chosen:
                    up = path.copy()
                    if not up.up() or up.get_depth() == 0 or self.bm_tree.row_expanded(up):
                        self.bm_tree.get_selection().select_path(path)
                    return True
                return False
            self.bm_store.foreach(again)

    def _selected_bookmark(self):
        if not hasattr(self, 'bm_tree'):
            return None
        model, it = self.bm_tree.get_selection().get_selected()
        if it is None:
            return None
        return {
            'display': model[it][0],
            'url': model[it][1],
            'kind': model[it][2],
            'folder': model[it][3],
            'iter': it,
            'model': model,
        }

    def _on_bookmark_activated(self, _tree, path, _col):
        model = self.bm_store
        it = model.get_iter(path)
        kind = model[it][2]
        if self.bm_store.iter_has_child(it):
            if self.bm_tree.row_expanded(path):
                self.bm_tree.collapse_row(path)
            else:
                self.bm_tree.expand_row(path, False)
            return
        self.fav_open(kind, model[it][1] or '')

    def _edit_selected_bookmark(self, *_args):
        sel = self._selected_bookmark()
        if not sel or sel['kind'] != 'bookmark':
            self._message(L("Favoris"), L("Sélectionnez un favori à modifier."))
            return
        old_url = sel['url']
        dialog = Gtk.Dialog(title=L("Modifier le favori"), transient_for=self, flags=0)
        dialog.add_button(L("Annuler"), Gtk.ResponseType.CANCEL)
        dialog.add_button(L("Enregistrer"), Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(10)
        box.set_spacing(8)
        name_e = Gtk.Entry(); name_e.set_text(sel['display'])
        url_e = Gtk.Entry(); url_e.set_text(sel['url'])
        folder_e = Gtk.Entry(); folder_e.set_text(sel['folder']); folder_e.set_placeholder_text(L("Dossier (optionnel)"))
        box.pack_start(Gtk.Label(label=L("Nom")), False, False, 0); box.pack_start(name_e, False, False, 0)
        box.pack_start(Gtk.Label(label="URL"), False, False, 0); box.pack_start(url_e, False, False, 0)
        box.pack_start(Gtk.Label(label=L("Dossier")), False, False, 0); box.pack_start(folder_e, False, False, 0)
        dialog.show_all()
        resp = dialog.run()
        if resp == Gtk.ResponseType.OK:
            update_bookmark(self.base_dir, old_url, name_e.get_text().strip(), url_e.get_text().strip(), folder_e.get_text().strip())
            self._refresh_bookmarks_sidebar()
        dialog.destroy()

    def _delete_selected_bookmark(self, *_args):
        sel = self._selected_bookmark()
        if not sel:
            self._message(L("Favoris"), L("Sélectionnez un favori ou un dossier."))
            return
        if sel['kind'] == 'folder':
            folder = sel['folder']
            dialog = Gtk.MessageDialog(transient_for=self, flags=0, message_type=Gtk.MessageType.QUESTION,
                                       buttons=Gtk.ButtonsType.OK_CANCEL, text=L("Supprimer le dossier ?"))
            dialog.format_secondary_text(L(f"Les favoris du dossier \"{folder}\" seront conservés (sans dossier)."))
            if dialog.run() == Gtk.ResponseType.OK:
                dissolve_folder(self.base_dir, folder)
                self._refresh_bookmarks_sidebar()
            dialog.destroy()
            return
        if sel['kind'] != 'bookmark':
            self._message(L("Favoris"), L("Les projets et leurs fichiers se suppriment dans « Mes fichiers »."))
            return
        remove_bookmark(self.base_dir, sel['url'])
        self._refresh_bookmarks_sidebar()

    def _move_selected_bookmark(self, direction: int):
        sel = self._selected_bookmark()
        if not sel or sel['kind'] != 'bookmark':
            return
        move_bookmark(self.base_dir, sel['url'], direction)
        self._refresh_bookmarks_sidebar()

    def _new_bookmark_folder(self, *_args):
        dialog = Gtk.Dialog(title=L("Nouveau dossier / classer"), transient_for=self, flags=0)
        dialog.add_button(L("Annuler"), Gtk.ResponseType.CANCEL)
        dialog.add_button("OK", Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(10)
        box.set_spacing(8)
        from core import favtree
        combo = Gtk.ComboBoxText.new_with_entry()      # quotidiens, projets et dossiers existants, ou un nouveau nom
        for name in favtree.folders(self.base_dir):
            combo.append_text(name)
        folder_e = combo.get_child(); folder_e.set_placeholder_text(L("Choisir ou écrire un nom"))
        self._a11y_name(folder_e, L("Dossier ou projet"))
        sel = self._selected_bookmark()
        if sel and sel.get('folder'):
            folder_e.set_text(sel['folder'])
        box.pack_start(Gtk.Label(label=L("Dossier ou projet (daily = quotidiens)")), False, False, 0)
        box.pack_start(combo, False, False, 0)
        box.pack_start(Gtk.Label(label=L("Astuce : sélectionnez un favori puis OK pour le classer dans ce dossier.")), False, False, 0)
        dialog.show_all()
        resp = dialog.run()
        if resp == Gtk.ResponseType.OK:
            folder = folder_e.get_text().strip()
            if sel and sel['kind'] == 'bookmark' and folder:
                update_bookmark(self.base_dir, sel['url'], sel['display'], sel['url'], folder)
            elif folder:
                # create empty folder marker by adding a hidden placeholder? simpler: just create via a dummy bookmark is bad.
                # Instead store folder by adding no item; folders are derived from bookmarks. So inform user.
                # We'll create a placeholder bookmark-like entry? No.
                # Better: if no bookmark selected, create a tiny placeholder note bookmark in folder? no.
                pass
            self._refresh_bookmarks_sidebar()
            if folder and not (sel and sel['kind'] == 'bookmark'):
                self._message(L("Dossier"), L(f"Dossier \"{folder}\" sera visible quand un favori y sera classé.\\n\\nSélectionnez un favori puis cliquez 📁 pour le mettre dans ce dossier."))
        dialog.destroy()

    def _on_tab_switched(self, *_args):
        self._refresh_sidebar()
        self.update_status()
        tab = self.current_tab()
        if tab:
            self.sync_url_entry(tab)
            try:
                loading = tab.webview.is_loading()
                p = float(tab.webview.get_estimated_load_progress() or 0.0) * 100.0
            except Exception:
                loading, p = False, 0
            self.set_loading_state(tab, bool(loading), int(p))

    # ------------------------------------------------------------------ Messagerie
    # Client mail local-first (IMAP / SMTP). Rien ne tourne en arrière-plan : le module
    # core.mail n'est importé qu'à la première utilisation, et aucune connexion n'a lieu
    # tant que l'utilisateur ne demande pas un rafraîchissement, un message ou un envoi.

    MAIL_QUERY_KEYS = ("account", "read", "full", "refresh", "compose", "to", "cc", "subject", "body", "sending", "delete", "images", "folder", "confirm_delete")

    def _mail(self):
        import core.mail as mail
        return mail

    def _mail_parse_query(self, url):
        q = {}
        try:
            for key, values in parse_qs(urlsplit(url or "").query or "").items():
                if values:
                    q[key] = values[0]
        except Exception:
            return {}
        return {k: v for k, v in q.items() if k in self.MAIL_QUERY_KEYS}

    def _mail_account(self, account_id=""):
        """(compte affiché, tous les comptes) — compte demandé, sinon dernier utilisé."""
        mail = self._mail()
        accounts = mail.list_accounts(self.base_dir)
        if not accounts:
            return None, accounts
        wanted = (account_id or getattr(self.settings, "mail_last_account", "") or "").strip()
        return next((a for a in accounts if a.id == wanted), accounts[0]), accounts

    def render_mail_page(self, query=None, loading=False):
        lang = self._effective_lang()
        mail = self._mail()
        q = dict(query or {})
        E = html.escape

        def url(**params):
            items = ["%s=%s" % (k, quote(str(v), safe="")) for k, v in params.items() if v not in (None, "")]
            return E("pb://mail?" + "&".join(items), quote=True)

        top = []
        if loading:
            label = "Suppression du message en cours…" if q.get("delete") == "1" else ("Chargement du message complet…" if q.get("full") else "Connexion au serveur en cours…")
            top.append("<div class='mail-status'>⏳ <strong>%s</strong> "
                       "<span class='note'>— uniquement le temps de cette action.</span></div>" % E(label))
        account, accounts = self._mail_account(q.get("account", ""))
        if account is None:
            body = ("<div class='box'><h2>Aucun compte mail configuré</h2>"
                    "<p class='note'>Ajoutez un compte IMAP / SMTP. Les 100 derniers messages seront gardés en aperçu local "
                    "(date, expéditeur, destinataires, sujet, 2 lignes) pour une ouverture rapide.</p>"
                    "<p><a href='pb://action/mail-config'><button>Configurer un compte</button></a></p></div>")
        else:
            status = (self.mail_status or {}).get(account.id)
            if status and not loading:
                top.append("<div class='mail-status %s'>%s</div>"
                           % ("ok" if status.get("ok") else "err", E(str(status.get("message") or ""))))
            if len(accounts) > 1:
                tabs = "".join("<a class='%s' href='%s'>%s</a>"
                               % ("active" if a.id == account.id else "", url(account=a.id), E(a.email))
                               for a in accounts)
                top.append("<div class='mail-tabs'>" + tabs + "</div>")
            fresh = mail.get_account(self.base_dir, account.id)
            last = mail.ago_text(fresh.last_refresh_at) if fresh and fresh.last_refresh_at else "jamais"
            top.append("<div class='mail-bar'>"
                       "<a class='btn primary' href='%s'>↻ Rafraîchir</a>"
                       "<a class='btn' href='%s'>✎ Nouveau message</a>"
                       "<a class='btn' href='pb://action/mail-config?account=%s'>⚙ Comptes</a>"
                       "<a class='btn' href='pb://action/mail-clear-cache?account=%s'>✕ Vider le cache</a>"
                       "</div>" % (url(account=account.id, refresh=1), url(account=account.id, compose=1),
                                    E(account.id, quote=True), E(account.id, quote=True)))
            top.append("<p class='note'>Cache local : %d message(s) · au plus %d · dernière actualisation : %s · aucune connexion automatique."
                       "</p>" % (mail.cache_count(self.base_dir, account.id), mail.CACHE_LIMIT, last))
            if q.get("compose"):
                body = self._mail_compose_html(account, q, url)
            elif q.get("read"):
                body = self._mail_read_html(account, q, url, loading)
            else:
                body = self._mail_list_html(account, url)
            body += ("<div class='box'><h2>Confidentialité</h2>"
                     "<p class='note'>Le cache local ne contient que la date, l'expéditeur, les destinataires, le sujet et un aperçu "
                     "de 2 lignes des 100 derniers messages. Le contenu complet d'un message n'est chargé que quand vous le demandez. "
                     "Les images distantes sont bloquées par défaut. Le mot de passe reste dans votre "
                     "profil local, dans un fichier réservé à votre utilisateur.</p></div>")
        return ("<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'>"
                "<title>Messagerie</title>" + self._page_style() + "<style>" + MAIL_PAGE_CSS + "</style></head>"
                "<body><div class='wrap'>" + self._local_nav(lang, 'mail') +
                "<div class='mail-head'><div><h1>Messagerie</h1>"
                "<p class='note' style='margin:6px 0 0'>IMAP / SMTP, à la demande. Aucune synchronisation en arrière-plan.</p></div></div>"
                + "".join(top) + body + self._local_footer(lang) + "</div></body></html>")

    def _mail_list_html(self, account, url):
        mail = self._mail()
        E = html.escape
        rows = mail.list_cached(self.base_dir, account.id)
        if not rows:
            return ("<div class='box'><p class='empty'>Aucun message en cache. Cliquez sur « ↻ Rafraîchir » pour charger les %d derniers "
                    "messages du serveur.</p></div>" % mail.CACHE_LIMIT)
        out = ["<div class='mail-list'>"]
        for m in rows:
            out.append(
                "<a class='mail-row%s' href='%s'><div class='mail-date'>%s</div><div>"
                "<div class='mail-from'>%s</div><div class='mail-subject'>%s</div><div class='mail-snippet'>%s</div>"
                "</div></a>" % (" unread" if not m.get("is_seen") else "", url(account=account.id, read=m["uid"]),
                                E(mail.format_date(m.get("date_utc", ""))), E(mail.sender_label(m.get("sender", ""))),
                                E(m.get("subject") or L("(sans objet)")), E(m.get("snippet") or "")))
        out.append("</div>")
        return "".join(out)

    def _mail_read_html(self, account, q, url, loading):
        mail = self._mail()
        E = html.escape
        try:
            uid = int(q.get("read") or 0)
        except (TypeError, ValueError):
            uid = 0
        cached = next((r for r in mail.list_cached(self.base_dir, account.id) if r["uid"] == uid), None)
        full = (self.mail_full or {}).get((account.id, uid))
        if not cached and not full:
            return ("<div class='mail-bar'><a class='btn' href='%s'>← Retour à la liste</a></div>"
                    "<div class='box'><p class='empty'>Ce message n'est plus dans le cache local. Rafraîchissez la liste pour le retrouver.</p></div>"
                    % url(account=account.id))
        subject = (full or {}).get("subject") or (cached or {}).get("subject") or L("(sans objet)")
        sender = (full or {}).get("sender") or (cached or {}).get("sender") or ""
        recipients = (full or {}).get("recipients") or (cached or {}).get("recipients") or ""
        date_utc = (full or {}).get("date_utc") or (cached or {}).get("date_utc") or ""
        reply = ""
        reply_to = mail.reply_address(sender)
        if reply_to:
            reply_subject = subject if subject.lower().startswith("re:") else "Re: " + subject
            reply = "<a class='btn' href='%s'>↩ Répondre</a>" % url(account=account.id, compose=1, to=reply_to, subject=reply_subject)
        delete = "<a class='btn danger' href='%s'>🗑 Supprimer</a>" % url(account=account.id, read=uid, confirm_delete=1)
        show_images = q.get("images") == "1"
        out = ["<div class='mail-bar'><a class='btn' href='%s'>← Retour à la liste</a>%s%s</div>" % (url(account=account.id), reply, delete),
               "<div class='box'><h2>%s</h2>" % E(subject),
               "<dl class='mail-meta'><dt>De</dt><dd>%s</dd><dt>À</dt><dd>%s</dd><dt>Date</dt><dd>%s</dd></dl>"
               % (E(sender), E(recipients) or "—", E(mail.format_long_date(date_utc)))]
        if q.get("confirm_delete") == "1" and not loading:
            out.append("<div class='mail-status err'><strong>Supprimer ce message ?</strong> "
                       "<span class='note'>Il sera supprimé du serveur IMAP et retiré du cache local. Cette action est irréversible.</span>"
                       "<div style='margin-top:10px;display:flex;gap:10px;flex-wrap:wrap'>"
                       "<a class='btn danger' href='%s'>Supprimer définitivement</a>"
                       "<a class='btn' href='%s'>Annuler</a></div></div>"
                       % (url(account=account.id, read=uid, delete=1), url(account=account.id, read=uid)))
        if full:
            body_html = (full.get("html") or "").strip()
            body_text = full.get("text") or ""
            # Some messages are mislabeled or decoded as plain text but contain HTML.
            if not body_html and hasattr(mail, 'looks_like_html') and mail.looks_like_html(body_text):
                body_html = body_text
            if body_html:
                safe_html, blocked = mail.sanitize_mail_html(body_html, allow_remote_images=show_images)
                out.append("<div class='mail-body mail-body-html'>%s</div>" % safe_html)
                if blocked and not show_images:
                    out.append("<p class='note'>🖼️ %d image(s)/contenu(s) distant(s) bloqué(s) pour protéger votre vie privée. "
                               "<a class='btn' href='%s'>Afficher les images de ce message</a></p>" % (blocked, url(account=account.id, read=uid, full=1, images=1)))
                elif show_images:
                    out.append("<p class='note'>Images distantes autorisées pour ce message uniquement. "
                               "<a href='%s'>Masquer les images</a></p>" % url(account=account.id, read=uid, full=1))
                else:
                    out.append("<p class='note'>Affichage HTML (scripts et contenus actifs supprimés). Aucune image distante chargée.</p>")
                out.append("<details style='margin-top:10px'><summary class='note' style='cursor:pointer'>Afficher la version texte brut</summary>"
                           "<div class='mail-body' style='margin-top:8px'>%s</div></details>" % E(full.get("text") or L("(message sans texte affichable)")))
            else:
                out.append("<div class='mail-body'>%s</div>" % E(full.get("text") or L("(message sans texte affichable)")))
                out.append("<p class='note'>Message affiché en texte brut.</p>")
            if full.get("attachments"):
                out.append("<p class='note'>Pièces jointes (non téléchargées) : %s</p>" % E(", ".join(full["attachments"])))
        else:
            out.append("<div class='mail-body'>%s</div>" % E((cached.get("snippet") or L("(aucun aperçu)"))))
            if loading:
                if q.get("delete") == "1":
                    out.append("<p class='note'>Suppression du message du serveur…</p>")
                else:
                    out.append("<p class='note'>Chargement du message complet depuis le serveur…</p>")
            else:
                out.append("<p><a href='%s'><button>Charger le message complet</button></a> "
                           "<span class='note'>Seul ce message est téléchargé, à la demande.</span></p>"
                           % url(account=account.id, read=uid, full=1))
        out.append("</div>")
        return "".join(out)

    def _mail_compose_html(self, account, q, url):
        E = html.escape
        sending = q.get("sending") == "1"
        disabled = " disabled" if sending else ""
        return (
            "<div class='box mail-compose'><h2>Nouveau message</h2>"
            "<form method='GET' action='pb://action/mail-send'>"
            "<input type='hidden' name='account' value='%s'>"
            "<label>À</label><input type='text' name='to' value='%s'%s placeholder='destinataire@example.org'>"
            "<label>Cc</label><input type='text' name='cc' value=''%s placeholder='copie (optionnel)'>"
            "<label>Sujet</label><input type='text' name='subject' value='%s'%s>"
            "<label>Message</label><textarea name='body' rows='14'%s>%s</textarea>"
            "<div class='mail-compose-actions'>"
            "<button type='submit'%s>%s</button> <a class='btn' href='%s'>Annuler</a>"
            "<span class='note'>De : %s</span></div>"
            "</form>%s</div>"
            % (E(account.id, quote=True), E(q.get("to", ""), quote=True), disabled, disabled,
               E(q.get("subject", ""), quote=True), disabled, disabled, E(q.get("body", "")),
               disabled, L("Envoi en cours…") if sending else L("Envoyer"), url(account=account.id),
               E("%s <%s>" % (account.name, account.email)),
               "<p class='note' role='status'>⏳ Envoi du message en cours, veuillez patienter…</p>" if sending else ""))

    def load_mail_async(self, tab, kind, q):
        """Une seule action reseau a la fois, dans un thread ponctuel (l'interface reste libre)."""
        mail = self._mail()
        account, _accounts = self._mail_account((q or {}).get("account", ""))
        if account is None:
            GLib.idle_add(self._mail_after_action, tab, "", "list", {})
            return

        def work():
            ok, message = False, ""
            try:
                password = mail.get_secret(self.base_dir, account.id)
                if not password:
                    raise mail.MailError(L("Mot de passe absent pour ce compte. Ouvrez « ⚙ Comptes » pour l'ajouter."))
                if kind == "full":
                    uid = int(q.get("read") or 0)
                    # Reuse already-loaded full message (e.g. toggling remote images) to avoid unnecessary IMAP fetch.
                    if (account.id, uid) not in self.mail_full:
                        self.mail_full[(account.id, uid)] = mail.fetch_full(account, password, uid)
                        ok, message = True, L("Message complet chargé depuis le serveur.")
                    else:
                        ok, message = True, ""  # silent when only toggling display options
                elif kind == "delete":
                    uid = int(q.get("read") or 0)
                    if uid <= 0:
                        raise mail.MailError(L("Aucun message sélectionné pour la suppression."))
                    try:
                        logp = Path('/tmp/private-browser-mail.log')
                        with logp.open('a', encoding='utf-8') as _f:
                            _f.write("UI delete request account=%s uid=%s\n" % (account.id, uid))
                    except Exception:
                        pass
                    mail.delete_message(account, password, uid)
                    try:
                        mail.delete_cached_message(self.base_dir, account.id, uid)
                    except Exception:
                        pass
                    self.mail_full.pop((account.id, uid), None)
                    ok, message = True, L("Message %d supprimé du serveur.") % uid
                else:
                    res = mail.fetch_recent(self.base_dir, account, password)
                    # also try to load folders once (on-demand, only during explicit refresh)
                    try:
                        folders = mail.list_folders(account, password)
                        self.mail_status.setdefault(account.id, {})['folders'] = folders
                    except Exception:
                        pass
                    ok = True
                    message = L("%d message(s) mis à jour — %d message(s) dans la boîte de réception.") % (res["fetched"], res["in_mailbox"])
            except mail.MailError as exc:
                message = str(exc)
                try:
                    with open('/tmp/private-browser-mail.log','a',encoding='utf-8') as _f:
                        _f.write("UI mail error kind=%s err=%s\n" % (kind, exc))
                except Exception:
                    pass
            except Exception as exc:
                message = L("Erreur : %s") % exc
                try:
                    with open('/tmp/private-browser-mail.log','a',encoding='utf-8') as _f:
                        _f.write("UI mail exception kind=%s err=%r\n" % (kind, exc))
                except Exception:
                    pass
            self.mail_status.setdefault(account.id, {}).update({"ok": ok, "message": message})
            mode = "list" if kind == "delete" else ("read" if kind == "full" else "list")
            GLib.idle_add(self._mail_after_action, tab, account.id, mode, dict(q or {}))

        threading.Thread(target=work, daemon=True).start()

    def _mail_after_action(self, tab, account_id, mode="list", q=None):
        try:
            if tab is not None and tab in self._tabs and (getattr(tab, "_internal_uri", "") or "").startswith("pb://mail"):
                q = dict(q or {})
                if mode == "read" and q.get("read"):
                    uid = q.get("read")
                    images = "&images=1" if q.get("images") == "1" else ""
                    tab.load("pb://mail?account=%s&read=%s%s" % (quote(str(account_id or ""), safe=""), quote(str(uid), safe=""), images))
                else:
                    tab.load("pb://mail?account=" + quote(str(account_id or ""), safe=""))
        except Exception:
            pass
        return False


    def _mail_delete_async(self, qs):
        mail = self._mail()
        flat = {}
        for key in ("account", "read"):
            try:
                flat[key] = (qs.get(key) or [""])[0]
            except Exception:
                flat[key] = ""
        account, _accounts = self._mail_account(flat.get("account", ""))
        if account is None:
            self.open_url("pb://mail")
            return
        try:
            uid = int(flat.get("read") or 0)
        except Exception:
            uid = 0
        if uid <= 0:
            self.mail_status[account.id] = {"ok": False, "message": L("Aucun message sélectionné pour la suppression.")}
            self.open_url("pb://mail?account=%s" % account.id)
            return
        # Explicit user action only: route through pb://mail?delete=1 so tab.load shows loading + runs one async job.
        self.open_url("pb://mail?account=%s&read=%d&delete=1" % (account.id, uid))
    def _mail_send_async(self, qs):
        mail = self._mail()
        flat = {}
        for key in ("account", "to", "cc", "subject", "body"):
            try:
                flat[key] = (qs.get(key) or [""])[0]
            except Exception:
                flat[key] = ""
        account, _accounts = self._mail_account(flat.get("account", ""))
        tab = self.current_tab()
        if account is None:
            self.open_url("pb://mail")
            return
        to, cc, subject, body = flat["to"], flat["cc"], flat["subject"], flat["body"]

        def show(sending):
            if tab is not None:
                tab.load("pb://mail?account=%s&compose=1%s&to=%s&subject=%s&body=%s"
                         % (account.id, "&sending=1" if sending else "", quote(to, safe=""),
                            quote(subject, safe=""), quote(body, safe="")))

        # Validation locale immédiate (aucune connexion) : le formulaire est conservé en cas d'erreur.
        try:
            mail.build_message(account, to, cc, subject, body)
        except mail.MailError as exc:
            self.mail_status[account.id] = {"ok": False, "message": str(exc)}
            show(False)
            return
        show(True)

        def work():
            try:
                password = mail.get_secret(self.base_dir, account.id)
                mail.send_mail(account, password, to, cc, subject, body)
                ok, message = True, L("Message envoyé.")
            except mail.MailError as exc:
                ok, message = False, str(exc)
            except Exception as exc:
                ok, message = False, L("Envoi impossible : %s") % exc
            self.mail_status[account.id] = {"ok": ok, "message": message}
            GLib.idle_add(self._mail_after_action, tab, account.id)

        threading.Thread(target=work, daemon=True).start()

    # ---- boîte de dialogue de configuration d'un compte ----

    def _mail_account_dialog_build(self, account_id=""):
        mail = self._mail()
        accounts = mail.list_accounts(self.base_dir)
        dialog = Gtk.Dialog(title=L("Compte mail (IMAP / SMTP)"), transient_for=self, flags=0)
        dialog.set_default_size(680, -1)
        dialog.add_button(L("Annuler"), Gtk.ResponseType.CANCEL)
        W = {}
        W["test"] = dialog.add_button(L("Tester la connexion"), Gtk.ResponseType.HELP)
        dialog.add_button(L("Supprimer ce compte"), Gtk.ResponseType.REJECT)
        dialog.add_button(L("Enregistrer"), Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(12)
        box.set_spacing(8)

        def entry(hint="", width=30):
            e = Gtk.Entry()
            e.set_placeholder_text(hint)
            e.set_width_chars(width)
            e.set_hexpand(True)
            return e

        def server_line(host_hint, port_hint):
            host = entry(host_hint, 26)
            port = entry(port_hint, 5)
            port.set_width_chars(6)
            sec = Gtk.ComboBoxText()
            sec.append("ssl", "SSL")
            sec.append("starttls", "STARTTLS")
            sec.set_active_id("ssl")
            line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            line.pack_start(host, True, True, 0)
            line.pack_start(port, False, False, 0)
            line.pack_start(sec, False, False, 0)
            return host, port, sec, line

        W["account"] = Gtk.ComboBoxText()
        W["account"].append("", L("＋ Nouveau compte"))
        for a in accounts:
            W["account"].append(a.id, "%s <%s>" % (a.name or a.email, a.email))
        W["provider"] = Gtk.ComboBoxText()
        for provider in mail.PROVIDERS:
            W["provider"].append(provider[0], provider[1])
        W["name"] = entry(L("Nom affiché pour l'envoi"))
        W["email"] = entry("vous@example.org")
        W["username"] = entry(L("identifiant (par défaut : l'adresse e-mail)"))
        W["password"] = entry(L("mot de passe ou mot de passe d'application"))
        W["password"].set_visibility(False)
        W["password"].set_invisible_char("•")
        W["imap_host"], W["imap_port"], W["imap_sec"], imap_line = server_line("serveur IMAP", "993")
        W["smtp_host"], W["smtp_port"], W["smtp_sec"], smtp_line = server_line("serveur SMTP", "587")

        grid = Gtk.Grid(column_spacing=10, row_spacing=6)
        rows = [(L("Compte"), W["account"]), (L("Nom affiché"), W["name"]), (L("Adresse e-mail"), W["email"]),
                (L("Fournisseur"), W["provider"]), (L("Utilisateur"), W["username"]), (L("Mot de passe"), W["password"]),
                (L("Serveur IMAP"), imap_line), (L("Serveur SMTP"), smtp_line)]
        for i, (label, widget) in enumerate(rows):
            lab = Gtk.Label(label=label)
            lab.set_xalign(1.0)
            grid.attach(lab, 0, i, 1, 1)
            grid.attach(widget, 1, i, 1, 1)
        box.pack_start(grid, False, False, 0)
        W["status"] = Gtk.Label(label="")
        W["status"].set_xalign(0)
        W["status"].set_line_wrap(True)
        box.pack_start(W["status"], False, False, 0)
        box.pack_start(Gtk.Label(label=(
            L("Le mot de passe est enregistré uniquement dans votre profil local (fichier réservé à votre utilisateur).\n"
            "Aucune connexion n'est faite sans votre action : rafraîchir, ouvrir un message, envoyer.\n"
            "Gmail / Yahoo : utilisez un « mot de passe d'application ». Les comptes qui exigent une connexion\n"
            "OAuth (Microsoft / Outlook personnels) ne sont pas pris en charge."))), False, False, 0)

        def apply_preset(_combo):
            preset = mail.provider_preset(W["provider"].get_active_id() or "custom")
            if preset[0] != "custom":
                W["imap_host"].set_text(preset[2])
                W["imap_port"].set_text(str(preset[3]))
                W["imap_sec"].set_active_id(preset[4])
                W["smtp_host"].set_text(preset[5])
                W["smtp_port"].set_text(str(preset[6]))
                W["smtp_sec"].set_active_id(preset[7])

        preset_handler = W["provider"].connect("changed", apply_preset)

        def fill(selected_id):
            acc = mail.get_account(self.base_dir, selected_id) if selected_id else None
            W["provider"].handler_block(preset_handler)
            try:
                if acc:
                    W["name"].set_text(acc.name)
                    W["email"].set_text(acc.email)
                    W["username"].set_text(acc.username)
                    W["imap_host"].set_text(acc.imap_host)
                    W["imap_port"].set_text(str(acc.imap_port))
                    W["imap_sec"].set_active_id(acc.imap_security)
                    W["smtp_host"].set_text(acc.smtp_host)
                    W["smtp_port"].set_text(str(acc.smtp_port))
                    W["smtp_sec"].set_active_id(acc.smtp_security)
                    W["provider"].set_active_id(mail.guess_provider(acc))
                else:
                    for key in ("name", "email", "username"):
                        W[key].set_text("")
                    W["imap_host"].set_text("")
                    W["imap_port"].set_text("993")
                    W["imap_sec"].set_active_id("ssl")
                    W["smtp_host"].set_text("")
                    W["smtp_port"].set_text("587")
                    W["smtp_sec"].set_active_id("starttls")
                    W["provider"].set_active_id("custom")
            finally:
                W["provider"].handler_unblock(preset_handler)
            W["password"].set_text("")
            has_secret = bool(acc and mail.has_secret(self.base_dir, acc.id))
            W["password"].set_placeholder_text(
                L("inchangé (déjà enregistré) — saisissez-en un pour remplacer") if has_secret
                else L("mot de passe ou mot de passe d'application"))
            W["status"].set_text("")

        W["account"].connect("changed", lambda combo: fill(combo.get_active_id() or ""))
        initial = account_id if any(a.id == account_id for a in accounts) else ""
        W["account"].set_active_id(initial)
        fill(initial)
        return dialog, W

    def _mail_fields_to_account(self, W):
        """Lit le formulaire -> (compte, mot de passe). Lève MailError si un champ est invalide."""
        mail = self._mail()
        existing_id = W["account"].get_active_id() or ""
        previous = mail.get_account(self.base_dir, existing_id) if existing_id else None
        email = W["email"].get_text().strip()
        if not mail.is_valid_address(email):
            raise mail.MailError(L("Adresse e-mail invalide (ex : vous@example.org)."))

        def port_of(widget, default):
            raw = widget.get_text().strip()
            try:
                value = int(raw) if raw else int(default)
            except ValueError:
                raise mail.MailError(L("Port invalide : %s") % raw)
            if not 1 <= value <= 65535:
                raise mail.MailError(L("Port hors limites (1-65535) : %d") % value)
            return value

        account = mail.MailAccount(
            id=existing_id,
            name=W["name"].get_text().strip(),
            email=email,
            imap_host=W["imap_host"].get_text().strip(),
            imap_port=port_of(W["imap_port"], 993),
            imap_security=W["imap_sec"].get_active_id() or "ssl",
            smtp_host=W["smtp_host"].get_text().strip(),
            smtp_port=port_of(W["smtp_port"], 587),
            smtp_security=W["smtp_sec"].get_active_id() or "starttls",
            username=W["username"].get_text().strip() or email,
            last_refresh_at=previous.last_refresh_at if previous else "",
            created_at=previous.created_at if previous else "",
        )
        if not account.imap_host:
            raise mail.MailError(L("Serveur IMAP requis (ex : imap.example.org)."))
        if not account.smtp_host:
            raise mail.MailError(L("Serveur SMTP requis (ex : smtp.example.org)."))
        password = W["password"].get_text()
        if not password and previous:
            password = mail.get_secret(self.base_dir, previous.id)   # mot de passe inchangé
        if not password:
            raise mail.MailError(L("Mot de passe requis."))
        return account, password

    def _mail_show_test_result(self, W, result):
        try:
            lines = ["%s %s — %s" % ("✅" if ok else "❌", name, detail) for name, ok, detail in result]
            W["status"].set_text("\n".join(lines))
            W["test"].set_sensitive(True)
        except Exception:
            pass
        return False

    def _mail_account_dialog(self, account_id=""):
        mail = self._mail()
        dialog, W = self._mail_account_dialog_build(account_id)
        dialog.show_all()
        while True:
            resp = dialog.run()
            if resp == Gtk.ResponseType.HELP:
                try:
                    account, password = self._mail_fields_to_account(W)
                except mail.MailError as exc:
                    W["status"].set_text(str(exc))
                    continue
                W["test"].set_sensitive(False)
                W["status"].set_text(L("Test de connexion en cours…"))

                def work(account=account, password=password):
                    GLib.idle_add(self._mail_show_test_result, W, mail.test_connection(account, password))

                threading.Thread(target=work, daemon=True).start()
                continue
            if resp == Gtk.ResponseType.OK:
                try:
                    account, password = self._mail_fields_to_account(W)
                except mail.MailError as exc:
                    self._message(L("Compte mail"), str(exc))
                    continue
                mail.save_account(self.base_dir, account)
                mail.save_secret(self.base_dir, account.id, password)
                self.settings.mail_last_account = account.id
                self._save_settings_quiet()
                break
            if resp == Gtk.ResponseType.REJECT:
                target_id = W["account"].get_active_id() or ""
                if not target_id:
                    self._message(L("Compte mail"), L("Sélectionnez d'abord un compte existant à supprimer."))
                    continue
                confirm = Gtk.MessageDialog(transient_for=dialog, modal=True, message_type=Gtk.MessageType.QUESTION,
                                            buttons=Gtk.ButtonsType.OK_CANCEL, text=L("Supprimer ce compte mail ?"))
                confirm.format_secondary_text(
                    L("Le compte, son mot de passe et ses aperçus locaux seront supprimés de ce navigateur.\n"
                    "Aucun message n'est supprimé sur le serveur."))
                remove = confirm.run() == Gtk.ResponseType.OK
                confirm.destroy()
                if remove:
                    mail.delete_account(self.base_dir, target_id)
                    self.mail_full = {k: v for k, v in self.mail_full.items() if k[0] != target_id}
                    self.mail_status.pop(target_id, None)
                    if self.settings.mail_last_account == target_id:
                        self.settings.mail_last_account = ""
                        self._save_settings_quiet()
                    W["account"].set_active_id("")
                continue
            break
        dialog.destroy()
        self._mail_after_action(self.current_tab(), self.settings.mail_last_account or "")

    def _ui_eval(self, tab, js: str, done) -> None:
        """Valeur d'une expression JavaScript de la page : done(texte), ou done(None) en cas d'échec."""
        def got(view, res):
            try:
                v = view.evaluate_javascript_finish(res)
                value = v.to_string() if v.is_string() else None
            except Exception as e:
                print('page value failed:', e)
                value = None
            done(value)
        tab.webview.evaluate_javascript(js, -1, None, None, None, got)

    def _ui_pick_book(self, save: bool, title: str, default_name: str = ''):
        chooser = Gtk.FileChooserDialog(title=title, parent=self,
                                        action=Gtk.FileChooserAction.SAVE if save else Gtk.FileChooserAction.OPEN)
        chooser.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
                            Gtk.STOCK_SAVE if save else Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
        if save:
            chooser.set_do_overwrite_confirmation(True)
            chooser.set_current_name(default_name)
        else:
            flt = Gtk.FileFilter()
            flt.set_name('EPUB, EPUBX, TXT, HTML')
            for ext in ('epub', 'epubx', 'txt', 'html', 'htm', 'xhtml'):
                flt.add_pattern('*.' + ext)
                flt.add_pattern('*.' + ext.upper())
            chooser.add_filter(flt)
        chooser.set_current_folder(str(_downloads_dir()))
        r = chooser.run()
        filename = chooser.get_filename()
        chooser.destroy()
        return filename if r == Gtk.ResponseType.OK and filename else None

    def _ui_pick_folder(self, title: str):
        chooser = Gtk.FileChooserDialog(title=title, parent=self, action=Gtk.FileChooserAction.SELECT_FOLDER)
        chooser.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, L("Choisir ce dossier"), Gtk.ResponseType.OK)
        chooser.set_current_folder(os.path.expanduser('~'))
        r, name = chooser.run(), chooser.get_filename()
        chooser.destroy()
        return name if r == Gtk.ResponseType.OK and name else None

    def _ui_pick_files(self, title: str):
        chooser = Gtk.FileChooserDialog(title=title, parent=self, action=Gtk.FileChooserAction.OPEN)
        chooser.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_ADD, Gtk.ResponseType.OK)
        chooser.set_select_multiple(True)
        chooser.set_current_folder(str(_downloads_dir()))
        r, names = chooser.run(), chooser.get_filenames()
        chooser.destroy()
        return names if r == Gtk.ResponseType.OK else []

    WEBRTC = False          # WebKitGTK des distributions : pas de RTCPeerConnection

    def _ui_direct(self, url: str) -> None:
        """Site qui a besoin de WebRTC : dans un autre navigateur, jamais dans celui-ci."""
        kind = 'x-scheme-handler/https'
        apps = [a for a in [Gio.AppInfo.get_default_for_type(kind, False), *Gio.AppInfo.get_all_for_type(kind)]
                if a is not None and 'private-browser' not in ((a.get_id() or '') + (a.get_commandline() or '')).lower() and 'ui_linux' not in (a.get_commandline() or '')]
        try:
            if apps and apps[0].launch_uris([url], None):
                return
        except GLib.Error as e:
            print('other browser:', e.message)
        self._message(self._tf('Envoi direct', 'Direct sending'), self._tf('Aucun autre navigateur trouvé. Ouvrez cette adresse dans Firefox ou Chrome : ', 'No other browser found. Open this address in Firefox or Chrome: ') + url)

    def _ui_trash(self, path) -> bool:
        try:
            return Gio.File.new_for_path(str(path)).trash(None)
        except GLib.Error as e:
            print('trash failed:', e.message)
            return False

    def _ui_pick_file(self, save: bool, title: str, default_name: str = '', ext: str = 'csv'):
        chooser = Gtk.FileChooserDialog(title=title, parent=self,
                                        action=Gtk.FileChooserAction.SAVE if save else Gtk.FileChooserAction.OPEN)
        chooser.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
                            Gtk.STOCK_SAVE if save else Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
        flt = Gtk.FileFilter()
        flt.set_name({'csv': 'CSV', 'fav': 'HTML, JSON'}.get(ext, 'Texte (.md, .txt)'))
        for e in {'csv': ('csv', 'CSV'), 'fav': ('html', 'htm', 'json')}.get(ext, ('md', 'txt')):
            flt.add_pattern('*.' + e)
        chooser.add_filter(flt)
        if save:
            chooser.set_do_overwrite_confirmation(True)
            if default_name:
                chooser.set_current_name(default_name)
        try:
            chooser.set_current_folder(os.path.expanduser('~'))
        except Exception:
            pass
        r = chooser.run()
        filename = chooser.get_filename()
        chooser.destroy()
        return filename if r == Gtk.ResponseType.OK and filename else None

    def _ui_confirm(self, title: str, text: str) -> bool:
        dlg = Gtk.MessageDialog(transient_for=self, flags=0, message_type=Gtk.MessageType.WARNING,
                                buttons=Gtk.ButtonsType.OK_CANCEL, text=title)
        dlg.format_secondary_text(text)
        r = dlg.run()
        dlg.destroy()
        return r == Gtk.ResponseType.OK

    def _ui_clipboard(self, text: str, keep: bool = False) -> None:
        cb = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        cb.set_text(text, -1)
        if keep:
            return

        def _clear(expected=text):
            # Efface le presse-papiers après 30 s s'il contient encore la valeur copiée.
            try:
                if cb.wait_for_text() == expected:
                    cb.set_text('', -1)
            except Exception:
                pass
            return False
        GLib.timeout_add_seconds(30, _clear)

    def _message(self, title: str, text: str):
        dialog = Gtk.MessageDialog(
            transient_for=self,
            flags=0,
            message_type=Gtk.MessageType.INFO,
            buttons=Gtk.ButtonsType.OK,
            text=title,
        )
        dialog.format_secondary_text(text)
        dialog.run()
        dialog.destroy()

    def _quit(self):
        if not self.downloads_confirm_quit():
            return
        if self._gesture_client is not None:
            try:
                self._gesture_client.stop()
            except Exception:
                pass
        if self.settings.clean_on_exit:
            self._clear_data_silent()
        self._save_settings_quiet()
        Gtk.main_quit()

    def _toggle_clean_on_exit(self):
        self.settings.clean_on_exit = not self.settings.clean_on_exit
        self._save_settings_quiet()
        state = "ON" if self.settings.clean_on_exit else "OFF"
        self._message(L("Clean on exit"), L(f"Clear browsing data on exit: {state}"))

    # --- Gestes VigiRing (bague connectée, optionnel) --------------------------------------------
    def _apply_gestures_setting(self):
        if getattr(self.settings, "gestures_enabled", False):
            if self._gesture_client is None:
                self._gesture_client = GestureClient(self._on_gesture_event)
            try:
                self._gesture_client.start()
            except Exception:
                pass
        elif self._gesture_client is not None:
            try:
                self._gesture_client.stop()
            except Exception:
                pass

    def _set_gestures(self, enabled: bool):
        enabled = bool(enabled)
        self.settings.gestures_enabled = enabled
        self._save_settings_quiet()
        self._apply_gestures_setting()
        if enabled:
            text = L("Gestes VigiRing : ON — CLIC = Espace, ROTATION = Tab, GRAND GESTE = Maj+Tab (démon VigiRing requis)")
        else:
            text = L("Gestes VigiRing : OFF")
        try:
            self.status.set_text(text)
        except Exception:
            pass

    def _on_gesture_event(self, event):
        if not getattr(self.settings, "gestures_enabled", False):
            return
        try:
            GLib.idle_add(self._apply_gesture_event, event)
        except Exception:
            pass

    @staticmethod
    def _gesture_action_for(gesture):
        return {"tap": "space", "rotate": "next", "swipe": "prev"}.get(str(gesture or ""), "")

    def _apply_gesture_event(self, event):
        if not getattr(self.settings, "gestures_enabled", False):
            return False
        action = self._gesture_action_for(event.get("gesture"))
        if not action:
            return False
        tab = self.current_tab()
        if tab is None:
            return False
        try:
            tab.webview.grab_focus()
        except Exception:
            pass
        js = "window.__pbGesture && window.__pbGesture(" + repr(action) + ")"
        try:
            tab.webview.evaluate_javascript(js, -1, None, None, None, None, None)
        except Exception:
            try:
                tab.webview.run_javascript(js, None, None, None)
            except Exception:
                pass
        return False

    def _clear_data_silent(self):
        self.downloads_clear_history()
        try:
            manager = self.web_context.get_website_data_manager()
            types = (
                WebKit2.WebsiteDataTypes.COOKIES
                | WebKit2.WebsiteDataTypes.DISK_CACHE
                | WebKit2.WebsiteDataTypes.LOCAL_STORAGE
                | WebKit2.WebsiteDataTypes.SESSION_STORAGE
                | WebKit2.WebsiteDataTypes.INDEXEDDB_DATABASES
                | WebKit2.WebsiteDataTypes.OFFLINE_APPLICATION_CACHE
            )
            manager.clear(types, 0, None, None, None)
            self._mail().clear_cache(self.base_dir)   # aperçus mail seulement (comptes conservés)
        except Exception:
            pass

    def _save_settings_quiet(self):
        try:
            self.settings.save(self.config_path)
        except Exception:
            pass

    def _apply_theme(self):
        theme = get_theme(self.base_dir, getattr(self.settings, 'theme_id', 'nordic-frost'))
        css = gtk_css(theme)
        provider = Gtk.CssProvider()
        try:
            provider.load_from_data(css.encode('utf-8'))
        except Exception:
            try:
                provider.load_from_data(css)
            except Exception:
                return
        screen = Gdk.Screen.get_default()
        if not screen:
            return
        # replace previous provider
        old = getattr(self, '_theme_provider', None)
        if old is not None:
            try:
                Gtk.StyleContext.remove_provider_for_screen(screen, old)
            except Exception:
                pass
        Gtk.StyleContext.add_provider_for_screen(screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        self._theme_provider = provider

    def _page_style(self, extra_css: str = "") -> str:
        theme = get_theme(self.base_dir, getattr(self.settings, 'theme_id', 'nordic-frost'))
        css = page_css(theme)
        if extra_css:
            css += "\n" + extra_css
        return "<style>" + css + "</style>"

    def _choose_theme(self):
        themes = list_themes(self.base_dir)
        dialog = Gtk.Dialog(title=L("Thème visuel"), transient_for=self, flags=0)
        dialog.add_button(L("Annuler"), Gtk.ResponseType.CANCEL)
        dialog.add_button(L("Exporter..."), Gtk.ResponseType.HELP)
        dialog.add_button(L("Importer..."), Gtk.ResponseType.APPLY)
        dialog.add_button(L("Appliquer"), Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(10)
        box.set_spacing(8)
        combo = Gtk.ComboBoxText()
        for th in themes:
            combo.append(th.id, th.name)
        current = getattr(self.settings, 'theme_id', 'nordic-frost')
        ids = {t.id for t in themes}
        combo.set_active_id(current if current in ids else ('nordic-frost' if 'nordic-frost' in ids else (themes[0].id if themes else 'nordic-frost')))
        box.pack_start(Gtk.Label(label=L("Choisir un thème visuel :")), False, False, 0)
        box.pack_start(combo, False, False, 0)
        box.pack_start(Gtk.Label(label=L("Pour une meilleure lisibilité : « Contraste élevé — noir » ou « — blanc »."), xalign=0), False, False, 0)
        box.pack_start(Gtk.Label(label=L("Un fichier par thème (JSON). Ex: nordic-frost.theme.json. Vous pouvez exporter/importer."), xalign=0), False, False, 0)
        dialog.show_all()
        while True:
            resp = dialog.run()
            tid = combo.get_active_id() or 'nordic-frost'
            if resp == Gtk.ResponseType.APPLY:
                chooser = Gtk.FileChooserDialog(title=L("Importer un thème (.theme.json)"), parent=self, action=Gtk.FileChooserAction.OPEN)
                chooser.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
                filt = Gtk.FileFilter(); filt.set_name("Theme JSON"); filt.add_pattern("*.json")
                chooser.add_filter(filt)
                if chooser.run() == Gtk.ResponseType.OK and chooser.get_filename():
                    try:
                        imported = import_theme_file(self.base_dir, Path(chooser.get_filename()))
                        self._message(L("Thème importé"), L(f"Thème importé: {imported.name}\nID: {imported.id}\nFichier: profiles/default/themes/{imported.id}.theme.json"))
                        # refresh combo
                        combo.remove_all()
                        themes = list_themes(self.base_dir)
                        for th in themes:
                            combo.append(th.id, th.name)
                        combo.set_active_id(imported.id)
                    except Exception as e:
                        self._message(L("Import thème"), L(f"Échec: {e}"))
                chooser.destroy()
                continue
            if resp == Gtk.ResponseType.HELP:
                theme = get_theme(self.base_dir, tid)
                chooser = Gtk.FileChooserDialog(title=L("Exporter le thème"), parent=self, action=Gtk.FileChooserAction.SAVE)
                chooser.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_SAVE, Gtk.ResponseType.OK)
                chooser.set_current_name(f"{theme.id}.theme.json")
                if chooser.run() == Gtk.ResponseType.OK and chooser.get_filename():
                    try:
                        out = export_theme(self.base_dir, tid, Path(chooser.get_filename()))
                        self._message(L("Thème exporté"), L(f"Exporté vers:\n{out}"))
                    except Exception as e:
                        self._message(L("Export thème"), L(f"Échec: {e}"))
                chooser.destroy()
                continue
            if resp != Gtk.ResponseType.OK:
                dialog.destroy()
                return
            # Appliquer
            self.settings.theme_id = tid
            self.settings.theme_before_contrast = ''   # choix explicite : on ne le remplacera plus
            self._save_settings_quiet()
            dialog.destroy()
            self._set_theme_now(tid)
            self._announce(L(f"Thème appliqué : {get_theme(self.base_dir, tid).name}"))
            return

    def _sync_high_contrast(self, on: bool, dark: bool = True):
        """Le système passe en contraste élevé (ou en sort) : suivre, si l'option est active."""
        st = self.settings
        if not getattr(st, 'high_contrast_auto', True):
            return
        cur = getattr(st, 'theme_id', '') or ''
        is_hc = cur.startswith('contraste-eleve')
        if on and not is_hc:
            st.theme_before_contrast = cur or 'nordic-frost'
            tid = 'contraste-eleve-noir' if dark else 'contraste-eleve-blanc'
            self._set_theme_now(tid)
            self._save_settings_quiet()
            self._announce(L("Contraste élevé du système : thème ") + get_theme(self.base_dir, tid).name)
        elif not on and is_hc and st.theme_before_contrast:
            tid = st.theme_before_contrast
            st.theme_before_contrast = ''
            self._set_theme_now(tid)
            self._save_settings_quiet()
            self._announce(L("Thème rétabli : ") + get_theme(self.base_dir, tid).name)

    def _watch_desktop_contrast(self):
        """Linux : réglage « Contraste élevé » du bureau (GNOME, Cinnamon, MATE…)."""
        try:
            src = Gio.SettingsSchemaSource.get_default()
            if src is None or src.lookup('org.gnome.desktop.a11y.interface', True) is None:
                return
            gs = Gio.Settings.new('org.gnome.desktop.a11y.interface')
            if 'high-contrast' not in gs.list_keys():
                return
        except Exception:
            return
        self._a11y_gsettings = gs   # garder la référence (sinon plus de signal)

        def check(*_a):
            on = bool(gs.get_boolean('high-contrast'))
            try:
                dark = bool(Gtk.Settings.get_default().get_property('gtk-application-prefer-dark-theme'))
                name = (Gtk.Settings.get_default().get_property('gtk-theme-name') or '').lower()
                dark = dark or 'inverse' in name or 'dark' in name
            except Exception:
                dark = True
            self._sync_high_contrast(on, dark)
        gs.connect('changed::high-contrast', check)
        GLib.idle_add(lambda: (check(), False)[1])

    def _set_theme_now(self, tid: str):
        """Applique le thème à l'interface et recharge les pages internes ouvertes."""
        self.settings.theme_id = tid
        self._apply_theme()
        for tab in list(self._tabs):
            try:
                uri = getattr(tab, '_internal_uri', '') or tab.uri or ''
                if uri.startswith('pb://'):
                    tab.load(uri)
            except Exception:
                pass


ICONS_DIR = Path(__file__).resolve().parent / "icons"


def _about_logo_h1() -> str:
    uri = app_icon_data_uri(128)
    if not uri:
        return "\n<h1>Private Browser</h1>"
    return ("\n<h1 style='display:flex;align-items:center;gap:16px'>"
            f"<img src='{uri}' alt='' width='72' height='72' style='border-radius:16px'>"
            "Private Browser</h1>")


def _install_app_icon():
    """Icône de l'application (fenêtre, barre des tâches, Alt+Tab) et nom de classe de fenêtre.

    Le nom « private-browser » correspond à StartupWMClass du fichier .desktop : la barre des
    tâches regroupe ainsi la fenêtre avec le lanceur et affiche le bon logo.
    """
    try:
        GLib.set_prgname("private-browser")
        GLib.set_application_name("Private Browser")
        Gdk.set_program_class("private-browser")
    except Exception:
        pass
    pixbufs = []
    for size in (16, 24, 32, 48, 64, 128, 256):
        f = ICONS_DIR / f"private-browser-{size}.png"
        if f.exists():
            try:
                pixbufs.append(GdkPixbuf.Pixbuf.new_from_file(str(f)))
            except Exception:
                pass
    if pixbufs:
        Gtk.Window.set_default_icon_list(pixbufs)


def app_icon_data_uri(size: int = 128) -> str:
    """Logo en data: URI pour les pages internes (chargées sans adresse de base)."""
    import base64
    try:
        data = (ICONS_DIR / f"private-browser-{size}.png").read_bytes()
    except OSError:
        return ""
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


def main(argv=None):
    from core import launch
    args = list(sys.argv[1:] if argv is None else argv)
    targets = launch.targets_from_argv(args, os.getcwd())
    inst = None
    if not os.environ.get('PB_MULTI_INSTANCE'):
        try:
            inst = launch.UnixSingleInstance(BASE_DIR)
            if not inst.acquire():
                # Une fenêtre est déjà ouverte : elle ouvre les adresses, cette copie s'arrête.
                if inst.send(targets):
                    return 0
                print('Private Browser déjà ouvert mais injoignable : ouverture d\'une seconde fenêtre.')
                inst = None
        except Exception as e:
            print('instance unique indisponible :', e)
            inst = None
    _install_app_icon()
    win = PrivateBrowser(start_urls=targets)
    if inst is not None:
        try:
            launch.watch_with_glib(inst, win.open_from_launcher)
        except Exception as e:
            print('écoute des liens externes indisponible :', e)
    def _on_destroy(*_):
        if inst is not None:
            inst.close()
        win.pdf_cleanup()
        if win.settings.clean_on_exit:
            win._clear_data_silent()
        win._save_settings_quiet()
        Gtk.main_quit()
    win.connect("destroy", _on_destroy)
    win.show_all()
    Gtk.main()
    # Aussi après Fichier › Quitter (Ctrl+Q), qui arrête la boucle sans détruire la fenêtre.
    win.pdf_cleanup()
    if inst is not None:
        inst.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
