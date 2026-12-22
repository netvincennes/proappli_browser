from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, List
import json
import re


@dataclass(frozen=True)
class Theme:
    id: str
    name: str
    # colors
    bg: str
    sidebar: str
    surface: str
    surface2: str
    text: str
    muted: str
    accent: str
    accent_text: str
    border: str
    danger: str
    # geometry
    radius: str
    button_radius: str
    border_width: str
    shadow: str
    # typography
    font_ui: str
    font_mono: str
    font_title: str
    # facultatif : renforce la lisibilité (liens soulignés, pas d'ombres, focus épais)
    high_contrast: bool = False
    # facultatif : contour des champs de saisie (WCAG 1.4.11 : 3:1), sinon la bordure normale
    field_border: str = ""

    @property
    def field(self) -> str:
        return self.field_border or self.border


REQUIRED_KEYS = {
    "id","name","bg","sidebar","surface","surface2","text","muted","accent","accent_text",
    "border","danger","radius","button_radius","border_width","shadow","font_ui","font_mono","font_title"
}

DEFAULT_THEME = "nordic-frost"


def _slugify(value: str) -> str:
    v = (value or "").strip().lower()
    v = re.sub(r"[^a-z0-9._-]+", "-", v)
    v = v.strip("-._")
    return v or "theme"


def builtin_themes_dir(base_dir: Path) -> Path:
    return base_dir / "data" / "themes"


def user_themes_dir(base_dir: Path) -> Path:
    return base_dir / "profiles" / "default" / "themes"


def _theme_from_dict(data: dict) -> Theme:
    missing = REQUIRED_KEYS - set(data.keys())
    if missing:
        raise ValueError(f"Missing keys: {sorted(missing)}")
    tid = _slugify(str(data.get("id") or "theme"))
    name = str(data.get("name") or tid).strip() or tid
    clean = {k: str(data[k]) for k in REQUIRED_KEYS}
    clean["id"] = tid
    clean["name"] = name
    hc = data.get("high_contrast", False)
    clean["high_contrast"] = hc is True or str(hc).lower() in ("1", "true", "yes", "oui")
    fb = str(data.get("field_border") or "").strip()
    clean["field_border"] = fb if re.fullmatch(r"#[0-9A-Fa-f]{6}", fb) else ""
    return Theme(**clean)


def _read_theme_file(path: Path) -> Theme | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return None
        theme = _theme_from_dict(data)
        return theme
    except Exception:
        return None


def _ensure_builtin_theme_files(base_dir: Path) -> None:
    # Fallback: if built-in theme files are missing, recreate minimal defaults.
    d = builtin_themes_dir(base_dir)
    d.mkdir(parents=True, exist_ok=True)
    # no-op if already present; files are shipped in data/themes/*.theme.json


def load_themes(base_dir: Path) -> Dict[str, Theme]:
    _ensure_builtin_theme_files(base_dir)
    themes: Dict[str, Theme] = {}

    # Built-in first, then user themes (user can override same id).
    for folder in (builtin_themes_dir(base_dir), user_themes_dir(base_dir)):
        if not folder.exists():
            continue
        for p in sorted(folder.glob("*.json")):
            t = _read_theme_file(p)
            if t:
                themes[t.id] = t

    # Hard fallback if no files found
    if not themes:
        themes[DEFAULT_THEME] = Theme(
            id="nordic-frost", name="Nordic Frost",
            bg="#F5F7FA", sidebar="#EDF0F5", surface="#FFFFFF", surface2="#F3F6FB",
            text="#1E293B", muted="#5B6B80", accent="#2563EB", accent_text="#FFFFFF",
            border="#D9E2EF", danger="#C0392B", field_border="#7A8AA0",
            radius="12px", button_radius="20px", border_width="1px", shadow="0 2px 8px rgba(0,0,0,0.04)",
            font_ui='"Plus Jakarta Sans","Inter","Ubuntu","Noto Sans","DejaVu Sans",sans-serif',
            font_mono='"Fira Code","JetBrains Mono","DejaVu Sans Mono",monospace',
            font_title='"Plus Jakarta Sans","Inter","Ubuntu","Noto Sans","DejaVu Sans",sans-serif',
        )
    return themes


def list_themes(base_dir: Path) -> List[Theme]:
    themes = load_themes(base_dir)
    return sorted(themes.values(), key=lambda t: (t.id != DEFAULT_THEME, t.name.lower()))


def get_theme(base_dir: Path, theme_id: str) -> Theme:
    themes = load_themes(base_dir)
    if theme_id in themes:
        return themes[theme_id]
    if DEFAULT_THEME in themes:
        return themes[DEFAULT_THEME]
    # return any
    return next(iter(themes.values()))


def theme_to_dict(theme: Theme) -> dict:
    return asdict(theme)


def export_theme(base_dir: Path, theme_id: str, dest_path: Path) -> Path:
    theme = get_theme(base_dir, theme_id)
    dest_path = Path(dest_path)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    dest_path.write_text(json.dumps(theme_to_dict(theme), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return dest_path


def import_theme_file(base_dir: Path, src_path: Path) -> Theme:
    src = Path(src_path)
    data = json.loads(src.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Theme file must be a JSON object")
    # normalize id from filename if missing
    if not str(data.get("id", "")).strip():
        stem = src.name
        for suf in (".theme.json", ".json"):
            if stem.endswith(suf):
                stem = stem[: -len(suf)]
                break
        data["id"] = _slugify(stem)
    theme = _theme_from_dict(data)
    out_dir = user_themes_dir(base_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{theme.id}.theme.json"
    out_path.write_text(json.dumps(theme_to_dict(theme), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return theme


def gtk_css(theme: Theme) -> str:
    # GTK3 CSS. Keep selectors simple/robust.
    return f"""
window, .background {{
  background: {theme.bg};
  color: {theme.text};
}}
headerbar, .titlebar {{
  background: {theme.sidebar};
  color: {theme.text};
  border-bottom: {theme.border_width} solid {theme.border};
}}
entry {{
  background: {theme.surface};
  color: {theme.text};
  border: {theme.border_width} solid {theme.field};
  border-radius: {theme.button_radius};
  padding: 6px 10px;
  box-shadow: none;
}}
entry:focus {{
  border-color: {theme.accent};
}}
button {{
  background: {theme.surface2};
  color: {theme.text};
  border: {theme.border_width} solid {theme.border};
  border-radius: {theme.button_radius};
  padding: 6px 10px;
  box-shadow: none;
}}
button:hover {{
  background: {theme.surface};
  border-color: {theme.accent};
}}
button:active {{
  background: {theme.accent};
  color: {theme.accent_text};
}}
menubar, menu, .menu, .popup {{
  background: {theme.surface};
  color: {theme.text};
  border: {theme.border_width} solid {theme.border};
}}
/* Sous-menus : forcer la couleur du texte et des accélérateurs, quel que soit le thème GTK.
   La classe pb-menu-item est ajoutée à tous les éléments par _popup_menu(). */
menu menuitem.pb-menu-item, .menu menuitem.pb-menu-item, .popup menuitem.pb-menu-item {{
  background: transparent;
  color: {theme.text};
}}
menu menuitem.pb-menu-item label, .menu menuitem.pb-menu-item label, .popup menuitem.pb-menu-item label,
menu menuitem.pb-menu-item label:dir(ltr), menu menuitem.pb-menu-item label:dir(rtl),
.menu menuitem.pb-menu-item label:dir(ltr), .menu menuitem.pb-menu-item label:dir(rtl),
.popup menuitem.pb-menu-item label:dir(ltr), .popup menuitem.pb-menu-item label:dir(rtl),
menu menuitem.pb-menu-item accellabel, .menu menuitem.pb-menu-item accellabel, .popup menuitem.pb-menu-item accellabel {{
  color: {theme.text};
}}
menu menuitem.pb-menu-item:hover, .menu menuitem.pb-menu-item:hover, .popup menuitem.pb-menu-item:hover {{
  background: {theme.accent};
  color: {theme.accent_text};
}}
/* « > » est indispensable : le sous-menu est un descendant du menuitem parent.
   Sans lui, survoler « Fichier » colorait en blanc TOUS les libellés de son sous-menu. */
menu menuitem.pb-menu-item:hover > label, .menu menuitem.pb-menu-item:hover > label, .popup menuitem.pb-menu-item:hover > label,
menu menuitem.pb-menu-item:hover > label:dir(ltr), menu menuitem.pb-menu-item:hover > label:dir(rtl),
.menu menuitem.pb-menu-item:hover > label:dir(ltr), .menu menuitem.pb-menu-item:hover > label:dir(rtl),
.popup menuitem.pb-menu-item:hover > label:dir(ltr), .popup menuitem.pb-menu-item:hover > label:dir(rtl),
menu menuitem.pb-menu-item:hover > accellabel, .menu menuitem.pb-menu-item:hover > accellabel, .popup menuitem.pb-menu-item:hover > accellabel {{
  color: {theme.accent_text};
}}
menu menuitem.pb-menu-item:disabled > label, .menu menuitem.pb-menu-item:disabled > label, .popup menuitem.pb-menu-item:disabled > label,
menu menuitem.pb-menu-item:disabled > label:dir(ltr), menu menuitem.pb-menu-item:disabled > label:dir(rtl),
.menu menuitem.pb-menu-item:disabled > label:dir(ltr), .menu menuitem.pb-menu-item:disabled > label:dir(rtl),
.popup menuitem.pb-menu-item:disabled > label:dir(ltr), .popup menuitem.pb-menu-item:disabled > label:dir(rtl) {{
  color: {theme.muted};
}}
menu menuitem.pb-menu-item arrow, .menu menuitem.pb-menu-item arrow, .popup menuitem.pb-menu-item arrow {{
  color: {theme.text};
}}
menu menuitem.pb-menu-item:hover > arrow, .menu menuitem.pb-menu-item:hover > arrow, .popup menuitem.pb-menu-item:hover > arrow {{
  color: {theme.accent_text};
}}
menu separator, .menu separator, .popup separator {{
  background: {theme.border};
  min-height: 1px;
}}
treeview {{
  background: {theme.sidebar};
  color: {theme.text};
}}
treeview:selected, treeview:selected:focus {{
  background: {theme.accent};
  color: {theme.accent_text};
}}
#pb-side-tabs, #pb-side-bookmarks {{
  border-radius: 10px;
  padding: 4px 8px;
}}
#pb-side-tabs:checked, #pb-side-bookmarks:checked {{
  color: {theme.accent_text};
  border-color: {theme.accent};
}}
#pb-side-tabs:checked {{
  background: alpha({theme.accent}, 0.82);
}}
#pb-side-bookmarks:checked {{
  background: alpha({theme.accent}, 0.62);
}}
.sidebar-tabs {{
  background: alpha({theme.accent}, 0.06);
}}
.sidebar-bookmarks {{
  background: alpha({theme.accent}, 0.12);
}}
.sidebar-mail {{
  background: alpha({theme.accent}, 0.18);
  border-radius: 10px;
  padding: 4px;
}}
button.sidebar-newtab {{
  font-size: 22px;
  font-weight: 700;
  min-height: 34px;
  padding: 0 6px;
}}
button.sidebar-newtab:hover {{
  border-color: {theme.accent};
}}
label {{
  color: {theme.text};
}}
button:active label, button:checked label, menuitem:hover > label, menuitem:hover > accellabel,
treeview:selected, row:selected label {{
  color: {theme.accent_text};
}}
scrolledwindow, viewport {{
  background: transparent;
}}
.statusbar, statusbar {{
  background: {theme.sidebar};
  color: {theme.muted};
  border-top: {theme.border_width} solid {theme.border};
  font-family: {theme.font_mono};
}}
button:focus, entry:focus, treeview:focus, list:focus, row:focus, combobox:focus, checkbutton:focus {{
  outline-color: {theme.accent};
  outline-style: solid;
  outline-width: 2px;
  outline-offset: 1px;
}}
""" + (_gtk_high_contrast_css(theme) if theme.high_contrast else "")


def _gtk_high_contrast_css(theme: Theme) -> str:
    return f"""
* {{ box-shadow: none; text-shadow: none; -gtk-icon-shadow: none; }}
button, entry, treeview, menu, .menu, .popup {{ border-width: 2px; border-color: {theme.border}; }}
button:hover, menuitem:hover, row:hover {{ background: {theme.accent}; color: {theme.accent_text}; }}
button:hover label, menuitem:hover > label {{ color: {theme.accent_text}; }}
button:focus, entry:focus, treeview:focus, list:focus, row:focus, combobox:focus, checkbutton:focus {{
  outline-width: 3px;
}}
button:disabled, button:disabled label {{ color: {theme.muted}; border-style: dashed; }}
selection, *:selected {{ background: {theme.accent}; color: {theme.accent_text}; }}
.sidebar-tabs, .sidebar-bookmarks, .sidebar-mail {{ background: {theme.sidebar}; }}
#pb-side-tabs:checked, #pb-side-bookmarks:checked {{ background: {theme.accent}; }}
"""


def page_css(theme: Theme) -> str:
    # Shared CSS for pb:// pages.
    return f"""
:root {{
  --bg: {theme.bg};
  --sidebar: {theme.sidebar};
  --surface: {theme.surface};
  --surface2: {theme.surface2};
  --text: {theme.text};
  --muted: {theme.muted};
  --accent: {theme.accent};
  --accent-text: {theme.accent_text};
  --border: {theme.border};
  --field-border: {theme.field};
  --danger: {theme.danger};
  --radius: {theme.radius};
  --btn-radius: {theme.button_radius};
  --border-width: {theme.border_width};
  --shadow: {theme.shadow};
  --font-ui: {theme.font_ui};
  --font-mono: {theme.font_mono};
  --font-title: {theme.font_title};
}}
* {{ box-sizing: border-box; }}
body {{ font-family: var(--font-ui); margin: 24px; background: var(--bg); color: var(--text); line-height: 1.5; }}
.wrap {{ max-width: 980px; margin: 0 auto; }}
h1, h2, h3 {{ font-family: var(--font-title); }}
h1 {{ margin-bottom: 4px; }}
p.sub {{ color: var(--muted); margin-top: 0; }}
.box {{ background: var(--surface); border-radius: var(--radius); padding: 16px; box-shadow: var(--shadow); margin: 16px 0; border: var(--border-width) solid var(--border); }}
.grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); gap: 12px; }}
.card {{ background: var(--surface2); border: var(--border-width) solid var(--border); border-radius: var(--radius); padding: 12px; box-shadow: var(--shadow); }}
.card a.open {{ color: inherit; text-decoration: none; display: block; }}
.title {{ font-weight: 600; margin-bottom: 6px; word-break: break-word; }}
.host, .note {{ color: var(--muted); font-size: 13px; word-break: break-word; }}
.actions {{ margin-top: 10px; }}
.actions a, .del {{ font-size: 12px; color: var(--danger); text-decoration: none; }}
a {{ color: var(--accent); }}
label {{ display:block; margin: 8px 0 4px; font-size: 14px; }}
input[type=text], select {{ width: 100%; padding: 10px; border-radius: var(--btn-radius); border: var(--border-width) solid var(--border); box-sizing: border-box; margin: 4px 0 10px; background: var(--surface2); color: var(--text); font-family: var(--font-ui); }}
button {{ margin-top: 6px; padding: 10px 14px; border: var(--border-width) solid var(--border); border-radius: var(--btn-radius); background: var(--accent); color: var(--accent-text); cursor: pointer; font-family: var(--font-ui); font-weight: 600; box-shadow: var(--shadow); }}
button:hover {{ filter: brightness(1.05); }}
.empty {{ color: var(--muted); }}
.links a {{ margin-right: 12px; }}
.topnav {{ display:flex; flex-wrap:wrap; align-items:center; gap:8px; margin: 10px 0 18px 0; }}
.topnav .navicon {{ display:flex; align-items:center; justify-content:center; width:42px; height:42px; margin:0; padding:0; box-sizing:border-box; background: var(--surface2); border: var(--border-width) solid var(--border); border-radius: var(--btn-radius); text-decoration:none; color: var(--text); font-size:13px; font-weight:700; box-shadow: var(--shadow); cursor:pointer; list-style:none; }}
.topnav .navicon::-webkit-details-marker {{ display:none; }}
.topnav .navicon:hover, .topnav .navicon:focus-visible {{ border-color: var(--accent); }}
.topnav .navicon:focus-visible {{ outline:2px solid var(--accent); outline-offset:2px; }}
.topnav .navicon[aria-current] {{ background: var(--accent); color: var(--accent-text); }}
.topnav .navicon svg {{ display:block; flex:none; }}
.topnav .navlang {{ margin-left:auto; }}
.topnav .navmenu {{ position:relative; }}
.topnav .navdrop {{ position:absolute; left:0; top:48px; z-index:20; min-width:170px; padding:6px; background: var(--surface2); border: var(--border-width) solid var(--border); border-radius: var(--btn-radius); box-shadow: 0 8px 20px rgba(0,0,0,.18); }}
.topnav .navdrop a {{ display:block; margin:0; padding:8px 10px; color: var(--text); text-decoration:none; font-weight:600; }}
.topnav .navdrop a:hover {{ text-decoration:underline; }}
.lang a,.links a {{ margin-right:12px; }}
.warn {{ background: var(--surface2); border: var(--border-width) solid var(--accent); }}
audio {{ width:100%; margin-top:8px; }}
.row {{ display:flex; justify-content:space-between; gap:12px; align-items:flex-start; }}
ul {{ padding-left:20px; }}
code, pre {{ font-family: var(--font-mono); }}
select {{ -webkit-appearance: none; appearance: none; background-color: var(--surface2); color: var(--text);
  border: var(--border-width) solid var(--border); padding-right: 30px !important;
  background-image: linear-gradient(45deg, transparent 50%, var(--text) 50%), linear-gradient(135deg, var(--text) 50%, transparent 50%) !important;
  background-position: calc(100% - 16px) 55%, calc(100% - 11px) 55% !important;
  background-size: 5px 5px, 5px 5px !important; background-repeat: no-repeat !important; }}
select option {{ background: var(--surface); color: var(--text); }}
""" + (_page_field_css() if theme.field != theme.border else "") \
    + (_page_high_contrast_css() if theme.high_contrast else "")


_FIELDS = ("input:not([type=checkbox]):not([type=radio]):not([type=range]):not([type=hidden])"
           ":not([type=submit]):not([type=button]):not([type=reset]):not([type=color]), select, textarea")


def _page_field_css() -> str:
    """Contour des champs assez contrasté (3:1) quand le thème le précise."""
    sel = _FIELDS
    focus = ", ".join(f"{x.strip()}:focus" for x in sel.split(", "))
    return f"""
{sel} {{ border-color: var(--field-border) !important; }}
{focus} {{ border-color: var(--accent) !important; }}
"""


def _page_high_contrast_css() -> str:
    """Contraste élevé : couleurs forcées, comme le mode « Contraste élevé » de Windows.

    Toutes les couleurs des pages internes (y compris celles écrites en dur) sont remplacées par
    celles du thème : fond uni, texte, bordures, liens soulignés, boutons encadrés."""
    return """
html, body { background: var(--bg) !important; color: var(--text) !important; }
body *:not(img):not(svg):not(svg *):not(video):not(canvas):not(iframe):not(picture):not(audio):not(select) {
  background-color: var(--bg) !important; background-image: none !important;
  color: var(--text) !important; border-color: var(--border) !important;
  box-shadow: none !important; text-shadow: none !important; opacity: 1 !important; filter: none !important; }
body a, body a * { color: var(--accent) !important; }
body a { text-decoration: underline !important; }
body a.btn, body a.navicon, body a[class*="btn"], body a[class*="chip"], body a.card, body a.open { text-decoration: none !important; }
body button, body .btn, body [class*="btn"], body .chip, body input[type=submit], body input[type=button],
body select, body summary, body .navicon {
  border: 2px solid var(--border) !important; }
body input, body select, body textarea { border: 2px solid var(--border) !important; color: var(--text) !important; }
body .card, body .box, body details, body [class*="card"], body [class*="tile"] { border: 2px solid var(--border) !important; }
body button:hover, body .btn:hover, body a:hover, body .navicon:hover, body summary:hover {
  background-color: var(--accent) !important; color: var(--accent-text) !important; }
body button:hover *, body .btn:hover *, body a:hover *, body .navicon:hover * { color: var(--accent-text) !important; }
body [aria-current], body [aria-selected="true"], body .active, body .selected, body .on {
  background-color: var(--accent) !important; color: var(--accent-text) !important; }
body [aria-current] *, body [aria-selected="true"] *, body .active *, body .selected *, body .on * {
  background-color: transparent !important; color: var(--accent-text) !important; }
body :disabled, body [aria-disabled="true"] { color: var(--muted) !important; border-style: dashed !important; }
body ::placeholder { color: var(--muted) !important; opacity: 1 !important; }
body ::selection { background: var(--accent) !important; color: var(--accent-text) !important; }
html body :focus-visible { outline: 3px solid var(--accent) !important; outline-offset: 2px !important; }
body select { background-color: var(--bg) !important; color: var(--text) !important; }
body .navmenu, body details:has(> summary.navicon) { border: none !important; }
body .qr img, body img[alt="QR"] { background: #fff !important; padding: 14px !important; }
"""


def qt_stylesheet(theme: Theme) -> str:
    """Feuille de style Qt (version Windows) : mêmes couleurs que l'interface GTK.

    Les polices restent celles du système (taille du texte réglée dans Windows › Accessibilité).
    Le focus est toujours marqué par une bordure de la couleur d'accent."""
    t = theme
    hc = t.high_contrast
    bw = "2px" if hc else (t.border_width or "1px")
    fw = "3px" if hc else "2px"
    r = "4px" if hc else "6px"
    return f"""
QWidget {{ background-color: {t.bg}; color: {t.text}; }}
QLabel, QCheckBox, QRadioButton {{ background: transparent; }}
QToolBar {{ background: {t.sidebar}; border: none; border-bottom: {bw} solid {t.border}; spacing: 4px; padding: 3px; }}
QStatusBar {{ background: {t.sidebar}; color: {t.muted}; border-top: {bw} solid {t.border}; }}
QStatusBar QLabel {{ color: {t.text}; }}
QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
  background: {t.surface}; color: {t.text}; border: {bw} solid {t.field}; border-radius: {r};
  padding: 4px 8px; selection-background-color: {t.accent}; selection-color: {t.accent_text}; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
  border: {fw} solid {t.accent}; }}
QComboBox QAbstractItemView {{ background: {t.surface}; color: {t.text};
  selection-background-color: {t.accent}; selection-color: {t.accent_text}; }}
QPushButton, QToolButton {{ background: {t.surface2}; color: {t.text}; border: {bw} solid {t.border};
  border-radius: {r}; padding: 5px 10px; }}
QToolBar QToolButton {{ padding: 4px 8px; }}
QPushButton:hover, QToolButton:hover {{ border-color: {t.accent};{f" background: {t.accent}; color: {t.accent_text};" if hc else ""} }}
QPushButton:focus, QToolButton:focus {{ border: {fw} solid {t.accent}; }}
QPushButton:pressed, QToolButton:pressed, QToolButton:checked {{ background: {t.accent}; color: {t.accent_text}; }}
QPushButton:default {{ border-color: {t.accent}; }}
QPushButton:disabled, QToolButton:disabled {{ color: {t.muted};{" border-style: dashed;" if hc else ""} }}
QCheckBox:focus, QRadioButton:focus {{ border: {fw} solid {t.accent}; border-radius: {r}; padding: 2px; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 14px; height: 14px; border: 2px solid {t.text};
  background: {t.surface}; }}
QCheckBox::indicator {{ border-radius: 3px; }}
QRadioButton::indicator {{ border-radius: 9px; }}
QCheckBox::indicator:checked, QRadioButton::indicator:checked {{ background: {t.accent}; border-color: {t.accent};
  image: none; }}
QCheckBox::indicator:checked {{ border: 4px double {t.text}; }}
QCheckBox:disabled, QRadioButton:disabled, QLabel:disabled {{ color: {t.muted}; }}
QCheckBox::indicator:disabled {{ border-style: dashed; }}
QTabWidget::pane {{ border: none; border-top: {bw} solid {t.border}; }}
QTabBar::tab {{ background: {t.surface2}; color: {t.text}; border: {bw} solid {t.border}; border-bottom: none;
  padding: 6px 12px; margin-right: 2px; border-top-left-radius: {r}; border-top-right-radius: {r}; }}
QTabBar::tab:selected {{ background: {t.bg}; border-top: {fw} solid {t.accent}; font-weight: bold; }}
QTabBar:focus {{ border: {fw} solid {t.accent}; }}
QMenu {{ background: {t.surface}; color: {t.text}; border: {bw} solid {t.border}; padding: 4px; }}
QMenu::item {{ padding: 6px 28px 6px 14px; }}
QMenu::item:selected {{ background: {t.accent}; color: {t.accent_text}; }}
QMenu::separator {{ height: 1px; background: {t.border}; margin: 4px 8px; }}
QTreeWidget, QTreeView, QListWidget, QListView, QTableView {{
  background: {t.surface}; color: {t.text}; border: {bw} solid {t.border};
  alternate-background-color: {t.surface2}; selection-background-color: {t.accent}; selection-color: {t.accent_text}; }}
QTreeWidget:focus, QTreeView:focus, QListWidget:focus, QListView:focus {{ border: {fw} solid {t.accent}; }}
QHeaderView::section {{ background: {t.surface2}; color: {t.text}; border: none; border-bottom: {bw} solid {t.border}; padding: 4px; }}
QToolTip {{ background: {t.surface}; color: {t.text}; border: 1px solid {t.border}; }}
QScrollArea {{ border: none; }}
"""
