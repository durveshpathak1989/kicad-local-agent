"""Generic native KiCad schematic synthesis from a validated pin-level IR."""

from pathlib import Path
import json
import os


def build_schematic(spec: dict, output: Path) -> dict:
    try:
        import kicad_sch_api as ksa
    except ImportError as exc:
        raise RuntimeError("Run setup-local.command to install the generic schematic engine") from exc

    symbol_dir = "/Applications/KiCad/KiCad.app/Contents/SharedSupport/symbols"
    os.environ.setdefault("KICAD_SYMBOL_DIR", symbol_dir)
    output.parent.mkdir(parents=True, exist_ok=True)
    schematic = ksa.create_schematic(str(spec.get("project_name") or "Generated Circuit"))
    components = list(spec.get("components") or [])
    if not components:
        raise ValueError("No verified components were supplied")
    for index, item in enumerate(components):
        lib_id = str(item.get("lib_id") or "")
        reference = str(item.get("ref") or "")
        footprint = item.get("footprint")
        if ":" not in lib_id or not reference:
            raise ValueError(f"Component {index + 1} requires a KiCad lib_id and reference")
        x = 76.2 + (index % 4) * 38.1
        y = 63.5 + (index // 4) * 38.1
        schematic.components.add(
            lib_id=lib_id, reference=reference, value=str(item.get("value") or lib_id.split(":")[-1]),
            position=(x, y), footprint=str(footprint or ""),
        )
    wired = 0
    for connection in list(spec.get("connections") or []):
        source = connection.get("from") or {}
        target = connection.get("to") or {}
        if not all((source.get("ref"), source.get("pin"), target.get("ref"), target.get("pin"))):
            raise ValueError("Every connection requires from/to ref and pin")
        schematic.add_wire_between_pins(
            str(source["ref"]), str(source["pin"]), str(target["ref"]), str(target["pin"])
        )
        wired += 1
    schematic.save(str(output))
    manifest = {"components": len(components), "connections": wired, "source": "validated pin-level IR"}
    (output.parent / "SYNTHESIS.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest
