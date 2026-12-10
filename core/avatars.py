from __future__ import annotations

"""Local deterministic avatar generation (no network, no telemetry).

Styles are local SVG generators inspired by CC0 avatar families requested by the user
(Lorelei, Jonna, Critters, Open Peeps) plus a jdenticon-like geometric style.
The output is original SVG generated locally from a seed.
"""

from dataclasses import dataclass
from pathlib import Path
import hashlib
import html
import math


# Simplification: Open Peeps is the only avatar style exposed in the UI.
# Other generators remain below only so previously generated files keep working.
AVATAR_STYLES = ["open-peeps"]
DEFAULT_AVATAR_STYLE = "open-peeps"

PALETTES = [
    ("#FDE68A", "#1F2937", "#F59E0B", "#FFF7ED"),
    ("#BFDBFE", "#1E3A8A", "#60A5FA", "#EFF6FF"),
    ("#FBCFE8", "#831843", "#F472B6", "#FDF2F8"),
    ("#BBF7D0", "#14532D", "#34D399", "#F0FDF4"),
    ("#DDD6FE", "#4C1D95", "#A78BFA", "#F5F3FF"),
    ("#FED7AA", "#7C2D12", "#FB923C", "#FFF7ED"),
    ("#E5E7EB", "#111827", "#9CA3AF", "#F9FAFB"),
    ("#99F6E4", "#134E4A", "#2DD4BF", "#F0FDFA"),
]


def _h(seed: str) -> bytes:
    return hashlib.sha256(seed.encode("utf-8")).digest()


def _pick(data: bytes, i: int, n: int) -> int:
    return data[i % len(data)] % n


def _color(data: bytes, i: int) -> str:
    pal = PALETTES[_pick(data, i, len(PALETTES))]
    return pal[_pick(data, i + 1, len(pal))]


def avatars_dir(base_dir: Path) -> Path:
    p = base_dir / "profiles" / "default" / "avatars"
    p.mkdir(parents=True, exist_ok=True)
    return p


def avatar_path(base_dir: Path, account_id: str, style: str) -> Path:
    safe = "".join(c for c in account_id if c.isalnum() or c in "-_")[:40] or "avatar"
    safe_style = "".join(c for c in style if c.isalnum() or c in "-_")[:20] or "lorelei"
    return avatars_dir(base_dir) / f"{safe}-{safe_style}.svg"


def _svg_head(bg: str) -> str:
    return (
        "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 128 128' width='128' height='128'>"
        f"<rect width='128' height='128' rx='24' fill='{bg}'/>"
    )


def _jdenticon(seed: str) -> str:
    d = _h("jdenticon:" + seed)
    bg = PALETTES[_pick(d, 0, len(PALETTES))][3]
    fg = PALETTES[_pick(d, 1, len(PALETTES))][1]
    accent = PALETTES[_pick(d, 2, len(PALETTES))][2]
    parts = [_svg_head(bg)]
    # 5x5 symmetric grid
    cell = 18
    ox, oy = 19, 19
    for y in range(5):
        for x in range(3):
            bit = d[y * 3 + x] % 4
            on = bit > 0
            color = fg if bit in (1, 2) else accent
            for sx in (x, 4 - x):
                if on:
                    px = ox + sx * cell
                    py = oy + y * cell
                    if bit == 2:
                        parts.append(f"<circle cx='{px+9}' cy='{py+9}' r='7' fill='{color}'/>")
                    else:
                        parts.append(f"<rect x='{px+2}' y='{py+2}' width='14' height='14' rx='4' fill='{color}'/>")
    parts.append(f"<rect x='55' y='55' width='18' height='18' rx='5' fill='{accent}' opacity='0.9'/>")
    parts.append("</svg>")
    return "".join(parts)


def _lorelei(seed: str) -> str:
    d = _h("lorelei:" + seed)
    pal = PALETTES[_pick(d, 0, len(PALETTES))]
    bg, ink, accent, paper = pal[3], pal[1], pal[2], pal[0]
    skin_tones = ["#F5D0C5", "#EAC2A2", "#D8A37A", "#C68E6A", "#F2D6C9", "#E8C7A0"]
    skin = skin_tones[_pick(d, 3, len(skin_tones))]
    hair = ["#2F2F2F", "#6B3F2A", "#C9A227", "#3B2F2F", "#7C5A3A", "#1F2937"][_pick(d, 4, 6)]
    eye_y = 58 + (_pick(d, 5, 5) - 2)
    mouth_y = 78 + (_pick(d, 6, 5) - 2)
    hair_style = _pick(d, 7, 4)
    parts = [_svg_head(bg)]
    # shoulders
    parts.append(f"<ellipse cx='64' cy='122' rx='38' ry='24' fill='{accent}'/>")
    # neck
    parts.append(f"<rect x='56' y='82' width='16' height='18' rx='6' fill='{skin}'/>")
    # face
    parts.append(f"<ellipse cx='64' cy='60' rx='28' ry='31' fill='{skin}'/>")
    # hair
    if hair_style == 0:
        parts.append(f"<path d='M36 58 C36 30 50 22 64 22 C78 22 92 30 92 58 C88 44 78 38 64 38 C50 38 40 44 36 58Z' fill='{hair}'/>")
    elif hair_style == 1:
        parts.append(f"<path d='M34 62 C34 30 48 20 64 20 C80 20 94 30 94 62 L90 54 C86 38 76 34 64 34 C52 34 42 38 38 54Z' fill='{hair}'/>")
        parts.append(f"<circle cx='36' cy='70' r='6' fill='{hair}'/><circle cx='92' cy='70' r='6' fill='{hair}'/>")
    elif hair_style == 2:
        parts.append(f"<path d='M36 60 C36 28 50 18 64 18 C78 18 92 28 92 60 L88 60 C86 40 76 32 64 32 C52 32 42 40 40 60Z' fill='{hair}'/>")
        parts.append(f"<path d='M36 60 L30 92 L42 84Z' fill='{hair}'/><path d='M92 60 L98 92 L86 84Z' fill='{hair}'/>")
    else:
        parts.append(f"<path d='M34 64 C34 28 50 20 64 20 C78 20 94 28 94 64 C90 42 80 36 64 36 C48 36 38 42 34 64Z' fill='{hair}'/>")
    # eyes
    parts.append(f"<circle cx='54' cy='{eye_y}' r='3' fill='{ink}'/><circle cx='74' cy='{eye_y}' r='3' fill='{ink}'/>")
    parts.append(f"<circle cx='55.2' cy='{eye_y-1}' r='1' fill='white'/><circle cx='75.2' cy='{eye_y-1}' r='1' fill='white'/>")
    # nose/mouth
    parts.append(f"<path d='M62 62 Q64 68 66 62' fill='none' stroke='{ink}' stroke-width='1.5' stroke-linecap='round'/>")
    parts.append(f"<path d='M56 {mouth_y} Q64 {mouth_y+4} 72 {mouth_y}' fill='none' stroke='{ink}' stroke-width='1.8' stroke-linecap='round'/>")
    # cheeks
    parts.append(f"<circle cx='48' cy='{eye_y+8}' r='3' fill='{accent}' opacity='0.35'/><circle cx='80' cy='{eye_y+8}' r='3' fill='{accent}' opacity='0.35'/>")
    parts.append("</svg>")
    return "".join(parts)


def _open_peeps(seed: str) -> str:
    d = _h("open-peeps:" + seed)
    pal = PALETTES[_pick(d, 0, len(PALETTES))]
    bg, ink, accent, paper = pal[3], pal[1], pal[2], pal[0]
    skin_tones = ["#F5D0C5", "#EAC2A2", "#D8A37A", "#C68E6A", "#F2D6C9"]
    skin = skin_tones[_pick(d, 2, len(skin_tones))]
    shirt = accent
    parts = [_svg_head(bg)]
    # body
    parts.append(f"<path d='M34 126 C34 96 46 86 64 86 C82 86 94 96 94 126Z' fill='{shirt}'/>")
    parts.append(f"<path d='M50 86 L64 110 L78 86' fill='none' stroke='{paper}' stroke-width='2'/>")
    # head
    parts.append(f"<circle cx='64' cy='54' r='24' fill='{skin}' stroke='{ink}' stroke-width='2'/>")
    # hair simple
    hair_style = _pick(d, 4, 4)
    if hair_style == 0:
        parts.append(f"<path d='M42 50 C42 34 52 28 64 28 C76 28 86 34 86 50' fill='none' stroke='{ink}' stroke-width='4' stroke-linecap='round'/>")
    elif hair_style == 1:
        parts.append(f"<path d='M41 56 C41 34 52 26 64 26 C76 26 87 34 87 56 C83 40 74 36 64 36 C54 36 45 40 41 56Z' fill='{ink}'/>")
    elif hair_style == 2:
        parts.append(f"<path d='M44 44 C50 28 78 28 84 44' fill='none' stroke='{ink}' stroke-width='5' stroke-linecap='round'/>")
        parts.append(f"<circle cx='40' cy='52' r='5' fill='none' stroke='{ink}' stroke-width='2'/><circle cx='88' cy='52' r='5' fill='none' stroke='{ink}' stroke-width='2'/>")
    else:
        parts.append(f"<path d='M40 52 C40 30 52 24 64 24 C76 24 88 30 88 52' fill='{ink}'/>")
    # face
    eye = _pick(d, 5, 3)
    if eye == 0:
        parts.append(f"<circle cx='56' cy='56' r='2.5' fill='{ink}'/><circle cx='72' cy='56' r='2.5' fill='{ink}'/>")
    elif eye == 1:
        parts.append(f"<path d='M52 56 Q56 52 60 56' fill='none' stroke='{ink}' stroke-width='2'/><path d='M68 56 Q72 52 76 56' fill='none' stroke='{ink}' stroke-width='2'/>")
    else:
        parts.append(f"<circle cx='56' cy='56' r='3' fill='none' stroke='{ink}' stroke-width='2'/><circle cx='72' cy='56' r='3' fill='none' stroke='{ink}' stroke-width='2'/>")
    parts.append(f"<path d='M64 58 L61 66 L66 66' fill='none' stroke='{ink}' stroke-width='1.8' stroke-linejoin='round'/>")
    smile = 64 + _pick(d, 6, 6)
    parts.append(f"<path d='M56 72 Q64 {smile+10} 72 72' fill='none' stroke='{ink}' stroke-width='2' stroke-linecap='round'/>")
    parts.append("</svg>")
    return "".join(parts)


def _critters(seed: str) -> str:
    d = _h("critters:" + seed)
    pal = PALETTES[_pick(d, 0, len(PALETTES))]
    bg, ink, accent, paper = pal[3], pal[1], pal[2], pal[0]
    fur = accent
    belly = paper
    parts = [_svg_head(bg)]
    # ears
    parts.append(f"<circle cx='42' cy='34' r='12' fill='{fur}'/><circle cx='86' cy='34' r='12' fill='{fur}'/>")
    parts.append(f"<circle cx='42' cy='36' r='7' fill='{belly}' opacity='0.8'/><circle cx='86' cy='36' r='7' fill='{belly}' opacity='0.8'/>")
    # body
    parts.append(f"<ellipse cx='64' cy='96' rx='30' ry='24' fill='{fur}'/>")
    parts.append(f"<ellipse cx='64' cy='100' rx='18' ry='14' fill='{belly}' opacity='0.9'/>")
    # head
    parts.append(f"<circle cx='64' cy='62' r='30' fill='{fur}'/>")
    parts.append(f"<ellipse cx='64' cy='72' rx='18' ry='14' fill='{belly}' opacity='0.9'/>")
    # eyes
    parts.append(f"<circle cx='54' cy='58' r='4' fill='{ink}'/><circle cx='74' cy='58' r='4' fill='{ink}'/>")
    parts.append(f"<circle cx='55.5' cy='56.5' r='1.4' fill='white'/><circle cx='75.5' cy='56.5' r='1.4' fill='white'/>")
    # nose/mouth
    parts.append(f"<ellipse cx='64' cy='70' rx='4' ry='3' fill='{ink}'/>")
    parts.append(f"<path d='M64 73 L64 78 M58 80 Q64 84 70 80' fill='none' stroke='{ink}' stroke-width='1.8' stroke-linecap='round'/>")
    # whiskers
    parts.append(f"<path d='M46 70 L34 67 M46 74 L34 76 M82 70 L94 67 M82 74 L94 76' stroke='{ink}' stroke-width='1.2'/>")
    parts.append("</svg>")
    return "".join(parts)


def _jonna(seed: str) -> str:
    d = _h("jonna:" + seed)
    pal = PALETTES[_pick(d, 0, len(PALETTES))]
    bg, ink, accent, paper = pal[3], pal[1], pal[2], pal[0]
    shape = _pick(d, 2, 4)
    parts = [_svg_head(bg)]
    # playful geometric character
    parts.append(f"<circle cx='28' cy='26' r='8' fill='{accent}' opacity='0.35'/>")
    parts.append(f"<rect x='96' y='92' width='18' height='18' rx='4' fill='{accent}' opacity='0.25'/>")
    if shape == 0:
        parts.append(f"<circle cx='64' cy='58' r='28' fill='{paper}' stroke='{ink}' stroke-width='2.5'/>")
    elif shape == 1:
        parts.append(f"<rect x='36' y='30' width='56' height='56' rx='16' fill='{paper}' stroke='{ink}' stroke-width='2.5'/>")
    elif shape == 2:
        parts.append(f"<polygon points='64,26 94,82 34,82' fill='{paper}' stroke='{ink}' stroke-width='2.5'/>")
    else:
        parts.append(f"<path d='M64 28 L92 48 L86 84 L42 84 L36 48Z' fill='{paper}' stroke='{ink}' stroke-width='2.5'/>")
    # body
    parts.append(f"<rect x='44' y='84' width='40' height='28' rx='14' fill='{accent}' stroke='{ink}' stroke-width='2'/>")
    # face
    parts.append(f"<circle cx='55' cy='56' r='3.5' fill='{ink}'/><circle cx='73' cy='56' r='3.5' fill='{ink}'/>")
    parts.append(f"<path d='M56 68 Q64 74 72 68' fill='none' stroke='{ink}' stroke-width='2.2' stroke-linecap='round'/>")
    parts.append(f"<line x1='64' y1='28' x2='64' y2='18' stroke='{ink}' stroke-width='2'/>")
    parts.append(f"<circle cx='64' cy='16' r='3' fill='{accent}' stroke='{ink}' stroke-width='1.5'/>")
    parts.append("</svg>")
    return "".join(parts)


def render_avatar_svg(seed: str, style: str = DEFAULT_AVATAR_STYLE) -> str:
    style = (style or DEFAULT_AVATAR_STYLE).lower().strip()
    if style == "jdenticon":
        return _jdenticon(seed)
    if style == "open-peeps":
        return _open_peeps(seed)
    if style == "critters":
        return _critters(seed)
    if style == "jonna":
        return _jonna(seed)
    return _lorelei(seed)


def generate_avatar(base_dir: Path, account_id: str, seed: str, style: str = DEFAULT_AVATAR_STYLE) -> Path:
    style = style if style in AVATAR_STYLES else DEFAULT_AVATAR_STYLE
    svg = render_avatar_svg(seed, style)
    path = avatar_path(base_dir, account_id, style)
    path.write_text(svg, encoding="utf-8")
    return path
