import tempfile
import unittest
from pathlib import Path

from kicad_agent.quality import inspect_content


class QualityTests(unittest.TestCase):
    def test_empty_project_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "x.kicad_sch").write_text("(kicad_sch (lib_symbols))")
            (root / "x.kicad_pcb").write_text("(kicad_pcb)")
            self.assertEqual(inspect_content(root)["status"], "empty")

    def test_populated_project_is_detected(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "x.kicad_sch").write_text("(kicad_sch\n (symbol foo))")
            (root / "x.kicad_pcb").write_text("(kicad_pcb\n (footprint bar)\n (segment x))")
            result = inspect_content(root)
            self.assertEqual(result["status"], "populated")
            self.assertEqual(result["tracks"], 1)


if __name__ == "__main__":
    unittest.main()
