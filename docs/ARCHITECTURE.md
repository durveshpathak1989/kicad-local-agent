# Architecture

```text
Browser UI :3000
      |
      v
Local Python service :8765
      |-- Ollama chat API :11434
      |-- isolated runs/<uuid>/project
      |-- bounded file tools
      |-- kicad-cli ERC and DRC
      `-- downloadable ZIP
```

The model cannot execute arbitrary shell commands. It can list, read, search,
replace, and write approved project file types inside a resolved job directory.
Each run copies the bundled reference, records baseline validation, performs
bounded edits, validates the result, and packages the complete artifact.

This release is optimized for small revisions to the bundled ESP32 flight
controller. A larger local coding model is recommended for useful changes.
# Deterministic pipeline

The application deliberately separates language reasoning from CAD file
generation:

1. `server.py` handles the local HTTP API and background jobs.
2. Ollama converts free-form text into a bounded JSON design brief.
3. `kicad_agent/generator.py` owns native KiCad syntax and dimensional bounds.
4. `kicad_agent/artifacts.py` enforces workspace confinement and builds ZIPs.
5. `kicad_agent/validator.py` runs KiCad CLI ERC/DRC as a hard validation gate.
6. The UI only submits inputs and displays the resulting reports/artifact.

The model never writes the starter KiCad syntax. If it times out or emits bad
JSON, the deterministic pipeline uses a conservative fallback brief and still
returns a parseable artifact. Reference-revision mode exposes bounded file tools
but always validates and packages the result independently of the model.

