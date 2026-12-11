"""The smart tools on the main screen (ui/smart_tools.py): copies by the number of people, effects,
⚡ one click – and the tool rows that wrap instead of making the window wider than the screen."""
from pathlib import Path

import pytest
from PIL import Image

from magnetstudio.core import faces
from test_main_screen import _wait, _window

FACE = Path(__file__).parent / "data" / "face_astronaut.jpg"
needs_detector = pytest.mark.skipif(not faces.available(), reason="OpenCV / YuNet not installed")


def _group_photo(path: Path, n: int) -> str:
    """n people side by side (0 = a photo with nobody in it)."""
    can = Image.new("RGB", (3000, 2000), (110, 120, 130))
    face = Image.open(FACE).convert("RGB").resize((420, 430))
    step = 2800 // max(1, n)
    for i in range(n):
        can.paste(face, (100 + i * step, 500))
    can.save(path, quality=90)
    return str(path)


def _counted(win, items) -> bool:
    return all(win.grid.cards[i.id].people_count() is not None for i in items)


@needs_detector
def test_copies_by_people(qapp, tmp_path):
    win = _window({"people_copies": True, "start_copies": 1, "people_max": 10})
    try:
        one, three, nobody = (win.add_photo(_group_photo(tmp_path / f"p{n}.jpg", n), "manual", select=False)
                              for n in (1, 3, 0))
        assert _wait(lambda: _counted(win, [one, three]), 60)
        cards = win.grid.cards
        assert cards[one.id].copies() == 1 and cards[three.id].copies() == 3
        assert cards[three.id].people.text().endswith("3⁩") or "3" in cards[three.id].people.text()
        _wait(lambda: cards[nobody.id].people_count() is not None, 30)
        assert cards[nobody.id].copies() == 1, "nobody in the photo → the usual copies"
        assert win.grid.total_copies() == 5
    finally:
        win.close()


@needs_detector
def test_hand_made_copies_are_kept_and_max_is_respected(qapp, tmp_path):
    win = _window({"people_copies": False, "start_copies": 1, "face_center": True})
    try:
        a = win.add_photo(_group_photo(tmp_path / "a.jpg", 4), "manual", select=False)
        b = win.add_photo(_group_photo(tmp_path / "b.jpg", 4), "manual", select=False)
        assert _wait(lambda: _counted(win, [a, b]), 60)       # counted (centring uses the faces) …
        ca, cb = win.grid.cards[a.id], win.grid.cards[b.id]
        assert ca.copies() == cb.copies() == 1                # … but copies by people is off
        cb.plus.click()                                       # the user sets b by hand: 2
        win._set_people_max(3)
        win.people_act.setChecked(True)
        assert ca.copies() == 3, "4 people, at most 3"
        assert cb.copies() == 2, "changed by hand – left alone"
        win._apply_people_all(force=True)                     # "קבע עכשיו לכל התמונות"
        assert cb.copies() == 3 and not cb.manual_copies
        assert win.settings["people_copies"] is True and win.settings["people_max"] == 3
    finally:
        win.close()


def test_effect_menu(qapp, tmp_path):
    win = _window()
    try:
        assert win.effects_btn.text().endswith("אפקטים")
        win._set_effect("sepia")
        assert win.settings["effect"] == "sepia" and "ספיה" in win.effects_btn.text()
        checked = [a.data() for a in win._effect_group.actions() if a.isChecked()]
        assert checked == ["sepia"]
        win._set_effect("none")
        assert win.effects_btn.text().endswith("אפקטים")
    finally:
        win.close()


@needs_detector
def test_one_click_counts_fills_and_prints(qapp, tmp_path):
    out = tmp_path / "out"
    win = _window({"output_folder": str(out), "start_copies": 1,
                   "one_click": {"people": True, "center": True, "enhance": False, "fill": True,
                                 "action": "print"}})
    try:
        items = [win.add_photo(_group_photo(tmp_path / f"g{n}.jpg", n), "manual", select=False) for n in (1, 3, 0)]
        from magnetstudio.services.print_queue import Stage
        win.one_click_btn.click()
        assert _wait(lambda: all(i.stage == Stage.PRINTED for i in items), 90), "printed"
        copies = [win.grid.cards[i.id].copies() for i in items]
        assert sum(copies) == 8, f"1 + 3 + 1 people → 5, filled to 2 full sheets of 4: {copies}"
        assert copies[1] == 4, "the photo with the most people gets the extra copy first"
        assert win.settings["people_copies"] and win.settings["face_center"]
        assert sum(i.copies_printed for i in items) == 8
        assert win.settings["event_sheets"] == 2
        assert win.one_click_btn.isEnabled()
    finally:
        win.close()


def test_one_click_recipe_is_remembered(qapp):
    win = _window()
    try:
        win._one_click_acts["fill"].setChecked(True)
        win._set_recipe("action", "jpeg")
        assert win.settings["one_click"]["fill"] is True and win.settings["one_click"]["action"] == "jpeg"
        assert "JPEG" in win.one_click_btn.toolTip()
    finally:
        win.close()


def test_one_click_without_photos(qapp):
    win = _window()
    try:
        win.one_click_btn.click()                   # nothing to do – a hint, no crash, button still enabled
        assert win.one_click_btn.isEnabled() and win._one_click_state is None
    finally:
        win.close()


def test_window_fits_a_laptop_screen(qapp):
    """The tool rows wrap: the window may be narrower than a 1,366 px laptop screen (it needed ~1,670)."""
    from magnetstudio.ui import theme
    theme.apply_theme(qapp)
    win = _window()
    try:
        win.show()
        qapp.processEvents()
        assert win.minimumSizeHint().width() <= 1300
        win.resize(1100, 760)
        qapp.processEvents()
        assert win.tool_row.height() > 60, "the tool row wrapped to a second line"
        rect = win.tool_row.contentsRect()
        for w in win.tool_row.findChildren(type(win.live_btn)):
            if w.isVisible() and w.parent() is win.tool_row:
                assert rect.contains(w.geometry()), w.text()
    finally:
        win.close()
