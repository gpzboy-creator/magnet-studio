"""Speed / memory guards (stress test 1.12: tools/stress_test.py):
- JPEG photos are decoded at a reduced scale that still leaves 2× the print's pixels – same print.
- PNG frames are decoded once, and again when the file changes.
- The print preview keeps pages on disk (PageFile), lossless, and the files are deleted afterwards.
- Grid: adding a card doesn't re-layout every card; thumbnails are rendered at the shown size.
- The app-wide key filter is installed only while the live queue is open.
"""
import os
import time
from pathlib import Path

import numpy as np
from PIL import Image

from test_main_screen import FakePreview, _photos, _wait, _window


def _camera_jpeg(path: Path, w=6000, h=4000, rotate=False) -> str:
    """A big JPEG with real detail (so a reduced decode would show), optionally EXIF-rotated (portrait)."""
    rng = np.random.default_rng(3)
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    a = np.stack([x / w * 180 + 40, y / h * 160 + 50, 120 + 60 * np.sin(x / 37) * np.cos(y / 53)], -1)
    a += rng.normal(0, 6, (h, w, 3))
    img = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    if rotate:
        exif = Image.Exif()
        exif[0x0112] = 6                       # camera held upright: stored landscape, shown portrait
        img.save(path, quality=92, exif=exif)
    else:
        img.save(path, quality=92)
    return str(path)


def _psnr(a: Image.Image, b: Image.Image) -> float:
    x, y = np.asarray(a, dtype=np.float32), np.asarray(b, dtype=np.float32)
    return 10 * np.log10(255 ** 2 / max(1e-9, ((x - y) ** 2).mean()))


def test_reduced_decode_keeps_print_quality(tmp_path):
    from magnetstudio.core.framer import render_magnet
    from magnetstudio.core.image_processor import fit_to_size, load_image
    from magnetstudio.core.sizes import get_size
    for rotate in (False, True):
        p = _camera_jpeg(tmp_path / f"cam{rotate}.jpg", rotate=rotate)
        need = get_size("7.5x10").size_px
        small = load_image(p, need)
        assert small.mode == "RGB"
        assert (small.width > small.height) == (not rotate), "EXIF rotation still applied"
        assert min(small.size) >= 2 * min(need) and max(small.size) >= 2 * max(need), small.size
        assert small.width * small.height <= 6000 * 4000 // 4, "24 MP decoded at 1/2"
        full = fit_to_size(load_image(p), get_size("7.5x10"))
        magnet = render_magnet(p, "7.5x10")
        assert magnet.size == full.size
        assert _psnr(magnet, full) > 45, "the print looks the same as from a full decode"
    # PNG (no DCT scaling) and small JPEGs are decoded whole
    png = tmp_path / "a.png"
    Image.new("RGB", (900, 700), "red").save(png)
    assert load_image(png, (886, 1181)).size == (900, 700)


def test_preview_decode_is_small_and_fast(tmp_path):
    from magnetstudio.core.framer import render_magnet_preview
    p = _camera_jpeg(tmp_path / "cam.jpg")
    render_magnet_preview(p, "7.5x10", max_side=240)
    t = time.perf_counter()
    out = render_magnet_preview(p, "7.5x10", max_side=240)
    assert max(out.size) == 240
    assert time.perf_counter() - t < 2.0


def test_png_frame_cached_and_reloaded_when_changed(tmp_path):
    from magnetstudio.core import framer
    frame = tmp_path / "f.png"
    Image.new("RGBA", (886, 1181), (255, 0, 0, 255)).save(frame)
    photo = Image.new("RGB", (886, 1181), "white")
    framer._frame_png.cache_clear()
    assert framer.apply_frame(photo, frame).getpixel((5, 5)) == (255, 0, 0)
    framer.apply_frame(photo, frame)
    assert framer._frame_png.cache_info().hits >= 1, "decoded once, not per magnet"
    time.sleep(0.01)
    Image.new("RGBA", (886, 1181), (0, 0, 255, 255)).save(frame)
    os.utime(frame, ns=(time.time_ns(), time.time_ns() + 10**9))
    assert framer.apply_frame(photo, frame).getpixel((5, 5)) == (0, 0, 255), "edited frame is used"


def test_page_files_lossless_and_cleaned(tmp_path):
    from magnetstudio.core.print_jobs import PageFile, PrintJob, PrintMode, clean_page_cache, open_page
    from magnetstudio.services.page_builder import build_job_pages
    paths = _photos(tmp_path, 5)
    job = PrintJob(mode=PrintMode.SHEET, printer_name="x", photo_paths=paths, magnet_size="7.5x10",
                   photo_copies=[1] * 5, layout_opts={"rows": 2, "cols": 2})
    mem, _ = build_job_pages(job)
    disk, owners = build_job_pages(job, spill_dir=tmp_path / "spill")
    assert len(disk) == len(mem) == 2 and all(isinstance(p, PageFile) for p in disk)
    assert all(Path(p.path).is_file() for p in disk) and all(max(p.thumb.size) <= 720 for p in disk)
    for a, b in zip(mem, disk, strict=True):
        assert np.array_equal(np.asarray(a), np.asarray(open_page(b))), "lossless: the previewed page is printed"
    # startup cleanup: old folders go, recent ones (another running copy) stay
    old, new = tmp_path / "cache" / "old", tmp_path / "cache" / "new"
    old.mkdir(parents=True)
    new.mkdir()
    os.utime(old, (time.time() - 5 * 3600,) * 2)
    assert clean_page_cache(tmp_path / "cache") == 1 and not old.exists() and new.exists()


def test_preview_pages_on_disk_deleted_after_print_and_cancel(qapp, tmp_path, monkeypatch):
    import magnetstudio.ui.main_window as mw
    from magnetstudio import paths
    monkeypatch.setattr(mw, "PrintPreviewDialog", FakePreview)
    win = _window({"output_folder": str(tmp_path / "out"), "start_copies": 1})
    try:
        for p in _photos(tmp_path, 5):
            win.add_photo(p, "manual", select=False)
        cache = paths.page_cache_dir()
        # cancel → the page files are deleted at once
        FakePreview.select, FakePreview.action = None, "print"
        waits = FakePreview.exec                       # the fake waits for every page, like a user
        monkeypatch.setattr(FakePreview, "exec", lambda self: False)
        win._print_all("preview")
        assert _wait(lambda: win._builder is None, 60)
        assert not any(cache.glob("*/*.png")), "cancelled preview leaves no files"
        # print the chosen pages → read from disk by the print worker, deleted when the job is done
        monkeypatch.setattr(FakePreview, "exec", waits)
        FakePreview.select = [1]
        win._print_lock_until = 0
        win._print_all("preview")
        assert _wait(lambda: win._builder is None and not win.queue.is_busy and win.queue.active_job is None, 60)
        from magnetstudio.core.print_jobs import PageFile
        assert all(isinstance(p, PageFile) for p in FakePreview.last.pages)
        assert len(list((tmp_path / "out").glob("*.pdf"))) == 1
        assert not any(cache.glob("*/*.png")), "printed pages are deleted"
    finally:
        FakePreview.select = None
        win.close()


def test_grid_add_is_incremental_and_thumbs_sized_to_cards(qapp, tmp_path):
    win = _window({"start_copies": 0})
    try:
        win.resize(1200, 800)
        win.show()
        items = [win.add_photo(p, "manual", select=False) for p in _photos(tmp_path, 7)]
        g = win.grid
        cols = g._cols
        assert cols > 0
        for n, item in enumerate(items):                          # every card in its own place, in order
            idx = g.grid.indexOf(g.cards[item.id])
            assert g.grid.getItemPosition(idx)[:2] == (n // cols, n % cols)
        assert _wait(lambda: all(c._pix is not None for c in g.cards.values()))
        side = g.thumb_px()
        assert side < 300 and all(max(c._pix.width(), c._pix.height()) <= side for c in g.cards.values()), \
            "rendered at the shown size (not 520 px)"
        gen = win.thumbs.generation
        win._zoom_cards(+60)                                      # bigger cards → rendered again, bigger
        assert g.thumb_px() > side
        assert _wait(lambda: win.thumbs.generation > gen and all(
            c._pix is not None and max(c._pix.width(), c._pix.height()) > side for c in g.cards.values()))
        gen = win.thumbs.generation
        win._zoom_cards(-60)                                      # smaller → just scaled, no new render
        _wait(lambda: False, 0.6)
        assert win.thumbs.generation == gen
    finally:
        win.close()


def test_key_filter_only_with_live_queue(qapp):
    win = _window()
    try:
        assert not win._key_filter, "live queue closed (default) → no app-wide filter"
        win._toggle_live_panel(True)
        assert win._key_filter
        win._toggle_live_panel(False)
        assert not win._key_filter
    finally:
        win.close()


def test_big_photo_limits(tmp_path, monkeypatch):
    from PIL import Image as PILImage

    from magnetstudio.core import image_processor
    assert PILImage.MAX_IMAGE_PIXELS >= 150_000_000, "200 MP phone photos (JPEG, decoded at 1/4) are allowed"
    png = tmp_path / "big.png"
    PILImage.new("RGB", (1200, 1000)).save(png)
    monkeypatch.setattr(image_processor, "MAX_FULL_DECODE", 1_000_000)
    import pytest
    with pytest.raises(PILImage.DecompressionBombError):
        image_processor.load_image(png)           # non-JPEG too big to decode whole → refused, clearly


def test_unreadable_photo_skipped_in_batch(qapp, tmp_path):
    """One broken / half-copied photo in "print all" must not stop the others (it stopped the job half-way:
    pages before it printed, nothing marked as printed → reprinted later)."""
    from magnetstudio.services.print_queue import Stage
    win = _window({"output_folder": str(tmp_path / "out"), "start_copies": 1})
    try:
        good = _photos(tmp_path, 4)
        cut = tmp_path / "cut.jpg"
        data = Path(good[0]).read_bytes()
        cut.write_bytes(data[: len(data) // 2])                  # copy not finished
        items = [win.add_photo(p, "manual", select=False) for p in [good[0], str(cut), *good[1:]]]
        bad = items[1]
        before = win.queue.total_printed
        win._print_all("print")
        assert _wait(lambda: not win.queue.is_busy and win.queue.active_job is None, 60)
        assert bad.stage == Stage.FAILED and "חתוך" in bad.error, (bad.stage, bad.error)
        assert all(i.stage == Stage.PRINTED and i.copies_printed == 1 for i in items if i is not bad)
        assert win.queue.total_printed - before == 4, "the counter counts what printed"
        assert win.history.count(str(cut)) == 0 and all(win.history.count(p) == 1 for p in good)
        assert len(list((tmp_path / "out").glob("*.pdf"))) == 1
    finally:
        win.close()


def test_all_photos_unreadable_fails(tmp_path):
    import pytest

    from magnetstudio.core.print_jobs import PrintError, PrintJob, PrintMode
    bad = []
    for i in range(2):
        p = tmp_path / f"b{i}.jpg"
        p.write_bytes(b"nope")
        bad.append(str(p))
    job = PrintJob(mode=PrintMode.SHEET, printer_name="x", photo_paths=bad, magnet_size="7.5x10",
                   photo_copies=[1, 1], layout_opts={"rows": 2, "cols": 2})
    with pytest.raises(PrintError):
        list(job.iter_pages())


def test_live_preview_opens_before_pages_are_built(qapp, tmp_path, monkeypatch):
    """"בחר דפים…" used to show nothing until every page was built (a minute for a big event). Now the
    dialog opens at once with placeholders; pages arrive one by one; printing the first page while the
    rest are still building waits only for it, and building stops (no work for pages nobody asked for)."""
    import magnetstudio.ui.main_window as mw
    from magnetstudio.ui.print_preview import PrintPreviewDialog
    seen = {}

    class LivePreview(PrintPreviewDialog):
        def exec(self):
            seen["tiles_at_open"] = len(self.tiles)
            seen["ready_at_open"] = sum(t.ready for t in self.tiles)
            seen["building_at_open"] = self.building
            assert _wait(lambda: self.tiles[0].ready, 60)            # the first page shows up …
            self._select([0])
            self._finish("print")                                     # … print it right away
            assert self.action == "print" or self._pending == "print"
            _wait(lambda: self.result() == 1, 30)
            seen["building_at_print"] = self.building
            return self.result()

    monkeypatch.setattr(mw, "PrintPreviewDialog", LivePreview)
    win = _window({"output_folder": str(tmp_path / "out"), "start_copies": 1})
    try:
        items = [win.add_photo(p, "manual", select=False) for p in _photos(tmp_path, 16)]   # 4 pages
        win._print_all("preview")
        assert _wait(lambda: win._builder is None and not win.queue.is_busy and win.queue.active_job is None, 90)
        assert seen["tiles_at_open"] == 4 and seen["ready_at_open"] == 0 and seen["building_at_open"]
        assert seen["building_at_print"], "printed page 1 while the other pages were still being built"
        printed = [i for i in items if i.copies_printed]
        assert len(printed) == 4, "exactly the 4 magnets of page 1"
        assert len(list((tmp_path / "out").glob("*.pdf"))) == 1
        from magnetstudio import paths
        assert not any(paths.page_cache_dir().glob("*/*.png")), "pages deleted after printing"
    finally:
        win.close()


def test_preview_dialog_print_goes_at_once_jpeg_waits(qapp):
    """Print with pages still being built → accepted at once (the job takes them as they come).
    JPEG needs the files → waits for the chosen pages, then goes by itself."""
    from PIL import Image as PILImage

    from magnetstudio.ui.print_preview import PrintPreviewDialog
    page = PILImage.new("RGB", (600, 800), "white")
    dlg = PrintPreviewDialog([], [], {"size_mm": (152, 203)}, total=3)
    try:
        assert len(dlg.tiles) == 3 and not any(t.ready for t in dlg.tiles) and dlg.building
        assert "מתחיל מיד" in dlg.print_btn.text()
        dlg._finish("print")
        assert dlg.result() == 1 and dlg.action == "print", "print does not wait for the pages"
    finally:
        dlg.deleteLater()
    dlg = PrintPreviewDialog([], [], {"size_mm": (152, 203)}, total=3)
    try:
        dlg._select([1])
        dlg._finish("jpeg")
        assert dlg.result() == 0 and dlg._pending == "jpeg" and not dlg.print_btn.isEnabled()
        assert "כשהדפים מוכנים" in dlg.print_btn.text()
        dlg.add_page(0, page, ["a"])
        _wait(lambda: False, 0.2)
        assert dlg.result() == 0, "page 2 is still missing"
        dlg.add_page(1, page, ["b", "c"])
        assert _wait(lambda: dlg.result() == 1, 5) and dlg.action == "jpeg"
        assert dlg.selected_owners() == ["b", "c"]
        # fewer pages than estimated (an unreadable photo skipped) → extra placeholders removed
        dlg2 = PrintPreviewDialog([], [], {}, total=3)
        dlg2.add_page(0, page, ["a"])
        dlg2.add_page(1, page, ["b"])
        dlg2.finish_building(2)
        assert len(dlg2.tiles) == 2 and not dlg2.building and dlg2.print_btn.isEnabled()
        dlg2.deleteLater()
        dlg3 = PrintPreviewDialog([], [], {}, total=2)          # the builder ended with no page at all
        dlg3.finish_building(0)
        assert not dlg3.tiles and not dlg3.print_btn.isEnabled()
        dlg3._select([0])
        dlg3._finish("print")
        assert dlg3.result() == 0, "nothing to print – nothing accepted"
        dlg3.deleteLater()
    finally:
        dlg.deleteLater()


def _slow_render(monkeypatch, secs=0.12) -> list:
    """Rendering takes time, like 24 MP photos on an old computer – makes the overlap measurable.
    → list of the times each magnet finished rendering."""
    from magnetstudio.core.print_jobs import PrintJob
    real = PrintJob._render_one
    done = []

    def slow(self, i, path):
        time.sleep(secs)
        out = real(self, i, path)
        done.append(time.monotonic())
        return out
    monkeypatch.setattr(PrintJob, "_render_one", slow)
    return done


def test_preview_print_starts_before_pages_are_built(qapp, tmp_path, monkeypatch):
    """"Print" in the preview with nothing built yet: page 1 reaches the printer while the last pages are
    still being built – and every page comes out, once, with the right cards counted."""
    import magnetstudio.ui.main_window as mw
    from magnetstudio.services import printer
    from magnetstudio.ui.print_preview import PrintPreviewDialog
    monkeypatch.setattr(printer, "SPLIT_PDF_JOBS", True)          # a PDF per page, like a spool job per page
    rendered = _slow_render(monkeypatch)
    times = {"sent": []}

    class PrintAtOnce(PrintPreviewDialog):
        def exec(self):
            assert not any(t.ready for t in self.tiles)
            self._finish("print")                                  # nothing built yet
            return self.result()

    monkeypatch.setattr(mw, "PrintPreviewDialog", PrintAtOnce)
    win = _window({"output_folder": str(tmp_path / "out"), "start_copies": 1})
    try:
        items = [win.add_photo(p, "manual", select=False) for p in _photos(tmp_path, 16)]       # 4 pages
        assert _wait(lambda: not win.thumbs.isRunning(), 30)
        rendered.clear()
        win.queue.progress.connect(lambda d, t: d and times["sent"].append(time.monotonic()))
        win._print_all("preview")
        assert _wait(lambda: win._builder is None and not win.queue.is_busy and win.queue.active_job is None, 90)
        pdfs = sorted((tmp_path / "out").glob("*.pdf"))
        assert len(pdfs) == 4, pdfs
        assert len(times["sent"]) == 4
        assert len(rendered) == 16
        assert times["sent"][0] < rendered[-1], "page 1 printed before the last magnet was rendered"
        assert all(i.copies_printed == 1 for i in items) and win.queue.session_printed == 16
        from magnetstudio import paths
        assert not any(paths.page_cache_dir().glob("*/*.png")), "pages deleted after printing"
    finally:
        win.close()


def test_print_button_sends_each_page_as_its_own_job(tmp_path):
    """Real printers: a spool job per page – page 1 is closed (printable) before page 2 is built."""
    from PIL import Image as PILImage

    from magnetstudio.core.print_jobs import PrintMode
    from magnetstudio.services.printer import print_pages
    pdf = tmp_path / "job.pdf"
    seen = []

    def pages():
        for k in range(3):
            if k:
                assert (tmp_path / "job_001.pdf").stat().st_size > 0, "page 1 already closed"
            yield PILImage.new("RGB", (1772, 2362), (k * 80, 10, 10))

    n = print_pages(pages(), PrintMode.SHEET, None, pdf, total=3, split_jobs=True,
                    on_sent=lambda i: seen.append((i, (tmp_path / f"job_{i + 1:03d}.pdf").exists())))
    assert n == 3 and seen == [(0, True), (1, True), (2, True)]
    # one PDF document: counted only once it is closed (aborted → nothing counted)
    seen.clear()
    print_pages(pages_list := [PILImage.new("RGB", (600, 800))] * 2, PrintMode.SHEET, None, tmp_path / "one.pdf",
                on_sent=seen.append, split_jobs=False)
    assert seen == [0, 1] and len(pages_list) == 2
    seen.clear()
    print_pages([PILImage.new("RGB", (600, 800))] * 3, PrintMode.SHEET, None, tmp_path / "ab.pdf",
                on_sent=seen.append, split_jobs=False, should_cancel=lambda: len(seen) >= 0 and True)
    assert seen == []


def test_cancel_midway_counts_the_pages_that_printed(qapp, tmp_path, monkeypatch):
    """A job stopped after page 1: those 4 magnets are on paper → marked printed, counted, in the history
    (they used to be FAILED and uncounted → printed twice later). The rest: not printed."""
    from magnetstudio.services import printer
    from magnetstudio.services.print_queue import Stage
    monkeypatch.setattr(printer, "SPLIT_PDF_JOBS", True)
    _slow_render(monkeypatch)
    win = _window({"output_folder": str(tmp_path / "out"), "start_copies": 1})
    try:
        items = [win.add_photo(p, "manual", select=False) for p in _photos(tmp_path, 12)]        # 3 pages
        assert _wait(lambda: not win.thumbs.isRunning(), 30)
        win.queue.progress.connect(lambda d, t: d == 1 and win.queue.worker and win.queue.worker.cancel())
        before = win.queue.total_printed
        win._print_all("print")
        assert _wait(lambda: not win.queue.is_busy and win.queue.active_job is None, 60)
        printed = [i for i in items if i.copies_printed]
        assert len(printed) == 4 and all(i.stage == Stage.PRINTED for i in printed)
        assert all(i.stage == Stage.FAILED for i in items if not i.copies_printed)
        assert win.queue.total_printed - before == 4
        assert all(win.history.count(i.path) == 1 for i in printed)
        assert sum(win.history.count(i.path) for i in items) == 4
        assert len(list((tmp_path / "out").glob("*.pdf"))) == 1
    finally:
        win.close()


def test_page_stream_and_owner_prediction(tmp_path):
    import threading

    from magnetstudio.core.print_jobs import PageStream, PrintJob, PrintMode
    st = PageStream()
    threading.Timer(0.2, lambda: st.put(0, "p0", ["a"])).start()
    assert st.wait(0) == ("p0", ["a"])
    assert st.wait(1, timeout=0.3) is None
    assert st.wait(1, cancelled=lambda: True) is None
    st.close()
    assert st.wait(5) is None, "closed: a page never put never comes"
    # the predicted card ids per page are what iter_pages really lays out
    paths = _photos(tmp_path, 5)
    job = PrintJob(mode=PrintMode.SHEET, printer_name="x", photo_paths=paths, magnet_size="7.5x10",
                   photo_copies=[1, 3, 0, 2, 1], layout_opts={"rows": 2, "cols": 2}, tag="a,b,c,d,e")
    actual = [ids for _, ids in job.iter_pages()]
    assert job.predict_page_owners(len(actual)) == actual
    assert job.predict_page_owners(2, {0: ["x"]})[0] == ["x"]


def test_parallel_render_same_pages_in_order(tmp_path, monkeypatch):
    """Magnets rendered by several threads: the pages are byte-identical to one-at-a-time, the order and
    the owners are the same, an unreadable photo is still skipped in its place."""
    from magnetstudio.core.print_jobs import PrintJob, PrintMode, render_threads
    paths = _photos(tmp_path, 9)
    Path(paths[4]).write_bytes(b"broken")
    tpl = str(Path(__file__).resolve().parents[1] / "magnetstudio/assets/templates/sample_olive_7.5x10.json")

    def pages(threads):
        monkeypatch.setenv("MAGNETSTUDIO_RENDER_THREADS", str(threads))
        assert render_threads() == threads
        job = PrintJob(mode=PrintMode.SHEET, printer_name="x", photo_paths=paths, magnet_size="7.5x10",
                       frame_path=tpl, photo_copies=[1, 2, 1, 1, 1, 3, 1, 1, 1], event_date="1.1.2026",
                       layout_opts={"rows": 2, "cols": 2}, tag=",".join("abcdefghi"))
        out = [(np.asarray(p).tobytes(), ids) for p, ids in job.iter_pages()]
        return out, dict(job.skipped)

    one, skipped1 = pages(1)
    four, skipped4 = pages(4)
    assert skipped1 == skipped4 and list(skipped1) == [4]
    assert [ids for _, ids in one] == [ids for _, ids in four]
    assert all(a == b for (a, _), (b, _) in zip(one, four, strict=True)), "identical pages"
    monkeypatch.delenv("MAGNETSTUDIO_RENDER_THREADS")
    assert 1 <= render_threads() <= 4


def test_live_queue_cards_built_only_when_opened(qapp, tmp_path):
    """Live queue closed (default): no card widgets per photo (~225 KB each). Opening it builds them in
    order, with the current status, "printed" counts and the grid's thumbnails."""
    from magnetstudio.services.print_queue import Stage
    from magnetstudio.ui.components.queue_panel import QueueCardWidget
    win = _window({"output_folder": str(tmp_path / "out"), "start_copies": 1})
    try:
        win.resize(1200, 800)
        win.show()
        items = [win.add_photo(p, "manual", select=False) for p in _photos(tmp_path, 5)]
        assert _wait(lambda: all(c._pix is not None for c in win.grid.cards.values()))
        assert win.queue_panel.isHidden()
        assert not win.findChildren(QueueCardWidget), "no queue cards while the live queue is closed"
        win.queue.print_item(items[0].id, 1)
        assert _wait(lambda: items[0].stage == Stage.PRINTED, 30)
        win._toggle_live_panel(True)
        qapp.processEvents()
        cards = win.queue_panel._cards
        assert list(win.queue_panel._order) == [i.id for i in reversed(items)], "newest first"
        assert set(cards) == {i.id for i in items} and not win.queue_panel._pending
        lay = win.queue_panel.cards_layout
        assert [lay.itemAt(k).widget().job_id for k in range(5)] == win.queue_panel._order
        assert cards[items[0].id].status.name == "PRINTED" and cards[items[0].id].printed == 1
        assert all(c.thumb_label.pixmap() is not None and not c.thumb_label.pixmap().isNull()
                   for c in cards.values()), "thumbnails from the grid"
        (tmp_path / "more").mkdir()
        new = win.add_photo(_photos(tmp_path / "more", 1)[0], "manual", select=False)
        assert new.id in cards and lay.itemAt(0).widget().job_id == new.id, "open: built at once, on top"
        win._toggle_live_panel(False)
        win.queue_panel.remove_card(items[1].id)
        assert items[1].id not in win.queue_panel._order
    finally:
        win.close()


def test_dialogs_are_freed_after_use(qapp, tmp_path, monkeypatch):
    """Dialogs created with the window as parent stayed alive until the app closed – the reprint question
    at every print, the large view with its ~4 MB picture at every double-click. Over an event day they
    added up."""
    from PyQt6.QtWidgets import QDialog, QMessageBox
    win = _window({"start_copies": 1})
    try:
        item = win.add_photo(_photos(tmp_path, 1)[0], "manual", select=False)
        monkeypatch.setattr(QDialog, "exec", lambda self: 0)
        monkeypatch.setattr(QMessageBox, "exec", lambda self: 0)
        before = len(win.findChildren(QDialog))
        for _ in range(3):
            win._show_large(item.id)
            type(win)._ask_reprint(win, 2, 1)
            win._open_settings()
            qapp.processEvents()
        from PyQt6.QtCore import QCoreApplication, QEvent
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        qapp.processEvents()
        assert len(win.findChildren(QDialog)) == before, "no dialogs left behind"
    finally:
        win.close()


def test_close_during_preview_print_stops_builder(qapp, tmp_path, monkeypatch):
    """Closing while the preview's builder still feeds a print: the builder stops at once (not 30 s of
    waiting, then a running thread destroyed – which aborts the process)."""
    import magnetstudio.ui.main_window as mw
    from magnetstudio.ui.print_preview import PrintPreviewDialog
    _slow_render(monkeypatch, 0.2)

    class PrintAtOnce(PrintPreviewDialog):
        def exec(self):
            self._finish("print")
            return self.result()

    monkeypatch.setattr(mw, "PrintPreviewDialog", PrintAtOnce)
    win = _window({"output_folder": str(tmp_path / "out"), "start_copies": 1})
    for p in _photos(tmp_path, 24):                                   # 6 pages ≈ 5 s of building
        win.add_photo(p, "manual", select=False)
    win._print_all("preview")
    assert _wait(lambda: win.queue.is_busy, 10)
    b = win._builder
    assert b is not None and b.isRunning()
    t = time.monotonic()
    win.close()
    assert time.monotonic() - t < 5 and not b.isRunning()


def test_new_row_does_not_resize_every_card(qapp):
    """A card that opens a new row made the layout squeeze every card and grow it back (2 smooth rescales
    per card) – the UI froze longer and longer during an event. Now only the new card is laid out."""
    from PyQt6.QtGui import QImage

    from magnetstudio.ui.components.photo_grid import PhotoCard, PhotoGrid
    g = PhotoGrid()
    g.resize(1200, 700)
    g.show()
    img = QImage(176, 235, QImage.Format.Format_RGB32)
    img.fill(0x336699)
    for i in range(40):
        g.add_card(f"c{i}", f"p{i}.jpg").set_image(img)
    qapp.processEvents()
    resized = []
    real = PhotoCard.resizeEvent

    def spy(self, e):
        if e.oldSize().isValid():
            resized.append(self.item_id)
        real(self, e)
    PhotoCard.resizeEvent = spy
    try:
        for i in range(40, 52):                          # several new rows
            g.add_card(f"c{i}", f"p{i}.jpg").set_image(img)
            qapp.processEvents()
        assert resized == [], f"{len(resized)} existing cards were resized"
        c = g.cards["c0"]
        c._rescale()
        n = c.thumb.pixmap().cacheKey()
        c._rescale()                                      # same size → the shown pixmap is kept
        assert c.thumb.pixmap().cacheKey() == n
    finally:
        PhotoCard.resizeEvent = real
        g.deleteLater()


def test_nothing_new_to_print_is_not_an_empty_job(qapp, tmp_path):
    """"Only the new ones" when every photo was printed → nothing is queued (an empty job failed with
    "אין מה להדפיס" in the soak test), and no empty preview opens."""
    import magnetstudio.ui.main_window as mw
    win = _window({"output_folder": str(tmp_path / "out"), "start_copies": 1})
    try:
        for p in _photos(tmp_path, 3):
            win.add_photo(p, "manual", select=False)
        win._print_all("print")
        assert _wait(lambda: not win.queue.is_busy and win.queue.active_job is None, 30)
        win._ask_reprint = lambda printed, fresh: "new"
        assert win._batch_job() is None
        opened = []
        real = mw.PrintPreviewDialog
        mw.PrintPreviewDialog = lambda *a, **k: opened.append(1)
        try:
            win._print_lock_until = 0
            win._print_all("preview")
        finally:
            mw.PrintPreviewDialog = real
        assert not opened and not win.queue.is_busy
    finally:
        win.close()


def test_preview_print_with_no_page_ends_quietly(qapp, tmp_path):
    """The builder ended without any chosen page → the job sends nothing and is not a print error."""
    from magnetstudio.core.print_jobs import PageStream, PrintJob, PrintMode
    from magnetstudio.services.printer import DRY_RUN_PRINTER, PrintWorker
    st = PageStream()
    st.close()
    job = PrintJob(mode=PrintMode.SHEET, printer_name=DRY_RUN_PRINTER, pages_ready=True, stream=st,
                   page_indices=[0, 1], out_dir=str(tmp_path))
    w = PrintWorker(job)
    got = []
    w.succeeded.connect(lambda m: got.append(("ok", m)))
    w.failed.connect(lambda m: got.append(("fail", m)))
    w.start()
    assert _wait(lambda: w.isFinished() and got, 10)
    assert got == [("ok", "לא נשלחו דפים")] and job.sent_owners == []
