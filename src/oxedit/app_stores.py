"""Stores tab: base items and live aliens, with capacity and what is in transit."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QComboBox, QCompleter, QMessageBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from . import baseops as BO
from .widgets import SortItem, fit_columns, pixmap, setup_table, spin, std_icon


class StoresTabMixin:
    def _build_stores_tab(self):
        w = QWidget()
        h = QHBoxLayout(w)
        left = QVBoxLayout()
        self.st_base = QComboBox()
        self.st_base.currentIndexChanged.connect(self.populate_stores)
        left.addWidget(self.st_base)
        self.st_cap = QLabel()
        left.addWidget(self.st_cap)
        self.st_filter = QLineEdit()
        self.st_filter.setPlaceholderText("Filter…")
        self.st_filter.textChanged.connect(self.populate_stores)
        left.addWidget(self.st_filter)
        self.st_table = self._item_table()
        left.addWidget(self.st_table)
        dl = QHBoxLayout()
        for text, fn, icon in (("Delete selected rows", lambda: self._del_rows(self.st_table), "SP_DialogNoButton"),
                               ("Empty the stores", lambda: self._empty(False), "SP_TrashIcon")):
            b0 = QPushButton(std_icon(icon), text)
            b0.clicked.connect(fn)
            dl.addWidget(b0)
        left.addLayout(dl)
        add = QHBoxLayout()
        self.st_new = QComboBox()
        self.st_new.setEditable(True)
        self.st_new.setInsertPolicy(QComboBox.NoInsert)
        self.st_new.completer().setFilterMode(Qt.MatchContains)
        self.st_new.completer().setCompletionMode(QCompleter.PopupCompletion)
        self.st_new_n = spin(1, 100000)
        b = QPushButton(std_icon("SP_DialogYesButton"), "Add to stores")
        b.clicked.connect(self._add_item)
        add.addWidget(self.st_new, 1)
        add.addWidget(self.st_new_n)
        add.addWidget(b)
        left.addLayout(add)
        h.addLayout(left, 3)

        right = QVBoxLayout()
        right.addWidget(QLabel("<b>Alien containment</b>"))
        self.al_cap = QLabel()
        right.addWidget(self.al_cap)
        self.al_table = self._item_table()
        right.addWidget(self.al_table)
        dl2 = QHBoxLayout()
        for text, fn, icon in (("Delete selected rows", lambda: self._del_rows(self.al_table), "SP_DialogNoButton"),
                               ("Empty containment", lambda: self._empty(True), "SP_TrashIcon")):
            b0 = QPushButton(std_icon(icon), text)
            b0.clicked.connect(fn)
            dl2.addWidget(b0)
        right.addLayout(dl2)
        add2 = QHBoxLayout()
        self.al_new = QComboBox()
        self.al_new_n = spin(1, 1000)
        b2 = QPushButton(std_icon("SP_DialogYesButton"), "Add live alien")
        b2.clicked.connect(self._add_alien)
        add2.addWidget(self.al_new, 1)
        add2.addWidget(self.al_new_n)
        add2.addWidget(b2)
        right.addLayout(add2)
        right.addWidget(QLabel("<b>In transit to this base</b> (already counted in the space used)"))
        self.st_transit = QTableWidget(0, 2)
        self.st_transit.setHorizontalHeaderLabels(["On its way", "Hours left"])
        self.st_transit.horizontalHeader().setStretchLastSection(False)
        self.st_transit.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.st_transit.verticalHeader().setVisible(False)
        right.addWidget(self.st_transit)
        tb = QPushButton(std_icon("SP_DialogApplyButton"), "Make everything in transit arrive now")
        tb.setToolTip("Soldiers, crafts, items and staff are added to this base as when the transfer completes")
        tb.clicked.connect(self._deliver)
        right.addWidget(tb)
        h.addLayout(right, 2)
        self.tabs.addTab(w, "Stores")

    def _item_table(self):
        t = QTableWidget(0, 4)
        t.setHorizontalHeaderLabels(["Item", "In base", "In transit", "Space each"])
        setup_table(t)
        t.setIconSize(t.iconSize() * 1.5)
        return t

    def stores_base(self):
        if not self.save or not self.save.bases:
            return None
        return self.save.bases[self.st_base.currentData() or 0]

    def populate_stores(self):
        b = self.stores_base()
        if b is None:
            return
        rs = self.rs
        items = BO.items(b)
        transit = {t.get("itemId") for t in BO.transfers(b) if t.get("itemId")}
        flt = self.st_filter.text().lower()
        shown = sorted(set(items) | transit, key=self.tr)
        store = [t for t in shown if not BO.is_live_alien(rs, t) and (not flt or flt in self.tr(t).lower())]
        alien = [t for t in shown if BO.is_live_alien(rs, t)]
        self._fill_items(self.st_table, b, store)
        self._fill_items(self.al_table, b, alien)
        self._update_capacity_labels()
        if self.st_new.count() == 0 or self.st_new.property("game") != rs.game + str(id(rs)):
            self.st_new.clear()
            self.al_new.clear()
            for t in sorted(rs.rules["items"], key=self.tr):
                img = self.gfx.bigob(t)
                ic = QIcon(pixmap(img.crop(img.getbbox()))) if img is not None and img.getbbox() else QIcon()
                (self.al_new if BO.is_live_alien(rs, t) else self.st_new).addItem(ic, self.tr(t), t)
            self.st_new.setProperty("game", rs.game + str(id(rs)))
        self._fill_transit(b)

    def _fill_items(self, table, base, types):
        was = self._loading
        self._loading = True
        table.setSortingEnabled(False)
        table.setRowCount(0)
        table.setRowCount(len(types))
        for r, t in enumerate(types):
            it = SortItem(self.tr(t))
            it.setData(Qt.UserRole, t)
            it.setToolTip(t)
            img = self.gfx.bigob(t)
            if img is not None:
                it.setIcon(QIcon(pixmap(img.crop(img.getbbox()) if img.getbbox() else img)))
            table.setItem(r, 0, it)
            sp = spin(0, 1_000_000)
            sp.setValue(int(BO.items(base).get(t, 0)))
            table.setItem(r, 1, SortItem("", int(BO.items(base).get(t, 0))))
            sp.valueChanged.connect(lambda v, t=t: self._set_item(t, v))
            table.setCellWidget(r, 1, sp)
            n = BO.items_in_transit(base, t)
            table.setItem(r, 2, SortItem(str(n or ""), n))
            table.setItem(r, 3, SortItem(f"{BO.item_size(self.rs, t):g}", BO.item_size(self.rs, t)))
        table.setSortingEnabled(True)
        if types and not table.property("fitted"):
            fit_columns(table)
            table.setProperty("fitted", True)
        self._loading = was

    def _update_capacity_labels(self):
        b = self.stores_base()
        used, cap = BO.stores(self.rs, b)
        au, ac = BO.containment(self.rs, b)
        red = "color:#d33"
        self.st_cap.setText(f"<b>Stores</b>: {used:g} / {cap} space used"
                            + (f" <span style='{red}'>(over capacity: the game will make you sell or transfer)</span>"
                               if used > cap else ""))
        self.al_cap.setText(f"{au} / {ac} places used"
                            + (f" <span style='{red}'>(over capacity: the game lets aliens die)</span>"
                               if au > ac else ""))

    def _fill_transit(self, b):
        trs = BO.transfers(b)
        labels = BO.in_transit(self.rs, b)
        t = self.st_transit
        t.setRowCount(0)
        t.setRowCount(len(trs))
        for r, (tr, text) in enumerate(zip(trs, labels)):
            t.setItem(r, 0, QTableWidgetItem(text.rsplit(" (", 1)[0]))
            sp = spin(1, 100000)
            sp.setSuffix(" h")
            sp.setValue(int(tr.get("hours", 1) or 1))
            sp.setToolTip("Hours until it arrives (1 = at the next game hour)")
            sp.valueChanged.connect(lambda v, tr=tr: self._set_transit_hours(tr, v))
            t.setCellWidget(r, 1, sp)
        if not trs:
            t.setRowCount(1)
            t.setItem(0, 0, QTableWidgetItem("nothing"))

    def _set_transit_hours(self, tr, v):
        if not self._loading:
            tr["hours"] = int(v)
            self.touch()

    def _deliver(self):
        b = self.stores_base()
        if b is None or not BO.transfers(b):
            self.statusBar().showMessage("Nothing is in transit to this base.", 6000)
            return
        done = BO.deliver_transfers(b)
        self.touch()
        self.populate_all()
        self.statusBar().showMessage("Arrived: " + ", ".join(
            f"{x[0]}× {self.tr(x[1])}" if isinstance(x, tuple) else self.tr(x) for x in done), 10000)

    def _del_rows(self, table):
        types = {table.item(i.row(), 0).data(Qt.UserRole) for i in table.selectedIndexes()}
        if not types:
            self.statusBar().showMessage("Select rows first.", 6000)
            return
        b = self.stores_base()
        for t in types:
            BO.set_item_count(b, t, 0)
        self.touch()
        self.populate_stores()
        self.statusBar().showMessage(f"Removed {len(types)} item type(s). Items in transit are not touched.", 8000)

    def _empty(self, aliens):
        b = self.stores_base()
        types = [t for t in list(BO.items(b)) if BO.is_live_alien(self.rs, t) == aliens]
        what = "alien containment" if aliens else "stores"
        if not types or QMessageBox.question(
                self, "Empty", f"Remove everything from the {what} of {b.get('name')}?\n"
                f"({len(types)} item types; items in transit and on crafts are kept.)") != QMessageBox.Yes:
            return
        for t in types:
            BO.set_item_count(b, t, 0)
        self.touch()
        self.populate_stores()

    def _set_item(self, t, v):
        if self._loading:
            return
        BO.set_item_count(self.stores_base(), t, v)
        self.touch()
        self._update_capacity_labels()

    def _add_item(self):
        t = self.st_new.currentData()
        if t is None:
            return
        b = self.stores_base()
        BO.set_item_count(b, t, int(BO.items(b).get(t, 0)) + self.st_new_n.value())
        self.touch()
        self.populate_stores()

    def _add_alien(self):
        t = self.al_new.currentData()
        if t is None:
            return
        b = self.stores_base()
        used, cap = BO.containment(self.rs, b)
        n = self.al_new_n.value()
        if used + n > cap:
            self.statusBar().showMessage(
                f"Not enough containment: {used}/{cap} used (including aliens in transit).", 10000)
            return
        BO.set_item_count(b, t, int(BO.items(b).get(t, 0)) + n)
        self.touch()
        self.populate_stores()
