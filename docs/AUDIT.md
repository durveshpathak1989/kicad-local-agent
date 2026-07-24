# Phase 1 — Repository Audit (baseline: main @ 0470ecc)

## Current architecture
- **Backend**: `server.py` — Python stdlib-only HTTP server on `127.0.0.1:8765`. Three job modes:
  - `prototype`: copies the bundled ESP32 flight-controller reference and packages it.
  - `new`: LLM (Ollama) converts prompt + web/vision evidence into a JSON brief; deterministic code writes an *empty* native KiCad starter (closed outline, no circuit). If the brief contains verified pin-level components/connections, `kicad_sch_api` wires them.
  - `reference`: bounded LLM tool-loop (8 steps) editing a copy of the reference project with an allowlisted toolset.
- **KiCad generation**: `kicad_agent/generator.py` (empty starter), `schematic_engine.py` (pin-level IR → kicad_sch_api), `validator.py` (kicad-cli ERC/DRC), `quality.py` (regex content gates), `artifacts.py` (path safety + ZIP), `evidence.py` (SSRF-guarded HTTPS fetch + DuckDuckGo search).
- **UI**: `ui/` — Next.js/vinext/Cloudflare-worker stack, single page (175 lines), status + job polling + download.
- **Install/run**: `setup-local.command`, `start-local.command` — zsh, macOS + Homebrew only.
- **Tests**: 5 files, 10 tests. Baseline run in a clean Linux container: **9 passed, 1 failed** (`test_builds_arbitrary_components_from_ir` — requires installed KiCad symbol libraries; environment, not logic).
- **CI**: `.github/workflows/ci.yml`.

## Strengths (preserved)
- Local-first, no cloud dependency; honest "not production-ready" messaging throughout.
- Deterministic code owns all KiCad syntax; the LLM never writes raw s-expressions.
- Real security basics: localhost bind, path-traversal guard (`safe_path`), SSRF guards (public-IP check, no-redirect, content-type allowlist), bounded model loop, file-type allowlist, body-size limit.
- ERC/DRC via `kicad-cli` with `--exit-code-violations`, results persisted to `VALIDATION.json`.
- Content gates prevent shipping empty CAD files as "results".

## Limitations (addressed by this branch)
1. **No general synthesis** — only the ESP32 reference or an intentionally empty starter. The pin-level IR path trusts LLM-supplied `lib_id`s with no library grounding.
2. **No PCB synthesis** — PCB output is an outline + "DRAFT" text; no footprints, nets, placement, zones, or net classes.
3. **No component-resolution layer** — no symbol/footprint/pin database, no evidence records per part.
4. **No clarification loop, no editable structured spec, no iteration/repair loop, no quality scoring** beyond regex counts.
5. **UI** is a single form; no wizard, spec editor, validation viewer, history, settings, or diagnostics. The Cloudflare/vinext stack requires Node ≥22 at runtime for a purely local app.
6. **macOS-only** scripts; no Windows or Linux path.
7. **Thin tests**; CI does not exercise KiCad generation against real ERC/DRC.

## Dependency map (baseline)
Runtime: Python 3.10+ (stdlib), optional `kicad_sch_api` (pip), Ollama (`qwen2.5-coder:7b`, optional `moondream:1.8b`), kicad-cli, Node ≥22 (UI only), curl (search).

## Security review (baseline)
Good: see strengths. Gaps: CORS fixed to `localhost:3000` (breaks if UI port changes); `write_file` size unlimited; no security-event log; search shells out to curl (acceptable, bounded).

## Target architecture (this branch)
Deterministic pipeline: **spec → clarify → resolve parts (official KiCad library data + curated catalog, per-part evidence records) → functional-block netlist synthesis → native schematic writer (embedded lib_symbols) → native PCB writer (embedded footprints, outline, placement, net classes, zones) → bounded validate/repair loop (structural checks always; kicad-cli ERC/DRC when available) → transparent quality score → package.** LLM (Ollama, schema-validated JSON, retry-with-correction, deterministic fallback) used only for interpretation, clarification, review commentary. Static web UI served by the Python backend (no Node at runtime). Cross-platform launcher + installers (macOS brew / Windows winget). CI runs real ERC/DRC on ubuntu runners.

## Migration plan
Phases 2–9 tracked as commits on `feature/general-pcb-agent`; no changes to `main`; reference project and all three existing job modes preserved.
