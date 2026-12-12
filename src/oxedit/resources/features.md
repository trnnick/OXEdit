The editor has ten tabs: **World, Soldiers, Base, Stores, Crafts, Research, Funding, Battle, Missions, Help**. Geoscape saves open on World, battlescape saves on Battle. Toolbar: game switch (xcom1 / xcom2), Open, Save, Save as, Reload, Folders, **About**, **Font size**. Table columns can be resized, moved and sorted by clicking a header.

### World

- Funds.
- Flat world map built from the game's globe data. Drag it or use the arrows to turn the globe; it starts centred on Europe and **Centre** returns there.
- Shows X-COM bases, crafts in flight, UFOs, alien bases and mission sites.
- Things the player has not found yet stay hidden. Reveal them all with a tick box (separate boxes for UFOs and for alien bases and sites), or one at a time from the list. Double-click an entry to centre the map on it. **Mark shown as found** writes the shown ones into the save as detected.
- **Relocate** a base by clicking the map (land only; sea floor in TFTD). Parked crafts move with it.
- Select a UFO, mission site or alien base in the list or click it on the map, then **Move** it (click where it should go), **Bring down** a UFO, or **Delete** it. When moving, UFOs on the ground and alien bases need land; a flying UFO keeps heading for its destination.
- **Spawn on the globe:** pick a mission site (terror site in xcom1; port and island terror, cargo and cruise ship attacks and the artifact site in xcom2; mod sites too) or a crashed UFO, an alien race and a time limit, then click the map. Crashed UFOs need land (sea floor in TFTD). A crashed UFO comes with a placeholder alien mission that sends no further UFOs and ends when the wreck is cleared. Landed UFOs are not offered, as they take off again when their timer ends.
- Save details and the list of loaded or missing mods.

### Soldiers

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

- Base layout from the game graphics, with crafts parked in their hangars and the days left on facilities under construction. Click a facility to select it.
- **Build** a facility: a rectangle of its size follows the mouse (green = allowed, red = not), finished at once or under construction.
- **Dismantle** is refused, with the reason, when the game would refuse: the access lift, a facility whose capacity is still in use (a hangar names the craft parked in it), or one that would cut other facilities off.
- Finish construction; edit the days left.
- Scientists and engineers as a total, with how many are in use; used/total for living quarters, hangars, stores, containment, laboratories, workshops and psi labs.
- **Known to the aliens**: shows whether the aliens have found the base (so it can be attacked) and lets you hide or reveal it.
- Production: edit progress, or complete orders (delivered at the next game hour).

### Stores

- Items and live aliens per base: edit counts, add, delete rows, or empty the stores or containment.
- Space used/total.
- Transfers in transit: edit the hours left, or make everything arrive now.

### Crafts

- The craft drawn on an empty hangar (UFO hangar or TFTD sub pen).
- Fuel, damage, status, weapon ammo (limited by the rules); refuel, repair and rearm one craft or all.
- Change the weapon in each slot. A removed weapon and its ammunition go to the stores.
- **Add** a craft if a hangar is free, or **delete** one: its crew stay in the base, and its weapons, ammunition, cargo and tanks go to the stores.

### Research

- Projects in progress: edit progress and scientists, switch topic, cancel, or complete (the free topic from `getOneFree` is granted too).
- Start a new project. Lab space and idle scientists are checked, and you are asked before using a topic the game would not offer.
- Mark topics as researched (topics with missing prerequisites are hidden unless you ask for them).

### Funding

- Per country: this month's funding, X-COM and alien activity, pact with the aliens.
- Per region: X-COM and alien activity. Research score.
- The month's score so far and the total monthly funding.

### Battle (battlescape saves only; these open on this tab)

- Unit table filtered by side, state and alien rank (any, high-ranking, low-ranking, or one specific rank).
- Heal, remove stun, remove psi effects (mind control, panic), resurrect, stun, kill, **panic** (morale 0: the unit panics or goes berserk when its side's next turn starts), for any side.
- **Kill all aliens** still standing (mind-controlled ones too); unconscious aliens are left alive for capture.
- Edit TU, health, stun, energy and morale of a unit, and its fatal wounds per body part (the table's **Wounds** column shows the total, in red).
- Map of the real terrain, drawn like the game's mini map, with every unit's position. Click a unit to select it, or move the selected unit (or a downed unit's body) with **Place selected unit**.
- Summary by side and state.
- Resurrecting a soldier who died in this mission also takes them off the memorial.
- On opening, body items with the wrong corpse type (made by editor versions before 1.0) are repaired, so stunned aliens can be captured.

### Missions

- A short explanation of how alien missions work (they are hidden in the game).
- Every alien mission: its number (matching the *Mission no.* of its UFOs; selecting a mission selects its UFOs), type, region, race, what it does, its status (current wave, UFOs still out) and the countdown to the next wave, which can be edited.
- **Delete missions:** the mission and all its UFOs go; no further waves come. Sites and alien bases it already made stay.
- Everything on the globe: UFOs (flying, landed, crashed), mission sites and alien bases. Edit a UFO's damage (a flying UFO stays below half, a downed one below full) and the remaining time of sites and UFOs on the ground.
- **Bring down** flying or landed UFOs where they are (over land), as if shot down, and **delete** UFOs, sites or alien bases. Crafts heading for something deleted return to base.

### Help
- This list of features, inside the editor. Click a section title to go to that tab.
