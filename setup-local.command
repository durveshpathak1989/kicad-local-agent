#!/bin/zsh
# KiCad Local Agent - macOS installer / first-run setup.
set -euo pipefail
SCRIPT_DIR="${0:A:h}"
MODEL="${OLLAMA_MODEL:-qwen2.5-coder:7b}"
LOG="$SCRIPT_DIR/install.log"
exec > >(tee "$LOG") 2>&1

echo "KiCad Local Agent setup (macOS)"
echo "==============================="
echo "Install log: $LOG"

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "This installer is for macOS. Use setup-windows.ps1 on Windows,"
  echo "or install python3 + KiCad + (optionally) Ollama manually on Linux."
  exit 1
fi

# --- Python (required)
if ! command -v python3 >/dev/null 2>&1; then
  if command -v brew >/dev/null 2>&1; then
    echo "Installing Python via Homebrew..."; brew install python
  else
    echo "ERROR: python3 not found and Homebrew is unavailable."
    echo "Install Python from https://www.python.org/downloads/ and re-run."
    exit 1
  fi
fi
echo "Python: $(python3 --version)"

# --- KiCad (required for ERC/DRC; app still runs without it)
KICAD_CLI="/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"
if [[ ! -x "$KICAD_CLI" ]] && ! command -v kicad-cli >/dev/null 2>&1; then
  if command -v brew >/dev/null 2>&1; then
    echo "Installing KiCad via Homebrew (large download)..."
    brew install --cask kicad || echo "WARNING: KiCad install failed - ERC/DRC will be skipped. Install from https://www.kicad.org/download/macos/"
  else
    echo "WARNING: KiCad not found. Download it from https://www.kicad.org/download/macos/"
    echo "The agent still generates projects; ERC/DRC will be skipped until KiCad is installed."
  fi
fi
[[ -x "$KICAD_CLI" ]] && echo "KiCad CLI: $($KICAD_CLI --version 2>/dev/null | head -1)"

# --- Ollama (optional - enables AI interpretation)
if ! command -v ollama >/dev/null 2>&1; then
  echo ""
  read "REPLY?Install Ollama for local-AI requirement interpretation? [y/N] "
  if [[ "$REPLY" == [yY]* ]]; then
    if command -v brew >/dev/null 2>&1; then brew install ollama
    else echo "Install Ollama from https://ollama.com/download"; fi
  else
    echo "Skipping Ollama - the deterministic interpreter will be used."
  fi
fi
if command -v ollama >/dev/null 2>&1; then
  if ! curl --silent --fail http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then
    echo "Starting Ollama..."; (ollama serve >"$SCRIPT_DIR/ollama.log" 2>&1 &); sleep 3
  fi
  if ! ollama list 2>/dev/null | grep -q "${MODEL%%:*}"; then
    read "REPLY?Download the $MODEL model (~4.7 GB)? [y/N] "
    [[ "$REPLY" == [yY]* ]] && ollama pull "$MODEL"
  fi
fi

# --- Library data (vendored in the repo; verify)
python3 - <<'PY'
import json, pathlib, sys
src = pathlib.Path(__file__).parent if '__file__' in dir() else pathlib.Path('.')
sources = pathlib.Path('libdata/SOURCES.json')
if not sources.exists():
    print('ERROR: libdata/ missing - re-clone the repository or run tools/vendor_library.py')
    sys.exit(1)
data = json.loads(sources.read_text())
print('Library data OK -', len(data['symbols']['libraries']), 'symbol libraries vendored')
PY

# --- Self-test (generates two designs; runs ERC/DRC if KiCad present)
echo ""
echo "Running generation self-test..."
python3 "$SCRIPT_DIR/launcher.py" --selftest

echo ""
echo "Setup complete. Start the app with:  ./start-local.command"
