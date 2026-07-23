"""Artifact-content gates that prevent empty CAD projects being called output."""

import re
from pathlib import Path


def inspect_content(project: Path) -> dict:
    schematic = next(project.glob("*.kicad_sch"), None)
    board = next(project.glob("*.kicad_pcb"), None)
    schematic_text = schematic.read_text(errors="replace") if schematic else ""
    board_text = board.read_text(errors="replace") if board else ""
    symbol_instances = len(re.findall(r"\n\s*\(symbol\s", schematic_text))
    footprints = len(re.findall(r"\n\s*\(footprint\s", board_text))
    tracks = len(re.findall(r"\n\s*\(segment\s", board_text))
    vias = len(re.findall(r"\n\s*\(via\s", board_text))
    populated = symbol_instances > 0 and footprints > 0
    return {"status": "populated" if populated else "empty", "symbol_instances": symbol_instances,
            "footprints": footprints, "tracks": tracks, "vias": vias}
