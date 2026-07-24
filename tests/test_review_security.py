import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from kicad_agent.agent import DesignJob
from kicad_agent.artifacts import safe_path
from kicad_agent.evidence import validate_public_url


class ReviewTests(unittest.TestCase):
    def test_full_pipeline_review_and_score(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = DesignJob("sec-test", "ESP32 I2C sensor board with BME280 over USB-C",
                            Path(tmp) / "job")
            job.interpret()
            job.confirm_spec()
            manifest = job.generate()
            self.assertEqual(
                [f for f in manifest["review"]["findings"] if f["severity"] == "error"], [])
            score = manifest["score"]
            self.assertIn("factors", score)
            self.assertGreaterEqual(len(score["factors"]), 10)
            self.assertNotIn("production ready", str(manifest).lower())
            self.assertIn("NOT a production-readiness claim", score["statement"])
            project = Path(tmp) / "job" / "rev1" / "project"
            for artifact in ("BOM.csv", "EVIDENCE.json", "DESIGN_REPORT.md", "NETLIST.json"):
                self.assertTrue((project / artifact).exists(), artifact)

    def test_iteration_limit_is_bounded(self):
        from kicad_agent.review import MAX_ITERATIONS
        self.assertLessEqual(MAX_ITERATIONS, 10)


class SecurityTests(unittest.TestCase):
    def test_path_traversal_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for bad in ("../etc/passwd", "/etc/passwd", "~/x", "a/../../b"):
                with self.assertRaises(ValueError, msg=bad):
                    safe_path(root, bad)
            self.assertTrue(str(safe_path(root, "sub/file.txt")).startswith(str(root)))

    def test_ssrf_guards(self):
        for bad in ("http://example.com", "https://127.0.0.1/x", "https://user:pw@host/x"):
            with self.assertRaises(Exception, msg=bad):
                validate_public_url(bad)


if __name__ == "__main__":
    unittest.main()
