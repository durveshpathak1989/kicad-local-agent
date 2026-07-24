"""Component-resolution layer: curated catalog + vendored official KiCad data.

Every resolved part carries a traceable source record. Parts never resolve to
invented pinouts: symbol pin maps come from the vendored official libraries,
footprint pairings from official library metadata (F2/FPLIST) recorded in the
catalog. Unknown requests return unresolved records with precise questions.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .libv5 import LibraryIndex, SymbolDef

ROOT = Path(__file__).resolve().parent.parent
LIBDATA = ROOT / "libdata"
CATALOG_PATH = Path(__file__).resolve().parent / "data" / "parts_catalog.json"


@dataclass
class ResolvedPart:
    part_id: str
    lib_id: str
    footprint: str
    symbol: SymbolDef
    manufacturer: str = ""
    mpn: str = ""
    ratings: dict = field(default_factory=dict)
    notes: str = ""
    generic: bool = False
    confidence: str = "library_verified"
    concerns: list = field(default_factory=list)

    def source_record(self) -> dict:
        return {
            "part_id": self.part_id,
            "lib_id": self.lib_id,
            "footprint": self.footprint,
            "manufacturer": self.manufacturer,
            "mpn": self.mpn,
            "datasheet": self.symbol.datasheet,
            "symbol_source": "official KiCad symbol library (vendored snapshot, libdata/SOURCES.json)",
            "footprint_source": "official KiCad footprint library (vendored snapshot)",
            "pin_count": len(self.symbol.pins),
            "ratings": self.ratings,
            "confidence": self.confidence,
            "concerns": self.concerns,
        }


class PartsResolver:
    def __init__(self, libdata: Path = LIBDATA, catalog_path: Path = CATALOG_PATH):
        self.index = LibraryIndex(libdata / "symbols")
        self.catalog = {p["id"]: p for p in json.loads(catalog_path.read_text())["parts"]}
        self.fp_root = libdata / "footprints"

    def footprint_path(self, footprint: str) -> Path | None:
        lib, _, name = footprint.partition(":")
        path = self.fp_root / f"{lib}.pretty" / f"{name}.kicad_mod"
        return path if path.exists() else None

    def resolve(self, part_id: str) -> ResolvedPart:
        if part_id not in self.catalog:
            raise KeyError(f"part not in curated catalog: {part_id}")
        entry = self.catalog[part_id]
        symbol = self.index.get(entry["lib_id"])
        concerns = []
        footprint = entry["footprint"]
        if self.footprint_path(footprint) is None:
            for alt in entry.get("footprint_options", []):
                if self.footprint_path(alt) is not None:
                    footprint, concerns = alt, [f"primary footprint {entry['footprint']} not vendored; using documented alternative"]
                    break
            else:
                concerns = [f"footprint {footprint} is not vendored; PCB placement will fail"]
        return ResolvedPart(
            part_id=part_id, lib_id=entry["lib_id"], footprint=footprint, symbol=symbol,
            manufacturer=entry.get("manufacturer", ""), mpn=entry.get("mpn", ""),
            ratings=entry.get("ratings", {}), notes=entry.get("notes", ""),
            generic=bool(entry.get("generic")), concerns=concerns,
        )

    def resolve_lib_id(self, lib_id: str, footprint: str | None = None) -> ResolvedPart:
        """Resolve an arbitrary symbol from the vendored official libraries."""
        symbol = self.index.get(lib_id)
        concerns = []
        confidence = "library_verified"
        if footprint and self.footprint_path(footprint) is None:
            concerns.append(f"user footprint {footprint} is not vendored; supply the .kicad_mod or install libraries")
            confidence = "footprint_unverified"
        if not footprint:
            default = symbol.fields.get(2, "")
            if default and self.footprint_path(default):
                footprint = default
            else:
                footprint = default or ""
                concerns.append("no vendored footprint pairing; user must confirm a footprint before PCB generation")
                confidence = "footprint_unverified"
        return ResolvedPart(part_id=f"library:{lib_id}", lib_id=lib_id, footprint=footprint or "",
                            symbol=symbol, confidence=confidence, concerns=concerns)

    def search(self, query: str, limit: int = 20) -> list[dict]:
        return self.index.search(query, limit)

    def catalog_summary(self) -> list[dict]:
        return [{"id": k, "lib_id": v["lib_id"], "category": v["category"],
                 "mpn": v.get("mpn", ""), "footprint": v["footprint"]}
                for k, v in self.catalog.items()]
