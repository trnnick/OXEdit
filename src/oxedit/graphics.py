"""Decoders for original X-COM graphics (PCK, SPK, BDY, LBM palettes) plus mod
image overrides (extraSprites). Images are returned as PIL RGBA images.

Original data is read from the user's own game install; nothing is bundled."""
from __future__ import annotations

import struct
from pathlib import Path

from PIL import Image

PAL_BASESCAPE = 1
PAL_BATTLESCAPE = 4


def find_file(folder: Path, name: str) -> Path | None:
    """Case-insensitive file lookup (data files may be upper or lower case)."""
    p = folder / name
    if p.exists():
        return p
    if folder.is_dir():
        low = name.lower()
        for f in folder.iterdir():
            if f.name.lower() == low:
                return f
    return None


# ---------------------------------------------------------------- palettes
def palette_dat(path: Path, index: int):
    raw = path.read_bytes()[index * 774: index * 774 + 768]
    return [tuple(min(255, c * 4) for c in raw[i:i + 3]) for i in range(0, 768, 3)]


def palette_lbm(path: Path):
    raw = path.read_bytes()
    i = raw.find(b"CMAP")
    size = struct.unpack(">I", raw[i + 4:i + 8])[0]
    cm = raw[i + 8:i + 8 + size]
    pal = [tuple(cm[j:j + 3]) for j in range(0, size, 3)]
    return pal + [(0, 0, 0)] * (256 - len(pal))


# ---------------------------------------------------------------- decoders
def decode_pck(data: bytes, width: int, height: int) -> list[bytes]:
    """PCK frames are self-delimiting RLE, so the TAB file is not needed."""
    frames, pos, n = [], 0, len(data)
    while pos < n:
        px = bytearray(width * height)
        cur = data[pos] * width
        pos += 1
        while pos < n:
            b = data[pos]
            pos += 1
            if b == 0xFF:
                break
            if b == 0xFE:
                cur += data[pos]
                pos += 1
            else:
                if cur < len(px):
                    px[cur] = b
                cur += 1
        frames.append(bytes(px))
    return frames


def decode_spk(data: bytes, width=320, height=200) -> bytes:
    px = bytearray(width * height)
    pos = cur = 0
    while pos + 2 <= len(data):
        cmd = struct.unpack_from("<H", data, pos)[0]
        pos += 2
        if cmd == 0xFFFF:
            cur += struct.unpack_from("<H", data, pos)[0] * 2
            pos += 2
        elif cmd == 0xFFFE:
            cnt = struct.unpack_from("<H", data, pos)[0] * 2
            pos += 2
            chunk = data[pos:pos + cnt][:max(0, len(px) - cur)]
            px[cur:cur + len(chunk)] = chunk
            cur += cnt
            pos += cnt
        elif cmd == 0xFFFD:
            break
        else:
            break
    return bytes(px[:width * height])


def decode_bdy(data: bytes, width=320, height=200) -> bytes:
    px = bytearray()
    pos = 0
    while pos < len(data) and len(px) < width * height:
        b = data[pos]
        pos += 1
        if b >= 129:
            px += bytes([data[pos]]) * (257 - b)
            pos += 1
        else:
            px += data[pos:pos + b + 1]
            pos += b + 1
    px += bytes(max(0, width * height - len(px)))
    return bytes(px[:width * height])


def to_image(indices: bytes, w: int, h: int, pal) -> Image.Image:
    img = Image.frombytes("P", (w, h), indices)
    img.putpalette([c for rgb in pal for c in rgb])
    img.info["transparency"] = 0
    return img.convert("RGBA")


def load_mod_image(path: Path, pal) -> list[Image.Image]:
    """Mod images; paletted ones are drawn with the game palette, as OpenXcom does."""
    if path.is_dir():
        paths = sorted(p for p in path.iterdir() if p.suffix.lower() in (".png", ".gif", ".bmp"))
    else:
        paths = [path] if path.exists() else []
    out = []
    for p in paths:
        try:
            im = Image.open(p)
            if im.mode == "P":
                idx = im.tobytes()
                t = im.info.get("transparency")
                if isinstance(t, int) and t != 0:   # Pillow may move the GIF transparent index
                    idx = idx.replace(bytes([t]), b"\x00")
                out.append(to_image(idx, im.width, im.height, pal))
            else:
                out.append(im.convert("RGBA"))
        except Exception:
            continue
    return out


# ---------------------------------------------------------------- resource pack
class Graphics:
    def __init__(self, ruleset):
        self.rs = ruleset
        self.data = ruleset.data_dir
        self.tftd = ruleset.game == "xcom2"
        self._sets: dict[str, dict[int, Image.Image]] = {}
        self._pals: dict[int, list] = {}
        self._screens: dict[str, Image.Image | None] = {}

    def palette(self, which: int):
        if which not in self._pals:
            pal = None
            if self.tftd and which == PAL_BATTLESCAPE:
                lbm = find_file(self.data / "UFOGRAPH", "D0.LBM")
                if lbm:
                    pal = palette_lbm(lbm)
            if pal is None:
                dat = find_file(self.data / "GEODATA", "PALETTES.DAT")
                if dat is None:
                    pal = [(i, i, i) for i in range(256)]
                else:
                    n = dat.stat().st_size // 774
                    pal = palette_dat(dat, min(which, n - 1))
            self._pals[which] = pal
        return self._pals[which]

    def sprite_set(self, name, folder, w, h, pal) -> dict[int, Image.Image]:
        if name not in self._sets:
            palette = self.palette(pal)
            frames: dict[int, Image.Image] = {}
            f = find_file(self.data / folder, name)
            if f:
                for i, px in enumerate(decode_pck(f.read_bytes(), w, h)):
                    frames[i] = to_image(px, w, h, palette)
            for idx, path in self.rs.extra_sprites.get(name, {}).items():
                for k, img in enumerate(load_mod_image(path, palette)):
                    frames[idx + k] = img
            self._sets[name] = frames
        return self._sets[name]

    def frame(self, name, folder, w, h, pal, index):
        if index is None:
            return None
        return self.sprite_set(name, folder, w, h, pal).get(int(index))

    # high level helpers --------------------------------------------------
    def bigob(self, item_type: str):
        idx = self.rs.get("items", item_type).get("bigSprite")
        return self.frame("BIGOBS.PCK", "UNITS", 32, 48, PAL_BATTLESCAPE, idx)

    def basebits(self, index):
        return self.frame("BASEBITS.PCK", "GEOGRAPH", 32, 40, PAL_BASESCAPE, index)

    def rank_icon(self, rank: int):
        return self.basebits(42 + int(rank))

    def craft_icon(self, craft_type: str):
        sp = self.rs.get("crafts", craft_type).get("sprite")
        return self.basebits(int(sp) + 33) if sp is not None else None

    def screen(self, name: str, pal=PAL_BATTLESCAPE):
        """Full 320x200 picture (SPK in UFO, BDY in TFTD), with mod overrides."""
        if name in self._screens:
            return self._screens[name]
        palette = self.palette(pal)
        result = None
        override = self.rs.extra_sprites.get(name, {}).get(0)
        if override is not None:
            imgs = load_mod_image(override, palette)
            result = imgs[0] if imgs else None
        if result is None:
            stem = name.rsplit(".", 1)[0]
            for fname, dec in ((name, decode_spk), (stem + ".SPK", decode_spk), (stem + ".BDY", decode_bdy)):
                f = find_file(self.data / "UFOGRAPH", fname)
                if f:
                    decoder = decode_bdy if f.suffix.lower() == ".bdy" else dec
                    result = to_image(decoder(f.read_bytes()), 320, 200, palette)
                    break
        self._screens[name] = result
        return result

    def paperdoll(self, armor_type: str, gender: int, look: int):
        inv = self.rs.get("armors", armor_type).get("spriteInv", "MAN_0")
        for name in (f"{inv}{'F' if gender else 'M'}{look}.SPK", f"{inv}.SPK"):
            img = self.screen(name)
            if img is not None:
                return img
        return None

    def inventory_view(self, soldier) -> Image.Image:
        """Compose the inventory screen: background, paperdoll, equipped items."""
        canvas = Image.new("RGBA", (320, 200), (0, 0, 0, 255))
        bg = self.screen("TAC01.SCR")
        if bg:
            canvas.alpha_composite(bg)
        self._draw_grid(canvas)
        doll = self.paperdoll(soldier.get("armor", "STR_NONE_UC"),
                              int(soldier.get("gender", 0) or 0), int(soldier.get("look", 0) or 0))
        if doll:
            canvas.alpha_composite(doll)
        for e in soldier.get("equipmentLayout") or []:
            slot = self.rs.get("invs", e.get("slot"))
            img = self.bigob(e.get("itemType"))
            if not slot or img is None:
                continue
            item = self.rs.get("items", e.get("itemType"))
            iw, ih = int(item.get("invWidth", 1)), int(item.get("invHeight", 1))
            x, y = int(slot.get("x", 0)), int(slot.get("y", 0))
            if int(slot.get("type", 0)) == 1:     # hand: centred in the 2x3 box (as Inventory.cpp)
                x += (2 - iw) * 8
                y += (3 - ih) * 8
            else:                                 # grid slot: top-left of its cell
                x += int(e.get("slotX", 0)) * 16
                y += int(e.get("slotY", 0)) * 16
            canvas.alpha_composite(img, (max(0, x), max(0, y)))
        return canvas

    def _draw_grid(self, canvas: Image.Image):
        """Slot outlines, drawn by the game itself (not part of TAC01)."""
        from PIL import ImageDraw
        d = ImageDraw.Draw(canvas)
        color = (64, 112, 176, 255) if self.tftd else (112, 140, 96, 255)
        for slot in self.rs.rules.get("invs", {}).values():
            kind = int(slot.get("type", 0))
            if kind == 2:          # ground: not part of a soldier
                continue
            x0, y0 = int(slot.get("x", 0)), int(slot.get("y", 0))
            if kind == 1:
                d.rectangle([x0, y0, x0 + 32, y0 + 48], outline=color)
                continue
            for cx, cy in slot.get("slots") or [[0, 0]]:
                x, y = x0 + int(cx) * 16, y0 + int(cy) * 16
                d.rectangle([x, y, x + 16, y + 16], outline=color)

    def base_view(self, base) -> Image.Image:
        """6x6 base layout from facility sprites; unfinished facilities show only their outline."""
        canvas = Image.new("RGBA", (192, 192), (0, 0, 0, 255))
        from .baseops import hangar_crafts
        parked = hangar_crafts(self.rs, base)
        for f in base.get("facilities") or []:
            r = self.rs.get("facilities", f.get("type"))
            size = int(r.get("size", 1))
            building = int(f.get("buildTime", 0) or 0) > 0
            keys = ("spriteShape",) if building else ("spriteShape", "spriteFacility")
            for dy in range(size):
                for dx in range(size):
                    num = dy * size + dx
                    pos = ((int(f["x"]) + dx) * 32, (int(f["y"]) + dy) * 32)
                    for key in keys:
                        if key in r:
                            img = self.basebits(int(r[key]) + num)
                            if img:
                                canvas.alpha_composite(img.crop((0, 0, 32, 32)), pos)
            craft = parked.get(id(f))
            if craft is not None and craft.get("status") != "STR_OUT":
                icon = self.craft_icon(craft.get("type"))
                if icon is not None:       # same offsets as BaseView::draw
                    canvas.alpha_composite(icon, (int(f["x"]) * 32 + (size - 1) * 16 + self._craft_dx(icon),
                                                  int(f["y"]) * 32 + (size - 1) * 16 - 4))
            if building:
                self._build_marker(canvas, int(f["x"]) * 32, int(f["y"]) * 32, size * 32,
                                   int(f.get("buildTime", 0)))
        return canvas

    @staticmethod
    def _build_marker(canvas, x, y, side, days):
        """Hazard-striped corner plus the days left, over a facility under construction."""
        from PIL import ImageDraw
        d = ImageDraw.Draw(canvas)
        for k in range(0, 12, 4):
            d.line([(x + 1 + k, y + 1), (x + 1, y + 1 + k)], fill=(250, 200, 30, 255), width=2)
        # the days left are drawn by the UI at screen resolution (readable text)

    def hangar_view(self, craft_type: str) -> Image.Image | None:
        """The craft as the game draws it in the base: its sprite over an empty hangar
        (the first 2x2 facility that holds crafts, so UFO hangar or TFTD sub pen)."""
        hangar = next((r for r in self.rs.rules["facilities"].values()
                       if int(r.get("crafts", 0) or 0) > 0 and int(r.get("size", 1)) == 2), None)
        canvas = Image.new("RGBA", (64, 64), (0, 0, 0, 255))
        if hangar:
            for num in range(4):
                pos = ((num % 2) * 32, (num // 2) * 32)
                for key in ("spriteShape", "spriteFacility"):
                    if key in hangar:
                        img = self.basebits(int(hangar[key]) + num)
                        if img:
                            canvas.alpha_composite(img.crop((0, 0, 32, 32)), pos)
        icon = self.craft_icon(craft_type)
        if icon is not None:               # same offsets as BaseView::draw for a 2x2 hangar
            canvas.alpha_composite(icon, (16 + self._craft_dx(icon), 12))
        return canvas

    def _craft_dx(self, icon) -> int:
        """Horizontal offset of the craft sprite in its hangar. UFO: the game's +2.
        TFTD subs are drawn off-centre by the game's offsets, so centre their visible
        mass on the middle of the pen's water (1 px right of the 2x2 centre)."""
        if not self.tftd:
            return 2
        px = icon.load()
        xs = [x for x in range(icon.width) for y in range(icon.height) if px[x, y][3]]
        if not xs:
            return 2
        return round(17 - sum(xs) / len(xs))

    def inventory_crop(self, soldier) -> Image.Image:
        """Only the part of the inventory screen with the soldier and their slots."""
        full = self.inventory_view(soldier)
        boxes = []
        for slot in self.rs.rules.get("invs", {}).values():
            if int(slot.get("type", 0)) == 2:
                continue
            x0, y0 = int(slot.get("x", 0)), int(slot.get("y", 0))
            if int(slot.get("type", 0)) == 1:
                boxes.append((x0, y0, x0 + 33, y0 + 49))
            else:
                cells = slot.get("slots") or [[0, 0]]
                boxes.append((x0, y0, x0 + 16 * (max(c[0] for c in cells) + 1) + 1,
                              y0 + 16 * (max(c[1] for c in cells) + 1) + 1))
        doll = self.paperdoll(soldier.get("armor", "STR_NONE_UC"),
                              int(soldier.get("gender", 0) or 0), int(soldier.get("look", 0) or 0))
        if doll is not None and doll.getbbox():
            boxes.append(doll.getbbox())
        if not boxes:
            return full
        l = max(0, min(b[0] for b in boxes) - 4); t = max(0, min(b[1] for b in boxes) - 4)
        r = min(320, max(b[2] for b in boxes) + 4); b_ = min(200, max(b[3] for b in boxes) + 4)
        return full.crop((l, t, r, b_))
