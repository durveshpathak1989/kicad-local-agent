# KiCad Local Agent

A local, evidence-backed AI-assisted PCB design application. Describe a circuit in
plain language; the agent interprets requirements, asks clarifying questions,
resolves components against official KiCad library data, composes functional
circuit blocks, and writes **native, editable KiCad projects** — schematic, PCB,
project file, BOM, netlist, evidence records, and design reports — then validates
them in a bounded review loop (structural checks always; real ERC/DRC whenever
`kicad-cli` is installed).

Everything runs on your machine: no API keys, no cloud, services bound to
`127.0.0.1` only. A local Ollama model is **optional** — a deterministic
interpreter handles requirements without any AI model installed.

> Generated designs are engineering starting points. A clean ERC/DRC is CAD
> validation only — signal routing, zone fills, and electrical/manufacturing
> qualification remain the engineer's responsibility. The application never
> labels output "production-ready".

## Install

**macOS**
```sh
git clone https://github.com/durveshpathak1989/kicad-local-agent.git
cd kicad-local-agent
chmod +x setup-local.command start-local.command
./setup-local.command     # checks/installs Python, KiCad, optional Ollama; runs a self-test
./start-local.command     # starts the app and opens http://127.0.0.1:8765
```

**Windows**
```powershell
git clone https://github.com/durveshpathak1989/kicad-local-agent.git
cd kicad-local-agent
powershell -ExecutionPolicy Bypass -File setup-windows.ps1
start-windows.bat
```

**Linux** — install `python3` and KiCad, then `python3 launcher.py`.

The runtime is dependency-free (Python standard library only). Node.js is no
longer required.

## Use

1. **New design** → describe the board ("ESP32 flight controller with an IMU,
   barometer, four ESC outputs, RC input, USB-C programming, battery monitoring,
   2S LiPo").
2. Review the **interpreted specification**, answer clarifying questions, edit
   any field (rails, interfaces, sensors, board size, layers).
3. **Generate** — watch the pipeline: resolving components → schematic → PCB →
   review. Download the ZIP, open the `.kicad_pro` in KiCad.
4. In KiCad: fill zones (`B`), route signals, and re-run DRC.
5. Ask for **revisions** ("add CAN, make it 80 x 60 mm, 4 layers") and compare
   revision history.

Every part carries a source record (official KiCad symbol/footprint provenance,
manufacturer, MPN, datasheet URL, confidence, concerns) in `EVIDENCE.json`.
Component values that require datasheet confirmation are explicitly marked
`needs_confirmation` in the BOM and surfaced as open questions — the agent never
invents pinouts, footprints, ratings, or unverified passive values.

## What it generates

Native `.kicad_sch` (embedded official symbols, block-organized placement, net
labels, no-connect markers, power flags), `.kicad_pcb` (embedded footprints,
edge-aware placement, closed outline, mounting holes, GND zones, net classes),
`.kicad_pro`, `BOM.csv`, `NETLIST.json`, `EVIDENCE.json`, `DESIGN_REPORT.md`
(assumptions, open questions, findings, transparent quality score), ERC/DRC
reports when KiCad is installed, and a packaged ZIP.

Signal routing is intentionally left for interactive review in KiCad and is
reported as such — no autorouted board is ever claimed fabrication-ready.

## Documentation

`docs/` — [Architecture](docs/ARCHITECTURE.md) · [Install](docs/INSTALL.md) ·
[User guide](docs/USER_GUIDE.md) · [Developer guide](docs/DEVELOPER.md) ·
[Troubleshooting](docs/TROUBLESHOOTING.md) · [Security model](SECURITY.md) ·
[Component sources](docs/COMPONENT_SOURCES.md) ·
[Validation policy](docs/VALIDATION_POLICY.md) · [Platforms](docs/PLATFORMS.md)

## License

MIT (application code). Vendored KiCad library data: CC-BY-SA 4.0 with the
KiCad Libraries Exception — see `libdata/SOURCES.json`.
