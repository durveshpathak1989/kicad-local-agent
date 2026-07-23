# Agent curriculum and acceptance gates

This project does not pretend that prompt text changes a model's weights.
"Training" here means a constrained curriculum: structured circuit briefs,
few-shot patterns, deterministic native-file generation, bounded editing tools,
reference projects, automated checks, and repeatable evaluation cases.

## Current competencies

1. Convert a hardware prompt into a structured design brief without inventing
   unknown footprints, pinouts, ratings, or manufacturer parts.
2. Create native `.kicad_pro`, `.kicad_sch`, and `.kicad_pcb` starter files.
3. Create a 2-layer or 4-layer closed board outline at requested dimensions.
4. Validate the generated schematic and board with the installed `kicad-cli`.
5. Package an artifact even when Ollama times out.
6. Make bounded revisions to the bundled ESP32 flight-controller reference.

## Prototype acceptance gates

- A vague new-board request finishes with a downloadable ZIP instead of hanging.
- The ZIP contains project, schematic, PCB, design-spec, README, ERC, DRC, and
  validation-manifest files.
- KiCad 10 parses both CAD files.
- A model timeout is visible and does not destroy the artifact.
- Reference mode never returns an empty result.
- The interface never calls a blank starter a completed circuit or a
  production-ready PCB.

## Not yet trained

Automatic symbol placement, verified pin-level connectivity, footprint
assignment, component placement, routing, planes, impedance control, BOM/CPL,
and production qualification remain future curriculum stages. Each stage needs
deterministic generators and tests before the interface may claim support.
# Generic synthesis backend

The agent now uses a pin-level intermediate representation (IR) and
`kicad-sch-api` to create arbitrary installed KiCad symbols and wire exact pin
pairs. A model response is eligible for synthesis only when every component has
a verified `Library:Symbol`, footprint, reference, and every connection has
exact source/destination pin numbers. Missing information becomes a question;
saved sensor-board recipes are not substituted for unrelated requests.

