"""Mode « Critiquer » de l'Atelier : règles de l'esprit critique, consignes à l'IA et mise en forme.

Trois garde-fous : chaque procédé est appuyé par une phrase exacte du texte, vérifiée ici ; ce que l'IA ajoute de ses connaissances est
rangé à part et marqué « à vérifier » ; la synthèse n'est pas donnée, c'est l'utilisateur qui la construit."""
from __future__ import annotations

import re

# clé : (français, anglais, comment le reconnaître, question à se poser, la même en anglais)
SIGNS = {
    'mensonge': ('Affirmation contraire aux faits', 'Claim against the facts', 'le texte se contredit ou contredit ses propres chiffres', 'Quelle preuve permettrait de le vérifier ?', 'What evidence would settle it?'),
    'omission': ('Omission', 'Omission', 'un fait nécessaire pour juger est passé sous silence', 'Qu’est-ce qu’on ne me dit pas ?', 'What am I not being told?'),
    'biais': ('Présentation à sens unique', 'One-sided account', 'un seul point de vue, ou deux poids deux mesures', 'Que dirait l’autre camp ?', 'What would the other side say?'),
    'etiquette': ('Mot orienté ou étiquette', 'Loaded word or label', 'une personne ou une idée est jugée par le nom qu’on lui donne', 'Et si on le disait avec un mot neutre ?', 'What if a neutral word were used?'),
    'demiverite': ('Demi-vérité', 'Half-truth', 'vrai seulement dans certains cas, présenté comme toujours vrai', 'Dans quel contexte est-ce vrai ?', 'In what context is it true?'),
    'saturation': ('Saturation', 'Flooding', 'tant de détails que la question principale est noyée', 'Quelle est la question de départ ?', 'What was the original question?'),
    'diversion': ('Diversion', 'Red herring', 'un autre sujet détourne de la question posée', 'A-t-on répondu à la question ?', 'Was the question answered?'),
    'pente': ('Pente glissante', 'Slippery slope', 'une étape mènerait forcément au pire, sans le montrer', 'Chaque étape est-elle prouvée ?', 'Is each step proven?'),
    'experts': ('Autorité vague', 'Vague authority', '« les experts disent », sans nom ni source', 'Quels experts, et où l’ont-ils dit ?', 'Which experts, and where?'),
    'autorite': ('Appel à l’autorité', 'Appeal to authority', 'le titre ou la célébrité remplace la preuve', 'Que valent ses preuves, sans son titre ?', 'How good is the evidence without the title?'),
    'consensus': ('Consensus affirmé sans preuve', 'Consensus claimed without proof', '« tout le monde est d’accord », sans le montrer ni citer les désaccords', 'Qui n’est pas d’accord, et pourquoi ?', 'Who disagrees, and why?'),
    'verification': ('Vérification sélective', 'Selective fact-checking', 'on vérifie un seul camp ou un détail, pas l’essentiel', 'Qui vérifie, qui le paie, que disent d’autres vérificateurs et les notes du public ?', 'Who checks, who pays, and what do other checkers and public notes say?'),
    'doute': ('Doute présenté comme une maladie', 'Doubt treated as an illness', 'poser des questions serait un symptôme ou une faute', 'A-t-on répondu à la question, ou jugé celui qui la pose ?', 'Was the question answered, or the asker judged?'),
    'isolement': ('Menace d’isolement', 'Threat of isolation', 'parler ferait perdre sa place, ses amis ou son travail', 'Qui se tait, et par crainte de quoi ?', 'Who keeps quiet, and for fear of what?'),
    'peur': ('Peur', 'Fear', 'le danger est mis en avant sans être mesuré', 'Quel est le risque réel, en chiffres ?', 'What is the real risk, in numbers?'),
    'urgence': ('Fausse urgence ou rareté', 'False urgency or scarcity', 'il faudrait décider tout de suite, ou il n’en resterait presque plus', 'Que perd-on à attendre un jour ?', 'What is lost by waiting a day?'),
    'menace': ('Menace voilée', 'Veiled threat', 'une conséquence désagréable est laissée entendre, sans être dite', 'Que se passerait-il vraiment si je refuse ?', 'What would really happen if I refuse?'),
    'flatterie': ('Flatterie', 'Flattery', '« vous êtes trop intelligent pour croire les autres » : on vous félicite pour que vous soyez d’accord', 'Est-ce une preuve, ou un compliment ?', 'Is it evidence or a compliment?'),
    'pitie': ('Appel à la pitié', 'Appeal to pity', 'un malheur personnel sert à obtenir un avis ou une faveur sans rapport', 'Ce malheur a-t-il un lien avec la question ?', 'Is this misfortune related to the question?'),
    'conformisme': ('Pression du groupe', 'Peer pressure', '« 9 personnes sur 10 l’ont déjà fait », « personne ne pense cela »', 'Est-ce vrai parce que beaucoup le croient ?', 'Is it true because many believe it?'),
    'culpabilite': ('Culpabilisation', 'Guilt-tripping', 'ne pas être d’accord ferait de vous une mauvaise personne', 'Est-ce un argument, ou un reproche ?', 'Is it an argument or a reproach?'),
    'emotion': ('Émotion à la place d’un argument', 'Emotion instead of argument', 'on cherche à toucher plutôt qu’à démontrer', 'Que reste-t-il sans l’émotion ?', 'What is left without the emotion?'),
    'dilemme': ('Faux dilemme', 'False dilemma', 'deux choix seulement, alors qu’il en existe d’autres', 'Quelle est la troisième possibilité ?', 'What is the third option?'),
    'repetition': ('Répétition', 'Repetition', 'la même affirmation revient sans nouvelle preuve', 'Est-ce prouvé, ou seulement répété ?', 'Is it proven, or just repeated?'),
    'sources': ('Sources non indépendantes', 'Sources that are not independent', 'les sources se citent entre elles ou dépendent du même intérêt', 'Ces sources ont-elles le même propriétaire ?', 'Do these sources share an owner?'),
    'interets': ('Conflit d’intérêts', 'Conflict of interest', 'celui qui parle ou décide y gagne : lobby, passage entre ministère et entreprise, influenceur payé', 'À qui cela profite-t-il, et qui paie ?', 'Who benefits, and who pays?'),
    'chiffres': ('Chiffres qui habillent', 'Numbers as decoration', 'un chiffre ou une étude donne un air sérieux, sans source, sans comparaison ou hors contexte', 'D’où vient ce chiffre, et comparé à quoi ?', 'Where does the number come from, and compared with what?'),
    'posture': ('Mise en scène de soi', 'Staged sincerity', 'sincérité, proximité ou expérience affichées pour gagner la confiance', 'Le croirais-je si un autre le disait ?', 'Would I believe it from someone else?'),
    'ennemi': ('Nous contre eux', 'Us against them', 'un groupe est désigné comme l’ennemi pour rassembler', 'Ce groupe pense-t-il vraiment cela, et d’un seul bloc ?', 'Does that group really think this, and all alike?'),
    'slogan': ('Formule-choc', 'Slogan', 'une image ou un slogan remplace l’explication', 'Que veut dire cette phrase, concrètement ?', 'What does this phrase mean in practice?'),
    'sansacte': ('Paroles sans mesure concrète', 'Words without action', 'une promesse ou un appel sans loi, budget, date ni responsable', 'Qui fait quoi, quand, avec quel argent ?', 'Who does what, when, with what money?'),
    'choc': ('Doctrine du choc', 'Shock doctrine', 'une crise sert à faire accepter une mesure excessive ou durable', 'La mesure s’arrête-t-elle avec la crise ?', 'Does the measure end with the crisis?'),
}
FAIR = ('Tu aides à exercer l’esprit critique, sans censure et sans parti pris. C’est un exercice d’analyse : présenter une idée n’est pas l’approuver. Traite de la même façon les autorités et leurs opposants. '
        'Un procédé de manipulation ne prouve pas que l’idée est fausse. N’accuse personne sans preuve. ')

S = {'type': 'string'}


def _list(item, low, high):
    return {'type': 'array', 'items': item, 'minItems': low, 'maxItems': high}


def _obj(**p):
    return {'type': 'object', 'properties': p, 'required': list(p)}


THESIS = _obj(titre=S, these=S, arguments=_list(S, 1, 4), verifiable=_list(S, 0, 4), non_verifiable=_list(S, 0, 4))
FOUND = _obj(procedes=_list(_obj(nom={'type': 'string', 'enum': list(SIGNS)}, phrase=S, pourquoi=S), 0, 5))
BEYOND = _obj(antithese=_list(S, 2, 4), interets=_list(S, 1, 4), absent=_list(S, 1, 4), chercher=_list(S, 1, 4))
DEBATE = _obj(repliques=_list(_obj(voix={'type': 'string', 'enum': ['A', 'B']}, texte=S), 4, 10))


def _plain(s: str) -> str:
    return ' '.join(re.findall(r'\w+', s.casefold()))


def is_quoted(phrase: str, text: str) -> bool:
    """La phrase est-elle vraiment dans le texte ? Ponctuation, majuscules et « … » ne comptent pas."""
    bits = [b for b in map(_plain, re.split(r'\.{3}|…', phrase)) if b]
    whole = f' {_plain(text)} '
    return bool(bits) and len(' '.join(bits).split()) >= 3 and all(f' {b} ' in whole for b in bits)


def ask_rules(full: bool, free: bool) -> str:
    """Consignes ajoutées à une question du Carnet IA. full : les procédés avec leur explication (une IA locale lit peu). free : l'IA peut sortir du texte."""
    signs = ' ; '.join(f'{v[0]} ({v[2]})' if full else v[0] for v in SIGNS.values())
    beyond = ('« L’autre point de vue » : les meilleurs arguments de ceux qui ne sont pas d’accord, jamais en caricature. ' if free else
              '« Ce qui manque » : ce qu’il faudrait savoir pour juger, et que le texte ne dit pas. Ne donne pas de fait qui n’est pas dans le texte. ')
    return ('\n\nLe lecteur demande une réponse avec esprit critique. ' + FAIR + 'Réponds d’abord à la question, puis écris ces parties courtes, chacune avec son titre en gras :\n'
            '« Ce que dit l’auteur » : sa thèse dans sa version la plus solide, en séparant les faits vérifiables des opinions et des suppositions.\n'
            '« Procédés à repérer » : au plus 4, les plus nets. Pour chacun : son nom, la phrase recopiée mot pour mot du texte entre « et », son numéro, et la question que le lecteur doit se poser. '
            f'S’il n’y en a pas de net, dis-le : c’est une bonne réponse. Procédés possibles : {signs}.\n{beyond}\n'
            '« À qui cela profite ? » : qui y gagne, qui paie, qui contrôle, pour cette idée et pour l’idée contraire, seulement sous forme de questions.\n'
            '« Où vérifier » : documents d’origine, données, sources indépendantes et de camps opposés. N’invente aucune référence.\n'
            'Ne conclus pas à la place du lecteur : termine par une question qui l’aide à se faire son avis.')


def unquoted(answer: str, texts: list[str]) -> list[str]:
    """Phrases que l'IA met entre guillemets, mais qui ne sont dans aucun texte lu. Moins de cinq mots : un titre ou une expression, pas une citation."""
    out = []
    for q in re.findall(r'«\s*([^«»]{15,600}?)\s*»|“([^“”]{15,600}?)”|"([^"\n]{15,600})"', answer):
        q = q[0] or q[1] or q[2]
        if len(_plain(q).split()) >= 5 and not q.rstrip().endswith('?') and q not in out and not any(is_quoted(q, t) for t in texts):
            out.append(q)
    return out


def build(ask, pieces: list[str], source: str, voices: tuple[str, str], en: bool, stop, tell, line, slide, items) -> tuple[str, list[str]]:
    """(titre, blocs markdown). ask(texte, consigne, forme, longueur, libre) interroge l'IA ; libre : elle peut sortir du texte."""
    w = (lambda f, e: e if en else f)
    rows = lambda d, k: [x for x in (line(v, 400) for v in (d.get(k) or []) if isinstance(v, str)) if x]  # noqa: E731
    bullets = lambda xs: '\n'.join('- ' + x for x in xs)  # noqa: E731
    a, b = voices
    tell('Ce que dit l’auteur…', 'What the author says…')
    d = ask(source, 'Présente la thèse de l’auteur dans sa version la plus solide, sans la juger. titre : le sujet en quelques mots ; these : en une ou deux phrases ; arguments : ses meilleurs arguments ; '
            'verifiable : ce qu’on peut contrôler (faits, chiffres, dates) ; non_verifiable : ce qui est opinion, prévision ou intention supposée.', THESIS, 900, False)
    title, these, args = line(d.get('titre'), 80), line(d.get('these'), 600), rows(d, 'arguments')
    if not these:
        raise OSError('L’IA n’a pas su lire la thèse de l’auteur. Réessayez, ou choisissez une IA plus forte.')
    say = w('Ce que dit l’auteur', 'What the author says')
    out = [f'## 1. {say}', slide(say, args or [these]), these, bullets(args)]
    for k, f, e in (('verifiable', 'On peut le vérifier', 'Can be checked'), ('non_verifiable', 'Opinion ou supposition', 'Opinion or assumption')):
        if rows(d, k):
            out += [f'### {w(f, e)}', bullets(rows(d, k))]

    guide = '\n'.join(f'{k} : {v[0]}, {v[2]}' for k, v in SIGNS.items())
    found, dropped = [], 0
    for i, p in enumerate(pieces, 1):
        tell(f'Recherche des manipulations : {i} sur {len(pieces)}…', f'Looking for manipulation: {i} of {len(pieces)}…')
        d = ask(p, f'Voici des procédés qui trompent le lecteur :\n{guide}\n\nLesquels sont vraiment employés dans ce texte par son auteur ? Pour chacun : nom (le mot avant les deux-points), phrase (recopiée mot pour mot du texte, '
                'jamais modifiée), pourquoi (une phrase). Au plus 5, seulement les plus nets. S’il n’y en a pas, rends une liste vide : c’est une bonne réponse.', FOUND, 900, False)
        for r in items(d, 'procedes'):
            quote = str(r.get('phrase') or '')
            if r.get('nom') not in SIGNS or any(r['nom'] == n and _plain(quote) == _plain(q) for n, q, _y in found):
                continue
            if is_quoted(quote, p):
                found.append((r['nom'], quote, line(r.get('pourquoi'), 400)))
            else:
                dropped += 1
    found = found[:10]
    head = w('Procédés à repérer', 'Techniques to spot')
    out += [f'## 2. {head}']
    if found:
        out.append(slide(head, [SIGNS[n][en] for n, _q, _y in found]))
        for n, q, why in found:
            v = SIGNS[n]
            out += [f'### {v[en]}', f'> {line(q, 500)}', f'{why}\n\n**{w("À se demander", "Ask yourself")} :** {v[4 if en else 3]}']
        out.append('*' + w('Un procédé ne prouve pas que l’idée est fausse : il dit seulement où demander une preuve.', 'A technique does not prove the idea wrong: it only shows where to ask for evidence.') + '*')
    else:
        out.append(w('L’IA n’en a pas trouvé de net. Cela ne prouve pas qu’il n’y en a aucun.', 'The AI found no clear one. That does not prove there is none.'))
    if dropped:
        out.append('*' + w(f'{dropped} remarque(s) de l’IA écartée(s) : la phrase citée n’était pas dans le texte.', f'{dropped} remark(s) from the AI dropped: the quoted sentence was not in the text.') + '*')

    tell('L’autre point de vue et les intérêts…', 'The other point of view and the interests…')
    d = ask(source, 'Va maintenant au-delà du texte, avec tes connaissances. antithese : les meilleurs arguments de ceux qui ne sont pas d’accord, dans leur version la plus solide, jamais en caricature ; '
            'interets : à qui cette idée profite et à qui l’idée contraire profite, qui paie, qui décide, qui possède, toujours sous forme de questions, sans jamais affirmer une faute ; absent : les faits ou les points de vue dont le texte ne parle pas ; '
            'chercher : où vérifier (documents d’origine, données, sources indépendantes et de camps opposés). N’invente ni étude, ni chiffre, ni citation.', BEYOND, 1100, True)
    other = rows(d, 'antithese')
    head = w('L’autre point de vue', 'The other point of view')
    out += [f'## 3. {head}', '**' + w('Cette partie ne vient pas du texte : l’IA y ajoute ses connaissances. À vérifier.', 'This part does not come from the text: the AI adds its own knowledge. To be checked.') + '**']
    if other:
        out += [slide(head, other), bullets(other)]
    for k, f, e in (('interets', 'À qui cela profite ? Qui paie, qui contrôle ?', 'Who benefits? Who pays, who controls?'), ('absent', 'Ce dont le texte ne parle pas', 'What the text leaves out'), ('chercher', 'Où vérifier', 'Where to check')):
        if rows(d, k):
            out += [f'### {w(f, e)}', bullets(rows(d, k))]

    tell('Écriture du débat…', 'Writing the debate…')
    d = ask(f'Thèse : {these}\n' + '\n'.join(args) + '\n\nAntithèse :\n' + '\n'.join(other), 'Écris un débat parlé de 6 à 10 répliques courtes. A défend la thèse, B l’antithèse, chacun dans sa meilleure version. Chacun répond vraiment à '
            'l’argument précédent et demande « Comment le sait-on ? Qui le dit ? Sur quelle preuve ? ». Personne ne gagne et personne ne conclut. Pas de nom devant les répliques.', DEBATE, 1300, True)
    talk = [(b if r.get('voix') == 'B' else a, line(r.get('texte'))) for r in items(d, 'repliques')]
    talk = [t for j, t in enumerate(talk) if t[1] and t not in talk[:j]]
    if len(talk) > 1:
        head = w('Le débat', 'The debate')
        out += [f'## 4. {head}', slide(head, [f'{a} : {w("la thèse", "the thesis")}', f'{b} : {w("l’antithèse", "the antithesis")}'])] + [f'**{v} :** {t}' for v, t in talk]
    head = w('À vous de conclure', 'Your conclusion')
    asks = [w('Quel est l’argument le plus solide, et pourquoi ?', 'Which argument is strongest, and why?'), w('Quelle preuve me ferait changer d’avis ?', 'What evidence would change my mind?'),
            w('Ai-je vérifié, ou seulement cru ce qui me plaît ?', 'Did I check, or just believe what I like?'), w('Qui en subit les conséquences ? Est-ce juste ?', 'Who bears the consequences? Is it fair?')]
    out += [f"## {5 if len(talk) > 1 else 4}. {head}", slide(head, asks), bullets(asks), '*' + w('Écrivez ici votre synthèse.', 'Write your own synthesis here.') + '*',
            '> ' + w('« Science sans conscience n’est que ruine de l’âme. » Rabelais', '“Science without conscience is but the ruin of the soul.” Rabelais')]
    return w('Esprit critique : ', 'Critical thinking: ') + (title or w('mon texte', 'my text')), [x for x in out if x]
