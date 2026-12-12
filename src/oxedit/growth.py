"""Soldier stat growth, following OpenXcom's own rules
(BattleUnit::postMissionProcedures, BattleUnit::improveStat, Soldier::trainPsi)."""
from __future__ import annotations

import random

# Experience levels offered in the UI -> experience points earned in one mission
EXP_LEVELS = {"none": 0, "light": 2, "moderate": 4, "good": 8, "heavy": 12}
EXP_STATS = ["firing", "reactions", "throwing", "melee", "bravery", "psiSkill", "psiStrength"]

RANK_NAMES = ["Rookie", "Squaddie", "Sergeant", "Captain", "Colonel", "Commander"]


def improve_stat(exp: int, rng: random.Random, average=False) -> int:
    if exp > 10:
        lo, hi = 2, 6
    elif exp > 5:
        lo, hi = 1, 4
    elif exp > 2:
        lo, hi = 1, 3
    elif exp > 0:
        lo, hi = 0, 1
    else:
        return 0
    return round((lo + hi) / 2) if average else rng.randint(lo, hi)


def _roll(rng, hi, average):
    return hi // 2 if average else rng.randint(0, hi)


def simulate_mission(stats: dict, caps: dict, exp: dict, rng: random.Random, average=False) -> bool:
    """Apply one mission's growth to `stats` in place. Returns True if any stat trained."""
    if exp.get("bravery") and stats["bravery"] < caps["bravery"]:
        chance = exp["bravery"] / 10.0
        if (average and chance >= 0.5) or (not average and exp["bravery"] > rng.randint(0, 10)):
            stats["bravery"] += 10
    for s in ("reactions", "firing", "melee", "throwing", "psiSkill", "psiStrength"):
        if exp.get(s) and stats[s] < caps[s]:
            stats[s] += improve_stat(exp[s], rng, average)
    trained = any(exp.get(s) for s in ("bravery", "reactions", "firing", "psiSkill", "psiStrength", "melee"))
    if trained:
        for s, div in (("tu", 10), ("health", 10), ("strength", 10), ("stamina", 15)):
            v = caps[s] - stats[s]
            if v > 0:
                stats[s] += _roll(rng, v // div + 2, average)
    return trained


def train_psi_month(stats: dict, rule: dict, rng: random.Random, allow_psi_strength=False, average=False):
    """Monthly psi lab training (Soldier::trainPsi)."""
    caps, mins, maxs = rule.get("statCaps", {}), rule.get("minStats", {}), rule.get("maxStats", {})
    cap_skill, cap_str = int(caps.get("psiSkill", 100)), int(caps.get("psiStrength", 100))
    max_skill = int(maxs.get("psiSkill", 16))

    def r(lo, hi):
        return (lo + hi) // 2 if average else rng.randint(lo, hi)

    imp = str_imp = 0
    if stats["psiSkill"] < -10 + int(mins.get("psiSkill", 0)):
        stats["psiSkill"] = int(mins.get("psiSkill", 0))
    elif stats["psiSkill"] <= max_skill:
        imp = r(max_skill, max_skill + max_skill // 2)
    else:
        if stats["psiSkill"] <= cap_skill // 2:
            imp = r(5, 12)
        elif stats["psiSkill"] < cap_skill:
            imp = r(1, 3)
        if allow_psi_strength:
            if stats["psiStrength"] <= cap_str // 2:
                str_imp = r(5, 12)
            elif stats["psiStrength"] < cap_str:
                str_imp = r(1, 3)
    stats["psiSkill"] = min(cap_skill, stats["psiSkill"] + imp)
    stats["psiStrength"] = min(cap_str, stats["psiStrength"] + str_imp)


def soldier_score(soldier) -> int:
    """SavedGame::getSoldierScore: decides who gets promoted."""
    s = soldier.get("currentStats", {})
    g = lambda k: int(s.get(k, 0))
    v = 2 * g("health") + 2 * g("stamina") + 4 * g("reactions") + 4 * g("bravery")
    v += 3 * (g("tu") + 2 * g("firing"))
    v += g("melee") + g("throwing") + g("strength")
    if g("psiSkill") > 0:
        v += g("psiStrength") + 2 * g("psiSkill")
    return v + 10 * (int(soldier.get("missions", 0) or 0) + int(soldier.get("kills", 0) or 0))


def rank_slots(total_soldiers: int) -> dict[int, int]:
    """How many soldiers of each rank the game allows (SavedGame::handlePromotions).
    Commander: 1 at 30+ soldiers; Colonel: 1 per 23; Captain: 1 per 11; Sergeant: 1 per 5."""
    return {5: 1 if total_soldiers >= 30 else 0,
            4: total_soldiers // 23,
            3: total_soldiers // 11,
            2: total_soldiers // 5}
