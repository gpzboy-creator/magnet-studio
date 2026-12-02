r"""MagnetStudio stress test – speed, memory, stability and UI responsiveness under event-sized load.

Run from the repo (the app does not need to be installed; needs numpy + psutil – `pip install -e ".[dev]"`).
Windows, with the .venv that run.bat made:  .venv\Scripts\python tools\stress_test.py
    python tools/stress_test.py                     # 120 camera-size photos, 4 print cycles
    python tools/stress_test.py --photos 300 --cycles 5 --mp 24
    python tools/stress_test.py --old-pc            # Linux: 1 core, half of it busy – an old laptop

Everything runs in a temporary data folder (MAGNETSTUDIO_HOME) – real settings, history and printers are
never touched; printing goes to PDF files that are deleted at the end. The report ends with PASS/FAIL
lines against budgets meant for an old 2-core laptop with 4 GB RAM.
"""
from __future__ import annotations

import argparse
import gc
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def parse_args():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--photos", type=int, default=120, help="number of photos (default 120)")
    ap.add_argument("--mp", type=float, default=24, help="megapixels per photo (default 24 = 6000x4000)")
    ap.add_argument("--cycles", type=int, default=4, help="print cycles for the leak check (default 4)")
    ap.add_argument("--copies", type=int, default=1, help="copies per photo (default 1)")
    ap.add_argument("--old-pc", action="store_true",
                    help="Linux: one CPU core, half of it taken by a busy process – about a 10-year-old laptop")
    ap.add_argument("--keep", action="store_true", help="keep the temporary folder")
    ap.add_argument("--show", action="store_true", help="show the window (default: offscreen)")
    ap.add_argument("--make-photos", metavar="DIR", help=argparse.SUPPRESS)   # internal: child process
    return ap.parse_args()


ARGS = parse_args()
BURNER = None
if ARGS.old_pc and hasattr(os, "sched_setaffinity") and not ARGS.make_photos:
    CORE = sorted(os.sched_getaffinity(0))[0]
    os.sched_setaffinity(0, {CORE})
    import subprocess
    # a busy loop on the same core: the app gets about half of one core
    BURNER = subprocess.Popen([sys.executable, "-c", f"import os; os.sched_setaffinity(0, {{{CORE}}})\nwhile 1: pass"])
if not ARGS.show:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
TMP = Path(tempfile.mkdtemp(prefix="magnet_stress_"))
os.environ["MAGNETSTUDIO_HOME"] = str(TMP / "home")
os.environ["MAGNETSTUDIO_NO_SYSTEM_PRINTERS"] = "1"

try:
    import numpy  # noqa: E402, F401
    import psutil  # noqa: E402
except ImportError:
    sys.exit('Missing numpy / psutil – install them once:  python -m pip install numpy psutil   '
             '(or: pip install -e ".[dev]")')

PROC = psutil.Process()


def rss() -> float:
    return PROC.memory_info().rss / 2**20


class Sampler(threading.Thread):
    """Peak memory (RSS) in the background, every 20 ms."""

    def __init__(self):
        super().__init__(daemon=True)
        self.peak = rss()
        self._run = True

    def run(self):
        while self._run:
            self.peak = max(self.peak, rss())
            time.sleep(0.02)

    def reset(self) -> float:
        self.peak = rss()
        return self.peak

    def stop(self):
        self._run = False


# ---------------------------------------------------------------- photos like a real camera's
def make_photos(folder: Path, n: int, mp: float) -> list[str]:
    """Camera-like JPEGs: full resolution, real texture (noise + gradients, so the JPEG is 5-12 MB like a
    real photo and decoding costs what it costs), a third landscape, some with EXIF rotation."""
    import numpy as np
    from PIL import Image
    folder.mkdir(parents=True)
    w = int((mp * 1e6 * 1.5) ** 0.5)
    h = int(w / 1.5)
    rng = np.random.default_rng(1)
    base = []
    for k in range(4):                       # 4 distinct textures, reused (generation is the slow part)
        y, x = np.mgrid[0:h, 0:w].astype(np.float32)
        g = (np.stack([x / w, y / h, (x + y) / (w + h)], -1) * 200 + 25 + k * 7)
        g += rng.normal(0, 18, (h, w, 3)).astype(np.float32)
        base.append(Image.fromarray(np.clip(g, 0, 255).astype(np.uint8)))
    out = []
    for i in range(n):
        img = base[i % 4]
        p = folder / f"DSC_{i:04d}.jpg"
        if i % 3 == 0:                       # landscape as stored
            img.save(p, quality=92)
        else:                                # portrait: stored landscape + EXIF "rotate 90" (camera style)
            exif = Image.Exif()
            exif[0x0112] = 6
            img.save(p, quality=92, exif=exif)
        out.append(str(p))
    return out


# ---------------------------------------------------------------- UI responsiveness
class Heartbeat:
    """A 20 ms timer on the GUI thread; any gap far above 20 ms is the UI frozen for that long."""

    def __init__(self):
        from PyQt6.QtCore import QTimer
        self.timer = QTimer()
        self.timer.setInterval(20)
        self.timer.timeout.connect(self._tick)
        self.reset()
        self.timer.start()

    def _tick(self):
        now = time.perf_counter()
        gap = (now - self.last) * 1000
        self.last = now
        self.max_gap = max(self.max_gap, gap)
        if gap > 250:
            self.stalls += 1

    def reset(self):
        self.last = time.perf_counter()
        self.max_gap = 0.0
        self.stalls = 0


def pump_until(cond, timeout: float) -> bool:
    from PyQt6.QtCore import QEventLoop, QTimer
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        loop = QEventLoop()
        QTimer.singleShot(20, loop.quit)
        loop.exec()
    return cond()


def open_files() -> int:
    try:
        return len(PROC.open_files())
    except psutil.Error:
        return -1


# ---------------------------------------------------------------- the run
RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str) -> None:
    RESULTS.append((name, ok, detail))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}: {detail}", flush=True)


def main() -> int:
    cores = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count()
    print(f"MagnetStudio stress test – {ARGS.photos} photos × {ARGS.mp:g} MP, {ARGS.cycles} cycles, "
          f"{cores} CPU core(s){' at ~50 % (old PC)' if BURNER else ''}, "
          f"{psutil.virtual_memory().total / 2**30:.1f} GB RAM", flush=True)
    t = time.perf_counter()
    import subprocess
    subprocess.run([sys.executable, __file__, "--make-photos", str(TMP / "photos"), "--photos", str(ARGS.photos),
                    "--mp", str(ARGS.mp)], check=True)
    photos = sorted(str(p) for p in (TMP / "photos").glob("*.jpg"))
    size_mb = sum(os.path.getsize(p) for p in photos) / 2**20
    print(f"  photos ready: {size_mb:.0f} MB on disk ({time.perf_counter() - t:.0f} s to generate)\n", flush=True)
    # a real launch of the app, as its own process: to the window, then it closes itself
    env = dict(os.environ, MAGNETSTUDIO_EXIT_AFTER_MS="1")
    launches = []
    for _ in range(2):                         # 1st = cold-ish (files not cached yet), 2nd = warm
        t = time.perf_counter()
        subprocess.run([sys.executable, "-m", "magnetstudio"], env=env, cwd=ROOT, check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
        launches.append(time.perf_counter() - t)
    gc.collect()
    sampler = Sampler()
    sampler.start()
    base = rss()

    # 1) startup -------------------------------------------------------------------------
    t0 = time.perf_counter()
    from PyQt6.QtWidgets import QApplication

    import magnetstudio  # noqa: F401 – FriBiDi before Pillow, like the app
    from magnetstudio.core.memory import tune_allocator
    tune_allocator()                                           # as the app does at startup
    from magnetstudio.ui import theme
    app = QApplication.instance() or QApplication([])
    theme.set_mode("light")
    theme.apply_theme(app)
    from magnetstudio.core.settings import load_settings
    from magnetstudio.ui.main_window import MainWindow
    settings = load_settings()
    settings.update(output_folder=str(TMP / "out"), start_copies=ARGS.copies, event_date="1.1.2026")
    win = MainWindow(settings)
    win._ask_reprint = lambda printed, fresh: "all"
    win._ask_event_date = lambda frame=None: "1.1.2026"
    win._date_ok = True
    win.resize(1366, 768)                    # an old laptop's screen
    win.show()
    app.processEvents()
    startup = time.perf_counter() - t0
    idle = rss()
    print("1) Startup")
    check("launch", launches[0] < 8, f"{launches[0]:.1f} s first launch, {launches[1]:.1f} s again "
          "(python -m magnetstudio → window → closed)")
    check("startup", startup < 3, f"{startup:.1f} s to a window in this process")
    check("idle memory", idle - base < 250, f"{idle:.0f} MB RSS ({idle - base:+.0f} MB for the app)")

    hb = Heartbeat()

    # 2) add photos ----------------------------------------------------------------------
    print(f"\n2) Adding {len(photos)} photos")
    sampler.reset()
    t = time.perf_counter()
    win._add_files(photos, "manual")          # one call, like dropping the files on the window
    app.processEvents()                       # + the first layout / paint of all the cards
    add_s = time.perf_counter() - t
    hb.reset()
    t_add = time.perf_counter()
    thumbs_ok = pump_until(lambda: all(c._pix is not None for c in win.grid.cards.values()), 60 + 3 * len(photos))
    thumb_s = time.perf_counter() - t_add
    check("add to grid", add_s < max(1.0, len(photos) * 0.01),
          f"{add_s:.2f} s for {len(photos)} cards incl. first paint ({add_s / len(photos) * 1000:.1f} ms each; "
          "wait cursor shown)")
    check("thumbnails", thumbs_ok, f"{thumb_s:.1f} s for all ({thumb_s / len(photos) * 1000:.0f} ms per photo)")
    check("UI while thumbnails render", hb.max_gap < 500,
          f"longest freeze {hb.max_gap:.0f} ms, {hb.stalls} freezes over 250 ms")
    per = (rss() - idle) / len(photos) * 1024
    check("memory, thumbnails", sampler.peak - base < 600,
          f"peak {sampler.peak:.0f} MB, now {rss():.0f} MB (~{per:.0f} KB per photo on screen)")

    # 3) frame change (JSON template with text + graphics) ---------------------------------
    print("\n3) Frame change → every thumbnail again")
    idx = next((i for i in range(win.frame_box.count())
                if str(win.frame_box.itemData(i) or "").endswith("sample_olive_7.5x10.json")), 0)
    sampler.reset()
    hb.reset()
    t = time.perf_counter()
    win.frame_box.setCurrentIndex(idx)
    pump_until(lambda: False, 0.5)            # the re-render is debounced
    ok = pump_until(lambda: win.thumbs.generation > 0 and not win.thumbs.isRunning()
                    and all(c._pix is not None for c in win.grid.cards.values()), 60 + 3 * len(photos))
    frame_s = time.perf_counter() - t
    check("frame change", ok, f"{frame_s:.1f} s ({frame_s / len(photos) * 1000:.0f} ms per photo) – "
          f"frame: {Path(str(win.frame_box.currentData())).name}")
    check("UI during frame change", hb.max_gap < 500, f"longest freeze {hb.max_gap:.0f} ms")

    # 4) print cycles (to PDF) – speed, peak memory, leaks ----------------------------------
    print(f"\n4) Printing ({ARGS.cycles} cycles, every photo × {ARGS.copies}, 15x20 sheets 2×2 → PDF)")
    from magnetstudio.services.print_queue import Stage
    after = []
    threads0, files0 = threading.active_count(), open_files()
    for cycle in range(ARGS.cycles):
        sampler.reset()
        hb.reset()
        win._print_lock_until = 0
        t = time.perf_counter()
        win._print_all("print")
        ok = pump_until(lambda: not win.queue.is_busy and win.queue.active_job is None, 120 + 6 * len(photos))
        dt = time.perf_counter() - t
        failed = sum(1 for i in win.queue.items.values() if i.stage == Stage.FAILED)
        pdfs = list((TMP / "out").glob("*.pdf"))
        gc.collect()
        pump_until(lambda: False, 2.0)            # threads that end when idle
        after.append(rss())
        n_pages = -(-len(photos) * ARGS.copies // 4)
        print(f"  cycle {cycle + 1}: {dt:.1f} s ({dt / n_pages:.2f} s/page), peak {sampler.peak:.0f} MB, "
              f"after {after[-1]:.0f} MB, freeze {hb.max_gap:.0f} ms, {len(pdfs)} PDF, {failed} failed", flush=True)
        if cycle == 0:
            check("print finished", ok and not failed, f"{n_pages} pages in {dt:.1f} s")
            check("memory while printing", sampler.peak - base < 900, f"peak {sampler.peak:.0f} MB")
            check("UI while printing", hb.max_gap < 500, f"longest freeze {hb.max_gap:.0f} ms")
        for f in pdfs:
            f.unlink()
    if len(after) >= 3:
        # cycle 1 warms the memory allocator up (its pools grow once); a leak keeps growing after that
        growth = after[-1] - after[1]
        check("memory leak (print cycles)", growth < 40, f"{growth:+.0f} MB from cycle 2 to {len(after)} "
              f"({' → '.join(f'{a:.0f}' for a in after)} MB)")
    check("threads left running", threading.active_count() <= threads0 + 1,
          f"{threads0} → {threading.active_count()} Python threads")
    if files0 >= 0:
        check("open files", open_files() <= files0 + 2, f"{files0} → {open_files()}")

    # 4b) "בחר דפים…" – every page built for the preview (real dialog, accepted at once) -----------
    print("\n4b) Print preview of every page (בחר דפים…)")
    import magnetstudio.ui.main_window as mw

    opened = {}

    class AutoPreview(mw.PrintPreviewDialog):
        """The real dialog: notes when it opened and when page 1 appeared, then "prints all" (which waits
        for the remaining pages, as a user pressing Print early would)."""
        def exec(self):
            opened["dialog"] = time.perf_counter()
            pump_until(lambda: self.tiles and self.tiles[0].ready, 120)
            opened["page1"] = time.perf_counter()
            self._finish("print")
            pump_until(lambda: self.result() == 1, 120 + 8 * len(photos))
            return self.result()

    real_preview, mw.PrintPreviewDialog = mw.PrintPreviewDialog, AutoPreview
    try:
        gc.collect()
        before = rss()
        sampler.reset()
        hb.reset()
        win._print_lock_until = 0
        t = time.perf_counter()
        win._print_all("preview")
        ok = pump_until(lambda: win._builder is None and not win.queue.is_busy and win.queue.active_job is None,
                        120 + 8 * len(photos))
        dt = time.perf_counter() - t
        from magnetstudio import paths
        left = list(paths.page_cache_dir().glob("*/*.png"))
        n_pages = -(-len(photos) * ARGS.copies // 4)
        check("preview: opens at once", opened["dialog"] - t < 1.0,
              f"window after {opened['dialog'] - t:.2f} s, page 1 after {opened['page1'] - t:.1f} s "
              f"(was: after every page was built)")
        check("preview: build + print", ok, f"{n_pages} pages in {dt:.1f} s")
        check("preview: memory", sampler.peak - before < 350,
              f"peak {sampler.peak:.0f} MB ({sampler.peak - before:+.0f} MB for {n_pages} pages – on disk, "
              "not in memory)")
        check("preview: UI", hb.max_gap < 800, f"longest freeze {hb.max_gap:.0f} ms (incl. building the dialog)")
        check("preview: temp pages deleted", not left, f"{len(left)} page files left")
        for f in (TMP / "out").glob("*.pdf"):
            f.unlink()
    finally:
        mw.PrintPreviewDialog = real_preview

    # 5) churn: remove and add photos again, toggle frames ---------------------------------
    print("\n5) Churn: remove all, add again, switch frames ×3")
    before = rss()
    for _ in range(3):
        for item_id in list(win.grid.order):
            win._remove_photo(item_id)
        pump_until(lambda: False, 0.3)
        win._add_files(photos[: max(10, len(photos) // 3)], "manual")
        win.frame_box.setCurrentIndex(0)
        pump_until(lambda: False, 0.4)
        win.frame_box.setCurrentIndex(idx)
        pump_until(lambda: all(c._pix is not None for c in win.grid.cards.values()), 120)
    gc.collect()
    pump_until(lambda: False, 2.0)
    check("memory leak (churn)", rss() - before < 80, f"{before:.0f} → {rss():.0f} MB")
    cards = len(win.findChildren(type(next(iter(win.grid.cards.values())))))
    check("removed cards freed", cards <= len(win.grid.cards) + len(win.enlarge_view.grid.cards),
          f"{cards} card widgets alive for {len(win.grid.cards)} photos")

    # 6) close ----------------------------------------------------------------------------
    t = time.perf_counter()
    win.close()
    app.processEvents()
    check("close", time.perf_counter() - t < 5, f"{time.perf_counter() - t:.1f} s")
    hb.timer.stop()
    sampler.stop()

    bad = [r for r in RESULTS if not r[1]]
    print(f"\n{len(RESULTS) - len(bad)}/{len(RESULTS)} PASS" + (": " + ", ".join(r[0] for r in bad) if bad else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    if ARGS.make_photos:
        make_photos(Path(ARGS.make_photos), ARGS.photos, ARGS.mp)
        sys.exit(0)
    try:
        code = main()
    finally:
        if BURNER is not None:
            BURNER.kill()
        if not ARGS.keep:
            shutil.rmtree(TMP, ignore_errors=True)
        else:
            print(f"kept: {TMP}")
    sys.exit(code)
