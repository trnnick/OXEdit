"""Edit operations on a loaded save. Pure functions on the YAML tree + ruleset."""
from __future__ import annotations

from .rules import STATS


# ---------------------------------------------------------------- soldiers
def all_soldiers(save):
    for b in save.bases:
        for s in b.get("soldiers") or []:
            yield b, s


def stat_warnings(soldier, limits) -> dict[str, str]:
    out = {}
    cur = soldier.get("currentStats", {})
    for s in STATS:
        mn, _, cap = limits[s]
        v = int(cur.get(s, 0))
        if cap and v > cap + 2:          # the game itself can overshoot by a point or two
            out[s] = f"above the cap ({cap})"
        elif v < mn and s not in ("psiSkill",):
            out[s] = f"below the recruit minimum ({mn})"
    return out


# ---------------------------------------------------------------- crafts
def craft_limits(rs, craft) -> dict:
    r = rs.get("crafts", craft.get("type"))
    return {"fuel": int(r.get("fuelMax", 0)), "damage": int(r.get("damageMax", 0))}


def weapon_ammo_max(rs, weapon_type) -> int:
    return int(rs.get("craftWeapons", weapon_type).get("ammoMax", 0))


def ready_craft(rs, craft):
    """Refuel, repair and rearm to the rule maximums; mark ready if it is at base."""
    lim = craft_limits(rs, craft)
    craft["fuel"] = lim["fuel"]
    craft["damage"] = 0
    for w in craft.get("weapons") or []:
        if isinstance(w, dict) and w.get("type"):
            w["ammo"] = weapon_ammo_max(rs, w["type"])
    if craft.get("status") in ("STR_REFUELLING", "STR_REPAIRS", "STR_REARMING"):
        craft["status"] = "STR_READY"


# ---------------------------------------------------------------- facilities
def finish_facility(fac):
    if "buildTime" in fac:
        del fac["buildTime"]


def finish_all_construction(base) -> int:
    n = 0
    for f in base.get("facilities") or []:
        if "buildTime" in f:
            finish_facility(f)
            n += 1
    return n


# ---------------------------------------------------------------- research
def discovered(save) -> list:
    if save.state.get("discovered") is None:
        save.state["discovered"] = []
    return save.state["discovered"]


def add_discovered(save, rs, topic: str) -> list[str]:
    """Mark a topic researched, plus one free topic from getOneFree (as the game does)."""
    disc = discovered(save)
    added = []
    if topic not in disc:
        disc.append(topic)
        added.append(topic)
    for free in rs.get("research", topic).get("getOneFree") or []:
        if free not in disc:
            disc.append(free)
            added.append(free)
            break
    return added


def complete_research(save, rs, base, project) -> list[str]:
    """Finish an in-progress project: scientists return to the base pool."""
    base["research"].remove(project)
    base["scientists"] = int(base.get("scientists", 0) or 0) + int(project.get("assigned", 0) or 0)
    return add_discovered(save, rs, project["project"])


def unlocked_topics(save, rs) -> set[str]:
    disc = set(discovered(save))
    out = set()
    for t in disc:
        out.update(rs.get("research", t).get("unlocks") or [])
    return out


def missing_dependencies(save, rs, topic) -> list[str]:
    disc = set(discovered(save))
    r = rs.get("research", topic)
    if topic in unlocked_topics(save, rs):
        deps = []
    else:
        deps = [d for d in r.get("dependencies") or [] if d not in disc]
    deps += [d for d in r.get("requires") or [] if d not in disc]
    return deps


def in_progress(save) -> set[str]:
    return {p.get("project") for b in save.bases for p in b.get("research") or []}


def available_topics(save, rs, include_locked=False) -> list[str]:
    disc = set(discovered(save))
    busy = in_progress(save)
    out = []
    for name in rs.rules["research"]:
        if name in disc or name in busy:
            continue
        if include_locked or not missing_dependencies(save, rs, name):
            out.append(name)
    return sorted(out, key=lambda n: rs.tr(n))


# ---------------------------------------------------------------- production
def finish_production(rs, prod):
    """Set progress so the game completes the whole order on its next hourly update."""
    t = int(rs.get("manufacture", prod.get("item")).get("time", 0))
    if t <= 0:
        return
    amount = int(prod.get("amount", 1) or 1)
    prod["spent"] = max(int(prod.get("spent", 0) or 0), t * amount - 1)


# --- wounds -------------------------------------------------------------------
# The game writes "recovery" (days left in sick bay) only when it is above 0.
# Older OXEdit versions wrote "woundRecovery", which the game ignores.
def wound_days(soldier) -> int:
    v = soldier.get("recovery", soldier.get("woundRecovery", 0)) or 0
    try:
        return int(float(v) + 0.999)
    except (TypeError, ValueError):
        return 0


def set_wound_days(soldier, days: int):
    soldier.pop("woundRecovery", None)
    if days > 0:
        soldier["recovery"] = int(days)
    else:
        soldier.pop("recovery", None)


def heal_all(soldiers) -> int:
    n = 0
    for s in soldiers:
        if wound_days(s) > 0 or "woundRecovery" in s:
            set_wound_days(s, 0)
            n += 1
    return n
