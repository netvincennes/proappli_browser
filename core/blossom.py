from __future__ import annotations

"""Small-file sharing via Blossom (best-effort MVP).

Blossom servers usually expect Nostr-authenticated uploads (BUDs / NIP-98 style).
This MVP provides:
- local file selection/upload attempt to a configured Blossom server
- clear status/errors when auth is required

No telemetry. User controls server URL.
"""

from dataclasses import dataclass
from pathlib import Path
import mimetypes
import os
import urllib.request
import urllib.error
import json


@dataclass
class BlossomResult:
    ok: bool
    url: str = ""
    message: str = ""
    status: int = 0


def upload_file(server: str, file_path: Path, timeout: float = 30.0) -> BlossomResult:
    server = (server or "").strip().rstrip("/")
    if not server:
        return BlossomResult(False, message="No Blossom server configured.")
    p = Path(file_path)
    if not p.exists() or not p.is_file():
        return BlossomResult(False, message=f"File not found: {p}")
    data = p.read_bytes()
    mime, _ = mimetypes.guess_type(p.name)
    mime = mime or "application/octet-stream"
    # Blossom commonly uses /upload or root PUT; try /upload first then root.
    endpoints = [server + "/upload", server + "/"]
    last_err = ""
    for endpoint in endpoints:
        try:
            req = urllib.request.Request(endpoint, data=data, method="PUT")
            req.add_header("Content-Type", mime)
            req.add_header("Content-Length", str(len(data)))
            req.add_header("X-Filename", p.name)
            # NOTE: real Blossom auth requires Nostr signature header (NIP-98/BUD). Not wired yet.
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read().decode("utf-8", errors="replace")
                status = getattr(resp, "status", 200)
            # try parse JSON response for URL
            url = ""
            try:
                obj = json.loads(body)
                if isinstance(obj, dict):
                    url = str(obj.get("url") or obj.get("download_url") or obj.get("sha256") and (server + "/" + obj.get("sha256")) or "")
            except Exception:
                # maybe plain text URL
                if body.strip().startswith("http"):
                    url = body.strip()
            if url:
                return BlossomResult(True, url=url, message="Uploaded", status=status)
            return BlossomResult(True, url=endpoint, message=f"Uploaded (server response): {body[:300]}", status=status)
        except urllib.error.HTTPError as e:
            body = ""
            try:
                body = e.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            last_err = f"HTTP {e.code} on {endpoint}: {body[:300]}"
            # try next endpoint
        except Exception as e:
            last_err = f"{endpoint}: {e}"
    return BlossomResult(False, message="Blossom upload failed. " + last_err + "\n\nNote: many Blossom servers require Nostr auth (NIP-98), which is not implemented yet.")
