"""Native KiCad PCB writer: embedded official footprints, deterministic
block placement, closed outline, mounting holes, net assignment, GND zones,
and net classes (written to the .kicad_pro).

No autorouting is performed or claimed: signal routing is left for review in
KiCad, and unrouted connections are reported transparently.
"""

from __future__ import annotations

import json
import math
import uuid as uuidlib
from pathlib import Path

from .netlist import ComponentInstance, Netlist
from .sexpr import QuotedString as Q, dumps, find_all, find_one, loads


def _uuid() -> str:
    return str(uuidlib.uuid4())


def _quote_layers(node):
    from .sexpr import QuotedString as Q
    for child in node:
        if isinstance(child, list) and child:
            if child[0] in ("layer",) and len(child) > 1 and not isinstance(child[1], Q):
                child[1] = Q(str(child[1]))
            _quote_layers(child)


def modernize_footprint(node, lib_id: str) -> None:
    """Convert legacy (v5-era) .kicad_mod constructs to modern board syntax.

    Deterministic, covers every construct present in the vendored set:
    name token, attr virtual, %R, (width) strokes, v5 center/end/angle arcs,
    3D-model (at ...) offsets.
    """
    import math
    from .sexpr import QuotedString as Q, find_all, find_one

    node[0] = "footprint"
    if len(node) > 1 and not isinstance(node[1], list):
        node[1] = Q(lib_id)            # replace bare v5 name with the full lib id
    # strip legacy timestamps
    node[:] = [c for c in node if not (isinstance(c, list) and c and c[0] in ("tedit", "tstamp"))]
    # attr virtual -> modern exclusion attributes
    attr = find_one(node, "attr")
    if attr and "virtual" in attr:
        attr[:] = ["attr", "exclude_from_pos_files", "exclude_from_bom"]
    # graphic items: (width w) -> (stroke (width w) (type solid)); v5 arcs -> start/mid/end
    for child in node:
        if not isinstance(child, list) or not child:
            continue
        kind = child[0]
        if kind in ("fp_line", "fp_circle", "fp_arc", "fp_rect", "fp_poly"):
            width = find_one(child, "width")
            if width is not None:
                child.remove(width)
                child.append(["stroke", ["width", width[1]], ["type", "solid"]])
        if kind == "fp_arc":
            start = find_one(child, "start")   # v5: this is the CENTER
            end = find_one(child, "end")       # v5: arc start point
            angle = find_one(child, "angle")
            if angle is not None and start is not None and end is not None:
                cx, cy = float(start[1]), float(start[2])
                sx, sy = float(end[1]), float(end[2])
                a = math.radians(float(angle[1]))
                def rot(px, py, ang):
                    dx, dy = px - cx, py - cy
                    return (round(cx + dx * math.cos(ang) - dy * math.sin(ang), 4),
                            round(cy + dx * math.sin(ang) + dy * math.cos(ang), 4))
                mx, my = rot(sx, sy, a / 2)
                ex2, ey2 = rot(sx, sy, a)
                child.remove(angle)
                start[:] = ["start", sx, sy]
                end[:] = ["end", ex2, ey2]
                idx = child.index(end)
                child.insert(idx, ["mid", mx, my])
        if kind == "fp_text":
            # quote the text payload; translate %R/%V placeholders
            if len(child) > 2 and not isinstance(child[2], list):
                text = str(child[2]).replace("%R", "${REFERENCE}").replace("%V", "${VALUE}")
                child[2] = Q(text)
        if kind == "model":
            at = find_one(child, "at")
            if at is not None:
                at[0] = "offset"
    _quote_layers(node)


class FootprintStore:
    def __init__(self, resolver):
        self.resolver = resolver
        self.cache: dict[str, list] = {}

    def get(self, footprint: str) -> list:
        if footprint not in self.cache:
            path = self.resolver.footprint_path(footprint)
            if path is None:
                raise KeyError(f"footprint not vendored: {footprint}")
            node = loads(path.read_text(errors="replace"))
            modernize_footprint(node, footprint)
            self.cache[footprint] = node
        import copy
        return copy.deepcopy(self.cache[footprint])


def footprint_bbox(node) -> tuple:
    xs, ys = [0.0], [0.0]
    for pad in find_all(node, "pad"):
        at = find_one(pad, "at")
        size = find_one(pad, "size")
        if at and size:
            x, y = float(at[1]), float(at[2])
            w, h = float(size[1]) / 2, float(size[2]) / 2
            xs.extend([x - w, x + w]); ys.extend([y - h, y + h])
    for line in find_all(node, "fp_line"):
        layer = find_one(line, "layer")
        if layer and str(layer[1]).strip('"') in ("F.CrtYd", "B.CrtYd", "F.SilkS"):
            for key in ("start", "end"):
                pt = find_one(line, key)
                if pt:
                    xs.append(float(pt[1])); ys.append(float(pt[2]))
    return min(xs), min(ys), max(xs), max(ys)


class PcbWriter:
    def __init__(self, project_name: str, netlist: Netlist, blocks: list[dict],
                 board: dict, resolver):
        self.name = project_name
        self.netlist = netlist
        self.blocks = blocks
        self.board = board
        self.store = FootprintStore(resolver)
        self.origin = (30.0, 30.0)
        self.warnings: list[str] = []
        self.placements: dict[str, tuple] = {}

    # ---------------------------------------------------------------- build

    def build(self) -> str:
        width = float(self.board.get("width_mm", 60))
        height = float(self.board.get("height_mm", 45))
        layers4 = int(self.board.get("layers", 2)) == 4
        # bounded auto-grow: never place overlapping parts on an undersized board
        for _attempt in range(6):
            self.warnings = []
            self.placements = {}
            trial = self._place(width, height)
            if not any("area exhausted" in w for w in self.warnings):
                break
            width, height = round(width * 1.2, 1), round(height * 1.2, 1)
        else:
            self.warnings.append("Board could not be auto-sized after 6 attempts")
        if (width, height) != (float(self.board.get("width_mm", 60)), float(self.board.get("height_mm", 45))):
            self.warnings.append(
                f"Board auto-grown to {width} x {height} mm to fit all footprints without overlap; "
                "confirm mechanical constraints")
            self.board["width_mm"], self.board["height_mm"] = width, height
        # KiCad names root-sheet local-label nets "/<name>"; power-symbol nets stay global
        GLOBAL_NETS = {"GND", "+3V3", "+5V", "VBUS"}
        self.net_alias = {n: (n if n in GLOBAL_NETS else "/" + n)
                          for n in self.netlist.nets}
        net_ids = {"": 0}
        for i, net in enumerate(sorted(self.netlist.nets), start=1):
            net_ids[net] = i

        root = ["kicad_pcb", ["version", 20240108], ["generator", Q("kicad_local_agent")],
                ["general", ["thickness", 1.6], ["legacy_teardrops", "no"]],
                ["paper", Q("A3")], self._layers(layers4),
                ["setup", ["pad_to_mask_clearance", 0],
                 ["allow_soldermask_bridges_in_footprints", "no"]]]
        for net, nid in sorted(net_ids.items(), key=lambda kv: kv[1]):
            root.append(["net", nid, Q(self.net_alias.get(net, net))])

        for comp, (x, y, rot) in trial:
            root.append(self._footprint(comp, x, y, rot, net_ids))

        ox, oy = self.origin
        root.append(["gr_rect", ["start", ox, oy], ["end", round(ox + width, 3), round(oy + height, 3)],
                     ["stroke", ["width", 0.1], ["type", "default"]], ["fill", "none"],
                     ["layer", Q("Edge.Cuts")], ["uuid", _uuid()]])
        root.append(["gr_text", Q(f"{self.name} - PROTOTYPE - unrouted signals remain"),
                     ["at", round(ox + width / 2, 2), round(oy + height + 4, 2), 0],
                     ["layer", Q("Cmts.User")], ["uuid", _uuid()],
                     ["effects", ["font", ["size", 1.0, 1.0], ["thickness", 0.15]]]])
        if "GND" in net_ids:
            root.append(self._zone("GND", net_ids["GND"], "B.Cu", width, height))
            if layers4:
                root.append(self._zone("GND", net_ids["GND"], "In1.Cu", width, height))
        return dumps(root) + "\n"

    def _layers(self, four: bool):
        layers = [["0", Q("F.Cu"), "signal"]]
        if four:
            layers += [["1", Q("In1.Cu"), "power"], ["2", Q("In2.Cu"), "power"]]
        layers += [["31", Q("B.Cu"), "signal"],
                   ["32", Q("B.Adhes"), "user", Q("B.Adhesive")], ["33", Q("F.Adhes"), "user", Q("F.Adhesive")],
                   ["34", Q("B.Paste"), "user"], ["35", Q("F.Paste"), "user"],
                   ["36", Q("B.SilkS"), "user", Q("B.Silkscreen")], ["37", Q("F.SilkS"), "user", Q("F.Silkscreen")],
                   ["38", Q("B.Mask"), "user"], ["39", Q("F.Mask"), "user"],
                   ["40", Q("Dwgs.User"), "user", Q("User.Drawings")], ["41", Q("Cmts.User"), "user", Q("User.Comments")],
                   ["44", Q("Edge.Cuts"), "user"], ["45", Q("Margin"), "user"],
                   ["46", Q("B.CrtYd"), "user", Q("B.Courtyard")], ["47", Q("F.CrtYd"), "user", Q("F.Courtyard")],
                   ["48", Q("B.Fab"), "user"], ["49", Q("F.Fab"), "user"]]
        return ["layers"] + layers

    # ------------------------------------------------------------ placement

    def _place(self, width, height):
        ox, oy = self.origin
        comps = list(self.netlist.components)
        holes = [c for c in comps if c.part.part_id.startswith("mech.hole")]
        connectors = [c for c in comps if c.part.part_id.startswith("conn.")]
        others = [c for c in comps if c not in holes and c not in connectors]
        placed = []

        inset = 4.0
        corners = [(ox + inset, oy + inset), (ox + width - inset, oy + inset),
                   (ox + inset, oy + height - inset), (ox + width - inset, oy + height - inset)]
        for hole, corner in zip(holes, corners):
            placed.append((hole, (*corner, 0)))
            self.placements[hole.ref] = corner
        for hole in holes[4:]:
            placed.append((hole, (ox + width / 2, oy + inset, 0)))

        edge_y = oy + 8.0
        for i, conn in enumerate(connectors):
            node = self.store.get(conn.part.footprint)
            x0, y0, x1, y1 = footprint_bbox(node)
            if i % 2 == 0:  # left edge going down
                x = ox + 6.0 - x0
                y = edge_y - y0
                edge_y += (y1 - y0) + 4.0
                if edge_y > oy + height - 8:
                    edge_y = oy + 8.0
                placed.append((conn, (round(x, 2), round(y, 2), 0)))
            else:          # right edge going down
                x = ox + width - 6.0 - x1
                y = edge_y - y0
                placed.append((conn, (round(x, 2), round(y, 2), 0)))
            self.placements[conn.ref] = placed[-1][1][:2]

        left_clear, right_clear = ox + 14.0, ox + width - 14.0
        for conn, (cx, cy, _rot) in placed:
            if conn in connectors:
                node = self.store.get(conn.part.footprint)
                x0, y0, x1, y1 = footprint_bbox(node)
                if cx + x0 < ox + width / 2:
                    left_clear = max(left_clear, cx + x1 + 2.0)
                else:
                    right_clear = min(right_clear, cx + x0 - 2.0)
        x_cursor, y_cursor = left_clear, oy + 8.0
        row_h = 0.0
        by_block: dict[str, list] = {}
        for comp in others:
            by_block.setdefault(comp.block, []).append(comp)
        for block, members in by_block.items():
            for comp in members:
                node = self.store.get(comp.part.footprint)
                x0, y0, x1, y1 = footprint_bbox(node)
                w = (x1 - x0) + 1.6
                h = (y1 - y0) + 1.6
                if x_cursor + w > right_clear:
                    x_cursor = left_clear
                    y_cursor += row_h + 1.0
                    row_h = 0.0
                if y_cursor + h > oy + height - 4:
                    self.warnings.append(
                        f"Board area exhausted at {comp.ref}; increase board size - remaining "
                        "components share the last row")
                    y_cursor = oy + 8.0
                x = x_cursor - x0
                y = y_cursor - y0
                placed.append((comp, (round(x, 2), round(y, 2), 0)))
                self.placements[comp.ref] = (round(x, 2), round(y, 2))
                x_cursor += w
                row_h = max(row_h, h)
            x_cursor += 2.5
        return placed

    # ------------------------------------------------------------ footprint

    def _footprint(self, comp: ComponentInstance, x, y, rot, net_ids):
        node = self.store.get(comp.part.footprint)
        # position metadata goes right after the (layer ...) node
        layer_index = next((i for i, c in enumerate(node)
                            if isinstance(c, list) and c and c[0] == "layer"), 2)
        node.insert(layer_index + 1, ["uuid", _uuid()])
        node.insert(layer_index + 2, ["at", x, y, rot])
        for text in find_all(node, "fp_text"):
            kind = text[1]
            if kind == "reference":
                text[2] = Q(comp.ref)
            elif kind == "value":
                text[2] = Q(comp.value)
        for pad in find_all(node, "pad"):
            number = str(pad[1]).strip('"')
            net = comp.pin_nets.get(number)
            if net and net in net_ids:
                size_index = next((i for i, c in enumerate(pad)
                                   if isinstance(c, list) and c[0] == "layers"), len(pad))
                pad.insert(size_index + 1, ["net", net_ids[net], Q(self.net_alias.get(net, net))])
        return node

    def _zone(self, net, nid, layer, width, height):
        ox, oy = self.origin
        pts = ["pts", ["xy", ox, oy], ["xy", round(ox + width, 3), oy],
               ["xy", round(ox + width, 3), round(oy + height, 3)], ["xy", ox, round(oy + height, 3)]]
        return ["zone", ["net", nid], ["net_name", Q(net)], ["layer", Q(layer)],
                ["uuid", _uuid()], ["hatch", "edge", 0.5],
                ["connect_pads", ["clearance", 0.3]], ["min_thickness", 0.25],
                ["filled_areas_thickness", "no"],
                ["fill", "yes", ["thermal_gap", 0.5], ["thermal_bridge_width", 0.5]],
                ["polygon", pts]]


def write_pcb(path: Path, project_name: str, netlist: Netlist, blocks: list[dict],
              board: dict, resolver) -> dict:
    writer = PcbWriter(project_name, netlist, blocks, board, resolver)
    text = writer.build()
    path.write_text(text)
    return {"file": path.name, "footprints": len(netlist.components),
            "warnings": writer.warnings, "placements": {k: list(v) for k, v in writer.placements.items()}}


def write_project_file(path: Path, project_name: str, netlist: Netlist) -> None:
    classes = []
    for name, spec in netlist.net_classes.items():
        entry = {
            "name": name, "clearance": spec.get("clearance", 0.2),
            "track_width": spec.get("trace_width", 0.25),
            "via_diameter": spec.get("via_dia", 0.6), "via_drill": spec.get("via_drill", 0.3),
            "microvia_diameter": 0.3, "microvia_drill": 0.1,
            "diff_pair_width": 0.3 if spec.get("diff_pair") else 0.2,
            "diff_pair_gap": 0.2, "wire_width": 6, "bus_width": 12,
            "line_style": 0, "pcb_color": "rgba(0, 0, 0, 0.000)",
            "schematic_color": "rgba(0, 0, 0, 0.000)",
        }
        classes.append(entry)
    assignments = {}
    for name, spec in netlist.net_classes.items():
        for net in spec.get("nets", []):
            assignments[net] = name
    project = {
        "board": {"design_settings": {"defaults": {}, "rules": {
            "min_copper_edge_clearance": 0.3, "min_track_width": 0.2,
            "min_via_diameter": 0.5}}},
        "boards": [], "cvpcb": {}, "erc": {}, "libraries": {},
        "meta": {"filename": f"{project_name}.kicad_pro", "version": 1},
        "net_settings": {"classes": classes, "netclass_assignments": assignments,
                          "meta": {"version": 3}},
        "pcbnew": {}, "schematic": {"legacy_lib_dir": "", "legacy_lib_list": []},
        "sheets": [], "text_variables": {},
    }
    path.write_text(json.dumps(project, indent=2) + "\n")
