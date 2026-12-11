"""Enlargements screen ("הגדלות", like MagnetOti): the photos starred ☆ in the main grid, printed in a
bigger photo size, each with its own copies – with the magnet frame (the framed magnet scaled up whole)
or without it (plain white margin). "מסגרת" sets all of them and new ones; each card can be flipped.

Display only: the window owns which photos are starred and does the printing; this view reports the
user's choices through signals. Uses the same print panel / preview as the magnets.
"""
from __future__ import annotations

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (QComboBox, QFrame, QLabel, QPushButton, QSpinBox, QVBoxLayout,
                             QWidget)

from magnetstudio.core.sizes import ENLARGE_SIZES, get_size
from magnetstudio.ui.flow_layout import FlowLayout
from magnetstudio.ui.components.photo_grid import PhotoGrid
from magnetstudio.ui.widgets import ltr


def size_label(key: str) -> str:
    s = get_size(key)
    return ltr(f"{s.width_cm:g}×{s.height_cm:g}") + " ס\"מ"


class EnlargeView(QWidget):
    size_changed = pyqtSignal(str)
    border_changed = pyqtSignal(int)
    start_changed = pyqtSignal(int)          # 1 / 0 – copies a newly starred photo gets
    frame_mode_changed = pyqtSignal(bool)    # True = with the magnet frame (all cards + new ones)
    reset_requested = pyqtSignal()
    upload_clicked = pyqtSignal()

    def __init__(self, size_key: str, border_px: int = 0, start_copies: int = 1, framed: bool = False,
                 parent=None):
        super().__init__(parent)
        bar = QFrame()
        bar.setObjectName("EnlargeBar")
        bl = FlowLayout(bar, margins=(16, 10, 16, 10), spacing=10)    # wraps on a narrow screen

        title = QLabel("★  הגדלות")
        title.setObjectName("PanelHeading")
        self.hint = QLabel()
        self.hint.setObjectName("Dim")

        self.size_box = QComboBox()
        self.size_box.setObjectName("SizeChip")
        for key in ENLARGE_SIZES:
            self.size_box.addItem(size_label(key), key)
        self.size_box.setCurrentIndex(max(0, self.size_box.findData(size_key)))
        self.size_box.setToolTip("בחירת גודל הגדלה")
        self.size_box.currentIndexChanged.connect(lambda *_: self.size_changed.emit(self.size_key()))

        self.border_box = QSpinBox()
        self.border_box.setRange(0, 150)
        self.border_box.setSingleStep(6)
        self.border_box.setSuffix(" פיקסלים")
        self.border_box.setValue(int(border_px))
        self.border_box.setToolTip("שוליים לבנים סביב ההגדלה (ב-300 DPI: 12 פיקסלים ≈ 1 מ\"מ). 0 = בלי שוליים.\n"
                                   "עם מסגרת: השוליים המינימליים סביב המגנט המוגדל")

        self.frame_box = QComboBox()
        self.frame_box.addItem("▢  בלי מסגרת", False)
        self.frame_box.addItem("🖼  עם מסגרת המגנט", True)
        self.frame_box.setCurrentIndex(1 if framed else 0)
        self.frame_box.setToolTip("לכל ההגדלות (ולחדשות). בכל כרטיס אפשר להחליף בנפרד.\n"
                                  "המסגרת היא זו שנבחרה במסך המגנטים; היא מוגדלת כולה, בלי עיוות")
        self.frame_box.currentIndexChanged.connect(lambda *_: self.frame_mode_changed.emit(self.framed()))
        self.border_box.valueChanged.connect(self.border_changed)

        self.start_btn = QPushButton()
        self.start_btn.setProperty("chip", True)
        self.start_btn.setCheckable(True)
        self.start_btn.setChecked(int(start_copies) == 1)
        self.start_btn.setToolTip("כמה עותקים מקבלת תמונה שמסמנים בכוכב: 1 או 0")
        self.start_btn.toggled.connect(self._on_start)
        self._label_start()

        self.reset_btn = QPushButton("↺  איפוס הגדלות")
        self.reset_btn.setProperty("ghost", True)
        self.reset_btn.setToolTip("מסיר את כל התמונות מרשימת ההגדלות (הכוכבים)")
        self.reset_btn.clicked.connect(self.reset_requested)

        size_lbl, frame_lbl, border_lbl = QLabel("גודל הגדלה:"), QLabel("מסגרת:"), QLabel("שוליים:")
        for lbl in (size_lbl, frame_lbl, border_lbl):
            lbl.setObjectName("Dim")
        # this screen sets the window's minimum width even while hidden: one row of controls made it
        # ~1,670 px – more than a laptop screen. The flow layout wraps instead.
        for w in (title, self.hint):
            bl.addWidget(w)
        for w in (size_lbl, self.size_box, frame_lbl, self.frame_box, border_lbl, self.border_box,
                  self.start_btn, self.reset_btn):
            bl.addWidget(w)

        self.grid = PhotoGrid(empty_icon="★", empty_title="אין עדיין הגדלות",
                              empty_sub="סמנו ☆ בכרטיסי התמונות במסך הראשי, או גררו לכאן תמונות להגדלה",
                              upload_text="📂  העלאת תמונות להגדלה", footer=False, frame_toggles=True)
        self.grid.upload_clicked.connect(self.upload_clicked)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(bar)
        lay.addWidget(self.grid, 1)
        self.update_hint()

    # ---------------------------------------------------------------- api
    def size_key(self) -> str:
        return self.size_box.currentData()

    def border_px(self) -> int:
        return self.border_box.value()

    def framed(self) -> bool:
        return bool(self.frame_box.currentData())

    def start_copies(self) -> int:
        return 1 if self.start_btn.isChecked() else 0

    def update_hint(self) -> None:
        n = len(self.grid.order)
        self.hint.setText(f"{n} תמונות · {self.grid.total_copies()} עותקים" if n else
                          "תמונות שמסמנים בכוכב מודפסות כאן בגודל אחר, בלי מסגרת המגנט")

    # ---------------------------------------------------------------- internals
    def _label_start(self) -> None:
        self.start_btn.setText("התחל מ1" if self.start_btn.isChecked() else "התחל מ0")

    def _on_start(self, _on: bool) -> None:
        self._label_start()
        self.start_changed.emit(self.start_copies())
