"""Page pb://studio : formulaire qui prépare, avec l'IA, un document à lire, à écouter ou à présenter (voir core.studio).

Partagée par les versions GTK et Qt. Un seul travail d'IA à la fois, commun avec le Carnet IA."""
from __future__ import annotations

import json
import re
import time
from urllib.parse import urlencode

from gi.repository import GLib

from core import ai, outline as OL, studio as ST, study as SY, tomd, userfiles as UF
from core.memory import chunks
from ui_linux.books_ui import esc

MAX_PASTE = 20000
COUNT = re.compile(r'(\d+) (?:sur|of) (\d+)|(\d+) %')
STUDIO_CSS = """
form.st fieldset{border:1px solid var(--border);border-radius:12px;margin:14px 0;padding:10px 14px}form.st legend{font-weight:700;padding:0 6px}
form.st select,form.st input[type=text],form.st textarea{width:100%;box-sizing:border-box}form.st textarea{font:inherit;padding:8px 10px;border-radius:10px}.opt{display:block;padding:7px 0;cursor:pointer}.opt input{width:auto;margin-right:8px}
.wait{width:100%;height:14px;margin:6px 0 12px;accent-color:var(--accent)}
.off{display:none}.main.big{font-size:17px;padding:12px 20px}form.st details{margin:14px 0}
"""
STUDIO_JS = """
var F=document.getElementById('st');
function parts(n,l){var b=2;[2500,6000,12000,18000].forEach(function(x){if(n>x)b++});return Math.max(2,Math.min(8,b+({court:-2,detaille:2}[l]||0)))}
function sync(){if(!F)return;var E=F.elements,g=E.goal.value,src=E.src.value,o=E.form.selectedOptions[0];
 var guided=T.guided.indexOf(g)>=0,me=guided&&E.who.value==='moi',an=g==='analyse';
 F.querySelectorAll('[data-for]').forEach(function(e){e.classList.toggle('off',e.dataset.for.split(' ').indexOf(g)<0||(me&&!e.dataset.guide))});
 document.getElementById('two').classList.toggle('off',!(an||(g==='comprendre'&&E.form.value!=='recit')));
 if(an)o=F.querySelector('#f-form option[value=debat]');
 E.v1.placeholder=g==='presentation'?T.speaker:o.dataset.a;E.v2.placeholder=o.dataset.b;
 document.getElementById('avant').classList.toggle('off',(me&&g==='dissertation')||T.study.indexOf(g)>=0);var B=document.getElementById('b-go'),L=me?T.start:T.make;if(B.textContent!==L)B.textContent=L;
 document.getElementById('paste').classList.toggle('off',src!=='texte');E.text.required=src==='texte';est()}
function est(){var E=F.elements,g=E.goal.value,n=E.src.value==='texte'?E.text.value.length:+E.src.selectedOptions[0].dataset.size||0,m='';
 if(n>200){var w=Math.max(100,Math.round(n/600)*100).toLocaleString(T.lang);
  m=T.study.indexOf(g)>=0?T.whole:n>T.long&&g!=='analyse'?T.big:g==='analyse'||g==='fiche'||g==='dissertation'?T.any:T.some;m=m.replace('%w',w).replace('%p',parts(n,Len.value))}
 var x=document.getElementById('est');if(x.textContent!==m)x.textContent=m}
var Len=document.getElementById('f-length');if(F){F.addEventListener('change',sync);sync();
 var tm;F.elements.text.addEventListener('input',function(){clearTimeout(tm);tm=setTimeout(est,700)});
 F.elements.src.addEventListener('change',function(){F.elements.dest.value=this.value.indexOf('projet:')===0?this.value.slice(7):''})}
"""


class StudioMixin:
    def _studio(self) -> dict:
        if getattr(self, '_studio_state', None) is None:
            self._studio_state = {'page': None, 'run': False, 'msg': '', 'done': None, 'flash': '', 'focus': '', 'text': '', 'src': '', 'plan': '', 'who': 'moi', 'avis': '', 'essay': None}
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

    @staticmethod
    def _studio_bar(msg: str) -> float:
        """Avancement lu dans le message (« 3 sur 12 », « 40 % ») ; -1 si inconnu : la barre est alors animée."""
        m = (COUNT.findall(msg) or [None])[-1]
        if not m:
            return -1
        return min(1.0, int(m[2]) / 100 if m[2] else max(0, int(m[0]) - 1) / max(1, int(m[1])))

    def _studio_tell(self, msg: str) -> None:
        def run():
            self._studio()['msg'] = msg
            bar = self._studio_bar(msg)
            move = "var b=document.getElementById('bar');if(b){" + (f'b.value={bar:.3f}' if bar >= 0 else "b.removeAttribute('value')") + '}'
            for t in list(getattr(self, '_tabs', [])):
                if str(getattr(t, '_internal_uri', '') or '') == 'pb://studio':
                    try:
                        t.webview.run_javascript(self._js('say', msg), None, None, None)
                        t.webview.run_javascript(move, None, None, None)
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

    def _studio_open(self, src: str, flash: str = '') -> None:
        """Montre l'atelier : son onglet s'il est déjà ouvert, sinon un nouveau. Un travail en cours n'est pas dérangé."""
        st = self._studio()
        if not st['run']:
            st.update(src=src, done=None, plan='', essay=None, flash=flash, focus='')
        tab = next((t for t in self._tabs if str(getattr(t, '_internal_uri', '') or '') == 'pb://studio' and not getattr(t, 'private', False)), None)
        if tab is not None and self._ui_show_tab(tab):
            self.studio_load(tab, 'pb://studio')
        else:
            self.open_url_in_new_tab('pb://studio')

    def _studio_action(self, action: str, get, qs: dict) -> None:
        tr, st = self._tf, self._studio()
        if self.private_refused():
            return
        if action == 'open':                    # depuis le Carnet IA : la page affichée, ou le projet choisi
            src, st['goal'] = get('s'), get('g') if get('g') in ST.GOALS else ''
            url = str(getattr(self.current_tab(), 'uri', '') or '')
            if src != 'page':
                self._studio_open(src)
            elif not url.startswith(('http://', 'https://', 'file://', 'pb://books', 'pb://text')):
                self._studio_open('', tr('Aucune page web n’est affichée : choisissez un projet, ou collez un texte.', 'No web page is shown: choose a project, or paste a text.'))
            else:
                def got(title, md, url):
                    st['page'] = (title, md, url)
                    self._studio_open('page')
                self._ask_page(got)
        elif action == 'new':
            st.update(done=None, plan='', essay=None)
            self._studio_show(focus='h-studio')
        elif action == 'plan':
            if (UF.resolve(self.base_dir, get('d')) / OL.PLAN_NAME).is_file():
                st.update(done=None, plan=get('d'), essay=None)
                self._studio_show(focus='h-plan')
        elif action == 'write':
            self._studio_write(get, qs)
        elif action == 'camp' and st['essay']:
            self._studio_camp(get)
        elif action == 'synthese' and st['essay'] and st['essay'].get('sides'):
            self._studio_synthese(get('mine')[:6000])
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
                st['who'] = ST.clean(d['last'])['who']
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
        st.update(who=opts['who'], avis=get('avis')[:2000])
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
        page, pasted, before = st['page'], st['text'], st['avis']
        guided = opts['goal'] == 'dissertation' and opts['who'] == 'moi'
        dest = get('dest') if get('dest') in UF.projects(self.base_dir) else tr('Atelier', 'Studio')

        title = page[0] if src == 'page' else tr('Texte collé', 'Pasted text')
        name = model['model'] if isinstance(model, dict) else model

        def work(stop):
            if project:
                mem.update()
                texts = mem.texts('projet:' + project)
            else:
                texts = [('', title, chunks(page[1] if src == 'page' else pasted))]
            tell = lambda f, e: self._studio_tell(tr(f, e))  # noqa: E731
            study = opts['goal'] in ST.STUDY
            long = not study and OL.is_long(texts, model, opts)
            plan = OL.build(texts, model, opts, stop, tell, OL.Kept(self.base_dir)) if long else None
            if guided and not long:         # d'abord la question : l'utilisateur choisit son camp
                q = ST.question(texts, model, opts, stop, tell, find=self._studio_find(project))
                st['essay'] = {**q, 'texts': texts, 'notes': '', 'opts': opts, 'project': project, 'dest': dest, 'folder': '', 'web': page[2] if src == 'page' and page[2].startswith('http') else ''}
                return tr('Voici la question. À vous de prendre position.', 'Here is the question. Your turn to take a position.'), 'h-essay'
            if study:
                kind, info, data = SY.build(texts, model, opts, stop, tell, OL.Kept(self.base_dir))
            elif not long:
                title_, md, info, quizzes = ST.make(texts, model, opts, stop, tell, find=self._studio_find(project), before=before)
                if src == 'page' and page[2].startswith('http'):
                    info['source'] = page[2]
            if dest not in UF.projects(self.base_dir):
                UF.new_project(self.base_dir, dest)
            folder = UF.resolve(self.base_dir, 'documents/' + dest)
            origin = 'projet:' + project
            if (long or study) and not project:     # le texte est gardé : pour écrire les chapitres plus tard, ou retrouver les citations
                web = {'source': page[2]} if src == 'page' and page[2].startswith('http') else {}
                origin = f"documents/{dest}/sources/{self._studio_keep(folder / 'sources', title, page[1] if src == 'page' else pasted, web)}"
            if study:
                made, extra = SY.save(folder / 'ia', kind, project or title, data, info, opts['lang'], name, origin)
                base = f'documents/{dest}/ia/'
                st['done'] = {'title': made.name.rsplit('.', 2)[0], 'doc': base + made.name, 'quiz': [], 'project': dest, 'lu': '100 %', 'study': True, 'extra': [base + f.name for f in extra]}
                self.files_refresh_index()
                return tr('Votre étude est prête.', 'Your study is ready.'), 'h-done'
            if long:
                made = OL.save(folder / 'ia', plan, opts, origin, name, before)
                st['plan'] = f'documents/{dest}/ia/{made.parent.name}'
                self.files_refresh_index()
                return tr('Le sommaire est prêt. Choisissez les chapitres à écrire.', 'The outline is ready. Choose the chapters to write.'), 'h-plan'
            doc, tables = ST.save(folder / 'ia', title_, md, info, quizzes, opts['lang'], name)
            base = f'documents/{dest}/ia/'
            st['done'] = {'title': title_, 'doc': base + doc.name, 'quiz': [base + f.name for f in tables], 'project': dest, 'lu': info['lu'], 'aide': info.get('aide')}
            self.files_refresh_index()
            return tr('Votre document est prêt.', 'Your document is ready.'), 'h-done'
        self._studio_job(work)

    @staticmethod
    def _studio_keep(folder, title: str, text: str, web: dict) -> str:
        """Range le texte dans les sources du projet, une seule fois ; renvoie le nom du fichier."""
        name, text = UF.clean_name(title, 'document', 100), text.replace('\r\n', '\n')      # un formulaire envoie des \r\n
        for f in sorted(folder.glob('*.doc.md')) if folder.is_dir() else []:
            if f.name.startswith(name) and tomd.split_front(f.read_text('utf-8', 'replace'))[1].strip() == text.strip():
                return f.name
        return tomd.save(folder, title, 'doc', text, **web).name

    def _studio_job(self, work) -> None:
        """Lance work(stop) -> (message, focus) ; l'atelier montre la fin, bonne ou mauvaise."""
        tr, st = self._tf, self._studio()

        def job(stop):
            try:
                msg, focus = work(stop)
            except InterruptedError:
                self._studio_end(tr('Arrêté. Ce qui est déjà fait est gardé.', 'Stopped. What is already done is kept.'), 'h-studio')
                raise
            except OSError as e:
                self._studio_end(e.strerror or str(e), 'h-studio')
                raise
            except Exception as e:
                self._studio_end(tr('Cela a échoué : ', 'This failed: ') + repr(e)[:160], 'h-studio')
                raise
            self._studio_end(msg, focus)
            return msg, 'h-made'
        st['msg'] = tr('Préparation… cela peut prendre plusieurs minutes.', 'Preparing… this may take several minutes.')
        self._nb_run(st['msg'], job)            # refuse si l'IA travaille déjà
        st['run'] = True
        self._studio_show(st['msg'], 'b-stop')

    def _studio_sense(self, scope: str, stop):
        """Termine le calcul du sens de ces textes, puis renvoie cherche(idées) -> proximités ; None sans le petit modèle.
        Ce qui est calculé est gardé : un gros livre n'est long que la première fois."""
        tr, model, mem = self._tf, ai.embed_model(), self._memory()
        if not model:
            return None
        try:
            start, total, left = time.monotonic(), 0, 1
            while left:
                if stop.is_set():
                    raise InterruptedError
                left = mem.embed_step(model, 8, scope)
                total = total or left + 8
                if left:
                    spent = time.monotonic() - start
                    mins = max(1, round(spent / (total - left) * left / 60)) if total > left else 1
                    pc = int(100 * (total - left) / total)
                    self._studio_tell(tr(f'Lecture du sens de vos textes, une seule fois : {pc} % (encore {mins} min environ)…',
                                         f'Reading the meaning of your texts, only once: {pc} % (about {mins} min left)…'))
        except InterruptedError:
            raise
        except Exception as e:                  # le choix par les mots suffit pour continuer
            print('studio sense:', repr(e))

        def near(ideas):
            try:
                return mem.nearness(ideas, scope, model)
            except Exception as e:
                print('studio sense:', repr(e))
                return {}
        return near

    def _studio_find(self, project: str):
        """Recherche des passages par le sens dans un projet ; None si le petit modèle n'est pas installé."""
        model, mem = ai.embed_model() if project else '', self._memory()
        if not model:
            return None

        def find(subject, room):
            try:
                return mem.passage(subject, 'projet:' + project, model, room, per_file=14)[0]
            except Exception as e:              # la recherche par les mots prend le relais
                print('studio find:', repr(e))
                return ''
        return find

    def _studio_write(self, get, qs: dict) -> None:
        """Écrit les chapitres cochés d'un sommaire, ou un seul document sur l'ensemble."""
        tr, st, rel = self._tf, self._studio(), get('d')
        folder = UF.resolve(self.base_dir, rel)
        plan = OL.read(folder / OL.PLAN_NAME)
        opts = ST.clean({**(ST.load(self.base_dir)['last'] or {}), 'goal': get('goal') if get('goal') not in ST.STUDY else 'fiche', 'who': get('who')})
        st['who'] = opts['who']
        whole = bool(get('all'))
        picked = [n for n in range(1, len(plan['parties']) + 1) if str(n) in (qs.get('n') or [])]
        if not whole and not picked:
            raise OSError(tr('Cochez au moins un chapitre.', 'Tick at least one chapter.'))
        model, mem, origin = self._nb_model(), self._memory(), plan['source']
        name = model['model'] if isinstance(model, dict) else model
        project = origin[7:] if origin.startswith('projet:') else rel.split('/')[1] if not origin else ''

        def work(stop):
            mem.update()
            if project:
                texts = mem.texts('projet:' + project)
            else:
                meta, text = tomd.split_front(UF.resolve(self.base_dir, origin).read_text('utf-8', 'replace'))
                texts = [(origin, meta.get('title') or plan['titre'], chunks(text))]
            if whole:
                notes = '\n\n'.join([plan['titre'], plan['resume']] + [f"{p['titre']} : {p['resume']}\n{ST.bullets(p['points'])}" for p in plan['parties']])
                if opts['goal'] == 'dissertation' and opts['who'] == 'moi':
                    q = ST.question(texts, model, opts, stop, lambda f, e: self._studio_tell(tr(f, e)), notes)
                    st['essay'] = {**q, 'texts': texts, 'notes': notes, 'opts': opts, 'project': project, 'dest': rel.split('/')[1], 'folder': rel, 'web': ''}
                    return tr('Voici la question. À vous de prendre position.', 'Here is the question. Your turn to take a position.'), 'h-essay'
                title, md, info, quizzes = ST.make(texts, model, opts, stop, lambda f, e: self._studio_tell(tr(f, e)), notes, self._studio_find(project))
                ST.save(folder, title, md, info, quizzes, opts['lang'], name)
                self.files_refresh_index()
                return tr(f'« {title} » est prêt.', f'“{title}” is ready.'), 'h-plan'
            sense = self._studio_sense('projet:' + project if project else origin.rpartition('/')[0], stop)
            for k, n in enumerate(picked, 1):
                part, where = plan['parties'][n - 1], tr(f'Chapitre {n} ({k} sur {len(picked)})', f'Chapter {n} ({k} of {len(picked)})')
                some = OL.select(OL.scope(texts, part), part, 40000 if isinstance(model, dict) else 9000, sense(OL.ideas(part)) if sense else None) or OL.scope(texts, part)
                about = (f'Ce document est le chapitre {n} sur {len(plan["parties"])} de « {plan["titre"]} ». Il traite seulement de « {part["titre"]} »'
                         + (f' : {" ".join(part["points"])[:1500]}' if part['points'] else '') + '. Les autres sujets ont leur propre chapitre.')
                _t, md, info, quizzes = ST.make(some, model, opts, stop, lambda f, e, w=where: self._studio_tell(f'{w} : {tr(f, e)}'), '', self._studio_find(project), about)
                info['lu'] = tr('passages du chapitre', 'passages of the chapter')
                ST.save(folder, f"{n}. {part['titre']}", md, info, quizzes, opts['lang'], name, f'{n:02d}')      # gardé tout de suite
            self.files_refresh_index()
            return tr(f'{len(picked)} chapitre(s) prêt(s).', f'{len(picked)} chapter(s) ready.'), 'h-plan'
        st['plan'] = rel
        self._studio_job(work)

    def _studio_camp(self, get) -> None:
        """Dissertation guidée : l'utilisateur a choisi sa position, l'IA défend l'autre."""
        tr, st, e = self._tf, self._studio(), self._studio()['essay']
        e.update(camp=get('camp'), raisons=get('raisons')[:4000], question=ST.line(get('question'), 300) or e['question'])
        if e['camp'] not in ('oui', 'non', 'hesite'):
            raise OSError(tr('Choisissez votre position.', 'Choose your position.'))
        model = self._nb_model()
        name = model['model'] if isinstance(model, dict) else model

        def work(stop):
            title, md, info, sides = ST.debate(e['texts'], model, e['opts'], e['titre'], e['question'], e['camp'], e['raisons'], stop, lambda f, g: self._studio_tell(tr(f, g)), e['notes'], self._studio_find(e['project']))
            if e['web']:
                info['source'] = e['web']
            if e['dest'] not in UF.projects(self.base_dir):
                UF.new_project(self.base_dir, e['dest'])
            base = e['folder'] or f"documents/{e['dest']}/ia"
            doc, _q = ST.save(UF.resolve(self.base_dir, base), title, md, info, [], e['opts']['lang'], name)
            e.update(sides=sides, base=base)
            st['done'] = {'title': title, 'doc': f'{base}/{doc.name}', 'quiz': [], 'project': e['dest'], 'lu': info['lu'], 'aide': 'guide'}
            self.files_refresh_index()
            return tr('Votre dissertation est préparée. À vous d’écrire.', 'Your essay is prepared. Your turn to write.'), 'h-done'
        self._studio_job(work)

    def _studio_synthese(self, mine: str) -> None:
        """Les synthèses de l'IA, dans un document à part : celui de l'utilisateur n'est pas touché."""
        tr, st, e = self._tf, self._studio(), self._studio()['essay']
        e['mine'] = mine
        model = self._nb_model()
        name = model['model'] if isinstance(model, dict) else model

        def work(stop):
            title, md, info = ST.syntheses(e['texts'], model, e['opts'], e['titre'], e['question'], e['sides'], mine, stop, lambda f, g: self._studio_tell(tr(f, g)))
            doc, _q = ST.save(UF.resolve(self.base_dir, e['base']), title, md, info, [], e['opts']['lang'], name)
            st['done']['syntheses'] = f"{e['base']}/{doc.name}"
            self.files_refresh_index()
            return tr('Les synthèses de l’IA sont prêtes.', 'The AI’s syntheses are ready.'), 'h-done'
        self._studio_job(work)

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
                        f"<progress id='bar' class='wait' max='1'{f' value={chr(39)}{bar:.3f}{chr(39)}' if (bar := self._studio_bar(st['msg'])) >= 0 else ''} aria-label='{esc(tr('Avancement', 'Progress'))}'></progress>"
                        f"<div class='acts'>{self._book_btn('studio-stop', tr('Arrêter', 'Stop'), ident='b-stop')}</div></div>")
        if st['done']:
            d = st['done']
            read, where = d['lu'], d['project']
            opened = lambda rel, label, title='', cls='': self._book_btn('nb-open?' + urlencode({'p': rel}), label, title, cls)  # noqa: E731
            quiz = ''.join(opened(q, tr(f'Quiz {i}', f'Quiz {i}') if len(d['quiz']) > 1 else 'Quiz') for i, q in enumerate(d['quiz'], 1))
            less = '' if d['lu'] == '100 %' else f"<p class='note'>{esc(tr(f'Vos textes sont longs : l’IA en a lu {read}, répartis partout.', f'Your texts are long: the AI read {read} of them, spread throughout.'))}</p>"
            for x in d.get('extra') or []:
                quiz += opened(x, tr('Chronologie, pour Writer', 'Timeline, for Writer'))
            if d.get('syntheses'):
                quiz += opened(d['syntheses'], tr('Comparer avec les synthèses de l’IA', 'Compare with the AI’s syntheses'))
            more = ''
            if st['essay'] and not d.get('syntheses'):
                more = (f"<form class='st box' action='pb://action/studio-synthese' method='get'><h2>{esc(tr('Votre synthèse d’abord', 'Your synthesis first'))}</h2>"
                        f"<p>{esc(tr('Lisez les deux positions, puis écrivez votre réponse. L’IA montrera les siennes ensuite.', 'Read both positions, then write your answer. The AI will show its own afterwards.'))}</p>"
                        f"<label for='f-mine'>{esc(tr('Votre synthèse, en quelques phrases (facultatif)', 'Your synthesis, in a few sentences (optional)'))}</label><textarea id='f-mine' name='mine' rows='6' maxlength='6000'>{esc(st['essay'].get('mine', ''))}</textarea>"
                        f"<p><button type='submit' id='b-mine' class='btn'>{esc(tr('Voir les synthèses de l’IA', 'Show the AI’s syntheses'))}</button></p></form>")
            return page(f"<section class='box'><h2 id='h-done' tabindex='-1'>{esc(d['title'])}</h2><p>{esc(tr('Le plan et les questions sont prêts : ouvrez-le et écrivez votre texte.', 'The outline and the questions are ready: open it and write your text.') if d.get('aide') else tr('Dépliez une citation pour voir le passage du texte.', 'Unfold a quote to see the passage in the text.') if d.get('study') else tr('Relisez-le et corrigez-le : l’IA peut se tromper.', 'Read and correct it: the AI can be wrong.'))}</p>"
                        f"<div class='acts'>{opened(d['doc'], tr('Ouvrir et écrire', 'Open and write') if d.get('aide') else tr('Ouvrir', 'Open') if d.get('study') else tr('Lire et corriger', 'Read and correct'), d['title'], 'main')}{quiz}{self._book_btn('studio-new', tr('Créer un autre document', 'Create another document'))}</div>{less}"
                        f"<p class='note'>{esc(tr(f'Rangé dans le projet « {where} ». Il s’ouvre aussi dans ProAppli Writer.', f'Stored in the project “{where}”. It also opens in ProAppli Writer.'))}</p></section>{more}")
        if st['essay']:
            return page(self._studio_camp_html(st['essay']))
        if st['plan']:
            shown = self._studio_plan_html(st['plan'], en)
            if shown:
                return page(shown)
            st['plan'] = ''
        if UF.app_dir(self.base_dir) is None:
            return page(f"<p>{esc(tr('Choisissez d’abord le dossier où ranger vos documents :', 'First choose the folder for your documents:'))} <a href='pb://files'>{esc(tr('Mes fichiers', 'My files'))}</a></p>")
        kept = ST.load(self.base_dir)
        o = {**(kept['last'] or ST.clean({'lang': lang})), 'who': st['who']}
        if st.get('goal'):                      # demandé depuis le Carnet IA, pour cette fois
            o['goal'] = st['goal']
        projects, src = UF.projects(self.base_dir), st['src']
        def sel(key, label, table, goals=''):
            rows = []
            for k, v in table.items():
                voices = (v[3] if o['lang'] == 'en' else v[2]) if key == 'form' else ('', '')
                rows.append(f"<option value='{k}'{' selected' if o[key] == k else ''}" + (f" data-a='{esc(voices[0])}' data-b='{esc(voices[1])}'" if key == 'form' else '') + f">{esc(v if isinstance(v, str) else v[en])}</option>")
            hide = f" data-for='{goals}'" if goals else ''
            return f"<div{hide}><label for='f-{key}'>{esc(label)}</label><select id='f-{key}' name='{key}'>{''.join(rows)}</select></div>"

        def size(p):
            try:
                return self._memory().size('projet:' + p)
            except Exception:
                return 0
        sources = ([('page', tr('La page : ', 'The page: ') + st['page'][0][:90], len(st['page'][1]))] if st['page'] else []) + [('projet:' + p, tr('Projet : ', 'Project: ') + p, size(p)) for p in projects] + [('texte', tr('Un texte à coller', 'A text to paste'), 0)]
        src = src if src in [x[0] for x in sources] else sources[0][0]
        dest = src[7:] if src.startswith('projet:') else ''
        dests = [('', tr('Atelier', 'Studio'))] + [(p, p) for p in projects if p != tr('Atelier', 'Studio')]
        option = lambda rows, now: ''.join(f"<option value='{esc(x[0])}'{' selected' if x[0] == now else ''}{f' data-size={x[2]}' if len(x) > 2 else ''}>{esc(x[1])}</option>" for x in rows)  # noqa: E731
        radio = lambda key, table: ''.join(f"<label class='opt'><input type='radio' name='{key}' value='{k}'{' checked' if o[key] == k else ''}>{esc(v[en])}</label>" for k, v in table.items())  # noqa: E731
        techs = ''.join(f"<label class='opt'><input type='checkbox' name='techs' value='{k}'{' checked' if k in o['techs'] else ''}>{esc(v[en])}</label>" for k, v in ST.TECHS.items())
        far = self._nb_far()
        who = tr('🖥 Votre texte sera envoyé à votre serveur d’IA, et à lui seul.', '🖥 Your text will be sent to your AI server, and only there.') if far == 'serveur' else tr('🌐 Votre texte sera envoyé à OpenRouter et au service d’IA choisi.', '🌐 Your text will be sent to OpenRouter and the chosen AI service.') if far else (
            tr('💻 Tout se fait sur cet ordinateur. Une petite IA réussit mieux un survol qu’une analyse fouillée.', '💻 Everything happens on this computer. A small AI does an overview better than an in-depth analysis.') if ai.models() else
            tr('Aucune IA trouvée. Ouvrez le Carnet IA (Ctrl+Maj+I) pour en choisir une.', 'No AI found. Open the AI notebook (Ctrl+Shift+I) to choose one.'))
        presets = ''.join(f"<li>{self._book_btn('studio-use?' + urlencode({'n': n}), n)} {self._book_btn('studio-forget?' + urlencode({'n': n}), tr('Supprimer', 'Delete'), n)}</li>" for n in kept['presets'])
        body = [f"<p>{esc(tr('Un texte, une page web ou un projet devient un document à lire, à écouter ou à présenter.', 'A text, a web page or a project becomes a document to read, listen to or present.'))}</p>"]
        if presets:
            body.append(f"<details class='box'><summary>{esc(tr('Mes réglages gardés', 'My saved settings'))}</summary><ul class='books'>{presets}</ul></details>")
        plans = ''.join(f"<li>{self._book_btn('studio-plan?' + urlencode({'d': rel}), p['titre'])}</li>" for rel, p in OL.found(self.base_dir)[:20])
        if plans:
            body.append(f"<details class='box'><summary>{esc(tr('Mes sommaires : continuer un long texte', 'My outlines: continue a long text'))}</summary><ul class='books'>{plans}</ul></details>")
        words = {'start': tr('Commencer', 'Start'), 'make': tr('Créer le document', 'Create the document'), 'guided': list(ST.GUIDED), 'study': list(ST.STUDY), 'whole': tr('Environ %w mots : l’IA lira tout le texte. Vous pouvez arrêter et reprendre plus tard.', 'About %w words: the AI will read the whole text. You can stop and continue later.'), 'long': OL.LONG, 'lang': lang, 'speaker': tr('Présentateur', 'Speaker'), 'some': tr('Environ %w mots : %p parties.', 'About %w words: %p parts.'), 'any': tr('Environ %w mots.', 'About %w words.'),
                 'big': tr('Texte long, environ %w mots : l’IA fera d’abord un sommaire détaillé, puis vous choisirez les chapitres à écrire.', 'Long text, about %w words: the AI will first write a detailed outline, then you will choose the chapters to write.')}
        body.append(
            f"<script>var T={json.dumps(words).replace('</', '<')}</script><form id='st' class='st box' action='pb://action/studio-go' method='get'><fieldset><legend>{esc(tr('Que voulez-vous créer ?', 'What do you want to create?'))}</legend>{radio('goal', {k: v for k, v in ST.GOALS.items() if k not in ST.STUDY})}</fieldset>"
            f"<fieldset><legend>{esc(tr('Ou étudier un livre, un projet', 'Or study a book, a project'))}</legend>{radio('goal', {k: ST.GOALS[k] for k in ST.STUDY})}</fieldset>"
            f"<fieldset data-for='{' '.join(ST.GUIDED)}' data-guide='1'><legend>{esc(tr('Qui écrit ?', 'Who writes?'))}</legend>{radio('who', ST.WHO)}</fieldset>"
            f"<div class='fields'><div class='big'><label for='f-src'>{esc(tr('À partir de', 'From'))}</label><select id='f-src' name='src'>{option(sources, src)}</select></div></div>"
            f"<div id='paste'><label for='f-text'>{esc(tr('Votre texte', 'Your text'))}</label><textarea id='f-text' name='text' rows='6' maxlength='{MAX_PASTE}'>{esc(st['text'])}</textarea></div>"
            f"<p id='est' role='status' class='note'></p>"
            f"<div class='fields'>{sel('form', tr('Format', 'Format'), ST.FORMS, 'comprendre')}{sel('level', tr('Public', 'Audience'), ST.LEVELS)}{sel('tone', tr('Ton', 'Tone'), ST.TONES)}</div>"
            f"<details><summary>{esc(tr('Plus d’options', 'More options'))}</summary><div class='fields'>{sel('length', tr('Longueur', 'Length'), ST.LENGTHS)}{sel('quiz', 'Quiz', ST.QUIZZES, ' '.join(ST.WITH_QUIZ))}{sel('lang', tr('Langue du document', 'Document language'), ST.LANGS)}"
            f"<div><label for='f-dest'>{esc(tr('Ranger dans le projet', 'Store in the project'))}</label><select id='f-dest' name='dest'>{option(dests, dest)}</select></div></div>"
            f"<fieldset data-for='comprendre'><legend>{esc(tr('Pour mieux retenir', 'To remember better'))}</legend>{techs}</fieldset>"
            f"<div class='fields' data-for='comprendre analyse presentation'><div><label for='f-v1'>{esc(tr('Nom de la première voix', 'Name of the first voice'))}</label><input id='f-v1' name='v1' type='text' maxlength='24' value='{esc(o['v1'])}'></div>"
            f"<div id='two'><label for='f-v2'>{esc(tr('Nom de la deuxième voix', 'Name of the second voice'))}</label><input id='f-v2' name='v2' type='text' maxlength='24' value='{esc(o['v2'])}'></div></div>"
            f"<label for='f-note'>{esc(tr('Votre consigne (facultatif)', 'Your instruction (optional)'))}</label><input id='f-note' name='note' type='text' maxlength='500' value='{esc(o['note'])}' placeholder='{esc(tr('Exemple : insiste sur la partie historique', 'Example: focus on the history'))}'>"
            f"<label for='f-keep'>{esc(tr('Garder ces réglages sous le nom (facultatif)', 'Keep these settings as (optional)'))}</label><input id='f-keep' name='keep' type='text' maxlength='60' placeholder='{esc(tr('Exemple : Cours pour débutants', 'Example: Lesson for beginners'))}'></details>"
            f"<div id='avant'><label for='f-avis'>{esc(tr('Avant de commencer : que savez-vous déjà sur ce sujet, et qu’en pensez-vous ? (facultatif)', 'Before starting: what do you already know about this, and what do you think? (optional)'))}</label>"
            f"<textarea id='f-avis' name='avis' rows='3' maxlength='2000' aria-describedby='n-avis'>{esc(st['avis'])}</textarea><p class='note' id='n-avis'>{esc(tr('À la fin, vous verrez ce que le texte confirme ou contredit.', 'At the end, you will see what the text confirms or contradicts.'))}</p></div>"
            f"<p><button type='submit' id='b-go' class='btn main big'>{esc(tr('Créer le document', 'Create the document'))}</button></p><p class='note'>{esc(who)}</p></form>")
        return page(''.join(body))

    def _studio_camp_html(self, e: dict) -> str:
        """Dissertation guidée : la question, à corriger au besoin, et la position à choisir."""
        tr = self._tf
        camps = {'oui': tr('Oui', 'Yes'), 'non': tr('Non', 'No'), 'hesite': tr('Je ne sais pas encore : montre-moi les deux camps', 'I do not know yet: show me both sides')}
        rows = ''.join(f"<label class='opt'><input type='radio' name='camp' value='{k}' required{' checked' if e.get('camp') == k else ''}>{esc(v)}</label>" for k, v in camps.items())
        return (f"<form class='st box' id='camp' action='pb://action/studio-camp' method='get'><h2 id='h-essay' tabindex='-1'>{esc(e['titre'])}</h2><p>{esc(e['introduction'])}</p>"
                f"<label for='f-question'>{esc(tr('La question (vous pouvez la changer)', 'The question (you can change it)'))}</label><textarea id='f-question' name='question' rows='2' maxlength='300'>{esc(e['question'])}</textarea>"
                f"<fieldset><legend>{esc(tr('Votre réponse', 'Your answer'))}</legend>{rows}</fieldset>"
                f"<label for='f-raisons'>{esc(tr('Pourquoi ? Vos raisons, avec vos mots (facultatif)', 'Why? Your reasons, in your own words (optional)'))}</label><textarea id='f-raisons' name='raisons' rows='5' maxlength='4000'>{esc(e.get('raisons', ''))}</textarea>"
                f"<p class='acts'><button type='submit' id='b-camp' class='btn main'>{esc(tr('Continuer : l’IA défend l’autre position', 'Continue: the AI defends the other position'))}</button>{self._book_btn('studio-new', tr('Annuler', 'Cancel'))}</p></form>")

    def _studio_plan_html(self, rel: str, en: bool) -> str:
        """Un sommaire : ses chapitres à cocher, ceux déjà écrits à ouvrir."""
        tr = self._tf
        try:
            folder = UF.resolve(self.base_dir, rel)
            plan = OL.read(folder / OL.PLAN_NAME)
            others = sorted(f.name for f in folder.glob('*.doc.md') if f.name != OL.PLAN_NAME and not f.name[:2].isdigit())
        except OSError:
            return ''
        opened = lambda name, label, title='', cls='': self._book_btn('nb-open?' + urlencode({'p': f'{rel}/{name}'}), label, title, cls)  # noqa: E731
        rows = []
        for n, p in enumerate(plan['parties'], 1):
            file = OL.done(folder, n)
            points = f"<details><summary>{esc(tr('Idées clés', 'Key ideas'))}</summary><ul>{''.join(f'<li>{esc(x)}</li>' for x in p['points'])}</ul></details>" if p['points'] else ''
            head = f"<strong>{n}. {esc(p['titre'])}</strong>"
            head = f"{head} ✓ {opened(file, tr('Lire', 'Read'), p['titre'])}" if file else f"<label class='opt'><input type='checkbox' name='n' value='{n}' checked>{head}</label>"
            rows.append(f"<li>{head}<p>{esc(p['resume'])}</p>{points}</li>")
        goal = plan['goal'] if plan['goal'] in ST.GOALS else 'article'
        goals = ''.join(f"<option value='{k}'{' selected' if k == goal else ''}>{esc(v[en])}</option>" for k, v in ST.GOALS.items() if k not in ST.STUDY)
        writers = ''.join(f"<label class='opt'><input type='radio' name='who' value='{k}'{' checked' if self._studio()['who'] == k else ''}>{esc(v[en])}</label>" for k, v in ST.WHO.items())
        return (f"<section class='box'><h2 id='h-plan' tabindex='-1'>{esc(plan['titre'])}</h2><p>{esc(plan['resume'])}</p><div class='acts'>{opened(OL.PLAN_NAME, tr('Lire et corriger le sommaire', 'Read and correct the outline'))}"
                f"{self._book_btn('studio-new', tr('Retour à l’atelier', 'Back to the studio'))}</div></section>"
                f"<form class='st box' action='pb://action/studio-write' method='get'><input type='hidden' name='d' value='{esc(rel)}'><h2>{esc(tr('Chapitres', 'Chapters'))}</h2><ul class='books'>{''.join(rows)}</ul>"
                f"<label for='f-goal'>{esc(tr('Chaque chapitre devient', 'Each chapter becomes'))}</label><select id='f-goal' name='goal'>{goals}</select>"
                f"<fieldset><legend>{esc(tr('Qui écrit ? (dissertation, tutoriel, présentation, article)', 'Who writes? (essay, tutorial, presentation, article)'))}</legend>{writers}</fieldset>"
                f"<p class='acts'><button type='submit' class='btn main' id='b-write'>{esc(tr('Préparer les chapitres cochés', 'Prepare the ticked chapters'))}</button>"
                f"<button type='submit' class='btn' name='all' value='1'>{esc(tr('Un seul document sur l’ensemble', 'One document about the whole'))}</button></p>"
                f"<p class='note'>{esc(tr('Chaque chapitre est enregistré dès qu’il est fini : vous pouvez arrêter et reprendre plus tard.', 'Each chapter is saved as soon as it is finished: you can stop and continue later.'))}</p></form>"
                + (f"<section class='box'><h2>{esc(tr('Documents sur l’ensemble', 'Documents about the whole'))}</h2><div class='acts'>{''.join(opened(f, f[:-7]) for f in others)}</div></section>" if others else ''))
