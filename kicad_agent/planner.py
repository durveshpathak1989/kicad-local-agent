"""Design planner: composes functional blocks from a validated spec into a
netlist, allocating MCU pins and shared buses dynamically."""

from __future__ import annotations

from . import blocks as B
from .netlist import Netlist, RefAllocator
from .parts import PartsResolver


class PlanResult:
    def __init__(self):
        self.netlist = Netlist()
        self.blocks: list[dict] = []
        self.open_questions: list[str] = []
        self.warnings: list[str] = []
        self.notes: list[str] = []

    def record(self, info: dict, ctx: B.BlockContext, mcu_ref: str | None = None):
        self.blocks.append(info)
        self.netlist.blocks.append(info["name"])
        self.open_questions.extend(info.get("open_questions", []))
        self.warnings.extend(info.get("warnings", []))
        for net, mcu_pin in (info.get("mcu_nets") or {}).items():
            if mcu_ref:
                mcu = ctx.netlist.by_ref(mcu_ref)
                numbers = [p.number for p in mcu.part.symbol.pins
                           if p.name.split("/")[0] == mcu_pin or p.name == mcu_pin]
                if not numbers:
                    self.warnings.append(f"MCU has no pin named {mcu_pin}; net {net} left open")
                    continue
                ctx.netlist.connect(net, mcu_ref, numbers[0])


def plan(spec: dict, resolver: PartsResolver | None = None) -> PlanResult:
    resolver = resolver or PartsResolver()
    result = PlanResult()
    ctx = B.BlockContext(resolver, result.netlist, RefAllocator())
    nl = result.netlist

    usb_power = "usb_power" in spec["interfaces"] or "usb_uart" in spec["interfaces"]
    usb_data = "usb_uart" in spec["interfaces"]
    mcu_id = spec["preferences"].get("mcu")
    rails = {f"{r['voltage']:g}": r for r in spec["rails"]}
    supply = spec.get("input_supply", {})
    vmax = float(supply.get("vmax", 5.0))

    # --- power entry
    if usb_power and vmax <= 5.1 and not supply.get("kind", "").endswith("battery"):
        source_net = "VBUS"
        result.notes.append("Board powered from USB VBUS (5 V).")
    else:
        info = B.block_power_input(ctx, spec)
        result.record(info, ctx)
        source_net = "VIN"

    if usb_power:
        info = B.block_usb_c_power(ctx, data=usb_data)
        result.record(info, ctx)

    # --- rails
    provided = {source_net}
    for key in sorted(rails, reverse=True):  # higher voltage first (e.g. 5V from VIN, 3V3 from 5V)
        rail = rails[key]
        voltage = rail["voltage"]
        current = rail.get("max_current_a", 0.5)
        headroom = vmax - voltage
        use_buck = current > 1.0 or (headroom > 6.0 and current > 0.3)
        src = source_net
        if abs(voltage - 3.3) < 0.01 and "5" in rails and vmax > 6.0:
            src = "+5V"  # cascade 3V3 LDO from the 5 V rail
        if use_buck:
            info = B.block_buck_tps54302(ctx, rail, src)
        else:
            if abs(voltage - 3.3) > 0.01 and abs(voltage - 5.0) > 0.01:
                result.warnings.append(f"No catalog regulator for {voltage} V; rail skipped")
                continue
            if src == source_net and vmax - voltage < 1.2 and abs(vmax - voltage) > 0.05:
                result.warnings.append(
                    f"LDO dropout risk: input {vmax} V to {voltage} V rail leaves "
                    "<1.2 V headroom under load")
            if abs(vmax - voltage) < 0.05 and src == source_net:
                rail_net = f"+{voltage:g}V".replace("+3.3V", "+3V3")
                ctx.rc("0R", src, rail_net, "power_input",
                       notes=f"Direct feed: {src} carries the {voltage:g} V rail (0R link)")
                info = {"name": f"rail_{rail_net}_link", "provides": [rail_net],
                        "notes": [f"{rail_net} fed directly from {src} through a 0R link."],
                        "datasheets": []}
                result.record(info, ctx)
                provided.update(info["provides"])
                continue
            info = B.block_ldo(ctx, rail, src)
        result.record(info, ctx)
        provided.update(info["provides"])

    mcu_needed = bool(mcu_id or spec["sensors"] or
                      any(i in spec["interfaces"] for i in ("can", "spi_header", "i2c_header")))
    if mcu_needed and "+3V3" not in "".join(provided):
        rail = {"voltage": 3.3, "max_current_a": 0.6}
        src = "+5V" if any("+5V" in p for p in provided) else source_net
        info = B.block_ldo(ctx, rail, src)
        result.record(info, ctx)
        spec["assumptions"].append("3.3 V rail added automatically for the MCU/sensors.")

    # --- MCU
    mcu_ref = None
    mcu_kind = None
    if mcu_needed:
        mcu_id = mcu_id or "mcu.esp32_wroom32"
        if mcu_id == "mcu.stm32f103c8":
            info = B.block_stm32f103(ctx, spec)
            mcu_kind = "stm32"
        else:
            info = B.block_esp32(ctx, spec)
            mcu_kind = "esp32"
        mcu_ref = info["mcu_ref"]
        result.record(info, ctx, mcu_ref)

    # --- interfaces
    uses_i2c = bool([s for s in spec["sensors"] if s.startswith("sensor.")]) or "i2c_header" in spec["interfaces"]
    if uses_i2c and mcu_ref:
        result.record(B.block_i2c_bus(ctx, expose_header=True), ctx)
    if usb_data and mcu_ref:
        if mcu_kind == "esp32":
            result.record(B.block_usb_uart_ch340(ctx, "UART0_TX", "UART0_RX"), ctx)
        else:
            result.record(B.block_usb_uart_ch340(ctx, "UART1_TX", "UART1_RX"), ctx)
    if "can" in spec["interfaces"] and mcu_ref:
        pins = ctx.gpio.take(2) if mcu_kind == "esp32" else ["PB9", "PB8"]
        info = B.block_can_transceiver(ctx, pins, mcu_ref)
        result.record(info, ctx, mcu_ref)
    if "uart_header" in spec["interfaces"] and mcu_ref:
        if mcu_kind == "esp32":
            pins = ctx.gpio.take(2)
            info = B.block_uart_header(ctx, "UART2_TX", "UART2_RX")
            info["mcu_nets"] = {"UART2_TX": pins[0], "UART2_RX": pins[1]}
        else:
            info = B.block_uart_header(ctx, "UART1_TX", "UART1_RX")
        result.record(info, ctx, mcu_ref)
    if "spi_header" in spec["interfaces"] and mcu_ref and mcu_kind == "esp32":
        result.record(B.block_spi_header(ctx, ["IO18", "IO19", "IO23", "IO5"], mcu_ref), ctx, mcu_ref)
        for used in ("IO18", "IO19", "IO23", "IO5"):
            if used in ctx.gpio.free:
                ctx.gpio.free.remove(used)

    # --- sensors
    for sensor in spec["sensors"]:
        if sensor == "sensor.bme280":
            result.record(B.block_bme280(ctx), ctx)
        elif sensor == "sensor.mpu6050":
            int_pin = ctx.gpio.take(1, input_only=True)[0] if mcu_kind == "esp32" else None
            result.record(B.block_mpu6050(ctx, int_pin, mcu_ref), ctx, mcu_ref)
        elif sensor == "battery_monitor" and mcu_ref and mcu_kind == "esp32":
            adc = ctx.gpio.take(1, input_only=True)[0]
            result.record(B.block_battery_monitor(ctx, adc, vmax, mcu_ref), ctx, mcu_ref)

    # --- actuators need a +5V rail for servo/ESC/RC headers
    needs_5v = any(a["kind"] in ("esc_outputs", "rc_input", "servo_outputs")
                   for a in spec["actuators"])
    if needs_5v and not any("+5V" in p for p in provided):
        if abs(vmax - 5.0) < 0.3 and source_net in ("VBUS", "VIN"):
            ctx.rc("0R", source_net, "+5V", "power_input",
                   notes="Direct 5 V feed from input to header rail (0R link)")
            info = {"name": "rail_5v_link", "provides": ["+5V"],
                    "notes": [f"+5V header rail fed from {source_net} through a 0R link."],
                    "datasheets": []}
            result.record(info, ctx)
            provided.update(info["provides"])
        elif vmax > 6.0:
            info = B.block_ldo(ctx, {"voltage": 5.0, "max_current_a": 1.0}, source_net)
            result.record(info, ctx)
            provided.update(info["provides"])
            spec["assumptions"].append("5 V rail (AMS1117-5.0) added automatically for ESC/RC headers.")
        else:
            result.warnings.append("ESC/RC headers need +5V but no source is available from the input supply")

    # --- actuators
    for actuator in spec["actuators"]:
        if actuator["kind"] == "esc_outputs" and mcu_ref and mcu_kind == "esp32":
            count = int(actuator.get("count", 4))
            pins = ctx.gpio.take(count)
            result.record(B.block_esc_outputs(ctx, count, pins, mcu_ref), ctx, mcu_ref)
        elif actuator["kind"] in ("rc_input", "servo_outputs") and mcu_ref and mcu_kind == "esp32":
            pin = ctx.gpio.take(1)[0]
            result.record(B.block_rc_input(ctx, pin, mcu_ref), ctx, mcu_ref)

    # --- indicators, programming, mechanics
    rail_nets = sorted(p for p in provided if p.startswith("+"))
    led_rail = "+3V3" if "+3V3" in rail_nets else (rail_nets[0] if rail_nets else source_net)
    if not mcu_ref and spec["preferences"].get("status_led"):
        result.record(B.block_status_led(ctx, None, None, led_rail), ctx)
    if mcu_ref:
        led_pin = ctx.gpio.take(1)[0] if mcu_kind == "esp32" else "PC13"
        result.record(B.block_status_led(ctx, led_pin, mcu_ref, led_rail), ctx, mcu_ref)
        if mcu_kind == "esp32":
            result.record(B.block_prog_header_esp32(ctx), ctx)
        else:
            result.record(B.block_swd_header(ctx), ctx)
    holes = int(spec["board"].get("mounting_holes", 4))
    if holes:
        result.record(B.block_mounting_holes(ctx, holes), ctx)

    # --- classify power nets and classes
    nl.power_nets = {n for n in nl.nets if n in ("GND", "VIN", "VIN_RAW", "VIN_FUSED", "VBUS")
                     or n.startswith("+")}
    power_current = max([r.get("max_current_a", 1.0) for r in spec["rails"]] + [1.0])
    width = 0.5 if power_current <= 1 else (1.0 if power_current <= 2 else 1.5)
    nl.net_classes = {
        "Default": {"clearance": 0.2, "trace_width": 0.25, "via_dia": 0.6, "via_drill": 0.3, "nets": []},
        "Power": {"clearance": 0.25, "trace_width": width, "via_dia": 0.8, "via_drill": 0.4,
                   "nets": sorted(nl.power_nets - {"GND"})},
        "USB_DIFF": {"clearance": 0.2, "trace_width": 0.3, "via_dia": 0.6, "via_drill": 0.3,
                      "nets": [n for n in ("USB_DP", "USB_DM") if n in nl.nets],
                      "diff_pair": True},
    }
    result.open_questions.extend(q for q in spec.get("open_questions", []) if q not in result.open_questions)
    return result
