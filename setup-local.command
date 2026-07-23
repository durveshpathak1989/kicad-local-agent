#!/bin/zsh
set -euo pipefail

SCRIPT_DIR="${0:A:h}"
MODEL="${OLLAMA_MODEL:-qwen2.5-coder:7b}"
VISION_MODEL="${OLLAMA_VISION_MODEL:-moondream:1.8b}"

echo "KiCad Local Agent setup"
echo "======================="

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "This installer currently supports macOS. See README.md for manual setup."
  exit 1
fi

if ! command -v brew >/dev/null 2>&1; then
  echo "Homebrew is required. Install it from https://brew.sh and run this script again."
  exit 1
fi

echo "Checking dependencies..."
command -v ollama >/dev/null 2>&1 || brew install ollama
command -v node >/dev/null 2>&1 || brew install node
command -v python3 >/dev/null 2>&1 || brew install python

echo "Installing the generic KiCad schematic engine..."
python3 -m venv "$SCRIPT_DIR/.venv"
"$SCRIPT_DIR/.venv/bin/python" -m pip install -r "$SCRIPT_DIR/requirements.txt"

if [[ ! -x "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli" ]] && ! command -v kicad-cli >/dev/null 2>&1; then
  brew install --cask kicad
fi

echo "Installing the local interface dependencies..."
cd "$SCRIPT_DIR/ui"
npm ci

echo "Starting Ollama for model setup..."
if ! curl --silent --fail http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then
  ollama serve >"$SCRIPT_DIR/ollama.log" 2>&1 &
  for attempt in {1..30}; do
    curl --silent --fail http://127.0.0.1:11434/api/tags >/dev/null 2>&1 && break
    sleep 1
  done
fi

if ! ollama list | awk 'NR > 1 {print $1}' | grep -Fxq "$MODEL"; then
  echo "The recommended coding model is not installed: $MODEL"
  echo "This free download requires several gigabytes of disk space."
  read "answer?Download it now? [y/N] "
  if [[ "$answer" == [Yy]* ]]; then
    ollama pull "$MODEL"
  else
    echo "Skipped. Install a model later with: ollama pull $MODEL"
  fi
fi

if ! ollama list | awk 'NR > 1 {print $1}' | grep -Fxq "$VISION_MODEL"; then
  echo "Optional schematic-image model is not installed: $VISION_MODEL"
  read "answer?Download the free vision model now? [y/N] "
  if [[ "$answer" == [Yy]* ]]; then
    ollama pull "$VISION_MODEL"
  else
    echo "PNG interpretation will remain unavailable until: ollama pull $VISION_MODEL"
  fi
fi

chmod +x "$SCRIPT_DIR/start-local.command" "$SCRIPT_DIR/setup-local.command"
python3 -m py_compile "$SCRIPT_DIR/server.py"
npm run build

echo
echo "Setup complete."
echo "Start the app by double-clicking start-local.command"
echo "or run: $SCRIPT_DIR/start-local.command"
