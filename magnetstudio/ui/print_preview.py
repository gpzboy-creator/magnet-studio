"""Print preview ("בחר דפים…"): every printer page with a checkbox – click a page (or its box) to include /
exclude it, select all / clear all, or type pages ("1,3,5-7"); zoom; a summary – then print the selected
pages or save them as JPEG files. ("🖨 הדפס" in the main window prints every page without this dialog.)"""
from __future__ import annotations

from PIL import Image, ImageOps
from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (QCheckBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                             QScrollArea, QSlider, QVBoxLayout, QWidget)

from magnetstudio.core.print_jobs import PREVIEW_SIDE, PageFile, open_page
from magnetstudio.ui.widgets import ltr, pil_to_pixmap
from magnetstudio.ui.theme import repolish


def parse_pages(text: str, total: int) -> list[int] | None:
    """ "1,3,5-7" (1-based, any order, spaces / "–" ok) → sorted 0-based indices; None if invalid.
    Empty text → no pages."""
    out: set[int] = set()
    for part in text.replace("–", "-").replace("־", "-").replace(" ", "").split(","):
        if not part:
            continue
        lo, sep, hi = part.partition("-")
        try:
            a, b = int(lo), int(hi) if sep else int(lo)
        except ValueError:
            return None
        if a > b:
            a, b = b, a
        if a < 1 or b > total:
            return None
        out.update(range(a - 1, b))
    return sorted(out)


def format_pages(indices: list[int]) -> str:
    """0-based indices → "1,3,5-7"."""
    parts, run = [], []
    for i in sorted(set(indices)):
        if run and i == run[-1] + 1:
            run.append(i)
            continue
        if run:
            parts.append(str(run[0] + 1) if len(run) == 1 else f"{run[0] + 1}-{run[-1] + 1}")
        run = [i]
    if run:
        parts.append(str(run[0] + 1) if len(run) == 1 else f"{run[0] + 1}-{run[-1] + 1}")
    return ",".join(parts)


class PageTile(QFrame):
    toggled = pyqtSignal(int)

    def __init__(self, index: int, total: int, pix: QPixmap, parent=None):
        super().__init__(parent)
        self.index, self.total, self._pix = index, total, pix
        self.setObjectName("PageTile")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)
        self.box = QCheckBox()                 # the page's checkbox (caption)
        self.box.setObjectName("PageCaption")
        self.box.setChecked(True)
        self.box.clicked.connect(lambda _=False: self.toggled.emit(self.index))
        self.image = QLabel()
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.box, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(self.image)
        self.check = QLabel("✓", self.image)
        self.check.setObjectName("PageCheck")
        self.check.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.check.setFixedSize(28, 28)
        self.selected = True
        self.set_height(380)
        self.set_selected(True)

    def set_height(self, h: int) -> None:
        pix = self._pix.scaledToHeight(h, Qt.TransformationMode.SmoothTransformation)
        self.image.setPixmap(pix)
        self.image.setFixedSize(pix.size())
        self.check.move(pix.width() - 34, 6)

    def set_selected(self, on: bool) -> None:
        self.selected = on
        self.check.setVisible(on)
        self.box.blockSignals(True)
        self.box.setChecked(on)
        self.box.blockSignals(False)
        self.box.setText(f"דף {self.index + 1} מתוך {self.total}" + (" – יודפס" if on else " – לא יודפס"))
        self.setProperty("selected", on)
        repolish(self)

    def mouseReleaseEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self.toggled.emit(self.index)


class PrintPreviewDialog(QDialog):
    """info: printer, paper (label), size_mm (w, h), layout ("2×2"), dpi."""

    def __init__(self, pages: list[Image.Image], owners: list[list[str]], info: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("תצוגה מקדימה להדפסה")
        self.setObjectName("PreviewDialog")
        self.pages, self.owners, self.info = pages, owners, info
        self.action: str | None = None           # "print" | "jpeg"
        self.resize(1200, 820)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # header
        head = QFrame()
        head.setObjectName("PreviewHead")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(20, 12, 20, 12)
        title = QLabel("🖨  תצוגה מקדימה להדפסה")
        title.setObjectName("PanelHeading")
        self.sel_chip = QLabel()
        self.sel_chip.setObjectName("CounterChip")
        self.sel_chip.setProperty("accent", True)
        hl.addWidget(title)
        hl.addStretch()
        hl.addWidget(self.sel_chip)
        root.addWidget(head)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        root.addLayout(body, 1)

        # side panel (right in RTL)
        side = QFrame()
        side.setObjectName("PrintPanel")
        side.setFixedWidth(300)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(16, 16, 16, 16)
        sl.setSpacing(10)
        self.tiles: list[PageTile] = []          # built below; signals connected after they exist
        pick = QLabel("בחירת דפים")
        pick.setObjectName("PanelTitle")
        self.all_btn = QPushButton("☑  סמן הכל")
        self.none_btn = QPushButton("☐  נקה הכל")
        for b in (self.all_btn, self.none_btn):
            b.setProperty("tonal", True)
        self.all_btn.clicked.connect(lambda: self._select(range(len(self.pages))))
        self.none_btn.clicked.connect(lambda: self._select([]))
        btns = QHBoxLayout()
        btns.addWidget(self.all_btn)
        btns.addWidget(self.none_btn)
        self.pages_edit = QLineEdit()
        self.pages_edit.setPlaceholderText("למשל 1,3,5-7")
        self.pages_edit.setToolTip("מספרי הדפים להדפסה: בודדים בפסיקים, טווח במקף (1,3,5-7)")
        self.pages_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.pages_edit.textEdited.connect(self._typed)
        self.pages_error = QLabel("")
        self.pages_error.setObjectName("ErrorText")
        sl.addWidget(pick)
        sl.addLayout(btns)
        edit_lbl = QLabel("דפים להדפסה:")
        edit_lbl.setObjectName("Dim")
        sl.addWidget(edit_lbl)
        sl.addWidget(self.pages_edit)
        sl.addWidget(self.pages_error)
        for label, value in (("מדפסת", info.get("printer", "")), ("גודל נייר", info.get("paper", "")),
                             ("פריסה", info.get("layout", "")), ("איכות", f"{info.get('dpi', 300)} DPI")):
            box = QFrame()
            box.setObjectName("InfoRow")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(10, 6, 10, 6)
            bl.setSpacing(0)
            k = QLabel(label)
            k.setObjectName("Dim")
            v = QLabel(ltr(str(value)))
            v.setObjectName("InfoValue")
            bl.addWidget(k)
            bl.addWidget(v)
            sl.addWidget(box)
        self.summary = QLabel()
        self.summary.setObjectName("SummaryBox")
        self.summary.setWordWrap(True)
        sl.addWidget(self.summary)
        sl.addStretch()
        body.addWidget(side)

        # pages
        center = QVBoxLayout()
        center.setSpacing(0)
        bar = QFrame()
        bar.setObjectName("ToolRow")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(16, 6, 16, 6)
        hint = QLabel("👆 לחצו על דף (או על התיבה שלו) כדי לבחור או לבטל אותו")
        hint.setObjectName("Dim")
        self.zoom = QSlider(Qt.Orientation.Horizontal)
        self.zoom.setRange(200, 900)
        self.zoom.setValue(380)
        self.zoom.setFixedWidth(260)
        self.zoom.valueChanged.connect(self._zoom)
        bl.addWidget(hint)
        bl.addStretch()
        bl.addWidget(QLabel("🔍"))
        bl.addWidget(self.zoom)
        center.addWidget(bar)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setObjectName("PhotoGrid")
        inner = QWidget()
        inner.setObjectName("GridInner")
        self.grid = QGridLayout(inner)
        self.grid.setContentsMargins(20, 20, 20, 20)
        self.grid.setSpacing(18)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        for i, page in enumerate(pages):
            if isinstance(page, PageFile):       # built for the preview: page on disk, small picture here
                small, page.thumb = page.thumb or open_page(page), None
            else:
                small = page
            small = ImageOps.contain(small, (PREVIEW_SIDE, PREVIEW_SIDE), Image.Resampling.LANCZOS)
            tile = PageTile(i, len(pages), pil_to_pixmap(small))
            tile.toggled.connect(self._toggle)
            self.tiles.append(tile)
        self.scroll.setWidget(inner)
        center.addWidget(self.scroll, 1)
        body.addLayout(center, 1)

        # footer
        foot = QFrame()
        foot.setObjectName("PreviewFoot")
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(20, 12, 20, 12)
        self.print_btn = QPushButton()
        self.print_btn.setProperty("class", "primary")
        self.print_btn.clicked.connect(lambda: self._finish("print"))
        jpeg = QPushButton("⬇  שמירה כ-JPEG…")
        jpeg.clicked.connect(lambda: self._finish("jpeg"))
        cancel = QPushButton("ביטול")
        cancel.setProperty("ghost", True)
        cancel.clicked.connect(self.reject)
        fl.addWidget(self.print_btn)
        fl.addWidget(jpeg)
        fl.addStretch()
        fl.addWidget(cancel)
        root.addWidget(foot)
        self._layout_tiles()
        self._update()

    # ---------------------------------------------------------------- selection
    def selected_indices(self) -> list[int]:
        return [t.index for t in self.tiles if t.selected]

    def selected_pages(self) -> list[Image.Image]:
        return [self.pages[i] for i in self.selected_indices()]

    def selected_owners(self) -> list[str]:
        return [o for i in self.selected_indices() for o in self.owners[i]]

    def _toggle(self, index: int) -> None:
        self.tiles[index].set_selected(not self.tiles[index].selected)
        self._update()

    def _select(self, indices) -> None:
        wanted = set(indices)
        for t in self.tiles:
            t.set_selected(t.index in wanted)
        self._update()

    def _typed(self, text: str) -> None:
        """Typing pages selects exactly them (live); an invalid entry is shown, the selection stays."""
        pages = parse_pages(text, len(self.pages))
        if pages is None:
            self.pages_error.setText(f"מספר דף לא תקין – יש {len(self.pages)} דפים")
            return
        self.pages_error.setText("")
        for t in self.tiles:
            t.set_selected(t.index in pages)
        self._update(from_text=True)

    def _zoom(self, h: int) -> None:
        for t in self.tiles:
            t.set_height(h)
        self._layout_tiles()

    def _layout_tiles(self) -> None:
        for i in reversed(range(self.grid.count())):
            self.grid.takeAt(i)
        width = max(1, self.tiles[0].image.width() + 40) if self.tiles else 1
        cols = max(1, (self.scroll.viewport().width() - 40) // width)
        for n, t in enumerate(self.tiles):
            self.grid.addWidget(t, n // cols, n % cols)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        QTimer.singleShot(0, self._layout_tiles)      # after the scroll area got its new width

    def showEvent(self, e) -> None:
        super().showEvent(e)
        QTimer.singleShot(0, self._layout_tiles)

    def _update(self, from_text: bool = False) -> None:
        n, total = len(self.selected_indices()), len(self.pages)
        if not from_text:                       # keep the typed field in step with clicks / buttons
            self.pages_edit.setText(format_pages(self.selected_indices()))
            self.pages_error.setText("")
        magnets = len([o for o in self.selected_owners()])
        self.sel_chip.setText(f"✓ נבחרו {n} מתוך {total} דפים")
        w, h = self.info.get("size_mm") or (0, 0)
        self.summary.setText(
            "<b>סיכום</b><br>"
            f"סה״כ דפים: {total}<br>דפים שנבחרו: {n}<br>מגנטים בדפים שנבחרו: {magnets}"
            + (f"<br>גודל דף: {w:g}×{h:g} מ״מ" if w else ""))
        self.print_btn.setText("בחרו לפחות דף אחד" if not n else
                               "🖨  הדפס דף 1" if n == 1 else f"🖨  הדפס {n} דפים")
        self.print_btn.setEnabled(n > 0)

    def _finish(self, action: str) -> None:
        if not self.selected_indices():
            return
        self.action = action
        self.accept()
