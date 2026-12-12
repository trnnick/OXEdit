"""Ruleset loading: mod discovery per game, merging base + active mod rules, strings."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from ruamel.yaml import YAML

log = logging.getLogger(__name__)

GAMES = {"xcom1": "UFO", "xcom2": "TFTD"}          # game id -> original data folder
STATS = ["tu", "stamina", "health", "bravery", "reactions", "firing",
         "throwing", "strength", "psiStrength", "psiSkill", "melee"]
# rule section -> key field (OpenXcom merges entries with the same key)
SECTIONS = {
    "soldiers": "type", "crafts": "type", "craftWeapons": "type",
    "facilities": "type", "research": "name", "manufacture": "name",
    "items": "type", "armors": "type", "ufopaedia": "id", "invs": "id", "units": "type",
    "alienDeployments": "type", "alienMissions": "type", "alienRaces": "id", "ufos": "type", "regions": "type",
}


def _load_yaml(path: Path):
    y = YAML(typ="safe", pure=True)
    try:
        return y.load(path.read_text(encoding="utf-8-sig").replace("	", "  "))
    except Exception as exc:  # broken mod files should not kill the editor
        log.warning("Cannot parse %s: %s", path, exc)
        return None


@dataclass
class ModInfo:
    id: str
    name: str
    master: str | None
    path: Path
    builtin: bool          # under <game>/standard


def discover_mods(game_dir: Path, user_dir: Path | None) -> dict[str, ModInfo]:
    """Map mod id -> ModInfo for every metadata.yml found (built-in and user mods)."""
    roots = [(Path(game_dir) / "standard", True)]
    if user_dir:
        roots.append((Path(user_dir) / "mods", False))
    found: dict[str, ModInfo] = {}
    for root, builtin in roots:
        if not root.is_dir():
            continue
        for meta in sorted(root.glob("*/metadata.yml")):
            data = _load_yaml(meta) or {}
            mid = str(data.get("id") or meta.parent.name)
            master = data.get("master")
            if mid in GAMES:
                master = None
            found[mid] = ModInfo(mid, str(data.get("name", mid)), master, meta.parent, builtin)
    return found


def mods_for_game(mods: dict[str, ModInfo], game: str) -> list[ModInfo]:
    return [m for m in mods.values() if m.master in (game, "*") and m.id not in GAMES]


@dataclass
class Ruleset:
    game: str
    game_dir: Path
    loaded: list[ModInfo] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    rules: dict[str, dict[str, dict]] = field(default_factory=lambda: {k: {} for k in SECTIONS})
    # sprite set name (e.g. 'BIGOBS.PCK') -> {index: Path | dir Path}; singleImage sets use index 0
    extra_sprites: dict[str, dict[int, Path]] = field(default_factory=dict)
    strings: dict[str, str] = field(default_factory=dict)
    globe_textures: dict[int, dict] = field(default_factory=dict)   # globe texture id -> rule

    # ---- lookups ---------------------------------------------------------
    def get(self, section: str, key: str) -> dict:
        return self.rules.get(section, {}).get(key, {})

    def tr(self, key) -> str:
        return self.strings.get(str(key), str(key))

    def soldier_rule(self, soldier_type="STR_SOLDIER") -> dict:
        r = self.get("soldiers", soldier_type)
        if not r and self.rules["soldiers"]:
            r = next(iter(self.rules["soldiers"].values()))
        return r

    def stat_limits(self, soldier_type="STR_SOLDIER"):
        """Return {stat: (min, recruit max, cap)}."""
        r = self.soldier_rule(soldier_type)
        mn, mx, cap = r.get("minStats", {}), r.get("maxStats", {}), r.get("statCaps", {})
        return {s: (int(mn.get(s, 0)), int(mx.get(s, 0)), int(cap.get(s, 0))) for s in STATS}

    @property
    def data_dir(self) -> Path:
        return self.game_dir / GAMES[self.game]


def load_ruleset(game: str, active_ids: list[str], game_dir: Path, user_dir: Path | None) -> Ruleset:
    game_dir = Path(game_dir)
    mods = discover_mods(game_dir, user_dir)
    rs = Ruleset(game, game_dir)

    order = [game] + [m for m in active_ids if m != game]
    base_path = game_dir / "standard" / game

    # language files first (mod extraStrings override them)
    for lang_dir in (game_dir / "common" / "Language", base_path / "Language"):
        for name in ("en-US.yml", "en-GB.yml"):
            data = _load_yaml(lang_dir / name) if (lang_dir / name).exists() else None
            if data:
                rs.strings.update({str(k): str(v) for k, v in next(iter(data.values()), {}).items()})
                break

    for mid in order:
        info = mods.get(mid)
        if info is None and mid == game and base_path.is_dir():
            info = ModInfo(game, game, None, base_path, True)
        if info is None:
            rs.missing.append(mid)
            continue
        rs.loaded.append(info)
        for rul in sorted(info.path.rglob("*.rul")):
            data = _load_yaml(rul)
            if isinstance(data, dict):
                _merge(rs, data, info.path)
    return rs


def _merge(rs: Ruleset, data: dict, mod_path: Path):
    for section, keyname in SECTIONS.items():
        for entry in data.get(section) or []:
            if not isinstance(entry, dict):
                continue
            if "delete" in entry:
                rs.rules[section].pop(entry["delete"], None)
                continue
            key = entry.get(keyname)
            if key is None:
                continue
            rs.rules[section].setdefault(key, {}).update(entry)
    globe = data.get("globe")
    if isinstance(globe, dict):
        for entry in globe.get("textures") or []:
            if isinstance(entry, dict) and "id" in entry:
                rs.globe_textures.setdefault(int(entry["id"]), {}).update(entry)
    for entry in data.get("extraSprites") or []:
        files = entry.get("files") or {}
        target = rs.extra_sprites.setdefault(str(entry.get("type")), {})
        for idx, rel in files.items():
            target[int(idx)] = mod_path / str(rel)
    for entry in data.get("extraStrings") or []:
        if entry.get("type") in ("en-US", "en-GB"):
            if entry.get("type") == "en-GB" and any(
                    e.get("type") == "en-US" for e in data.get("extraStrings")):
                continue
            rs.strings.update({str(k): str(v) for k, v in (entry.get("strings") or {}).items()})
