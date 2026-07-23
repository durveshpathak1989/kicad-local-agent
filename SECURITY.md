# Security and hardware safety

The backend binds only to `127.0.0.1`. Do not expose ports 3000, 8765, or 11434
to the public internet. Agent tools are restricted to an isolated job copy and
do not provide general shell execution.

Generated PCB data is untrusted until reviewed. Never power, assemble, or fly
hardware solely because the agent or KiCad reports success. Verify datasheets,
pinouts, footprints, ratings, sourcing, mechanical fit, thermal behavior, power
integrity, EMI/EMC, and first-article results.

Report software vulnerabilities using GitHub private vulnerability reporting.

