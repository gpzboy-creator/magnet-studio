r"""MagnetStudio soak test – an event day compressed: hours of continuous work, watched for slow decay.

    python tools/soak_test.py                      # 20 minutes, a photo every 2 s (~600 photos)
    python tools/soak_test.py --minutes 60 --every 1
Windows, with the .venv that run.bat made:  .venv\Scripts\python tools\soak_test.py

What happens (all at once, on timers, like at an event):
- photos keep arriving in a watched folder; Hot Folder auto-print in "wait for a full page" mode;
- every few minutes: "print all" (new ones), the page-choosing preview printing one page at once, a frame
  change, zoom, the live queue with keyboard printing, enlargements, photos removed.
Every 10 s: memory, widgets, threads, open files, errors in the log, leftover page files, the UI's longest
freeze. At the end a quiet phase (no new photos) checks that nothing keeps growing by itself, and the key
check for a working event: every photo that arrived was printed exactly once (none twice, none missed).

Temporary data folder, PDF printing (deleted as it goes) – real settings and printers are never touched.
"""
from __future__ import annotations

import argparse
import csv
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--minutes", type=float, default=20, help="arrival phase length (default 20)")
ap.add_argument("--every", type=float, default=2.0, help="seconds between arriving photos (default 2)")
ap.add_argument("--mp", type=float, default=12, help="megapixels per photo (default 12)")
ap.add_argument("--quiet", type=float, default=2.0, help="minutes of quiet phase at the end (default 2)")
ap.add_argument("--show", action="store_true", help="show the window")
ap.add_argument("--keep", action="store_true", help="keep the temporary folder")
ARGS = ap.parse_args()

if not ARGS.show:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
TMP = Path(tempfile.mkdtemp(prefix="magnet_soak_"))
os.environ["MAGNETSTUDIO_HOME"] = str(TMP / "home")
os.environ["MAGNETSTUDIO_NO_SYSTEM_PRINTERS"] = "1"

try:
    import numpy as np
    import psutil
except ImportError:
    sys.exit('Missing numpy / psutil – install them once:  python -m pip install numpy psutil')

PROC = psutil.Process()


def make_sources(folder: Path, n: int, mp: float) -> list[Path]:
    from PIL import Image
    folder.mkdir(parents=True)
    w = int((mp * 1e6 * 1.5) ** 0.5)
    h = int(w / 1.5)
    rng = np.random.default_rng(5)
    out = []
    for k in range(n):
        y, x = np.mgrid[0:h, 0:w].astype(np.float32)
        a = np.stack([x / w * 200 + k * 9, y / h * 170 + 30, 140 + 70 * np.sin((x + y * (k % 3 + 1)) / 97)], -1)
        a += rng.normal(0, 8, (h, w, 3)).astype(np.float32)
        p = folder / f"src_{k:02d}.jpg"
        img = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
        if k % 3:
            exif = Image.Exif()
            exif[0x0112] = 6
            img.save(p, quality=90, exif=exif)
        else:
            img.save(p, quality=90)
        out.append(p)
    return out


def main() -> int:
    from PyQt6.QtCore import QEvent, Qt, QTimer
    from PyQt6.QtGui import QKeyEvent
    from PyQt6.QtWidgets import QApplication

    import magnetstudio  # noqa: F401
    from magnetstudio.core.applog import setup_logging
    from magnetstudio.core.memory import tune_allocator
    tune_allocator()                                           # as the app does at startup
    log_dir = TMP / "logs"
    setup_logging(directory=log_dir, console=False)
    from magnetstudio import paths
    from magnetstudio.ui import theme
    app = QApplication.instance() or QApplication([])
    theme.set_mode("light")
    theme.apply_theme(app)
    from magnetstudio.core.settings import load_settings
    from magnetstudio.services.print_queue import Stage
    import magnetstudio.ui.main_window as mw

    sources = make_sources(TMP / "src", 12, ARGS.mp)
    hot = TMP / "hot"
    hot.mkdir()
    out_dir = TMP / "out"
    settings = load_settings()
    settings.update(output_folder=str(out_dir), start_copies=1, event_date="1.1.2026", watch_folder=str(hot),
                    hot_fill_sheet=True)
    win = mw.MainWindow(settings)
    win._ask_reprint = lambda printed, fresh: "new"          # "print all" → only photos not printed yet
    win._ask_event_date = lambda frame=None: "1.1.2026"
    win._date_ok = True
    win.resize(1366, 768)
    win.show()
    app.processEvents()
    frames = [i for i in range(win.frame_box.count()) if str(win.frame_box.itemData(i) or "").endswith(".json")]
    win.auto_print.setChecked(True)                           # Hot Folder on, full-sheet mode
    assert win._watcher is not None, "hot folder did not start"

    # -------------------------------------------------------------- actions on timers
    stats = {"arrived": 0, "removed": set(), "actions": {}, "errors": []}
    arrived_paths: list[str] = []

    def act(name, fn):
        def run():
            if win._builder is not None or QApplication.activeModalWidget() is not None:
                return                                         # a user would wait too
            try:
                fn()
                stats["actions"][name] = stats["actions"].get(name, 0) + 1
            except Exception as e:  # noqa: BLE001
                import traceback
                stats["errors"].append(f"{name}: {e!r}")
                print(f"ACTION ERROR {name}:\n{traceback.format_exc()}", flush=True)
        return run

    def arrive():
        k = stats["arrived"]
        dst = hot / f"IMG_{k:05d}.jpg"
        tmp = hot / f".part_{k:05d}"
        shutil.copyfile(sources[k % len(sources)], tmp)        # like a camera / FTP: written, then renamed
        os.replace(tmp, dst)
        arrived_paths.append(str(dst))
        stats["arrived"] += 1

    class AutoPreview(mw.PrintPreviewDialog):
        def exec(self):
            self._select([0])
            self._finish("print")                              # the first page, at once
            return self.result()

    def preview_print():
        real = mw.PrintPreviewDialog
        mw.PrintPreviewDialog = AutoPreview
        try:
            win._print_lock_until = 0
            win._print_all("preview")
        finally:
            mw.PrintPreviewDialog = real

    def print_all():
        win._print_lock_until = 0
        win._print_all("print")

    def change_frame():
        if len(frames) > 1:
            cur = win.frame_box.currentIndex()
            win.frame_box.setCurrentIndex(frames[(frames.index(cur) + 1) % len(frames)] if cur in frames else frames[0])

    zoom = {"d": 40}

    def zoom_cards():
        win._zoom_cards(zoom["d"])
        zoom["d"] = -zoom["d"]

    def live_queue():
        on = win.queue_panel.isHidden()
        win._toggle_live_panel(on)
        if on:
            ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Down, Qt.KeyboardModifier.NoModifier)
            QApplication.sendEvent(win, ev)

    def enlargements():
        ids = [i for i in win.grid.order if win.queue.items[i].copies_printed][-2:]
        for i in ids:
            win._set_starred(i, True)
        win._set_view("enlarge")
        app.processEvents()
        win._print_lock_until = 0
        win._print_all("print")
        QTimer.singleShot(3000, lambda: win._set_view("magnets"))

    def remove_some():
        done = [i for i in win.grid.order if win.queue.items[i].stage == Stage.PRINTED
                and not win.queue.items[i].in_flight][:3]
        for i in done:
            stats["removed"].add(win.queue.items[i].path)
            win._remove_photo(i)

    timers = []

    def every(sec, fn):
        t = QTimer()
        t.setInterval(int(sec * 1000))
        t.timeout.connect(fn)
        t.start()
        timers.append(t)
        return t

    arrival = every(ARGS.every, arrive)
    every(150, act("print all", print_all))
    every(110, act("preview print", preview_print))
    every(300, act("frame change", change_frame))
    every(45, act("zoom", zoom_cards))
    every(70, act("live queue", live_queue))
    every(240, act("enlargements", enlargements))
    every(130, act("remove", remove_some))

    # -------------------------------------------------------------- watching
    beat = {"last": time.perf_counter(), "max": 0.0, "over": 0}

    def tick():
        now = time.perf_counter()
        gap = (now - beat["last"]) * 1000
        beat["last"] = now
        beat["max"] = max(beat["max"], gap)
        beat["over"] += gap > 500
    hb = every(0.02, tick)

    rows = []
    t0 = time.time()

    def log_errors() -> int:
        n = 0
        for f in log_dir.glob("*.log*"):
            with open(f, encoding="utf-8", errors="replace") as fh:
                n += sum(1 for line in fh if " ERROR " in line or "Traceback" in line)
        return n

    def sample():
        for f in out_dir.glob("*.pdf"):                          # keep the disk small
            try:
                f.unlink()
            except OSError:
                pass
        r = dict(t=round(time.time() - t0), photos=len(win.grid.cards), arrived=stats["arrived"],
                 printed=win.queue.session_printed, rss_mb=round(PROC.memory_info().rss / 2**20),
                 widgets=len(QApplication.allWidgets()), threads=PROC.num_threads(),
                 files=len(PROC.open_files()), log_errors=log_errors(),
                 page_files=len(list(paths.page_cache_dir().glob("*/*.png"))) if paths.page_cache_dir().exists() else 0,
                 freeze_ms=round(beat["max"]))
        beat["max"] = 0
        rows.append(r)
        print(" ".join(f"{k}={v}" for k, v in r.items()), flush=True)
    sampler = every(10, sample)

    end_arrivals = time.time() + ARGS.minutes * 60
    end_all = end_arrivals + ARGS.quiet * 60
    print(f"Soak: {ARGS.minutes:g} min arrivals every {ARGS.every:g} s + {ARGS.quiet:g} min quiet – {TMP}", flush=True)
    from PyQt6.QtCore import QEventLoop
    quiet_from = None
    while time.time() < end_all:
        if time.time() >= end_arrivals and arrival.isActive():
            for t in timers:
                if t is not hb and t is not sampler:
                    t.stop()                                   # quiet phase: no photos, no actions
            quiet_from = len(rows)
            print("-- quiet phase --", flush=True)
        loop = QEventLoop()
        QTimer.singleShot(200, loop.quit)
        loop.exec()
    # finish the last waiting photos (fewer than a sheet) like the operator at the end of the event
    deadline = time.time() + 120
    while (win.queue.is_busy or win._builder is not None) and time.time() < deadline:
        loop = QEventLoop()
        QTimer.singleShot(200, loop.quit)
        loop.exec()
    win._print_lock_until = 0
    win._print_all("print")
    deadline = time.time() + 300
    while (win.queue.is_busy or win._builder is not None) and time.time() < deadline:
        loop = QEventLoop()
        QTimer.singleShot(200, loop.quit)
        loop.exec()
    sample()

    # -------------------------------------------------------------- verdict
    results = []

    def check(name, ok, detail):
        results.append(ok)
        print(f"  {'PASS' if ok else 'FAIL'}  {name}: {detail}", flush=True)

    print("\nResults")
    counts = {p: win.history.count(p) for p in arrived_paths}
    missing = [p for p, n in counts.items() if n == 0]
    twice = [p for p, n in counts.items() if n > 1]
    check("every photo printed exactly once", not missing and not twice,
          f"{len(arrived_paths)} arrived · missed {len(missing)} · printed twice {len(twice)}"
          + (f" (e.g. {Path((missing or twice)[0]).name})" if missing or twice else ""))
    failed = [i for i in win.queue.items.values() if i.stage == Stage.FAILED]
    check("no failed cards", not failed, f"{len(failed)}" + (f": {failed[0].name} – {failed[0].error}" if failed else ""))
    check("no errors in the log", rows[-1]["log_errors"] == 0 and not stats["errors"],
          f"{rows[-1]['log_errors']} log errors, {len(stats['errors'])} action errors {stats['errors'][:2]}")
    q = rows[quiet_from or len(rows) // 2:]
    if len(q) >= 3:
        grow = q[-1]["rss_mb"] - min(r["rss_mb"] for r in q)
        check("quiet phase: memory flat", grow < 40, f"{q[0]['rss_mb']} → {q[-1]['rss_mb']} MB (min {min(r['rss_mb'] for r in q)})")
        check("quiet phase: threads flat", q[-1]["threads"] <= q[0]["threads"] + 2, f"{q[0]['threads']} → {q[-1]['threads']}")
    first, last = rows[1] if len(rows) > 1 else rows[0], rows[-1]
    dphotos = max(1, last["photos"] - first["photos"])
    per_photo = (last["rss_mb"] - first["rss_mb"]) / dphotos * 1024
    check("memory per photo on screen", per_photo < 1500,
          f"{first['rss_mb']} → {last['rss_mb']} MB for {last['photos']} photos (~{per_photo:.0f} KB each)")
    wpp = (last["widgets"] - first["widgets"]) / dphotos
    check("widgets per photo", wpp < 40, f"{first['widgets']} → {last['widgets']} ({wpp:.1f} per photo)")
    check("threads bounded", max(r["threads"] for r in rows) < 40, f"max {max(r['threads'] for r in rows)}")
    check("open files bounded", max(r["files"] for r in rows) < 20, f"max {max(r['files'] for r in rows)}")
    check("page files cleaned", last["page_files"] == 0, f"{last['page_files']} left")
    check("UI never froze > 1 s", max(r["freeze_ms"] for r in rows) < 1000,
          f"longest {max(r['freeze_ms'] for r in rows)} ms; {beat['over']} freezes over 500 ms")
    print(f"  actions: {stats['actions']} · removed {len(stats['removed'])} photos · "
          f"{win.queue.session_printed} magnets printed")
    with open(TMP / "soak.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    for t in timers:
        t.stop()
    if win._watcher:
        win.auto_print.setChecked(False)
    win.close()
    print(f"\n{sum(results)}/{len(results)} PASS · samples: {TMP / 'soak.csv'}")
    return 0 if all(results) else 1


if __name__ == "__main__":
    try:
        code = main()
    finally:
        if not ARGS.keep:
            shutil.rmtree(TMP, ignore_errors=True)
    sys.exit(code)
