"""PageBuilder – renders a batch PrintJob into finished printer pages off the GUI thread, for the print
preview and for "download JPEG". Each page also gets the card ids of the magnets on it, so printing only
some pages still counts copies per card correctly.
"""
from __future__ import annotations

import logging
from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal

from magnetstudio.core.print_jobs import PrintJob, spill_page

log = logging.getLogger(__name__)


class _Stopped(Exception):
    """Raised from the progress callback when the builder is cancelled – stops mid-page."""


def build_job_pages(job: PrintJob, progress=None, spill_dir: str | Path | None = None,
                    on_page=None, stop=None):
    """→ (pages, owners per page). Pure function (used by the thread and by tests). Streams the magnets
    (PrintJob.iter_pages): only the pages stay in memory, not every magnet. With spill_dir every page goes
    to a lossless file there as soon as it is built (PageFile) – memory stays at one page plus the small
    preview pictures, however many pages the event has.
    on_page(index, page, owners) – each page as soon as it is ready (the preview shows it at once).
    stop() → True ends the build early (between magnets); the pages built so far are returned."""
    pages, owners = [], []

    def tick(done, total):
        if stop is not None and stop():
            raise _Stopped
        if progress:
            progress(done, total)

    try:
        for page, ids in job.iter_pages(tick):
            if stop is not None and stop():
                break
            page = spill_page(page, spill_dir, len(pages)) if spill_dir else page
            pages.append(page)
            owners.append(ids)
            if on_page:
                on_page(len(pages) - 1, page, ids)
            del page
    except _Stopped:
        log.info("Page building stopped after %d page(s)", len(pages))
    return pages, owners


class PageBuilder(QThread):
    progress = pyqtSignal(int, int)        # photos rendered, total photos
    page_ready = pyqtSignal(int, object, list)   # page index, page (PageFile / PIL), owners on it
    done = pyqtSignal(list, list)          # pages, owners per page (list[list[str]]) – also after cancel()
    failed = pyqtSignal(str)

    def __init__(self, job: PrintJob, parent=None, spill_dir: str | Path | None = None):
        super().__init__(parent)
        self.job = job
        self.spill_dir = spill_dir
        self._stop = False

    def cancel(self) -> None:
        """Stop after the magnet being rendered now (the preview has what it needs / was closed)."""
        self._stop = True

    def run(self) -> None:
        try:
            pages, owners = build_job_pages(self.job, lambda d, t: self.progress.emit(d, t), self.spill_dir,
                                            on_page=lambda i, pg, ids: self.page_ready.emit(i, pg, ids),
                                            stop=lambda: self._stop)
            self.done.emit(pages, owners)
        except Exception as e:  # noqa: BLE001 – shown to the user, full trace in the log
            log.exception("Building print pages failed")
            self.failed.emit(str(e))
