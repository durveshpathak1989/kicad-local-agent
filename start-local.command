#!/bin/zsh
set -e
SCRIPT_DIR="${0:A:h}"

if ! curl --silent --fail http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then
  ollama serve >"$SCRIPT_DIR/ollama.log" 2>&1 &
fi

if ! curl --silent --fail http://127.0.0.1:8765/api/status >/dev/null 2>&1; then
  PYTHON="$SCRIPT_DIR/.venv/bin/python"
  [[ -x "$PYTHON" ]] || PYTHON=python3
  "$PYTHON" "$SCRIPT_DIR/server.py" >"$SCRIPT_DIR/backend.log" 2>&1 &
fi
cd "$SCRIPT_DIR/ui"
npm run dev
