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
import time
import urllib.error
import urllib.request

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
