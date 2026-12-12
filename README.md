# OXEdit: OpenXcom savegame editor

A desktop editor for [OpenXcom](https://openxcom.org) saves of **UFO: Enemy Unknown / X-COM: UFO Defense (xcom1)** and **X-COM: Terror from the Deep (xcom2)**. It works on geoscape and battlescape saves, follows the game's own rules (including any active mods), and shows the game's own graphics.

- **Author:** tyran_nick
- **Built with:** Python, PySide6 (Qt), ruamel.yaml, Pillow
- **License:** GPL-3.0 (same as OpenXcom)
- **Developed with the help of [Claude]** (Anthropic).

> Always keep a copy of your saves. The editor writes `<save>.sav.bak` before saving, but an edited save has only been checked by loading it back in the editor, not in every situation the game can reach.

---

## Contents
- [Features](#features)
- [Getting started](#getting-started)
- [Where settings are saved](#where-settings-are-saved)
- [Graphics and game data](#graphics-and-game-data)
- [Project structure](#project-structure)
- [Building from source](#building-from-source)
- [Running the tests](#running-the-tests)
- [How it works](#how-it-works)
- [Credits and license](#credits-and-license)

---

## Features

The editor has ten tabs: **World, Soldiers, Base, Stores, Crafts, Research, Funding, Battle, Missions, Help**. Geoscape saves open on World, battlescape saves on Battle. Toolbar: game switch (xcom1 / xcom2), Open, Save, Save as, Reload, Folders, **About**, **Font size**. Table columns can be resized, moved and sorted by clicking a header.

### World

![World tab](docs/screenshots/world.png)

- Funds.
- Flat world map built from the game's globe data. Drag it or use the arrows to turn the globe; it starts centred on Europe and **Centre** returns there.
- Shows X-COM bases, crafts in flight, UFOs, alien bases and mission sites.
- Things the player has not found yet stay hidden. Reveal them all with a tick box (separate boxes for UFOs and for alien bases and sites), or one at a time from the list. Double-click an entry to centre the map on it. **Mark shown as found** writes the shown ones into the save as detected.
- **Relocate** a base by clicking the map (land only; sea floor in TFTD). Parked crafts move with it.
- Select a UFO, mission site or alien base in the list or click it on the map, then **Move** it (click where it should go), **Bring down** a UFO, or **Delete** it. When moving, UFOs on the ground and alien bases need land; a flying UFO keeps heading for its destination.
- **Spawn on the globe:** pick a mission site (terror site in xcom1; port and island terror, cargo and cruise ship attacks and the artifact site in xcom2; mod sites too) or a crashed UFO, an alien race and a time limit, then click the map. Crashed UFOs need land (sea floor in TFTD). A crashed UFO comes with a placeholder alien mission that sends no further UFOs and ends when the wreck is cleared. Landed UFOs are not offered, as they take off again when their timer ends.
- Save details and the list of loaded or missing mods.

### Soldiers

![Soldiers tab](docs/screenshots/soldiers.png)

- The soldier and their equipment slots, cut from the game's inventory screen and zoomed in.
- Name, rank (with the game's rank icons), armor, sex, look, missions, kills, days wounded, psi training.
- Hover over a stat to see how the game uses it (TU, stamina, bravery, reactions, psi strength and so on).
- Wounded soldiers are marked in red in the list with their sick-bay days; **Heal all wounded soldiers** clears them, and in a battle save also closes soldiers' fatal wounds and restores their health.
- **Stats** in two modes: *Capped* (within the rule limits, with recruit range and cap shown) or *Free* (no limits; out-of-range values in red).
- **Set stats to game max** for the selected soldiers (Ctrl- or Shift-click several in the list).
- **Copy stats** / **Paste stats**, and separately **Copy loadout** / **Paste loadout**, from the shown soldier to the selected ones. The copy is kept until the editor closes. Pasting a loadout also loads the items onto each soldier's craft when that option is on.
- **Natural growth:** simulate missions (stat gains and kills) or psi-lab months with OpenXcom's own formulas.
- **Equipment:** add or remove items in the saved loadout, with a fit check. The game only hands out loadout items that are on the soldier's craft, so adding an item also loads it and its ammunition onto that craft (taken from the base stores when available; can be switched off).
- **Recruit** a soldier with random recruit stats, if living quarters have room.
- **Memorial:** bring a killed soldier back to a base.
- Rank summary: how many sergeants, captains, colonels and commanders the game allows for your soldier count.

### Base

![Base tab](docs/screenshots/base.png)

- Base layout from the game graphics, with crafts parked in their hangars and the days left on facilities under construction. Click a facility to select it.
- **Build** a facility: a rectangle of its size follows the mouse (green = allowed, red = not), finished at once or under construction.
- **Dismantle** is refused, with the reason, when the game would refuse: the access lift, a facility whose capacity is still in use (a hangar names the craft parked in it), or one that would cut other facilities off.
- Finish construction; edit the days left.
- Scientists and engineers as a total, with how many are in use; used/total for living quarters, hangars, stores, containment, laboratories, workshops and psi labs.
- **Known to the aliens**: shows whether the aliens have found the base (so it can be attacked) and lets you hide or reveal it.
- Production: edit progress, or complete orders (delivered at the next game hour).

### Stores

![Stores tab](docs/screenshots/stores.png)

- Items and live aliens per base: edit counts, add, delete rows, or empty the stores or containment.
- Space used/total.
- Transfers in transit: edit the hours left, or make everything arrive now.

### Crafts

![Crafts tab](docs/screenshots/crafts.png)

- The craft drawn on an empty hangar (UFO hangar or TFTD sub pen).
- Fuel, damage, status, weapon ammo (limited by the rules); refuel, repair and rearm one craft or all.
- Change the weapon in each slot. A removed weapon and its ammunition go to the stores.
- **Add** a craft if a hangar is free, or **delete** one: its crew stay in the base, and its weapons, ammunition, cargo and tanks go to the stores.

### Research

![Research tab](docs/screenshots/research.png)

- Projects in progress: edit progress and scientists, switch topic, cancel, or complete (the free topic from `getOneFree` is granted too).
- Start a new project. Lab space and idle scientists are checked, and you are asked before using a topic the game would not offer.
- Mark topics as researched (topics with missing prerequisites are hidden unless you ask for them).

### Funding

![Funding tab](docs/screenshots/funding.png)

- Per country: this month's funding, X-COM and alien activity, pact with the aliens.
- Per region: X-COM and alien activity. Research score.
- The month's score so far and the total monthly funding.

### Battle (battlescape saves only; these open on this tab)

![Battle tab](docs/screenshots/battle.png)

- Unit table filtered by side, state and alien rank (any, high-ranking, low-ranking, or one specific rank).
- Heal, remove stun, remove psi effects (mind control, panic), resurrect, stun, kill, **panic** (morale 0: the unit panics or goes berserk when its side's next turn starts), for any side.
- **Kill all aliens** still standing (mind-controlled ones too); unconscious aliens are left alive for capture.
- Edit TU, health, stun, energy and morale of a unit, and its fatal wounds per body part (the table's **Wounds** column shows the total, in red).
- Map of the real terrain, drawn like the game's mini map, with every unit's position. Click a unit to select it, or move the selected unit (or a downed unit's body) with **Place selected unit**.
- Summary by side and state.
- Resurrecting a soldier who died in this mission also takes them off the memorial.
- On opening, body items with the wrong corpse type (made by editor versions before 1.0) are repaired, so stunned aliens can be captured.

### Missions

![Missions tab](docs/screenshots/missions.png)

- A short explanation of how alien missions work (they are hidden in the game).
- Every alien mission: its number (matching the *Mission no.* of its UFOs; selecting a mission selects its UFOs), type, region, race, what it does, its status (current wave, UFOs still out) and the countdown to the next wave, which can be edited.
- **Delete missions:** the mission and all its UFOs go; no further waves come. Sites and alien bases it already made stay.
- Everything on the globe: UFOs (flying, landed, crashed), mission sites and alien bases. Edit a UFO's damage (a flying UFO stays below half, a downed one below full) and the remaining time of sites and UFOs on the ground.
- **Bring down** flying or landed UFOs where they are (over land), as if shot down, and **delete** UFOs, sites or alien bases. Crafts heading for something deleted return to base.

### Help
- This list of features, inside the editor. Click a section title to go to that tab.

---

## Getting started

### Requirements
- Windows 10 or 11 (the code is plain Python/Qt and should run elsewhere from source, but only Windows has been tested).
- An OpenXcom installation (a nightly build is recommended) with the original game data for the game(s) you edit, as required by OpenXcom itself.

### Run
- **Ready-made:** download `OXEdit.exe` from the releases page and run it. Nothing else is needed.
- **From source:** see [Building from source](#building-from-source), then run `run_editor.bat`. A save path can be passed as an argument: `run_editor.bat "C:\path\to\save.sav"`.

### First start
The editor asks for two folders. You can change them later with **Folders…**.

| Folder | What it contains | Example |
|---|---|---|
| **Game folder** | The OpenXcom installation: `standard/`, `common/`, `UFO/`, `TFTD/` | `C:\Games\OpenXcom` |
| **User folder** | Your saves in `xcom1/` and `xcom2/`, and your mods in `mods/` | `C:\Users\<you>\Documents\OpenXcom` |

Saves of the selected game are listed on the left, including the game's autosaves and quicksaves (`.asav`, marked *autosave*); double-click one to open it. Opening a save of the other game switches the game automatically.

---

## Where settings are saved

The editor remembers four things: the **game folder**, the **user folder**, the **selected game** and the **font size**. They are stored with Qt's `QSettings` under the name `OXEdit/OXEdit`:

| System | Location |
|---|---|
| Windows | Registry key `HKEY_CURRENT_USER\Software\OXEdit\OXEdit` |
| Linux | `~/.config/OXEdit/OXEdit.conf` |
| macOS | `~/Library/Preferences/com.oxedit.OXEdit.plist` |

**About** in the toolbar shows the exact location on your computer. To reset the editor, delete that key or file.

Nothing else is written outside the save you edit (and its `.bak` copy).

---

## Graphics and game data

The editor ships **no game graphics, rules or texts**. Everything is read directly from your installation and mods each time a save is opened:

- **Sprites** (items, soldiers, crafts, base facilities, rank icons, mini-map tiles) are decoded from the original data files in `UFO/` or `TFTD/` (`.PCK`, `.SPK`, `.BDY`, `.DAT`, `.LBM`), with the game palettes. Mod images (`extraSprites`) replace them where a mod defines them.
- **Rules** (items, crafts, facilities, research, armors, units, …) come from `standard/xcom1` or `standard/xcom2` and from the active mods in `standard/` and `<user>/mods/`, merged in the load order written in the save.
- **Names** come from the game's language files and the mods' `extraStrings` (English).
- **World map:** `GEODATA/WORLD.DAT`. **Battle map:** the terrain `.MCD` files and `GEODATA/SCANG.DAT`.

The only image included with the editor is its icon: the OpenXcom logo from `common/openxcom.png`, recoloured red (`src/oxedit/resources/`).

---

## Project structure

```
OXEdit/
├── README.md               This file
├── LICENSE                 GNU General Public License v3.0
├── .gitignore              Keeps the virtual environment, build output, game data and saves out of git
├── requirements.txt        Python packages needed to run from source
├── run_editor.bat          Runs the editor from source (uses .venv)
├── run_tests.bat           Runs the test suite
├── build_exe.bat           Builds dist\OXEdit.exe with PyInstaller
├── OXEdit.spec             PyInstaller settings: what goes into the exe and what is left out
├── docs/
│   ├── TECHNICAL_NOTES.md  Save format, rule sources, limits and game formulas used by the editor
│   └── screenshots/        One screenshot per tab, used in this README
└── src/
    └── oxedit/             The editor (Python package)
        ├── __main__.py     Entry point: python -m oxedit [save]
        ├── app.py          Main window, toolbar, About box; World, Soldiers, Base, Crafts and Research tabs
        ├── app_world.py    World map panel: globe, bases, aliens, reveal options, relocation, spawning
        ├── app_stores.py   Stores tab: items, live aliens, transfers
        ├── app_funding.py  Funding tab: countries, regions, scores
        ├── app_battle.py   Battle tab: unit table, actions, battle map
        ├── app_missions.py Missions tab: alien missions, sites and grounded UFOs, timers
        ├── app_help.py     Help tab: the feature list below, with links to the tabs
        ├── widgets.py      Shared Qt helpers (sortable tables, clickable pictures, icons)
        ├── savefile.py     Loads and saves the two-part YAML save without changing its layout; writes .bak
        ├── rules.py        Game detection, mod discovery, rule merging, translations, stat limits
        ├── graphics.py     Decoders for the game's image formats; inventory, base and hangar pictures
        ├── battlemap.py    Battle terrain from the save's tiles (mini-map style)
        ├── geo.py          World map polygons, land check, base relocation
        ├── growth.py       Soldier growth, psi training and promotion formulas from the game
        ├── ops.py          Edits: soldiers, crafts, construction, research, production
        ├── baseops.py      Base logistics: capacity, stores, transfers, recruiting, crafts, facilities,
        │                   craft weapons, equipment and loadout cargo, research projects
        ├── missions.py     Mission sites and crashed UFOs from the rules; spawning; mission status
        ├── battle.py       Battlescape edits: heal, stun, kill, resurrect, psi, bodies, statistics
        ├── resources/      Application icon (oxedit.ico, oxedit.png); features.md, the Features
        │                   section of this README (without screenshots) shown on the Help tab (a test keeps them equal)
        └── tests/
            └── test_core.py  Tests on sample saves
```

Generated folders, not part of the repository: `.venv/` (Python environment), `build/` and `dist/` (PyInstaller output).

---

## Building from source

1. **Install Python 3.12 or 3.13** (64-bit) from [python.org](https://www.python.org/downloads/) or with `py install 3.13`. PySide6 does not support newer versions yet.
2. **Clone the repository** and open a terminal in its folder.
3. **Create the virtual environment and install the packages:**
   ```powershell
   py -3.13 -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   ```
4. **Run from source:**
   ```powershell
   .\run_editor.bat
   ```
   or, equivalently:
   ```powershell
   $env:PYTHONPATH = "src"; .venv\Scripts\python -m oxedit
   ```
5. **Build the stand-alone executable:**
   ```powershell
   .\build_exe.bat
   ```
   This installs PyInstaller if needed and writes `dist\OXEdit.exe` (about 27 MB, includes Python and Qt; `OXEdit.spec` leaves out the Qt and Pillow parts the editor does not use). Close any running `OXEdit.exe` first, or Windows will not let it be replaced.

Tested with Python 3.13, PySide6 6.12, ruamel.yaml 0.19, Pillow 13 and PyInstaller 6.22.

---

## Running the tests

```powershell
.\run_tests.bat
```

The tests need data that is **not in the repository**, because it belongs to the game or to the player. Put it in the repository folder, in the folder above it, or anywhere else and set `OXEDIT_TEST_DATA` to that folder:

| Path | Content |
|---|---|
| `Game/` | An OpenXcom installation with UFO and TFTD data |
| `Mods/` | The mods used by the sample saves |
| `Test.sav` | An xcom1 geoscape save |
| `Text2.sav` | An xcom2 geoscape save |
| `TestBattle.sav` | An xcom1 battlescape save |

---

## How it works

- **Saves** are two YAML documents (a header with the mod list, then the game state). They are edited in round-trip mode, so everything the editor does not touch is written back unchanged.
- **Game detection:** the first mod in the save header (`xcom1` or `xcom2`).
- **Mods** are found through their `metadata.yml` (`id`, `master`), and are re-read every time a save is opened. A mod that is active in the save but missing from disk is reported, and the base rules are used instead.
- **Game behaviour:** limits, growth formulas, capacity checks, transfers, craft unloading and battle rules were checked against the OpenXcom source code. See [docs/TECHNICAL_NOTES.md](docs/TECHNICAL_NOTES.md).

---

## Credits and license

- **Author:** tyran_nick.
- **Development:** written with the help of Claude (Anthropic).
- **OpenXcom** by the OpenXcom team: https://github.com/OpenXcom/OpenXcom. The editor follows OpenXcom's save format and game rules; no OpenXcom code is included. The icon is derived from the OpenXcom logo.
- X-COM, UFO Defense and Terror from the Deep are trademarks of their respective owners. This project is not affiliated with them or with the OpenXcom team.
- **License:** [GNU General Public License v3.0](LICENSE), the same license as OpenXcom. You may use, modify and redistribute the editor under its terms; it comes with no warranty.
