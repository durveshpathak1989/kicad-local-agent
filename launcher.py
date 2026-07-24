#!/usr/bin/env python3
"""Cross-platform launcher: dependency checks, port management, backend start,
browser open, clean shutdown, self-test. Pure stdlib.

Usage:
  python3 launcher.py            start the app
  python3 launcher.py --selftest run generation self-tests and exit
  python3 launcher.py --check    print dependency status and exit
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def user_data_dir() -> Path:
    system = platform.system()
    if system == "Darwin":
        base = Path.home() / "Library" / "Application Support" / "KiCadLocalAgent"
    elif system == "Windows":
        base = Path(os.environ.get("APPDATA", Path.home())) / "KiCadLocalAgent"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "kicad-local-agent"
    base.mkdir(parents=True, exist_ok=True)
    return base


def find_kicad_cli() -> str | None:
    candidates = [os.environ.get("KICAD_CLI", ""), shutil.which("kicad-cli") or ""]
    if platform.system() == "Darwin":
        candidates.append("/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli")
    elif platform.system() == "Windows":
        for version in ("9.0", "8.0", "7.0"):
            candidates.append(rf"C:\Program Files\KiCad\{version}\bin\kicad-cli.exe")
    return next((c for c in candidates if c and Path(c).is_file()), None)


def check_ollama(url: str = "http://127.0.0.1:11434") -> dict:
    try:
        with urllib.request.urlopen(f"{url}/api/tags", timeout=3) as response:
            models = [m["name"] for m in json.load(response).get("models", [])]
        return {"online": True, "models": models}
    except Exception as exc:
        return {"online": False, "models": [], "error": str(exc)}


def dependency_report() -> dict:
    kicad = find_kicad_cli()
    version = None
    if kicad:
        try:
            version = subprocess.run([kicad, "--version"], capture_output=True, text=True,
                                     timeout=15).stdout.strip()
        except Exception as exc:
            version = f"error: {exc}"
    return {
        "python": sys.version.split()[0],
        "kicad_cli": {"path": kicad, "version": version},
        "ollama": check_ollama(),
        "library_data": (ROOT / "libdata" / "SOURCES.json").exists(),
        "platform": platform.platform(),
    }


def free_port(preferred: int) -> int:
    for port in [preferred] + list(range(preferred + 1, preferred + 20)):
        with socket.socket() as sock:
            try:
                sock.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError("no free local port found")


def selftest() -> int:
    print("Self-test: generating two acceptance designs...")
    sys.path.insert(0, str(ROOT))
    from kicad_agent.agent import DesignJob
    import tempfile
    failures = 0
    cases = [
        ("LED test", "Create a simple LED indicator board powered from 5V"),
        ("MCU test", "Create an ESP32 sensor board with a BME280 over USB-C with usb-to-uart programming"),
    ]
    kicad = find_kicad_cli()
    for name, prompt in cases:
        with tempfile.TemporaryDirectory() as tmp:
            job = DesignJob("selftest", prompt, Path(tmp) / "job",
                            kicad_cli=Path(kicad) if kicad else None)
            job.interpret()
            job.confirm_spec()
            manifest = job.generate()
            errors = [f for f in manifest["review"]["findings"] if f["severity"] == "error"]
            kicad_status = manifest["review"]["kicad_validation"].get("status", "not_run")
            print(f"  {name}: {manifest['components']} components, review={manifest['review']['status']}, "
                  f"kicad-cli={kicad_status}, errors={len(errors)}")
            if errors:
                failures += 1
                for finding in errors:
                    print(f"    ERROR {finding['check']}: {finding['message']}")
    print("Self-test", "FAILED" if failures else "passed",
          "- ERC/DRC ran" if kicad else "- install KiCad for full ERC/DRC self-test")
    return 1 if failures else 0


def main() -> int:
    if "--selftest" in sys.argv:
        return selftest()
    report = dependency_report()
    if "--check" in sys.argv:
        print(json.dumps(report, indent=2))
        return 0

    logdir = user_data_dir() / "logs"
    logdir.mkdir(exist_ok=True)
    logfile = logdir / time.strftime("agent-%Y%m%d-%H%M%S.log")
    port = free_port(int(os.environ.get("KICAD_AGENT_PORT", "8765")))
    env = dict(os.environ, KICAD_AGENT_PORT=str(port))

    print("KiCad Local Agent")
    print(f"  KiCad CLI : {report['kicad_cli']['path'] or 'NOT FOUND (ERC/DRC will be skipped)'}")
    print(f"  Ollama    : {'online' if report['ollama']['online'] else 'offline (deterministic interpreter active)'}")
    print(f"  Library   : {'vendored' if report['library_data'] else 'MISSING - run the installer'}")
    print(f"  Log file  : {logfile}")
    print(f"  URL       : http://127.0.0.1:{port}")

    with open(logfile, "w") as log:
        process = subprocess.Popen([sys.executable, str(ROOT / "server.py")],
                                   stdout=log, stderr=subprocess.STDOUT, env=env, cwd=ROOT)
        try:
            for _ in range(40):
                try:
                    urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status", timeout=1)
                    break
                except Exception:
                    if process.poll() is not None:
                        print("Backend exited early - see the log file above.")
                        return 1
                    time.sleep(0.5)
            webbrowser.open(f"http://127.0.0.1:{port}")
            print("Running. Press Ctrl-C to stop.")
            process.wait()
        except KeyboardInterrupt:
            print("\nShutting down...")
        finally:
            if process.poll() is None:
                process.send_signal(signal.SIGTERM)
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
    return 0


if __name__ == "__main__":
    sys.exit(main())
