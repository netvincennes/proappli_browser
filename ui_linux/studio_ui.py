"""Page pb://studio : formulaire qui prépare, avec l'IA, un document à lire, à écouter ou à présenter (voir core.studio).

Partagée par les versions GTK et Qt. Un seul travail d'IA à la fois, commun avec le Carnet IA."""
from __future__ import annotations

from urllib.parse import urlencode, urlsplit

from gi.repository import GLib

from core import ai, studio as ST, userfiles as UF
from core.memory import chunks
from ui_linux.books_ui import esc

MAX_PASTE = 20000
STUDIO_CSS = """
form.st fieldset{border:1px solid var(--border);border-radius:12px;margin:14px 0;padding:10px 14px}form.st legend{font-weight:700;padding:0 6px}
form.st select,form.st input[type=text],form.st textarea{width:100%;box-sizing:border-box}.opt{display:block;padding:7px 0;cursor:pointer}.opt input{width:auto;margin-right:8px}
.off{display:none}.main.big{font-size:17px;padding:12px 20px}form.st details{margin:14px 0}
"""
STUDIO_JS = """
var F=document.getElementById('st');
function sync(){if(!F)return;var g=F.elements.goal.value,make=g==='produire',crit=g==='critiquer',one=!crit&&F.elements.form.value==='recit',src=F.elements.src.value;
 F.querySelectorAll('.talk').forEach(function(e){e.classList.toggle('off',make)});F.querySelectorAll('.comp').forEach(function(e){e.classList.toggle('off',g!=='comprendre')});F.querySelectorAll('.two').forEach(function(e){e.classList.toggle('off',make||one)});
 var p=document.getElementById('paste');p.classList.toggle('off',src!=='texte');F.elements.text.required=src==='texte';
 var o=crit?F.querySelector('#f-form option[value=debat]'):F.elements.form.selectedOptions[0];F.elements.v1.placeholder=o.dataset.a;F.elements.v2.placeholder=o.dataset.b}
if(F){F.addEventListener('change',sync);sync();
 F.elements.src.addEventListener('change',function(){F.elements.dest.value=this.value.indexOf('projet:')===0?this.value.slice(7):''})}
"""


class StudioMixin:
    def _studio(self) -> dict:
        if getattr(self, '_studio_state', None) is None:
            self._studio_state = {'page': None, 'run': False, 'msg': '', 'done': None, 'flash': '', 'focus': '', 'text': '', 'src': ''}
        return self._studio_state

    def studio_load(self, tab, uri: str) -> None:
        tab._internal_uri = 'pb://studio'
        tab.webview.load_html(self.render_studio_page(self._effective_lang() or 'fr'), None)

    def _studio_show(self, flash: str = '', focus: str = '') -> None:
        """Réaffiche les onglets de l'atelier, depuis n'importe quel fil."""
        def run():
            st, seen = self._studio(), False
            for t in list(getattr(self, '_tabs', [])):
                if str(getattr(t, '_internal_uri', '') or '') == 'pb://studio':
                    st['flash'], st['focus'], seen = flash, focus, True
                    self.studio_load(t, 'pb://studio')
            if not seen and flash:
                self._announce(flash)
            return False
        GLib.idle_add(run)

    def _studio_tell(self, msg: str) -> None:
        def run():
            self._studio()['msg'] = msg
            for t in list(getattr(self, '_tabs', [])):
                if str(getattr(t, '_internal_uri', '') or '') == 'pb://studio':
                    try:
                        t.webview.run_javascript(self._js('say', msg), None, None, None)
                    except Exception:
                        pass
            return False
        GLib.idle_add(run)

    # --- actions ----------------------------------------------------------------------------------
    def handle_studio_action(self, action: str, qs: dict) -> bool:
        if not action.startswith('studio-'):
            return False
        get = lambda k: (qs.get(k) or [''])[0]  # noqa: E731
        try:
            self._studio_action(action[7:], get, qs)
        except UF.FilesUnavailable as e:
            self._studio_show(self._tf(str(e), f'Your files folder was not found: {e.path}.'))
        except OSError as e:
            self._studio_show(e.strerror or str(e))
        except Exception as e:
            print('studio action failed:', action, repr(e))
            self._studio_show(self._tf('Cette action a échoué : ', 'This action failed: ') + repr(e)[:160])
        return True

    def _studio_open(self, src: str) -> None:
        st = self._studio()
        st['src'], st['done'] = src, None
        self.open_url_in_new_tab('pb://studio')

    def _studio_action(self, action: str, get, qs: dict) -> None:
        tr, st = self._tf, self._studio()
        if self.private_refused():
            return
        if action == 'open':                    # depuis le Carnet IA : la page affichée, ou le projet choisi
            src = get('s')
            if src.startswith('projet:'):
                self._studio_open(src)
            else:
                def got(title, md, url):
                    st['page'] = (title, md, url)
                    self._studio_open('page')
                self._ask_page(got)
        elif action == 'new':
            st['done'] = None
            self._studio_show(focus='h-studio')
        elif action == 'stop':
            self._nb()['stop'].set()
        elif action == 'forget':
            d = ST.load(self.base_dir)
            if d['presets'].pop(get('n'), None) is not None:
                ST.store(self.base_dir, d)
            self._studio_show(tr('Réglages supprimés.', 'Settings deleted.'), 'h-studio')
        elif action == 'use':
            d = ST.load(self.base_dir)
            if get('n') in d['presets']:
                d['last'] = d['presets'][get('n')]
                ST.store(self.base_dir, d)
                self._studio_show(tr(f'Réglages « {get("n")} » repris.', f'Settings “{get("n")}” applied.'), 'b-go')
        elif action == 'go':
            self._studio_go(get, qs)

    def _studio_go(self, get, qs: dict) -> None:
        tr, st, src = self._tf, self._studio(), get('src')
        opts = ST.clean({**{k: get(k) for k in ST.DEFAULTS}, 'techs': qs.get('techs') or []})
        d = ST.load(self.base_dir)
        d['last'], keep = opts, UF.clean_name(get('keep'), '')[:60] if get('keep').strip() else ''
        if keep:
            d['presets'][keep] = opts
        ST.store(self.base_dir, d)
        st['src'], st['text'] = src, get('text')[:MAX_PASTE] if src == 'texte' else ''
        UF.need(self.base_dir)                  # avant de faire travailler l'IA : le dossier doit exister
        model, mem, project = self._nb_model(), self._memory(), ''
        if src.startswith('projet:') and src[7:] in UF.projects(self.base_dir):
            project = src[7:]
        elif src == 'texte':
            if len(st['text'].strip()) < 200:
                raise OSError(tr('Ce texte est trop court : collez au moins quelques phrases.', 'This text is too short: paste at least a few sentences.'))
        elif src != 'page' or not st['page']:
            raise OSError(tr('Choisissez d’abord une source.', 'Choose a source first.'))
        page, pasted = st['page'], st['text']
        dest = get('dest') if get('dest') in UF.projects(self.base_dir) else tr('Mes podcasts', 'My podcasts')

        def job(stop):
            try:
                if project:
                    mem.update()
                    texts = mem.texts('projet:' + project)
                elif src == 'page':
                    texts = [('', page[0], chunks(page[1]))]
                else:
                    texts = [('', tr('Texte collé', 'Pasted text'), chunks(pasted))]
                title, md, info, quizzes = ST.make(texts, model, opts, stop, lambda f, e: self._studio_tell(tr(f, e)))
                if src == 'page' and page[2].startswith('http'):
                    info['source'] = page[2]
                if dest not in UF.projects(self.base_dir):
                    UF.new_project(self.base_dir, dest)
                doc, tables = ST.save(UF.resolve(self.base_dir, 'documents/' + dest) / 'ia', title, md, info, quizzes, opts['lang'], model['model'] if isinstance(model, dict) else model)
                base = f'documents/{dest}/ia/'
                st['done'] = {'title': title, 'doc': base + doc.name, 'quiz': [base + f.name for f in tables], 'project': dest, 'lu': info['lu']}
                self.files_refresh_index()
            except InterruptedError:
                self._studio_end(tr('Arrêté. Vos réglages sont gardés.', 'Stopped. Your settings are kept.'), 'b-go')
                raise
            except OSError as e:
                self._studio_end(e.strerror or str(e), 'b-go')
                raise
            except Exception as e:
                self._studio_end(tr('Cela a échoué : ', 'This failed: ') + repr(e)[:160], 'b-go')
                raise
            self._studio_end(tr('Votre document est prêt.', 'Your document is ready.'), 'h-done')
            return tr(f'« {title} » : prêt.', f'“{title}”: ready.'), 'h-made'
        st['msg'] = tr('Préparation… cela peut prendre plusieurs minutes.', 'Preparing… this may take several minutes.')
        self._nb_run(st['msg'], job)            # refuse si l'IA travaille déjà
        st['run'] = True
        self._studio_show(st['msg'], 'b-stop')

    def _studio_end(self, msg: str, focus: str) -> None:
        self._studio()['run'] = False
        self._studio_show(msg, focus)

    # --- affichage --------------------------------------------------------------------------------
    def render_studio_page(self, lang: str = 'fr') -> str:
        lang = 'en' if lang == 'en' else 'fr'
        tr, st, en = self._tf, self._studio(), lang == 'en'
        self._books()
        self._book_flash, self._book_focus = st['flash'], st['focus']
        st['flash'] = st['focus'] = ''
        head = (f"{self._local_nav(lang, 'files')}<h1 id='h-studio' tabindex='-1'>{esc(tr('Atelier : créer un document avec l’IA', 'Studio: create a document with the AI'))}</h1>"
                f"<p id='status' role='status'>{esc(st['msg']) if st['run'] else ''}</p>")
        page = lambda body: self._books_html(lang, tr('Atelier', 'Studio'), head + body, STUDIO_JS, STUDIO_CSS)  # noqa: E731
        if st['run']:
            return page(f"<div class='box'><p>{esc(tr('L’IA écrit votre document. Vous pouvez continuer à naviguer.', 'The AI is writing your document. You can keep browsing.'))}</p>"
                        f"<div class='acts'>{self._book_btn('studio-stop', tr('Arrêter', 'Stop'), ident='b-stop')}</div></div>")
        if st['done']:
            d = st['done']
            read, where = d['lu'], d['project']
            opened = lambda rel, label, title='', cls='': self._book_btn('nb-open?' + urlencode({'p': rel}), label, title, cls)  # noqa: E731
            quiz = ''.join(opened(q, tr(f'Quiz {i}', f'Quiz {i}') if len(d['quiz']) > 1 else 'Quiz') for i, q in enumerate(d['quiz'], 1))
            less = '' if d['lu'] == '100 %' else f"<p class='note'>{esc(tr(f'Vos textes sont longs : l’IA en a lu {read}, répartis partout.', f'Your texts are long: the AI read {read} of them, spread throughout.'))}</p>"
            return page(f"<section class='box'><h2 id='h-done' tabindex='-1'>{esc(d['title'])}</h2><p>{esc(tr('Relisez-le et corrigez-le : l’IA peut se tromper.', 'Read and correct it: the AI can be wrong.'))}</p>"
                        f"<div class='acts'>{opened(d['doc'], tr('Lire et corriger', 'Read and correct'), d['title'], 'main')}{quiz}{self._book_btn('studio-new', tr('Créer un autre document', 'Create another document'))}</div>{less}"
                        f"<p class='note'>{esc(tr(f'Rangé dans le projet « {where} ». Il s’ouvre aussi dans ProAppli Writer.', f'Stored in the project “{where}”. It also opens in ProAppli Writer.'))}</p></section>")
        if UF.app_dir(self.base_dir) is None:
            return page(f"<p>{esc(tr('Choisissez d’abord le dossier où ranger vos documents :', 'First choose the folder for your documents:'))} <a href='pb://files'>{esc(tr('Mes fichiers', 'My files'))}</a></p>")
        kept = ST.load(self.base_dir)
        o = kept['last'] or ST.clean({'lang': lang})
        projects, src = UF.projects(self.base_dir), st['src']
        sel = lambda key, label, table, extra='': (  # noqa: E731
            f"<div{extra}><label for='f-{key}'>{esc(label)}</label><select id='f-{key}' name='{key}'>" + ''.join(
                f"<option value='{k}'{' selected' if o[key] == k else ''}"
                + (f" data-a='{esc((v[3] if o['lang'] == 'en' else v[2])[0])}' data-b='{esc((v[3] if o['lang'] == 'en' else v[2])[1])}'" if key == 'form' else '')
                + f">{esc(v if isinstance(v, str) else v[en])}</option>" for k, v in table.items()) + '</select></div>')
        sources = ([('page', tr('La page : ', 'The page: ') + st['page'][0][:90])] if st['page'] else []) + [('projet:' + p, tr('Projet : ', 'Project: ') + p) for p in projects] + [('texte', tr('Un texte à coller', 'A text to paste'))]
        src = src if src in dict(sources) else sources[0][0]
        dest = src[7:] if src.startswith('projet:') else ''
        dests = [('', tr('Mes podcasts', 'My podcasts'))] + [(p, p) for p in projects if p != tr('Mes podcasts', 'My podcasts')]
        option = lambda rows, now: ''.join(f"<option value='{esc(v)}'{' selected' if v == now else ''}>{esc(n)}</option>" for v, n in rows)  # noqa: E731
        goals = ''.join(f"<label class='opt'><input type='radio' name='goal' value='{k}'{' checked' if o['goal'] == k else ''}>{esc(v[en])}</label>" for k, v in ST.GOALS.items())
        techs = ''.join(f"<label class='opt'><input type='checkbox' name='techs' value='{k}'{' checked' if k in o['techs'] else ''}>{esc(v[en])}</label>" for k, v in ST.TECHS.items())
        far = self._nb_far()
        who = tr('🖥 Votre texte sera envoyé à votre serveur d’IA, et à lui seul.', '🖥 Your text will be sent to your AI server, and only there.') if far == 'serveur' else tr('🌐 Votre texte sera envoyé à OpenRouter et au service d’IA choisi.', '🌐 Your text will be sent to OpenRouter and the chosen AI service.') if far else (
            tr('💻 Tout se fait sur cet ordinateur. Une petite IA réussit mieux un survol qu’une analyse fouillée.', '💻 Everything happens on this computer. A small AI does an overview better than an in-depth analysis.') if ai.models() else
            tr('Aucune IA trouvée. Ouvrez le Carnet IA (Ctrl+Maj+I) pour en choisir une.', 'No AI found. Open the AI notebook (Ctrl+Shift+I) to choose one.'))
        presets = ''.join(f"<li>{self._book_btn('studio-use?' + urlencode({'n': n}), n)} {self._book_btn('studio-forget?' + urlencode({'n': n}), tr('Supprimer', 'Delete'), n)}</li>" for n in kept['presets'])
        body = [f"<p>{esc(tr('Un texte, une page web ou un projet devient un document à lire, à écouter ou à présenter.', 'A text, a web page or a project becomes a document to read, listen to or present.'))}</p>"]
        if presets:
            body.append(f"<details class='box'><summary>{esc(tr('Mes réglages gardés', 'My saved settings'))}</summary><ul class='books'>{presets}</ul></details>")
        body.append(
            f"<form id='st' class='st box' action='pb://action/studio-go' method='get'><fieldset><legend>{esc(tr('Que voulez-vous faire ?', 'What do you want to do?'))}</legend>{goals}"
            f"<p class='note'>{esc(tr('Pour « produire », l’IA propose un plan, des questions et des objections : c’est vous qui écrivez.', 'To “write”, the AI suggests an outline, questions and objections: you do the writing.'))}</p></fieldset>"
            f"<div class='fields'><div class='big'><label for='f-src'>{esc(tr('À partir de', 'From'))}</label><select id='f-src' name='src'>{option(sources, src)}</select></div></div>"
            f"<div id='paste'><label for='f-text'>{esc(tr('Votre texte', 'Your text'))}</label><textarea id='f-text' name='text' rows='6' maxlength='{MAX_PASTE}'>{esc(st['text'])}</textarea></div>"
            f"<div class='fields'>{sel('form', tr('Format', 'Format'), ST.FORMS, ' class=comp')}{sel('level', tr('Public', 'Audience'), ST.LEVELS)}{sel('tone', tr('Ton', 'Tone'), ST.TONES)}{sel('depth', tr('Durée', 'Length'), ST.DEPTHS, ' class=comp')}</div>"
            f"<details><summary>{esc(tr('Plus d’options', 'More options'))}</summary><div class='fields'>{sel('quiz', 'Quiz', ST.QUIZZES, ' class=talk')}{sel('lang', tr('Langue du document', 'Document language'), ST.LANGS)}"
            f"<div><label for='f-dest'>{esc(tr('Ranger dans le projet', 'Store in the project'))}</label><select id='f-dest' name='dest'>{option(dests, dest)}</select></div></div>"
            f"<div class='comp'><label class='opt'><input type='checkbox' name='critique' value='1'{' checked' if o['critique'] else ''}>{esc(tr('Esprit critique : ce que dit le texte, ce qui reste à vérifier, ce qui manque', 'Critical thinking: what the text says, what to check, what is missing'))}</label>"
            f"<fieldset><legend>{esc(tr('Pour mieux retenir', 'To remember better'))}</legend>{techs}</fieldset></div>"
            f"<div class='fields talk'><div><label for='f-v1'>{esc(tr('Nom de la première voix', 'Name of the first voice'))}</label><input id='f-v1' name='v1' type='text' maxlength='24' value='{esc(o['v1'])}'></div>"
            f"<div class='two'><label for='f-v2'>{esc(tr('Nom de la deuxième voix', 'Name of the second voice'))}</label><input id='f-v2' name='v2' type='text' maxlength='24' value='{esc(o['v2'])}'></div></div>"
            f"<label for='f-note'>{esc(tr('Votre consigne (facultatif)', 'Your instruction (optional)'))}</label><input id='f-note' name='note' type='text' maxlength='500' value='{esc(o['note'])}' placeholder='{esc(tr('Exemple : insiste sur la partie historique', 'Example: focus on the history'))}'>"
            f"<label for='f-keep'>{esc(tr('Garder ces réglages sous le nom (facultatif)', 'Keep these settings as (optional)'))}</label><input id='f-keep' name='keep' type='text' maxlength='60' placeholder='{esc(tr('Exemple : Cours pour débutants', 'Example: Lesson for beginners'))}'></details>"
            f"<p><button type='submit' id='b-go' class='btn main big'>{esc(tr('Créer le document', 'Create the document'))}</button></p><p class='note'>{esc(who)}</p></form>")
        return page(''.join(body))
