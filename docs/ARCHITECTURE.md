# Architecture

## Principles
- **Deterministic code owns all KiCad syntax.** The LLM never writes s-expressions.
- **Evidence or explicit questions — never invention.** Pin maps come from vendored
  official KiCad libraries; footprint pairings from official library metadata;
  unverifiable values are marked `needs_confirmation`.
- **Local only.** `127.0.0.1` binding, no telemetry, optional local Ollama.

## Pipeline
```
prompt ──► spec.interpret (LLM optional, schema-validated; deterministic fallback)
      ──► clarification questions ──► user-edited spec ──► planner (functional blocks,
      GPIO allocation, rails, buses) ──► netlist IR ──► schwriter (.kicad_sch)
      + pcbwriter (.kicad_pcb/.kicad_pro) ──► review loop (structural checks +
      kicad-cli ERC/DRC, bounded auto-repair ≤5 iterations) ──► quality score
      ──► reports (BOM/EVIDENCE/NETLIST/DESIGN_REPORT) ──► packaged ZIP
```

## Modules (`kicad_agent/`)
| Module | Responsibility |
|---|---|
| `sexpr.py` | Minimal s-expression parser/writer |
| `libv5.py` | Official v5 `.lib/.dcm` parser + verified v6 converter, library index/search |
| `parts.py` | Component resolution: curated catalog + arbitrary official symbols, evidence records |
| `spec.py` | Design-spec schema, validation, deterministic interpreter, clarifier, documented defaults |
| `blocks.py` | Functional blocks (power entry, LDO/buck, ESP32/STM32 minimums, USB-C, USB-UART, CAN, I2C, sensors, actuators, indicators, headers, mechanics) |
| `planner.py` | Spec → block composition, pin allocation, rail provisioning, net classes |
| `netlist.py` | Netlist IR + lint |
| `schwriter.py` | Native schematic writer (embedded symbols, labels, no-connects, power flags) |
| `pcbwriter.py` | Native PCB writer (embedded footprints, placement, outline, zones) + project file |
| `review.py` | Structural checks, ERC/DRC parsing, bounded repair loop, transparent quality score |
| `report.py` | BOM / evidence / netlist / design report |
| `agent.py` | Job state machine, optional Ollama interpretation (schema-validated JSON, retry-with-correction), revisions |
| legacy: `generator.py`, `schematic_engine.py`, `validator.py`, `quality.py`, `artifacts.py`, `evidence.py` | Preserved original functionality (reference modes, kicad-cli validation, packaging, SSRF-guarded research) |

## Server & UI
`server.py` — stdlib HTTP server (127.0.0.1:8765): serves the static `webui/`
SPA and the JSON API (`/api/interpret`, `/api/designs/*`, `/api/diagnostics`,
`/api/parts/search`, legacy `/api/jobs`). `launcher.py` handles dependency
checks, port selection, logs, browser launch, shutdown, and `--selftest`.

## Library data (`libdata/`)
Vendored snapshot of official KiCad symbol libraries (23 `.lib/.dcm`) and the
footprints referenced by the parts catalog; provenance and license in
`libdata/SOURCES.json`; regenerate with `tools/vendor_library.py`. The v5→v6
symbol transform was verified against known official v6 symbols (`Device:R`,
`power:+3V3`).

## Desktop packaging status
The application is a locally installed web app (Python backend + browser UI)
started by a native launcher — no Node runtime. A Tauri 2 wrapper was evaluated
but not shipped from this environment because it requires per-platform Rust
toolchains and signing; the launcher architecture keeps that path open
(tracked as follow-up work in the PR).
