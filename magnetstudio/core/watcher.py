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
    """New images in `folder` → callback(path), each once. Watchdog notifications plus a safety net for
    hours of event work: every SWEEP_S seconds the folder is listed – files whose notification was lost
    (Windows drops them when many arrive at once, network drives miss them, the folder was away for a
    moment) are reported too; a watcher thread that died is started again; on_status(False / True) when
    the folder becomes unavailable / is back. Files already there at start() are not reported."""

    SWEEP_S = 10.0

    def __init__(self, folder: str | Path, callback: Callable[[Path], None],
                 on_status: Callable[[bool], None] | None = None):
        self.folder = Path(folder)
        self._handler = _NewImageHandler(callback, self.folder)
        self._on_status = on_status
        self._observer = None
        self._stop = threading.Event()
        self._sweeper: threading.Thread | None = None
        self._available = True

    def _start_observer(self) -> None:
        obs = Observer()
        obs.schedule(self._handler, str(self.folder), recursive=False)
        obs.daemon = True
        obs.start()
        self._observer = obs

    def start(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        with self._handler._lock:                     # what is there now is old – never reported
            self._handler._seen.update(str(f.resolve()).lower() for f in self._images())
        self._start_observer()
        self._sweeper = threading.Thread(target=self._sweep_loop, name="hot-folder-sweep", daemon=True)
        self._sweeper.start()
        log.info("Hot folder watching %s", self.folder)

    def _healthy(self) -> bool:
        """The dispatching thread and the thread that listens to the system (an "emitter" – it ends when
        the folder disappears, while the observer keeps running) are both alive."""
        obs = self._observer
        if obs is None or not obs.is_alive():
            return False
        emitters = list(getattr(obs, "emitters", ()))
        return bool(emitters) and all(e.is_alive() for e in emitters)

    def _images(self) -> list[Path]:
        return [f for f in self.folder.iterdir()
                if f.suffix.lower() in IMAGE_EXTS and not f.name.startswith(".") and f.is_file()]

    def _set_available(self, ok: bool) -> None:
        if ok != self._available:
            self._available = ok
            (log.info if ok else log.warning)("Hot folder %s: %s", "available again" if ok else "UNAVAILABLE",
                                              self.folder)
            if self._on_status:
                self._on_status(ok)

    def sweep(self) -> int:
        """One check (the sweeper thread calls it; tests too). → new files found that no event reported."""
        try:
            files = self._images()
        except OSError:
            self._set_available(False)
            return 0
        self._set_available(True)
        if not self._healthy():
            log.warning("Hot folder watcher had stopped – starting it again")
            old, self._observer = self._observer, None
            if old is not None:
                try:
                    old.stop()
                except Exception:  # noqa: BLE001 – it is dead already
                    pass
            try:
                self._start_observer()
            except OSError as e:
                log.error("Hot folder watcher could not restart: %s", e)
        found = 0
        for f in sorted(files, key=lambda x: x.stat().st_mtime if x.exists() else 0):
            if self._stop.is_set():
                break
            key = str(f.resolve()).lower()
            with self._handler._lock:
                if key in self._handler._seen:
                    continue
            log.info("Hot folder: %s found by the periodic check (no notification came)", f.name)
            found += 1
            self._handler._handle(f)
        return found

    def _sweep_loop(self) -> None:
        while not self._stop.wait(self.SWEEP_S):
            try:
                self.sweep()
            except Exception:  # noqa: BLE001 – the safety net must not die either
                log.exception("Hot folder periodic check failed")

    def stop(self) -> None:
        self._stop.set()
        if self._observer is not None:
            self._observer.stop()
            try:
                self._observer.join(5)
            except RuntimeError:
                pass
        if self._sweeper is not None:
            self._sweeper.join(5)
