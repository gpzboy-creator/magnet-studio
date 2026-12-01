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


def build_job_pages(job: PrintJob, progress=None, spill_dir: str | Path | None = None):
    """→ (pages, owners per page). Pure function (used by the thread and by tests). Streams the magnets
    (PrintJob.iter_pages): only the pages stay in memory, not every magnet. With spill_dir every page goes
    to a lossless file there as soon as it is built (PageFile) – memory stays at one page plus the small
    preview pictures, however many pages the event has."""
    pages, owners = [], []
    for page, ids in job.iter_pages(progress):
        pages.append(spill_page(page, spill_dir, len(pages)) if spill_dir else page)
        owners.append(ids)
        del page
    return pages, owners


class PageBuilder(QThread):
    progress = pyqtSignal(int, int)        # photos rendered, total photos
    done = pyqtSignal(list, list)          # pages (PIL images), owners per page (list[list[str]])
    failed = pyqtSignal(str)

    def __init__(self, job: PrintJob, parent=None, spill_dir: str | Path | None = None):
        super().__init__(parent)
        self.job = job
        self.spill_dir = spill_dir

    def run(self) -> None:
        try:
            pages, owners = build_job_pages(self.job, lambda d, t: self.progress.emit(d, t), self.spill_dir)
            self.done.emit(pages, owners)
        except Exception as e:  # noqa: BLE001 – shown to the user, full trace in the log
            log.exception("Building print pages failed")
            self.failed.emit(str(e))
