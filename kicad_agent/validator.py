"""KiCad CLI parsing and ERC/DRC validation gates."""

import json
import subprocess
import time
from pathlib import Path


def run_command(args: list[str], cwd: Path, timeout: int = 180) -> dict:
    completed = subprocess.run(args, cwd=cwd, text=True, capture_output=True, timeout=timeout)
    return {"exit_code": completed.returncode, "stdout": completed.stdout[-8000:], "stderr": completed.stderr[-8000:]}


def validate(project: Path, kicad_cli: Path | None) -> dict:
    project = project.resolve()
    if not kicad_cli:
        return {"status": "not_run", "reason": "kicad-cli was not found"}
    results = {}
    sch = next(project.glob("*.kicad_sch"), None)
    pcb = next(project.glob("*.kicad_pcb"), None)
    if sch:
        results["erc"] = run_command([str(kicad_cli), "sch", "erc", "--severity-error", "--severity-warning", "--exit-code-violations", "-o", "ERC.rpt", str(sch)], project)
    if pcb:
        results["drc"] = run_command([str(kicad_cli), "pcb", "drc", "--severity-error", "--severity-warning", "--all-track-errors", "--schematic-parity", "--exit-code-violations", "-o", "DRC.rpt", str(pcb)], project)
    status = "passed" if results and all(value["exit_code"] == 0 for value in results.values()) else "failed"
    manifest = {"status": status, "kicad_cli": str(kicad_cli), "checks": results, "timestamp": time.time()}
    (project / "VALIDATION.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest
