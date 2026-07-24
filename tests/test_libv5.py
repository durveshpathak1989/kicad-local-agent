import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from kicad_agent.libv5 import LibraryIndex, parse_lib
from kicad_agent.sexpr import dumps, loads

LIBDATA = Path(__file__).resolve().parent.parent / "libdata" / "symbols"


class LibV5Tests(unittest.TestCase):
    def test_resistor_transform_matches_official_v6(self):
        symbols = parse_lib(LIBDATA / "Device.lib")
        pins = {(p.number, p.x, p.y, p.angle) for p in symbols["R"].pins}
        self.assertEqual(pins, {("1", 0.0, 3.81, 270), ("2", 0.0, -3.81, 90)})

    def test_power_symbol_flags(self):
        symbols = parse_lib(LIBDATA / "power.lib")
        plus3v3 = symbols["+3V3"]
        self.assertTrue(plus3v3.is_power)
        self.assertTrue(plus3v3.pins[0].hidden)
        self.assertEqual(plus3v3.pins[0].etype, "power_in")

    def test_alias_resolution_and_docs(self):
        index = LibraryIndex(LIBDATA)
        symbol = index.get("Regulator_Linear:AMS1117-3.3")
        self.assertEqual(symbol.name, "AMS1117-3.3")
        self.assertEqual(len(symbol.pins), 3)
        esp32 = index.get("RF_Module:ESP32-WROOM-32")
        self.assertIn("espressif", esp32.datasheet.lower())

    def test_v6_conversion_round_trips_sexpr(self):
        index = LibraryIndex(LIBDATA)
        from kicad_agent.libv5 import to_v6_symbol
        node = to_v6_symbol(index.get("Device:C"))
        parsed = loads(dumps(node))
        self.assertEqual(parsed[0], "symbol")

    def test_search_finds_can_transceivers(self):
        index = LibraryIndex(LIBDATA)
        hits = index.search("can transceiver")
        self.assertTrue(any("Interface_CAN_LIN" in h["lib_id"] for h in hits))


if __name__ == "__main__":
    unittest.main()
