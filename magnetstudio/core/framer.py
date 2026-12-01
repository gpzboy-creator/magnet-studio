"""Apply a frame to a photo: either a ready PNG overlay or a JSON template."""
from pathlib import Path
from typing import Callable

from PIL import Image, ImageOps

from magnetstudio.core.image_processor import fit_to_size, load_image
from magnetstudio.core.sizes import DPI, get_size

PhotoFilter = Callable[[Image.Image], Image.Image]


def apply_frame(photo: Image.Image, frame_path: str | Path | None) -> Image.Image:
    """Composite a PNG frame (RGBA, same size as the photo) on top of the photo."""
    if not frame_path:
        return photo
    frame = Image.open(frame_path).convert("RGBA")
    if frame.size != photo.size:
        frame = frame.resize(photo.size, Image.Resampling.LANCZOS)
    base = photo.convert("RGBA")
    base.alpha_composite(frame)
    out = base.convert("RGB")
    out.info["dpi"] = (DPI, DPI)
    return out


def is_template(frame_path: str | Path | None) -> bool:
    return bool(frame_path) and Path(frame_path).suffix.lower() == ".json"


def _load_template(frame_path, event_date: str | None):
    """The JSON frame – with the event date on its date line when one is given."""
    from magnetstudio.core.templates import load_frame, with_event_date
    frame = load_frame(frame_path)
    return with_event_date(frame, event_date) if event_date else frame


def _fit_photo(photo: Image.Image, size_key: str, border_px: int = 0) -> tuple[Image.Image, int]:
    """Crop/resize to the print size. With a border (enlargements) the photo is fitted to the inner
    area; the caller pads it back with `add_border` after the filter ran. → (photo, border actually used)."""
    if border_px <= 0:
        return fit_to_size(photo, get_size(size_key)), 0
    w, h = get_size(size_key).size_px
    if (photo.width > photo.height) != (w > h) and w != h:
        w, h = h, w
    b = max(0, min(int(border_px), min(w, h) // 4))
    return ImageOps.fit(photo, (w - 2 * b, h - 2 * b), method=Image.Resampling.LANCZOS), b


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
        return compose_auto(_load_template(frame_path, event_date), [load_image(p) for p in paths],
                            photo_filter=photo_filter)
    photo, border = _fit_photo(load_image(paths[0]), size_key, 0 if frame_path or frame_landscape else border_px)
    if photo_filter:
        photo = photo_filter(photo)
    if border:
        return add_border(photo, border)
    frame = frame_path
    if frame_landscape and (photo.width > photo.height or not frame_path):
        frame = frame_landscape
    return apply_frame(photo, frame)


def render_magnet_preview(photo_path: str | Path, size_key: str, frame_path: str | Path | None = None,
                          photo_filter: PhotoFilter | None = None, frame_landscape: str | Path | None = None,
                          max_side: int = 420, border_px: int = 0, event_date: str | None = None) -> Image.Image:
    """A small finished-magnet image for the photo grid – same pipeline as printing, but the photo
    is decoded at reduced size (JPEG draft mode), so 50+ thumbnails render in seconds."""
    from PIL import ImageOps
    with Image.open(photo_path) as im:
        im.draft("RGB", (1400, 1400))           # JPEG: decode at 1/2, 1/4 … – much faster
        photo = ImageOps.exif_transpose(im).convert("RGB")
    if is_template(frame_path):
        from magnetstudio.core.templates import compose_auto
        out = compose_auto(_load_template(frame_path, event_date), [photo], photo_filter=photo_filter)
    else:
        photo, border = _fit_photo(photo, size_key, 0 if frame_path or frame_landscape else border_px)
        if photo_filter:
            photo = photo_filter(photo)
        frame = frame_path
        if frame_landscape and (photo.width > photo.height or not frame_path):
            frame = frame_landscape
        out = add_border(photo, border) if border else apply_frame(photo, frame)
    out.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    return out


def _oriented(size_key: str, photo: Image.Image) -> tuple[int, int]:
    """A print size turned to the photo's orientation (the rule fit_to_size uses)."""
    w, h = get_size(size_key).size_px
    if (photo.width > photo.height) != (w > h) and w != h:
        w, h = h, w
    return w, h


def _enlargement(photo: Image.Image, size_key: str, frame_path=None, photo_filter: PhotoFilter | None = None,
                 frame_landscape=None, border_px: int = 0, frame_size: str = "7.5x10",
                 event_date: str | None = None) -> Image.Image:
    """An enlargement: no frame → the photo with a plain border (render_magnet with border_px).
    With a frame → the framed magnet scaled up as a whole – same proportions as the magnet (frame_size),
    never stretched – centred on a white print of size_key. 15x20 has the 7.5x10 proportions and is
    filled exactly; 10x15 / 13x18 keep small white margins. border_px = the minimum white margin."""
    if not (frame_path or frame_landscape):
        fitted, border = _fit_photo(photo, size_key, border_px)
        if photo_filter:
            fitted = photo_filter(fitted)
        return add_border(fitted, border) if border else _with_dpi(fitted)
    W, H = _oriented(size_key, photo)
    b = max(0, min(int(border_px), min(W, H) // 4))
    if is_template(frame_path):
        from magnetstudio.core.templates import compose_auto
        magnet = compose_auto(_load_template(frame_path, event_date), [photo],
                              photo_filter=photo_filter).convert("RGB")
        mw, mh = magnet.size
    else:
        magnet = None
        mw, mh = _oriented(frame_size, photo)
    scale = min((W - 2 * b) / mw, (H - 2 * b) / mh)
    bw, bh = max(1, round(mw * scale)), max(1, round(mh * scale))
    if magnet is not None:                    # template: rendered at its own size, scaled as one picture
        magnet = magnet.resize((bw, bh), Image.Resampling.LANCZOS)
    else:                                     # PNG: the photo at full resolution, the frame scaled with it
        fitted = ImageOps.fit(photo, (bw, bh), method=Image.Resampling.LANCZOS)
        if photo_filter:
            fitted = photo_filter(fitted)
        frame = frame_path
        if frame_landscape and (fitted.width > fitted.height or not frame_path):
            frame = frame_landscape
        magnet = apply_frame(fitted, frame)
    out = Image.new("RGB", (W, H), "white")
    out.paste(magnet, ((W - bw) // 2, (H - bh) // 2))
    return _with_dpi(out)


def _with_dpi(img: Image.Image) -> Image.Image:
    img.info["dpi"] = (DPI, DPI)
    return img


def render_enlargement(photo_path: str | Path, size_key: str, frame_path=None,
                       photo_filter: PhotoFilter | None = None, frame_landscape=None, border_px: int = 0,
                       frame_size: str = "7.5x10", event_date: str | None = None) -> Image.Image:
    return _enlargement(load_image(photo_path), size_key, frame_path, photo_filter, frame_landscape,
                        border_px, frame_size, event_date)


def render_enlargement_preview(photo_path: str | Path, size_key: str, frame_path=None,
                               photo_filter: PhotoFilter | None = None, frame_landscape=None, border_px: int = 0,
                               frame_size: str = "7.5x10", max_side: int = 420,
                               event_date: str | None = None) -> Image.Image:
    with Image.open(photo_path) as im:
        im.draft("RGB", (1400, 1400))
        photo = ImageOps.exif_transpose(im).convert("RGB")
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


def make_enhance_filter(settings: dict) -> PhotoFilter | None:
    """Photo filter from app settings, or None when the enhancer is off.
    Cloud style is tried first when configured; otherwise / on failure the local LUT runs."""
    adj = {k: float(settings.get(k) or 0) for k in ("exposure", "contrast", "sharpness")}
    base = _enhance_filter(settings)
    if not any(adj.values()):
        return base
    if base is None:
        return lambda img: adjust(img, **adj)
    return lambda img: adjust(base(img), **adj)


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
