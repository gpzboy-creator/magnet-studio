"""Portrait / landscape frames chosen automatically (2.12.2026):
- each photo gets the PNG frame of its orientation – decided by the files' real size, not the slot;
- with one orientation only the photo is cropped to the frame's shape (the frame was stretched before);
- the same design in the other orientation is found by name when a frame is picked or uploaded.
"""
from pathlib import Path

from PIL import Image

from magnetstudio.core import frame_pairs as fp
from magnetstudio.core.sizes import get_size

P = get_size("7.5x10").size_px            # (886, 1181)
L = P[::-1]


def _frame(path: Path, size, color=(200, 30, 30, 255)) -> str:
    """A transparent PNG frame with a 50 px solid corner block (stretching would change its size)."""
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    img.paste(Image.new("RGBA", (50, 50), color), (0, 0))
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)
    return str(path)


def _photo(path: Path, landscape: bool) -> str:
    Image.new("RGB", (1500, 1000) if landscape else (1000, 1500), (40, 160, 90)).save(path)
    return str(path)


def test_names_pair_up():
    pairs = [("wedding_portrait", "wedding_landscape"), ("חתונה אורך", "חתונה רוחב"), ("Gold_P", "Gold_L"),
             ("frame 7.5x10", "frame 10x7.5"), ("Bar-Mitzva (vertical)", "Bar-Mitzva (horizontal)"),
             ("hina-לאורך", "hina-לרוחב"), ("olive tall", "olive wide")]
    for a, b in pairs:
        assert fp.frame_key(a + ".png") == fp.frame_key(b + ".png") != "", (a, b)
    assert fp.frame_key("wedding_portrait.png") != fp.frame_key("party_landscape.png")
    assert fp.frame_key("pool party.png") == "pool party", "a P inside a word is not a token"


def test_orientation_and_partner(tmp_path):
    a = _frame(tmp_path / "gold_portrait.png", P)
    b = _frame(tmp_path / "gold_landscape.png", L)
    other = _frame(tmp_path / "silver_landscape.png", L)
    sq = _frame(tmp_path / "round.png", (1181, 1181))
    assert fp.frame_orientation(a) == fp.PORTRAIT and fp.frame_orientation(b) == fp.LANDSCAPE
    assert fp.frame_orientation(sq) == fp.SQUARE
    assert fp.find_partner(a, [a, b, other]) == Path(b)
    assert fp.find_partner(b, [a, b, other]) == Path(a)
    assert fp.find_partner(other, [a, b, other]) is None
    assert fp.find_partner(sq, [a, b]) is None
    # same folder wins over a same-named one elsewhere
    far = _frame(tmp_path / "x" / "gold_landscape.png", L)
    assert fp.find_partner(a, [far, b]) == Path(b)
    assert fp.png_pair(b, a) == (a, b), "slots swapped – still sorted by the files"


def test_each_photo_gets_its_frame_whatever_the_slot(tmp_path):
    from magnetstudio.core.framer import render_magnet, render_magnet_preview
    port = _frame(tmp_path / "f_p.png", P, (200, 0, 0, 255))
    land = _frame(tmp_path / "f_l.png", L, (0, 0, 200, 255))
    ph_p, ph_l = _photo(tmp_path / "p.jpg", False), _photo(tmp_path / "l.jpg", True)
    for a, b in ((port, land), (land, port)):              # either slot order
        out_p = render_magnet(ph_p, "7.5x10", a, frame_landscape=b)
        out_l = render_magnet(ph_l, "7.5x10", a, frame_landscape=b)
        assert out_p.size == P and out_p.getpixel((10, 10))[:3] == (200, 0, 0)
        assert out_l.size == L and out_l.getpixel((10, 10))[:3] == (0, 0, 200)
    prev = render_magnet_preview(ph_l, "7.5x10", land, frame_landscape=port, max_side=400)
    assert prev.width > prev.height


def test_one_orientation_only_crops_never_stretches(tmp_path):
    """A portrait-only frame on a landscape photo: a portrait magnet with the frame as drawn (the 50 px
    corner block stays 50 px – stretched to landscape it became 66 × 37)."""
    from magnetstudio.core.framer import render_enlargement, render_magnet
    port = _frame(tmp_path / "only_p.png", P)
    out = render_magnet(_photo(tmp_path / "l.jpg", True), "7.5x10", port)
    assert out.size == P, "the magnet takes the frame's shape"
    assert out.getpixel((45, 10))[:3] == (200, 30, 30) and out.getpixel((60, 10))[:3] != (200, 30, 30)
    assert out.getpixel((10, 45))[:3] == (200, 30, 30)
    land = _frame(tmp_path / "only_l.png", L)
    out = render_magnet(_photo(tmp_path / "p.jpg", False), "7.5x10", land)
    assert out.size == L
    # enlargement with that frame: the print faces the way the magnet does
    big = render_enlargement(_photo(tmp_path / "l2.jpg", True), "15x20", port, frame_size="7.5x10")
    assert big.height > big.width


def test_picking_a_frame_finds_its_pair(qapp, tmp_path):
    from magnetstudio import paths
    from test_main_screen import _window
    d = paths.user_templates_dir()
    port = _frame(d / "hearts_portrait.png", P)
    land = _frame(d / "hearts_landscape.png", L)
    lone = _frame(d / "stars.png", P)
    win = _window()
    try:
        win._reload_frames()
        win.frame_box.setCurrentIndex(win.frame_box.findData(land))         # the landscape one is picked
        assert win._png_frames() == (port, land), "its portrait partner was found"
        assert win.portrait_btn.isChecked() and win.landscape_btn.isChecked()
        win.frame_box.setCurrentIndex(win.frame_box.findData(lone))         # another design, no partner
        assert win._png_frames() == (lone, None), "no leftover frame of the previous design"
        assert "ייחתכו" in win.landscape_btn.toolTip()
        win.frame_box.setCurrentIndex(0)
        assert win._png_frames() == (None, None)
    finally:
        win.close()


def test_upload_goes_by_the_file_and_brings_its_partner(qapp, tmp_path):
    from magnetstudio import paths
    from test_main_screen import _window
    src = tmp_path / "from_designer"
    land = _frame(src / "Wedding Dana L.png", L)
    _frame(src / "Wedding Dana P.png", P)                   # next to it – not uploaded
    win = _window()
    try:
        win._apply_png_upload(land, "portrait")              # the "portrait" chip, a landscape file
        port_now, land_now = win._png_frames()
        user = paths.user_templates_dir()
        assert land_now == str(user / "Wedding Dana L.png"), "landscape, whatever chip was used"
        assert port_now == str(user / "Wedding Dana P.png"), "partner copied in from the same folder"
        win._clear_png_frame("landscape")                    # right-click: only the landscape one goes
        assert win._png_frames() == (port_now, None)
        win._clear_png_frame("portrait")
        assert win._png_frames() == (None, None) and win.frame_box.currentData() is None
    finally:
        win.close()
