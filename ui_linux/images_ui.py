"""Page pb://images : albums, étiquettes, recherche et visionneuse. Partagée par les versions GTK et Qt."""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import threading
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode, urlsplit

from gi.repository import GLib

from core import media_server as MS, pictures as PI, retouch as RT, userfiles as UF, webimages as WI
from core.books import esc

CSP = "default-src 'none'; img-src data: http://127.0.0.1:*; style-src 'unsafe-inline'; script-src 'unsafe-inline'"
WEB_CSP = "default-src 'none'; img-src data: https://api.openverse.org; style-src 'unsafe-inline'; script-src 'unsafe-inline'"
WEB_PAGE = 'pb://images?web='
THUMB, LARGE, KEEP_THUMBS = 360, 2400, 6000
IMAGES_CSS = """
.alb,.pics{list-style:none;padding:0;margin:12px 0;display:grid;gap:12px;grid-template-columns:repeat(auto-fill,minmax(160px,1fr))}
.alb a{display:block;border:1px solid var(--border);border-radius:12px;overflow:hidden;background:var(--surface);text-decoration:none;color:inherit}
.alb img,.alb .none{width:100%;height:110px;object-fit:cover;display:flex;align-items:center;justify-content:center;font-size:36px;background:var(--surface2)}
.alb span.n{display:block;padding:8px 10px;font-weight:600;overflow-wrap:anywhere}.alb small{color:var(--muted);font-weight:400;display:block}
.pics li{position:relative}.pics button.ph{display:block;width:100%;padding:0;border:0;border-radius:10px;overflow:hidden;background:var(--surface2);cursor:zoom-in;color:inherit;font:inherit;text-align:left}
.pics img{display:block;width:100%;height:150px;object-fit:cover}.pics .cap{display:block;padding:6px 8px;font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pics input{position:absolute;top:8px;left:8px;width:22px;height:22px;margin:0}
.web{list-style:none;padding:0;margin:12px 0;display:grid;gap:14px;grid-template-columns:repeat(auto-fill,minmax(210px,1fr))}
.web li{border:1px solid var(--border);border-radius:12px;overflow:hidden;background:var(--surface);display:flex;flex-direction:column}.web img{width:100%;height:170px;object-fit:cover;background:var(--surface2)}
.web .in{padding:8px 10px;flex:1;overflow-wrap:anywhere}.web small{display:block;color:var(--muted)}.web .acts{padding:0 10px 10px;margin:0}
.tags{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0}
#sel[hidden]{display:none}#sel{position:sticky;bottom:8px;z-index:4;box-shadow:0 4px 20px #0003}
#vw{position:fixed;inset:0;z-index:1000;background:#111;color:#fff;display:flex;flex-direction:column}#vw[hidden]{display:none}
#vw .st{flex:1;min-height:0;position:relative;overflow:hidden;display:flex;align-items:center;justify-content:center;cursor:grab}
#vw .st img{max-width:100%;max-height:100%;user-select:none;-webkit-user-drag:none}
#vw .tb{display:flex;flex-wrap:wrap;gap:6px;padding:8px;justify-content:center;background:#1c1c1c}
#vw .tb button{background:#333;color:#fff;border:1px solid #666;border-radius:8px;padding:8px 12px;font:inherit;cursor:pointer}#vw button:focus-visible{outline:3px solid #ffd54a}
#vw .ti{padding:8px 12px;text-align:center;margin:0;background:#1c1c1c;overflow-wrap:anywhere}#vw .ti small{color:#ccc;display:block}
#vw form{background:#1c1c1c;padding:10px 14px;display:flex;flex-wrap:wrap;gap:10px;align-items:end;justify-content:center}#vw form[hidden]{display:none}
#vw form label{display:block;font-size:13px;color:#eee}#vw form input,#vw form textarea,#vw form select{color:#111;background:#fff}
"""
IMAGES_JS = """
var P=__CFG__,vw=document.getElementById('vw');
var boxes=[].slice.call(document.querySelectorAll('.pics input'));
function sel(){var l=boxes.filter(function(b){return b.checked}).map(function(b){return b.value}),s=document.getElementById('sel');if(!s)return;
 s.hidden=!l.length;document.getElementById('sel-n').textContent=l.length+P.selected;[].forEach.call(document.querySelectorAll('.ids'),function(i){i.value=l.join(',')})}
boxes.forEach(function(b){b.addEventListener('change',function(){sel();say(document.getElementById('sel-n').textContent)})});
var all=document.getElementById('sel-all');if(all)all.addEventListener('click',function(){var on=!boxes.every(function(b){return b.checked});boxes.forEach(function(b){b.checked=on});sel();say(document.getElementById('sel-n').textContent)});
sel();
if(vw){var im=document.getElementById('vw-i'),st=vw.querySelector('.st'),cur=-1,back=null,z=1,rot=0,dx=0,dy=0,show=0,f=document.getElementById('vw-f'),wrap=document.querySelector('.wrap');
 var draw=function(){im.style.transform='translate('+dx+'px,'+dy+'px) scale('+z+') rotate('+rot+'deg)'};
 var fit=function(){z=1;rot=0;dx=dy=0;draw()};
 var zoom=function(k){z=Math.max(.2,Math.min(12,z*k));if(z<=1)dx=dy=0;draw();say2(Math.round(z*100)+' %')};
 var say2=function(t){document.getElementById('vw-s').textContent=t};
 var open=function(i){if(!P.items.length)return;cur=(i+P.items.length)%P.items.length;var x=P.items[cur];fit();im.src=x.u;im.alt=x.a||x.t;
  document.getElementById('vw-t').textContent=x.t+' ('+(cur+1)+' / '+P.items.length+')';document.getElementById('vw-d').textContent=[x.a,x.g.join(', '),x.s].filter(Boolean).join(' — ');
  f.elements.i.value=x.i;f.elements.tags.value=x.g.join(', ');f.elements.text.value=x.a;f.elements.album.value=x.b;
  if(vw.hidden){vw.hidden=false;wrap.inert=true;document.body.style.overflow='hidden';document.getElementById('vw-n').focus()}
  var n=P.items[(cur+1)%P.items.length];new Image().src=n.u};
 var stop=function(){clearInterval(show);show=0;document.getElementById('vw-p').setAttribute('aria-pressed','false')};
 var close=function(){stop();vw.hidden=true;wrap.inert=false;document.body.style.overflow='';im.removeAttribute('src');if(document.fullscreenElement||document.webkitFullscreenElement)(document.exitFullscreen||document.webkitExitFullscreen).call(document);
  var b=document.getElementById('b-'+P.items[cur].i);if(b){b.focus();b.scrollIntoView({block:'nearest'})}};
 var play=function(){if(show){stop();say2(P.stopped);return}show=setInterval(function(){open(cur+1)},4000);document.getElementById('vw-p').setAttribute('aria-pressed','true');say2(P.playing)};
 var full=function(){if(document.fullscreenElement||document.webkitFullscreenElement)(document.exitFullscreen||document.webkitExitFullscreen).call(document);else (vw.requestFullscreen||vw.webkitRequestFullscreen).call(vw)};
 var info=function(){stop();f.hidden=!f.hidden;document.getElementById('vw-e').setAttribute('aria-expanded',String(!f.hidden));if(!f.hidden)f.elements.tags.focus()};
 var edit=function(){location.href='pb:'+'//images?edit='+P.items[cur].i};
 var turn=function(){rot=(rot+90)%360;draw()};
 var on=function(id,fn){document.getElementById(id).addEventListener('click',fn)};
 on('vw-b',function(){stop();open(cur-1)});on('vw-n',function(){stop();open(cur+1)});on('vw-m',function(){zoom(1/1.25)});on('vw-z',function(){zoom(1.25)});on('vw-r',turn);on('vw-p',play);on('vw-u',full);on('vw-e',info);on('vw-x',edit);on('vw-c',close);
 [].forEach.call(document.querySelectorAll('.pics button.ph'),function(b,i){b.addEventListener('click',function(){open(i)})});
 im.addEventListener('error',function(){if(im.getAttribute('src'))say2(P.bad)});im.addEventListener('dblclick',function(){z>1?fit():zoom(2)});
 st.addEventListener('wheel',function(e){e.preventDefault();zoom(e.deltaY<0?1.15:1/1.15)},{passive:false});
 var drag=null;st.addEventListener('pointerdown',function(e){drag=[e.clientX-dx,e.clientY-dy,e.clientX];st.setPointerCapture(e.pointerId)});
 st.addEventListener('pointermove',function(e){if(drag&&z>1){dx=e.clientX-drag[0];dy=e.clientY-drag[1];draw()}});
 st.addEventListener('pointerup',function(e){if(drag&&z<=1&&e.pointerType==='touch'){var d=e.clientX-drag[2];if(Math.abs(d)>50){stop();open(cur+(d<0?1:-1))}}drag=null});
 document.addEventListener('keydown',function(e){if(vw.hidden)return;var k=e.key;
  if(k==='Tab'){var l=[].filter.call(vw.querySelectorAll('button,input,textarea,select'),function(x){return x.offsetParent}),i=l.indexOf(document.activeElement);
   if(e.shiftKey&&i<=0){e.preventDefault();l[l.length-1].focus()}else if(!e.shiftKey&&i===l.length-1){e.preventDefault();l[0].focus()}return}
  if(k==='Escape'){e.preventDefault();if(!f.hidden){info();document.getElementById('vw-e').focus()}else close();return}
  if(e.ctrlKey||e.altKey||e.metaKey||/^(input|textarea|select)$/i.test(e.target.tagName))return;
  if(k==='ArrowRight'||k==='PageDown'){stop();open(cur+1)}else if(k==='ArrowLeft'||k==='PageUp'){stop();open(cur-1)}else if(k==='Home'){stop();open(0)}else if(k==='End'){stop();open(P.items.length-1)}
  else if(k==='+'||k==='=')zoom(1.25);else if(k==='-')zoom(1/1.25);else if(k==='0')fit();else if(k==='r'||k==='R')turn();else if(k==='d'||k==='D')play();else if(k==='f'||k==='F'||k==='F11')full();else if(k==='i'||k==='I')info();else if(k==='e'||k==='E')edit();else return;e.preventDefault()});
 if(P.start>=0)open(P.start)}
"""


def href(url: str) -> str:
    """Adresse interne écrite par nous (paramètres encodés). esc() seul neutralise « pb:// » et casse le lien."""
    return 'pb://' + esc(url.removeprefix('pb://'))


EDIT_CSS = """
#ed{position:relative;overflow:hidden;background:#222;border-radius:12px;display:flex;justify-content:center;touch-action:none;cursor:crosshair}
#ed .fr{position:relative;line-height:0;overflow:hidden}#ed canvas{display:block;max-width:100%}
#cut{position:absolute;box-shadow:0 0 0 4000px #000a;outline:2px dashed #fff;pointer-events:none;overflow:hidden}
#txt{position:absolute;left:0;right:0;text-align:center;white-space:pre;line-height:1.2;font-family:'DejaVu Sans',Arial,sans-serif;font-weight:700}
.ctl{display:grid;gap:14px;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));margin-top:14px}.ctl fieldset{border:1px solid var(--border);border-radius:12px;padding:10px 14px;min-width:0}
.ctl legend{font-weight:700;padding:0 6px}.ctl label{display:block;margin-top:8px;font-size:14px}.ctl input[type=range]{width:100%}
"""
EDIT_JS = """
var E=__CFG__,f=document.getElementById('edf'),c=document.getElementById('edc'),cut=document.getElementById('cut'),txt=document.getElementById('txt'),im=new Image();
function v(n){return +f.elements[n].value||0}
function set(n,x){f.elements[n].value=Math.round(x)}
function draw(){if(!im.naturalWidth)return;var w=im.naturalWidth,h=im.naturalHeight,r=v('rot'),q=r%2,cw=q?h:w,ch=q?w:h,k=Math.min(1,document.getElementById('ed').clientWidth/cw,innerHeight*.6/ch);
 c.width=Math.round(cw*k);c.height=Math.round(ch*k);var g=c.getContext('2d');g.translate(c.width/2,c.height/2);if(v('flip'))g.scale(-1,1);g.rotate(r*Math.PI/2);g.drawImage(im,-w*k/2,-h*k/2,w*k,h*k);
 c.style.filter='brightness('+v('br')/100+') contrast('+v('co')/100+') saturate('+v('sa')/100+')';
 ['l','t','r','b'].forEach(function(n){var o={l:'r',r:'l',t:'b',b:'t'}[n];if(v(n)+v(o)>95)set(n,95-v(o))});
 var W=c.width*(100-v('l')-v('r'))/100,H=c.height*(100-v('t')-v('b'))/100;cut.style.left=c.width*v('l')/100+'px';cut.style.top=c.height*v('t')/100+'px';cut.style.width=W+'px';cut.style.height=H+'px';
 var s=f.elements.text.value.replace(/\\s+/g,' ').trim(),px=Math.min(W,H)*v('size')/100,o=f.elements.color.value;txt.textContent=s;
 if(s){g.setTransform(1,0,0,1,0,0);g.font='700 '+px+'px "DejaVu Sans",Arial,sans-serif';var m=g.measureText(s).width;if(m>W*.94)px*=W*.94/m;
  var e=Math.max(.6,px/18),k2=o==='black'?'#fff':'#000';txt.style.fontSize=px+'px';txt.style.color=E.colors[o];txt.style.textShadow=[[-e,-e],[e,-e],[-e,e],[e,e],[0,e],[0,-e],[e,0],[-e,0]].map(function(a){return a[0]+'px '+a[1]+'px 0 '+k2}).join(',');
  var p=f.elements.pos.value;txt.style.top=p==='top'?H*.04+'px':p==='middle'?(H-px*1.2)/2+'px':'auto';txt.style.bottom=p==='bottom'?H*.04+'px':'auto'}
 [].forEach.call(f.querySelectorAll('output'),function(x){x.textContent=v(x.dataset.n)+' %'})}
im.onload=draw;im.onerror=function(){say(E.bad)};im.src=E.src;addEventListener('resize',draw);f.addEventListener('input',draw);f.addEventListener('change',draw);
function on(id,fn){document.getElementById(id).addEventListener('click',function(){fn();draw()})}
function swap(a){var o={};['l','t','r','b'].forEach(function(n){o[n]=v(n)});for(var n in a)set(n,o[a[n]])}
on('e-l',function(){set('rot',(v('rot')+(v('flip')?1:3))%4);swap({l:'t',b:'l',r:'b',t:'r'});say(E.left)});
on('e-r',function(){set('rot',(v('rot')+(v('flip')?3:1))%4);swap({t:'l',r:'t',b:'r',l:'b'});say(E.right)});
on('e-m',function(){set('flip',1-v('flip'));swap({l:'r',r:'l'});say(E.mirror)});
on('e-0',function(){f.reset();['rot','flip'].forEach(function(n){set(n,0)});say(E.reset)});
f.elements.shape.addEventListener('change',function(){var s=this.value.split(':');if(s.length<2){['l','t','r','b'].forEach(function(n){set(n,0)});draw();return}
 var r=s[0]/s[1],w=c.width,h=c.height,x=0,y=0;if(w/h>r)x=(1-h*r/w)*50;else y=(1-w/r/h)*50;set('l',x);set('r',x);set('t',y);set('b',y);draw();say(E.cut)});
var st=null,box=document.getElementById('ed');function at(e){var b=c.getBoundingClientRect();return[Math.max(0,Math.min(100,(e.clientX-b.left)/b.width*100)),Math.max(0,Math.min(100,(e.clientY-b.top)/b.height*100))]}
box.addEventListener('pointerdown',function(e){st=at(e);box.setPointerCapture(e.pointerId);e.preventDefault()});
box.addEventListener('pointermove',function(e){if(!st)return;var p=at(e),x=Math.min(p[0],st[0]),X=Math.max(p[0],st[0]),y=Math.min(p[1],st[1]),Y=Math.max(p[1],st[1]);if(X-x<5||Y-y<5)return;set('l',x);set('r',100-X);set('t',y);set('b',100-Y);draw()});
box.addEventListener('pointerup',function(){st=null});
f.addEventListener('submit',function(){say(E.saving)});
"""


class ImagesMixin:
    """À mélanger dans PrivateBrowser, avec BooksMixin, FilesMixin et MediaMixin."""

    def _pictures(self) -> PI.Pictures:
        if getattr(self, '_pics', None) is None:
            self._pics = PI.Pictures(self.base_dir)
            self._img_flash = self._img_focus = ''
            self._media().convert = self._image_convert
            self._thumbs = Path(self.base_dir) / 'profiles' / 'default' / 'thumbs'
            threading.Thread(target=self._thumbs_prune, daemon=True).start()
        return self._pics

    # --- vignettes ----------------------------------------------------------------------------------
    def _ui_thumb(self, path: str, px: int) -> bytes:
        """Image réduite et redressée, en PNG ou JPEG. Appelée hors du fil principal."""
        from gi.repository import GdkPixbuf
        _f, w, h = GdkPixbuf.Pixbuf.get_file_info(path)
        k = min(1, px / max(w, h, 1))
        pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, max(1, int(w * k)) or px, max(1, int(h * k)) or px, True).apply_embedded_orientation()
        kind, opt = ('png', ([], [])) if pix.get_has_alpha() else ('jpeg', (['quality'], ['84']))
        return bytes(pix.save_to_bufferv(kind, *opt)[1])

    def _image_convert(self, path: Path, px: int) -> bytes:
        st = path.stat()
        f = self._thumbs / hashlib.sha1(f'{path}|{st.st_size}|{st.st_mtime_ns}|{px}'.encode('utf-8', 'surrogatepass')).hexdigest()
        try:
            return f.read_bytes()
        except OSError:
            pass
        data = self._ui_thumb(str(path), px)
        try:
            self._thumbs.mkdir(parents=True, exist_ok=True, mode=0o700)
            tmp = f.with_name(f'{f.name}.{threading.get_ident()}')
            tmp.write_bytes(data)
            os.replace(tmp, f)
        except OSError:
            pass                                # disque plein : la vignette s'affiche quand même
        return data

    def _thumbs_prune(self) -> None:
        try:
            files = sorted(self._thumbs.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
            for p in files[KEEP_THUMBS:]:
                p.unlink()
        except OSError:
            pass

    # --- chargement et actions ------------------------------------------------------------------------
    @staticmethod
    def _images_url(**q) -> str:
        q = {k: v for k, v in q.items() if v}
        return 'pb://images' + ('?' + urlencode(q) if q else '')

    def images_load(self, tab, url: str) -> None:
        q = parse_qs(urlsplit(url).query)
        words, key = (q.get('q') or [''])[0].strip()[:200], (q.get('web') or [''])[0]
        if key and words:
            n = (q.get('n') or ['1'])[0]
            key = self._web_search(words, max(1, min(99, int(n))) if n.isascii() and n.isdigit() else 1, (q.get('a') or [''])[0][:1000])
        if key in self._web_searches():         # les mots cherchés restent en mémoire, jamais dans l'adresse
            tab._internal_uri = WEB_PAGE + key
            tab.webview.load_html(self._render_web(self._effective_lang() or 'fr', key), None)
            return
        tab._internal_uri = self._images_url(**{k: q[k][0][:1000] for k in ('a', 't', 'q', 'edit') if q.get(k)})
        tab.webview.load_html(self.render_images_page(self._effective_lang() or 'fr', q), None)

    def handle_images_action(self, action: str, qs: dict) -> bool:
        if not action.startswith('img-'):
            return False
        tr, get = self._tf, lambda k: (qs.get(k) or [''])[0]  # noqa: E731
        if self.private_refused():
            return True
        try:
            pics = self._pictures()
            here = {k: get('v' + k) for k in ('a', 't', 'q')}
            ids = set((get('ids') or get('i')).split(',')) - {''}
            chosen = [x for x in pics.all() if x['id'] in ids] if ids else []
            msg = ''
            if action == 'img-retouch':
                self._retouch_save(pics, get('i'), RT.clean(get))
                return True
            if action == 'img-web':
                i = get('i')
                self._web_save(get('k'), int(i) if i.isascii() and i.isdigit() else -1, get('album'))
                return True
            if action == 'img-album':
                here = {'a': pics.new_album(get('va'), get('name'))}
                msg = tr('Album créé.', 'Album created.')
            elif action == 'img-add':
                folder, n = UF.resolve(self.base_dir, f"images/{get('va')}".rstrip('/')), 0
                folder.mkdir(exist_ok=True)
                for name in self._ui_pick_files(tr('Ajouter des images', 'Add images')) or []:
                    src = Path(name)
                    if src.is_file() and src.suffix.lower() in MS.IMAGE:
                        UF.copy_checked(src, UF.free_path(folder, UF.clean_name(src.name)))
                        n += 1
                msg = tr(f'{n} image(s) ajoutée(s). Les originaux restent à leur place.', f'{n} image(s) added. The originals stay where they are.')
            elif not chosen:
                raise OSError(tr('Aucune image choisie.', 'No image selected.'))
            elif action == 'img-edit':
                pics.edit(chosen[:1], tags=PI.split_tags(get('tags')), text=get('text'))
                here['p'] = pics.move(chosen[:1], get('album'))[0]
                msg = tr('Enregistré.', 'Saved.')
            elif action == 'img-tag':
                pics.edit(chosen, add=PI.split_tags(get('tags')))
                msg = tr(f'Étiquettes ajoutées à {len(chosen)} image(s).', f'Tags added to {len(chosen)} image(s).')
            elif action == 'img-move':
                pics.move(chosen, get('album'))
                msg = tr(f'{len(chosen)} image(s) déplacée(s).', f'{len(chosen)} image(s) moved.')
            elif action == 'img-trash':
                if not self._ui_confirm(tr('Mettre à la corbeille ?', 'Move to trash?'), tr(f'{len(chosen)} image(s) iront dans la corbeille de l’ordinateur.', f'{len(chosen)} image(s) will go to the computer’s trash.')):
                    return True
                n = sum(bool(self._ui_trash(UF.resolve(self.base_dir, x['rel']))) for x in chosen)
                msg = tr(f'{n} image(s) mise(s) à la corbeille.', f'{n} image(s) moved to trash.')
            self._img_flash, self._img_focus = msg, '' if here.get('p') else 'h-pics'
            tab = self.current_tab()
            if tab is not None:
                tab.load(self._images_url(**here))
        except OSError as e:
            self._message(tr('Images', 'Images'), e.strerror or str(e))
        return True

    # --- images du web ----------------------------------------------------------------------------------
    def _web_searches(self) -> dict:
        if getattr(self, '_web_found', None) is None:
            self._web_found = {}
        return self._web_found

    def _web_search(self, words: str, page: int, album: str) -> str:
        found = self._web_searches()
        for k, s in found.items():
            if (s['q'], s['n'], s['album']) == (words, page, album) and not s['err']:
                return k
        while len(found) >= 20:
            found.pop(next(iter(found)))
        key = secrets.token_hex(6)
        s = found[key] = {'q': words, 'n': page, 'album': album, 'res': None, 'more': False, 'err': '', 'busy': set(), 'saved': {}}

        def work():
            try:
                res, more, err = *WI.search(words, page), ''
            except Exception as e:
                print('image search failed:', type(e).__name__)
                res, more, err = [], False, self._tf('Le service d’images ne répond pas. Vérifiez la connexion, puis réessayez, ou utilisez un autre moteur ci-dessous.',
                                                     'The image service is not answering. Check your connection and try again, or use another engine below.')
            GLib.idle_add(done, res, more, err)

        def done(res, more, err):
            s.update(res=res, more=more, err=err)
            self._books_push(key, {'html': self._web_results(key), 'msg': err or self._web_count(s)}, WEB_PAGE)
            return False
        threading.Thread(target=work, daemon=True).start()
        return key

    def _web_count(self, s) -> str:
        n = len(s['res'] or [])
        return self._tf(f'{n} image(s) trouvée(s), page {s["n"]}.', f'{n} image(s) found, page {s["n"]}.') if n else self._tf('Aucune image. Essayez d’autres mots, ou des mots anglais.', 'No image. Try other words.')

    def _web_buttons(self, key: str, i: int) -> str:
        tr, s = self._tf, self._web_found[key]
        r = s['res'][i]
        if i in s['saved']:
            out = f"<a class='btn main' href='{href(self._images_url(p=s['saved'][i]))}'>✓ {esc(tr('Enregistrée : voir', 'Saved: view'))}<span class='vh'> {esc(r['title'])}</span></a>"
        elif i in s['busy']:
            out = f"<button type='button' class='btn' aria-disabled='true'>{esc(tr('Enregistrement…', 'Saving…'))}</button>"
        else:
            out = f"<button type='submit' class='btn main' name='i' value='{i}'>{esc(tr('Enregistrer', 'Save'))}<span class='vh'> {esc(r['title'])}</span></button>"
        if r['page']:
            out += f"<a class='btn' href='{esc(r['page'])}'>{esc(tr('Voir la page', 'View page'))}<span class='vh'> {esc(r['title'])}</span></a>"
        return out

    def _web_results(self, key: str) -> str:
        tr, s = self._tf, self._web_found[key]
        if s['res'] is None:
            return f"<p>{esc(tr('Recherche en cours…', 'Searching…'))}</p>"
        if s['err'] or not s['res']:
            return f"<p>{esc(s['err'] or self._web_count(s))}</p>"
        rows = []
        for i, r in enumerate(s['res']):
            size = f"{r['w']} × {r['h']}" if r['w'] and r['h'] else ''
            rows.append(f"<li><img loading='lazy' referrerpolicy='no-referrer' alt='' src='{esc(r['thumb'])}'><div class='in'><b>{esc(r['title'])}</b><small>{esc(' — '.join(filter(None, [r['by'], r['licence'], size])))}</small></div>"
                        f"<div class='acts' id='w{i}'>{self._web_buttons(key, i)}</div></li>")
        link = lambda n, t: f"<a class='btn' href='{href('pb://images?' + urlencode({'q': s['q'], 'web': 1, 'n': n, 'a': s['album']}))}'>{esc(t)}</a>"  # noqa: E731
        return (f"<p>{esc(self._web_count(s))}</p><ul class='web'>{''.join(rows)}</ul><div class='acts'>"
                + (link(s['n'] - 1, tr('← Images précédentes', '← Previous images')) if s['n'] > 1 else '') + (link(s['n'] + 1, tr('Images suivantes →', 'Next images →')) if s['more'] else '') + '</div>')

    def _web_save(self, key: str, i: int, album: str) -> None:
        s = self._web_searches().get(key)
        if not s or not s['res'] or not 0 <= i < len(s['res']) or i in s['busy'] or i in s['saved']:
            return
        r, tr, pics = s['res'][i], self._tf, self._pictures()
        s['album'] = album
        s['busy'].add(i)
        push = lambda msg: self._books_push(key, {'row': f'w{i}', 'rowHtml': self._web_buttons(key, i), 'msg': msg}, WEB_PAGE)  # noqa: E731
        push(tr('Enregistrement de ', 'Saving ') + r['title'])

        def work():
            try:
                res, err = WI.download(r), ''
            except WI.WebImageError as e:
                res, err = None, str(e)
            except Exception as e:
                print('image download failed:', type(e).__name__)
                res, err = None, tr('Cette image ne se télécharge pas. Essayez « Voir la page ».', 'This image cannot be downloaded. Try “View page”.')
            GLib.idle_add(done, res, err)

        def done(res, err):
            s['busy'].discard(i)
            if res:
                try:
                    s['saved'][i] = pics.add_data(res[0], r['title'] + res[1], album, r['title'], WI.credit(r))
                except OSError as e:
                    err = e.strerror or str(e)
            push(err or r['title'] + tr(' : enregistrée dans vos images.', ': saved to your images.'))
            return False
        threading.Thread(target=work, daemon=True).start()

    def _render_web(self, lang: str, key: str) -> str:
        lang, tr, s = 'en' if lang == 'en' else 'fr', self._tf, self._web_found[key]
        self._books()
        try:
            albums = self._pictures().albums()
        except OSError:
            albums = []
        title = tr('Images du web', 'Web images')
        opts = ''.join(f"<option value='{esc(a)}'{' selected' if a == s['album'] else ''}>{esc(a or tr('(sans album)', '(no album)'))}</option>" for a in ['', *albums])
        others = ''.join(f"<a class='btn' href='{esc(u.replace('{q}', quote(s['q'], safe='')))}'>{esc(n)}</a>" for n, u in WI.ENGINES)
        body = (self._local_nav(lang, 'images') + f"<h1>{esc(title)}</h1><p id='status' role='status'></p><p><a class='btn' href='{href(self._images_url(a=s['album']))}'>← {esc(tr('Mes images', 'My images'))}</a></p>"
                f"<section class='box'><form action='pb://images' method='get' role='search'><input type='hidden' name='a' value='{esc(s['album'])}'><div class='fields'><div class='big'><label for='q'>{esc(tr('Chercher des images', 'Search images'))}</label>"
                f"<input type='text' id='q' name='q' required maxlength='200' value='{esc(s['q'])}'></div><button type='submit' name='web' value='1'>{esc(tr('Chercher sur le web', 'Search the web'))}</button></div></form></section>"
                f"<section class='box' aria-labelledby='h-web'><h2 id='h-web'>{esc(tr('Images libres : ', 'Free images: ') + s['q'])}</h2>"
                f"<p class='note'>{esc(tr('Trouvées par Openverse, sans compte. L’auteur et la licence sont gardés avec l’image : respectez-les si vous la publiez.', 'Found by Openverse, no account needed. The author and licence are kept with the image: respect them if you publish it.'))}</p>"
                f"<form action='pb://action/img-web' method='get'><input type='hidden' name='k' value='{key}'><div class='fields'><div><label for='wa'>{esc(tr('Enregistrer dans l’album', 'Save to album'))}</label><select id='wa' name='album'>{opts}</select></div></div>"
                f"<div id='results'>{self._web_results(key)}</div></form></section>"
                f"<section class='box' aria-labelledby='h-oth'><h2 id='h-oth'>{esc(tr('Chercher avec un autre moteur', 'Search with another engine'))}</h2><div class='acts'>{others}</div>"
                f"<p class='note'>{esc(tr('Sur ces sites, enregistrez une image par un clic droit. Beaucoup de ces images ne sont pas libres de droits.', 'On these sites, right-click an image to save it. Many of these images are not free to reuse.'))}</p></section>")
        self._book_flash, self._book_focus = '', 'h-web'
        return self._books_html(lang, title, body, '', IMAGES_CSS, WEB_CSP)

    # --- retouches --------------------------------------------------------------------------------------
    def _retouch_save(self, pics, ident: str, p: dict) -> None:
        tr = self._tf
        x = next((x for x in pics.all() if x['id'] == ident), None)
        if x is None:
            raise OSError(tr('Image introuvable.', 'Image not found.'))
        if not RT.changed(p):
            raise OSError(tr('Aucune retouche à enregistrer.', 'Nothing to save.'))
        if getattr(self, '_retouching', False):
            return
        self._retouching, tab = True, self.current_tab()
        path = UF.resolve(self.base_dir, x['rel'])

        def work():
            data, err = None, ''
            try:
                try:
                    data = RT.render(path, p)
                except ImportError:
                    raise
                except Exception:               # HEIC, AVIF, SVG… : lus par l'interface
                    data = RT.render(self._ui_thumb(str(path), 8000), p)
            except ImportError:
                err = tr('Il manque le programme Pillow. Sous Linux, installez le paquet python3-pil.', 'Pillow is missing. On Linux, install the python3-pil package.')
            except Exception as e:
                print('retouch failed:', type(e).__name__)
                err = tr('Cette image ne peut pas être retouchée.', 'This image cannot be edited.')
            GLib.idle_add(done, data, err)

        def done(data, err):
            self._retouching = False
            if data:
                try:
                    rel = pics.add_data(data[0], x['title'] + tr(' (retouchée)', ' (edited)') + data[1], x['album'], x['text'], x['source'])
                    new = next((y for y in pics.all() if y['rel'] == rel), None)
                    if new and x['tags']:
                        pics.edit([new], add=x['tags'])
                    self._img_flash = tr('Copie retouchée enregistrée. L’original est intact.', 'Edited copy saved. The original is untouched.')
                    if tab in getattr(self, '_tabs', []) and str(getattr(tab, '_internal_uri', '') or '') == self._images_url(edit=ident):
                        tab.load(self._images_url(p=rel))
                    return False
                except OSError as e:
                    err = e.strerror or str(e)
            self._message(tr('Images', 'Images'), err)
            return False
        threading.Thread(target=work, daemon=True).start()

    def _render_retouch(self, lang: str, x: dict) -> str:
        tr = self._tf
        title = tr('Retoucher : ', 'Edit: ') + x['title']
        bar = lambda n, text: f"<label>{esc(text)} <output data-n='{n}'></output><input type='range' name='{n}' min='0' max='200' step='5' value='100'></label>"  # noqa: E731
        num = lambda n, text: f"<label>{esc(text)} <input type='number' name='{n}' min='0' max='95' value='0'></label>"  # noqa: E731
        opt = lambda rows: ''.join(f"<option value='{k}'{' selected' if on else ''}>{esc(t)}</option>" for k, t, on in rows)  # noqa: E731
        btn = lambda i, t: f"<button type='button' class='btn' id='{i}'>{esc(t)}</button>"  # noqa: E731
        body = (self._local_nav(lang, 'images') + f"<h1 id='h-ed'>{esc(title)}</h1><p id='status' role='status'></p><p><a class='btn' href='{href(self._images_url(p=x['rel']))}'>← {esc(tr('Retour à l’image', 'Back to the image'))}</a></p>"
                f"<section class='box'><div id='ed'><div class='fr'><canvas id='edc' role='img' aria-label='{esc(tr('Aperçu de ', 'Preview of ') + (x['text'] or x['title']))}'></canvas><div id='cut'><div id='txt' aria-hidden='true'></div></div></div></div>"
                f"<p class='note'>{esc(tr('Pour recadrer, tracez un rectangle sur l’image, ou utilisez les réglages ci-dessous.', 'To crop, draw a rectangle on the image, or use the settings below.'))}</p>"
                f"<form id='edf' action='pb://action/img-retouch' method='get' autocomplete='off'><input type='hidden' name='i' value='{x['id']}'><input type='hidden' name='rot' value='0'><input type='hidden' name='flip' value='0'>"
                f"<div class='acts'>{btn('e-l', tr('↺ Tourner à gauche', '↺ Rotate left'))}{btn('e-r', tr('↻ Tourner à droite', '↻ Rotate right'))}{btn('e-m', tr('⇋ Miroir', '⇋ Mirror'))}{btn('e-0', tr('Tout annuler', 'Reset all'))}"
                f"<button type='submit' class='btn main'>{esc(tr('Enregistrer une copie', 'Save a copy'))}</button></div><div class='ctl'>"
                f"<fieldset><legend>{esc(tr('Lumière et couleurs', 'Light and colours'))}</legend>{bar('br', tr('Lumière', 'Brightness'))}{bar('co', tr('Contraste', 'Contrast'))}{bar('sa', tr('Couleurs (0 = noir et blanc)', 'Colours (0 = black and white)'))}</fieldset>"
                f"<fieldset><legend>{esc(tr('Recadrer', 'Crop'))}</legend><label>{esc(tr('Forme', 'Shape'))} <select name='shape'>{opt([('', tr('Image entière', 'Whole image'), 1), ('1:1', tr('Carré', 'Square'), 0), ('4:3', '4:3', 0), ('3:4', '3:4', 0), ('16:9', '16:9', 0), ('9:16', '9:16', 0)])}</select></label>"
                f"{num('l', tr('Retirer à gauche (%)', 'Remove left (%)'))}{num('r', tr('Retirer à droite (%)', 'Remove right (%)'))}{num('t', tr('Retirer en haut (%)', 'Remove top (%)'))}{num('b', tr('Retirer en bas (%)', 'Remove bottom (%)'))}</fieldset>"
                f"<fieldset><legend>{esc(tr('Texte', 'Text'))}</legend><label>{esc(tr('Texte sur l’image', 'Text on the image'))} <input type='text' name='text' maxlength='120'></label>"
                f"<label>{esc(tr('Place', 'Position'))} <select name='pos'>{opt([('top', tr('En haut', 'Top'), 0), ('middle', tr('Au milieu', 'Middle'), 0), ('bottom', tr('En bas', 'Bottom'), 1)])}</select></label>"
                f"<label>{esc(tr('Taille', 'Size'))} <select name='size'>{opt([(6, tr('Petite', 'Small'), 0), (10, tr('Moyenne', 'Medium'), 1), (16, tr('Grande', 'Large'), 0), (24, tr('Très grande', 'Very large'), 0)])}</select></label>"
                f"<label>{esc(tr('Couleur', 'Colour'))} <select name='color'>{opt([('white', tr('Blanc', 'White'), 1), ('black', tr('Noir', 'Black'), 0), ('yellow', tr('Jaune', 'Yellow'), 0), ('red', tr('Rouge', 'Red'), 0), ('blue', tr('Bleu', 'Blue'), 0)])}</select></label></fieldset></div></form></section>")
        cfg = {'src': f"{self._media().url(x['rel'])}?px=1600", 'colors': {k: 'rgb(%d,%d,%d)' % c for k, c in RT.COLORS.items()}, 'left': tr('Tournée à gauche', 'Rotated left'), 'right': tr('Tournée à droite', 'Rotated right'),
               'mirror': tr('Miroir appliqué', 'Mirrored'), 'reset': tr('Retouches annulées', 'Edits reset'), 'cut': tr('Recadrage appliqué', 'Crop applied'), 'saving': tr('Enregistrement…', 'Saving…'),
               'bad': tr('Cette image ne peut pas être affichée.', 'This image cannot be displayed.')}
        self._book_flash, self._book_focus = '', 'h-ed'
        return self._books_html(lang, title, body, EDIT_JS.replace('__CFG__', json.dumps(cfg).replace('<', '\\u003c')), IMAGES_CSS + EDIT_CSS, CSP)

    # --- affichage --------------------------------------------------------------------------------------
    def _image_src(self, rel: str, thumb: bool) -> str:
        url, suffix = self._media().url(rel), Path(rel).suffix.lower()
        if suffix == '.svg' or (not thumb and suffix not in MS.CONVERT):
            return url
        return f'{url}?px={THUMB if thumb else LARGE}'

    def render_images_page(self, lang: str = 'fr', query=None) -> str:
        lang, tr = 'en' if lang == 'en' else 'fr', self._tf
        get = lambda k: ((query or {}).get(k) or [''])[0]  # noqa: E731
        self._books()
        pics = self._pictures()
        title = tr('Images', 'Images')
        body = [self._local_nav(lang, 'images'), f"<h1>{esc(title)}</h1><p id='status' role='status'></p>"]
        cfg = {'items': [], 'start': -1}
        if UF.app_dir(self.base_dir) is None:
            body.append(f"<section class='box'><p>{esc(tr('Choisissez d’abord votre dossier dans', 'First choose your folder in'))} <a href='pb://files'>{esc(tr('Mes fichiers', 'My files'))}</a>.</p></section>")
            return self._books_html(lang, title, ''.join(body), '', IMAGES_CSS, CSP)
        try:
            every, albums = pics.all(), pics.albums()
        except OSError as e:
            body.append(f"<section class='box'><p>{esc(str(e))}</p></section>")
            return self._books_html(lang, title, ''.join(body), '', IMAGES_CSS, CSP)
        edit = next((x for x in every if x['id'] == get('edit')), None) if get('edit') else None
        if edit:
            return self._render_retouch(lang, edit)
        album, tag, words, play = get('a').strip('/'), get('t'), get('q').strip()[:200], get('p')
        album = album if album in albums else ''
        if play and not any((album, tag, words)):
            album = next((x['album'] for x in every if x['rel'] == play), '')
        inside = lambda x, a: x['album'] == a or x['album'].startswith(a + '/')  # noqa: E731
        shown = [x for x in every if (not album or inside(x, album)) and (not tag or PI.plain(tag) in map(PI.plain, x['tags'])) and (not words or PI.matches(x, words))]
        view = ''.join(f"<input type='hidden' name='v{k}' value='{esc(v)}'>" for k, v in (('a', album), ('t', tag), ('q', words)) if v)
        vq = urlencode({'v' + k: v for k, v in (('a', album), ('t', tag), ('q', words)) if v})
        # Recherche, étiquettes
        here = f"<input type='hidden' name='a' value='{esc(album)}'>" if album else ''
        body.append(f"<section class='box'><form action='pb://images' method='get' role='search'><div class='fields'><div class='big'><label for='q'>{esc(tr('Chercher un nom, une étiquette, une description', 'Search names, tags, descriptions'))}</label>"
                    f"<input type='text' id='q' name='q' maxlength='200' value='{esc(words)}'></div><button type='submit'>{esc(tr('Chercher dans mes images', 'Search my images'))}</button>"
                    f"<button type='submit' name='web' value='1' class='btn'>{esc(tr('Chercher sur le web', 'Search the web'))}</button></div>{here}</form>")
        count = {}
        for x in every:
            for t in x['tags']:
                count.setdefault(PI.plain(t), [t, 0])[1] += 1
        if count:
            now = PI.plain(tag)
            body.append(f"<nav class='tags' aria-label='{esc(tr('Étiquettes', 'Tags'))}'>" + ''.join(
                f"<a class='btn{' main' if k == now else ''}'{' aria-current=page' if k == now else ''} href='{href(self._images_url(t=t))}'>#{esc(t)} ({n})</a>" for k, (t, n) in sorted(count.items())) + '</nav>')
        body.append('</section>')
        # Albums
        if album or tag or words:
            up = album.rpartition('/')[0]
            body.append(f"<p><a class='btn' href='{href(self._images_url(a=up))}'>← {esc(up or tr('Toutes les images', 'All images'))}</a></p>")
        subs = [] if tag or words else [a for a in albums if a.rpartition('/')[0] == album]
        body.append(f"<section class='box' aria-labelledby='h-alb'><h2 id='h-alb'>{esc(tr('Albums dans ', 'Albums in ') + album if album else tr('Albums', 'Albums'))}</h2>" if not (tag or words) else '')
        if subs:
            cards = []
            for a in subs:
                own = [x for x in every if inside(x, a)]
                pic = f"<img loading='lazy' alt='' src='{esc(self._image_src(own[0]['rel'], True))}'>" if own else "<span class='none' aria-hidden='true'>🖼</span>"
                cards.append(f"<li><a href='{href(self._images_url(a=a))}'>{pic}<span class='n'>{esc(a.rpartition('/')[2])}<small>{len(own)} {esc(tr('image(s)', 'image(s)'))}</small></span></a></li>")
            body.append(f"<ul class='alb'>{''.join(cards)}</ul>")
        if not (tag or words):
            body.append(f"<form action='pb://action/img-album' method='get'>{view}<div class='fields'><div class='big'><label for='na'>{esc(tr('Nouvel album', 'New album'))}</label><input type='text' id='na' name='name' required maxlength='80'></div>"
                        f"<button type='submit' class='btn'>{esc(tr('Créer', 'Create'))}</button></div></form></section>")
        # Images
        name = f'#{tag}' if tag else f'« {words} »' if words else album or tr('Toutes les images', 'All images')
        body.append(f"<section class='box' aria-labelledby='h-pics'><h2 id='h-pics'>{esc(name)} ({len(shown)})</h2><div class='acts'>"
                    + self._book_btn('img-add' + ('?' + esc(vq) if vq else ''), tr('Ajouter des images…', 'Add images…'))
                    + (f"<button type='button' class='btn' id='sel-all'>{esc(tr('Tout choisir', 'Select all'))}</button>" if shown else '')
                    + f"<a class='btn' href='{href('pb://files?' + urlencode({'d': 'images' + ('/' + album if album else '')}))}'>{esc(tr('Ouvrir dans Mes fichiers', 'Open in My files'))}</a></div>")
        if shown:
            rows = []
            for x in shown:
                label = ', '.join(filter(None, [x['title'], x['text'], ' '.join('#' + t for t in x['tags'])]))
                rows.append(f"<li><button type='button' class='ph' id='b-{x['id']}' aria-label='{esc(label)}'><img loading='lazy' alt='' src='{esc(self._image_src(x['rel'], True))}'><span class='cap'>{esc(x['title'])}</span></button>"
                            f"<input type='checkbox' value='{x['id']}' aria-label='{esc(tr('Choisir ', 'Select ') + x['title'])}'></li>")
            opts = ''.join(f"<option value='{esc(a)}'>{esc(a or tr('(sans album)', '(no album)'))}</option>" for a in ['', *albums])
            body.append(f"<ul class='pics'>{''.join(rows)}</ul>")
            ids = "<input type='hidden' class='ids' name='ids'>"
            body.append(f"<div id='sel' class='box' hidden role='region' aria-label='{esc(tr('Images choisies', 'Selected images'))}'><p id='sel-n'></p><div class='acts'>"
                        f"<form action='pb://action/img-move' method='get'>{ids}{view}<div class='fields'><div><label for='sa'>{esc(tr('Album', 'Album'))}</label><select id='sa' name='album'>{opts}</select></div><button type='submit' class='btn'>{esc(tr('Déplacer', 'Move'))}</button></div></form>"
                        f"<form action='pb://action/img-tag' method='get'>{ids}{view}<div class='fields'><div><label for='sg'>{esc(tr('Étiquettes (séparées par des virgules)', 'Tags (separated by commas)'))}</label><input type='text' id='sg' name='tags' required maxlength='400'></div><button type='submit' class='btn'>{esc(tr('Ajouter', 'Add'))}</button></div></form>"
                        f"<form action='pb://action/img-trash' method='get'>{ids}{view}<button type='submit' class='btn'>{esc(tr('Mettre à la corbeille', 'Move to trash'))}</button></form></div></div>")
        else:
            body.append(f"<p>{esc(tr('Aucune image ici pour le moment.', 'No image here yet.'))}</p>")
        body.append('</section>')
        if shown:
            btn = lambda i, icon, text, key, extra='': f"<button type='button' id='vw-{i}' title='{esc(text)} ({key})'{extra}><span aria-hidden='true'>{icon}</span> {esc(text)}</button>"  # noqa: E731
            viewer = (f"<div id='vw' hidden role='dialog' aria-modal='true' aria-label='{esc(tr('Visionneuse', 'Viewer'))}'><p class='ti' aria-live='polite'><span id='vw-t'></span><small id='vw-d'></small></p><div class='st'><img id='vw-i' alt=''></div>"
                      f"<p class='vh' id='vw-s' role='status'></p><form id='vw-f' hidden action='pb://action/img-edit' method='get'><input type='hidden' name='i'>{view}"
                      f"<div><label for='vt'>{esc(tr('Étiquettes (séparées par des virgules)', 'Tags (separated by commas)'))}</label><input type='text' id='vt' name='tags' maxlength='400'></div>"
                      f"<div><label for='vx'>{esc(tr('Description, lue aux personnes aveugles', 'Description, read to blind people'))}</label><textarea id='vx' name='text' rows='2' cols='40' maxlength='2000'></textarea></div>"
                      f"<div><label for='va'>{esc(tr('Album', 'Album'))}</label><select id='va' name='album'>{opts}</select></div><button type='submit' class='btn main'>{esc(tr('Enregistrer', 'Save'))}</button></form><div class='tb'>"
                      + btn('b', '◀', tr('Précédente', 'Previous'), '←') + btn('n', '▶', tr('Suivante', 'Next'), '→') + btn('m', '−', tr('Réduire', 'Zoom out'), '-') + btn('z', '+', tr('Agrandir', 'Zoom in'), '+')
                      + btn('r', '↻', tr('Tourner', 'Rotate'), 'R') + btn('p', '⏵', tr('Diaporama', 'Slideshow'), 'D', " aria-pressed='false'") + btn('u', '⛶', tr('Plein écran', 'Full screen'), 'F')
                      + btn('e', '🏷', tr('Étiquettes et description', 'Tags and description'), 'I', " aria-expanded='false' aria-controls='vw-f'") + btn('x', '✎', tr('Retoucher', 'Edit'), 'E') + btn('c', '✕', tr('Fermer', 'Close'), 'Échap') + '</div></div>')
            cfg = {'items': [{'i': x['id'], 't': x['title'], 'a': x['text'], 's': x['source'], 'g': x['tags'], 'b': x['album'], 'u': self._image_src(x['rel'], False)} for x in shown],
                   'start': next((i for i, x in enumerate(shown) if x['rel'] == play), -1)}
        else:
            viewer = ''
        cfg.update(selected=tr(' image(s) choisie(s)', ' image(s) selected'), stopped=tr('Diaporama arrêté', 'Slideshow stopped'), playing=tr('Diaporama en cours', 'Slideshow playing'),
                   bad=tr('Cette image ne peut pas être affichée.', 'This image cannot be displayed.'))
        self._book_flash, self._book_focus, self._img_flash, self._img_focus = self._img_flash, self._img_focus, '', ''
        script = IMAGES_JS.replace('__CFG__', json.dumps(cfg).replace('<', '\\u003c'))
        page = self._books_html(lang, title, ''.join(body), script, IMAGES_CSS, CSP)
        return page.replace('</div><script>', '</div>' + viewer + '<script>', 1)      # hors de .wrap, rendu inerte pendant la lecture
