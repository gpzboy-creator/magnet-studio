"""People in the photo (core/faces): counting them for the copies, centring the crop on them – and the
effects (core/effects), incl. the two that use the faces."""
from pathlib import Path

import pytest
from PIL import Image, ImageChops, ImageOps, ImageStat

from magnetstudio.core import effects, faces
from magnetstudio.core.faces import Face

FACE = Path(__file__).parent / "data" / "face_astronaut.jpg"
needs_detector = pytest.mark.skipif(not faces.available(), reason="OpenCV / YuNet not installed")


def _face() -> Image.Image:
    return Image.open(FACE).convert("RGB")


def _group(n: int, size=(3000, 2000)) -> Image.Image:
    """n faces side by side on a grey background (like a group photo)."""
    can = Image.new("RGB", size, (110, 120, 130))
    f = _face().resize((420, 430))
    step = (size[0] - 200) // n
    for i in range(n):
        can.paste(f, (100 + i * step, 500 + (i % 2) * 120))
    return can


def _one_at_left(path: Path) -> Path:
    """A wide photo with one person at the far left – the centred 4:3 crop cuts them off."""
    img = Image.new("RGB", (4500, 2000), (90, 90, 90))
    img.paste(_face().resize((520, 540)), (120, 600))
    img.save(path, quality=92)
    return path


@needs_detector
def test_detects_a_face():
    found = faces.detect(_face())
    assert len(found) == 1
    f = found[0]
    assert 0 < f.x < 1 and 0 < f.y < 1 and f.score > 0.75


@needs_detector
@pytest.mark.parametrize("n", [1, 3, 5])
def test_counts_people(n):
    assert faces.people_count(faces.detect(_group(n))) == n


@needs_detector
def test_no_people_on_a_plain_photo():
    assert faces.detect(Image.new("RGB", (1200, 800), (200, 180, 150))) == ()


def test_background_faces_are_not_counted():
    couple = [Face(0.2, 0.3, 0.15, 0.2), Face(0.5, 0.3, 0.14, 0.19)]
    passer_by = Face(0.85, 0.1, 0.03, 0.04)          # far behind them
    assert faces.people_count(couple + [passer_by]) == 2
    assert faces.main_faces([]) == []


def test_copies_for_people():
    assert faces.copies_for_people(4, default=1, maximum=10) == 4
    assert faces.copies_for_people(0, default=1, maximum=10) == 1         # no faces → the default
    assert faces.copies_for_people(None, default=0, maximum=10) == 0
    assert faces.copies_for_people(30, default=1, maximum=8) == 8         # a big group: capped


def test_fit_without_faces_is_imageops_fit():
    img = _group(2, (2400, 1600))
    for size in ((886, 1181), (1181, 886), (1181, 1181)):
        assert faces.fit(img, size).tobytes() == \
            ImageOps.fit(img, size, method=Image.Resampling.LANCZOS).tobytes()


def test_crop_keeps_the_people():
    one = [Face(0.05, 0.3, 0.1, 0.15)]               # at the far left of a landscape photo
    l, t, r, b = faces.crop_box((3000, 2000), (886, 1181), one)
    assert l <= 0.05 * 3000 and r >= 0.15 * 3000      # the whole face is in the portrait crop
    centred = faces.crop_box((3000, 2000), (886, 1181))
    assert centred[0] > 0.15 * 3000                  # … the middle crop would have cut it off
    # a group wider than the crop: centred on them, inside the photo
    many = [Face(x, 0.4, 0.08, 0.12) for x in (0.05, 0.3, 0.55, 0.85)]
    l, t, r, b = faces.crop_box((3000, 2000), (886, 1181), many)
    assert 0 <= l and r <= 3000


def test_faces_follow_the_crop():
    img = Image.new("RGB", (3000, 2000))
    img.info["faces"] = (Face(0.05, 0.3, 0.1, 0.15),)
    img.info["center_faces"] = True
    out = faces.fit(img, (886, 1181))
    (f,) = out.info["faces"]
    assert 0 <= f.x and f.x + f.w <= 1.0001 and f.w > 0.1    # relative to the narrower crop


@needs_detector
def test_cache_per_file(tmp_path):
    p = _one_at_left(tmp_path / "a.jpg")
    assert faces.cached(p) is None
    first = faces.faces_for(p, Image.open(p))
    assert faces.cached(p) == first and len(first) == 1
    # the same file decoded smaller (thumbnail) – same normalised faces, from the cache
    assert faces.faces_for(p, Image.open(p).reduce(4)) is first


@needs_detector
def test_print_crop_centred_on_the_person(tmp_path):
    """render_magnet with centring keeps the person (a face is still found on the magnet); without it
    the middle of the photo is printed and the person is cut off."""
    from magnetstudio.core.framer import make_enhance_filter, render_magnet
    p = _one_at_left(tmp_path / "left.jpg")
    centred = render_magnet(p, "7.5x10", photo_filter=make_enhance_filter({"face_center": True}))
    plain = render_magnet(p, "7.5x10", photo_filter=make_enhance_filter({"face_center": False}))
    assert centred.size == plain.size == (1181, 886)
    assert faces.people_count(faces.detect(centred)) == 1
    assert faces.people_count(faces.detect(plain)) == 0


@needs_detector
def test_template_slots_centred(tmp_path):
    """JSON frames: each slot photo is centred on its people too."""
    from magnetstudio.core.templates import Template, compose_magnet
    from magnetstudio.core.framer import PhotoPipeline
    t = Template.new("7.5x10")
    assert t.slots, "a new template has a photo window"
    p = _one_at_left(tmp_path / "left.jpg")
    photo = faces.attach(Image.open(p).convert("RGB"), p, center=True)
    out = compose_magnet(t, [photo], photo_filter=PhotoPipeline(center_faces=True))
    assert faces.people_count(faces.detect(out)) == 1


def test_pipeline_from_settings():
    from magnetstudio.core.framer import PhotoPipeline, make_enhance_filter
    assert make_enhance_filter({}) is None
    p = make_enhance_filter({"face_center": True})
    assert isinstance(p, PhotoPipeline) and p.center_faces and p.detect_faces
    p = make_enhance_filter({"people_copies": True})
    assert p.detect_faces and not p.center_faces
    p = make_enhance_filter({"effect": "portrait"})
    assert p.detect_faces and p.effect == "portrait"
    p = make_enhance_filter({"effect": "sepia"})
    assert p.effect == "sepia" and not p.detect_faces
    img = Image.new("RGB", (40, 30), (200, 100, 50))
    img.info["faces"] = (Face(0.1, 0.1, 0.3, 0.3),)
    out = p(img)
    assert out.info["faces"] == img.info["faces"]          # the effects after it still know the faces
    assert out.getpixel((0, 0)) != (200, 100, 50)


@pytest.mark.parametrize("key", [k for k in effects.EFFECTS if k != effects.NONE])
def test_every_effect(key):
    img = _group(2, (900, 600))
    people = faces.detect(img) or (Face(0.1, 0.3, 0.2, 0.3), Face(0.6, 0.3, 0.2, 0.3))
    out = effects.apply(img, key, people)
    assert out.size == img.size and out.mode == "RGB"
    assert out.tobytes() != img.tobytes()                     # it did something
    assert out.info["dpi"] == (300, 300)
    small = effects.apply(img.resize((60, 40)), key, people)  # tiny card thumbnails too
    assert small.size == (60, 40)


@pytest.mark.parametrize("key", sorted(effects.FACE_EFFECTS))
def test_face_effects_without_faces_leave_the_photo(key):
    img = _group(1, (600, 400))
    assert effects.apply(img, key, ()).tobytes() == img.tobytes()


def test_portrait_keeps_the_people_sharp():
    img = Image.effect_noise((900, 600), 60).convert("RGB")
    person = Face(0.4, 0.2, 0.2, 0.25)
    out = effects.apply(img, "portrait", (person,))
    face_box = (int(0.42 * 900), int(0.22 * 600), int(0.58 * 900), int(0.42 * 600))
    corner = (0, 0, 120, 120)
    def diff(box):
        return ImageStat.Stat(ImageChops.difference(out.crop(box), img.crop(box))).mean[0]
    assert diff(face_box) < 1          # the person (practically) untouched
    assert diff(corner) > 20           # the background blurred


def test_unknown_effect_is_ignored():
    img = Image.new("RGB", (10, 10), "red")
    assert effects.apply(img, "nope") is img
    assert effects.label("nope") == effects.label(None) == "ללא אפקט"


@needs_detector
def test_warm_up_loads_the_model_in_the_background():
    t = faces.warm_up()
    assert t is not None
    t.join(30)
    assert faces.available() and faces._det is not None


def test_a_model_that_does_not_load_turns_detection_off(monkeypatch):
    """A broken OpenCV / model on some PC: no crash, no error per photo – no faces, crop centred as before."""
    monkeypatch.setattr(faces, "_available", True)
    monkeypatch.setattr(faces, "_det", None)

    def broken():
        raise RuntimeError("DLL load failed")
    monkeypatch.setattr(faces, "_detector", broken)
    assert faces.detect(_face()) == ()
    assert faces.available() is False
    monkeypatch.setattr(faces, "_available", None)       # the next test checks again
