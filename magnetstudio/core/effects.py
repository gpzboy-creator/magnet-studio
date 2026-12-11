"""Photo effects (the "🎭 אפקטים" menu) – applied to the cropped photo, after the print enhancer and the
sliders, before the frame. All local and offline; the same on the card, in the preview and in print.

Two effects use the photo's faces (core/faces – YuNet, an AI face detector):
  soft_skin  – smooth, slightly brighter skin on the faces only (the rest of the photo stays sharp)
  portrait   – "focus on the people": the background is softly blurred and darkened, the people stay sharp
Without faces they leave the photo as it is.

Sizes (blur radius, feathering) are relative to the photo, so a 420 px card and the 300 DPI print look alike.
"""
from __future__ import annotations

import logging
from typing import Callable

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageOps

from magnetstudio.core.sizes import DPI

log = logging.getLogger(__name__)

NONE = "none"


def _lut(fn: Callable[[float], float]) -> list[int]:
    return [max(0, min(255, round(fn(v)))) for v in range(256)]


def _channels(img: Image.Image, r: float, g: float, b: float, lift: float = 0) -> Image.Image:
    """Per-channel gain (and lifted blacks) through a LUT – fast on a 300 DPI photo."""
    table = []
    for gain in (r, g, b):
        table += _lut(lambda v, k=gain: lift + v * k * (255 - lift) / 255)
    return img.point(table)


def _s_curve(amount: float) -> list[int]:
    """Gentle contrast around the middle grey (amount 0…1)."""
    def f(v: float) -> float:
        x = v / 255
        y = x + amount * (x - 0.5) * (1 - abs(2 * x - 1))
        return 255 * y
    return _lut(f)


def _vignette(img: Image.Image, strength: float) -> Image.Image:
    """Darker corners (strength 0…1)."""
    small = (max(1, img.width // 8), max(1, img.height // 8))
    mask = Image.new("L", small, 0)
    d = ImageDraw.Draw(mask)
    d.ellipse((-small[0] * 0.15, -small[1] * 0.15, small[0] * 1.15, small[1] * 1.15), fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(max(small) / 6)).resize(img.size, Image.Resampling.BILINEAR)
    dark = ImageEnhance.Brightness(img).enhance(1 - strength)
    return Image.composite(img, dark, mask)


# ---------------------------------------------------------------- the effects
def bw(img, faces=()):
    g = ImageOps.grayscale(img).point(_s_curve(0.25))
    return g.convert("RGB")


def sepia(img, faces=()):
    g = ImageOps.grayscale(img)
    return ImageOps.colorize(g, black="#2a1a0c", white="#fff6e6", mid="#a5845c")


def vintage(img, faces=()):
    out = ImageEnhance.Color(img).enhance(0.75)
    out = _channels(out, 1.06, 1.0, 0.88, lift=24)          # faded blacks, warm
    return _vignette(out, 0.18)


def warm(img, faces=()):
    return _channels(img, 1.07, 1.02, 0.9)


def cool(img, faces=()):
    return _channels(img, 0.93, 1.0, 1.08)


def vivid(img, faces=()):
    out = ImageEnhance.Color(img).enhance(1.35)
    return ImageEnhance.Contrast(out).enhance(1.08)


def hdr(img, faces=()):
    """More detail in shadows and highlights: local contrast (CLAHE on the lightness)."""
    try:
        import cv2
        import numpy as np
        lab = cv2.cvtColor(np.asarray(img.convert("RGB")), cv2.COLOR_RGB2LAB)
        tiles = max(2, round(max(img.size) / 160))
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(tiles, tiles))
        lab[:, :, 0] = clahe.apply(lab[:, :, 0])
        out = Image.fromarray(cv2.cvtColor(lab, cv2.COLOR_LAB2RGB))
    except ImportError:
        out = ImageOps.autocontrast(img, cutoff=1)
    return ImageEnhance.Color(out).enhance(1.1)


def glow(img, faces=()):
    """Soft dreamy glow: a blurred copy screened over the photo."""
    small = img.reduce(4) if min(img.size) >= 64 else img
    blur = small.filter(ImageFilter.GaussianBlur(max(small.size) * 0.02)).resize(img.size, Image.Resampling.BILINEAR)
    return Image.blend(img, ImageChops.screen(img, blur), 0.35)


def _ellipse_mask(size: tuple[int, int], boxes: list[tuple[float, float, float, float]],
                  feather: float) -> Image.Image:
    """White ellipses (boxes in pixels) on black, feathered – drawn at a quarter size, then scaled up."""
    q = 4 if min(size) >= 64 else 1
    small = (max(1, size[0] // q), max(1, size[1] // q))
    mask = Image.new("L", small, 0)
    d = ImageDraw.Draw(mask)
    for x0, y0, x1, y1 in boxes:
        d.ellipse((x0 / q, y0 / q, x1 / q, y1 / q), fill=255)
    if feather > 0:
        mask = mask.filter(ImageFilter.GaussianBlur(feather / q))
    return mask.resize(size, Image.Resampling.BILINEAR)


def soft_skin(img, faces=()):
    """AI: smoother, slightly brighter skin on the faces – edges (eyes, hair) stay sharp."""
    from magnetstudio.core.faces import main_faces
    people = main_faces(faces)
    if not people:
        return img
    W, H = img.size
    boxes = [((f.x - 0.1 * f.w) * W, (f.y - 0.05 * f.h) * H, (f.x + 1.1 * f.w) * W, (f.y + 1.1 * f.h) * H)
             for f in people]
    face_px = max(f.w * W for f in people)
    try:
        import cv2
        import numpy as np
        d = int(max(5, min(15, face_px / 18))) | 1
        smooth = Image.fromarray(cv2.bilateralFilter(np.asarray(img.convert("RGB")), d, 45, d * 2))
    except ImportError:
        smooth = img.filter(ImageFilter.GaussianBlur(max(1.0, face_px / 120)))
    smooth = ImageEnhance.Brightness(smooth).enhance(1.04)
    mask = _ellipse_mask(img.size, boxes, feather=face_px * 0.08).point(lambda v: v * 0.75)
    return Image.composite(smooth, img, mask)


def portrait(img, faces=()):
    """AI: focus on the people – the background is softly blurred and a little darker."""
    from magnetstudio.core.faces import main_faces
    people = main_faces(faces)
    if not people:
        return img
    W, H = img.size
    boxes = []
    for f in people:              # the head and the body below it
        boxes.append(((f.x - 0.35 * f.w) * W, (f.y - 0.45 * f.h) * H, (f.x + 1.35 * f.w) * W, (f.y + 1.3 * f.h) * H))
        boxes.append(((f.x - 1.0 * f.w) * W, (f.y + 0.6 * f.h) * H, (f.x + 2.0 * f.w) * W, (f.y + 5.0 * f.h) * H))
    mask = _ellipse_mask(img.size, boxes, feather=max(W, H) * 0.04)
    small = img.reduce(4) if min(img.size) >= 64 else img
    bg = small.filter(ImageFilter.GaussianBlur(max(small.size) * 0.008)).resize(img.size, Image.Resampling.BILINEAR)
    bg = ImageEnhance.Brightness(bg).enhance(0.92)
    return Image.composite(img, bg, mask)


# key → (Hebrew label, function); the menu shows them in this order
EFFECTS: dict[str, tuple[str, Callable]] = {
    NONE: ("ללא אפקט", None),
    "vivid": ("צבעים עזים", vivid),
    "hdr": ("פרטים חדים (HDR)", hdr),
    "warm": ("גוון חם", warm),
    "cool": ("גוון קר", cool),
    "glow": ("זוהר רך", glow),
    "vintage": ("וינטג'", vintage),
    "sepia": ("ספיה", sepia),
    "bw": ("שחור-לבן", bw),
    "soft_skin": ("עור חלק ופנים מוארות (AI)", soft_skin),
    "portrait": ("פוקוס על האנשים (AI)", portrait),
}
FACE_EFFECTS = {"soft_skin", "portrait"}       # need the faces (core/faces)


SHORT = {"hdr": "HDR", "soft_skin": "עור חלק", "portrait": "פוקוס על האנשים"}   # on the toolbar button


def label(key: str | None) -> str:
    return EFFECTS.get(key or NONE, EFFECTS[NONE])[0]


def short_label(key: str | None) -> str:
    return SHORT.get(key or NONE) or label(key)


def apply(img: Image.Image, key: str | None, faces=()) -> Image.Image:
    """The effect `key` on the photo (RGB). Unknown / "none" → the photo unchanged."""
    fn = EFFECTS.get(key or NONE, (None, None))[1]
    if fn is None:
        return img
    try:
        out = fn(img.convert("RGB") if img.mode != "RGB" else img, faces or ())
    except Exception:                                                # noqa: BLE001 – never lose the print
        log.exception("Effect %s failed – photo printed without it", key)
        return img
    out.info["dpi"] = img.info.get("dpi", (DPI, DPI))
    return out
