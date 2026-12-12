"""Load and save OpenXcom .sav files (two YAML documents: header, game state)."""
from __future__ import annotations

import io
import shutil
from pathlib import Path

from ruamel.yaml import YAML


def _yaml() -> YAML:
    y = YAML(typ="rt")
    y.preserve_quotes = True
    y.width = 4096          # never wrap long strings
    y.indent(mapping=2, sequence=4, offset=2)
    return y


class SaveGame:
    def __init__(self, path: Path, header, state):
        self.path = Path(path)
        self.header = header
        self.state = state

    # ---- I/O -------------------------------------------------------------
    @classmethod
    def load(cls, path) -> "SaveGame":
        text = Path(path).read_text(encoding="utf-8-sig")
        docs = list(_yaml().load_all(text))
        if len(docs) != 2:
            raise ValueError(f"Expected 2 YAML documents, found {len(docs)}")
        return cls(path, docs[0], docs[1])

    def dumps(self) -> str:
        buf = io.StringIO()
        _yaml().dump_all([self.header, self.state], buf)
        return buf.getvalue()

    def save(self, path=None, backup=True) -> Path:
        target = Path(path or self.path)
        if backup and target.exists():
            shutil.copy2(target, target.with_suffix(target.suffix + ".bak"))
        target.write_text(self.dumps(), encoding="utf-8", newline="\n")
        self.path = target
        return target

    # ---- header info -----------------------------------------------------
    @property
    def mod_ids(self) -> list[str]:
        """Active mod ids in load order, e.g. ['xcom1', 'EMace', ...]."""
        out = []
        for entry in self.header.get("mods") or []:
            out.append(str(entry).rsplit(" ver: ", 1)[0])
        return out

    @property
    def game(self) -> str:
        """'xcom1' (UFO) or 'xcom2' (TFTD)."""
        ids = self.mod_ids
        if ids and ids[0] in ("xcom1", "xcom2"):
            return ids[0]
        return "xcom1"

    # ---- convenience -----------------------------------------------------
    @property
    def bases(self):
        return self.state.get("bases") or []

    @property
    def funds(self) -> int:
        f = self.state.get("funds") or [0]
        return int(f[-1])

    @funds.setter
    def funds(self, value: int):
        self.state["funds"][-1] = int(value)
