"""« Ma musique » (pb://music) et « Mes vidéos » (pb://videos?mine=1) : lecture des fichiers du dossier proappli. Rangement des téléchargements.

Partagé par les versions GTK et Qt. Qt WebEngine ne lit ni MP3 ni H.264 : ces fichiers passent alors par _ui_media_play."""
from __future__ import annotations

import json
import threading
from pathlib import Path
from urllib.parse import urlencode

from gi.repository import GLib

from core import media_server as MS, transcribe as TR, userfiles as UF, videotext as VT
from core.books import esc
from core.downloads import RISKY_SUFFIXES

DOCUMENTS = {'.pdf', '.doc', '.docx', '.odt', '.rtf', '.xls', '.xlsx', '.ods', '.csv', '.ppt', '.pptx', '.odp', '.md', '.txt'}
CSP = "default-src 'none'; img-src data:; media-src http://127.0.0.1:*; style-src 'unsafe-inline'; script-src 'unsafe-inline'"
MEDIA_CSS = """
#mm-box{position:sticky;top:0;z-index:5;background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:10px;margin:10px 0}#mm-box[hidden]{display:none}
#mm-job{display:flex;gap:10px;flex-wrap:wrap;align-items:center;border:1px solid var(--accent);border-radius:12px;padding:8px 12px;margin:10px 0}#mm-job[hidden]{display:none}#mm-job span{flex:1;min-width:180px;overflow-wrap:anywhere}
#mm-box audio{width:100%}#mm-box video{width:100%;max-height:64vh;background:#000;border-radius:8px;display:block}#mm-now{font-weight:700;margin:0 0 6px;overflow-wrap:anywhere}
.mm-row{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:8px 0}.mm-row input[type=text]{flex:1;min-width:160px}
#mm-list{list-style:none;padding:0;margin:8px 0;max-height:60vh;overflow:auto}#mm-list li{border-bottom:1px solid var(--border)}#mm-list li[hidden]{display:none}
#mm-list li{display:flex;align-items:center}#mm-head{display:flex;gap:8px;align-items:flex-start;justify-content:space-between}#mm-list button.mm-del,#mm-list button.mm-txt{flex:none;width:auto;min-width:44px;text-align:center}
#mm-list button{flex:1;min-width:0;text-align:left;background:none;border:0;color:inherit;font:inherit;padding:10px 6px;cursor:pointer;overflow-wrap:anywhere}
#mm-list button[aria-current]{font-weight:700;border-left:4px solid var(--accent)}#mm-list button:hover{background:var(--surface2)}#mm-list small{color:var(--muted);display:block}
"""
MEDIA_JS = """
(function(){var M=__CFG__,box=document.getElementById('mm-box'),el=document.getElementById('mm-el'),now=document.getElementById('mm-now'),msg=document.getElementById('mm-msg'),
 bs=[].slice.call(document.querySelectorAll('#mm-list .mm-p')),cur=-1,bad=0;
function tell(t){msg.textContent='';setTimeout(function(){msg.textContent=t},60)}
function shown(){return bs.map(function(_,i){return i}).filter(function(i){return !bs[i].parentNode.hidden})}
var out={};function native(i){return !M.page&&(out[i]||!el.canPlayType(M.items[i].m).length)}
function outside(){if(M.page||cur<0||out[cur])return false;out[cur]=1;el.removeAttribute('src');play(cur);return true}
function play(i){if(!M.items[i])return;cur=i;bs.forEach(function(b,n){if(n===i)b.setAttribute('aria-current','true');else b.removeAttribute('aria-current')});
 if(native(i)){el.pause();box.hidden=true;location.href=M.act+encodeURIComponent(M.items[i].r);return}
 box.hidden=false;now.textContent=M.items[i].t;el.src=M.items[i].u;var p=el.play();if(p)p.catch(function(x){if(x.name==='NotAllowedError')setTimeout(function(){if(cur===i&&el.paused)el.play().catch(function(){tell(M.press)})},700)});tell(M.playing+M.items[i].t)}
function step(d){var s=shown();if(!s.length)return;var k=s.indexOf(cur);
 if(d>0&&document.getElementById('mm-mix').checked&&s.length>1){var r;do{r=s[Math.floor(Math.random()*s.length)]}while(r===cur);play(r);return}
 k+=d;if(k<0)k=s.length-1;if(k>=s.length){if(!document.getElementById('mm-loop').checked&&d===1&&auto)return tell(M.end);k=0}play(s[k])}
var auto=false;
function shut(){var b=bs[cur];cur=-1;el.pause();el.removeAttribute('src');el.load();box.hidden=true;bs.forEach(function(x){x.removeAttribute('aria-current')});if(b)b.focus();tell(M.closed)}
function drop(i){if(!M.items[i])return;if(i===cur)shut();location.href=M.del+encodeURIComponent(M.items[i].r)}
document.getElementById('mm-close').addEventListener('click',shut);
document.getElementById('mm-del').addEventListener('click',function(){drop(cur)});
[].slice.call(document.querySelectorAll('#mm-list .mm-del')).forEach(function(b,i){b.addEventListener('click',function(){drop(i)})});
var job=document.getElementById('mm-job');function text(i){if(M.items[i])location.href=M.txt+encodeURIComponent(M.items[i].r)}
document.getElementById('mm-txt').addEventListener('click',function(){text(cur)});
[].slice.call(document.querySelectorAll('#mm-list .mm-txt')).forEach(function(b,i){b.addEventListener('click',function(){text(i)})});
window.__pbJob=function(t,run){var s=job.firstElementChild;job.hidden=!t;if(s.textContent!==t)s.textContent=t;job.children[1].hidden=!run;job.children[2].hidden=run||!t};
job.children[1].addEventListener('click',function(){location.href='pb://action/media-text-stop'});job.children[2].addEventListener('click',function(){location.href='pb://action/media-text-open'});
document.addEventListener('keydown',function(e){if(e.key==='Escape'&&!box.hidden&&!document.fullscreenElement&&!document.webkitFullscreenElement)shut()});
el.addEventListener('ended',function(){bad=0;auto=true;step(1);auto=false});
el.addEventListener('error',function(){if(!el.getAttribute('src')||outside())return;tell(M.bad+M.items[cur].t);if(++bad<4&&shown().length>1)setTimeout(function(){step(1)},1500)});
el.addEventListener('playing',function(){bad=0});
el.addEventListener('loadedmetadata',function(){if(el.tagName==='VIDEO'&&!el.videoWidth)outside()});
bs.forEach(function(b,i){b.addEventListener('click',function(){play(i)})});
document.getElementById('mm-all').addEventListener('click',function(){var s=shown();if(document.getElementById('mm-mix').checked){cur=-1;step(1)}else if(s.length)play(s[0])});
document.getElementById('mm-prev').addEventListener('click',function(){step(-1)});document.getElementById('mm-next').addEventListener('click',function(){step(1)});
document.getElementById('mm-find').addEventListener('input',function(){var f=function(s){return s.toLowerCase().normalize('NFD').replace(/[\\u0300-\\u036f]/g,'')},q=f(this.value.trim()),n=0;
 bs.forEach(function(b){var ok=!q||f(b.textContent).indexOf(q)>=0;b.parentNode.hidden=!ok;n+=ok});clearTimeout(this.t);this.t=setTimeout(function(){tell(n+M.found)},700)});
if(M.start>=0){play(M.start);bs[M.start].scrollIntoView({block:'nearest'})}
window.__pbMedia=play})();
"""


class MediaMixin:
    def _media(self) -> MS.MediaServer:
        if getattr(self, '_media_srv', None) is None:
            self._media_srv = MS.MediaServer(self.base_dir)
        return self._media_srv

    def _ui_media_play(self, items: list[dict], start: int, video: bool) -> bool:
        """Lecteur de l'interface, quand la page ne sait pas lire le fichier (Qt)."""
        return False

    def _ui_media_stop(self) -> None:
        """Ferme le lecteur de l'interface : Windows refuse de déplacer un fichier en cours de lecture."""

    def media_page(self, rel: str) -> str:
        """Adresse de la page qui lit ce fichier, '' si ce n'est ni un son ni une vidéo."""
        suffix = Path(rel).suffix.lower()
        if suffix in MS.AUDIO:
            return 'pb://music?' + urlencode({'p': rel})
        return 'pb://videos?' + urlencode({'mine': '1', 'p': rel}) if suffix in MS.VIDEO else ''

    # --- rangement des téléchargements ------------------------------------------------------------
    def download_folder(self, name: str, private: bool = False) -> Path:
        """Dossier d'un téléchargement selon son type ; « Téléchargements » pour le reste et pour la navigation privée."""
        from ui_linux.updates_ui import _downloads_dir
        suffix = Path(name).suffix.lower()
        kind = ('music' if suffix in MS.AUDIO else 'videos' if suffix in MS.VIDEO else 'images' if suffix in MS.IMAGE else 'books' if suffix in ('.epub', '.epubx') else 'documents' if suffix in DOCUMENTS else '')
        if private or not kind or suffix in RISKY_SUFFIXES or UF.read_config(self.base_dir).get('sort') is False or not UF.available(self.base_dir):
            return _downloads_dir()
        folder = UF.app_dir(self.base_dir) / kind
        try:
            folder.mkdir(exist_ok=True)
        except OSError:
            return _downloads_dir()
        return folder

    # --- actions pb://action/media-* ----------------------------------------------------------------
    def handle_media_action(self, action: str, qs: dict) -> bool:
        if not action.startswith('media-'):
            return False
        get, tr = lambda k: (qs.get(k) or [''])[0], self._tf  # noqa: E731
        try:
            if action == 'media-play':
                rel = get('p')
                kind = 'music' if Path(rel).suffix.lower() in MS.AUDIO else 'videos'
                items = MS.library(self.base_dir, kind, rel)
                start = next((i for i, x in enumerate(items) if x['rel'] == rel), -1)
                if start >= 0:
                    self._ui_media_play([{**x, 'path': str(UF.resolve(self.base_dir, x['rel']))} for x in items], start, kind == 'videos')
            elif action == 'media-trash':
                rel = get('p')
                path = UF.resolve(self.base_dir, rel)
                kind = next((k for k, t in MS.KINDS.items() if path.suffix.lower() in t), '')
                if not kind or not path.is_file():
                    raise OSError(tr('Ce fichier n’existe plus.', 'This file no longer exists.'))
                if not self._ui_confirm(tr('Mettre à la corbeille ?', 'Move to trash?'), path.name):
                    return True
                self._ui_media_stop()
                if not self._ui_trash(path):
                    raise OSError(tr('Ce fichier est utilisé, ou la corbeille n’est pas disponible sur ce disque. Rien n’a été supprimé.', 'This file is in use, or the trash is not available on this drive. Nothing was deleted.'))
                self.files_refresh_index()
                self._media_flash = tr(f'« {path.stem} » est dans la corbeille.', f'“{path.stem}” is in the trash.')
                self.open_url('pb://music' if kind == 'music' else 'pb://videos?mine=1')
            elif action == 'media-text':
                self._media_text(get('p'))
            elif action == 'media-text-stop':
                if getattr(self, '_text_stop', None):
                    self._text_stop.set()
            elif action == 'media-text-open':
                if getattr(self, '_text_done', None):
                    self.text_open_file(self._text_done)
            elif action == 'media-add' and get('k') in MS.KINDS and not self.private_refused():
                kind, n = get('k'), 0
                folder = UF.need(self.base_dir) / kind
                folder.mkdir(exist_ok=True)
                for f in self._ui_pick_files(tr('Ajouter de la musique', 'Add music') if kind == 'music' else tr('Ajouter des vidéos', 'Add videos')) or []:
                    src = Path(f)
                    if src.is_file() and src.suffix.lower() in MS.KINDS[kind]:
                        UF.copy_checked(src, UF.free_path(folder, UF.clean_name(src.name)))
                        n += 1
                self._media_flash = tr(f'{n} fichier(s) ajouté(s). Les originaux restent à leur place.', f'{n} file(s) added. The originals stay where they are.')
                self.open_url('pb://music' if kind == 'music' else 'pb://videos?mine=1')
        except OSError as e:
            self._message(tr('Musique et vidéos', 'Music and videos'), e.strerror or str(e))
        return True

    # --- transcription d'un fichier, calculée sur l'ordinateur ----------------------------------------
    def _text_tell(self, text: str, running: bool = True) -> None:
        """Avancement, montré dans les pages Ma musique et Mes vidéos ouvertes."""
        self._text_job = (text, running)
        for tab in list(getattr(self, '_tabs', [])):
            if str(getattr(tab, '_internal_uri', '') or '').startswith(('pb://music', 'pb://videos')):
                tab.webview.run_javascript(f'window.__pbJob&&__pbJob({json.dumps(text)},{json.dumps(running)})', None, None, None)

    def _media_text(self, rel: str) -> None:
        tr, path = self._tf, UF.resolve(self.base_dir, rel)
        head = tr('Transcrire en texte', 'Transcribe to text')
        if self.private_refused():
            return
        if path.suffix.lower() not in MS.AUDIO and path.suffix.lower() not in MS.VIDEO or not path.is_file():
            raise OSError(tr('Ce fichier n’existe plus.', 'This file no longer exists.'))
        if getattr(self, '_text_stop', None):
            raise OSError(tr('Une transcription est déjà en cours. Attendez la fin, ou arrêtez-la.', 'A transcription is already running. Wait for it to finish, or stop it.'))
        ready = TR.subtitles(path)
        if not ready and not TR.supported():
            raise OSError(tr('La transcription n’est pas disponible pour ce type d’ordinateur.', 'Transcription is not available for this type of computer.'))
        size = 0 if ready else TR.missing()
        if size and not self._ui_confirm(head, tr(f'La première fois, {size} Mo sont à télécharger. Ensuite, tout se fait sur cet ordinateur, sans Internet : vos fichiers ne sont envoyés nulle part.\n\nLangues reconnues : français, anglais, allemand et espagnol.',
                                                  f'The first time, {size} MB must be downloaded. After that everything runs on this computer, offline: your files are not sent anywhere.\n\nLanguages: French, English, German and Spanish.')):
            return
        folder, stop = UF.need(self.base_dir) / 'documents', threading.Event()
        self._text_stop, self._text_done, last = stop, None, ['']
        page = str(getattr(self.current_tab(), '_internal_uri', '') or '')

        def tell(text):
            if text != last[0]:
                last[0] = text
                GLib.idle_add(lambda: self._text_stop is stop and self._text_tell(text) and False)

        def work():
            out = None
            try:
                rows = ready
                if not rows:
                    if size:
                        TR.install(lambda pc: tell(tr(f'Téléchargement de la transcription : {pc} %', f'Downloading transcription: {pc}%')), stop)
                    tell(tr(f'Préparation du son de « {path.stem} »…', f'Preparing the sound of “{path.stem}”…'))
                    rows = TR.run(path, lambda pc: tell(tr(f'Transcription de « {path.stem} » : {pc} %', f'Transcribing “{path.stem}”: {pc}%')), stop)
                if not rows:
                    raise OSError(tr('Aucune parole reconnue dans ce fichier.', 'No speech was recognised in this file.'))
                folder.mkdir(exist_ok=True)
                via = tr('fichier joint', 'side file') if ready else tr('transcription automatique, à relire', 'automatic transcription, please check')
                out = UF.free_path(folder, UF.clean_name(path.stem + ' - ' + tr('transcription', 'transcript')) + '.md')
                with open(out, 'x', encoding='utf-8', newline='\n') as f:
                    f.write(VT.document({'text': rows, 'author': '', 'via': via}, path.stem, path.name))
                msg = tr(f'Transcription prête : « {out.name} », dans Mes fichiers › documents.', f'Transcript ready: “{out.name}”, in My files › documents.')
            except InterruptedError:
                msg = tr('Transcription arrêtée. Rien n’a été enregistré.', 'Transcription stopped. Nothing was saved.')
            except OSError as e:
                msg = e.strerror or str(e)
            except Exception as e:
                print('transcription:', repr(e))
                msg = tr('Cela a échoué : ', 'This failed: ') + repr(e)[:160]

            def end():
                self._text_stop, self._text_done = None, out
                self._text_tell(msg if out else '', False)
                self._announce(msg)
                if out:
                    self.files_refresh_index()
                    if str(getattr(self.current_tab(), '_internal_uri', '') or '') == page:
                        self.text_open_file(out)
                else:
                    self._message(head, msg)
                return False
            GLib.idle_add(end)
        threading.Thread(target=work, daemon=True).start()
        self._text_tell(tr('Préparation…', 'Preparing…'))

    # --- affichage ----------------------------------------------------------------------------------
    def media_section(self, kind: str, play: str = '') -> tuple[str, str]:
        """(html, script) : liste et lecteur. play : fichier à lancer tout de suite."""
        tr, music = self._tf, kind == 'music'
        flash, self._media_flash = getattr(self, '_media_flash', ''), ''
        title = tr('Ma musique', 'My music') if music else tr('Mes vidéos', 'My videos')
        head = f"<section class='box' aria-labelledby='h-mm'><h2 id='h-mm'>{esc(title)}</h2><p id='mm-msg' role='status'>{esc(flash)}</p>"
        if UF.app_dir(self.base_dir) is None:
            return head + f"<p>{esc(tr('Choisissez d’abord votre dossier dans', 'First choose your folder in'))} <a href='pb://files'>{esc(tr('Mes fichiers', 'My files'))}</a>.</p></section>", ''
        try:
            items = MS.library(self.base_dir, kind, play)
        except OSError as e:
            return head + f"<p>{esc(str(e))}</p></section>", ''
        acts = (f"<div class='mm-row'>{self._book_btn('media-add?k=' + kind, tr('Ajouter de la musique…', 'Add music…') if music else tr('Ajouter des vidéos…', 'Add videos…'))}"
                f"<a class='btn' href='pb://files?d={kind}'>{esc(tr('Ranger dans Mes fichiers', 'Organise in My files'))}</a></div>")
        if not items:
            where = tr('Rien ici pour le moment. Ajoutez des fichiers, ou mettez-les dans le dossier « {} » de Mes fichiers.', 'Nothing here yet. Add files, or put them in the “{}” folder of My files.').format(kind)
            return head + f"<p>{esc(where)}</p>{acts}</section>", ''
        trash = tr('Mettre à la corbeille', 'Move to trash')
        write = tr('Transcrire en texte', 'Transcribe to text')
        rows = ''.join(f"<li><button type='button' class='mm-p'>▶ {esc(x['title'])}{'<small>' + esc(x['folder']) + '</small>' if x['folder'] else ''}</button>"
                       f"<button type='button' class='mm-txt' title='{esc(write)}' aria-label='{esc(write + ' : ' + x['title'])}'>📝</button>"
                       f"<button type='button' class='mm-del' title='{esc(trash)}' aria-label='{esc(trash + ' : ' + x['title'])}'>🗑</button></li>" for x in items)
        tag = 'audio' if music else 'video'
        player = (f"<div id='mm-box' hidden role='region' aria-label='{esc(tr('Lecteur', 'Player'))}'><div id='mm-head'><p id='mm-now'></p><button type='button' class='btn' id='mm-close'>✕ {esc(tr('Fermer', 'Close'))}</button></div><{tag} id='mm-el' controls preload='metadata'></{tag}><div class='mm-row'>"
                  f"<button type='button' class='btn' id='mm-prev'>⏮ {esc(tr('Précédent', 'Previous'))}</button><button type='button' class='btn' id='mm-next'>{esc(tr('Suivant', 'Next'))} ⏭</button><button type='button' class='btn' id='mm-txt'>📝 {esc(write)}</button><button type='button' class='btn' id='mm-del'>🗑 {esc(trash)}</button></div></div>")
        tools = (f"<div class='mm-row'><button type='button' class='btn main' id='mm-all'>▶ {esc(tr('Tout lire', 'Play all'))}</button>"
                 f"<label><input type='checkbox' id='mm-mix'> {esc(tr('Au hasard', 'Shuffle'))}</label><label><input type='checkbox' id='mm-loop'> {esc(tr('En boucle', 'Repeat'))}</label>"
                 f"<input type='text' id='mm-find' aria-label='{esc(tr('Chercher dans cette liste', 'Search this list'))}' placeholder='{esc(tr('Chercher…', 'Search…'))}'></div>")
        job, running = getattr(self, '_text_job', ('', False))
        state = (f"<div id='mm-job' role='status'{'' if job else ' hidden'}><span>{esc(job)}</span><button type='button' class='btn'{'' if running else ' hidden'}>■ {esc(tr('Arrêter', 'Stop'))}</button>"
                 f"<button type='button' class='btn'{' hidden' if running else ''}>{esc(tr('Ouvrir le texte', 'Open the text'))}</button></div>")
        srv = self._media()
        cfg = {'page': bool(self.TV_IN_PAGE), 'act': 'pb://action/media-play?p=', 'del': 'pb://action/media-trash?p=', 'txt': 'pb://action/media-text?p=', 'closed': tr('Lecteur fermé.', 'Player closed.'), 'start': next((i for i, x in enumerate(items) if x['rel'] == play), -1),
               'items': [{'r': x['rel'], 't': x['title'], 'u': srv.url(x['rel']), 'm': MS.TYPES[Path(x['rel']).suffix.lower()]} for x in items],
               'playing': tr('Lecture : ', 'Playing: '), 'press': tr('Appuyez sur Lecture pour commencer.', 'Press Play to start.'), 'end': tr('Fin de la liste.', 'End of the list.'), 'found': tr(' trouvé(s).', ' found.'), 'bad': tr('Ce fichier ne peut pas être lu : ', 'This file cannot be played: ')}
        script = MEDIA_JS.replace('__CFG__', json.dumps(cfg).replace('<', '\\u003c'))
        return f"{head}{state}{player}{tools}<ul id='mm-list'>{rows}</ul>{acts}</section>", script

    def render_my_videos(self, lang: str, play: str = '') -> str:
        self._books()
        body, script = self.media_section('videos', play)
        title = self._tf('Mes vidéos', 'My videos')
        return self._books_html(lang, title, f"{self._local_nav(lang, 'videos')}{self.video_tabs(lang, 'mine')}<h1>{esc(title)}</h1><p id='status' role='status'></p>{body}", script, MEDIA_CSS, CSP)
