import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from kicad_agent.parts import PartsResolver


class PartsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.resolver = PartsResolver()

    def test_every_catalog_entry_resolves_with_vendored_footprint(self):
        for part_id in self.resolver.catalog:
            part = self.resolver.resolve(part_id)
            self.assertIsNotNone(self.resolver.footprint_path(part.footprint),
                                 f"{part_id}: footprint {part.footprint} not vendored")
            self.assertGreater(len(part.symbol.pins) + (1 if part_id.startswith("mech") else 0), 0)

    def test_source_records_are_traceable(self):
        record = self.resolver.resolve("sensor.bme280").source_record()
        for key in ("lib_id", "footprint", "datasheet", "symbol_source", "confidence"):
            self.assertIn(key, record)
        self.assertEqual(record["confidence"], "library_verified")

    def test_arbitrary_library_symbol_resolution(self):
        part = self.resolver.resolve_lib_id("Interface_CAN_LIN:MCP2542FDxMF")
        self.assertGreater(len(part.symbol.pins), 4)

    def test_unknown_part_raises(self):
        with self.assertRaises(KeyError):
            self.resolver.resolve("mcu.made_up_chip")


if __name__ == "__main__":
    unittest.main()
