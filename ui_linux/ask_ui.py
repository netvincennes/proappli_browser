"""Carnet IA dans la barre de gauche : discussion sur la page ou sur un projet, sources, résumés, quiz, podcast. Et la page pb://quiz.

Partagé par les versions GTK et Qt. L’IA est locale ; ce qu'elle écrit reste dans le dossier de l'utilisateur."""
from __future__ import annotations

import json
import re
import tempfile
import threading
import urllib.request
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from gi.repository import GLib

from core import ai, ai_choice as AC, ai_server as SV, books as B, critique as CR, engine, notebook as NB, outside as OUT, tomd, userfiles as UF, videotext as VT
from core.memory import chunks
from ui_linux.books_ui import esc

# Texte utile de la page, structure comprise, sans menus ni publicités évidentes. La page n'est pas modifiée.
PAGE_JS = """(function(){try{var d=document,b=d.querySelector('article')||d.querySelector('main')||d.querySelector('[role=main]');
if(!b||(b.innerText||'').length<500)b=d.body;var c=b.cloneNode(true);
c.querySelectorAll('script,style,noscript,template,svg,iframe,nav,aside,form,button,input,select,textarea,[hidden],[aria-hidden=true],[role=navigation],[role=banner],[role=contentinfo]').forEach(function(e){e.remove()});
if(b===d.body)c.querySelectorAll('header,footer').forEach(function(e){e.remove()});
return JSON.stringify({t:d.title||'',h:c.innerHTML.slice(0,4000000)})}catch(e){return '{}'}})()"""

ASK_CSS = """
body{font-size:15px}.wrap{max-width:none;padding:8px}h1{font-size:1.15em;margin:.2em 0}h2{font-size:1em;margin:.9em 0 .3em}
.row{display:flex;gap:6px;flex-wrap:wrap;margin:6px 0;justify-content:flex-start}.row .btn{margin:0}.row select{flex:1 1 100%}.row select,.row input,textarea{flex:1;min-width:0;width:100%;box-sizing:border-box;font:inherit;padding:7px;border-radius:8px}
.btn{padding:7px 10px;font-size:.93em}.q{font-weight:700;margin:12px 0 2px}.a{margin:0 0 4px;line-height:1.5;overflow-wrap:anywhere}.a ul{padding-left:1.2em;margin:.3em 0}
.cit{border:0;background:#1d4ed8;color:#fff;border-radius:9px;padding:0 6px;font:inherit;font-size:.8em;font-weight:700;cursor:pointer;margin:0 1px}
details{margin:4px 0;border:1px solid #94a3b8;border-radius:8px;padding:4px 8px}details p{margin:.4em 0;font-size:.93em;overflow-wrap:anywhere}mark{background:#fde68a;color:#111}
.near{opacity:.75}ul.made{list-style:none;padding:0;margin:0}ul.made li{margin:4px 0}.note{font-size:.88em}
"""
ASK_JS = """
document.addEventListener('click',function(e){var b=e.target.closest('[data-open]');if(!b)return;var d=document.getElementById(b.dataset.open);if(d){d.open=true;d.querySelector('summary').focus()}});
var T=document.getElementById('nq');if(T)T.addEventListener('keydown',function(e){if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();if(T.value.trim())T.form.requestSubmit()}});
var L=document.getElementById('live');if(L)L.scrollIntoView({block:'end'});
window.__pbNb=function(d){var o=document.getElementById('live');if(o&&d.text!==undefined){o.textContent=d.text;o.scrollIntoView({block:'end'})}if(d.msg)say(d.msg)};
"""
QUIZ_JS = """
var mode='',L=[],N=0,i=0,score=0,bad=[],back={},box=document.getElementById('play'),all=Q.map(function(q,n){return n});
function el(t,x,c){var e=document.createElement(t);if(x!==undefined)e.textContent=x;if(c)e.className=c;return e}
function btn(x,f,c){var b=el('button',x,c||'btn');b.type='button';b.onclick=f;return b}
function head(x){var h=el('h2',x);h.tabIndex=-1;box.append(h);return h}
function menu(){box.textContent='';var h=head(W.how);[['learn',W.learn,W.learnTip],['test',W.test,W.testTip]].forEach(function(m){
  var d=el('div',undefined,'acts');d.append(btn(m[1],function(){run(m[0],all)},'btn main'),el('span',m[2]));box.append(d)});return h}
function run(m,list){mode=m;L=list.slice();N=L.length;i=score=0;bad=[];back={};show()}
function again(n){if(mode==='learn'&&!back[n]){back[n]=1;L.push(n)}}     // une question ratée revient à la fin
function end(){box.textContent='';var h=head(W.end.replace('{s}',score).replace('{n}',N));
 if(mode==='learn')box.append(el('p',W.first));
 else if(bad.length){box.append(el('h3',W.mistakes));var u=el('ul');bad.forEach(function(b){var q=Q[b[0]],l=el('li');l.append(el('strong',q.q));
   if(b[1])l.append(el('p',W.yours+' '+b[1]));l.append(el('p',W.right+' '+(q.good||q.why)));if(q.why&&q.why!==q.good)l.append(el('p',q.why));u.append(l)});box.append(u)}
 var a=el('div',undefined,'acts');if(mode==='test'&&bad.length)a.append(btn(W.redo,function(){run('learn',bad.map(function(b){return b[0]}))},'btn main'));a.append(btn(W.again,function(){menu().focus()}));box.append(a);h.focus()}
function show(){box.textContent='';if(i>=L.length)return end();
 var n=L[i],q=Q[n],old=i>=N,h=head(old?W.back:W.q.replace('{i}',i+1).replace('{n}',N)),tries=0;
 var out=el('div');out.setAttribute('role','status');
 function go(){i++;show()}
 function next(){var a=el('div',undefined,'acts');a.append(btn(i+1<L.length?W.next:W.finish,go));box.append(a);a.firstChild.focus()}
 if(q.type==='qcm_simple'&&q.options.length){var f=el('form'),s=el('fieldset');s.append(el('legend',q.q,'big'));
  q.options.forEach(function(o,k){var b=el('label',undefined,'opt'),r=el('input');r.type='radio';r.name='o';r.value=k;r.required=true;b.append(r,' '+o);s.append(b)});
  var v=el('button',mode==='learn'?W.check:i+1<L.length?W.next:W.finish);v.type='submit';f.append(s,v);box.append(f,out);
  var close=function(ok){s.disabled=true;v.remove();s.querySelectorAll('label').forEach(function(b,k){if(q.options[k]===q.good)b.classList.add('ok')});
   out.textContent='';out.append(el('p',ok?W.ok:W.answer+' '+q.good),el('p',q.why));next()};
  f.onsubmit=function(e){e.preventDefault();var c=f.querySelector('input:checked');if(!c)return;var ok=q.options[c.value]===q.good;
   if(ok&&!tries&&!old)score++;
   if(mode==='test'){if(!ok)bad.push([n,q.options[c.value]]);return go()}
   if(ok)return close(true);
   tries++;again(n);c.checked=false;c.disabled=true;c.parentNode.classList.add('ko');
   out.textContent='';out.append(el('p',W.retry));var a=el('div',undefined,'acts');a.append(btn(W.see,function(){close(false)}));out.append(a);
   var r=s.querySelector('input:not(:disabled)');if(r)r.focus()}}
 else{box.append(el('p',q.q,'big'));var a=el('div',undefined,'acts');a.append(btn(W.reveal,function(){a.remove();out.append(el('p',q.good||q.why,'big'));if(q.good&&q.why&&q.why!==q.good)out.append(el('p',q.why));
   var c=el('div',undefined,'acts');c.append(btn(W.knew,function(){if(!old)score++;go()}),btn(W.no,function(){again(n);if(mode==='test')bad.push([n,'']);go()}));box.append(c);c.firstChild.focus()}));box.append(a,out)}
 h.focus()}
menu();
"""
QUIZ_CSS = '.big{font-size:1.25em;font-weight:700}fieldset{border:0;padding:0;margin:0}.opt{display:block;border:2px solid #94a3b8;border-radius:10px;padding:10px;margin:8px 0;cursor:pointer}.opt.ok{border-color:#15803d;outline:2px solid #15803d}.opt.ok::after{content:" ✓"}.opt.ko{border-color:#b91c1c;border-style:dashed}.opt.ko::after{content:" ✗"}'


def pick(parts: list[str], question: str, title: str, limit: int = ai.PASSAGE) -> list[dict]:
    """Passages d'une page les plus proches de la question ; son début si rien ne correspond."""
    words = {w[:6] for w in re.findall(r'\w{3,}', question.casefold()) if w not in ai._STOP}
    rank = sorted(range(len(parts)), key=lambda i: (-sum(w in parts[i].casefold() for w in words), i))
    out, size = [], 0
    for i in rank:
        if size + len(parts[i]) > limit:
            break
        out.append(i)
        size += len(parts[i])
    return [{'rel': '', 'n': i, 'title': title, 'text': parts[i]} for i in sorted(out)]


class AskMixin:
    """L'interface fournit _ui_ask_panel() (objet avec load_html, run_javascript, focus, visible), _ui_ask_show(oui) et _ui_page_js(js, suite)."""

    def _nb(self) -> dict:
        if getattr(self, '_nb_state', None) is None:
            self._memory()
            try:
                saved = json.loads(self._nb_file().read_text('utf-8'))
            except (OSError, ValueError):
                saved = {}
            self._nb_state = {'scope': 'page', 'model': str(saved.get('model') or ''), 'critical': saved.get('critical') is True, 'talks': saved.get('talks') if isinstance(saved.get('talks'), dict) else {},
                              'page': [], 'busy': '', 'stop': threading.Event(), 'flash': '', 'focus': ''}
        return self._nb_state

    def _nb_file(self) -> Path:
        return Path(self.base_dir) / 'profiles' / 'default' / 'index' / 'discussions.json'

    def _nb_store(self) -> None:
        st = self._nb()
        talks = {k: v[-30:] for k, v in st['talks'].items() if v}
        try:
            self._nb_file().parent.mkdir(parents=True, exist_ok=True)
            UF.write_json(self._nb_file(), {'model': st['model'], 'critical': st['critical'], 'talks': talks})
        except OSError as e:
            print('discussion not saved:', e)

    def _nb_talk(self) -> list:
        """Discussion en cours. Celle d'une page n'est jamais enregistrée."""
        st = self._nb()
        return st['page'] if st['scope'] == 'page' else st['talks'].setdefault(st['scope'], [])

    def _nb_project(self) -> str:
        s = self._nb()['scope']
        return s[7:] if s.startswith('projet:') and s[7:] in UF.projects(self.base_dir) else ''

    def _nb_say(self, msg: str = '', focus: str = '') -> None:
        """Réaffiche le carnet, depuis n'importe quel fil."""
        def run():
            st = self._nb()
            st['flash'], st['focus'] = msg or st['flash'], focus or st['focus']
            panel = self._ui_ask_panel()
            if panel.visible():
                panel.load_html(self.render_ask_panel(self._effective_lang() or 'fr'))
            elif msg:
                self._announce(msg)
            return False
        GLib.idle_add(run)

    def _nb_push(self, **d) -> None:
        def run():
            panel = self._ui_ask_panel()
            if panel.visible():
                panel.run_javascript(self._js('__pbNb', d))
            return False
        GLib.idle_add(run)

    def toggle_ask(self, show=None) -> None:
        panel = self._ui_ask_panel()
        show = not panel.visible() if show is None else show
        self._ui_ask_show(show)
        if show:
            self._nb_say(focus='nq')

    # --- travaux, un seul à la fois ------------------------------------------------------------------
    def _nb_run(self, label: str, job) -> None:
        st = self._nb()
        if st['busy']:
            raise OSError(self._tf('L’IA travaille déjà. Attendez, ou touchez « Arrêter ».', 'The AI is already working. Wait, or press “Stop”.'))
        st['busy'], st['stop'] = label, threading.Event()
        self._nb_say(label)

        def work():
            msg, focus = '', ''
            try:
                msg, focus = job(st['stop']) or ('', '')
            except InterruptedError:
                msg = self._tf('Arrêté.', 'Stopped.')
            except OSError as e:
                msg = e.strerror or str(e)
            except Exception as e:
                print('notebook:', repr(e))
                msg = self._tf('Cela a échoué : ', 'This failed: ') + repr(e)[:160]
            st['busy'] = ''
            self._nb_say(msg, focus)
        threading.Thread(target=work, daemon=True).start()

    def _nb_account(self) -> dict:
        """Compte OpenRouter, lu une fois ; {} s'il n'y en a pas."""
        st = self._nb()
        if 'remote' not in st:
            st['remote'] = AC.account(self.base_dir)
        return st['remote']

    def _nb_remote(self) -> bool:
        """L'IA choisie est-elle sur Internet ?"""
        return self._nb()['model'] == ai.REMOTE and bool(self._nb_account().get('model'))

    def _nb_server(self) -> dict:
        """Serveur d'IA de l'utilisateur, lu une fois ; {} s'il n'y en a pas."""
        st = self._nb()
        if 'server' not in st:
            st['server'] = SV.load(self.base_dir)
        return st['server']

    def _nb_far(self) -> str:
        """Où travaille l'IA choisie : 'openrouter', 'serveur', ou '' (cet ordinateur)."""
        if self._nb_remote():
            return 'openrouter'
        return 'serveur' if self._nb()['model'] == ai.SERVER and self._nb_server().get('model') else ''

    def _nb_model(self):
        """Nom du modèle local, ou réglages du serveur ou du compte OpenRouter si l'utilisateur l'a choisi."""
        if self._nb_remote():
            return self._nb_account()
        if self._nb_far():
            return self._nb_server()
        known, st = ai.models(), self._nb()
        if not known:
            raise OSError(self._ai_none())
        return st['model'] if st['model'] in known else ai.default(known)

    def _ai_none(self) -> str:
        return self._tf('Aucune IA sur cet ordinateur. Ouvrez le Carnet IA et touchez « Installer l’IA ».', 'No AI on this computer. Open the AI notebook and press “Install the AI”.')

    def handle_ask_action(self, action: str, qs: dict) -> bool:
        if not action.startswith('nb-'):
            return False
        get = lambda k: (qs.get(k) or [''])[0]  # noqa: E731
        try:
            self._ask_action(action[3:], get)
        except UF.FilesUnavailable as e:
            self._nb_say(self._tf(str(e), f'Your files folder was not found: {e.path}.'))
        except OSError as e:
            self._nb_say(e.strerror or str(e))
        except Exception as e:
            print('ask action failed:', action, repr(e))
            self._nb_say(self._tf('Cette action a échoué : ', 'This action failed: ') + repr(e)[:160])
        return True

    def _ask_action(self, action, get) -> None:
        tr, st = self._tf, self._nb()
        if action == 'show':
            self.toggle_ask(True)
        elif action == 'stop':
            st['stop'].set()
        elif action == 'scope':
            if st['busy']:
                raise OSError(tr('Attendez la fin du travail en cours, ou touchez « Arrêter ».', 'Wait for the current job, or press “Stop”.'))
            st['scope'] = get('s') or 'page'
            if get('m'):
                st['model'] = get('m')
                self._nb_store()
            st['view'] = ''
            self._nb_say(tr('Choix enregistré.', 'Choice saved.'), 'nq')
        elif action == 'ask':
            st['angle'] = get('w') if get('w') in OUT.MODES else 'livre'
            st['critical'] = get('c') == '1'
            self._ask_question(get('q').strip()[:1000])
        elif action == 'clear':
            self._nb_talk().clear()
            self._nb_store()
            self._nb_say(tr('Discussion effacée.', 'Conversation cleared.'), 'nq')
        elif action == 'setup':
            st['view'] = '' if get('v') == '0' else 'ai'
            if st['view'] and self._nb_account() and not st.get('list'):
                self._nb_run(tr('Lecture de la liste d’OpenRouter…', 'Reading the OpenRouter list…'), self._ask_list)
            self._nb_say(focus='h-ai' if st['view'] else 'nq')
        elif action == 'pull':
            self._ask_pull(get('n').strip())
        elif action == 'install':
            self._ask_install(get('n'))
        elif action == 'use':
            if get('n') in ai.models():
                st['model'], st['view'] = get('n'), ''
                self._nb_store()
                self._nb_say(tr(f'IA choisie : {get("n")}.', f'AI chosen: {get("n")}.'), 'nq')
        elif action == 'remove':
            self._ask_remove(get('n'))
        elif action == 'server':
            self._ask_server(get('a').strip(), get('k').strip())
        elif action == 'server-use':
            self._ask_server_use(get('n'))
        elif action == 'server-forget':
            SV.forget(self.base_dir)
            st.update(server={}, models=[], model='' if st['model'] == ai.SERVER else st['model'])
            self._nb_store()
            self._nb_say(tr('Serveur retiré.', 'Server removed.'), 'h-ai')
        elif action == 'key':
            self._ask_key(get('key').strip())
        elif action == 'remote':
            row = next((m for m in st.get('list') or [] if m['id'] == get('id')), None)
            if row is None or not self._nb_account():
                raise OSError(tr('Choisissez un modèle dans la liste.', 'Choose a model from the list.'))
            free = not sum(row['price'])
            if free and not self._ui_confirm(tr('Utiliser un modèle gratuit ?', 'Use a free model?'), tr('Les services gratuits peuvent garder vos questions et vos textes, et s’en servir pour entraîner leurs IA. Évitez-les pour des documents privés.',
                                             'Free services may keep your questions and texts and use them to train their AIs. Avoid them for private documents.')):
                return
            st['remote'] = {**self._nb_account(), 'model': row['id'], 'ctx': row['ctx'], 'json': row['json'], 'effort': row['effort'], 'free': free}
            AC.save(self.base_dir, st['remote'])
            st['model'], st['view'] = ai.REMOTE, ''
            self._nb_store()
            self._nb_say(tr(f'IA choisie : {row["name"]}, par Internet.', f'AI chosen: {row["name"]}, over the Internet.'), 'nq')
        elif action == 'forget':
            if self._ui_confirm(tr('Retirer votre compte OpenRouter ?', 'Remove your OpenRouter account?'), tr('La clé sera effacée de cet ordinateur. Votre compte OpenRouter, lui, ne change pas.', 'The key will be erased from this computer. Your OpenRouter account itself does not change.')):
                AC.forget(self.base_dir)
                st.update(remote={}, list=[], account='', model='' if st['model'] == ai.REMOTE else st['model'])
                self._nb_store()
                self._nb_say(tr('Compte retiré.', 'Account removed.'), 'h-ai')
        elif action == 'install':
            self._files_install_model()
        elif action == 'open':
            rel = get('p').strip('/')
            path = UF.resolve(self.base_dir, rel)
            self._files_open(path, rel)
        elif self.private_refused():
            return
        elif action == 'project':
            rel = UF.new_project(self.base_dir, get('name'))
            st['scope'] = 'projet:' + rel.split('/', 1)[1]
            self._nb_say(tr('Projet créé. Ajoutez maintenant une page, une vidéo ou des documents.', 'Project created. Now add a page, a video or documents.'), 'b-page')
        elif action == 'book':
            self._ask_book(get('id'))
        else:
            project = self._nb_project()
            if not project:
                raise OSError(tr('Choisissez d’abord un projet, ou créez-en un.', 'Choose a project first, or create one.'))
            folder = UF.resolve(self.base_dir, 'documents/' + project)
            if action == 'page':
                self._ask_add_page(folder)
            elif action == 'files':
                chosen = [Path(f) for f in self._ui_pick_files(tr('Ajouter des documents au projet', 'Add documents to the project')) or []]
                if chosen:
                    self._nb_run(tr('Lecture des documents…', 'Reading the documents…'), lambda stop: self._ask_add_files(folder, chosen, stop))
            elif action == 'make' and get('k') in NB.KINDS:
                self._ask_make(get('k'), project, folder)
            elif action == 'save':
                talk = [m for m in self._nb_talk() if m.get('a')]
                if talk:
                    md = '\n\n'.join(f"## {m['q']}\n\n{m['a']}\n\n" + '\n'.join(f"- [{n}] {m['src'][n - 1]['title']} : « {m['src'][n - 1]['text'][:300].strip()}… »" + (f" <{m['src'][n - 1]['url']}>" if m['src'][n - 1].get('url') else '') for n in NB.cited(m['a'], len(m['src']))) for m in talk)
                    tomd.save(folder / 'ia', 'Discussion - ' + project, 'doc', md, auteur='IA locale')
                    self._nb_say(tr('Discussion enregistrée dans le projet.', 'Conversation saved in the project.'))

    # --- choix de l'IA ----------------------------------------------------------------------------
    def _ask_list(self, _stop):
        self._nb()['list'] = AC.remote_models()
        return '', 'h-ai'

    def _ask_server(self, text: str, key: str) -> None:
        """Cherche le serveur et ses modèles. Sans adresse : relit la liste du serveur déjà connu."""
        tr, st, old = self._tf, self._nb(), self._nb_server()

        def job(_stop):
            server = SV.address(text) if text else old.get('server') or SV.address('')
            secret = key if text else old.get('key') or ''
            kind, names = SV.look(server, secret)
            if not names:
                raise OSError(tr('Ce serveur répond, mais il n’a aucun modèle de discussion.', 'This server answers, but it has no chat model.'))
            same = server == old.get('server') and old.get('model') in names
            st['models'] = names
            st['server'] = {**(old if same else {'model': ''}), 'server': server, 'kind': kind, 'key': secret}
            SV.save(self.base_dir, st['server'])
            return tr('Serveur trouvé. Choisissez maintenant un modèle.', 'Server found. Now choose a model.'), 'sv-id'
        self._nb_run(tr('Recherche du serveur…', 'Looking for the server…'), job)

    def _ask_server_use(self, name: str) -> None:
        tr, st = self._tf, self._nb()
        if name not in (st.get('models') or []) or not self._nb_server():
            raise OSError(tr('Choisissez un modèle dans la liste.', 'Choose a model from the list.'))

        def job(_stop):
            acc = self._nb_server()
            st['server'] = {**acc, 'model': name, **SV.details(acc['server'], acc['kind'], name, acc.get('key') or '')}
            SV.save(self.base_dir, st['server'])
            st['model'], st['view'] = ai.SERVER, ''
            self._nb_store()
            return tr(f'IA choisie : {name}, sur votre serveur.', f'AI chosen: {name}, on your server.'), 'nq'
        self._nb_run(tr('Préparation du modèle…', 'Preparing the model…'), job)

    def _ask_server_html(self) -> str:
        tr, acc, names = self._tf, self._nb_server(), self._nb().get('models') or []
        out = [f"<h2>{esc(tr('Sur votre serveur', 'On your server'))}</h2><p class='note'>{esc(tr('Un autre ordinateur, plus puissant, avec Ollama, LM Studio ou llama-server. Vos textes ne vont que sur ce serveur.', 'Another, more powerful computer running Ollama, LM Studio or llama-server. Your texts only go to that server.'))}</p>"]
        if acc:
            now = self._nb_far() == 'serveur'
            out.append(f"<p>{'✓ ' if now else ''}{esc(acc['server'])}{esc(' : ' + acc['model']) if acc.get('model') else ''}</p>")
            if names:
                opts = ''.join(f"<option{' selected' if n == acc.get('model') else ''}>{esc(n)}</option>" for n in names)
                out.append(f"<form action='pb://action/nb-server-use' method='get'><label for='sv-id'>{esc(tr('Modèle du serveur', 'Server model'))}</label><div class='row'><select id='sv-id' name='n'>{opts}</select><button type='submit' class='btn main'>{esc(tr('Utiliser', 'Use'))}</button></div></form>")
            else:
                out.append(f"<div class='row'>{self._book_btn('nb-server', tr('Voir ses modèles', 'Show its models'))}</div>")
            return ''.join(out) + f"<div class='row'>{self._book_btn('nb-server-forget', tr('Retirer ce serveur', 'Remove this server'))}</div>"
        out.append(f"<form action='pb://action/nb-server' method='get' autocomplete='off'><label for='sv-a'>{esc(tr('Adresse du serveur', 'Server address'))}</label><input id='sv-a' name='a' type='text' required maxlength='200' placeholder='192.168.1.20:11434' spellcheck='false'>"
                   f"<label for='sv-k'>{esc(tr('Clé d’accès, s’il en demande une', 'Access key, if it asks for one'))}</label><div class='row'><input id='sv-k' name='k' type='password' maxlength='300' autocomplete='off'><button type='submit' class='btn'>{esc(tr('Connecter', 'Connect'))}</button></div></form>")
        return ''.join(out)

    def _ask_key(self, key: str) -> None:
        tr, st = self._tf, self._nb()

        def job(_stop):
            info = AC.check_key(key)
            old = self._nb_account()
            st['remote'] = {**{k: v for k, v in old.items() if k != 'key'}, 'key': key}
            AC.save(self.base_dir, st['remote'])
            left = info.get('limit_remaining')
            st['account'] = tr(f'Reste autorisé sur cette clé : {left:.2f} $.', f'Left on this key: ${left:.2f}.') if isinstance(left, (int, float)) else ''
            self._ask_list(_stop)
            return tr('Clé acceptée. Choisissez maintenant un modèle.', 'Key accepted. Now choose a model.'), 'or-id'
        self._nb_run(tr('Vérification de la clé…', 'Checking the key…'), job)

    def _ask_install(self, name: str) -> None:
        """IA intégrée : moteur, modèle de discussion et recherche par le sens, en une seule fois."""
        tr, st = self._tf, self._nb()
        name = name or engine.advised(AC.memory_gb())
        if name not in engine.MODELS or not engine.supported():
            raise OSError(tr('L’IA intégrée n’existe pas encore pour cet ordinateur.', 'The built-in AI does not exist yet for this computer.'))
        wanted = [engine.MODELS[name]] + ([] if ai.embed_model() else [engine.EMBED])
        size = f'{engine.missing(*wanted):.1f}'
        fr = size.replace('.', ',')
        if not self._ui_confirm(tr('Installer l’IA ?', 'Install the AI?'),
                                tr(f'{fr} Go à télécharger, une seule fois. Ensuite, elle fonctionne sans Internet et vos textes restent sur cet ordinateur. Proappli Office pourra utiliser la même.',
                                   f'{size} GB to download, only once. Then it works offline and your texts stay on this computer. Proappli Office can use the same one.')):
            return

        def job(stop):
            engine.install(wanted, lambda pc: self._nb_push(msg=tr(f'Téléchargement de l’IA : {pc} %', f'Downloading the AI: {pc}%')), stop)
            st['model'], st['view'] = name, ''
            self._nb_store()
            GLib.idle_add(lambda: self.files_index_later(1) and False)
            return tr('L’IA est installée. Posez votre question.', 'The AI is installed. Ask your question.'), 'nq'
        self._nb_run(tr('Téléchargement de l’IA…', 'Downloading the AI…'), job)

    def _ask_install_btn(self, name: str = '') -> str:
        name = name or engine.advised(AC.memory_gb())
        wanted = [engine.MODELS[name]] + ([] if ai.embed_model() else [engine.EMBED])
        size = f'{engine.missing(*wanted):.1f}'
        return self._book_btn('nb-install?' + urlencode({'n': name}), self._tf(f"Installer l’IA ({size.replace('.', ',')} Go)", f'Install the AI ({size} GB)'), ident='b-install')

    def _ask_pull(self, name: str) -> None:
        tr, st = self._tf, self._nb()
        if not AC.valid_name(name):
            raise OSError(tr('Ce nom de modèle n’est pas valable.', 'This model name is not valid.'))
        if not ai.running():
            raise OSError(tr('Ollama n’est pas installé ou pas démarré (ollama.com).', 'Ollama is not installed or not running (ollama.com).'))

        def job(stop):
            size = AC.download_gb(name)
            level, answer, done = AC.fit(size, AC.memory_gb(), AC.video_gb()), [], threading.Event()
            warn = {'non': tr(' ⚠ Il est trop lourd pour la mémoire de cet ordinateur et risque de le bloquer.', ' ⚠ It is too heavy for this computer’s memory and may freeze it.'),
                    'lent': tr(' Il répondra lentement sur cet ordinateur.', ' It will answer slowly on this computer.')}.get(level, '') if size else ''

            def confirm():
                answer.append(self._ui_confirm(tr(f'Télécharger {name} ?', f'Download {name}?'), (tr(f'{size:.1f} Go à télécharger.', f'{size:.1f} GB to download.') if size else tr('Taille inconnue.', 'Unknown size.')) + warn))
                done.set()
                return False
            GLib.idle_add(confirm)
            done.wait()
            if not answer[0]:
                return tr('Téléchargement annulé.', 'Download cancelled.'), 'h-ai'

            def tell(pc):
                if stop.is_set():
                    raise InterruptedError
                self._nb_push(msg=tr(f'Téléchargement de {name} : {pc} %', f'Downloading {name}: {pc}%'))
            ai.pull(name, tell)
            found = next((m for m in ai.models() if m in (name, name + ':latest')), '')
            if found:
                st['model'], st['view'] = found, ''
                self._nb_store()
            return tr(f'{name} est installé et choisi.', f'{name} is installed and chosen.'), 'nq'
        self._nb_run(tr(f'Préparation de {name}…', f'Preparing {name}…'), job)

    def _ask_remove(self, name: str) -> None:
        """Supprime une IA de cet ordinateur, après confirmation. Le modèle de recherche n'est jamais proposé."""
        tr, st = self._tf, self._nb()
        if st['busy']:
            raise OSError(tr('Attendez la fin du travail en cours, ou touchez « Arrêter ».', 'Wait for the current job, or press “Stop”.'))
        if name not in ai.models():
            raise OSError(tr('Cette IA n’est plus installée.', 'This AI is no longer installed.'))
        size = f'{ai.sizes().get(name, 0):.1f}'
        fr = size.replace('.', ',')
        if not self._ui_confirm(tr(f'Supprimer {name} ?', f'Delete {name}?'),
                                tr(f'Environ {fr} Go seront libérés. ' + ('Proappli Office ne l’aura plus non plus.' if name in engine.MODELS else 'Les autres programmes qui utilisent Ollama ne l’auront plus non plus.') + '  Vous pourrez la télécharger à nouveau.',
                                   f'About {size} GB will be freed. ' + ('Proappli Office will lose it too.' if name in engine.MODELS else 'Other programs using Ollama will lose it too.') + '  You can download it again.')):
            return
        ai.remove(name)
        if st['model'] == name:
            st['model'] = ai.default(ai.models())
            self._nb_store()
        self._nb_say(tr(f'{name} est supprimée.', f'{name} is deleted.'), 'h-ai')

    def _ask_setup_html(self, lang: str) -> str:
        tr, st, known, busy = self._tf, self._nb(), ai.models(), self._nb()['busy']
        ram, gpu, acc = AC.memory_gb(), AC.video_gb(), self._nb_account()
        best = AC.advised(ram, gpu)
        out = [f"<h1 id='h-ai' tabindex='-1'>{esc(tr('Choisir l’IA', 'Choose the AI'))}</h1><div class='row'>{self._book_btn('nb-setup?v=0', tr('← Retour', '← Back'))}</div><p id='status' role='status'>{esc(busy)}</p>"]
        if busy:
            return ''.join(out) + f"<div class='row'>{self._book_btn('nb-stop', tr('Arrêter', 'Stop'), ident='b-stop')}</div>"
        out.append(f"<h2>{esc(tr('Sur cet ordinateur (privé, gratuit)', 'On this computer (private, free)'))}</h2><p class='note'>{esc(tr(f'Mémoire : {ram / 1.074:.0f} Go', f'Memory: {ram / 1.074:.0f} GB') + (tr(f', carte graphique : {gpu:.0f} Go.', f', graphics card: {gpu:.0f} GB.') if gpu else '.'))}</p>")
        if engine.supported():
            pick = engine.advised(ram)
            for n, m in sorted(engine.MODELS.items(), key=lambda x: x[0] != pick):
                if n not in known:
                    size = f"{m['size'] / 1e9:.1f}".replace('.', '.' if lang == 'en' else ',')
                    out.append(f"<p>{self._ask_install_btn(n) if n == pick else self._book_btn('nb-install?' + urlencode({'n': n}), tr('Installer ', 'Install ') + n)} <span class='note'>"
                               + (f"★ {esc(n)}, {esc(tr('conseillé pour cet ordinateur. Rien d’autre à installer.', 'advised for this computer. Nothing else to install.'))}" if n == pick else
                                  f"{size} {tr('Go', 'GB')}, {esc(tr('plus légère, réponses plus simples', 'lighter, simpler answers') if m['ram'] <= ram else tr('trop lourde pour cet ordinateur', 'too heavy for this computer'))}") + '</span></p>')
            out.append(f"<p class='note'>{esc(tr('Licences des modèles :', 'Model licences:'))} <a href='https://ai.google.dev/gemma/terms'>Gemma</a>, <a href='https://www.liquid.ai/lfm-license'>LFM</a>.</p>")
        elif not ai.running():
            out.append(f"<p>{esc(tr('Installez d’abord le programme gratuit Ollama :', 'First install the free program Ollama:'))} <a href='https://ollama.com/download'>ollama.com</a></p>")
        words = {'ok': tr('va bien sur cet ordinateur', 'runs well on this computer'), 'lent': tr('plus fort, mais lent ici', 'stronger, but slow here'), 'non': tr('trop lourd pour cet ordinateur', 'too heavy for this computer')}
        out.append("<ul class='made'>")
        weight = ai.sizes()
        for m in known:
            gone = self._book_btn('nb-remove?' + urlencode({'n': m}), tr('Supprimer', 'Delete'), tr(f'Supprimer {m}', f'Delete {m}'))
            big = f'{weight.get(m, 0):.1f}'.replace('.', '.' if lang == 'en' else ',') + tr(' Go', ' GB')
            now = m == st['model'] or (not self._nb_far() and st['model'] not in known and m == ai.default(known))
            out.append(f"<li>{'✓ <strong>' + esc(m) + '</strong> : ' + esc(tr('choisi', 'chosen')) if now else self._book_btn('nb-use?' + urlencode({'n': m}), tr('Utiliser ', 'Use ') + m)} <span class='note'>{esc(big)}</span> {gone}</li>")
        if ai.running():
            out.append(f"</ul><details><summary>{esc(tr('Avec Ollama, déjà présent ici', 'With Ollama, already here'))}</summary><ul class='made'>")
            for n, size in AC.CATALOG:
                level = AC.fit(size, ram, gpu)
                if n not in known and level != 'non':
                    out.append(f"<li>{self._book_btn('nb-pull?' + urlencode({'n': n}), tr('Télécharger ', 'Download ') + n)} <span class='note'>{str(size).replace('.', '.' if lang == 'en' else ',')} {tr('Go', 'GB')}, {esc(words[level])}{' ★ ' + esc(tr('conseillé', 'advised')) if n == best else ''}</span></li>")
        out.append('</ul>')
        if ai.running():
            out.append(f"<form action='pb://action/nb-pull' method='get'><label for='pn'>{esc(tr('Autre modèle d’Ollama', 'Another Ollama model'))}</label><div class='row'><input id='pn' name='n' type='text' required maxlength='120' placeholder='gemma3:4b' spellcheck='false'><button type='submit' class='btn'>{esc(tr('Télécharger', 'Download'))}</button></div></form></details>")
        if ai.embed_model():
            out.append(f"<p class='note'>{esc(tr(f'{ai.EMBED_MODEL} sert à la recherche par le sens. Il reste toujours installé : en changer obligerait à relire tous vos fichiers.', f'{ai.EMBED_MODEL} is used to search by meaning. It always stays installed: changing it would mean reading all your files again.'))}</p>")
        out.append(self._ask_server_html())
        out.append(f"<h2>{esc(tr('Par Internet, avec votre compte OpenRouter', 'Over the Internet, with your OpenRouter account'))}</h2><p class='note'>{esc(tr('Plus fort et rapide, souvent payant. Vos questions et les passages utiles de vos documents sont envoyés à OpenRouter et au service choisi.', 'Stronger and faster, often paid. Your questions and the useful passages of your documents are sent to OpenRouter and the chosen service.'))}</p>")
        if acc:
            if st.get('account'):
                out.append(f"<p>{esc(st['account'])}</p>")
            money = lambda v: f'{v:.2f}'.replace('.', ',' if lang != 'en' else '.')  # noqa: E731
            opts = ''.join(f"<option value='{esc(m['id'])}'{' selected' if m['id'] == acc.get('model') else ''}>{esc(m['name'])} : {esc(tr('gratuit', 'free') if not sum(m['price']) else money(m['price'][0]) + ' / ' + money(m['price'][1]) + ' $')}</option>" for m in st.get('list') or [])
            if opts:
                out.append(f"<form action='pb://action/nb-remote' method='get'><label for='or-id'>{esc(tr('Modèle (prix pour un million de jetons lus / écrits)', 'Model (price per million tokens read / written)'))}</label><div class='row'><select id='or-id' name='id'>{opts}</select><button type='submit' class='btn main'>{esc(tr('Utiliser', 'Use'))}</button></div></form>")
            else:
                out.append(f"<div class='row'>{self._book_btn('nb-setup', tr('Charger la liste des modèles', 'Load the model list'))}</div>")
            out.append(f"<div class='row'>{self._book_btn('nb-forget', tr('Retirer mon compte', 'Remove my account'))}</div>")
        else:
            out.append(f"<form action='pb://action/nb-key' method='get' autocomplete='off'><label for='or-key'>{esc(tr('Votre clé OpenRouter', 'Your OpenRouter key'))}</label><div class='row'><input id='or-key' name='key' type='password' required maxlength='220' autocomplete='off' placeholder='sk-or-…'><button type='submit' class='btn'>{esc(tr('Connecter', 'Connect'))}</button></div></form>"
                       f"<p class='note'><a href='https://openrouter.ai/settings/keys'>{esc(tr('Créer une clé sur openrouter.ai', 'Create a key on openrouter.ai'))}</a>. {esc(tr('Elle est gardée chiffrée sur cet ordinateur.', 'It is kept encrypted on this computer.'))}</p>")
        return ''.join(out)

    # --- discussion -------------------------------------------------------------------------------
    def _ask_question(self, q: str) -> None:
        tr, st = self._tf, self._nb()
        if not q:
            return
        model, scope, talk, lang, mem = self._nb_model(), st['scope'], self._nb_talk(), self._effective_lang() or 'fr', self._memory()
        if st['busy']:
            raise OSError(tr('L’IA travaille déjà. Attendez, ou touchez « Arrêter ».', 'The AI is already working. Wait, or press “Stop”.'))
        entry, far = {'q': q, 'a': '', 'src': []}, isinstance(model, dict)
        if far and scope == 'page' and getattr(self.current_tab(), 'private', False):
            raise OSError(tr('Onglet privé : cette page ne sera pas envoyée sur Internet. Choisissez une IA de cet ordinateur.', 'Private tab: this page will not be sent over the Internet. Choose an AI on this computer.'))
        angle, critical = st.get('angle') or 'livre', st['critical']
        if angle == 'web' and scope == 'page' and getattr(self.current_tab(), 'private', False):
            raise OSError(tr('Onglet privé : aucune recherche ne sera faite sur le Web à partir de cette page. Choisissez une autre façon de répondre.', 'Private tab: no Web search will be made from this page. Choose another way to answer.'))
        room = 12000 if far else ai.PASSAGE
        if angle == 'web' and not far:          # une IA locale lit peu : la moitié pour le livre, la moitié pour le Web
            room //= 2

        def start(page=None):
            talk.append(entry)

            def job(stop):
                history = [(m['q'], m['a']) for m in talk[:-1] if m.get('a')]
                try:
                    if page is not None:
                        rows = pick(chunks(page[1]), q + ' ' + (history[-1][0] if history and len(q) < 40 else ''), page[0], room)
                    else:
                        rows = mem.passages(q, scope if scope != 'tout' else '', ai.embed_model(), room, before=history[-1][0] if history else '')
                    if not rows and angle == 'livre':
                        raise OSError(tr('Rien trouvé sur ce sujet dans ces documents.', 'Nothing found on this subject in these documents.'))
                    entry['src'] = [{k: r[k] for k in ('rel', 'n', 'title', 'text')} for r in rows]
                    if angle == 'livre':
                        msgs = NB.chat_messages(q, rows, history, lang)
                    else:
                        web, entry['angle'] = [], angle
                        if angle == 'web':
                            about = page[0] if page is not None else scope[7:] if scope.startswith('projet:') else ''
                            entry['find'] = OUT.queries(model, q, about, rows, lang, stop)
                            if stop.is_set():
                                raise InterruptedError
                            self._nb_push(msg=tr('Recherche sur le Web : ', 'Searching the Web: ') + ' ; '.join(entry['find']))
                            web = OUT.look(entry['find'], q, lang, room, stop)
                            entry['src'] += [{'rel': '', 'n': 0, 'title': f"{w['title']} ({w['site']})", 'text': w['text'], 'url': w['url']} for w in web]
                        msgs = OUT.messages(q, rows, web, history, lang, angle == 'web')
                    if critical:
                        entry['critical'] = True
                        msgs[0]['content'] += CR.ask_rules(far, angle != 'livre')
                    text = ai.chat(model, msgs, None, stop, lambda t: self._nb_push(text=t), 2200 if critical and far else 1500 if critical or angle != 'livre' else 900)
                    if stop.is_set():
                        raise InterruptedError
                    entry['a'] = text.strip()
                    if not entry['a']:
                        raise OSError(tr('L’IA n’a rien répondu. Réessayez.', 'The AI gave no answer. Try again.'))
                except BaseException:
                    if entry in talk:
                        talk.remove(entry)
                    raise
                if scope != 'page':
                    self._nb_store()
                return tr('Réponse prête.', 'Answer ready.'), f'a{len(talk) - 1}'
            self._nb_run(tr('L’IA lit… cela peut prendre une minute.', 'The AI is reading… this may take a minute.'), job)
        if scope == 'page':
            self._ask_page(lambda title, md, url: start((title, md)))
        else:
            start()

    def _ask_page(self, then) -> None:
        """Titre et texte de la page affichée. Jamais les pages internes privées (messages, mots de passe…)."""
        tr, tab = self._tf, self.current_tab()
        url = str(getattr(tab, 'uri', '') or '') if tab else ''
        if not url.startswith(('http://', 'https://', 'file://', 'pb://books', 'pb://text')):
            raise OSError(tr('Ouvrez d’abord une page web, ou choisissez un projet.', 'Open a web page first, or choose a project.'))

        if self.book_page_locked(tab):
            raise OSError(tr('Ce livre est protégé : il n’est pas envoyé à l’IA. Dans la page du livre, vous pouvez l’interroger sur un court extrait.', 'This book is protected: it is not sent to the AI. On the book page, you can ask about a short excerpt.'))

        def got(text):
            try:
                d = json.loads(text or '{}')
                md = tomd.html(str(d.get('h') or ''), url if url.startswith('http') else '')
                if len(md) < 40 or (not d.get('t') and len(md) < 300):       # vide, ou message d'erreur du moteur web
                    raise OSError(tr('Cette page n’a pas de texte lisible.', 'This page has no readable text.'))
                then(str(d.get('t') or url)[:200], md, url)
            except (OSError, ValueError) as e:
                self._nb_say(getattr(e, 'strerror', None) or str(e))
        self._ui_page_js(PAGE_JS, got)

    # --- transcription d'une vidéo ------------------------------------------------------------------
    def save_transcript(self) -> None:
        """Enregistre le texte de la vidéo affichée (.md ou .txt). Le fichier n'est créé que si le texte est trouvé."""
        tr, tab, lang = self._tf, self.current_tab(), self._effective_lang() or 'fr'
        head, url = tr('Transcription', 'Transcript'), str(getattr(tab, 'uri', '') or '') if tab else ''
        if not VT.is_video(url):
            self._message(head, tr('Ouvrez d’abord la page d’une vidéo.', 'Open a video page first.'))
            return
        if getattr(self, '_transcript_busy', False):
            self._message(head, tr('Une transcription est déjà en cours.', 'A transcript is already being fetched.'))
            return
        title = re.sub(r'^\(\d+\)\s*|\s*[-|–]\s*(YouTube|Piped|Invidious|Odysee|CrowdBunker).*$', '', str(getattr(tab, 'title', '') or '')).strip()
        path = self._ui_pick_file(True, tr('Enregistrer la transcription', 'Save the transcript'), UF.clean_name(title, tr('transcription', 'transcript'), 100) + '.md', 'md')
        if not path:
            return
        path, asked = Path(path), True
        if path.suffix.lower() not in ('.md', '.txt'):
            path, asked = path.with_name(path.name + '.md'), False      # ce nom-là n'a pas été confirmé
        self._transcript_busy = True
        self._ui_transcript_state(True)

        def work():
            try:
                d = VT.fetch(url, lang)
                if not d['text']:
                    raise OSError(tr('Cette vidéo n’a pas de sous-titres : il n’y a pas de texte à enregistrer.', 'This video has no subtitles: there is no text to save.'))
                with open(path, 'w' if asked else 'x', encoding='utf-8', newline='\n') as f:
                    f.write(VT.document(d, d['title'] or title or url, url, path.suffix.lower() == '.txt'))
                msg = tr(f'Transcription enregistrée :\n{path}', f'Transcript saved:\n{path}')
            except FileExistsError:
                msg = tr(f'Ce fichier existe déjà : {path}', f'This file already exists: {path}')
            except OSError as e:
                msg = e.strerror or str(e)
            except Exception as e:
                print('transcript:', repr(e))
                msg = tr('Cela a échoué : ', 'This failed: ') + repr(e)[:160]

            def end():
                self._transcript_busy = False
                self._ui_transcript_state(False)
                self._message(head, msg)
                return False
            GLib.idle_add(end)
        threading.Thread(target=work, daemon=True).start()

    # --- sources ----------------------------------------------------------------------------------
    def _ask_add_page(self, folder: Path) -> None:
        tr, tab, lang = self._tf, self.current_tab(), self._effective_lang() or 'fr'
        url = str(getattr(tab, 'uri', '') or '') if tab else ''
        if VT.is_video(url):
            title = str(getattr(tab, 'title', '') or '')

            def video(stop):
                d = VT.fetch(url, lang)
                if stop.is_set():
                    raise InterruptedError
                name = d['title'] or re.sub(r'\s*[-|–]\s*(YouTube|Piped|Invidious|Odysee|CrowdBunker).*$', '', title) or url
                md = (f"## {tr('Description', 'Description')}\n\n{d['about'].strip()}\n\n" if d['about'].strip() else '')
                if d['text']:
                    md += f"## {tr('Ce qui est dit', 'What is said')}\n\n{VT.markdown(d['text'])}\n"
                if not md:
                    raise OSError(tr('Cette vidéo n’a ni sous-titres ni description : rien à ajouter.', 'This video has no subtitles and no description: nothing to add.'))
                tomd.save(folder / 'sources', name, 'doc', md, source=url, auteur=d['author'], sous_titres=d['via'] if d['text'] else tr('aucun', 'none'))
                self.files_refresh_index()
                return (tr(f'Vidéo ajoutée : « {name} ».', f'Video added: “{name}”.') if d['text'] else
                        tr('Cette vidéo n’a pas de sous-titres : seule sa description a été ajoutée.', 'This video has no subtitles: only its description was added.')), 'b-page'
            self._nb_run(tr('Recherche du texte de la vidéo…', 'Getting the text of the video…'), video)
            return
        if url.startswith(('http://', 'https://')) and urlsplit(url).path.lower().endswith('.pdf'):
            def pdf(stop):
                with tempfile.TemporaryDirectory(prefix='pb-pdf-') as tmp:
                    f = Path(tmp, UF.clean_name(urlsplit(url).path.rpartition('/')[2], 'document.pdf'))
                    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': VT.UA}), timeout=60) as r:
                        f.write_bytes(r.read(tomd.MAX_FILE))
                    return self._ask_add_files(folder, [f], stop, url)
            self._nb_run(tr('Lecture du PDF…', 'Reading the PDF…'), pdf)
            return

        def add(title, md, _url):
            tomd.save(folder / 'sources', title, 'doc', md, source=url)
            self.files_refresh_index()
            self._nb_say(tr(f'Page ajoutée : « {title} ».', f'Page added: “{title}”.'), 'b-page')
        self._ask_page(add)

    def _ask_add_files(self, folder: Path, files: list[Path], stop, source: str = ''):
        """Chaque document est ajouté en Markdown ; l'original reste où il est."""
        tr, done, bad = self._tf, 0, []
        for i, f in enumerate(files, 1):
            if stop.is_set():
                raise InterruptedError
            self._nb_push(msg=f'{i}/{len(files)} : {f.name}')
            try:
                for title, kind, md in tomd.convert(f):
                    tomd.save(folder / 'sources', title, kind, md, **({} if md.startswith('---\n') else {'source': source or f.name}))
                done += 1
            except OSError as e:
                bad.append(f'{f.name} : {e.strerror or e}')
        self.files_refresh_index()
        msg = tr(f'{done} document(s) ajouté(s).', f'{done} document(s) added.') if done else ''
        return ' '.join([msg] + bad).strip(), 'b-page'

    def _ask_book(self, ident: str) -> None:
        """« Analyser avec l'IA » : le livre entier dans son projet, créé la première fois, puis le carnet ouvert dessus."""
        tr, st, lib = self._tf, self._nb(), self._books()
        it = lib.get(ident)
        path = lib.file(it) if it else None
        self._ui_ask_show(True)                 # les messages, bons ou mauvais, se lisent dans le carnet
        self._nb_say()
        if path is None or not path.is_file():
            raise OSError(tr('Le fichier de ce livre est introuvable.', 'The file of this book was not found.'))
        if it.get('buyer'):
            raise OSError(tr('Ce livre est protégé : il n’est pas envoyé à l’IA.', 'This book is protected: it is not sent to the AI.'))
        UF.need(self.base_dir)
        if st['busy']:
            raise OSError(tr('L’IA travaille déjà. Attendez, ou touchez « Arrêter ».', 'The AI is already working. Wait, or press “Stop”.'))
        title, mark = it.get('title') or path.stem, str(it.get('sha256') or ident)[:32]
        ready = tr(f'« {title} » est prêt : posez une question sur tout le livre, ou créez un document.', f'“{title}” is ready: ask about the whole book, or create a document.')

        def show(project):
            st['scope'], st['view'] = 'projet:' + project, ''
        old = self._book_project(mark)
        if old:
            show(old)
            self._nb_say(ready, 'nq')
            return

        def job(stop):
            try:
                book = B.open_book(path)
                try:
                    texts = B.book_markdown(book)
                finally:
                    z = getattr(book, 'zip', None)
                    if z:
                        z.close()
            except B.BookError as e:
                raise OSError(str(e)) from e
            if sum(map(len, texts)) < 200:
                raise OSError(tr('Ce livre ne contient pas de texte lisible : ce sont peut-être des images.', 'This book has no readable text: it may be made of images.'))
            if stop.is_set():
                raise InterruptedError
            base, taken, n = UF.clean_name(title, tr('Livre', 'Book'), 80), {p.casefold() for p in UF.projects(self.base_dir)}, 1
            name = base
            while name.casefold() in taken:     # un projet du même nom appartient à l'utilisateur : on n'y touche pas
                n += 1
                name = f'{base} ({n})'
            folder = UF.resolve(self.base_dir, UF.new_project(self.base_dir, name))
            for i, md in enumerate(texts, 1):
                tomd.save(folder / 'sources', title if len(texts) == 1 else f'{title} - {i}', 'doc', md, source=it.get('page') or title, auteur=it.get('author'), livre=mark)
            self.files_refresh_index()
            show(name)
            return ready, 'nq'
        self._nb_run(tr('Lecture du livre entier…', 'Reading the whole book…'), job)

    def _book_project(self, mark: str) -> str:
        """Projet qui contient déjà ce livre, même renommé ; '' sinon."""
        for p in UF.projects(self.base_dir):
            try:
                for f in (UF.resolve(self.base_dir, 'documents/' + p) / 'sources').glob('*.doc.md'):
                    with open(f, encoding='utf-8', errors='replace') as h:
                        if tomd.split_front(h.read(3000))[0].get('livre') == mark:
                            return p
            except OSError:
                continue
        return ''

    # --- résumés, quiz, podcast… ------------------------------------------------------------------
    def _ask_make(self, kind: str, project: str, folder: Path) -> None:
        tr, model, lang, mem = self._tf, self._nb_model(), self._effective_lang() or 'fr', self._memory()
        label = NB.KINDS[kind][lang == 'en']

        def job(stop):
            mem.update()
            md, info = NB.make(kind, mem.texts('projet:' + project), model, lang, stop,
                               lambda i, n: self._nb_push(msg=tr(f'{label} : étape {i} sur {n}…', f'{label}: step {i} of {n}…')))
            path = NB.save(folder / 'ia', kind, project, md, info, lang, model['model'] if isinstance(model, dict) else model)
            msg = tr(f'{label} : prêt.', f'{label}: ready.')
            if kind == 'podcast':
                try:
                    NB.record(NB.dialogue(md), lang, path.with_name(path.name[:-len('.doc.md')]), stop, lambda i, n: self._nb_push(msg=tr(f'Voix : {i} sur {n}…', f'Voices: {i} of {n}…')))
                except OSError as e:
                    msg = e.strerror or str(e)
            if info.get('lu') != '100 %':
                msg += ' ' + tr(f'Vos documents sont longs : l’IA en a lu {info["lu"]}, répartis partout.', f'Your documents are long: the AI read {info["lu"]} of them, spread throughout.')
            self.files_refresh_index()
            return msg, 'h-made'
        self._nb_run(tr(f'{label} : préparation… cela peut prendre plusieurs minutes.', f'{label}: preparing… this may take several minutes.'), job)

    # --- affichage --------------------------------------------------------------------------------
    @staticmethod
    def _ask_text(text: str, count: int, i: int) -> str:
        """Réponse mise en forme ; [2] devient un bouton vers le passage 2, un numéro inventé est retiré."""
        def cite(m):
            return ''.join(f"<button type='button' class='cit' data-open='p{i}-{n}' aria-label='passage {n}'>{n}</button>" for n in NB.cited(m[0], count))
        out, items = [], []
        for ln in esc(text).splitlines() + ['']:
            ln = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', re.sub(r'\[\d+(?:\s*[,;]\s*\d+)*\]', cite, ln.strip()))
            m = re.match(r'(?:[-*•]|\d+[.)])\s+(.*)', ln)
            if m:
                items.append(f'<li>{m[1]}</li>')
                continue
            if items:
                out.append('<ul>' + ''.join(items) + '</ul>')
                items = []
            if ln:
                out.append('<p>' + re.sub(r'^#+\s*', '', ln) + '</p>')
        return ''.join(out)

    def _ask_entry(self, m: dict, i: int) -> str:
        tr, rows = self._tf, m.get('src') or []
        used = NB.cited(m['a'], len(rows))
        out = f"<p class='q'>{esc(m['q'])}</p><div class='a' id='a{i}' tabindex='-1'>{self._ask_text(m['a'], len(rows), i)}</div>"
        if m.get('critical'):
            out += f"<p class='note'>🔎 {esc(tr('Esprit critique : un procédé ne prouve pas que l’idée est fausse. Il montre où demander une preuve.', 'Critical thinking: a technique does not prove the idea wrong. It shows where to ask for evidence.'))}</p>"
            for bad in CR.unquoted(m['a'], [r['text'] for r in rows])[:4]:
                out += f"<p class='note'>⚠ {esc(tr('Citation introuvable dans les textes lus, à ne pas croire : ', 'Quote not found in the texts read, do not trust it: '))}« {esc(bad[:160])} »</p>"
        if m.get('find'):
            out += f"<p class='note'>🌐 {esc(tr('Recherches faites : ', 'Searches made: ') + ' ; '.join(m['find']))}</p>"
        if m.get('angle') and not any(rows[n - 1].get('url') for n in used):
            out += f"<p class='note'>⚠ {esc(tr('Ce qui ne vient pas du livre vient de la mémoire de l’IA, sans source : vérifiez.', 'What does not come from the book comes from the AI’s memory, with no source: please check.'))}</p>"
        elif not used:
            out += f"<p class='note'>⚠ {esc(tr('L’IA n’a cité aucun passage : vérifiez sa réponse.', 'The AI cited no passage: check its answer.'))}</p>"
        for n in used or range(1, min(3, len(rows)) + 1):
            r = rows[n - 1]
            try:
                near = self._memory().around(r['rel'], r['n']) if r['rel'] else ['', '', '']
            except Exception:
                near = ['', '', '']
            near = near if near[1] == r['text'] else ['', r['text'], '']        # fichier modifié depuis : seulement ce que l'IA a lu
            link = f"<p>{self._book_btn('nb-open?' + urlencode({'p': r['rel']}), tr('Ouvrir le document', 'Open the document'), r['title'])}</p>" if r['rel'] else f"<p><a href='{esc(r['url'])}'>{esc(tr('Ouvrir la page', 'Open the page'))}</a></p>" if r.get('url') else ''
            out += (f"<details id='p{i}-{n}'><summary>{n}. {'🌐 ' if r.get('url') else ''}{esc(r['title'])}</summary>" + (f"<p class='near'>…{esc(near[0][-250:])}</p>" if near[0] else '')
                    + f"<p><mark>{esc(near[1])}</mark></p>" + (f"<p class='near'>{esc(near[2][:250])}…</p>" if near[2] else '') + link + '</details>')
        return out

    def render_ask_panel(self, lang: str = 'fr') -> str:
        tr, st = self._tf, self._nb()
        if st.get('view') == 'ai':
            self._books()
            self._book_flash, self._book_focus = st['flash'], st['focus']
            st['flash'] = st['focus'] = ''
            return self._books_html(lang, tr('Choisir l’IA', 'Choose the AI'), self._ask_setup_html(lang), ASK_JS, ASK_CSS).replace(self._local_footer(lang), '')
        projects, known = UF.projects(self.base_dir), ai.models()
        if st['scope'].startswith('projet:') and st['scope'][7:] not in projects:
            st['scope'] = 'page'
        project, busy, talk = self._nb_project(), st['busy'], self._nb_talk()
        opts = [('page', tr('Cette page', 'This page'))] + [('projet:' + p, tr('Projet : ', 'Project: ') + p) for p in projects]
        if UF.app_dir(self.base_dir) is not None:
            opts.append(('tout', tr('Tous mes fichiers', 'All my files')))
        sel = ''.join(f"<option value='{esc(v)}'{' selected' if v == st['scope'] else ''}>{esc(n)}</option>" for v, n in opts)
        far = self._nb_far()
        cur = self._nb_model()['model'] if far else st['model'] if st['model'] in known else ai.default(known)
        known = known or ([cur] if far else [])
        body = [f"<h1>{esc(tr('Carnet IA', 'AI notebook'))}</h1><form action='pb://action/nb-scope' method='get'><div class='row'>"
                f"<select name='s' aria-label='{esc(tr('Parler de', 'Talk about'))}'>{sel}</select>"
                + f"<button type='submit' class='btn'>{esc(tr('Choisir', 'Choose'))}</button></div></form><div class='row'>{self._book_btn('nb-setup', ({'openrouter': '🌐 ', 'serveur': '🖥 '}.get(far, '💻 ')) + (cur or tr('Aucune IA', 'No AI')) + tr(' : changer', ': change'))}</div><p id='status' role='status'>{esc(busy)}</p>"]
        if not known:
            body.append(f"<p>{esc(tr('Aucune IA sur cet ordinateur. Vous pouvez déjà préparer un projet.', 'No AI on this computer. You can already prepare a project.'))}</p>")
            if engine.supported() and not busy:
                body.append(f"<div class='row'>{self._ask_install_btn()}</div>")
        body.append("<div role='log' aria-live='off'>")
        for i, m in enumerate(talk):
            body.append(self._ask_entry(m, i) if m.get('a') else f"<p class='q'>{esc(m['q'])}</p><div class='a' id='live'>…</div>")
        body.append('</div>')
        if busy:
            body.append(f"<div class='row'>{self._book_btn('nb-stop', tr('Arrêter', 'Stop'), ident='b-stop')}</div>")
        elif known:
            body.append(f"<div class='row'>{self._book_btn('studio-open?' + urlencode({'s': st['scope']}), tr('🎙 Créer un cours, un podcast, un plan…', '🎙 Create a lesson, a podcast, an outline…'))}</div>")
            hint = tr('Votre question sur ce projet', 'Your question about this project') if project else tr('Votre question', 'Your question')
            ways = ''.join(f"<option value='{k}'{' selected' if k == (st.get('angle') or 'livre') else ''}>{esc(v)}</option>" for k, v in (
                ('livre', tr('Seulement d’après le texte', 'Only from the text')), ('large', tr('Avec un regard extérieur', 'With a wider view')),
                ('web', tr('Regard extérieur + recherche Web', 'Wider view + Web search'))))
            body.append(f"<form action='pb://action/nb-ask' method='get'><label for='nq' class='vh'>{esc(hint)}</label><textarea id='nq' name='q' rows='2' maxlength='1000' required placeholder='{esc(hint)}'></textarea>"
                        f"<label for='nw'>{esc(tr('Répondre', 'Answer'))}</label><div class='row'><select id='nw' name='w'>{ways}</select></div>"
                        f"<p><label><input type='checkbox' name='c' value='1'{' checked' if st['critical'] else ''}> {esc(tr('🔎 Avec esprit critique', '🔎 With critical thinking'))}</label></p>"
                        f"<div class='row'><button type='submit' class='btn main'>{esc(tr('Demander', 'Ask'))}</button>"
                        + (self._book_btn('nb-clear', tr('Effacer la discussion', 'Clear the conversation')) if talk else '')
                        + (self._book_btn('nb-save', tr('Garder dans le projet', 'Keep in the project')) if talk and project else '') + '</div></form>')
        if project and not busy:
            body.append(f"<h2>{esc(tr('Ajouter au projet', 'Add to the project'))}</h2><div class='row'>{self._book_btn('nb-page', tr('La page ou la vidéo affichée', 'The page or video on screen'), ident='b-page')}"
                        f"{self._book_btn('nb-files', tr('Des documents…', 'Documents…'))}</div>"
                        f"<p class='note'>{esc(tr('Word, Excel, PowerPoint, PDF, pages web : tout est converti en Markdown, lisible dans ProAppli Office.', 'Word, Excel, PowerPoint, PDF, web pages: everything is converted to Markdown, readable in ProAppli Office.'))}</p>")
            if known:
                body.append(f"<h2>{esc(tr('Créer avec l’IA', 'Create with the AI'))}</h2><div class='row'>" + ''.join(self._book_btn('nb-make?k=' + k, v[lang == 'en']) for k, v in NB.KINDS.items())
                            + self._book_btn('studio-open?' + urlencode({'s': st['scope'], 'g': 'analyse'}), tr('🔎 Analyse critique…', '🔎 Critical analysis…')) + '</div>')
        if project:
            try:
                made = sorted((f for f in (UF.resolve(self.base_dir, 'documents/' + project) / 'ia').iterdir() if f.is_file() and not f.name.startswith('.')), key=lambda f: -f.stat().st_mtime)[:12]
            except OSError:
                made = []
            if made:
                body.append(f"<h2 id='h-made' tabindex='-1'>{esc(tr('Déjà créés', 'Already created'))}</h2><ul class='made'>" + ''.join(
                    f"<li>{self._book_btn('nb-open?' + urlencode({'p': f'documents/{project}/ia/{f.name}'}), ('🎧 ' if f.suffix in ('.mp3', '.wav') else '') + re.sub(r'[.](doc|table|pres)[.]md$', '', f.name))}</li>" for f in made) + '</ul>')
        elif not busy:
            if UF.app_dir(self.base_dir) is None:
                body.append(f"<p class='note'>{esc(tr('Pour créer des projets, choisissez d’abord votre dossier :', 'To create projects, choose your folder first:'))} <a href='pb://files'>{esc(tr('Mes fichiers', 'My files'))}</a></p>")
            else:
                body.append(f"<h2>{esc(tr('Nouveau projet', 'New project'))}</h2><form action='pb://action/nb-project' method='get'><div class='row'><input type='text' name='name' required maxlength='80' aria-label='{esc(tr('Nom du projet', 'Project name'))}'>"
                            f"<button type='submit' class='btn'>{esc(tr('Créer', 'Create'))}</button></div></form>")
        note = tr('🌐 Vos questions et les passages utiles sont envoyés à OpenRouter. L’IA peut se tromper : touchez les numéros pour voir le passage exact.', '🌐 Your questions and the useful passages are sent to OpenRouter. The AI can be wrong: press the numbers to see the exact passage.') if far == 'openrouter' else tr('🖥 Vos questions et les passages utiles ne vont que sur votre serveur. L’IA peut se tromper : touchez les numéros pour voir le passage exact.', '🖥 Your questions and the useful passages only go to your server. The AI can be wrong: press the numbers to see the exact passage.') if far else tr('L’IA travaille sur cet ordinateur : rien n’est envoyé sur Internet. Elle peut se tromper : touchez les numéros pour voir le passage exact.', 'The AI works on this computer: nothing is sent to the Internet. It can be wrong: press the numbers to see the exact passage.')
        body.append(f"<p class='note'>{esc(note)}</p>")
        if known:
            body.append(f"<p class='note'>{esc(tr('Avec la recherche sur le Web, des mots-clés tirés de votre question et du texte sont envoyés à proappli.com, puis quelques pages trouvées sont lues sur leur site.', 'With the Web search, keywords taken from your question and the text are sent to proappli.com, then a few of the pages found are read on their sites.'))}</p>")
        self._books()
        self._book_flash, self._book_focus = st['flash'], st['focus']
        st['flash'] = st['focus'] = ''
        return self._books_html(lang, tr('Carnet IA', 'AI notebook'), ''.join(body), ASK_JS, ASK_CSS).replace(self._local_footer(lang), '')

    # --- pb://quiz -------------------------------------------------------------------------------
    def is_quiz(self, path: Path) -> bool:
        try:
            return path.name.lower().endswith('.table.md') and bool(NB.read_quiz(path)[1])
        except (OSError, ValueError):
            return False

    def render_quiz_page(self, lang: str, rel: str) -> str:
        tr = self._tf
        self._books()
        try:
            path = UF.resolve(self.base_dir, rel)
            meta, qs = NB.read_quiz(path)
        except (OSError, ValueError):
            meta, qs = {}, []
        title = meta.get('title') or tr('Quiz', 'Quiz')
        if not qs:
            return self._books_html(lang, title, f"{self._local_nav(lang, 'files')}<h1>{esc(title)}</h1><p id='status' role='status'></p><p>{esc(tr('Ce fichier n’est pas un quiz.', 'This file is not a quiz.'))}</p>", '')
        words = {'q': tr('Question {i} sur {n}', 'Question {i} of {n}'), 'check': tr('Vérifier', 'Check'), 'ok': tr('✓ Bravo, c’est juste.', '✓ Correct!'), 'answer': tr('La bonne réponse :', 'The right answer:'), 'retry': tr('✗ Pas encore. Réessayez, ou regardez la réponse.', '✗ Not yet. Try again, or look at the answer.'),
                 'see': tr('Voir la réponse', 'Show the answer'), 'back': tr('À revoir', 'Once more'), 'how': tr('Que voulez-vous faire ?', 'What do you want to do?'),
                 'learn': tr('Apprendre', 'Learn'), 'learnTip': tr('Vous pouvez réessayer, tout est expliqué, et les questions ratées reviennent à la fin.', 'You can try again, everything is explained, and missed questions come back at the end.'),
                 'test': tr('Me tester', 'Test myself'), 'testTip': tr('Une seule réponse par question. Le résultat et les explications sont donnés à la fin.', 'One answer per question. The result and explanations come at the end.'),
                 'first': tr('Réponses justes du premier coup.', 'Right answers on the first try.'), 'mistakes': tr('À revoir', 'To review'), 'yours': tr('Votre réponse :', 'Your answer:'), 'right': tr('Bonne réponse :', 'Right answer:'),
                 'redo': tr('Apprendre avec mes erreurs', 'Learn from my mistakes'),
                 'next': tr('Suivante', 'Next'), 'finish': tr('Voir mon résultat', 'See my result'), 'end': tr('Résultat : {s} sur {n}', 'Result: {s} of {n}'), 'again': tr('Recommencer', 'Start again'),
                 'reveal': tr('Voir la réponse', 'Show the answer'), 'knew': tr('Je savais', 'I knew it'), 'no': tr('À revoir', 'To review')}
        data = lambda v: json.dumps(v).replace('<', '\\u003c').replace('pb://', 'pb:\\/\\/')  # noqa: E731
        body = (f"{self._local_nav(lang, 'files')}<h1>{esc(title)}</h1><p id='status' role='status'></p><section class='box' id='play'></section>"
                f"<p class='note'>{esc(tr('Ce fichier s’ouvre aussi dans ProAppli Tabler et dans le jeu de quiz ProAppli.', 'This file also opens in ProAppli Tabler and in the ProAppli quiz game.'))}</p>")
        return self._books_html(lang, title, body, f'var Q={data(qs)},W={data(words)};' + QUIZ_JS, QUIZ_CSS)
