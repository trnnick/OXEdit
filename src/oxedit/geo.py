"""World map from GEODATA/WORLD.DAT (RuleGlobe::loadDat): polygons of 3 or 4 points,
lon/lat in 1/8 degree, plus a texture id. Base positions are radians in the save
(longitude east of Greenwich, latitude negative = north)."""
from __future__ import annotations

import math
import struct

from PIL import Image, ImageDraw

from .graphics import find_file

# texture id -> colour (roughly the globe's look; TFTD textures are sea-floor depths)
UFO_COLOURS = {0: (60, 120, 40), 1: (80, 140, 50), 2: (120, 150, 60), 3: (150, 140, 80), 4: (170, 150, 90),
               5: (110, 100, 60), 6: (90, 110, 70), 7: (190, 190, 200), 8: (220, 220, 230), 9: (200, 170, 100),
               10: (140, 120, 70), 11: (100, 130, 60), 12: (70, 100, 50)}
SEA = (20, 40, 90)


def load_polygons(rs) -> list[tuple[int, list[tuple[float, float]]]]:
    """[(texture, [(lon_rad, lat_rad), ...])]."""
    f = find_file(find_file(rs.data_dir, "GEODATA") or rs.data_dir, "WORLD.DAT")
    if f is None:
        return []
    data = f.read_bytes()
    polys = []
    for off in range(0, len(data) - 19, 20):
        v = struct.unpack_from("<10h", data, off)
        n = 4 if v[6] != -1 else 3
        pts = [(math.radians(v[2 * i] * 0.125), math.radians(v[2 * i + 1] * 0.125)) for i in range(n)]
        polys.append((v[8], pts))
    return polys


def _xy(lon, lat, w, h):
    lon = lon % (2 * math.pi)
    return lon / (2 * math.pi) * w, (lat + math.pi / 2) / math.pi * h


def render(polys, tftd, w=1080, h=540) -> Image.Image:
    img = Image.new("RGBA", (w, h), ((120, 105, 70) if tftd else SEA) + (255,))   # TFTD polygons are the sea
    d = ImageDraw.Draw(img)
    for tex, pts in polys:
        xy = [_xy(lo, la, w, h) for lo, la in pts]
        xs = [p[0] for p in xy]
        if max(xs) - min(xs) > w / 2:              # wraps around the date line
            xy = [(x + w if x < w / 2 else x, y) for x, y in xy]
        if tftd:
            shade = max(30, 140 - tex * 10)
            col = (30, shade, min(255, shade + 70))
        else:
            col = UFO_COLOURS.get(tex, (90, 120, 60))
        d.polygon(xy, fill=col + (255,), outline=tuple(max(0, c - 25) for c in col) + (255,))
        if any(x >= w for x, _ in xy):
            d.polygon([(x - w, y) for x, y in xy], fill=col + (255,))
    for lon in range(0, 360, 30):
        x = lon / 360 * w
        d.line([(x, 0), (x, h)], fill=(255, 255, 255, 40))
    for lat in range(-60, 90, 30):
        y = (lat + 90) / 180 * h
        d.line([(0, y), (w, y)], fill=(255, 255, 255, 40))
    return img


def to_lonlat(x, y, w, h):
    lon = x / w * 2 * math.pi
    lat = y / h * math.pi - math.pi / 2
    return lon, lat


def to_xy(lon, lat, w, h):
    return _xy(lon, lat, w, h)


def _inside(pt, poly):
    x, y = pt
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def on_land(polys, lon, lat) -> bool:
    """True if the point is on one of the globe's polygons (where the game lets you build)."""
    for _, pts in polys:
        p = [(lo, la) for lo, la in pts]
        for shift in (0, 2 * math.pi, -2 * math.pi):
            if _inside((lon % (2 * math.pi) + shift, lat), p):
                return True
    return False


def relocate_base(base, lon, lat) -> int:
    """Move a base and everything parked in it. Returns how many crafts moved with it."""
    old = (base.get("lon"), base.get("lat"))
    base["lon"], base["lat"] = float(lon), float(lat)
    moved = 0
    for c in base.get("crafts") or []:
        if c.get("status") != "STR_OUT" and (c.get("lon"), c.get("lat")) == old:
            c["lon"], c["lat"] = float(lon), float(lat)
            moved += 1
    for s in base.get("soldiers") or []:
        ref = s.get("craft")
        if isinstance(ref, dict) and (ref.get("lon"), ref.get("lat")) == old:
            ref["lon"], ref["lat"] = float(lon), float(lat)
    return moved
