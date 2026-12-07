from __future__ import annotations

import json
import sys
import threading
from pathlib import Path
from urllib.parse import urlparse

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gdk, Gio, GLib, Gtk, WebKit2  # noqa: E402

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from core.adblock import rules_json  # noqa: E402
from core.blocker import Blocker, domain_from_url, load_list_file, save_list_file  # noqa: E402
from core.bookmarks import add_bookmark, bookmarks_path, load_bookmarks, remove_bookmark, save_bookmarks  # noqa: E402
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
from core.avatars import AVATAR_STYLES, generate_avatar  # noqa: E402
from core.privacy import clean_url  # noqa: E402
from core.alt_frontends import redirect_url  # noqa: E402
from core.blossom import upload_file as blossom_upload_file  # noqa: E402
from core.rss import feeds_path, load_feeds, save_feeds, add_feed, remove_feed, fetch_feed  # noqa: E402
from core.themes import get_theme, list_themes, import_theme_file, export_theme, gtk_css, page_css  # noqa: E402
from core.radios import radios_path, load_radios, preset_radios, add_radio, remove_radio  # noqa: E402
from urllib.parse import parse_qs, quote, unquote, urlsplit
import html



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
        self.webview.connect("notify::uri", self._on_uri_changed)
        self.webview.connect("notify::title", self._on_title_changed)
        self.webview.connect("decide-policy", self._on_decide_policy)
        self.webview.connect("resource-load-started", self._on_resource_load_started)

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
        elif path == "music":
            html = self.app.render_music_page().encode("utf-8")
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
        if event == WebKit2.LoadEvent.COMMITTED:
            if not self.private:
                try:
                    add_history(self.app.base_dir, self.uri, self.title)
                except Exception:
                    pass
        self.app.update_status()
        self.app.sync_url_entry(self)

    def _on_uri_changed(self, *_args):
        self.app.sync_url_entry(self)
        self.app.update_status()

    def _on_title_changed(self, *_args):
        self.app.update_tab_label(self)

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
            self.webview.load_html(self.app.render_news_page(loading=True), None)
            self.app.load_news_async(self)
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
                        p = generate_avatar(self.base_dir, ident.id, f"{ident.name}|{ident.role}|{ident.npub}", ident.avatar_style or 'lorelei')
                        ident.avatar_path = str(p.relative_to(self.base_dir))
                        changed = True
                    except Exception:
                        pass
            if changed:
                save_identity_store(self.base_dir, self.identity_store)
            return
        # create requested default accounts
        defaults = [
            ("David J. CHEMLA", "Ecrivain", "lorelei"),
            ("anon", "anonyme", "jdenticon"),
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
        toolbar.set_border_width(4)
        vbox.pack_start(toolbar, False, False, 0)

        back_btn = Gtk.Button.new_from_icon_name("go-previous-symbolic", Gtk.IconSize.BUTTON)
        back_btn.set_tooltip_text("Back")
        back_btn.get_accessible().set_name("Back")
        back_btn.connect("clicked", lambda *_: self.current_webview().go_back())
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
        bm_btn.set_tooltip_text("Bookmarks / Favoris")
        try:
            bm_btn.get_accessible().set_name("Bookmarks")
        except Exception:
            pass
        bm_btn.connect("clicked", self._show_bookmarks_menu)
        toolbar.pack_start(bm_btn, False, False, 0)

        menu_btn = Gtk.Button.new_from_icon_name("open-menu-symbolic", Gtk.IconSize.BUTTON)
        menu_btn.set_tooltip_text("Menu")
        try:
            menu_btn.get_accessible().set_name("Main menu")
        except Exception:
            pass
        menu_btn.connect("clicked", self._show_menu)
        toolbar.pack_start(menu_btn, False, False, 0)

        # Main content: vertical tab sidebar on left + notebook on right
        main_h = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        vbox.pack_start(main_h, True, True, 0)

        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        sidebar.set_size_request(220, -1)
        sidebar.set_border_width(4)
        main_h.pack_start(sidebar, False, False, 0)

        side_label = Gtk.Label(label="Onglets")
        side_label.set_xalign(0)
        sidebar.pack_start(side_label, False, False, 0)

        self.tab_store = Gtk.ListStore(str, int)  # title, page_index
        self.tab_list = Gtk.TreeView(model=self.tab_store)
        self.tab_list.set_headers_visible(False)
        renderer = Gtk.CellRendererText()
        renderer.set_property("ellipsize", 3)
        col = Gtk.TreeViewColumn("Tab", renderer, text=0)
        self.tab_list.append_column(col)
        self.tab_list.connect("cursor-changed", self._on_sidebar_select)

        side_scroll = Gtk.ScrolledWindow()
        side_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        side_scroll.add(self.tab_list)
        sidebar.pack_start(side_scroll, True, True, 0)

        side_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        sidebar.pack_start(side_btns, False, False, 0)
        side_new = Gtk.Button(label="+")
        side_new.set_tooltip_text("New tab")
        side_new.connect("clicked", lambda *_: self.new_tab(self.settings.home_url))
        side_btns.pack_start(side_new, True, True, 0)
        side_close = Gtk.Button(label="x")
        side_close.set_tooltip_text("Close tab")
        side_close.connect("clicked", lambda *_: self._close_current_tab())
        side_btns.pack_start(side_close, True, True, 0)

        self.notebook = Gtk.Notebook()
        self.notebook.set_scrollable(True)
        self.notebook.set_show_tabs(False)  # vertical sidebar is used instead
        self.notebook.connect("switch-page", lambda *_: GLib.idle_add(self._on_tab_switched))
        main_h.pack_start(self.notebook, True, True, 0)

        self.status = Gtk.Label(label="Ready")
        self.status.set_xalign(0)
        self.status.set_margin_start(6)
        self.status.set_margin_end(6)
        self.status.set_margin_top(2)
        self.status.set_margin_bottom(2)
        vbox.pack_start(self.status, False, False, 0)

        # Keyboard shortcuts (basic accessibility/navigation)
        accel = Gtk.AccelGroup()
        self.add_accel_group(accel)

        def add_accel(key, cb, ctrl=True, shift=False):
            mod = Gdk.ModifierType.CONTROL_MASK if ctrl else 0
            if shift:
                mod |= Gdk.ModifierType.SHIFT_MASK
            accel.connect(Gdk.keyval_from_name(key), mod, Gtk.AccelFlags.VISIBLE, lambda *_: (cb(), True))

        add_accel('l', lambda: (self.url_entry.grab_focus(), self.url_entry.select_region(0, -1)))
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
        for i in range(self.notebook.get_n_pages()):
            page = self.notebook.get_nth_page(i)
            if getattr(page, "_pb_tab", None) is tab:
                self.notebook.remove_page(i)
                try:
                    self._tabs.remove(tab)
                except ValueError:
                    pass
                break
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
        add_item(m_view, "Page musique (radios)", lambda: self.open_url('pb://music'))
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
        m_settings = add_submenu(menu, "Paramètres")
        add_item(m_settings, "Niveau de protection (Standard/Strict/Off)", self._set_protection_level)
        add_item(m_settings, "Thème visuel...", self._choose_theme)
        add_item(m_settings, "Activer/Désactiver l'adblock", self._toggle_adblock)
        add_item(m_settings, "Activer/Désactiver HTTPS-only", self._toggle_https_only)
        add_item(m_settings, "Choisir le moteur de recherche", self._choose_search_engine)
        add_item(m_settings, "Choisir le résolveur DNS (DoH)", self._choose_dns_resolver)
        add_item(m_settings, "Nettoyer les données à la fermeture (on/off)", self._toggle_clean_on_exit)
        add_item(m_settings, "Identités / comptes (Nostr + I2P)...", self._show_identities_dialog)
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
        bookmarks = load_bookmarks(self.base_dir)
        cards = []
        for bm in bookmarks:
            title = html.escape(bm.title or bm.url)
            open_url = "pb://action/open?url=" + quote(bm.url, safe="")
            del_url = "pb://action/remove-bookmark?url=" + quote(bm.url, safe="")
            host = html.escape(domain_from_url(bm.url) or bm.url)
            cards.append(
                "<div class='card'>"
                f"<a class='open' href='{open_url}'>"
                f"<div class='title'>{title}</div>"
                f"<div class='host'>{host}</div>"
                "</a>"
                f"<div class='actions'><a class='del' href='{del_url}'>Remove</a></div>"
                "</div>"
            )
        cards_html = "\n".join(cards) if cards else "<p class='empty'>No favorites yet. Add one with the ★ button or the form below.</p>"
        return """<!doctype html>
<html>
<head>
<meta charset='utf-8'>
<meta name='viewport' content='width=device-width, initial-scale=1'>
<title>Private Browser Home</title>
""" + self._page_style() + """
</head>
<body>
  <div class='wrap'>
    <p class='links topnav'>
      <a href='pb://news'>Actualités (RSS)</a>
      <a href='pb://music'>Musique / Webradios</a>
      <a href='pb://about?lang=fr'>À propos (FR)</a>
      <a href='pb://about?lang=en'>About (EN)</a>
    </p>
    <h1>Private Browser</h1>
    <p class='sub'>Local home page. Private by default. No account. No telemetry.</p>

    <div class='box'>
      <h2>Favorites</h2>
      <div class='grid'>""" + cards_html + """</div>
    </div>
    <div class='box'>
      <h2>Add a favorite</h2>
      <form method='GET' action='pb://action/add-bookmark'>
        <label>Title (optional)</label>
        <input type='text' name='title' placeholder='Example'>
        <label>URL</label>
        <input type='text' name='url' placeholder='https://example.com'>
        <button type='submit'>Add favorite</button>
      </form>
      <p class='note'>Tip: use the ★ button in the toolbar to bookmark the current page.</p>
    </div>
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
<p class='links'><strong>Local pages:</strong> <a href='pb://home'>Home</a> <a href='pb://news'>News (RSS)</a> <a href='pb://music'>Music / Web radios</a></p>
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
<p class='links'><strong>Pages locales :</strong> <a href='pb://home'>Accueil</a> <a href='pb://news'>Actualités (RSS)</a> <a href='pb://music'>Musique / Webradios</a></p>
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

    def render_news_page(self, loading: bool = False, sections_html: str = "") -> str:
        feeds = load_feeds(self.base_dir)
        path = html.escape(str(feeds_path(self.base_dir)))

        if loading:
            body = "<div class='box'><p>Chargement des flux…</p><p class='note'>Les flux RSS sont récupérés à la demande.</p></div>"
        elif sections_html:
            body = sections_html
        else:
            rows = []
            for feed in feeds:
                name = html.escape(feed.get('name', '') or feed.get('url', ''))
                url = feed.get('url', '')
                esc_url = html.escape(url)
                remove = "pb://action/remove-feed?url=" + quote(url, safe='')
                rows.append(
                    "<div class='box'><h2>" + name + "</h2>"
                    "<p class='note'>" + esc_url + " <a class='del' href='" + remove + "'>[Supprimer]</a></p>"
                    "<p class='note'>Cliquez sur “Rafraîchir les actualités” pour charger les articles.</p></div>"
                )
            body = "\n".join(rows) if rows else "<div class='box'><p>Aucune source configurée.</p></div>"

        return """<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'><title>Actualités</title>
""" + self._page_style() + """
</head>
<body><div class='wrap'>
<p class='links topnav'><a href='pb://home'>Accueil</a><a href='pb://music'>Musique</a><a href='pb://about?lang=fr'>À propos</a></p>
<h1>Actualités</h1>
<p class='note'>Page locale. Les flux RSS sont chargés seulement à la demande. Fichier local : """ + path + """</p>
<p><a href='pb://news?refresh=1'><button>Rafraîchir les actualités</button></a></p>

""" + body + """

<div class='box'>
  <h2>Ajouter une source RSS</h2>
  <form method='GET' action='pb://action/add-feed'>
    <label>Nom (optionnel)</label>
    <input type='text' name='name' placeholder='Ex: FranceSoir'>
    <label>URL du flux RSS</label>
    <input type='text' name='url' placeholder='https://example.com/rss.xml'>
    <button type='submit'>Ajouter</button>
  </form>
</div>

</div></body></html>"""

    def load_news_async(self, tab):
        feeds = load_feeds(self.base_dir)

        def work():
            sections = []
            for feed in feeds:
                name = html.escape(feed.get('name', '') or feed.get('url', ''))
                url = feed.get('url', '')
                items_html = ""
                try:
                    items = fetch_feed(url, limit=7, timeout=6.0)
                    if items:
                        lis = []
                        for it in items:
                            t = html.escape(it.get('title', ''))
                            u = html.escape(it.get('url', ''))
                            lis.append(f"<li><a href='{u}'>{t}</a></li>")
                        items_html = "<ul>" + "".join(lis) + "</ul>"
                    else:
                        items_html = "<p class='note'>No items.</p>"
                except Exception as e:
                    items_html = f"<p class='note'>Could not load feed: {html.escape(str(e))}</p>"
                sections.append(f"<div class='box'><h2>{name}</h2><p class='note'>{html.escape(url)}</p>{items_html}</div>")
            body = "\n".join(sections) if sections else "<div class='box'><p>No feeds configured.</p></div>"
            GLib.idle_add(self._apply_news_html, tab, body)

        threading.Thread(target=work, daemon=True).start()

    def _apply_news_html(self, tab, sections_html):
        try:
            if tab and getattr(tab, 'uri', '').startswith('pb://news'):
                tab.webview.load_html(self.render_news_page(loading=False, sections_html=sections_html), None)
        except Exception:
            pass
        return False

    def render_music_page(self) -> str:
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
<p class='links topnav'><a href='pb://home'>Accueil</a><a href='pb://news'>Actualités</a><a href='pb://about?lang=fr'>À propos</a></p>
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
            self.open_url('pb://home')
            return
        if action == 'add-feed':
            feed_url = (qs.get('url', [''])[0] or '').strip()
            name = (qs.get('name', [''])[0] or '').strip() or feed_url
            if feed_url:
                if not feed_url.startswith(('http://', 'https://')):
                    feed_url = 'https://' + feed_url
                add_feed(self.base_dir, name, feed_url)
            self.open_url('pb://news')
            return
        if action == 'remove-feed':
            feed_url = (qs.get('url', [''])[0] or '').strip()
            if feed_url:
                remove_feed(self.base_dir, feed_url)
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
        style_combo = Gtk.ComboBoxText()
        for st in AVATAR_STYLES:
            style_combo.append(st, st)
        style_combo.set_active_id("lorelei")

        grid = Gtk.Grid(column_spacing=8, row_spacing=8)
        grid.attach(Gtk.Label(label="Nom"), 0, 0, 1, 1)
        grid.attach(name_entry, 1, 0, 1, 1)
        grid.attach(Gtk.Label(label="Rôle"), 0, 1, 1, 1)
        grid.attach(role_entry, 1, 1, 1, 1)
        grid.attach(Gtk.Label(label="Avatar (CC0/local)"), 0, 2, 1, 1)
        grid.attach(style_combo, 1, 2, 1, 1)
        box.pack_start(grid, False, False, 0)
        box.pack_start(Gtk.Label(label="Crée simultanément: identité Nostr locale + compte I2P local (enregistrement).\nAvatar généré localement (sans réseau)."), False, False, 0)
        dialog.show_all()
        resp = dialog.run()
        name = name_entry.get_text().strip()
        role = role_entry.get_text().strip()
        style = style_combo.get_active_id() or "lorelei"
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

        store = Gtk.ListStore(str, str, str, str, str, str)  # id, label, npub, i2p, avatar, active
        def refill():
            store.clear()
            active = get_active_identity(self.identity_store)
            for ident in self.identity_store.identities:
                store.append([
                    ident.id,
                    ident.label,
                    ident.npub,
                    (ident.i2p_destination[:24] + '...') if ident.i2p_destination else '',
                    ident.avatar_style,
                    '*' if (active and ident.id == active.id) else '',
                ])
        refill()
        tree = Gtk.TreeView(model=store)
        tree.set_headers_visible(True)
        for i, col_title in enumerate(["Actif", "Compte", "Nostr (npub)", "I2P destination", "Avatar"]):
            # map display columns
            src = [5,1,2,3,4][i]
            renderer = Gtk.CellRendererText()
            col = Gtk.TreeViewColumn(col_title, renderer, text=src)
            col.set_resizable(True)
            col.set_expand(i in (1,2,3))
            tree.append_column(col)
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
                    # cycle style
                    styles = AVATAR_STYLES
                    try:
                        idx = styles.index(ident.avatar_style)
                    except ValueError:
                        idx = -1
                    ident.avatar_style = styles[(idx + 1) % len(styles)]
                    try:
                        p = generate_avatar(self.base_dir, ident.id, f"{ident.name}|{ident.role}|{ident.npub}|{ident.i2p_destination}|{ident.avatar_style}", ident.avatar_style)
                        ident.avatar_path = str(p.relative_to(self.base_dir))
                    except Exception:
                        pass
                    upsert_identity(self.identity_store, ident)
                    save_identity_store(self.base_dir, self.identity_store)
                    refill()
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
        self.settings.blocked_count = 0
        for tab in self._tabs:
            tab.blocked_requests = 0
        self.update_status()
        self._message("Browsing data cleared", "Cookies, cache and site storage were cleared for the normal profile.")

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

    def _add_bookmark_current(self):
        tab = self.current_tab()
        if not tab or not tab.uri:
            return
        add_bookmark(self.base_dir, tab.title, tab.uri)
        self._message("Bookmark added", f"{tab.title}\n{tab.uri}\n\nSaved to:\n{bookmarks_path(self.base_dir)}")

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

    def _refresh_sidebar(self):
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
                self.tab_list.set_cursor(Gtk.TreePath(cur))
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

    def _on_tab_switched(self, *_args):
        self._refresh_sidebar()
        self.update_status()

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
