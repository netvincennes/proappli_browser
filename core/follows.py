"""Abonnements Nostr locaux, partagés entre le fil (pb://feed) et les forums.

Fichier : profiles/default/follows.json (local, 0600). La liste est importée
une fois depuis forum_prefs.json si elle existe déjà, pour ne rien perdre.

Publication de la liste en NIP-02 (kind 3) : pas encore implémentée.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Dict, List

MAX_FOLLOWS = 1000


def follows_path(base_dir: Path) -> Path:
    return Path(base_dir) / "profiles" / "default" / "follows.json"


def _forum_prefs_path(base_dir: Path) -> Path:
    return Path(base_dir) / "profiles" / "default" / "forum_prefs.json"


def _load(base_dir: Path) -> Dict[str, Any]:
    path = follows_path(base_dir)
    data: Dict[str, Any] = {"pubkeys": []}
    existed = path.exists()
    if existed:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("pubkeys"), list):
                data["pubkeys"] = raw["pubkeys"]
        except Exception:
            pass
    entries = _clean(data.get("pubkeys") or [])
    if not existed:
        seeded = _seed_from_forum_prefs(base_dir)
        if seeded:
            entries = _clean(entries + seeded)
            save_entries(base_dir, entries)
    return {"pubkeys": entries}


def _seed_from_forum_prefs(base_dir: Path) -> List[Any]:
    path = _forum_prefs_path(base_dir)
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(raw, dict):
        return []
    out = []
    for f in raw.get("follows") or []:
        if isinstance(f, str):
            out.append({"pubkey": f, "label": ""})
        elif isinstance(f, dict):
            out.append(f)
    return out


def _clean(entries: List[Any]) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    seen = set()
    for e in entries:
        if isinstance(e, str):
            e = {"pubkey": e, "label": ""}
        if not isinstance(e, dict):
            continue
        pk = str(e.get("pubkey") or "").strip().lower()
        if not pk or pk in seen:
            continue
        seen.add(pk)
        out.append({
            "pubkey": pk,
            "label": str(e.get("label") or "").strip()[:80],
            "added_at": str(e.get("added_at") or ""),
        })
    return out[:MAX_FOLLOWS]


def save_entries(base_dir: Path, entries: List[Dict[str, str]]) -> None:
    path = follows_path(base_dir)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"pubkeys": _clean(entries)}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(path)
        try:
            path.chmod(0o600)
        except Exception:
            pass
    except Exception:
        pass


def list_follows(base_dir: Path) -> List[Dict[str, str]]:
    return _load(base_dir)["pubkeys"]


def list_pubkeys(base_dir: Path) -> List[str]:
    return [e["pubkey"] for e in list_follows(base_dir)]


def is_following(base_dir: Path, pubkey: str) -> bool:
    pk = str(pubkey or "").strip().lower()
    return bool(pk) and any(e["pubkey"] == pk for e in list_follows(base_dir))


def add_follow(base_dir: Path, pubkey: str, label: str = "") -> Dict[str, Any]:
    pk = str(pubkey or "").strip().lower()
    entries = list_follows(base_dir)
    if not pk:
        return {"changed": False, "follows": entries}
    for e in entries:
        if e["pubkey"] == pk:
            if label and not e.get("label"):
                e["label"] = str(label).strip()[:80]
                save_entries(base_dir, entries)
            return {"changed": False, "follows": entries}
    entries.append({"pubkey": pk, "label": str(label or "").strip()[:80], "added_at": str(int(time.time()))})
    save_entries(base_dir, entries)
    return {"changed": True, "follows": entries}


def remove_follow(base_dir: Path, pubkey: str) -> Dict[str, Any]:
    pk = str(pubkey or "").strip().lower()
    entries = list_follows(base_dir)
    kept = [e for e in entries if e["pubkey"] != pk]
    changed = len(kept) != len(entries)
    if changed:
        save_entries(base_dir, kept)
    return {"changed": changed, "follows": kept}


def count(base_dir: Path) -> int:
    return len(list_follows(base_dir))
