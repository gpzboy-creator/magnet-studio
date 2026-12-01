"""Event date – asked before a frame is applied to the photos (a frame from last week's event carries last
week's date; nothing on the screen would catch that until the magnets are printed).

JSON template with a date line: the date typed here replaces it on every magnet (the preview shows it).
PNG frame: the date is part of the picture – the dialog shows the frame and the user confirms it matches.
"""
from __future__ import annotations

import datetime
import logging
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                             QVBoxLayout)

from magnetstudio.core.framer import is_template
from magnetstudio.ui.widgets import pil_to_pixmap

log = logging.getLogger(__name__)


def today_text() -> str:
    d = datetime.date.today()
    return f"{d.day}.{d.month}.{d.year}"


class EventDateDialog(QDialog):
    def __init__(self, date: str = "", frame_path: str | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("תאריך האירוע")
        self.setMinimumWidth(440)
        self.frame_path = frame_path
        self._template = None
        self._needs_check = False         # PNG frame: the user confirms the date in the picture
        lay = QVBoxLayout(self)
        lay.setSpacing(10)

        head = QLabel("📅  מה תאריך האירוע?")
        head.setObjectName("PanelHeading")
        lay.addWidget(head)
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setObjectName("Dim")
        lay.addWidget(self.info)

        row = QHBoxLayout()
        self.edit = QLineEdit(date)
        self.edit.setPlaceholderText("למשל 13.8.2026 – כפי שיופיע על המגנט")
        self.edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.edit.textChanged.connect(self._update)
        today = QPushButton("היום")
        today.setProperty("tonal", True)
        today.clicked.connect(lambda: self.edit.setText(today_text()))
        row.addWidget(self.edit, 1)
        row.addWidget(today)
        lay.addLayout(row)

        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumHeight(260)
        lay.addWidget(self.preview)

        self.confirm = QCheckBox("בדקתי – התאריך שבמסגרת הוא תאריך האירוע")
        self.confirm.toggled.connect(self._update)
        lay.addWidget(self.confirm)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("אישור – הלבש מסגרת")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("ביטול")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons)

        self._load_frame()
        self._update()
        self.edit.setFocus()

    # ---------------------------------------------------------------- api
    def date(self) -> str:
        return self.edit.text().strip()

    # ---------------------------------------------------------------- internals
    def _load_frame(self) -> None:
        f = self.frame_path
        png = bool(f) and not is_template(f)
        self._needs_check = png
        self.confirm.setVisible(png)
        if not f:
            self.info.setText("התאריך נשמר לאירוע הזה, ומופיע בשורת התאריך של כל מסגרת עם תאריך.")
            self.preview.hide()
            return
        if png:
            self.info.setText("במסגרת PNG התאריך הוא חלק מהתמונה ואי אפשר להחליף אותו. "
                              "בדקו בתמונה שהתאריך במסגרת הוא תאריך האירוע.")
            return
        try:
            from magnetstudio.core.templates import load_frame, template_date
            self._template = load_frame(f)
            old = template_date(self._template)
        except Exception:  # noqa: BLE001 – the dialog still asks for the date
            log.exception("Event date dialog: cannot load %s", f)
            old = None
        self.info.setText(f"במסגרת כתוב עכשיו: {old}. התאריך שתקלידו יופיע במקומו על כל המגנטים."
                          if old else "במסגרת הזו אין שורת תאריך – התאריך נשמר לאירוע.")

    def _render(self):
        from PIL import Image
        f = self.frame_path
        if not f:
            return None
        if not is_template(f):
            with Image.open(f) as im:
                return im.convert("RGBA").copy()
        if self._template is None:
            return None
        from magnetstudio.core.templates import _variants, render_overlay_frame, with_event_date
        frame = with_event_date(self._template, self.date()) if self.date() else self._template
        return render_overlay_frame(_variants(frame)[0])

    def _update(self) -> None:
        ok = bool(self.date()) and (not self._needs_check or self.confirm.isChecked())
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(ok)
        try:
            img = self._render()
        except Exception:  # noqa: BLE001
            log.exception("Event date preview failed")
            img = None
        if img is not None:
            from PIL import Image
            bg = Image.new("RGBA", img.size, (225, 230, 236, 255))     # the photo window shows as grey
            bg.alpha_composite(img)
            bg.thumbnail((360, 360))
            self.preview.setPixmap(pil_to_pixmap(bg))
            self.preview.show()


def frame_name(path: str | None) -> str:
    return Path(path).stem if path else ""
