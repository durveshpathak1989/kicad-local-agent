# Contributing
- Branch from `main`; never push to `main` directly. Open a PR with tests.
- Commit categories: architecture, backend, agent-workflow, kicad-generation,
  component-resolution, validation, ui, installer, tests, docs.
- Requirements for merging: `pytest` green, acceptance suite green, no new
  runtime dependencies without discussion, no invented electrical data, and no
  weakening of the validation or security policies.
- Component/data contributions must follow docs/COMPONENT_SOURCES.md.
