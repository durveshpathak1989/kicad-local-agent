# Installation guide

## Requirements
| Dependency | Required | Purpose |
|---|---|---|
| Python 3.10+ | yes | runtime (stdlib only) |
| KiCad 7/8/9 (`kicad-cli`) | recommended | ERC/DRC validation, opening results |
| Ollama + a model (e.g. `qwen2.5-coder:7b`) | optional | AI requirement interpretation |

## macOS
Run `./setup-local.command`. It detects existing installs, uses Homebrew when
available (Python/KiCad/Ollama), verifies versions, checks vendored library
data, and runs a generation self-test. Log: `install.log`. Start with
`./start-local.command`. Homebrew is not needed after setup.

## Windows
Run `powershell -ExecutionPolicy Bypass -File setup-windows.ps1` (uses winget
when available: Python.Python.3.12, KiCad.KiCad, Ollama.Ollama). Start with
`start-windows.bat`. Log: `install.log`.

## Linux
`sudo apt install kicad` (or distro equivalent), then `python3 launcher.py`.

## Verification
- `python3 launcher.py --check` — dependency report (JSON)
- `python3 launcher.py --selftest` — generates two designs; runs ERC/DRC when
  KiCad is present
- UI → Diagnostics page shows the same information.

## Recovery
- KiCad missing → app still runs; ERC/DRC skipped and reported as `not_run`.
  Set `KICAD_CLI=/path/to/kicad-cli` for custom installs.
- Ollama missing/offline → deterministic interpreter is used automatically.
- `libdata/` missing → re-clone, or `python3 tools/vendor_library.py <symbols> <footprints>`.
- Port in use → the launcher probes 8765-8784 automatically.
