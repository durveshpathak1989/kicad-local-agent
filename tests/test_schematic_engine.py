import tempfile
import unittest
from pathlib import Path

from kicad_agent.schematic_engine import build_schematic


class SchematicEngineTests(unittest.TestCase):
    def test_builds_arbitrary_components_from_ir(self):
        try:
            import kicad_sch_api  # noqa: F401
        except ImportError:
            self.skipTest("optional schematic engine is not installed")
        spec = {
            "project_name": "Generic Divider",
            "components": [
                {"ref": "R1", "lib_id": "Device:R", "value": "10k", "footprint": "Resistor_SMD:R_0603_1608Metric"},
                {"ref": "R2", "lib_id": "Device:R", "value": "20k", "footprint": "Resistor_SMD:R_0603_1608Metric"},
            ],
            "connections": [{"from": {"ref": "R1", "pin": "2"}, "to": {"ref": "R2", "pin": "1"}, "net": "VOUT"}],
        }
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "divider.kicad_sch"
            result = build_schematic(spec, output)
            self.assertEqual(result["components"], 2)
            self.assertTrue(output.is_file())
            self.assertIn("Device:R", output.read_text())


if __name__ == "__main__":
    unittest.main()
