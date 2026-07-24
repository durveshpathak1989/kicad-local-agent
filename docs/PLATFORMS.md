# Supported platforms

| Platform | App runtime | Installer | ERC/DRC | Status |
|---|---|---|---|---|
| macOS 13+ (arm64/x86_64) | Python 3.10+ | `setup-local.command` (Homebrew-assisted) | KiCad cask | Primary |
| Windows 10/11 | Python 3.10+ | `setup-windows.ps1` (winget) | KiCad MSI | Supported |
| Linux (Ubuntu 22.04+) | Python 3.10+ | manual (`apt install kicad`) | apt PPA | Supported (CI-tested) |

Single codebase; platform differences are isolated to `launcher.py`
(kicad-cli discovery, user-data dirs) and the installer scripts. A signed
Tauri/native bundle per platform is tracked as follow-up work.
