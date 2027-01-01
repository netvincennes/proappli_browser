"""Mises à jour dans l'interface : bandeau de pb://home, page pb://update, actions update-*.

Partagé par la version Linux (GTK) et la version Qt (Windows). La logique réseau et la
vérification de signature sont dans core/updates.py.
"""
from __future__ import annotations

from core.i18n import L
import html
import json
import os
import tempfile
import threading
from pathlib import Path

from gi.repository import GLib, Gtk

from core.i18n import pick as _t
from core import __version__, updates


# L'application s'installe elle-même et redémarre ; ailleurs, l'installeur de paquets du système s'en charge.
AUTO = ('windows-qt', 'macos-apple-silicon', 'macos-intel')


def _size(n: int) -> str:
    return f'{n / 1048576:.0f} Mo' if n >= 1048576 else f'{max(1, n // 1024)} Ko'


def _downloads_dir() -> Path:
    try:
        d = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD)
        if d and Path(d).is_dir():
            return Path(d)
    except Exception:
        pass
    for name in (L('Téléchargements'), 'Downloads'):
        if (Path.home() / name).is_dir():
            return Path.home() / name
    return Path.home()


class UpdatesMixin:
    """À mélanger à PrivateBrowser. Utilise settings.update_check : ask | on | off."""

    _update_info = None
    _update_job: dict | None = None
    _update_lock = threading.Lock()

    # --- vérification ---------------------------------------------------------------------------
    def start_update_check(self, delay: int = 8) -> None:
        """Vérification discrète au démarrage (au plus une fois par jour, si acceptée)."""
        try:
            self._update_info = updates.info_from_state(updates.load_state(self.base_dir))
            if self._update_info and not updates.is_newer(self._update_info.version):
                self._update_info = None
        except Exception:
            self._update_info = None
        if getattr(self.settings, 'update_check', 'ask') != 'on':
            return
        GLib.timeout_add_seconds(delay, lambda: (self._update_check_async(False), False)[1])

    def _update_check_async(self, force: bool) -> None:
        def work():
            err = ''
            try:
                info = updates.check(self.base_dir, force=force)
            except updates.UpdateError as exc:
                info, err = None, str(exc)
            except Exception as exc:  # pragma: no cover
                info, err = None, repr(exc)
            GLib.idle_add(self._update_checked, info, err, force)
        threading.Thread(target=work, daemon=True, name='pb-update-check').start()

    def _update_checked(self, info, err: str, force: bool):
        self._update_info = info
        if force:
            self._update_job = {'state': 'error', 'msg': err} if err else None
            self._update_reload_pages()
        elif info:
            self._update_reload_pages(home_too=False)
        return False

    def _update_tabs(self, uris=('pb://update',)):
        for tab in list(getattr(self, '_tabs', []) or []):
            if str(getattr(tab, '_internal_uri', '') or '').split('?')[0] in uris:
                yield tab

    def _update_reload_pages(self, home_too: bool = False) -> None:
        for tab in self._update_tabs(('pb://update', 'pb://home') if home_too else ('pb://update',)):
            try:
                tab.load(tab._internal_uri)
            except Exception:
                pass

    # --- bandeau de l'accueil -------------------------------------------------------------------
    def update_banner_html(self, lang: str = 'fr') -> str:
        e = html.escape
        mode = getattr(self.settings, 'update_check', 'ask')
        style = ("<style>.pbu-btn{display:inline-block;padding:8px 13px;border-radius:10px;border:1px solid #cfd6e4;background:#f8fafc;color:#1f2937;text-decoration:none;font-weight:600;font-size:14px;margin:2px 4px 2px 0}.pbu-btn.primary{background:#2563eb;border-color:#2563eb;color:#fff}.pbu-btn[aria-current]{background:#2563eb;border-color:#2563eb;color:#fff}</style>"
                 "<div style='margin:0 0 14px;padding:12px 14px;border-radius:12px;"
                 "border:1px solid rgba(120,160,255,.45);background:rgba(120,160,255,.12)'>")
        if mode == 'ask':
            return (style + e(_t(lang, 'Prévenir quand une nouvelle version de Private Browser est disponible ?',
                                 'Tell you when a new version of Private Browser is available?'))
                    + "<div style='margin-top:6px;font-size:.92em;opacity:.85'>"
                    + e(_t(lang, 'Une fois par jour au plus, une requête anonyme vers proappli.com '
                                 '(aucun identifiant envoyé). Modifiable dans pb://update.',
                           'At most once a day, an anonymous request to proappli.com (no identifier sent). '
                           'Change it in pb://update.'))
                    + "</div><div style='margin-top:8px'>"
                    + f"<a class='pbu-btn' href='pb://action/update-pref?v=on'>{e(_t(lang, 'Oui', 'Yes'))}</a> "
                    + f"<a class='pbu-btn' href='pb://action/update-pref?v=off'>{e(_t(lang, 'Non merci', 'No thanks'))}</a>"
                    + "</div></div>")
        info = self._update_info
        if mode == 'on' and info and info.version != getattr(self.settings, 'update_dismissed', ''):
            return (style + '⬆ ' + e(_t(lang, f'Private Browser {info.version} est disponible '
                                              f'(vous avez la {__version__}).',
                                        f'Private Browser {info.version} is available (you have {__version__}).'))
                    + " <a class='pbu-btn' href='pb://update'>" + e(_t(lang, 'Voir et mettre à jour', 'See and update'))
                    + "</a> <a class='pbu-btn' href='pb://action/update-dismiss?v=" + e(info.version, quote=True) + "'>"
                    + e(_t(lang, 'Plus tard', 'Later')) + '</a></div>')
        return ''

    # --- page pb://update -----------------------------------------------------------------------
    def render_update_page(self, lang: str = 'fr', query=None) -> str:
        e = html.escape
        tr = lambda fr, en: _t(lang, fr, en)  # noqa: E731
        mode = getattr(self.settings, 'update_check', 'ask')
        kind = updates.install_kind()
        info = self._update_info
        job = self._update_job or {}
        st = updates.load_state(self.base_dir)
        last = st.get('last_check')
        import time as _time
        last_txt = _time.strftime('%d/%m/%Y %H:%M', _time.localtime(float(last))) if last else tr('jamais', 'never')

        body = []
        if job.get('state') == 'error':
            body.append(f"<p class='err'>⚠ {e(job.get('msg') or '')}</p>")
        if info:
            f = info.files.get(kind)
            notes = info.notes(lang)
            body.append(f"<h2>⬆ {e(tr('Nouvelle version', 'New version'))} {e(info.version)}"
                        + (f" <small>({e(info.date)})</small>" if info.date else '') + '</h2>')
            if notes:
                body.append("<div class='notes'>" + e(notes).replace('\n', '<br>') + '</div>')
            if job.get('state') == 'downloading':
                done, total = job.get('done', 0), job.get('total', 0)
                pct = int(100 * done / total) if total else 0
                body.append(f"<p>{e(tr('Téléchargement…', 'Downloading…'))} <span id='pbu-prog'>{pct} %</span></p>"
                            f"<progress id='pbu-bar' max='100' value='{pct}'></progress> "
                            f"<a class='pbu-btn' href='pb://action/update-cancel'>{e(tr('Annuler', 'Cancel'))}</a>")
            elif job.get('state') == 'preparing':
                body.append(f"<p>{e(tr('Vérification et préparation… Private Browser va redémarrer.', 'Checking and preparing… Private Browser will restart.'))}</p><progress></progress>")
            elif job.get('state') == 'ready':
                path = job.get('path', '')
                if kind in AUTO:
                    body.append(f"<p>✓ {e(tr('Téléchargé et vérifié (signature et somme SHA-256).', 'Downloaded and verified (signature and SHA-256).'))}</p>"
                                f"<p>{e(tr('Private Browser va se fermer, s’installer puis se relancer (quelques secondes). Vos onglets ne seront pas rouverts.', 'Private Browser will close, install and restart (a few seconds). Your tabs will not be reopened.'))}</p>"
                                f"<a class='pbu-btn primary' href='pb://action/update-install'>{e(tr('Installer et redémarrer', 'Install and restart'))}</a>")
                else:
                    body.append(f"<p>✓ {e(tr('Téléchargé et vérifié :', 'Downloaded and verified:'))} <code>{e(path)}</code></p>"
                                f"<p>{e(tr('Ouvrez le fichier : l’installeur de paquets du système fait la mise à jour (mot de passe administrateur demandé), puis relancez Private Browser.', 'Open the file: the system package installer does the update (administrator password asked), then restart Private Browser.'))}</p>"
                                f"<a class='pbu-btn primary' href='pb://action/update-open'>{e(tr('Ouvrir l’installeur', 'Open the installer'))}</a>")
            elif kind == 'dev':
                body.append(f"<p>{e(tr('Copie de développement : mettez-la à jour avec', 'Development copy: update it with'))} <code>git pull</code>.</p>")
            elif f:
                body.append(f"<a class='pbu-btn primary' href='pb://action/update-download'>"
                            f"{e(tr('Mettre à jour', 'Update'))} ({_size(f.size)})</a>")
            else:
                link = info.page or 'https://proappli.com'
                body.append(f"<p>{e(tr('Pas de mise à jour automatique pour ce système :', 'No automatic update for this system:'))} "
                            f"<a href='{e(link, quote=True)}' target='_blank' rel='noopener'>{e(tr('page de téléchargement', 'download page'))}</a>.</p>")
        elif st.get('last_error') and job.get('state') != 'error':
            body.append(f"<p class='err'>⚠ {e(st['last_error'])}</p>"
                        f"<p>{e(tr('La dernière vérification a échoué : on ne peut pas dire si vous avez la dernière version.', 'The last check failed: it is not known whether you have the latest version.'))}</p>")
        elif mode == 'on' or job.get('checked'):
            body.append(f"<p>✓ {e(tr('Vous avez la dernière version.', 'You have the latest version.'))}</p>")

        def opt(v, label):
            cur = " aria-current='true'" if mode == v else ''
            return f"<a class='pbu-btn' href='pb://action/update-pref?v={v}&from=update'{cur}>{e(label)}</a>"
        return f"""<!doctype html>
<html lang="{lang}"><head><meta charset="utf-8"><meta name='viewport' content='width=device-width, initial-scale=1'>
<title>{e(tr('Mises à jour', 'Updates'))}</title>
{self._page_style()}
<style>
 .notes{{padding:10px 12px;border-radius:10px;background:rgba(127,127,127,.12);margin:8px 0 14px}}
 .err{{color:#e66}} progress{{width:min(420px,70%);vertical-align:middle}}
 .muted{{opacity:.75}}
 .pbu-btn{{display:inline-block;padding:8px 13px;border-radius:10px;border:1px solid #cfd6e4;background:#f8fafc;color:#1f2937;text-decoration:none;font-weight:600;font-size:14px;margin:2px 4px 2px 0}}.pbu-btn.primary{{background:#2563eb;border-color:#2563eb;color:#fff}}.pbu-btn[aria-current]{{background:#2563eb;border-color:#2563eb;color:#fff}}
</style></head><body><div class='wrap'>
{self._local_nav(lang)}
<h1>{e(tr('Mises à jour', 'Updates'))}</h1>
<div class='box'>
 <p>{e(tr('Version installée :', 'Installed version:'))} <b>{e(__version__)}</b>
  <span class='muted'>· {e({'windows-qt': 'Windows', 'macos-apple-silicon': 'macOS (Apple Silicon)', 'macos-intel': 'macOS (Intel)', 'deb': 'Linux (.deb)', 'rpm': 'Linux (.rpm)', 'flatpak': 'Linux (Flatpak)', 'dev': tr('copie de développement', 'development copy')}.get(kind, kind))}
  · {e(tr('dernière vérification :', 'last check:'))} {e(last_txt)}</span></p>
 {''.join(body)}
 <p style='margin-top:14px'><a class='pbu-btn' href='pb://action/update-check'>{e(tr('Vérifier maintenant', 'Check now'))}</a></p>
</div>
<div class='box'>
 <h2>{e(tr('Vérification automatique', 'Automatic check'))}</h2>
 <p class='muted'>{e(tr('Au plus une fois par jour, Private Browser lit un petit fichier sur proappli.com, sans identifiant ni cookie. Les mises à jour sont signées : une version qui ne vient pas de l’éditeur est refusée.', 'At most once a day, Private Browser reads a small file on proappli.com, without identifier or cookie. Updates are signed: a version that does not come from the publisher is refused.'))}</p>
 {opt('on', tr('Activée', 'On'))} {opt('off', tr('Désactivée', 'Off'))}
</div>
</div></body></html>"""

    # --- actions --------------------------------------------------------------------------------
    def handle_update_action(self, action: str, qs: dict) -> bool:
        if not action.startswith('update-'):
            return False
        q = lambda k: (qs.get(k, [''])[0] or '')  # noqa: E731
        if action == 'update-pref':
            v = q('v')
            if v in ('on', 'off'):
                self.settings.update_check = v
                self._save_settings_quiet()
                if v == 'on':
                    self._update_check_async(True)
            self.open_url('pb://update' if q('from') == 'update' or v == 'on' else 'pb://home')
            return True
        if action == 'update-dismiss':
            self.settings.update_dismissed = q('v')[:40]
            self._save_settings_quiet()
            self.open_url('pb://home')
            return True
        if action == 'update-check':
            self._update_job = {'checked': True}
            self._update_check_async(True)
            self.open_url('pb://update')
            return True
        if action == 'update-download':
            self._update_start_download()
            self.open_url('pb://update')
            return True
        if action == 'update-cancel':
            if self._update_job:
                self._update_job['cancel'] = True
            self.open_url('pb://update')
            return True
        if action == 'update-open':
            path = Path((self._update_job or {}).get('path', ''))
            if path.is_file():
                Gtk.show_uri_on_window(self, path.as_uri(), GLib.get_current_time())
            self.open_url('pb://update')
            return True
        if action == 'update-install':
            if updates.install_kind().startswith('macos'):
                self._update_install_mac()
            else:
                self._update_install_windows()
            return True
        self.open_url('pb://update')
        return True

    def _update_start_download(self) -> None:
        info = self._update_info
        kind = updates.install_kind()
        if not info or kind not in info.files:
            return
        with self._update_lock:
            if (self._update_job or {}).get('state') == 'downloading':
                return
            f = info.files[kind]
            name = Path(f.url.split('?')[0]).name or f'private-browser-{info.version}'
            if kind in AUTO:
                dest = Path(tempfile.gettempdir()) / 'PrivateBrowser-update' / name
            else:
                dest = _downloads_dir() / name
            job = {'state': 'downloading', 'done': 0, 'total': f.size, 'version': info.version}
            self._update_job = job

        def progress(done, total):
            job['done'], job['total'] = done, total
            if not job.get('push'):
                job['push'] = True
                GLib.idle_add(self._update_push_progress, job)

        def work():
            try:
                path = updates.download(f, dest, progress, lambda: bool(job.get('cancel')))
                job.update(state='ready', path=str(path))
            except updates.UpdateError as exc:
                job.update(state='error', msg=str(exc))
            except Exception as exc:  # pragma: no cover
                job.update(state='error', msg=repr(exc))
            GLib.idle_add(lambda: (self._update_reload_pages(), False)[1])
        threading.Thread(target=work, daemon=True, name='pb-update-download').start()

    def _update_push_progress(self, job):
        job['push'] = False
        if job.get('state') != 'downloading':
            return False
        total = job.get('total') or 0
        pct = int(100 * job.get('done', 0) / total) if total else 0
        js = ("(function(){var b=document.getElementById('pbu-bar'),p=document.getElementById('pbu-prog');"
              f"if(b)b.value={pct};if(p)p.textContent={json.dumps(f'{pct} %')};}})();")
        for tab in self._update_tabs():
            try:
                tab.webview.run_javascript(js, None, None, None)
            except Exception:
                pass
        return False

    def _update_install_mac(self) -> None:
        """Prépare la nouvelle application à côté de l'ancienne ; l'échange se fait une fois le navigateur fermé."""
        from core import macos
        job, info = self._update_job or {}, self._update_info
        path = Path(job.get('path', ''))
        f = info.files.get(updates.install_kind()) if info else None
        if job.get('state') != 'ready' or not f:
            self.open_url('pb://update')
            return
        job['state'] = 'preparing'

        def work():
            try:
                if not path.is_file() or updates.sha256_file(path) != f.sha256:
                    raise updates.UpdateError(L('Le fichier a changé depuis le téléchargement : installation annulée.'))
                new = macos.stage_update(path, info.version)
            except Exception as exc:
                msg = str(exc) if isinstance(exc, updates.UpdateError) else L(f'La mise à jour n’a pas pu être préparée ({exc!r}).')
                job.update(state='error', msg=msg)
                GLib.idle_add(lambda: (self._update_reload_pages(), False)[1])
                return

            def leave():
                macos.swap_after_exit(new, path)
                job['state'] = 'ready'          # si l'utilisateur annule la fermeture
                self._quit()
                return False
            GLib.idle_add(leave)
        threading.Thread(target=work, daemon=True, name='pb-update-prepare').start()
        self.open_url('pb://update')

    def _update_install_windows(self) -> None:
        job = self._update_job or {}
        info = self._update_info
        path = Path(job.get('path', ''))
        if job.get('state') != 'ready' or updates.install_kind() != 'windows-qt' or not info:
            self.open_url('pb://update')
            return
        f = info.files.get('windows-qt')
        # Nouvelle vérification juste avant le lancement (le fichier est dans le dossier temporaire).
        if not f or not path.is_file() or updates.sha256_file(path) != f.sha256:
            self._update_job = {'state': 'error', 'msg': L('Le fichier a changé depuis le téléchargement : '
                                                         'installation annulée.')}
            self.open_url('pb://update')
            return
        try:
            updates.launch_windows_installer(path)
        except Exception as exc:
            self._update_job = {'state': 'error', 'msg': L(f"L'installeur n'a pas pu être lancé ({exc}).")}
            self.open_url('pb://update')
            return
        self._quit()
