"""Battlescape tab: unit list with filters, heal / wake / psi / stun / kill / revive,
per-unit values, a map of unit positions and simple statistics."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout,
    QLabel, QMessageBox, QPushButton, QScrollArea, QTableWidget, QVBoxLayout, QWidget,
)

from . import battle as B
from .battlemap import TerrainRenderer
from .widgets import (WARN, ClickLabel, SortItem, fit_columns, pixmap, select_key, selected_keys,
                      setup_table, spin, std_icon)

FACTION_COLORS = {0: QColor(40, 255, 110), 1: QColor(255, 50, 50), 2: QColor(255, 220, 0)}
CELL = 10


class BattleTabMixin:
    def _build_battle_tab(self):
        w = QWidget()
        h = QHBoxLayout(w)

        left = QVBoxLayout()
        flt = QHBoxLayout()
        self.bt_faction = QComboBox()
        self.bt_faction.addItem("All sides", -1)
        for k, v in B.FACTIONS.items():
            self.bt_faction.addItem(v, k)
        self.bt_state = QComboBox()
        for label in ("Any state", "Active", "Unconscious", "Dead", "Mind controlled"):
            self.bt_state.addItem(label)
        self.bt_vip = QComboBox()
        self.bt_vip.addItem("Any alien rank")
        self.bt_vip.addItem("High-ranking aliens")
        self.bt_vip.addItem("Low-ranking aliens")
        self.bt_vip.setToolTip("High: leaders, commanders, navigators, engineers, medics (worth capturing alive).\n"
                               "Low: soldiers and terror units.")
        for wdg in (self.bt_faction, self.bt_state, self.bt_vip):
            wdg.currentIndexChanged.connect(self.populate_battle)
        for wdg in (self.bt_faction, self.bt_state, self.bt_vip):
            flt.addWidget(wdg)
        left.addLayout(flt)

        self.bt_table = QTableWidget(0, 9)
        self.bt_table.setHorizontalHeaderLabels(["Unit", "Side", "State", "Health", "Stun", "TU", "Energy", "Wounds", "Position"])
        setup_table(self.bt_table)
        self.bt_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.bt_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.bt_table.itemSelectionChanged.connect(self._battle_selected)
        left.addWidget(self.bt_table)

        acts = QGridLayout()
        buttons = [
            ("Heal (health, TU, energy, armor, wounds, fire)", self._bt_heal, "SP_DialogApplyButton"),
            ("Remove stun / wake up", self._bt_unstun, "SP_MediaPlay"),
            ("Remove psi effects (mind control, panic)", self._bt_psi, "SP_DialogResetButton"),
            ("Resurrect", self._bt_revive, "SP_BrowserReload"),
            ("Stun", self._bt_stun, "SP_MediaPause"),
            ("Kill", self._bt_kill, "SP_DialogCancelButton"),
            ("Panic (morale 0)", self._bt_panic, "SP_MessageBoxWarning"),
        ]
        for i, (text, fn, icon) in enumerate(buttons):
            b = QPushButton(std_icon(icon), text)
            b.clicked.connect(fn)
            if fn == self._bt_panic:
                b.setToolTip("Sets morale to 0. As in the game, the unit panics when its side's next turn "
                             "starts: it runs or freezes (about 2 in 3) or goes berserk (about 1 in 3).")
            acts.addWidget(b, i // 2, i % 2)
        sel = QPushButton(std_icon("SP_FileDialogListView"), "Select all shown")
        sel.clicked.connect(self.bt_table.selectAll)
        acts.addWidget(sel, 4, 0)
        self.bt_place = QPushButton(std_icon("SP_ArrowDown"), "Place selected unit: click the map")
        self.bt_place.setCheckable(True)
        self.bt_place.setToolTip("Moves a standing unit, or the body of a downed one, to the tile you click")
        acts.addWidget(self.bt_place, 3, 1)
        b = QPushButton(std_icon("SP_DialogCancelButton"), "Kill all aliens")
        b.setToolTip("Every alien still standing dies, mind-controlled ones included; X-COM soldiers under "
                     "alien control are spared. Unconscious aliens stay alive so they can still be captured.")
        b.clicked.connect(self._bt_kill_aliens)
        acts.addWidget(b, 4, 1)
        left.addLayout(acts)
        hint = QLabel("Actions apply to every selected row. Units revived on their body's tile; "
                      "a body that was destroyed puts the unit next to a unit of its side.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: gray")
        left.addWidget(hint)

        box = QGroupBox("Selected unit")
        form = QFormLayout(box)
        self.bt_spins, self.bt_max = {}, {}
        for key, label in (("tu", "Time units"), ("health", "Health"), ("stunlevel", "Stun"),
                           ("energy", "Energy"), ("morale", "Morale")):
            sp = spin(0, 1000)
            sp.valueChanged.connect(lambda v, k=key: self._bt_set(k, v))
            lbl = QLabel()
            row = QHBoxLayout()
            row.addWidget(sp)
            row.addWidget(lbl)
            form.addRow(label, row)
            self.bt_spins[key], self.bt_max[key] = sp, lbl
        row = QHBoxLayout()
        self.bt_wounds = []
        for part, name in enumerate(B.BODY_PARTS):
            sp = spin(0, 99)
            sp.setToolTip(f"Fatal wounds: {name}")
            sp.valueChanged.connect(lambda v, p=part: self._bt_set_wound(p, v))
            row.addWidget(QLabel(name))
            row.addWidget(sp)
            self.bt_wounds.append(sp)
        row.addStretch()
        form.addRow("Fatal wounds", row)
        left.addWidget(box)
        h.addLayout(left, 3)

        right = QVBoxLayout()
        top = QHBoxLayout()
        top.addWidget(QLabel("Map level"))
        self.bt_level = QComboBox()
        self.bt_level.currentIndexChanged.connect(self._draw_battle_map)
        top.addWidget(self.bt_level)
        top.addStretch()
        right.addLayout(top)
        self.bt_map = ClickLabel()
        self.bt_map.setStyleSheet("background: #111")
        self.bt_map.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.bt_map.clicked.connect(self._bt_map_clicked)
        scroll = QScrollArea()
        scroll.setWidget(self.bt_map)
        scroll.setMinimumSize(420, 420)
        scroll.setStyleSheet("background: #111")
        right.addWidget(scroll, 1)
        legend = QLabel("<span style='color:#2f6'>●</span> X-COM  <span style='color:#f33'>●</span> alien  "
                        "<span style='color:#fd0'>●</span> civilian  ◎ unconscious  ✕ dead  "
                        "white ring = selected")
        right.addWidget(legend)
        self.bt_stats = QLabel()
        self.bt_stats.setWordWrap(True)
        self.bt_stats.setTextFormat(Qt.RichText)
        right.addWidget(self.bt_stats)
        h.addLayout(right, 2)
        self.battle_tab = w
        self.tabs.addTab(w, "Battle")

    # ------------------------------------------------------------ data
    def _battle_units(self):
        out = []
        f, st, vip = self.bt_faction.currentData(), self.bt_state.currentIndex(), self.bt_vip.currentIndex()
        for u in B.units(self.save):
            status = int(u.get("status", 0))
            if f not in (None, -1) and int(u.get("faction", 0)) != f:
                continue
            if st == 1 and status in (B.DEAD, B.UNCONSCIOUS):
                continue
            if st == 2 and status != B.UNCONSCIOUS:
                continue
            if st == 3 and status != B.DEAD:
                continue
            if st == 4 and not (u.get("originalFaction") is not None and u.get("originalFaction") != u.get("faction")):
                continue
            if vip:
                alien = int(u.get("originalFaction", u.get("faction", 0))) == 1
                if not alien:
                    continue
                if vip in (1, 2) and B.is_vip(self.rs, u) != (vip == 1):
                    continue
                if vip > 2 and B.unit_rank(self.rs, u) != self.bt_vip.currentData():
                    continue
            out.append(u)
        return out

    def populate_battle(self):
        has = bool(self.save and B.battle(self.save))
        self.tabs.setTabEnabled(self.tabs.indexOf(self.battle_tab), has)
        if not has:
            return
        if getattr(self, "_bt_repaired", None) is not self.save:
            self._bt_repaired = self.save
            fixed = B.repair_bodies(self.rs, self.save)
            if fixed:
                self.touch()
                self.statusBar().showMessage(
                    f"Repaired {len(fixed)} body item(s) with the wrong corpse type (save to keep the fix): "
                    + ", ".join(f"{self.tr(u.get('genUnitType'))} {old} → {new}" for u, old, new in fixed), 20000)
        keep = {id(u) for u in self._bt_selection()} if hasattr(self, "_bt_units") else set()
        self._bt_units = self._battle_units()
        t = self.bt_table
        t.blockSignals(True)
        t.setSortingEnabled(False)
        t.setRowCount(0)
        t.setRowCount(len(self._bt_units))
        for r, u in enumerate(self._bt_units):
            m = B.max_stats(self.rs, self.save, u)
            status = int(u.get("status", 0))
            side = B.FACTIONS.get(int(u.get("faction", 0)), "?")
            if u.get("originalFaction") is not None and u.get("originalFaction") != u.get("faction"):
                side += f" (was {B.FACTIONS.get(int(u['originalFaction']))})"
            pos = B.unit_position(self.save, u)
            name = B.unit_name(self.rs, self.save, u)
            if B.is_vip(self.rs, u) and int(u.get("originalFaction", u.get("faction", 0))) == 1:
                name += "  ★"
            cells = [(name, None), (side, None), (B.STATUS.get(status, str(status)), status),
                     (f"{u.get('health')}/{m['health']}", int(u.get("health", 0))),
                     (str(u.get("stunlevel", 0)), int(u.get("stunlevel", 0))),
                     (f"{u.get('tu')}/{m['tu']}", int(u.get("tu", 0))),
                     (f"{u.get('energy')}/{m['energy']}", int(u.get("energy", 0))),
                     (str(sum(B.wounds(u)) or "") if status != B.DEAD else "", sum(B.wounds(u)) if status != B.DEAD else 0),
                     (",".join(map(str, pos)) if pos else "body gone", tuple(pos) if pos else (999,))]
            for c, (text, key) in enumerate(cells):
                it = SortItem(text, key)
                if c == 0:
                    it.setData(Qt.UserRole, r)
                if c == 7 and sum(B.wounds(u)) and status != B.DEAD:
                    it.setForeground(WARN)
                    it.setToolTip("Fatal wounds: " + ", ".join(
                        f"{p} {n}" for p, n in zip(B.BODY_PARTS, B.wounds(u)) if n)
                        + ". Each loses 1 health per turn until treated with a medikit.")
                if c == 2 and status in (B.DEAD, B.UNCONSCIOUS):
                    it.setForeground(WARN)
                if c == 0:
                    it.setForeground(FACTION_COLORS.get(int(u.get("faction", 0)), QColor("white")).darker(130))
                t.setItem(r, c, it)
        t.setSortingEnabled(True)
        for r in range(t.rowCount()):
            k = t.item(r, 0).data(Qt.UserRole)
            if id(self._bt_units[k]) in keep:
                t.selectRow(r) if len(keep) == 1 else [t.item(r, c).setSelected(True) for c in range(t.columnCount())]
        if not getattr(self, "_bt_fitted", False) and t.rowCount():
            fit_columns(t)
            self._bt_fitted = True
        t.blockSignals(False)
        ranks = sorted({B.unit_rank(self.rs, u) for u in B.units(self.save)
                        if int(u.get("originalFaction", u.get("faction", 0))) == 1 and B.unit_rank(self.rs, u)},
                       key=self.tr)
        have = [self.bt_vip.itemData(i) for i in range(3, self.bt_vip.count())]
        if have != ranks:
            cur = self.bt_vip.currentData()
            self.bt_vip.blockSignals(True)
            while self.bt_vip.count() > 3:
                self.bt_vip.removeItem(3)
            for r in ranks:
                self.bt_vip.addItem(f"Rank: {self.tr(r)}", r)
            i = self.bt_vip.findData(cur) if cur else -1
            if i >= 3:
                self.bt_vip.setCurrentIndex(i)
            self.bt_vip.blockSignals(False)
        _, _, depth = B.map_size(self.save)
        if self.bt_level.count() != depth:
            self.bt_level.blockSignals(True)
            self.bt_level.clear()
            for z in range(depth):
                self.bt_level.addItem(f"Level {z}", z)
            self.bt_level.blockSignals(False)
        self._battle_selected()
        self._battle_stats()

    def _battle_stats(self):
        s = B.statistics(self.rs, self.save)
        rows = "".join(f"<tr><td>{f}</td><td>{st}</td><td align=right>{n}</td></tr>"
                       for (f, st), n in sorted(s["by"].items()))
        species = ", ".join(f"{n}× {k}" for k, n in s["alive_species"].most_common()) or "none"
        b = B.battle(self.save)
        self.bt_stats.setText(
            f"<b>{self.tr(b.get('missionType'))}</b>, turn {b.get('turn')}<br>"
            f"<table cellspacing=6><tr><th align=left>Side</th><th align=left>State</th><th>Units</th></tr>{rows}</table>"
            f"Aliens still active: {species}<br>"
            f"High-ranking aliens still active: {s['vip_alive']}<br>"
            f"Mind-controlled units: {s['mind_controlled']}")

    def _bt_selection(self):
        units = getattr(self, "_bt_units", [])
        return [units[k] for k in selected_keys(self.bt_table) if k < len(units)]

    def _battle_selected(self):
        sel = self._bt_selection()
        was = self._loading
        self._loading = True
        try:
            for sp in list(self.bt_spins.values()) + self.bt_wounds:
                sp.setEnabled(len(sel) == 1)
            if len(sel) == 1:
                u = sel[0]
                m = B.max_stats(self.rs, self.save, u)
                mx = {"tu": m["tu"], "health": m["health"], "energy": m["energy"], "morale": 100,
                      "stunlevel": max(m["health"] * 2, int(u.get("stunlevel", 0)))}
                for k, sp in self.bt_spins.items():
                    v = int(u.get(k, 0) or 0)
                    sp.setRange(0, max(v, int(mx[k])))
                    sp.setValue(v)
                    self.bt_max[k].setText(f"max {mx[k]}" if k != "stunlevel" else
                                           "falls unconscious when stun ≥ health")
                for sp, n in zip(self.bt_wounds, B.wounds(u)):
                    sp.setValue(n)
                z = (B.unit_position(self.save, u) or [0, 0, 0])[2]
                if 0 <= z < self.bt_level.count() and self.bt_level.currentIndex() != z:
                    self.bt_level.setCurrentIndex(z)
        finally:
            self._loading = was
        self._draw_battle_map()

    def _bt_set(self, key, v):
        sel = self._bt_selection()
        if self._loading or len(sel) != 1:
            return
        sel[0][key] = v
        self.touch()
        self.populate_battle()

    def _bt_set_wound(self, part, v):
        sel = self._bt_selection()
        if self._loading or len(sel) != 1:
            return
        B.set_wound(sel[0], part, v)
        self.touch()
        self.populate_battle()

    # ------------------------------------------------------------ actions
    def _bt_apply(self, fn, what):
        sel = self._bt_selection()
        if not sel:
            self.statusBar().showMessage("Select one or more units first.", 6000)
            return
        for u in sel:
            fn(u)
        self.touch()
        self.populate_battle()
        self.statusBar().showMessage(f"{what}: {len(sel)} unit(s).", 8000)

    def _bt_heal(self):
        self._bt_apply(lambda u: B.heal(self.rs, self.save, u)
                       if int(u.get("status", 0)) not in (B.DEAD,) else None, "Healed")

    def _bt_unstun(self):
        self._bt_apply(lambda u: B.unstun(self.rs, self.save, u), "Stun removed")

    def _bt_psi(self):
        self._bt_apply(lambda u: B.remove_psi(self.save, u), "Psi effects removed")

    def _bt_panic(self):
        self._bt_apply(lambda u: B.panic(u) if int(u.get("status", 0)) not in (B.DEAD, B.UNCONSCIOUS) else None,
                       "Panic at their side's next turn")

    def _bt_revive(self):
        sel = [u for u in self._bt_selection() if int(u.get("status", 0)) in (B.DEAD, B.UNCONSCIOUS)]
        if not sel:
            self.statusBar().showMessage("Select dead or unconscious units first.", 6000)
            return
        for u in sel:
            B.revive(self.rs, self.save, u)
        self.touch()
        if self.bt_state.currentIndex() in (2, 3):      # the filter would hide them now
            self.bt_state.blockSignals(True)
            self.bt_state.setCurrentIndex(0)
            self.bt_state.blockSignals(False)
        self.populate_battle()
        self.bt_table.clearSelection()
        ids = [id(u) for u in sel]
        for k, u in enumerate(self._bt_units):
            if id(u) in ids:
                if len(sel) == 1:
                    select_key(self.bt_table, k)
        if len(sel) == 1:
            self.statusBar().showMessage(f"Resurrected where it fell, at {','.join(map(str, sel[0].get('position')))}. "
                                         "To move it, use 'Place selected unit' and click the map.", 15000)
        else:
            self.statusBar().showMessage(f"Resurrected: {len(sel)} unit(s).", 8000)

    def _bt_stun(self):
        self._bt_apply(lambda u: B.stun(self.rs, self.save, u), "Stunned")

    def _bt_kill_aliens(self):
        targets = [u for u in B.units(self.save)
                   if int(u.get("originalFaction", u.get("faction", 0))) == 1
                   and int(u.get("status", 0)) not in (B.DEAD, B.UNCONSCIOUS)]
        if not targets:
            self.statusBar().showMessage("No alien is standing.", 6000)
            return
        if QMessageBox.question(self, "Kill all aliens", f"Kill all {len(targets)} standing aliens?") \
                != QMessageBox.Yes:
            return
        for u in targets:
            B.kill(self.rs, self.save, u)
        self.touch()
        self.populate_battle()
        self.statusBar().showMessage(f"{len(targets)} alien(s) killed; unconscious ones left for capture.", 8000)

    def _bt_kill(self):
        self._bt_apply(lambda u: B.kill(self.rs, self.save, u), "Killed")

    # ------------------------------------------------------------ map
    def _draw_battle_map(self):
        if not self.save or not B.battle(self.save):
            return
        w, l, _ = B.map_size(self.save)
        z = self.bt_level.currentData() or 0
        pm = QPixmap(w * CELL + 1, l * CELL + 1)
        pm.fill(QColor(20, 22, 26))
        p = QPainter(pm)
        terrain = self._terrain_image(z)
        if terrain is not None:
            p.drawPixmap(0, 0, pixmap(terrain, CELL / 4))
            p.fillRect(0, 0, w * CELL, l * CELL, QColor(0, 0, 0, 70))     # so markers stand out
        p.setPen(QPen(QColor(40, 44, 52)))
        for x in range(0, w + 1, 10):
            p.drawLine(x * CELL, 0, x * CELL, l * CELL)
        for y in range(0, l + 1, 10):
            p.drawLine(0, y * CELL, w * CELL, y * CELL)
        sel = {id(u) for u in self._bt_selection()}
        p.setRenderHint(QPainter.Antialiasing)
        # dead first, then unconscious, then active units on top, so a revived unit
        # is never hidden under a corpse marker on the same tile
        order = {B.DEAD: 0, B.UNCONSCIOUS: 1}
        for u in sorted(B.units(self.save), key=lambda v: order.get(int(v.get("status", 0)), 2)):
            pos = B.unit_position(self.save, u)
            if not pos or pos[2] != z:
                continue
            x, y = pos[0] * CELL, pos[1] * CELL
            col = FACTION_COLORS.get(int(u.get("faction", 0)), QColor("white"))
            size = CELL * (2 if B.is_large(self.rs, u) else 1)
            status = int(u.get("status", 0))
            outline = QPen(QColor(0, 0, 0), 1.5)
            if status == B.DEAD:
                for pen in (QPen(QColor(0, 0, 0), 4.5), QPen(col, 2.5)):
                    p.setPen(pen)
                    p.drawLine(x + 1, y + 1, x + size - 1, y + size - 1)
                    p.drawLine(x + size - 1, y + 1, x + 1, y + size - 1)
            elif status == B.UNCONSCIOUS:
                p.setBrush(Qt.NoBrush)
                for pen in (QPen(QColor(0, 0, 0), 4.5), QPen(col, 2.5)):
                    p.setPen(pen)
                    p.drawEllipse(x + 1, y + 1, size - 2, size - 2)
                p.setPen(Qt.NoPen)
                p.setBrush(QBrush(col))
                p.drawEllipse(x + size // 2 - 1, y + size // 2 - 1, 3, 3)
            else:
                p.setPen(outline)
                p.setBrush(QBrush(col))
                p.drawEllipse(x, y, size, size)
                p.setBrush(QBrush(col.lighter(160)))
                p.setPen(Qt.NoPen)
                p.drawEllipse(x + 2, y + 2, size // 3, size // 3)
            if id(u) in sel:
                p.setPen(QPen(QColor("white"), 2))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(x - 4, y - 4, size + 8, size + 8)
        p.end()
        self.bt_map.setPixmap(pm)
        self.bt_map.setFixedSize(pm.size())

    def _terrain_image(self, z):
        key = id(B.battle(self.save))
        if getattr(self, "_terrain_key", None) != key:
            self._terrain_key = key
            try:
                self._terrain = TerrainRenderer(self.rs, self.gfx, B.battle(self.save))
            except Exception as exc:          # map data missing: draw the plain grid
                self._terrain = None
                self.statusBar().showMessage(f"Battle map terrain not drawn: {exc}", 10000)
        return self._terrain.level(z) if self._terrain else None

    def _bt_map_clicked(self, px, py):
        if not getattr(self, "_bt_units", None):
            return
        z = self.bt_level.currentData() or 0
        tx, ty = px // CELL, py // CELL
        if self.bt_place.isChecked():
            sel = self._bt_selection()
            if len(sel) != 1:
                self.statusBar().showMessage("Select exactly one unit to place.", 6000)
                return
            B.move_unit(self.rs, self.save, sel[0], (tx, ty, z))
            self.bt_place.setChecked(False)
            self.touch()
            self.populate_battle()
            self.statusBar().showMessage(f"Placed at {tx},{ty},{z}.", 6000)
            return
        best, dist = None, 99
        for r, u in enumerate(self._bt_units):
            pos = B.unit_position(self.save, u)
            if not pos or pos[2] != z:
                continue
            d = max(abs(pos[0] - tx), abs(pos[1] - ty))
            if d < dist:
                best, dist = r, d
        if best is not None and dist <= 2:
            select_key(self.bt_table, best)
