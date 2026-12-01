"""Watch an input folder and report new images (event mode)."""
import logging
import threading
import time
from pathlib import Path
from typing import Callable

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

log = logging.getLogger(__name__)

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".heic", ".webp"}


class _NewImageHandler(FileSystemEventHandler):
    """New images in the folder: created there, or renamed / moved into it (many transfer tools write
    "x.jpg.part" / a temp name and rename at the end – that is a move event, never a create). Each path is
    reported once per session."""

    def __init__(self, callback: Callable[[Path], None], folder: Path | None = None):
        self.callback = callback
        self.folder = folder
        self._seen: set[str] = set()
        self._lock = threading.Lock()

    def on_created(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self._handle(Path(str(event.src_path)))

    def on_moved(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            dest = Path(str(event.dest_path))
            if self.folder is None or dest.parent.resolve() == self.folder.resolve():
                self._handle(dest)

    def _handle(self, path: Path) -> None:
        if path.suffix.lower() not in IMAGE_EXTS or path.name.startswith("."):
            return
        key = str(path.resolve()).lower()
        with self._lock:
            if key in self._seen:
                return
            self._seen.add(key)
        if not _wait_until_ready(path):
            with self._lock:
                self._seen.discard(key)      # gone or unreadable – a later event may bring it back
            return
        log.info("Hot folder: new file %s", path.name)
        self.callback(path)


def _wait_until_ready(path: Path, timeout: float = 20.0) -> bool:
    """Wait until the file stops growing (still being copied) AND opens as a complete image – a copy
    over the network can pause longer than one size check, and a half-written JPEG prints grey bands.
    False if the file disappeared. After the timeout it is processed anyway (the print reports errors)."""
    last, start = -1, time.time()
    while time.time() - start < timeout:
        try:
            size = path.stat().st_size
        except FileNotFoundError:
            return False
        if size == last and size > 0 and _decodes(path):
            return True
        last = size
        time.sleep(0.3)
    log.warning("Hot folder: %s not complete after %.0fs – processing anyway", path.name, timeout)
    return path.exists()


def _decodes(path: Path) -> bool:
    try:
        from PIL import Image
        with Image.open(path) as im:
            im.draft("RGB", (256, 256))      # JPEG: a fast reduced decode still reads the whole file
            im.load()
        return True
    except Exception:  # noqa: BLE001 – truncated / still being written / not an image (yet)
        return False


class FolderWatcher:
    def __init__(self, folder: str | Path, callback: Callable[[Path], None]):
        self.folder = Path(folder)
        self._observer = Observer()
        self._observer.schedule(_NewImageHandler(callback, self.folder), str(self.folder), recursive=False)

    def start(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        self._observer.start()
        log.info("Hot folder watching %s", self.folder)

    def stop(self) -> None:
        self._observer.stop()
        self._observer.join()
