"""Publications des réseaux sociaux : reconnaître le site, lire la publication affichée, enregistrer vidéo, musique, images et texte.

La page n'est lue que lorsque l'utilisateur le demande. Tout ce qu'elle renvoie est contrôlé ici avant usage."""
from __future__ import annotations

import os
import re
import shutil
import tempfile
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from core import userfiles as UF
from core.outside import _open, _public
from core.webimages import kind

# nom : (domaines du site, morceaux d'adresse d'une publication)
NETWORKS = {
    'Facebook': (('facebook.com', 'fb.watch'), r'/posts/|/videos?/|/reel/|/watch/?\?|/permalink|story_fbid=|/photo|/share/|fb\.watch/\w'),
    'Instagram': (('instagram.com',), r'/(?:p|reels?|tv)/[\w-]+|/stories/'),
    'TikTok': (('tiktok.com',), r'/(?:video|photo)/\d+|//v[mt]\.tiktok\.com/\w|/t/\w'),
    'X': (('x.com', 'twitter.com'), r'/status/\d+'),
    'Threads': (('threads.net', 'threads.com'), r'/post/[\w-]+'),
    'Reddit': (('reddit.com', 'redd.it'), r'/comments/|/s/\w|v\.redd\.it/\w'),
    'Pinterest': (('pinterest.com', 'pinterest.fr', 'pin.it'), r'/pin/|pin\.it/\w'),
    'LinkedIn': (('linkedin.com',), r'/posts/|/feed/update/|/events/'),
    'Bluesky': (('bsky.app',), r'/post/\w+'),
    'Telegram': (('t.me',), r't\.me/(?:s/)?\w+/\d+'),
    'VK': (('vk.com', 'vk.ru', 'vkvideo.ru'), r'wall-?\d+_\d+|video-?\d+_\d+|clip-?\d+_\d+'),
    'Tumblr': (('tumblr.com',), r'/\d{8,}|/post/\d+'),
    'Snapchat': (('snapchat.com',), r'/spotlight/'),
    'Truth Social': (('truthsocial.com',), r'/posts/\d+|/@\w+/\d+'),
    'Twitch': (('twitch.tv',), r'/videos/\d+|/clip/|clips\.twitch\.tv/\w'),
    'SoundCloud': (('soundcloud.com',), r'soundcloud\.com/[\w-]+/[\w-]+'),
}
VIDEO = re.compile(r'/(?:videos?|reels?|tv|clip|spotlight)/|/watch/?\?|fb\.watch/|/video-?\d|/clip-?\d')      # adresse d'une vidéo, même si la page ne montre pas encore son lecteur
MAX_IMAGES, MAX_BYTES, MAX_TEXT = 30, 40 * 1024 * 1024, 1_000_000

# Rend la publication affichée au milieu de l'écran. Aucun changement dans la page.
GRAB_JS = r"""(function(){try{
var W=innerWidth,H=innerHeight,h=location.hostname,P=null;      // P : point du clic droit, sinon milieu de l'écran
function on(e){var r=e.getBoundingClientRect(),w=Math.min(r.right,W)-Math.max(r.left,0),t=Math.min(r.bottom,H)-Math.max(r.top,0);return w>0&&t>0?w*t:0}
function all(s,r){return [].slice.call((r||document).querySelectorAll(s))}
var POST='article,[role=article],[data-testid=tweet],[data-e2e=recommend-list-item-container],[aria-posinset],shreddit-post,.feed-shared-update-v2,[data-testid^=feedItem],[data-testid^=postThreadItem],.tgme_widget_message,._post,.status';
var LINK=/\/(posts|videos?|reels?|p|tv|status|photo|post|comments|pin|permalink|feed\/update|clip|spotlight|stories)\/|story_fbid=|\/permalink\.php|\/watch\/?\?|\/photo\/?\?|t\.me\/\w+\/\d+|wall-?\d+_\d+/;
var boxes=all('[role=dialog],dialog[open]').filter(function(d){return on(d)>W*H*0.2&&(d.querySelector(POST)||(d.querySelector('video,img')&&!/cookie/i.test(d.textContent)))}),root=boxes.length?boxes[boxes.length-1]:document;
var c=all(POST,root).filter(on);
c=c.filter(function(e){return !c.some(function(o){return o!==e&&o.contains(e)})});
function links(e){var a=all('a[href]',e).filter(function(x){return LINK.test(x.href)&&!/\/(analytics|photo_tagging|likes|retweets|quotes)$/.test(x.href)});
 return a.filter(function(x){return x.querySelector('time')}).concat(a).map(function(x){return x.href})}
function at(e){var r=e.getBoundingClientRect();return P&&r.top<=P[1]&&r.bottom>=P[1]&&r.left<=P[0]&&r.right>=P[0]}
var here=LINK.test(location.href),key=(location.href.match(/\/(?:status|p|reels?|video|photo|post|pin|comments|posts)\/([\w:.-]+)/)||[])[1],post=null,best=-1;
c.forEach(function(e){var r=e.getBoundingClientRect(),mid=r.top<=H/2&&r.bottom>=H/2&&r.left<=W/2&&r.right>=W/2,s=on(e)+(mid?W*H:0);
 if(key&&links(e).some(function(u){return u.indexOf(key)>=0}))s+=3*W*H;if(at(e))s+=9*W*H;if(s>best){best=s;post=e}});
var area=post||(boxes.length?root:document.querySelector('main,[role=main]')||document.body);
var url=here?location.href:'',l=post?links(post):[];
if(post&&(!url||(key&&l.length&&!l.some(function(u){return u.indexOf(key)>=0})&&c.length>1&&!boxes.length)))url=l[0]||url;
if(!url&&/tiktok\.com$/.test(h)){var x=area.querySelector('[id^=xgwrapper-]'),n=x&&(x.id.match(/(\d{15,})$/)||[])[1],a=area.querySelector('a[href*="/@"]'),u=a&&(a.getAttribute('href').match(/@[\w.]+/)||[])[0];if(n&&u)url='https://www.tiktok.com/'+u+'/video/'+n}
if(/(^|\.)facebook\.com$/.test(h)&&!LINK.test(url)){var fv=all('[data-video-id]',area),f1=fv.filter(at)[0]||fv[0],fi=f1&&f1.getAttribute('data-video-id');if(/^\d+$/.test(fi||''))url='https://www.facebook.com/watch/?v='+fi}
var sp=post&&post.getAttribute('permalink');if(sp)url=new URL(sp,location.href).href;
function txt(e){return (e.innerText||e.textContent||'').replace(/[ \t]+\n/g,'\n').trim()}
function first(s){var r=all(s,area).filter(function(e){return txt(e)});r=r.filter(function(e){return !r.some(function(o){return o!==e&&o.contains(e)})});return r}
var T=first('[data-testid=tweetText],[data-ad-preview=message],[data-ad-comet-preview=message],[data-ad-rendering-role=story_message],[data-e2e=browse-video-desc],[data-e2e=video-desc],[data-testid=postText],.update-components-text,.tgme_widget_message_text,[slot=text-body],[slot=title],.wall_post_text,.status__content');
if(/(^|\.)(x|twitter)\.com$/.test(h))T=T.slice(0,1);
var text=T.map(txt).join('\n\n');
var meta=function(n){var m=document.querySelector('meta[property="'+n+'"],meta[name="'+n+'"]');return m?m.content:''};
if(!text&&here&&!post)text=meta('og:description')||meta('description');
if(!T.length&&!text)text=first('h1').map(txt).join('\n\n');
if(!text)text=first('[dir=auto]').map(txt).sort(function(a,b){return b.length-a.length})[0]||'';
if(!text&&here)text=meta('og:description')||meta('description');
var sel=String(getSelection()||'').trim();if(sel)text=sel;
var A=area.querySelector('[data-testid=User-Name] a,[data-e2e=video-author-uniqueid],[data-e2e=browse-username],[data-ad-rendering-role=profile_name],.tgme_widget_message_owner_name,.update-components-actor__name,h2 a,h3 a,h4 a');
if(!A)A=first('header a[href],a[href^="/profile/"]')[0];
var by=A?txt(A).split('\n')[0]:(area.getAttribute&&area.getAttribute('author'))||'';
var tm=area.querySelector('time[datetime]');
var im=all('img',area).filter(function(i){var r=i.getBoundingClientRect(),w=i.naturalWidth||r.width,t=i.naturalHeight||r.height;
 return w>=200&&t>=150&&r.width>=100&&!/emoji|profile_images|avatar|static\.xx|rsrc\.php/.test(i.currentSrc||i.src)&&!i.closest('[data-testid=videoPlayer]')}).map(function(i){
 var b=i.currentSrc||i.src,m=0;(i.srcset||'').split(/,\s+/).forEach(function(s){var p=s.trim().split(/\s+/),n=parseFloat(p[1])||0;if(n>m){m=n;b=p[0]}});return {u:new URL(b,location.href).href,a:(i.alt||'').slice(0,300)}});
all('.tgme_widget_message_photo_wrap',area).forEach(function(e){var m=(e.style.backgroundImage||'').match(/url\(["']?(https:[^"')]+)/);if(m)im.push({u:m[1],a:''})});
var v=!!area.querySelector('video,[data-testid=videoPlayer],.tgme_widget_message_video_player,shreddit-player,shreddit-player-2');
return JSON.stringify({url:url||location.href,exact:!!url,by:by,date:tm?tm.getAttribute('datetime'):'',text:text,images:im,video:v,title:document.title})
}catch(e){return JSON.stringify({url:location.href,error:String(e)})}})()"""


# Certains réseaux (Facebook) remplacent le clic droit sur les vidéos par leur propre menu : celui du navigateur reste disponible.
MENU_JS = '(function(){if(!/(^|\\.)(' + '|'.join(re.escape(d) for hosts, _p in NETWORKS.values() for d in hosts) + r''')$/.test(location.hostname))return;
addEventListener('contextmenu',function(e){try{if(document.elementsFromPoint(e.clientX,e.clientY).some(function(x){return x.tagName==='VIDEO'||x.tagName==='IMG'}))e.stopImmediatePropagation()}catch(_){}},true)})()'''


def grab_js(point=None) -> str:
    """point : (x, y) du clic droit dans la page, pour prendre la publication cliquée."""
    return GRAB_JS.replace('P=null;', f'P=[{int(point[0])},{int(point[1])}];', 1) if point else GRAB_JS


def _host(url: str) -> str:
    try:
        return (urlsplit(url).hostname or '').lower()
    except ValueError:
        return ''


def network(url: str) -> str:
    """Nom du réseau social de cette adresse, '' pour un autre site."""
    h = _host(url)
    if not str(url).startswith(('https://', 'http://')):
        return ''
    return next((n for n, (hosts, _p) in NETWORKS.items() if any(h == d or h.endswith('.' + d) for d in hosts)), '')


def is_post(url: str) -> bool:
    n = network(url)
    return bool(n and re.search(NETWORKS[n][1], url))


def clean(url: str) -> str:
    """Adresse sans les paramètres de suivi."""
    u = urlsplit(url)
    q = [(k, v) for k, v in parse_qsl(u.query) if k in ('v', 'story_fbid', 'id', 'fbid', 'set', 'z', 'w', 'comment_id')]
    return urlunsplit((u.scheme, u.netloc, u.path, urlencode(q), ''))


def big(url: str) -> str:
    """La plus grande version de l'image, quand le site l'indique dans l'adresse."""
    if _host(url) == 'pbs.twimg.com' and '/media/' in url:
        u = urlsplit(url)
        q = dict(parse_qsl(u.query))
        return urlunsplit((u.scheme, u.netloc, u.path, urlencode({**q, 'name': 'orig'}), ''))
    if _host(url) == 'i.pinimg.com':
        return re.sub(r'(pinimg\.com)/\d+x\d*(?:_\w+)?/', r'\1/originals/', url)
    return url


def read(d, page_url: str) -> dict:
    """Publication renvoyée par la page, contrôlée. L'adresse reste sur le même réseau."""
    d = d if isinstance(d, dict) else {}
    line = lambda v, n: re.sub(r'\s+', ' ', v if isinstance(v, str) else '').strip()[:n]  # noqa: E731
    url = d.get('url') if isinstance(d.get('url'), str) else ''
    url = url if network(url) and network(url) == network(page_url) else page_url
    images, seen = [], set()
    for x in d.get('images') if isinstance(d.get('images'), list) else []:
        src = x.get('u') if isinstance(x, dict) else ''
        if not isinstance(src, str) or not re.match(r'https://[^\s"\'<>]+$', src) or src in seen:
            continue
        seen.add(src)
        images.append({'url': src, 'alt': line(x.get('a'), 300)})
    text = d.get('text') if isinstance(d.get('text'), str) else ''
    if re.match(r'.{0,40}(problèmes? pour lire|trouble playing)', text):       # message du lecteur de Facebook, pas la publication
        text = ''
    who = re.search(r'/@([\w.-]+)/|(?:x|twitter)\.com/(\w+)/status/', url)
    return {'net': network(url), 'url': clean(url), 'post': is_post(url), 'by': line(d.get('by'), 80) or (who and (who[1] or who[2])) or '', 'date': line(d.get('date'), 40),
            'text': re.sub(r'\n{3,}', '\n\n', text.replace('\r', '')).strip()[:MAX_TEXT], 'video': bool(d.get('video') or (is_post(url) and VIDEO.search(url))), 'images': images[:MAX_IMAGES]}


def read_page(d, page_url: str, text: str = '') -> dict:
    """Page d'un site qui n'est pas un réseau social : mêmes choix, avec le texte de l'article."""
    from core.videotext import is_video, youtube_id
    d, vid = d if isinstance(d, dict) else {}, youtube_id(page_url)
    p = read({**d, 'url': '', 'text': text, 'by': d.get('title')}, page_url)
    return {**p, 'net': _host(page_url).removeprefix('www.'), 'url': f'https://www.youtube.com/watch?v={vid}' if vid else page_url, 'post': True,
            'video': p['video'] or is_video(page_url)}


def name(p: dict) -> str:
    """Nom de fichier : « Instagram - auteur - début du texte »."""
    words = re.sub(r'https?://\S+|#', '', p['text']).split('\n')[0].strip() if network(p['url']) else ''
    return UF.clean_name(' - '.join(filter(None, [p['net'], p['by'], words[:60]])), 'Publication', 110)


def document(p: dict) -> str:
    head = [p['net'] + (' - ' + p['by'] if p['by'] else ''), p['date'], p['url']]
    return '\n'.join(x for x in head if x) + '\n\n' + p['text'] + '\n'


def _image(url: str) -> tuple[bytes, str]:
    for u in dict.fromkeys((big(url), url)):
        if not u.startswith('https://') or not _public(u):
            continue
        try:
            with _open(urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0', 'Accept': 'image/jpeg,image/png,image/webp,image/gif'}), timeout=30) as r:
                data = r.read(MAX_BYTES + 1)
        except (OSError, ValueError):
            continue
        if len(data) <= MAX_BYTES and kind(data):
            return data, kind(data)
    return b'', ''


def fetch_images(p: dict) -> list[dict]:
    """Images de la publication, lues une fois : {data, ext, alt}. Celles qui échouent sont laissées de côté."""
    with ThreadPoolExecutor(6) as pool:
        got = list(pool.map(lambda x: _image(x['url']), p['images']))
    out, seen = [], set()
    for x, (data, ext) in zip(p['images'], got):
        if data and data not in seen:
            seen.add(data)
            out.append({'data': data, 'ext': ext, 'alt': x['alt']})
    return out


def write_new(folder: Path, filename: str, data: bytes) -> Path:
    """Écrit sans jamais remplacer un fichier."""
    while True:
        path = UF.free_path(folder, filename)
        try:
            with open(path, 'xb') as f:
                f.write(data)
            return path
        except FileExistsError:
            continue


def cookie_file(cookies: list[dict], url: str) -> str:
    """Fichier temporaire (lisible par l'utilisateur seul) avec les cookies de ce réseau, et d'aucun autre site. À effacer par l'appelant."""
    hosts = NETWORKS[network(url)][0] if network(url) else (re.sub(r'^(www|m)\.', '', _host(url)),)
    rows = {}
    for c in cookies:
        d = str(c.get('domain') or '').lower()
        bare = d.lstrip('.')
        if any(bare == h or bare.endswith('.' + h) for h in hosts) and not re.search(r'[\t\r\n]', f"{c['name']}{c['value']}{c.get('path')}"):
            rows[(d, c.get('path'), c['name'])] = '\t'.join([d, 'TRUE' if d.startswith('.') else 'FALSE', c.get('path') or '/',
                                                            'TRUE' if c.get('secure') else 'FALSE', str(int(time.time()) + 86400), c['name'], c['value']])
    if not rows:
        return ''
    fd, path = tempfile.mkstemp(prefix='pb-', suffix='.txt')        # 0600
    with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as f:
        f.write('# Netscape HTTP Cookie File\n' + '\n'.join(rows.values()) + '\n')
    return path


def save_media(p: dict, fmt: str, folder: Path, cookies: list[dict] | None = None) -> list[Path]:
    """Vidéo ('mp4') ou son ('mp3') de la publication. Préparé à part, puis rangé sans remplacer un fichier."""
    from core.videos import download_media
    jar, work = '', tempfile.mkdtemp(prefix='.pb-', dir=folder)
    try:
        jar = cookie_file(cookies, p['url']) if cookies else ''
        # Lien collé : ni auteur ni texte, le titre donné par le site sert de nom.
        download_media(p['url'], fmt, work, name=name(p) if p['by'] or p['text'] else name(p) + ' - \0', cookies=jar)
        out = []
        for f in sorted(Path(work).iterdir()):
            if f.is_file() and f.suffix.lower() not in ('.part', '.ytdl'):
                to = UF.free_path(folder, f.name)
                os.rename(f, to)
                out.append(to)
        if not out:
            raise RuntimeError('No video found')
        return out
    finally:
        if jar:
            os.unlink(jar)
        shutil.rmtree(work, ignore_errors=True)


def why(error: str) -> str:
    """Code court pour l'erreur de yt-dlp : 'none' (pas de vidéo), 'login' ou 'other'."""
    e = error.lower()
    if re.search(r'log.?in|logged|cookies|authenticat|private|rate.?limit|empty media response|sensitive|nsfw|age.?restrict', e):
        return 'login'
    return 'none' if re.search(r'no video|no media|unsupported url|no formats|there is no video', e) else 'other'
