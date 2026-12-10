from __future__ import annotations

import json
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import List


@dataclass
class Bookmark:
    title: str
    url: str
    added_at: str = ""
    folder: str = ""

    @staticmethod
    def now_iso() -> str:
        return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def bookmarks_path(base_dir: Path) -> Path:
    return base_dir / "profiles" / "default" / "bookmarks.json"


def load_bookmarks(base_dir: Path) -> List[Bookmark]:
    path = bookmarks_path(base_dir)
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    items: List[Bookmark] = []
    if isinstance(data, list):
        for row in data:
            if not isinstance(row, dict):
                continue
            url = str(row.get("url", "")).strip()
            if not url:
                continue
            items.append(
                Bookmark(
                    title=str(row.get("title", "")).strip() or url,
                    url=url,
                    added_at=str(row.get("added_at", "")).strip(),
                    folder=str(row.get("folder", "")).strip(),
                )
            )
    return items


def save_bookmarks(base_dir: Path, bookmarks: List[Bookmark]) -> Path:
    path = bookmarks_path(base_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = [asdict(b) for b in bookmarks]
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def add_bookmark(base_dir: Path, title: str, url: str, folder: str = "") -> List[Bookmark]:
    bookmarks = load_bookmarks(base_dir)
    url = (url or "").strip()
    title = (title or "").strip() or url
    folder = (folder or "").strip()
    if not url:
        return bookmarks
    # update existing
    for b in bookmarks:
        if b.url == url:
            b.title = title
            if folder:
                b.folder = folder
            save_bookmarks(base_dir, bookmarks)
            return bookmarks
    bookmarks.insert(0, Bookmark(title=title, url=url, added_at=Bookmark.now_iso(), folder=folder))
    save_bookmarks(base_dir, bookmarks)
    return bookmarks


def update_bookmark(base_dir: Path, old_url: str, title: str, url: str, folder: str = "") -> List[Bookmark]:
    bookmarks = load_bookmarks(base_dir)
    old_url = (old_url or "").strip()
    url = (url or "").strip()
    title = (title or "").strip() or url
    folder = (folder or "").strip()
    for b in bookmarks:
        if b.url == old_url:
            b.title = title
            b.url = url
            b.folder = folder
            break
    save_bookmarks(base_dir, bookmarks)
    return bookmarks


def move_bookmark(base_dir: Path, url: str, direction: int) -> List[Bookmark]:
    """direction: -1 up, +1 down"""
    bookmarks = load_bookmarks(base_dir)
    idx = next((i for i, b in enumerate(bookmarks) if b.url == url), -1)
    if idx < 0:
        return bookmarks
    j = idx + int(direction)
    if j < 0 or j >= len(bookmarks):
        return bookmarks
    bookmarks[idx], bookmarks[j] = bookmarks[j], bookmarks[idx]
    save_bookmarks(base_dir, bookmarks)
    return bookmarks


def remove_bookmark(base_dir: Path, url: str) -> List[Bookmark]:
    bookmarks = [b for b in load_bookmarks(base_dir) if b.url != url]
    save_bookmarks(base_dir, bookmarks)
    return bookmarks
