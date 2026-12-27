"""Vérifie une application Mac : bon processeur, et aucun composant n'exige un macOS plus récent que prévu.

python packaging/macos/check_min_macos.py "dist/Private Browser.app" x86_64 12.0
"""
import re
import subprocess
import sys
from pathlib import Path

MAGICS = {b'\xcf\xfa\xed\xfe', b'\xca\xfe\xba\xbe', b'\xca\xfe\xba\xbf'}


def version(text: str) -> tuple[int, int]:
    return tuple((int(x) for x in (text + '.0').split('.')[:2]))


def main() -> int:
    app, arch, wanted = Path(sys.argv[1]), sys.argv[2], version(sys.argv[3])
    seen, bad = 0, []
    for f in sorted(app.rglob('*')):
        if f.is_symlink() or not f.is_file():
            continue
        with open(f, 'rb') as h:
            if h.read(4) not in MAGICS:
                continue
        seen += 1
        r = subprocess.run(['otool', '-arch', arch, '-l', str(f)], capture_output=True, text=True)
        found = re.findall(r'^\s*minos (\S+)', r.stdout, re.M) or re.findall(r'LC_VERSION_MIN_MACOSX\n.*\n\s*version (\S+)', r.stdout)
        if r.returncode or 'Load command' not in r.stdout:
            bad.append(f'{f.relative_to(app)} : pas de code {arch}')
        elif any(version(v) > wanted for v in found):
            bad.append(f'{f.relative_to(app)} : exige macOS {max(found, key=version)}')
    print(f'{seen} composants vérifiés pour {arch}, macOS {sys.argv[3]}')
    print('\n'.join(bad) or 'Compatibilité OK')
    return 1 if bad or not seen else 0


raise SystemExit(main())
