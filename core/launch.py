"""Ouverture de liens et de fichiers reçus au lancement, et instance unique.

Quand Private Browser est le navigateur par défaut, le système le lance avec une adresse ou un
chemin de fichier (clic sur un lien dans un mail, double-clic sur un .html…). Si une fenêtre est
déjà ouverte, la nouvelle copie transmet ces adresses à la première puis se ferme : on obtient un
nouvel onglet au lieu d'une seconde fenêtre qui se disputerait les mêmes bases de données.

Ce module ne dépend ni de GTK ni de Qt : la version GTK utilise UnixSingleInstance, la version Qt
utilise QLocalServer avec les mêmes fonctions de codage des messages.
"""
from __future__ import annotations

import errno
import getpass
import hashlib
import json
import os
import socket
import time
from pathlib import Path
from typing import Callable, Iterable, List, Optional

# Taille maximale d'un message reçu (une liste d'adresses) : au-delà, il est ignoré.
MAX_MESSAGE = 64 * 1024
MAX_TARGETS = 50

# Adresses acceptées telles quelles. Les autres schémas (javascript:, data:…) sont refusés :
# un programme extérieur ne doit pas pouvoir faire exécuter du code dans le navigateur.
_KEPT_SCHEMES = ('http://', 'https://', 'file://', 'pb://', 'about:')
_REFUSED_SCHEMES = ('javascript:', 'data:', 'blob:', 'vbscript:', 'view-source:', 'chrome:', 'qrc:')


def _looks_like_url(arg: str) -> bool:
    low = arg.lower()
    return low.startswith(_KEPT_SCHEMES)


def target_from_arg(arg: str, cwd: Optional[str] = None) -> Optional[str]:
    """Transforme un argument de lancement en adresse à ouvrir, ou None s'il est refusé."""
    a = (arg or '').strip()
    if not a or len(a) > 8192 or '\x00' in a:
        return None
    low = a.lower()
    if low.startswith(_REFUSED_SCHEMES):
        return None
    if low.startswith('pb://action/'):
        return None
    if _looks_like_url(a):
        return a
    # Chemin de fichier (relatif au dossier d'où le programme est lancé, ou absolu).
    try:
        p = Path(a).expanduser()
        if not p.is_absolute():
            p = Path(cwd or os.getcwd()) / p
        if p.exists():
            if p.suffix.lower() == '.url' and p.is_file():      # marque-page : ouvrir la page, sites web seulement
                from core.bookmarks import read_url_file
                link = (read_url_file(p) or {}).get('url', '')
                return link if link.lower().startswith(('http://', 'https://')) else None
            return p.resolve().as_uri()
    except (OSError, ValueError):
        pass
    if low.startswith('file:'):
        return None
    # Sinon : texte à passer à la barre d'adresse (nom de site ou recherche).
    return a


def targets_from_argv(args: Iterable[str], cwd: Optional[str] = None) -> List[str]:
    """Adresses à ouvrir d'après les arguments (sans le nom du programme). Les options -x sont ignorées."""
    out: List[str] = []
    only_args = False
    for arg in args:
        if not only_args:
            if arg == '--':
                only_args = True
                continue
            if arg.startswith('-'):
                continue
        t = target_from_arg(arg, cwd)
        if t and t not in out:
            out.append(t)
        if len(out) >= MAX_TARGETS:
            break
    return out


def encode_message(targets: List[str]) -> bytes:
    return (json.dumps({'open': list(targets)[:MAX_TARGETS]}) + '\n').encode('utf-8')


def decode_message(data: bytes) -> Optional[List[str]]:
    """Liste d'adresses d'un message reçu, ou None s'il est invalide. Chaque adresse est revérifiée."""
    if not data or len(data) > MAX_MESSAGE:
        return None
    try:
        msg = json.loads(data.decode('utf-8').strip())
    except (UnicodeDecodeError, ValueError):
        return None
    items = msg.get('open') if isinstance(msg, dict) else None
    if not isinstance(items, list):
        return None
    out: List[str] = []
    for it in items[:MAX_TARGETS]:
        if not isinstance(it, str):
            continue
        # L'expéditeur a déjà converti les chemins en file:// ; on revérifie seulement les schémas.
        t = it.strip()
        low = t.lower()
        if low.startswith(_REFUSED_SCHEMES) or low.startswith('pb://action/'):
            continue
        if t and len(t) <= 8192 and '\x00' not in t and t not in out:
            out.append(t)
    return out


def instance_key(base_dir) -> str:
    """Identifiant de l'instance : un par utilisateur et par dossier de données."""
    try:
        user = getpass.getuser()
    except Exception:
        user = str(os.getuid()) if hasattr(os, 'getuid') else 'user'
    h = hashlib.sha256(f'{user}\n{Path(base_dir).resolve()}'.encode('utf-8')).hexdigest()[:16]
    return f'private-browser-{h}'


class UnixSingleInstance:
    """Instance unique pour Linux : un verrou (flock) désigne la première fenêtre,
    qui écoute sur une socket Unix dans un dossier lisible par l'utilisateur seul."""

    def __init__(self, base_dir, runtime_dir: Optional[str] = None):
        self.key = instance_key(base_dir)
        rd = runtime_dir or os.environ.get('XDG_RUNTIME_DIR') or ''
        if not rd or not os.path.isdir(rd) or not os.access(rd, os.W_OK):
            rd = str(Path(base_dir))
        self.dir = Path(rd)
        self.sock_path = str(self.dir / f'{self.key}.sock')
        self.lock_path = str(self.dir / f'{self.key}.lock')
        self._lock_fd: Optional[int] = None
        self._server: Optional[socket.socket] = None

    # --- élection ---
    def acquire(self) -> bool:
        """True si cette copie est la première (elle garde le verrou jusqu'à sa fermeture)."""
        import fcntl
        fd = os.open(self.lock_path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            os.close(fd)
            if e.errno in (errno.EAGAIN, errno.EACCES, errno.EWOULDBLOCK):
                return False
            raise
        self._lock_fd = fd
        return True

    # --- première copie ---
    def listen(self) -> socket.socket:
        try:
            os.unlink(self.sock_path)          # reste d'une copie arrêtée brutalement
        except FileNotFoundError:
            pass
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        old = os.umask(0o177)
        try:
            srv.bind(self.sock_path)
        finally:
            os.umask(old)
        os.chmod(self.sock_path, 0o600)
        srv.listen(8)
        srv.setblocking(False)
        self._server = srv
        return srv

    def accept_one(self) -> Optional[List[str]]:
        """Lit un message en attente sur la socket (appelé quand elle est prête). None si rien de valide."""
        if self._server is None:
            return None
        try:
            conn, _ = self._server.accept()
        except (BlockingIOError, InterruptedError):
            return None
        with conn:
            conn.settimeout(2.0)
            if not self._same_user(conn):
                return None
            data = b''
            try:
                while len(data) <= MAX_MESSAGE and not data.endswith(b'\n'):
                    chunk = conn.recv(8192)
                    if not chunk:
                        break
                    data += chunk
            except (socket.timeout, OSError):
                return None
            targets = decode_message(data)
            if targets is not None:
                try:
                    conn.sendall(b'ok\n')
                except OSError:
                    pass
            return targets

    @staticmethod
    def _same_user(conn: socket.socket) -> bool:
        so = getattr(socket, 'SO_PEERCRED', None)
        if so is None:
            return True                        # le dossier en 0700 et la socket en 0600 suffisent
        import struct
        try:
            creds = conn.getsockopt(socket.SOL_SOCKET, so, struct.calcsize('3i'))
            _pid, uid, _gid = struct.unpack('3i', creds)
        except OSError:
            return False
        return uid == os.getuid()

    # --- copies suivantes ---
    def send(self, targets: List[str], timeout: float = 5.0) -> bool:
        """Transmet les adresses à la première copie. Réessaie le temps qu'elle démarre."""
        deadline = time.monotonic() + timeout
        payload = encode_message(targets)
        while True:
            try:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                    s.settimeout(max(0.5, deadline - time.monotonic()))
                    s.connect(self.sock_path)
                    s.sendall(payload)
                    return s.recv(16).startswith(b'ok')
            except (FileNotFoundError, ConnectionRefusedError, socket.timeout, OSError):
                if time.monotonic() >= deadline:
                    return False
                time.sleep(0.2)

    def close(self) -> None:
        if self._server is not None:
            try:
                self._server.close()
            except OSError:
                pass
            self._server = None
            try:
                os.unlink(self.sock_path)
            except OSError:
                pass
        if self._lock_fd is not None:
            try:
                os.close(self._lock_fd)
            except OSError:
                pass
            self._lock_fd = None


def watch_with_glib(inst: UnixSingleInstance, on_targets: Callable[[List[str]], None]) -> int:
    """Branche la socket sur la boucle GLib : on_targets(liste) est appelé à chaque message."""
    from gi.repository import GLib
    srv = inst.listen()

    def _ready(_fd, _cond):
        targets = inst.accept_one()
        if targets is not None:
            try:
                on_targets(targets)
            except Exception as e:  # ne jamais couper l'écoute
                print('open from launcher failed:', e)
        return True

    return GLib.io_add_watch(srv.fileno(), GLib.PRIORITY_DEFAULT, GLib.IO_IN, _ready)
