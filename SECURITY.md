# Security and hardware safety

The backend binds only to `127.0.0.1`. Do not expose ports 3000, 8765, or 11434
to the public internet. Agent tools are restricted to an isolated job copy and
do not provide general shell execution.

Generated PCB data is untrusted until reviewed. Never power, assemble, or fly
hardware solely because the agent or KiCad reports success. Verify datasheets,
pinouts, footprints, ratings, sourcing, mechanical fit, thermal behavior, power
integrity, EMI/EMC, and first-article results.

Report software vulnerabilities using GitHub private vulnerability reporting.



## Additions (general-synthesis application)
- Static UI is served same-origin from `webui/`; path traversal is blocked and
  logged to `runs/security.log`.
- The design API accepts JSON only, enforces body-size limits, and validates
  specs against a schema before any generation.
- The LLM (when enabled) receives text and returns schema-validated JSON only;
  it has no shell, filesystem, or network tools in the new pipeline. The legacy
  reference-edit mode retains its allowlisted, path-guarded toolset.
- Generated projects are written only under `runs/<job-id>/`; archives are
  built from those directories alone.
