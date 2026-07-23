#!/usr/bin/env python3
"""Local-only Ollama + KiCad agent service. No third-party Python packages."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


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
MAX_BODY = 1_000_000
MAX_TOOL_STEPS = 16
MAX_READ = 45_000
JOBS: dict[str, dict] = {}
LOCK = threading.Lock()


SYSTEM_PROMPT = """You are a conservative KiCad coding agent operating on a COPY of a validated reference project.
Your response MUST be one JSON object and no markdown.

Available responses:
{"action":"tool","tool":"list_files","args":{}}
{"action":"tool","tool":"read_file","args":{"path":"relative/path","start":0,"limit":45000}}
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


def json_request(url: str, payload: dict | None = None, timeout: int = 600) -> dict:
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.loads(response.read())


def safe_path(project: Path, relative: str) -> Path:
    if not relative or relative.startswith(("/", "~")):
        raise ValueError("A non-empty relative path is required")
    resolved = (project / relative).resolve()
    if project.resolve() not in resolved.parents and resolved != project.resolve():
        raise ValueError("Path escapes the project workspace")
    return resolved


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


def run_command(args: list[str], cwd: Path, timeout: int = 180) -> dict:
    completed = subprocess.run(args, cwd=cwd, text=True, capture_output=True, timeout=timeout)
    return {
        "exit_code": completed.returncode,
        "stdout": completed.stdout[-8000:],
        "stderr": completed.stderr[-8000:],
    }


def validate(project: Path) -> dict:
    if not KICAD:
        return {"status": "not_run", "reason": "kicad-cli was not found"}
    sch = next(project.glob("*.kicad_sch"), None)
    pcb = next(project.glob("*.kicad_pcb"), None)
    results = {}
    if sch:
        results["erc"] = run_command([
            str(KICAD), "sch", "erc", "--severity-error", "--severity-warning",
            "--exit-code-violations",
            "-o", "ERC.rpt", str(sch),
        ], project)
    if pcb:
        results["drc"] = run_command([
            str(KICAD), "pcb", "drc", "--severity-error", "--severity-warning", "--all-track-errors",
            "--schematic-parity", "--exit-code-violations", "-o", "DRC.rpt", str(pcb),
        ], project)
    status = "passed" if results and all(v["exit_code"] == 0 for v in results.values()) else "failed"
    manifest = {"status": status, "kicad_cli": str(KICAD), "checks": results, "timestamp": time.time()}
    (project / "VALIDATION.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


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
                "options": {"temperature": 0.1, "num_ctx": 32768},
            })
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
        archive = RUNS / job_id / f"kicad-project-{job_id[:8]}.zip"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
            for path in project.rglob("*"):
                if path.is_file():
                    bundle.write(path, Path("project") / path.relative_to(project))
        update_job(job_id, status="complete", step=len(log), log=log[-50:], final=final,
                   baseline_validation=baseline, validation=manifest,
                   download=f"/api/jobs/{job_id}/download")
    except Exception as exc:
        update_job(job_id, status="failed", error=str(exc))


class Handler(BaseHTTPRequestHandler):
    server_version = "KiCadLocalAgent/0.1"

    def _send(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "http://localhost:3000")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self._send(HTTPStatus.NO_CONTENT, {})

    def do_GET(self):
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
            self.send_header("Access-Control-Allow-Origin", "http://localhost:3000")
            self.end_headers()
            return self.wfile.write(body)
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/api/jobs":
            return self._send(404, {"error": "not found"})
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > MAX_BODY:
            return self._send(413, {"error": "request is empty or too large"})
        try:
            payload = json.loads(self.rfile.read(length))
            prompt = str(payload.get("prompt", "")).strip()
            model = str(payload.get("model", "")).strip()
            if len(prompt) < 12 or not model:
                raise ValueError("prompt and model are required")
            job_id = str(uuid.uuid4())
            JOBS[job_id] = {"id": job_id, "status": "queued", "step": 0, "log": []}
            threading.Thread(target=run_agent, args=(job_id, model, prompt), daemon=True).start()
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
