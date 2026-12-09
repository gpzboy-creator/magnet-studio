"""Draws the MagnetStudio app icon (an original design: a framed photo held by a red magnet) and writes
every format the builds need:

    python packaging/make_icon.py
      → packaging/icons/MagnetStudio.ico   (Windows: exe, shortcuts, installer – 16…256 px)
      → packaging/icons/MagnetStudio.icns  (macOS app)
      → magnetstudio/assets/ui/app_icon.png (window / taskbar icon at run time, 256 px)

Drawn at 4× and scaled down, so the edges are smooth at every size.
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
S = 1024 * 4          # drawing scale


def _gradient(size, top, bottom) -> Image.Image:
    g = Image.linear_gradient("L").resize((size, size))
    return Image.composite(Image.new("RGB", (size, size), bottom), Image.new("RGB", (size, size), top), g)


def draw() -> Image.Image:
    k = S / 1024
    icon = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    # rounded tile with a deep blue → violet gradient
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([40 * k, 40 * k, 984 * k, 984 * k], radius=210 * k, fill=255)
    icon.paste(_gradient(S, (38, 70, 160), (118, 52, 150)), (0, 0), mask)

    # the magnet photo: white border, a little tilted, soft shadow
    card = Image.new("RGBA", (int(560 * k), int(700 * k)), (0, 0, 0, 0))
    cd = ImageDraw.Draw(card)
    cw, ch = card.size
    cd.rounded_rectangle([0, 0, cw - 1, ch - 1], radius=26 * k, fill=(255, 255, 255, 255))
    m = 44 * k
    photo = _gradient(int(cw - 2 * m), (255, 196, 120), (250, 120, 110)).resize((int(cw - 2 * m), int(ch - 2 * m - 90 * k)))
    pd = ImageDraw.Draw(photo)
    pw, ph = photo.size
    pd.ellipse([pw * 0.58, ph * 0.12, pw * 0.86, ph * 0.12 + pw * 0.28], fill=(255, 244, 214))       # sun
    pd.polygon([(0, ph), (pw * 0.38, ph * 0.46), (pw * 0.72, ph), ], fill=(70, 110, 170))           # hills
    pd.polygon([(pw * 0.40, ph), (pw * 0.70, ph * 0.58), (pw, ph * 0.86), (pw, ph)], fill=(52, 86, 140))
    card.paste(photo, (int(m), int(m)))
    cd.rounded_rectangle([m, ch - m - 52 * k, cw - m, ch - m - 22 * k], radius=12 * k, fill=(226, 228, 238))  # caption bar
    card = card.rotate(-8, resample=Image.Resampling.BICUBIC, expand=True)
    shadow = Image.new("RGBA", card.size, (0, 0, 0, 0))
    shadow.putalpha(card.getchannel("A").point(lambda a: a * 0.45))
    shadow = shadow.filter(ImageFilter.GaussianBlur(28 * k))
    x, y = int(512 * k - card.width / 2), int(590 * k - card.height / 2)
    icon.alpha_composite(shadow, (x + int(18 * k), y + int(26 * k)))
    icon.alpha_composite(card, (x, y))

    # a red horseshoe magnet (∩) holding the photo by its top edge
    W, H, w = int(330 * k), int(330 * k), int(96 * k)
    shape = Image.new("L", (W, H), 0)
    sd = ImageDraw.Draw(shape)
    sd.ellipse([0, 0, W - 1, W - 1], fill=255)                     # outer half-circle …
    sd.rectangle([0, W // 2, W - 1, H - 1], fill=255)             # … and the legs
    sd.ellipse([w, w, W - 1 - w, W - 1 - w], fill=0)              # hollow inside
    sd.rectangle([w, W // 2, W - 1 - w, H - 1], fill=0)
    mag = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    mag.paste(Image.new("RGBA", (W, H), (228, 40, 56, 255)), (0, 0), shape)
    poles = Image.new("L", (W, H), 0)
    ImageDraw.Draw(poles).rectangle([0, H - int(78 * k), W - 1, H - 1], fill=255)
    poles = Image.composite(poles, Image.new("L", (W, H), 0), shape)
    mag.paste(Image.new("RGBA", (W, H), (238, 240, 248, 255)), (0, 0), poles)
    mag = mag.rotate(-8, resample=Image.Resampling.BICUBIC, expand=True)
    mshadow = Image.new("RGBA", mag.size, (0, 0, 0, 0))
    mshadow.putalpha(mag.getchannel("A").point(lambda a: a * 0.4))
    mshadow = mshadow.filter(ImageFilter.GaussianBlur(16 * k))
    mx, my = int(512 * k - mag.width / 2 + 40 * k), int(70 * k)
    icon.alpha_composite(mshadow, (mx + int(10 * k), my + int(16 * k)))
    icon.alpha_composite(mag, (mx, my))
    return icon.resize((1024, 1024), Image.Resampling.LANCZOS)


def main() -> None:
    img = draw()
    out = ROOT / "packaging" / "icons"
    out.mkdir(parents=True, exist_ok=True)
    img.save(out / "MagnetStudio.ico", sizes=[(s, s) for s in (16, 20, 24, 32, 40, 48, 64, 128, 256)])
    img.save(out / "MagnetStudio.icns")
    img.resize((256, 256), Image.Resampling.LANCZOS).save(ROOT / "magnetstudio" / "assets" / "ui" / "app_icon.png")
    img.save(out / "MagnetStudio-1024.png")
    print("icons →", out)


if __name__ == "__main__":
    main()
