from __future__ import annotations

"""Avatars locaux « Office Portraits », déduits du npub (aucun réseau, aucune télémétrie).

Dessins : David J. Chemla (proappli.com), CC0 1.0, data/avatars/office-portraits.json,
copie de https://proappli.com/_avatars/office-portraits.json.
Calcul : celui de DiceBear 11 (https://www.dicebear.com, MIT, © Florian Körner), réduit à ce que
ce style emploie : tracés, composants et couleurs. Le même npub donne donc le même visage que
DiceBear, que les jeux (packaging/proappli/_play/sdk/pbgames.js) et qu'Android (data/Avatars.kt).
Les trois sont comparés à DiceBear par tests/avatars_ref.json.
"""

from functools import lru_cache
from pathlib import Path
import json

AVATAR_STYLES = ["office-portraits"]
DEFAULT_AVATAR_STYLE = "office-portraits"
STYLE_FILE = Path(__file__).resolve().parents[1] / "data" / "avatars" / "office-portraits.json"


@lru_cache(maxsize=1)
def _style() -> dict:
    return json.loads(STYLE_FILE.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _hiders() -> dict:
    """Composant masqué -> [(composant qui le masque, variantes concernées)]."""
    out: dict = {}
    for name, comp in _style()["components"].items():
        for vname, variant in comp["variants"].items():
            for target in variant.get("hides", ()):
                out.setdefault(target, {}).setdefault(name, set()).add(vname)
    return out


def _imul(a: int, b: int) -> int:
    return (a * b) & 0xFFFFFFFF


class _Rand:
    """Suite Mulberry32, amorcée par le FNV-1a des unités UTF-16 de « graine:clé »."""

    def __init__(self, seed: str, key: str):
        h = 0x811C9DC5
        raw = f"{seed}:{key}".encode("utf-16-le", "surrogatepass")
        for i in range(0, len(raw), 2):
            h = _imul(h ^ (raw[i] | raw[i + 1] << 8), 0x01000193)
        self.state = h

    def next(self) -> float:
        z = self.state = (self.state + 0x6D2B79F5) & 0xFFFFFFFF
        t = _imul(z ^ (z >> 15), z | 1)
        t ^= (t + _imul(t ^ (t >> 7), t | 61)) & 0xFFFFFFFF
        return (t ^ (t >> 14)) / 4294967296


def _luminance(color: str) -> float:
    def lin(i):
        c = int(color[i:i + 2], 16) / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin(1) + 0.7152 * lin(3) + 0.0722 * lin(5)


def _contrast(a: str, b: str) -> float:
    x, y = _luminance(a), _luminance(b)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


class _Portrait:
    """Choix des éléments et des couleurs pour une graine."""

    def __init__(self, seed: str):
        self.seed = seed
        self.style = _style()
        self.variants: dict = {}
        self.colors: dict = {}
        self.hiding: list = []

    def value(self, key: str) -> float:
        return _Rand(self.seed, key).next()

    def hidden(self, name: str) -> bool:
        if name in self.hiding:
            return False
        self.hiding.append(name)
        try:
            return any(self.variant(comp) in names for comp, names in _hiders().get(name, {}).items())
        finally:
            self.hiding.pop()

    def variant(self, name: str):
        if name not in self.variants:
            self.variants[name] = self._pick(name)
        return self.variants[name]

    def _pick(self, name: str):
        comp = self.style["components"][name]
        if self.hidden(name) or not self.value(f"{name}Probability") * 100 < comp.get("probability", 100):
            return None
        names = sorted(comp["variants"])
        if len(names) == 1:
            return names[0]
        weights = [comp["variants"][n].get("weight", 1) for n in names]
        threshold = self.value(f"{name}Variant") * sum(weights)
        total = 0
        for n, w in zip(names, weights):
            total += w
            if threshold < total:
                return n
        return names[-1]

    def color(self, name: str) -> str:
        if name not in self.colors:
            self.colors[name] = self._color(name)
        return self.colors[name]

    def _color(self, name: str) -> str:
        spec = self.style["colors"][name]
        colors = [c.lower() for c in spec["values"]]
        ref = spec.get("contrastTo")
        if ref:
            colors.sort(key=lambda c: -_contrast(c, self.color(ref)))
        excluded = {self.color(r) for r in spec.get("notEqualTo", ())}
        colors = [c for c in colors if c not in excluded] or colors
        if not ref and len(colors) > 1:
            colors = sorted(set(colors))
            rand = _Rand(self.seed, f"{name}Color")
            for i in range(len(colors) - 1, 0, -1):
                j = int(rand.next() * (i + 1))
                colors[i], colors[j] = colors[j], colors[i]
        rules = [(self.color(r), ratio) for r, ratio in spec.get("minContrast", {}).items()]
        if not rules:
            return colors[0]
        scores = [min(_contrast(c, r) / ratio for r, ratio in rules) for c in colors]
        for c in colors:
            if all(_contrast(c, r) >= ratio for r, ratio in rules):
                return c
        return colors[scores.index(max(scores))]

    def shapes(self, elements=None):
        """Attributs de chaque tracé, dans l'ordre du dessin, couleurs résolues."""
        for el in self.style["canvas"]["elements"] if elements is None else elements:
            if el["type"] == "component":
                chosen = self.variant(el["name"])
                if chosen:
                    yield from self.shapes(self.style["components"][el["name"]]["variants"][chosen]["elements"])
            else:
                yield {k: v if isinstance(v, str) else self.color(v["name"]) for k, v in el["attributes"].items()}


@lru_cache(maxsize=256)
def render_avatar_svg(seed: str, style: str = DEFAULT_AVATAR_STYLE) -> str:
    p = _Portrait(seed or "")
    body = "".join("<path " + " ".join(f'{k}="{v}"' for k, v in s.items()) + "/>" for s in p.shapes())
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200" width="128" height="128" fill="none">'
            f'<rect width="200" height="200" fill="{p.color("background")}"/>{body}</svg>')


def avatars_dir(base_dir: Path) -> Path:
    p = base_dir / "profiles" / "default" / "avatars"
    p.mkdir(parents=True, exist_ok=True)
    return p


def avatar_path(base_dir: Path, account_id: str, style: str) -> Path:
    safe = "".join(c for c in account_id if c.isalnum() or c in "-_")[:40] or "avatar"
    return avatars_dir(base_dir) / f"{safe}-{style}.svg"


def generate_avatar(base_dir: Path, account_id: str, seed: str, style: str = DEFAULT_AVATAR_STYLE) -> Path:
    path = avatar_path(base_dir, account_id, DEFAULT_AVATAR_STYLE)
    path.write_text(render_avatar_svg(seed), encoding="utf-8")
    return path
