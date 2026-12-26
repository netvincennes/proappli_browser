"""Retouches simples d'une image : tourner, miroir, recadrer, lumière, contraste, couleurs, texte.

Mêmes calculs que les filtres CSS de l'aperçu (pb://images?edit=…). L'original n'est jamais modifié."""
from __future__ import annotations

import io
import re
from pathlib import Path

COLORS = {'white': (255, 255, 255), 'black': (0, 0, 0), 'yellow': (255, 221, 0), 'red': (214, 31, 31), 'blue': (30, 80, 220)}
PLACES = ('top', 'middle', 'bottom')
FONTS = ('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', '/usr/share/fonts/dejavu-sans-fonts/DejaVuSans-Bold.ttf', '/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf',
         'DejaVuSans-Bold.ttf', 'arialbd.ttf', 'C:/Windows/Fonts/arialbd.ttf', 'LiberationSans-Bold.ttf', 'Arial Bold.ttf')


def clean(get) -> dict:
    """Réglages venus de la page, ramenés dans leurs limites. get(nom) -> texte."""
    def num(k, low, high, default):
        m = re.fullmatch(r'\s*(-?\d{1,6})(?:[.,]\d*)?\s*', get(k) or '')
        return max(low, min(high, int(m[1]))) if m else default
    p = {'rot': num('rot', 0, 3, 0), 'flip': num('flip', 0, 1, 0), 'size': num('size', 3, 30, 10), 'text': re.sub(r'\s+', ' ', get('text') or '').strip()[:120],
         'pos': get('pos') if get('pos') in PLACES else 'bottom', 'color': get('color') if get('color') in COLORS else 'white'}
    for k in ('br', 'co', 'sa'):
        p[k] = num(k, 0, 200, 100)
    for a, b in (('l', 'r'), ('t', 'b')):       # pourcentages retirés de chaque côté ; il reste toujours 5 %
        p[a] = num(a, 0, 95, 0)
        p[b] = min(num(b, 0, 95, 0), 95 - p[a])
    return p


def changed(p: dict) -> bool:
    return bool(p['rot'] or p['flip'] or p['text'] or any(p[k] for k in 'lrtb') or any(p[k] != 100 for k in ('br', 'co', 'sa')))


def _font(px: int):
    from PIL import ImageFont
    for f in FONTS:
        try:
            return ImageFont.truetype(f, px)
        except OSError:
            continue
    return ImageFont.load_default(px)


def _colors(rgb, p):
    b, c, s = p['br'] / 100, p['co'] / 100, p['sa'] / 100
    if b != 1 or c != 1:
        cut = lambda v: max(0.0, min(1.0, v))  # noqa: E731
        rgb = rgb.point([round(255 * cut((cut(i / 255 * b) - .5) * c + .5)) for i in range(256)] * 3)
    if s != 1:
        r, g, u = .213 * (1 - s), .715 * (1 - s), .072 * (1 - s)
        rgb = rgb.convert('RGB', (r + s, g, u, 0, r, g + s, u, 0, r, g, u + s, 0))
    return rgb


def render(source, p: dict) -> tuple[bytes, str]:
    """source : chemin ou contenu. (image, extension) ; les données cachées (lieu, appareil) ne sont pas recopiées."""
    from PIL import Image, ImageDraw, ImageOps
    with Image.open(io.BytesIO(source) if isinstance(source, bytes) else Path(source)) as im:
        icc = im.info.get('icc_profile')
        im = ImageOps.exif_transpose(im)
        clear = im.mode in ('RGBA', 'LA', 'PA') or 'transparency' in im.info
        if im.mode in ('CMYK', 'LAB', 'YCbCr', 'L', 'I;16', 'I', 'F'):
            icc = None                          # ce profil ne vaut plus une fois l'image convertie
        if im.mode.startswith('I'):
            im = im.point(lambda v: v / 256).convert('L') if im.mode != 'I' or im.getextrema()[1] > 255 else im.convert('L')
        im = im.convert('RGBA' if clear else 'RGB')
    if p['rot']:
        im = im.transpose({1: Image.Transpose.ROTATE_270, 2: Image.Transpose.ROTATE_180, 3: Image.Transpose.ROTATE_90}[p['rot']])
    if p['flip']:
        im = ImageOps.mirror(im)
    w, h = im.size
    x, y = round(w * p['l'] / 100), round(h * p['t'] / 100)
    im = im.crop((x, y, max(x + 1, w - round(w * p['r'] / 100)), max(y + 1, h - round(h * p['b'] / 100))))
    alpha = im.getchannel('A') if clear else None
    im = _colors(im.convert('RGB'), p)
    if clear:
        im.putalpha(alpha)
    if p['text']:
        w, h = im.size
        px, d = max(6, round(min(w, h) * p['size'] / 100)), ImageDraw.Draw(im)
        width = d.textlength(p['text'], font=_font(px))
        if width > w * .94:
            px = max(6, int(px * w * .94 / width))
        fill = COLORS[p['color']]
        spot, anchor = {'top': (h * .04, 'ma'), 'middle': (h / 2, 'mm'), 'bottom': (h * .96, 'md')}[p['pos']]
        d.text((w / 2, spot), p['text'], font=_font(px), fill=fill, anchor=anchor, stroke_width=max(1, px // 18), stroke_fill=(255, 255, 255) if p['color'] == 'black' else (0, 0, 0))
    out = io.BytesIO()
    im.save(out, **({'format': 'PNG'} if clear else {'format': 'JPEG', 'quality': 93, 'subsampling': 0}), **({'icc_profile': icc} if icc else {}))
    return out.getvalue(), '.png' if clear else '.jpg'
