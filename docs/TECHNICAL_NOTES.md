# OXEdit technical notes

How the editor reads OpenXcom saves and rules, and which game rules it follows. Everything here was checked against the OpenXcom source (https://github.com/OpenXcom/OpenXcom).

## Stack
- **Python 3.12/3.13**, **ruamel.yaml** (round-trip, preserves layout), **PySide6** UI, **Pillow** for images, **PyInstaller** for the `.exe`.

## Two games: xcom1 (UFO) and xcom2 (TFTD)
- Both saves share the same structure (header document, `---`, then game state). 
- **Which game a save is for** comes from the first entry of the header `mods:` list (`"xcom1 ver: 1.0"` or `"xcom2 ver: 1.0"`). The UI also has a game switch (UFO / TFTD), which picks:
  - the default save folder (the OpenXcom user folder: `user/xcom1/` or `user/xcom2/`);
  - the base rules (`Game/standard/xcom1` or `Game/standard/xcom2`);
  - the mod candidates: only mods whose `metadata.yml` `master:` matches the game.
- If you open a save that doesn't match the selected game, the editor switches the game automatically and tells you.

## Building the mod list on the fly (per save)
1. Read the save header `mods:` (active mods, in load order).
2. Scan `Mods/*/metadata.yml` and `Game/standard/*/metadata.yml` and map each `id` to its folder and `master`.
3. Load the base game rules, then each active mod's `Ruleset/*.rul` in order. Rules keyed by `type`/`name` are merged; `delete:` entries remove them.
4. If a mod is missing from disk, warn and fall back to the values already in the save. Rescan the folders every time a save is opened.

## Limits per edit (from the rules and the source)
| Field | Min | Max | Source |
|---|---|---|---|
| funds (last entry) | none (negative is allowed) | 64-bit int; keep it below about 2e9 to be safe | `SavedGame::_funds` |
| soldier currentStats | `minStats` | `statCaps` | `soldiers.rul` (see below) |
| soldier rank | 0 (Rookie) | 5 (Commander) | `Soldier.h` rank enum |
| soldier recovery (sick-bay days; older OXEdit wrote woundRecovery, which the game ignores) | 0 | none; 0 = healthy | `Soldier.cpp` |
| craft fuel | 0 | `fuelMax` | `Craft::setFuel` clamps it |
| craft damage | 0 | below `damageMax` (at `damageMax` the craft is destroyed) | `Craft::setDamage` |
| craft weapon ammo | 0 | `ammoMax` | `craftWeapons.rul` |
| facility buildTime | 0 (key removed = built) | `facilities.rul` `buildTime` | `BaseFacility.cpp` |
| research spent | 0 | `cost` (in the save it is the randomized cost, not the rule cost) | `ResearchProject.cpp` |
| production spent | 0 | `manufacture.rul` `time` × amount | `Production.cpp` |

Soldier ranges (xcom1 base rules; xcom2 uses the same numbers; mods may override them):

| stat | min (recruit) | max (recruit) | statCap |
|---|---|---|---|
| tu | 50 | 60 | 80 |
| stamina | 40 | 70 | 100 |
| health | 25 | 40 | 60 |
| bravery | 10 | 60 | 100 |
| reactions | 30 | 60 | 100 |
| firing | 40 | 70 | 120 |
| throwing | 50 | 80 | 120 |
| strength | 20 | 40 | 70 |
| psiStrength | 0 | 100 | 100 |
| psiSkill | 0 | 16 | 100 |
| melee | 20 | 40 | 120 |

Stats above the caps (for example from trainers) load fine in the game; the editor flags them without blocking them.

## How soldiers grow naturally (OpenXcom source)
**After each mission** (`BattleUnit::postMissionProcedures`), a stat with experience from that battle grows:
- **Firing, reactions, throwing, melee, psiSkill, psiStrength:** the gain depends on how much experience the soldier earned in that stat:
  - more than 10 → +2 to +6
  - 6 to 10 → +1 to +4
  - 3 to 5 → +1 to +3
  - 1 or 2 → +0 to +1
  - 0 → no gain
  - Experience comes from actions: firing shots that hit, reaction fire, throwing, melee hits, and psi attacks.
- **Bravery:** chance = exp/10 of +10, so it always moves in steps of 10.
- **Only a stat still below its cap can grow,** and a single jump can push it a point or two above the cap.
- **If any of those stats gained experience,** the soldier also gets physical growth (each roll is random from 0 up to the limit shown, where `gap` = cap − current):
  - TU +0 to gap/10+2
  - health +0 to gap/10+2
  - strength +0 to gap/10+2
  - stamina +0 to gap/15+2
  - A rookie becomes a Squaddie.
- **Psi training** (monthly, `Soldier::trainPsi`):
  - The first month gives psiSkill +16 to +24.
  - After that: +5 to +12 while psiSkill ≤ cap/2, then +1 to +3.
  - psiStrength only grows when the `allowPsiStrengthImprovement` option is on.
- **Promotions** (`SavedGame::handlePromotions`):
  - Rookie → Squaddie comes from experience.
  - Higher ranks depend on how many soldiers you have: 1 Commander once you have 30 soldiers, one Colonel per 23 soldiers, and similar fixed ratios for Captain and Sergeant (Sergeant per 5, Captain per 11, Colonel per 23, Commander at 30).
  - Who gets promoted is decided by a score: 2·HP + 2·Sta + 4·Rea + 4·Bra + 3·(TU + 2·Fir) + Mel + Thr + Str (+ psiStr + 2·psiSkill if trained) + 10·(missions + kills).
- **Wound recovery:** after a mission, `recovery` is set to a random value from 0.5× to 1.5× the HP lost.

**Editor modes for soldiers:**
1. **Natural:** "Simulate N missions" with chosen experience per stat, using the formulas above (with random rolls or average values). This also bumps `missions` (and `kills`, if you choose) to match. Psi training can be simulated by month. Rank changes are limited to what the soldier count allows.
2. **Capped manual:** edit any stat directly, clamped to `minStats`..`statCaps`, with the cap shown next to each field.
3. **Free:** no limits. Each value outside the limits is marked with a warning.

## Features and save fields
| Feature | Location in the save | Edit |
|---|---|---|
| Money | `funds:` (last entry) | Set the value. |
| Soldiers | `bases[].soldiers[]` → `currentStats`, `rank`, `armor`, `recovery`, `missions`, `kills`, `psiTraining` | Using the modes above. Armor choices come from the loaded `armors.rul`. |
| Crafts | `bases[].crafts[]` → `fuel`, `damage`, `status`, `weapons[].ammo` | Refuel, repair or rearm up to the rule maximums. Set `status: STR_READY`. |
| Construction | `bases[].facilities[].buildTime` | Remove the key. |
| Science | `bases[].research[]`, `discovered:` | Finish a project: remove it and add it to `discovered`, together with its `getOneFree`/`unlocks`. Unlocking a topic warns about missing `dependencies`. |
| Production (optional) | `bases[].productions[].spent` | Set it near the total; the game finishes it on its next update. |

## Base logistics (Base.cpp, BaseFacility.cpp, Transfer.cpp, Craft.cpp)
- **Living quarters used** = soldiers + all scientists + all engineers, counting those busy on projects and those in transit.
- **Capacities** are sums over finished facilities: `personnel`, `storage`, `crafts`, `aliens`, `labs`, `workshops`, `psiLabs`.
- **Hangars used** = crafts + crafts in transit + crafts still being manufactured.
- **Stores used** = item sizes in the base, on crafts and in transit. **Containment used** = live aliens (items with `liveAlien`) in the base and in transit.
- **Dismantling** is refused when the facility's capacity is still in use (`BaseFacility::inUse`), for the access lift, and when other facilities would be cut off from the lift.
- **Facility placement:** inside the 6×6 grid, on free squares, touching another facility.
- **Craft drawing:** crafts fill finished hangars in facility order; sprite = `BASEBITS` frame `sprite + 33`, offset `(size−1)·16 + 2, (size−1)·16 − 4`.
- **Removing a craft** (`Craft::unload`): launcher items and ammunition clips, cargo, vehicles (and their ammo) go to the stores; soldiers lose their craft assignment.
- **Transfers** arrive when `hours` reaches 0 (`Transfer::advance`).
- **New soldiers** (`Soldier::Soldier`): random stats between `minStats` and `maxStats` (bravery in steps of 10), names from `common/SoldierName/*.nam`.
- **Research cost** is the rule cost × a random 50–150 % when a project starts.

## Equipment layouts
- `equipmentLayout` entries: `itemType`, `slot`, `slotX`, `slotY`, `ammoItem`, `fuseTimer`.
- At the start of a mission the game hands out a layout item only if that item is on the soldier's craft (`BattlescapeGenerator`), and closing the inventory screen rewrites the layout from what the soldier carries (`InventoryState::saveEquipmentLayout`).

## Battlescape saves (SavedBattleGame.cpp, BattleUnit.cpp, BattlescapeGame.cpp)
- `battleGame.units`: `id` below 1 000 000 links to a geoscape soldier (searched in the bases, then in `deadSoldiers`). `faction` 0 X-COM, 1 alien, 2 civilian; `originalFaction` is present when mind-controlled. `status` 6 = dead, 7 = unconscious.
- **Body items** are entries of `battleGame.items` with `unit: <id>`. Their type is the armor's `corpseItem` (TFTD) or `corpseBattle` list (UFO; one piece per tile for large units).
- **On load** the game knocks out or kills every unit that is not already down and has stun ≥ health or health 0, creating the body itself (`checkForCasualties`).
- **At the start of a turn** unconscious units with stun < health and health > 0 wake up where their body lies (`reviveUnconsciousUnits`).
- **Debriefing** captures an unconscious alien through its corpse item, if the base has alien containment.
- **Terrain:** `binTiles` (base64) holds per tile 4 map-data ids and 4 set ids (sizes from `tileIDSize`, `tileSetIDSize`, `tileIndexSize`, `tileTotalBytesPer`); `mapdatasets` names the terrain `.MCD` files, whose `ScanG` field (offset 20) + 35 is the `SCANG.DAT` mini-map sprite.

## World map
- `GEODATA/WORLD.DAT`: records of 10 int16 (4 lon/lat pairs in 1/8°, point 4 absent when −1, then texture).
- Save positions are radians; latitude is negative in the north.
- UFOs have `detected`, alien bases `discovered`, mission sites `detected`.

## Alien missions, sites and spawned UFOs (checked against real saves)
- `alienMissions`: type, region, race, nextWave, nextUfoCounter, spawnCountdown (game minutes, counted down in 30-minute steps), liveUfos, uniqueID, missionSiteZone. A mission ends when all waves are sent and no UFO is left.
- `missionSites` stand alone (no link to a mission): lon, lat, id, type (the alien mission rule), deployment, texture (negative globe texture id whose `deployments` table holds the battle), secondsRemaining, race, detected. The id comes from the counter named by the deployment's `markerName`.
- Site kinds offered: deployments listed by negative globe textures. Their mission type is the mission whose waves name the deployment, else the objective-3 mission whose `spawnZone` areas use that texture.
- Crashed UFO: status 2, `crashId` (counter STR_CRASH_SITE), damage at least half of `damageMax`, altitude STR_GROUND, direction STR_NONE_UC, speeds 0, secondsRemaining, `mission` = a mission's uniqueID. The race is the mission's.
- Landed UFO (not spawned): status 1, `landId` (counter STR_LANDING_SITE, created on first landing), keeps `dest` and its trajectory and takes off when its timer ends.
- A spawned crashed UFO gets a placeholder objective-0 mission with nextWave = number of waves, liveUfos 1 and a long countdown.
- `ids` counters: the current value is used and then incremented; a missing counter starts at 1.
- Bringing a UFO down: the crashed layout above, `dest` and `landId` removed, an `id` from STR_UFO if it had none (undetected UFOs have no id). It stays in its mission.
- UFO damage: crashed when damage >= half of `damageMax`, destroyed at `damageMax`.
- Craft destinations are `{lon, lat, type, id}`; type STR_UFO for UFOs, the deployment's markerName for sites and alien bases, STR_BASE (id 0) to return home. Deleting a target sends crafts heading for it home.
- Moving a flying UFO recomputes `speedLon`/`speedLat` towards its `dest` as MovingTarget::calculateSpeed does.

