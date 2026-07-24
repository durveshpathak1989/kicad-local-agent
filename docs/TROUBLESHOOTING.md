# Troubleshooting

| Symptom | Cause / fix |
|---|---|
| UI shows "Backend unreachable" | Start via `start-local.command` / `start-windows.bat`; check the log path printed at startup |
| ERC/DRC status `not_run` | KiCad not found. Install KiCad or set `KICAD_CLI`. Diagnostics page shows the resolved path |
| Ollama offline | Optional. `ollama serve` then `ollama pull qwen2.5-coder:7b`. Deterministic interpreter works regardless |
| "rail X is consumed but no block generates it" | Add the rail in the spec editor (e.g. `5@1`) or describe the supply in the prompt |
| "Not enough free MCU GPIO pins" | The request exceeds the safe-IO budget of the selected MCU; reduce peripherals or choose another MCU |
| Board auto-grown warning | Requested size could not fit all footprints without overlap; confirm mechanics or set a larger size |
| DRC reports unconnected items | Expected: signal routing is intentionally left to you; fill zones (`B`) and route in KiCad |
| Port conflict | Launcher auto-probes 8765-8784; or set `KICAD_AGENT_PORT` |
| Logs | macOS: `~/Library/Application Support/KiCadLocalAgent/logs/` · Windows: `%APPDATA%\KiCadLocalAgent\logs\` · Linux: `~/.local/share/kicad-local-agent/logs/` |
