#!/usr/bin/env python3
"""Refuse les f-strings que seul Python 3.12 accepte : elles empêchent le navigateur de démarrer sous Debian 12 (3.11) ou Ubuntu 22.04 (3.10).

À lancer avec Python 3.12 ou plus : les versions d'avant refusent d'elles-mêmes ces fichiers à la compilation."""
import sys
import tokenize
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def quote(s: str) -> str:
    q = s.lstrip('rRfFbBuU')
    return q[:3] if q[:3] in ('"""', "'''") else q[:1]


def check(path: Path) -> list[str]:
    bad, stack = [], []
    with open(path, encoding='utf-8') as f:
        for t in tokenize.generate_tokens(f.readline):
            kind = tokenize.tok_name[t.type]
            if kind == 'FSTRING_END':
                stack.pop()
                continue
            if stack and kind in ('STRING', 'FSTRING_START') and (quote(t.string) in stack or (kind == 'STRING' and '\\' in t.string)):
                bad.append(f'{path.relative_to(ROOT)}:{t.start[0]} : guillemets ou barre oblique refusés avant Python 3.12')
            if kind == 'FSTRING_START':
                stack.append(quote(t.string))
    return bad


def main() -> int:
    bad = [b for d in ('core', 'ui_linux', 'ui_qt') for p in sorted((ROOT / d).glob('*.py')) for b in check(p)]
    print('\n'.join(bad) or 'OK compatible avec Python 3.10 et 3.11')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
