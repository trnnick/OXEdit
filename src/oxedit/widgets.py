"""Small shared Qt helpers."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QPixmap
from PySide6.QtWidgets import (QApplication, QHeaderView, QLabel, QSpinBox, QStyle, QTableWidget,
                               QTableWidgetItem)

WARN = QColor(220, 60, 60)


def pixmap(img, scale=1) -> QPixmap:
    if img is None:
        return QPixmap()
    qi = QImage(img.tobytes("raw", "RGBA"), img.width, img.height, QImage.Format_RGBA8888).copy()
    pm = QPixmap.fromImage(qi)
    return pm.scaled(int(img.width * scale), int(img.height * scale)) if scale != 1 else pm


def spin(lo=0, hi=2_000_000_000) -> QSpinBox:
    s = QSpinBox()
    s.setRange(lo, hi)
    s.setKeyboardTracking(False)
    return s


class ClickLabel(QLabel):
    """A picture that reports where it was clicked (in pixmap pixels)."""
    clicked = Signal(int, int)
    moved = Signal(int, int)
    released = Signal(int, int)
    left = Signal()

    def __init__(self, *a):
        super().__init__(*a)
        self.setMouseTracking(True)
        self.buttons_down = False

    def mouseReleaseEvent(self, ev):
        self.buttons_down = False
        p = ev.position().toPoint()
        self.released.emit(p.x(), p.y())
        super().mouseReleaseEvent(ev)

    def mouseMoveEvent(self, ev):
        p = ev.position().toPoint()
        self.moved.emit(p.x(), p.y())
        super().mouseMoveEvent(ev)

    def leaveEvent(self, ev):
        self.left.emit()
        super().leaveEvent(ev)

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self.buttons_down = True
            p = ev.position().toPoint()
            self.clicked.emit(p.x(), p.y())
        super().mousePressEvent(ev)


class SortItem(QTableWidgetItem):
    """Table cell that sorts by a numeric key when one is given."""

    def __init__(self, text, key=None):
        super().__init__(str(text))
        self.key = key

    def __lt__(self, other):
        a, b = self.key, getattr(other, "key", None)
        if a is not None and b is not None:
            return a < b
        return self.text().lower() < other.text().lower()


def setup_table(t: QTableWidget, stretch=0):
    """Resizable, sortable columns (click a header to sort)."""
    h = t.horizontalHeader()
    h.setSectionResizeMode(QHeaderView.Interactive)
    h.setSectionsMovable(True)
    h.setStretchLastSection(True)
    t.setSortingEnabled(True)
    t.verticalHeader().setVisible(False)
    t.setProperty("stretch", stretch)


def fit_columns(t: QTableWidget):
    t.resizeColumnsToContents()
    s = t.property("stretch") or 0
    if t.columnCount() > 1 and t.columnWidth(s) < 180:
        t.setColumnWidth(s, 180)


def row_key(t: QTableWidget, row):
    it = t.item(row, 0)
    return None if it is None else it.data(Qt.UserRole)


def selected_keys(t: QTableWidget) -> list:
    rows = sorted({i.row() for i in t.selectedIndexes()})
    return [k for k in (row_key(t, r) for r in rows) if k is not None]


def select_key(t: QTableWidget, key):
    for r in range(t.rowCount()):
        if row_key(t, r) == key:
            t.selectRow(r)
            t.scrollToItem(t.item(r, 0))
            return


def std_icon(name: str) -> QIcon:
    return QApplication.style().standardIcon(getattr(QStyle.StandardPixmap, name))


def fill_table(t: QTableWidget, rows, colors=None):
    """rows: [(key, [cell, ...])]; a cell is text, (text, sort_key) or (text, sort_key, color).
    The key is kept on column 0 so selections survive sorting."""
    t.setSortingEnabled(False)
    t.setRowCount(0)
    t.setRowCount(len(rows))
    for r, (key, cells) in enumerate(rows):
        for c, cell in enumerate(cells):
            if not isinstance(cell, tuple):
                cell = (cell, None)
            it = SortItem(cell[0], cell[1])
            if len(cell) > 2 and cell[2] is not None:
                it.setForeground(cell[2])
            if c == 0:
                it.setData(Qt.UserRole, key)
            t.setItem(r, c, it)
    t.setSortingEnabled(True)
    if not t.property("fitted") and rows:
        fit_columns(t)
        t.setProperty("fitted", True)
