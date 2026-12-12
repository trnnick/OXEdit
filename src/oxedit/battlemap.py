"""Battlescape terrain as the game's mini map draws it (MiniMapView.cpp):
tiles from the save's `binTiles`, each part's MCD `ScanG` index, SCANG.DAT 4x4 sprites."""
from __future__ import annotations

import base64
import struct
from pathlib import Path

from PIL import Image

from .graphics import PAL_BATTLESCAPE, find_file

MCD_SIZE = 62
SCANG_OFFSET = 35          # MiniMapView: getFrame(getMiniMapIndex() + 35)


def _read_int(buf, pos, size):
    if size == 1:
        return buf[pos]
    if size == 2:
        return struct.unpack_from("<h", buf, pos)[0]
    if size == 4:
        return struct.unpack_from("<I", buf, pos)[0]
    raise ValueError(f"unsupported field size {size}")


def _size(v, default):
    if v is None:
        return default
    return ord(v) if isinstance(v, str) else int(v)


def parse_tiles(battle) -> dict:
    """{(x, y, z): [(set, id) x 4 parts]} for every saved tile."""
    raw = base64.b64decode("".join(str(battle.get("binTiles", "")).split()))
    w, l = int(battle["width"]), int(battle["length"])
    k_index = _size(battle.get("tileIndexSize"), 4)
    total = int(battle.get("tileTotalBytesPer", 0))
    k_id = _size(battle.get("tileIDSize"), 2)
    k_set = _size(battle.get("tileSetIDSize"), 2)
    tiles = {}
    pos = 0
    while pos + total <= len(raw):
        idx = _read_int(raw, pos, k_index)
        p = pos + k_index
        ids = [_read_int(raw, p + i * k_id, k_id) for i in range(4)]
        p += 4 * k_id
        sets = [_read_int(raw, p + i * k_set, k_set) for i in range(4)]
        z, rest = divmod(idx, w * l)
        y, x = divmod(rest, w)
        tiles[(x, y, z)] = list(zip(sets, ids))
        pos += total
    return tiles


def _terrain_file(rs, name) -> Path | None:
    for mod in reversed(rs.loaded):
        folder = find_file(mod.path, "TERRAIN")
        if folder and folder.is_dir():
            f = find_file(folder, name + ".MCD")
            if f:
                return f
    folder = find_file(rs.data_dir, "TERRAIN")
    return find_file(folder, name + ".MCD") if folder else None


def minimap_indexes(rs, names) -> list[list[int]]:
    out = []
    for n in names:
        f = _terrain_file(rs, str(n))
        data = f.read_bytes() if f else b""
        out.append([struct.unpack_from("<H", data, i + 20)[0] for i in range(0, len(data) - MCD_SIZE + 1, MCD_SIZE)])
    return out


class TerrainRenderer:
    def __init__(self, rs, gfx, battle):
        self.battle = battle
        self.tiles = parse_tiles(battle)
        self.index = minimap_indexes(rs, battle.get("mapdatasets") or [])
        pal = gfx.palette(PAL_BATTLESCAPE)
        f = find_file(find_file(rs.data_dir, "GEODATA") or rs.data_dir, "SCANG.DAT")
        data = f.read_bytes() if f else b""
        self.frames = []
        for i in range(0, len(data) - 15, 16):
            img = Image.new("RGBA", (4, 4), (0, 0, 0, 0))
            px = img.load()
            for j, c in enumerate(data[i:i + 16]):
                if c:
                    r, g, b = pal[c][:3]
                    px[j % 4, j // 4] = (r, g, b, 255)
            self.frames.append(img)
        self._cache = {}

    def level(self, z) -> Image.Image:
        """Levels 0..z stacked, like the in-game mini map."""
        if z in self._cache:
            return self._cache[z]
        w, l = int(self.battle["width"]), int(self.battle["length"])
        img = Image.new("RGBA", (w * 4, l * 4), (0, 0, 0, 255))
        for lvl in range(z + 1):
            for (x, y, tz), parts in self.tiles.items():
                if tz != lvl:
                    continue
                for s, i in parts:
                    if s < 0 or i < 0 or s >= len(self.index) or i >= len(self.index[s]):
                        continue
                    m = self.index[s][i]
                    if m and m + SCANG_OFFSET < len(self.frames):
                        img.alpha_composite(self.frames[m + SCANG_OFFSET], (x * 4, y * 4))
        self._cache[z] = img
        return img
