"""Faces in a photo – for counting the people (copies: a magnet for everyone in the picture) and for
centring the crop on them (a magnet cut from a wider photo keeps the people, not the middle of the frame).

The detector is YuNet (OpenCV's face detector, MIT, 230 KB, assets/models/) – offline, ~15-90 ms a photo
on a CPU. Without OpenCV (or the model) everything here still works: no faces are found, so the count is
unknown and the crop stays centred, exactly as before.

Faces are stored normalised (0…1 of the photo after its EXIF rotation), so a result found on the small
thumbnail decode is the same one the print uses. Results are cached per file (path + mtime + size).

"People" are the main faces: a face much smaller than the biggest one is someone in the background
(a guest walking behind the couple) – it is not counted and the crop does not try to keep it.
"""
from __future__ import annotations

import logging
import os
import threading
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from magnetstudio import paths

log = logging.getLogger(__name__)

MODEL_FILE = "face_detection_yunet_2023mar.onnx"
DETECT_SIDE = 800          # the photo is detected at this long side (group-photo faces stay ≥ ~20 px),
                           # on a fixed DETECT_SIDE² canvas: one detector, one input size – OpenCV keeps a
                           # buffer per input size (~25 MB each; it grew to +150 MB with mixed photo shapes)
SCORE_THRESHOLD = 0.75     # YuNet confidence
MIN_FACE = 0.012           # smaller than 1.2 % of the long side: noise (a pattern, a poster), not a person
BACKGROUND_RATIO = 0.4     # smaller than 40 % of the biggest face's height: in the background, not counted
CACHE_SIZE = 5000


@dataclass(frozen=True)
class Face:
    x: float       # left, 0…1 of the width
    y: float       # top, 0…1 of the height
    w: float
    h: float
    score: float = 1.0

    @property
    def cx(self) -> float:
        return self.x + self.w / 2

    @property
    def cy(self) -> float:
        return self.y + self.h / 2


# ---------------------------------------------------------------- detector
_available: bool | None = None
_det = None                         # one detector for all threads (each one costs ~80 MB) – under _det_lock
_det_lock = threading.Lock()
_cache: OrderedDict[tuple, tuple[Face, ...]] = OrderedDict()
_by_path: dict[str, tuple] = {}      # path → its newest cache key (cached() without a stat)
_lock = threading.Lock()


def model_path() -> Path:
    return paths.MODELS_DIR / MODEL_FILE


def available() -> bool:
    """OpenCV and the model are there (checked once, without importing OpenCV – that takes 1-2 s on a cold
    start; warm_up() loads it in the background). If loading fails later, it turns False."""
    global _available
    if _available is None:
        import importlib.util
        _available = importlib.util.find_spec("cv2") is not None and model_path().is_file()
        log.info("Face detection: %s", "YuNet" if _available else "off (OpenCV or the model missing)")
    return _available


def _unavailable(e: BaseException) -> None:
    global _available
    if _available:
        log.warning("Face detection unavailable: %s", e)
    _available = False


def warm_up() -> threading.Thread | None:
    """Load OpenCV and the model in the background (app start), so the first photo does not wait for it."""
    if not available():
        return None

    def run() -> None:
        try:
            import cv2
            with _det_lock:
                _detector()
            log.info("Face detection: YuNet ready (OpenCV %s)", cv2.__version__)
        except Exception as e:                                       # noqa: BLE001 – missing / broken DLL
            _unavailable(e)
    t = threading.Thread(target=run, name="faces-warm-up", daemon=True)
    t.start()
    return t


def _detector():
    global _det
    if _det is None:
        os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")          # OpenCV 5 warns about DNN targets on stderr
        import cv2
        _det = cv2.FaceDetectorYN.create(str(model_path()), "", (DETECT_SIDE, DETECT_SIDE), SCORE_THRESHOLD,
                                         0.3, 500)
    return _det


def detect(img: Image.Image) -> tuple[Face, ...]:
    """All faces in the photo, biggest first. () when detection is unavailable or fails."""
    if not available():
        return ()
    try:
        import cv2
        import numpy as np
    except Exception as e:                                          # noqa: BLE001 – missing / broken DLL
        _unavailable(e)
        return ()
    try:
        small = img.convert("RGB")
        scale = min(1.0, DETECT_SIDE / max(small.size))
        if scale < 1:
            small = small.resize((max(1, round(small.width * scale)), max(1, round(small.height * scale))),
                                 Image.Resampling.BILINEAR)
        w, h = small.size
        canvas = np.zeros((DETECT_SIDE, DETECT_SIDE, 3), np.uint8)    # the photo at the top-left
        canvas[:h, :w] = cv2.cvtColor(np.asarray(small), cv2.COLOR_RGB2BGR)
        with _det_lock:
            det = _detector()
            _, found = det.detect(canvas)
    except Exception:                                               # noqa: BLE001
        log.exception("Face detection failed")
        if _det is None:                    # the model itself does not load – stop trying for every photo
            _unavailable(RuntimeError("the face model did not load"))
        return ()
    if found is None:
        return ()
    faces = []
    for row in found:
        fx, fy, fw, fh = (float(v) for v in row[:4])
        fx, fy = max(0.0, fx), max(0.0, fy)
        fw, fh = min(fw, w - fx), min(fh, h - fy)
        if fw <= 0 or fh <= 0 or max(fw, fh) < MIN_FACE * max(w, h):
            continue
        faces.append(Face(fx / w, fy / h, fw / w, fh / h, float(row[-1])))
    faces.sort(key=lambda f: f.w * f.h, reverse=True)
    return tuple(faces)


def _key(path: str | Path) -> tuple | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return str(path), st.st_mtime_ns, st.st_size


def faces_for(path: str | Path, img: Image.Image) -> tuple[Face, ...]:
    """The faces of the photo at `path` (`img` = it, decoded at any size) – cached per file."""
    key = _key(path)
    if key is not None:
        with _lock:
            hit = _cache.get(key)
            if hit is not None:
                _cache.move_to_end(key)
                return hit
    faces = detect(img)
    if key is not None and available():
        with _lock:
            _cache[key] = faces
            _by_path[key[0]] = key
            while len(_cache) > CACHE_SIZE:
                old, _ = _cache.popitem(last=False)
                if _by_path.get(old[0]) == old:
                    del _by_path[old[0]]
    return faces


def cached(path: str | Path) -> tuple[Face, ...] | None:
    """The faces already found for this file – None when it was not looked at yet (no disk access: safe
    on the GUI thread)."""
    with _lock:
        key = _by_path.get(str(path))
        return _cache.get(key) if key else None


def clear_cache() -> None:
    with _lock:
        _cache.clear()
        _by_path.clear()


# ---------------------------------------------------------------- people
def main_faces(faces: tuple[Face, ...] | list[Face]) -> list[Face]:
    """The people the photo is of – background faces (much smaller than the biggest) left out."""
    if not faces:
        return []
    biggest = max(f.h for f in faces)
    return [f for f in faces if f.h >= BACKGROUND_RATIO * biggest]


def people_count(faces) -> int:
    return len(main_faces(faces or ()))


def copies_for_people(count: int | None, default: int, maximum: int) -> int:
    """Copies for a photo with `count` people: one each, at most `maximum`; no faces / unknown → `default`."""
    if not count:
        return default
    return max(1, min(int(count), max(1, int(maximum))))


# ---------------------------------------------------------------- crop
def attach(img: Image.Image, path: str | Path, center: bool = True) -> Image.Image:
    """Find the photo's faces (cached) and keep them on the image for fit() and the effects:
    img.info["faces"]; img.info["center_faces"] = centre the crop on them."""
    img.info["faces"] = faces_for(path, img)
    img.info["center_faces"] = bool(center)
    return img


def _axis_start(total: float, crop: float, lo: float, hi: float, weighted: float, anchor: float) -> float:
    """Where a `crop`-long window starts on a `total`-long axis so it keeps [lo, hi] (the people):
    the region at `anchor` of the window when it fits, otherwise centred on their weighted middle."""
    if crop >= total:
        return 0.0
    if hi - lo <= crop:
        start = (lo + hi) / 2 - anchor * crop
        start = min(max(start, hi - crop), lo)       # all of the region stays inside
    else:
        start = weighted - crop / 2
    return min(max(start, 0.0), total - crop)


def crop_box(img_size: tuple[int, int], out_size: tuple[int, int],
             faces=None) -> tuple[float, float, float, float]:
    """The crop (left, top, right, bottom) that gives the out_size proportions – ImageOps.fit's centred
    crop, moved to keep the people when there are faces."""
    iw, ih = img_size
    tw, th = out_size
    if iw / ih > tw / th:
        cw, ch = ih * tw / th, float(ih)
    else:
        cw, ch = float(iw), iw * th / tw
    left, top = (iw - cw) / 2, (ih - ch) / 2
    people = main_faces(faces or ())
    if people:
        # a little room around each face (hair, chin); the faces sit a bit above the middle vertically
        lo_x = min(f.x - 0.25 * f.w for f in people) * iw
        hi_x = max(f.x + 1.25 * f.w for f in people) * iw
        lo_y = min(f.y - 0.35 * f.h for f in people) * ih
        hi_y = max(f.y + 1.6 * f.h for f in people) * ih
        area = sum(f.w * f.h for f in people)
        wx = sum(f.cx * f.w * f.h for f in people) / area * iw
        wy = sum(f.cy * f.w * f.h for f in people) / area * ih
        left = _axis_start(iw, cw, max(0, lo_x), min(iw, hi_x), wx, 0.5)
        top = _axis_start(ih, ch, max(0, lo_y), min(ih, hi_y), wy, 0.45)
    return left, top, left + cw, top + ch


def map_faces(faces, img_size: tuple[int, int], box: tuple[float, float, float, float]) -> tuple[Face, ...]:
    """The faces in the coordinates of the crop `box` (those that are still in it)."""
    iw, ih = img_size
    l, t, r, b = box
    cw, ch = r - l, b - t
    out = []
    for f in faces or ():
        x0, y0 = max(f.x * iw, l), max(f.y * ih, t)
        x1, y1 = min((f.x + f.w) * iw, r), min((f.y + f.h) * ih, b)
        if x1 - x0 > 0.5 * f.w * iw and y1 - y0 > 0.5 * f.h * ih:     # at least half of the face is in
            out.append(Face((x0 - l) / cw, (y0 - t) / ch, (x1 - x0) / cw, (y1 - y0) / ch, f.score))
    return tuple(out)


def fit(img: Image.Image, size: tuple[int, int],
        method: Image.Resampling = Image.Resampling.LANCZOS) -> Image.Image:
    """Crop to the size's proportions and resize (like ImageOps.fit). With faces on the image (attach)
    and centring on, the crop keeps the people; the faces go along (out.info["faces"]) for the effects.
    No faces → exactly ImageOps.fit's centred crop."""
    faces = img.info.get("faces") or ()
    center = img.info.get("center_faces", False)
    box = crop_box(img.size, size, faces if center else None)
    out = img.resize(size, method, box=box)
    if faces:
        out.info["faces"] = map_faces(faces, img.size, box)
    return out
