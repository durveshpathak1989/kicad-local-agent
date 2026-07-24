# User guide

## Workflow
1. **Dashboard** — check tool status (Ollama optional, KiCad recommended).
2. **New design** — describe the circuit conversationally. Choose an
   interpreter: a local Ollama model or the deterministic parser.
3. **Review the specification** — the interpreted spec is fully editable:
   project name, purpose, input supply, rails (`3.3@0.5, 5@1`), MCU,
   interfaces, sensors, actuators, board size/layers/mounting holes. Clarifying
   questions appear at the top; unanswered ones fall back to documented
   conservative defaults (recorded as assumptions).
4. **Generate** — progress states: Understanding requirements → Resolving
   components → Creating schematic → Creating PCB → Reviewing design → Ready
   for user review. Blocked states explain exactly what is missing.
5. **Result** — components/nets/blocks summary, transparent quality score with
   per-factor breakdown, validation findings (errors/warnings), open
   engineering questions, revision history, ZIP download.
6. **Open in KiCad** — unzip, open the `.kicad_pro`. Fill zones (`B`), route
   signals, re-run ERC/DRC in KiCad.
7. **Revise** — free-text revision ("add CAN", "4-layer", "80 x 60 mm");
   each revision is kept and comparable in the history table.

## Reading the outputs
- `DESIGN_REPORT.md` — spec, per-block notes with datasheet links, assumptions,
  open questions, findings, quality factors, and an explicit list of what was
  NOT validated.
- `BOM.csv` — includes a **Value status** column: `datasheet_confirmed`,
  `design_practice`, or `needs_confirmation` (must be resolved before
  fabrication; also raised as open questions).
- `EVIDENCE.json` — per-part provenance: symbol/footprint source, MPN,
  datasheet URL, confidence, concerns; plus library snapshot provenance.
- `ERC.rpt` / `DRC.rpt` / `VALIDATION.json` — present when kicad-cli ran.

## What the agent will not do
Invent pinouts/footprints/ratings, silently substitute parts, hide failures,
disable checks to force a pass, or call any output production-ready.
