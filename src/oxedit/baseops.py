"""Base logistics: capacity, personnel, stores, containment, transfers, spawning
crafts and soldiers, soldier equipment. Mirrors Base.cpp / Soldier.cpp / Craft.cpp."""
from __future__ import annotations

import random
from pathlib import Path

from ruamel.yaml import YAML

from .rules import STATS


def _built(base):
    return [f for f in base.get("facilities") or [] if not f.get("buildTime")]


def _fac_sum(rs, base, key) -> int:
    return sum(int(rs.get("facilities", f.get("type")).get(key, 0) or 0) for f in _built(base))


def transfers(base):
    return base.get("transfers") or []


# ---------------------------------------------------------------- personnel
def scientists(base) -> tuple[int, int]:
    """(in use, total) - total includes research assignments and arrivals in transit."""
    busy = sum(int(p.get("assigned", 0) or 0) for p in base.get("research") or [])
    transit = sum(int(t.get("scientists", 0) or 0) for t in transfers(base))
    return busy, int(base.get("scientists", 0) or 0) + busy + transit


def engineers(base) -> tuple[int, int]:
    busy = sum(int(p.get("assigned", 0) or 0) for p in base.get("productions") or [])
    transit = sum(int(t.get("engineers", 0) or 0) for t in transfers(base))
    return busy, int(base.get("engineers", 0) or 0) + busy + transit


def set_total_personnel(base, key, total):
    """Set the total; the idle pool absorbs the difference (busy staff stay assigned)."""
    busy, cur_total = (scientists if key == "scientists" else engineers)(base)
    idle = int(base.get(key, 0) or 0)
    base[key] = max(0, idle + (int(total) - cur_total))


def soldiers_total(base) -> int:
    return len(base.get("soldiers") or []) + sum(1 for t in transfers(base) if t.get("soldier"))


def quarters(rs, base) -> tuple[int, int]:
    """(used, capacity) of living quarters, as Base::getUsedQuarters."""
    used = soldiers_total(base) + scientists(base)[1] + engineers(base)[1]
    return used, _fac_sum(rs, base, "personnel")


def hangars(rs, base) -> tuple[int, int]:
    used = len(base.get("crafts") or []) + sum(1 for t in transfers(base) if t.get("craft"))
    for p in base.get("productions") or []:
        if rs.get("manufacture", p.get("item")).get("category") == "STR_CRAFT" and not p.get("infinite"):
            t = int(rs.get("manufacture", p.get("item")).get("time", 1) or 1)
            used += int(p.get("amount", 1) or 1) - int(p.get("spent", 0) or 0) // t
    return used, _fac_sum(rs, base, "crafts")


def items(base) -> dict:
    if base.get("items") is None or not hasattr(base.get("items"), "items"):
        base["items"] = {}
    return base["items"]


def item_size(rs, t) -> float:
    return float(rs.get("items", t).get("size", 0) or 0)


def stores(rs, base) -> tuple[float, int]:
    used = sum(item_size(rs, t) * int(n) for t, n in items(base).items())
    for c in base.get("crafts") or []:
        for t, n in (c.get("items") or {}).items():
            used += item_size(rs, t) * int(n)
    for tr in transfers(base):
        if tr.get("itemId"):
            used += item_size(rs, tr["itemId"]) * int(tr.get("itemQty", 0) or 0)
    return round(used, 1), _fac_sum(rs, base, "storage")


def is_live_alien(rs, t) -> bool:
    return bool(rs.get("items", t).get("liveAlien"))


def containment(rs, base) -> tuple[int, int]:
    used = sum(int(n) for t, n in items(base).items() if is_live_alien(rs, t))
    used += sum(int(tr.get("itemQty", 0) or 0) for tr in transfers(base)
                if tr.get("itemId") and is_live_alien(rs, tr["itemId"]))
    return used, _fac_sum(rs, base, "aliens")


def in_transit(rs, base) -> list[str]:
    out = []
    for t in transfers(base):
        h = t.get("hours", "?")
        if t.get("soldier"):
            out.append(f"Soldier {t['soldier'].get('name')} ({h} h)")
        elif t.get("craft"):
            out.append(f"Craft {rs.tr(t['craft'].get('type'))} ({h} h)")
        elif t.get("itemId"):
            out.append(f"{t.get('itemQty')} × {rs.tr(t['itemId'])} ({h} h)")
        elif t.get("scientists"):
            out.append(f"{t['scientists']} scientists ({h} h)")
        elif t.get("engineers"):
            out.append(f"{t['engineers']} engineers ({h} h)")
    return out


def items_in_transit(base, item_type) -> int:
    return sum(int(t.get("itemQty", 0) or 0) for t in transfers(base) if t.get("itemId") == item_type)


def set_item_count(base, item_type, n):
    it = items(base)
    if n <= 0:
        it.pop(item_type, None)
    else:
        it[item_type] = int(n)


# ---------------------------------------------------------------- ids
def next_id(save, key) -> int:
    ids = save.state.setdefault("ids", {})
    n = int(ids.get(key, 1) or 1)
    ids[key] = n + 1
    return n


# ---------------------------------------------------------------- spawning
def can_add_craft(rs, base) -> str | None:
    used, cap = hangars(rs, base)
    return None if used < cap else f"No free hangar ({used}/{cap} used, including crafts in transit or production)."


def new_craft(save, rs, base, craft_type) -> dict:
    r = rs.get("crafts", craft_type)
    craft = {
        "lon": base.get("lon"), "lat": base.get("lat"),
        "id": next_id(save, craft_type),
        "type": craft_type,
        "fuel": int(r.get("fuelMax", 0)),
        "damage": 0,
        "weapons": [{"type": "0"} for _ in range(int(r.get("weapons", 0) or 0))],
        "items": {},
        "status": "STR_READY",
    }
    if base.get("crafts") is None:
        base["crafts"] = []
    base["crafts"].append(craft)
    return craft


def can_add_soldier(rs, base) -> str | None:
    used, cap = quarters(rs, base)
    return None if used < cap else f"Living quarters full ({used}/{cap} used, including personnel in transit)."


_NAMES_CACHE: dict[str, list] = {}


def _name_pools(rs):
    key = str(rs.game_dir)
    if key not in _NAMES_CACHE:
        pools = []
        y = YAML(typ="safe", pure=True)
        folder = Path(rs.game_dir) / "common" / "SoldierName"
        for f in sorted(folder.glob("*.nam")) if folder.is_dir() else []:
            try:
                pools.append(y.load(f.read_text(encoding="utf-8-sig")))
            except Exception:
                pass
        _NAMES_CACHE[key] = [p for p in pools if isinstance(p, dict)]
    return _NAMES_CACHE[key]


def new_soldier(save, rs, base, rng: random.Random | None = None, soldier_type="STR_SOLDIER") -> dict:
    """A recruit generated like Soldier::Soldier (random stats in minStats..maxStats)."""
    rng = rng or random.Random()
    rule = rs.soldier_rule(soldier_type)
    mn, mx = rule.get("minStats", {}), rule.get("maxStats", {})
    st = {}
    for s in STATS:
        lo, hi = int(mn.get(s, 0)), int(mx.get(s, 0))
        if s == "bravery":
            st[s] = rng.randint(lo // 10, hi // 10) * 10
        elif s == "psiSkill":
            st[s] = lo
        else:
            st[s] = rng.randint(lo, max(lo, hi))
    female = rng.randint(1, 100) <= int(rule.get("femaleFrequency", 50))
    pools = _name_pools(rs)
    if pools:
        p = rng.choice(pools)
        first = rng.choice(p.get("femaleFirst" if female else "maleFirst") or ["Jane" if female else "John"])
        last = rng.choice(p.get("femaleLast" if female and p.get("femaleLast") else "maleLast") or ["Doe"])
        name = f"{first} {last}"
        weights = p.get("lookWeights") or [1, 1, 1, 1]
        look = rng.choices(range(len(weights)), weights=weights)[0]
    else:
        name, look = ("Jane Doe" if female else "John Doe"), rng.randint(0, 3)
    soldier = {
        "type": rule.get("type", soldier_type),
        "id": next_id(save, "STR_SOLDIER"),
        "name": name,
        "initialStats": dict(st),
        "currentStats": dict(st),
        "rank": 0,
        "gender": 1 if female else 0,
        "look": look,
        "missions": 0,
        "kills": 0,
        "armor": rule.get("armor", "STR_NONE_UC"),
        "improvement": 0,
        "psiStrImprovement": 0,
    }
    if base.get("soldiers") is None:
        base["soldiers"] = []
    base["soldiers"].append(soldier)
    return soldier


# ---------------------------------------------------------------- equipment
def slot_cells(rs, slot_id) -> set:
    slot = rs.get("invs", slot_id)
    if int(slot.get("type", 0)) == 1:              # hand: one item
        return {(0, 0)}
    return {(int(x), int(y)) for x, y in slot.get("slots") or []}


def item_cells(rs, item_type, x, y) -> set:
    r = rs.get("items", item_type)
    return {(x + dx, y + dy) for dx in range(int(r.get("invWidth", 1))) for dy in range(int(r.get("invHeight", 1)))}


def check_layout(rs, layout) -> list[str]:
    """Problems with an equipment layout: unknown slots, items outside a slot or overlapping."""
    problems, used = [], {}
    for e in layout:
        slot, it = e.get("slot"), e.get("itemType")
        if not rs.get("invs", slot):
            problems.append(f"{rs.tr(it)}: unknown slot {slot}")
            continue
        if int(rs.get("invs", slot).get("type", 0)) == 1:
            cells = {(0, 0)}
        else:
            cells = item_cells(rs, it, int(e.get("slotX", 0)), int(e.get("slotY", 0)))
            if not cells <= slot_cells(rs, slot):
                problems.append(f"{rs.tr(it)} does not fit in {rs.tr(slot)} at that position")
        taken = used.setdefault(slot, set())
        if taken & cells:
            problems.append(f"{rs.tr(it)} overlaps another item in {rs.tr(slot)}")
        taken |= cells
    return problems


def free_position(rs, layout, slot_id, item_type):
    """First (x, y) in the slot where the item fits, or None."""
    if int(rs.get("invs", slot_id).get("type", 0)) == 1:
        return None if any(e.get("slot") == slot_id for e in layout) else (0, 0)
    cells = slot_cells(rs, slot_id)
    taken = set()
    for e in layout:
        if e.get("slot") == slot_id:
            taken |= item_cells(rs, e["itemType"], int(e.get("slotX", 0)), int(e.get("slotY", 0)))
    for y in range(0, 8):
        for x in range(0, 8):
            need = item_cells(rs, item_type, x, y)
            if need <= cells and not need & taken:
                return x, y
    return None


def equippable_items(rs) -> list[str]:
    out = []
    for t, r in rs.rules["items"].items():
        if r.get("liveAlien") or r.get("recover") is False and not r.get("bigSprite"):
            continue
        if r.get("bigSprite") is None:
            continue
        if int(r.get("battleType", 0) or 0) == 11:       # corpses
            continue
        out.append(t)
    return sorted(out, key=rs.tr)


# ---------------------------------------------------------------- craft removal
def craft_ref(craft) -> tuple:
    return craft.get("type"), craft.get("id")


def soldiers_on_craft(base, craft):
    ref = craft_ref(craft)
    return [s for s in base.get("soldiers") or []
            if isinstance(s.get("craft"), dict) and (s["craft"].get("type"), s["craft"].get("id")) == ref]


def can_delete_craft(craft) -> str | None:
    if craft.get("status") == "STR_OUT":
        return "The craft is out on a mission; bring it home first."
    if craft.get("inBattlescape"):
        return "The craft is in the current battle."
    return None


def delete_craft(save, rs, base, craft) -> dict:
    """Remove a craft like Base::removeCraft(unload=true): weapons, ammo, items and
    vehicles go to the base stores, soldiers stay in the base without a craft."""
    moved = {"items": {}, "soldiers": []}

    def add(t, n=1):
        if t and n > 0:
            set_item_count(base, t, int(items(base).get(t, 0)) + int(n))
            moved["items"][t] = moved["items"].get(t, 0) + int(n)

    for w in craft.get("weapons") or []:
        if not isinstance(w, dict) or str(w.get("type", "0")) == "0":
            continue
        r = rs.get("craftWeapons", w["type"])
        add(r.get("launcher"))
        clip = r.get("clip")
        if clip:
            ammo = int(w.get("ammo", 0) or 0)
            size = int(rs.get("items", clip).get("clipSize", 0) or 0)
            add(clip, ammo // size if size > 0 else ammo // max(1, int(r.get("rearmRate", 1) or 1)))
    for t, n in (craft.get("items") or {}).items():
        add(t, int(n))
    for v in craft.get("vehicles") or []:
        add(v.get("type"))
        ammo = rs.get("items", v.get("type")).get("compatibleAmmo") or []
        if ammo:
            add(ammo[0], int(v.get("ammo", 0) or 0))
    for s in soldiers_on_craft(base, craft):
        s.pop("craft", None)
        moved["soldiers"].append(s.get("name"))
    base["crafts"].remove(craft)
    return moved


# ---------------------------------------------------------------- facilities
def frule(rs, f) -> dict:
    return rs.get("facilities", f.get("type"))


def hangar_crafts(rs, base) -> dict:
    """Which craft the game draws in which hangar (BaseView::draw): crafts in order,
    one per finished hangar in facility order. Returns {id(facility): craft}."""
    out, crafts = {}, list(base.get("crafts") or [])
    i = 0
    for f in base.get("facilities") or []:
        if not f.get("buildTime") and int(frule(rs, f).get("crafts", 0) or 0) > 0 and i < len(crafts):
            out[id(f)] = crafts[i]
            i += 1
    return out


def labs(rs, base):
    used = sum(int(p.get("assigned", 0) or 0) for p in base.get("research") or [])
    return used, _fac_sum(rs, base, "labs")


def workshops(rs, base):
    used = sum(int(p.get("assigned", 0) or 0) + int(rs.get("manufacture", p.get("item")).get("space", 0) or 0)
               for p in base.get("productions") or [])
    return used, _fac_sum(rs, base, "workshops")


def psi_labs(rs, base):
    used = sum(1 for s in base.get("soldiers") or [] if s.get("psiTraining"))
    return used, _fac_sum(rs, base, "psiLabs")


CAPACITIES = [("personnel", "living quarters", quarters), ("storage", "stores", stores),
              ("labs", "laboratories", labs), ("workshops", "workshops", workshops),
              ("crafts", "hangars", hangars), ("psiLabs", "psi labs", psi_labs),
              ("aliens", "alien containment", containment)]


def facility_in_use(rs, base, f) -> str | None:
    """Why the facility cannot be dismantled (BaseFacility::inUse, lift, connectivity)."""
    r = frule(rs, f)
    if r.get("lift"):
        return "The access lift cannot be removed."
    if not f.get("buildTime"):
        for key, label, fn in CAPACITIES:
            n = int(r.get(key, 0) or 0)
            if n > 0:
                used, cap = fn(rs, base)
                if cap - n < used:
                    msg = f"Without it the {label} would be over capacity ({used:g} used, {cap - n} left)."
                    if key == "crafts":
                        c = hangar_crafts(rs, base).get(id(f))
                        if c is not None:
                            msg = f"{rs.tr(c.get('type'))}-{c.get('id')} is parked in this hangar. " + msg
                    return msg
    if disconnected_without(rs, base, f):
        return "Other facilities would be cut off from the access lift."
    return None


def _grid(rs, base, skip=None):
    g = {}
    for f in base.get("facilities") or []:
        if f is skip:
            continue
        size = int(frule(rs, f).get("size", 1))
        for dx in range(size):
            for dy in range(size):
                g[(int(f["x"]) + dx, int(f["y"]) + dy)] = f
    return g


def disconnected_without(rs, base, gone) -> list:
    g = _grid(rs, base, skip=gone)
    lift = next((f for f in g.values() if frule(rs, f).get("lift")), None)
    if lift is None:
        return []
    start = (int(lift["x"]), int(lift["y"]))
    seen, todo = {start}, [start]
    while todo:
        x, y = todo.pop()
        for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if n in g and n not in seen:
                seen.add(n)
                todo.append(n)
    return [f for f in {id(v): v for v in g.values()}.values()
            if (int(f["x"]), int(f["y"])) not in seen]


def remove_facility(base, f):
    base["facilities"].remove(f)


def can_place(rs, base, ftype, x, y) -> str | None:
    size = int(rs.get("facilities", ftype).get("size", 1))
    g = _grid(rs, base)
    cells = [(x + dx, y + dy) for dx in range(size) for dy in range(size)]
    if any(not (0 <= cx < 6 and 0 <= cy < 6) for cx, cy in cells):
        return "It does not fit inside the base there."
    if any(c in g for c in cells):
        return "That space is taken."
    if g and not any((cx + dx, cy + dy) in g for cx, cy in cells
                     for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
        return "It must touch another facility."
    return None


def place_facility(rs, base, ftype, x, y, finished=True) -> dict:
    f = {"type": ftype, "x": int(x), "y": int(y)}
    if not finished:
        f["buildTime"] = int(rs.get("facilities", ftype).get("buildTime", 1) or 1)
    if base.get("facilities") is None:
        base["facilities"] = []
    base["facilities"].append(f)
    return f


def buildable_facilities(rs) -> list[str]:
    return sorted((t for t, r in rs.rules["facilities"].items() if not r.get("lift")), key=rs.tr)


# ---------------------------------------------------------------- research
def _random_cost(rs, topic, rng):
    cost = int(rs.get("research", topic).get("cost", 1) or 1)
    return max(1, cost * rng.randint(50, 150) // 100)


def start_research(save, rs, base, topic, scientists_n, rng=None) -> dict:
    """New project as the game creates it: cost = rule cost x random 50-150 %."""
    rng = rng or random.Random()
    n = min(int(scientists_n), int(base.get("scientists", 0) or 0))
    p = {"project": topic, "assigned": n, "spent": 0, "cost": _random_cost(rs, topic, rng)}
    if base.get("research") is None:
        base["research"] = []
    base["research"].append(p)
    base["scientists"] = int(base.get("scientists", 0) or 0) - n
    return p


def switch_research(rs, project, topic, rng=None):
    """Same scientists on a different topic; progress starts over."""
    project["project"] = topic
    project["spent"] = 0
    project["cost"] = _random_cost(rs, topic, rng or random.Random())


def set_assigned(base, project, n):
    """Move scientists between the idle pool and the project."""
    cur = int(project.get("assigned", 0) or 0)
    idle = int(base.get("scientists", 0) or 0)
    delta = min(int(n) - cur, idle)
    project["assigned"] = max(0, cur + delta)
    base["scientists"] = idle - (project["assigned"] - cur)


def cancel_research(base, project):
    base["scientists"] = int(base.get("scientists", 0) or 0) + int(project.get("assigned", 0) or 0)
    base["research"].remove(project)


def needs_item(rs, base, topic) -> bool:
    """Topics like alien interrogations need the item (or live alien) in the base."""
    return bool(rs.get("research", topic).get("needItem")) and int(items(base).get(topic, 0)) <= 0


# ---------------------------------------------------------------- craft weapons
def _unload_weapon(rs, base, w, moved):
    r = rs.get("craftWeapons", w.get("type"))
    for t, n in ((r.get("launcher"), 1),):
        if t:
            set_item_count(base, t, int(items(base).get(t, 0)) + n)
            moved[t] = moved.get(t, 0) + n
    clip = r.get("clip")
    if clip:
        ammo = int(w.get("ammo", 0) or 0)
        size = int(rs.get("items", clip).get("clipSize", 0) or 0)
        n = ammo // size if size > 0 else ammo // max(1, int(r.get("rearmRate", 1) or 1))
        if n > 0:
            set_item_count(base, clip, int(items(base).get(clip, 0)) + n)
            moved[clip] = moved.get(clip, 0) + n


def set_craft_weapon(rs, base, craft, slot, wtype, return_old=True) -> dict:
    """Mount a weapon (fully loaded) in a slot; "0" empties it. The removed weapon and
    its ammunition go to the stores, as when the game unloads a craft."""
    ws = craft.get("weapons")
    if ws is None:
        craft["weapons"] = ws = []
    while len(ws) <= slot:
        ws.append({"type": "0"})
    old = ws[slot] if isinstance(ws[slot], dict) else {"type": "0"}
    moved = {}
    if return_old and str(old.get("type", "0")) != "0":
        _unload_weapon(rs, base, old, moved)
    if str(wtype) == "0":
        ws[slot] = {"type": "0"}
    else:
        ws[slot] = {"type": wtype, "ammo": int(rs.get("craftWeapons", wtype).get("ammoMax", 0) or 0)}
    return moved


# ---------------------------------------------------------------- transfers
def deliver_transfers(base, which=None) -> list[str]:
    """Make transfers arrive now, as Transfer::advance does when the hours run out.
    which: list of transfer dicts (default: all of the base)."""
    done = []
    for t in list(which if which is not None else transfers(base)):
        if t.get("soldier"):
            base.setdefault("soldiers", [])
            if base["soldiers"] is None:
                base["soldiers"] = []
            base["soldiers"].append(t["soldier"])
            done.append(str(t["soldier"].get("name")))
        elif t.get("craft"):
            c = t["craft"]
            c["lon"], c["lat"] = base.get("lon"), base.get("lat")
            c["status"] = "STR_REFUELLING"
            if base.get("crafts") is None:
                base["crafts"] = []
            base["crafts"].append(c)
            done.append(str(c.get("type")))
        elif t.get("itemId"):
            set_item_count(base, t["itemId"], int(items(base).get(t["itemId"], 0)) + int(t.get("itemQty", 0) or 0))
            done.append((t.get("itemQty"), t["itemId"]))
        elif t.get("scientists"):
            base["scientists"] = int(base.get("scientists", 0) or 0) + int(t["scientists"])
            done.append(f"{t['scientists']} scientists")
        elif t.get("engineers"):
            base["engineers"] = int(base.get("engineers", 0) or 0) + int(t["engineers"])
            done.append(f"{t['engineers']} engineers")
        base["transfers"].remove(t)
    return done


# ---------------------------------------------------------------- loadout cargo
def soldier_base_and_craft(save, soldier):
    """The base the soldier lives in and the craft they are assigned to (or None)."""
    for b in save.bases:
        if any(s is soldier for s in b.get("soldiers") or []):
            ref = soldier.get("craft")
            if isinstance(ref, dict):
                for c in b.get("crafts") or []:
                    if (c.get("type"), c.get("id")) == (ref.get("type"), ref.get("id")):
                        return b, c
            return b, None
    return None, None


def load_onto_craft(base, craft, item_type, n=1) -> tuple[int, int]:
    """Put items on a craft, taking them from the base stores when there are any.
    Returns (taken from stores, created)."""
    have = int(items(base).get(item_type, 0))
    taken = min(have, n)
    set_item_count(base, item_type, have - taken)
    if craft.get("items") is None or not hasattr(craft.get("items"), "items"):
        craft["items"] = {}
    craft["items"][item_type] = int(craft["items"].get(item_type, 0)) + n
    return taken, n - taken
