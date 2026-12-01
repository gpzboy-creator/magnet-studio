"""Event date before a frame is applied: the date line of a template shows the event's date; no frame
without a date; asked once per session; a new event asks again."""
from pathlib import Path

from PIL import Image, ImageChops

from tests.test_main_screen import _photos, _wait, _window

ROOT = Path(__file__).resolve().parents[1]
OLIVE = ROOT / "magnetstudio" / "assets" / "templates" / "sample_olive_7.5x10.json"


def test_template_date_line_takes_the_event_date(tmp_path):
    from magnetstudio.core.framer import render_magnet
    from magnetstudio.core.templates import TextLayer, is_date_layer, load_frame, template_date, with_event_date
    frame = load_frame(OLIVE)
    assert template_date(frame) == "13.8.2026"
    other = with_event_date(frame, "2.9.2027")
    assert template_date(other) == "2.9.2027" and template_date(frame) == "13.8.2026", "original untouched"
    assert is_date_layer(TextLayer(text="05/11/26")) and is_date_layer(TextLayer(text="x", role="date"))
    assert not is_date_layer(TextLayer(text="נועה ♥ אורי")) and not is_date_layer(TextLayer(text="2026"))
    photo = tmp_path / "p.jpg"
    Image.new("RGB", (1600, 2000), (90, 120, 160)).save(photo)
    a = render_magnet(photo, "7.5x10", str(OLIVE))
    b = render_magnet(photo, "7.5x10", str(OLIVE), event_date="2.9.2027")
    assert ImageChops.difference(a, b).getbbox() is not None, "the date line changed"
    same = render_magnet(photo, "7.5x10", str(OLIVE), event_date="13.8.2026")
    assert ImageChops.difference(a, same).getbbox() is None


def test_generator_marks_the_date_line():
    from magnetstudio.core.templates import _variants
    from magnetstudio.generator.pipeline import generate_frame
    res = generate_frame("חתונה של נועה ואורי 12.6.2027", use_ai=False, use_art=False)
    roles = [t.role for v in _variants(res.frame) for t in v.texts if "2027" in t.text]
    assert roles and all(r == "date" for r in roles)


def test_dialog_needs_a_date_and_a_png_check(qapp, tmp_path):
    from PyQt6.QtWidgets import QDialogButtonBox
    from magnetstudio.ui.event_date_dialog import EventDateDialog, today_text
    png = tmp_path / "f.png"
    Image.new("RGBA", (886, 1181), (200, 0, 0, 255)).save(png)
    ok = lambda d: d.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()  # noqa: E731
    d = EventDateDialog("", str(png))
    assert not ok(d)
    d.edit.setText(today_text())
    assert not ok(d), "PNG: the date is in the picture – must be checked"
    d.confirm.setChecked(True)
    assert ok(d) and d.date() == today_text() and d.preview.pixmap() is not None
    t = EventDateDialog("", str(OLIVE))
    assert "13.8.2026" in t.info.text() and not t.confirm.isVisibleTo(t)
    t.edit.setText("1.2.2027")
    assert ok(t)


def test_no_frame_without_an_event_date(qapp, tmp_path):
    win = _window({"output_folder": str(tmp_path / "out"), "event_date": ""})
    try:
        asked = []
        win._ask_event_date = lambda frame=None: asked.append(frame) or None      # the user cancels
        idx = win.frame_box.findData(str(OLIVE))
        assert idx > 0
        win.frame_box.setCurrentIndex(idx)
        assert asked == [str(OLIVE)] and win.frame_box.currentData() is None and not win.settings["frame"]
        win._ask_event_date = lambda frame=None: asked.append(frame) or "2.9.2027"
        win.frame_box.setCurrentIndex(idx)
        assert win.settings["frame"] == str(OLIVE) and win.settings["event_date"] == "2.9.2027"
        assert "2.9.2027" in win.date_chip.text() and win._thumb_params().event_date == "2.9.2027"
        n = len(asked)
        win.frame_box.setCurrentIndex(0)
        win.frame_box.setCurrentIndex(idx)
        assert len(asked) == n, "asked once per session"
        item = win.add_photo(_photos(tmp_path, 1)[0], "manual")
        assert win._make_job(item.path, 1, item.id).event_date == "2.9.2027"
        win.persist_settings("t")
    finally:
        win.close()

    win = _window({"output_folder": str(tmp_path / "out")})        # next session: the saved frame + date
    try:
        assert win.settings["event_date"] == "2.9.2027" and win.frame_box.currentData() == str(OLIVE)
        asked = []
        win._ask_event_date = lambda frame=None: asked.append(frame) or None
        items = [win.add_photo(p, "manual", select=False) for p in _photos(tmp_path, 2)]
        win._print_all()
        assert asked and not win.queue.is_busy and all(i.copies_printed == 0 for i in items), \
            "a new session confirms the date before printing with a frame"
        win._ask_event_date = lambda frame=None: "2.9.2027"
        win._print_all()
        assert _wait(lambda: all(i.copies_printed == 1 for i in items))
        # a new event: reset → the date is asked again before the next frame
        import magnetstudio.ui.main_window as mw
        mw.QMessageBox.question, real = (lambda *a, **k: mw.QMessageBox.StandardButton.Yes), mw.QMessageBox.question
        try:
            win._reset_event()
        finally:
            mw.QMessageBox.question = real
        assert win.settings["event_date"] == "" and "תאריך האירוע" in win.date_chip.text()
        asked.clear()
        win._ask_event_date = lambda frame=None: asked.append(frame) or "7.7.2027"
        win._print_lock_until = 0
        win._print_all()
        assert asked and win.settings["event_date"] == "7.7.2027"
    finally:
        win.close()


def test_live_queue_prints_ask_for_the_date_too(qapp, tmp_path):
    """Space / the card's print button / +1 copy print with the frame as well – same date check."""
    win = _window({"output_folder": str(tmp_path / "out"), "frame": str(OLIVE), "event_date": "13.8.2026"})
    try:
        assert win.frame_box.currentData() == str(OLIVE)
        asked = []
        win._ask_event_date = lambda frame=None: asked.append(frame) or None      # cancel
        item = win.add_photo(_photos(tmp_path, 1)[0], "manual")
        win._print_item(item.id)
        win._add_copy(item.id)
        win._on_keyboard_print(item.id, False)
        assert len(asked) == 3 and not win.queue.is_busy and item.copies_printed == 0
        win._ask_event_date = lambda frame=None: "2.9.2027"
        win._print_item(item.id)
        assert _wait(lambda: item.copies_printed >= 1) and win.settings["event_date"] == "2.9.2027"
    finally:
        win.close()
