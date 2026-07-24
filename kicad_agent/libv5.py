"""Deterministic KiCad v5 symbol-library (.lib/.dcm) parser and v6 converter.

Symbol geometry and pin data come verbatim from the official KiCad symbol
libraries (vendored snapshot in libdata/). Nothing is invented: pins, names,
numbers, electrical types, and graphics are converted 1:1 from library data.

Verified transform (Device:R, power:+3V3 against KiCad 6+ official files):
  mm = mil * 0.0254, no Y inversion, orientation U->90 D->270 R->0 L->180.
"""

from __future__ import annotations

import shlex
from dataclasses import dataclass, field
from pathlib import Path

MIL = 0.0254

ORIENT_ANGLE = {"R": 0, "L": 180, "U": 90, "D": 270}
ETYPE = {
    "I": "input", "O": "output", "B": "bidirectional", "T": "tri_state",
    "P": "passive", "U": "unspecified", "W": "power_in", "w": "power_out",
    "C": "open_collector", "E": "open_emitter", "N": "no_connect",
}
SHAPE = {"": "line", "I": "inverted", "C": "clock", "IC": "inverted_clock",
         "L": "input_low", "CL": "clock_low", "V": "output_low",
         "F": "falling_edge_clock", "X": "non_logic"}


@dataclass
class Pin:
    name: str
    number: str
    x: float
    y: float
    length: float
    angle: int
    etype: str
    shape: str = "line"
    hidden: bool = False
    unit: int = 0
    convert: int = 0


@dataclass
class SymbolDef:
    lib: str
    name: str
    reference: str
    pin_name_offset: float = 1.016
    show_pin_numbers: bool = True
    show_pin_names: bool = True
    is_power: bool = False
    fields: dict = field(default_factory=dict)
    aliases: list = field(default_factory=list)
    fplist: list = field(default_factory=list)
    pins: list = field(default_factory=list)
    graphics: list = field(default_factory=list)  # already-converted sexpr lists
    units: int = 1
    description: str = ""
    datasheet: str = ""
    keywords: str = ""

    @property
    def lib_id(self) -> str:
        return f"{self.lib}:{self.name}"


def _mm(mils: str | float) -> float:
    return round(float(mils) * MIL, 4)


def _fill(code: str):
    kind = {"F": "outline", "f": "background"}.get(code, "none")
    return ["fill", ["type", kind]]


def _stroke(width: str):
    return ["stroke", ["width", _mm(width)], ["type", "default"]]


def parse_lib(path: Path) -> dict[str, SymbolDef]:
    """Parse one .lib file into SymbolDefs keyed by symbol name (and aliases)."""
    libname = path.stem
    symbols: dict[str, SymbolDef] = {}
    current: SymbolDef | None = None
    in_draw = False
    in_fplist = False
    for raw in path.read_text(errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("DEF "):
            parts = shlex.split(line)
            name = parts[1].lstrip("~")
            current = SymbolDef(
                lib=libname, name=name, reference=parts[2],
                pin_name_offset=_mm(parts[4]),
                show_pin_numbers=parts[5] == "Y", show_pin_names=parts[6] == "Y",
                units=int(parts[7]), is_power=parts[9] == "P" if len(parts) > 9 else False,
            )
            in_draw = in_fplist = False
            continue
        if current is None:
            continue
        if line.startswith("ALIAS "):
            current.aliases = line.split()[1:]
        elif line.startswith("$FPLIST"):
            in_fplist = True
        elif line.startswith("$ENDFPLIST"):
            in_fplist = False
        elif in_fplist:
            current.fplist.append(line)
        elif line.startswith("F") and len(line) > 1 and line[1].isdigit():
            parts = shlex.split(line)
            current.fields[int(parts[0][1:])] = parts[1] if len(parts) > 1 else ""
        elif line == "DRAW":
            in_draw = True
        elif line == "ENDDRAW":
            in_draw = False
        elif line == "ENDDEF":
            symbols[current.name] = current
            for alias in current.aliases:
                symbols.setdefault(alias, current)
            current = None
        elif in_draw:
            _parse_draw(current, line)
    return symbols


def _parse_draw(symbol: SymbolDef, line: str) -> None:
    parts = line.split()
    kind = parts[0]
    try:
        if kind == "X":
            # X name num x y len orient sizenum sizename unit convert etype [shape]
            shape_code = parts[12] if len(parts) > 12 else ""
            hidden = "N" in shape_code
            shape_code = shape_code.replace("N", "")
            symbol.pins.append(Pin(
                name=parts[1].replace("~", "") or "~", number=parts[2],
                x=_mm(parts[3]), y=_mm(parts[4]), length=_mm(parts[5]),
                angle=ORIENT_ANGLE.get(parts[6], 0),
                etype=ETYPE.get(parts[11], "passive"),
                shape=SHAPE.get(shape_code, "line"), hidden=hidden,
                unit=int(parts[9]), convert=int(parts[10]),
            ))
        elif kind == "S":
            x1, y1, x2, y2, unit, convert, width, fill = parts[1:9]
            if int(convert) > 1:
                return
            symbol.graphics.append((int(unit), [
                "rectangle", ["start", _mm(x1), _mm(y1)], ["end", _mm(x2), _mm(y2)],
                _stroke(width), _fill(fill)]))
        elif kind == "P":
            count, unit, convert, width = parts[1:5]
            if int(convert) > 1:
                return
            coords = parts[5:5 + 2 * int(count)]
            fill = parts[5 + 2 * int(count)] if len(parts) > 5 + 2 * int(count) else "N"
            pts = ["pts"]
            for i in range(0, len(coords), 2):
                pts.append(["xy", _mm(coords[i]), _mm(coords[i + 1])])
            symbol.graphics.append((int(unit), ["polyline", pts, _stroke(width), _fill(fill)]))
        elif kind == "C":
            x, y, radius, unit, convert, width = parts[1:7]
            if int(convert) > 1:
                return
            fill = parts[7] if len(parts) > 7 else "N"
            symbol.graphics.append((int(unit), [
                "circle", ["center", _mm(x), _mm(y)], ["radius", _mm(radius)],
                _stroke(width), _fill(fill)]))
        elif kind == "A":
            # A x y r a1 a2 unit convert width fill sx sy ex ey
            import math
            x, y, radius = _mm(parts[1]), _mm(parts[2]), _mm(parts[3])
            a1, a2 = float(parts[4]) / 10.0, float(parts[5]) / 10.0
            unit, convert, width = parts[6], parts[7], parts[8]
            if int(convert) > 1:
                return
            fill = parts[9] if len(parts) > 9 else "N"
            sx = x + radius * math.cos(math.radians(a1))
            sy = y + radius * math.sin(math.radians(a1))
            ex = x + radius * math.cos(math.radians(a2))
            ey = y + radius * math.sin(math.radians(a2))
            amid = (a1 + a2) / 2.0
            if abs(a2 - a1) > 180:
                amid += 180
            mx = x + radius * math.cos(math.radians(amid))
            my = y + radius * math.sin(math.radians(amid))
            symbol.graphics.append((int(unit), [
                "arc", ["start", round(sx, 4), round(sy, 4)],
                ["mid", round(mx, 4), round(my, 4)],
                ["end", round(ex, 4), round(ey, 4)], _stroke(width), _fill(fill)]))
        elif kind == "T":
            # T angle x y size hidden unit convert text ...
            angle = float(parts[1]) / 10.0
            x, y, size = _mm(parts[2]), _mm(parts[3]), _mm(parts[4])
            unit = int(parts[6])
            text = " ".join(parts[8:]).strip('"').replace("~", " ")
            from .sexpr import QuotedString
            symbol.graphics.append((unit, [
                "text", QuotedString(text), ["at", x, y, angle],
                ["effects", ["font", ["size", size, size]]]]))
    except (ValueError, IndexError):
        return


def parse_dcm(path: Path) -> dict[str, dict]:
    """Parse .dcm documentation: description, keywords, datasheet per symbol."""
    entries: dict[str, dict] = {}
    name = None
    data: dict = {}
    if not path.exists():
        return entries
    for raw in path.read_text(errors="replace").splitlines():
        line = raw.strip()
        if line.startswith("$CMP "):
            name, data = line[5:].strip(), {}
        elif line.startswith("D ") and name:
            data["description"] = line[2:]
        elif line.startswith("K ") and name:
            data["keywords"] = line[2:]
        elif line.startswith("F ") and name:
            data["datasheet"] = line[2:]
        elif line == "$ENDCMP" and name:
            entries[name] = data
            name = None
    return entries


def to_v6_symbol(symbol: SymbolDef) -> list:
    """Convert a SymbolDef into a v6 (symbol ...) sexpr for lib_symbols."""
    from .sexpr import QuotedString as Q

    def effects(size=1.27, hide=False, justify=None):
        node = ["effects", ["font", ["size", size, size]]]
        if justify:
            node.append(["justify", justify])
        if hide:
            node.append(["hide", "yes"])
        return node

    reference = symbol.reference
    node = ["symbol", Q(symbol.lib_id)]
    if symbol.is_power:
        node.append(["power"])
    if not symbol.show_pin_numbers:
        node.append(["pin_numbers", ["hide", "yes"]])
    pn = ["pin_names", ["offset", symbol.pin_name_offset]]
    if not symbol.show_pin_names:
        pn.append(["hide", "yes"])
    node.append(pn)
    node.append(["exclude_from_sim", "no"])
    node.append(["in_bom", "no" if symbol.is_power else "yes"])
    node.append(["on_board", "yes"])
    ymax = max([pin.y for pin in symbol.pins] + [0.0])
    props = [
        ("Reference", reference, ["at", 0, round(ymax + 2.54, 3), 0], symbol.is_power),
        ("Value", symbol.name, ["at", 0, round(-2.54 - max([-p.y for p in symbol.pins] + [0.0]), 3), 0], False),
        ("Footprint", symbol.fields.get(2, ""), ["at", 0, 0, 0], True),
        ("Datasheet", symbol.datasheet or symbol.fields.get(3, ""), ["at", 0, 0, 0], True),
        ("Description", symbol.description, ["at", 0, 0, 0], True),
    ]
    for pname, pval, at, hide in props:
        node.append(["property", Q(pname), Q(pval), at, effects(hide=hide)])
    units = sorted({g[0] for g in symbol.graphics} | {p.unit for p in symbol.pins} | {1})
    for unit in units:
        graphics = [g[1] for g in symbol.graphics if g[0] == unit]
        pins = [p for p in symbol.pins if p.unit == unit and p.convert in (0, 1)]
        if not graphics and not pins and unit != 1:
            continue
        sub = ["symbol", Q(f"{symbol.name}_{unit}_1")]
        sub.extend(graphics)
        for pin in pins:
            pin_node = ["pin", pin.etype, pin.shape,
                        ["at", pin.x, pin.y, pin.angle], ["length", pin.length]]
            if pin.hidden:
                pin_node.append(["hide", "yes"])
            pin_node.append(["name", Q(pin.name), effects()])
            pin_node.append(["number", Q(pin.number), effects()])
            sub.append(pin_node)
        node.append(sub)
    return node


class LibraryIndex:
    """Loads vendored .lib/.dcm files and resolves lib_id -> SymbolDef."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self._cache: dict[str, dict[str, SymbolDef]] = {}

    def libraries(self) -> list[str]:
        return sorted(p.stem for p in self.root.glob("*.lib"))

    def _load(self, lib: str) -> dict[str, SymbolDef]:
        if lib not in self._cache:
            path = self.root / f"{lib}.lib"
            if not path.exists():
                raise KeyError(f"symbol library not vendored: {lib}")
            symbols = parse_lib(path)
            docs = parse_dcm(self.root / f"{lib}.dcm")
            for name, sym in symbols.items():
                doc = docs.get(name) or docs.get(sym.name) or {}
                sym.description = sym.description or doc.get("description", "")
                sym.datasheet = sym.datasheet or doc.get("datasheet", "")
                sym.keywords = sym.keywords or doc.get("keywords", "")
            self._cache[lib] = symbols
        return self._cache[lib]

    def get(self, lib_id: str) -> SymbolDef:
        lib, _, name = lib_id.partition(":")
        symbols = self._load(lib)
        if name not in symbols:
            raise KeyError(f"symbol not found in vendored library: {lib_id}")
        sym = symbols[name]
        if sym.name != name:  # alias: emit under requested name
            import copy
            clone = copy.copy(sym)
            clone.name = name
            return clone
        return sym

    def search(self, query: str, limit: int = 20) -> list[dict]:
        query_lower = query.lower()
        hits = []
        for lib in self.libraries():
            for name, sym in self._load(lib).items():
                hay = f"{name} {sym.description} {sym.keywords}".lower()
                if all(tok in hay for tok in query_lower.split()):
                    hits.append({"lib_id": f"{lib}:{name}", "description": sym.description,
                                 "datasheet": sym.datasheet, "pins": len(sym.pins)})
                    if len(hits) >= limit:
                        return hits
        return hits
