"""Battlescape save edits (the `battleGame:` section). Mirrors BattleUnit.cpp /
SavedBattleGame.cpp: status values, body items linked by `unit`, revival rules."""
from __future__ import annotations

from collections import Counter

FACTIONS = {0: "X-COM", 1: "Alien", 2: "Civilian"}
STATUS = {0: "Standing", 1: "Walking", 2: "Flying", 3: "Turning", 4: "Aiming",
          5: "Collapsing", 6: "Dead", 7: "Unconscious", 8: "Panicking",
          9: "Berserk", 10: "Ignore me"}
DEAD, UNCONSCIOUS = 6, 7
VIP_WORDS = ("TECHNICIAN", "NAVIGATOR", "COMMANDER", "SQUAD_LEADER", "LEADER", "MEDIC", "ENGINEER")
VIP_RANKS = {"STR_LIVE_LEADER", "STR_LIVE_COMMANDER", "STR_LIVE_NAVIGATOR",
             "STR_LIVE_ENGINEER", "STR_LIVE_MEDIC", "STR_LIVE_TECHNICIAN", "STR_LIVE_SQUAD_LEADER"}


def battle(save):
    return save.state.get("battleGame")


def units(save):
    return (battle(save) or {}).get("units") or []


def items(save):
    b = battle(save)
    if b.get("items") is None:
        b["items"] = []
    return b["items"]


def is_soldier(u) -> bool:
    return int(u.get("id", 0)) < 1000000 and u.get("genUnitType") in (None, "SOLDIER") or "geoscapeSoldier" in u


def is_large(rs, u) -> bool:
    return int(rs.get("armors", u.get("genUnitArmor")).get("size", 1) or 1) > 1


def unit_name(rs, save, u) -> str:
    if is_soldier(u):
        s = geo_soldier(save, u)
        if s:
            return str(s.get("name"))
    return rs.tr(u.get("genUnitType", "?"))


def geo_soldier(save, u):
    """The geoscape soldier record (bases first, then the memorial, like SavedGame::getSoldier)."""
    for base in save.state.get("bases") or []:
        for s in base.get("soldiers") or []:
            if s.get("id") == u.get("id"):
                return s
    for s in save.state.get("deadSoldiers") or []:
        if s.get("id") == u.get("id"):
            return s
    return None


def _undo_memorial(save, u):
    """A soldier who died during this mission is already in deadSoldiers; put them back
    in the base the rest of the squad comes from."""
    dead = save.state.get("deadSoldiers") or []
    s = next((d for d in dead if d.get("id") == u.get("id")), None)
    if s is None:
        return
    squad = {v.get("id") for v in units(save) if int(v.get("id", 0)) < 1000000}
    bases = save.state.get("bases") or []
    home = next((b for b in bases if any(x.get("id") in squad for x in b.get("soldiers") or [])), bases[0] if bases else None)
    if home is None:
        return
    dead.remove(s)
    s.pop("death", None)
    if home.get("soldiers") is None:
        home["soldiers"] = []
    home["soldiers"].append(s)


def unit_rank(rs, u):
    return rs.get("units", str(u.get("genUnitType", ""))).get("rank")


def is_vip(rs, u) -> bool:
    t = str(u.get("genUnitType", ""))
    rank = rs.get("units", t).get("rank")
    return rank in VIP_RANKS or (rank is None and any(w in t for w in VIP_WORDS))


# ------------------------------------------------------------------ limits
def max_stats(rs, save, u) -> dict:
    """Max tu / health / energy / morale and armor for a unit."""
    if is_soldier(u):
        s = geo_soldier(save, u) or {}
        st = s.get("currentStats") or {}
        out = {"tu": st.get("tu", u.get("tu")), "health": st.get("health", u.get("health")),
               "energy": st.get("stamina", u.get("energy"))}
    else:
        st = rs.get("units", u.get("genUnitType")).get("stats") or {}
        out = {"tu": st.get("tu", u.get("tu")), "health": st.get("health", u.get("health")),
               "energy": st.get("stamina", u.get("energy"))}
    a = rs.get("armors", u.get("genUnitArmor"))
    side = a.get("sideArmor", 0)
    out["armor"] = [a.get("frontArmor", 0), side + int(a.get("leftArmorDiff", 0) or 0), side,
                    a.get("rearArmor", 0), a.get("underArmor", 0)] if a else list(u.get("armor") or [])
    out["morale"] = 100
    # never lower than what the save already has (difficulty bonuses, mods)
    for k in ("tu", "health", "energy"):
        out[k] = max(int(out[k] or 0), int(u.get(k, 0) or 0))
    return out


# ------------------------------------------------------------------ body items
def body_items(save, u):
    return [i for i in items(save) if i.get("unit") == u.get("id")]


def _next_item_id(save) -> int:
    return max((int(i.get("id", 0)) for i in items(save)), default=-1) + 1


def _corpse_types(rs, u) -> list[str]:
    """Body item(s) as Armor::load sets them: corpseItem (used by TFTD) wins, else
    corpseBattle (one per tile for large units)."""
    a = rs.get("armors", u.get("genUnitArmor"))
    if a.get("corpseItem"):
        return [str(a["corpseItem"])]
    c = a.get("corpseBattle") or []
    return [str(x) for x in c] if c else ["STR_CORPSE"]


def repair_bodies(rs, save) -> list:
    """Fix body items whose type is not the unit's corpse (made by older editor
    versions); the debriefing only recovers a stunned alien from its real corpse item."""
    fixed = []
    for u in units(save):
        want = _corpse_types(rs, u)
        bodies = body_items(save, u)
        if sorted(str(b.get("type")) for b in bodies) == sorted(want[:len(bodies)]) or                 {str(b.get("type")) for b in bodies} <= set(want):
            continue                       # right pieces, maybe in another order
        for it, t in zip(bodies, want):
            if it.get("type") != t and rs.get("items", t):
                fixed.append((u, it.get("type"), t))
                it["type"] = t
    return fixed


def _drop_inventory(save, u):
    """Unit falls: what it carries lands on its tile (as BattleUnit::kill/knockOut do)."""
    pos = list(u.get("position") or [0, 0, 0])
    for it in items(save):
        if it.get("owner") == u.get("id"):
            it.pop("owner", None)
            it["inventoryslot"] = "STR_GROUND"
            it["inventoryX"] = 0
            it["inventoryY"] = 0
            it["position"] = list(pos)


def _place_body(rs, save, u):
    if body_items(save, u):
        return
    x, y, z = (list(u.get("position") or [0, 0, 0]) + [0, 0, 0])[:3]
    types = _corpse_types(rs, u)
    offsets = [(0, 0), (1, 0), (0, 1), (1, 1)] if len(types) > 1 else [(0, 0)]
    nid = _next_item_id(save)
    for n, (t, (dx, dy)) in enumerate(zip(types, offsets)):
        items(save).append({"id": nid + n, "type": t, "unit": u["id"], "inventoryslot": "STR_GROUND",
                            "inventoryX": 0, "inventoryY": 0, "position": [x + dx, y + dy, z]})


def _remove_body(save, u):
    """Take the body off the map (or out of someone's hands); returns where it was."""
    where = None
    for it in body_items(save, u):
        pos = it.get("position")
        if pos and list(pos) != [-1, -1, -1] and where is None:
            where = list(pos)
        if where is None and it.get("owner") is not None:
            carrier = next((v for v in units(save) if v.get("id") == it.get("owner")), None)
            if carrier:
                where = list(carrier.get("position"))
        items(save).remove(it)
    return where


# ------------------------------------------------------------------ edits
def heal(rs, save, u):
    """Full health, TU, energy, armor and morale; no wounds, fire, stun or panic."""
    m = max_stats(rs, save, u)
    u["health"], u["tu"], u["energy"], u["morale"] = m["health"], m["tu"], m["energy"], 100
    if m["armor"]:
        u["armor"] = [int(v) for v in m["armor"]]
    u["fatalWounds"] = [0] * len(u.get("fatalWounds") or [0] * 6)
    u["fire"] = 0
    u["stunlevel"] = 0
    if int(u.get("status", 0)) in (8, 9):
        u["status"] = 0


def unstun(rs, save, u):
    u["stunlevel"] = 0
    if int(u.get("status", 0)) == UNCONSCIOUS:
        _wake(rs, save, u)


def _occupied(save):
    return {tuple(v.get("position")) for v in units(save)
            if int(v.get("status", 0)) not in (DEAD, UNCONSCIOUS) and v.get("position")}


def _free_tile_near(save, u):
    """Fallback spot when the body is gone: next to a standing unit of the same side."""
    w, l, _ = map_size(save)
    taken = _occupied(save)
    side = int(u.get("originalFaction", u.get("faction", 0)))
    anchors = [v for v in units(save) if int(v.get("faction", 0)) == side
               and int(v.get("status", 0)) not in (DEAD, UNCONSCIOUS)] or               [v for v in units(save) if int(v.get("status", 0)) not in (DEAD, UNCONSCIOUS)]
    for a in anchors:
        x, y, z = a["position"]
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1)):
            p = (x + dx, y + dy, z)
            if 0 <= p[0] < w and 0 <= p[1] < l and p not in taken:
                return list(p)
    return None


def _wake(rs, save, u):
    where = _remove_body(save, u)
    if not where:
        pos = list(u.get("position") or [-1, -1, -1])
        where = pos if pos != [-1, -1, -1] and tuple(pos) not in _occupied(save) else _free_tile_near(save, u)
    u["status"] = 0
    if where:
        u["position"] = where
    if int(u.get("health", 0)) <= 0:
        u["health"] = 1


def revive(rs, save, u, full_heal=True):
    """Bring a dead or unconscious unit back, standing where its body lies."""
    if full_heal:
        heal(rs, save, u)
    elif int(u.get("health", 0)) <= 0:
        u["health"] = max(1, max_stats(rs, save, u)["health"] // 2)
    u["stunlevel"] = 0
    u["killedBy"] = 0
    if u.get("originalFaction") is not None:      # died mind-controlled: back on its own side
        u["faction"] = int(u["originalFaction"])
        del u["originalFaction"]
    u["mindControllerID"] = 0
    if is_soldier(u):
        _undo_memorial(save, u)
    tus = u.get("tempUnitStatistics")
    if isinstance(tus, dict):
        tus["wasUnconcious"] = False
    _wake(rs, save, u)


def remove_psi(save, u):
    if u.get("originalFaction") is not None:
        u["faction"] = int(u["originalFaction"])
        del u["originalFaction"]
    u["mindControllerID"] = 0
    if int(u.get("status", 0)) in (8, 9):
        u["status"] = 0
    if int(u.get("morale", 100)) < 50:
        u["morale"] = 50


def panic(u):
    """Morale 0: at the start of the unit's next turn the game's morale check
    (BattleUnit::prepareNewTurn, chance 100 - 2 x morale) always fires: panic or berserk."""
    u["morale"] = 0


def stun(rs, save, u):
    if int(u.get("status", 0)) in (DEAD, UNCONSCIOUS):
        return
    u["stunlevel"] = max(int(u.get("health", 0)) + 10, int(u.get("stunlevel", 0)))
    u["status"] = UNCONSCIOUS
    _drop_inventory(save, u)
    _place_body(rs, save, u)


def kill(rs, save, u):
    if int(u.get("status", 0)) == DEAD:
        return
    was = int(u.get("status", 0))
    u["health"] = 0
    u["status"] = DEAD
    u["killedBy"] = 0
    if was != UNCONSCIOUS:
        _drop_inventory(save, u)
    _place_body(rs, save, u)


# ------------------------------------------------------------------ summary
def statistics(rs, save) -> dict:
    us = units(save)
    by = Counter((FACTIONS.get(int(u.get("faction", 0)), "?"), STATUS.get(int(u.get("status", 0)), "?"))
                 for u in us)
    alive_aliens = [u for u in us if int(u.get("faction")) == 1 and int(u.get("status")) not in (DEAD, UNCONSCIOUS)]
    species = Counter(rs.tr(u.get("genUnitType")) for u in alive_aliens)
    mc = [u for u in us if u.get("originalFaction") is not None and u.get("originalFaction") != u.get("faction")]
    return {"by": by, "alive_species": species, "mind_controlled": len(mc),
            "vip_alive": sum(1 for u in alive_aliens if is_vip(rs, u))}


def map_size(save):
    b = battle(save) or {}
    return int(b.get("width", 0)), int(b.get("length", 0)), int(b.get("height", 1))


def unit_position(save, u):
    """Where to draw a unit: its tile, or its body's tile (or carrier's) when on the ground/carried."""
    pos = list(u.get("position") or [-1, -1, -1])
    if pos != [-1, -1, -1] and int(u.get("status", 0)) not in (DEAD, UNCONSCIOUS):
        return pos
    for it in body_items(save, u):
        p = it.get("position")
        if p and list(p) != [-1, -1, -1]:
            return list(p)
        if it.get("owner") is not None:
            carrier = next((v for v in units(save) if v.get("id") == it["owner"]), None)
            if carrier:
                return list(carrier.get("position"))
    return pos if pos != [-1, -1, -1] else None


def move_unit(rs, save, u, pos):
    """Put a unit (or, if it is down, its body) on another tile of the map."""
    pos = [int(pos[0]), int(pos[1]), int(pos[2])]
    if int(u.get("status", 0)) in (DEAD, UNCONSCIOUS):
        bodies = body_items(save, u)
        if not bodies:
            _place_body_at(rs, save, u, pos)
            return
        offsets = [(0, 0), (1, 0), (0, 1), (1, 1)]
        for it, (dx, dy) in zip(bodies, offsets):
            it.pop("owner", None)
            it["inventoryslot"] = "STR_GROUND"
            it["position"] = [pos[0] + dx, pos[1] + dy, pos[2]]
    else:
        u["position"] = pos


def _place_body_at(rs, save, u, pos):
    old = u.get("position")
    u["position"] = list(pos)
    _place_body(rs, save, u)
    if old is not None and int(u.get("status", 0)) == DEAD:
        u["position"] = list(pos)


# ------------------------------------------------------------------ wounds and psi
# BattleUnit.h: enum UnitBodyPart {HEAD, TORSO, RIGHTARM, LEFTARM, RIGHTLEG, LEFTLEG}
BODY_PARTS = ["Head", "Torso", "R arm", "L arm", "R leg", "L leg"]


def wounds(u) -> list[int]:
    w = [int(v or 0) for v in (u.get("fatalWounds") or [])]
    return (w + [0] * 6)[:6]


def set_wound(u, part: int, n: int):
    w = wounds(u)
    w[part] = max(0, int(n))
    u["fatalWounds"] = w


def heal_soldier_wounds(rs, save) -> int:
    """Close the fatal wounds of living X-COM soldiers and give back the health they lost."""
    n = 0
    for u in units(save):
        if not is_soldier(u) or int(u.get("status", 0)) in (DEAD,):
            continue
        m = max_stats(rs, save, u)
        if any(wounds(u)) or int(u.get("health", 0)) < int(m["health"]):
            u["fatalWounds"] = [0] * 6
            u["health"] = m["health"]
            n += 1
    return n


def psi_stats(rs, save, u) -> tuple[int, int]:
    """Base psiStrength and psiSkill as BattleUnit builds them: the soldier's
    currentStats (or the unit rule's stats) plus the armor's stats."""
    st = ((geo_soldier(save, u) or {}).get("currentStats") if is_soldier(u)
          else rs.get("units", u.get("genUnitType")).get("stats")) or {}
    a = rs.get("armors", u.get("genUnitArmor")).get("stats") or {}
    return (int(st.get("psiStrength", 0) or 0) + int(a.get("psiStrength", 0) or 0),
            int(st.get("psiSkill", 0) or 0) + int(a.get("psiSkill", 0) or 0))


def psi_numbers(strength, skill) -> dict:
    """PsiAttackBState::psiAttack: success when attack - distance + 0..55 > defense
    (+20 defense against mind control)."""
    attack = strength * skill / 50.0
    defense = strength + (10.0 + skill / 5.0 if skill > 0 else 10.0)
    return {"attack": attack, "panic": defense, "mc": defense + 20}
