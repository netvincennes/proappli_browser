"""L'entreprise qui crée le navigateur : présentation affichée dans « À propos » et « Soutenir ».

Texte local, sans image ni suivi : rien n'est chargé depuis Internet tant qu'on ne clique pas.
"""
from html import escape

SITE = 'https://netvincennes.fr/site/'
PHONE = '01 43 28 67 78'
ADDRESS = '26 rue de l’Église, 94300 Vincennes'

SERVICES = (
    (('Assistance informatique', 'IT support'),
     ('dans notre centre, dans votre entreprise ou à distance.', 'at our centre, at your company or remotely.')),
    (('Aide à domicile', 'Help at home'),
     ('dépannage et cours chez vous, avec 50 % de crédit d’impôt selon les conditions en vigueur.',
      'support and lessons at your home, with a 50% French tax credit subject to current conditions.')),
    (('Ordinateurs', 'Computers'), ('réparation, entretien et rénovation.', 'repair, maintenance and refurbishing.')),
    (('Formation', 'Training'), ('centre de formation certifié Qualiopi.', 'Qualiopi-certified training centre.')),
    (('Sites web et applications', 'Websites and apps'),
     ('création sur mesure et gestion.', 'custom development and management.')),
)


def html_box(lang: str = 'fr', cls: str = 'box') -> str:
    i = 1 if lang == 'en' else 0
    title = ('Qui crée ce navigateur ?', 'Who makes this browser?')[i]
    intro = ('L’Espace Informatique de Vincennes. Faire appel à nous, c’est aussi soutenir Private Browser.',
             'Espace Informatique de Vincennes, near Paris. Hiring us also supports Private Browser.')[i]
    rows = ''.join(f'<li><strong>{escape(n[i])}</strong>{(" : ", ": ")[i]}{escape(t[i])}</li>' for n, t in SERVICES)
    return (f"<div class='{cls}' id='entreprise'><h2>{escape(title)}</h2><p>{escape(intro)}</p><ul>{rows}</ul>"
            f"<p><strong>{PHONE}</strong> · {escape(ADDRESS)}<br>"
            f"<a href='{SITE}' rel='noopener'>{('Voir le site', 'Visit the website')[i]}</a></p></div>")
