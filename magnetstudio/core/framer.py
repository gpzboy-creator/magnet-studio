"""Apply a frame to a photo: either a ready PNG overlay or a JSON template."""
import os
from functools import lru_cache
from pathlib import Path
from typing import Callable

from PIL import Image

from magnetstudio.core import faces as face_mod
from magnetstudio.core.frame_pairs import choose_png_frame
from magnetstudio.core.image_processor import fit_to_size, load_image, oriented_px
from magnetstudio.core.sizes import DPI, get_size

PhotoFilter = Callable[[Image.Image], Image.Image]


@lru_cache(maxsize=4)
def _frame_png(path: str, stamp: tuple[int, int], size: tuple[int, int]) -> Image.Image:
    """The PNG frame at `size`, decoded once (not once per magnet). `stamp` (mtime, bytes) makes a frame
    edited on disk load again. Callers must not change the returned image."""
    with Image.open(path) as im:
        frame = im.convert("RGBA")
    if frame.size != size:
        frame = frame.resize(size, Image.Resampling.LANCZOS)
    return frame


def apply_frame(photo: Image.Image, frame_path: str | Path | None) -> Image.Image:
    """Composite a PNG frame (RGBA, same size as the photo) on top of the photo."""
    if not frame_path:
        return photo
    st = os.stat(frame_path)
    frame = _frame_png(str(frame_path), (st.st_mtime_ns, st.st_size), photo.size)
    base = photo.convert("RGBA")
    base.alpha_composite(frame)
    out = base.convert("RGB")
    out.info["dpi"] = (DPI, DPI)
    return out


def is_template(frame_path: str | Path | None) -> bool:
    return bool(frame_path) and Path(frame_path).suffix.lower() == ".json"


def _faces(photo: Image.Image, path, photo_filter) -> Image.Image:
    """The photo's faces (core/faces, cached per file) when the pipeline uses them – centring the crop on
    the people, counting them for the copies, the face effects."""
    if getattr(photo_filter, "detect_faces", False):
        face_mod.attach(photo, path, getattr(photo_filter, "center_faces", False))
    return photo


def _load_template(frame_path, event_date: str | None):
    """The JSON frame – with the event date on its date line when one is given."""
    from magnetstudio.core.templates import load_frame, with_event_date
    frame = load_frame(frame_path)
    return with_event_date(frame, event_date) if event_date else frame


def _template_px(frame) -> tuple[int, int]:
    """The largest canvas of a JSON frame (either variant of a pair) – what its photos are printed at, at most."""
    variants = list(getattr(frame, "variants", {}).values()) or [frame]
    return (max(max(t.canvas.width, t.canvas.height) for t in variants),
            max(min(t.canvas.width, t.canvas.height) for t in variants))


def _fit_photo(photo: Image.Image, size_key: str, border_px: int = 0,
               orientation: str | None = None) -> tuple[Image.Image, int]:
    """Crop/resize to the print size (turned to `orientation`, or to the photo's). With a border
    (enlargements) the photo is fitted to the inner area; the caller pads it back with `add_border` after
    the filter ran. → (photo, border actually used)."""
    if border_px <= 0:
        return fit_to_size(photo, get_size(size_key), orientation=orientation), 0
    w, h = oriented_px(get_size(size_key), photo, orientation)
    b = max(0, min(int(border_px), min(w, h) // 4))
    return face_mod.fit(photo, (w - 2 * b, h - 2 * b)), b


def add_border(photo: Image.Image, border_px: int, color: str = "white") -> Image.Image:
    """A plain border around a print (the enlargements' "frame thickness")."""
    if border_px <= 0:
        return photo
    out = Image.new("RGB", (photo.width + 2 * border_px, photo.height + 2 * border_px), color)
    out.paste(photo.convert("RGB"), (border_px, border_px))
    out.info["dpi"] = (DPI, DPI)
    return out


def apply_gamma(img: Image.Image, gamma: float) -> Image.Image:
    """Printer colour management (MagnetOti's Gamma slider): > 1 lightens the mid-tones, < 1 darkens.
    Black and white stay put. 1.0 = unchanged."""
    gamma = float(gamma or 1.0)
    if abs(gamma - 1.0) < 1e-3:
        return img
    lut = [round(255 * (i / 255) ** (1 / gamma)) for i in range(256)]
    out = img.convert("RGB").point(lut * 3)
    out.info["dpi"] = img.info.get("dpi", (DPI, DPI))
    return out


def render_magnet(photo_paths: list[str | Path] | str | Path, size_key: str,
                  frame_path: str | Path | None = None,
                  photo_filter: PhotoFilter | None = None,
                  frame_landscape: str | Path | None = None,
                  border_px: int = 0, event_date: str | None = None) -> Image.Image:
    """Photo(s) → finished magnet.

    Order: load → fit/crop to print size → photo_filter (enhancer) → frame on top.
    PNG frame / no frame: first photo fitted to `size_key`.
    JSON template: canvas size comes from the template; photos fill its slots.
    JSON pair (portrait + landscape): the variant matching the first photo's orientation.
    PNG pair: `frame_path` for portrait photos, `frame_landscape` for landscape ones (either may be
    missing – then the other one is used for every photo).
    border_px (no frame – enlargements): a plain white border of that many pixels, inside the print size.
    """
    paths = [photo_paths] if isinstance(photo_paths, (str, Path)) else list(photo_paths)
    if is_template(frame_path):
        # a portrait/landscape pair picks the variant matching the photo (after EXIF rotation)
        from magnetstudio.core.templates import compose_auto
        frame = _load_template(frame_path, event_date)
        need = _template_px(frame)
        return compose_auto(frame, [_faces(load_image(p, need), p, photo_filter) for p in paths],
                            photo_filter=photo_filter)
    photo = _faces(load_image(paths[0], get_size(size_key).size_px), paths[0], photo_filter)
    # PNG frames: the one of the photo's orientation – or, if there is none, the photo takes the frame's
    frame, orient = choose_png_frame(frame_path, frame_landscape, photo.width > photo.height)
    photo, border = _fit_photo(photo, size_key, 0 if frame else border_px, orient)
    if photo_filter:
        photo = photo_filter(photo)
    if border:
        return add_border(photo, border)
    return apply_frame(photo, frame)


def render_magnet_preview(photo_path: str | Path, size_key: str, frame_path: str | Path | None = None,
                          photo_filter: PhotoFilter | None = None, frame_landscape: str | Path | None = None,
                          max_side: int = 420, border_px: int = 0, event_date: str | None = None) -> Image.Image:
    """A small finished-magnet image for the photo grid – same pipeline as printing, but the photo
    is decoded at reduced size (JPEG DCT scaling down to about the print size), so 100+ thumbnails render
    in seconds and a camera photo costs ~5 MB instead of ~70 MB."""
    if is_template(frame_path):
        from magnetstudio.core.templates import compose_auto
        frame = _load_template(frame_path, event_date)
        photo = _faces(load_image(photo_path, _template_px(frame), oversample=1.0), photo_path, photo_filter)
        out = compose_auto(frame, [photo], photo_filter=photo_filter)
    else:
        photo = _faces(load_image(photo_path, get_size(size_key).size_px, oversample=1.0), photo_path,
                       photo_filter)
        frame, orient = choose_png_frame(frame_path, frame_landscape, photo.width > photo.height)
        photo, border = _fit_photo(photo, size_key, 0 if frame else border_px, orient)
        if photo_filter:
            photo = photo_filter(photo)
        out = add_border(photo, border) if border else apply_frame(photo, frame)
    out.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    return out


def _enlargement(photo: Image.Image, size_key: str, frame_path=None, photo_filter: PhotoFilter | None = None,
                 frame_landscape=None, border_px: int = 0, frame_size: str = "7.5x10",
                 event_date: str | None = None) -> Image.Image:
    """An enlargement: no frame → the photo with a plain border (render_magnet with border_px).
    With a frame → the framed magnet scaled up as a whole – same proportions as the magnet (frame_size),
    never stretched – centred on a white print of size_key. 15x20 has the 7.5x10 proportions and is
    filled exactly; 10x15 / 13x18 keep small white margins. border_px = the minimum white margin."""
    png_frame, png_orient = (None, None) if is_template(frame_path) else \
        choose_png_frame(frame_path, frame_landscape, photo.width > photo.height)
    if not (png_frame or is_template(frame_path)):
        fitted, border = _fit_photo(photo, size_key, border_px)
        if photo_filter:
            fitted = photo_filter(fitted)
        return add_border(fitted, border) if border else _with_dpi(fitted)
    if is_template(frame_path):
        from magnetstudio.core.templates import compose_auto
        magnet = compose_auto(_load_template(frame_path, event_date), [photo],
                              photo_filter=photo_filter).convert("RGB")
        mw, mh = magnet.size
    else:
        magnet = None
        mw, mh = oriented_px(get_size(frame_size), photo, png_orient)   # the frame's shape, never stretched
    # the paper faces the way the magnet does (a portrait-only frame on a landscape photo → portrait print)
    W, H = oriented_px(get_size(size_key), photo,
                       "square" if mw == mh else "landscape" if mw > mh else "portrait")
    b = max(0, min(int(border_px), min(W, H) // 4))
    scale = min((W - 2 * b) / mw, (H - 2 * b) / mh)
    bw, bh = max(1, round(mw * scale)), max(1, round(mh * scale))
    if magnet is not None:                    # template: rendered at its own size, scaled as one picture
        magnet = magnet.resize((bw, bh), Image.Resampling.LANCZOS)
    else:                                     # PNG: the photo at full resolution, the frame scaled with it
        fitted = face_mod.fit(photo, (bw, bh))
        if photo_filter:
            fitted = photo_filter(fitted)
        magnet = apply_frame(fitted, png_frame)
    out = Image.new("RGB", (W, H), "white")
    out.paste(magnet, ((W - bw) // 2, (H - bh) // 2))
    return _with_dpi(out)


def _with_dpi(img: Image.Image) -> Image.Image:
    img.info["dpi"] = (DPI, DPI)
    return img


def render_enlargement(photo_path: str | Path, size_key: str, frame_path=None,
                       photo_filter: PhotoFilter | None = None, frame_landscape=None, border_px: int = 0,
                       frame_size: str = "7.5x10", event_date: str | None = None) -> Image.Image:
    photo = _faces(load_image(photo_path, get_size(size_key).size_px), photo_path, photo_filter)
    return _enlargement(photo, size_key, frame_path, photo_filter,
                        frame_landscape, border_px, frame_size, event_date)


def render_enlargement_preview(photo_path: str | Path, size_key: str, frame_path=None,
                               photo_filter: PhotoFilter | None = None, frame_landscape=None, border_px: int = 0,
                               frame_size: str = "7.5x10", max_side: int = 420,
                               event_date: str | None = None) -> Image.Image:
    photo = _faces(load_image(photo_path, get_size(size_key).size_px, oversample=1.0), photo_path, photo_filter)
    out = _enlargement(photo, size_key, frame_path, photo_filter, frame_landscape, border_px, frame_size,
                       event_date)
    out.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    return out


def adjust(img: Image.Image, exposure: float = 0, contrast: float = 0, sharpness: float = 0) -> Image.Image:
    """Global sliders (−100…100): exposure (brightness), contrast, sharpness. 0 = unchanged."""
    from PIL import ImageEnhance
    if exposure:
        img = ImageEnhance.Brightness(img).enhance(1 + exposure / 200)
    if contrast:
        img = ImageEnhance.Contrast(img).enhance(1 + contrast / 200)
    if sharpness:
        img = ImageEnhance.Sharpness(img).enhance(1 + sharpness / 50)
    img.info["dpi"] = (DPI, DPI)
    return img


class PhotoPipeline:
    """What is done to each cropped photo before the frame, from the settings: the print enhancer →
    the sliders → the effect. Also how the photo is cropped: detect_faces / center_faces (core/faces) –
    framer reads them when it loads the photo. Callable like any photo filter."""

    def __init__(self, enhance: PhotoFilter | None = None, sliders: dict | None = None, effect: str | None = None,
                 center_faces: bool = False, detect_faces: bool = False):
        self.enhance = enhance
        self.sliders = {k: v for k, v in (sliders or {}).items() if v}
        self.effect = effect if effect and effect != "none" else None
        self.center_faces = center_faces
        self.detect_faces = detect_faces or center_faces

    def __call__(self, img: Image.Image) -> Image.Image:
        faces = img.info.get("faces")
        out = img
        if self.enhance:
            out = self.enhance(out)
        if self.sliders:
            out = adjust(out, **self.sliders)
        if self.effect:
            from magnetstudio.core.effects import apply
            out = apply(out, self.effect, faces)
        if faces is not None:
            out.info["faces"] = faces
        return out


def make_enhance_filter(settings: dict) -> PhotoPipeline | None:
    """The photo pipeline from the app settings – None when nothing is on (photo printed as cropped).
    Cloud style is tried first when configured; otherwise / on failure the local LUT runs."""
    from magnetstudio.core.effects import FACE_EFFECTS
    sliders = {k: float(settings.get(k) or 0) for k in ("exposure", "contrast", "sharpness")}
    effect = settings.get("effect") or "none"
    center = bool(settings.get("face_center"))
    detect = bool(settings.get("people_copies")) or effect in FACE_EFFECTS
    base = _enhance_filter(settings)
    if base is None and not any(sliders.values()) and effect == "none" and not (center or detect):
        return None
    return PhotoPipeline(base, sliders, effect, center, detect)


def _enhance_filter(settings: dict) -> PhotoFilter | None:
    if not settings.get("enhance"):
        return None
    from magnetstudio.core.ai_enhancer import DEFAULT_GEMINI_MODEL, enhance
    from magnetstudio.core.secrets import get_api_key
    preset = settings.get("enhance_preset") or "dye_sub"
    style = settings.get("cloud_style") or None
    key = get_api_key(settings)
    model = settings.get("gemini_model") or DEFAULT_GEMINI_MODEL
    if style and key:
        return lambda img: enhance(img, preset, style, key, model)[0]
    return lambda img: enhance(img, preset)[0]
