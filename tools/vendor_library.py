#!/usr/bin/env python3
"""Vendor official KiCad library data into libdata/ (deterministic, traceable).

Usage: python3 tools/vendor_library.py <kicad-symbols-checkout> <kicad-footprints-checkout>
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIBDATA = ROOT / "libdata"

SYMBOL_LIBS = [
    "Device", "power", "Connector", "Connector_Generic", "Switch", "Diode",
    "Interface_CAN_LIN", "Interface_USB", "Interface_UART", "Regulator_Linear",
    "Regulator_Switching", "RF_Module", "MCU_ST_STM32F1", "MCU_Microchip_ATmega",
    "Sensor", "Sensor_Motion", "Sensor_Pressure", "Sensor_Temperature",
    "Sensor_Humidity", "Transistor_FET", "Amplifier_Operational", "Timer", "Mechanical",
]


def footprints_from_catalog() -> list[str]:
    catalog = json.loads((ROOT / "kicad_agent" / "data" / "parts_catalog.json").read_text())
    fps = set()
    for part in catalog["parts"]:
        if part.get("footprint"):
            fps.add(part["footprint"])
        for alt in part.get("footprint_options", []):
            fps.add(alt)
    return sorted(fps)


def commit_of(path: Path) -> str:
    try:
        return subprocess.run(["git", "-C", str(path), "rev-parse", "HEAD"],
                              capture_output=True, text=True).stdout.strip()
    except Exception:
        return "unknown"


def main() -> None:
    sym_src, fp_src = Path(sys.argv[1]), Path(sys.argv[2])
    (LIBDATA / "symbols").mkdir(parents=True, exist_ok=True)
    for lib in SYMBOL_LIBS:
        for ext in (".lib", ".dcm"):
            src = sym_src / f"{lib}{ext}"
            if src.exists():
                shutil.copy2(src, LIBDATA / "symbols" / src.name)
    missing = []
    for fp in footprints_from_catalog():
        libname, _, name = fp.partition(":")
        src = fp_src / f"{libname}.pretty" / f"{name}.kicad_mod"
        dest = LIBDATA / "footprints" / f"{libname}.pretty" / f"{name}.kicad_mod"
        if src.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
        else:
            missing.append(fp)
    (LIBDATA / "SOURCES.json").write_text(json.dumps({
        "symbols": {"origin": "github.com/KiCad/kicad-symbols (mirror of gitlab.com/kicad/libraries/kicad-symbols)",
                    "commit": commit_of(sym_src), "format": "KiCad v5 .lib/.dcm",
                    "libraries": SYMBOL_LIBS,
                    "license": "CC-BY-SA 4.0 with KiCad Libraries Exception"},
        "footprints": {"origin": "github.com/KiCad/kicad-footprints (mirror of gitlab.com/kicad/libraries/kicad-footprints)",
                       "commit": commit_of(fp_src), "format": ".kicad_mod",
                       "license": "CC-BY-SA 4.0 with KiCad Libraries Exception"},
        "missing_footprints": missing,
    }, indent=2) + "\n")
    if missing:
        print("MISSING footprints:", *("  " + m for m in missing), sep="\n")
    print(f"Vendored {len(SYMBOL_LIBS)} symbol libraries.")


if __name__ == "__main__":
    main()
