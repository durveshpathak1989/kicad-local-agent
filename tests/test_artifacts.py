import tempfile
import unittest
import zipfile
from pathlib import Path

from kicad_agent.artifacts import package_project


class ArtifactTests(unittest.TestCase):
    def test_package_is_stable_and_project_scoped(self):
        with tempfile.TemporaryDirectory() as folder:
            runs = Path(folder)
            project = runs / "job-12345678" / "project"
            project.mkdir(parents=True)
            (project / "board.kicad_pcb").write_text("pcb")
            endpoint = package_project("job-12345678", project, runs)
            archive = runs / "job-12345678" / "kicad-project-job-1234.zip"
            self.assertEqual(endpoint, "/api/jobs/job-12345678/download")
            with zipfile.ZipFile(archive) as bundle:
                self.assertEqual(bundle.namelist(), ["project/board.kicad_pcb"])


if __name__ == "__main__":
    unittest.main()
