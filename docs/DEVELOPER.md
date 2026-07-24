# Developer guide

## Setup
```sh
git clone <repo> && cd kicad-local-agent
pip install pytest            # tests only; runtime has no dependencies
python -m pytest tests/ -v    # 35 tests
python acceptance/generate_all.py   # 9 acceptance designs
python launcher.py            # run the app
```

## Adding a catalog part
1. Confirm the symbol exists in a vendored library (`PartsResolver().search("...")`).
2. Add an entry to `kicad_agent/data/parts_catalog.json` — use the symbol's
   official default footprint (F2 field) or a documented alternative.
3. Run `python tools/vendor_library.py <symbols-checkout> <footprints-checkout>`
   to vendor the footprint; `tests/test_parts.py` enforces resolvability.

## Adding a functional block
Implement `block_x(ctx, ...)` in `kicad_agent/blocks.py` — connect pins **by
official pin name** (`pins_by_name`) or number, document datasheet-derived
values in `notes`, mark uncertain values `needs_confirmation`, return
`provides`/`mcu_nets`/`notes`/`open_questions`/`datasheets`. Wire it into
`planner.plan()` and add a planner test.

## Conventions
- Runtime code: Python stdlib only. KiCad syntax lives exclusively in
  `schwriter.py` / `pcbwriter.py` / `libv5.py` / `sexpr.py`.
- Every generation path must keep `review.py` structural checks green.
- CI (ubuntu) installs KiCad and runs real ERC/DRC on all acceptance designs.
