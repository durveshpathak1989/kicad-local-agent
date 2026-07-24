#!/usr/bin/env python3
"""Generate and validate the representative acceptance designs.

Writes projects to acceptance/results/<id>/ and a summary to
acceptance/results/SUMMARY.md + SUMMARY.json. Fails (exit 1) if any design
produces structural errors or misses its documented expectations.
"""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kicad_agent.agent import DesignJob  # noqa: E402
from launcher import find_kicad_cli      # noqa: E402

RESULTS = ROOT / "acceptance" / "results"


def main() -> int:
    designs = json.loads((ROOT / "acceptance" / "designs.json").read_text())["designs"]
    kicad = find_kicad_cli()
    shutil.rmtree(RESULTS, ignore_errors=True)
    RESULTS.mkdir(parents=True)
    rows, failures = [], 0
    for design in designs:
        job = DesignJob(design["id"], design["prompt"], RESULTS / design["id"],
                        kicad_cli=Path(kicad) if kicad else None)
        job.interpret()
        job.confirm_spec()
        manifest = job.generate()
        errors = [f for f in manifest["review"]["findings"] if f["severity"] == "error"]
        expect = design["expect"]
        problems = []
        if manifest["components"] < expect["min_components"]:
            problems.append(f"components {manifest['components']} < {expect['min_components']}")
        for block in expect["blocks_include"]:
            if block not in manifest["blocks"]:
                problems.append(f"missing block {block}")
        if errors:
            problems.append(f"{len(errors)} structural errors")
        status = "PASS" if not problems else "FAIL"
        failures += bool(problems)
        rows.append({
            "id": design["id"], "status": status, "components": manifest["components"],
            "nets": manifest["nets"], "score": manifest["score"]["overall"],
            "review": manifest["review"]["status"],
            "kicad_validation": manifest["review"]["kicad_validation"].get("status", "not_run"),
            "open_questions": len(manifest["open_questions"]),
            "problems": problems,
        })
        print(f"{status} {design['id']}: {manifest['components']} comps, "
              f"score {manifest['score']['overall']}, "
              f"kicad={rows[-1]['kicad_validation']} {problems or ''}")
    (RESULTS / "SUMMARY.json").write_text(json.dumps(rows, indent=2) + "\n")
    lines = ["# Acceptance results", "",
             f"kicad-cli available: {'yes' if kicad else 'no (structural validation only)'}", "",
             "| Design | Status | Components | Nets | Score | Review | kicad-cli | Open Qs |",
             "|---|---|---|---|---|---|---|---|"]
    for row in rows:
        lines.append(f"| {row['id']} | {row['status']} | {row['components']} | {row['nets']} | "
                     f"{row['score']} | {row['review']} | {row['kicad_validation']} | {row['open_questions']} |")
    (RESULTS / "SUMMARY.md").write_text("\n".join(lines) + "\n")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
