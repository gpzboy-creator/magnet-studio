"""Load photos and fit them to a target magnet size."""
import warnings
from math import ceil
from pathlib import Path

from PIL import Image, ImageOps

from magnetstudio.core.sizes import MagnetSize

# A JPEG is decoded at 1/2, 1/4 … of its size only while it keeps this many times the pixels the print needs:
# a 24 MP camera photo for a 7.5x10 magnet decodes at 1/2 – about half the time and a quarter of the memory,
# and the print is the same (measured: PSNR 51 dB against a full decode, 97 % of the fine-detail contrast).
# At 1× (1/4 for that photo) fine detail lost ~13 % – fine for screen previews, not for prints.
PRINT_OVERSAMPLE = 2.0

# Pillow refuses images over ~179 MP as a "decompression bomb" – a 200 MP phone photo (Samsung Ultra) was
# rejected. JPEGs are decoded at 1/4 – 1/8 here (≈ 40 MB), so allow up to 300 MP; other formats are
# decoded whole, so they stay limited (MAX_FULL_DECODE).
Image.MAX_IMAGE_PIXELS = 150_000_000          # Pillow: warning above this, error above twice this
MAX_FULL_DECODE = 100_000_000                 # PNG / WebP / TIFF: ~300-400 MB decoded – more is refused
warnings.filterwarnings("ignore", category=Image.DecompressionBombWarning)   # big phone photos are expected


def load_image(path: str | Path, min_size: tuple[int, int] | None = None,
               oversample: float = PRINT_OVERSAMPLE) -> Image.Image:
    """Open an image and apply EXIF orientation (camera / phone photos) → RGB.

    min_size = (w, h) the photo will be printed at, at most (either orientation): a JPEG is then decoded
    straight at a reduced scale (DCT scaling) that still leaves `oversample`× those pixels. Without it –
    or for PNG / WebP – the full image is decoded."""
    img = Image.open(path)
    if img.format != "JPEG" and img.width * img.height > MAX_FULL_DECODE:
        img.close()
        raise Image.DecompressionBombError(f"{img.width}x{img.height}: too big to decode whole")
    if min_size and img.format == "JPEG":
        long_side, short_side = max(min_size), min(min_size)
        # the photo's long side ends up on the print's long side (fit_to_size turns the print to the photo),
        # and the EXIF rotation swaps both sides together – so the stored orientation decides
        want = (long_side, short_side) if img.width >= img.height else (short_side, long_side)
        img.draft("RGB", (ceil(want[0] * oversample), ceil(want[1] * oversample)))
    img.load()                                      # in_place transposes the decoded pixels – decode first
    ImageOps.exif_transpose(img, in_place=True)     # no copy of a 70 MB camera image
    return img if img.mode == "RGB" else img.convert("RGB")


def oriented_px(size: MagnetSize, img: Image.Image, orientation: str | None = None) -> tuple[int, int]:
    """The print size turned to `orientation` ("portrait" / "landscape"), or – None / "square" – to the
    photo's own orientation."""
    w, h = size.size_px
    if w == h:
        return w, h
    if orientation in ("portrait", "landscape"):
        landscape = orientation == "landscape"
    else:
        landscape = img.width > img.height
    return (max(w, h), min(w, h)) if landscape else (min(w, h), max(w, h))


def fit_to_size(img: Image.Image, size: MagnetSize, auto_rotate: bool = True,
                orientation: str | None = None) -> Image.Image:
    """Center-crop and resize so the image fills the magnet exactly – turned to the photo's orientation,
    or to `orientation` when the frame decides (a portrait-only frame: a landscape photo is cropped to
    portrait rather than the frame stretched). With faces attached (core/faces.attach) the crop keeps
    the people instead of the middle."""
    from magnetstudio.core.faces import fit
    if not auto_rotate and orientation is None:
        return fit(img, size.size_px)
    return fit(img, oriented_px(size, img, orientation))
