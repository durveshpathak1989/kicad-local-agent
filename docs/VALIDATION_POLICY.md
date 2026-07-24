# Design-validation policy

## What runs automatically
- **Structural checks (always):** schematic completeness vs netlist, net-label
  presence, PCB footprint count, pad-net coverage, closed outline, GND zone,
  decoupling coverage, power-path consistency (every consumed rail has a
  source), unknown-pin detection, single-pin nets, placement overlap (bbox).
- **kicad-cli (when installed):** ERC with `--severity-error --severity-warning`,
  DRC with `--schematic-parity --all-track-errors`, both with
  `--exit-code-violations`; reports parsed into findings.
- **Bounded repair loop:** at most 5 iterations of deterministic fixes +
  regeneration; remaining issues are reported, never hidden.

## Quality score
Eleven transparent factors (requirements completeness, component-data
confidence, value confirmation, schematic completeness, ERC status, footprint
completeness, PCB connectivity, placement quality, power-integrity readiness,
manufacturability readiness, documentation completeness), each with a stated
rationale. The overall number is never presented without its factors.

## What is NOT validated (stated in every report)
Signal routing, zone fills, thermal/EMC behavior, mechanical fit, component
availability/cost, and anything requiring physical qualification. ERC/DRC
passing is CAD validation only. **No output is ever labelled production-ready,
and checks are never disabled to obtain a pass.**
