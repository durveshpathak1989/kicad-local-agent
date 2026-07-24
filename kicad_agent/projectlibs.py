"""Write project-local symbol/footprint libraries + lib tables so generated
projects are fully self-contained in KiCad (no 'library not found' warnings)."""

from __future__ import annotations

from pathlib import Path

from .libv5 import to_v6_symbol
from .netlist import Netlist
from .sexpr import QuotedString as Q, dumps


def write_project_libraries(project: Path, netlist: Netlist, resolver) -> dict:
    libs_dir = project / "libs"
    libs_dir.mkdir(exist_ok=True)

    # ---- symbol libraries: one .kicad_sym per source lib, bare symbol names
    by_lib: dict[str, dict] = {}
    for comp in netlist.components:
        symbol = comp.part.symbol
        by_lib.setdefault(symbol.lib, {})[symbol.name] = symbol
    for extra in ("GND", "+3V3", "+5V", "VBUS", "PWR_FLAG"):
        try:
            symbol = resolver.index.get(f"power:{extra}")
            by_lib.setdefault("power", {})[symbol.name] = symbol
        except KeyError:
            pass
    sym_entries = []
    for lib, symbols in sorted(by_lib.items()):
        nodes = ["kicad_symbol_lib", ["version", 20231120],
                 ["generator", Q("kicad_local_agent")]]
        for name, symbol in sorted(symbols.items()):
            node = to_v6_symbol(symbol)
            node[1] = Q(name)  # bare name inside a library file
            nodes.append(node)
        (libs_dir / f"{lib}.kicad_sym").write_text(dumps(nodes) + "\n")
        sym_entries.append(lib)
    sym_table = ["sym_lib_table", ["version", 7]]
    for lib in sym_entries:
        sym_table.append(["lib", ["name", Q(lib)], ["type", Q("KiCad")],
                          ["uri", Q(f"${{KIPRJMOD}}/libs/{lib}.kicad_sym")],
                          ["options", Q("")], ["descr", Q("project-local vendored library")]])
    (project / "sym-lib-table").write_text(dumps(sym_table) + "\n")

    # ---- footprint libraries: copy used .kicad_mod into per-lib .pretty dirs
    from .pcbwriter import FootprintStore
    store = FootprintStore(resolver)
    fp_libs = set()
    for comp in netlist.components:
        footprint = comp.part.footprint
        if not footprint:
            continue
        lib, _, name = footprint.partition(":")
        if resolver.footprint_path(footprint) is None:
            continue
        node = store.get(footprint)
        node[1] = Q(name)  # bare name inside a .pretty library
        dest = libs_dir / f"{lib}.pretty" / f"{name}.kicad_mod"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(dumps(node) + "\n")
        fp_libs.add(lib)
    fp_table = ["fp_lib_table", ["version", 7]]
    for lib in sorted(fp_libs):
        fp_table.append(["lib", ["name", Q(lib)], ["type", Q("KiCad")],
                         ["uri", Q(f"${{KIPRJMOD}}/libs/{lib}.pretty")],
                         ["options", Q("")], ["descr", Q("project-local vendored library")]])
    (project / "fp-lib-table").write_text(dumps(fp_table) + "\n")
    return {"symbol_libs": sym_entries, "footprint_libs": sorted(fp_libs)}
