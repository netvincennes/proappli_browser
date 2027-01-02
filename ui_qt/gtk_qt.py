"""Petite couche de compatibilité GTK 3 → Qt pour les fenêtres de dialogue de ui_linux.app.

La version GTK construit ses dialogues (identités, contacts, mail, listes, historique…) avec
Gtk.Dialog, Gtk.Entry, Gtk.TreeView, etc. Ici, ces classes sont recréées avec des widgets Qt,
pour que le même code fonctionne sous Windows sans être réécrit. Seule la partie de l'API GTK
réellement utilisée par Private Browser est couverte ; une méthode inconnue ne fait rien.
"""
from __future__ import annotations

import re
import types

from PySide6.QtCore import QEventLoop, Qt, QUrl
from PySide6.QtGui import QCursor, QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)


# --- constantes -------------------------------------------------------------------------------
class _Enum:
    def __init__(self, **values):
        self.__dict__.update(values)

    def __getattr__(self, name):  # valeur inconnue : 0, sans erreur
        if name.startswith('__'):
            raise AttributeError(name)
        return 0


ResponseType = _Enum(NONE=-1, REJECT=-2, ACCEPT=-3, DELETE_EVENT=-4, OK=-5, CANCEL=-6, CLOSE=-7,
                     YES=-8, NO=-9, APPLY=-10, HELP=-11)
ButtonsType = _Enum(NONE=0, OK=1, CLOSE=2, CANCEL=3, YES_NO=4, OK_CANCEL=5)
MessageType = _Enum(INFO=0, WARNING=1, QUESTION=2, ERROR=3, OTHER=4)
FileChooserAction = _Enum(OPEN=0, SAVE=1, SELECT_FOLDER=2, CREATE_FOLDER=3)
Orientation = _Enum(HORIZONTAL=0, VERTICAL=1)
PolicyType = _Enum(ALWAYS=0, AUTOMATIC=1, NEVER=2, EXTERNAL=3)
Align = _Enum(FILL=0, START=1, END=2, CENTER=3, BASELINE=4)
WrapMode = _Enum(NONE=0, CHAR=1, WORD=2, WORD_CHAR=3)
SelectionMode = _Enum(NONE=0, SINGLE=1, BROWSE=2, MULTIPLE=3)
IconSize = _Enum(INVALID=0, MENU=1, SMALL_TOOLBAR=2, LARGE_TOOLBAR=3, BUTTON=4, DND=5, DIALOG=6)
DialogFlags = _Enum(MODAL=1, DESTROY_WITH_PARENT=2)
RevealerTransitionType = _Enum()
StackTransitionType = _Enum()
TreeViewColumnSizing = _Enum()
AccelFlags = _Enum()
STOCK_CANCEL = 'Annuler'
STOCK_OK = 'OK'
STOCK_OPEN = 'Ouvrir'
STOCK_SAVE = 'Enregistrer'
STOCK_CLOSE = 'Fermer'
STOCK_DELETE = 'Supprimer'
STOCK_APPLY = 'Appliquer'
STOCK_ADD = 'Ajouter'
STOCK_REMOVE = 'Retirer'

_STOCK = {'gtk-cancel': 'Annuler', 'gtk-ok': 'OK', 'gtk-open': 'Ouvrir', 'gtk-save': 'Enregistrer',
          'gtk-close': 'Fermer', 'gtk-delete': 'Supprimer', 'gtk-apply': 'Appliquer'}


def _label(text) -> str:
    t = _STOCK.get(str(text), str(text or ''))
    return t.replace('_', '&', 1) if '_' in t and '&' not in t else t


def _noop(*a, **k):
    return None


def qparent(obj):
    """Widget Qt parent pour transient_for / parent (fenêtre principale ou autre dialogue)."""
    if obj is None:
        return QApplication.activeWindow()
    if isinstance(obj, QWidget):
        return obj
    w = getattr(obj, '_qt_window', None) or getattr(obj, 'w', None)
    return w if isinstance(w, QWidget) else QApplication.activeWindow()


_PANGO_SIZES = {'xx-small': '7pt', 'x-small': '8pt', 'small': '9pt', 'medium': '10pt',
                'large': '12pt', 'x-large': '14pt', 'xx-large': '18pt'}


def pango_to_html(markup: str) -> str:
    s = str(markup or '')

    def span(m):
        attrs = dict(re.findall(r'(\w+)\s*=\s*["\']([^"\']*)["\']', m.group(1)))
        css = []
        for k, v in attrs.items():
            if k in ('foreground', 'fgcolor', 'color'):
                css.append(f'color:{v}')
            elif k in ('background', 'bgcolor'):
                css.append(f'background:{v}')
            elif k == 'size':
                css.append('font-size:' + _PANGO_SIZES.get(v, v if not v.isdigit() else f'{int(v) / 1024:.0f}pt'))
            elif k in ('weight', 'font_weight'):
                css.append('font-weight:' + ('bold' if v in ('bold', 'heavy', 'ultrabold') else 'normal'))
            elif k in ('style', 'font_style'):
                css.append('font-style:' + v)
            elif k in ('font', 'font_desc', 'face', 'font_family'):
                if 'mono' in v.lower():
                    css.append('font-family:monospace')
        return f'<span style="{";".join(css)}">'
    s = re.sub(r'<span\b([^>]*)>', span, s)
    s = s.replace('<tt>', '<code>').replace('</tt>', '</code>')
    return s.replace('\n', '<br>')


# --- base ---------------------------------------------------------------------------------------
class Widget:
    _signals: dict
    # Signal Qt déjà relié ? Déclarés ici : sinon __getattr__ répond « oui » et le bouton reste muet.
    _h = _ht = _h_act = _h_ch = False

    def __init__(self, w: QWidget | None = None):
        self.w = w if w is not None else QWidget()
        self._signals = {}
        self._data = {}

    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)
        return _noop

    # signaux GTK → rappels Python
    def connect(self, signal, cb, *data):
        self._signals.setdefault(signal, []).append((cb, data))
        self._hook(signal)
        return len(self._signals[signal])

    def _hook(self, signal):
        pass

    def _emit(self, signal, *args):
        r = None
        for cb, data in list(self._signals.get(signal, [])):
            r = cb(self, *args, *data)
        return r

    def show_all(self):
        self.w.show()

    def show(self):
        self.w.show()

    def hide(self):
        self.w.hide()

    def set_visible(self, v):
        self.w.setVisible(bool(v))

    def destroy(self):
        self._emit('destroy')
        self.w.hide()
        self.w.deleteLater()

    def set_tooltip_text(self, t):
        self.w.setToolTip(str(t or ''))

    def set_sensitive(self, v):
        self.w.setEnabled(bool(v))

    def set_size_request(self, w, h):
        if w and w > 0:
            self.w.setMinimumWidth(int(w))
        if h and h > 0:
            self.w.setMinimumHeight(int(h))

    def grab_focus(self):
        self.w.setFocus()

    def get_style_context(self):
        return types.SimpleNamespace(add_class=_noop, remove_class=_noop, add_provider=_noop)

    def get_accessible(self):
        w = self.w
        return types.SimpleNamespace(set_name=lambda n: w.setAccessibleName(str(n or '')),
                                     set_description=lambda d: w.setAccessibleDescription(str(d or '')),
                                     get_name=lambda: w.accessibleName())

    def set_data(self, k, v):
        self._data[k] = v

    def get_data(self, k):
        return self._data.get(k)

    def get_toplevel(self):
        return self


def _qw(child):
    return child.w if isinstance(child, Widget) else child


def _input_of(child):
    """Le champ de saisie d'un widget (lui-même, ou dans une zone de défilement)."""
    w = _qw(child)
    if isinstance(w, QScrollArea) and w.widget() is not None:
        w = w.widget()
    if isinstance(w, (QLineEdit, QComboBox, QSpinBox, QPlainTextEdit, QDoubleSpinBox)):
        return w
    return None


def _link_label(label, child):
    lab = _qw(label)
    inp = _input_of(child)
    if not isinstance(lab, QLabel) or inp is None or lab.buddy() is not None:
        return
    lab.setBuddy(inp)
    text = (lab.text() or '').strip().rstrip(':').strip()
    if text and not inp.accessibleName():
        inp.setAccessibleName(re.sub(r'<[^>]+>', '', text))


# --- conteneurs ---------------------------------------------------------------------------------
class Box(Widget):
    def __init__(self, orientation=Orientation.HORIZONTAL, spacing=0, **kw):
        super().__init__(QWidget())
        self.lay = QVBoxLayout(self.w) if orientation == Orientation.VERTICAL else QHBoxLayout(self.w)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(int(spacing or 0))
        self._end = 0
        self.children = []

    def pack_start(self, child, expand=False, fill=False, padding=0):
        self.lay.insertWidget(self.lay.count() - self._end, _qw(child), 1 if expand else 0)
        if self.children:
            _link_label(self.children[-1], child)
        self.children.append(child)

    def pack_end(self, child, expand=False, fill=False, padding=0):
        self.lay.addWidget(_qw(child), 1 if expand else 0)
        self._end += 1
        self.children.append(child)

    def add(self, child):
        self.pack_start(child, True, True, 0)

    def remove(self, child):
        self.lay.removeWidget(_qw(child))
        _qw(child).setParent(None)
        if child in self.children:
            self.children.remove(child)

    def get_children(self):
        return list(self.children)

    def set_spacing(self, s):
        self.lay.setSpacing(int(s))

    def set_border_width(self, b):
        self.lay.setContentsMargins(int(b), int(b), int(b), int(b))

    def set_homogeneous(self, *_):
        pass


def VBox(spacing=0, **kw):
    return Box(Orientation.VERTICAL, spacing)


def HBox(spacing=0, **kw):
    return Box(Orientation.HORIZONTAL, spacing)


class Grid(Widget):
    def __init__(self, **kw):
        super().__init__(QWidget())
        self.lay = QGridLayout(self.w)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.children = []

    def attach(self, child, left, top, width=1, height=1):
        self.lay.addWidget(_qw(child), int(top), int(left), int(height), int(width))
        if int(left) > 0:
            item = self.lay.itemAtPosition(int(top), int(left) - 1)
            if item is not None and item.widget() is not None:
                _link_label(item.widget(), child)
        self.children.append(child)

    def add(self, child):
        self.attach(child, 0, self.lay.rowCount(), 1, 1)

    def set_row_spacing(self, s):
        self.lay.setVerticalSpacing(int(s))

    def set_column_spacing(self, s):
        self.lay.setHorizontalSpacing(int(s))

    def set_border_width(self, b):
        self.lay.setContentsMargins(int(b), int(b), int(b), int(b))

    def get_children(self):
        return list(self.children)


class ScrolledWindow(Widget):
    def __init__(self, *a, **kw):
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        super().__init__(area)
        self.child = None

    def add(self, child):
        self.child = child
        self.w.setWidget(_qw(child))

    add_with_viewport = add

    def set_min_content_height(self, h):
        self.w.setMinimumHeight(int(h))

    def set_min_content_width(self, w):
        self.w.setMinimumWidth(int(w))

    def get_children(self):
        return [self.child] if self.child else []


class Frame(Box):
    def __init__(self, label=None, **kw):
        super().__init__(Orientation.VERTICAL)
        if label:
            self.lay.addWidget(QLabel(f'<b>{label}</b>'))


class Notebook(Widget):
    def __init__(self, **kw):
        super().__init__(QTabWidget())
        self.pages = []

    def append_page(self, child, label=None):
        text = label.w.text() if isinstance(label, Label) else str(label or '')
        self.pages.append(child)
        return self.w.addTab(_qw(child), text)

    def get_n_pages(self):
        return self.w.count()

    def get_nth_page(self, i):
        return self.pages[i] if 0 <= i < len(self.pages) else None

    def get_current_page(self):
        return self.w.currentIndex()

    def set_current_page(self, i):
        self.w.setCurrentIndex(int(i))


class Stack(Widget):
    def __init__(self, **kw):
        super().__init__(QStackedWidget())
        self.named = {}

    def add_named(self, child, name):
        self.named[name] = child
        self.w.addWidget(_qw(child))

    def set_visible_child_name(self, name):
        if name in self.named:
            self.w.setCurrentWidget(_qw(self.named[name]))


class Revealer(Box):
    def __init__(self, **kw):
        super().__init__(Orientation.VERTICAL)

    def set_reveal_child(self, v):
        self.w.setVisible(bool(v))

    def get_reveal_child(self):
        return self.w.isVisible()


class Overlay(Box):
    def add_overlay(self, child):
        self.pack_start(child)


class Separator(Widget):
    def __init__(self, *a, **kw):
        f = QFrame()
        f.setFrameShape(QFrame.Shape.HLine)
        super().__init__(f)


# --- widgets simples ----------------------------------------------------------------------------
class Label(Widget):
    def __init__(self, label=None, text=None, **kw):
        lab = QLabel()
        lab.setTextFormat(Qt.TextFormat.PlainText)
        lab.setOpenExternalLinks(True)
        super().__init__(lab)
        self.set_text(label if label is not None else (text or ''))

    @classmethod
    def new(cls, text=None):
        return cls(text or '')

    def set_text(self, t):
        self.w.setTextFormat(Qt.TextFormat.PlainText)
        self.w.setText(str(t or ''))

    set_label = set_text

    def get_text(self):
        return self.w.text()

    get_label = get_text

    def set_markup(self, m):
        self.w.setTextFormat(Qt.TextFormat.RichText)
        self.w.setText(pango_to_html(m))

    def set_line_wrap(self, v):
        self.w.setWordWrap(bool(v))

    def set_selectable(self, v):
        if v:
            self.w.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse
                                           | Qt.TextInteractionFlag.TextSelectableByKeyboard
                                           | Qt.TextInteractionFlag.LinksAccessibleByMouse
                                           | Qt.TextInteractionFlag.LinksAccessibleByKeyboard)

    def set_xalign(self, x):
        self.w.setAlignment((Qt.AlignmentFlag.AlignLeft if x < .3 else Qt.AlignmentFlag.AlignRight
                             if x > .7 else Qt.AlignmentFlag.AlignHCenter) | Qt.AlignmentFlag.AlignVCenter)

    def set_justify(self, *_):
        pass


class Entry(Widget):
    def __init__(self, **kw):
        super().__init__(QLineEdit())
        if kw.get('text'):
            self.set_text(kw['text'])

    def _hook(self, signal):
        if signal == 'activate' and not getattr(self, '_h_act', False):
            self._h_act = True
            self.w.returnPressed.connect(lambda: self._emit('activate'))
        if signal == 'changed' and not getattr(self, '_h_ch', False):
            self._h_ch = True
            self.w.textChanged.connect(lambda _t: self._emit('changed'))

    def set_text(self, t):
        self.w.setText(str(t or ''))

    def get_text(self):
        return self.w.text()

    def set_placeholder_text(self, t):
        self.w.setPlaceholderText(str(t or ''))
        if t and not self.w.accessibleName():
            self.w.setAccessibleName(str(t))

    def set_visibility(self, v):
        self.w.setEchoMode(QLineEdit.EchoMode.Normal if v else QLineEdit.EchoMode.Password)

    def set_editable(self, v):
        self.w.setReadOnly(not v)

    def set_width_chars(self, n):
        self.w.setMinimumWidth(int(n) * 8)

    def set_max_length(self, n):
        self.w.setMaxLength(int(n) if n else 32767)

    def set_activates_default(self, v):
        self._activates_default = bool(v)

    def select_region(self, a, b):
        self.w.setSelection(int(a), (len(self.w.text()) if b < 0 else int(b)) - int(a))

    def set_input_purpose(self, *_):
        pass


class Button(Widget):
    def __init__(self, label=None, **kw):
        super().__init__(QPushButton(_label(label or '')))

    @classmethod
    def new_with_label(cls, label):
        return cls(label)

    @classmethod
    def new_with_mnemonic(cls, label):
        return cls(label)

    @classmethod
    def new_from_icon_name(cls, *_a, **_k):
        return cls('•')

    def _hook(self, signal):
        if signal == 'clicked' and not getattr(self, '_h', False):
            self._h = True
            self.w.clicked.connect(lambda *_: self._emit('clicked'))

    def set_label(self, t):
        self.w.setText(_label(t))

    def get_label(self):
        return self.w.text()

    def clicked(self):
        self.w.click()


class ToggleButton(Button):
    def __init__(self, label=None, **kw):
        super().__init__(label)
        self.w.setCheckable(True)

    def _hook(self, signal):
        if signal == 'toggled' and not getattr(self, '_ht', False):
            self._ht = True
            self.w.toggled.connect(lambda *_: self._emit('toggled'))
        super()._hook(signal)

    def get_active(self):
        return self.w.isChecked()

    def set_active(self, v):
        self.w.setChecked(bool(v))


class CheckButton(ToggleButton):
    def __init__(self, label=None, **kw):
        Widget.__init__(self, QCheckBox(_label(label or '')))

    @classmethod
    def new_with_label(cls, label):
        return cls(label)


class ComboBoxText(Widget):
    def __init__(self, **kw):
        super().__init__(QComboBox())
        self.ids = []

    def _hook(self, signal):
        if signal == 'changed' and not getattr(self, '_h', False):
            self._h = True
            self.w.currentIndexChanged.connect(lambda *_: self._emit('changed'))

    def append_text(self, t):
        self.ids.append(None)
        self.w.addItem(str(t))

    def append(self, id_, text):
        self.ids.append(id_)
        self.w.addItem(str(text))

    def remove_all(self):
        self.ids = []
        self.w.clear()

    def set_active(self, i):
        self.w.setCurrentIndex(int(i))

    def get_active(self):
        return self.w.currentIndex()

    def get_active_text(self):
        return self.w.currentText() if self.w.currentIndex() >= 0 else None

    def get_active_id(self):
        i = self.w.currentIndex()
        return self.ids[i] if 0 <= i < len(self.ids) else None

    def set_active_id(self, id_):
        if id_ in self.ids:
            self.w.setCurrentIndex(self.ids.index(id_))
            return True
        return False


ComboBox = ComboBoxText


class SpinButton(Widget):
    def __init__(self, **kw):
        super().__init__(QSpinBox())
        self.w.setRange(-2 ** 31, 2 ** 31 - 1)

    @classmethod
    def new_with_range(cls, lo, hi, step):
        s = cls()
        s.w.setRange(int(lo), int(hi))
        s.w.setSingleStep(int(step) or 1)
        return s

    def set_range(self, lo, hi):
        self.w.setRange(int(lo), int(hi))

    def set_value(self, v):
        self.w.setValue(int(v))

    def get_value(self):
        return float(self.w.value())

    def get_value_as_int(self):
        return int(self.w.value())

    def set_increments(self, step, page):
        self.w.setSingleStep(int(step) or 1)


class TextIter:
    def __init__(self, pos):
        self.pos = pos


class TextBuffer:
    def __init__(self, view=None):
        self.view = view
        self._text = ''

    def set_text(self, t, *_):
        if self.view is not None:
            self.view.setPlainText(str(t or ''))
        else:
            self._text = str(t or '')

    def _get(self):
        return self.view.toPlainText() if self.view is not None else self._text

    def get_text(self, start=None, end=None, include_hidden=True):
        return self._get()

    def get_start_iter(self):
        return TextIter(0)

    def get_end_iter(self):
        return TextIter(len(self._get()))

    def get_bounds(self):
        return self.get_start_iter(), self.get_end_iter()

    def insert(self, _it, text, *_):
        self.set_text(self._get() + str(text))

    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)
        return _noop


class TextView(Widget):
    def __init__(self, **kw):
        super().__init__(QPlainTextEdit())
        self.w.setTabChangesFocus(True)
        self.buffer = TextBuffer(self.w)

    def get_buffer(self):
        return self.buffer

    def set_editable(self, v):
        self.w.setReadOnly(not v)

    def set_wrap_mode(self, m):
        self.w.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth if m else QPlainTextEdit.LineWrapMode.NoWrap)


class Pixbuf:
    """GdkPixbuf.Pixbuf réalisé avec QImage."""

    def __init__(self, img=None):
        from PySide6.QtGui import QImage
        self.img = img if img is not None else QImage()

    @classmethod
    def new_from_file(cls, path):
        from PySide6.QtGui import QImage
        return cls(QImage(str(path)))

    @classmethod
    def new_from_file_at_size(cls, path, w, h):
        return cls.new_from_file(path).scale_simple(w, h)

    @classmethod
    def new_from_file_at_scale(cls, path, w, h, keep=True):
        return cls.new_from_file(path).scale_simple(w, h)

    def scale_simple(self, w, h, *_):
        if self.img.isNull():
            return self
        return Pixbuf(self.img.scaled(max(1, int(w if w > 0 else h)), max(1, int(h if h > 0 else w)),
                                      Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))

    def get_width(self):
        return self.img.width()

    def get_height(self):
        return self.img.height()

    def savev(self, path, fmt, *_):
        return self.img.save(str(path), str(fmt).upper())

    def save(self, path, fmt, *_):
        return self.savev(path, fmt)

    def pixmap(self):
        from PySide6.QtGui import QPixmap
        return QPixmap.fromImage(self.img)


class PixbufLoader:
    def __init__(self, *_):
        self.data = b''
        self.size = None

    @classmethod
    def new(cls):
        return cls()

    @classmethod
    def new_with_type(cls, *_):
        return cls()

    def set_size(self, w, h):
        self.size = (int(w), int(h))

    def write(self, data):
        self.data += bytes(data)
        return True

    def close(self):
        return True

    def get_pixbuf(self):
        from PySide6.QtGui import QImage
        img = QImage.fromData(self.data)
        if img.isNull():
            return None
        pb = Pixbuf(img)
        return pb.scale_simple(*self.size) if self.size else pb


def make_gdkpixbuf(module) -> None:
    module.Pixbuf = Pixbuf
    module.PixbufLoader = PixbufLoader
    module.InterpType = _Enum(NEAREST=0, TILES=1, BILINEAR=2, HYPER=3)


class Image(Widget):
    def __init__(self, **kw):
        super().__init__(QLabel())
        if kw.get('pixbuf') is not None:
            self.set_from_pixbuf(kw['pixbuf'])

    @classmethod
    def new_from_icon_name(cls, *_a, **_k):
        return cls()

    @classmethod
    def new_from_pixbuf(cls, pb=None, *_a, **_k):
        img = cls()
        img.set_from_pixbuf(pb)
        return img

    def set_from_pixbuf(self, pb):
        if isinstance(pb, Pixbuf) and not pb.img.isNull():
            self.w.setPixmap(pb.pixmap())

    def set_from_file(self, path):
        from PySide6.QtGui import QPixmap
        self.w.setPixmap(QPixmap(str(path)))

    def clear(self):
        self.w.clear()

    @classmethod
    def new_from_file(cls, path):
        from PySide6.QtGui import QPixmap
        img = cls()
        img.w.setPixmap(QPixmap(str(path)).scaledToWidth(128))
        return img


class Spinner(Widget):
    def __init__(self, **kw):
        super().__init__(QLabel('…'))


# --- listes (TreeView / ListStore) -------------------------------------------------------------
class ListStore:
    def __init__(self, *types_):
        self.rows: list[list] = []
        self.views: list['TreeView'] = []

    def append(self, row=None):
        self.rows.append(list(row or []))
        self._changed()
        return len(self.rows) - 1

    def clear(self):
        self.rows = []
        self._changed()

    def remove(self, it):
        if 0 <= it < len(self.rows):
            self.rows.pop(it)
            self._changed()
        return False

    def get_value(self, it, col):
        return self.rows[it][col]

    def set_value(self, it, col, v):
        self.rows[it][col] = v
        self._changed()

    def set(self, it, *pairs):
        for i in range(0, len(pairs) - 1, 2):
            self.rows[it][pairs[i]] = pairs[i + 1]
        self._changed()

    def get_iter_first(self):
        return 0 if self.rows else None

    def iter_next(self, it):
        return it + 1 if it + 1 < len(self.rows) else None

    def __getitem__(self, it):
        if isinstance(it, (list, tuple)):
            it = it[0]
        return self.rows[int(str(it).split(':')[0])]

    def __iter__(self):
        return iter(self.rows)

    def __len__(self):
        return len(self.rows)

    def _changed(self):
        for v in self.views:
            v._refresh()


TreeStore = ListStore


class CellRendererText:
    def __init__(self, **kw):
        pass

    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)
        return _noop


CellRendererPixbuf = CellRendererText
CellRendererToggle = CellRendererText


class TreeViewColumn:
    def __init__(self, title='', renderer=None, **attrs):
        self.title = str(title or '')
        self.col = attrs.get('text', attrs.get('markup', attrs.get('active')))
        self.markup = 'markup' in attrs
        self.pix = attrs.get('pixbuf')

    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)
        return _noop


class _Selection:
    def __init__(self, tv: 'TreeView'):
        self.tv = tv

    def get_selected(self):
        items = self.tv.w.selectedItems()
        if not items:
            return self.tv.model, None
        return self.tv.model, self.tv.w.indexOfTopLevelItem(items[0])

    def get_selected_rows(self):
        rows = sorted(self.tv.w.indexOfTopLevelItem(i) for i in self.tv.w.selectedItems())
        return self.tv.model, [(r,) for r in rows]

    def set_mode(self, mode):
        self.tv.w.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection if mode == SelectionMode.MULTIPLE
                                   else QAbstractItemView.SelectionMode.SingleSelection)

    def select_path(self, path):
        it = self.tv.w.topLevelItem(int(path[0] if isinstance(path, (list, tuple)) else path))
        if it:
            it.setSelected(True)

    def unselect_all(self):
        self.tv.w.clearSelection()

    def connect(self, signal, cb, *data):
        if signal == 'changed':
            self.tv.w.itemSelectionChanged.connect(lambda: cb(self, *data))


class TreeView(Widget):
    def __init__(self, model=None, **kw):
        tw = QTreeWidget()
        tw.setRootIsDecorated(False)
        tw.setAlternatingRowColors(True)
        super().__init__(tw)
        self.columns: list[TreeViewColumn] = []
        self.model = None
        self.sel = _Selection(self)
        if model is not None:
            self.set_model(model)

    @classmethod
    def new_with_model(cls, model):
        return cls(model=model)

    def set_model(self, model):
        if self.model is not None and self in self.model.views:
            self.model.views.remove(self)
        self.model = model
        if model is not None:
            model.views.append(self)
        self._refresh()

    def get_model(self):
        return self.model

    def append_column(self, col):
        self.columns.append(col)
        self.w.setHeaderLabels([c.title for c in self.columns])
        self._refresh()

    def set_headers_visible(self, v):
        self.w.setHeaderHidden(not v)

    def get_selection(self):
        return self.sel

    def _refresh(self):
        if not self.columns:
            return
        from PySide6.QtCore import QSize
        from PySide6.QtGui import QIcon
        self.w.clear()
        for row in (self.model.rows if self.model else []):
            vals = []
            for c in self.columns:
                v = row[c.col] if c.col is not None and c.col < len(row) else ''
                v = '' if v is None else ('✓' if v is True else '' if v is False else str(v))
                if c.markup:
                    v = re.sub(r'<[^>]+>', '', v)
                vals.append(v)
            item = QTreeWidgetItem(vals)
            for i, c in enumerate(self.columns):
                pb = row[c.pix] if c.pix is not None and c.pix < len(row) else None
                if isinstance(pb, Pixbuf) and not pb.img.isNull():
                    item.setIcon(i, QIcon(pb.pixmap()))
                    self.w.setIconSize(QSize(pb.get_width(), pb.get_height()))
            self.w.addTopLevelItem(item)
        for i in range(len(self.columns)):
            self.w.resizeColumnToContents(i)

    def _hook(self, signal):
        if signal == 'row-activated' and not getattr(self, '_h', False):
            self._h = True
            self.w.itemActivated.connect(   # double-clic ou Entrée
                lambda item, col: self._emit('row-activated', (self.w.indexOfTopLevelItem(item),),
                                             self.columns[col] if col < len(self.columns) else None))

    def set_cursor(self, path, *a):
        self.sel.select_path(path)


# --- menus contextuels -------------------------------------------------------------------------
class MenuItem(Widget):
    def __init__(self, label=None, **kw):
        super().__init__(QWidget())
        self.text = _label(label or '')
        self.submenu = None

    @classmethod
    def new_with_label(cls, label):
        return cls(label)

    def set_submenu(self, menu):
        self.submenu = menu

    def set_label(self, t):
        self.text = _label(t)

    def show(self):
        pass

    show_all = show


class SeparatorMenuItem(MenuItem):
    pass


class Menu(Widget):
    def __init__(self, **kw):
        super().__init__(QWidget())
        self.items: list[MenuItem] = []

    def show_all(self):
        pass

    show = show_all

    def append(self, item):
        self.items.append(item)

    def _build(self, parent=None) -> QMenu:
        m = QMenu(parent)
        for it in self.items:
            if isinstance(it, SeparatorMenuItem):
                m.addSeparator()
            elif it.submenu is not None:
                sub = it.submenu._build(m)
                sub.setTitle(it.text)
                m.addMenu(sub)
            else:
                a = m.addAction(it.text)
                a.triggered.connect(lambda _=False, i=it: i._emit('activate'))
        return m

    def popup_at_pointer(self, *_):
        self._exec(QCursor.pos())

    def popup_at_widget(self, widget=None, *_):
        w = _qw(widget) if widget is not None else None
        if isinstance(w, QWidget) and w.isVisible():
            self._exec(w.mapToGlobal(w.rect().bottomLeft()))
        else:
            self._exec(QCursor.pos())

    def _exec(self, pos):
        m = self._build(QApplication.activeWindow())
        acts = [a for a in m.actions() if not a.isSeparator()]
        if acts:
            m.setActiveAction(acts[0])
        m.exec(pos)

    popup = popup_at_pointer


# --- dialogues ----------------------------------------------------------------------------------
class Dialog(Widget):
    def __init__(self, title=None, transient_for=None, parent=None, flags=0, modal=None, **kw):
        dlg = QDialog(qparent(transient_for or parent))
        dlg.setWindowTitle(str(title or kw.get('text') or 'Private Browser'))
        super().__init__(dlg)
        self._outer = QVBoxLayout(dlg)
        self.content = Box(Orientation.VERTICAL, 6)
        self._outer.addWidget(self.content.w, 1)
        self._btns = QHBoxLayout()
        self._btns.addStretch(1)
        self._outer.addLayout(self._btns)
        self._response = ResponseType.NONE
        self._loop: QEventLoop | None = None
        self._default = None
        dlg.rejected.connect(self._on_reject)

    def get_content_area(self):
        return self.content

    def get_action_area(self):
        return self.content

    def add_button(self, label, response):
        b = Button(label)
        b.w.setAutoDefault(True)    # Entrée active le bouton qui a le focus
        b.w.clicked.connect(lambda *_: self.response(response))
        self._btns.addWidget(b.w)
        if response in (ResponseType.OK, ResponseType.ACCEPT, ResponseType.YES) and self._default is None:
            self.set_default_response(response)
        b._resp = response
        return b

    def add_buttons(self, *pairs):
        for i in range(0, len(pairs) - 1, 2):
            self.add_button(pairs[i], pairs[i + 1])

    def set_default_response(self, response):
        self._default = response
        for i in range(self._btns.count()):
            w = self._btns.itemAt(i).widget()
            if isinstance(w, QPushButton):
                w.setDefault(False)
        # le bouton par défaut est déclenché par Entrée dans les champs « activates_default »
        for e in self.w.findChildren(QLineEdit):
            if not e.property('pbDefaultHooked'):
                e.setProperty('pbDefaultHooked', True)
                e.returnPressed.connect(lambda: self._default is not None and self.response(self._default))

    def set_default_size(self, w, h):
        self.w.resize(max(int(w), 200), max(int(h), 80))

    def set_resizable(self, v):
        pass

    def set_modal(self, v):
        self.w.setModal(bool(v))

    def response(self, response):
        self._response = response
        self._emit('response', response)
        if self._loop is not None:
            self._loop.quit()
        elif not self._signals.get('response'):
            self.w.hide()

    def _on_reject(self):
        if self._loop is not None and self._response == ResponseType.NONE:
            self._response = ResponseType.DELETE_EVENT
            self._loop.quit()

    def run(self):
        self._response = ResponseType.NONE
        if self._default is not None:
            self.set_default_response(self._default)
        self.w.setModal(True)
        self.w.show()
        self._loop = QEventLoop()
        self._loop.exec()
        self._loop = None
        return self._response

    def show_all(self):
        if self._default is not None:
            self.set_default_response(self._default)
        self.w.show()

    def destroy(self):
        self._emit('destroy')
        self.w.done(0) if self.w.isVisible() else None
        self.w.deleteLater()

    def set_title(self, t):
        self.w.setWindowTitle(str(t))

    def present(self):
        self.w.show()
        self.w.raise_()

    def close(self):
        self.w.close()


class MessageDialog(Dialog):
    def __init__(self, transient_for=None, parent=None, flags=0, message_type=MessageType.INFO,
                 buttons=ButtonsType.OK, text='', **kw):
        super().__init__(title='Private Browser', transient_for=transient_for or parent)
        self.primary = QLabel()
        self.primary.setTextFormat(Qt.TextFormat.PlainText)
        self.primary.setWordWrap(True)
        f = self.primary.font()
        f.setBold(True)
        self.primary.setFont(f)
        self.primary.setText(str(text or ''))
        self.secondary = QLabel()
        self.secondary.setWordWrap(True)
        self.secondary.setOpenExternalLinks(True)
        self.secondary.hide()
        for lab in (self.primary, self.secondary):
            lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse
                                        | Qt.TextInteractionFlag.TextSelectableByKeyboard)
        self.content.lay.addWidget(self.primary)
        self.content.lay.addWidget(self.secondary)
        self.w.setMinimumWidth(420)
        if buttons == ButtonsType.OK:
            self.add_button('OK', ResponseType.OK)
        elif buttons == ButtonsType.CLOSE:
            self.add_button('Fermer', ResponseType.CLOSE)
        elif buttons == ButtonsType.CANCEL:
            self.add_button('Annuler', ResponseType.CANCEL)
        elif buttons == ButtonsType.YES_NO:
            self.add_button('Non', ResponseType.NO)
            self.add_button('Oui', ResponseType.YES)
        elif buttons == ButtonsType.OK_CANCEL:
            self.add_button('Annuler', ResponseType.CANCEL)
            self.add_button('OK', ResponseType.OK)

    def format_secondary_text(self, t):
        self.secondary.setTextFormat(Qt.TextFormat.PlainText)
        self.secondary.setText(str(t or ''))
        self.secondary.setVisible(bool(t))

    def _describe(self):
        # NVDA lit la description de la fenêtre de dialogue à son ouverture.
        text = '\n'.join(t for t in (self.primary.text(), self.secondary.text()) if t)
        self.w.setAccessibleDescription(re.sub(r'<[^>]+>', ' ', text))

    def run(self):
        self._describe()
        return super().run()

    def show_all(self):
        self._describe()
        return super().show_all()

    def format_secondary_markup(self, m):
        self.secondary.setTextFormat(Qt.TextFormat.RichText)
        self.secondary.setText(pango_to_html(m))
        self.secondary.setVisible(bool(m))

    def set_markup(self, m):
        self.primary.setTextFormat(Qt.TextFormat.RichText)
        self.primary.setText(pango_to_html(m))

    def get_message_area(self):
        return self.content


class FileFilter:
    def __init__(self):
        self.name = ''
        self.patterns: list[str] = []

    def set_name(self, n):
        self.name = str(n)

    def add_pattern(self, p):
        self.patterns.append(str(p))

    def add_mime_type(self, m):
        ext = {'image/png': '*.png', 'image/jpeg': '*.jpg *.jpeg', 'image/gif': '*.gif', 'image/webp': '*.webp',
               'application/json': '*.json', 'text/csv': '*.csv', 'application/pdf': '*.pdf'}.get(str(m))
        if ext:
            self.patterns.extend(ext.split())
        elif str(m).startswith('image/'):
            self.patterns.extend(['*.png', '*.jpg', '*.jpeg', '*.gif', '*.webp'])

    def get_patterns(self):
        return list(self.patterns)

    def _qt(self):
        return f"{self.name or 'Fichiers'} ({' '.join(self.patterns) or '*'})"


class FileChooserDialog(Dialog):
    def __init__(self, title=None, parent=None, action=FileChooserAction.OPEN, transient_for=None, **kw):
        Widget.__init__(self, QWidget())
        self.title = str(title or '')
        self.parent_w = qparent(transient_for or parent)
        self.action = action
        self.filters: list[FileFilter] = []
        self.name = ''
        self.folder = ''
        self.multiple = False
        self.files: list[str] = []
        self._default = None

    def add_button(self, *a):
        return Button('')

    def add_buttons(self, *a):
        pass

    def add_filter(self, f):
        self.filters.append(f)

    def remove_all_filters(self):
        self.filters = []

    def set_current_name(self, n):
        self.name = str(n)

    def set_current_folder(self, f):
        self.folder = str(f)
        return True

    def set_filename(self, f):
        self.name = str(f)

    def set_select_multiple(self, v):
        self.multiple = bool(v)

    def get_select_multiple(self):
        return self.multiple

    def set_do_overwrite_confirmation(self, v):
        pass

    def run(self):
        import os
        start = os.path.join(self.folder, self.name) if self.folder and self.name else (self.name or self.folder)
        flt = ';;'.join(f._qt() for f in self.filters) or ''
        if self.action == FileChooserAction.SAVE:
            p, _ = QFileDialog.getSaveFileName(self.parent_w, self.title, start, flt)
            self.files = [p] if p else []
        elif self.action in (FileChooserAction.SELECT_FOLDER, FileChooserAction.CREATE_FOLDER):
            p = QFileDialog.getExistingDirectory(self.parent_w, self.title, start)
            self.files = [p] if p else []
        elif self.multiple:
            ps, _ = QFileDialog.getOpenFileNames(self.parent_w, self.title, start, flt)
            self.files = list(ps)
        else:
            p, _ = QFileDialog.getOpenFileName(self.parent_w, self.title, start, flt)
            self.files = [p] if p else []
        return ResponseType.OK if self.files else ResponseType.CANCEL

    def get_filename(self):
        return self.files[0] if self.files else None

    def get_filenames(self):
        return list(self.files)

    def get_uri(self):
        f = self.get_filename()
        return QUrl.fromLocalFile(f).toString() if f else None

    def destroy(self):
        pass

    def show_all(self):
        pass


# --- presse-papiers, liens, boucle --------------------------------------------------------------
class _Clipboard:
    def set_text(self, text, *_):
        QGuiApplication.clipboard().setText(str(text or ''))

    def wait_for_text(self):
        return QGuiApplication.clipboard().text()

    def store(self):
        pass

    def clear(self):
        QGuiApplication.clipboard().clear()

    def set_image(self, *_):
        pass


class Clipboard:
    _cb = None

    @classmethod
    def get(cls, *_):
        if cls._cb is None:
            cls._cb = _Clipboard()
        return cls._cb

    get_default = get


def show_uri_on_window(_win, uri, *_):
    QDesktopServices.openUrl(QUrl(str(uri)))
    return True


def show_uri(_screen, uri, *_):
    return show_uri_on_window(None, uri)


def get_current_event_time():
    return 0


def events_pending():
    return False


def main_iteration(*_):
    QApplication.processEvents()


def main_iteration_do(*_):
    QApplication.processEvents()


def main():
    pass


def main_quit():
    pass


# Noms GTK repris par ce module (les autres restent des objets factices).
EXPORTS = [
    'ResponseType', 'ButtonsType', 'MessageType', 'FileChooserAction', 'Orientation', 'PolicyType',
    'Align', 'WrapMode', 'SelectionMode', 'IconSize', 'DialogFlags', 'RevealerTransitionType',
    'StackTransitionType', 'TreeViewColumnSizing', 'AccelFlags',
    'STOCK_CANCEL', 'STOCK_OK', 'STOCK_OPEN', 'STOCK_SAVE', 'STOCK_CLOSE', 'STOCK_DELETE', 'STOCK_APPLY',
    'STOCK_ADD', 'STOCK_REMOVE',
    'Box', 'VBox', 'HBox', 'Grid', 'ScrolledWindow', 'Frame', 'Notebook', 'Stack', 'Revealer', 'Overlay',
    'Separator', 'Label', 'Entry', 'Button', 'ToggleButton', 'CheckButton', 'ComboBoxText', 'ComboBox',
    'SpinButton', 'TextView', 'TextBuffer', 'Image', 'Spinner', 'ListStore', 'TreeStore', 'CellRendererText',
    'CellRendererPixbuf', 'CellRendererToggle', 'TreeViewColumn', 'TreeView', 'MenuItem', 'SeparatorMenuItem',
    'Menu', 'Dialog', 'MessageDialog', 'FileFilter', 'FileChooserDialog', 'Clipboard', 'show_uri_on_window',
    'show_uri', 'get_current_event_time', 'events_pending', 'main_iteration', 'main_iteration_do', 'main',
    'main_quit',
]


def install_into(module) -> None:
    for name in EXPORTS:
        setattr(module, name, globals()[name])
