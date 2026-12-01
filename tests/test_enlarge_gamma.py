"""MagnetOti features: the enlargements screen (starred photos, printed bigger without the magnet frame),
Gamma colour management on the printed pages, and the printer driver's Properties window."""
import sys

from PIL import Image

from tests.test_main_screen import FakePreview, _photos, _wait, _window


# ---------------------------------------------------------------- core
def test_gamma_on_pixels_and_pages():
    from magnetstudio.core.framer import apply_gamma
    from magnetstudio.core.print_jobs import PrintMode, build_pages
    grey = Image.new("RGB", (4, 4), (128, 128, 128))
    assert apply_gamma(grey, 1.0) is grey, "1.00 = untouched"
    assert apply_gamma(grey, 1.5).getpixel((0, 0))[0] > 150, "> 1 lightens the mid-tones"
    assert apply_gamma(grey, 0.7).getpixel((0, 0))[0] < 110, "< 1 darkens"
    bw = Image.new("RGB", (2, 1))
    bw.putpixel((1, 0), (255, 255, 255))
    out = apply_gamma(bw, 1.8)
    assert out.getpixel((0, 0)) == (0, 0, 0) and out.getpixel((1, 0)) == (255, 255, 255), "black/white stay"

    magnet = Image.new("RGB", (886, 1181), (128, 128, 128))
    plain = build_pages([magnet], PrintMode.SHEET, rows=2, cols=2)[0]
    lit = build_pages([magnet], PrintMode.SHEET, rows=2, cols=2, gamma=1.4)[0]
    centre = (plain.width // 4, plain.height // 4)
    assert lit.getpixel(centre)[0] > plain.getpixel(centre)[0]
    assert round(lit.info["dpi"][0]) == 300
    assert build_pages([magnet], PrintMode.THERMAL, gamma=1.4)[0].getpixel((5, 5))[0] > 128


def test_enlargement_sizes_and_border(tmp_path):
    from magnetstudio.core.framer import render_magnet
    from magnetstudio.core.layout import auto_grid
    from magnetstudio.core.sizes import ENLARGE_SIZES, MAGNET_SIZES, get_size
    assert "10x15" in ENLARGE_SIZES and "10x15" not in MAGNET_SIZES, "photo sizes stay out of the magnet chip"
    assert get_size("10x15").size_px == (1181, 1772)
    assert auto_grid(get_size("10x15").size_px, "15x20") in ((2, 1), (1, 2)), "two 10x15 on a 6x8 sheet"
    assert auto_grid(get_size("13x18").size_px, "15x20") == (1, 1)

    p = tmp_path / "land.jpg"
    Image.new("RGB", (3000, 2000), (200, 30, 30)).save(p)
    out = render_magnet(p, "10x15", border_px=24)
    assert out.size == (1772, 1181), "landscape photo → landscape print, same total size"
    assert out.getpixel((5, 5)) == (255, 255, 255) and out.getpixel((23, 600)) == (255, 255, 255)
    r, g, b = out.getpixel((60, 600))
    assert r > 150 and g < 80, "photo inside the border"
    assert render_magnet(p, "10x15").getpixel((5, 5))[1] < 80, "no border by default"


def test_thumbnail_qimage_owns_its_pixels():
    """Regression: QImage(ImageQt(img)).copy() read freed memory (crashed with two renderer threads)."""
    import gc
    from magnetstudio.services.thumbnails import to_qimage
    q = to_qimage(Image.new("RGB", (37, 21), (10, 200, 30)))
    gc.collect()
    [Image.new("RGB", (37, 21), (255, 0, 255)).tobytes() for _ in range(50)]   # reuse freed memory
    c = q.pixelColor(36, 20)
    assert (q.width(), q.height(), c.red(), c.green(), c.blue()) == (37, 21, 10, 200, 30)


def test_printer_properties_command():
    from magnetstudio.services.printer import DRY_RUN_PRINTER, printer_properties_command
    assert printer_properties_command(DRY_RUN_PRINTER) is None
    win = printer_properties_command("MITSUBISHI CPD80D (עותק 2)", "win32")
    assert win == ["rundll32", "printui.dll,PrintUIEntry", "/e", "/n", "MITSUBISHI CPD80D (עותק 2)"]
    assert printer_properties_command("X", "darwin")[0] == "open"
    assert printer_properties_command("My Printer", "linux")[-1].endswith("/printers/My%20Printer")


# ---------------------------------------------------------------- window
def test_enlargements_screen(qapp, tmp_path, monkeypatch):
    import magnetstudio.ui.main_window as mw
    monkeypatch.setattr(mw, "PrintPreviewDialog", FakePreview)
    FakePreview.select = None
    win = _window({"output_folder": str(tmp_path / "out"), "enlarge_size": "10x15", "enlarge_border_px": 12})
    try:
        ev = win.enlarge_view
        items = [win.add_photo(p, "manual", select=False) for p in _photos(tmp_path, 3)]
        assert "(0)" in win.enlarge_btn.text() and not ev.grid.order

        # ☆ on two cards → they join the enlargements with 1 copy (start from 1)
        win.grid.cards[items[0].id].star.click()
        win.grid.cards[items[2].id].star.click()
        assert ev.grid.order == [items[0].id, items[2].id] and "(2)" in win.enlarge_btn.text()
        assert ev.grid.cards[items[0].id].copies() == 1 and ev.grid.cards[items[0].id].is_starred()
        assert _wait(lambda: all(c._pix is not None for c in ev.grid.cards.values())), "enlargement thumbnails"

        # switching screens: own rows × cols, magnet tools off, the magnets' layout comes back
        assert (win.rows_box.value(), win.cols_box.value()) == (2, 2)
        win.enlarge_btn.click()
        assert win.center.currentWidget() is ev and not win.frame_box.isEnabled()
        assert win.rows_box.value() * win.cols_box.value() == 2, "10x15: two per 6x8 sheet"
        assert "★ 2 הגדלות" in win.count_lbl.text() and "סה״כ להדפסה: <b>2</b>" in win.summary_lbl.text()
        ev.grid.cards[items[2].id].set_copies(3, emit=True)
        assert "סה״כ עמודים: <b>2</b>" in win.summary_lbl.text()

        # print: enlargement pages (no frame, border), not counted as magnets
        total = win.queue.total_printed
        win._print_all(action="preview")
        assert _wait(lambda: win.settings["event_sheets"] == 2 and not win.queue.is_busy)
        assert FakePreview.last.owners[0] == [items[0].id, items[2].id]
        assert len(FakePreview.last.pages) == 2 and FakePreview.last.info["layout"] in ("2×1", "1×2")
        assert win.queue.total_printed == total, "enlargements are not magnets"
        assert items[0].copies_printed == 0, "magnet cards untouched"
        assert "הודפס ×3" in ev.grid.cards[items[2].id].badge.text()

        win.enlarge_btn.click()
        assert win.center.currentWidget() is win.grid and (win.rows_box.value(), win.cols_box.value()) == (2, 2)
        assert win.frame_box.isEnabled()

        # remove from the enlargements → the main card's star goes off; reset clears the rest
        ev.grid.remove_requested.emit(items[0].id)
        assert not win.grid.cards[items[0].id].is_starred() and ev.grid.order == [items[2].id]
        monkeypatch.setattr(mw.QMessageBox, "question",
                            staticmethod(lambda *a, **k: mw.QMessageBox.StandardButton.Yes))
        win._reset_enlargements()
        assert not ev.grid.order and not win.grid.cards[items[2].id].is_starred()

        # a photo dropped / uploaded on the enlargements screen is starred too
        win._set_view("enlarge")
        more = tmp_path / "more"
        more.mkdir()
        new = _photos(more, 1)[0]
        win._add_files([new], "drop", star=True)
        added = win.queue.find_by_path(new)
        assert added.id in ev.grid.cards and win.grid.cards[added.id].is_starred()

        # settings survive: size, border, both layouts
        win.persist_settings("test")
        s = win.settings
        assert (s["enlarge_size"], s["enlarge_border_px"]) == ("10x15", 12)
        assert (s["sheet_rows"], s["sheet_cols"]) == (2, 2) and s["enlarge_rows"] * s["enlarge_cols"] == 2
    finally:
        win.close()


def test_gamma_slider_and_remember(qapp, tmp_path):
    from magnetstudio.core.settings import load_settings
    win = _window({"gamma": 1.3, "gamma_remember": False})
    try:
        assert win.gamma_slider.value() == 100, "not remembered → starts at 1.00"
        win.gamma_slider.setValue(125)
        assert win.gamma_val.text().strip("⁦⁩‎") == "1.25"
        assert win._layout_opts()["gamma"] == 1.25
        win.persist_settings("test")
        assert load_settings()["gamma"] == 1.0, "without 'remember' the choice is not kept"
        win.gamma_remember.setChecked(True)
        win.persist_settings("test")
        s = load_settings()
        assert s["gamma"] == 1.25 and s["gamma_remember"] is True
    finally:
        win.close()
    win = _window()
    try:
        assert win.gamma_slider.value() == 125, "remembered on the next start"
    finally:
        win.close()


def test_printer_properties_button(qapp, monkeypatch):
    import magnetstudio.ui.main_window as mw
    from magnetstudio.services.printer import DRY_RUN_PRINTER
    win = _window()
    try:
        win.printer_box.setCurrentText(DRY_RUN_PRINTER)
        win._update_printer_chip()
        assert not win.props_btn.isEnabled(), "the PDF target has no driver settings"

        # a real printer: the driver window opens; when it closes, the media size is read again
        calls = []
        monkeypatch.setattr(mw, "printer_properties_command",
                            lambda name: calls.append(name) or [sys.executable, "-c", "pass"])
        monkeypatch.setattr(win, "_update_media", lambda: calls.append("media"))
        win._open_printer_properties()
        assert _wait(lambda: "media" in calls), calls
    finally:
        win.close()


def test_framed_enlargement_scales_the_whole_magnet(tmp_path):
    """An enlargement with the magnet frame: the framed magnet scaled up whole (not stretched)."""
    from magnetstudio.core.framer import render_enlargement
    photo = tmp_path / "p.jpg"
    Image.new("RGB", (2000, 3000), (30, 30, 200)).save(photo)
    frame = tmp_path / "frame.png"                      # 7.5x10 frame: red 40px border, clear centre
    f = Image.new("RGBA", (886, 1181), (220, 20, 20, 255))
    f.paste((0, 0, 0, 0), (40, 40, 846, 1141))
    f.save(frame)
    big = render_enlargement(photo, "15x20", frame, frame_size="7.5x10")
    assert big.size == (1772, 2362), "15x20 = 2× the magnet – filled exactly"
    assert big.getpixel((10, 10))[0] > 200 and big.getpixel((886, 1181))[2] > 150, "frame scaled, photo inside"
    mid = render_enlargement(photo, "10x15", frame, frame_size="7.5x10")
    assert mid.size == (1181, 1772)
    # 3:4 magnet in a 2:3 print → full width, white bands top and bottom (no distortion)
    assert mid.getpixel((590, 20)) == (255, 255, 255) and mid.getpixel((590, 1750)) == (255, 255, 255)
    assert mid.getpixel((20, 886))[0] > 200, "frame edge at the print's side"
    plain = render_enlargement(photo, "10x15", None, border_px=12)
    assert plain.getpixel((5, 5)) == (255, 255, 255) and plain.getpixel((30, 886))[2] > 150


def test_enlargements_with_frame_option(qapp, tmp_path):
    win = _window({"output_folder": str(tmp_path / "out")})
    try:
        ev = win.enlarge_view
        frame = tmp_path / "f.png"
        Image.new("RGBA", (886, 1181), (200, 0, 0, 255)).save(frame)
        win.frame_box.addItem("test", str(frame))
        win.frame_box.setCurrentIndex(win.frame_box.count() - 1)
        a, b = [win.add_photo(p, "manual", select=False) for p in _photos(tmp_path, 2)]
        win._set_starred(a.id, True)
        assert not ev.grid.cards[a.id].has_frame(), "default: without the frame"
        assert not win.grid.cards[a.id].frame_btn.isVisibleTo(win.grid.cards[a.id]), "no toggle on magnet cards"
        ev.frame_box.setCurrentIndex(1)                     # all → with the magnet frame
        assert ev.grid.cards[a.id].has_frame() and win.settings["enlarge_framed"] is True
        win._set_starred(b.id, True)
        assert ev.grid.cards[b.id].has_frame(), "new enlargements follow the bar"
        ev.grid.cards[b.id].frame_btn.click()               # this one without
        assert not ev.grid.cards[b.id].has_frame()
        win._set_view("enlarge")
        job = win._batch_job()
        assert job.kind == "enlarge" and job.frame_path == str(frame)
        assert job.meta["framed"] == [True, False] and job.meta["frame_size"] == "7.5x10"
        assert [o for _, ids in job.iter_pages() for o in ids] == [a.id, b.id]
        imgs = [job._render_one(i, p) for i, p in enumerate(job.photo_paths)]
        assert imgs[0].getpixel((5, imgs[0].height // 2))[0] > 150, "framed one has the red frame"
        assert imgs[1].getpixel((5, imgs[1].height // 2))[0] < 150, "the other one has no frame"
        assert _wait(lambda: all(c._pix is not None for c in ev.grid.cards.values()))
    finally:
        win.close()


def test_thermal_pages_follow_the_media_orientation(tmp_path):
    """Regression: the media is set from the first page; a landscape magnet after a portrait one was
    shrunk into the portrait page. Now it is turned to fit. Dry-run PDFs never overwrite each other."""
    from magnetstudio.core.print_jobs import PrintMode
    from magnetstudio.services.printer import _unique_pdf, orient_like
    portrait, landscape = Image.new("RGB", (886, 1181)), Image.new("RGB", (1181, 886))
    assert orient_like(landscape, portrait).size == (886, 1181)
    assert orient_like(portrait, portrait) is portrait
    assert orient_like(Image.new("RGB", (500, 500)), portrait).size == (500, 500)
    a = _unique_pdf(tmp_path, PrintMode.THERMAL)
    a.write_bytes(b"x")
    assert _unique_pdf(tmp_path, PrintMode.THERMAL) != a
