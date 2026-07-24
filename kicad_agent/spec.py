"""Structured design specification: schema, validation, deterministic
interpretation fallback, and high-impact clarification questions.

The LLM (when available) fills the same schema; everything is validated here
before any generation. The deterministic keyword interpreter guarantees the
pipeline works with no model installed.
"""

from __future__ import annotations

import re

SCHEMA_KEYS = {
    "project_name": str, "purpose": str, "input_supply": dict, "rails": list,
    "interfaces": list, "sensors": list, "actuators": list, "connectors": list,
    "board": dict, "preferences": dict, "safety_critical": list,
    "open_questions": list, "assumptions": list,
}

DEFAULT_BOARD = {"width_mm": 60.0, "height_mm": 45.0, "layers": 2, "mounting_holes": 4}

RAIL_DEFAULTS = {"3.3": {"voltage": 3.3, "max_current_a": 0.6}, "5.0": {"voltage": 5.0, "max_current_a": 1.0}}


def blank_spec(name: str = "New_Design") -> dict:
    return {
        "project_name": name, "purpose": "", "input_supply": {},
        "rails": [], "interfaces": [], "sensors": [], "actuators": [],
        "connectors": [], "board": dict(DEFAULT_BOARD), "preferences": {},
        "safety_critical": [], "open_questions": [], "assumptions": [],
    }


def validate_spec(spec: dict) -> list[str]:
    errors = []
    if not isinstance(spec, dict):
        return ["spec must be a JSON object"]
    for key, kind in SCHEMA_KEYS.items():
        if key not in spec:
            errors.append(f"missing key: {key}")
        elif not isinstance(spec[key], kind):
            errors.append(f"key {key} must be {kind.__name__}")
    if not errors:
        for rail in spec["rails"]:
            if "voltage" not in rail:
                errors.append("every rail requires a voltage")
        supply = spec["input_supply"]
        if supply and "vmin" in supply and "vmax" in supply and supply["vmin"] > supply["vmax"]:
            errors.append("input_supply vmin exceeds vmax")
        board = spec["board"]
        for dim in ("width_mm", "height_mm"):
            if not 10 <= float(board.get(dim, 0)) <= 300:
                errors.append(f"board {dim} must be 10-300 mm")
        if int(board.get("layers", 2)) not in (2, 4):
            errors.append("layers must be 2 or 4")
    return errors


_KEYWORDS = {
    "mcu": [
        (r"esp32|esp-32", "mcu.esp32_wroom32"),
        (r"stm32|blue ?pill|arm cortex", "mcu.stm32f103c8"),
    ],
    "sensors": [
        (r"bme ?280|environment|barometer|pressure sensor|humidity", "sensor.bme280"),
        (r"mpu ?-?6050|imu|accelerometer|gyro", "sensor.mpu6050"),
        (r"temperature", "sensor.bme280"),
    ],
    "interfaces": [
        (r"usb[- ]?c|usb ?type[- ]?c|usb port|usb interface|usb connector", "usb_power"),
        (r"usb.{0,12}(uart|serial)|serial adapter|usb-to-uart|programming over usb", "usb_uart"),
        (r"\bcan\b|canbus|can bus", "can"),
        (r"\bi2c\b|i²c", "i2c_header"),
        (r"\bspi\b", "spi_header"),
        (r"\buart\b|serial port", "uart_header"),
        (r"\bswd\b|debug", "swd"),
    ],
    "actuators": [
        (r"esc|motor output|brushless", "esc_outputs"),
        (r"servo", "servo_outputs"),
        (r"rc input|receiver input|sbus|ppm", "rc_input"),
    ],
}


def interpret_prompt(prompt: str, name: str = "") -> dict:
    """Deterministic keyword interpretation (fallback when no LLM)."""
    text = prompt.lower()
    spec = blank_spec(name or _suggest_name(text))
    spec["purpose"] = prompt.strip()
    spec["assumptions"].append("Specification interpreted by the deterministic keyword parser; review before generation.")

    for pattern, part in _KEYWORDS["mcu"]:
        if re.search(pattern, text):
            spec["preferences"]["mcu"] = part
            break
    for pattern, part in _KEYWORDS["sensors"]:
        if re.search(pattern, text) and part not in spec["sensors"]:
            spec["sensors"].append(part)
    for pattern, iface in _KEYWORDS["interfaces"]:
        if re.search(pattern, text) and iface not in spec["interfaces"]:
            spec["interfaces"].append(iface)
    for pattern, actuator in _KEYWORDS["actuators"]:
        if re.search(pattern, text):
            count = 4 if re.search(r"four|4", text) and actuator == "esc_outputs" else 1
            spec["actuators"].append({"kind": actuator, "count": count})

    supply = re.search(r"(\d+(?:\.\d+)?)\s*v(?:olts?)?\s*(?:to|->|-|–)\s*(\d+(?:\.\d+)?)\s*v", text)
    vin = re.search(r"(?:input|supply|from|vin)[^.\d]{0,12}(\d+(?:\.\d+)?)\s*v", text)
    battery = re.search(r"(\d)s\s*(?:lipo|li-ion|battery)|lipo|li-ion|battery", text)
    if supply:
        spec["input_supply"] = {"vmin": float(supply.group(1)), "vmax": float(supply.group(1)), "kind": "dc"}
        spec["rails"].append({"voltage": float(supply.group(2)), "max_current_a": _current(text)})
    elif vin:
        spec["input_supply"] = {"vmin": float(vin.group(1)), "vmax": float(vin.group(1)), "kind": "dc"}
    elif battery and battery.group(1):
        cells = int(battery.group(1))
        spec["input_supply"] = {"vmin": 3.3 * cells, "vmax": 4.2 * cells, "kind": f"{cells}S battery"}
        spec["assumptions"].append(f"{cells}S Li-Po battery assumed: {3.3*cells:.1f}-{4.2*cells:.1f} V input range.")
    elif battery:
        spec["input_supply"] = {"vmin": 6.6, "vmax": 8.4, "kind": "2S battery (assumed)"}
        spec["assumptions"].append("2S Li-Po battery assumed (6.6-8.4 V); confirm cell count.")
    if re.search(r"battery (?:monitor|voltage|sense)", text):
        spec["sensors"].append("battery_monitor")

    if re.search(r"3\.3\s*v|3v3", text) and not any(r.get("voltage") == 3.3 for r in spec["rails"]):
        spec["rails"].append({"voltage": 3.3, "max_current_a": 0.6})
    if re.search(r"\b5\s*v|5v0\b", text) and not any(r.get("voltage") == 5.0 for r in spec["rails"]):
        spec["rails"].append({"voltage": 5.0, "max_current_a": 1.0})

    size = re.search(r"(\d{2,3})\s*(?:x|by|\*)\s*(\d{2,3})\s*mm", text)
    if size:
        spec["board"]["width_mm"] = float(size.group(1))
        spec["board"]["height_mm"] = float(size.group(2))
    if re.search(r"4[ -]layer", text):
        spec["board"]["layers"] = 4
    if re.search(r"led|status", text):
        spec["preferences"]["status_led"] = True
    return spec


def _current(text: str):
    match = re.search(r"(?:at|@)\s*(\d+(?:\.\d+)?)\s*a\b", text)
    return float(match.group(1)) if match else 1.0


def _suggest_name(text: str) -> str:
    for pattern, name in [("flight", "Flight_Controller"), ("sensor", "Sensor_Board"),
                          ("buck|converter", "Power_Converter"), ("can", "CAN_Interface"),
                          ("usb", "USB_Board"), ("led", "LED_Board")]:
        if re.search(pattern, text):
            return name
    return "Custom_Board"


HIGH_IMPACT_QUESTIONS = [
    ("input_supply", lambda s: not s["input_supply"],
     "What is the input supply (source and voltage range)? Assumed 5 V DC input if unanswered.",
     lambda s: s["input_supply"].update({"vmin": 5.0, "vmax": 5.0, "kind": "dc (assumed)"})),
    ("rails", lambda s: not s["rails"],
     "Which supply rails does the design need (e.g. 3.3 V @ 0.5 A)? Assumed a single 3.3 V / 0.6 A rail.",
     lambda s: s["rails"].append({"voltage": 3.3, "max_current_a": 0.6, "assumed": True})),
    ("mcu", lambda s: (s["sensors"] or s["interfaces"]) and not s["preferences"].get("mcu") and not s.get("no_mcu"),
     "Which microcontroller should drive the design? ESP32-WROOM-32 assumed (in catalog: ESP32, STM32F103C8).",
     lambda s: s["preferences"].update({"mcu": "mcu.esp32_wroom32"})),
    ("board_size", lambda s: "board_size_confirmed" not in s["preferences"],
     "Board size defaults to {w}x{h} mm, {l} layers. Confirm or adjust.", None),
    ("connectors", lambda s: s["input_supply"].get("kind", "").startswith("dc") and not any(
        c in ("conn.barrel", "conn.screw2") for c in s["connectors"]),
     "How does power enter the board? A 2-pin screw terminal is assumed.",
     lambda s: s["connectors"].append("conn.screw2")),
]


def clarification_questions(spec: dict) -> list[dict]:
    questions = []
    for qid, needed, text, _default in HIGH_IMPACT_QUESTIONS:
        if needed(spec):
            board = spec["board"]
            questions.append({"id": qid, "question": text.format(
                w=board["width_mm"], h=board["height_mm"], l=board["layers"])})
    return questions


def apply_defaults(spec: dict) -> list[str]:
    """Apply documented conservative defaults for unanswered questions."""
    applied = []
    for qid, needed, text, default in HIGH_IMPACT_QUESTIONS:
        if needed(spec) and default is not None:
            default(spec)
            note = f"Default applied for unanswered question '{qid}': {text.split('?')[-1].strip() or text}"
            spec["assumptions"].append(note)
            applied.append(qid)
    return applied


# ---------------------------------------------------------------------------
# Normalization of model-produced specs: small local models emit aliases and
# junk; map known aliases to catalog ids, drop unknowns transparently.

_ALIASES = {
    "sensors": {
        "bme280": "sensor.bme280", "bme": "sensor.bme280", "barometer": "sensor.bme280",
        "environment": "sensor.bme280", "humidity": "sensor.bme280", "pressure": "sensor.bme280",
        "temperature": "sensor.bme280",
        "mpu6050": "sensor.mpu6050", "mpu-6050": "sensor.mpu6050", "imu": "sensor.mpu6050",
        "accelerometer": "sensor.mpu6050", "gyro": "sensor.mpu6050", "gyroscope": "sensor.mpu6050",
        "battery": "battery_monitor", "battery_monitor": "battery_monitor",
        "battery monitoring": "battery_monitor", "vbat": "battery_monitor",
    },
    "interfaces": {
        "usb": "usb_power", "usb-c": "usb_power", "usb_c": "usb_power", "usbc": "usb_power",
        "usb_power": "usb_power", "usb-uart": "usb_uart", "usb_uart": "usb_uart",
        "serial": "usb_uart", "uart-usb": "usb_uart", "programming": "usb_uart",
        "can": "can", "canbus": "can", "can_bus": "can", "can bus": "can",
        "i2c": "i2c_header", "i2c_header": "i2c_header", "spi": "spi_header",
        "spi_header": "spi_header", "uart": "uart_header", "uart_header": "uart_header",
        "swd": "swd", "debug": "swd", "jtag": "swd",
    },
    "mcu": {
        "esp32": "mcu.esp32_wroom32", "esp-32": "mcu.esp32_wroom32",
        "esp32-wroom-32": "mcu.esp32_wroom32", "mcu.esp32_wroom32": "mcu.esp32_wroom32",
        "stm32": "mcu.stm32f103c8", "stm32f103": "mcu.stm32f103c8",
        "stm32f103c8": "mcu.stm32f103c8", "mcu.stm32f103c8": "mcu.stm32f103c8",
        "bluepill": "mcu.stm32f103c8",
    },
    "actuator_kinds": {
        "esc": "esc_outputs", "esc_outputs": "esc_outputs", "motor": "esc_outputs",
        "pwm": "esc_outputs", "servo": "esc_outputs",
        "rc": "rc_input", "rc_input": "rc_input", "receiver": "rc_input", "signal_input": "rc_input",
    },
    "connectors": {
        "screw": "conn.screw2", "screw_terminal": "conn.screw2", "conn.screw2": "conn.screw2",
        "terminal": "conn.screw2", "barrel": "conn.barrel", "barrel_jack": "conn.barrel",
        "dc_jack": "conn.barrel", "conn.barrel": "conn.barrel",
    },
}


def normalize_spec(spec: dict) -> list[str]:
    """Map aliases in a (possibly model-produced) spec onto catalog ids.

    Unknown entries are removed and reported - never silently invented.
    Returns the list of dropped/mapped notes."""
    notes = []

    def norm_list(key: str, table: dict):
        seen, cleaned = set(), []
        for item in spec.get(key, []):
            token = str(item).strip().lower()
            mapped = table.get(token)
            if mapped is None:
                for alias, target in table.items():
                    if alias in token:
                        mapped = target
                        break
            if mapped is None:
                notes.append(f"dropped unrecognized {key[:-1]} '{item}' (not in catalog)")
            elif mapped not in seen:
                seen.add(mapped)
                cleaned.append(mapped)
                if mapped != item:
                    notes.append(f"normalized {key[:-1]} '{item}' -> {mapped}")
        spec[key] = cleaned

    norm_list("sensors", _ALIASES["sensors"])
    norm_list("interfaces", _ALIASES["interfaces"])
    norm_list("connectors", _ALIASES["connectors"])

    mcu = spec.get("preferences", {}).get("mcu")
    if mcu:
        token = str(mcu).strip().lower()
        mapped = _ALIASES["mcu"].get(token)
        if mapped is None:
            mapped = next((t for a, t in _ALIASES["mcu"].items() if a in token), None)
        if mapped:
            if mapped != mcu:
                notes.append(f"normalized mcu '{mcu}' -> {mapped}")
            spec["preferences"]["mcu"] = mapped
        else:
            notes.append(f"dropped unrecognized mcu '{mcu}' (catalog: ESP32-WROOM-32, STM32F103C8)")
            spec["preferences"].pop("mcu", None)

    cleaned_actuators = []
    for actuator in spec.get("actuators", []):
        if not isinstance(actuator, dict):
            notes.append(f"dropped malformed actuator entry '{actuator}'")
            continue
        kind = str(actuator.get("kind", "")).strip().lower()
        mapped = _ALIASES["actuator_kinds"].get(kind) or next(
            (t for a, t in _ALIASES["actuator_kinds"].items() if a in kind), None)
        if mapped is None:
            notes.append(f"dropped unrecognized actuator '{actuator.get('kind')}'")
            continue
        try:
            count = max(1, min(8, int(actuator.get("count", 1))))
        except (TypeError, ValueError):
            count = 1
        cleaned_actuators.append({"kind": mapped, "count": count})
    spec["actuators"] = cleaned_actuators

    # rails sanity: voltages must be plausible numbers
    cleaned_rails = []
    for rail in spec.get("rails", []):
        try:
            voltage = float(rail["voltage"])
            if 0.8 <= voltage <= 48:
                cleaned_rails.append({"voltage": voltage,
                                      "max_current_a": float(rail.get("max_current_a", 0.5) or 0.5)})
            else:
                notes.append(f"dropped implausible rail voltage {rail['voltage']}")
        except (TypeError, KeyError, ValueError):
            notes.append(f"dropped malformed rail entry '{rail}'")
    spec["rails"] = cleaned_rails
    if notes:
        spec.setdefault("assumptions", []).append(
            "Interpreter output was normalized: " + "; ".join(notes[:12]))
    return notes
