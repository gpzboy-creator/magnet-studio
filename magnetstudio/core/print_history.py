"""What was printed before – across sessions (MagnetOti marks printed photos; a restart must not forget).

One JSON file in the user data folder: {photo key: {"m": magnets, "e": enlargements, "last": time}}.
A photo's key is its path + size + modification time, so the same file name from another event (camera
counter restarted) is a different photo, and a printed photo is still known after the app restarts.

Qt-free; the window asks `count(path)` when a photo arrives and calls `add(path, n)` after a print.
"""
from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path

from magnetstudio import paths
from magnetstudio.core.settings import write_json_atomic

log = logging.getLogger(__name__)

MAX_ENTRIES = 20000          # oldest dropped beyond this (years of events)


def history_path() -> Path:
    return paths.data_dir() / "print_history.json"


def photo_key(path: str | Path) -> str | None:
    p = Path(path)
    try:
        st = p.stat()
    except OSError:
        return None
    return f"{os.path.normcase(str(p.resolve()))}|{st.st_size}|{st.st_mtime_ns}"


class PrintHistory:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else history_path()
        self._data: dict[str, dict] = {}
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self._data = {k: v for k, v in raw.items() if isinstance(v, dict)}
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as e:
            log.error("Print history unreadable (%s) – starting empty", e)

    def count(self, photo: str | Path, kind: str = "magnet") -> int:
        key = photo_key(photo)
        entry = self._data.get(key) if key else None
        return int(entry.get("e" if kind == "enlarge" else "m", 0)) if entry else 0

    def add(self, photo: str | Path, n: int, kind: str = "magnet") -> None:
        key = photo_key(photo)
        if not key or n <= 0:
            return
        entry = self._data.setdefault(key, {})
        field = "e" if kind == "enlarge" else "m"
        entry[field] = int(entry.get(field, 0)) + int(n)
        entry["last"] = time.time()

    def save(self) -> bool:
        if len(self._data) > MAX_ENTRIES:
            keep = sorted(self._data.items(), key=lambda kv: kv[1].get("last", 0))[-MAX_ENTRIES:]
            self._data = dict(keep)
        return write_json_atomic(self._data, self.path, what="print history")

    def clear(self) -> None:
        self._data.clear()
        self.save()

    def __len__(self) -> int:
        return len(self._data)
