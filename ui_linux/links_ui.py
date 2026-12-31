"""pb://files?links=1 : fichiers partagés par un lien (Blossom) et envoi direct (PairDrop, FilePizza). Partagé par les versions GTK et Qt."""
from __future__ import annotations

import threading
import time
from pathlib import Path
from urllib.parse import quote, urlsplit

from gi.repository import GLib

from core import blossom as BL, userfiles as UF
from core.books import esc

PAGE = 'pb://files?links=1'
SERVER = 'https://blossom.primal.net'
DIRECT = {'pairdrop': 'https://pairdrop.net/', 'filepizza': 'https://file.pizza/'}


class LinksMixin:
    """L'interface fournit _ui_direct(adresse) : ouvre un site qui a besoin de WebRTC."""

    def _links_server(self) -> str:
        return (getattr(self.settings, 'blossom_server_url', '') or SERVER).rstrip('/')

    def _links_keys(self) -> tuple[str, str]:
        try:
            keys = self._nostr_ctx()[2] or {}
        except Exception:
            keys = {}
        sk, pk = str(keys.get('privhex') or ''), str(keys.get('pubhex') or '')
        if not (sk and pk):
            raise OSError(self._tf('Il faut d’abord une identité Nostr active et déverrouillée (page Contacts).', 'You first need an active, unlocked Nostr identity (Contacts page).'))
        return sk, pk

    def _links_work(self, work, done) -> None:
        """work() hors du fil principal, puis done(résultat, erreur)."""
        self._dl_wait(1)

        def run():
            res, err = None, ''
            try:
                res = work()
            except Exception as e:
                err = str(getattr(e, 'reason', '') or e) or repr(e)

            def end():
                self._dl_wait(-1)
                done(res, err)
                return False
            GLib.idle_add(end)
        threading.Thread(target=run, daemon=True).start()

    def _links_say(self, msg: str) -> None:
        tab = self.current_tab()
        if str(getattr(tab, '_internal_uri', '') or '').startswith('pb://files'):
            self._files_go(msg, 'h-links', PAGE)
        else:
            self._message(self._tf('Liens partagés', 'Shared links'), msg)

    def handle_links_action(self, action: str, qs: dict) -> bool:
        if not action.startswith('bl-'):
            return False
        tr, get = self._tf, lambda k: (qs.get(k) or [''])[0]  # noqa: E731
        try:
            if action == 'bl-direct':
                if get('s') in DIRECT:
                    self._ui_direct(DIRECT[get('s')])
            elif self.private_refused():
                pass
            elif action == 'bl-send':
                if get('p'):
                    path = UF.resolve(self.base_dir, get('p'))
                else:
                    picked = self._ui_pick_files(tr('Fichier à partager par un lien', 'File to share with a link')) or []
                    if not picked:
                        return True
                    path = Path(picked[0])
                self._links_send(path)
            elif action == 'bl-find':
                sk, pk = self._links_keys()
                server = self._links_server()
                self._links_work(lambda: BL.remember(self.base_dir, BL.fetch_links(server, sk, pk)), lambda n, err: self._links_say(
                    tr('Le serveur ne répond pas à cette demande : ', 'The server did not answer: ') + err if err else
                    tr(f'{n} lien(s) retrouvé(s).', f'{n} link(s) found.') if n else tr('Aucun autre lien sur ce serveur pour cette identité.', 'No other link on this server for this identity.')))
            else:
                row = next((r for r in BL.links(self.base_dir) if r['url'] == get('u')), None)
                if row is None:
                    raise OSError(tr('Ce lien n’est plus dans la liste.', 'This link is no longer in the list.'))
                if action == 'bl-copy':
                    self._ui_clipboard(row['url'], True)
                    self._links_say(tr('Lien copié.', 'Link copied.'))
                elif action == 'bl-delete':
                    self._links_delete(row)
        except OSError as e:
            self._message(tr('Liens partagés', 'Shared links'), e.strerror or str(e))
        return True

    def _links_send(self, path: Path) -> None:
        tr = self._tf
        if not path.is_file():
            raise OSError(tr('Ce fichier n’existe plus.', 'This file no longer exists.'))
        size = path.stat().st_size
        if size > BL.MAX_SIZE:
            raise OSError(tr('Ce fichier dépasse 20 Mo : c’est trop pour un lien. Utilisez l’envoi direct (PairDrop ou FilePizza), dans Mes fichiers › Liens partagés et envoi.', 'This file is over 20 MB: too big for a link. Use direct sending (PairDrop or FilePizza), in My files › Shared links and sending.'))
        sk, pk = self._links_keys()
        server = self._links_server()
        text = path.name + '\n\n' + tr(f'Le fichier sera envoyé sur {urlsplit(server).hostname}. Il n’est pas chiffré : toute personne qui a le lien peut le lire, '
                                       'et il est rattaché publiquement à votre identité Nostr. N’envoyez rien de confidentiel.',
                                       f'The file will be sent to {urlsplit(server).hostname}. It is not encrypted: anyone with the link can read it, '
                                       'and it is publicly tied to your Nostr identity. Do not send anything confidential.')
        if path.suffix.lower() in ('.jpg', '.jpeg', '.heic', '.tif', '.tiff'):
            text += '\n\n' + tr('Une photo peut contenir le lieu où elle a été prise.', 'A photo may contain the place where it was taken.')
        if not self._ui_confirm(tr('Partager par un lien public ?', 'Share with a public link?'), text):
            return

        def work():
            res = BL.upload_file(server, path, sk, pk, 120)
            if not res.ok:
                raise OSError(res.message[:300])
            BL.remember(self.base_dir, [{'url': res.url, 'name': path.name, 'size': size, 'ts': int(time.time()), 'pk': pk}])

        self._links_work(work, lambda _r, err: self._links_say(tr('L’envoi a échoué : ', 'Sending failed: ') + err if err else tr(
            f'« {path.name} » est en ligne. Copiez son lien ci-dessous.', f'“{path.name}” is online. Copy its link below.')))
        self._links_say(tr('Envoi en cours…', 'Sending…'))

    def _links_delete(self, row: dict) -> None:
        tr = self._tf
        sk, pk = self._links_keys()
        if not self._ui_confirm(tr('Supprimer ce fichier du serveur ?', 'Delete this file from the server?'), (row.get('name') or row['url']) + '\n\n' + tr(
                'Le lien ne marchera plus. Une personne qui a déjà téléchargé le fichier garde sa copie, et d’autres serveurs peuvent en avoir une.',
                'The link will stop working. Anyone who already downloaded the file keeps their copy, and other servers may have one.')):
            return

        def done(why, err):
            why = why or err
            if why and not self._ui_confirm(tr('Le serveur a refusé', 'The server refused'), tr(
                    f'Raison : {why}. Le fichier est peut-être lié à une autre identité. Retirer seulement le lien de cette liste ? Le fichier restera en ligne.',
                    f'Reason: {why}. The file may belong to another identity. Only remove the link from this list? The file will stay online.')):
                return
            BL.forget(self.base_dir, row['url'])
            self._links_say(tr('Lien retiré de la liste ; le fichier est toujours en ligne.', 'Link removed from the list; the file is still online.') if why else tr('Fichier supprimé du serveur.', 'File deleted from the server.'))
        self._links_work(lambda: BL.delete_link(row['url'], sk, pk), done)

    # --- affichage -----------------------------------------------------------------------------------
    def direct_html(self) -> str:
        tr = self._tf
        note = '' if self.WEBRTC else ' ' + tr('Sous Linux, ces sites s’ouvrent dans votre autre navigateur : le moteur de Private Browser n’a pas la fonction nécessaire (WebRTC).',
                                               'On Linux these sites open in your other browser: the Private Browser engine lacks the needed feature (WebRTC).')
        return (f"<section class='box' aria-labelledby='h-direct'><h2 id='h-direct'>{esc(tr('Gros fichiers : envoyer directement, sans rien laisser en ligne', 'Large files: send directly, leaving nothing online'))}</h2>"
                f"<p><strong>PairDrop</strong> : {esc(tr('entre vos appareils sur le même réseau Wi-Fi. Ouvrez la même page sur les deux.', 'between your devices on the same Wi-Fi. Open the same page on both.'))}<br>"
                f"<strong>FilePizza</strong> : {esc(tr('vers une personne à distance. Gardez la page ouverte jusqu’à la fin.', 'to someone far away. Keep the page open until it ends.'))}</p>"
                f"<p class='note'>{esc(tr('Ce sont des sites extérieurs : ils mettent les deux appareils en relation.', 'These are third-party sites: they connect the two devices.') + note)}</p>"
                f"<div class='acts'>{self._book_btn('bl-direct?s=pairdrop', tr('Ouvrir PairDrop', 'Open PairDrop'))}{self._book_btn('bl-direct?s=filepizza', tr('Ouvrir FilePizza', 'Open FilePizza'))}</div></section>")

    def links_html(self) -> str:
        from ui_linux.files_ui import _bytes
        tr, rows = self._tf, []
        for r in BL.links(self.base_dir)[:500]:
            url = r['url']
            name = r.get('name') or tr('Fichier ', 'File ') + urlsplit(url).path.lstrip('/')[:8] + Path(urlsplit(url).path).suffix
            try:
                when = time.strftime('%d/%m/%Y', time.localtime(int(r.get('ts') or 0))) if r.get('ts') else ''
            except (ValueError, OverflowError, OSError):
                when = ''
            info = ' · '.join(x for x in (when, _bytes(int(r.get('size') or 0)) if r.get('size') else '', urlsplit(url).hostname or '') if x)
            u = quote(url, safe='')
            rows.append(f"<li><span aria-hidden='true'>☁</span><div class='t'><a href='{esc(url)}' target='_blank' rel='noopener noreferrer'>{esc(name)}</a><small>{esc(info)}</small></div>"
                        f"{self._book_btn('bl-copy?u=' + u, tr('Copier le lien', 'Copy link'), name)}{self._book_btn('bl-delete?u=' + u, tr('Supprimer', 'Delete'), name, 'danger')}</li>")
        host = urlsplit(self._links_server()).hostname or ''
        return (f"<nav class='acts'><a class='btn' href='pb://files'>← {esc(tr('Mes fichiers', 'My files'))}</a></nav><section class='box' aria-labelledby='h-links'><h2 id='h-links'>☁ {esc(tr('Petits fichiers : partager par un lien (Blossom)', 'Small files: share with a link (Blossom)'))}</h2>"
                f"<p class='note'>{esc(tr('Jusqu’à 20 Mo. Ces fichiers restent en ligne : toute personne qui a le lien peut les lire. Serveur utilisé : ', 'Up to 20 MB. These files stay online: anyone with the link can read them. Server used: ') + host)}</p>"
                + (f"<ul class='files'>{''.join(rows)}</ul>" if rows else f"<p>{esc(tr('Aucun lien pour le moment.', 'No links yet.'))}</p>")
                + f"<div class='acts'>{self._book_btn('bl-send', tr('Partager un fichier…', 'Share a file…'), cls='main')}{self._book_btn('bl-find', tr('Retrouver mes anciens liens', 'Find my earlier links'))}</div></section>" + self.direct_html())
