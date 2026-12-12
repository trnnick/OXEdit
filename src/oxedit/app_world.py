"""World tab: bases, X-COM crafts in flight, UFOs, alien bases and mission sites; base
relocation; spawning mission sites and crashed UFOs. The map scrolls sideways around the
globe (drag it or use the arrows) and starts centred on Europe."""
from __future__ import annotations

import math

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QGroupBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QPushButton, QVBoxLayout, QWidget)

from . import geo
from . import missions as ms
from .widgets import ClickLabel, pixmap, spin, std_icon

MAP_W, MAP_H = 1080, 540
EUROPE_LON = math.radians(10)


class WorldTabMixin:
    def _build_world_side(self) -> QWidget:
        side = QWidget()
        v = QVBoxLayout(side)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(QLabel("<b>Bases</b> (click one, or its square on the map)"))
        self.w_bases = QListWidget()
        self.w_bases.setMaximumHeight(130)
        self.w_bases.currentRowChanged.connect(lambda _r: self._draw_world())
        v.addWidget(self.w_bases)
        self.w_move = QPushButton(std_icon("SP_ArrowRight"), "Relocate selected base: click the map")
        self.w_move.setCheckable(True)
        self.w_move.setToolTip("Parked crafts move with the base. As in the game, a base must stand on land "
                               "(TFTD: on the sea floor).")
        v.addWidget(self.w_move)
        box = QGroupBox("Aliens")
        bl = QVBoxLayout(box)
        self.w_ufos = QCheckBox("Reveal UFOs not yet detected")
        self.w_abases = QCheckBox("Reveal alien bases and sites not yet found")
        for cb in (self.w_ufos, self.w_abases):
            cb.toggled.connect(lambda _on: self._draw_world())
            bl.addWidget(cb)
        row = QHBoxLayout()
        b1 = QPushButton(std_icon("SP_DialogApplyButton"), "Mark shown as found in the save")
        b1.setToolTip("UFOs, alien bases and sites now shown on the map (ticked one by one or with the boxes above) "
                      "become detected in the save, so the game shows them too")
        b1.clicked.connect(self._detect_shown)
        b2 = QPushButton(std_icon("SP_DialogResetButton"), "Untick all")
        b2.clicked.connect(self._untick)
        row.addWidget(b1)
        row.addWidget(b2)
        bl.addLayout(row)
        self.w_move_alien = QPushButton(std_icon("SP_ArrowRight"), "Move: click the map")
        self.w_move_alien.setCheckable(True)
        self.w_move_alien.setToolTip("Select a UFO, site or alien base in the list (or click it on the map), "
                                     "then click where it should go. UFOs on the ground and alien bases need land "
                                     "(TFTD: sea floor).")
        row = QHBoxLayout()
        row.addWidget(self.w_move_alien)
        b = QPushButton(std_icon("SP_ArrowDown"), "Bring down")
        b.setToolTip("The selected flying or landed UFO crashes where it is, as if shot down (over land only)")
        b.clicked.connect(lambda: self._crash_things([t for t in [self._selected_alien()] if t[1] is not None]))
        row.addWidget(b)
        b = QPushButton(std_icon("SP_TrashIcon"), "Delete")
        b.setToolTip("Removes the selected UFO, mission site or alien base; crafts heading for it return to base")
        b.clicked.connect(lambda: self._delete_things([t for t in [self._selected_alien()] if t[1] is not None]))
        row.addWidget(b)
        bl.addLayout(row)
        self.w_aliens = QListWidget()
        self.w_aliens.itemChanged.connect(self._alien_ticked)
        self.w_aliens.itemDoubleClicked.connect(self._alien_centre)
        self.w_aliens.currentItemChanged.connect(lambda *_: self._draw_world())
        self._revealed = set()
        bl.addWidget(self.w_aliens)
        v.addWidget(box, 1)
        v.addWidget(self._build_spawn_box())
        self.w_legend = QLabel("<span style='color:#f33'>■</span> X-COM base  <span style='color:#fff'>+</span> X-COM craft  "
                        "<span style='color:#f0f'>◆</span> UFO  <span style='color:#0f0'>▲</span> alien base  "
                        "<span style='color:#fa0'>●</span> mission site  (pale = not detected)")
        self.w_legend.setWordWrap(True)
        return side

    def _build_world_map(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        for text, d in (("◀", -1), ("Centre", 0), ("▶", 1)):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, d=d: self._pan(d))
            row.addWidget(b)
        row.addStretch()
        v.addLayout(row)
        self.w_map = ClickLabel()
        self.w_map.setFixedSize(MAP_W, MAP_H)
        self.w_map.setToolTip("Drag sideways to turn the globe")
        self.w_map.clicked.connect(self._world_press)
        self.w_map.moved.connect(self._world_move)
        self.w_map.released.connect(self._world_release)
        v.addWidget(self.w_map)
        v.addWidget(self.w_legend)
        v.addStretch()
        self._centre_lon = EUROPE_LON
        return w

    # ------------------------------------------------------------ coordinates
    def _offset(self):
        """Screen x of longitude 0."""
        return (MAP_W / 2 - self._centre_lon / (2 * math.pi) * MAP_W) % MAP_W

    def _to_screen(self, lon, lat):
        x, y = geo.to_xy(float(lon), float(lat), MAP_W, MAP_H)
        return (x + self._offset()) % MAP_W, y

    def _to_lonlat(self, sx, sy):
        return geo.to_lonlat((sx - self._offset()) % MAP_W, sy, MAP_W, MAP_H)

    def _pan(self, d):
        self._centre_lon = EUROPE_LON if d == 0 else self._centre_lon + d * math.radians(45)
        self._draw_world()

    # ------------------------------------------------------------ data
    def populate_world(self):
        if not self.save:
            return
        for cb in (self.w_ufos, self.w_abases):   # a new save starts hidden
            cb.blockSignals(True)
            cb.setChecked(False)
            cb.blockSignals(False)
        self._centre_lon = EUROPE_LON
        self._revealed = set()
        self._polys = geo.load_polygons(self.rs)
        self._world_img = pixmap(geo.render(self._polys, self.rs.game == "xcom2", MAP_W, MAP_H))
        keep = max(0, self.w_bases.currentRow())
        self.w_bases.blockSignals(True)
        self.w_bases.clear()
        for b in self.save.bases:
            self.w_bases.addItem(QListWidgetItem(self._base_label(b)))
        self.w_bases.blockSignals(False)
        self.w_bases.setCurrentRow(min(keep, self.w_bases.count() - 1))
        self._fill_spawn()
        self._draw_world()

    @staticmethod
    def _deg(lon, lat):
        lo, la = math.degrees(float(lon)), -math.degrees(float(lat))
        lo = lo - 360 if lo > 180 else lo
        return f"{abs(la):.1f}°{'N' if la >= 0 else 'S'} {abs(lo):.1f}°{'E' if lo >= 0 else 'W'}"

    def _base_label(self, b):
        return f"{b.get('name')}   {self._deg(b.get('lon', 0), b.get('lat', 0))}"

    def _alien_things(self):
        """[(kind, thing, known)] for UFOs, alien bases and mission sites."""
        st = self.save.state
        out = [("ufo", u, bool(u.get("detected"))) for u in st.get("ufos") or []]
        out += [("base", a, bool(a.get("discovered"))) for a in st.get("alienBases") or []]
        out += [("site", m, bool(m.get("detected"))) for m in st.get("missionSites") or []]
        return out

    def _shown(self, kind, known, thing=None):
        if known or (thing is not None and id(thing) in self._revealed):
            return True
        return self.w_ufos.isChecked() if kind == "ufo" else self.w_abases.isChecked()

    def _draw_world(self):
        if not getattr(self, "_world_img", None):
            return
        pm = QPixmap(MAP_W, MAP_H)
        p = QPainter(pm)
        off = self._offset()
        p.drawPixmap(int(off) - MAP_W, 0, self._world_img)
        p.drawPixmap(int(off), 0, self._world_img)
        p.setRenderHint(QPainter.Antialiasing)
        f = QFont(p.font())
        f.setBold(True)
        p.setFont(f)

        def label(x, y, text, col):
            p.setPen(QColor(0, 0, 0))
            p.drawText(int(x) + 10, int(y) + 6, text)
            p.setPen(col)
            p.drawText(int(x) + 9, int(y) + 5, text)

        # alien activity; undetected ones get a tick box to reveal them one by one
        cur = self.w_aliens.currentItem()
        cur_key = cur.data(Qt.UserRole) if cur is not None else None
        self.w_aliens.blockSignals(True)
        self.w_aliens.clear()
        for kind, t, known in self._alien_things():
            name = self.tr(t.get("type") or t.get("race") or "")
            status = "" if known else " (not detected)"
            if kind == "base":
                name = f"Alien base ({self.tr(t.get('race'))})"
            it = QListWidgetItem(f"{ {'ufo': 'UFO', 'base': 'Base', 'site': 'Site'}[kind] }: {name}"
                                 f"  {self._deg(t.get('lon', 0), t.get('lat', 0))}{status}")
            it.setData(Qt.UserRole, (kind, id(t)))
            if not known:
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                it.setCheckState(Qt.Checked if self._shown(kind, known, t) else Qt.Unchecked)
                it.setToolTip("Tick to show this one on the map; double-click to centre the map on it")
            else:
                it.setToolTip("Double-click to centre the map on it")
            self.w_aliens.addItem(it)
            if cur_key is not None and it.data(Qt.UserRole) == cur_key:
                self.w_aliens.setCurrentItem(it)
            if not self._shown(kind, known, t):
                continue
            x, y = self._to_screen(t.get("lon", 0), t.get("lat", 0))
            base_col = {"ufo": QColor(255, 60, 255), "base": QColor(40, 255, 40), "site": QColor(255, 170, 0)}[kind]
            col = base_col if known else QColor(base_col.red(), base_col.green(), base_col.blue(), 130)
            p.setPen(QPen(QColor(0, 0, 0), 1.5))
            p.setBrush(col)
            if kind == "ufo":
                p.drawPolygon([QPointF(x, y - 7), QPointF(x + 7, y), QPointF(x, y + 7), QPointF(x - 7, y)])
            elif kind == "base":
                p.drawPolygon([QPointF(x, y - 8), QPointF(x + 8, y + 6), QPointF(x - 8, y + 6)])
            else:
                p.drawEllipse(QPointF(x, y), 6, 6)
            if cur_key is not None and (kind, id(t)) == tuple(cur_key):
                p.setPen(QPen(QColor(255, 255, 0), 2))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(QPointF(x, y), 12, 12)
            label(x, y, name + ("" if known else " ?"), col)
        self.w_aliens.blockSignals(False)

        sel = self.w_bases.currentRow()
        for i, b in enumerate(self.save.bases):
            for c in b.get("crafts") or []:
                if c.get("status") == "STR_OUT" and c.get("lon") is not None:
                    cx, cy = self._to_screen(c["lon"], c["lat"])
                    p.setPen(QPen(QColor(255, 255, 255), 2))
                    p.drawLine(int(cx) - 5, int(cy), int(cx) + 5, int(cy))
                    p.drawLine(int(cx), int(cy) - 5, int(cx), int(cy) + 5)
            x, y = self._to_screen(b["lon"], b["lat"])
            col = QColor(255, 230, 0) if i == sel else QColor(255, 50, 50)
            p.setPen(QPen(QColor(0, 0, 0), 2))
            p.setBrush(col)
            p.drawRect(int(x) - 6, int(y) - 6, 12, 12)
            label(x, y, str(b.get("name")), col)
        p.end()
        self.w_map.setPixmap(pm)

    # ------------------------------------------------------------ editing
    def _thing(self, key):
        kind, tid = key
        return next(((k, t) for k, t, _ in self._alien_things() if id(t) == tid), (kind, None))[1]

    def _alien_ticked(self, it):
        key = it.data(Qt.UserRole)
        if not key:
            return
        if it.checkState() == Qt.Checked:
            self._revealed.add(key[1])
        else:
            self._revealed.discard(key[1])
            # unticking one also takes it out of an "all" reveal
            box = self.w_ufos if key[0] == "ufo" else self.w_abases
            if box.isChecked():
                box.blockSignals(True)
                box.setChecked(False)
                box.blockSignals(False)
                self._revealed |= {id(t) for k, t, known in self._alien_things()
                                   if not known and (k == "ufo") == (key[0] == "ufo") and id(t) != key[1]}
        self._draw_world()

    def _alien_centre(self, it):
        key = it.data(Qt.UserRole)
        t = self._thing(key) if key else None
        if t is not None:
            self._centre_lon = float(t.get("lon", 0))
            self._draw_world()

    def _untick(self):
        self._revealed = set()
        for box in (self.w_ufos, self.w_abases):
            box.blockSignals(True)
            box.setChecked(False)
            box.blockSignals(False)
        self._draw_world()

    def _detect_shown(self):
        flags = {"ufo": "detected", "base": "discovered", "site": "detected"}
        n = 0
        for kind, t, known in self._alien_things():
            if not known and self._shown(kind, known, t):
                t[flags[kind]] = True
                n += 1
        if n:
            self.touch()
        self._draw_world()
        self.statusBar().showMessage(f"{n} marked as found in the save.", 8000)

    def _detect(self, key, flag):
        n = 0
        for t in self.save.state.get(key) or []:
            if not t.get(flag):
                t[flag] = True
                n += 1
        if n:
            self.touch()
        self._draw_world()
        self.statusBar().showMessage(f"{n} marked as known in the save.", 8000)

    def _detect_bases(self):
        self._detect("alienBases", "discovered")
        self._detect("missionSites", "detected")

    # ------------------------------------------------------------ mouse
    def _world_press(self, px, py):
        self._drag = (px, self._centre_lon, False)

    def _world_move(self, px, py):
        drag = getattr(self, "_drag", None)
        if drag and self.w_map.buttons_down:
            x0, lon0, _ = drag
            if abs(px - x0) > 3:
                self._drag = (x0, lon0, True)
                self._centre_lon = lon0 - (px - x0) / MAP_W * 2 * math.pi
                self._draw_world()
            return
        needs_land = self.w_move.isChecked() or (self.w_place.isChecked() and self._spawn_choice()[0] == "ufo")             or (self.w_move_alien.isChecked() and self._moving_needs_land())
        if needs_land and getattr(self, "_polys", None):
            lon, lat = self._to_lonlat(px, py)
            self.w_map.setCursor(Qt.CrossCursor if geo.on_land(self._polys, lon, lat) else Qt.ForbiddenCursor)
        elif self.w_place.isChecked() or self.w_move_alien.isChecked():
            self.w_map.setCursor(Qt.CrossCursor)
        else:
            self.w_map.setCursor(Qt.OpenHandCursor)

    def _world_release(self, px, py):
        drag, self._drag = getattr(self, "_drag", None), None
        if drag and drag[2]:
            return                               # it was a drag, not a click
        self._world_clicked(px, py)

    def _world_clicked(self, px, py):
        if self.w_place.isChecked():
            self._spawn_at(*self._to_lonlat(px, py))
            return
        if self.w_move_alien.isChecked():
            self._move_alien(*self._to_lonlat(px, py))
            return
        sel = self.w_bases.currentRow()
        if not self.w_move.isChecked():
            for r in range(self.w_aliens.count()):          # click an alien marker to select it
                it = self.w_aliens.item(r)
                key = it.data(Qt.UserRole)
                t = self._thing(key) if key else None
                if t is None or not self._shown(key[0], bool(t.get("discovered" if key[0] == "base" else "detected")), t):
                    continue
                x, y = self._to_screen(t.get("lon", 0), t.get("lat", 0))
                if abs(x - px) < 10 and abs(y - py) < 10:
                    self.w_aliens.setCurrentItem(it)
                    return
            for i, b in enumerate(self.save.bases):
                x, y = self._to_screen(b["lon"], b["lat"])
                if abs(x - px) < 12 and abs(y - py) < 12:
                    self.w_bases.setCurrentRow(i)
            return
        if not 0 <= sel < len(self.save.bases):
            return
        lon, lat = self._to_lonlat(px, py)
        if not geo.on_land(self._polys, lon, lat):
            self.statusBar().showMessage("A base cannot be placed there (not on land / sea floor).", 8000)
            return
        b = self.save.bases[sel]
        n = geo.relocate_base(b, lon, lat)
        self.w_move.setChecked(False)
        self.touch()
        self.w_bases.item(sel).setText(self._base_label(b))
        self._draw_world()
        self.statusBar().showMessage(f"{b.get('name')} moved ({n} parked craft(s) moved with it).", 8000)

    def _selected_alien(self):
        it = self.w_aliens.currentItem()
        key = it.data(Qt.UserRole) if it is not None else None
        t = self._thing(key) if key else None
        return (key[0], t) if t is not None else (None, None)

    def _moving_needs_land(self):
        kind, t = self._selected_alien()
        return kind == "base" or (kind == "ufo" and int(t.get("status", 0)) in (1, 2))

    def _move_alien(self, lon, lat):
        kind, t = self._selected_alien()
        if t is None:
            self.statusBar().showMessage("Select a UFO, site or alien base in the list first.", 8000)
            return
        if self._moving_needs_land() and not geo.on_land(self._polys, lon, lat):
            self.statusBar().showMessage("That needs land (TFTD: sea floor).", 8000)
            return
        ms.move_thing(t, lon, lat)
        self.w_move_alien.setChecked(False)
        self.touch()
        self._draw_world()
        if hasattr(self, "populate_missions"):
            self.populate_missions()
        self.statusBar().showMessage("Moved. Crafts heading for it follow it to the new place.", 8000)

    # ------------------------------------------------------------ spawning
    def _build_spawn_box(self):
        box = QGroupBox("Spawn on the globe")
        v = QVBoxLayout(box)
        self.w_spawn = QComboBox()
        self.w_spawn.setToolTip("Mission sites from the game rules (mods included), or a crashed UFO")
        self.w_spawn.currentIndexChanged.connect(self._spawn_kind_changed)
        v.addWidget(self.w_spawn)
        row = QHBoxLayout()
        row.addWidget(QLabel("Race"))
        self.w_race = QComboBox()
        row.addWidget(self.w_race, 1)
        row.addWidget(QLabel("Hours"))
        self.w_hours = spin(1, 10000)
        self.w_hours.setToolTip("Time before the site or the wreck disappears")
        row.addWidget(self.w_hours)
        v.addLayout(row)
        row = QHBoxLayout()
        self.w_spawn_seen = QCheckBox("Detected")
        self.w_spawn_seen.setChecked(True)
        self.w_spawn_seen.setToolTip("Shown on the Geoscape at once (otherwise your radars must find it)")
        row.addWidget(self.w_spawn_seen)
        self.w_place = QPushButton(std_icon("SP_ArrowDown"), "Place: click the map")
        self.w_place.setCheckable(True)
        modes = (self.w_move, self.w_place, self.w_move_alien)
        for b in modes:
            b.toggled.connect(lambda on, b=b: on and [o.setChecked(False) for o in modes if o is not b])
        row.addWidget(self.w_place, 1)
        v.addLayout(row)
        return box

    def _fill_spawn(self):
        rs = self.rs
        self._site_kinds = ms.site_kinds(rs)
        self.w_spawn.blockSignals(True)
        self.w_spawn.clear()
        for i, k in enumerate(self._site_kinds):
            self.w_spawn.addItem(f"Site: {self.tr(k['deployment'])}", ("site", i))
        for u in ms.ufo_types(rs):
            self.w_spawn.addItem(f"Crashed UFO: {self.tr(u)}", ("ufo", u))
        self.w_spawn.blockSignals(False)
        self.w_race.clear()
        for r in ms.races(rs):
            self.w_race.addItem(self.tr(r), r)
        self.w_place.setChecked(False)
        self._spawn_kind_changed()

    def _spawn_choice(self):
        return self.w_spawn.currentData() or (None, None)

    def _spawn_kind_changed(self, *_):
        kind, key = self._spawn_choice()
        if kind == "site":
            k = self._site_kinds[key]
            self.w_hours.setValue(k["hours"])
            race = ms.default_race(self.rs, k["mission"])
        elif kind == "ufo":
            self.w_hours.setValue(ms.random_crash_hours())
            race = ms.default_race(self.rs, ms._ufo_mission(self.rs, key)[0])
        else:
            return
        i = self.w_race.findData(race)
        if i >= 0:
            self.w_race.setCurrentIndex(i)

    def _spawn_at(self, lon, lat):
        kind, key = self._spawn_choice()
        race = self.w_race.currentData()
        if kind is None or race is None:
            return
        st, hours, seen = self.save.state, self.w_hours.value(), self.w_spawn_seen.isChecked()
        if kind == "ufo":
            if not geo.on_land(self._polys, lon, lat):
                self.statusBar().showMessage("A UFO can only crash on land (TFTD: on the sea floor).", 8000)
                return
            u = ms.spawn_crashed_ufo(self.rs, st, key, lon, lat, race, hours, seen)
            msg = f"Crashed {self.tr(key)} added (crash site {u['crashId']})."
        else:
            k = self._site_kinds[key]
            s = ms.spawn_site(st, k, lon, lat, race, hours, seen)
            msg = f"{self.tr(k['deployment'])} added ({self.tr(k['marker'])} {s['id']})."
        self.w_place.setChecked(False)
        self.touch()
        self._draw_world()
        if hasattr(self, "populate_missions"):
            self.populate_missions()
        self.statusBar().showMessage(msg + " Save to keep it.", 10000)


from PySide6.QtCore import QPointF  # noqa: E402  (kept at the end: only used for drawing)
