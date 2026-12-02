"""PrintQueueController – the print queue's state, in one place, without widgets.

Owns:
  items     photo cards (QueueItem), by id, in arrival order
  jobs      PrintJobs waiting for the printer (FIFO)
  worker    the one PrintWorker running now (jobs never run in parallel – one printer, one spool)
  counters  magnets printed this session / in total

The window only *displays* this state (via the signals) and asks for actions (add_photo,
print_item, submit). What a job prints – size, frame, printer, copies – is decided by the
`job_factory(item, copies)` the window supplies, so the controller stays UI-agnostic and testable
with a fake worker.

Stage of a card (a card may have several jobs: copies, reprints):

    INCOMING ─► QUEUED ─► ENHANCING ─► COMPOSING ─► SPOOLING ─► PRINTED
                  ▲          (enhancer on)                        │
                  └─────────── another job for the same card ◄────┘      any step ─► FAILED
"""
from __future__ import annotations

import logging
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Callable

from PyQt6.QtCore import QObject, QThread, pyqtSignal

from magnetstudio.core.memory import release_free_memory
from magnetstudio.core.print_jobs import PrintJob, discard_pages
from magnetstudio.services.printer import PrintWorker, is_printer_available

log = logging.getLogger(__name__)


class Stage(str, Enum):
    INCOMING = "incoming"     # on the list, never sent
    QUEUED = "queued"         # has a job waiting for the printer
    ENHANCING = "enhancing"   # worker: crop + print enhancer
    COMPOSING = "composing"   # worker: frame / template; pages ready
    SPOOLING = "spooling"     # worker: pages going to the printer
    PRINTED = "printed"       # last job done, nothing waiting
    FAILED = "failed"         # last job failed (error in QueueItem.error)

    @property
    def busy(self) -> bool:
        return self in (Stage.ENHANCING, Stage.COMPOSING, Stage.SPOOLING)


@dataclass
class QueueItem:
    """One photo in the queue (a card). Several print jobs may refer to it."""
    path: str
    source: str = "manual"            # manual | hot | drop
    stage: Stage = Stage.INCOMING
    copies_printed: int = 0           # magnets printed from this photo, all jobs (this session)
    printed_before: int = 0           # magnets printed in earlier sessions (core/print_history)
    jobs_open: int = 0                # jobs queued or running for this photo
    error: str = ""
    added: float = field(default_factory=time.time)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])

    @property
    def in_flight(self) -> bool:
        return self.jobs_open > 0 or self.stage.busy

    @property
    def ever_printed(self) -> int:
        return self.copies_printed + self.printed_before

    @property
    def name(self) -> str:
        return Path(self.path).name


JobFactory = Callable[[QueueItem, int], PrintJob]


class PrintQueueController(QObject):
    item_added = pyqtSignal(str)            # item id
    item_changed = pyqtSignal(str)          # item id – stage / copies / error changed
    busy_changed = pyqtSignal(bool)         # worker started / queue drained
    status = pyqtSignal(str)                # human-readable step from the worker
    progress = pyqtSignal(int, int)         # pages done, total (0, 0 = rendering)
    job_succeeded = pyqtSignal(str, int)    # worker message, magnets printed
    job_failed = pyqtSignal(str)            # error message
    job_partial = pyqtSignal(int)           # a failed / cancelled job still printed pages (magnets on them)
    printer_unavailable = pyqtSignal(str)   # printer name – the window should refresh its list

    def __init__(self, job_factory: JobFactory, total_printed: int = 0, *,
                 worker_cls=PrintWorker, printer_check=is_printer_available, parent=None):
        super().__init__(parent)
        self.job_factory = job_factory
        self.items: dict[str, QueueItem] = {}
        self.jobs: deque[PrintJob] = deque()
        self.worker = None
        self.active_job: PrintJob | None = None
        self.session_printed = 0
        self.total_printed = int(total_printed)
        self._worker_cls = worker_cls
        self._printer_check = printer_check

    # ---------------------------------------------------------------- items
    def add_photo(self, path: str, source: str = "manual") -> QueueItem:
        item = QueueItem(path=str(path), source=source)
        self.items[item.id] = item
        log.info("Queue +%s [%s] from %s", item.name, item.id, source)
        self.item_added.emit(item.id)
        return item

    def get(self, item_id: str | None) -> QueueItem | None:
        return self.items.get(item_id) if item_id else None

    def find_by_path(self, path: str) -> QueueItem | None:
        return next((i for i in self.items.values() if i.path == str(path)), None)

    def items_of(self, job: PrintJob | None) -> list[QueueItem]:
        """Cards a job belongs to. A batch job (print all / a full sheet) has tag "id1,id2,…"."""
        if job is None or not job.tag:
            return []
        return [i for i in (self.items.get(t) for t in job.tag.split(",")) if i is not None]

    @staticmethod
    def copies_in(job: PrintJob, item: QueueItem) -> int:
        """Magnets of `item` this job prints."""
        return PrintQueueController._copies_in(job, item)

    @staticmethod
    def _copies_in(job: PrintJob, item: QueueItem) -> int:
        if job.sent_owners is not None:            # the worker recorded what really went out
            return job.sent_owners.count(item.id)
        ids = job.tag.split(",")
        if job.photo_copies and item.id in ids:
            idx = ids.index(item.id)
            if idx in job.skipped:                 # unreadable photo, left out of the batch
                return 0
            return int(job.photo_copies[idx]) if idx < len(job.photo_copies) else 0
        return job.magnet_count() if len(ids) == 1 else max(1, job.copies)

    def _set_stage(self, item: QueueItem, stage: Stage, error: str = "") -> None:
        item.stage, item.error = stage, error
        self.item_changed.emit(item.id)

    # ---------------------------------------------------------------- actions
    @property
    def is_busy(self) -> bool:
        return self.worker is not None

    @property
    def waiting(self) -> int:
        return len(self.jobs)

    def print_item(self, item_id: str, copies: int = 1, *, allow_duplicate: bool = True) -> bool:
        """Make a job for a card (via job_factory) and queue it.

        allow_duplicate=False refuses while the card already has a job waiting / running – a fast
        double Space must not print the photo twice. Returns False when nothing was queued."""
        item = self.get(item_id)
        if item is None:
            return False
        if not allow_duplicate and item.in_flight:
            log.info("Ignored: %s is already in the print queue", item.name)
            return False
        return self.submit(self.job_factory(item, max(1, int(copies))))

    def in_flight_ids(self, kind: str | None = None) -> set[str]:
        """Card ids in a job that is waiting or printing (any kind, or only "magnet" / "enlarge")."""
        out: set[str] = set()
        for job in ([self.active_job] if self.active_job is not None else []) + list(self.jobs):
            if kind is None or job.kind == kind:
                out.update(t for t in (job.meta.get("ids") or job.tag.split(",")) if t)
        return out

    def submit(self, job: PrintJob, *, allow_duplicate: bool = True) -> bool:
        """Queue a job; jobs run one at a time in a worker thread.
        allow_duplicate=False refuses a job whose photos are already waiting / printing in a job of the
        same kind – the same pages must not go out twice in one print cycle."""
        items = self.items_of(job)
        if not allow_duplicate:
            ids = {t for t in (job.meta.get("ids") or job.tag.split(",")) if t}
            dup = ids & self.in_flight_ids(job.kind)
            if dup:
                log.warning("Refused: %d photo(s) of this job are already in the print queue", len(dup))
                return False
        if not self._printer_check(job.printer_name):
            msg = f"המדפסת '{job.printer_name}' לא זמינה"
            log.error("Printer unavailable: %r (job %s)", job.printer_name, job.tag or "-")
            for item in items:
                self._set_stage(item, Stage.FAILED, "המדפסת לא זמינה")
            self.job_failed.emit(msg)
            self.printer_unavailable.emit(job.printer_name)
            return False
        self.jobs.append(job)
        log.info("Queued [%s] %s ×%d (%d waiting)", job.tag or "-",
                 ", ".join(Path(p).name for p in job.photo_paths), job.copies, len(self.jobs))
        for item in items:
            item.jobs_open += 1
            # waiting behind another job → QUEUED; printer idle → the worker sets the next stage
            # right away (no QUEUED flash on the card)
            if self.worker is not None and not item.stage.busy:
                self._set_stage(item, Stage.QUEUED)
        if self.worker is None:
            self._start_next()
        return True

    # ---------------------------------------------------------------- worker
    def _start_next(self) -> None:
        if self.active_job is not None:
            discard_pages(self.active_job.scratch_dir)     # its pages are on paper (or failed) – off the disk
        self.active_job = None
        if not self.jobs:
            if self.worker is not None:
                self.worker = None
                release_free_memory()          # the pages are gone – hand their memory back (Linux)
                self.busy_changed.emit(False)
            return
        job = self.jobs.popleft()
        w = self._worker_cls(job, self)
        w.status.connect(self.status)
        w.progress.connect(self._on_progress)
        w.succeeded.connect(self._on_succeeded)
        w.failed.connect(self._on_failed)
        w.finished.connect(w.deleteLater)
        w.finished.connect(self._start_next)
        was_idle = self.worker is None
        self.worker, self.active_job = w, job
        for item in self.items_of(job):
            self._set_stage(item, Stage.ENHANCING if job.photo_filter else Stage.COMPOSING)
        if was_idle:
            self.busy_changed.emit(True)
        # below the window's priority (Windows honours it; Linux ignores it): on an old computer the window
        # stays responsive while pages are built – the printer, not the CPU, is the slow part anyway
        w.start(QThread.Priority.LowPriority)

    def _on_progress(self, done: int, total: int) -> None:
        self.progress.emit(done, total)
        for item in self.items_of(self.active_job):
            self._set_stage(item, Stage.COMPOSING if done == 0 else Stage.SPOOLING)

    def _finish_item(self, ok: bool, error: str = "") -> None:
        job = self.active_job
        skipped = set(job.skipped_ids()) if job is not None else set()
        tracked = job is not None and job.sent_owners is not None
        for item in self.items_of(job):
            item.jobs_open = max(0, item.jobs_open - 1)
            if tracked:
                n = self._copies_in(job, item)
                if n:                              # on paper – even if the job stopped later
                    item.copies_printed += n
                    self._set_stage(item, Stage.QUEUED if item.jobs_open else Stage.PRINTED)
                elif item.id in skipped:
                    idx = job.tag.split(",").index(item.id) if item.id in job.tag.split(",") else -1
                    self._set_stage(item, Stage.FAILED,
                                    job.skipped.get(idx, "הקובץ אינו תמונה תקינה") + " – לא הודפס")
                elif not ok:
                    self._set_stage(item, Stage.FAILED, error)
                else:                              # not on the pages that printed (e.g. not chosen)
                    self._set_stage(item, Stage.QUEUED if item.jobs_open else
                                    Stage.PRINTED if item.copies_printed else Stage.INCOMING)
                continue
            if ok and item.id in skipped:          # the others printed; this photo could not be read
                idx = job.tag.split(",").index(item.id)
                self._set_stage(item, Stage.FAILED, job.skipped.get(idx, "הקובץ אינו תמונה תקינה") + " – לא הודפס")
            elif ok:
                item.copies_printed += self._copies_in(job, item)
                self._set_stage(item, Stage.QUEUED if item.jobs_open else Stage.PRINTED)
            else:
                self._set_stage(item, Stage.FAILED, error)

    @staticmethod
    def printed_magnets(job: PrintJob | None) -> int:
        """Magnets of a job that are on paper (enlargements are photos, not magnets: 0)."""
        if job is None or job.kind != "magnet":
            return 0
        if job.sent_owners is not None:
            return len(job.sent_owners)
        return job.magnet_count() - job.skipped_copies()

    def _count(self, job: PrintJob | None) -> int:
        n = self.printed_magnets(job)
        self.session_printed += n
        self.total_printed += n
        if n:
            log.info("Counter: +%d → total %d (session %d)", n, self.total_printed, self.session_printed)
        return n

    def _on_succeeded(self, msg: str) -> None:
        # enlargements count as printed sheets only (the window does that)
        n = self._count(self.active_job)
        self._finish_item(True)
        self.job_succeeded.emit(msg, n)

    def _on_failed(self, msg: str) -> None:
        job = self.active_job
        n = self._count(job) if job is not None and job.sent_owners else 0   # pages that went out before
        self._finish_item(False, msg)
        self.job_failed.emit(msg)
        if job is not None and job.sent_pages:
            self.job_partial.emit(n)

    # ---------------------------------------------------------------- shutdown
    @property
    def printing_to_printer(self) -> bool:
        """A job for a real printer (not the PDF test target) is running or waiting."""
        from magnetstudio.services.printer import is_dry_run
        jobs = ([self.active_job] if self.active_job is not None else []) + list(self.jobs)
        return any(not is_dry_run(j.printer_name) for j in jobs)

    def shutdown(self, timeout_ms: int = 5000) -> None:
        """Drop waiting jobs and stop the running one (app closing). A worker that is still inside the
        printer driver after timeout_ms is detached and kept alive until it ends – destroying a running
        QThread aborts the whole process."""
        self.jobs.clear()
        w = self.worker
        if w is not None:
            w.cancel()
            if not w.wait(timeout_ms):
                log.warning("Print worker still running at shutdown – detached")
                w.setParent(None)
                _DETACHED.add(w)
                w.finished.connect(lambda w=w: _DETACHED.discard(w))


_DETACHED: set = set()      # workers outliving their controller (see shutdown)
