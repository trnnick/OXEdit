"""OpenXcom savegame editor - Qt user interface."""
from __future__ import annotations

import random
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import QSettings, QSize, Qt
from PySide6.QtGui import QAction, QBrush, QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
    QFileDialog, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPushButton,
    QSplitter, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from . import baseops as BO
from . import ops
from .app_battle import BattleTabMixin
from .app_stores import StoresTabMixin
from .app_funding import FundingTabMixin
from .app_world import WorldTabMixin
from .app_missions import MissionsTabMixin
from .app_help import HelpTabMixin
from .graphics import Graphics
from .growth import (EXP_LEVELS, EXP_STATS, RANK_NAMES, rank_slots, simulate_mission,
                     train_psi_month)
from .rules import GAMES, STATS, load_ruleset
from .savefile import SaveGame
from .widgets import (WARN, ClickLabel, fill_table, pixmap, row_key, select_key, selected_keys,
                      setup_table, spin, std_icon)

GAME_LABELS = {"xcom1": "UFO Defense (xcom1)", "xcom2": "Terror from the Deep (xcom2)"}
CRAFT_STATUSES = ["STR_READY", "STR_REFUELLING", "STR_REPAIRS", "STR_REARMING", "STR_OUT"]
GENDERS = ["Male", "Female"]
AUTHOR = "tyran_nick"
VERSION = "1.0"


def about_text(settings_location: str) -> str:
    return (
        f"<h3>OXEdit {VERSION} - OpenXcom savegame editor</h3>"
        "<p>Edits OpenXcom saves for UFO Defense (xcom1) and Terror from the Deep (xcom2), "
        "geoscape and battlescape, using the game's own rules and the active mods.</p>"
        f"<p><b>Author:</b> {AUTHOR}<br>"
        "Developed with the help of Claude (Anthropic), an AI assistant.</p>"
        "<p><b>Your settings</b> (game folder, user folder, selected game and font size) are kept in:<br>"
        f"<code>{settings_location}</code><br>"
        "On Windows that is the registry key above (HKEY_CURRENT_USER). Use <i>Folders…</i> to change "
        "the folders.</p>"
        "<p>All game graphics, rules and texts are read from your own OpenXcom installation "
        "and mod folders when a save is opened; the editor ships none of them. "
        "The only image included is the application icon (the OpenXcom logo, recoloured).</p>"
        "<p><b>License:</b> GNU General Public License v3.0 (GPL-3.0), the same license as OpenXcom. "
        "You may redistribute and modify it under its terms; it comes with no warranty.</p>"
        "<p>OpenXcom: https://openxcom.org</p>")



# ======================================================================= settings
class FolderDialog(QDialog):
    """Asks for the OpenXcom install folder and the user (saves) folder."""

    def __init__(self, parent, game_dir="", user_dir=""):
        super().__init__(parent)
        self.setWindowTitle("OpenXcom folders")
        lay = QFormLayout(self)
        self.game = QLineEdit(game_dir)
        self.user = QLineEdit(user_dir)
        for label, edit, hint in (
                ("Game folder", self.game, "contains standard/, UFO/ and TFTD/"),
                ("User folder", self.user, "contains xcom1/, xcom2/ (saves) and mods/")):
            row = QHBoxLayout()
            row.addWidget(edit)
            b = QPushButton("Browse…")
            b.clicked.connect(lambda _=False, e=edit: self._browse(e))
            row.addWidget(b)
            lay.addRow(label, row)
            h = QLabel(hint)
            h.setStyleSheet("color: gray")
            lay.addRow("", h)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._check)
        bb.rejected.connect(self.reject)
        lay.addRow(bb)
        self.resize(640, 0)

    def _browse(self, edit):
        d = QFileDialog.getExistingDirectory(self, "Select folder", edit.text())
        if d:
            edit.setText(d)

    def _check(self):
        g, u = Path(self.game.text()), Path(self.user.text())
        problems = []
        if not (g / "standard").is_dir():
            problems.append("The game folder has no 'standard' subfolder.")
        if not any((u / x).is_dir() for x in ("xcom1", "xcom2")):
            problems.append("The user folder has no 'xcom1' or 'xcom2' subfolder.")
        if problems and QMessageBox.question(
                self, "Check folders", "\n".join(problems) + "\n\nUse these folders anyway?") != QMessageBox.Yes:
            return
        self.accept()


# ======================================================================= main window
# How the game uses each stat. Psi lines are from PsiAttackBState.cpp and the bravery
# morale loss from TileEngine::hit (both checked); the rest is from memory of OpenXcom.
STAT_HELP = {
    "tu": "Time units: spent on every action (walking, turning, kneeling, firing, using items). "
          "Refilled each turn.",
    "stamina": "Energy: walking and running use it; it partly recovers each turn. "
               "With too little left the soldier cannot move.",
    "health": "Hit points. At 0 the soldier dies; when stun damage reaches health they fall unconscious. "
              "Health lost in battle decides the days in sick bay.",
    "bravery": "Resistance to panic. When hit, morale drops by (110 - bravery) / 10; a successful "
               "psi panic attack takes 110 - bravery morale. Low morale makes the soldier panic "
               "or go berserk at the start of their turn.",
    "reactions": "Reaction fire: the chance to shoot first at an enemy that moves in view "
                 "(reactions × TU left).",
    "firing": "Firing accuracy: multiplied by the weapon's accuracy for each shot.",
    "throwing": "Throwing accuracy for grenades and other thrown items.",
    "strength": "How much the soldier can carry without losing TU, and how far they can throw.",
    "psiStrength": "Psi strength: defends against psi attacks (defence = psi strength + 10 + psi skill / 5, "
                   "+20 more against mind control) and, with psi skill, powers the soldier's own "
                   "attacks (attack = psi strength × psi skill / 50 - distance + random 0-55).",
    "psiSkill": "Psi skill: 0 means no psi training and no psi attacks. Raises attack power "
                "(psi strength × psi skill / 50) and adds psi skill / 5 to the defence.",
    "melee": "Melee accuracy: chance to hit with stun rods, knives and other close-combat weapons.",
}

class MainWindow(HelpTabMixin, MissionsTabMixin, FundingTabMixin, WorldTabMixin, StoresTabMixin, BattleTabMixin, QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings("OXEdit", "OXEdit")
        self.save: SaveGame | None = None
        self.rs = None
        self.gfx: Graphics | None = None
        self.dirty = False
        self._loading = False
        self.rng = random.Random()

        self.setWindowTitle("OpenXcom Savegame Editor")
        self.resize(1400, 860)
        self._build_toolbar()

        split = QSplitter()
        self.save_list = QListWidget()
        self.save_list.itemDoubleClicked.connect(lambda it: self.open_save(it.data(Qt.UserRole)))
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(QLabel("Saves (double-click to open)"))
        ll.addWidget(self.save_list)
        split.addWidget(left)

        self.tabs = QTabWidget()
        split.addWidget(self.tabs)
        split.setSizes([220, 1180])
        self.setCentralWidget(split)

        self._build_general_tab()
        self._build_soldier_tab()
        self._build_base_tab()
        self._build_stores_tab()
        self._build_craft_tab()
        self._build_research_tab()
        self._build_funding_tab()
        self._build_battle_tab()
        self._build_missions_tab()
        self._build_help_tab()
        self.tabs.setEnabled(False)

        if not self.game_dir or not self.user_dir:
            self.edit_folders()
        self.game_combo.setCurrentIndex(0 if self.settings.value("game", "xcom1") == "xcom1" else 1)
        self.refresh_save_list()

    # ---------------------------------------------------------------- folders / game
    @property
    def game_dir(self):
        return self.settings.value("game_dir", "")

    @property
    def user_dir(self):
        return self.settings.value("user_dir", "")

    @property
    def game(self):
        return self.game_combo.currentData()

    def _build_toolbar(self):
        tb = self.addToolBar("Main")
        tb.setMovable(False)
        tb.addWidget(QLabel(" Game: "))
        self.game_combo = QComboBox()
        for g in GAMES:
            self.game_combo.addItem(GAME_LABELS[g], g)
        self.game_combo.currentIndexChanged.connect(self._game_changed)
        tb.addWidget(self.game_combo)
        tb.addSeparator()
        tb.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        for text, slot, icon in (("Open…", self.open_dialog, "SP_DialogOpenButton"),
                                 ("Save", self.do_save, "SP_DialogSaveButton"),
                                 ("Save as…", self.do_save_as, "SP_DriveFDIcon"),
                                 ("Reload", self.reload, "SP_BrowserReload"),
                                 ("Folders…", self.edit_folders, "SP_DirIcon")):
            a = QAction(std_icon(icon), text, self)
            a.triggered.connect(slot)
            tb.addAction(a)
            if text == "Save":
                a.setShortcut("Ctrl+S")
        tb.addSeparator()
        about = QAction(std_icon("SP_MessageBoxInformation"), "About", self)
        about.triggered.connect(self.show_about)
        tb.addAction(about)
        tb.addSeparator()
        tb.addWidget(QLabel(" Font size: "))
        self.font_spin = spin(7, 24)
        self.font_spin.setValue(int(self.settings.value("font_size", QApplication.font().pointSize() or 9)))
        self.font_spin.valueChanged.connect(self._set_font_size)
        tb.addWidget(self.font_spin)
        self._set_font_size(self.font_spin.value())

    def show_about(self):
        QMessageBox.about(self, "About OXEdit", about_text(self.settings.fileName()))

    def _set_font_size(self, size):
        f = QApplication.font()
        f.setPointSize(int(size))
        QApplication.setFont(f)
        for w in QApplication.allWidgets():
            w.setFont(f)
        self.settings.setValue("font_size", int(size))

    def edit_folders(self):
        d = FolderDialog(self, self.game_dir, self.user_dir)
        if d.exec():
            self.settings.setValue("game_dir", d.game.text())
            self.settings.setValue("user_dir", d.user.text())
            self.refresh_save_list()

    def _game_changed(self):
        self.settings.setValue("game", self.game)
        self.refresh_save_list()

    def saves_folder(self) -> Path:
        return Path(self.user_dir or ".") / self.game

    def refresh_save_list(self):
        self.save_list.clear()
        folder = self.saves_folder()
        if folder.is_dir():
            files = list(folder.glob("*.sav")) + list(folder.glob("*.asav"))     # .asav: auto/quick saves
            for p in sorted(files, key=lambda p: p.stat().st_mtime, reverse=True):
                it = QListWidgetItem(p.stem + ("  (autosave)" if p.suffix.lower() == ".asav" else ""))
                it.setData(Qt.UserRole, str(p))
                self.save_list.addItem(it)

    # ---------------------------------------------------------------- open / save
    def confirm_discard(self) -> bool:
        if not self.dirty:
            return True
        return QMessageBox.question(self, "Unsaved changes", "Discard unsaved changes?") == QMessageBox.Yes

    def open_dialog(self):
        f, _ = QFileDialog.getOpenFileName(self, "Open save", str(self.saves_folder()), "Saves (*.sav *.asav)")
        if f:
            self.open_save(f)

    def open_save(self, path):
        if not self.confirm_discard():
            return
        try:
            save = SaveGame.load(path)
            rs = load_ruleset(save.game, save.mod_ids, Path(self.game_dir), Path(self.user_dir) if self.user_dir else None)
        except Exception as exc:
            traceback.print_exc()
            QMessageBox.critical(self, "Cannot open save", str(exc))
            return
        if save.game != self.game:
            self.game_combo.blockSignals(True)
            self.game_combo.setCurrentIndex(list(GAMES).index(save.game))
            self.game_combo.blockSignals(False)
            self.settings.setValue("game", save.game)
            self.refresh_save_list()
            self.statusBar().showMessage(f"Switched to {GAME_LABELS[save.game]} to match the save.", 8000)
        self.save, self.rs, self.gfx = save, rs, Graphics(rs)
        self.dirty = False
        self.tabs.setEnabled(True)
        self.populate_all()
        if rs.missing:
            QMessageBox.warning(self, "Missing mods",
                                "These mods are active in the save but were not found on disk:\n  "
                                + "\n  ".join(rs.missing)
                                + "\n\nTheir items show as raw IDs and limits fall back to the base game.")
        self._update_title()

    def reload(self):
        if self.save:
            self.dirty = False
            self.open_save(self.save.path)

    def do_save(self):
        if not self.save:
            return
        try:
            p = self.save.save()
        except Exception as exc:
            QMessageBox.critical(self, "Save failed", str(exc))
            return
        self.dirty = False
        self._update_title()
        self.statusBar().showMessage(f"Saved {p} (previous version kept as {p.name}.bak)", 8000)

    def do_save_as(self):
        if not self.save:
            return
        f, _ = QFileDialog.getSaveFileName(self, "Save as", str(self.save.path), "Saves (*.sav *.asav)")
        if f:
            self.save.save(f)
            self.dirty = False
            self._update_title()
            self.refresh_save_list()

    def touch(self):
        if not self._loading:
            self.dirty = True
            self._update_title()

    def _update_title(self):
        name = self.save.path.name if self.save else ""
        self.setWindowTitle(f"OpenXcom Savegame Editor - {name}{' *' if self.dirty else ''}")

    def closeEvent(self, ev):
        if self.confirm_discard():
            ev.accept()
        else:
            ev.ignore()

    def populate_all(self):
        self._loading = True
        try:
            self.populate_general()
            for combo in (self.sol_base, self.craft_base, self.base_combo, self.st_base):
                combo.blockSignals(True)
                combo.clear()
                combo.addItem("All bases", -1) if combo is self.sol_base else None
                for i, b in enumerate(self.save.bases):
                    combo.addItem(str(b.get("name")), i)
                combo.blockSignals(False)
            self.populate_soldier_list()
            self.populate_crafts()
            self.populate_base()
            self.populate_research()
            self.populate_stores()
            self.populate_battle()
            self.populate_world()
            self.populate_funding()
            self.populate_missions()
            self._tab_icons()
        finally:
            self._loading = False
        from .battle import battle
        # battlescape saves open on Battle, the others on World
        self.tabs.setCurrentWidget(self.battle_tab if battle(self.save) else self.tabs.widget(0))

    def _tab_icons(self):
        """Game sprites on the tabs, standard icons where the game has none."""
        def crop(img):
            return img.crop(img.getbbox()) if img is not None and img.getbbox() else img
        rs, g = self.rs, self.gfx
        first_craft = next(iter(rs.rules["crafts"]), None)
        lift = next((r for r in rs.rules["facilities"].values() if r.get("lift")), {})
        lab = next((r for r in rs.rules["facilities"].values() if r.get("labs")), {})
        store_item = next((t for t in ("STR_RIFLE", "STR_GAS_CANNON", "STR_DART_GUN") if rs.get("items", t)),
                           next((t for t, r in rs.rules["items"].items() if "bigSprite" in r), None))
        armor = next((a for a, r in rs.rules["armors"].items() if r.get("spriteInv")), None)
        radar = max((r for r in rs.rules["facilities"].values() if r.get("radarRange") and "spriteFacility" in r),
                    key=lambda r: int(r.get("radarRange", 0)), default=None)

        def tile(r):
            return QIcon(pixmap(g.basebits(int(r.get("spriteFacility", 0))).crop((0, 0, 32, 32)))) \
                if r and "spriteFacility" in r else QIcon()
        icons = {
            "World": self._globe_icon(),
            "Soldiers": QIcon(pixmap(crop(g.paperdoll(armor, 0, 0)))) if armor else QIcon(),
            "Missions": tile(radar),
            "Crafts": QIcon(pixmap(crop(g.craft_icon(first_craft)))) if first_craft else QIcon(),
            "Base": QIcon(pixmap(g.basebits(int(lift.get("spriteFacility", 0))).crop((0, 0, 32, 32))))
            if "spriteFacility" in lift else QIcon(),
            "Research": QIcon(pixmap(g.basebits(int(lab.get("spriteFacility", 0))).crop((0, 0, 32, 32))))
            if "spriteFacility" in lab else QIcon(),
            "Stores": QIcon(pixmap(crop(g.bigob(store_item)))) if store_item else QIcon(),
            "Battle": self._crosshair_icon(),
            "Funding": self._coin_icon(),
        }
        for i in range(self.tabs.count()):
            ic = icons.get(self.tabs.tabText(i))
            if ic is not None:
                self.tabs.setTabIcon(i, ic)
        self.tabs.setIconSize(QSize(24, 24))

    def tr(self, key):
        return self.rs.tr(key) if self.rs else str(key)

    # ================================================================ General tab
    def _build_general_tab(self):
        w = QWidget()
        h = QHBoxLayout(w)
        left = QVBoxLayout()
        row = QHBoxLayout()
        coin = QLabel()
        coin.setPixmap(self._coin_icon().pixmap(24, 24))
        row.addWidget(coin)
        row.addWidget(QLabel("<b>Funds ($)</b>"))
        self.funds = spin(-2_000_000_000, 2_000_000_000)
        self.funds.setSingleStep(100000)
        self.funds.setGroupSeparatorShown(True)
        self.funds.valueChanged.connect(self._funds_changed)
        row.addWidget(self.funds, 1)
        left.addLayout(row)
        left.addWidget(self._build_world_side(), 1)
        self.info = QLabel()
        self.info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.info.setWordWrap(True)
        self.info.setStyleSheet("color: #555")
        left.addWidget(self.info)
        side = QWidget()
        side.setLayout(left)
        side.setMaximumWidth(460)
        h.addWidget(side, 0)
        h.addWidget(self._build_world_map(), 1)
        self.tabs.addTab(w, "World")

    def _globe_icon(self):
        """A round piece of the game's world map, centred on Europe."""
        from PIL import Image, ImageDraw
        from . import geo
        flat = geo.render(geo.load_polygons(self.rs), self.rs.game == "xcom2", 720, 360)
        wide = Image.new("RGB", (1440, 360))
        wide.paste(flat, (0, 0))
        wide.paste(flat, (720, 0))
        c = wide.crop((580, 40, 860, 320)).resize((64, 64)).convert("RGBA")   # 0 deg longitude at x 720
        mask = Image.new("L", (64, 64), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, 63, 63), fill=255)
        c.putalpha(mask)
        return QIcon(pixmap(c))

    @staticmethod
    def _crosshair_icon():
        pm = QPixmap(32, 32)
        pm.fill(QColor(0, 0, 0, 0))
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(220, 30, 30), 3))
        p.drawEllipse(5, 5, 22, 22)
        p.drawLine(16, 1, 16, 31)
        p.drawLine(1, 16, 31, 16)
        p.end()
        return QIcon(pm)

    @staticmethod
    def _coin_icon():
        pm = QPixmap(32, 32)
        pm.fill(QColor(0, 0, 0, 0))
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(150, 110, 0), 2))
        p.setBrush(QColor(250, 200, 40))
        p.drawEllipse(2, 2, 28, 28)
        f = p.font()
        f.setBold(True)
        f.setPixelSize(20)
        p.setFont(f)
        p.setPen(QColor(120, 80, 0))
        p.drawText(pm.rect(), Qt.AlignCenter, "$")
        p.end()
        return QIcon(pm)

    def populate_general(self):
        s, rs = self.save, self.rs
        self.funds.setValue(s.funds)
        t = s.header.get("time", {})
        loaded = ", ".join(m.id for m in rs.loaded)
        missing = ", ".join(rs.missing) or "none"
        self.info.setText(
            f"<b>{s.header.get('name')}</b> - {GAME_LABELS[s.game]}<br>"
            f"Date: {t.get('day')}/{t.get('month')}/{t.get('year')}, difficulty {s.state.get('difficulty')}<br>"
            f"Bases: {len(s.bases)}, soldiers: {sum(1 for _ in ops.all_soldiers(s))}, "
            f"researched topics: {len(ops.discovered(s))}<br><br>"
            f"<b>Mods loaded:</b> {loaded}<br><b>Mods missing:</b> {missing}")

    def _funds_changed(self, v):
        if self.save and not self._loading:
            self.save.funds = v
            self.touch()
            self._funding_summary()

    # ================================================================ Soldiers tab
    def _build_soldier_tab(self):
        w = QWidget()
        h = QHBoxLayout(w)

        left = QVBoxLayout()
        self.sol_base = QComboBox()
        self.sol_base.currentIndexChanged.connect(self.populate_soldier_list)
        left.addWidget(self.sol_base)
        self.sol_list = QListWidget()
        self.sol_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.sol_list.setToolTip("Ctrl- or Shift-click to select several soldiers for Paste and Set to max")
        self.sol_list.currentRowChanged.connect(self.show_soldier)
        left.addWidget(self.sol_list)
        self.quarters_lbl = QLabel()
        self.quarters_lbl.setWordWrap(True)
        left.addWidget(self.quarters_lbl)
        b = QPushButton(std_icon("SP_FileDialogNewFolder"), "Recruit new soldier")
        b.setToolTip("Random stats within the recruit range, as the game hires them")
        b.clicked.connect(self._recruit)
        left.addWidget(b)
        mem = QGroupBox("Memorial (killed soldiers)")
        ml = QVBoxLayout(mem)
        self.mem_list = QListWidget()
        self.mem_list.setMaximumHeight(140)
        ml.addWidget(self.mem_list)
        mb = QPushButton(std_icon("SP_BrowserReload"), "Bring back to the selected base")
        mb.setToolTip("Removes the soldier from the memorial; needs room in living quarters")
        mb.clicked.connect(self._unbury)
        ml.addWidget(mb)
        left.addWidget(mem)
        h.addLayout(left, 2)

        mid = QVBoxLayout()
        self.inv_img = QLabel()
        self.inv_img.setStyleSheet("background: black")
        self.inv_img.setAlignment(Qt.AlignCenter)
        self.inv_img.setMinimumHeight(360)
        mid.addWidget(self.inv_img)
        self.rank_info = QLabel()
        self.rank_info.setWordWrap(True)
        mid.addWidget(self.rank_info)
        sub = QTabWidget()
        sub.addTab(self._build_equipment_box(), "Equipment")
        sub.addTab(self._build_growth_box(), "Natural growth")
        mid.addWidget(sub)
        h.addLayout(mid, 5)

        right = QVBoxLayout()
        form = QFormLayout()
        self.s_name = QLineEdit()
        self.s_name.editingFinished.connect(lambda: self._set_soldier("name", self.s_name.text()))
        form.addRow("Name", self.s_name)
        self.s_rank = QComboBox()
        self.s_rank.currentIndexChanged.connect(lambda i: self._set_soldier("rank", i) if i >= 0 else None)
        form.addRow("Rank", self.s_rank)
        self.s_armor = QComboBox()
        self.s_armor.currentIndexChanged.connect(
            lambda i: self._set_soldier("armor", self.s_armor.itemData(i)) if i >= 0 else None)
        form.addRow("Armor", self.s_armor)
        self.s_gender = QComboBox()
        self.s_gender.addItems(GENDERS)
        self.s_gender.currentIndexChanged.connect(lambda i: self._set_soldier("gender", i) if i >= 0 else None)
        form.addRow("Sex", self.s_gender)
        self.s_look = QComboBox()
        self.s_look.addItems(["Look 1", "Look 2", "Look 3", "Look 4"])
        self.s_look.currentIndexChanged.connect(lambda i: self._set_soldier("look", i) if i >= 0 else None)
        form.addRow("Look", self.s_look)
        self.s_missions, self.s_kills, self.s_wound = spin(0, 10000), spin(0, 10000), spin(0, 1000)
        self.s_missions.valueChanged.connect(lambda v: self._set_soldier("missions", v))
        self.s_kills.valueChanged.connect(lambda v: self._set_soldier("kills", v))
        self.s_wound.valueChanged.connect(self._set_wound)
        form.addRow("Missions", self.s_missions)
        form.addRow("Kills", self.s_kills)
        form.addRow("Days wounded", self.s_wound)
        self.s_psi = QCheckBox("In psi training")
        self.s_psi.toggled.connect(lambda v: self._set_soldier("psiTraining", v))
        form.addRow("", self.s_psi)
        right.addLayout(form)

        self.mode = QComboBox()
        self.mode.addItems(["Capped: stay within game limits", "Free: no limits (warn only)"])
        self.mode.currentIndexChanged.connect(lambda _: self.show_soldier(self.sol_list.currentRow()))
        right.addWidget(self.mode)

        grid = QGridLayout()
        grid.addWidget(QLabel("<b>Stat</b>"), 0, 0)
        grid.addWidget(QLabel("<b>Value</b>"), 0, 1)
        grid.addWidget(QLabel("<b>Recruit / cap</b>"), 0, 2)
        self.stat_spins, self.stat_lims, self.stat_warn = {}, {}, {}
        for r, s in enumerate(STATS, start=1):
            lbl = QLabel(s)
            grid.addWidget(lbl, r, 0)
            sp = spin(-100, 255)
            lbl.setToolTip(STAT_HELP.get(s, ""))
            sp.setToolTip(STAT_HELP.get(s, ""))
            sp.valueChanged.connect(lambda v, s=s: self._set_stat(s, v))
            self.stat_spins[s] = sp
            grid.addWidget(sp, r, 1)
            self.stat_lims[s] = QLabel()
            grid.addWidget(self.stat_lims[s], r, 2)
            self.stat_warn[s] = QLabel()
            self.stat_warn[s].setStyleSheet("color: #d33")
            grid.addWidget(self.stat_warn[s], r, 3)
        right.addLayout(grid)
        b = QPushButton(std_icon("SP_DialogResetButton"), "Clamp all stats to game limits")
        b.clicked.connect(self._clamp_stats)
        right.addWidget(b)
        row = QHBoxLayout()
        b = QPushButton(std_icon("SP_DialogApplyButton"), "Heal all wounded soldiers")
        b.setToolTip("Sets the sick-bay days of every wounded soldier to 0. In a battle save it also closes "
                     "the fatal wounds of X-COM soldiers and gives back their lost health.")
        b.clicked.connect(self._heal_all)
        right.addWidget(b)
        b = QPushButton(std_icon("SP_ArrowUp"), "Set stats to game max")
        b.setToolTip("Every stat of the selected soldiers goes to the cap of the rules (statCaps). "
                     "Psi skill too, which makes them psi-trained.")
        b.clicked.connect(self._max_stats)
        row.addWidget(b)
        b = QPushButton(std_icon("SP_FileDialogDetailedView"), "Copy stats")
        b.setToolTip("Remember this soldier's stats (until the editor closes)")
        b.clicked.connect(self._copy_stats)
        row.addWidget(b)
        self.paste_stats_btn = QPushButton(std_icon("SP_DialogSaveButton"), "Paste stats")
        self.paste_stats_btn.setToolTip("Give the copied stats to the selected soldiers")
        self.paste_stats_btn.setEnabled(False)
        self.paste_stats_btn.clicked.connect(self._paste_stats)
        row.addWidget(self.paste_stats_btn)
        right.addLayout(row)
        right.addStretch()
        h.addLayout(right, 3)
        self.tabs.addTab(w, "Soldiers")

    # ---------------------------------------------------------------- equipment
    def _build_equipment_box(self):
        box = QWidget()
        v = QVBoxLayout(box)
        self.eq_table = QTableWidget(0, 4)
        self.eq_table.setHorizontalHeaderLabels(["Item", "Slot", "Column", "Row"])
        setup_table(self.eq_table)
        self.eq_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.eq_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        v.addWidget(self.eq_table)
        row = QHBoxLayout()
        self.eq_item = QComboBox()
        self.eq_item.setEditable(True)
        self.eq_item.setInsertPolicy(QComboBox.NoInsert)
        self.eq_item.completer().setFilterMode(Qt.MatchContains)
        self.eq_slot = QComboBox()
        b = QPushButton(std_icon("SP_DialogYesButton"), "Add")
        b.clicked.connect(self._eq_add)
        b2 = QPushButton(std_icon("SP_DialogNoButton"), "Remove selected")
        b2.clicked.connect(self._eq_remove)
        b3 = QPushButton(std_icon("SP_TrashIcon"), "Clear")
        b3.clicked.connect(self._eq_clear)
        for wdg in (self.eq_item, self.eq_slot, b, b2, b3):
            row.addWidget(wdg, 2 if wdg is self.eq_item else 0)
        v.addLayout(row)
        row = QHBoxLayout()
        b = QPushButton(std_icon("SP_FileDialogDetailedView"), "Copy loadout")
        b.setToolTip("Remember this soldier's loadout (until the editor closes)")
        b.clicked.connect(self._copy_loadout)
        row.addWidget(b)
        self.paste_eq_btn = QPushButton(std_icon("SP_DialogSaveButton"), "Paste loadout to selected soldiers")
        self.paste_eq_btn.setToolTip("Replaces the loadout of every soldier selected in the list "
                                     "(Ctrl- or Shift-click for several)")
        self.paste_eq_btn.setEnabled(False)
        self.paste_eq_btn.clicked.connect(self._paste_loadout)
        row.addWidget(self.paste_eq_btn)
        row.addStretch()
        v.addLayout(row)
        self.eq_msg = QLabel()
        self.eq_msg.setWordWrap(True)
        v.addWidget(self.eq_msg)
        self.eq_cargo = QCheckBox("Also put the item and its ammunition on the soldier's craft "
                                  "(taken from the base stores when available)")
        self.eq_cargo.setChecked(True)
        v.addWidget(self.eq_cargo)
        hint = QLabel("This is the soldier's saved loadout. When a mission starts the game hands out only "
                      "items that are on the soldier's craft, and it rewrites the loadout from what the "
                      "soldier really carries; so an item that is not on the craft disappears from the "
                      "loadout. Items go to the first free place in the chosen slot.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: gray")
        v.addWidget(hint)
        return box

    def _populate_equipment(self, s):
        if self.eq_item.property("rs") != id(self.rs):
            self.eq_item.clear()
            for t in BO.equippable_items(self.rs):
                img = self.gfx.bigob(t)
                ic = QIcon(pixmap(img.crop(img.getbbox()))) if img is not None and img.getbbox() else QIcon()
                self.eq_item.addItem(ic, self.tr(t), t)
            self.eq_slot.clear()
            for sid, slot in self.rs.rules["invs"].items():
                if int(slot.get("type", 0)) != 2:
                    self.eq_slot.addItem(self.tr(sid), sid)
            self.eq_item.setProperty("rs", id(self.rs))
        lay = s.get("equipmentLayout") or []
        fill_table(self.eq_table, [(r, [self.tr(e.get("itemType")), self.tr(e.get("slot")),
                                        (str(e.get("slotX", 0)), int(e.get("slotX", 0))),
                                        (str(e.get("slotY", 0)), int(e.get("slotY", 0)))])
                                   for r, e in enumerate(lay)])
        for r in range(self.eq_table.rowCount()):
            img = self.gfx.bigob(lay[row_key(self.eq_table, r)].get("itemType"))
            if img is not None and img.getbbox():
                self.eq_table.item(r, 0).setIcon(QIcon(pixmap(img.crop(img.getbbox()))))
        problems = BO.check_layout(self.rs, lay)
        self.eq_msg.setText("<span style='color:#d33'>" + "<br>".join(problems) + "</span>" if problems else "")

    def _eq_add(self):
        s = self.current_soldier()
        t, slot = self.eq_item.currentData(), self.eq_slot.currentData()
        if s is None or t is None or slot is None:
            return
        lay = s.get("equipmentLayout")
        if lay is None:
            s["equipmentLayout"] = lay = []
        pos = BO.free_position(self.rs, lay, slot, t)
        if pos is None:
            self.eq_msg.setText(f"<span style='color:#d33'>No room for {self.tr(t)} in {self.tr(slot)}.</span>")
            return
        e = {"itemType": t, "slot": slot, "slotX": pos[0], "slotY": pos[1]}
        ammo = self.rs.get("items", t).get("compatibleAmmo") or []
        if ammo:
            e["ammoItem"] = ammo[0]
        lay.append(e)
        note = ""
        if self.eq_cargo.isChecked():
            base, craft = BO.soldier_base_and_craft(self.save, s)
            if craft is None:
                note = (" The soldier is not assigned to a craft, so the game will not hand it out "
                        "(except in a base defence, from the base stores).")
            else:
                parts = []
                for t2 in [t] + ([e["ammoItem"]] if e.get("ammoItem") else []):
                    took, made = BO.load_onto_craft(base, craft, t2, 1)
                    parts.append(f"{self.tr(t2)} ({'from the stores' if took else 'new'})")
                note = f" Loaded on {self.tr(craft.get('type'))}-{craft.get('id')}: " + ", ".join(parts) + "."
        self.touch()
        self._refresh_soldier_view(s)
        self.statusBar().showMessage(f"{self.tr(t)} added to the loadout." + note, 15000)

    def _eq_remove(self):
        s = self.current_soldier()
        rows = sorted(selected_keys(self.eq_table), reverse=True)
        if s is None or not rows:
            return
        for r in rows:
            del s["equipmentLayout"][r]
        self.touch()
        self._refresh_soldier_view(s)

    def _eq_clear(self):
        s = self.current_soldier()
        if s is not None and s.get("equipmentLayout"):
            s["equipmentLayout"] = []
            self.touch()
            self._refresh_soldier_view(s)

    # ---------------------------------------------------------------- recruiting
    def _recruit_base(self):
        idx = self.sol_base.currentData()
        if idx in (None, -1):
            cur = self.sol_list.currentRow()
            if 0 <= cur < len(self._sol_entries):
                return self._sol_entries[cur][0]
            return self.save.bases[0] if self.save.bases else None
        return self.save.bases[idx]

    def _update_quarters(self):
        b = self._recruit_base()
        if b is None:
            return
        used, cap = BO.quarters(self.rs, b)
        self.quarters_lbl.setText(f"Living quarters in {b.get('name')}: {used}/{cap} "
                                  f"(soldiers, scientists and engineers, including those in transit)")

    def _unbury(self):
        it = self.mem_list.currentItem()
        if it is None:
            return
        dead = self.save.state.get("deadSoldiers") or []
        d = next((x for x in dead if x.get("id") == it.data(Qt.UserRole)), None)
        b = self._recruit_base()
        if d is None or b is None:
            return
        from .battle import units
        if any(u.get("id") == d.get("id") for u in units(self.save)):
            QMessageBox.information(self, "In the current battle",
                                    f"{d.get('name')} died in the battle in this save. Use Resurrect on the "
                                    "Battle tab instead, so the unit is also back on the map.")
            return
        problem = BO.can_add_soldier(self.rs, b)
        if problem:
            QMessageBox.warning(self, "No room", f"{b.get('name')}: {problem}")
            return
        dead.remove(d)
        d.pop("death", None)
        d.pop("craft", None)
        if b.get("soldiers") is None:
            b["soldiers"] = []
        b["soldiers"].append(d)
        self.touch()
        self.populate_soldier_list()
        for r, (_, x) in enumerate(self._sol_entries):
            if x is d:
                self.sol_list.setCurrentRow(r)
        self.statusBar().showMessage(f"{d.get('name')} is back at {b.get('name')}.", 8000)

    def _recruit(self):
        b = self._recruit_base()
        if b is None:
            return
        problem = BO.can_add_soldier(self.rs, b)
        if problem:
            QMessageBox.warning(self, "No room", f"{b.get('name')}: {problem}")
            return
        s = BO.new_soldier(self.save, self.rs, b, self.rng)
        self.touch()
        self.populate_soldier_list()
        for r, (_, x) in enumerate(self._sol_entries):
            if x is s:
                self.sol_list.setCurrentRow(r)
        self.statusBar().showMessage(f"Recruited {s['name']} at {b.get('name')}.", 8000)

    def _build_growth_box(self):
        box = QGroupBox("Natural growth (OpenXcom rules)")
        g = QGridLayout(box)
        g.addWidget(QLabel("Experience per mission:"), 0, 0, 1, 4)
        self.exp_combo = {}
        for i, s in enumerate(EXP_STATS):
            c = QComboBox()
            for k, v in EXP_LEVELS.items():
                c.addItem(f"{k} ({v})", v)
            c.setCurrentIndex(3 if s in ("firing", "reactions") else 0)
            c.setToolTip({
                "firing": "Earned in battle for each shot that hits an enemy",
                "reactions": "Earned for reaction fire that hits an enemy",
                "throwing": "Earned for each thrown item (grenades) that hits",
                "melee": "Earned for each melee attack that hits (stun rod, knife, thermal tazer...)",
                "bravery": "Earned by resisting panic and being under fire",
                "psiSkill": "Earned by psi attacks (mind control, panic) that succeed",
                "psiStrength": "Earned by resisting enemy psi attacks",
            }.get(s, ""))
            self.exp_combo[s] = c
            g.addWidget(QLabel(s), 1 + i // 4 * 2, i % 4)
            g.addWidget(c, 2 + i // 4 * 2, i % 4)
        self.n_missions = spin(1, 100)
        self.n_missions.setValue(1)
        self.avg = QCheckBox("Average rolls (no randomness)")
        self.count_missions = QCheckBox("Add to mission count")
        self.count_missions.setChecked(True)
        self.kills_per = spin(0, 20)
        self.kills_per.setValue(1)
        self.kills_per.setToolTip("Average kills per mission; with random rolls each mission scores 0 to twice this")
        b = QPushButton(std_icon("SP_MediaPlay"), "Simulate missions")
        b.clicked.connect(self._simulate)
        row = QHBoxLayout()
        row.addWidget(QLabel("Missions:"))
        row.addWidget(self.n_missions)
        row.addWidget(self.avg)
        row.addWidget(self.count_missions)
        row.addWidget(QLabel("Kills/mission:"))
        row.addWidget(self.kills_per)
        row.addWidget(b)
        g.addLayout(row, 5, 0, 1, 4)
        self.n_months = spin(1, 60)
        self.psi_str = QCheckBox("Psi strength can improve (game option)")
        b2 = QPushButton(std_icon("SP_MediaSeekForward"), "Train psi (months)")
        b2.clicked.connect(self._train_psi)
        row2 = QHBoxLayout()
        row2.addWidget(QLabel("Months:"))
        row2.addWidget(self.n_months)
        row2.addWidget(self.psi_str)
        row2.addWidget(b2)
        g.addLayout(row2, 6, 0, 1, 4)
        return box

    def _soldier_entries(self):
        idx = self.sol_base.currentData()
        out = []
        for bi, b in enumerate(self.save.bases):
            if idx in (None, -1, bi):
                out += [(b, s) for s in b.get("soldiers") or []]
        return out

    def populate_soldier_list(self):
        if not self.save:
            return
        self._sol_entries = self._soldier_entries()
        self.sol_list.blockSignals(True)
        self.sol_list.clear()
        lim = self.rs.stat_limits()
        for b, s in self._sol_entries:
            it = QListWidgetItem(str(s.get("name")))
            it.setIcon(QIcon(pixmap(self.gfx.rank_icon(int(s.get("rank", 0) or 0)))))
            if ops.stat_warnings(s, lim):
                it.setForeground(WARN)
                it.setToolTip("Some stats are outside the game limits")
            self._mark_wound(it, s)
            self.sol_list.addItem(it)
        self.sol_list.blockSignals(False)
        # combos that depend on the ruleset
        self.s_rank.blockSignals(True)
        self.s_rank.clear()
        for r, n in enumerate(RANK_NAMES):
            self.s_rank.addItem(QIcon(pixmap(self.gfx.rank_icon(r))), n)
        self.s_rank.blockSignals(False)
        self.s_armor.blockSignals(True)
        self.s_armor.clear()
        for a in sorted(self.rs.rules["armors"], key=self.tr):
            if self.rs.get("armors", a).get("spriteInv"):     # only armors soldiers can wear
                self.s_armor.addItem(self.tr(a), a)
        self.s_armor.blockSignals(False)
        self.mem_list.clear()
        for d in self.save.state.get("deadSoldiers") or []:
            death = d.get("death") or {}
            t = death.get("time") or {}
            when = f" ({t.get('day')}/{t.get('month')}/{t.get('year')})" if t else ""
            it = QListWidgetItem(f"{d.get('name')}{when}")
            it.setIcon(QIcon(pixmap(self.gfx.rank_icon(int(d.get("rank", 0) or 0)))))
            it.setData(Qt.UserRole, d.get("id"))
            self.mem_list.addItem(it)
        if self._sol_entries:
            self.sol_list.setCurrentRow(0)
        self.show_soldier(self.sol_list.currentRow())

    def current_soldier(self):
        r = self.sol_list.currentRow()
        if not self.save or r < 0 or r >= len(self._sol_entries):
            return None
        return self._sol_entries[r][1]

    def show_soldier(self, row):
        s = self.current_soldier()
        if s is None:
            self.inv_img.clear()
            return
        was = self._loading
        self._loading = True
        try:
            self.s_name.setText(str(s.get("name", "")))
            self.s_rank.setCurrentIndex(int(s.get("rank", 0) or 0))
            i = self.s_armor.findData(s.get("armor"))
            if i < 0:
                self.s_armor.addItem(str(s.get("armor")), s.get("armor"))
                i = self.s_armor.count() - 1
            self.s_armor.setCurrentIndex(i)
            self.s_missions.setValue(int(s.get("missions", 0) or 0))
            self.s_kills.setValue(int(s.get("kills", 0) or 0))
            self.s_wound.setValue(ops.wound_days(s))
            self.s_psi.setChecked(bool(s.get("psiTraining", False)))
            self.s_gender.setCurrentIndex(int(s.get("gender", 0) or 0))
            self.s_look.setCurrentIndex(min(3, int(s.get("look", 0) or 0)))
            capped = self.mode.currentIndex() == 0
            lim = self.rs.stat_limits(s.get("type", "STR_SOLDIER"))
            cur = s.get("currentStats", {})
            for st in STATS:
                mn, mx, cap = lim[st]
                v = int(cur.get(st, 0))
                sp = self.stat_spins[st]
                if capped:
                    sp.setRange(min(v, 0 if st == "psiSkill" else mn), max(v, cap))
                else:
                    sp.setRange(-100, 255)
                sp.setValue(v)
                self.stat_lims[st].setText(f"{mn}–{mx} / {cap}")
            self._refresh_soldier_view(s)
        finally:
            self._loading = was

    def _refresh_soldier_view(self, s):
        warns = ops.stat_warnings(s, self.rs.stat_limits(s.get("type", "STR_SOLDIER")))
        for st in STATS:
            self.stat_warn[st].setText(warns.get(st, ""))
        self.inv_img.setPixmap(pixmap(self.gfx.inventory_crop(s), 3))
        self._populate_equipment(s)
        total = sum(1 for _ in ops.all_soldiers(self.save))
        slots = rank_slots(total)
        counts = {r: sum(1 for _, x in ops.all_soldiers(self.save) if int(x.get("rank", 0) or 0) == r)
                  for r in range(6)}
        parts = [f"{RANK_NAMES[r]}: {counts[r]}/{slots[r]}" for r in (2, 3, 4, 5)]
        over = [RANK_NAMES[r] for r in (2, 3, 4, 5) if counts[r] > slots[r]]
        txt = f"Ranks the game allows with {total} soldiers - " + ", ".join(parts)
        if over:
            txt += f"  <span style='color:#d33'>(more {', '.join(over)}s than the game would promote)</span>"
        self.rank_info.setText(txt)
        self._update_quarters()

    def _mark_wound(self, it, s):
        d = ops.wound_days(s)
        name = str(s.get("name"))
        it.setText(f"{name}   (wounded, {d} days)" if d else name)
        if d:
            it.setBackground(QColor(200, 60, 60, 70))
            tip = it.toolTip()
            it.setToolTip((tip + "\n" if tip else "") + f"Wounded: {d} days in sick bay")
        else:
            it.setBackground(QBrush())

    def _set_wound(self, v):
        s = self.current_soldier()
        if s is None or self._loading:
            return
        ops.set_wound_days(s, v)
        self.touch()
        it = self.sol_list.item(self.sol_list.currentRow())
        if it:
            self._mark_wound(it, s)

    def _heal_all(self):
        if not self.save:
            return
        n = ops.heal_all(s for _, s in self._soldier_entries())
        if self.save.state.get("battleGame"):
            from . import battle as B
            n += B.heal_soldier_wounds(self.rs, self.save)
            self.populate_battle()
        if n:
            self.touch()
        self.populate_soldier_list_keep()
        self.statusBar().showMessage(f"Healed {n} wound(s)", 5000)

    def _set_soldier(self, key, value):
        s = self.current_soldier()
        if s is None or self._loading:
            return
        s[key] = value
        self.touch()
        if key in ("rank", "armor", "name", "gender", "look"):
            row = self.sol_list.currentRow()
            it = self.sol_list.item(row)
            it.setText(str(s.get("name")))
            self._mark_wound(it, s)
            it.setIcon(QIcon(pixmap(self.gfx.rank_icon(int(s.get("rank", 0) or 0)))))
            self._refresh_soldier_view(s)

    def _set_stat(self, stat, value):
        s = self.current_soldier()
        if s is None or self._loading:
            return
        s["currentStats"][stat] = value
        self.touch()
        self._refresh_soldier_view(s)

    def _clamp_stats(self):
        s = self.current_soldier()
        if s is None:
            return
        lim = self.rs.stat_limits(s.get("type", "STR_SOLDIER"))
        for st in STATS:
            mn, _, cap = lim[st]
            v = int(s["currentStats"].get(st, 0))
            s["currentStats"][st] = max(min(v, cap), mn if st != "psiSkill" else min(v, 0))
        self.touch()
        self.show_soldier(self.sol_list.currentRow())

    # ---------------------------------------------------------------- copy / paste / max
    def selected_soldiers(self):
        rows = sorted({i.row() for i in self.sol_list.selectedIndexes()})
        out = [self._sol_entries[r][1] for r in rows if 0 <= r < len(self._sol_entries)]
        if not out and self.current_soldier() is not None:
            out = [self.current_soldier()]
        return out

    def _max_stats(self):
        sel = self.selected_soldiers()
        for s in sel:
            lim = self.rs.stat_limits(s.get("type", "STR_SOLDIER"))
            for st in STATS:
                if lim[st][2] > 0:
                    s["currentStats"][st] = lim[st][2]
        if sel:
            self.touch()
            self.populate_soldier_list_keep()
            self.statusBar().showMessage(f"Stats set to the game max for {len(sel)} soldier(s).", 8000)

    def _copy_stats(self):
        s = self.current_soldier()
        if s is None:
            return
        self._clip_stats = (str(s.get("name")), {k: int(v) for k, v in (s.get("currentStats") or {}).items()})
        self.paste_stats_btn.setEnabled(True)
        self.paste_stats_btn.setText(f"Paste stats of {self._clip_stats[0]}")
        self.statusBar().showMessage(f"Stats of {self._clip_stats[0]} copied.", 6000)

    def _paste_stats(self):
        clip = getattr(self, "_clip_stats", None)
        sel = self.selected_soldiers()
        if not clip or not sel:
            return
        for s in sel:
            s["currentStats"].update(clip[1])
        self.touch()
        self.populate_soldier_list_keep()
        self.statusBar().showMessage(f"Stats of {clip[0]} pasted to {len(sel)} soldier(s).", 8000)

    def _copy_loadout(self):
        s = self.current_soldier()
        if s is None:
            return
        lay = [dict(e) for e in s.get("equipmentLayout") or []]
        self._clip_eq = (str(s.get("name")), lay)
        self.paste_eq_btn.setEnabled(True)
        self.paste_eq_btn.setText(f"Paste loadout of {self._clip_eq[0]} to selected soldiers")
        self.statusBar().showMessage(f"Loadout of {self._clip_eq[0]} copied ({len(lay)} item(s)).", 6000)

    def _paste_loadout(self):
        clip = getattr(self, "_clip_eq", None)
        sel = self.selected_soldiers()
        if not clip or not sel:
            return
        no_craft = loaded = 0
        for s in sel:
            s["equipmentLayout"] = [dict(e) for e in clip[1]]
            if not self.eq_cargo.isChecked():
                continue
            base, craft = BO.soldier_base_and_craft(self.save, s)
            if craft is None:
                no_craft += 1
                continue
            for e in clip[1]:
                for t in [e.get("itemType")] + ([e["ammoItem"]] if e.get("ammoItem") else []):
                    if t:
                        BO.load_onto_craft(base, craft, t, 1)
                        loaded += 1
        self.touch()
        self.populate_soldier_list_keep()
        note = f" {loaded} item(s) put on their crafts." if self.eq_cargo.isChecked() else ""
        if no_craft:
            note += f" {no_craft} soldier(s) have no craft, so the game will not hand the items out."
        self.statusBar().showMessage(f"Loadout of {clip[0]} pasted to {len(sel)} soldier(s).{note}", 15000)

    def _simulate(self):
        s = self.current_soldier()
        if s is None:
            return
        rule = self.rs.soldier_rule(s.get("type", "STR_SOLDIER"))
        caps = {k: int(v) for k, v in rule.get("statCaps", {}).items()}
        stats = s["currentStats"]
        before = {k: int(stats.get(k, 0)) for k in STATS}
        work = dict(before)
        exp = {k: c.currentData() for k, c in self.exp_combo.items()}
        trained = False
        for _ in range(self.n_missions.value()):
            trained |= simulate_mission(work, caps, exp, self.rng, self.avg.isChecked())
        for k in STATS:
            stats[k] = work[k]
        if trained and int(s.get("rank", 0) or 0) == 0:
            s["rank"] = 1
        if self.count_missions.isChecked():
            s["missions"] = int(s.get("missions", 0) or 0) + self.n_missions.value()
        k = self.kills_per.value()
        kills = k * self.n_missions.value() if self.avg.isChecked() else \
            sum(self.rng.randint(0, 2 * k) for _ in range(self.n_missions.value()))
        s["kills"] = int(s.get("kills", 0) or 0) + kills
        self.statusBar().showMessage(f"+{kills} kills", 8000)
        self.touch()
        self._report_growth(before, stats)
        self.populate_soldier_list_keep()

    def _train_psi(self):
        s = self.current_soldier()
        if s is None:
            return
        rule = self.rs.soldier_rule(s.get("type", "STR_SOLDIER"))
        stats = s["currentStats"]
        before = {k: int(stats.get(k, 0)) for k in STATS}
        work = dict(before)
        for _ in range(self.n_months.value()):
            train_psi_month(work, rule, self.rng, self.psi_str.isChecked(), self.avg.isChecked())
        for k in STATS:
            stats[k] = work[k]
        self.touch()
        self._report_growth(before, stats)
        self.populate_soldier_list_keep()

    def _report_growth(self, before, after):
        diff = [f"{k} {before[k]}→{after[k]}" for k in STATS if int(after[k]) != before[k]]
        self.statusBar().showMessage("Growth: " + (", ".join(diff) or "no change (stats at cap?)"), 15000)

    def populate_soldier_list_keep(self):
        row = self.sol_list.currentRow()
        rows = sorted({i.row() for i in self.sol_list.selectedIndexes()})
        self._loading = True
        self.populate_soldier_list()
        self._loading = False
        self.sol_list.setCurrentRow(row)
        for r in rows:
            if r != row and 0 <= r < self.sol_list.count():
                self.sol_list.item(r).setSelected(True)
        self.show_soldier(row)

    # ================================================================ Crafts tab
    def _build_craft_tab(self):
        w = QWidget()
        h = QHBoxLayout(w)
        left = QVBoxLayout()
        self.craft_base = QComboBox()
        self.craft_base.currentIndexChanged.connect(self.populate_crafts)
        left.addWidget(self.craft_base)
        self.craft_list = QListWidget()
        self.craft_list.setIconSize(self.craft_list.iconSize() * 2)
        self.craft_list.currentRowChanged.connect(self.show_craft)
        left.addWidget(self.craft_list)
        b = QPushButton(std_icon("SP_DialogYesToAllButton"), "Refuel, repair and rearm ALL crafts")
        b.clicked.connect(self._ready_all)
        left.addWidget(b)
        box = QGroupBox("New craft")
        bl = QVBoxLayout(box)
        self.hangar_lbl = QLabel()
        self.hangar_lbl.setWordWrap(True)
        bl.addWidget(self.hangar_lbl)
        row = QHBoxLayout()
        self.new_craft_type = QComboBox()
        nb = QPushButton(std_icon("SP_FileDialogNewFolder"), "Add craft")
        nb.clicked.connect(self._new_craft)
        row.addWidget(self.new_craft_type, 1)
        row.addWidget(nb)
        bl.addLayout(row)
        left.addWidget(box)
        h.addLayout(left, 1)

        right = QVBoxLayout()
        self.craft_img = QLabel()
        self.craft_img.setFixedSize(192, 192)
        right.addWidget(self.craft_img, 0, Qt.AlignHCenter)
        form = QFormLayout()
        self.c_fuel, self.c_damage = spin(0, 100000), spin(0, 100000)
        self.c_fuel.valueChanged.connect(lambda v: self._set_craft("fuel", v))
        self.c_damage.valueChanged.connect(lambda v: self._set_craft("damage", v))
        self.c_fuel_lbl, self.c_dmg_lbl = QLabel(), QLabel()
        for lbl, sp, info in (("Fuel", self.c_fuel, self.c_fuel_lbl), ("Damage", self.c_damage, self.c_dmg_lbl)):
            row = QHBoxLayout()
            row.addWidget(sp)
            row.addWidget(info)
            form.addRow(lbl, row)
        self.c_status = QComboBox()
        self.c_status.currentIndexChanged.connect(
            lambda i: self._set_craft("status", self.c_status.itemData(i)) if i >= 0 else None)
        form.addRow("Status", self.c_status)
        right.addLayout(form)
        right.addWidget(QLabel("Weapons (pick a weapon for each slot)"))
        self.c_return = QCheckBox("Put a removed weapon and its ammunition in the base stores")
        self.c_return.setChecked(True)
        right.addWidget(self.c_return)
        self.c_weapons = QTableWidget(0, 3)
        self.c_weapons.setHorizontalHeaderLabels(["Weapon", "Ammo", "Max"])
        self.c_weapons.setIconSize(QSize(32, 24))
        self.c_weapons.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        right.addWidget(self.c_weapons)
        b2 = QPushButton(std_icon("SP_DialogApplyButton"), "Refuel, repair and rearm this craft")
        b2.clicked.connect(self._ready_one)
        right.addWidget(b2)
        b3 = QPushButton(std_icon("SP_TrashIcon"), "Delete this craft (crew, vehicles and cargo go to the base)")
        b3.clicked.connect(self._delete_craft)
        right.addWidget(b3)
        right.addStretch()
        h.addLayout(right, 2)
        self.tabs.addTab(w, "Crafts")

    def populate_crafts(self):
        if not self.save:
            return
        bi = self.craft_base.currentData() or 0
        self._crafts = self.save.bases[bi].get("crafts") or [] if self.save.bases else []
        self.craft_list.blockSignals(True)
        self.craft_list.clear()
        for c in self._crafts:
            lim = ops.craft_limits(self.rs, c)
            it = QListWidgetItem(f"{self.tr(c.get('type'))}-{c.get('id')}   "
                                 f"fuel {c.get('fuel')}/{lim['fuel']}, damage {c.get('damage', 0)}")
            it.setIcon(QIcon(pixmap(self.gfx.craft_icon(c.get("type")))))
            self.craft_list.addItem(it)
        self.craft_list.blockSignals(False)
        base = self.save.bases[bi] if self.save.bases else None
        if base is not None:
            used, cap = BO.hangars(self.rs, base)
            self.hangar_lbl.setText(f"Hangars in {base.get('name')}: {used}/{cap} used "
                                    f"(including crafts in transit or being built)")
        if self.new_craft_type.property("rs") != id(self.rs):
            self.new_craft_type.clear()
            for t in sorted(self.rs.rules["crafts"], key=self.tr):
                self.new_craft_type.addItem(QIcon(pixmap(self.gfx.craft_icon(t))), self.tr(t), t)
            self.new_craft_type.setProperty("rs", id(self.rs))
        if self._crafts:
            self.craft_list.setCurrentRow(0)
        self.show_craft(self.craft_list.currentRow())

    def current_craft(self):
        r = self.craft_list.currentRow()
        return self._crafts[r] if 0 <= r < len(getattr(self, "_crafts", [])) else None

    def show_craft(self, _row):
        c = self.current_craft()
        if c is None:
            return
        was = self._loading
        self._loading = True
        try:
            lim = ops.craft_limits(self.rs, c)
            self.craft_img.setPixmap(pixmap(self.gfx.hangar_view(c.get("type")), 3))
            self.c_fuel.setRange(0, max(lim["fuel"], int(c.get("fuel", 0))))
            self.c_fuel.setValue(int(c.get("fuel", 0)))
            self.c_fuel_lbl.setText(f"max {lim['fuel']}")
            self.c_damage.setRange(0, max(lim["damage"] - 1, int(c.get("damage", 0) or 0), 0))
            self.c_damage.setValue(int(c.get("damage", 0) or 0))
            self.c_dmg_lbl.setText(f"destroyed at {lim['damage']}")
            self.c_status.clear()
            statuses = CRAFT_STATUSES + ([c.get("status")] if c.get("status") not in CRAFT_STATUSES else [])
            for st in statuses:
                self.c_status.addItem(self.tr(st), st)
            self.c_status.setCurrentIndex(statuses.index(c.get("status")))
            self._show_weapons(c)
        finally:
            self._loading = was

    def _show_weapons(self, c):
        slots = int(self.rs.get("crafts", c.get("type")).get("weapons", 0) or 0)
        ws = c.get("weapons")
        if ws is None:
            c["weapons"] = ws = []
        self.c_weapons.setRowCount(0)          # drop old widgets from the previous craft
        self.c_weapons.setRowCount(max(slots, len(ws)))
        types = sorted(self.rs.rules["craftWeapons"], key=self.tr)
        for r in range(max(slots, len(ws))):
            wpn = ws[r] if r < len(ws) and isinstance(ws[r], dict) else {"type": "0"}
            cur = str(wpn.get("type", "0"))
            combo = QComboBox()
            combo.addItem("(empty)", "0")
            for t in types:
                launcher = self.rs.get("craftWeapons", t).get("launcher")
                img = self.gfx.bigob(launcher) if launcher else None
                ic = QIcon(pixmap(img.crop(img.getbbox()))) if img is not None and img.getbbox() else QIcon()
                combo.addItem(ic, self.tr(t), t)
            if combo.findData(cur) < 0:
                combo.addItem(cur, cur)
            combo.setCurrentIndex(combo.findData(cur))
            combo.currentIndexChanged.connect(lambda _i, r=r, cb=combo: self._set_weapon(r, cb.currentData()))
            self.c_weapons.setCellWidget(r, 0, combo)
            if cur != "0":
                mx = ops.weapon_ammo_max(self.rs, cur)
                sp = spin(0, max(mx, int(wpn.get("ammo", 0) or 0)))
                sp.setValue(int(wpn.get("ammo", 0) or 0))
                sp.valueChanged.connect(lambda v, wpn=wpn: self._set_ammo(wpn, v))
                self.c_weapons.setCellWidget(r, 1, sp)
                self.c_weapons.setItem(r, 2, QTableWidgetItem(str(mx)))
            else:
                self.c_weapons.setItem(r, 1, QTableWidgetItem(""))
                self.c_weapons.setItem(r, 2, QTableWidgetItem(""))

    def _set_weapon(self, slot, wtype):
        c = self.current_craft()
        if c is None or self._loading:
            return
        base = self.save.bases[self.craft_base.currentData() or 0]
        moved = BO.set_craft_weapon(self.rs, base, c, slot, wtype, self.c_return.isChecked())
        self.touch()
        self._show_weapons(c)
        self.populate_stores()
        if moved:
            self.statusBar().showMessage("To the stores: " + ", ".join(
                f"{n}× {self.tr(t)}" for t, n in moved.items()), 8000)

    def _set_craft(self, key, value):
        c = self.current_craft()
        if c is None or self._loading:
            return
        c[key] = value
        self.touch()

    def _set_ammo(self, wpn, v):
        if not self._loading:
            wpn["ammo"] = v
            self.touch()

    def _ready_one(self):
        c = self.current_craft()
        if c:
            ops.ready_craft(self.rs, c)
            self.touch()
            row = self.craft_list.currentRow()
            self.populate_crafts()
            self.craft_list.setCurrentRow(row)

    def _delete_craft(self):
        c = self.current_craft()
        if c is None:
            return
        base = self.save.bases[self.craft_base.currentData() or 0]
        problem = BO.can_delete_craft(c)
        if problem:
            QMessageBox.warning(self, "Cannot delete", problem)
            return
        crew = [s.get("name") for s in BO.soldiers_on_craft(base, c)]
        hwps = [self.tr(v.get("type")) for v in c.get("vehicles") or []]
        msg = f"Delete {self.tr(c.get('type'))}-{c.get('id')}?\n\n"
        msg += ("Soldiers who stay in the base: " + ", ".join(crew) + "\n") if crew else "No soldiers on board.\n"
        msg += ("Tanks moved to the stores: " + ", ".join(hwps) + "\n") if hwps else ""
        msg += "Weapons, ammunition and cargo go to the base stores."
        if QMessageBox.question(self, "Delete craft", msg) != QMessageBox.Yes:
            return
        moved = BO.delete_craft(self.save, self.rs, base, c)
        self.touch()
        self.populate_crafts()
        self.populate_base()
        self.populate_stores()
        self.populate_soldier_list_keep()
        self.statusBar().showMessage("Craft deleted; to the stores: " + (", ".join(
            f"{n}× {self.tr(t)}" for t, n in moved["items"].items()) or "nothing"), 12000)

    def _new_craft(self):
        if not self.save or not self.save.bases:
            return
        base = self.save.bases[self.craft_base.currentData() or 0]
        problem = BO.can_add_craft(self.rs, base)
        if problem:
            QMessageBox.warning(self, "No room", f"{base.get('name')}: {problem}")
            return
        t = self.new_craft_type.currentData()
        c = BO.new_craft(self.save, self.rs, base, t)
        self.touch()
        self.populate_crafts()
        self.craft_list.setCurrentRow(self.craft_list.count() - 1)
        self.statusBar().showMessage(f"{self.tr(t)}-{c['id']} added to {base.get('name')}, "
                                     f"fuelled, unarmed.", 8000)

    def _ready_all(self):
        n = 0
        for b in self.save.bases:
            for c in b.get("crafts") or []:
                ops.ready_craft(self.rs, c)
                n += 1
        self.touch()
        self.populate_crafts()
        self.statusBar().showMessage(f"{n} crafts refuelled, repaired and rearmed.", 8000)

    # ================================================================ Base tab
    def _build_base_tab(self):
        w = QWidget()
        h = QHBoxLayout(w)
        left = QVBoxLayout()
        self.base_combo = QComboBox()
        self.base_combo.currentIndexChanged.connect(self.populate_base)
        left.addWidget(self.base_combo)
        self.base_img = ClickLabel()
        self.base_img.setFixedSize(384, 384)
        self.base_img.setToolTip("Click a facility to select it")
        self.base_img.clicked.connect(self._base_clicked)
        self.base_img.moved.connect(self._base_hover)
        self.base_img.left.connect(lambda: self._base_hover(-1, -1))
        left.addWidget(self.base_img)
        form = QFormLayout()
        self.b_sci, self.b_eng = spin(0, 10000), spin(0, 10000)
        self.b_sci.valueChanged.connect(lambda v: self._set_personnel("scientists", v))
        self.b_eng.valueChanged.connect(lambda v: self._set_personnel("engineers", v))
        self.b_sci_lbl, self.b_eng_lbl = QLabel(), QLabel()
        for label, sp, lbl in (("Scientists (total)", self.b_sci, self.b_sci_lbl),
                               ("Engineers (total)", self.b_eng, self.b_eng_lbl)):
            row = QHBoxLayout()
            row.addWidget(sp)
            row.addWidget(lbl)
            form.addRow(label, row)
        self.b_known = QCheckBox("Known to the aliens")
        self.b_known.setToolTip(
            "The aliens have found this base (retaliationTarget in the save). A known base can be "
            "attacked by an alien base-assault mission. Untick to hide it again; tick to make it a target.")
        self.b_known.toggled.connect(self._set_base_known)
        form.addRow("Aliens", self.b_known)
        left.addLayout(form)
        self.b_cap = QLabel()
        self.b_cap.setTextFormat(Qt.RichText)
        left.addWidget(self.b_cap)
        left.addStretch()
        h.addLayout(left)

        right = QVBoxLayout()
        right.addWidget(QLabel("<b>Facilities</b>"))
        self.fac_table = QTableWidget(0, 4)
        self.fac_table.setHorizontalHeaderLabels(["Facility", "Position", "Days left", "Notes"])
        setup_table(self.fac_table)
        self.fac_table.setIconSize(QSize(32, 32))
        self.fac_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.fac_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        right.addWidget(self.fac_table)
        row = QHBoxLayout()
        for text, fn, icon in (("Finish selected", self._finish_selected, "SP_DialogApplyButton"),
                               ("Finish all in this base", self._finish_base, "SP_DialogYesButton"),
                               ("Finish all in every base", self._finish_everywhere, "SP_DialogYesToAllButton"),
                               ("Dismantle selected", self._dismantle, "SP_TrashIcon")):
            b = QPushButton(std_icon(icon), text)
            b.clicked.connect(fn)
            row.addWidget(b)
        right.addLayout(row)
        build = QGroupBox("Build a facility")
        bl = QHBoxLayout(build)
        self.build_type = QComboBox()
        self.build_type.setIconSize(QSize(32, 32))
        self.build_done = QCheckBox("Finished at once")
        self.build_done.setChecked(True)
        self.build_btn = QPushButton(std_icon("SP_FileDialogNewFolder"), "Place: click the base picture")
        self.build_btn.setCheckable(True)
        self.build_btn.toggled.connect(lambda _on: self._base_hover(-1, -1))
        self.build_btn.setToolTip("Then click the top-left square where the facility should go. "
                                  "It must fit and touch another facility, as in the game.")
        bl.addWidget(self.build_type, 1)
        bl.addWidget(self.build_done)
        bl.addWidget(self.build_btn)
        right.addWidget(build)
        right.addWidget(QLabel("<b>Production</b>"))
        self.prod_table = QTableWidget(0, 4)
        self.prod_table.setHorizontalHeaderLabels(["Item", "Progress (hours)", "Amount", "Engineers"])
        setup_table(self.prod_table)
        self.prod_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.prod_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        right.addWidget(self.prod_table)
        b = QPushButton(std_icon("SP_DialogApplyButton"), "Complete selected orders (delivered at the next game hour)")
        b.clicked.connect(self._finish_prod)
        right.addWidget(b)
        h.addLayout(right, 1)
        self.tabs.addTab(w, "Base")

    def _set_base_known(self, v):
        b = self.current_base()
        if b is None or self._loading:
            return
        if v:
            b["retaliationTarget"] = True
        else:
            b.pop("retaliationTarget", None)      # the game only writes it when true
        self.touch()

    def current_base(self):
        if not self.save or not self.save.bases:
            return None
        return self.save.bases[self.base_combo.currentData() or 0]

    def _facility_icon(self, ftype):
        r = self.rs.get("facilities", ftype)
        key = "spriteFacility" if "spriteFacility" in r else "spriteShape"
        img = self.gfx.basebits(int(r.get(key, 0))) if key in r else None
        return QIcon(pixmap(img.crop((0, 0, 32, 32)))) if img is not None else QIcon()

    def populate_base(self):
        b = self.current_base()
        if b is None:
            return
        was = self._loading
        self._loading = True
        try:
            self._base_pm = self._days_overlay(pixmap(self.gfx.base_view(b), 2), b)
            self.base_img.setPixmap(self._base_pm)
            self._show_personnel(b)
            self.b_known.setChecked(bool(b.get("retaliationTarget", False)))
            facs = b.get("facilities") or []
            self._facs = facs
            parked = BO.hangar_crafts(self.rs, b)
            rows = []
            for r, f in enumerate(facs):
                bt = f.get("buildTime")
                c = parked.get(id(f))
                note = f"{self.tr(c.get('type'))}-{c.get('id')} parked" if c is not None else ""
                rows.append((r, [self.tr(f.get("type")), (f"{f.get('x')},{f.get('y')}", (int(f["y"]), int(f["x"]))),
                                 (str(bt) if bt else "built", int(bt or 0), WARN if bt else None), note]))
            fill_table(self.fac_table, rows)
            for r in range(self.fac_table.rowCount()):
                f = facs[row_key(self.fac_table, r)]
                self.fac_table.item(r, 0).setIcon(self._facility_icon(f.get("type")))
                if f.get("buildTime"):
                    sp = spin(1, 9999)
                    sp.setSuffix(" days")
                    sp.setValue(int(f["buildTime"]))
                    sp.setToolTip("Days until the facility is finished (finish it with the buttons below)")
                    sp.valueChanged.connect(lambda v, f=f: self._set_build_days(f, v))
                    self.fac_table.setCellWidget(r, 2, sp)
                    self.fac_table.item(r, 2).setText("")      # the spin box replaces the text
            if self.build_type.property("rs") != id(self.rs):
                self.build_type.clear()
                for t in BO.buildable_facilities(self.rs):
                    size = int(self.rs.get("facilities", t).get("size", 1))
                    self.build_type.addItem(self._facility_icon(t), f"{self.tr(t)}  ({size}×{size})", t)
                self.build_type.setProperty("rs", id(self.rs))
            prods = b.get("productions") or []
            self._prods = prods
            rows = []
            for r, p in enumerate(prods):
                t = int(self.rs.get("manufacture", p.get("item")).get("time", 0))
                amount = int(p.get("amount", 1) or 1)
                rows.append((r, [self.tr(p.get("item")), (f"{p.get('spent')} / {t * amount}", int(p.get("spent", 0) or 0)),
                                 ("infinite" if p.get("infinite") else str(amount), amount),
                                 (str(p.get("assigned")), int(p.get("assigned", 0) or 0))]))
            fill_table(self.prod_table, rows)
            for r in range(self.prod_table.rowCount()):
                p = prods[row_key(self.prod_table, r)]
                t = int(self.rs.get("manufacture", p.get("item")).get("time", 0))
                total = t * int(p.get("amount", 1) or 1)
                sp = spin(0, 2_000_000_000 if p.get("infinite") else max(total, int(p.get("spent", 0) or 0)))
                sp.setSuffix("" if p.get("infinite") else f" / {total} h")
                sp.setValue(int(p.get("spent", 0) or 0))
                sp.setToolTip(f"Engineer-hours done; each item takes {t} h")
                sp.valueChanged.connect(lambda v, p=p: self._set_progress(p, v))
                self.prod_table.setCellWidget(r, 1, sp)
                self.prod_table.item(r, 1).setText("")
                self.prod_table.setColumnWidth(1, max(self.prod_table.columnWidth(1), 170))
                img = self.gfx.bigob(prods[row_key(self.prod_table, r)].get("item"))
                if img is not None and img.getbbox():
                    self.prod_table.item(r, 0).setIcon(QIcon(pixmap(img.crop(img.getbbox()))))
        finally:
            self._loading = was

    def _show_personnel(self, b):
        was = self._loading
        self._loading = True
        for key, sp, lbl, fn in (("scientists", self.b_sci, self.b_sci_lbl, BO.scientists),
                                 ("engineers", self.b_eng, self.b_eng_lbl, BO.engineers)):
            busy, total = fn(b)
            sp.setMinimum(busy)
            sp.setValue(total)
            lbl.setText(f"{busy} in use, {total - busy} idle")
        self._loading = was
        rows = []
        for name, (used, cap) in (("Living quarters", BO.quarters(self.rs, b)),
                                  ("Hangars", BO.hangars(self.rs, b)),
                                  ("Stores", BO.stores(self.rs, b)),
                                  ("Alien containment", BO.containment(self.rs, b)),
                                  ("Laboratories", BO.labs(self.rs, b)),
                                  ("Workshops", BO.workshops(self.rs, b)),
                                  ("Psi labs", BO.psi_labs(self.rs, b))):
            col = "#d33" if used > cap else "inherit"
            rows.append(f"<tr><td>{name}</td><td align=right style='color:{col}'>{used:g} / {cap}</td></tr>")
        soldiers = BO.soldiers_total(b)
        self.b_cap.setText(f"<table cellspacing=4><tr><th align=left>Capacity</th><th>Used / total</th></tr>"
                           + "".join(rows) + "</table>"
                           f"People: {soldiers} soldiers + {BO.scientists(b)[1]} scientists + "
                           f"{BO.engineers(b)[1]} engineers (in transit included)")

    def _set_personnel(self, key, v):
        b = self.current_base()
        if b is None or self._loading:
            return
        BO.set_total_personnel(b, key, v)
        self.touch()
        self._show_personnel(b)

    def _base_clicked(self, px, py):
        tx, ty = px // 64, py // 64
        b = self.current_base()
        if b is None:
            return
        if self.build_btn.isChecked():
            t = self.build_type.currentData()
            problem = BO.can_place(self.rs, b, t, tx, ty)
            if problem:
                self.statusBar().showMessage(f"Cannot build {self.tr(t)} at {tx},{ty}: {problem}", 10000)
                return
            BO.place_facility(self.rs, b, t, tx, ty, self.build_done.isChecked())
            self.build_btn.setChecked(False)
            self.touch()
            self.populate_base()
            self.populate_stores()
            self.statusBar().showMessage(f"{self.tr(t)} built at {tx},{ty}.", 8000)
            return
        for r, f in enumerate(getattr(self, "_facs", [])):
            size = int(self.rs.get("facilities", f.get("type")).get("size", 1))
            if int(f["x"]) <= tx < int(f["x"]) + size and int(f["y"]) <= ty < int(f["y"]) + size:
                select_key(self.fac_table, r)
                return

    def _days_overlay(self, pm, b):
        """Days left on facilities under construction, in a clear bold font."""
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        f = QFont("Segoe UI")
        f.setBold(True)
        f.setPixelSize(17)
        p.setFont(f)
        for fac in b.get("facilities") or []:
            days = int(fac.get("buildTime", 0) or 0)
            if days <= 0:
                continue
            size = int(self.rs.get("facilities", fac.get("type")).get("size", 1)) * 64
            text = f"{days} day{'s' if days != 1 else ''}" if size > 64 else f"{days}d"
            w = p.fontMetrics().horizontalAdvance(text) + 12
            x = int(fac["x"]) * 64 + (size - w) // 2
            y = int(fac["y"]) * 64 + size - 26
            p.setPen(QPen(QColor(255, 255, 255), 1.5))
            p.setBrush(QColor(200, 0, 0, 235))
            p.drawRoundedRect(x, y, w, 22, 6, 6)
            p.setPen(QColor(255, 255, 255))
            p.drawText(x, y, w, 22, Qt.AlignCenter, text)
        p.end()
        return pm

    def _set_build_days(self, f, v):
        if self._loading:
            return
        f["buildTime"] = int(v)
        self.touch()
        b = self.current_base()
        self._base_pm = self._days_overlay(pixmap(self.gfx.base_view(b), 2), b)
        self.base_img.setPixmap(self._base_pm)

    def _set_progress(self, project, v):
        if not self._loading:
            project["spent"] = int(v)
            self.touch()

    def _base_hover(self, px, py):
        """While placing, a rectangle the size of the facility follows the mouse:
        green where it can be built, red where it cannot."""
        pm = getattr(self, "_base_pm", None)
        if pm is None:
            return
        b = self.current_base()
        if not self.build_btn.isChecked() or px < 0 or b is None:
            self.base_img.setPixmap(pm)
            return
        t = self.build_type.currentData()
        size = int(self.rs.get("facilities", t).get("size", 1))
        tx, ty = px // 64, py // 64
        ok = BO.can_place(self.rs, b, t, tx, ty) is None
        over = QPixmap(pm)
        p = QPainter(over)
        col = QColor(60, 255, 90) if ok else QColor(255, 60, 60)
        fill = QColor(col)
        fill.setAlpha(70)
        p.fillRect(tx * 64, ty * 64, size * 64, size * 64, fill)
        p.setPen(QPen(col, 3))
        p.drawRect(tx * 64 + 1, ty * 64 + 1, size * 64 - 3, size * 64 - 3)
        p.end()
        self.base_img.setPixmap(over)
        self.base_img.setToolTip(f"{self.tr(t)} at {tx},{ty}: " +
                                 ("click to build" if ok else BO.can_place(self.rs, b, t, tx, ty)))

    def _dismantle(self):
        b = self.current_base()
        sel = [self._facs[k] for k in selected_keys(self.fac_table)]
        if b is None or not sel:
            return
        done, refused = [], []
        for f in sel:
            why = BO.facility_in_use(self.rs, b, f)
            if why:
                refused.append(f"{self.tr(f.get('type'))} at {f.get('x')},{f.get('y')}: {why}")
            else:
                BO.remove_facility(b, f)
                done.append(self.tr(f.get("type")))
        if done:
            self.touch()
            self.populate_base()
            self.populate_stores()
        if refused:
            QMessageBox.warning(self, "Cannot dismantle", "\n\n".join(refused))
        if done:
            self.statusBar().showMessage("Dismantled: " + ", ".join(done), 8000)

    def _finish_selected(self):
        keys = selected_keys(self.fac_table)
        for k in keys:
            ops.finish_facility(self._facs[k])
        if keys:
            self.touch()
            self.populate_base()

    def _finish_base(self):
        n = ops.finish_all_construction(self.current_base())
        self.touch()
        self.populate_base()
        self.statusBar().showMessage(f"{n} facilities finished.", 8000)

    def _finish_everywhere(self):
        n = sum(ops.finish_all_construction(b) for b in self.save.bases)
        self.touch()
        self.populate_base()
        self.statusBar().showMessage(f"{n} facilities finished in all bases.", 8000)

    def _finish_prod(self):
        keys = selected_keys(self.prod_table)
        for k in keys:
            ops.finish_production(self.rs, self._prods[k])
        if keys:
            self.touch()
            self.populate_base()

    # ================================================================ Research tab
    def _build_research_tab(self):
        w = QWidget()
        h = QHBoxLayout(w)
        left = QVBoxLayout()
        left.addWidget(QLabel("<b>In progress</b>"))
        self.res_table = QTableWidget(0, 4)
        self.res_table.setHorizontalHeaderLabels(["Topic", "Base", "Progress", "Scientists"])
        setup_table(self.res_table)
        self.res_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.res_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        left.addWidget(self.res_table)
        row = QHBoxLayout()
        for text, fn, icon in (("Complete selected", self._complete_research, "SP_DialogApplyButton"),
                               ("Switch to the topic chosen on the right", self._switch_research, "SP_BrowserReload"),
                               ("Cancel selected", self._cancel_research, "SP_DialogCancelButton")):
            b = QPushButton(std_icon(icon), text)
            b.clicked.connect(fn)
            row.addWidget(b)
        left.addLayout(row)
        hint = QLabel("Complete: the topic is researched and its scientists go back to the idle pool. "
                      "Switch: same scientists, new topic, progress starts over (as in the game). "
                      "Scientists can be changed in the table; they come from the idle pool of the base.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: gray")
        left.addWidget(hint)
        self.res_labs = QLabel()
        self.res_labs.setWordWrap(True)
        left.addWidget(self.res_labs)
        h.addLayout(left, 1)

        right = QVBoxLayout()
        right.addWidget(QLabel("<b>Not yet researched</b>"))
        self.res_filter = QLineEdit()
        self.res_filter.setPlaceholderText("Filter…")
        self.res_filter.textChanged.connect(self._populate_available)
        right.addWidget(self.res_filter)
        self.res_locked = QCheckBox("Also show topics whose prerequisites are missing")
        self.res_locked.toggled.connect(self._populate_available)
        right.addWidget(self.res_locked)
        self.res_avail = QListWidget()
        self.res_avail.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.res_avail.setSortingEnabled(True)
        right.addWidget(self.res_avail)
        b2 = QPushButton(std_icon("SP_DialogYesButton"), "Mark selected as researched")
        b2.clicked.connect(self._unlock_research)
        right.addWidget(b2)
        start = QGroupBox("Start a new project with the selected topic")
        sl = QHBoxLayout(start)
        self.res_base = QComboBox()
        self.res_sci = spin(0, 10000)
        self.res_sci.setValue(10)
        sb = QPushButton(std_icon("SP_MediaPlay"), "Start")
        sb.clicked.connect(self._start_research)
        sl.addWidget(QLabel("Base"))
        sl.addWidget(self.res_base, 1)
        sl.addWidget(QLabel("Scientists"))
        sl.addWidget(self.res_sci)
        sl.addWidget(sb)
        right.addWidget(start)
        self.res_count = QLabel()
        right.addWidget(self.res_count)
        h.addLayout(right, 1)
        self.tabs.addTab(w, "Research")

    def populate_research(self):
        if not self.save:
            return
        self._res = [(b, p) for b in self.save.bases for p in b.get("research") or []]
        rows = [(r, [self.tr(p.get("project")), str(b.get("name")),
                     (f"{p.get('spent')} / {p.get('cost')}",
                      int(p.get("spent", 0) or 0) / max(1, int(p.get("cost", 1) or 1))),
                     ("", int(p.get("assigned", 0) or 0))])
                for r, (b, p) in enumerate(self._res)]
        fill_table(self.res_table, rows)
        for r in range(self.res_table.rowCount()):
            b, p = self._res[row_key(self.res_table, r)]
            sp = spin(0, int(p.get("assigned", 0) or 0) + int(b.get("scientists", 0) or 0))
            sp.setValue(int(p.get("assigned", 0) or 0))
            sp.valueChanged.connect(lambda v, b=b, p=p: self._set_assigned(b, p, v))
            self.res_table.setCellWidget(r, 3, sp)
            cost = int(p.get("cost", 1) or 1)
            pr = spin(0, max(cost, int(p.get("spent", 0) or 0)))
            pr.setSuffix(f" / {cost}")
            pr.setValue(int(p.get("spent", 0) or 0))
            pr.setToolTip("Scientist-hours done. At the full cost the game completes it at the next hour.")
            pr.valueChanged.connect(lambda v, p=p: self._set_progress(p, v))
            self.res_table.setCellWidget(r, 2, pr)
            self.res_table.item(r, 2).setText("")
            self.res_table.setColumnWidth(2, max(self.res_table.columnWidth(2), 140))
        self.res_base.blockSignals(True)
        keep = self.res_base.currentData()
        self.res_base.clear()
        for i, b in enumerate(self.save.bases):
            self.res_base.addItem(str(b.get("name")), i)
        if keep is not None:
            self.res_base.setCurrentIndex(max(0, self.res_base.findData(keep)))
        self.res_base.blockSignals(False)
        self._update_labs()
        self._populate_available()

    def _update_labs(self):
        parts = []
        for b in self.save.bases:
            used, cap = BO.labs(self.rs, b)
            if cap or used:
                col = "#d33" if used > cap else "inherit"
                parts.append(f"{b.get('name')}: <span style='color:{col}'>{used}/{cap}</span> lab space, "
                             f"{b.get('scientists', 0)} idle scientists")
        self.res_labs.setText("<br>".join(parts))

    def _set_assigned(self, b, p, v):
        if self._loading:
            return
        BO.set_assigned(b, p, v)
        self.touch()
        self._update_labs()
        self._show_personnel(self.current_base())

    def _chosen_topics(self):
        return [i.data(Qt.UserRole) for i in self.res_avail.selectedItems()]

    def _populate_available(self):
        if not self.save:
            return
        self.res_avail.clear()
        flt = self.res_filter.text().lower()
        for t in ops.available_topics(self.save, self.rs, self.res_locked.isChecked()):
            name = self.tr(t)
            if flt and flt not in name.lower() and flt not in t.lower():
                continue
            missing = ops.missing_dependencies(self.save, self.rs, t)
            it = QListWidgetItem(name)
            it.setData(Qt.UserRole, t)
            img = self.gfx.bigob(t) if self.rs.get("items", t) else None
            if img is not None and img.getbbox():
                it.setIcon(QIcon(pixmap(img.crop(img.getbbox()))))
            if missing:
                it.setForeground(WARN)
                it.setToolTip("Missing: " + ", ".join(self.tr(m) for m in missing))
            self.res_avail.addItem(it)
        self.res_count.setText(f"{len(ops.discovered(self.save))} topics researched")

    def _check_topic(self, b, t) -> bool:
        """Warn about topics the game would not offer; True to go ahead."""
        problems = []
        if ops.missing_dependencies(self.save, self.rs, t):
            problems.append("its prerequisites are not researched")
        if BO.needs_item(self.rs, b, t):
            problems.append(f"the game only offers it with {self.tr(t)} in {b.get('name')}'s stores")
        if not problems:
            return True
        return QMessageBox.question(self, "Not available in the game",
                                    f"{self.tr(t)}: " + " and ".join(problems) + ".\n\nUse it anyway?") == QMessageBox.Yes

    def _start_research(self):
        topics = self._chosen_topics()
        if len(topics) != 1:
            self.statusBar().showMessage("Select one topic on the right first.", 6000)
            return
        b = self.save.bases[self.res_base.currentData() or 0]
        t = topics[0]
        if not self._check_topic(b, t):
            return
        n = self.res_sci.value()
        idle = int(b.get("scientists", 0) or 0)
        used, cap = BO.labs(self.rs, b)
        if n > idle or used + n > cap:
            QMessageBox.warning(self, "Not enough room",
                                f"{b.get('name')} has {idle} idle scientists and {cap - used} free lab space. "
                                "Add scientists on the Base tab or build a laboratory first.")
            return
        BO.start_research(self.save, self.rs, b, t, n, self.rng)
        self.touch()
        self.populate_research()
        self.populate_base()
        self.statusBar().showMessage(f"Started {self.tr(t)} at {b.get('name')} with {n} scientists.", 8000)

    def _switch_research(self):
        keys = selected_keys(self.res_table)
        topics = self._chosen_topics()
        if len(keys) != 1 or len(topics) != 1:
            self.statusBar().showMessage("Select one project on the left and one topic on the right.", 6000)
            return
        b, p = self._res[keys[0]]
        if not self._check_topic(b, topics[0]):
            return
        old = p.get("project")
        BO.switch_research(self.rs, p, topics[0], self.rng)
        self.touch()
        self.populate_research()
        self.statusBar().showMessage(f"{self.tr(old)} → {self.tr(topics[0])}", 8000)

    def _cancel_research(self):
        keys = selected_keys(self.res_table)
        for k in sorted(keys, reverse=True):
            b, p = self._res[k]
            BO.cancel_research(b, p)
        if keys:
            self.touch()
            self.populate_research()
            self.populate_base()

    def _complete_research(self):
        keys = selected_keys(self.res_table)
        added = []
        for k in keys:
            b, p = self._res[k]
            added += ops.complete_research(self.save, self.rs, b, p)
        if keys:
            self.touch()
            self.populate_research()
            self.populate_base()
            self.statusBar().showMessage("Researched: " + ", ".join(self.tr(a) for a in added), 15000)

    def _unlock_research(self):
        items = self.res_avail.selectedItems()
        topics = [i.data(Qt.UserRole) for i in items]
        locked = [t for t in topics if ops.missing_dependencies(self.save, self.rs, t)]
        if locked and QMessageBox.question(
                self, "Missing prerequisites",
                "These topics skip prerequisites, which the game would not allow:\n  "
                + "\n  ".join(self.tr(t) for t in locked) + "\n\nMark them researched anyway?") != QMessageBox.Yes:
            return
        added = []
        for t in topics:
            added += ops.add_discovered(self.save, self.rs, t)
        if added:
            self.touch()
            self._populate_available()
            self.statusBar().showMessage("Researched: " + ", ".join(self.tr(a) for a in added), 15000)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("OpenXcom Savegame Editor")
    icon = Path(__file__).resolve().parent / "resources" / "oxedit.png"
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))
    if sys.platform == "win32":      # own taskbar icon instead of python's
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("OXEdit.SaveEditor")
        except Exception:
            pass
    win = MainWindow()
    win.show()
    if len(sys.argv) > 1:
        win.open_save(sys.argv[1])
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
