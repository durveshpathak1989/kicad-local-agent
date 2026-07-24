# Release checklist
1. `python -m pytest tests/ -v` — all green.
2. `python acceptance/generate_all.py` — 9/9 PASS with kicad-cli installed;
   review SUMMARY.md and spot-open projects in KiCad.
3. `python launcher.py --selftest` on macOS, Windows, Linux.
4. Fresh-machine installer run on macOS + Windows; review `install.log`.
5. Verify no credentials, caches, `runs/`, or model files are committed.
6. Update version in `server.py` (`server_version`) and tag.
7. CI green on the release branch (real ERC/DRC).
8. Confirm docs match behavior (README, guides, policies).
