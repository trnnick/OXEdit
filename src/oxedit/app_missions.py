"""Missions tab: the alien missions running behind the scenes (hidden in the game) and
what is on the globe (UFOs, mission sites, alien bases): timers, UFO damage, bringing UFOs
down, deleting missions and the things they made."""
from __future__ import annotations

from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtWidgets import (QGroupBox, QHBoxLayout, QLabel, QMessageBox, QPushButton, QTableWidget,
                               QVBoxLayout, QWidget)

from . import geo
from . import missions as ms
from .widgets import fill_table, selected_keys, setup_table, std_icon

HELP = ("<b>How alien missions work.</b> Each month the game starts a few alien missions in "
        "regions of the globe. A mission sends its UFOs in <i>waves</i>: when the countdown of the "
        "next wave runs out, its UFO(s) take off and fly their route (they may land, or crash if shot "
        "down). Some missions end in something on the ground: a terror or ship site, an alien base, "
        "or a retaliation strike. A mission ends when all its waves are sent and none of its UFOs "
        "are left. Missions are hidden in the game; only their UFOs and sites can be seen.<br>"
        "<b>Editing:</b> double-click a value in the <i>hours</i> or <i>damage</i> columns to change it. "
        "A shorter wave countdown makes the next UFO(s) come sooner; a site or a UFO on the ground "
        "disappears when its time runs out (a landed UFO takes off again). The <i>No.</i> of a mission "
        "matches the <i>Mission no.</i> of its UFOs; selecting a mission also selects its UFOs below. To move things, use "
        "<i>Move</i> on the World tab.")

ORDER = ("No.", "Mission", "Region", "Race", "What it does", "Status", "Next wave in (hours)")
GLOBE = ("What", "Mission no.", "Where", "Race", "Detected", "Damage", "Time left (hours)")
DMG, TIME, WAVE = 5, 6, 6
KIND = {"ufo": "UFO", "site": "Site", "base": "Alien base"}


class MissionsTabMixin:
    def _build_missions_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        help_ = QLabel(HELP)
        help_.setWordWrap(True)
        help_.setTextFormat(Qt.RichText)
        v.addWidget(help_)
        box = QGroupBox("Alien missions")
        bl = QVBoxLayout(box)
        self.m_table = QTableWidget(0, len(ORDER))
        self.m_table.setHorizontalHeaderLabels(ORDER)
        self.m_table.setSelectionBehavior(QTableWidget.SelectRows)
        setup_table(self.m_table, 5)
        self.m_table.itemSelectionChanged.connect(self._mission_selected)
        self.m_table.itemChanged.connect(self._mission_edited)
        bl.addWidget(self.m_table)
        row = QHBoxLayout()
        b = QPushButton(std_icon("SP_TrashIcon"), "Delete selected missions (with their UFOs)")
        b.setToolTip("The mission stops for good: its UFOs are removed and no further waves come. "
                     "Crafts chasing those UFOs return to base. Sites and alien bases it already made stay; "
                     "delete them below if you want.")
        b.clicked.connect(self._delete_missions)
        row.addWidget(b)
        row.addStretch()
        bl.addLayout(row)
        v.addWidget(box, 1)
        box2 = QGroupBox("On the globe: UFOs, mission sites and alien bases")
        b2 = QVBoxLayout(box2)
        self.m_sites = QTableWidget(0, len(GLOBE))
        self.m_sites.setHorizontalHeaderLabels(GLOBE)
        self.m_sites.setSelectionBehavior(QTableWidget.SelectRows)
        setup_table(self.m_sites, 0)
        self.m_sites.itemChanged.connect(self._site_edited)
        b2.addWidget(self.m_sites)
        row = QHBoxLayout()
        b = QPushButton(std_icon("SP_ArrowDown"), "Bring down selected UFOs")
        b.setToolTip("Flying or landed UFOs crash where they are, as if shot down (land only; sea floor in TFTD). "
                     "They become crash sites you can assault.")
        b.clicked.connect(self._crash_selected)
        row.addWidget(b)
        b = QPushButton(std_icon("SP_TrashIcon"), "Delete selected")
        b.setToolTip("Removes the UFOs, sites or alien bases. Crafts heading for them return to base.")
        b.clicked.connect(self._delete_globe)
        row.addWidget(b)
        row.addStretch()
        b2.addLayout(row)
        hint = QLabel("New sites and crashed UFOs can be added on the World tab (Spawn).")
        hint.setStyleSheet("color: gray")
        b2.addWidget(hint)
        v.addWidget(box2, 1)
        self.missions_tab = w
        self.tabs.addTab(w, "Missions")

    # ------------------------------------------------------------ data
    def _globe_things(self):
        st = self.save.state
        out = [("ufo", u) for u in st.get("ufos") or []]
        out += [("site", s) for s in st.get("missionSites") or []]
        out += [("base", a) for a in st.get("alienBases") or []]
        return out

    def populate_missions(self):
        if not self.save:
            return
        st, rs = self.save.state, self.rs
        self._m_list = list(st.get("alienMissions") or [])
        rows = []
        for i, m in enumerate(self._m_list):
            rule = rs.get("alienMissions", m.get("type"))
            more = int(m.get("nextWave", 0)) < len(rule.get("waves") or [])
            mins = int(m.get("spawnCountdown", 0))
            uid = m.get("uniqueID")
            rows.append((i, [(f"#{uid}", int(uid or 0)), self.tr(m.get("type")), self.tr(m.get("region")), self.tr(m.get("race")),
                             ms.OBJECTIVES.get(int(rule.get("objective", 0)), "?"),
                             ms.mission_status(rs, m, st),
                             (f"{mins / 60:.1f}" if more else "-", mins if more else -1)]))
        self._fill_editable(self.m_table, rows, {WAVE: lambda r: rows[r][1][WAVE][1] >= 0})

        self._m_things = self._globe_things()
        rows = []
        for i, (kind, t) in enumerate(self._m_things):
            dmg = timer = ("-", -1)
            if kind == "ufo":
                status = int(t.get("status", 0))
                state = {1: "landed", 2: "crashed"}.get(status, "flying")
                what = f"UFO {self.tr(t.get('type'))}, {state}"
                mission = next((m for m in self._m_list if m.get("uniqueID") == t.get("mission")), {})
                race = mission.get("race")
                dmax = int(rs.get("ufos", t.get("type")).get("damageMax", 100))
                d = int(t.get("damage", 0))
                dmg = (f"{d} / {dmax}", d)
                if status in (1, 2):
                    secs = int(t.get("secondsRemaining", 0))
                    timer = (f"{secs / 3600:.1f}", secs)
            elif kind == "site":
                what = f"Site: {self.tr(t.get('deployment'))} ({self.tr(t.get('type'))})"
                race = t.get("race")
                secs = int(t.get("secondsRemaining", 0))
                timer = (f"{secs / 3600:.1f}", secs)
            else:
                what, race = "Alien base", t.get("race")
            seen = t.get("discovered") if kind == "base" else t.get("detected")
            mno = (f"#{t.get('mission')}", int(t.get("mission"))) if kind == "ufo" and t.get("mission") is not None                 else ("-", -1)
            rows.append((i, [what, mno, self._deg(t.get("lon", 0), t.get("lat", 0)), self.tr(race),
                             "yes" if seen else "no", dmg, timer]))
        self._fill_editable(self.m_sites, rows, {DMG: lambda r: rows[r][1][DMG][1] >= 0,
                                                 TIME: lambda r: rows[r][1][TIME][1] >= 0})

    def _fill_editable(self, t, rows, editable):
        was = self._loading
        self._loading = True
        t.blockSignals(True)
        try:
            fill_table(t, rows)
            for r in range(t.rowCount()):
                key = t.item(r, 0).data(Qt.UserRole)
                for c in range(t.columnCount()):
                    it = t.item(r, c)
                    flags = it.flags() & ~Qt.ItemIsEditable
                    if c in editable and editable[c](key):
                        flags |= Qt.ItemIsEditable
                        it.setToolTip("Double-click to change")
                    it.setFlags(flags)
        finally:
            t.blockSignals(False)
            self._loading = was

    @staticmethod
    def _number(it):
        try:
            return max(0.0, float(it.text().split("/")[0].strip().replace(",", ".")))
        except ValueError:
            return None

    def _mission_edited(self, it):
        if self._loading or it.column() != WAVE:
            return
        key = self.m_table.item(it.row(), 0).data(Qt.UserRole)
        h = self._number(it)
        if h is not None and key is not None:
            # the game counts waves down in 30-minute steps
            self._m_list[key]["spawnCountdown"] = max(30, int(round(h * 2)) * 30)
            self.touch()
        self.populate_missions()

    def _site_edited(self, it):
        if self._loading or it.column() not in (DMG, TIME):
            return
        key = self.m_sites.item(it.row(), 0).data(Qt.UserRole)
        val = self._number(it)
        if val is not None and key is not None:
            kind, t = self._m_things[key]
            if it.column() == TIME:
                t["secondsRemaining"] = max(1, int(round(val * 3600)))
            else:
                got = ms.set_ufo_damage(self.rs, t, val)
                if got != int(val):
                    lo, hi = ms.damage_range(self.rs, t)
                    self.statusBar().showMessage(
                        f"Damage kept within {lo}-{hi}: a flying UFO with half its damage or more would be down "
                        f"(use Bring down), and full damage destroys it.", 10000)
            self.touch()
        self.populate_missions()
        self._draw_world()

    def _mission_selected(self):
        """Selecting missions selects their UFOs in the globe table below."""
        ids = {self._m_list[k].get("uniqueID") for k in selected_keys(self.m_table)}
        t = self.m_sites
        sm = t.selectionModel()
        t.blockSignals(True)
        t.clearSelection()
        for r in range(t.rowCount()):
            kind, thing = self._m_things[t.item(r, 0).data(Qt.UserRole)]
            if kind == "ufo" and thing.get("mission") in ids:
                sm.select(t.model().index(r, 0), QItemSelectionModel.Select | QItemSelectionModel.Rows)
        t.blockSignals(False)

    # ------------------------------------------------------------ actions
    def _refresh_after(self, msg):
        self.touch()
        self.populate_missions()
        self._draw_world()
        self.statusBar().showMessage(msg, 10000)

    def _crash_selected(self):
        self._crash_things([self._m_things[k] for k in selected_keys(self.m_sites)])

    def _crash_things(self, things):
        done = skipped = 0
        for kind, t in things:
            if kind != "ufo" or int(t.get("status", 0)) == 2:
                continue
            if not geo.on_land(self._polys, float(t.get("lon", 0)), float(t.get("lat", 0))):
                skipped += 1
                continue
            ms.crash_ufo(self.rs, self.save.state, t, ms.random_crash_hours())
            done += 1
        if not done and not skipped:
            self.statusBar().showMessage("Select flying or landed UFOs first.", 8000)
            return
        note = f" {skipped} over water could not crash (move them over land on the World tab first)." if skipped else ""
        self._refresh_after(f"{done} UFO(s) brought down.{note}")

    def _delete_globe(self):
        self._delete_things([self._m_things[k] for k in selected_keys(self.m_sites)])

    def _delete_things(self, things):
        if not things:
            return
        if QMessageBox.question(self, "Delete", f"Delete {len(things)} selected item(s) from the globe?") \
                != QMessageBox.Yes:
            return
        crafts = sum(ms.delete_thing(self.rs, self.save, kind, t) for kind, t in things)
        self._refresh_after(f"{len(things)} deleted; {crafts} craft(s) heading for them return to base.")

    def _delete_missions(self):
        mlist = [self._m_list[k] for k in selected_keys(self.m_table)]
        if not mlist:
            return
        names = ", ".join(self.tr(m.get("type")) for m in mlist)
        if QMessageBox.question(self, "Delete missions",
                                f"Delete {len(mlist)} alien mission(s) ({names}) and all their UFOs?") \
                != QMessageBox.Yes:
            return
        ufos = crafts = 0
        for m in mlist:
            u, c = ms.delete_mission(self.rs, self.save, m)
            ufos, crafts = ufos + u, crafts + c
        self._refresh_after(f"{len(mlist)} mission(s) and {ufos} UFO(s) deleted; "
                            f"{crafts} craft(s) return to base.")
