"""Menu du bouton ⬇ et pb://social : enregistrer une publication ou une page (vidéo, musique, images, texte). Partagé par les versions GTK et Qt."""
from __future__ import annotations

import base64
import json
import secrets
import subprocess
import threading
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from gi.repository import GLib

from core import social as S, tomd, videotext as VT
from core.books import esc
from core.downloads import DONE
from ui_linux.ask_ui import PAGE_JS

SOCIAL_CSS = """
.soc-img{list-style:none;margin:10px 0;padding:0;display:grid;gap:10px;grid-template-columns:repeat(auto-fill,minmax(170px,1fr))}
.soc-img img{width:100%;height:170px;object-fit:contain;background:var(--surface2);border:1px solid var(--border);border-radius:10px;display:block;margin-bottom:6px}
.soc-txt{white-space:pre-wrap;overflow-wrap:anywhere;max-height:320px;overflow:auto;background:var(--surface2);border:1px solid var(--border);border-radius:10px;padding:12px}
.soc-acts{display:flex;gap:10px;flex-wrap:wrap;margin:12px 0}.soc-link{overflow-wrap:anywhere}
.soc-form{display:flex;gap:10px;flex-wrap:wrap;align-items:flex-end}.soc-form>div{flex:1;min-width:220px}.soc-form input{width:100%;box-sizing:border-box}
"""
SAVES = ('mp4', 'mp3', 'img', 'txt', 'all')


class SocialMixin:
    # --- menu du bouton ⬇ --------------------------------------------------------------------------------
    def download_choices(self) -> list:
        """[(texte, action)] ; None pour un trait. Ce qui ne sert pas sur cette page n'est pas proposé."""
        tr, tab = self._tf, self.current_tab()
        url = str(getattr(tab, 'uri', '') or '') if tab else ''
        web, out = url.startswith(('http://', 'https://')), []
        if S.network(url) or VT.is_video(url):
            out += [(tr('Vidéo seule (MP4)', 'Video only (MP4)'), lambda: self.save_social('mp4')), (tr('Musique ou son seul (MP3)', 'Music or sound only (MP3)'), lambda: self.save_social('mp3'))]
        if S.network(url):
            out.append((tr('Choisir dans cette publication : vidéo, musique, images, texte...', 'Choose from this post: video, music, images, text...'), self.save_social))
        elif web:
            out.append((tr('Choisir dans cette page : vidéo, musique, images, texte...', 'Choose from this page: video, music, images, text...'), self.save_social))
        if VT.is_video(url):
            out.append((tr('Transcription de la vidéo...', 'Video transcript...'), self.save_transcript))
        if web:
            out += [(tr('Page en PDF...', 'Page as PDF...'), self._export_page_pdf), (tr('Page complète (MHTML)...', 'Whole page (MHTML)...'), self._save_page_snapshot)]
        out += [(tr('Coller un lien à télécharger...', 'Paste a link to download...'), lambda: self.open_url('pb://social')), None,
                (tr('Tous les téléchargements (Ctrl+J)', 'All downloads (Ctrl+J)'), self._show_downloads)]
        done = [x for x in self._downloads().items[:30] if x.state == DONE and Path(x.path).is_file()][:5]
        for x in done:
            label = x.name if len(x.name) <= 60 else x.name[:42] + '…' + x.name[-14:]
            label = label.replace('_', ' ').replace('&', '+')       # signes de raccourci dans les menus
            out.append((tr('Récent : ', 'Recent: ') + label, lambda i=x.id: self.handle_downloads_action('dl-open', {'id': [i]})))
        return out

    """L'interface fournit _ui_page_js(js, suite) et _ui_site_cookies(adresse, suite)."""

    def _soc(self) -> dict:
        """Publications ouvertes, en mémoire seulement."""
        if getattr(self, '_socials', None) is None:
            self._socials = {}
        return self._socials

    def _soc_new(self, post: dict) -> str:
        all_, key = self._soc(), secrets.token_hex(6)
        while len(all_) >= 10:
            all_.pop(next(iter(all_)))
        all_[key] = {'p': post, 'img': None if post['images'] else [], 'busy': False, 'msg': '', 'retry': ''}
        return key

    def menu_choices(self, point=None) -> list:
        """Clic droit sur un réseau social : [(texte, action)] pour la publication cliquée."""
        tr, tab = self._tf, self.current_tab()
        if not S.network(str(getattr(tab, 'uri', '') or '') if tab else ''):
            return []
        return [(tr('Enregistrer la vidéo (MP4)', 'Save the video (MP4)'), lambda: self.save_social('mp4', point)),
                (tr('Enregistrer la musique ou le son (MP3)', 'Save the music or sound (MP3)'), lambda: self.save_social('mp3', point)),
                (tr('Choisir : vidéo, musique, images, texte...', 'Choose: video, music, images, text...'), lambda: self.save_social('', point))]

    def save_social(self, only: str = '', point=None) -> None:
        """Lit la publication affichée au milieu de l'écran, ou la page, et ouvre la page des choix. only : 'mp4' ou 'mp3', enregistré tout de suite."""
        tr, tab = self._tf, self.current_tab()
        url = str(getattr(tab, 'uri', '') or '') if tab else ''
        if self.private_refused():
            return
        if not url.startswith(('http://', 'https://')):
            self.open_url('pb://social')
            return

        def got(text):
            try:
                d = json.loads(text or '{}')
            except ValueError:
                d = {}
            if S.network(url):
                show(S.read(d, url))
            else:
                self._ui_page_js(PAGE_JS, lambda t: show(S.read_page(d, url, article(t))))

        def article(text):
            try:
                return tomd.html(str(json.loads(text or '{}').get('h') or ''), url)
            except (OSError, ValueError, AttributeError):
                return ''

        def show(post):
            key = self._soc_new(post)
            if only and post['post']:
                self._soc_direct(key, only)
                return
            threading.Thread(target=self._soc_images, args=(key,), daemon=True).start()
            self.new_tab('pb://social?k=' + key)
        self._ui_page_js(S.grab_js(point), got)

    def _soc_direct(self, key: str, what: str) -> None:
        """Vidéo ou son sans page intermédiaire. La page des choix ne s'ouvre que si le site refuse, pour réessayer avec la connexion."""
        st = self._soc()[key]
        st.update(busy=True, img=[], direct=True)
        self._dl_wait(1)
        self._announce(self._tf('Enregistrement en cours : ', 'Saving: ') + S.name(st['p']))
        threading.Thread(target=self._soc_work, args=(key, st, what, 0, None), daemon=True).start()

    def _soc_direct_end(self, key: str, st: dict, saved: list) -> None:
        st['direct'] = False
        if not saved:
            st['img'] = None if st['p']['images'] else []
            threading.Thread(target=self._soc_images, args=(key,), daemon=True).start()
            self.new_tab('pb://social?k=' + key)
        else:
            self._message(self._tf('Téléchargement terminé', 'Download finished'), '\n'.join(map(str, saved)))

    def _soc_images(self, key: str) -> None:
        st = self._soc().get(key)
        if st and st['img'] is None:
            try:
                img = S.fetch_images(st['p'])
            except Exception as e:
                print('social images:', repr(e))
                img = []

            def done():
                st['img'] = img
                self._soc_show(key)
                return False
            GLib.idle_add(done)

    def _soc_show(self, key: str) -> None:
        """Refait la page de cette publication, si elle est encore ouverte."""
        for t in list(getattr(self, '_tabs', None) or [self.current_tab()]):
            if t is not None and getattr(t, '_internal_uri', '') == 'pb://social?k=' + key:
                self.social_load(t, 'pb://social?k=' + key)

    # --- page ------------------------------------------------------------------------------------------
    def social_load(self, tab, url: str) -> None:
        key = (parse_qs(urlsplit(url).query).get('k') or [''])[0]
        tab._internal_uri = 'pb://social?k=' + key if key in self._soc() else 'pb://social'
        tab.webview.load_html(self.render_social_page(self._effective_lang() or 'fr', key), None)

    def render_social_page(self, lang: str, key: str = '') -> str:
        lang, tr, st = 'en' if lang == 'en' else 'fr', self._tf, self._soc().get(key)
        self._books()
        title = tr('Télécharger', 'Download')
        body = [self._local_nav(lang), f'<h1>{esc(title)}</h1>']
        if st:
            body.append(self._soc_post(key, st))
        else:
            body.append("<p id='status' role='status'></p>")
        body.append(f"<section class='box'><h2>{esc(tr('Coller un lien', 'Paste a link'))}</h2><form class='soc-form' method='get' action='pb://action/social-link'><div><label for='u'>"
                    + esc(tr('Lien d’une publication ou d’une vidéo (bouton « Partager », puis « Copier le lien »)', 'Link to a post or a video (“Share” button, then “Copy link”)'))
                    + f"</label><input type='text' id='u' name='u' required maxlength='2000' placeholder='https://…'></div><button type='submit'>{esc(tr('Continuer', 'Continue'))}</button></form>"
                    f"<p class='note'>{esc(', '.join(S.NETWORKS))}, YouTube, Dailymotion, Vimeo, Odysee, Rumble, PeerTube…</p></section>")
        body.append(f"<p class='note'>{esc(tr('Pour votre usage personnel. Avant de republier, demandez l’accord de l’auteur.', 'For your personal use. Ask the author before you publish it again.'))}</p>")
        return self._books_html(lang, title, ''.join(body), '', SOCIAL_CSS)

    def _soc_post(self, key: str, st: dict) -> str:
        tr, p, img = self._tf, st['p'], st['img']
        btn = lambda what, label, cls='': self._book_btn(f'social-save?k={key}&w={what}', label, '', cls)  # noqa: E731
        out = [f"<p id='status' role='status'>{esc(st['msg'])}</p>"]
        if st['retry']:
            out.append(f"<div class='box'><p>{esc(tr('Si vous êtes connecté à ce site dans Private Browser, je peux réessayer avec votre connexion. Vos cookies de ce site servent seulement sur cet ordinateur, pour lui parler ; leur copie est effacée ensuite.', 'If you are signed in to this site in Private Browser, I can try again with your sign-in. Your cookies for this site are used only on this computer, to talk to that site; the copy is deleted afterwards.'))}</p>"
                       + self._book_btn(f"social-save?k={key}&w={st['retry']}&login=1", tr('Réessayer avec ma connexion', 'Try again with my sign-in'), '', 'main') + '</div>')
        what = ' — '.join(filter(None, [p['net'], p['by']]))
        out.append(f"<section class='box'><h2>{esc(what)}</h2><p class='soc-link'><a href='{esc(p['url'])}'>{esc(p['url'])}</a></p>")
        if not p['post']:
            out.append(f"<p class='note'>{esc(tr('Je n’ai pas trouvé le lien exact de cette publication. Pour la vidéo ou la musique, ouvrez la publication seule, ou collez son lien ci-dessous.', 'I could not find the exact link of this post. For the video or music, open the post on its own, or paste its link below.'))}</p>")
        acts = []
        if p['post']:
            acts += [btn('mp4', tr('Vidéo (MP4)', 'Video (MP4)'), 'main' if p['video'] else ''), btn('mp3', tr('Musique ou son (MP3)', 'Music or sound (MP3)'))]
        if img:
            acts.append(btn('img', tr(f'Images ({len(img)})', f'Images ({len(img)})')))
        if p['text']:
            acts.append(btn('txt', tr('Texte', 'Text')))
        if len(acts) > 1 and (img or p['text']):
            acts.append(btn('all', tr('Tout enregistrer', 'Save everything')))
        out.append("<div class='soc-acts'>" + ''.join(acts) + '</div>')
        if p['text']:
            out.append(f"<h3>{esc(tr('Texte', 'Text'))}</h3><div class='soc-txt' tabindex='0'>{esc(p['text'][:20000] + ('…' if len(p['text']) > 20000 else ''))}</div>")
        if img is None:
            out.append(f"<p>{esc(tr('Lecture des images…', 'Reading the images…'))}</p>")
        elif img:
            cells = ''.join(f"<li><img src='data:image/{x['ext'][1:].replace('jpg', 'jpeg')};base64,{base64.b64encode(x['data']).decode()}' alt='{esc(x['alt'] or tr(f'Image {i}', f'Image {i}'))}'>"
                            + btn(f'img{i}', tr(f'Enregistrer l’image {i}', f'Save image {i}')) + '</li>' for i, x in enumerate(img, 1))
            out.append(f"<h3>{esc(tr('Images', 'Images'))}</h3><ul class='soc-img'>{cells}</ul>")
            if p['net'] == 'Instagram':
                out.append(f"<p class='note'>{esc(tr('Album Instagram : le site ne charge que les images proches de celle affichée. Faites défiler l’album, puis utilisez de nouveau ⬇ pour les suivantes.', 'Instagram album: the site only loads images near the one shown. Move through the album, then use ⬇ again for the next ones.'))}</p>")
        return ''.join(out) + '</section>'

    # --- actions pb://action/social-* ---------------------------------------------------------------------
    def handle_social_action(self, action: str, qs: dict) -> bool:
        if not action.startswith('social-'):
            return False
        get, tr = lambda k: (qs.get(k) or [''])[0].strip(), self._tf  # noqa: E731
        if self.private_refused():
            return True
        if action == 'social-link':
            url = next((w for w in get('u').split() if w.startswith(('https://', 'http://'))), '')
            if S.is_post(url):
                self.open_url('pb://social?k=' + self._soc_new(S.read({'url': url, 'video': True}, url)))
            elif VT.is_video(url):
                self.open_url('pb://social?k=' + self._soc_new(S.read_page({}, url)))
            else:
                self._message(tr('Télécharger', 'Download'), tr('Ce n’est pas le lien d’une publication. Sur le site, utilisez « Partager », puis « Copier le lien ».', 'This is not the link of a post. On the site, use “Share”, then “Copy link”.'))
            return True
        key, what = get('k'), get('w')
        st = self._soc().get(key)
        one = int(what[3:]) if what.startswith('img') and what[3:].isdigit() else 0
        if action != 'social-save' or not st or not (what in SAVES or one):
            return True
        if st['busy']:
            self._message(tr('Télécharger', 'Download'), tr('Un enregistrement est déjà en cours pour cette publication.', 'This post is already being saved.'))
            return True
        st.update(busy=True, retry='', msg=tr('Enregistrement en cours…', 'Saving…'))
        self._soc_show(key)
        self._dl_wait(1)
        start = lambda cookies: threading.Thread(target=self._soc_work, args=(key, st, what, one, cookies), daemon=True).start()  # noqa: E731
        if get('login') == '1':
            self._ui_site_cookies(st['p']['url'], start)
        else:
            start(None)
        return True

    def _soc_work(self, key: str, st: dict, what: str, one: int, cookies) -> None:
        tr, p, saved, bad, retry = self._tf, st['p'], [], [], ''
        base = S.name(p)
        try:
            if what in ('txt', 'all') and p['text']:
                saved.append(S.write_new(self.download_folder('x.txt'), base + '.txt', S.document(p).encode('utf-8')))
            for i, x in enumerate(st['img'] or [], 1):
                if what in ('img', 'all') or i == one:
                    n = f' {i}' if len(st['img']) > 1 else ''
                    saved.append(S.write_new(self.download_folder('x' + x['ext']), base + n + x['ext'], x['data']))
        except OSError as e:
            bad.append(e.strerror or str(e))
        # « Tout » : la vidéo seulement si la page en montre une.
        if p['post'] and (what in ('mp4', 'mp3') or (what == 'all' and p['video'])):
            fmt = 'mp3' if what == 'mp3' else 'mp4'
            try:
                if cookies is not None and not cookies:
                    raise RuntimeError(tr('Vous n’êtes pas connecté à ce site dans Private Browser.', 'You are not signed in to this site in Private Browser.'))
                saved += S.save_media(p, fmt, Path(self.download_folder('x.' + fmt)), cookies)
            except subprocess.TimeoutExpired:
                bad.append(tr('La vidéo met trop de temps à arriver.', 'The video takes too long to arrive.'))
            except Exception as e:
                print('social media:', repr(e)[:600])
                code = S.why(str(e))
                if cookies is None:
                    retry = fmt
                    bad.append({'none': tr('Le site ne donne pas de vidéo pour cette publication.', 'The site gives no video for this post.'),
                                'login': tr('Le site ne donne cette vidéo qu’aux personnes connectées.', 'The site only gives this video to signed-in people.')}.get(code)
                               or tr('Le site n’a pas donné la vidéo : ', 'The site did not give the video: ') + str(e)[-200:])
                else:
                    bad.append(tr('La vidéo n’a pas pu être enregistrée : ', 'The video could not be saved: ') + str(e)[-250:])
        msg = tr('Enregistré : ', 'Saved: ') + ' ; '.join(map(str, saved)) + '. ' if saved else ''

        def done():
            self._dl_wait(-1)
            for f in saved:                 # aussi dans la liste des téléchargements
                store = self._downloads()
                store.finish(store.add(p['url'], f), DONE)
            if saved:
                self._dl_refresh_pages()
            st.update(busy=False, retry=retry, msg=msg + ' '.join(bad))
            if st.get('direct'):
                self._soc_direct_end(key, st, saved)
            else:
                self._soc_show(key)
            return False
        GLib.idle_add(done)
