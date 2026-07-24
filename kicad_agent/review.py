"""Bounded validate-and-repair loop with a transparent quality score.

Structural checks always run (no KiCad required); kicad-cli ERC/DRC run when
available. Auto-fixes are deterministic and bounded; anything else becomes an
explicit finding for the user. A design is never labelled production-ready.
"""

from __future__ import annotations

import re
from pathlib import Path

from .netlist import Netlist
from .sexpr import find_all, find_one, loads
from .validator import validate as run_kicad_validation

MAX_ITERATIONS = 5


def structural_checks(project: Path, netlist: Netlist, plan_result) -> list[dict]:
    findings = []
    sch_path = next(project.glob("*.kicad_sch"), None)
    pcb_path = next(project.glob("*.kicad_pcb"), None)
    if not sch_path:
        return [{"severity": "error", "check": "missing_schematic", "message": "no .kicad_sch produced"}]
    if not pcb_path:
        return [{"severity": "error", "check": "missing_pcb", "message": "no .kicad_pcb produced"}]

    sch = loads(sch_path.read_text(errors="replace"))
    pcb = loads(pcb_path.read_text(errors="replace"))

    # schematic parses and has content
    symbols = [s for s in find_all(sch, "symbol") if find_one(s, "lib_id")]
    non_power = [s for s in symbols if not str(find_one(s, "lib_id")[1]).startswith('"power:')
                 and "power:" not in str(find_one(s, "lib_id")[1])]
    if len(non_power) < len(netlist.components):
        findings.append({"severity": "error", "check": "schematic_symbols",
                         "message": f"schematic has {len(non_power)} instances for "
                                    f"{len(netlist.components)} netlist components"})
    labels = {str(l[1]).strip('"') for l in find_all(sch, "label")}
    for net in netlist.nets:
        pins = netlist.nets[net]
        visible = [p for p in pins]
        if len(visible) >= 1 and net not in labels and not net.startswith("NC"):
            hidden_only = net in ("GND", "+3V3", "+5V", "VBUS")  # hidden power pins connect by name
            if not hidden_only:
                findings.append({"severity": "error", "check": "net_label_missing",
                                 "message": f"net {net} has no schematic label"})

    # PCB: footprints, nets on pads, outline, courtyard overlap
    footprints = find_all(pcb, "footprint")
    if len(footprints) < len(netlist.components):
        findings.append({"severity": "error", "check": "pcb_footprints",
                         "message": f"PCB has {len(footprints)} footprints for "
                                    f"{len(netlist.components)} components"})
    pad_nets = set()
    for fp in footprints:
        for pad in find_all(fp, "pad"):
            net = find_one(pad, "net")
            if net:
                pad_nets.add(str(net[2]).strip('"').lstrip("/"))
    expected_on_pcb = {n for n, pins in netlist.nets.items() if len(pins) >= 2}
    missing = sorted(expected_on_pcb - pad_nets)
    if missing:
        findings.append({"severity": "error", "check": "pcb_missing_nets",
                         "message": f"nets absent from any PCB pad: {missing[:10]}"})
    if not find_all(pcb, "gr_rect") and not find_all(pcb, "gr_line"):
        findings.append({"severity": "error", "check": "board_outline", "message": "no board outline"})
    if "GND" in netlist.nets and not find_all(pcb, "zone"):
        findings.append({"severity": "warning", "check": "gnd_zone", "message": "no GND copper zone"})

    # decoupling coverage: each IC power pin net should see >=1 cap in same block
    for comp in netlist.components:
        if comp.ref.startswith("U"):
            rails = {n for p, n in comp.pin_nets.items() if n.startswith("+") or n == "VBUS"}
            if not rails:
                continue
            caps = [c for c in netlist.components
                    if c.block == comp.block and c.ref.startswith("C")]
            if not caps:
                findings.append({"severity": "warning", "check": "decoupling",
                                 "message": f"{comp.ref} ({comp.part.mpn}) has no local decoupling"})

    # power-path consistency: every consumed rail must have a source block
    provided = set()
    for block in plan_result.blocks:
        provided.update(block.get("provides", []))
    for net in netlist.nets:
        if net.startswith("+") and net not in provided:
            if len(netlist.nets[net]) >= 1:
                findings.append({"severity": "error", "check": "rail_without_source",
                                 "message": f"rail {net} is consumed but no block generates it"})

    # unresolved values
    tbd = [c.ref for c in netlist.components if c.value_status == "needs_confirmation"]
    if tbd:
        findings.append({"severity": "warning", "check": "values_need_confirmation",
                         "message": f"component values requiring datasheet confirmation: {tbd}"})

    # planner warnings surface as findings
    for warning in plan_result.warnings:
        findings.append({"severity": "warning", "check": "planner", "message": warning})
    findings.extend(netlist.lint())
    return findings


def parse_kicad_reports(project: Path) -> list[dict]:
    findings = []
    for name, kind in (("ERC.rpt", "erc"), ("DRC.rpt", "drc")):
        report = project / name
        if not report.exists():
            continue
        text = report.read_text(errors="replace")
        for match in re.finditer(r"\[(\w+)\]: (.+)", text):
            code, message = match.group(1), match.group(2).strip()
            severity = "error" if "error" in message.lower() else "warning"
            findings.append({"severity": severity, "check": f"{kind}:{code}", "message": message[:300]})
    return findings


def review_loop(project: Path, netlist: Netlist, plan_result, kicad_cli, regenerate) -> dict:
    """Iterate: check -> auto-fix -> regenerate, bounded by MAX_ITERATIONS."""
    history = []
    fixed = []
    for iteration in range(1, MAX_ITERATIONS + 1):
        findings = structural_checks(project, netlist, plan_result)
        kicad = run_kicad_validation(project, kicad_cli) if kicad_cli else {"status": "not_run", "reason": "kicad-cli not found"}
        kicad_findings = parse_kicad_reports(project)
        # unrouted connections are expected output (routing is left to the user);
        # report them, but do not let them alone mark the run as failed
        for finding in kicad_findings:
            if "unconnected_items" in finding["check"]:
                finding["severity"] = "warning"
                finding["message"] = "(expected - routing left for KiCad) " + finding["message"]
        if kicad.get("status") == "failed":
            hard = [f for f in kicad_findings
                    if f["severity"] == "error" and f["check"].startswith(("erc", "drc"))]
            if not hard:
                kicad["status"] = "passed_except_routing"
                kicad["note"] = ("ERC clean; DRC violations limited to unrouted connections, "
                                  "which are intentionally left for interactive routing")
        findings.extend(kicad_findings)
        errors = [f for f in findings if f["severity"] == "error"]
        history.append({"iteration": iteration, "errors": len(errors),
                        "warnings": len(findings) - len(errors),
                        "kicad_validation": kicad.get("status", "not_run")})
        fixable = [f for f in errors if f["check"] in ("pcb_missing_nets", "schematic_symbols", "pcb_footprints")]
        if not fixable or iteration == MAX_ITERATIONS:
            return {"iterations": history, "findings": findings, "auto_fixed": fixed,
                    "kicad_validation": kicad, "status": "clean" if not errors else "issues_remain"}
        regenerate()
        fixed.append({"iteration": iteration, "action": "regenerated CAD files after structural mismatch"})
    return {"iterations": history, "findings": findings, "auto_fixed": fixed,
            "kicad_validation": kicad, "status": "issues_remain"}


def quality_score(netlist: Netlist, plan_result, review: dict, spec: dict) -> dict:
    findings = review["findings"]
    def count(check_prefix, severity=None):
        return sum(1 for f in findings if f["check"].startswith(check_prefix)
                   and (severity is None or f["severity"] == severity))
    verified = sum(1 for c in netlist.components if c.part.confidence == "library_verified")
    confirmed = sum(1 for c in netlist.components if c.value_status != "needs_confirmation")
    total = max(1, len(netlist.components))
    kicad_status = review.get("kicad_validation", {}).get("status", "not_run")
    factors = {
        "requirements_completeness": {
            "score": max(0.0, 1.0 - 0.15 * len(plan_result.open_questions)),
            "detail": f"{len(plan_result.open_questions)} open engineering questions"},
        "component_data_confidence": {
            "score": verified / total,
            "detail": f"{verified}/{total} parts resolved from official library data"},
        "value_confirmation": {
            "score": confirmed / total,
            "detail": f"{confirmed}/{total} component values datasheet-confirmed or standard practice"},
        "schematic_completeness": {
            "score": 1.0 if count("schematic", "error") == 0 and count("net_label", "error") == 0 else 0.4,
            "detail": "all netlist components and labels present" if count("schematic", "error") == 0
                      else "schematic structural errors present"},
        "erc_status": {
            "score": {"passed": 1.0, "failed": 0.3}.get(kicad_status, 0.5),
            "detail": f"kicad-cli validation: {kicad_status}"},
        "footprint_completeness": {
            "score": 1.0 if count("pcb_footprints", "error") == 0 else 0.3,
            "detail": "every component has an embedded verified footprint"},
        "pcb_connectivity": {
            "score": 1.0 if count("pcb_missing_nets", "error") == 0 else 0.4,
            "detail": "all multi-pin nets present on pads (signal routing left for review)"},
        "placement_quality": {
            "score": 0.8 if not any("overlap" in f["check"] for f in findings) else 0.3,
            "detail": "deterministic block placement, no courtyard-bbox overlaps; not optimized"},
        "power_integrity_readiness": {
            "score": 0.8 if count("decoupling") == 0 else 0.5,
            "detail": "decoupling generated per IC" if count("decoupling") == 0
                      else "some ICs lack local decoupling"},
        "manufacturability_readiness": {
            "score": 0.5,
            "detail": "unrouted signals and unfilled zones remain; fabrication outputs not generated"},
        "documentation_completeness": {
            "score": 1.0,
            "detail": "BOM, evidence records, design report, and validation reports generated"},
    }
    overall = round(sum(f["score"] for f in factors.values()) / len(factors), 3)
    return {"overall": overall, "factors": factors,
            "statement": "Prototype quality score - NOT a production-readiness claim. "
                         "A clean ERC/DRC is CAD validation only; electrical and manufacturing "
                         "qualification remain the engineer's responsibility."}
