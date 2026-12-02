"""Portrait / landscape PNG frames: which one each photo gets – decided by the files, not by the slot.

- `frame_orientation(path)`: from the PNG's own size (header only, cached by modification time).
- `choose_png_frame(a, b, photo_landscape)`: the frame matching the photo's orientation (after EXIF
  rotation). With no frame for that orientation the magnet takes the shape of the frame there is – the photo is
  cropped to it – instead of the frame being stretched to the photo (text and ornaments came out squashed).
- `find_partner(path, candidates)`: the same design in the other orientation, by name: "wedding_portrait" ↔
  "wedding_landscape", "חתונה אורך" ↔ "חתונה רוחב", "x_P" ↔ "x_L", "x_7.5x10" ↔ "x_10x7.5" …

JSON frames are not handled here: a pair (portrait + landscape in one file) already picks per photo
(templates.compose_auto); a single-orientation template crops the photo into its window.
"""
from __future__ import annotations

import logging
import os
import re
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path

from PIL import Image

log = logging.getLogger(__name__)

PORTRAIT, LANDSCAPE, SQUARE = "portrait", "landscape", "square"

# words that only say which way the frame stands – removed to compare two names
_ORIENT_WORDS = (r"portrait|landscape|vertical|horizontal|vert|horiz|horz|port|land|tall|wide|"
                 r"לאורך|לרוחב|אורך|רוחב|אנכי|אופקי|אנכית|אופקית|עומד|עומדת|שוכב|שוכבת")
_SIZE = re.compile(r"\d+(?:[.,]\d+)?\s*[x×*]\s*\d+(?:[.,]\d+)?")
_WORDS = re.compile(rf"(?<![^\W_])(?:{_ORIENT_WORDS})(?![^\W_])", re.IGNORECASE)
_LETTER = re.compile(r"(?<![^\W_])[plvh](?![^\W_])", re.IGNORECASE)     # "_P" / "-L" / " V" / "(H)"
_SEPS = re.compile(r"[\W_]+")


@lru_cache(maxsize=256)
def _orientation(path: str, _stamp: tuple) -> str:
    with Image.open(path) as im:                 # reads the header only
        w, h = im.size
    if abs(w - h) <= max(2, round(0.02 * max(w, h))):
        return SQUARE
    return LANDSCAPE if w > h else PORTRAIT


def frame_orientation(path: str | Path | None) -> str | None:
    """portrait / landscape / square for a PNG frame; None when there is no readable file."""
    if not path:
        return None
    try:
        st = os.stat(path)
        return _orientation(str(path), (st.st_mtime_ns, st.st_size))
    except (OSError, ValueError) as e:
        log.warning("Cannot read frame %s: %s", path, e)
        return None


def frame_key(path: str | Path) -> str:
    """The name of a frame without what only says its orientation or size – the same for both
    orientations of one design."""
    s = Path(path).stem.lower()
    s = _SIZE.sub(" ", s)
    s = _WORDS.sub(" ", s)
    s = _LETTER.sub(" ", s)
    return _SEPS.sub(" ", s).strip()


def opposite(orientation: str | None) -> str | None:
    return {PORTRAIT: LANDSCAPE, LANDSCAPE: PORTRAIT}.get(orientation or "")


def find_partner(path: str | Path, candidates: Iterable[str | Path]) -> Path | None:
    """The PNG among `candidates` that is the same design in the other orientation (same frame_key);
    one in the same folder wins. None when there is none (or the frame is square)."""
    path = Path(path)
    want = opposite(frame_orientation(path))
    key = frame_key(path)
    if want is None or not key:
        return None
    found = [Path(c) for c in candidates
             if Path(c).suffix.lower() == ".png" and Path(c).resolve() != path.resolve()
             and frame_key(c) == key and frame_orientation(c) == want]
    if not found:
        return None
    found.sort(key=lambda c: (c.parent.resolve() != path.parent.resolve(), c.name.lower()))
    return found[0]


def png_pair(a: str | Path | None, b: str | Path | None) -> tuple[str | None, str | None]:
    """Two PNG frames in any order → (portrait, landscape) by their real orientation (a square frame
    counts as portrait). Slots hold whatever the user loaded – a landscape file in the "portrait" slot
    is still the landscape frame."""
    portrait = landscape = None
    for f in (a, b):
        o = frame_orientation(f)
        if o == LANDSCAPE:
            landscape = landscape or str(f)
        elif o in (PORTRAIT, SQUARE):
            portrait = portrait or str(f)
    return portrait, landscape


def choose_png_frame(a: str | Path | None, b: str | Path | None,
                     photo_landscape: bool) -> tuple[str | None, str | None]:
    """→ (frame for this photo, the magnet's orientation: portrait / landscape / square / None = follow
    the photo). The frame of the photo's orientation; if there is none, the other one – and the magnet
    takes ITS orientation (the photo is cropped), never the frame stretched to the photo."""
    portrait, landscape = png_pair(a, b)
    want, other = (landscape, portrait) if photo_landscape else (portrait, landscape)
    frame = want or other
    if frame is None:
        return None, None
    return frame, frame_orientation(frame)
