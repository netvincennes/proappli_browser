from __future__ import annotations

"""Small-file sharing via Blossom (BUD-01 / NIP-24242 auth).

- Computes sha256, signs a kind 24242 "upload" event with the active Nostr key.
- PUTs the blob to <server>/upload with an `Authorization: Nostr <base64 event>` header.
- Returns the public URL when the server provides one.

No telemetry. The user controls the server URL.
"""

from dataclasses import dataclass
from pathlib import Path
import base64
import hashlib
import json
import mimetypes
import os
import re
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from core.nostr_nip import sign_event


@dataclass
class BlossomResult:
    ok: bool
    url: str = ""
    message: str = ""
    status: int = 0
    sha256: str = ""
    size: int = 0
    mime: str = ""


def _auth_header(privhex: str, pubhex: str, sha256hex: str, size: int, filename: str, mime: str) -> str:
    now = int(time.time())
    ev = {
        "pubkey": pubhex,
        "created_at": now,
        "kind": 24242,
        "tags": [
            ["t", "upload"],
            ["x", sha256hex],
            ["size", str(size)],
            ["m", mime],
            ["expiration", str(now + 600)],
        ],
        "content": "Upload " + (filename or "file"),
    }
    ev = sign_event(ev, privhex, pubhex)
    raw = json.dumps(ev, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return "Nostr " + base64.b64encode(raw).decode("ascii")


def _parse_url(body: str, server: str, sha256hex: str) -> str:
    body = (body or "").strip()
    if not body:
        return ""
    try:
        obj = json.loads(body)
    except Exception:
        if body.startswith("http"):
            return body
        return ""
    if isinstance(obj, list) and obj:
        obj = obj[0]
    if not isinstance(obj, dict):
        return ""
    url = str(obj.get("url") or obj.get("download_url") or obj.get("href") or "").strip()
    if url:
        return url
    if obj.get("sha256"):
        return server.rstrip("/") + "/" + str(obj.get("sha256"))
    return ""


def upload_file(
    server: str,
    file_path: Path,
    privhex: str = "",
    pubhex: str = "",
    timeout: float = 40.0,
) -> BlossomResult:
    server = (server or "").strip().rstrip("/")
    if not server:
        return BlossomResult(False, message="No Blossom server configured.")
    p = Path(file_path)
    if not p.exists() or not p.is_file():
        return BlossomResult(False, message=f"File not found: {p}")

    data = p.read_bytes()
    size = len(data)
    mime, _ = mimetypes.guess_type(p.name)
    mime = mime or "application/octet-stream"
    sha256hex = hashlib.sha256(data).hexdigest()

    headers = {
        "Content-Type": mime,
        "Content-Length": str(size),
        "X-Filename": p.name,
    }
    if privhex and pubhex:
        try:
            headers["Authorization"] = _auth_header(privhex, pubhex, sha256hex, size, p.name, mime)
        except Exception as e:
            return BlossomResult(False, message=f"Could not sign Blossom upload: {e}")

    endpoints = [server + "/upload", server + "/"]
    last_err = ""
    for endpoint in endpoints:
        try:
            req = urllib.request.Request(endpoint, data=data, method="PUT", headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read().decode("utf-8", errors="replace")
                status = int(getattr(resp, "status", 200) or 200)
                location = resp.headers.get("Location") or ""
            url = _parse_url(body, server, sha256hex) or (location if str(location).startswith("http") else "")
            if not url and status in (200, 201):
                url = server + "/" + sha256hex
            if url:
                return BlossomResult(True, url=url, message="Uploaded", status=status,
                                     sha256=sha256hex, size=size, mime=mime)
            return BlossomResult(True, url=endpoint, status=status,
                                 message=f"Uploaded (server response): {body[:300]}",
                                 sha256=sha256hex, size=size, mime=mime)
        except urllib.error.HTTPError as e:
            body = ""
            try:
                body = e.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            last_err = f"HTTP {e.code} on {endpoint}: {body[:300]}"
        except Exception as e:
            last_err = f"{endpoint}: {e}"

    hint = ""
    if not (privhex and pubhex):
        hint = "\n\nAstuce : une identité Nostr active avec clé privée est nécessaire pour l’auth Blossom."
    return BlossomResult(False, message="Blossom upload failed. " + last_err + hint,
                         sha256=sha256hex, size=size, mime=mime)


# --- liens déjà envoyés : gardés sur cet ordinateur, retrouvés ou supprimés sur le serveur ---
MAX_SIZE = 20_000_000          # au-delà : envoi direct
_LOCK = threading.Lock()


def _sha(url: str) -> str:
    m = re.search(r"/([0-9a-f]{64})(?:\.\w{1,12})?$", urlsplit(url or "").path)
    return m[1] if m else ""


def _store(base_dir) -> Path:
    return Path(base_dir) / "profiles" / "default" / "blossom.json"


def links(base_dir) -> list[dict]:
    """[{url, name, size, ts, pk}], le plus récent d'abord."""
    try:
        rows = json.loads(_store(base_dir).read_text(encoding="utf-8"))
        return [r for r in rows if isinstance(r, dict) and str(r.get("url")).startswith(("https://", "http://"))]
    except (OSError, ValueError, TypeError):
        return []


def _save(base_dir, rows: list[dict]) -> None:
    p = _store(base_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def remember(base_dir, new: list[dict]) -> int:
    """Ajoute des liens, sans doublon ; renvoie le nombre de nouveaux."""
    with _LOCK:
        rows = links(base_dir)
        known = {r["url"] for r in rows}
        add = [r for r in new if r["url"] not in known]
        if add:
            _save(base_dir, sorted(rows + add, key=lambda r: -int(r.get("ts") or 0)))
        return len(add)


def forget(base_dir, url: str) -> None:
    with _LOCK:
        _save(base_dir, [r for r in links(base_dir) if r["url"] != url])


def _call(method: str, url: str, verb: str, privhex: str, pubhex: str, sha: str = "") -> bytes:
    now = int(time.time())
    tags = [["t", verb], ["expiration", str(now + 300)]] + ([["x", sha]] if sha else [])
    ev = sign_event({"pubkey": pubhex, "created_at": now, "kind": 24242, "tags": tags, "content": verb}, privhex, pubhex)
    auth = "Nostr " + base64.b64encode(json.dumps(ev, ensure_ascii=False, separators=(",", ":")).encode()).decode("ascii")
    req = urllib.request.Request(url, method=method, headers={"Authorization": auth, "User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read(5_000_000)


def fetch_links(server: str, privhex: str, pubhex: str) -> list[dict]:
    """Fichiers que cette identité a envoyés sur ce serveur (BUD-02)."""
    out = []
    for r in json.loads(_call("GET", server.rstrip("/") + "/list/" + pubhex, "list", privhex, pubhex)) or []:
        url = str(r.get("url") or "") if isinstance(r, dict) else ""
        if url.startswith(("https://", "http://")) and _sha(url):
            num = lambda k: int(r[k]) if isinstance(r.get(k), (int, float)) else 0  # noqa: E731
            out.append({"url": url, "name": "", "size": num("size"), "ts": num("uploaded"), "pk": pubhex})
    return out


def delete_link(url: str, privhex: str, pubhex: str) -> str:
    """Supprime le fichier du serveur ; '' si c'est fait, sinon la raison."""
    sha, p = _sha(url), urlsplit(url)
    if not sha:
        return "adresse non reconnue"
    try:
        _call("DELETE", f"{p.scheme}://{p.netloc}/{sha}", "delete", privhex, pubhex, sha)
        return ""
    except urllib.error.HTTPError as e:
        return "" if e.code in (404, 410) else f"HTTP {e.code}"
    except OSError as e:
        return str(getattr(e, "reason", "") or e)
