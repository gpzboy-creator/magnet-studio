"""Shared UI helpers: bidi-safe text, fast thumbnails.

(Queue cards: ui/components/queue_panel.py; queue state: services/print_queue.py.)
"""
from __future__ import annotations

from PIL import Image
from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QImage, QPainter, QPainterPath, QPixmap
from PyQt6.QtWidgets import QLabel, QVBoxLayout, QWidget


def pil_to_pixmap(img: Image.Image) -> QPixmap:
    """PIL → QPixmap, safely (the pixels are copied into Qt-owned memory first – see thumbnails.to_qimage)."""
    from magnetstudio.services.thumbnails import to_qimage
    return QPixmap.fromImage(to_qimage(img))


def ltr(s: str) -> str:
    """Isolate a left-to-right run ("+1", "×3") inside Hebrew text, so the bidi
    algorithm can't flip it into "1+" / "3×"."""
    return "⁦" + s + "⁩"


def fit_thumb(img: QImage, size: int = 70, radius: int = 4) -> QPixmap:
    """A rendered image (QImage) fitted whole into a size×size square with rounded corners (HiDPI).
    Cheap – no file is decoded on the GUI thread (the live queue used to decode every 24 MP photo here:
    ~0.1 s of frozen window per photo added)."""
    scaled = img.scaled(size * 2, size * 2, Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation)
    out = QPixmap(size * 2, size * 2)
    out.setDevicePixelRatio(2.0)
    out.fill(Qt.GlobalColor.transparent)
    w, h = scaled.width() / 2, scaled.height() / 2
    x, y = (size - w) / 2, (size - h) / 2
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(x, y, w, h), radius, radius)
    p.setClipPath(clip)
    p.drawImage(QRectF(x, y, w, h), scaled)
    p.end()
    return out


# ---------------------------------------------------------------- panel helpers
def section_label(title: str) -> QLabel:
    lbl = QLabel(title)
    lbl.setObjectName("PanelTitle")
    return lbl


def dim_label(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName("Dim")
    return lbl


def field(label: str, widget: QWidget) -> QVBoxLayout:
    """A dim caption above a control."""
    box = QVBoxLayout()
    box.setSpacing(4)
    box.addWidget(dim_label(label))
    box.addWidget(widget)
    return box
