"""Print panel (right side of the main window, MagnetOti-style): mode, printer (+ refresh, driver
Properties), paper, rows × cols, crop marks, margins, colour management (Gamma), Hot Folder, the
summary and the print buttons.

Builds and lays out the controls only – it reports the user's actions through signals and the window
does the work (the same split as EnlargeView). The window keeps short names for the controls
(window.rows_box …), see MainWindow._adopt_print_panel.
"""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
                             QPushButton, QScrollArea, QSizePolicy, QSlider, QSpinBox, QToolButton, QVBoxLayout,
                             QWidget)

from magnetstudio.core.print_jobs import PrintMode
from magnetstudio.core.sizes import PAPER_SIZES
from magnetstudio.ui.widgets import dim_label, field, ltr, section_label

# controls the window reaches by name (MainWindow._adopt_print_panel)
CONTROLS = ("mode_box", "printer_box", "props_btn", "paper_box", "rows_box", "cols_box", "marks_check",
            "mark_width_box", "margin_boxes", "copies_box", "auto_print", "fill_sheet", "gamma_slider",
            "gamma_val", "gamma_remember", "summary_lbl", "jpeg_btn", "print_btn", "pick_btn", "count_lbl",
            "sheet_box", "one_click_btn")


class PrintPanel(QFrame):
    mode_changed = pyqtSignal()
    printer_changed = pyqtSignal()
    refresh_clicked = pyqtSignal()
    properties_clicked = pyqtSignal()
    paper_changed = pyqtSignal()
    grid_changed = pyqtSignal()               # rows / cols spin boxes
    auto_print_toggled = pyqtSignal(bool)
    print_requested = pyqtSignal(str)         # "print" (all pages) | "preview" (choose pages) | "jpeg"

    def __init__(self, settings: dict, rows_cols: tuple[int, int], parent=None):
        super().__init__(parent)
        self.setObjectName("PrintPanel")
        self.setFixedWidth(330)
        s = settings
        self.mode_box = QComboBox()
        self.mode_box.addItem("דף מגנטים (שורות × עמודות)", PrintMode.SHEET.value)
        self.mode_box.addItem("מדפסת טרמית – מגנט לדף", PrintMode.THERMAL.value)
        self.mode_box.addItem("A4 – כמה שנכנס", PrintMode.A4.value)
        self.mode_box.setCurrentIndex(max(0, self.mode_box.findData(s["print_mode"])))
        self.mode_box.currentIndexChanged.connect(lambda *_: self.mode_changed.emit())

        self.printer_box = QComboBox()
        self.printer_box.currentIndexChanged.connect(lambda *_: self.printer_changed.emit())
        refresh_btn = QPushButton("🖨  רענן מדפסות")
        refresh_btn.setProperty("tonal", True)
        refresh_btn.setToolTip("חיפוש מחדש של המדפסות המחוברות")
        refresh_btn.clicked.connect(self.refresh_clicked)
        self.props_btn = QPushButton("⚙  מאפייני מדפסת")
        self.props_btn.setProperty("tonal", True)
        self.props_btn.setToolTip("הגדרות הדרייבר של המדפסת (Properties): איכות, גימור, נייר. "
                                  "מה שנקבע שם חל על כל ההדפסות הבאות")
        self.props_btn.clicked.connect(self.properties_clicked)

        self.paper_box = QComboBox()
        for key, paper in PAPER_SIZES.items():
            self.paper_box.addItem(f"{paper.label} ס\"מ" if key != "A4" else "A4", key)
        self.paper_box.setCurrentIndex(max(0, self.paper_box.findData(s.get("paper", "15x20"))))
        self.paper_box.currentIndexChanged.connect(lambda *_: self.paper_changed.emit())

        self.rows_box, self.cols_box = QSpinBox(), QSpinBox()
        for box, value in zip((self.rows_box, self.cols_box), rows_cols, strict=True):
            box.setRange(1, 6)
            box.setValue(value)
            box.valueChanged.connect(lambda *_: self.grid_changed.emit())

        self.marks_check = QCheckBox("סימוני חיתוך")
        self.marks_check.setChecked(bool(s.get("crop_marks")))
        self.mark_width_box = QComboBox()
        for key, label in (("thin", "דק"), ("medium", "בינוני"), ("thick", "עבה")):
            self.mark_width_box.addItem(label, key)
        self.mark_width_box.setCurrentIndex(max(0, self.mark_width_box.findData(s.get("mark_width", "medium"))))

        self.margin_boxes = []
        margins = list(s.get("sheet_margins_mm") or [1.5] * 4)
        for v in margins[:4]:
            box = QDoubleSpinBox()
            box.setRange(0, 30)
            box.setDecimals(1)
            box.setSingleStep(0.5)
            box.setSuffix(" מ\"מ")
            box.setValue(float(v))
            self.margin_boxes.append(box)

        self.copies_box = QSpinBox()
        self.copies_box.setRange(1, 99)
        self.copies_box.setSuffix(" עותקים")
        self.copies_box.setToolTip("כמות לתמונה חדשה מהתיקייה במעקב, ולהדפסה מהתור החי (רווח)")

        self.auto_print = QCheckBox("הדפסה אוטומטית מתיקייה במעקב")
        self.auto_print.toggled.connect(self.auto_print_toggled)
        self.fill_sheet = QCheckBox("לחכות לדף מלא לפני הדפסה")
        self.fill_sheet.setChecked(bool(s.get("hot_fill_sheet", True)))
        self.fill_sheet.setToolTip("במצב דף מגנטים: תמונות מהתיקייה במעקב מצטברות עד שהדף מתמלא (לא מבזבז נייר)")

        # colour management (MagnetOti): Gamma on the finished pages + "remember my choice"
        self.gamma_slider = QSlider(Qt.Orientation.Horizontal)
        self.gamma_slider.setRange(50, 200)
        self.gamma_slider.setPageStep(10)
        self.gamma_slider.setValue(round(float(s.get("gamma") or 1.0) * 100) if s.get("gamma_remember") else 100)
        self.gamma_slider.setToolTip("גאמה להדפסה (Gamma): מעל 1.00 מבהיר את הגוונים האמצעיים, מתחת ל-1.00 מכהה.\n"
                                     "חל על הדפים שנשלחים למדפסת, בתצוגה המקדימה ובהורדת JPEG")
        self.gamma_val = QLabel()
        self.gamma_val.setMinimumWidth(36)
        self.gamma_val.setToolTip("לחיצה כפולה מחזירה ל-1.00")
        self.gamma_val.mouseDoubleClickEvent = lambda _e: self.gamma_slider.setValue(100)
        self.gamma_slider.valueChanged.connect(self._on_gamma)
        self.gamma_remember = QCheckBox("זכור את הבחירה שלי")
        self.gamma_remember.setChecked(bool(s.get("gamma_remember")))
        self.gamma_remember.setToolTip("כבוי: הגאמה חוזרת ל-1.00 בכל הפעלה של התוכנה")
        self._on_gamma(self.gamma_slider.value())

        self.summary_lbl = QLabel()
        self.summary_lbl.setObjectName("SummaryBox")
        self.summary_lbl.setWordWrap(True)
        self.summary_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.jpeg_btn = QPushButton("⬇  JPEG")
        self.jpeg_btn.setToolTip("שמירת דפי ההדפסה כקובצי JPEG לתיקייה")
        self.jpeg_btn.clicked.connect(lambda: self.print_requested.emit("jpeg"))
        self.print_btn = QPushButton("🖨  הדפס")
        self.print_btn.setProperty("class", "primary")
        self.print_btn.setProperty("big", True)
        self.print_btn.setToolTip("מדפיס את כל הדפים מיד")
        self.print_btn.clicked.connect(lambda: self.print_requested.emit("print"))
        # ⚡ several steps in one click (the window builds its menu and runs it – ui/smart_tools.py)
        self.one_click_btn = QToolButton()
        self.one_click_btn.setObjectName("OneClick")
        self.one_click_btn.setText("⚡  הכן הכול בלחיצה אחת")
        self.one_click_btn.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.one_click_btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.pick_btn = QPushButton("☑  בחר דפים…")
        self.pick_btn.setToolTip("תצוגה מקדימה: בוחרים אילו דפים להדפיס (או לשמור כ-JPEG)")
        self.pick_btn.clicked.connect(lambda: self.print_requested.emit("preview"))

        for cb in (self.mode_box, self.printer_box, self.paper_box, self.mark_width_box):
            cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(6)
        for sp in (self.rows_box, self.cols_box, self.copies_box, *self.margin_boxes):
            sp.setMinimumWidth(60)

        body = QWidget()
        body.setObjectName("PanelBody")
        pl = QVBoxLayout(body)
        pl.setContentsMargins(16, 16, 16, 16)
        pl.setSpacing(8)
        head = QLabel("🖨  הגדרות הדפסה")
        head.setObjectName("PanelHeading")
        pl.addWidget(head)
        self.count_lbl = QLabel()
        self.count_lbl.setObjectName("Dim")
        pl.addWidget(self.count_lbl)
        pl.addLayout(field("מצב הדפסה", self.mode_box))
        pl.addLayout(field("מדפסת", self.printer_box))
        prow = QHBoxLayout()
        prow.setSpacing(6)
        prow.addWidget(refresh_btn)
        prow.addWidget(self.props_btn)
        pl.addLayout(prow)
        self.sheet_box = QWidget()
        sl = QVBoxLayout(self.sheet_box)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(8)
        sl.addLayout(field("גודל נייר", self.paper_box))
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.addWidget(dim_label("שורות"), 0, 0)
        grid.addWidget(dim_label("עמודות"), 0, 1)
        grid.addWidget(self.rows_box, 1, 0)
        grid.addWidget(self.cols_box, 1, 1)
        sl.addWidget(section_label("פריסה"))
        sl.addLayout(grid)
        marks = QHBoxLayout()
        marks.addWidget(self.marks_check)
        marks.addWidget(self.mark_width_box, 1)
        sl.addLayout(marks)
        sl.addWidget(section_label("שוליים"))
        mg = QGridLayout()
        mg.setHorizontalSpacing(8)
        for i, label in enumerate(("עליון", "תחתון", "ימין", "שמאל")):
            mg.addWidget(dim_label(label), (i // 2) * 2, i % 2)
            mg.addWidget(self.margin_boxes[i], (i // 2) * 2 + 1, i % 2)
        sl.addLayout(mg)
        pl.addWidget(self.sheet_box)
        pl.addWidget(section_label("ניהול צבע"))
        grow = QHBoxLayout()
        grow.setSpacing(8)
        gname = QLabel("גאמה")
        gname.setObjectName("Dim")
        grow.addWidget(gname)
        grow.addWidget(self.gamma_slider, 1)
        grow.addWidget(self.gamma_val)
        pl.addLayout(grow)
        pl.addWidget(self.gamma_remember)
        pl.addWidget(section_label("תיקייה במעקב (Hot Folder)"))
        pl.addLayout(field("כמות לתמונה חדשה", self.copies_box))
        pl.addWidget(self.auto_print)
        pl.addWidget(self.fill_sheet)
        pl.addStretch()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(scroll, 1)
        foot = QVBoxLayout()
        foot.setContentsMargins(16, 8, 16, 16)
        foot.addWidget(self.summary_lbl)
        foot.addWidget(self.one_click_btn)
        foot.addWidget(self.print_btn)
        sub = QHBoxLayout()
        sub.setSpacing(6)
        sub.addWidget(self.pick_btn)
        sub.addWidget(self.jpeg_btn)
        foot.addLayout(sub)
        outer.addLayout(foot)
        self.update_mode()

    # ---------------------------------------------------------------- api
    def mode(self) -> str:
        return self.mode_box.currentData()

    def gamma(self) -> float:
        return self.gamma_slider.value() / 100

    def update_mode(self) -> None:
        """Sheet-only controls are shown in sheet mode only."""
        sheet = self.mode() == PrintMode.SHEET.value
        self.sheet_box.setVisible(sheet)
        self.fill_sheet.setVisible(sheet)

    def _on_gamma(self, value: int) -> None:
        self.gamma_val.setText(ltr(f"{value / 100:.2f}"))
