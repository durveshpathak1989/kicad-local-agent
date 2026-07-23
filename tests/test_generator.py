import json
import tempfile
import unittest
from pathlib import Path

from kicad_agent.artifacts import safe_path
from kicad_agent.generator import clean_name, create_viewable_project


class GeneratorTests(unittest.TestCase):
    def test_native_project_artifacts_are_created(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            create_viewable_project(
                root, "Sensor Board", "Create a sensor board", 4, 40, 30,
                {"summary": "test", "components": [], "connections": []},
            )
            self.assertTrue((root / "Sensor_Board.kicad_pro").is_file())
            self.assertTrue((root / "Sensor_Board.kicad_sch").is_file())
            self.assertTrue((root / "Sensor_Board.kicad_pcb").is_file())
            json.loads((root / "Sensor_Board.kicad_pro").read_text())
            self.assertIn('(2 "In1.Cu" power)', (root / "Sensor_Board.kicad_pcb").read_text())
            self.assertIn("(lib_symbols)", (root / "Sensor_Board.kicad_sch").read_text())

    def test_project_names_and_dimensions_are_bounded(self):
        self.assertEqual(clean_name(" My unsafe/name "), "My_unsafe_name")
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            create_viewable_project(root, "x", "test", 2, 9999, -4, {})
            board = (root / "x.kicad_pcb").read_text()
            self.assertIn("(end 320.000 30.000)", board)

    def test_safe_path_rejects_escape(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                safe_path(Path(folder), "../escape.txt")


if __name__ == "__main__":
    unittest.main()
