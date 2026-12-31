"""Page pb://downloads et suivi des téléchargements, partagés par les versions GTK et Qt.

L'interface fournit : _ui_confirm, _message, _announce, _dl_open_path, _dl_start_url, _dl_button_update,
et l'attribut DL_ASK_DEFAULT. Chaque téléchargement est suivi par dl_begin / dl_progress / dl_end.
"""
from __future__ import annotations

import html
import json
import time
from pathlib import Path

from gi.repository import GLib

from core import downloads as dlmod
from core.downloads import ACTIVE, CANCELLED, DONE, FAILED, DownloadStore, Item, human_size


def _t(lang, fr, en):
    return en if lang == 'en' else fr


class DownloadsMixin:
    DL_ASK_DEFAULT = False      # demander l'emplacement de chaque fichier (Windows : oui)

    def _downloads(self) -> DownloadStore:
        store = getattr(self, '_dl_store', None)
        if store is None:
            store = self._dl_store = dlmod.download_store_for(self.base_dir)
            self._dl_cancels = {}
            self._dl_push_pending = False
        return store

    def downloads_ask(self) -> bool:
        v = getattr(self.settings, 'downloads_ask', None)
        return self.DL_ASK_DEFAULT if v is None else bool(v)

    # --- suivi (toujours sur le fil de l'interface) ---
    def dl_begin(self, url: str, path, cancel, private: bool = False, total: int = 0) -> Item:
        store = self._downloads()
        it = store.add(url, path, private=private, total=total)
        self._dl_cancels[it.id] = cancel
        self._announce('⬇ ' + it.name)
        self._dl_refresh_pages()
        return it

    def dl_progress(self, it: Item, received: int, total: int = 0) -> None:
        it.received = max(0, int(received or 0))
        if total and total > 0:
            it.total = int(total)
        if not self._dl_push_pending:       # au plus ~3 mises à jour par seconde, la dernière toujours affichée
            self._dl_push_pending = True
            GLib.timeout_add(300, self._dl_push_later)

    def _dl_push_later(self) -> bool:
        self._dl_push_pending = False
        self._dl_push()
        return False

    def dl_end(self, it: Item, state: str, error: str = '') -> None:
        if it.state != ACTIVE:
            return
        self._downloads().finish(it, state, error)
        self._dl_cancels.pop(it.id, None)
        added = state == DONE and self.books_on_download(it.path, it.private)     # EPUB : prêt à lire
        lang = self._effective_lang()
        added or self._announce({DONE: '✓ ' + _t(lang, 'Téléchargé : ', 'Downloaded: '),
                        CANCELLED: '✕ ' + _t(lang, 'Téléchargement annulé : ', 'Download cancelled: ')}.get(
                            state, '✕ ' + _t(lang, 'Échec du téléchargement : ', 'Download failed: ')) + it.name)
        self._dl_refresh_pages()

    def _dl_tabs(self):
        return [t for t in list(getattr(self, '_tabs', []))
                if str(getattr(t, '_internal_uri', '') or '').startswith('pb://downloads')]

    def _dl_status_text(self, it: Item, lang: str) -> str:
        tr = lambda fr, en: _t(lang, fr, en)  # noqa: E731
        if it.state == ACTIVE:
            s = human_size(it.received, lang)
            if it.total > 0:
                s += tr(' sur ', ' of ') + human_size(it.total, lang)
            if it.percent is not None:
                s = f'{it.percent} % — ' + s
            speed = it.speed
            if speed > 0:
                s += f' — {human_size(int(speed), lang)}/s'
                if it.total > it.received:
                    left = int((it.total - it.received) / speed)
                    s += ' — ' + (f'{left} s' if left < 60 else f'{left // 60} min' if left < 3600
                                  else f'{left // 3600} h {left % 3600 // 60:02d}') + tr(' restantes', ' left')
            return s
        when = time.strftime('%d/%m/%Y %H:%M', time.localtime(it.ended or it.started))
        if it.state == DONE:
            gone = '' if Path(it.path).exists() else tr(' — fichier déplacé ou supprimé', ' — file moved or deleted')
            return f'{human_size(it.total, lang)} — {when}{gone}'
        if it.state == CANCELLED:
            return tr('Annulé', 'Cancelled') + ' — ' + when
        err = tr('navigateur fermé pendant le téléchargement', 'browser closed during the download') \
            if it.error == 'interrupted' else it.error
        return tr('Échec', 'Failed') + (f' ({err})' if err else '') + ' — ' + when

    # --- bouton ⬇ : un petit cercle tourne tant qu'un enregistrement est en cours ---
    def _dl_wait(self, n: int) -> None:
        """+1 au début, -1 à la fin d'un enregistrement fait hors du moteur web (yt-dlp)."""
        self._dl_waiting = max(0, getattr(self, '_dl_waiting', 0) + n)
        self._dl_button_update(self._downloads().active())

    def _dl_animated(self) -> bool:
        return True

    def _dl_button_text(self, active) -> str:
        if not active and not getattr(self, '_dl_waiting', 0):
            return '⬇'
        if self._dl_animated() and not getattr(self, '_dl_timer', 0):
            self._dl_timer = GLib.timeout_add(250, self._dl_turn)
        known = [x.percent for x in active if x.percent is not None]
        n = len(active) + getattr(self, '_dl_waiting', 0)
        mark = '◐◓◑◒'[getattr(self, '_dl_step', 0) % 4] if self._dl_animated() else '…'
        return f'⬇ {mark}' + (f' {min(known)} %' if known else f' {n}' if n > 1 else '')

    def _dl_turn(self) -> bool:
        active = self._downloads().active()
        go = bool(active or getattr(self, '_dl_waiting', 0))
        self._dl_step = getattr(self, '_dl_step', 0) + 1 if go else 0
        if not go:
            self._dl_timer = 0
        self._dl_button_update(active)
        return go

    def _dl_push(self) -> None:
        """Met à jour les barres de progression sans recharger la page."""
        active = self._downloads().active()
        try:
            self._dl_button_update(active)
        except Exception:
            pass
        tabs = self._dl_tabs()
        if not tabs:
            return
        lang = self._effective_lang()
        rows = [{'id': x.id, 'p': x.percent, 's': self._dl_status_text(x, lang)} for x in active]
        js = f'window.__pbDl && window.__pbDl({json.dumps(rows)});'
        for t in tabs:
            try:
                t.webview.run_javascript(js, None, None, None)
            except Exception:
                pass

    def _dl_refresh_pages(self) -> None:
        """Début ou fin d'un téléchargement : la liste change, la page est refaite."""
        try:
            self._dl_button_update(self._downloads().active())
        except Exception:
            pass
        for t in self._dl_tabs():
            try:
                t.load('pb://downloads')
            except Exception:
                pass

    def downloads_clear_history(self) -> None:
        try:
            self._downloads().clear()
            self._dl_refresh_pages()
        except Exception:
            pass

    def downloads_confirm_quit(self) -> bool:
        """Vrai si l'on peut fermer le navigateur."""
        if not self.text_confirm_quit():
            return False
        n = len(self._downloads().active())
        if not n:
            return True
        lang = self._effective_lang()
        return self._ui_confirm(_t(lang, 'Quitter maintenant ?', 'Quit now?'),
                                _t(lang, f'{n} téléchargement(s) en cours seront interrompus.',
                                   f'{n} download(s) in progress will be interrupted.'))

    # --- actions pb://action/dl-* ---
    def handle_downloads_action(self, action: str, qs: dict) -> bool:
        if not action.startswith('dl-'):
            return False
        lang = self._effective_lang()
        store = self._downloads()
        it = store.get((qs.get('id', [''])[0] or ''))
        if action == 'dl-cancel' and it and it.state == ACTIVE:
            cancel = self._dl_cancels.get(it.id)
            self.dl_end(it, CANCELLED)
            if cancel:
                cancel()
            return True
        if action == 'dl-read' and it and it.state == DONE:
            (self.books_open_file if it.path.lower().endswith('.epub') else self.text_open_file)(it.path)
            return True
        if action in ('dl-open', 'dl-folder') and it and it.state == DONE:
            p = Path(it.path)
            target = p if action == 'dl-open' else p.parent
            if not target.exists():
                self._message(_t(lang, 'Téléchargements', 'Downloads'),
                              _t(lang, 'Ce fichier a été déplacé ou supprimé.', 'This file was moved or deleted.'))
            elif action == 'dl-folder' or p.suffix.lower() not in dlmod.RISKY_SUFFIXES or self._ui_confirm(
                    _t(lang, 'Ouvrir ce fichier ?', 'Open this file?'),
                    _t(lang, f'{p.name} peut lancer un programme sur votre ordinateur. '
                       'Ouvrez-le seulement si vous faites confiance au site d’où il vient.',
                       f'{p.name} can run a program on your computer. Open it only if you trust the site it came from.')):
                try:
                    self._dl_open_path(target)
                except Exception as exc:
                    self._message(_t(lang, 'Ouverture impossible', 'Cannot open'), str(exc))
            return True
        if action == 'dl-retry' and it and it.state in (FAILED, CANCELLED) and not it.private \
                and it.url.startswith(('http://', 'https://')):
            store.remove(it.id)
            self._dl_start_url(it.url)
        elif action == 'dl-remove' and it:
            store.remove(it.id)
        elif action == 'dl-clear':
            store.clear()
        elif action == 'dl-ask':
            self.settings.downloads_ask = not self.downloads_ask()
            self._save_settings_quiet()
        self._dl_refresh_pages()
        return True

    # --- page ---
    def render_downloads_page(self, lang: str = 'fr', query=None) -> str:
        lang = 'en' if lang == 'en' else 'fr'
        tr = lambda fr, en: _t(lang, fr, en)  # noqa: E731
        e = html.escape
        store = self._downloads()

        def btn(action, it, label, cls=''):
            return (f"<a class='btn sm {cls}' href='pb://action/{action}?id={it.id}' "
                    f"aria-label='{e(label + ' : ' + it.name, quote=True)}'>{e(label)}</a>")

        def row(it: Item) -> str:
            source = ''
            if it.url.startswith(('http://', 'https://')):
                from urllib.parse import urlsplit
                source = urlsplit(it.url).hostname or ''
            private = f" <span class='tag'>{e(tr('privé, non conservé', 'private, not kept'))}</span>" if it.private else ''
            bar = ''
            if it.state == ACTIVE:
                val = '' if it.percent is None else f" value='{it.percent}'"
                bar = f"<progress id='p-{it.id}' max='100'{val} aria-label='{e(it.name, quote=True)}'></progress>"
                buttons = btn('dl-cancel', it, tr('Annuler', 'Cancel'), 'danger')
            else:
                buttons = ''
                if it.state == DONE and Path(it.path).exists():
                    if it.path.lower().endswith(('.epub', '.txt', '.md', '.log')):
                        buttons = btn('dl-read', it, tr('Lire', 'Read')) + ' '
                    buttons += btn('dl-open', it, tr('Ouvrir', 'Open')) + ' ' + btn('dl-folder', it, tr('Dossier', 'Folder')) + ' '
                elif it.state != DONE and source and not it.private:
                    buttons = btn('dl-retry', it, tr('Réessayer', 'Retry')) + ' '
                buttons += btn('dl-remove', it, tr('Retirer', 'Remove'))
            cls = 'bad' if it.state == FAILED else 'muted'
            return (f"<li><div class='info'><strong>{e(it.name)}</strong>{private}{bar}"
                    f"<div class='{cls} small' id='s-{it.id}'>{e(self._dl_status_text(it, lang))}</div>"
                    + (f"<div class='muted small'>{e(source)}</div>" if source else '')
                    + f"</div><div class='act'>{buttons}</div></li>")

        active = store.active()
        past = [x for x in store.items if x.state != ACTIVE]
        active_html = f"<ul class='dl'>{''.join(map(row, active))}</ul>" if active else \
            f"<p class='muted'>{e(tr('Aucun téléchargement en cours.', 'No downloads in progress.'))}</p>"
        past_html = f"<ul class='dl'>{''.join(map(row, past))}</ul>" if past else \
            f"<p class='muted'>{e(tr('Aucun ancien téléchargement.', 'No past downloads.'))}</p>"
        clear = (f"<p><a class='btn' href='pb://action/dl-clear'>{e(tr('Vider l’historique', 'Clear history'))}</a> "
                 f"<span class='muted small'>{e(tr('Les fichiers restent sur votre ordinateur.', 'Files stay on your computer.'))}</span></p>"
                 ) if past else ''
        ask = self.downloads_ask()
        title = tr('Téléchargements', 'Downloads')
        return f"""<!doctype html>
<html lang="{lang}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{e(title)}</title>
  {self._page_style()}
  <style>
    body{{margin:0;font-family:sans-serif;background:var(--bg);color:var(--text)}}
    .wrap{{max-width:980px;margin:0 auto;padding:24px}}
    .card{{background:var(--surface);border:1px solid var(--border);border-radius:16px;padding:20px;margin-bottom:14px}}
    h1{{margin:0 0 8px;font-size:28px}} h2{{margin:0 0 10px;font-size:18px}}
    .muted{{color:var(--muted)}} .small{{font-size:13px;line-height:1.5}} .bad{{color:#b91c1c}}
    .btn{{display:inline-block;padding:9px 13px;border-radius:10px;border:1px solid var(--border);background:var(--surface2);color:var(--text);text-decoration:none;font-weight:600;font-size:14px}}
    .btn.sm{{padding:5px 10px;font-size:13px}}
    .tag{{font-size:12px;border:1px solid var(--border);border-radius:8px;padding:1px 6px}}
    ul.dl{{list-style:none;margin:0;padding:0}}
    ul.dl li{{display:flex;gap:14px;align-items:center;flex-wrap:wrap;padding:12px 0;border-top:1px solid var(--border)}}
    ul.dl li:first-child{{border-top:0}}
    .info{{flex:1;min-width:240px;overflow-wrap:anywhere}} .act{{white-space:nowrap}}
    progress{{display:block;width:100%;height:12px;margin:7px 0}}
  </style>
</head>
<body><div class="wrap">
  {self._local_nav(lang)}
  <div class="card">
    <h1>⬇ {e(title)}</h1>
    <p>{e(tr('Choisir l’emplacement de chaque fichier :', 'Ask where to save each file:'))}
      <strong>{e(tr('oui', 'yes') if ask else tr('non, dossier Téléchargements', 'no, Downloads folder'))}</strong>
      <a class="btn sm" href="pb://action/dl-ask">{e(tr('Changer', 'Change'))}</a></p>
  </div>
  <div class="card"><h2>{e(tr('En cours', 'In progress'))}</h2>{active_html}</div>
  <div class="card"><h2>{e(tr('Historique', 'History'))}</h2>{past_html}{clear}</div>
  {self._local_footer(lang)}
</div>
<script>
window.__pbDl = function(rows) {{
  rows.forEach(function(r) {{
    var p = document.getElementById('p-' + r.id), s = document.getElementById('s-' + r.id);
    if (p && r.p !== null) p.value = r.p;
    if (s) s.textContent = r.s;
  }});
}};
</script>
</body></html>"""
