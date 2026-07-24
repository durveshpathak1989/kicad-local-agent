# Component-source policy

1. **Symbols/pin maps** — only from the vendored snapshot of the official KiCad
   symbol libraries (`libdata/`, provenance in `libdata/SOURCES.json`,
   CC-BY-SA 4.0 + KiCad Libraries Exception). The v5→v6 conversion is
   deterministic and verified against official v6 symbols.
2. **Footprints** — official KiCad footprint library files, paired via each
   symbol's official default-footprint metadata (F2/FPLIST) recorded in the
   curated catalog. On user machines, current locally installed KiCad libraries
   are used by KiCad itself when editing.
3. **Values** — three statuses, enforced in BOM and reports:
   `datasheet_confirmed` (from the part's datasheet typical application),
   `design_practice` (widely documented, e.g. I2C pull-ups),
   `needs_confirmation` (placeholder that MUST be resolved; raised as an open
   question — e.g. buck inductor/divider, crystal load capacitors).
4. **No silent substitution** — footprint fallbacks are recorded as concerns in
   the part's evidence record.
5. **External sources** (SnapEDA, Ultra Librarian, Octopart, user datasheets)
   are only used through user-authorized workflows and are recorded as evidence
   when supplied; the bounded web-research path (SSRF-guarded, HTTPS-only,
   public hosts) records URLs, never implicit facts.
