"""Alien missions, mission sites and crashed UFOs: what the game rules offer and how to add
them to a save. The save layouts follow real saves (a port terror site, a crashed and a
landed UFO): a mission site stands alone, while every UFO belongs to an alien mission.

Ids come from the save's 'ids' counters like SavedGame::getId: the current value is used
and the counter moves on (a missing counter starts at 1)."""
from __future__ import annotations

import math
import random

# objective number of an alien mission rule -> what it does (AlienMission / MissionObjective)
OBJECTIVES = {
    0: "UFO flights for score (research, harvest, abduction...)",
    1: "Infiltration: makes a country sign a pact, then builds an alien base",
    2: "Builds an alien base",
    3: "Creates a mission site (terror, ship attack, artifact...)",
    4: "Retaliation: hunts for an X-COM base",
    5: "Supplies an alien base",
}


def next_id(state, name) -> int:
    ids = state.get("ids")
    if ids is None:
        state["ids"] = ids = {}
    n = int(ids.get(name, 1))
    ids[name] = n + 1
    return n


# ------------------------------------------------------------------ rules
def site_kinds(rs) -> list[dict]:
    """Mission sites the rules can create: [{deployment, texture, mission, marker, hours}]."""
    missions = rs.rules["alienMissions"]
    deps = rs.rules["alienDeployments"]
    direct = {}                                # deployment named in a mission's waves -> mission
    for mt, m in missions.items():
        for w in m.get("waves") or []:
            if w.get("ufo") in deps and w.get("ufo") not in rs.rules["ufos"]:
                direct.setdefault(w["ufo"], mt)
    by_texture = {}                            # site texture -> missions whose zones use it
    for r in rs.rules["regions"].values():
        zones = r.get("missionZones") or []
        for mt, m in missions.items():
            if int(m.get("objective", 0)) != 3 or mt in direct.values():
                continue
            z = m.get("spawnZone")
            if z is None or not 0 <= int(z) < len(zones):
                continue
            for area in zones[int(z)] or []:
                if len(area) > 4:
                    by_texture.setdefault(int(area[4]), [])
                    if mt not in by_texture[int(area[4])]:
                        by_texture[int(area[4])].append(mt)
    fallback = next((mt for mt, m in missions.items() if int(m.get("objective", 0)) == 3), None)
    out = []
    for tid, tex in sorted(rs.globe_textures.items(), reverse=True):
        if tid >= 0:
            continue
        for dep in (tex.get("deployments") or {}):
            d = deps.get(dep)
            if not d:
                continue
            mission = direct.get(dep) or (by_texture.get(tid) or [fallback])[0]
            if not mission:
                continue
            dur = d.get("duration") or [4, 10]
            out.append({"deployment": dep, "texture": tid, "mission": mission,
                        "marker": d.get("markerName", "STR_TERROR_SITE"),
                        "hours": int(round((int(dur[0]) + int(dur[-1])) / 2))})
    return out


def races(rs) -> list[str]:
    """Races a mission can use (TFTD's *_UNDERWATER variants are picked by the game itself)."""
    return [r for r in rs.rules["alienRaces"] if not r.endswith("_UNDERWATER")]


def default_race(rs, mission_type) -> str | None:
    """The race with the highest weight in the mission's first race table."""
    weights = rs.get("alienMissions", mission_type).get("raceWeights") or {}
    if weights:
        table = weights[sorted(weights, key=lambda k: int(k))[0]] or {}
        if table:
            return max(table, key=lambda r: table[r])
    rl = races(rs)
    return rl[0] if rl else None


def ufo_types(rs) -> list[str]:
    return list(rs.rules["ufos"])


def region_at(rs, lon, lat) -> str | None:
    """The region whose areas (degrees, latitude negative = north as in the save) hold the point."""
    lo, la = math.degrees(lon) % 360, math.degrees(lat)
    for rt, r in rs.rules["regions"].items():
        for a in r.get("areas") or []:
            if len(a) < 4 or not a[2] <= la <= a[3]:
                continue
            if (a[0] <= lo <= a[1]) if a[0] <= a[1] else (lo >= a[0] or lo <= a[1]):
                return rt
    return None


def _ufo_mission(rs, ufo):
    """A plain score mission (objective 0) that flies this UFO, else any objective-0 mission."""
    plain = [(mt, m) for mt, m in rs.rules["alienMissions"].items() if int(m.get("objective", 0)) == 0]
    for mt, m in plain:
        for w in m.get("waves") or []:
            if w.get("ufo") == ufo:
                return mt, w.get("trajectory", "P0")
    return (plain[0][0], "P0") if plain else (next(iter(rs.rules["alienMissions"]), None), "P0")


# ------------------------------------------------------------------ spawning
def spawn_site(state, kind, lon, lat, race, hours, detected=True) -> dict:
    site = {"lon": float(lon), "lat": float(lat), "id": next_id(state, kind["marker"]),
            "type": kind["mission"], "deployment": kind["deployment"], "texture": kind["texture"],
            "secondsRemaining": int(hours * 3600), "race": race, "detected": bool(detected)}
    if state.get("missionSites") is None:
        state["missionSites"] = []
    state["missionSites"].append(site)
    return site


def spawn_crashed_ufo(rs, state, ufo, lon, lat, race, hours, detected=True) -> dict:
    """A crashed UFO plus a placeholder alien mission that owns it. The mission has sent all
    its waves and its next-wave countdown is far away, so it launches nothing else; once the
    UFO is recovered or its timer runs out the mission has no UFOs left and ends."""
    mtype, traj = _ufo_mission(rs, ufo)
    waves = rs.get("alienMissions", mtype).get("waves") or []
    region = region_at(rs, lon, lat) or next(iter(rs.rules["regions"]), "")
    mission = {"type": mtype, "region": region, "race": race, "nextWave": len(waves),
               "nextUfoCounter": 0, "spawnCountdown": 1_000_000, "liveUfos": 1,
               "uniqueID": next_id(state, "ALIEN_MISSIONS"), "missionSiteZone": -1}
    if state.get("alienMissions") is None:
        state["alienMissions"] = []
    state["alienMissions"].append(mission)
    dmax = int(rs.get("ufos", ufo).get("damageMax", 100))
    u = {"lon": float(lon), "lat": float(lat), "id": next_id(state, "STR_UFO"),
         "speedLon": 0, "speedLat": 0, "speedRadian": 0, "speed": 0, "type": ufo,
         "crashId": next_id(state, "STR_CRASH_SITE"), "damage": max(1, (dmax + 1) // 2),
         "altitude": "STR_GROUND", "direction": "STR_NONE_UC", "status": 2,
         "detected": bool(detected), "hyperDetected": bool(detected),
         "secondsRemaining": int(hours * 3600), "mission": mission["uniqueID"],
         "trajectory": traj, "trajectoryPoint": 0, "fireCountdown": 0, "escapeCountdown": 0}
    if state.get("ufos") is None:
        state["ufos"] = []
    state["ufos"].append(u)
    return u


def random_crash_hours() -> int:
    return random.randint(24, 72)


# ------------------------------------------------------------------ status
def mission_status(rs, m, state) -> str:
    waves = rs.get("alienMissions", m.get("type")).get("waves") or []
    n, total = int(m.get("nextWave", 0)), len(waves)
    live = int(m.get("liveUfos", 0))
    flying = sum(1 for u in state.get("ufos") or [] if u.get("mission") == m.get("uniqueID"))
    parts = []
    if n < total:
        parts.append(f"wave {n + 1} of {total} due in {int(m.get('spawnCountdown', 0)) / 60:.1f} h")
    else:
        parts.append(f"all {total} waves sent")
    if live:
        parts.append(f"{live} UFO(s) still out ({flying} in the save)")
    elif n >= total:
        parts.append("finished: sends nothing more")
    return "; ".join(parts)


# ------------------------------------------------------------------ editing UFOs, sites, missions
def damage_range(rs, ufo) -> tuple[int, int]:
    """Damage allowed for this UFO's state: flying below half (more would mean down), downed
    from half up, never the full damageMax (that destroys it)."""
    dmax = int(rs.get("ufos", ufo.get("type")).get("damageMax", 100))
    half = (dmax + 1) // 2
    return (half, max(half, dmax - 1)) if int(ufo.get("status", 0)) == 2 else (0, max(0, half - 1))


def set_ufo_damage(rs, ufo, dmg) -> int:
    lo, hi = damage_range(rs, ufo)
    ufo["damage"] = max(lo, min(hi, int(dmg)))
    return ufo["damage"]


def crash_ufo(rs, state, ufo, hours) -> dict:
    """Bring a flying or landed UFO down where it is, as if shot down: the layout of a
    crashed UFO in a real save. It stays in its mission, which keeps it as a live UFO."""
    if int(ufo.get("status", 0)) == 2:
        return ufo
    ufo.pop("landId", None)
    ufo.pop("dest", None)
    ufo.update({"speedLon": 0, "speedLat": 0, "speedRadian": 0, "speed": 0,
                "altitude": "STR_GROUND", "direction": "STR_NONE_UC", "status": 2,
                "secondsRemaining": int(hours * 3600)})
    if "id" not in ufo:                      # undetected UFOs have no id yet
        ufo["id"] = next_id(state, "STR_UFO")
    if "crashId" not in ufo:
        ufo["crashId"] = next_id(state, "STR_CRASH_SITE")
    dmax = int(rs.get("ufos", ufo.get("type")).get("damageMax", 100))
    ufo["damage"] = max(int(ufo.get("damage", 0)), (dmax + 1) // 2)
    return ufo


def target_ref(rs, kind, thing) -> tuple:
    """(type, id) a craft's destination uses for this thing."""
    if kind == "ufo":
        return "STR_UFO", thing.get("id")
    marker = rs.get("alienDeployments", thing.get("deployment")).get("markerName")
    return marker or ("STR_ALIEN_BASE" if kind == "base" else "STR_TERROR_SITE"), thing.get("id")


def recall_crafts(save, ref) -> int:
    """Crafts heading for a removed target go home, as the game does when a target vanishes."""
    n = 0
    if ref[1] is None:
        return 0
    for b in save.bases:
        for c in b.get("crafts") or []:
            d = c.get("dest")
            if isinstance(d, dict) and (d.get("type"), d.get("id")) == ref:
                c["dest"] = {"lon": b.get("lon"), "lat": b.get("lat"), "type": "STR_BASE", "id": 0}
                n += 1
    return n


def delete_thing(rs, save, kind, thing) -> int:
    """Remove a UFO, mission site or alien base. A UFO also leaves its mission's live count.
    Returns how many crafts were sent home."""
    st = save.state
    key = {"ufo": "ufos", "site": "missionSites", "base": "alienBases"}[kind]
    lst = st.get(key) or []
    for i, t in enumerate(lst):
        if t is thing:
            del lst[i]
            break
    if kind == "ufo":
        for m in st.get("alienMissions") or []:
            if m.get("uniqueID") == thing.get("mission"):
                m["liveUfos"] = max(0, int(m.get("liveUfos", 0)) - 1)
    return recall_crafts(save, target_ref(rs, kind, thing))


def delete_mission(rs, save, mission) -> tuple[int, int]:
    """Remove an alien mission and every UFO it has out. Returns (UFOs removed, crafts sent home)."""
    st = save.state
    ufos = [u for u in st.get("ufos") or [] if u.get("mission") == mission.get("uniqueID")]
    crafts = sum(delete_thing(rs, save, "ufo", u) for u in ufos)
    lst = st.get("alienMissions") or []
    for i, m in enumerate(lst):
        if m is mission:
            del lst[i]
            break
    return len(ufos), crafts


def move_thing(thing, lon, lat):
    """Move a UFO, site or alien base. A flying UFO gets its heading recomputed towards its
    destination (MovingTarget::calculateSpeed), so it still gets there."""
    thing["lon"], thing["lat"] = float(lon), float(lat)
    d = thing.get("dest")
    sr = float(thing.get("speedRadian", 0) or 0)
    if isinstance(d, dict) and sr > 0 and int(thing.get("status", 0)) == 0:
        dlo, dla = float(d.get("lon", 0)), float(d.get("lat", 0))
        x = math.sin(dlo - lon) * math.cos(dla)
        y = math.cos(lat) * math.sin(dla) - math.sin(lat) * math.cos(dla) * math.cos(dlo - lon)
        n = math.hypot(x, y)
        if n > 1e-12:
            thing["speedLat"] = y / n * sr
            thing["speedLon"] = x / n * sr / math.cos(lat + thing["speedLat"])
