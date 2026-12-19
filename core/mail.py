from __future__ import annotations

"""Local-first mail client core (IMAP for reading, SMTP for sending).

Design rules (deliberate, keep them):
- No background activity: nothing talks to a mail server unless the user asks
  for it (refresh, open one message, send).
- The local cache keeps only the newest ``CACHE_LIMIT`` messages of each
  account/folder, and only light data: date, subject, sender, recipients and a
  snippet of at most ``SNIPPET_LINES`` lines of the body.  Bodies and
  attachments are never cached on disk.
- Message bodies are fetched only on demand (and kept in memory for the session).
- Passwords live in a separate local file with owner-only permissions.

This module is imported lazily by the UI so it costs nothing when unused.
"""

import email
import email.header
import email.utils
import html as html_mod
import html.parser
import imaplib
import json
import os
import re
import secrets
import smtplib
import socket
import sqlite3
import ssl
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator, List, Optional, Sequence, Tuple

from core import secret_box
from core.storage import db_path

CACHE_LIMIT = 100
SNIPPET_LINES = 2
SNIPPET_LINE_CHARS = 120
TEXT_PREFIX_BYTES = 3000   # bytes of body fetched to build the snippet
NET_TIMEOUT = 30           # seconds, for every socket operation


class MailError(Exception):
    """User-facing mail error (message is shown as-is in the UI)."""


# --------------------------------------------------------------------------- #
# Account model + provider presets
# --------------------------------------------------------------------------- #

@dataclass
class MailAccount:
    id: str = ""
    name: str = ""            # display name used for the "From" header
    email: str = ""
    imap_host: str = ""
    imap_port: int = 993
    imap_security: str = "ssl"          # ssl | starttls
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_security: str = "starttls"     # ssl | starttls
    username: str = ""
    last_refresh_at: str = ""
    created_at: str = ""

    @property
    def login(self) -> str:
        return (self.username or self.email or "").strip()


# id, label, imap host/port/security, smtp host/port/security
PROVIDERS: List[Tuple[str, str, str, int, str, str, int, str]] = [
    ("custom", "Autre (manuel)", "", 993, "ssl", "", 587, "starttls"),
    ("gmail", "Gmail", "imap.gmail.com", 993, "ssl", "smtp.gmail.com", 465, "ssl"),
    ("yahoo", "Yahoo Mail", "imap.mail.yahoo.com", 993, "ssl", "smtp.mail.yahoo.com", 465, "ssl"),
    ("infomaniak", "Infomaniak", "mail.infomaniak.com", 993, "ssl", "mail.infomaniak.com", 587, "starttls"),
    ("free", "Free", "imap.free.fr", 993, "ssl", "smtp.free.fr", 465, "ssl"),
]


def provider_preset(provider_id: str) -> Optional[Tuple[str, str, str, int, str, str, int, str]]:
    for p in PROVIDERS:
        if p[0] == provider_id:
            return p
    return PROVIDERS[0]


def guess_provider(account: MailAccount) -> str:
    for p in PROVIDERS[1:]:
        if p[2] and p[2].lower() == (account.imap_host or "").lower():
            return p[0]
    return "custom"


# --------------------------------------------------------------------------- #
# Storage (SQLite, same profile DB as the rest of the browser; "_" = system table)
# --------------------------------------------------------------------------- #

_DDL = (
    """
    CREATE TABLE IF NOT EXISTS _mail_accounts (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL DEFAULT '',
        email TEXT NOT NULL DEFAULT '',
        imap_host TEXT NOT NULL DEFAULT '',
        imap_port INTEGER NOT NULL DEFAULT 993,
        imap_security TEXT NOT NULL DEFAULT 'ssl',
        smtp_host TEXT NOT NULL DEFAULT '',
        smtp_port INTEGER NOT NULL DEFAULT 587,
        smtp_security TEXT NOT NULL DEFAULT 'starttls',
        username TEXT NOT NULL DEFAULT '',
        last_refresh_at TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS _mail_cache (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        account_id TEXT NOT NULL,
        folder TEXT NOT NULL DEFAULT 'INBOX',
        uid INTEGER NOT NULL,
        uidvalidity INTEGER NOT NULL DEFAULT 0,
        message_id TEXT NOT NULL DEFAULT '',
        date_utc TEXT NOT NULL DEFAULT '',
        subject TEXT NOT NULL DEFAULT '',
        sender TEXT NOT NULL DEFAULT '',
        recipients TEXT NOT NULL DEFAULT '',
        snippet TEXT NOT NULL DEFAULT '',
        is_seen INTEGER NOT NULL DEFAULT 0,
        fetched_at TEXT NOT NULL DEFAULT '',
        UNIQUE(account_id, folder, uid)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_mail_cache_list ON _mail_cache(account_id, folder, uid DESC)",
)

_ENSURED: set = set()


def _connect(base_dir: Path) -> sqlite3.Connection:
    path = db_path(base_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=15)
    conn.row_factory = sqlite3.Row
    key = str(path)
    if key not in _ENSURED:
        for ddl in _DDL:
            conn.execute(ddl)
        conn.commit()
        _ENSURED.add(key)
    return conn


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _row_to_account(row) -> MailAccount:
    return MailAccount(**{k: row[k] for k in MailAccount.__dataclass_fields__})  # type: ignore[attr-defined]


def list_accounts(base_dir: Path) -> List[MailAccount]:
    with _connect(base_dir) as conn:
        rows = conn.execute("SELECT * FROM _mail_accounts ORDER BY created_at, email").fetchall()
    return [_row_to_account(r) for r in rows]


def get_account(base_dir: Path, account_id: str) -> Optional[MailAccount]:
    with _connect(base_dir) as conn:
        row = conn.execute("SELECT * FROM _mail_accounts WHERE id=?", (account_id,)).fetchone()
    return _row_to_account(row) if row else None


def save_account(base_dir: Path, account: MailAccount) -> MailAccount:
    if not account.id:
        account.id = secrets.token_hex(6)
    if not account.created_at:
        account.created_at = _now_iso()
    fields = MailAccount.__dataclass_fields__.keys()  # type: ignore[attr-defined]
    with _connect(base_dir) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO _mail_accounts (%s) VALUES (%s)"
            % (", ".join(fields), ", ".join("?" for _ in fields)),
            tuple(getattr(account, f) for f in fields),
        )
    return account


def delete_account(base_dir: Path, account_id: str) -> None:
    with _connect(base_dir) as conn:
        conn.execute("DELETE FROM _mail_cache WHERE account_id=?", (account_id,))
        conn.execute("DELETE FROM _mail_accounts WHERE id=?", (account_id,))
    save_secret(base_dir, account_id, "")


def list_cached(base_dir: Path, account_id: str, folder: str = "INBOX", limit: int = CACHE_LIMIT) -> List[dict]:
    with _connect(base_dir) as conn:
        rows = conn.execute(
            """
            SELECT uid, message_id, date_utc, subject, sender, recipients, snippet, is_seen
            FROM _mail_cache
            WHERE account_id=? AND folder=?
            ORDER BY date_utc='', date_utc DESC, uid DESC
            LIMIT ?
            """,
            (account_id, folder, int(limit)),
        ).fetchall()
    return [dict(r) for r in rows]


def cache_count(base_dir: Path, account_id: Optional[str] = None) -> int:
    with _connect(base_dir) as conn:
        if account_id:
            row = conn.execute("SELECT COUNT(*) FROM _mail_cache WHERE account_id=?", (account_id,)).fetchone()
        else:
            row = conn.execute("SELECT COUNT(*) FROM _mail_cache").fetchone()
    return int(row[0]) if row else 0


def clear_cache(base_dir: Path, account_id: Optional[str] = None) -> None:
    with _connect(base_dir) as conn:
        if account_id:
            conn.execute("DELETE FROM _mail_cache WHERE account_id=?", (account_id,))
        else:
            conn.execute("DELETE FROM _mail_cache")
            conn.execute("UPDATE _mail_accounts SET last_refresh_at=''")
    if account_id:
        acc = get_account(base_dir, account_id)
        if acc:
            acc.last_refresh_at = ""
            save_account(base_dir, acc)

def delete_cached_message(base_dir: Path, account_id: str, uid: int) -> None:
    with _connect(base_dir) as conn:
        conn.execute("DELETE FROM _mail_cache WHERE account_id=? AND uid=?", (account_id, uid))

def _ensure_uid(uid) -> int:
    try:
        uid_i = int(uid)
    except Exception:
        uid_i = 0
    if uid_i <= 0:
        raise MailError("Identifiant de message invalide.")
    return uid_i

def _mail_log(msg: str) -> None:
    try:
        p = Path('/tmp/private-browser-mail.log')
        with p.open('a', encoding='utf-8') as f:
            f.write(datetime.now().astimezone().isoformat(timespec='seconds') + ' ' + str(msg) + '\n')
    except Exception:
        pass

def delete_message(account: MailAccount, password: str, uid: int, folder: str = "INBOX") -> None:
    "Delete one message from the server (IMAP \\Deleted + EXPUNGE), on explicit user action."
    _ensure_uid(uid)
    _mail_log(f"delete start account={account.id} uid={uid} folder={folder} host={account.imap_host}")
    imap = _connect_imap(account, password)
    try:
        typ, data = imap.select(folder, readonly=False)
        _mail_log(f"select typ={typ} data={data!r}")
        if typ != "OK":
            raise MailError("Dossier introuvable : %s" % folder)
        # mark deleted
        typ, data = _imap_call(imap, "STORE", str(uid), "+FLAGS", r"(\Deleted)")
        _mail_log(f"store typ={typ} data={data!r}")
        if typ != "OK":
            # retry with FLAGS.SILENT variant
            typ, data = _imap_call(imap, "STORE", str(uid), "+FLAGS.SILENT", r"(\Deleted)")
            _mail_log(f"store-silent typ={typ} data={data!r}")
        if typ != "OK":
            raise MailError("Le serveur n'a pas accepté la suppression de ce message.")
        # Prefer UID EXPUNGE when supported (UIDPLUS, common on Gmail), fallback to EXPUNGE.
        expunged = False
        try:
            caps = b" ".join([c if isinstance(c, bytes) else str(c).encode() for c in (imap.capabilities or [])]).upper()
        except Exception:
            caps = b""
        _mail_log(f"caps has UIDPLUS={b'UIDPLUS' in caps}")
        if b"UIDPLUS" in caps:
            try:
                typ, data = _imap_call(imap, "EXPUNGE", str(uid))
                _mail_log(f"uid-expunge typ={typ} data={data!r}")
                expunged = (typ == "OK")
            except Exception as e:
                _mail_log(f"uid-expunge err={e!r}")
        if not expunged:
            typ, data = _imap_simple(imap, "EXPUNGE")
            _mail_log(f"expunge typ={typ} data={data!r}")
            if typ != "OK":
                raise MailError("Le serveur n'a pas confirmé la suppression (EXPUNGE).")
        _mail_log(f"delete done uid={uid}")
    finally:
        try:
            imap.logout()
        except Exception:
            try:
                imap.shutdown()
            except Exception:
                pass



# --------------------------------------------------------------------------- #
# Passwords: separate file, encrypted values (core/secret_box.py), owner-only permissions (0600)
# --------------------------------------------------------------------------- #

def secrets_path(base_dir: Path) -> Path:
    return base_dir / "profiles" / "default" / "mail_secrets.json"


def _load_secrets(base_dir: Path) -> dict:
    path = secrets_path(base_dir)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def has_secret(base_dir: Path, account_id: str) -> bool:
    return bool(_load_secrets(base_dir).get(account_id))


def get_secret(base_dir: Path, account_id: str) -> str:
    value = _load_secrets(base_dir).get(account_id, "")
    if not isinstance(value, str) or not value:
        return ""
    if secret_box.is_encrypted(value):
        try:
            return secret_box.decrypt(secrets_path(base_dir).parent, value, "mail:" + account_id)
        except secret_box.SecretError as e:
            raise MailError(str(e)) from e
    try:        # enregistré en clair par une version précédente
        save_secret(base_dir, account_id, value)
    except Exception:
        pass
    return value


def save_secret(base_dir: Path, account_id: str, password: str) -> None:
    data = _load_secrets(base_dir)
    path = secrets_path(base_dir)
    if password:
        data[account_id] = password
    else:
        data.pop(account_id, None)
    for key, value in data.items():
        if isinstance(value, str) and value and not secret_box.is_encrypted(value):
            data[key] = secret_box.encrypt(path.parent, value, "mail:" + key)
    secret_box.write_private(path, json.dumps(data, ensure_ascii=False).encode("utf-8"))


# --------------------------------------------------------------------------- #
# Text helpers (headers, dates, snippets)
# --------------------------------------------------------------------------- #

_MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
           "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}


def decode_header_value(value) -> str:
    """Decode an RFC 2047 header into one clean line of text."""
    if not value:
        return ""
    try:
        text = str(email.header.make_header(email.header.decode_header(value)))
    except Exception:
        try:
            chunks = []
            for part, charset in email.header.decode_header(value):
                if isinstance(part, bytes):
                    chunks.append(part.decode(charset or "utf-8", "replace"))
                else:
                    chunks.append(part)
            text = " ".join(chunks)
        except Exception:
            text = str(value)
    return re.sub(r"\s+", " ", text).strip()


def is_valid_address(address: str) -> bool:
    return bool(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", (address or "").strip()))


def sender_label(sender: str) -> str:
    """Display name of a sender, or its address when there is no name."""
    name, address = email.utils.parseaddr(sender or "")
    return (name or address or sender or "(expéditeur inconnu)").strip()


def reply_address(sender: str) -> str:
    return email.utils.parseaddr(sender or "")[1].strip()


def parse_internaldate(value: str) -> Optional[datetime]:
    """Parse an IMAP INTERNALDATE such as ``08-Dec-2026 13:32:00 +0100`` (locale independent)."""
    m = re.search(r"(\d{1,2})-([A-Za-z]{3})-(\d{4}) (\d{2}):(\d{2}):(\d{2}) ([+-])(\d{2})(\d{2})", value or "")
    if not m:
        return None
    month = _MONTHS.get(m.group(2).lower())
    if not month:
        return None
    sign = -1 if m.group(7) == "-" else 1
    delta = timedelta(hours=sign * int(m.group(8)), minutes=sign * int(m.group(9)))
    try:
        return datetime(int(m.group(3)), month, int(m.group(1)),
                        int(m.group(4)), int(m.group(5)), int(m.group(6)), tzinfo=timezone(delta))
    except ValueError:
        return None


def message_date_utc(msg, internaldate: str = "") -> str:
    """Best-effort UTC ISO date of a message: Date header, else INTERNALDATE."""
    dt = None
    try:
        dt = email.utils.parsedate_to_datetime(msg.get("Date", ""))
    except Exception:
        dt = None
    if dt is None and internaldate:
        dt = parse_internaldate(internaldate)
    if dt is None:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def from_iso(value: str) -> Optional[datetime]:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
    except Exception:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def format_date(date_utc: str, now: Optional[datetime] = None) -> str:
    """Short French date for the message list (local time)."""
    dt = from_iso(date_utc)
    if dt is None:
        return ""
    local = dt.astimezone()
    now = (now.astimezone() if now else datetime.now().astimezone())
    if local.date() == now.date():
        return "Aujourd'hui " + local.strftime("%H:%M")
    if local.date() == now.date() - timedelta(days=1):
        return "Hier " + local.strftime("%H:%M")
    if local.year == now.year:
        return local.strftime("%d/%m %H:%M")
    return local.strftime("%d/%m/%Y")


def format_long_date(date_utc: str) -> str:
    dt = from_iso(date_utc)
    if dt is None:
        return ""
    local = dt.astimezone()
    days = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
    months = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet",
              "août", "septembre", "octobre", "novembre", "décembre"]
    return "%s %d %s %d à %s" % (days[local.weekday()], local.day, months[local.month - 1], local.year, local.strftime("%H:%M"))


def ago_text(iso: str, now: Optional[datetime] = None) -> str:
    """French "il y a ..." for an ISO timestamp."""
    dt = from_iso(iso)
    if dt is None:
        return "jamais"
    now = now or datetime.now(timezone.utc)
    secs = max(0, int((now - dt).total_seconds()))
    if secs < 60:
        return "à l'instant"
    mins = secs // 60
    if mins < 60:
        return "il y a %d min" % mins
    hours = mins // 60
    if hours < 24:
        return "il y a %d h" % hours
    return "il y a %d jour%s" % (hours // 24, "s" if hours // 24 > 1 else "")



# --- HTML sanitization (mail bodies are untrusted) ---------------------------------

_HTML_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
              "param", "source", "track", "wbr"}
_HTML_DROP_CONTENT = {"script", "style", "head", "title", "noscript", "template"}
_HTML_BLOCKED_TAGS = {"script", "iframe", "object", "embed", "form", "meta", "base", "link",
                      "applet", "frame", "frameset"}
_HTML_URL_ATTRS = {"href", "src", "action", "formaction", "poster", "background", "longdesc",
                   "data", "xlink:href"}
_HTML_SAFE_HREF = ("http://", "https://", "mailto:", "#")
_HTML_CSS_URL_RE = re.compile(r"url\s*\(([^)]*)\)", re.IGNORECASE)
_HTML_REMOTE_SRC_RE = re.compile(r"^\s*(https?:|//|cid:)", re.IGNORECASE)
# static placeholder (no remote fetch)
_IMG_PLACEHOLDER = ("data:image/svg+xml;utf8,"
    "%3Csvg%20xmlns%3D%27http%3A//www.w3.org/2000/svg%27%20width%3D%27220%27%20height%3D%2772%27%3E"
    "%3Crect%20width%3D%27100%25%27%20height%3D%27100%25%27%20fill%3D%27%23f0ece5%27%20stroke%3D%27%23cbc3b8%27/%3E"
    "%3Ctext%20x%3D%2750%25%27%20y%3D%2750%25%27%20dominant-baseline%3D%27middle%27%20text-anchor%3D%27middle%27%20"
    "font-family%3D%27sans-serif%27%20font-size%3D%2713%27%20fill%3D%27%236a6258%27%3Eimage%20bloqu%C3%A9e%3C/text%3E%3C/svg%3E")


def _html_safe_url(value: str, attr: str) -> str:
    raw = (value or "").strip()
    low = raw.lower()
    if attr in ("src", "poster", "background", "longdesc", "data", "action", "formaction", "xlink:href"):
        if low.startswith(("http://", "https://", "//", "cid:", "data:image/")):
            return raw
        return ""
    if attr == "href":
        if low.startswith(_HTML_SAFE_HREF):
            return raw
        return ""
    return raw


def _html_sanitize_style(value: str, allow_remote_images: bool) -> str:
    css = str(value or "")
    if re.search(r"expression\s*\(|javascript\s*:|@import|behavior\s*:|-moz-binding", css, re.IGNORECASE):
        css = re.sub(r"expression\s*\([^)]*\)", "", css, flags=re.IGNORECASE)
        css = re.sub(r"@import[^;]*;?", "", css, flags=re.IGNORECASE)
    if not allow_remote_images:
        def repl(m):
            inner = m.group(1).strip().strip("\"'").lower()
            if inner.startswith(("http://", "https://", "//", "cid:")):
                return "url('')"
            return m.group(0)
        css = _HTML_CSS_URL_RE.sub(repl, css)
    return css


class _MailHTMLSanitizer(html_mod.parser.HTMLParser):
    def __init__(self, allow_remote_images: bool = False):
        super().__init__(convert_charrefs=False)
        self.allow_remote_images = allow_remote_images
        self.out = []
        self._drop_depth = 0
        self._blocked_remote = 0

    def _esc(self, text: str) -> str:
        return html_mod.escape(text, quote=False)

    def _esc_attr(self, value: str) -> str:
        return html_mod.escape(value, quote=True)

    def handle_starttag(self, tag, attrs):
        self._handle_tag(tag, attrs, False)

    def handle_startendtag(self, tag, attrs):
        self._handle_tag(tag, attrs, True)

    def _handle_tag(self, tag, attrs, self_closing):
        tag = (tag or "").lower()
        if tag in _HTML_DROP_CONTENT:
            if not self_closing:
                self._drop_depth += 1
            return
        if self._drop_depth:
            return
        if tag in _HTML_BLOCKED_TAGS:
            return
        clean = []
        remote_blocked_here = False
        for (name, value) in attrs:
            name = (name or "").lower()
            if not name or name.startswith("on"):
                continue
            if name in ("srcdoc",):
                continue
            if name == "style":
                value = _html_sanitize_style(value or "", self.allow_remote_images)
                if value.strip():
                    clean.append((name, value))
                continue
            if name in _HTML_URL_ATTRS:
                value = _html_safe_url(value or "", name)
                if not value:
                    continue
                if not self.allow_remote_images and name in ("src", "poster", "background", "data", "xlink:href"):
                    if _HTML_REMOTE_SRC_RE.match(value) and not str(value).lower().startswith("data:image/"):
                        if tag == "img" and name == "src":
                            remote_blocked_here = True
                            self._blocked_remote += 1
                            clean.append(("data-blocked-src", value))
                            clean.append(("alt", (dict(attrs).get("alt") or "[image distante bloquée]")))
                            continue
                        if tag in ("source", "video", "audio", "input"):
                            self._blocked_remote += 1
                            continue
                        if name != "href":
                            self._blocked_remote += 1
                            continue
                if str(value).lower().startswith(("javascript:", "vbscript:")):
                    continue
                clean.append((name, value))
                continue
            clean.append((name, value if value is not None else ""))

        if tag == "img" and remote_blocked_here:
            clean = [(k, v) for (k, v) in clean if k.lower() not in ("src", "srcset")]
            clean.append(("src", _IMG_PLACEHOLDER))
            clean.append(("style", "max-width:100%;height:auto;border:1px dashed #cbc3b8;border-radius:6px"))
        if tag == "a":
            names = {k for k, _ in clean}
            if "target" not in names:
                clean.append(("target", "_blank"))
            clean.append(("rel", "noopener noreferrer nofollow"))
        if not self.allow_remote_images and tag in ("img", "source"):
            clean = [(k, v) for (k, v) in clean if k.lower() != "srcset"]

        attr_text = "".join(' %s="%s"' % (name, self._esc_attr(str(value))) for name, value in clean)
        if self_closing or tag in _HTML_VOID:
            self.out.append("<%s%s>" % (tag, attr_text))
        else:
            self.out.append("<%s%s>" % (tag, attr_text))

    def handle_endtag(self, tag):
        tag = (tag or "").lower()
        if tag in _HTML_DROP_CONTENT:
            if self._drop_depth:
                self._drop_depth -= 1
            return
        if self._drop_depth or tag in _HTML_BLOCKED_TAGS or tag in _HTML_VOID:
            return
        self.out.append("</%s>" % tag)

    def handle_data(self, data):
        if self._drop_depth:
            return
        self.out.append(self._esc(data))

    def handle_entityref(self, name):
        if self._drop_depth:
            return
        self.out.append("&%s;" % name)

    def handle_charref(self, name):
        if self._drop_depth:
            return
        self.out.append("&#%s;" % name)

    def handle_comment(self, data):
        return

    def handle_decl(self, decl):
        return

    def handle_pi(self, data):
        return


def sanitize_mail_html(markup: str, allow_remote_images: bool = False) -> Tuple[str, int]:
    """Return (safe_html, blocked_remote_count). Scripts/remote loads are removed by default."""
    parser = _MailHTMLSanitizer(allow_remote_images=allow_remote_images)
    try:
        parser.feed(markup or "")
        parser.close()
    except Exception:
        return "<pre style='white-space:pre-wrap'>" + html_mod.escape(markup or "") + "</pre>", 0
    body = "".join(parser.out).strip()
    if not body:
        body = "<p class='note'>(message vide)</p>"
    html_out = (
        "<div class='mail-html'>"
        "<style>.mail-html{font:14px/1.55 sans-serif;color:#1f1f1f;word-break:break-word;overflow-wrap:anywhere}"
        ".mail-html img{max-width:100%;height:auto}.mail-html table{max-width:100%}"
        ".mail-html pre{white-space:pre-wrap}.mail-html blockquote{margin:0 0 0 10px;padding-left:10px;border-left:3px solid #d8d1c8;color:#555}"
        "</style>" + body + "</div>"
    )
    return html_out, parser._blocked_remote

def html_to_text(markup: str) -> str:
    """Very small HTML -> text conversion (no remote content is ever loaded)."""
    s = markup or ""
    s = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", " ", s)
    s = re.sub(r"(?is)<!--.*?-->", " ", s)
    s = re.sub(r"(?i)<br\s*/?>", "\n", s)
    s = re.sub(r"(?i)</\s*(p|div|tr|li|h[1-6]|blockquote|table|section|article)\s*>", "\n", s)
    s = re.sub(r"(?s)<[^>]+>", " ", s)
    s = html_mod.unescape(s)
    s = s.replace("\xa0", " ")
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r" *\n *", "\n", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def make_snippet(text: str, max_lines: int = SNIPPET_LINES, line_chars: int = SNIPPET_LINE_CHARS) -> str:
    """First non-empty lines of a body (signature and quoting are cut off)."""
    lines: List[str] = []
    for raw in (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = raw.strip()
        if not line:
            continue
        if line == "--":          # signature separator
            break
        if len(lines) >= max_lines:
            break
        if len(line) > line_chars:
            line = line[:line_chars].rstrip() + "…"
        lines.append(line)
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Message parsing helpers
# --------------------------------------------------------------------------- #

def _part_text(part) -> str:
    try:
        payload = part.get_payload(decode=True)
    except Exception:
        try:
            payload = part.get_payload(decode=False)
            payload = payload.encode("utf-8", "replace") if isinstance(payload, str) else payload
        except Exception:
            payload = None
    if not payload:
        return ""
    charset = None
    try:
        charset = part.get_content_charset()
    except Exception:
        charset = None
    for cs in (charset, "utf-8", "latin-1"):
        if not cs:
            continue
        try:
            text = payload.decode(cs, "replace")
            break
        except (LookupError, TypeError):
            continue
    else:
        text = payload.decode("utf-8", "replace")
    # Messages come from the wire with CRLF line endings.
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _is_attachment(part) -> bool:
    try:
        return "attachment" in (part.get("Content-Disposition") or "").lower()
    except Exception:
        return False


def body_texts(msg) -> Tuple[str, str]:
    """Return (plain text, html text) found in a message (possibly truncated)."""
    plain, markup = "", ""
    try:
        parts = list(msg.walk())
    except Exception:
        parts = [msg]
    for part in parts:
        try:
            if part.is_multipart() or _is_attachment(part):
                continue
            ctype = part.get_content_type()
        except Exception:
            continue
        if ctype == "text/plain" and not plain:
            plain = _part_text(part)
        elif ctype == "text/html" and not markup:
            markup = _part_text(part)
    return plain, markup


def message_summary(msg, internaldate: str = "", seen: bool = False) -> dict:
    """Light data of a message: exactly what is allowed in the local cache."""
    plain, markup = body_texts(msg)
    text = plain if plain.strip() else html_to_text(markup)
    sender = decode_header_value(msg.get("From", ""))[:300]
    recipients = ", ".join(
        x for x in (decode_header_value(msg.get("To", "")), decode_header_value(msg.get("Cc", ""))) if x
    )[:500]
    return {
        "message_id": (msg.get("Message-ID") or "").strip()[:200],
        "date_utc": message_date_utc(msg, internaldate),
        "subject": decode_header_value(msg.get("Subject", ""))[:300],
        "sender": sender,
        "recipients": recipients,
        "snippet": make_snippet(text),
        "is_seen": 1 if seen else 0,
    }


def full_message_from_bytes(raw: bytes) -> dict:
    """Everything needed to display a whole message, as plain text."""
    msg = email.message_from_bytes(raw or b"")
    plain, markup = body_texts(msg)
    attachments: List[str] = []
    try:
        for part in msg.walk():
            if part.is_multipart():
                continue
            filename = part.get_filename()
            ctype = part.get_content_type()
            if filename or (ctype not in ("text/plain", "text/html") and not ctype.startswith("multipart/")):
                attachments.append(filename or ctype)
    except Exception:
        pass
    summary = message_summary(msg)
    return {
        **summary,
        "plain": plain,
        "html": markup,
        "text": plain if plain.strip() else html_to_text(markup),
        "attachments": attachments,
    }


# --------------------------------------------------------------------------- #
# Network errors -> user friendly messages
# --------------------------------------------------------------------------- #

def _net_reason(exc: BaseException) -> str:
    text = str(exc) or exc.__class__.__name__
    if isinstance(exc, (socket.timeout, TimeoutError)) or "timed out" in text.lower() or "timeout" in text.lower():
        return "délai dépassé (%d s). Vérifiez votre connexion ou le pare-feu." % NET_TIMEOUT
    if isinstance(exc, socket.gaierror):
        return "serveur introuvable (vérifiez le nom du serveur et votre connexion Internet)."
    if isinstance(exc, ssl.SSLError) or "ssl" in text.lower() or "certificate" in text.lower():
        return "connexion chiffrée refusée : " + text[:160]
    if isinstance(exc, ConnectionRefusedError):
        return "connexion refusée (vérifiez le port et le pare-feu)."
    return text[:200]


def _auth_error(exc: BaseException, proto: str) -> str:
    text = (str(exc) or exc.__class__.__name__)
    low = text.lower()
    if any(k in low for k in ("auth", "credential", "login", "password", "authenticationfailed")):
        return ("Authentification %s refusée : vérifiez l'utilisateur et le mot de passe. "
                "Gmail/Yahoo exigent souvent un « mot de passe d'application ».\n(%s)" % (proto, text[:160]))
    if "timeout" in low or "timed out" in low:
        return "Délai dépassé pendant la connexion %s." % proto
    return "Erreur %s : %s" % (proto, text[:200])


def _safe_logout(imap) -> None:
    try:
        imap.logout()
    except Exception:
        try:
            imap.shutdown()
        except Exception:
            pass


def _safe_quit(smtp) -> None:
    try:
        smtp.quit()
    except Exception:
        pass


# --------------------------------------------------------------------------- #
# IMAP
# --------------------------------------------------------------------------- #

_LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")


def _refuse_cleartext(host: str, security: str, proto: str) -> None:
    """Le mode « aucun chiffrement » enverrait le mot de passe en clair sur le réseau.

    Il reste permis uniquement vers la machine elle-même (passerelles locales type Proton Bridge).
    """
    if security == "none" and (host or "").strip().lower() not in _LOCAL_HOSTS:
        raise MailError(
            "%s sans chiffrement refusé : le mot de passe circulerait en clair. "
            "Choisissez SSL/TLS ou STARTTLS dans la configuration du compte." % proto)


def _connect_imap(account: MailAccount, password: str):
    host = (account.imap_host or "").strip()
    if not host:
        raise MailError("Serveur IMAP non renseigné.")
    security = (account.imap_security or "ssl").lower()
    port = int(account.imap_port or (993 if security == "ssl" else 143))
    _refuse_cleartext(host, security, "IMAP")
    ctx = ssl.create_default_context()
    try:
        if security == "ssl":
            imap = imaplib.IMAP4_SSL(host, port, ssl_context=ctx, timeout=NET_TIMEOUT)
        elif security in ("starttls", "none"):
            imap = imaplib.IMAP4(host, port, timeout=NET_TIMEOUT)
            if security == "starttls":
                imap.starttls(ctx)
        else:
            raise MailError("Mode de sécurité IMAP inconnu : %s" % security)
    except MailError:
        raise
    except (OSError, imaplib.IMAP4.error) as exc:
        raise MailError("Connexion IMAP impossible à %s:%s — %s" % (host, port, _net_reason(exc))) from exc
    try:
        imap.login(account.login, password or "")
    except (OSError, imaplib.IMAP4.error) as exc:
        _safe_logout(imap)
        raise MailError(_auth_error(exc, "IMAP")) from exc
    return imap


def _untagged_int(imap, key: str) -> Optional[int]:
    """Read a numeric untagged response such as [UIDNEXT 123] (tolerant to imaplib shapes)."""
    try:
        res = imap.response(key)
    except Exception:
        return None
    if not res:
        return None
    stack = list(res)
    while stack:
        el = stack.pop(0)
        if isinstance(el, (bytes, bytearray)):
            m = re.search(rb"(\d+)", el)
            if m:
                return int(m.group(1))
        elif isinstance(el, str):
            m = re.search(r"(\d+)", el)
            if m:
                return int(m.group(1))
        elif isinstance(el, (list, tuple)):
            stack = list(el) + stack
    return None


def _parse_search(data) -> List[int]:
    uids: List[int] = []
    for item in data or []:
        if not item:
            continue
        if isinstance(item, (bytes, bytearray)):
            item = item.decode("ascii", "replace")
        for tok in re.findall(r"\d+", str(item)):
            uids.append(int(tok))
    return uids


def _recent_uids(imap, limit: int) -> List[int]:
    """UIDs of the newest `limit` messages (one small SEARCH when possible)."""
    uidnext = _untagged_int(imap, "UIDNEXT")
    if uidnext and uidnext > 1:
        start = max(1, uidnext - limit * 2)
        typ, data = imap.uid("SEARCH", None, "UID", "%d:*" % start)
        uids = sorted(set(_parse_search(data)))
        if typ == "OK" and len(uids) >= limit:
            return uids[-limit:]
    typ, data = imap.uid("SEARCH", None, "ALL")
    if typ != "OK":
        raise MailError("Recherche des messages impossible sur le serveur.")
    return sorted(set(_parse_search(data)))[-limit:]


_LITERAL_RE = re.compile(rb"BODY\[(HEADER\.FIELDS[^\]]*|TEXT)\](?:<\d+>)? \{(\d+)\}\s*$")
_UID_RE = re.compile(rb"\bUID (\d+)")
_INTERNALDATE_RE = re.compile(rb'INTERNALDATE "([^"]+)"')
_FLAGS_RE = re.compile(rb"FLAGS \(([^)]*)\)")
_SIZE_RE = re.compile(rb"RFC822\.SIZE (\d+)")
_STRUCTURE_POS_RE = re.compile(rb"BODYSTRUCTURE \(")


def _iter_bytes(data) -> Iterator[bytes]:
    """All bytes pieces of a FETCH response, in wire order (imaplib splits each
    literal into its own (prefix, literal) tuple, so one message spans several items)."""
    for item in data or []:
        if isinstance(item, (tuple, list)):
            for el in item:
                if isinstance(el, (bytes, bytearray)):
                    yield bytes(el)
        elif isinstance(item, (bytes, bytearray)):
            yield bytes(item)


_NEW_MESSAGE_RE = re.compile(rb"\d+ \(UID (\d+)")


def _parse_light_items(data) -> Iterator[dict]:
    """Split one light FETCH response into one record per message."""
    out: Optional[dict] = None
    pending = None
    for el in _iter_bytes(data):
        if pending is not None:
            out[pending] = el
            pending = None
            continue
        m = _NEW_MESSAGE_RE.match(el)
        if m:
            if out is not None:
                yield out
            out = {"uid": int(m.group(1)), "header": None, "text": None, "internaldate": "", "seen": False}
        if out is None:
            continue
        m = _INTERNALDATE_RE.search(el)
        if m:
            out["internaldate"] = m.group(1).decode("ascii", "replace")
        m = _FLAGS_RE.search(el)
        if m:
            out["seen"] = b"\\seen" in m.group(1).lower()
        m = _LITERAL_RE.search(el)
        if m:
            pending = "header" if m.group(1).startswith(b"HEADER.FIELDS") else "text"
    if out is not None:
        yield out


_HEADER_FIELDS = "(DATE FROM TO CC SUBJECT MESSAGE-ID CONTENT-TYPE CONTENT-TRANSFER-ENCODING)"
_LIGHT_ITEMS = "(UID FLAGS INTERNALDATE BODY.PEEK[HEADER.FIELDS %s] BODY.PEEK[TEXT]<0.%d>)" % (_HEADER_FIELDS, TEXT_PREFIX_BYTES)


def _imap_call(imap, *args):
    try:
        return imap.uid(*args)
    except imaplib.IMAP4.abort as exc:
        raise MailError("Connexion IMAP perdue — " + _net_reason(exc)) from exc
    except imaplib.IMAP4.error as exc:
        raise MailError("Erreur IMAP : " + str(exc)[:200]) from exc
    except (OSError, EOFError) as exc:
        raise MailError("Connexion IMAP interrompue — " + _net_reason(exc)) from exc

def _imap_simple(imap, cmd, *args):
    # Non-UID command (e.g. EXPUNGE) with friendly errors.
    try:
        fn = getattr(imap, cmd.lower())
        return fn(*args)
    except imaplib.IMAP4.abort as exc:
        raise MailError("Connexion IMAP perdue — " + _net_reason(exc)) from exc
    except imaplib.IMAP4.error as exc:
        raise MailError("Erreur IMAP : " + str(exc)[:200]) from exc
    except (OSError, EOFError) as exc:
        raise MailError("Connexion IMAP interrompue — " + _net_reason(exc)) from exc


def _message_from_light(header: bytes, text: bytes):
    """Rebuild a (possibly truncated) message from fetched header fields + body prefix."""
    head = (header or b"").rstrip(b"\r\n")
    raw = head + b"\r\n\r\n" + (text or b"")
    try:
        return email.message_from_bytes(raw)
    except Exception:
        return None


def list_folders(account: MailAccount, password: str) -> list:
    """List selectable IMAP folders. On-demand only (called by explicit refresh/open)."""
    imap = _connect_imap(account, password)
    try:
        typ, data = imap.list()
        if typ != "OK":
            return ["INBOX"]
        out = []
        for item in (data or []):
            if not item:
                continue
            raw = item if isinstance(item, bytes) else str(item).encode("utf-8", "ignore")
            m = re.search(rb'"([^"]*)"\s*$', raw)
            if m:
                name = m.group(1).decode("utf-8", "replace")
            else:
                parts = raw.rsplit(b" ", 1)
                name = parts[-1].strip(b'"').decode("utf-8", "replace") if parts else ""
            if name and name.upper() != "[GMAIL]":
                if b"\\Noselect" in raw or b"\\NoSelect" in raw:
                    continue
                out.append(name)
        if "INBOX" in out:
            out.remove("INBOX")
        out.insert(0, "INBOX")
        seen = set(); uniq = []
        for n in out:
            k = n.lower()
            if k in seen:
                continue
            seen.add(k); uniq.append(n)
        return uniq or ["INBOX"]
    finally:
        _safe_logout(imap)


def _register_mail_contacts(base_dir: Path, msg) -> None:
    # Best-effort: feed unified contacts (mail + agenda + nostr).
    try:
        from core.storage import upsert_contact_email
        from_addr = email.utils.parseaddr(str(msg.get('From') or ''))
        if from_addr[1]:
            upsert_contact_email(base_dir, from_addr[1], display_name=from_addr[0], source='mail')
        for hdr in ('To', 'Cc'):
            raw = msg.get_all(hdr, [])
            if not raw:
                continue
            for _name, addr in email.utils.getaddresses([str(x) for x in raw]):
                if addr:
                    upsert_contact_email(base_dir, addr, display_name=_name, source='mail')
    except Exception:
        pass


def fetch_recent(base_dir: Path, account: MailAccount, password: str,
                 folder: str = "INBOX", limit: int = CACHE_LIMIT) -> dict:
    """Download light data for the newest messages and refresh the local cache.

    Returns {"fetched": n, "in_mailbox": m}.  Nothing else is kept on disk.
    """
    imap = _connect_imap(account, password)
    try:
        typ, _count = imap.select(folder, readonly=True)   # EXAMINE: never marks mail as read
        if typ != "OK":
            raise MailError("Dossier introuvable : %s" % folder)
        in_mailbox = 0
        try:
            in_mailbox = int((_count or [b"0"])[0])
        except Exception:
            in_mailbox = 0
        uidvalidity = _untagged_int(imap, "UIDVALIDITY") or 0
        uids = _recent_uids(imap, limit)
        summaries: List[Tuple[int, dict]] = []
        for i in range(0, len(uids), 50):
            chunk = uids[i:i + 50]
            typ, data = _imap_call(imap, "FETCH", ",".join(str(u) for u in chunk), _LIGHT_ITEMS)
            if typ != "OK":
                raise MailError("Lecture des messages refusée par le serveur IMAP.")
            for piece in _parse_light_items(data):
                if piece["uid"] is None or piece["header"] is None:
                    continue
                msg = _message_from_light(piece["header"], piece["text"] or b"")
                if msg is None:
                    continue
                _register_mail_contacts(base_dir, msg)
                summaries.append((piece["uid"], message_summary(msg, piece["internaldate"], piece["seen"])))
    finally:
        _safe_logout(imap)

    now = _now_iso()
    with _connect(base_dir) as conn:
        if uidvalidity:
            conn.execute("DELETE FROM _mail_cache WHERE account_id=? AND folder=? AND uidvalidity<>?",
                         (account.id, folder, uidvalidity))
        for uid, s in summaries:
            conn.execute(
                """
                INSERT OR REPLACE INTO _mail_cache
                    (account_id, folder, uid, uidvalidity, message_id, date_utc, subject, sender,
                     recipients, snippet, is_seen, fetched_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (account.id, folder, uid, uidvalidity, s["message_id"], s["date_utc"], s["subject"],
                 s["sender"], s["recipients"], s["snippet"], s["is_seen"], now),
            )
        conn.execute(
            """
            DELETE FROM _mail_cache
            WHERE account_id=? AND folder=? AND uid NOT IN (
                SELECT uid FROM _mail_cache WHERE account_id=? AND folder=?
                ORDER BY uid DESC LIMIT ?
            )
            """,
            (account.id, folder, account.id, folder, int(limit)),
        )
    account.last_refresh_at = now
    save_account(base_dir, account)
    return {"fetched": len(summaries), "in_mailbox": in_mailbox}


# --- BODYSTRUCTURE parsing (to fetch only the text parts, never attachments) --- #

def _flatten_bytes(data) -> bytes:
    """Join a FETCH response into one bytes string; literals become quoted strings."""
    parts: List[bytes] = []
    expect_literal = False
    for el in _iter_bytes(data):
        if expect_literal:
            quoted = el.replace(b"\\", b"\\\\").replace(b'"', b'\\"')
            parts.append(b'"' + quoted + b'"')
            expect_literal = False
            continue
        m = re.search(rb"\{(\d+)\}\s*$", el)
        if m:
            el = el[:m.start()]
            expect_literal = True
        parts.append(el)
    return b"".join(parts)


def parse_sexp(data: bytes, pos: int = 0):
    """Parse one IMAP parenthesised list into nested lists (bytes / int / None)."""
    n = len(data)
    while pos < n and data[pos:pos + 1] in b" \r\n\t":
        pos += 1
    if pos >= n or data[pos:pos + 1] != b"(":
        return None, pos
    pos += 1
    out: list = []
    while True:
        while pos < n and data[pos:pos + 1] in b" \r\n\t":
            pos += 1
        if pos >= n:
            break
        c = data[pos:pos + 1]
        if c == b")":
            pos += 1
            break
        if c == b"(":
            child, pos = parse_sexp(data, pos)
            out.append(child)
            continue
        if c == b'"':
            pos += 1
            buf = bytearray()
            while pos < n:
                ch = data[pos:pos + 1]
                if ch == b"\\" and pos + 1 < n:
                    buf += data[pos + 1:pos + 2]
                    pos += 2
                    continue
                if ch == b'"':
                    pos += 1
                    break
                buf += ch
                pos += 1
            out.append(bytes(buf))
            continue
        start = pos
        while pos < n and data[pos:pos + 1] not in b' ()"':
            pos += 1
        tok = data[start:pos]
        if tok.isdigit():
            out.append(int(tok))
        elif tok.upper() == b"NIL":
            out.append(None)
        else:
            out.append(tok)
    return out, pos


def _as_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (bytes, bytearray)):
        return bytes(value).decode("utf-8", "replace")
    return str(value)


def _disposition(node) -> Tuple[str, list]:
    """(disposition, params) of a leaf body part, located wherever it sits in the extension data."""
    for el in node[6:]:
        if isinstance(el, (list, tuple)) and el and _as_text(el[0]).lower() in ("attachment", "inline"):
            params = el[1] if len(el) > 1 and isinstance(el[1], (list, tuple)) else []
            return _as_text(el[0]).lower(), params
    return "", []


def _param(params, key: str) -> str:
    if not isinstance(params, (list, tuple)):
        return ""
    for i in range(0, len(params) - 1, 2):
        if _as_text(params[i]).upper() == key:
            return _as_text(params[i + 1])
    return ""


def _walk_structure(node, prefix: str = "") -> Iterator[dict]:
    """Yield {"part": "1.2", "type": "text", "subtype": "plain", "node": [...]} for every leaf part."""
    if not isinstance(node, (list, tuple)) or not node:
        return
    if isinstance(node[0], (list, tuple)):
        # multipart: child parts come first, then the subtype and parameters
        index = 0
        for el in node:
            if not isinstance(el, (list, tuple)):
                break
            index += 1
            yield from _walk_structure(el, ("%s.%d" % (prefix, index)) if prefix else str(index))
        return
    if len(node) < 2:
        return
    part = dict(part=prefix, type=_as_text(node[0]).lower(), subtype=_as_text(node[1]).lower(), node=node)
    yield part
    if part["type"] == "message" and part["subtype"] == "rfc822" and len(node) > 8 and isinstance(node[8], (list, tuple)):
        inner = node[8]
        if isinstance(inner[0], (list, tuple)):
            yield from _walk_structure(inner, prefix)
        else:
            yield from _walk_structure([inner], prefix)


def structure_parts(data) -> List[dict]:
    """Leaf parts of the BODYSTRUCTURE found in a FETCH response."""
    flat = _flatten_bytes(data)
    m = _STRUCTURE_POS_RE.search(flat)
    if not m:
        return []
    tree, _end = parse_sexp(flat, m.end() - 1)
    if tree:
        # A non-multipart message has a single body: its part number is "1".
        return list(_walk_structure(tree if isinstance(tree[0], (list, tuple)) else [tree]))
    return []


def _literal_after_marker(data) -> Optional[bytes]:
    """First literal of a FETCH response (used for single-item fetches)."""
    expect = False
    for el in _iter_bytes(data):
        if expect:
            return el
        expect = bool(re.search(rb"\{\d+\}\s*$", el))
    return None


def _decode_part_payload(raw: bytes, node: list) -> str:
    """Decode a raw BODY.PEEK[section] payload using BODYSTRUCTURE metadata."""
    charset = _param(node[2] if len(node) > 2 else None, "CHARSET") or "utf-8"
    encoding = _as_text(node[5] if len(node) > 5 else "7bit").lower()
    data = raw or b""
    if encoding == "base64":
        import base64
        try:
            data = base64.b64decode(data, validate=False)
        except Exception:
            try:
                data = base64.b64decode(data + b"===")
            except Exception:
                pass
    elif encoding == "quoted-printable":
        import quopri
        try:
            data = quopri.decodestring(data)
        except Exception:
            pass
    for enc in (charset, "utf-8", "latin-1"):
        try:
            return data.decode(enc, "replace" if enc == "latin-1" else "strict")
        except Exception:
            continue
    return data.decode("utf-8", "replace")


def looks_like_html(text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return False
    low = t.lower()
    hits = sum(1 for tag in ("<html", "<body", "<div", "<p", "<table", "<br", "<img", "<a ", "<span",
                             "<h1", "<h2", "<h3", "<ul", "<li", "<style", "<!doctype", "<meta", "<font") if tag in low)
    return hits >= 2 or low.startswith("<!doctype") or low.startswith("<html") or (low.startswith("<") and hits >= 1)


def _text_parts_to_fetch(parts: List[dict]) -> List[str]:
    """Part numbers of the best text/plain and text/html bodies (max 2 fetches)."""
    plain = next((p["part"] for p in parts if p["type"] == "text" and p["subtype"] == "plain"), None)
    markup = next((p["part"] for p in parts if p["type"] == "text" and p["subtype"] == "html"), None)
    return [p for p in (plain, markup) if p]


def _attachment_names(parts: List[dict]) -> List[str]:
    names: List[str] = []
    for p in parts:
        if p["type"] == "text" and p["subtype"] in ("plain", "html"):
            disp, _dparams = _disposition(p["node"])
            if disp != "attachment":
                continue
        if p["type"] in ("multipart",) or (p["type"] == "message" and p["subtype"] == "rfc822"):
            continue
        disp, dparams = _disposition(p["node"])
        params = p["node"][2] if len(p["node"]) > 2 else None
        name = _param(dparams, "FILENAME") or _param(params, "NAME")
        names.append(name or ("%s/%s" % (p["type"], p["subtype"])))
    return names


def fetch_full(account: MailAccount, password: str, uid: int, folder: str = "INBOX") -> dict:
    """Download the text of one message on demand (attachments are listed, not downloaded)."""
    imap = _connect_imap(account, password)
    try:
        typ, _ = imap.select(folder, readonly=True)
        if typ != "OK":
            raise MailError("Dossier introuvable : %s" % folder)
        typ, data = _imap_call(imap, "FETCH", str(uid), "(BODYSTRUCTURE RFC822.SIZE)")
        if typ != "OK" or not data or data == [None]:
            raise MailError("Message introuvable sur le serveur (il a peut-être été supprimé ou déplacé).")
        size = 0
        for item in data:
            if isinstance(item, (tuple, list)):
                for el in item:
                    if isinstance(el, (bytes, bytearray)):
                        m = _SIZE_RE.search(el)
                        if m:
                            size = int(m.group(1))
        try:
            parts = structure_parts(data)
            wanted = _text_parts_to_fetch(parts)
        except MailError:
            raise
        except Exception:
            parts, wanted = [], []
        result: Optional[dict] = None
        if wanted:
            plain, markup = "", ""
            for number in wanted:
                typ, chunk = _imap_call(imap, "FETCH", str(uid), "(BODY.PEEK[%s])" % number)
                if typ != "OK":
                    raise MailError("Lecture du message refusée par le serveur IMAP.")
                raw = _literal_after_marker(chunk) or b""
                # Find matching BODYSTRUCTURE node for proper decoding.
                node = None
                for p in parts:
                    if p.get("part") == number:
                        node = p.get("node")
                        break
                if node:
                    text = _decode_part_payload(raw, node)
                else:
                    # Fallback: try to parse as MIME message, else decode as utf-8.
                    try:
                        part = email.message_from_bytes(raw)
                        if part.get_content_maintype() != "multipart" and (part.get_content_type().startswith("text/") or not part.get("Content-Type")):
                            text = _part_text(part)
                        else:
                            text = raw.decode("utf-8", "replace")
                    except Exception:
                        text = raw.decode("utf-8", "replace")
                # Decide destination by structure type; fall back to content heuristic.
                is_html = False
                if node:
                    is_html = _as_text(node[1] if len(node) > 1 else "").lower() == "html"
                if not node:
                    is_html = looks_like_html(text)
                if is_html:
                    markup = text
                else:
                    # Some servers mislabel; detect obvious HTML.
                    if looks_like_html(text) and not plain.strip():
                        markup = text
                    else:
                        plain = text
            result = full_message_from_bytes(b"")  # metadata defaults
            result.update({
                "plain": plain,
                "html": markup,
                "text": plain if plain.strip() else html_to_text(markup),
                "attachments": _attachment_names(parts),
            })
        if result is None:
            # No text part identified: fall back to the whole message.
            typ, chunk = _imap_call(imap, "FETCH", str(uid), "(BODY.PEEK[])")
            if typ != "OK":
                raise MailError("Lecture du message refusée par le serveur IMAP.")
            raw = _literal_after_marker(chunk)
            if raw is None:
                raise MailError("Message introuvable sur le serveur (il a peut-être été supprimé ou déplacé).")
            result = full_message_from_bytes(raw)
        # Always use the real headers for the displayed metadata.
        typ, chunk = _imap_call(imap, "FETCH", str(uid), "(BODY.PEEK[HEADER.FIELDS %s])" % _HEADER_FIELDS)
        if typ == "OK":
            raw = _literal_after_marker(chunk)
            if raw:
                head = email.message_from_bytes(raw.rstrip(b"\r\n") + b"\r\n\r\n")
                result.update(message_summary(head))
        result["size"] = size
        return result
    finally:
        _safe_logout(imap)


def _part_matches(part, subtype: str) -> bool:
    try:
        return part.get_content_type() == "text/" + subtype
    except Exception:
        return False


# --------------------------------------------------------------------------- #
# SMTP
# --------------------------------------------------------------------------- #

def normalize_addresses(value: str) -> List[Tuple[str, str]]:
    """Parse a "To/Cc" field into [(display name, address)], rejecting anything malformed."""
    text = (value or "").replace("\r", " ").replace("\n", " ")
    out: List[Tuple[str, str]] = []
    for name, addr in email.utils.getaddresses([text]):
        addr = addr.strip()
        if not addr:
            continue
        if not is_valid_address(addr):
            raise MailError("Adresse invalide : %s" % addr)
        out.append((name.strip(), addr))
    return out


def build_message(account: MailAccount, to: str, cc: str, subject: str, body: str) -> email.message.EmailMessage:
    recipients = normalize_addresses(to)
    copies = normalize_addresses(cc)
    if not recipients:
        raise MailError("Aucun destinataire : renseignez le champ « À ».")
    for label, value in (("Sujet", subject), ("Nom expéditeur", account.name), ("Adresse e-mail", account.email)):
        if "\r" in value or "\n" in value:
            raise MailError("%s : caractère de fin de ligne interdit." % label)
    if not is_valid_address(account.email):
        raise MailError("Adresse de l'expéditeur invalide : %s" % (account.email or "(vide)"))
    msg = email.message.EmailMessage()
    msg["From"] = email.utils.formataddr((account.name or "", account.email.strip()))
    msg["To"] = ", ".join(email.utils.formataddr(p) for p in recipients)
    if copies:
        msg["Cc"] = ", ".join(email.utils.formataddr(p) for p in copies)
    msg["Subject"] = subject or "(sans objet)"
    msg["Date"] = email.utils.formatdate(localtime=True)
    msg["Message-ID"] = email.utils.make_msgid(domain=(account.email.split("@")[-1] if "@" in account.email else "private-browser.local"))
    msg.set_content(body or "", charset="utf-8")
    return msg


def _connect_smtp(account: MailAccount, password: str):
    host = (account.smtp_host or "").strip()
    if not host:
        raise MailError("Serveur SMTP non renseigné.")
    security = (account.smtp_security or "starttls").lower()
    port = int(account.smtp_port or (465 if security == "ssl" else 587))
    _refuse_cleartext(host, security, "SMTP")
    ctx = ssl.create_default_context()
    smtp = None
    try:
        if security == "ssl":
            smtp = smtplib.SMTP_SSL(host, port, context=ctx, timeout=NET_TIMEOUT)
        elif security in ("starttls", "none"):
            smtp = smtplib.SMTP(host, port, timeout=NET_TIMEOUT)
            if security == "starttls":
                smtp.starttls(context=ctx)
        else:
            raise MailError("Mode de sécurité SMTP inconnu : %s" % security)
        smtp.ehlo()
        smtp.login(account.login, password or "")
        return smtp
    except MailError:
        if smtp is not None:
            _safe_quit(smtp)
        raise
    except smtplib.SMTPAuthenticationError as exc:
        if smtp is not None:
            _safe_quit(smtp)
        raise MailError(_auth_error("authentication failed (%s)" % getattr(exc, "smtp_code", "?"), "SMTP")) from exc
    except smtplib.SMTPException as exc:
        if smtp is not None:
            _safe_quit(smtp)
        raise MailError("Connexion SMTP refusée par %s:%s — %s" % (host, port, str(exc)[:160])) from exc
    except OSError as exc:
        if smtp is not None:
            _safe_quit(smtp)
        raise MailError("Connexion SMTP impossible à %s:%s — %s" % (host, port, _net_reason(exc))) from exc


def send_mail(account: MailAccount, password: str, to: str, cc: str, subject: str, body: str) -> None:
    """Send one message.  The server connection lasts only for this call."""
    if not password:
        raise MailError("Mot de passe absent pour ce compte. Modifiez le compte pour l'ajouter.")
    msg = build_message(account, to, cc, subject, body)
    smtp = _connect_smtp(account, password)
    try:
        smtp.send_message(msg)
    except smtplib.SMTPRecipientsRefused as exc:
        raise MailError("Destinataires refusés par le serveur : %s" % ", ".join(exc.recipients.keys())) from exc
    except smtplib.SMTPSenderRefused as exc:
        raise MailError("Envoi refusé (expéditeur non autorisé) : %s" % str(exc)[:160]) from exc
    except smtplib.SMTPResponseException as exc:
        raise MailError("Envoi refusé par le serveur SMTP (%s) : %s" % (getattr(exc, "smtp_code", "?"), str(exc)[:160])) from exc
    except smtplib.SMTPException as exc:
        raise MailError("Erreur pendant l'envoi : %s" % str(exc)[:160]) from exc
    except OSError as exc:
        raise MailError("Connexion interrompue pendant l'envoi — " + _net_reason(exc)) from exc
    finally:
        _safe_quit(smtp)


def test_connection(account: MailAccount, password: str) -> List[Tuple[str, bool, str]]:
    """[("IMAP", ok, detail), ("SMTP", ok, detail)] — one login on each server, nothing else."""
    results: List[Tuple[str, bool, str]] = []
    if password is None:
        raise MailError("Mot de passe requis.")
    try:
        imap = _connect_imap(account, password)
        try:
            typ, count = imap.select("INBOX", readonly=True)
            total = ""
            try:
                total = " — %s message(s) dans la boîte" % int((count or [b"0"])[0])
            except Exception:
                total = ""
            results.append(("IMAP", typ == "OK", "Connexion et identifiant acceptés" + total))
        finally:
            _safe_logout(imap)
    except MailError as exc:
        results.append(("IMAP", False, str(exc)))
    except Exception as exc:  # defensive: never leak a raw traceback to the UI
        results.append(("IMAP", False, "%s: %s" % (exc.__class__.__name__, exc)))
    try:
        smtp = _connect_smtp(account, password)
        results.append(("SMTP", True, "Connexion et identifiant acceptés"))
        _safe_quit(smtp)
    except MailError as exc:
        results.append(("SMTP", False, str(exc)))
    except Exception as exc:
        results.append(("SMTP", False, "%s: %s" % (exc.__class__.__name__, exc)))
    return results
