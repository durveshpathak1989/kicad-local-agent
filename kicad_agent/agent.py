"""Design agent state machine: intake -> clarify -> resolve -> generate ->
review loop -> package. The LLM (Ollama) is optional and only interprets
requirements / reviews output through schema-validated JSON; all CAD files are
written deterministically."""

from __future__ import annotations

import json
import re
import urllib.request
from pathlib import Path

from . import report as report_mod
from .artifacts import package_project
from .parts import PartsResolver
from .pcbwriter import write_pcb, write_project_file
from .planner import plan
from .review import quality_score, review_loop
from .schwriter import write_schematic
from .spec import (apply_defaults, blank_spec, clarification_questions,
                   interpret_prompt, normalize_spec, validate_spec)

STATES = ["understanding_requirements", "waiting_for_clarification", "resolving_components",
          "creating_schematic", "running_erc", "creating_pcb", "running_drc",
          "reviewing_design", "applying_revision", "ready_for_user_review",
          "blocked_missing_information"]

SPEC_PROMPT = """Convert the hardware request into the JSON design spec schema below.
Fill only what the request supports; never invent electrical facts. Unknowns go to open_questions.
Schema keys: project_name, purpose, input_supply {vmin,vmax,kind}, rails [{voltage,max_current_a}],
interfaces [usb_power|usb_uart|can|i2c_header|spi_header|uart_header|swd], sensors
[sensor.bme280|sensor.mpu6050|battery_monitor], actuators [{kind:esc_outputs|rc_input,count}],
connectors [conn.screw2|conn.barrel], board {width_mm,height_mm,layers,mounting_holes},
preferences {mcu: mcu.esp32_wroom32|mcu.stm32f103c8, status_led}, safety_critical [],
open_questions [], assumptions [].
Return ONE JSON object, no markdown."""


def ollama_interpret(prompt: str, model: str, base_url: str, timeout: int = 90) -> dict | None:
    """Schema-validated LLM interpretation with one retry-with-correction."""
    messages = [{"role": "system", "content": SPEC_PROMPT},
                {"role": "user", "content": prompt}]
    for attempt in range(2):
        try:
            request = urllib.request.Request(
                f"{base_url}/api/chat",
                data=json.dumps({"model": model, "messages": messages, "stream": False,
                                 "format": "json",
                                 "options": {"temperature": 0.05, "num_ctx": 4096,
                                             "num_predict": 1024}}).encode(),
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(request, timeout=timeout) as response:
                content = json.loads(response.read()).get("message", {}).get("content", "")
            match = re.search(r"\{.*\}", content, re.DOTALL)
            candidate = json.loads(match.group(0) if match else content)
            merged = blank_spec()
            for key in merged:
                if key in candidate and isinstance(candidate[key], type(merged[key])):
                    merged[key] = candidate[key]
            merged.setdefault("assumptions", []).append(
                f"Specification interpreted by local model {model}; review before generation.")
            errors = validate_spec(merged)
            if not errors:
                return merged
            messages.append({"role": "assistant", "content": content})
            messages.append({"role": "user", "content":
                             "Your JSON failed validation: " + "; ".join(errors) +
                             ". Return one corrected JSON object."})
        except Exception:
            return None
    return None


class DesignJob:
    def __init__(self, job_id: str, prompt: str, workdir: Path,
                 model: str = "", ollama_url: str = "http://127.0.0.1:11434",
                 kicad_cli: Path | None = None, on_update=None):
        self.id = job_id
        self.prompt = prompt
        self.workdir = workdir
        self.model = model
        self.ollama_url = ollama_url
        self.kicad_cli = kicad_cli
        self.on_update = on_update or (lambda **kw: None)
        self.state = "understanding_requirements"
        self.spec: dict = {}
        self.questions: list = []
        self.revisions: list = []
        self.interpreter = "deterministic"
        self.activity: list = []

    PROGRESS = {
        "understanding_requirements": 0.10, "waiting_for_clarification": 0.15,
        "resolving_components": 0.35, "creating_schematic": 0.55, "running_erc": 0.65,
        "creating_pcb": 0.75, "running_drc": 0.85, "reviewing_design": 0.92,
        "applying_revision": 0.30, "ready_for_user_review": 1.0,
        "blocked_missing_information": 1.0,
    }

    def log(self, message: str) -> None:
        import time as _t
        self.activity.append({"t": round(_t.time(), 2), "state": self.state, "message": message})
        self.activity = self.activity[-40:]

    def update(self, detail: str = "", **kw):
        if detail:
            self.log(detail)
        self.on_update(state=self.state, detail=detail,
                       progress=self.PROGRESS.get(self.state, 0.0), **kw)

    def interpret(self) -> dict:
        self.state = "understanding_requirements"
        self.update(detail="Interpreting the request")
        spec = None
        if self.model:
            spec = ollama_interpret(self.prompt, self.model, self.ollama_url)
            if spec:
                self.interpreter = f"ollama:{self.model}"
        if spec is None:
            spec = interpret_prompt(self.prompt)
        keyword_spec = interpret_prompt(self.prompt)
        # union of deterministic + model findings so model omissions don't lose features
        for key in ("interfaces", "sensors"):
            for item in keyword_spec[key]:
                if item not in spec[key]:
                    spec[key].append(item)
        if not spec["actuators"]:
            spec["actuators"] = keyword_spec["actuators"]
        if not spec["preferences"].get("mcu") and keyword_spec["preferences"].get("mcu"):
            spec["preferences"]["mcu"] = keyword_spec["preferences"]["mcu"]
        if not spec["input_supply"] and keyword_spec["input_supply"]:
            spec["input_supply"] = keyword_spec["input_supply"]
        if not spec["rails"] and keyword_spec["rails"]:
            spec["rails"] = keyword_spec["rails"]
        dropped = normalize_spec(spec)
        for note in dropped:
            self.log(f"Interpreter cleanup: {note}")
        self.spec = spec
        self.questions = clarification_questions(spec)
        self.state = "waiting_for_clarification" if self.questions else "resolving_components"
        self.update(spec=spec, questions=self.questions, interpreter=self.interpreter)
        return spec

    def confirm_spec(self, edited_spec: dict | None = None) -> list[str]:
        if edited_spec:
            errors = validate_spec(edited_spec)
            if errors:
                return errors
            self.spec = edited_spec
        apply_defaults(self.spec)
        return []

    def generate(self) -> dict:
        name = re.sub(r"[^A-Za-z0-9_-]+", "_", self.spec.get("project_name") or "Design").strip("_")[:64] or "Design"
        revision = len(self.revisions) + 1
        project = self.workdir / f"rev{revision}" / "project"
        project.mkdir(parents=True, exist_ok=True)

        self.state = "resolving_components"
        self.update(detail="Resolving components against library evidence")
        resolver = PartsResolver()
        plan_result = plan(self.spec, resolver)
        self.log(f"Resolved {len(plan_result.netlist.components)} components across "
                 f"{len(plan_result.blocks)} functional blocks: "
                 f"{', '.join(b['name'] for b in plan_result.blocks)}")
        for q in plan_result.open_questions:
            self.log(f"Open question: {q}")

        self.state = "creating_schematic"
        self.update(detail=f"Writing native schematic ({len(plan_result.netlist.components)} components)")
        sch_manifest = write_schematic(project / f"{name}.kicad_sch", name,
                                       plan_result.netlist, plan_result.blocks)
        self.state = "creating_pcb"
        self.update(detail="Writing native PCB")
        pcb_manifest = write_pcb(project / f"{name}.kicad_pcb", name, plan_result.netlist,
                                 plan_result.blocks, self.spec["board"], resolver)
        write_project_file(project / f"{name}.kicad_pro", name, plan_result.netlist)
        from .projectlibs import write_project_libraries
        write_project_libraries(project, plan_result.netlist, resolver)
        self.log("Wrote project-local symbol/footprint libraries and lib tables")

        self.state = "running_erc"
        self.update(detail="Checking schematic connectivity and running ERC (if KiCad present)")
        self.state = "running_drc"
        self.update(detail="Checking board and running DRC (if KiCad present)")
        self.state = "reviewing_design"
        self.update(detail="Reviewing findings and scoring the design")

        def regenerate():
            write_schematic(project / f"{name}.kicad_sch", name, plan_result.netlist, plan_result.blocks)
            write_pcb(project / f"{name}.kicad_pcb", name, plan_result.netlist,
                      plan_result.blocks, self.spec["board"], resolver)

        review = review_loop(project, plan_result.netlist, plan_result, self.kicad_cli, regenerate)
        score = quality_score(plan_result.netlist, plan_result, review, self.spec)
        report_mod.write_outputs(project, name, self.spec, plan_result, review, score,
                                 sch_manifest, pcb_manifest)
        (project / "DESIGN_REQUEST.md").write_text(
            f"# Design request\n\n{self.prompt}\n\n_Interpreted by: {self.interpreter}_\n")
        download = package_project(self.id, project, self.workdir.parent)
        manifest = {
            "revision": revision, "project_name": name,
            "components": len(plan_result.netlist.components),
            "nets": len(plan_result.netlist.nets),
            "blocks": [b["name"] for b in plan_result.blocks],
            "schematic": sch_manifest, "pcb": pcb_manifest,
            "review": review, "score": score,
            "open_questions": plan_result.open_questions,
            "warnings": plan_result.warnings + pcb_manifest.get("warnings", []),
            "download": download,
            "board": dict(self.spec["board"]),
        }
        self.revisions.append(manifest)
        errs = len([f for f in review["findings"] if f["severity"] == "error"])
        warns = len([f for f in review["findings"] if f["severity"] == "warning"])
        self.log(f"Done: {manifest['components']} components, {manifest['nets']} nets, "
                 f"review {review['status']} ({errs} errors, {warns} warnings), "
                 f"quality score {score['overall']}")
        self.state = "ready_for_user_review"
        self.update(revision=manifest)
        return manifest

    def revise(self, instruction: str) -> dict:
        self.state = "applying_revision"
        self.update(detail=f"Applying revision: {instruction[:120]}")
        extra = interpret_prompt(instruction)
        for key in ("interfaces", "sensors"):
            for item in extra[key]:
                if item not in self.spec[key]:
                    self.spec[key].append(item)
        for actuator in extra["actuators"]:
            if actuator not in self.spec["actuators"]:
                self.spec["actuators"].append(actuator)
        if extra["input_supply"]:
            self.spec["input_supply"] = extra["input_supply"]
        for rail in extra["rails"]:
            if not any(abs(r["voltage"] - rail["voltage"]) < 0.01 for r in self.spec["rails"]):
                self.spec["rails"].append(rail)
        size = re.search(r"(\d{2,3})\s*(?:x|by)\s*(\d{2,3})\s*mm", instruction.lower())
        if size:
            self.spec["board"]["width_mm"] = float(size.group(1))
            self.spec["board"]["height_mm"] = float(size.group(2))
        if re.search(r"4[ -]layer", instruction.lower()):
            self.spec["board"]["layers"] = 4
        self.spec["assumptions"].append(f"Revision {len(self.revisions) + 1}: {instruction}")
        return self.generate()
