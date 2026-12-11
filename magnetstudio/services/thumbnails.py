"""ThumbnailRenderer – renders the photo grid's "finished magnet" thumbnails off the GUI thread.

One worker thread, a newest-first request list per card. A generation number invalidates old work:
when the frame, size or sliders change, the window bumps the generation and re-requests every card;
results from the previous generation are dropped.
"""
from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from PyQt6.QtCore import QThread, pyqtSignal
from PyQt6.QtGui import QImage

from magnetstudio.core.framer import render_enlargement_preview, render_magnet_preview
from magnetstudio.core.memory import release_free_memory
from magnetstudio.core.print_jobs import lower_thread_priority, render_threads

log = logging.getLogger(__name__)


def to_qimage(img) -> QImage:
    """PIL → QImage that owns its pixels (RGB, or RGBA when the image has transparency).
    Never QImage(ImageQt(img)) / QPixmap.fromImage(ImageQt(img)): Qt may keep pointing at the temporary
    ImageQt's buffer after it is freed – an access violation on Windows (seen in CI)."""
    if img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        data = rgba.tobytes("raw", "RGBA")
        return QImage(data, rgba.width, rgba.height, 4 * rgba.width, QImage.Format.Format_RGBA8888).copy()
    rgb = img.convert("RGB")
    data = rgb.tobytes("raw", "RGB")
    return QImage(data, rgb.width, rgb.height, 3 * rgb.width, QImage.Format.Format_RGB888).copy()


@dataclass
class ThumbParams:
    size_key: str
    frame_path: str | None = None
    frame_landscape: str | None = None
    photo_filter: object = None
    max_side: int = 420
    border_px: int = 0          # enlargements: plain border instead of a frame
    enlarge_frame_size: str = ""  # enlargements: magnet size of the frame (set → render_enlargement_preview)
    event_date: str = ""          # on the date line of JSON frames


# Running renderers are kept alive here: Qt aborts the process if a QThread object is destroyed while
# its thread still runs (e.g. a window that is dropped without close()).
_RUNNING: set["ThumbnailRenderer"] = set()


class ThumbnailRenderer(QThread):
    ready = pyqtSignal(str, int, QImage)     # item id, generation, image
    failed = pyqtSignal(str, str)            # item id, message

    IDLE_EXIT_S = 1.5      # the thread ends when idle, so it is never left running on its own

    def __init__(self, parent=None):
        super().__init__(None)              # not owned by the window – see _RUNNING
        self.started.connect(lambda: _RUNNING.add(self))
        self._lock = threading.Condition()
        self._todo: dict[str, tuple[int, str, ThumbParams]] = {}
        self._stop = False
        self.generation = 0
        # work that arrived while the thread was finishing → start again
        self.finished.connect(self._restart_if_needed)

    def request(self, item_id: str, path: str, params: ThumbParams) -> None:
        with self._lock:
            self._todo[item_id] = (self.generation, path, params)
            self._lock.notify()
        if not self.isRunning():
            _RUNNING.add(self)
            self.start(QThread.Priority.LowPriority)

    def invalidate(self) -> int:
        """New generation: queued and in-flight work for older settings is dropped."""
        with self._lock:
            self.generation += 1
            self._todo.clear()
            return self.generation

    def stop(self) -> None:
        with self._lock:
            self._stop = True
            self._lock.notify()
        self.wait(3000)

    def _restart_if_needed(self) -> None:
        _RUNNING.discard(self)
        with self._lock:
            pending = bool(self._todo) and not self._stop
        if pending:
            _RUNNING.add(self)
            self.start(QThread.Priority.LowPriority)

    @staticmethod
    def _render(path: str, params: ThumbParams):
        if params.enlarge_frame_size:
            return render_enlargement_preview(path, params.size_key, params.frame_path, params.photo_filter,
                                              params.frame_landscape, params.border_px,
                                              params.enlarge_frame_size, params.max_side,
                                              params.event_date or None)
        return render_magnet_preview(path, params.size_key, params.frame_path, params.photo_filter,
                                     params.frame_landscape, params.max_side, params.border_px,
                                     params.event_date or None)

    def run(self) -> None:
        # a few photos at once (render_threads – JPEG decoding runs in parallel); the signals still go out
        # from this thread
        n = render_threads()
        pool = ThreadPoolExecutor(n, thread_name_prefix="thumb", initializer=lower_thread_priority) if n > 1 else None
        try:
            while True:
                with self._lock:
                    if not self._todo and not self._stop:
                        self._lock.wait(self.IDLE_EXIT_S)
                    if self._stop or not self._todo:
                        release_free_memory()      # a batch of thumbnails decoded many photos (Linux pools)
                        return
                    batch = []
                    while self._todo and len(batch) < n:
                        item_id = next(iter(self._todo))
                        batch.append((item_id, *self._todo.pop(item_id)))
                jobs = [(item_id, gen, path, pool.submit(self._render, path, params) if pool else None, params)
                        for item_id, gen, path, params in batch]
                for item_id, gen, path, fut, params in jobs:
                    try:
                        img = fut.result() if fut is not None else self._render(path, params)
                        self.ready.emit(item_id, gen, to_qimage(img))
                    except Exception as e:  # noqa: BLE001 – a bad file must not stop the other thumbnails
                        log.warning("Thumbnail failed for %s: %s", path, e)
                        self.failed.emit(item_id, str(e))
        finally:
            if pool is not None:
                pool.shutdown(wait=True, cancel_futures=True)     # no render thread outlives the renderer
