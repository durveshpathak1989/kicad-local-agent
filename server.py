#!/usr/bin/env python3
"""Local-only Ollama + KiCad agent service. No third-party Python packages."""

from __future__ import annotations

import json
import os
import re
import base64
import shutil
import threading
import urllib.error
import urllib.request
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from kicad_agent.agent import DesignJob
from kicad_agent.artifacts import package_project as package_project_to, safe_path
from kicad_agent.generator import clean_name, create_viewable_project
from kicad_agent.evidence import fetch_page, search_web
from kicad_agent.quality import inspect_content
from kicad_agent.schematic_engine import build_schematic
from kicad_agent.validator import run_command, validate as validate_with


ROOT = Path(__file__).resolve().parent
TEMPLATE = ROOT / "reference" / "ESP32_FlightController"
RUNS = ROOT / "runs"
OLLAMA = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
KICAD_CANDIDATES = [
    os.environ.get("KICAD_CLI", ""),
    shutil.which("kicad-cli") or "",
    "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli",
]
KICAD = next((Path(p) for p in KICAD_CANDIDATES if p and Path(p).is_file()), None)
MAX_BODY = 8_000_000
MAX_TOOL_STEPS = 8
MAX_READ = 12_000
JOBS: dict[str, dict] = {}
DESIGNS: dict[str, DesignJob] = {}
DESIGN_META: dict[str, dict] = {}
LOCK = threading.Lock()
WEBUI = ROOT / "webui"
SECURITY_LOG = RUNS / "security.log"

MIME = {".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css",
        ".svg": "image/svg+xml", ".png": "image/png", ".json": "application/json"}


def log_security(event: str) -> None:
    try:
        RUNS.mkdir(exist_ok=True)
        with open(SECURITY_LOG, "a") as handle:
            handle.write(json.dumps({"time": __import__("time").time(), "event": event}) + "\n")
    except OSError:
        pass


SYSTEM_PROMPT = """You are a conservative KiCad coding agent operating on a COPY of a validated reference project.
Your response MUST be one JSON object and no markdown.

Available responses:
{"action":"tool","tool":"list_files","args":{}}
{"action":"tool","tool":"read_file","args":{"path":"relative/path","start":0,"limit":12000}}
{"action":"tool","tool":"search_text","args":{"query":"literal text","glob":"*.kicad_sch"}}
{"action":"tool","tool":"replace_text","args":{"path":"relative/path","old":"exact text","new":"replacement","count":1}}
{"action":"tool","tool":"write_file","args":{"path":"relative/path","content":"complete UTF-8 text"}}
{"action":"tool","tool":"run_validation","args":{}}
{"action":"final","summary":"what changed","limitations":["..."],"validation":"passed|failed|not_run"}

Rules:
- Inspect before editing. Never invent a footprint, pinout, rating, MPN, or LCSC number.
- Keep all paths relative. Do not request shell commands, network access, or secrets.
- Preserve project connectivity unless the user explicitly requests a change.
- Update DESIGN_REQUEST.md with the request, assumptions, and unresolved engineering questions.
- Run validation after edits. If validation fails, inspect the report and attempt a correction.
- Never claim production-ready. A clean ERC/DRC is only CAD validation; physical qualification remains required.
- With a small local model, prefer a small accurate change over broad speculative redesign.
"""

SPEC_PROMPT = """Convert the hardware request and supplied evidence into a conservative KiCad design brief.
Return exactly one JSON object with these keys: project_name, summary,
requirements, components, connections, assumptions, unresolved_questions, evidence.
components must be an array of objects with ref, lib_id, value, footprint and status.
lib_id must be an installed KiCad Library:Symbol identifier backed by evidence.
connections must contain from and to objects, each with ref and exact pin, plus net. Use null for an
unknown footprint and status=unverified. Never invent a pinout, rating,
footprint, manufacturer part number, or completed circuit. Every factual circuit
claim must point to a supplied evidence URL or schematic-image observation.
If evidence is insufficient, put precise requests in unresolved_questions."""

VISION_PROMPT = """Read this schematic image conservatively. Return JSON with
visible_components, visible_net_labels, visible_connections, unreadable_areas,
and questions. Transcribe only what is legible. Never infer hidden connections,
pin numbers, values, or part numbers."""


def json_request(url: str, payload: dict | None = None, timeout: int = 600) -> dict:
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.loads(response.read())


def copy_template(destination: Path) -> None:
    destination.mkdir(parents=True)
    keep = [
        "ESP32_FlightController.kicad_pro",
        "ESP32_FlightController.kicad_sch",
        "ESP32_FlightController.kicad_pcb",
        "ESP32_FlightController-cache.lib",
        "fp-lib-table",
        "sym-lib-table",
        "FlightController_Custom.pretty",
        "HANDOFF.md",
    ]
    for name in keep:
        source = TEMPLATE / name
        if source.is_dir():
            shutil.copytree(source, destination / name)
        elif source.exists():
            shutil.copy2(source, destination / name)


def package_project(job_id: str, project: Path) -> str:
    return package_project_to(job_id, project, RUNS)


def validate(project: Path) -> dict:
    return validate_with(project, KICAD)


def tool_call(project: Path, name: str, args: dict) -> dict:
    if name == "list_files":
        files = [str(p.relative_to(project)) for p in project.rglob("*") if p.is_file()]
        return {"files": sorted(files)[:300]}
    if name == "read_file":
        path = safe_path(project, str(args.get("path", "")))
        start = max(0, int(args.get("start", 0)))
        limit = min(MAX_READ, max(1, int(args.get("limit", MAX_READ))))
        text = path.read_text(errors="replace")
        return {"path": str(path.relative_to(project)), "start": start, "content": text[start:start + limit], "total": len(text)}
    if name == "search_text":
        query = str(args.get("query", ""))
        pattern = str(args.get("glob", "*"))
        if not query:
            raise ValueError("search query is required")
        hits = []
        for path in project.rglob(pattern):
            if not path.is_file() or path.stat().st_size > 3_000_000:
                continue
            for number, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
                if query in line:
                    hits.append({"path": str(path.relative_to(project)), "line": number, "text": line[:500]})
                    if len(hits) >= 80:
                        return {"hits": hits, "truncated": True}
        return {"hits": hits}
    if name == "replace_text":
        path = safe_path(project, str(args.get("path", "")))
        old, new = str(args.get("old", "")), str(args.get("new", ""))
        count = min(20, max(1, int(args.get("count", 1))))
        if not old:
            raise ValueError("old text is required")
        original = path.read_text()
        occurrences = original.count(old)
        if occurrences < count:
            raise ValueError(f"requested {count} replacement(s), found {occurrences}")
        path.write_text(original.replace(old, new, count))
        return {"path": str(path.relative_to(project)), "replacements": count}
    if name == "write_file":
        path = safe_path(project, str(args.get("path", "")))
        if path.suffix.lower() not in {".md", ".txt", ".json", ".csv", ".kicad_pro", ".kicad_sch", ".kicad_pcb", ".kicad_mod", ".kicad_sym"}:
            raise ValueError("file type is not permitted")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(str(args.get("content", "")))
        return {"path": str(path.relative_to(project)), "bytes": path.stat().st_size}
    if name == "run_validation":
        return validate(project)
    raise ValueError(f"unknown tool: {name}")


def extract_json(text: str) -> dict:
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            raise ValueError("model did not return a JSON object")
        return json.loads(match.group(0))


def update_job(job_id: str, **values) -> None:
    with LOCK:
        JOBS[job_id].update(values)


def run_populated_prototype(job_id: str, prompt: str) -> None:
    project = RUNS / job_id / "project"
    try:
        update_job(job_id, status="running", step=1, phase="Copying populated ESP32 reference")
        copy_template(project)
        (project / "DESIGN_REQUEST.md").write_text(
            "# Design request\n\n" + prompt +
            "\n\n## Generation mode\n\nPopulated ESP32 flight-controller reference baseline.\n"
        )
        update_job(job_id, status="running", step=2, phase="Checking for real schematic and PCB content")
        quality = inspect_content(project)
        if quality["status"] != "populated":
            raise ValueError("Content gate rejected an empty schematic or PCB")
        update_job(job_id, status="running", step=3, phase="Running KiCad ERC and DRC")
        manifest = validate(project)
        download = package_project(job_id, project)
        update_job(
            job_id, status="complete", step=3, phase="Populated artifact ready", quality=quality,
            validation=manifest, download=download, log=[],
            final={
                "summary": f"Packaged a populated ESP32 prototype with {quality['symbol_instances']} schematic symbols and {quality['footprints']} PCB footprints.",
                "limitations": [
                    "This is the existing ESP32 flight-controller reference baseline, not a newly synthesized arbitrary circuit.",
                    "Review fresh ERC/DRC results and complete electrical and manufacturing qualification before fabrication.",
                ],
                "validation": manifest.get("status", "not_run"),
            },
        )
    except Exception as exc:
        update_job(job_id, status="failed", error=str(exc))


def run_new_project(job_id: str, model: str, prompt: str, options: dict) -> None:
    project = RUNS / job_id / "project"
    fallback_spec = {
        "project_name": options.get("project_name") or "KiCad_Local_Agent_Project",
        "summary": prompt,
        "requirements": [], "components": [], "connections": [],
        "assumptions": ["A native, viewable KiCad starter was requested."],
        "unresolved_questions": [
            "Component pinouts, ratings, footprints, and connectivity require verification."
        ],
    }
    spec = fallback_spec
    model_warning = None
    evidence = {"search_results": [], "pages": [], "image_analysis": None, "errors": []}
    try:
        update_job(job_id, status="running", step=1, phase="Researching circuit evidence")
        for url in list(options.get("reference_urls") or [])[:5]:
            try:
                evidence["pages"].append(fetch_page(str(url)))
            except Exception as exc:
                evidence["errors"].append(f"{url}: {exc}")
        if options.get("web_research", True):
            try:
                evidence["search_results"] = search_web(prompt + " schematic circuit datasheet", 5)
            except Exception as exc:
                evidence["errors"].append(f"web search: {exc}")
        image = options.get("schematic_image") or {}
        if image.get("data"):
            try:
                vision_model = str(options.get("vision_model") or "moondream:1.8b")
                raw = str(image["data"]).split(",", 1)[-1]
                base64.b64decode(raw, validate=True)
                vision = json_request(f"{OLLAMA}/api/chat", {
                    "model": vision_model,
                    "messages": [{"role": "user", "content": VISION_PROMPT, "images": [raw]}],
                    "stream": False,
                    "options": {"temperature": 0.0, "num_ctx": 4096, "num_predict": 1024},
                }, timeout=120)
                content = vision.get("message", {}).get("content", "")
                try:
                    evidence["image_analysis"] = extract_json(content)
                except Exception:
                    evidence["image_analysis"] = {"transcription": content}
            except Exception as exc:
                evidence["errors"].append(f"schematic image analysis: {exc}")
        update_job(job_id, status="running", step=2, phase="Creating evidence-backed netlist brief")
        response = json_request(f"{OLLAMA}/api/chat", {
            "model": model,
            "messages": [
                {"role": "system", "content": SPEC_PROMPT},
                {"role": "user", "content": prompt + "\n\nEVIDENCE:\n" + json.dumps(evidence)[:8_000]},
            ],
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.05, "num_ctx": 4096, "num_predict": 1024},
        }, timeout=120)
        candidate = extract_json(response.get("message", {}).get("content", ""))
        if isinstance(candidate, dict):
            spec = {**fallback_spec, **candidate}
    except Exception as exc:
        model_warning = f"The local model did not finish the design brief: {exc}"
    spec["research"] = evidence
    update_job(job_id, status="running", step=3, phase="Writing native KiCad files")
    create_viewable_project(
        project,
        str(options.get("project_name") or spec.get("project_name") or "KiCad_Project"),
        prompt,
        int(options.get("layers", 2)),
        float(options.get("width", 50)),
        float(options.get("height", 50)),
        spec,
    )
    synthesis = None
    try:
        verified = [item for item in spec.get("components", []) if item.get("status") == "verified"]
        if verified and spec.get("connections"):
            spec_for_cad = {**spec, "components": verified}
            name = clean_name(str(options.get("project_name") or spec.get("project_name") or "KiCad_Project"))
            synthesis = build_schematic(spec_for_cad, project / f"{name}.kicad_sch")
    except Exception as exc:
        model_warning = f"Generic schematic synthesis stopped: {exc}"
    update_job(job_id, status="running", step=4, phase="Parsing files with KiCad")
    manifest = validate(project)
    limitations = [
        "This artifact is an evidence-backed KiCad review starter—not yet a completed circuit.",
        "Verified components and connectivity must be added before manufacture.",
    ]
    if model_warning:
        limitations.insert(0, model_warning)
    if synthesis is None:
        update_job(
            job_id, status="needs_input", step=4, phase="Engineering evidence required", log=[],
            synthesis=None, validation=manifest,
            final={
                "summary": "No circuit artifact was released because the pin-level design was not sufficiently verified.",
                "limitations": limitations,
                "validation": "not_applicable",
            },
            questions=spec.get("unresolved_questions") or fallback_spec["unresolved_questions"],
        )
        return
    download = package_project(job_id, project)
    update_job(
        job_id, status="complete", step=4, phase="Artifact ready", log=[], synthesis=synthesis,
        final={
            "summary": "Created an evidence-backed KiCad review project with research, schematic-image observations, design brief, and validation reports.",
            "limitations": limitations,
            "validation": manifest.get("status", "not_run"),
        },
        validation=manifest, download=download,
    )


def run_agent(job_id: str, model: str, prompt: str) -> None:
    project = RUNS / job_id / "project"
    try:
        copy_template(project)
        (project / "DESIGN_REQUEST.md").write_text(f"# Design request\n\n{prompt}\n")
        baseline = validate(project)
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"User request:\n{prompt}\n\nBaseline validation before your edits:\n{json.dumps(baseline)}\n\nBegin by inspecting the project. Do not try to repair unrelated baseline violations unless requested."},
        ]
        log = []
        final = None
        for step in range(MAX_TOOL_STEPS):
            update_job(job_id, status="running", step=step + 1, log=log[-50:])
            response = json_request(f"{OLLAMA}/api/chat", {
                "model": model,
                "messages": messages,
                "stream": False,
                "format": "json",
                "options": {"temperature": 0.1, "num_ctx": 8192, "num_predict": 2048},
            }, timeout=90)
            content = response.get("message", {}).get("content", "")
            decision = extract_json(content)
            messages.append({"role": "assistant", "content": json.dumps(decision)})
            if decision.get("action") == "final":
                final = decision
                break
            if decision.get("action") != "tool":
                raise ValueError("model returned an unsupported action")
            name, args = str(decision.get("tool", "")), decision.get("args") or {}
            try:
                result = tool_call(project, name, args)
                log.append({"step": step + 1, "tool": name, "ok": True, "result": result})
            except Exception as exc:
                result = {"error": str(exc)}
                log.append({"step": step + 1, "tool": name, "ok": False, "result": result})
            messages.append({"role": "user", "content": "Tool result:\n" + json.dumps(result)})
        if final is None:
            final = {"summary": "Agent reached its tool-step limit.", "limitations": ["Manual review is required."], "validation": "not_run"}
        manifest = validate(project)
        download = package_project(job_id, project)
        update_job(job_id, status="complete", step=len(log), log=log[-50:], final=final,
                   baseline_validation=baseline, validation=manifest,
                   download=download)
    except Exception as exc:
        if project.exists() and any(project.glob("*.kicad_sch")) and any(project.glob("*.kicad_pcb")):
            manifest = validate(project)
            download = package_project(job_id, project)
            update_job(
                job_id, status="complete", error=str(exc), validation=manifest,
                download=download,
                final={
                    "summary": "The model stopped early, so the intact viewable reference project was packaged instead of returning no result.",
                    "limitations": ["The requested model edits were not completed.", str(exc)],
                    "validation": manifest.get("status", "not_run"),
                },
            )
        else:
            update_job(job_id, status="failed", error=str(exc))


def design_meta(job: DesignJob) -> dict:
    meta = DESIGN_META.get(job.id, {})
    return {
        "id": job.id, "state": job.state, "prompt": job.prompt,
        "interpreter": job.interpreter, "spec": job.spec,
        "questions": job.questions, "revisions": job.revisions,
        "detail": meta.get("detail", ""), "error": meta.get("error"),
        "activity": job.activity,
        "progress": job.PROGRESS.get(job.state, 0.0),
    }


def run_design(job: DesignJob, edited_spec: dict | None) -> None:
    try:
        errors = job.confirm_spec(edited_spec)
        if errors:
            DESIGN_META[job.id] = {"error": "spec validation failed: " + "; ".join(errors)}
            job.state = "blocked_missing_information"
            return
        job.generate()
    except Exception as exc:
        DESIGN_META[job.id] = {"error": str(exc)}
        job.state = "blocked_missing_information"


def run_revision(job: DesignJob, instruction: str) -> None:
    try:
        job.revise(instruction)
    except Exception as exc:
        DESIGN_META[job.id] = {"error": str(exc)}
        job.state = "blocked_missing_information"


def diagnostics() -> dict:
    import platform
    import sys as _sys
    try:
        models = [m["name"] for m in json_request(f"{OLLAMA}/api/tags", timeout=3).get("models", [])]
        ollama = {"online": True, "models": models}
    except Exception as exc:
        ollama = {"online": False, "models": [], "error": str(exc)}
    kicad_version = None
    if KICAD:
        try:
            kicad_version = run_command([str(KICAD), "--version"], ROOT, 10)["stdout"].strip()
        except Exception as exc:
            kicad_version = f"error: {exc}"
    libdata = ROOT / "libdata"
    return {
        "platform": platform.platform(), "python": _sys.version.split()[0],
        "ollama": ollama,
        "kicad": {"available": bool(KICAD), "path": str(KICAD) if KICAD else None,
                   "version": kicad_version},
        "library_data": {
            "present": (libdata / "SOURCES.json").exists(),
            "symbol_libraries": len(list((libdata / "symbols").glob("*.lib"))) if (libdata / "symbols").exists() else 0,
            "footprints": len(list((libdata / "footprints").rglob("*.kicad_mod"))) if (libdata / "footprints").exists() else 0,
        },
        "webui": WEBUI.exists(), "reference_template": TEMPLATE.exists(),
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "KiCadLocalAgent/0.1"

    def _send(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "http://127.0.0.1:8765")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self._send(HTTPStatus.NO_CONTENT, {})

    def _serve_static(self, path: str) -> bool:
        clean = path.split("?")[0]
        if clean in ("/", ""):
            clean = "/index.html"
        target = (WEBUI / clean.lstrip("/")).resolve()
        if not str(target).startswith(str(WEBUI.resolve())):
            log_security(f"blocked static path traversal: {path}")
            return False
        if not target.is_file():
            return False
        body = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", MIME.get(target.suffix, "application/octet-stream"))
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        return True

    def do_GET(self):
        if not self.path.startswith("/api/") and self._serve_static(self.path):
            return
        if self.path == "/api/diagnostics":
            return self._send(200, diagnostics())
        match = re.fullmatch(r"/api/parts/search\?q=(.*)", self.path)
        if match:
            from urllib.parse import unquote
            from kicad_agent.parts import PartsResolver
            query = unquote(match.group(1))[:100]
            resolver = PartsResolver()
            return self._send(200, {"catalog": resolver.catalog_summary(),
                                    "library_matches": resolver.search(query) if query else []})
        match = re.fullmatch(r"/api/designs/([a-f0-9-]+)", self.path)
        if match:
            job = DESIGNS.get(match.group(1))
            return self._send(200 if job else 404,
                              design_meta(job) if job else {"error": "design not found"})
        match = re.fullmatch(r"/api/designs/([a-f0-9-]+)/download/(\d+)", self.path)
        if match:
            job_id, revision = match.group(1), int(match.group(2))
            archives = sorted((RUNS / job_id).glob("kicad-project-*.zip"))
            if not archives:
                return self._send(404, {"error": "artifact not found"})
            body = archives[min(revision - 1, len(archives) - 1)].read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", f'attachment; filename="{archives[-1].name}"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)
        if self.path == "/api/status":
            try:
                models = [m["name"] for m in json_request(f"{OLLAMA}/api/tags", timeout=3).get("models", [])]
                ollama = {"online": True, "models": models}
            except Exception as exc:
                ollama = {"online": False, "models": [], "error": str(exc)}
            kicad_version = None
            if KICAD:
                kicad_version = run_command([str(KICAD), "--version"], ROOT, 10)["stdout"].strip()
            return self._send(200, {"ollama": ollama, "kicad": {"available": bool(KICAD), "version": kicad_version}, "template": TEMPLATE.exists()})
        match = re.fullmatch(r"/api/jobs/([a-f0-9-]+)", self.path)
        if match:
            job = JOBS.get(match.group(1))
            return self._send(200 if job else 404, job or {"error": "job not found"})
        match = re.fullmatch(r"/api/jobs/([a-f0-9-]+)/download", self.path)
        if match:
            job_id = match.group(1)
            archives = list((RUNS / job_id).glob("kicad-project-*.zip"))
            if not archives:
                return self._send(404, {"error": "artifact not found"})
            body = archives[0].read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", f'attachment; filename="{archives[0].name}"')
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "http://127.0.0.1:8765")
            self.end_headers()
            return self.wfile.write(body)
        self._send(404, {"error": "not found"})

    def _read_json(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > MAX_BODY:
            raise ValueError("request is empty or too large")
        return json.loads(self.rfile.read(length))

    def do_POST(self):
        if self.path == "/api/interpret":
            try:
                payload = self._read_json()
                prompt = str(payload.get("prompt", "")).strip()
                if len(prompt) < 8:
                    raise ValueError("a longer prompt is required")
                job_id = str(uuid.uuid4())
                job = DesignJob(job_id, prompt, RUNS / job_id,
                                model=str(payload.get("model", "")).strip(),
                                ollama_url=OLLAMA, kicad_cli=KICAD)
                def _capture(state=None, detail="", **kw):
                    meta = DESIGN_META.setdefault(job_id, {})
                    if detail:
                        meta["detail"] = detail
                job.on_update = _capture
                job.interpret()
                DESIGNS[job_id] = job
                return self._send(200, design_meta(job))
            except Exception as exc:
                return self._send(400, {"error": str(exc)})
        match = re.fullmatch(r"/api/designs/([a-f0-9-]+)/confirm", self.path)
        if match:
            job = DESIGNS.get(match.group(1))
            if not job:
                return self._send(404, {"error": "design not found"})
            try:
                payload = self._read_json()
            except Exception as exc:
                return self._send(400, {"error": str(exc)})
            spec = payload.get("spec")
            threading.Thread(target=run_design, args=(job, spec), daemon=True).start()
            job.state = "resolving_components"
            return self._send(202, design_meta(job))
        match = re.fullmatch(r"/api/designs/([a-f0-9-]+)/revise", self.path)
        if match:
            job = DESIGNS.get(match.group(1))
            if not job:
                return self._send(404, {"error": "design not found"})
            try:
                payload = self._read_json()
                instruction = str(payload.get("instruction", "")).strip()
                if len(instruction) < 4:
                    raise ValueError("revision instruction is required")
            except Exception as exc:
                return self._send(400, {"error": str(exc)})
            threading.Thread(target=run_revision, args=(job, instruction), daemon=True).start()
            job.state = "applying_revision"
            return self._send(202, design_meta(job))
        if self.path != "/api/jobs":
            return self._send(404, {"error": "not found"})
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > MAX_BODY:
            return self._send(413, {"error": "request is empty or too large"})
        try:
            payload = json.loads(self.rfile.read(length))
            prompt = str(payload.get("prompt", "")).strip()
            model = str(payload.get("model", "")).strip()
            mode = str(payload.get("mode", "new"))
            if len(prompt) < 12 or not model:
                raise ValueError("prompt and model are required")
            job_id = str(uuid.uuid4())
            JOBS[job_id] = {"id": job_id, "status": "queued", "step": 0, "phase": "Queued", "log": []}
            if mode == "reference":
                target = run_agent
                args = (job_id, model, prompt)
            elif mode == "prototype":
                target = run_populated_prototype
                args = (job_id, prompt)
            else:
                target = run_new_project
                args = (job_id, model, prompt, payload)
            threading.Thread(target=target, args=args, daemon=True).start()
            self._send(202, JOBS[job_id])
        except Exception as exc:
            self._send(400, {"error": str(exc)})

    def log_message(self, fmt, *args):
        print(f"[{self.log_date_time_string()}] {fmt % args}")


def main() -> None:
    RUNS.mkdir(exist_ok=True)
    host, port = "127.0.0.1", int(os.environ.get("KICAD_AGENT_PORT", "8765"))
    print(f"KiCad Local Agent backend: http://{host}:{port}")
    ThreadingHTTPServer((host, port), Handler).serve_forever()


if __name__ == "__main__":
    main()
