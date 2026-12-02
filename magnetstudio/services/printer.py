"""Printing with Qt: thermal (one magnet per page) and A4 sheets, at 300 DPI.

- get_available_printers(): system printers (Windows & macOS via Qt), plus a
  virtual "dry run" target that prints to PDF – for dev machines with no printer.
- PrintWorker (QThread): sends a job in the background so the UI never blocks.
- print_pages(): the actual QPainter loop; QPainter.end() always runs (try/finally).

The Qt-free part (PrintJob, PrintMode, build_pages, …) is core/print_jobs.py; it is re-exported
here so callers can import everything printing-related from one place.
"""
from __future__ import annotations

import itertools
import logging
import time
from pathlib import Path

from PIL import Image
from PyQt6.QtCore import QMarginsF, QRectF, QSizeF, QThread, pyqtSignal
from PyQt6.QtGui import QImage, QPageLayout, QPageSize, QPainter
from PyQt6.QtPrintSupport import QPrinter, QPrinterInfo

from magnetstudio import paths
from magnetstudio.core.print_jobs import (  # noqa: F401 (re-export)
    DRY_RUN_PRINTER,
    PrintError,
    PrintJob,
    PrintMode,
    build_pages,
    is_dry_run,
)
from magnetstudio.core.sizes import DPI, px_to_cm

log = logging.getLogger(__name__)

# ---------------------------------------------------------------- printers

def get_available_printers(include_dry_run: bool = True) -> list[str]:
    """System printer names (default printer first), plus the dry-run target.
    MAGNETSTUDIO_NO_SYSTEM_PRINTERS=1 hides the system printers (tests, demos): a CI machine's default
    "Microsoft Print to PDF" opens a Save dialog and blocks the print forever."""
    import os
    if os.environ.get("MAGNETSTUDIO_NO_SYSTEM_PRINTERS") == "1":
        return [DRY_RUN_PRINTER] if include_dry_run else []
    names = list(QPrinterInfo.availablePrinterNames())
    default = QPrinterInfo.defaultPrinterName()
    if default in names:
        names.remove(default)
        names.insert(0, default)
    if include_dry_run:
        names.append(DRY_RUN_PRINTER)
    return names


def is_printer_available(printer_name: str) -> bool:
    if is_dry_run(printer_name):
        return True
    return not QPrinterInfo.printerInfo(printer_name).isNull()


def printer_properties_command(printer_name: str | None, platform: str | None = None) -> list[str] | None:
    """The command that opens the printer driver's own settings ("Properties" / printing preferences:
    quality, finish, paper…) – what MagnetOti opens from the Windows print dialog. None for the PDF
    target. Windows: printing preferences of that printer (rundll32 printui.dll /e). macOS: Printers &
    Scanners. Linux: the CUPS page of the printer. Changes there become the driver defaults, which
    every later print job picks up."""
    import sys
    from urllib.parse import quote
    if is_dry_run(printer_name):
        return None
    platform = platform or sys.platform
    if platform.startswith("win"):
        return ["rundll32", "printui.dll,PrintUIEntry", "/e", "/n", printer_name]
    if platform == "darwin":
        return ["open", "/System/Library/PreferencePanes/PrintAndFax.prefPane"]
    return ["xdg-open", f"http://localhost:631/printers/{quote(printer_name)}"]


def media_size_mm(printer_name: str | None, nominal_mm: tuple[float, float], tolerance_mm: float = 12.0):
    """The printer driver's paper size that matches `nominal_mm` (e.g. Mitsubishi CP-D80DW "6x8" is
    158×206 mm, not 152×203). Returns (w, h) in mm, portrait, or None (PDF / no match)."""
    if is_dry_run(printer_name):
        return None
    info = QPrinterInfo.printerInfo(printer_name)
    if info.isNull():
        return None
    want = sorted(nominal_mm)
    best, best_d = None, tolerance_mm * 2
    for ps in info.supportedPageSizes():
        sz = ps.size(QPageSize.Unit.Millimeter)
        dims = sorted((sz.width(), sz.height()))
        d = abs(dims[0] - want[0]) + abs(dims[1] - want[1])
        if all(abs(a - b) <= tolerance_mm for a, b in zip(dims, want)) and d < best_d:
            best, best_d = (round(dims[0], 1), round(dims[1], 1)), d
    return best


# ---------------------------------------------------------------- pages

def _pil_to_qimage(img: Image.Image) -> QImage:
    rgb = img.convert("RGB")
    data = rgb.tobytes("raw", "RGB")
    # .copy() so the QImage owns its memory after `data` goes away
    return QImage(data, rgb.width, rgb.height, 3 * rgb.width, QImage.Format.Format_RGB888).copy()


def _driver_page_size(printer_name: str | None, w_mm: float, h_mm: float) -> QPageSize | None:
    """The driver's own QPageSize for this sheet (so a dye-sub printer gets its real 6x8 media)."""
    if is_dry_run(printer_name):
        return None
    info = QPrinterInfo.printerInfo(printer_name)
    want = sorted((w_mm, h_mm))
    for ps in ([] if info.isNull() else info.supportedPageSizes()):
        sz = ps.size(QPageSize.Unit.Millimeter)
        if all(abs(a - b) <= 2.0 for a, b in zip(sorted((sz.width(), sz.height())), want)):
            return ps
    return None


def _page_layout_for(img: Image.Image, mode: PrintMode, printer_name: str | None = None) -> QPageLayout:
    if mode == PrintMode.A4:
        size = QPageSize(QPageSize.PageSizeId.A4)
        orientation = QPageLayout.Orientation.Portrait
    elif mode == PrintMode.SHEET and (driver := _driver_page_size(
            printer_name, px_to_cm(img.width) * 10, px_to_cm(img.height) * 10)) is not None:
        size, orientation = driver, QPageLayout.Orientation.Portrait
    else:
        w_mm, h_mm = px_to_cm(img.width) * 10, px_to_cm(img.height) * 10
        short, long_ = sorted((w_mm, h_mm))
        size = QPageSize(QSizeF(short, long_), QPageSize.Unit.Millimeter,
                         f"Magnet {short:g}x{long_:g}mm", QPageSize.SizeMatchPolicy.ExactMatch)
        orientation = (QPageLayout.Orientation.Landscape if w_mm > h_mm
                       else QPageLayout.Orientation.Portrait)
    return QPageLayout(size, orientation, QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Millimeter)


def _make_printer(printer_name: str | None, pdf_path: Path | None, job_name: str) -> QPrinter:
    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    if pdf_path is not None:
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        printer.setOutputFileName(str(pdf_path))
    else:
        printer.setPrinterName(printer_name)
        if not printer.isValid():
            raise PrintError(f"המדפסת '{printer_name}' לא זמינה")
    printer.setResolution(DPI)
    printer.setFullPage(True)
    printer.setDocName(job_name)
    printer.setColorMode(QPrinter.ColorMode.Color)
    return printer


def orient_like(page: Image.Image, first: Image.Image) -> Image.Image:
    """The media is set up once, from the first page. A page with the other orientation (thermal mode:
    a landscape magnet after a portrait one) is turned 90° to fit it – otherwise it is shrunk into the
    portrait page with white bands."""
    if page.width == page.height or (page.width > page.height) == (first.width > first.height):
        return page
    return page.transpose(Image.Transpose.ROTATE_90)


# Real printers get every page as its own spool job: the printer starts on page 1 while page 2 is still
# being built, whatever the driver / spooler setting ("start printing after the last page is spooled"
# held a 75-page sheet job – and its ~1 GB spool file – until the end). A job stopped half-way also leaves
# exactly the finished pages printed. The PDF test target stays one file.
SPLIT_PRINTER_JOBS = True
SPLIT_PDF_JOBS = False        # tests: a PDF per page (name_001.pdf …) to see the per-page behaviour


def _draw_page(painter: QPainter, page, first) -> None:
    qimg = _pil_to_qimage(orient_like(page, first))
    target = QRectF(painter.viewport())
    # keep aspect ratio, center on the page
    scale = min(target.width() / qimg.width(), target.height() / qimg.height())
    w, h = qimg.width() * scale, qimg.height() * scale
    painter.drawImage(QRectF(target.x() + (target.width() - w) / 2,
                             target.y() + (target.height() - h) / 2, w, h), qimg)


def print_pages(pages, mode: PrintMode, printer_name: str | None = None,
                pdf_path: str | Path | None = None, job_name: str = "MagnetStudio",
                progress=None, should_cancel=None, total: int | None = None,
                on_sent=None, split_jobs: bool | None = None) -> int:
    """Render pages to a system printer or to a PDF file. Returns pages printed.

    pages: a list, or an iterator that builds them one at a time (PrintJob.iter_pages – the whole event
    is never in memory at once); total = expected count for progress when it is an iterator.
    progress(done, total), should_cancel() and on_sent(page index) are optional callbacks – on_sent runs
    once a page is handed over for good (its own spool job closed / drawn into the PDF).
    split_jobs: a spool job per page (default: real printers yes, PDF no).
    """
    it = iter(pages)
    first = next(it, None)
    if first is None:
        raise PrintError("אין מה להדפיס")
    total = total or (len(pages) if hasattr(pages, "__len__") else 0)
    pdf = Path(pdf_path) if pdf_path else None
    if pdf:
        pdf.parent.mkdir(parents=True, exist_ok=True)
    if split_jobs is None:
        split_jobs = SPLIT_PDF_JOBS if pdf else SPLIT_PRINTER_JOBS
    split = split_jobs
    layout = _page_layout_for(first, mode, None if pdf else printer_name)
    done = 0

    def sent(i: int, final: bool = True) -> None:
        nonlocal done
        done += 1
        if on_sent and final:
            on_sent(i)
        if progress:
            progress(done, max(total, done))

    if split:
        for i, page in enumerate(itertools.chain([first], it)):
            if should_cancel and should_cancel():
                break                        # pages already sent stay sent – the rest is not started
            name = job_name if total == 1 else f"{job_name} ({i + 1}/{max(total, i + 1)})"
            out = pdf.with_name(f"{pdf.stem}_{i + 1:03d}{pdf.suffix}") if pdf else None
            printer = _make_printer(printer_name, out, name)
            printer.setPageLayout(layout)
            painter = QPainter()
            if not painter.begin(printer):
                raise PrintError("לא ניתן להתחיל הדפסה – בדוק שהמדפסת מחוברת ופנויה")
            try:
                _draw_page(painter, page, first)
            finally:
                painter.end()                # closes this page's spool job → it can print now
            sent(i)
        return done

    # one document: its pages exist only once it is closed – they count as sent (on_sent) at the end,
    # and not at all when it was aborted / failed
    printer = _make_printer(printer_name, pdf, job_name)
    printer.setPageLayout(layout)
    painter = QPainter()
    if not painter.begin(printer):
        raise PrintError("לא ניתן להתחיל הדפסה – בדוק שהמדפסת מחוברת ופנויה")
    aborted = False
    try:
        for i, page in enumerate(itertools.chain([first], it)):
            if should_cancel and should_cancel():
                printer.abort()
                aborted = True
                break
            if i > 0 and not printer.newPage():
                raise PrintError("המדפסת דחתה עמוד חדש")
            _draw_page(painter, page, first)
            sent(i, final=False)
    finally:
        painter.end()  # always release the printer / spool handle
    if on_sent and not aborted:
        for i in range(done):
            on_sent(i)
    return done


def _unique_pdf(folder: Path, mode: PrintMode) -> Path:
    """dryrun_<mode>_<time>.pdf – with _2, _3… when several jobs finish in the same second (they overwrote
    each other)."""
    stem = f"dryrun_{mode.value}_{time.strftime('%Y%m%d_%H%M%S')}"
    pdf, n = folder / f"{stem}.pdf", 2
    while pdf.exists():
        pdf, n = folder / f"{stem}_{n}.pdf", n + 1
    return pdf


# ---------------------------------------------------------------- worker

class PrintWorker(QThread):
    """Runs one PrintJob off the GUI thread. Signals arrive on the GUI thread."""

    status = pyqtSignal(str)            # human-readable step
    progress = pyqtSignal(int, int)     # done, total
    succeeded = pyqtSignal(str)         # summary message (or PDF path)
    failed = pyqtSignal(str)            # error message

    def __init__(self, job: PrintJob, parent=None):
        super().__init__(parent)
        self.job = job
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def _describe(self) -> str:
        j = self.job
        files = ", ".join(Path(p).name for p in j.photo_paths) or f"{len(j.images)} image(s)"
        return (f"[{j.tag or '-'}] {files} → {j.printer_name or 'PDF'} ({j.mode.value}, ×{j.copies}, "
                f"frame={Path(j.frame_path).name if j.frame_path else 'none'})")

    def run(self) -> None:
        job = self.job
        t0 = time.perf_counter()
        log.info("Print start %s", self._describe())
        try:
            if not is_printer_available(job.printer_name):
                raise PrintError(f"המדפסת '{job.printer_name}' לא זמינה")
            self.status.emit("מכין עמודים…")
            # pages are built one by one while printing (PrintJob.iter_pages) – not all in memory; the
            # card ids of every page that went out are recorded (job.sent_owners) – a job stopped
            # half-way counts exactly what printed
            job.sent_owners, job.sent_pages = [], 0
            owners: list[list[str]] = []

            def pages():
                for page, ids in job.iter_pages(cancelled=lambda: self._cancel):
                    owners.append(ids)
                    yield page

            if job.stream is not None:
                # pages from the preview's builder: it may end with none of the chosen ones (fewer pages
                # than estimated, all photos unreadable – it reports that itself) → nothing to send is
                # not a print error
                it = pages()
                first = next(it, None)
                if first is None:
                    log.info("Preview print: no page came from the builder – nothing sent")
                    self.succeeded.emit("לא נשלחו דפים")
                    return
                page_iter = itertools.chain([first], it)
            else:
                page_iter = pages()

            def on_sent(i: int) -> None:
                job.sent_owners.extend(o for o in owners[i] if o)
                job.sent_pages += 1

            total = job.page_count()
            self.progress.emit(0, total)

            pdf = None
            if is_dry_run(job.printer_name):
                pdf = _unique_pdf(Path(job.out_dir or paths.default_output_dir()), job.mode)
                self.status.emit("שומר ל-PDF…")
            else:
                self.status.emit(f"שולח ל-{job.printer_name}…")

            done = print_pages(page_iter, job.mode, job.printer_name, pdf, job.job_name,
                               progress=lambda d, t: self.progress.emit(d, t),
                               should_cancel=lambda: self._cancel, total=total, on_sent=on_sent)
            secs = time.perf_counter() - t0
            if self._cancel:
                log.warning("Print cancelled %s", self._describe())
                self.failed.emit("ההדפסה בוטלה")
            elif pdf:
                log.info("Print done in %.1fs: %d page(s) → %s", secs, done, pdf)
                self.succeeded.emit(f"נשמר: {pdf}")
            else:
                log.info("Print done in %.1fs: %d page(s) spooled to %s", secs, done, job.printer_name)
                self.succeeded.emit(f"נשלחו {done} עמודים ל-{job.printer_name}")
        except PrintError as e:
            log.error("Print failed %s: %s", self._describe(), e)
            self.failed.emit(str(e))
        except FileNotFoundError as e:
            log.error("Print failed %s: file not found %s", self._describe(), e.filename)
            self.failed.emit(f"הקובץ לא נמצא: {Path(e.filename or '').name}")
        except Exception as e:  # never let the thread die silently
            from PIL import UnidentifiedImageError
            if isinstance(e, UnidentifiedImageError):
                log.error("Print failed %s: not a valid image", self._describe())
                self.failed.emit("הקובץ אינו תמונה תקינה")
            else:
                log.exception("Print failed %s", self._describe())  # full traceback in the log
                self.failed.emit(f"שגיאת הדפסה: {e}")
