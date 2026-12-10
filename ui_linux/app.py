from __future__ import annotations

import hashlib
import json
import sys
import threading
import time
import datetime
from pathlib import Path
from urllib.parse import urlparse

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gdk, Gio, GLib, Gtk, WebKit2  # noqa: E402
try:
    gi.require_version('Rsvg', '2.0')
    from gi.repository import Rsvg  # noqa: E402
except Exception:  # pragma: no cover
    Rsvg = None
import cairo  # noqa: E402

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from core.adblock import rules_json  # noqa: E402
from core.blocker import Blocker, domain_from_url, load_list_file, save_list_file  # noqa: E402
from core.bookmarks import add_bookmark, bookmarks_path, load_bookmarks, move_bookmark, remove_bookmark, save_bookmarks, update_bookmark  # noqa: E402
from core.config import Settings, SEARCH_ENGINES, DNS_PRESETS, default_config_path, default_data_dir, list_cache_dir  # noqa: E402
from core.lists import ensure_builtin_lists, load_enabled_lists, update_list_from_url  # noqa: E402
from core.storage import add_blocked_event, add_history, blocked_stats, clear_blocked_events, clear_history, init_db, list_history  # noqa: E402
from core.dns_resolver import DohResolver  # noqa: E402
from core.nostr import (  # noqa: E402
    NIP07_STUB_JS,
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
from core.alt_frontends import redirect_url  # noqa: E402
from core.blossom import upload_file as blossom_upload_file  # noqa: E402
from core.rss import feeds_path, load_feeds, save_feeds, add_feed, remove_feed, fetch_feed  # noqa: E402
from core.themes import get_theme, list_themes, import_theme_file, export_theme, gtk_css, page_css  # noqa: E402
from core.i18n import t as i18n_t, normalize_lang, detect_lang, SUPPORTED_LANGS, LANG_NAMES  # noqa: E402
from core.radios import radios_path, load_radios, preset_radios, add_radio, remove_radio  # noqa: E402
from core.weather import (  # noqa: E402
    PRESET_CITIES,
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
    def __init__(self, app: "PrivateBrowser", private: bool = False):
        self.app = app
        self.private = private
        self.blocked_requests = 0
        self._internal_uri = ""

        self.context = WebKit2.WebContext.new_ephemeral() if private else app.web_context
        try:
            self.context.set_cache_model(WebKit2.CacheModel.DOCUMENT_VIEWER)
        except Exception:
            pass
        # pb:// pages are handled directly in decide-policy/load() for reliability.
        # Avoid registering the custom scheme to prevent WebKitGTK "register more than once" criticals.

        # WebKitGTK needs context at construction time for custom schemes (pb://).
        self.webview = WebKit2.WebView.new_with_context(self.context)
        self.content_manager = self.webview.get_user_content_manager()
        nostr_script = WebKit2.UserScript(
            self.app.nip07_script(),
            WebKit2.UserContentInjectedFrames.ALL_FRAMES,
            WebKit2.UserScriptInjectionTime.START,
            None,
            None,
        )
        self.content_manager.add_script(nostr_script)
        feedback_script = WebKit2.UserScript(
            CLICK_FEEDBACK_JS,
            WebKit2.UserContentInjectedFrames.ALL_FRAMES,
            WebKit2.UserScriptInjectionTime.START,
            None,
            None,
        )
        self.content_manager.add_script(feedback_script)

        settings = self.webview.get_settings()
        settings.set_enable_developer_extras(False)
        settings.set_enable_smooth_scrolling(True)
        settings.set_enable_javascript(True)
        settings.set_javascript_can_access_clipboard(False)
        settings.set_media_playback_requires_user_gesture(True)
        try:
            settings.set_enable_site_specific_quirks(True)
        except Exception:
            pass

        self.webview.connect("load-changed", self._on_load_changed)
        self.webview.connect("notify::estimated-load-progress", self._on_progress_changed)
        self.webview.connect("notify::uri", self._on_uri_changed)
        self.webview.connect("notify::title", self._on_title_changed)
        self.webview.connect("decide-policy", self._on_decide_policy)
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

    def _on_decide_policy(self, webview, decision, decision_type):
        if decision_type == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            nav = decision.get_navigation_action()
            req = nav.get_request()
            url = req.get_uri() or ""

            # Handle internal pb:// pages/actions reliably (even if scheme handler fails)
            if url.startswith("pb://"):
                decision.ignore()
                # Keep internal actions/navigation in same tab.
                # (External http/https links from pb:// pages open in a new tab below.)
                self.load(url)
                return True

            # Clean tracking params / apply privacy redirects on main-frame navigations
            try:
                is_main = nav.is_main_frame()
            except Exception:
                is_main = True
            if is_main and url.startswith(("http://", "https://")):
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
                    self.app.new_tab(target)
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
            if url.startswith("pb://action/"):
                self.app.handle_home_action(url)
                decision.ignore()
                return True
            if url and self.app.should_allow(url, self, count=False):
                self.app.open_url_in_new_tab(clean_url(url))
            decision.ignore()
            return True
        return False

    def _on_load_changed(self, webview, event):
        if event == WebKit2.LoadEvent.STARTED:
            self.blocked_requests = 0
            try:
                self.app.set_loading_state(self, True, 0)
            except Exception:
                pass
        if event == WebKit2.LoadEvent.COMMITTED:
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
                title = request.get_title() or "Choisir un fichier"
            except Exception:
                title = "Choisir un fichier"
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
                    gfilter.set_name("Fichiers acceptés")
                    dialog.add_filter(gfilter)
            except Exception:
                pass
            allf = Gtk.FileFilter(); allf.set_name("Tous les fichiers"); allf.add_pattern("*")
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

    def load(self, url: str):
        u = (url or "").strip()
        ul = u.lower().rstrip('/')
        if ul == "pb://home":
            self._internal_uri = "pb://home"
            self.webview.load_html(self.app.render_home_page(), None)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul == "pb://news":
            self._internal_uri = "pb://news"
            # Fast local render (no network). User can refresh to fetch feeds.
            self.webview.load_html(self.app.render_news_page(loading=False), None)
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
        if ul == "pb://music":
            self._internal_uri = "pb://music"
            self.webview.load_html(self.app.render_music_page(), None)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul.startswith("pb://about"):
            lang = "en" if "lang=en" in ul else "fr"
            self._internal_uri = f"pb://about?lang={lang}"
            self.webview.load_html(self.app.render_about_page(lang=lang), None)
            GLib.idle_add(self.app.sync_url_entry, self)
            return
        if ul == "pb://play":
            self._internal_uri = "pb://play"
            self.webview.load_html(self.app.render_play_page(), None)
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
        if real and not real.startswith('about:'):
            self._internal_uri = ""
            return real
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


def _popup_menu(menu, widget=None):
    try:
        menu.show_all()
        if widget is not None:
            menu.popup_at_widget(widget, Gdk.Gravity.SOUTH, Gdk.Gravity.NORTH_WEST, None)
        else:
            menu.popup_at_pointer(None)
    except Exception:
        try:
            menu.popup(None, None, None, None, 3, Gtk.get_current_event_time())
        except Exception:
            pass


class PrivateBrowser(Gtk.Window):
    def _effective_lang(self):
        lang = (getattr(self.settings, 'language', 'auto') or 'auto').strip().lower()
        if lang == 'auto':
            detected = detect_lang()
            return detected if detected in SUPPORTED_LANGS else 'fr'
        lang = normalize_lang(lang)
        return lang if lang in SUPPORTED_LANGS else 'fr'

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
        if lb is None:
            return
        for row in list(lb.get_children()):
            lb.remove(row)
        account, _accounts = self._mail_sidebar_account()
        if account is None:
            row = Gtk.ListBoxRow(); row.add(Gtk.Label(label='Aucun compte mail', xalign=0)); lb.add(row); lb.show_all(); return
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
                    raise mail.MailError("Mot de passe absent pour ce compte.")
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

    def _local_nav(self, lang=None):
        lang = normalize_lang(lang or self._effective_lang())
        other = 'en' if lang == 'fr' else 'fr'
        other_name = LANG_NAMES.get(other, other)
        return ("<div class='links topnav' style='display:flex;gap:14px;align-items:center;flex-wrap:wrap;'>"
                f"<a href='pb://home'>{i18n_t(lang,'nav.home')}</a>"
                "<details style='display:inline-block;position:relative;'>"
                f"<summary style='cursor:pointer;list-style:none;color:var(--accent);font-weight:600;'>{i18n_t(lang,'nav.office')} ▾</summary>"
                "<div style='position:absolute;left:0;top:1.6em;z-index:20;min-width:180px;background:var(--surface2);border:1px solid var(--border);border-radius:10px;padding:8px 10px;box-shadow:0 8px 20px rgba(0,0,0,.12);'>"
                "<div><a href='https://proappli.com/writer.php'>Writer</a></div>"
                "<div><a href='https://proappli.com/tabler.php'>Tabler</a></div>"
                "<div><a href='https://proappli.com/presenter.php'>Presenter</a></div>"
                "<div><a href='https://proappli.com/organizer.php'>Organizer</a></div>"
                "<div><a href='https://proappli.com/quicktasks.php'>QuickTasks</a></div>"
                "</div></details>"
                f"<a href='pb://news'>{i18n_t(lang,'nav.news')}</a>"
                f"<a href='pb://weather'>{i18n_t(lang,'nav.weather')}</a>"
                f"<a href='pb://music'>{i18n_t(lang,'nav.music')}</a>"
                f"<a href='pb://play'>{i18n_t(lang,'nav.play')}</a>"
                f"<a href='pb://mail'>{i18n_t(lang,'nav.mail')}</a>"
                f"<a href='pb://about?lang={lang}'>{i18n_t(lang,'nav.about')}</a>"
                f"<span style='margin-left:auto;font-size:13px'><a href='pb://action/set-lang?lang={other}' title='{i18n_t(lang,'lang.label')}'>{other_name}</a></span>"
                "</div>")

    def __init__(self):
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
        self._apply_protection_level_to_flags()
        self._ensure_default_lists()
        self.identity_store = load_identity_store(self.base_dir)
        self._ensure_default_identities()
        self.identity = get_active_identity(self.identity_store)

        self.blocker = self._build_blocker()
        init_db(self.base_dir)

        data_manager = WebKit2.WebsiteDataManager()
        self.web_context = WebKit2.WebContext.new_with_website_data_manager(data_manager)
        self.cookie_manager = self.web_context.get_cookie_manager()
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

        self._build_ui()
        # Build content filters only when explicitly enabled (can be slow/unstable on some systems)
        if self.filter_store_enabled:
            try:
                self.filter_store = WebKit2.UserContentFilterStore.new(str(_filter_store_dir()))
                self._build_content_filter()
            except Exception as e:
                print('content filter disabled:', e)
                self.filter_store_enabled = False
                self.filter_store = None
        self.new_tab(self.settings.home_url)

    def _active_identity(self):
        ident = get_active_identity(self.identity_store)
        self.identity = ident
        return ident

    def _ensure_default_identities(self):
        if self.identity_store.identities:
            # ensure avatars exist
            changed = False
            for ident in self.identity_store.identities:
                if not ident.avatar_path or not (self.base_dir / ident.avatar_path).exists():
                    try:
                        p = generate_avatar(self.base_dir, ident.id, f"{ident.name}|{ident.role}|{ident.npub}", DEFAULT_AVATAR_STYLE)
                        ident.avatar_path = str(p.relative_to(self.base_dir))
                        changed = True
                    except Exception:
                        pass
            if changed:
                save_identity_store(self.base_dir, self.identity_store)
            return
        # create requested default accounts
        defaults = [
            ("David J. CHEMLA", "Ecrivain", DEFAULT_AVATAR_STYLE),
            ("anon", "anonyme", DEFAULT_AVATAR_STYLE),
        ]
        for name, role, style in defaults:
            ident = create_identity(name=name, role=role, avatar_style=style)
            try:
                p = generate_avatar(self.base_dir, ident.id, f"{ident.name}|{ident.role}|{ident.npub}", style)
                ident.avatar_path = str(p.relative_to(self.base_dir))
            except Exception:
                ident.avatar_path = ""
            upsert_identity(self.identity_store, ident)
        if self.identity_store.identities:
            self.identity_store.active_id = self.identity_store.identities[0].id
        save_identity_store(self.base_dir, self.identity_store)

    def nip07_script(self) -> str:
        ident = self._active_identity()
        pubkey = ((ident.npub if ident else "") or "").replace("\\", "\\\\").replace('"', '\\"')
        name = (((ident.label) if ident else "") or "").replace("\\", "\\\\").replace('"', '\\"')
        # Inject active identity for stub; real signing bridge comes next.
        return f'window.__pb_nostr_pubkey = "{pubkey}";\nwindow.__pb_identity_name = "{name}";\n' + NIP07_STUB_JS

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
        try:
            level = (self.settings.protection_level or "standard").lower()
            if level == "strict":
                self.cookie_manager.set_accept_policy(WebKit2.CookieAcceptPolicy.NO_THIRD_PARTY)
            else:
                # ACCEPT_ALL is more compatible (embeds/video). User can clear data.
                self.cookie_manager.set_accept_policy(WebKit2.CookieAcceptPolicy.ACCEPT_ALL)
        except Exception:
            pass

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
        back_btn.set_tooltip_text("Back")
        back_btn.get_accessible().set_name("Back")
        back_btn.connect("clicked", self._go_back)
        toolbar.pack_start(back_btn, False, False, 0)

        fwd_btn = Gtk.Button.new_from_icon_name("go-next-symbolic", Gtk.IconSize.BUTTON)
        fwd_btn.set_tooltip_text("Forward")
        fwd_btn.get_accessible().set_name("Forward")
        fwd_btn.connect("clicked", lambda *_: self.current_webview().go_forward())
        toolbar.pack_start(fwd_btn, False, False, 0)

        reload_btn = Gtk.Button.new_from_icon_name("view-refresh-symbolic", Gtk.IconSize.BUTTON)
        reload_btn.set_tooltip_text("Reload")
        reload_btn.get_accessible().set_name("Reload")
        reload_btn.connect("clicked", lambda *_: self.current_webview().reload())
        toolbar.pack_start(reload_btn, False, False, 0)

        stop_btn = Gtk.Button.new_from_icon_name("process-stop-symbolic", Gtk.IconSize.BUTTON)
        stop_btn.set_tooltip_text("Arrêter le chargement")
        try:
            stop_btn.get_accessible().set_name("Stop loading")
        except Exception:
            pass
        stop_btn.connect("clicked", self._stop_loading)
        toolbar.pack_start(stop_btn, False, False, 0)

        home_btn = Gtk.Button.new_from_icon_name("go-home-symbolic", Gtk.IconSize.BUTTON)
        home_btn.set_tooltip_text("Home")
        home_btn.get_accessible().set_name("Home")
        home_btn.connect("clicked", lambda *_: self.open_url(self.settings.home_url or "pb://home"))
        toolbar.pack_start(home_btn, False, False, 0)

        self.shield_btn = Gtk.Button(label="🛡 0")
        self.shield_btn.set_tooltip_text("Privacy protections for this site")
        self.shield_btn.connect("clicked", self._show_site_menu)
        toolbar.pack_start(self.shield_btn, False, False, 0)

        self.url_entry = Gtk.Entry()
        self.url_entry.set_placeholder_text("Search or enter address")
        try:
            self.url_entry.get_accessible().set_name("Address bar")
        except Exception:
            pass
        self.url_entry.connect("activate", self._on_url_activate)
        toolbar.pack_start(self.url_entry, True, True, 0)

        new_tab_btn = Gtk.Button.new_from_icon_name("tab-new-symbolic", Gtk.IconSize.BUTTON)
        new_tab_btn.set_tooltip_text("New tab")
        try:
            new_tab_btn.get_accessible().set_name("New tab")
        except Exception:
            pass
        new_tab_btn.connect("clicked", lambda *_: self.new_tab(self.settings.home_url))
        toolbar.pack_start(new_tab_btn, False, False, 0)

        priv_btn = Gtk.Button.new_from_icon_name("security-high-symbolic", Gtk.IconSize.BUTTON)
        priv_btn.set_tooltip_text("New private tab")
        try:
            priv_btn.get_accessible().set_name("New private tab")
        except Exception:
            pass
        priv_btn.connect("clicked", lambda *_: self.new_tab(self.settings.home_url, private=True))
        toolbar.pack_start(priv_btn, False, False, 0)

        bm_btn = Gtk.Button(label="★")
        bm_btn.set_tooltip_text("Afficher/masquer les favoris (sidebar)")
        try:
            bm_btn.get_accessible().set_name("Bookmarks")
        except Exception:
            pass
        bm_btn.connect("clicked", lambda *_: self._toggle_bookmarks_sidebar())
        toolbar.pack_start(bm_btn, False, False, 0)

        menu_btn = Gtk.Button.new_from_icon_name("open-menu-symbolic", Gtk.IconSize.BUTTON)
        menu_btn.set_tooltip_text("Menu")
        try:
            menu_btn.get_accessible().set_name("Main menu")
        except Exception:
            pass
        menu_btn.connect("clicked", self._show_menu)
        toolbar.pack_start(menu_btn, False, False, 0)

        fs_btn = Gtk.Button.new_from_icon_name("view-fullscreen-symbolic", Gtk.IconSize.BUTTON)
        fs_btn.set_tooltip_text("Plein écran (F11) — utile pour les jeux")
        try:
            fs_btn.get_accessible().set_name("Toggle fullscreen")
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
        self.side_tabs_btn = Gtk.ToggleButton(label="Onglets")
        self.side_bm_btn = Gtk.ToggleButton(label="Favoris")
        self.side_tabs_btn.set_active(True)
        self.side_bm_btn.set_active(False)
        self.side_tabs_btn.connect("toggled", self._on_sidebar_mode_toggled, "tabs")
        self.side_bm_btn.connect("toggled", self._on_sidebar_mode_toggled, "bookmarks")
        side_header.pack_start(self.side_tabs_btn, True, True, 0)
        side_header.pack_start(self.side_bm_btn, True, True, 0)

        self.sidebar_stack = Gtk.Stack()
        self.sidebar_stack.set_transition_type(Gtk.StackTransitionType.NONE)
        sidebar.pack_start(self.sidebar_stack, True, True, 0)

        # --- Tabs view ---
        tabs_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.tab_store = Gtk.ListStore(str, int)  # title, page_index
        self.tab_list = Gtk.TreeView(model=self.tab_store)
        self.tab_list.set_headers_visible(False)
        renderer = Gtk.CellRendererText()
        renderer.set_property("ellipsize", 3)
        col = Gtk.TreeViewColumn("Tab", renderer, text=0)
        self.tab_list.append_column(col)
        self.tab_list.connect("cursor-changed", self._on_sidebar_select)

        tab_scroll = Gtk.ScrolledWindow()
        tab_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        tab_scroll.add(self.tab_list)
        tabs_box.pack_start(tab_scroll, True, True, 0)

        tab_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        tabs_box.pack_start(tab_btns, False, False, 0)
        side_new = Gtk.Button(label="+")
        side_new.set_tooltip_text("Nouvel onglet")
        side_new.connect("clicked", lambda *_: self.new_tab(self.settings.home_url))
        tab_btns.pack_start(side_new, True, True, 0)
        side_close = Gtk.Button(label="x")
        side_close.set_tooltip_text("Fermer l'onglet")
        side_close.connect("clicked", lambda *_: self._close_current_tab())
        tab_btns.pack_start(side_close, True, True, 0)
        self.sidebar_stack.add_named(tabs_box, "tabs")

        # --- Bookmarks view ---
        bm_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        # columns: display, url (empty for folder), kind ('folder'/'bookmark'), folder_name
        self.bm_store = Gtk.TreeStore(str, str, str, str)
        self.bm_tree = Gtk.TreeView(model=self.bm_store)
        self.bm_tree.set_headers_visible(False)
        renderer2 = Gtk.CellRendererText()
        renderer2.set_property("ellipsize", 3)
        col2 = Gtk.TreeViewColumn("Favori", renderer2, text=0)
        self.bm_tree.set_tooltip_column(1)
        self.bm_tree.append_column(col2)
        self.bm_tree.connect("row-activated", self._on_bookmark_activated)

        bm_scroll = Gtk.ScrolledWindow()
        bm_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        bm_scroll.add(self.bm_tree)
        bm_box.pack_start(bm_scroll, True, True, 0)

        bm_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        bm_box.pack_start(bm_btns, False, False, 0)
        for label, tip, cb in [
            ("＋", "Ajouter la page actuelle", self._add_bookmark_current),
            ("✎", "Modifier le favori", self._edit_selected_bookmark),
            ("🗑", "Supprimer", self._delete_selected_bookmark),
            ("↑", "Monter", lambda *_: self._move_selected_bookmark(-1)),
            ("↓", "Descendre", lambda *_: self._move_selected_bookmark(1)),
            ("📁", "Dossier / classer", self._new_bookmark_folder),
        ]:
            b = Gtk.Button(label=label)
            b.set_tooltip_text(tip)
            b.connect("clicked", cb)
            bm_btns.pack_start(b, True, True, 0)
        bm_close = Gtk.Button(label="Fermer favoris")
        bm_close.set_tooltip_text("Fermer les favoris et revenir aux onglets")
        bm_close.connect("clicked", lambda *_: self._set_sidebar_mode("tabs"))
        bm_box.pack_start(bm_close, False, False, 0)

        self.sidebar_stack.add_named(bm_box, "bookmarks")
        self._sidebar_mode = "tabs"
        self.sidebar_stack.set_visible_child_name("tabs")

        # --- Mail folders view (shown when viewing pb://mail) ---
        mail_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        mail_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        mail_box.pack_start(mail_hdr, False, False, 0)
        self.mail_sidebar_label = Gtk.Label(label="Dossiers mail", xalign=0)
        mail_hdr.pack_start(self.mail_sidebar_label, True, True, 0)
        mail_refresh = Gtk.Button(label="↻")
        mail_refresh.set_tooltip_text("Rafraîchir les dossiers")
        mail_refresh.connect("clicked", lambda *_: self._mail_refresh_folders_async())
        mail_hdr.pack_start(mail_refresh, False, False, 0)
        self.mail_folder_listbox = Gtk.ListBox()
        self.mail_folder_listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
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
        fs_exit_btn = Gtk.Button(label="✕ Quitter le plein écran (F11)")
        fs_exit_btn.set_tooltip_text("Revenir à l'affichage normal")
        fs_exit_btn.connect("clicked", lambda *_: self.set_game_fullscreen(False))
        self.fs_exit_revealer.add(fs_exit_btn)
        self.content_overlay.add_overlay(self.fs_exit_revealer)
        try:
            self.content_overlay.set_overlay_pass_through(self.fs_exit_revealer, True)
        except Exception:
            pass
        main_h.pack_start(self.content_overlay, True, True, 0)
        self._refresh_sidebar()

        self.status = Gtk.Label(label="Ready")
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
            ("🐢", "Ça arrive, on charge la page..."),
            ("🚀", "Décollage en cours..."),
            ("🦆", "La page traverse le réseau..."),
            ("☕", "Petite pause café pendant le chargement..."),
            ("🛸", "Contact avec le serveur..."),
            ("🐇", "On fonce récupérer la page..."),
            ("🎈", "Presque là..."),
        ]
        self._loading_msg_index = 0
        self._loading_timer_id = None

        # Keyboard shortcuts (basic accessibility/navigation)
        accel = Gtk.AccelGroup()
        self.add_accel_group(accel)

        def add_accel(key, cb, ctrl=True, shift=False):
            mod = Gdk.ModifierType.CONTROL_MASK if ctrl else 0
            if shift:
                mod |= Gdk.ModifierType.SHIFT_MASK
            accel.connect(Gdk.keyval_from_name(key), mod, Gtk.AccelFlags.VISIBLE, lambda *_: (cb(), True))

        add_accel('l', lambda: (self.url_entry.grab_focus(), self.url_entry.select_region(0, -1)))
        add_accel('Escape', self._on_escape, ctrl=False)
        add_accel('F11', lambda: self.set_game_fullscreen(not self._fs_mode), ctrl=False)
        add_accel('t', lambda: self.new_tab(self.settings.home_url))
        add_accel('w', self._close_current_tab)
        add_accel('r', lambda: self.current_webview().reload())
        add_accel('f', lambda: (self.url_entry.grab_focus(), self.url_entry.select_region(0, -1)))
        add_accel('d', self._add_bookmark_current)
        add_accel('p', self._print_page)
        add_accel('h', lambda: self.open_url(self.settings.home_url))
        add_accel('Tab', self._next_tab, ctrl=True, shift=False)
        add_accel('ISO_Left_Tab', self._prev_tab, ctrl=True, shift=True)
        add_accel('plus', lambda: self._adjust_zoom(0.1))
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

    def new_tab(self, url: str, private: bool = False):
        tab = BrowserTab(self, private=private)
        tab.scrolled._pb_tab = tab
        label = Gtk.Label(label=("🔒 Private Tab" if private else "New Tab"))
        idx = self.notebook.append_page(tab.scrolled, label)
        self.notebook.show_all()
        self.notebook.set_current_page(idx)
        self._refresh_sidebar()
        tab.load(self._normalize_url(url))

    def close_tab(self, tab: BrowserTab):
        # Stop media/network activity before dropping the tab (prevents audio continuing after close).
        try:
            tab.webview.try_close()
        except Exception:
            pass
        try:
            tab.webview.stop_loading()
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

    def open_url_in_new_tab(self, url: str):
        self.new_tab(url)

    def _on_url_activate(self, _entry):
        self.open_url(self.url_entry.get_text())

    def sync_url_entry(self, tab: BrowserTab):
        cur = self.current_tab()
        if cur is tab:
            self.url_entry.set_text(tab.uri)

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

    def set_loading_state(self, tab: BrowserTab, loading: bool, progress: int = 0):
        try:
            cur = self.current_tab()
            if cur is not tab:
                return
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
            self.shield_btn.set_tooltip_text(f"Blocked on this tab: {tab.blocked_requests}. Click for site controls.")
        except Exception:
            pass
        self.status.set_text(
            f"Mode: {priv} | DNS: {dns} | Adblock: {ab} ({filt}) | Site: {host} | Blocked tab: {tab.blocked_requests} | Total: {self.settings.blocked_count}"
        )

    def _show_menu(self, button):
        menu = Gtk.Menu()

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
        m_file = add_submenu(menu, "Fichier")
        add_item(m_file, "Nouvel onglet", lambda: self.new_tab(self.settings.home_url))
        add_item(m_file, "Nouvel onglet privé", lambda: self.new_tab(self.settings.home_url, private=True))
        add_item(m_file, "Ouvrir l'accueil (favoris)", lambda: self.open_url('pb://home'))
        add_item(m_file, "Imprimer...", self._print_page)
        add_item(m_file, "Exporter en PDF...", self._export_page_pdf)
        add_item(m_file, "Enregistrer la page (snapshot MHTML)...", self._save_page_snapshot)
        add_item(m_file, "Fermer l'onglet", self._close_current_tab)
        add_item(m_file, "Quitter", self._quit)

        # Édition
        m_edit = add_submenu(menu, "Édition")
        add_item(m_edit, "Copier l'URL de la page", self._copy_current_url)
        add_item(m_edit, "Définir la page actuelle comme accueil", self._set_home_current)

        # Affichage
        m_view = add_submenu(menu, "Affichage")
        add_item(m_view, "Recharger la page", lambda: self.current_webview().reload())
        add_item(m_view, "Aller à l'accueil", lambda: self.open_url(self.settings.home_url))
        add_item(m_view, "Page actualités (RSS)", lambda: self.open_url('pb://news'))
        add_item(m_view, "Page météo", lambda: self.open_url('pb://weather'))
        add_item(m_view, "Page musique (radios)", lambda: self.open_url('pb://music'))
        add_item(m_view, "Page jeux (Play)", lambda: self.open_url('pb://play'))
        add_item(m_view, "Page messagerie (Mail)", lambda: self.open_url('pb://mail'))
        add_item(m_view, "Plein écran (F11)", lambda: self.set_game_fullscreen(not self._fs_mode))
        add_item(m_view, "Zoom + (basique)", lambda: self._adjust_zoom(0.1))
        add_item(m_view, "Zoom - (basique)", lambda: self._adjust_zoom(-0.1))
        add_item(m_view, "Zoom normal", lambda: self._reset_zoom())

        # Historique
        m_hist = add_submenu(menu, "Historique")
        add_item(m_hist, "Afficher l'historique...", self._show_history)
        add_item(m_hist, "Effacer historique et stats de blocage", self._clear_history_stats)

        # Marque-pages
        m_bm = add_submenu(menu, "Marque-pages")
        add_item(m_bm, "Ajouter la page actuelle", self._add_bookmark_current)
        add_item(m_bm, "Gérer les marque-pages...", self._manage_bookmarks)
        add_item(m_bm, "Importer des marque-pages (JSON)...", self._import_bookmarks)
        add_item(m_bm, "Ouvrir le fichier des marque-pages (JSON)", self._open_bookmarks_file)

        # Profils
        m_profiles = add_submenu(menu, "Profils")
        add_item(m_profiles, "Identités / comptes (Nostr + I2P)...", self._show_identities_dialog)
        add_item(m_profiles, "Créer un compte (Nostr + I2P + avatar)...", self._create_identity_dialog)
        add_item(m_profiles, "Ouvrir le dossier du profil", self._open_profile_folder)
        add_item(m_profiles, "Exporter paramètres/marque-pages/historique...", self._export_data)

        # Outils
        m_tools = add_submenu(menu, "Outils")
        add_item(m_tools, "Autoriser ce site (liste blanche)", self._allow_current_site)
        add_item(m_tools, "Bloquer ce site (liste noire)", self._block_current_site)
        add_item(m_tools, "Gérer les listes blocage/autorisation...", self._manage_lists)
        add_item(m_tools, "Mettre à jour la blocklist en ligne...", self._update_blocklists)
        add_item(m_tools, "Mettre à jour liste phishing (URL)...", self._update_phishing_list)
        add_item(m_tools, "Redirections frontends alternatifs (on/off)...", self._toggle_alt_frontends)
        add_item(m_tools, "Partager un petit fichier (Blossom)...", self._share_file_blossom)
        add_item(m_tools, "Partager un gros fichier (Torrent, manuel)...", self._share_file_torrent)
        add_item(m_tools, "Configurer I2P (local, optionnel)...", self._configure_i2p)
        add_item(m_tools, "Ouvrir le fichier des flux RSS (JSON)", self._open_feeds_file)
        add_item(m_tools, "Ouvrir le fichier radios (JSON)", self._open_radios_file)
        add_item(m_tools, "Activer/désactiver filtres WebKit (avancé)", self._toggle_content_filter_store)
        add_item(m_tools, "Recharger listes/filtres", self._rebuild_blocker_and_filters)
        add_item(m_tools, "Tester le résolveur DNS (site courant)", self._test_doh_current_site)
        add_item(m_tools, "Voir les domaines bloqués (stats)", self._show_blocked_stats)
        add_item(m_tools, "Nettoyer les données de ce site", self._clear_data_for_current_site)
        add_item(m_tools, "Nettoyer les données de navigation (global)", self._clear_data)

        # Paramètres
        m_settings = add_submenu(menu, self.t('menu.settings'))
        add_item(m_settings, "Niveau de protection (Standard/Strict/Off)", self._set_protection_level)
        add_item(m_settings, "Thème visuel...", self._choose_theme)
        add_item(m_settings, "Activer/Désactiver l'adblock", self._toggle_adblock)
        add_item(m_settings, "Activer/Désactiver HTTPS-only", self._toggle_https_only)
        add_item(m_settings, "Choisir le moteur de recherche", self._choose_search_engine)
        add_item(m_settings, "Choisir le résolveur DNS (DoH)", self._choose_dns_resolver)
        add_item(m_settings, "Nettoyer les données à la fermeture (on/off)", self._toggle_clean_on_exit)
        add_item(m_settings, "Identités / comptes (Nostr + I2P)...", self._show_identities_dialog)
        add_item(m_settings, "Comptes mail (IMAP / SMTP)...", self._mail_account_dialog)
        add_item(m_settings, "Enregistrer les paramètres", self._save_settings)

        # Aide
        m_help = add_submenu(menu, "Aide")
        add_item(m_help, "Esprit du projet (FR/EN)", lambda: self.open_url('pb://about?lang=fr'))
        add_item(m_help, "About / Project vision (EN)", lambda: self.open_url('pb://about?lang=en'))
        add_item(m_help, "Statut technique", self._show_about)

        _popup_menu(menu, button)

    def _show_site_menu(self, button):
        host = self._current_host() or "this site"
        menu = Gtk.Menu()

        def add(label, cb):
            item = Gtk.MenuItem(label=label)
            item.connect("activate", lambda *_: cb())
            item.show()
            menu.append(item)

        add(f"Allow {host}", self._allow_current_site)
        add(f"Block {host}", self._block_current_site)
        add("Manage block/allow lists...", self._manage_lists)
        add("Clear data for this site", self._clear_data_for_current_site)
        add("Test AdGuard DoH (current site)", self._test_doh_current_site)
        _popup_menu(menu, button)

    def _show_bookmarks_menu(self, button):
        menu = Gtk.Menu()

        def add(label, cb):
            item = Gtk.MenuItem(label=label)
            item.connect("activate", lambda *_: cb())
            item.show()
            menu.append(item)

        add("Add current page to bookmarks", self._add_bookmark_current)
        add("Manage bookmarks...", self._manage_bookmarks)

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
        add("Open bookmarks file (JSON)", self._open_bookmarks_file)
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
        self._message("Site allowed", f"{host} was added to whitelist.")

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
        self._message("Site blocked", f"{host} was added to blacklist.")

    def _manage_lists(self):
        dialog = Gtk.Dialog(title="Block/Allow lists", transient_for=self, flags=0)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Save", Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_spacing(6)
        box.set_border_width(8)

        box.pack_start(Gtk.Label(label="Blacklist (one domain per line)"), False, False, 0)
        bl_buf = Gtk.TextBuffer()
        bl_buf.set_text("\n".join(load_list_file(self.data_dir / "blacklist.txt")))
        bl_view = Gtk.TextView(buffer=bl_buf)
        bl_scroll = Gtk.ScrolledWindow()
        bl_scroll.set_min_content_height(150)
        bl_scroll.add(bl_view)
        box.pack_start(bl_scroll, True, True, 0)

        box.pack_start(Gtk.Label(label="Whitelist (one domain per line)"), False, False, 0)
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
        self._message("Home page set", f"Home page is now:\n{self.settings.home_url}")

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
            favicon = "https://icons.duckduckgo.com/ip3/" + quote(host_name, safe="") + ".ico"
            favicon_img = f"<img class='favicon' src='{html.escape(favicon, quote=True)}' alt='' loading='lazy' width='16' height='16' onerror=\"this.style.display='none'\">"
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
    """ + self._local_nav(lang) + """

    <form method='GET' action='pb://action/search' class='home-search'>
      <input type='text' name='q' placeholder='""" + html.escape(i18n_t(lang,'home.search_placeholder'), quote=True) + """' autofocus aria-label='""" + html.escape(i18n_t(lang,'home.search_label'), quote=True) + """'>
      <select name='engine' aria-label='""" + html.escape(i18n_t(lang,'home.engine_label'), quote=True) + """' title='""" + html.escape(i18n_t(lang,'home.engine_label'), quote=True) + """' onchange='this.form.submit()'>""" + engine_opts_html + """</select>
      <button type='submit'>""" + html.escape(i18n_t(lang,'home.search_button')) + """</button>
    </form>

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
  </div>
</body>
</html>"""

    def render_about_page(self, lang: str = "fr") -> str:
        lang = "en" if lang == "en" else "fr"
        common_style = self._page_style()
        if lang == "en":
            body = f"""<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'>
<title>About Private Browser</title>{common_style}</head><body><div class='wrap'>
<p class='lang'><a href='pb://about?lang=fr'>Français</a> <a href='pb://about?lang=en'>English</a></p>
""" + self._local_nav(lang) + """
<h1>Private Browser</h1>
<p class='note'>A simple, local-first, privacy-oriented web browser project.</p>

<div class='box'><h2>Spirit</h2>
<ul>
<li><strong>Privacy by default</strong>: no account, no telemetry, no tracking by the browser itself.</li>
<li><strong>Local-first</strong>: settings, favorites, history and stats stay on your device.</li>
<li><strong>Simple and understandable</strong>: clear controls, no dark patterns, user stays in control.</li>
<li><strong>Pragmatic</strong>: use the system web engine (WebView) and focus on protection layers around it.</li>
</ul></div>

<div class='box'><h2>Main features (current MVP)</h2>
<ul>
<li>Tabbed browsing and private tabs (ephemeral context).</li>
<li>Ad/tracker blocking with local blacklists/whitelists and WebKit content filters.</li>
<li>AdGuard DNS-over-HTTPS resolver option/test (core side) and configurable DNS endpoint.</li>
<li>HTTPS-only mode and cleaning of common tracking URL parameters (utm, fbclid, gclid...).</li>
<li>Local home page (<code>pb://home</code>) with editable favorites.</li>
<li>Local news page (<code>pb://news</code>) with user-selected RSS feeds (local JSON file).</li>
<li>Local music page (<code>pb://music</code>) with editable web radios.</li>
<li>Optional redirects to alternative frontends (YouTube/Piped, Reddit/Redlib, X/Nitter, etc.).</li>
<li>Local export/import (settings, bookmarks, history JSON) and easy data cleanup.</li>
<li>Nostr preparation: local identity placeholder and NIP-07 <code>window.nostr</code> stub.</li>
</ul></div>

<div class='box warn'><h2>Limits (important)</h2>
<ul>
<li><strong>Not anonymity</strong>: this browser aims to block, clean and compartmentalize; it does not make you anonymous against advanced tracking or fingerprinting.</li>
<li><strong>System WebView engine</strong>: security and behavior depend on the installed WebKit/WebView version.</li>
<li><strong>DNS</strong>: DoH resolver is available in core/tests, but WebKit may still use the system DNS in this MVP. Full network-level enforcement is a next step.</li>
<li><strong>Blocking</strong>: domain-based rules for now (not full EasyList/cosmetic filtering yet).</li>
<li><strong>Nostr</strong>: NIP-07 is a stub for now (no real key signing yet).</li>
<li><strong>Local features</strong>: RSS/music are simple local tools; no cloud account, no sync server.</li>
</ul></div>

<div class='box'><h2>Project / integrations</h2>
<p>Developed by <strong>David J. CHEMLA</strong> from <strong>Espace Informatique de Vincennes</strong>, within the <strong>proappli.com</strong> ecosystem (local, simple, privacy-respecting tools).</p>
<p>Planned / possible integrations (progressive, optional): <strong>Nostr</strong> (full NIP-07), <strong>KeePassXC</strong>, independent <strong>ProAppli Search</strong> engine (<code>proappli.com/websearch.php</code>), Franco-Swiss sovereign cloud, <strong>ProAppli Talk</strong> (assistant with local AI), <strong>ProAppli Office</strong> (Markdown + AI office suite), privacy alternative frontends, local RSS/music pages, and later optional <strong>I2P</strong> access in an isolated profile, etc.</p>
<p class='note'>The project favors local control, open formats, and features that a solo developer can maintain safely.</p>
</div>
</div></body></html>"""
        else:
            body = f"""<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'>
<title>À propos de Private Browser</title>{common_style}</head><body><div class='wrap'>
<p class='lang'><a href='pb://about?lang=fr'>Français</a> <a href='pb://about?lang=en'>English</a></p>
""" + self._local_nav(lang) + """
<h1>Private Browser</h1>
<p class='note'>Un projet de navigateur web simple, local d'abord, orienté vie privée.</p>

<div class='box'><h2>Esprit</h2>
<ul>
<li><strong>Vie privée par défaut</strong> : pas de compte, pas de télémétrie, pas d'espionnage par le navigateur.</li>
<li><strong>Local d'abord</strong> : réglages, favoris, historique et statistiques restent sur votre appareil.</li>
<li><strong>Simple et compréhensible</strong> : des contrôles clairs, pas de pièges, l'utilisateur garde la main.</li>
<li><strong>Pragmatique</strong> : utiliser le moteur web du système (WebView) et ajouter des couches de protection autour.</li>
</ul></div>

<div class='box'><h2>Fonctionnalités principales (MVP actuel)</h2>
<ul>
<li>Navigation par onglets et onglets privés (contexte éphémère).</li>
<li>Blocage pubs/traceurs avec listes noires/blanches locales et filtres de contenu WebKit.</li>
<li>Résolveur DNS-over-HTTPS AdGuard (côté cœur/test) et endpoint DNS configurable.</li>
<li>Mode HTTPS-only et nettoyage des paramètres de pistage courants dans les URL (utm, fbclid, gclid...).</li>
<li>Page d'accueil locale (<code>pb://home</code>) avec favoris modifiables.</li>
<li>Page actualités locale (<code>pb://news</code>) avec flux RSS choisis par l'utilisateur (fichier JSON local).</li>
<li>Page musique locale (<code>pb://music</code>) avec webradios modifiables.</li>
<li>Redirections optionnelles vers des frontends alternatifs (YouTube/Piped, Reddit/Redlib, X/Nitter, etc.).</li>
<li>Export/import local (réglages, favoris, historique JSON) et nettoyage facile des données.</li>
<li>Préparation Nostr : identité locale (placeholder) et stub NIP-07 <code>window.nostr</code>.</li>
</ul></div>

<div class='box warn'><h2>Limites (important)</h2>
<ul>
<li><strong>Pas d'anonymat</strong> : le but est de bloquer, nettoyer et cloisonner ; cela ne rend pas anonyme face au pistage avancé ou au fingerprinting.</li>
<li><strong>Moteur WebView système</strong> : la sécurité et le comportement dépendent de la version de WebKit/WebView installée.</li>
<li><strong>DNS</strong> : le résolveur DoH existe dans le cœur/tests, mais WebKit peut encore utiliser le DNS système dans ce MVP. L'imposition réseau complète reste à faire.</li>
<li><strong>Blocage</strong> : règles basées sur les domaines pour l'instant (pas encore EasyList complet/filtrage cosmétique).</li>
<li><strong>Nostr</strong> : NIP-07 est un stub pour l'instant (pas encore de signature réelle avec clé).</li>
<li><strong>Fonctions locales</strong> : RSS/musique sont des outils locaux simples ; pas de compte cloud, pas de serveur de synchro.</li>
</ul></div>

<div class='box'><h2>Projet / intégrations</h2>
<p>Développé par <strong>David J. CHEMLA</strong> de <strong>l'Espace Informatique de Vincennes</strong>, dans l'écosystème <strong>proappli.com</strong> (outils locaux, simples, respectueux de la vie privée).</p>
<p>Intégrations prévues / possibles (progressives, en option) : <strong>Nostr</strong> (NIP-07 complet), <strong>KeePassXC</strong>, moteur de recherche indépendant <strong>ProAppli Search</strong> (<code>proappli.com/websearch.php</code>), cloud souverain franco-suisse, <strong>ProAppli Talk</strong> (assistant avec IA locale), <strong>ProAppli Office</strong> (suite bureautique en Markdown et IA), frontends alternatifs respectueux de la vie privée, pages locales RSS/musique, et plus tard accès <strong>I2P</strong> optionnel dans un profil isolé, etc.</p>
<p class='note'>Le projet privilégie le contrôle local, les formats ouverts, et des fonctions qu'un développeur solo peut maintenir de façon sûre.</p>
</div>
</div></body></html>"""
        return body

    def _news_feed_id(self, url: str) -> str:
        return hashlib.sha1((url or "").strip().lower().encode("utf-8", "ignore")).hexdigest()[:12]

    def _news_section_html(self, feed: dict, items_html: str = "", loading: bool = False, error: str = "", lang: str = None) -> str:
        lang = normalize_lang(lang or self._effective_lang())
        name = html.escape(feed.get('name', '') or feed.get('url', ''))
        url = feed.get('url', '')
        esc_url = html.escape(url)
        feed_id = self._news_feed_id(url)
        remove = "pb://action/remove-feed?url=" + quote(url, safe='')
        refresh = "pb://action/reload-feed?url=" + quote(url, safe='')
        reload_label = html.escape(i18n_t(lang, 'news.reload_feed'), quote=True)
        delete_label = html.escape(i18n_t(lang, 'news.delete_feed'), quote=True)
        if loading:
            inner = "<p class='note'>" + html.escape(i18n_t(lang, 'news.loading_feed')) + "</p>"
        elif error:
            inner = f"<p class='note'>{html.escape(i18n_t(lang, 'common.error'))} : {html.escape(error)}</p>"
        elif items_html:
            inner = items_html
        else:
            inner = "<p class='note'>" + html.escape(i18n_t(lang, 'news.not_loaded')) + "</p>"
        return (
            f"<div class='box' id='feed-{feed_id}'>"
            f"<div class='row'><div><h2>{name}</h2><p class='note'>{esc_url}</p></div>"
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

    def render_news_page(self, loading: bool = False, sections_html: str = "", loading_feed: str = "") -> str:
        lang = self._effective_lang()
        feeds = load_feeds(self.base_dir)
        path = html.escape(str(feeds_path(self.base_dir)))
        title = i18n_t(lang, 'news.title')
        refresh_label = html.escape(i18n_t(lang, 'news.refresh_all'), quote=True)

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
                rows.append(self._news_section_html(feed, items_html=items_html, loading=show_loading, error=show_err, lang=lang))
                if is_loading and items_html:
                    rows[-1] = rows[-1].replace("<div class='feed-body'>", "<div class='feed-body'><p class='note'>" + html.escape(i18n_t(lang,'news.refreshing')) + "</p>", 1)
            body = "\n".join(rows) if rows else "<div class='box'><p>" + html.escape(i18n_t(lang,'news.no_source')) + "</p></div>"

        return """<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'><title>""" + html.escape(title) + """</title>
""" + self._page_style() + """
</head>
<body><div class='wrap'>
""" + self._local_nav(lang) + """
<h1 style='display:flex;align-items:center;gap:10px;margin-bottom:10px'>""" + html.escape(title) + """ <a href='pb://news?refresh=1' title='""" + refresh_label + """' aria-label='""" + refresh_label + """' style='display:inline-flex;align-items:center;justify-content:center;width:34px;height:34px;border:1px solid var(--border);border-radius:10px;background:var(--surface2);color:var(--accent);text-decoration:none;font-size:18px;line-height:1'>&#8635;</a></h1>

""" + body + """

<div class='box'>
  <h2>""" + html.escape(i18n_t(lang,'news.add_source')) + """</h2>
  <form method='GET' action='pb://action/add-feed'>
    <label>""" + html.escape(i18n_t(lang,'common.name_optional')) + """</label>
    <input type='text' name='name' placeholder='""" + html.escape(i18n_t(lang,'news.feed_name_placeholder'), quote=True) + """'>
    <label>""" + html.escape(i18n_t(lang,'news.feed_url')) + """</label>
    <input type='text' name='url' placeholder='https://example.com/rss.xml'>
    <button type='submit'>""" + html.escape(i18n_t(lang,'common.add')) + """</button>
  </form>
</div>

<p class='note' style='margin-top:18px'>""" + html.escape(i18n_t(lang,'news.intro', path=path)) + """</p>
</div></body></html>"""

    def load_news_async(self, tab, only_url: str = ""):
        feeds = load_feeds(self.base_dir)
        only_key = (only_url or '').strip().lower()

        def work():
            for feed in feeds:
                url = feed.get('url', '')
                key = (url or '').strip().lower()
                if only_key and key != only_key:
                    continue
                try:
                    items = fetch_feed(url, limit=7, timeout=6.0)
                    if items:
                        lis = []
                        for it in items:
                            t = html.escape(it.get('title', ''))
                            u = html.escape(it.get('url', ''))
                            lis.append(f"<li><a href='{u}'>{t}</a></li>")
                        items_html = "<ul>" + "".join(lis) + "</ul>"
                        err = ""
                    else:
                        items_html = "<p class='note'>" + html.escape(i18n_t(self._effective_lang(), 'news.no_article')) + "</p>"
                        err = ""
                except Exception as e:
                    items_html = ""
                    err = str(e)
                self.news_cache[key] = {
                    "html": items_html,
                    "error": err,
                    "ts": GLib.get_real_time(),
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
            section = self._news_section_html(feed, items_html=cached.get('html', ''), error=cached.get('error', ''), lang=self._effective_lang())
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
                "<p class='wx-note'>Connexion à Open-Meteo pour <strong>" + html.escape(place or query) + "</strong>.</p></div></div>"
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

        preset_links = []
        for c in PRESET_CITIES:
            p_url = ("pb://action/weather-set-place?name=" + quote(str(c["name"]), safe="")
                     + "&lat=" + str(c["latitude"]) + "&lon=" + str(c["longitude"]))
            preset_links.append("<a class='wx-chip' href='" + html.escape(p_url) + "'>" + html.escape(str(c["name"])) + "</a>")

        age_txt = ""
        if snap:
            age_txt = "Cache local : mis à jour il y a " + str(age_minutes(snap)) + " min."

        return """<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'><title>Météo</title>
""" + self._page_style() + """
<style>""" + css + """</style>
</head>
<body><div class='wrap'>
""" + self._local_nav(lang) + """
<div class='wx-section-title' style='margin-top:6px'>
  <div><h1 style='margin:0'>Météo</h1><p class='note' style='margin:6px 0 0'>Prévisions claires, sans compte ni clé API. Données Open-Meteo, cache local 15 minutes.</p></div>
  <div><a href='pb://weather?refresh=1'><button>Rafraîchir</button></a></div>
</div>
<p class='note'>""" + html.escape(age_txt) + """ <span style='opacity:.7'>·</span> Fichier : """ + path + """</p>

""" + "\n".join(parts) + """

<div class='box'>
  <div class='wx-section-title'><h2>Changer de ville</h2><span class='note'>Recherche locale enregistrée sur cet appareil</span></div>
  <form method='GET' action='pb://action/weather-set-city'>
    <div class='wx-search'>
      <div class='field'>
        <label>Ville ou code postal</label>
        <input type='text' name='city' value='""" + html.escape(query, quote=True) + """' placeholder='Ex : Rennes, Montréal, Tunis…'>
      </div>
      <div><button type='submit'>Afficher la météo</button></div>
    </div>
  </form>
  <label style='margin-top:14px'>Villes rapides</label>
  <div class='wx-chips'>""" + "".join(preset_links) + """</div>
</div>

<div class='box'>
  <h2>Confidentialité</h2>
  <p class='note'>La requête météo contacte Open-Meteo (IP visible par ce service, comme tout site web). Pas de compte, pas de clé API, pas de géolocalisation automatique, pas de traqueur ajouté par le navigateur. La ville choisie et le cache restent dans votre profil local.</p>
</div>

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
                        raise ValueError("Choisissez une ville pour afficher la météo.")
                    result = geocode(query)
                    if not result:
                        raise ValueError("Ville introuvable : " + query)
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
                err = str(e) or "Erreur inconnue"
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

    def render_play_page(self) -> str:
        lang = self._effective_lang()
        games = [
            {
                "name": "Échecs",
                "url": "https://proappli.com/play-chess.html",
                "desc": "Jouer aux échecs en ligne.",
                "icon": "♟️",
                "bg": "linear-gradient(135deg,#1f3b2f,#4f7a5a)",
                "art": "♞ ♜ ♛",
            },
            {
                "name": "Cartes",
                "url": "https://proappli.com/play-cards.html",
                "desc": "Jeux de cartes en ligne.",
                "icon": "🃏",
                "bg": "linear-gradient(135deg,#5a1f2d,#b04a5a)",
                "art": "A ♥ K ♠",
            },
            {
                "name": "Bricks",
                "url": "https://proappli.com/play-bricks.html",
                "desc": "Casse-briques arcade.",
                "icon": "🧱",
                "bg": "linear-gradient(135deg,#6a3a12,#d28a2a)",
                "art": "▥ ▥ ▥",
            },
            {
                "name": "Classic Game Zone",
                "url": "https://classicgamezone.com/games",
                "desc": "Collection de jeux classiques.",
                "icon": "🕹️",
                "bg": "linear-gradient(135deg,#243b6b,#4f7fd8)",
                "art": "◄ ► ▲ ▼",
            },
            {
                "name": "Sudoku",
                "url": "https://baresudoku.com/fr/",
                "desc": "Grilles de sudoku en ligne.",
                "icon": "🔢",
                "bg": "linear-gradient(135deg,#1f4e5f,#3f9bb5)",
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
                "url": "https://legrandreveil.org/apps/jeuxbebe/draganddropbaby/index.html",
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
        ]
        # Mots croisés : un lien par thème, vers le site mots-croises.app.
        crosswords = [
            ("Animaux", "animaux"), ("Cuisine", "cuisine"), ("Sport", "sport"), ("Musique", "musique"),
            ("Mythologie", "mythologie"), ("Harry Potter", "harry-potter"), ("Disney", "disney"),
            ("Cinéma", "cinema"), ("Manga", "manga"), ("Jeux vidéo", "jeux-video"), ("Noël", "noel"),
            ("Halloween", "halloween"), ("Géographie", "geographie"), ("Espace", "espace"),
            ("Histoire", "histoire"), ("Sciences", "sciences"),
        ]
        crosswords_html = "".join(
            "<a href='https://mots-croises.app/themes/" + slug + "' title='Mots croisés thème " + html.escape(name, quote=True) + "'>"
            + html.escape(name) + "</a>"
            for name, slug in crosswords
        )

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
            "<a href='" + html.escape(url, quote=True) + "' title='Quiz " + html.escape(name, quote=True) + "'>" + html.escape(name) + "</a>"
            for name, url in quiz_themes
        )
        cards = []
        for g in games:
            if g.get("fullscreen"):
                # Démarrage direct en plein écran (mode plein écran du navigateur, F11 pour sortir).
                eu = html.escape("pb://action/open-fullscreen?url=" + quote(g["url"], safe=""), quote=True)
            else:
                eu = html.escape(g["url"], quote=True)
            cards.append(
                "<a class='game-card' href='" + eu + "' title='" + html.escape(g["name"]) + "'>"
                "<div class='thumb' style=\"background:" + g["bg"] + "\">"
                "<div class='thumb-art'>" + html.escape(g["art"]) + "</div>"
                "<div class='thumb-icon'>" + html.escape(g["icon"]) + "</div>"
                "</div>"
                "<div class='meta'>"
                "<div class='title'>" + html.escape(g["name"]) + "</div>"
                "<div class='desc'>" + html.escape(g["desc"]) + "</div>"
                "</div>"
                "</a>"
            )
        links_html = "\n".join(cards)

        flappy_css = """
.game-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:16px;margin:12px 0}
.game-card{display:block;text-decoration:none;color:var(--text);background:var(--surface2);border:1px solid var(--border);border-radius:18px;overflow:hidden;box-shadow:0 6px 18px rgba(0,0,0,.06);transition:transform .12s ease,border-color .12s ease,box-shadow .12s ease;cursor:pointer}
.game-card:hover{transform:translateY(-3px);border-color:var(--accent);box-shadow:0 10px 24px rgba(0,0,0,.10);text-decoration:none}
.game-card:active{transform:scale(.99)}
.game-card .thumb{position:relative;aspect-ratio:4/3;display:flex;align-items:center;justify-content:center;color:#fff;overflow:hidden}
.game-card .thumb-art{font-size:28px;letter-spacing:4px;opacity:.35;font-weight:700;text-align:center;padding:10px}
.game-card .thumb-icon{position:absolute;right:12px;bottom:8px;font-size:44px;line-height:1;filter:drop-shadow(0 6px 10px rgba(0,0,0,.25))}
.play-chips{display:flex;flex-wrap:wrap;gap:10px;margin:10px 0}
.play-chips a{display:inline-block;padding:9px 14px;border-radius:999px;border:1px solid var(--border);background:var(--surface2);
  color:var(--accent);text-decoration:none;font-weight:600;font-size:14px}
.play-chips a:hover{border-color:var(--accent);text-decoration:none}
.game-card .meta{padding:12px 14px 14px}
.game-card .title{font-size:17px;font-weight:700;margin:0 0 4px;color:var(--text)}
.game-card .desc{font-size:12px;color:var(--muted);line-height:1.35}
button.game-card{width:100%;padding:0;text-align:left;font:inherit}

.play-launch-grid{display:flex;flex-wrap:wrap;gap:16px;margin:10px 0}
.play-launch{appearance:none;border:1px solid var(--border);background:linear-gradient(180deg,var(--surface2),var(--surface));
  color:var(--text);border-radius:20px;padding:18px 18px 16px;min-width:150px;cursor:pointer;text-align:center;
  box-shadow:0 6px 18px rgba(0,0,0,.06);transition:transform .12s ease,border-color .12s ease}
.play-launch:hover{transform:translateY(-2px);border-color:var(--accent)}
.play-launch:active{transform:scale(.98)}
.play-launch .icon{font-size:56px;line-height:1;display:block;margin-bottom:10px}
.play-launch .title{display:block;font-size:18px;font-weight:700}
.play-launch .sub{display:block;font-size:12px;color:var(--muted);margin-top:6px}

#flappyOverlay{display:none}
#flappyOverlay.open{display:flex;position:fixed;inset:0;z-index:99999;background:#0f1a2a;color:#fff;padding:max(10px,env(safe-area-inset-top)) max(10px,env(safe-area-inset-right)) max(10px,env(safe-area-inset-bottom)) max(10px,env(safe-area-inset-left));overflow:hidden}
#flappyOverlay.open .flappy-shell{margin:auto;width:min(96vw, 560px, calc(100dvh - 170px));max-width:100%;max-height:100%;display:flex;flex-direction:column}
#flappyOverlay:fullscreen,#flappyOverlay:-webkit-full-screen{display:flex;background:#0f1a2a;padding:10px;overflow:hidden}
.flappy-topbar{display:flex;justify-content:space-between;align-items:center;gap:10px;margin:0 0 8px;flex:0 0 auto}
.flappy-topbar .name{font:700 18px/1.2 system-ui,sans-serif}
.flappy-topbar .actions{display:flex;gap:8px;flex-wrap:wrap}
.flappy-topbar button{border:1px solid #445a74;background:#22344d;color:#fff;border-radius:10px;padding:10px 12px;font:700 13px system-ui,sans-serif;cursor:pointer}
.flappy-topbar button:hover{background:#2b4260}
.flappy-topbar button.primary{background:#e5a72c;color:#182334;border-color:#e5a72c}

.play-game{width:100%;max-width:100%;margin:0 auto;display:flex;flex-direction:column;min-height:0}
.play-game *{box-sizing:border-box}
.play-game .panel{display:flex;justify-content:space-between;gap:8px;margin-bottom:8px;flex:0 0 auto}
.play-game .stat{flex:1;background:#1c2d43;border:1px solid #344a64;border-radius:12px;padding:8px;text-align:center;min-width:0}
.play-game .stat small{display:block;color:#aabbd0;font-size:11px}
.play-game .stat strong{font-size:20px;color:#fff}
.play-game canvas{display:block;width:min(100%, calc(100dvh - 220px), 560px);max-width:100%;height:auto;max-height:calc(100dvh - 220px);aspect-ratio:1 / 1;border-radius:16px;border:3px solid #344a64;background:#80d9ef;touch-action:manipulation;box-shadow:0 10px 28px #0006;margin:0 auto;flex:0 1 auto}
.play-game .controls{display:flex;gap:8px;margin-top:10px;flex:0 0 auto}
.play-game .controls button{flex:1;border:0;border-radius:11px;padding:11px 8px;background:#263c58;color:#fff;font-weight:700;font-size:14px;cursor:pointer;min-width:0}
.play-game .controls button.primary{background:#e5a72c;color:#182334}
.play-game .controls button:active{transform:scale(.97)}
.play-game .hint{font-size:12px;color:#aabbd0;margin-top:8px;text-align:center;flex:0 0 auto}
.play-game footer{font-size:11px;color:#90a3ba;margin-top:8px;text-align:center;flex:0 0 auto}
.play-game footer a{color:#a9c8ef}

@media (max-width:700px){
  #flappyOverlay.open .flappy-shell{width:min(96vw, calc(100dvh - 190px));}
  .play-game canvas{width:min(100%, calc(100dvh - 210px));max-height:calc(100dvh - 210px);}
  .flappy-topbar .name{font-size:16px}
}
@media (max-width:520px){
  #flappyOverlay.open{padding:8px}
  #flappyOverlay.open .flappy-shell{width:min(96vw, calc(100dvh - 210px));}
  .flappy-topbar{flex-direction:column;align-items:stretch}
  .flappy-topbar .actions{width:100%}
  .flappy-topbar .actions button{flex:1}
  .play-game canvas{width:min(100%, calc(100dvh - 250px));max-height:calc(100dvh - 250px);}
  .play-game .controls{flex-wrap:wrap}
  .play-game .controls button{min-width:30%}
}
@media (max-height:760px){
  .play-game footer{display:none}
  .play-game canvas{width:min(100%, calc(100dvh - 185px));max-height:calc(100dvh - 185px);}
  #flappyOverlay.open .flappy-shell{width:min(96vw, calc(100dvh - 150px));}
}
@media (max-height:620px){
  .play-game .hint,.play-game footer{display:none}
  .play-game .panel{margin-bottom:6px}
  .play-game .controls{margin-top:8px}
  .play-game canvas{width:min(100%, calc(100dvh - 145px));max-height:calc(100dvh - 145px);}
  #flappyOverlay.open .flappy-shell{width:min(96vw, calc(100dvh - 110px));}
}
@media (max-height:620px) and (max-width:520px){
  .flappy-topbar{flex-direction:row;align-items:center}
  .flappy-topbar .name{font-size:15px}
  .flappy-topbar .actions button{padding:8px 10px;font-size:12px}
}
"""

        flappy_html = r"""
<div class='box'>
  <h2>Mini-jeu local</h2>
  <p class='note'>Cliquez sur l’icône pour lancer le jeu en plein écran. Aucun téléchargement, fonctionne sans Internet.</p>
  <div class='play-launch-grid'>
    <button class='play-launch' id='flappyLaunch' type='button' aria-label='Lancer Flappy'>
      <span class='icon'>🐤</span>
      <span class='title'>Flappy</span>
      <span class='sub'>Jouer en plein écran</span>
    </button>
  </div>
</div>

<div id='flappyOverlay' aria-hidden='true'>
  <div class='flappy-shell'>
    <div class='flappy-topbar'>
      <div class='name'>🐤 ProAppli Flappy</div>
      <div class='actions'>
        <button type='button' id='flappyFsBtn' class='primary'>Plein écran</button>
        <button type='button' id='flappyCloseBtn'>Fermer</button>
      </div>
    </div>
    <div class="play-game">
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
      <div class="hint">Espace / ↑ / clic / toucher l'écran pour voler. Bouton “Fermer” ou “Quitter le plein écran” pour sortir.</div>
      <footer>
        Jeu gratuit offert par l'Espace informatique de Vincennes —
        <a href="https://netvincennes.fr" target="_blank" rel="noopener">netvincennes.fr</a>
      </footer>
    </div>
  </div>
</div>

<script>
(() => {
"use strict";
const overlay = document.getElementById('flappyOverlay');
const launch = document.getElementById('flappyLaunch');
const closeBtn = document.getElementById('flappyCloseBtn');
const fsBtn = document.getElementById('flappyFsBtn');
const canvas = document.getElementById("game");
if(!overlay || !launch || !canvas) return;
const ctx = canvas.getContext("2d");
const W = 480, H = 480;
const $ = id => document.getElementById(id);
let bird, pipes, score, level, best, frame;
let running = false, started = false, paused = false;
let soundOn = true;
let lastTime = 0, spawnTimer = 0;
let audio;
try { best = Number(localStorage.getItem("proappliFlappyBest") || 0); } catch(e) { best = 0; }
$("best").textContent = best;

function isFullscreen(){
  return !!(document.fullscreenElement || document.webkitFullscreenElement || document.msFullscreenElement);
}
function syncFsUi(){
  if(fsBtn) fsBtn.textContent = isFullscreen() ? 'Quitter le plein écran' : 'Plein écran';
}
async function enterFullscreen(){
  const el = overlay;
  try{
    if(el.requestFullscreen) await el.requestFullscreen();
    else if(el.webkitRequestFullscreen) el.webkitRequestFullscreen();
    else if(el.msRequestFullscreen) el.msRequestFullscreen();
  }catch(e){}
  syncFsUi();
}
async function exitFullscreenMode(){
  try{
    if(document.exitFullscreen && isFullscreen()) await document.exitFullscreen();
    else if(document.webkitExitFullscreen && isFullscreen()) document.webkitExitFullscreen();
    else if(document.msExitFullscreen && isFullscreen()) document.msExitFullscreen();
  }catch(e){}
  overlay.classList.remove('open');
  overlay.setAttribute('aria-hidden','true');
  syncFsUi();
}
async function openGame(){
  overlay.classList.add('open');
  overlay.setAttribute('aria-hidden','false');
  syncFsUi();
  await enterFullscreen();
  // start game immediately on user gesture
  if(!started || !running){ reset(); if(bird) bird.vy=-6.1; sound(560,.06); }
  else { draw(); }
}
function closeGame(){
  // pause when closing to avoid confusion
  if(started && running && !paused){ paused = true; $("pause").textContent = "REPRENDRE"; }
  exitFullscreenMode();
}
document.addEventListener('fullscreenchange', syncFsUi);
document.addEventListener('webkitfullscreenchange', syncFsUi);
document.addEventListener('msfullscreenchange', syncFsUi);

launch.addEventListener('click', (e)=>{ e.preventDefault(); openGame(); });
closeBtn.addEventListener('click', (e)=>{ e.preventDefault(); closeGame(); });
fsBtn.addEventListener('click', async (e)=>{
  e.preventDefault();
  if(isFullscreen()){
    try{
      if(document.exitFullscreen) await document.exitFullscreen();
      else if(document.webkitExitFullscreen) document.webkitExitFullscreen();
      else if(document.msExitFullscreen) document.msExitFullscreen();
    }catch(err){}
  } else {
    overlay.classList.add('open');
    await enterFullscreen();
  }
  syncFsUi();
});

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
  $("score").textContent=0;
  $("level").textContent=1;
  started=true;running=true;paused=false;
  $("start").textContent="RECOMMENCER";
  $("pause").textContent="PAUSE";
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
  const margin=45;
  const ground=45;
  const space = H - ground - margin - gap;
  const top = margin + Math.random() * Math.max(40, space);
  pipes.push({x:W+10,top,gap,passed:false});
}
function endGame(){
  running=false;
  sound(140,.3,"sawtooth");
  if(score>best){
    best=score;
    try { localStorage.setItem("proappliFlappyBest",best); } catch(e) {}
    $("best").textContent=best;
  }
}
function update(dt){
  if(!running||paused)return;
  const step=Math.min(dt/16.67,2.5);
  frame+=step;
  const speed=2.7+level*.24;
  bird.vy+=.34*step;
  bird.y+=bird.vy*step;
  if(frame-spawnTimer>Math.max(58,94-level*2)){
    spawnPipe();
    spawnTimer=frame;
  }
  for(const p of pipes){
    p.x-=speed*step;
    if(!p.passed && p.x+65<bird.x){
      p.passed=true;
      score++;
      $("score").textContent=score;
      sound(820,.08);
      const newLevel=Math.floor(score/10)+1;
      if(newLevel!==level){
        level=newLevel;
        $("level").textContent=level;
        sound(1000,.15);
      }
    }
    const birdLeft=bird.x-bird.r, birdRight=bird.x+bird.r;
    const pipeLeft=p.x, pipeRight=p.x+65;
    const horizontal=birdRight>pipeLeft && birdLeft<pipeRight;
    const outsideGap=bird.y-bird.r<p.top || bird.y+bird.r>p.top+p.gap;
    if(horizontal&&outsideGap)endGame();
  }
  pipes=pipes.filter(p=>p.x>-80);
  if(bird.y-bird.r<0 || bird.y+bird.r>H-45)endGame();
}
function roundedRect(x,y,w,h,r,color){
  ctx.fillStyle=color;
  if(ctx.roundRect){ ctx.beginPath(); ctx.roundRect(x,y,w,h,r); ctx.fill(); }
  else { ctx.fillRect(x,y,w,h); }
}
function drawBackground(){
  const sky=ctx.createLinearGradient(0,0,0,H);
  sky.addColorStop(0,"#72d6ef");
  sky.addColorStop(1,"#d1f4e8");
  ctx.fillStyle=sky;ctx.fillRect(0,0,W,H);
  ctx.fillStyle="#ffffff99";
  for(let i=0;i<5;i++){
    const x=(i*113-frame*.25)%(W+120)-20;
    const y=75+(i%3)*75;
    ctx.beginPath();
    ctx.arc(x,y,18,0,Math.PI*2);
    ctx.arc(x+22,y-8,23,0,Math.PI*2);
    ctx.arc(x+45,y,17,0,Math.PI*2);
    ctx.fill();
  }
  ctx.fillStyle="#b6df70"; ctx.fillRect(0,H-45,W,45);
  ctx.fillStyle="#79bd50"; ctx.fillRect(0,H-45,W,7);
  for(let x=0;x<W;x+=25){ ctx.fillStyle="#83c957"; ctx.fillRect(x,H-30,13,3); }
}
function drawPipe(p){
  const x=p.x,w=65,bottomY=p.top+p.gap;
  const gradient=ctx.createLinearGradient(x,0,x+w,0);
  gradient.addColorStop(0,"#168b46");
  gradient.addColorStop(.35,"#52d76c");
  gradient.addColorStop(1,"#08743b");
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
  ctx.save();
  ctx.translate(bird.x,bird.y);
  ctx.rotate(Math.min(.55,Math.max(-.45,bird.vy*.055)));
  ctx.fillStyle="#ffc83d";
  ctx.beginPath();ctx.ellipse(0,0,19,15,0,0,Math.PI*2);ctx.fill();
  ctx.fillStyle="#f3a927";
  ctx.beginPath();ctx.ellipse(-5,5,10,7,-.3,0,Math.PI*2);ctx.fill();
  ctx.fillStyle="white";
  ctx.beginPath();ctx.arc(8,-6,6,0,Math.PI*2);ctx.fill();
  ctx.fillStyle="#17283c";
  ctx.beginPath();ctx.arc(10,-6,2.5,0,Math.PI*2);ctx.fill();
  ctx.fillStyle="#f17c32";
  ctx.beginPath();ctx.moveTo(16,0);ctx.lineTo(29,4);ctx.lineTo(16,8);ctx.closePath();ctx.fill();
  ctx.restore();
}
function overlayText(title,subtitle){
  ctx.fillStyle="#10243c99";
  ctx.fillRect(0,0,W,H);
  ctx.textAlign="center";
  ctx.fillStyle="white";
  ctx.font="bold 34px system-ui";
  ctx.fillText(title,W/2,H/2-20);
  ctx.font="16px system-ui";
  ctx.fillText(subtitle,W/2,H/2+18);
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
  const dt=Math.min(time-lastTime,40);
  lastTime=time;
  update(dt);
  draw();
  requestAnimationFrame(loop);
}
function action(){
  if(!overlay.classList.contains('open')) return;
  if(!started || !running){ reset(); flap(); } else { flap(); }
}
$("start").addEventListener("click",(e)=>{ e.preventDefault(); if(!started){ reset(); } if(!running){ reset(); } bird.vy=-6.1; sound(560,.06); });
$("pause").addEventListener("click",(e)=>{
  e.preventDefault();
  if(!started || !running)return;
  paused=!paused;
  $("pause").textContent=paused?"REPRENDRE":"PAUSE";
  if(!paused)lastTime=0;
  draw();
});
$("sound").addEventListener("click",(e)=>{ e.preventDefault(); soundOn=!soundOn; $("sound").textContent="SON : "+(soundOn?"ON":"OFF"); });
canvas.addEventListener("pointerdown",e=>{ e.preventDefault(); action(); });
window.addEventListener("keydown",e=>{
  if(!overlay.classList.contains('open')) return;
  if(["Space","ArrowUp"].includes(e.code)){ e.preventDefault(); action(); }
  if(e.code==="Escape"){ /* navigateur quitte le fullscreen; on garde l'overlay ouvert/fermé selon état */ }
});
reset(); started=false; running=false; draw();
requestAnimationFrame(loop);
})();
</script>
"""

        return """<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'><title>Jeux</title>
""" + self._page_style() + """
<style>""" + flappy_css + """</style>
</head>
<body><div class='wrap'>
""" + self._local_nav(lang) + """
<h1>Jeux</h1>
<p class='note'>Mini-jeux locaux (hors ligne) et jeux web (connexion Internet nécessaire).</p>
""" + flappy_html + """
<div class='box'>
  <h2>Jeux web</h2>
  <p class='note'>Cliquez sur une carte pour ouvrir le jeu (connexion Internet nécessaire).</p>
  <div class='game-grid'>
""" + links_html + """
  </div>
  <p class='note'>Astuce : le bouton ⛶ de la barre d'outils (ou F11) met n'importe quel jeu en plein écran.</p>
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
</div></body></html>"""

    def render_music_page(self) -> str:
        lang = self._effective_lang()
        radios = load_radios(self.base_dir)
        presets = preset_radios()
        path = html.escape(str(radios_path(self.base_dir)))

        current_rows = []
        for r in radios:
            name = html.escape(r.get('name', ''))
            url = r.get('url', '')
            esc_url = html.escape(url)
            remove = "pb://action/remove-radio?url=" + quote(url, safe='')
            current_rows.append(
                "<div class='box'>"
                "<div class='row'><div><h3>" + name + "</h3><p class='note'>" + esc_url + "</p></div>"
                "<div><a class='del' href='" + remove + "'>[Supprimer]</a></div></div>"
                "<audio controls preload='none' src='" + esc_url + "'></audio>"
                "</div>"
            )
        current_html = "\n".join(current_rows) if current_rows else "<div class='box'><p class='note'>Aucune webradio. Ajoutez-en depuis la liste.</p></div>"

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

        return """<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'><title>Musique</title>
""" + self._page_style() + """
</head>
<body><div class='wrap'>
""" + self._local_nav(lang) + """
<h1>Musique / Webradios</h1>
<p class='note'>Page locale. Une seule radio peut jouer à la fois. Fichier local : """ + path + """</p>

<div class='box'>
  <h2>Mes webradios</h2>
  <p class='note'>Cliquez sur lecture. Si vous lancez une autre radio, la précédente s'arrête automatiquement.</p>
</div>
""" + current_html + """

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

<div class='box'><h2>Alternatives</h2><p class='note'>Enable "Alternative frontends" in Tools to redirect supported links (YouTube/Reddit/X/Instagram) to privacy frontends.</p>
<ul><li><a href='https://music.youtube.com'>YouTube Music</a> (redirects to Hyperpipe when enabled)</li><li><a href='https://www.youtube.com'>YouTube</a> (redirects to Piped when enabled)</li></ul></div>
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
</body></html>"""

    def handle_home_action(self, url: str):
        try:
            from urllib.parse import urlsplit
            parsed = urlsplit(url)
        except Exception:
            return
        if (parsed.scheme or '') != 'pb' or (parsed.netloc or '') != 'action':
            return
        action = (parsed.path or '').lstrip('/')
        qs = parse_qs(parsed.query or '')
        if action == 'mail-config':
            try:
                self._mail_account_dialog((qs.get('account', [''])[0] or ''))
            except Exception as exc:
                self._message("Compte mail", str(exc))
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
        if action == 'add-bookmark':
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
        if action == 'add-feed':
            feed_url = (qs.get('url', [''])[0] or '').strip()
            name = (qs.get('name', [''])[0] or '').strip() or feed_url
            if feed_url:
                if not feed_url.startswith(('http://', 'https://')):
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
            if radio_url:
                if not radio_url.startswith(('http://', 'https://')):
                    radio_url = 'https://' + radio_url
                if not name:
                    # try to resolve from presets
                    for r in preset_radios():
                        if r.get('url','') == radio_url:
                            name = f"{r.get('country','')} - {r.get('name','')}".strip(' -')
                            break
                add_radio(self.base_dir, name or radio_url, radio_url)
            self.open_url('pb://music')
            return
        if action == 'remove-radio':
            radio_url = (qs.get('url', [''])[0] or '').strip()
            if radio_url:
                remove_radio(self.base_dir, radio_url)
            self.open_url('pb://music')
            return
        if action == 'open':
            bm_url = (qs.get('url', [''])[0] or '').strip()
            if bm_url:
                self.open_url(bm_url)
            return
        if action == 'set-lang':
            lang = (qs.get('lang', [''])[0] or '').strip().lower()
            if lang not in ('fr','en'):
                lang = 'fr'
            self.settings.language = lang
            self._save_settings_quiet()
            # reload current internal page so language applies immediately
            tab = self.current_tab()
            uri = (getattr(tab, 'uri', '') or '') if tab else ''
            if uri.startswith('pb://'):
                self.open_url(uri.split('?')[0] + ('?lang=' + lang if uri.startswith('pb://about') else ('' if '?' not in uri else '?' + uri.split('?',1)[1])))
            else:
                self.open_url('pb://home')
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
        dialog = Gtk.Dialog(title="Protection level", transient_for=self, flags=0)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Apply", Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(10)
        box.set_spacing(8)
        combo = Gtk.ComboBoxText()
        for level in ["standard", "strict", "off"]:
            combo.append(level, level.capitalize())
        combo.set_active_id(self.settings.protection_level if self.settings.protection_level in {"standard","strict","off"} else "standard")
        box.pack_start(Gtk.Label(label="Choose protection level:"), False, False, 0)
        box.pack_start(combo, False, False, 0)
        box.pack_start(Gtk.Label(label="Standard: block ads/trackers.\nStrict: block + HTTPS-only.\nOff: no blocking."), False, False, 0)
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
        self._message("Protection level", f"Protection level set to: {level.capitalize()}")

    def _choose_search_engine(self):
        dialog = Gtk.Dialog(title="Search engine", transient_for=self, flags=0)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Apply", Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(10)
        box.set_spacing(8)
        combo = Gtk.ComboBoxText()
        for name in SEARCH_ENGINES.keys():
            combo.append(name, name)
        combo.set_active_id(self.settings.search_name if self.settings.search_name in SEARCH_ENGINES else "ProAppli Search")
        box.pack_start(Gtk.Label(label="Default search engine:"), False, False, 0)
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
        self._message("Search engine", f"Default search engine: {name}")

    def _update_blocklists(self):
        # Use configured URL or ask user.
        dialog = Gtk.Dialog(title="Update blocklist", transient_for=self, flags=0)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Update", Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(10)
        box.set_spacing(8)
        box.pack_start(Gtk.Label(label="Blocklist URL (hosts or ABP domain rules):"), False, False, 0)
        entry = Gtk.Entry()
        entry.set_text(self.settings.custom_blocklist_url or "https://raw.githubusercontent.com/StevenBlack/hosts/master/hosts")
        entry.set_width_chars(60)
        box.pack_start(entry, False, False, 0)
        box.pack_start(Gtk.Label(label="The list is downloaded and cached locally."), False, False, 0)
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
        self._message("Updating blocklist", "Downloading blocklist in background. You will be notified when done.")

    def _after_blocklist_update(self, count, src, err):
        if err:
            self._message("Blocklist update failed", f"{src}\n\n{err}")
            return False
        self._rebuild_blocker_and_filters()
        self._save_settings_quiet()
        self._message("Blocklist updated", f"Loaded {count} domains from:\n{src}")
        return False

    def _choose_dns_resolver(self):
        dialog = Gtk.Dialog(title="DNS resolver (DoH)", transient_for=self, flags=0)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Apply", Gtk.ResponseType.OK)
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
        box.pack_start(Gtk.Label(label="Custom endpoint (used when Custom is selected):"), False, False, 0)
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
            self._message("Blocked domains", "No blocked requests recorded yet.")
            return
        lines = ["Top blocked domains (local stats):", ""]
        for host, count in rows[:50]:
            lines.append(f"{count:>5}  {host}")
        self._message("Blocked domains", "\n".join(lines))

    def _show_history(self):
        dialog = Gtk.Dialog(title="History (local)", transient_for=self, flags=0)
        dialog.add_button("Close", Gtk.ResponseType.CLOSE)
        dialog.add_button("Clear history", Gtk.ResponseType.REJECT)
        dialog.add_button("Open selected", Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(8)
        box.set_spacing(6)

        store = Gtk.ListStore(str, str, str)  # when, title, url
        for when, title, url in list_history(self.base_dir, limit=300):
            store.append([when, title, url])
        tree = Gtk.TreeView(model=store)
        tree.set_headers_visible(True)
        for i, col_title in enumerate(["When", "Title", "URL"]):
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
        box.pack_start(Gtk.Label(label="History is stored locally (SQLite). Private tabs are not recorded."), False, False, 0)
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
        dialog = Gtk.Dialog(title="Export data", transient_for=self, flags=0)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Export", Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(10)
        box.set_spacing(8)
        folder = str(self.base_dir / "exports")
        box.pack_start(Gtk.Label(label="Export folder:"), False, False, 0)
        entry = Gtk.Entry()
        entry.set_text(folder)
        box.pack_start(entry, False, False, 0)
        box.pack_start(Gtk.Label(label="Exports settings.json, bookmarks.json and history.json (open formats)."), False, False, 0)
        dialog.show_all()
        resp = dialog.run()
        out_dir = Path(entry.get_text().strip() or folder)
        dialog.destroy()
        if resp != Gtk.ResponseType.OK:
            return
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / "settings.json").write_text((self.base_dir / "profiles" / "default" / "settings.json").read_text(encoding="utf-8") if (self.base_dir / "profiles" / "default" / "settings.json").exists() else "{}", encoding="utf-8")
            bm = bookmarks_path(self.base_dir)
            (out_dir / "bookmarks.json").write_text(bm.read_text(encoding="utf-8") if bm.exists() else "[]\n", encoding="utf-8")
            hist = [{"visited_at": a, "title": b, "url": c} for a, b, c in list_history(self.base_dir, limit=5000)]
            (out_dir / "history.json").write_text(json.dumps(hist, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            self._message("Export complete", f"Exported to:\n{out_dir}")
        except Exception as e:
            self._message("Export failed", str(e))

    def _import_bookmarks(self):
        dialog = Gtk.FileChooserDialog(
            title="Import bookmarks (JSON)",
            parent=self,
            action=Gtk.FileChooserAction.OPEN,
        )
        dialog.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
        filt = Gtk.FileFilter()
        filt.set_name("JSON files")
        filt.add_pattern("*.json")
        dialog.add_filter(filt)
        resp = dialog.run()
        path = dialog.get_filename()
        dialog.destroy()
        if resp != Gtk.ResponseType.OK or not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            if not isinstance(data, list):
                raise ValueError("Expected a JSON list of bookmarks")
            imported = 0
            for row in data:
                if not isinstance(row, dict):
                    continue
                url = str(row.get("url", "")).strip()
                title = str(row.get("title", "")).strip() or url
                if not url:
                    continue
                add_bookmark(self.base_dir, title, url)
                imported += 1
            self._refresh_bookmarks_sidebar()
            self._message("Bookmarks imported", f"Imported {imported} bookmarks from:\n{path}")
        except Exception as e:
            self._message("Import failed", str(e))

    def _test_doh_current_site(self):
        host = self._current_host()
        if not host:
            self._message("DNS test", "No site loaded.")
            return
        endpoint = self.settings.doh_endpoint

        def work():
            res = DohResolver(endpoint).resolve(host)
            GLib.idle_add(self._message, "AdGuard DoH test", f"Host: {host}\nEndpoint: {endpoint}\nSource: {res.source}\nBlocked: {res.blocked}\nAddresses: {', '.join(res.addresses) or '(none)'}")

        threading.Thread(target=work, daemon=True).start()

    def _clear_data_for_current_site(self):
        host = self._current_host()
        if not host:
            self._message("Clear site data", "No site loaded.")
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
                self._message("Clear site data", f"Could not fetch site data: {e}")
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
                self._message("Clear site data", f"No stored data found for {host}.")
                return
            try:
                mgr.remove(types, matched, None, self._on_site_data_removed, host)
            except Exception as e:
                self._message("Clear site data", f"Could not remove site data: {e}")

        try:
            manager.fetch(types, None, on_fetch)
        except Exception as e:
            # fallback
            self._message("Clear site data", f"Per-site clear unavailable ({e}). Use global clear from menu.")

    def _on_site_data_removed(self, mgr, result, host):
        try:
            mgr.remove_finish(result)
            self._message("Clear site data", f"Stored data cleared for {host}.")
        except Exception as e:
            self._message("Clear site data", f"Could not clear data for {host}: {e}")

    def _show_nostr_identity(self):
        # Backward-compatible entry point now opens identity manager.
        self._show_identities_dialog()

    def _avatar_pixbuf(self, ident, size: int = 48):
        """Load (or generate) the avatar of an identity as a GdkPixbuf.Pixbuf."""
        try:
            path = None
            if ident.avatar_path:
                cand = self.base_dir / ident.avatar_path
                if cand.exists():
                    path = cand
            if path is None:
                path = generate_avatar(
                    self.base_dir,
                    ident.id,
                    f"{ident.name}|{ident.role}|{ident.npub}|{ident.i2p_destination}",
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
        dialog = Gtk.Dialog(title="Créer un compte (Nostr + I2P)", transient_for=self, flags=0)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Créer", Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(10)
        box.set_spacing(8)

        name_entry = Gtk.Entry()
        name_entry.set_placeholder_text("Nom (ex: David J. CHEMLA)")
        role_entry = Gtk.Entry()
        role_entry.set_placeholder_text("Rôle / libellé (ex: Ecrivain, anonyme)")
        preview = Gtk.Image()
        preview.set_pixel_size(64)
        try:
            sample_svg = render_avatar_svg("aperçu|open-peeps", DEFAULT_AVATAR_STYLE)
            loader = GdkPixbuf.PixbufLoader.new()
            loader.write(sample_svg.encode("utf-8"))
            loader.close()
            preview.set_from_pixbuf(loader.get_pixbuf())
        except Exception:
            pass

        grid = Gtk.Grid(column_spacing=8, row_spacing=8)
        grid.attach(Gtk.Label(label="Nom"), 0, 0, 1, 1)
        grid.attach(name_entry, 1, 0, 1, 1)
        grid.attach(Gtk.Label(label="Rôle"), 0, 1, 1, 1)
        grid.attach(role_entry, 1, 1, 1, 1)
        grid.attach(Gtk.Label(label="Aperçu avatar"), 0, 2, 1, 1)
        grid.attach(preview, 1, 2, 1, 1)
        box.pack_start(grid, False, False, 0)
        box.pack_start(Gtk.Label(label="Crée simultanément: identité Nostr locale + compte I2P local (enregistrement).\nAvatar généré localement (sans réseau)."), False, False, 0)
        dialog.show_all()
        resp = dialog.run()
        name = name_entry.get_text().strip()
        role = role_entry.get_text().strip()
        style = DEFAULT_AVATAR_STYLE
        dialog.destroy()
        if resp != Gtk.ResponseType.OK:
            return
        if not name:
            self._message("Compte", "Nom requis.")
            return
        ident = create_identity(name=name, role=role, avatar_style=style)
        try:
            p = generate_avatar(self.base_dir, ident.id, f"{ident.name}|{ident.role}|{ident.npub}|{ident.i2p_destination}", style)
            ident.avatar_path = str(p.relative_to(self.base_dir))
        except Exception:
            ident.avatar_path = ""
        upsert_identity(self.identity_store, ident)
        self.identity_store.active_id = ident.id
        save_identity_store(self.base_dir, self.identity_store)
        self.identity = ident
        self._message("Compte créé", f"{ident.label}\n\nNostr: {ident.npub}\nI2P: {ident.i2p_name} ({'créé' if ident.i2p_created else 'non créé'})\nAvatar: {ident.avatar_path or '(non généré)'}")

    def _show_identities_dialog(self):
        dialog = Gtk.Dialog(title="Identités / comptes (Nostr + I2P)", transient_for=self, flags=0)
        dialog.add_button("Fermer", Gtk.ResponseType.CLOSE)
        dialog.add_button("Activer", Gtk.ResponseType.OK)
        dialog.add_button("Nouvel avatar", Gtk.ResponseType.APPLY)
        dialog.add_button("Supprimer", Gtk.ResponseType.REJECT)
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
                store.append([
                    ident.id,
                    ident.label,
                    ident.npub,
                    (ident.i2p_destination[:24] + '...') if ident.i2p_destination else '',
                    ident.avatar_path,
                    '*' if (active and ident.id == active.id) else '',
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
        for col_title, src, expand in [("Actif", 5, False), ("Compte", 1, True), ("Nostr (npub)", 2, True), ("I2P destination", 3, True)]:
            renderer = Gtk.CellRendererText()
            renderer.set_property("ellipsize", 3)
            col = Gtk.TreeViewColumn(col_title, renderer, text=src)
            col.set_resizable(True)
            col.set_expand(expand)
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
                f"Avatar : {Path(ident.avatar_path).name if ident.avatar_path else '(non généré)'}  ·  style {ident.avatar_style}\n"
                f"Dossier : {self.base_dir / 'profiles' / 'default' / 'avatars'}"
            )
        tree.get_selection().connect("changed", _on_sel_changed)
        scroll = Gtk.ScrolledWindow()
        scroll.set_min_content_height(260)
        scroll.set_min_content_width(900)
        scroll.add(tree)
        box.pack_start(scroll, True, True, 0)
        box.pack_start(Gtk.Label(label="Local uniquement. Nostr = placeholder de clé locale (pas encore signature NIP-07 réelle). I2P = compte local appairé (destination placeholder; intégration router i2pd à brancher)."), False, False, 0)
        dialog.show_all()

        while True:
            resp = dialog.run()
            sel = tree.get_selection()
            model, it = sel.get_selected()
            if it is None and resp in (Gtk.ResponseType.OK, Gtk.ResponseType.APPLY, Gtk.ResponseType.REJECT):
                continue
            if resp == Gtk.ResponseType.OK and it is not None:
                ident_id = model[it][0]
                set_active_identity(self.identity_store, ident_id)
                save_identity_store(self.base_dir, self.identity_store)
                self.identity = get_active_identity(self.identity_store)
                self._message("Compte actif", f"Compte actif: {self.identity.label if self.identity else '-'}")
                refill()
                continue
            if resp == Gtk.ResponseType.APPLY and it is not None:
                ident_id = model[it][0]
                ident = next((x for x in self.identity_store.identities if x.id == ident_id), None)
                if ident:
                    # Nouveau tirage aléatoire du même style (Open Peeps)
                    ident.avatar_style = DEFAULT_AVATAR_STYLE
                    nonce = hashlib.sha256((ident.id + datetime.datetime.now().isoformat()).encode("utf-8")).hexdigest()[:8]
                    try:
                        p = generate_avatar(self.base_dir, ident.id, f"{ident.name}|{ident.role}|{ident.npub}|{ident.i2p_destination}|{nonce}", DEFAULT_AVATAR_STYLE)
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
            if resp == Gtk.ResponseType.REJECT and it is not None:
                ident_id = model[it][0]
                if len(self.identity_store.identities) <= 1:
                    self._message("Suppression", "Impossible de supprimer le dernier compte.")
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
        self.settings.blocked_count = 0
        for tab in self._tabs:
            tab.blocked_requests = 0
        self.update_status()
        self._message("Browsing data cleared", "Cookies, cache and site storage were cleared for the normal profile.\nThe local mail preview cache was cleared too (mail accounts are kept).")

    def _clear_history_stats(self):
        try:
            clear_history(self.base_dir)
            clear_blocked_events(self.base_dir)
        except Exception:
            pass
        self._message("History cleared", "Local history and blocked-domain stats were cleared.")

    def _save_settings(self):
        self.settings.save(self.config_path)
        self.update_status()
        self._message("Settings saved", str(self.config_path))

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
        if not tab or not tab.uri:
            return
        add_bookmark(self.base_dir, tab.title, tab.uri)
        self._refresh_bookmarks_sidebar()
        self.update_status()

    def _manage_bookmarks(self):
        dialog = Gtk.Dialog(title="Bookmarks", transient_for=self, flags=0)
        dialog.add_button("Close", Gtk.ResponseType.CLOSE)
        dialog.add_button("Delete selected", Gtk.ResponseType.APPLY)
        dialog.add_button("Open selected", Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(8)
        box.set_spacing(6)

        store = Gtk.ListStore(str, str)  # title, url
        for bm in load_bookmarks(self.base_dir):
            store.append([bm.title, bm.url])

        tree = Gtk.TreeView(model=store)
        tree.set_headers_visible(True)
        for i, col_title in enumerate(["Title", "URL"]):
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
        box.pack_start(Gtk.Label(label=f"File: {path}"), False, False, 0)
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
            self._message("Bookmarks file", str(path))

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

    def _open_profile_folder(self):
        folder = self.base_dir / "profiles" / "default"
        folder.mkdir(parents=True, exist_ok=True)
        try:
            Gtk.show_uri_on_window(self, folder.as_uri(), GLib.get_current_time())
        except Exception:
            self._message("Profile folder", str(folder))

    def _save_page_snapshot(self):
        tab = self.current_tab()
        if not tab:
            return
        dialog = Gtk.FileChooserDialog(title="Save page snapshot (MHTML)", parent=self, action=Gtk.FileChooserAction.SAVE)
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
            self._message("Save page failed", str(e))

    def _on_saved_page(self, webview, result, filename):
        try:
            webview.save_to_file_finish(result)
            self._message("Page saved", f"Saved snapshot to:\n{filename}\n\nNote: this is an MHTML web archive (single file).")
        except Exception as e:
            self._message("Save page failed", str(e))

    def _print_page(self):
        tab = self.current_tab()
        if not tab:
            return
        try:
            op = WebKit2.PrintOperation.new(tab.webview)
            op.run_dialog(self)
        except Exception as e:
            self._message("Print", f"Print failed: {e}")

    def _export_page_pdf(self):
        tab = self.current_tab()
        if not tab:
            return
        dialog = Gtk.FileChooserDialog(title="Exporter en PDF", parent=self, action=Gtk.FileChooserAction.SAVE)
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
            self._message("Export PDF", f"Export PDF lancé vers:\n{filename}\n\nSi le fichier est vide/absent, utilise Imprimer... puis 'Print to File'.")
        except Exception as e:
            self._message("Export PDF", f"PDF export failed: {e}")

    def _toggle_alt_frontends(self):
        self.settings.alt_frontends_enabled = not self.settings.alt_frontends_enabled
        self._save_settings_quiet()
        state = "ON" if self.settings.alt_frontends_enabled else "OFF"
        self._message("Alternative frontends", f"Redirects to privacy frontends: {state}\n\nYouTube -> {self.settings.alt_youtube_instance}\nYouTube Music -> {self.settings.alt_youtube_music_instance}\nReddit -> {self.settings.alt_reddit_instance}\nX/Twitter -> {self.settings.alt_twitter_instance}\nInstagram -> {self.settings.alt_instagram_instance or '(disabled)'}")

    def _update_phishing_list(self):
        dialog = Gtk.Dialog(title="Update phishing list", transient_for=self, flags=0)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Update", Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(10)
        box.set_spacing(8)
        box.pack_start(Gtk.Label(label="Phishing blocklist URL (hosts/domains):"), False, False, 0)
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
        self._message("Updating phishing list", "Downloading phishing list in background.")

    def _open_feeds_file(self):
        path = feeds_path(self.base_dir)
        if not path.exists():
            load_feeds(self.base_dir)
        try:
            Gtk.show_uri_on_window(self, path.as_uri(), GLib.get_current_time())
        except Exception:
            self._message("Feeds file", str(path))

    def _open_radios_file(self):
        path = radios_path(self.base_dir)
        if not path.exists():
            load_radios(self.base_dir)
        try:
            Gtk.show_uri_on_window(self, path.as_uri(), GLib.get_current_time())
        except Exception:
            self._message("Radios file", str(path))

    def _share_file_blossom(self):
        # Small-file share via Blossom (manual). Real Nostr-auth upload can be added later.
        dialog = Gtk.Dialog(title="Partager un petit fichier (Blossom)", transient_for=self, flags=0)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Choisir fichier...", Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(10)
        box.set_spacing(8)
        box.pack_start(Gtk.Label(label="Serveur Blossom:"), False, False, 0)
        entry = Gtk.Entry()
        entry.set_text(getattr(self.settings, 'blossom_server_url', '') or 'https://blossom.primal.net')
        entry.set_width_chars(60)
        box.pack_start(entry, False, False, 0)
        box.pack_start(Gtk.Label(label="MVP: envoi manuel. Beaucoup de serveurs Blossom exigent une auth Nostr (NIP-98) pas encore branchée."), False, False, 0)
        dialog.show_all()
        resp = dialog.run()
        server = entry.get_text().strip()
        dialog.destroy()
        if resp != Gtk.ResponseType.OK:
            return
        self.settings.blossom_server_url = server
        self._save_settings_quiet()
        chooser = Gtk.FileChooserDialog(title="Choisir un fichier à partager (Blossom)", parent=self, action=Gtk.FileChooserAction.OPEN)
        chooser.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
        r2 = chooser.run()
        filename = chooser.get_filename()
        chooser.destroy()
        if r2 != Gtk.ResponseType.OK or not filename:
            return

        def work():
            res = blossom_upload_file(server, Path(filename))
            GLib.idle_add(self._message, "Blossom", (f"OK\nURL: {res.url}\n\n{res.message}" if res.ok else f"Échec\n{res.message}"))

        threading.Thread(target=work, daemon=True).start()
        self._message("Blossom", "Upload lancé en arrière-plan.")

    def _share_file_torrent(self):
        # Large files: manual torrent workflow (no auto-start). We open/create handoff.
        dialog = Gtk.Dialog(title="Partager un gros fichier (Torrent, manuel)", transient_for=self, flags=0)
        dialog.add_button("Fermer", Gtk.ResponseType.CLOSE)
        dialog.add_button("Choisir fichier...", Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(10)
        box.set_spacing(8)
        box.pack_start(Gtk.Label(label="Mode MVP (local, manuel):\n- aucun démarrage auto\n- pas de DHT/seed auto par défaut\n- pas de client torrent embarqué pour l'instant"), False, False, 0)
        box.pack_start(Gtk.Label(label="Commande client torrent (optionnelle, ex: transmission-gtk %s) :"), False, False, 0)
        cmd_entry = Gtk.Entry()
        cmd_entry.set_text(getattr(self.settings, 'torrent_client_cmd', '') or '')
        box.pack_start(cmd_entry, False, False, 0)
        box.pack_start(Gtk.Label(label="Si vide: le navigateur affichera le chemin du fichier à ajouter manuellement dans votre client torrent."), False, False, 0)
        dialog.show_all()
        resp = dialog.run()
        self.settings.torrent_client_cmd = cmd_entry.get_text().strip()
        self._save_settings_quiet()
        dialog.destroy()
        if resp != Gtk.ResponseType.OK:
            return
        chooser = Gtk.FileChooserDialog(title="Choisir un gros fichier à partager (torrent manuel)", parent=self, action=Gtk.FileChooserAction.OPEN)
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
                self._message("Torrent", f"Client lancé (manuel).\nFichier: {filename}")
                return
            except Exception as e:
                self._message("Torrent", f"Impossible de lancer la commande:\n{e}\n\nFichier: {filename}")
                return
        self._message("Torrent (manuel)", f"Aucun client configuré.\n\nAjoutez ce fichier manuellement dans votre client torrent (création de .torrent / magnet selon votre client):\n{filename}")

    def _configure_i2p(self):
        ident = self._active_identity()
        dialog = Gtk.Dialog(title="I2P (optionnel, local)", transient_for=self, flags=0)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Enregistrer", Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(10)
        box.set_spacing(8)
        box.pack_start(Gtk.Label(label="Configuration I2P locale (préparation). Le navigateur n'impose pas encore le proxy I2P dans WebKit."), False, False, 0)

        enabled = Gtk.CheckButton(label="Activer le mode I2P (préférence locale)")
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

        info = "(aucun compte actif)"
        if ident:
            info = f"Compte actif: {ident.label}\nI2P name: {ident.i2p_name}\nI2P destination (local placeholder): {ident.i2p_destination}\nCréé: {'oui' if ident.i2p_created else 'non'}"
        box.pack_start(Gtk.Label(label=info), False, False, 0)
        box.pack_start(Gtk.Label(label="Note: création I2P réelle via i2pd/router à intégrer ensuite (SAM/I2CP). Pour l'instant: compte local appairé créé automatiquement."), False, False, 0)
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
                self._message("WebKit filters", f"Could not enable WebKit content filters:\n{e}")
                return
        if self.filter_store_enabled:
            self._build_content_filter()
            self._message("WebKit filters", "WebKit content filters: ON (advanced).\nIf the browser becomes slow or unstable, turn this OFF.\nDomain blocking still works when OFF.")
        else:
            self.content_filter = None
            for tab in self._tabs:
                try:
                    tab.apply_content_filter(None)
                except Exception:
                    pass
            self._message("WebKit filters", "WebKit content filters: OFF.\nDomain-based blocking remains active.")

    def _adjust_zoom(self, delta: float):
        try:
            view = self.current_webview()
            level = view.get_zoom_level() + delta
            level = max(0.5, min(3.0, level))
            view.set_zoom_level(level)
        except Exception:
            pass

    def _reset_zoom(self):
        try:
            self.current_webview().set_zoom_level(1.0)
        except Exception:
            pass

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
        # keep the two toggle buttons in sync
        if not btn.get_active():
            # prevent both off: if user unclicked active one, re-activate it
            if mode == "tabs" and not self.side_bm_btn.get_active():
                btn.set_active(True)
            elif mode == "bookmarks" and not self.side_tabs_btn.get_active():
                btn.set_active(True)
            return
        if mode == "tabs":
            if self.side_bm_btn.get_active():
                self.side_bm_btn.set_active(False)
            self._sidebar_mode = "tabs"
            self.sidebar_stack.set_visible_child_name("tabs")
            self._refresh_tabs_sidebar()
        else:
            if self.side_tabs_btn.get_active():
                self.side_tabs_btn.set_active(False)
            self._sidebar_mode = "bookmarks"
            self.sidebar_stack.set_visible_child_name("bookmarks")
            self._refresh_bookmarks_sidebar()

    def _set_sidebar_mode(self, mode: str):
        if mode == "bookmarks":
            self.side_bm_btn.set_active(True)
        else:
            self.side_tabs_btn.set_active(True)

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
                self.tab_store.append([title, i])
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

    def _refresh_bookmarks_sidebar(self):
        if not hasattr(self, 'bm_store'):
            return
        # Preserve expanded folders.
        expanded = set()
        try:
            def walk(model, path, it):
                if self.bm_tree.row_expanded(path):
                    expanded.add(model[it][3] or model[it][0])
            self.bm_store.foreach(walk)
        except Exception:
            pass
        self.bm_store.clear()
        bookmarks = load_bookmarks(self.base_dir)
        folders = []
        for bm in bookmarks:
            f = (bm.folder or '').strip()
            if f and f not in folders:
                folders.append(f)
        folder_iters = {}
        for f in folders:
            folder_iters[f] = self.bm_store.append(None, [f"📁 {f}", "", "folder", f])
        for bm in bookmarks:
            label = (bm.title or bm.url).strip() or bm.url
            parent = folder_iters.get((bm.folder or '').strip())
            self.bm_store.append(parent, [label, bm.url, "bookmark", (bm.folder or '').strip()])
        # Expand folders (default expanded on first load).
        if not expanded:
            self.bm_tree.expand_all()
        else:
            def walk2(model, path, it):
                key = model[it][3] or model[it][0].replace('📁 ', '', 1)
                if model[it][2] == 'folder' and key in expanded:
                    self.bm_tree.expand_row(path, False)
            self.bm_store.foreach(walk2)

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
        if kind == 'folder':
            if self.bm_tree.row_expanded(path):
                self.bm_tree.collapse_row(path)
            else:
                self.bm_tree.expand_row(path, False)
            return
        url = (model[it][1] or '').strip()
        if url:
            self.open_url(url)

    def _edit_selected_bookmark(self, *_args):
        sel = self._selected_bookmark()
        if not sel or sel['kind'] != 'bookmark':
            self._message("Favoris", "Sélectionnez un favori à modifier.")
            return
        old_url = sel['url']
        dialog = Gtk.Dialog(title="Modifier le favori", transient_for=self, flags=0)
        dialog.add_button("Annuler", Gtk.ResponseType.CANCEL)
        dialog.add_button("Enregistrer", Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(10)
        box.set_spacing(8)
        name_e = Gtk.Entry(); name_e.set_text(sel['display'])
        url_e = Gtk.Entry(); url_e.set_text(sel['url'])
        folder_e = Gtk.Entry(); folder_e.set_text(sel['folder']); folder_e.set_placeholder_text("Dossier (optionnel)")
        box.pack_start(Gtk.Label(label="Nom"), False, False, 0); box.pack_start(name_e, False, False, 0)
        box.pack_start(Gtk.Label(label="URL"), False, False, 0); box.pack_start(url_e, False, False, 0)
        box.pack_start(Gtk.Label(label="Dossier"), False, False, 0); box.pack_start(folder_e, False, False, 0)
        dialog.show_all()
        resp = dialog.run()
        if resp == Gtk.ResponseType.OK:
            update_bookmark(self.base_dir, old_url, name_e.get_text().strip(), url_e.get_text().strip(), folder_e.get_text().strip())
            self._refresh_bookmarks_sidebar()
        dialog.destroy()

    def _delete_selected_bookmark(self, *_args):
        sel = self._selected_bookmark()
        if not sel:
            self._message("Favoris", "Sélectionnez un favori ou un dossier.")
            return
        if sel['kind'] == 'folder':
            folder = sel['folder']
            dialog = Gtk.MessageDialog(transient_for=self, flags=0, message_type=Gtk.MessageType.QUESTION,
                                       buttons=Gtk.ButtonsType.OK_CANCEL, text="Supprimer le dossier ?")
            dialog.format_secondary_text(f"Les favoris du dossier \"{folder}\" seront conservés (sans dossier).")
            if dialog.run() == Gtk.ResponseType.OK:
                bms = load_bookmarks(self.base_dir)
                for bm in bms:
                    if bm.folder == folder:
                        bm.folder = ""
                save_bookmarks(self.base_dir, bms)
                self._refresh_bookmarks_sidebar()
            dialog.destroy()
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
        dialog = Gtk.Dialog(title="Nouveau dossier / classer", transient_for=self, flags=0)
        dialog.add_button("Annuler", Gtk.ResponseType.CANCEL)
        dialog.add_button("OK", Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(10)
        box.set_spacing(8)
        folder_e = Gtk.Entry(); folder_e.set_placeholder_text("Nom du dossier")
        sel = self._selected_bookmark()
        if sel and sel.get('folder'):
            folder_e.set_text(sel['folder'])
        box.pack_start(Gtk.Label(label="Nom du dossier"), False, False, 0)
        box.pack_start(folder_e, False, False, 0)
        box.pack_start(Gtk.Label(label="Astuce : sélectionnez un favori puis OK pour le classer dans ce dossier."), False, False, 0)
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
                self._message("Dossier", f"Dossier \"{folder}\" sera visible quand un favori y sera classé.\\n\\nSélectionnez un favori puis cliquez 📁 pour le mettre dans ce dossier.")
        dialog.destroy()

    def _on_tab_switched(self, *_args):
        self._refresh_sidebar()
        self.update_status()
        tab = self.current_tab()
        if tab:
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
                "<body><div class='wrap'>" + self._local_nav(lang) +
                "<div class='mail-head'><div><h1>Messagerie</h1>"
                "<p class='note' style='margin:6px 0 0'>IMAP / SMTP, à la demande. Aucune synchronisation en arrière-plan.</p></div></div>"
                + "".join(top) + body + "</div></body></html>")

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
                                E(m.get("subject") or "(sans objet)"), E(m.get("snippet") or "")))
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
        subject = (full or {}).get("subject") or (cached or {}).get("subject") or "(sans objet)"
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
                           "<div class='mail-body' style='margin-top:8px'>%s</div></details>" % E(full.get("text") or "(message sans texte affichable)"))
            else:
                out.append("<div class='mail-body'>%s</div>" % E(full.get("text") or "(message sans texte affichable)"))
                out.append("<p class='note'>Message affiché en texte brut.</p>")
            if full.get("attachments"):
                out.append("<p class='note'>Pièces jointes (non téléchargées) : %s</p>" % E(", ".join(full["attachments"])))
        else:
            out.append("<div class='mail-body'>%s</div>" % E((cached.get("snippet") or "(aucun aperçu)")))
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
               disabled, "Envoi en cours…" if sending else "Envoyer", url(account=account.id),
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
                    raise mail.MailError("Mot de passe absent pour ce compte. Ouvrez « ⚙ Comptes » pour l'ajouter.")
                if kind == "full":
                    uid = int(q.get("read") or 0)
                    # Reuse already-loaded full message (e.g. toggling remote images) to avoid unnecessary IMAP fetch.
                    if (account.id, uid) not in self.mail_full:
                        self.mail_full[(account.id, uid)] = mail.fetch_full(account, password, uid)
                        ok, message = True, "Message complet chargé depuis le serveur."
                    else:
                        ok, message = True, ""  # silent when only toggling display options
                elif kind == "delete":
                    uid = int(q.get("read") or 0)
                    if uid <= 0:
                        raise mail.MailError("Aucun message sélectionné pour la suppression.")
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
                    ok, message = True, "Message %d supprimé du serveur." % uid
                else:
                    res = mail.fetch_recent(self.base_dir, account, password)
                    # also try to load folders once (on-demand, only during explicit refresh)
                    try:
                        folders = mail.list_folders(account, password)
                        self.mail_status.setdefault(account.id, {})['folders'] = folders
                    except Exception:
                        pass
                    ok = True
                    message = "%d message(s) mis à jour — %d message(s) dans la boîte de réception." % (res["fetched"], res["in_mailbox"])
            except mail.MailError as exc:
                message = str(exc)
                try:
                    with open('/tmp/private-browser-mail.log','a',encoding='utf-8') as _f:
                        _f.write("UI mail error kind=%s err=%s\n" % (kind, exc))
                except Exception:
                    pass
            except Exception as exc:
                message = "Erreur : %s" % exc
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
            self.mail_status[account.id] = {"ok": False, "message": "Aucun message sélectionné pour la suppression."}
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
                ok, message = True, "Message envoyé."
            except mail.MailError as exc:
                ok, message = False, str(exc)
            except Exception as exc:
                ok, message = False, "Envoi impossible : %s" % exc
            self.mail_status[account.id] = {"ok": ok, "message": message}
            GLib.idle_add(self._mail_after_action, tab, account.id)

        threading.Thread(target=work, daemon=True).start()

    # ---- boîte de dialogue de configuration d'un compte ----

    def _mail_account_dialog_build(self, account_id=""):
        mail = self._mail()
        accounts = mail.list_accounts(self.base_dir)
        dialog = Gtk.Dialog(title="Compte mail (IMAP / SMTP)", transient_for=self, flags=0)
        dialog.set_default_size(680, -1)
        dialog.add_button("Annuler", Gtk.ResponseType.CANCEL)
        W = {}
        W["test"] = dialog.add_button("Tester la connexion", Gtk.ResponseType.HELP)
        dialog.add_button("Supprimer ce compte", Gtk.ResponseType.REJECT)
        dialog.add_button("Enregistrer", Gtk.ResponseType.OK)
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
        W["account"].append("", "＋ Nouveau compte")
        for a in accounts:
            W["account"].append(a.id, "%s <%s>" % (a.name or a.email, a.email))
        W["provider"] = Gtk.ComboBoxText()
        for provider in mail.PROVIDERS:
            W["provider"].append(provider[0], provider[1])
        W["name"] = entry("Nom affiché pour l'envoi")
        W["email"] = entry("vous@example.org")
        W["username"] = entry("identifiant (par défaut : l'adresse e-mail)")
        W["password"] = entry("mot de passe ou mot de passe d'application")
        W["password"].set_visibility(False)
        W["password"].set_invisible_char("•")
        W["imap_host"], W["imap_port"], W["imap_sec"], imap_line = server_line("serveur IMAP", "993")
        W["smtp_host"], W["smtp_port"], W["smtp_sec"], smtp_line = server_line("serveur SMTP", "587")

        grid = Gtk.Grid(column_spacing=10, row_spacing=6)
        rows = [("Compte", W["account"]), ("Nom affiché", W["name"]), ("Adresse e-mail", W["email"]),
                ("Fournisseur", W["provider"]), ("Utilisateur", W["username"]), ("Mot de passe", W["password"]),
                ("Serveur IMAP", imap_line), ("Serveur SMTP", smtp_line)]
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
            "Le mot de passe est enregistré uniquement dans votre profil local (fichier réservé à votre utilisateur).\n"
            "Aucune connexion n'est faite sans votre action : rafraîchir, ouvrir un message, envoyer.\n"
            "Gmail / Yahoo : utilisez un « mot de passe d'application ». Les comptes qui exigent une connexion\n"
            "OAuth (Microsoft / Outlook personnels) ne sont pas pris en charge.")), False, False, 0)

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
            has_secret = bool(acc and mail.get_secret(self.base_dir, acc.id))
            W["password"].set_placeholder_text(
                "inchangé (déjà enregistré) — saisissez-en un pour remplacer" if has_secret
                else "mot de passe ou mot de passe d'application")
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
            raise mail.MailError("Adresse e-mail invalide (ex : vous@example.org).")

        def port_of(widget, default):
            raw = widget.get_text().strip()
            try:
                value = int(raw) if raw else int(default)
            except ValueError:
                raise mail.MailError("Port invalide : %s" % raw)
            if not 1 <= value <= 65535:
                raise mail.MailError("Port hors limites (1-65535) : %d" % value)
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
            raise mail.MailError("Serveur IMAP requis (ex : imap.example.org).")
        if not account.smtp_host:
            raise mail.MailError("Serveur SMTP requis (ex : smtp.example.org).")
        password = W["password"].get_text()
        if not password and previous:
            password = mail.get_secret(self.base_dir, previous.id)   # mot de passe inchangé
        if not password:
            raise mail.MailError("Mot de passe requis.")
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
                W["status"].set_text("Test de connexion en cours…")

                def work(account=account, password=password):
                    GLib.idle_add(self._mail_show_test_result, W, mail.test_connection(account, password))

                threading.Thread(target=work, daemon=True).start()
                continue
            if resp == Gtk.ResponseType.OK:
                try:
                    account, password = self._mail_fields_to_account(W)
                except mail.MailError as exc:
                    self._message("Compte mail", str(exc))
                    continue
                mail.save_account(self.base_dir, account)
                mail.save_secret(self.base_dir, account.id, password)
                self.settings.mail_last_account = account.id
                self._save_settings_quiet()
                break
            if resp == Gtk.ResponseType.REJECT:
                target_id = W["account"].get_active_id() or ""
                if not target_id:
                    self._message("Compte mail", "Sélectionnez d'abord un compte existant à supprimer.")
                    continue
                confirm = Gtk.MessageDialog(transient_for=dialog, modal=True, message_type=Gtk.MessageType.QUESTION,
                                            buttons=Gtk.ButtonsType.OK_CANCEL, text="Supprimer ce compte mail ?")
                confirm.format_secondary_text(
                    "Le compte, son mot de passe et ses aperçus locaux seront supprimés de ce navigateur.\n"
                    "Aucun message n'est supprimé sur le serveur.")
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
        if self.settings.clean_on_exit:
            self._clear_data_silent()
        self._save_settings_quiet()
        Gtk.main_quit()

    def _toggle_clean_on_exit(self):
        self.settings.clean_on_exit = not self.settings.clean_on_exit
        self._save_settings_quiet()
        state = "ON" if self.settings.clean_on_exit else "OFF"
        self._message("Clean on exit", f"Clear browsing data on exit: {state}")

    def _clear_data_silent(self):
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
        Gtk.StyleContext.add_provider_for_screen(screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self._theme_provider = provider

    def _page_style(self) -> str:
        theme = get_theme(self.base_dir, getattr(self.settings, 'theme_id', 'nordic-frost'))
        return "<style>" + page_css(theme) + "</style>"

    def _choose_theme(self):
        themes = list_themes(self.base_dir)
        dialog = Gtk.Dialog(title="Theme / Thème", transient_for=self, flags=0)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Exporter...", Gtk.ResponseType.HELP)
        dialog.add_button("Importer...", Gtk.ResponseType.APPLY)
        dialog.add_button("Apply", Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(10)
        box.set_spacing(8)
        combo = Gtk.ComboBoxText()
        for th in themes:
            combo.append(th.id, th.name)
        current = getattr(self.settings, 'theme_id', 'nordic-frost')
        ids = {t.id for t in themes}
        combo.set_active_id(current if current in ids else ('nordic-frost' if 'nordic-frost' in ids else (themes[0].id if themes else 'nordic-frost')))
        box.pack_start(Gtk.Label(label="Choisir un thème visuel :"), False, False, 0)
        box.pack_start(combo, False, False, 0)
        box.pack_start(Gtk.Label(label="Un fichier par thème (JSON). Ex: nordic-frost.theme.json. Vous pouvez exporter/importer."), False, False, 0)
        dialog.show_all()
        while True:
            resp = dialog.run()
            tid = combo.get_active_id() or 'nordic-frost'
            if resp == Gtk.ResponseType.APPLY:
                chooser = Gtk.FileChooserDialog(title="Importer un thème (.theme.json)", parent=self, action=Gtk.FileChooserAction.OPEN)
                chooser.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
                filt = Gtk.FileFilter(); filt.set_name("Theme JSON"); filt.add_pattern("*.json")
                chooser.add_filter(filt)
                if chooser.run() == Gtk.ResponseType.OK and chooser.get_filename():
                    try:
                        imported = import_theme_file(self.base_dir, Path(chooser.get_filename()))
                        self._message("Thème importé", f"Thème importé: {imported.name}\nID: {imported.id}\nFichier: profiles/default/themes/{imported.id}.theme.json")
                        # refresh combo
                        combo.remove_all()
                        themes = list_themes(self.base_dir)
                        for th in themes:
                            combo.append(th.id, th.name)
                        combo.set_active_id(imported.id)
                    except Exception as e:
                        self._message("Import thème", f"Échec: {e}")
                chooser.destroy()
                continue
            if resp == Gtk.ResponseType.HELP:
                theme = get_theme(self.base_dir, tid)
                chooser = Gtk.FileChooserDialog(title="Exporter le thème", parent=self, action=Gtk.FileChooserAction.SAVE)
                chooser.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_SAVE, Gtk.ResponseType.OK)
                chooser.set_current_name(f"{theme.id}.theme.json")
                if chooser.run() == Gtk.ResponseType.OK and chooser.get_filename():
                    try:
                        out = export_theme(self.base_dir, tid, Path(chooser.get_filename()))
                        self._message("Thème exporté", f"Exporté vers:\n{out}")
                    except Exception as e:
                        self._message("Export thème", f"Échec: {e}")
                chooser.destroy()
                continue
            if resp != Gtk.ResponseType.OK:
                dialog.destroy()
                return
            # Apply
            self.settings.theme_id = tid
            self._save_settings_quiet()
            self._apply_theme()
            tab = self.current_tab()
            if tab:
                uri = tab.uri
                if uri.startswith('pb://'):
                    tab.load(uri)
            dialog.destroy()
            self._message("Theme", f"Theme applied: {get_theme(self.base_dir, tid).name}")
            return


def main():
    win = PrivateBrowser()
    def _on_destroy(*_):
        if win.settings.clean_on_exit:
            win._clear_data_silent()
        win._save_settings_quiet()
        Gtk.main_quit()
    win.connect("destroy", _on_destroy)
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
