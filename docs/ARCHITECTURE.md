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

