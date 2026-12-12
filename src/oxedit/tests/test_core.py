"""Core tests. Run: python -m oxedit.tests.test_core  (from the project folder).
Uses Test.sav (xcom1), Text2.sav (xcom2), Game/ and Mods/ from the project folder."""
import re
import os
import random
from pathlib import Path

from ruamel.yaml import YAML

from oxedit import ops
from oxedit.graphics import Graphics
from oxedit.growth import simulate_mission, train_psi_month
from oxedit.rules import load_ruleset
from oxedit.savefile import SaveGame

# Test data (an OpenXcom install in Game/, mods in Mods/, sample saves) is not part of the
# repository: set OXEDIT_TEST_DATA to its folder, or keep it in the repository folder or the one above.
_REPO = Path(__file__).resolve().parents[3]
ROOT = Path(os.environ.get("OXEDIT_TEST_DATA") or
            next((d for d in (_REPO, _REPO.parent) if (d / "Game").is_dir()), _REPO))
GAME, USER = ROOT / "Game", ROOT     # ROOT/Mods stands in for <user>/mods


def load(name):
    s = SaveGame.load(ROOT / name)
    return s, load_ruleset(s.game, s.mod_ids, GAME, USER)


def test_roundtrip():
    y = YAML(typ="safe")
    for f in ("Test.sav", "Text2.sav"):
        s = SaveGame.load(ROOT / f)
        orig = (ROOT / f).read_text(encoding="utf-8-sig")
        assert list(y.load_all(orig)) == list(y.load_all(s.dumps())), f


def test_games_and_mods():
    s1, r1 = load("Test.sav")
    s2, r2 = load("Text2.sav")
    assert (s1.game, s2.game) == ("xcom1", "xcom2")
    assert not r1.missing and not r2.missing
    assert "STR_THUNDERSTORM" in r1.rules["crafts"] and "STR_THUNDERSTORM" not in r2.rules["crafts"]


def test_edits_survive_save(tmp=ROOT / "_test_out.sav"):
    s, rs = load("Test.sav")
    s.funds = 123456789
    b = s.bases[0]
    b["facilities"][-1]["buildTime"] = 5
    ops.finish_all_construction(b)
    craft = b["crafts"][1]
    craft["fuel"] = 1
    ops.ready_craft(rs, craft)
    proj = b["research"][0]
    topic = proj["project"]
    ops.complete_research(s, rs, b, proj)
    s.save(tmp, backup=False)
    t = SaveGame.load(tmp)
    tmp.unlink()
    assert t.funds == 123456789
    assert all("buildTime" not in f for f in t.bases[0]["facilities"])
    assert t.bases[0]["crafts"][1]["fuel"] == rs.get("crafts", craft["type"])["fuelMax"]
    assert topic in t.state["discovered"]


def test_growth_respects_caps():
    _, rs = load("Test.sav")
    rule = rs.soldier_rule()
    caps = {k: int(v) for k, v in rule["statCaps"].items()}
    stats = {k: int(v) for k, v in rule["minStats"].items()}
    rng = random.Random(1)
    exp = {"firing": 12, "reactions": 12, "bravery": 10, "melee": 4, "throwing": 2}
    for _ in range(200):
        simulate_mission(stats, caps, exp, rng)
    for k in ("firing", "reactions", "tu", "health", "strength", "stamina"):
        assert caps[k] <= stats[k] <= caps[k] + 6, (k, stats[k])
    assert stats["bravery"] % 10 == 0 and stats["bravery"] <= caps["bravery"] + 9
    for _ in range(24):
        train_psi_month(stats, rule, rng)
    assert 50 < stats["psiSkill"] <= caps["psiSkill"]


def test_graphics():
    for f in ("Test.sav", "Text2.sav"):
        s, rs = load(f)
        g = Graphics(rs)
        sol = s.bases[0]["soldiers"][0]
        assert g.paperdoll(sol["armor"], sol.get("gender", 0), sol.get("look", 0)) is not None, f
        assert g.inventory_view(sol).size == (320, 200)
        assert g.craft_icon(s.bases[0]["crafts"][0]["type"]) is not None, f
        assert g.rank_icon(0) is not None


def test_base_logistics():
    from oxedit import baseops as BO
    for f in ("Test.sav", "Text2.sav"):
        s, rs = load(f)
        b = s.bases[0]
        busy, total = BO.scientists(b)
        assert 0 <= busy <= total
        used, cap = BO.quarters(rs, b)
        if BO.can_add_soldier(rs, b) is None:
            n = len(b["soldiers"])
            sol = BO.new_soldier(s, rs, b, random.Random(1))
            assert len(b["soldiers"]) == n + 1 and BO.quarters(rs, b)[0] == used + 1
            lim = rs.stat_limits()
            assert all(lim[k][0] <= sol["currentStats"][k] <= max(lim[k][0], lim[k][1]) for k in ("tu", "health"))
        hu, hc = BO.hangars(rs, b)
        assert (BO.can_add_craft(rs, b) is None) == (hu < hc)
        lay = []
        for t, slot in (("STR_GRENADE", "STR_BELT"),) * 2:
            if rs.get("items", t):
                x, y = BO.free_position(rs, lay, slot, t)
                lay.append({"itemType": t, "slot": slot, "slotX": x, "slotY": y})
        assert not BO.check_layout(rs, lay)
        SaveGame.load  # round trip after edits
        s.dumps()


def test_battle():
    from oxedit import battle as B
    s, rs = load("TestBattle.sav")
    us = B.units(s)
    dead = [u for u in us if u["status"] == B.DEAD and u["faction"] == 1]
    u = dead[0]
    B.revive(rs, s, u)
    assert u["status"] == 0 and u["health"] > 0 and not B.body_items(s, u)
    B.stun(rs, s, u)
    assert u["status"] == B.UNCONSCIOUS and B.body_items(s, u)
    B.unstun(rs, s, u)
    assert u["status"] == 0 and not B.body_items(s, u)
    B.kill(rs, s, u)
    assert u["status"] == B.DEAD and u["health"] == 0 and B.body_items(s, u)
    x = [v for v in us if v["faction"] == 0 and v["status"] == B.DEAD][0]
    B.revive(rs, s, x)
    assert B.geo_soldier(s, x) in [y for b in s.bases for y in b.get("soldiers") or []]
    s.dumps()


def test_crafts_facilities_research():
    from oxedit import baseops as BO
    for f in ("Test.sav", "Text2.sav"):
        s, rs = load(f)
        b = s.bases[0]
        lift = next(x for x in b["facilities"] if rs.get("facilities", x["type"]).get("lift"))
        assert BO.facility_in_use(rs, b, lift)
        # a hangar with a craft in it names the craft while hangars are full
        hang = next(x for x in b["facilities"] if id(x) in BO.hangar_crafts(rs, b))
        if BO.hangars(rs, b)[0] >= BO.hangars(rs, b)[1]:
            assert "parked" in BO.facility_in_use(rs, b, hang)
        c = b["crafts"][0]
        before = sum(BO.items(b).values())
        BO.delete_craft(s, rs, b, c)
        assert c not in b["crafts"] and not BO.soldiers_on_craft(b, c)
        assert sum(BO.items(b).values()) >= before
        free = next(x for x in b["facilities"] if BO.facility_in_use(rs, b, x) is None
                    and int(rs.get("facilities", x["type"]).get("size", 1)) == 1)
        BO.remove_facility(b, free)
        spot = next((x, y) for y in range(6) for x in range(6)
                     if BO.can_place(rs, b, "STR_LABORATORY", x, y) is None)
        n = BO.labs(rs, b)[1]
        BO.place_facility(rs, b, "STR_LABORATORY", *spot)
        assert BO.labs(rs, b)[1] == n + int(rs.get("facilities", "STR_LABORATORY")["labs"])
        idle = int(b.get("scientists", 0))
        topic = BO.buildable_facilities(rs) and next(iter(rs.rules["research"]))
        p = BO.start_research(s, rs, b, topic, 5, random.Random(2))
        assert int(b["scientists"]) == idle - min(5, idle) and p["spent"] == 0
        BO.cancel_research(b, p)
        assert int(b["scientists"]) == idle
        s.dumps()


def test_weapons_world_terrain():
    from oxedit import baseops as BO, geo
    from oxedit.battlemap import TerrainRenderer
    s, rs = load("Test.sav")
    b = s.bases[0]
    c = b["crafts"][0]
    old = c["weapons"][0]["type"]
    launcher = rs.get("craftWeapons", old).get("launcher")
    n = int(BO.items(b).get(launcher, 0))
    BO.set_craft_weapon(rs, b, c, 0, "STR_STINGRAY")
    assert c["weapons"][0]["type"] == "STR_STINGRAY" and int(BO.items(b).get(launcher, 0)) == n + 1
    polys = geo.load_polygons(rs)
    assert all(geo.on_land(polys, x["lon"], x["lat"]) for x in s.bases)
    geo.relocate_base(b, 0.6, -0.8)
    assert b["lon"] == 0.6 and all(k["lon"] == 0.6 for k in b["crafts"] if k.get("status") != "STR_OUT")
    s.dumps()
    s, rs = load("TestBattle.sav")
    t = TerrainRenderer(rs, Graphics(rs), s.state["battleGame"])
    assert len(t.tiles) == int(s.state["battleGame"]["totalTiles"]) and t.level(0).getbbox()


def test_transfers_and_revive_faction():
    from oxedit import baseops as BO, battle as B
    s, rs = load("Test.sav")
    b = s.bases[0]
    b["transfers"] = [{"itemId": "STR_RIFLE", "itemQty": 4, "hours": 30}, {"engineers": 3, "hours": 30}]
    n, e = int(BO.items(b).get("STR_RIFLE", 0)), int(b.get("engineers", 0))
    BO.deliver_transfers(b)
    assert int(BO.items(b)["STR_RIFLE"]) == n + 4 and int(b["engineers"]) == e + 3 and not b["transfers"]
    s, rs = load("TestBattle.sav")
    u = next(x for x in B.units(s) if x["status"] == B.DEAD and x["faction"] == 1)
    u["originalFaction"], u["faction"] = 1, 0
    B.revive(rs, s, u)
    assert u["faction"] == 1 and "originalFaction" not in u


def test_corpse_types():
    from oxedit import battle as B
    s, rs = load("TestBattle.sav")
    assert not B.repair_bodies(rs, s)          # game-made bodies are left alone
    s2, rs2 = load("Text2.sav")
    u = {"genUnitArmor": "GILLMAN_ARMOR0"}
    assert B._corpse_types(rs2, u) == ["STR_GILLMAN_CORPSE"]     # TFTD uses corpseItem
    assert rs2.get("items", "STR_GILLMAN_CORPSE").get("battleType") == 11


def test_spawn_missions(tmp=ROOT / "_test_spawn.sav"):
    from oxedit import missions as M
    # layouts compared with real saves: 26N1terror (site), 26N1 (crashed UFO)
    for f, real_site, real_ufo in (("Text2.sav", "26N1terror.sav", "26N1.sav"), ("Test.sav", None, None)):
        s, rs = load(f)
        kinds = M.site_kinds(rs)
        assert kinds
        st = s.state
        ufos0 = len(st.get("ufos") or [])
        terror0 = int((st.get("ids") or {}).get(kinds[0]["marker"], 1))
        site = M.spawn_site(st, kinds[0], 5.88, -1.07, M.default_race(rs, kinds[0]["mission"]), 8)
        assert site["id"] == terror0 and st["ids"][kinds[0]["marker"]] == terror0 + 1
        ufo = M.ufo_types(rs)[1]
        u = M.spawn_crashed_ufo(rs, st, ufo, 0.2, -0.9, M.races(rs)[0], 30)
        m = st["alienMissions"][-1]
        assert u["mission"] == m["uniqueID"] and m["liveUfos"] == 1 and u["status"] == 2
        assert m["nextWave"] == len(rs.get("alienMissions", m["type"])["waves"])
        assert u["damage"] * 2 >= int(rs.get("ufos", ufo)["damageMax"])
        if real_site:
            rsite = SaveGame.load(ROOT / real_site).state["missionSites"][0]
            assert set(site) == set(rsite)
            ref = SaveGame.load(ROOT / real_ufo).state     # skipped once the save no longer has a crash
            rufo = next((x for x in ref.get("ufos") or [] if x.get("status") == 2), None)
            if rufo is not None:
                assert set(u) == set(rufo)
                assert set(m) == set(ref["alienMissions"][0])
        s.save(tmp, backup=False)
        t = SaveGame.load(tmp)
        tmp.unlink()
        assert len(t.state["ufos"]) == ufos0 + 1 and t.state["missionSites"][-1]["deployment"] == kinds[0]["deployment"]


def test_edit_ufos_and_missions(tmp=ROOT / "_test_ufos.sav"):
    from oxedit import missions as M
    s, rs = load("Test.sav")
    st = s.state
    u = next(x for x in st["ufos"] if int(x.get("status", 0)) == 0)
    dmax = int(rs.get("ufos", u["type"])["damageMax"])
    assert M.set_ufo_damage(rs, u, dmax) < (dmax + 1) // 2          # flying: kept below half
    M.move_thing(u, 0.3, -0.8)                                    # heading recomputed towards dest
    assert (u["lon"], u["lat"]) == (0.3, -0.8) and u["speedRadian"] > 0
    crash0 = int(st["ids"]["STR_CRASH_SITE"])
    M.crash_ufo(rs, st, u, 30)
    assert u["status"] == 2 and u["crashId"] == crash0 and "dest" not in u and u["damage"] * 2 >= dmax
    assert M.set_ufo_damage(rs, u, dmax) == dmax - 1               # down: never destroyed
    # a craft chasing a UFO goes home when the UFO's mission is deleted
    craft = s.bases[0]["crafts"][0]
    craft["dest"] = {"lon": 0, "lat": 0, "type": "STR_UFO", "id": u["id"]}
    mission = next(m for m in st["alienMissions"] if m["uniqueID"] == u["mission"])
    n_ufos = sum(1 for x in st["ufos"] if x.get("mission") == mission["uniqueID"])
    assert M.delete_mission(rs, s, mission) == (n_ufos, 1)
    assert craft["dest"]["type"] == "STR_BASE" and mission not in st["alienMissions"]
    assert not any(x.get("mission") == mission["uniqueID"] for x in st["ufos"])
    s.save(tmp, backup=False)
    SaveGame.load(tmp)
    tmp.unlink()


def test_panic_and_autosave_format(tmp=ROOT / "_test_auto.asav"):
    from oxedit import battle as B
    s, rs = load("TestBattle.sav")
    u = B.units(s)[0]
    B.panic(u)
    assert u["morale"] == 0
    s.save(tmp, backup=False)                 # autosaves (.asav) use the same format
    t = SaveGame.load(tmp)
    tmp.unlink()
    assert B.units(t)[0]["morale"] == 0


def test_help_matches_readme():
    """The Help tab's text is the README's Features section; keep them the same."""
    readme = (_REPO / "README.md").read_text(encoding="utf-8")
    section = readme.split("## Features\n", 1)[1].split("\n---\n", 1)[0]
    # screenshots are left out of the Help tab: drop "![..](..)" lines and the blank line after them
    section = re.sub(r"!\[[^\n]*\)\n\n", "", section)
    res = (_REPO / "src" / "oxedit" / "resources" / "features.md").read_text(encoding="utf-8")
    assert section.strip() == res.strip(), "copy the README Features section to resources/features.md"
    from oxedit.app_help import features_html
    page = features_html(["World", "Battle", "Missions"])
    assert "href='tab:World'" in page and "href='tab:Missions'" in page


def test_wounds():
    from oxedit import ops
    s = {"recovery": 7}
    assert ops.wound_days(s) == 7
    assert ops.wound_days({"woundRecovery": 3}) == 3 and ops.wound_days({}) == 0
    ops.set_wound_days(s, 4); assert s == {"recovery": 4}
    assert ops.heal_all([s, {}]) == 1 and "recovery" not in s


def test_battle_wounds_and_psi():
    from oxedit import battle as B
    u = {"fatalWounds": [0, 1, 0, 0, 0, 0]}
    assert B.wounds(u)[1] == 1 and sum(B.wounds({})) == 0
    B.set_wound(u, 1, 0); assert not any(u["fatalWounds"])
    n = B.psi_numbers(80, 50)                  # PsiAttackBState::psiAttack
    assert n["attack"] == 80 and n["panic"] == 100 and n["mc"] == 120
    assert B.psi_numbers(30, 0)["panic"] == 40


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
