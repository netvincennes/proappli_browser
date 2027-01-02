"""Échanger son adresse Nostr aussi simplement qu'un numéro de téléphone, et page pb://import (favoris et mots de passe des autres navigateurs).

Partagé par les versions GTK et Qt."""
from __future__ import annotations

import re
import threading
from pathlib import Path
from urllib.parse import quote

from core import bookmarks as BM, browser_import as BI
from ui_linux.books_ui import esc

SHARE_CSS = """
.adr{display:flex;gap:16px;flex-wrap:wrap;align-items:flex-start;padding:12px 0;border-top:1px solid var(--border)}.adr:first-of-type{border-top:0}
.adr img.qr{width:170px;height:170px;background:#fff;padding:6px;border-radius:12px;border:1px solid var(--border);image-rendering:pixelated}
.adr .in{flex:1;min-width:240px}.adr code{display:block;word-break:break-all;user-select:all;padding:8px;border-radius:8px;background:var(--surface2);margin:6px 0}
.adr .who{display:flex;gap:12px;align-items:center;margin-bottom:8px}
.adr .acts{display:flex;gap:8px;flex-wrap:wrap;margin:8px 0}.adr form{display:flex;gap:8px;flex-wrap:wrap;align-items:end}
.adr input[type=text]{padding:8px 10px;border-radius:10px;border:1px solid var(--border);background:var(--bg);color:var(--text);font:inherit}
"""


class ShareMixin:
    # --- mon adresse ----------------------------------------------------------------------------
    def _share_text(self, npub: str) -> str:
        return self._tf(f'Bonjour, voici mon adresse pour m’écrire en privé avec Private Browser :\n\n{npub}\n\nCopiez ce message, puis dans Private Browser ouvrez « Contacts » et choisissez « Coller une adresse ».\n'
                        'Pour installer Private Browser : https://proappli.com',
                        f'Hello, here is my address to write to me privately with Private Browser:\n\n{npub}\n\nCopy this message, then in Private Browser open “Contacts” and choose “Paste an address”.\n'
                        'To install Private Browser: https://proappli.com')

    def share_buttons(self, npub: str, cls: str = 'mini-btn', back: str = 'contacts') -> str:
        tr, n = self._tf, quote(npub) + '&back=' + back
        return (f"<div class='acts' style='display:flex;gap:8px;flex-wrap:wrap;margin:8px 0'><a class='{cls}' href='pb://action/adr-copy?n={n}'>{esc(tr('Copier l’adresse', 'Copy the address'))}</a>"
                f"<a class='{cls}' href='pb://action/adr-text?n={n}'>{esc(tr('Copier un message tout prêt', 'Copy a ready-made message'))}</a>"
                f"<a class='{cls}' href='pb://action/adr-mail?n={n}'>{esc(tr('Envoyer par e-mail', 'Send by e-mail'))}</a></div>")

    def my_addresses_html(self) -> str:
        """Mes comptes Nostr, avec leur nom, leur adresse et leur QR code. Jamais la clé privée."""
        from core.nostr import _is_real_npub
        from core.nostr_nip import pubhex_from_npub
        tr, rows = self._tf, []
        for x in self.identity_store.identities:
            if not _is_real_npub(x.npub):
                continue
            used = f" <span class='note'>({esc(tr('compte utilisé', 'account in use'))})</span>" if x.id == self.identity_store.active_id else ''
            rows.append(f"<div class='adr'><img class='qr' src='{self._nostr_qr_data_uri('nostr:' + x.npub)}' alt='{esc(tr('QR code de', 'QR code of'))} {esc(x.name or tr('ce compte', 'this account'))}'><div class='in'>"
                        f"<div class='who'>{self._nostr_avatar_html(pubhex_from_npub(x.npub) or x.npub, 88)}<div><strong>{esc(x.name or tr('Sans nom', 'No name'))}</strong>{used}</div></div><code>{esc(x.npub)}</code>{self.share_buttons(x.npub)}"
                        f"<form action='pb://action/adr-name' method='get'><input type='hidden' name='id' value='{esc(x.id)}'><label>{esc(tr('Nom ou pseudo (facultatif)', 'Name or nickname (optional)'))}<br>"
                        f"<input type='text' name='name' maxlength='60' value='{esc(x.name)}'></label><button class='mini-btn' type='submit'>{esc(tr('Enregistrer', 'Save'))}</button></form></div></div>")
        if not rows:
            rows.append(f"<p>{esc(tr('Vous n’avez pas encore de compte. Créez-en un avec votre avatar, en haut à droite.', 'You have no account yet. Create one from your avatar, at the top right.'))}</p>")
        return (f"<style>{SHARE_CSS}</style><div class='box'><h2>{esc(tr('Mes adresses', 'My addresses'))}</h2>"
                f"<p class='note'>{esc(tr('Donnez votre adresse aux personnes qui veulent vous écrire : elles peuvent scanner le QR code avec leur téléphone. Elle est publique, sans danger.', 'Give your address to people who want to write to you: they can scan the QR code with their phone. It is public and safe to share.'))}</p>{''.join(rows)}</div>")

    def paste_button(self, back: str, cls: str = 'mini-btn') -> str:
        return f"<a class='{cls}' href='pb://action/adr-paste?back={back}'>📋 {esc(self._tf('Coller une adresse', 'Paste an address'))}</a>"

    def contact_address_html(self, value: str) -> str:
        """L'adresse d'un contact en grand, avec son QR code (pb://contacts?qr=…)."""
        try:
            from core import nostr_client as nc
            from core.nostr_nip import nip19_encode
            from core.storage import get_contact_by_pubkey
            pk = nc.normalize_pubkey(value)
            npub, c = nip19_encode('npub', bytes.fromhex(pk)), dict(get_contact_by_pubkey(self.base_dir, pk) or {})
        except Exception:
            return ''
        name = c.get('nickname') or c.get('display_name') or self._tf('Contact', 'Contact')
        return (f"<div class='box adr' id='adr'><img class='qr' src='{self._nostr_qr_data_uri('nostr:' + npub)}' alt='QR code'><div class='in'><div class='who'>{self._nostr_avatar_html(pk, 88)}<h2>{esc(name)}</h2></div><code>{esc(npub)}</code>"
                f"<div class='acts'><a class='mini-btn' href='pb://action/adr-copy?n={quote(npub)}&back=contacts'>{esc(self._tf('Copier l’adresse', 'Copy the address'))}</a>"
                f"<a class='mini-btn' href='pb://contacts'>{esc(self._tf('Fermer', 'Close'))}</a></div></div></div>")

    def handle_share_action(self, action: str, qs: dict) -> bool:
        if action.startswith('imp-'):
            return self._import_action(action, qs)
        if not action.startswith('adr-'):
            return False
        get, tr = lambda k: (qs.get(k) or [''])[0].strip(), self._tf
        back = 'dm' if get('back') == 'dm' else 'contacts'
        say = lambda ok, msg: self.open_url(f'pb://{back}?ok={int(ok)}&msg=' + quote(msg, safe=''))  # noqa: E731
        from core.nostr_nip import find_address
        if action == 'adr-name':
            x = next((i for i in self.identity_store.identities if i.id == get('id')), None)
            if x is not None:
                from core.nostr import save_identity_store
                x.name = re.sub(r'\s+', ' ', get('name'))[:60]
                save_identity_store(self.base_dir, self.identity_store)
                say(True, tr('Nom enregistré.', 'Name saved.'))
            return True
        if action == 'adr-paste':
            text = self._ui_read_clipboard()
            found = find_address(text)
            if found:
                self.open_url('pb://dm?peer=' + quote(found) if back == 'dm' else 'pb://contacts?account=' + quote(found) + '#ajouter')
            elif 'nsec1' in text.lower():
                say(False, tr('Attention : vous avez copié une clé secrète (nsec). Ne la donnez à personne ! Demandez une adresse qui commence par « npub1 ».', 'Careful: you copied a secret key (nsec). Never share it! Ask for an address starting with “npub1”.'))
            else:
                say(False, tr('Pas d’adresse trouvée. Copiez d’abord le message reçu : l’adresse commence par « npub1 ».', 'No address found. First copy the message you received: the address starts with “npub1”.'))
            return True
        npub = find_address(get('n'))
        if not npub:
            say(False, tr('Adresse invalide.', 'Invalid address.'))
        elif action == 'adr-copy':
            self._ui_clipboard(npub, True)
            say(True, tr('Adresse copiée. Collez-la où vous voulez.', 'Address copied. Paste it anywhere.'))
        elif action == 'adr-text':
            self._ui_clipboard(self._share_text(npub), True)
            say(True, tr('Message copié. Collez-le dans un e-mail, un SMS ou une messagerie.', 'Message copied. Paste it into an e-mail, a text message or a chat.'))
        elif action == 'adr-mail':
            url = 'mailto:?subject=' + quote(tr('Mon adresse Private Browser', 'My Private Browser address')) + '&body=' + quote(self._share_text(npub).replace('\n', '\r\n'))
            try:
                self._ui_mailto(url)
            except Exception:
                self._ui_clipboard(self._share_text(npub), True)
                say(False, tr('Aucun logiciel d’e-mail trouvé. Le message est copié : collez-le dans votre messagerie.', 'No e-mail program found. The message is copied: paste it into your mail.'))
        return True

    def _ui_read_clipboard(self) -> str:
        from ui_linux import app
        return str(app.Gtk.Clipboard.get(app.Gdk.SELECTION_CLIPBOARD).wait_for_text() or '')[:20000]

    def _ui_mailto(self, url: str) -> None:
        from ui_linux import app
        app.Gtk.show_uri_on_window(self, url, app.GLib.get_current_time())

    # --- pb://import ----------------------------------------------------------------------------
    def import_load(self, tab, url: str) -> None:
        tab._internal_uri = 'pb://import'
        tab.webview.load_html(self.render_import_page(self._effective_lang() or 'fr'), None)

    def render_import_page(self, lang: str) -> str:
        lang, tr = 'en' if lang == 'en' else 'fr', self._tf
        self._books()
        rows = []
        for s in BI.sources():
            try:
                n = len(s['read'](s['path']))
            except (OSError, ValueError):
                n = -1
            label = s['name'] + (f" ({s['profile']})" if s['name'] == 'Firefox' or s['profile'] != 'Default' else '')
            rows.append(f"<li><strong>{esc(label)}</strong> : " + (esc(tr('favoris illisibles.', 'unreadable favourites.')) if n < 0 else f"{n} {esc(tr('favoris', 'favourites'))} "
                        + (f"<a class='btn main' href='pb://action/imp-fav?s={s['id']}'>{esc(tr('Importer', 'Import'))}<span class='sr'> {esc(label)}</span></a>" if n else '')) + '</li>')
        found = f"<ul class='etu'>{''.join(rows)}</ul>" if rows else f"<p>{esc(tr('Aucun autre navigateur trouvé sur cet ordinateur.', 'No other browser found on this computer.'))}</p>"
        steps = ''.join(f'<li>{esc(x)}</li>' for x in (
            tr('Firefox : menu ☰, Mots de passe, puis ⋯ et « Exporter les mots de passe ».', 'Firefox: ☰ menu, Passwords, then ⋯ and “Export passwords”.'),
            tr('Chrome, Chromium, Edge, Brave : Paramètres, Mots de passe, puis « Exporter les mots de passe ».', 'Chrome, Chromium, Edge, Brave: Settings, Passwords, then “Export passwords”.'),
            tr('Revenez ici et choisissez le fichier obtenu.', 'Come back here and choose the file.'),
            tr('Supprimez ensuite ce fichier : vos mots de passe y sont lisibles par tous.', 'Then delete that file: anyone can read your passwords in it.')))
        title = tr('Importer depuis un autre navigateur', 'Import from another browser')
        body = (f"{self._local_nav(lang)}<h1>{esc(title)}</h1><p id='status' role='status'></p>"
                f"<section class='box'><h2>{esc(tr('Favoris', 'Favourites'))}</h2><p>{esc(tr('Ils sont copiés dans un dossier qui porte le nom du navigateur. Rien n’est changé dans l’autre navigateur, et ceux que vous avez déjà importés ne sont pas doublés.', 'They are copied into a folder named after the browser. Nothing changes in the other browser, and those already imported are not duplicated.'))}</p>{found}"
                f"<p>{esc(tr('Ou depuis un fichier de favoris exporté (HTML ou JSON) :', 'Or from an exported favourites file (HTML or JSON):'))} <a class='btn' href='pb://action/imp-file'>{esc(tr('Choisir un fichier…', 'Choose a file…'))}</a></p></section>"
                f"<section class='box'><h2>{esc(tr('Mots de passe', 'Passwords'))}</h2><p>{esc(tr('Les autres navigateurs les gardent chiffrés. Il faut donc les exporter vous-même :', 'Other browsers keep them encrypted, so you must export them yourself:'))}</p><ol>{steps}</ol>"
                f"<p><a class='btn main' href='pb://action/pw-import'>{esc(tr('Choisir le fichier de mots de passe…', 'Choose the password file…'))}</a></p></section>")
        return self._books_html(lang, title, body, '', '.etu{list-style:none;margin:0;padding:0}.etu>li{padding:10px 0}.sr{position:absolute;left:-9999px}')

    def _import_action(self, action: str, qs: dict) -> bool:
        tr = self._tf
        if self.private_refused():
            return True
        if action == 'imp-fav':
            s = next((x for x in BI.sources() if x['id'] == (qs.get('s') or [''])[0]), None)
            if s is None:
                return True
            read, path, name = s['read'], s['path'], s['name']
        elif action == 'imp-file':
            path = self._ui_pick_file(False, tr('Choisir un fichier de favoris', 'Choose a favourites file'), '', 'fav')
            if not path:
                return True
            read, path, name = BI.read_file, Path(path), tr('Importés', 'Imported')
        else:
            return False
        tab = self.current_tab()

        def work():
            try:
                new, had = self.import_bookmarks(read(path), name)
                msg = tr(f'{new} favoris importés dans le dossier « {name} ».', f'{new} favourites imported into the “{name}” folder.') + (tr(f' {had} étaient déjà là.', f' {had} were already there.') if had else '')
            except (OSError, ValueError) as e:
                msg = e.strerror if isinstance(e, OSError) and e.strerror else str(e)
            from ui_linux import app

            def done():
                self._book_flash = msg
                self._refresh_bookmarks_sidebar()
                if tab is not None and getattr(tab, '_internal_uri', '') == 'pb://import':
                    self.import_load(tab, '')
                return False
            app.GLib.idle_add(done)
        threading.Thread(target=work, daemon=True).start()
        return True

    def import_bookmarks(self, rows: list, name: str) -> tuple[int, int]:
        """Copie des favoris dans le dossier name. (nouveaux, déjà présents ou refusés)"""
        for b in rows:
            b.folder = name + ('/' + b.folder if b.folder else '')
        root = BM._dir(self.base_dir)
        if root:
            new = BM.copy_into(rows, root)[0]
        else:                                       # ancien rangement : un seul fichier
            have = BM.load_bookmarks(self.base_dir)
            known, fresh = {(BM.norm_url(b.url), b.folder) for b in have}, []
            for b in rows:
                if (BM.norm_url(b.url), b.folder) not in known:
                    known.add((BM.norm_url(b.url), b.folder))
                    fresh.append(b)
            BM.save_bookmarks(self.base_dir, have + fresh)
            new = len(fresh)
        return new, len(rows) - new
