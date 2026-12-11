"""Print jobs – the Qt-free half of printing.

PrintJob describes what to print; build_pages turns its images into printer pages (sheet: rows ×
cols on e.g. 15x20 paper – the main mode; thermal: one page per magnet; A4: best-fit sheets);
save_print_file writes a print-ready 300 DPI JPEG.
The Qt half (QPrinter, PrintWorker) is magnetstudio/services/printer.py.
"""
from __future__ import annotations

import logging
import os
import shutil
import sys
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from PIL import Image

from magnetstudio.core.layout import build_a4_sheets, build_grid_sheets
from magnetstudio.core.sizes import DPI

log = logging.getLogger(__name__)

DRY_RUN_PRINTER = "שמירה לקובץ PDF (בדיקה)"


class PrintMode(str, Enum):
    SHEET = "sheet"        # rows × cols on a printer sheet (15x20 dye-sub: 2×2 magnets 7.5x10)
    THERMAL = "thermal"    # one magnet per page
    A4 = "a4"              # A4, best-fit with auto orientation


class PrintError(RuntimeError):
    """Raised for any print failure; the message is shown to the user."""



def is_dry_run(printer_name: str | None) -> bool:
    return not printer_name or printer_name == DRY_RUN_PRINTER



def magnets_per_page(mode: PrintMode, magnet_px: tuple[int, int] | None = None, **layout_opts) -> int:
    """How many magnets one printed page holds in this mode."""
    if mode == PrintMode.THERMAL:
        return 1
    if mode == PrintMode.SHEET:
        from magnetstudio.core.layout import SheetSpec
        return SheetSpec.from_opts(layout_opts).per_sheet
    from magnetstudio.core.layout import plan_grid
    try:
        return plan_grid(magnet_px or (886, 1181), layout_opts.get("margin_cm", 0.3),
                         layout_opts.get("gap_cm", 0.2)).per_page
    except ValueError:
        return 1


def build_pages(images: list[Image.Image], mode: PrintMode, **layout_opts) -> list[Image.Image]:
    """Sheet: rows × cols grid. Thermal: one page per magnet. A4: best-fit sheets.
    layout_opts["gamma"] (printer colour management) is applied to the finished pages – the same pages
    go to the printer, the print preview and "download JPEG"."""
    if mode == PrintMode.THERMAL:
        pages = list(images)
    elif mode == PrintMode.SHEET:
        pages = build_grid_sheets(images, **layout_opts)
    else:
        pages = build_a4_sheets(images, **{k: v for k, v in layout_opts.items()
                                           if k in ("margin_cm", "gap_cm", "crop_marks", "allow_rotate")})
    gamma = float(layout_opts.get("gamma") or 1.0)
    if abs(gamma - 1.0) >= 1e-3:
        from magnetstudio.core.framer import apply_gamma
        pages = [apply_gamma(p, gamma) for p in pages]
    return pages


# A photo that can't be read: missing, not an image, cut off (copy not finished), absurdly big
UNREADABLE = (OSError, ValueError, SyntaxError, MemoryError, Image.DecompressionBombError)


def unreadable_reason(e: BaseException) -> str:
    """Short Hebrew reason for the card / toast."""
    if isinstance(e, FileNotFoundError):
        return "הקובץ לא נמצא"
    if isinstance(e, (MemoryError, Image.DecompressionBombError)):
        return "התמונה גדולה מדי"
    if "truncated" in str(e):
        return "הקובץ חתוך (לא הועתק עד הסוף)"
    return "הקובץ אינו תמונה תקינה"


def render_threads() -> int:
    """Threads that render magnets for one job: one per core, at most 4 (more only adds memory).
    MAGNETSTUDIO_RENDER_THREADS overrides (1 = the old one-at-a-time)."""
    env = os.environ.get("MAGNETSTUDIO_RENDER_THREADS", "")
    if env.isdigit() and int(env) > 0:
        return int(env)
    if hasattr(os, "process_cpu_count"):                 # 3.13+: the cores this process may use
        cores = os.process_cpu_count()
    elif hasattr(os, "sched_getaffinity"):
        cores = len(os.sched_getaffinity(0))
    else:
        cores = os.cpu_count()
    return max(1, min(4, cores or 1))


def lower_thread_priority() -> None:
    """Render threads below the window: on a 2-core computer the window stays responsive while all
    cores build pages."""
    try:
        if sys.platform == "win32":
            import ctypes
            k32 = ctypes.windll.kernel32
            k32.SetThreadPriority(k32.GetCurrentThread(), -1)       # THREAD_PRIORITY_BELOW_NORMAL
        elif sys.platform.startswith("linux"):
            os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 5)
    except Exception:  # noqa: BLE001 – a priority hint only
        pass


class PageStream:
    """Pages handed from the preview's page builder to a print job while they are still being built:
    "Print" in the preview starts at once and the printer gets page 3 as soon as it exists. Thread-safe
    (builder thread puts, print worker waits). close() when the builder ends – a page never put is then
    never coming."""

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._pages: dict[int, tuple] = {}
        self._closed = False

    def put(self, index: int, page, owners) -> None:
        with self._cond:
            self._pages[index] = (page, list(owners))
            self._cond.notify_all()

    def close(self) -> None:
        with self._cond:
            self._closed = True
            self._cond.notify_all()

    @property
    def closed(self) -> bool:
        return self._closed

    def wait(self, index: int, cancelled=None, timeout: float | None = None):
        """→ (page, owners), or None when it will never come (closed / cancelled / timeout)."""
        end = None if timeout is None else time.monotonic() + timeout
        with self._cond:
            while index not in self._pages and not self._closed:
                if cancelled is not None and cancelled():
                    return None
                if end is not None and time.monotonic() >= end:
                    return None
                self._cond.wait(0.2)
            return self._pages.get(index)


@dataclass
class PageFile:
    """A finished printer page kept on disk (lossless PNG) instead of in memory. The print preview held
    every page of the event at full resolution – 12.5 MB each for 15x20, 75 pages ≈ 1 GB, 150 pages
    over 2 GB: too much for an old 4 GB computer. `thumb` is the small picture the preview shows (the
    dialog drops it once it has its own copy)."""
    path: str
    thumb: Image.Image | None = None


PREVIEW_SIDE = 720       # the preview's page pictures (zoom goes to 900 – slightly scaled up at the very end)


def spill_page(page: Image.Image, folder: str | Path, index: int) -> PageFile:
    """Page → PNG in `folder` (compress level 1: ~140 ms, ~6.5 MB, lossless – exactly what was previewed
    gets printed) + its preview picture."""
    from PIL import ImageOps
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"page_{index + 1:04d}.png"
    page.save(path, compress_level=1, dpi=(DPI, DPI))
    return PageFile(str(path), ImageOps.contain(page, (PREVIEW_SIDE, PREVIEW_SIDE), Image.Resampling.LANCZOS))


def open_page(page: "Image.Image | PageFile") -> Image.Image:
    """A page in memory as is; a PageFile read back from disk."""
    if not isinstance(page, PageFile):
        return page
    img = Image.open(page.path)
    img.load()                                # reads it all and closes the file
    img.info["dpi"] = (DPI, DPI)
    return img


def discard_pages(folder: str | Path | None) -> None:
    """Delete a PageFile folder (job printed, preview closed …). Never raises."""
    if folder:
        shutil.rmtree(folder, ignore_errors=True)


def clean_page_cache(root: str | Path, older_than_s: float = 2 * 3600) -> int:
    """At startup: page folders left behind by a crash / power cut. Recent ones stay – another running
    copy of the app may still be printing them. → folders removed."""
    root, n = Path(root), 0
    if not root.is_dir():
        return 0
    now = time.time()
    for d in root.iterdir():
        try:
            if d.is_dir() and now - d.stat().st_mtime > older_than_s:
                shutil.rmtree(d, ignore_errors=True)
                n += 1
        except OSError:
            pass
    return n


def save_print_file(img: Image.Image, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # 4:4:4 – no chroma subsampling: thin coloured lines (frame ornaments, text) stay sharp in print
    img.save(path, dpi=(DPI, DPI), quality=95, subsampling=0)
    return path


@dataclass
class PrintJob:
    """Either pass ready `images`, or `photo_paths` + `magnet_size` (+ `frame_path`)
    and the worker will fit/frame them in the background thread."""
    mode: PrintMode
    printer_name: str
    images: list[Image.Image] = field(default_factory=list)
    photo_paths: list[str | Path] = field(default_factory=list)
    magnet_size: str | None = None
    frame_path: str | Path | None = None
    frame_landscape_path: str | Path | None = None   # PNG for landscape photos (frame_path = portrait)
    photo_copies: list[int] = field(default_factory=list)   # per photo; overrides `copies` when given
    pages_ready: bool = False        # `images` are finished printer pages (from the print preview)
    magnets: int | None = None       # magnet count when pages_ready (for the counters)
    photo_filter: object = None      # e.g. the print enhancer, applied after crop, before frame
    copies: int = 1
    out_dir: str | Path = ""        # "" → paths.default_output_dir()
    job_name: str = "MagnetStudio"
    layout_opts: dict = field(default_factory=dict)
    tag: str = ""                    # caller's id (e.g. queue card) – not used by the printer
    border_px: int = 0               # plain border instead of a frame (enlargements)
    kind: str = "magnet"             # "magnet" | "enlarge" – only magnets count on the magnet counter
    meta: dict = field(default_factory=dict)   # caller data (e.g. enlargement copies per card)
    event_date: str = ""             # shown on the date line of JSON frames (templates.with_event_date)
    scratch_dir: str = ""            # PageFile folder of these pages – deleted when the job is done
    # photo index → why it was left out (unreadable / half-copied file). Filled while printing: in a batch
    # one bad photo is skipped and the others print (it used to stop the job half-way, with the pages
    # before it already printed but nothing marked as printed)
    skipped: dict = field(default_factory=dict)
    # pages_ready: card ids on each page (images[i]), or a PageStream the page builder is still filling –
    # the print starts while the later pages are being built (page_indices = which of its pages)
    page_owners: list = field(default_factory=list)
    stream: "PageStream | None" = None
    page_indices: list = field(default_factory=list)
    # filled by the print worker: card id of every magnet on a page that really went out, and how many
    # pages. A job stopped half-way (cancel, error) counts what printed – not nothing, not everything.
    sent_owners: list | None = None
    sent_pages: int = 0

    def _copies_for(self, i: int) -> int:
        if self.photo_copies:
            return max(0, int(self.photo_copies[i])) if i < len(self.photo_copies) else 0
        return max(1, self.copies)

    def skipped_ids(self) -> list[str]:
        """Card ids of the skipped photos (tag / meta["ids"] are in photo order)."""
        ids = list(self.meta.get("ids") or (self.tag.split(",") if self.tag else []))
        return [ids[i] for i in self.skipped if i < len(ids)]

    def skipped_copies(self) -> int:
        return sum(self._copies_for(i) for i in self.skipped)

    def magnet_count(self) -> int:
        if self.magnets is not None:
            return self.magnets
        if self.photo_copies and self.photo_paths:
            return len(self.images) * max(1, self.copies) + sum(self._copies_for(i) for i in range(len(self.photo_paths)))
        n = len(self.images) + (1 if self.photo_paths and str(self.frame_path or "").lower().endswith(".json")
                                else len(self.photo_paths))
        return n * max(1, self.copies)

    def _rendered(self, todo: list[int]):
        """(i, magnet – or the UNREADABLE exception) for the photos in `todo`, in that order. Rendered by
        render_threads() threads a few photos ahead: JPEG decoding and resizing release Python's GIL, so
        on a 4-core computer pages are ready ~2.5× sooner (text rendering never releases it – the shared
        fonts stay safe). Leaving early cancels what has not started."""
        workers = render_threads()
        if workers <= 1 or len(todo) <= 1:
            for i in todo:
                try:
                    yield i, self._render_one(i, self.photo_paths[i])
                except UNREADABLE as e:
                    yield i, e
            return
        pool = ThreadPoolExecutor(workers, thread_name_prefix="render", initializer=lower_thread_priority)
        pending: deque = deque()
        it = iter(todo)

        def submit_next() -> None:
            i = next(it, None)
            if i is not None:
                pending.append((i, pool.submit(self._render_one, i, self.photo_paths[i])))

        try:
            for _ in range(workers * 2):                  # a few ahead – bounded memory
                submit_next()
            while pending:
                i, fut = pending.popleft()
                try:
                    out = fut.result()
                except UNREADABLE as e:
                    out = e
                submit_next()
                yield i, out
                del out
        finally:
            # leaving early (cancel, window closed): wait for the magnets already rendering (≤ one each) –
            # render threads must not outlive the job (seen: they still ran the next test's GUI on Windows)
            pool.shutdown(wait=True, cancel_futures=True)

    def _render_one(self, i: int, path) -> Image.Image:
        """One finished print. Enlargements: meta["framed"][i] says whether photo i gets the magnet frame
        (scaled up whole, see framer.render_enlargement) or a plain border."""
        from magnetstudio.core.framer import render_enlargement, render_magnet
        if self.kind == "enlarge":
            framed = self.meta.get("framed") or []
            on = i < len(framed) and bool(framed[i])
            return render_enlargement(path, self.magnet_size, self.frame_path if on else None, self.photo_filter,
                                      self.frame_landscape_path if on else None, self.border_px,
                                      self.meta.get("frame_size") or "7.5x10", self.event_date or None)
        return render_magnet(path, self.magnet_size, self.frame_path, self.photo_filter,
                             frame_landscape=self.frame_landscape_path, border_px=self.border_px,
                             event_date=self.event_date or None)

    def iter_pages(self, progress=None, cancelled=None):
        """Finished printer pages one at a time → (page, card ids of the magnets on it).

        Streams: each magnet is rendered once, placed on its page, and dropped when the page is full –
        memory stays at about one page instead of every magnet of the event (100 photos took ~800 MB).
        Pages are filled in the same order as build_pages(render_images()), so the result is identical.
        progress(photos done, photos total). cancelled() → True stops waiting for a page still being built."""
        if self.pages_ready and self.stream is not None:
            for i in self.page_indices:          # pages of the preview – waits for the ones still being built
                got = self.stream.wait(i, cancelled)
                if got is None:                  # the builder ended without it (fewer pages / failed / cancel)
                    return
                yield open_page(got[0]), list(got[1])
            return
        if self.pages_ready:
            for i, page in enumerate(self.images):
                yield open_page(page), (self.page_owners[i] if i < len(self.page_owners) else [])
            return
        from magnetstudio.core.framer import is_template
        if is_template(self.frame_path) and not self.photo_copies and len(self.photo_paths) > 1:
            # one strip magnet from all photos – small, the old path is fine (every card is on it)
            strip_ids = [t for t in (self.tag.split(",") if self.tag else []) if t]
            for page in build_pages(self.render_images(), self.mode, **self.layout_opts):
                yield page, strip_ids
            return
        ids = list(self.meta.get("ids") or (self.tag.split(",") if self.tag else []))
        buf: list[tuple[Image.Image, str]] = [(img, "") for img in self.images for _ in range(max(1, self.copies))]
        per = None
        total = len(self.photo_paths)

        def flush(n):
            chunk = buf[:n]
            del buf[:n]
            for page in build_pages([m for m, _ in chunk], self.mode, **self.layout_opts):
                yield page, [o for _, o in chunk]

        rendered = self._rendered([i for i in range(total) if self._copies_for(i)])
        try:
            for i, path in enumerate(self.photo_paths):
                n = self._copies_for(i)
                if n:
                    _, magnet = next(rendered)           # in photo order, however many threads render
                    if isinstance(magnet, BaseException):
                        if total == 1:
                            raise magnet                 # a single photo: the job fails, as before
                        self.skipped[i] = unreadable_reason(magnet)
                        log.warning("Skipped unreadable photo %s: %s", path, magnet)
                        if progress:
                            progress(i + 1, total)
                        continue
                    buf.extend([(magnet, ids[i] if i < len(ids) else "")] * n)
                    del magnet
                    if per is None:
                        per = max(1, magnets_per_page(self.mode, buf[-1][0].size, **self.layout_opts))
                    while len(buf) >= per:
                        yield from flush(per)
                if progress:
                    progress(i + 1, total)
        finally:
            rendered.close()                             # stopped early → no more renders start
        if buf:
            per = per or max(1, magnets_per_page(self.mode, buf[0][0].size, **self.layout_opts))
            while buf:
                yield from flush(min(per, len(buf)))
        elif per is None and self.skipped:           # every photo was unreadable – nothing to print
            raise PrintError("אף תמונה לא נקראה – " + next(iter(self.skipped.values())))

    def per_page(self) -> int:
        """Magnets on a full page of this job."""
        from magnetstudio.core.sizes import get_size
        try:
            px = get_size(self.magnet_size).size_px
        except ValueError:
            px = None
        return max(1, magnets_per_page(self.mode, px, **self.layout_opts))

    def page_count(self) -> int:
        """Pages this job will print (for progress; exact for sheets / thermal)."""
        if self.pages_ready:
            return len(self.page_indices) if self.stream is not None else len(self.images)
        return -(-(self.magnet_count() - self.skipped_copies()) // self.per_page())

    def predict_page_owners(self, n_pages: int, known: dict | None = None) -> list[list[str]]:
        """Card ids on each page as iter_pages lays them out – pages already built as they are (`known`),
        the rest from the same sequence (photo order × copies, unreadable photos left out). Used to mark
        the cards of a preview job whose later pages are still being built; the counting itself uses
        sent_owners (what really printed)."""
        known = known or {}
        ids = list(self.meta.get("ids") or (self.tag.split(",") if self.tag else []))
        seq = [ids[i] if i < len(ids) else "" for i in range(len(self.photo_paths)) if i not in self.skipped
               for _ in range(self._copies_for(i))]
        per = self.per_page()
        return [list(known[k]) if k in known else seq[k * per:(k + 1) * per] for k in range(n_pages)]

    def render_images(self) -> list[Image.Image]:
        if self.pages_ready:
            return [open_page(p) for p in self.images]
        out = [img for img in self.images for _ in range(max(1, self.copies))]
        if not self.photo_paths:
            return out
        from magnetstudio.core.framer import is_template, render_magnet
        if is_template(self.frame_path) and not self.photo_copies:
            # one magnet per job; all photos fill the template's slots (strip)
            magnet = render_magnet(self.photo_paths, self.magnet_size, self.frame_path, self.photo_filter,
                                   event_date=self.event_date or None)
            return out + [magnet] * max(1, self.copies)
        for i, p in enumerate(self.photo_paths):
            n = self._copies_for(i)
            if n:
                magnet = self._render_one(i, p)
                out += [magnet] * n
        return out
