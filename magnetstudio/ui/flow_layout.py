"""FlowLayout – a row of buttons that wraps to a second line when the window is narrow.

The tool rows used to be one QHBoxLayout: their buttons set the window's minimum width (~1,670 px with the
theme), wider than a laptop screen (1,366 px, or 1,536 px at 125 % scaling) – the window ran off the
screen. Now they wrap. Right-to-left: the first item is at the right, lines fill towards the left.
"""
from __future__ import annotations

from PyQt6.QtCore import QPoint, QRect, QSize, Qt
from PyQt6.QtWidgets import QLayout, QWidgetItem


class FlowLayout(QLayout):
    def __init__(self, parent=None, margins: tuple[int, int, int, int] = (0, 0, 0, 0), spacing: int = 8,
                 line_spacing: int = 6):
        super().__init__(parent)
        self._items: list = []
        self._hs = spacing
        self._vs = line_spacing
        self.setContentsMargins(*margins)

    # ---------------------------------------------------------------- QLayout
    def addItem(self, item) -> None:
        self._items.append(item)

    def addWidget(self, w) -> None:                      # noqa: N802 – Qt name
        self.addChildWidget(w)
        self.addItem(QWidgetItem(w))

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, i: int):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i: int):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QRect(0, 0, width, 0), test=True)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._do_layout(rect, test=False)

    def sizeHint(self) -> QSize:
        # one line, all items: what it wants when there is room
        m = self.contentsMargins()
        visible = [i for i in self._items if not i.isEmpty()]
        w = sum(i.sizeHint().width() for i in visible) + self._hs * max(0, len(visible) - 1)
        h = max((i.sizeHint().height() for i in visible), default=0)
        return QSize(w + m.left() + m.right(), h + m.top() + m.bottom())

    def minimumSize(self) -> QSize:
        # the widest single item: everything else can go to another line
        m = self.contentsMargins()
        size = QSize()
        for i in self._items:
            if not i.isEmpty():
                size = size.expandedTo(i.minimumSize())
        return size + QSize(m.left() + m.right(), m.top() + m.bottom())

    # ---------------------------------------------------------------- placing
    def _do_layout(self, rect: QRect, test: bool) -> int:
        m = self.contentsMargins()
        area = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        rtl = self.parentWidget() is not None and \
            self.parentWidget().layoutDirection() == Qt.LayoutDirection.RightToLeft
        lines: list[list[tuple]] = [[]]
        x, line_w = 0, area.width()
        for item in self._items:
            if item.isEmpty():
                continue
            hint = item.sizeHint()
            if lines[-1] and x + hint.width() > line_w:
                lines.append([])
                x = 0
            lines[-1].append((item, x, hint))
            x += hint.width() + self._hs
        y = area.y()
        for line in lines:
            line_h = max((h.height() for _, _, h in line), default=0)
            if not test:
                for item, lx, hint in line:
                    left = area.right() - lx - hint.width() + 1 if rtl else area.x() + lx
                    # centred vertically on the line
                    item.setGeometry(QRect(QPoint(left, y + (line_h - hint.height()) // 2), hint))
            y += line_h + self._vs
        return y - self._vs - rect.y() + m.bottom() if lines[0] else m.top() + m.bottom()
