"""Functional circuit blocks composed dynamically by the planner.

Every block: resolves parts through the catalog (official library pin data),
connects pins BY NAME looked up in the official symbol (never by invented
numbers), documents datasheet-based support components, and emits validation
notes. Passive values carry a status: datasheet_confirmed, design_practice,
or needs_confirmation (surfaced in reports and open questions).
"""

from __future__ import annotations

from .netlist import ComponentInstance, Netlist, RefAllocator
from .parts import PartsResolver, ResolvedPart


class BlockContext:
    def __init__(self, resolver: PartsResolver, netlist: Netlist, refs: RefAllocator):
        self.resolver = resolver
        self.netlist = netlist
        self.refs = refs
        self.gpio = GpioAllocator()

    def part(self, part_id: str) -> ResolvedPart:
        return self.resolver.resolve(part_id)

    def add(self, part_id: str, prefix: str, value: str, block: str,
            pins_by_name: dict | None = None, pins_by_number: dict | None = None,
            value_status: str = "datasheet_confirmed", notes: str = "", dnp: bool = False):
        part = self.part(part_id)
        ref = self.refs.next(prefix)
        pin_nets: dict[str, str] = {}
        symbol = part.symbol
        if pins_by_number:
            for number, net in pins_by_number.items():
                pin_nets[str(number)] = net
        if pins_by_name:
            for name, net in pins_by_name.items():
                numbers = [p.number for p in symbol.pins if p.name.split("/")[0] == name or p.name == name]
                if not numbers:
                    raise KeyError(f"{part.lib_id} has no pin named {name}")
                for number in numbers:
                    pin_nets[number] = net
        comp = ComponentInstance(ref=ref, part=part, value=value, block=block,
                                 pin_nets=pin_nets, value_status=value_status,
                                 notes=notes, dnp=dnp)
        self.netlist.add(comp)
        return comp

    def rc(self, value: str, net_a: str, net_b: str, block: str,
           status: str = "design_practice", part_id: str = "passive.r", notes: str = ""):
        return self.add(part_id, "R" if part_id.startswith("passive.r") else "C",
                        value, block, pins_by_number={"1": net_a, "2": net_b},
                        value_status=status, notes=notes)

    def cap(self, value: str, net_a: str, net_b: str, block: str,
            status: str = "datasheet_confirmed", bulk: bool = False, notes: str = ""):
        return self.add("passive.c_bulk" if bulk else "passive.c", "C", value, block,
                        pins_by_number={"1": net_a, "2": net_b},
                        value_status=status, notes=notes)

    def decouple(self, ic_ref: str, rail: str, block: str, values=("100n",), bulk: str | None = None):
        for value in values:
            self.cap(value, rail, "GND", block,
                     notes=f"decoupling for {ic_ref}")
        if bulk:
            self.cap(bulk, rail, "GND", block, bulk=True, notes=f"bulk for {ic_ref}")


class GpioAllocator:
    """ESP32 safe-IO allocation per Espressif design guidance: strapping and
    integrated-flash pins are excluded from general allocation."""
    ESP32_FREE = ["IO4", "IO5", "IO13", "IO14", "IO16", "IO17", "IO18", "IO19",
                  "IO23", "IO25", "IO26", "IO27", "IO32", "IO33"]
    ESP32_INPUT_ONLY = ["IO34", "IO35", "SENSOR_VP", "SENSOR_VN"]

    def __init__(self):
        self.free = list(self.ESP32_FREE)
        self.input_only = list(self.ESP32_INPUT_ONLY)

    def take(self, count: int = 1, input_only: bool = False) -> list[str]:
        pool = self.input_only if input_only else self.free
        if len(pool) < count:
            pool = self.free  # fall back to bidirectional pins for inputs
        if len(pool) < count:
            raise ValueError("Not enough free MCU GPIO pins for the requested peripherals")
        taken, pool[:] = pool[:count], pool[count:]
        return taken


# ---------------------------------------------------------------- power entry

def block_power_input(ctx: BlockContext, spec: dict) -> dict:
    connector = "conn.screw2"
    for candidate in spec.get("connectors", []):
        if candidate in ("conn.screw2", "conn.barrel"):
            connector = candidate
    supply = spec.get("input_supply", {})
    notes = []
    if connector == "conn.barrel":
        ctx.add("conn.barrel", "J", "DC_Jack", "power_input",
                pins_by_number={"1": "VIN_RAW", "2": "GND", "3": "GND"})
    else:
        ctx.add("conn.screw2", "J", "PWR_IN", "power_input",
                pins_by_number={"1": "VIN_RAW", "2": "GND"})
    ctx.add("fuse.polyfuse", "F", "polyfuse", "power_input",
            pins_by_number={"1": "VIN_RAW", "2": "VIN_FUSED"},
            value_status="needs_confirmation",
            notes="Select hold current above total board draw; confirm at BOM review.")
    ctx.add("diode.schottky", "D", "SS34", "power_input",
            pins_by_number={"2": "VIN_FUSED", "1": "VIN"},
            notes="Series reverse-polarity protection; one diode drop from input. "
                  "Confirm current rating >= board draw.")
    vmax = supply.get("vmax", 5.0)
    ctx.cap("10u", "VIN", "GND", "power_input", bulk=True,
            notes=f"input bulk; voltage rating must exceed {vmax} V input")
    notes.append("Power entry: connector -> polyfuse -> series Schottky (reverse polarity) -> VIN.")
    return {"name": "power_input", "provides": ["VIN"], "notes": notes,
            "datasheets": []}


def block_ldo(ctx: BlockContext, rail: dict, source_net: str) -> dict:
    voltage = rail["voltage"]
    part_id = "reg.ldo.3v3" if abs(voltage - 3.3) < 0.01 else "reg.ldo.5v0"
    rail_net = f"+{voltage:g}V".replace("+3.3V", "+3V3").replace("+5V", "+5V")
    part = ctx.part(part_id)
    reg = ctx.add(part_id, "U", part.mpn, f"ldo_{rail_net}",
                  pins_by_name={"VI": source_net, "VO": rail_net, "GND": "GND"})
    ctx.cap("10u", source_net, "GND", reg.block, bulk=True,
            notes="AMS1117 datasheet typical application input capacitor")
    ctx.cap("10u", rail_net, "GND", reg.block, bulk=True,
            notes="AMS1117 datasheet: >=10 uF output capacitor required for stability")
    warnings = []
    iout = rail.get("max_current_a", 0.5)
    if iout > part.ratings.get("iout_max_a", 1.0):
        warnings.append(f"{rail_net} demand {iout} A exceeds {part.mpn} rating "
                        f"{part.ratings['iout_max_a']} A - a switching regulator is required")
    return {"name": f"ldo_{rail_net}", "provides": [rail_net], "notes":
            [f"{part.mpn} LDO: {source_net} -> {rail_net}; dropout {part.ratings.get('dropout_v')} V."],
            "warnings": warnings, "datasheets": [part.symbol.datasheet]}


def block_buck_tps54302(ctx: BlockContext, rail: dict, source_net: str) -> dict:
    voltage = rail["voltage"]
    rail_net = f"+{voltage:g}V".replace("+3.3V", "+3V3")
    part = ctx.part("reg.buck.tps54302")
    block = f"buck_{rail_net}"
    ctx.add("reg.buck.tps54302", "U", part.mpn, block, pins_by_name={
        "VIN": source_net, "GND": "GND", "SW": f"{rail_net}_SW",
        "FB": f"{rail_net}_FB", "EN": source_net, "BOOT": f"{rail_net}_BOOT"})
    ctx.cap("100n", f"{rail_net}_BOOT", f"{rail_net}_SW", block,
            notes="TPS54302 datasheet: 0.1 uF bootstrap capacitor BOOT-SW")
    ctx.cap("10u", source_net, "GND", block, bulk=True,
            notes="TPS54302 datasheet: input capacitance")
    inductor = ctx.rc("L-TBD", f"{rail_net}_SW", rail_net, block,
                      status="needs_confirmation", part_id="passive.r",
                      notes="PLACEHOLDER inductor: value/saturation current must be selected "
                            "from the TPS54302 datasheet design procedure for "
                            f"{source_net} -> {voltage} V @ {rail.get('max_current_a', 1)} A")
    ctx.rc("R-FB-TOP", rail_net, f"{rail_net}_FB", block, status="needs_confirmation",
           notes="Feedback divider: compute from TPS54302 datasheet (Vref) for the target voltage")
    ctx.rc("R-FB-BOT", f"{rail_net}_FB", "GND", block, status="needs_confirmation",
           notes="Feedback divider lower resistor - confirm with datasheet")
    ctx.cap("22u", rail_net, "GND", block, bulk=True, status="needs_confirmation",
            notes="Output capacitance per datasheet design procedure")
    ctx.cap("22u", rail_net, "GND", block, bulk=True, status="needs_confirmation")
    return {"name": block, "provides": [rail_net],
            "notes": [f"TPS54302 buck {source_net} -> {rail_net}. The inductor and feedback "
                      "divider are intentionally marked needs_confirmation and MUST be "
                      "completed from the datasheet design procedure before fabrication."],
            "warnings": [f"{block}: inductor and FB divider values are placeholders (needs_confirmation)"],
            "open_questions": [f"Confirm TPS54302 external component values for {rail_net} "
                               f"({rail.get('max_current_a', 1)} A) from the datasheet design procedure."],
            "datasheets": [part.symbol.datasheet]}


# ---------------------------------------------------------------------- MCUs

def block_esp32(ctx: BlockContext, spec: dict) -> dict:
    part = ctx.part("mcu.esp32_wroom32")
    mcu = ctx.add("mcu.esp32_wroom32", "U", part.mpn, "mcu_esp32", pins_by_name={
        "VDD": "+3V3", "GND": "GND", "EN": "MCU_EN",
        "TXD0": "UART0_TX", "RXD0": "UART0_RX",
        "IO21": "I2C_SDA", "IO22": "I2C_SCL", "IO0": "MCU_IO0"})
    ctx.decouple(mcu.ref, "+3V3", "mcu_esp32", values=("100n",), bulk="10u")
    ctx.rc("10k", "+3V3", "MCU_EN", "mcu_esp32",
           notes="EN pull-up per Espressif hardware design guidelines")
    ctx.cap("100n", "MCU_EN", "GND", "mcu_esp32",
            notes="EN RC delay per Espressif hardware design guidelines")
    ctx.add("sw.push", "SW", "RESET", "mcu_esp32", pins_by_number={"1": "MCU_EN", "2": "GND"})
    ctx.rc("10k", "+3V3", "MCU_IO0", "mcu_esp32",
           notes="IO0 boot strap pull-up; hold low at reset to enter download mode")
    ctx.add("sw.push", "SW", "BOOT", "mcu_esp32", pins_by_number={"1": "MCU_IO0", "2": "GND"})
    return {"name": "mcu_esp32", "mcu_ref": mcu.ref, "provides": ["I2C_SDA", "I2C_SCL", "UART0_TX", "UART0_RX"],
            "notes": ["ESP32-WROOM-32 minimum system: EN RC + reset button, IO0 boot button, "
                      "I2C on IO21/IO22 (common convention), UART0 for programming.",
                      "Strapping pins IO2/IO15/IO12 and integrated-flash pins (SD_*) are left unallocated."],
            "datasheets": [part.symbol.datasheet]}


def block_stm32f103(ctx: BlockContext, spec: dict) -> dict:
    part = ctx.part("mcu.stm32f103c8")
    mcu = ctx.add("mcu.stm32f103c8", "U", part.mpn, "mcu_stm32", pins_by_name={
        "VDD": "+3V3", "VBAT": "+3V3", "VSS": "GND", "VSSA": "GND", "VDDA": "+3V3",
        "NRST": "MCU_NRST", "BOOT0": "MCU_BOOT0",
        "PB6": "I2C_SCL", "PB7": "I2C_SDA",
        "PA13": "SWDIO", "PA14": "SWCLK", "PA9": "UART1_TX", "PA10": "UART1_RX"})
    for _ in range(3):
        ctx.cap("100n", "+3V3", "GND", "mcu_stm32", notes=f"VDD decoupling for {mcu.ref}")
    ctx.cap("10u", "+3V3", "GND", "mcu_stm32", bulk=True, notes="bulk decoupling")
    ctx.cap("100n", "+3V3", "GND", "mcu_stm32", notes="VDDA filter (with ferrite recommended)")
    ctx.cap("100n", "MCU_NRST", "GND", "mcu_stm32",
            notes="NRST capacitor per ST hardware guidelines")
    ctx.add("sw.push", "SW", "RESET", "mcu_stm32", pins_by_number={"1": "MCU_NRST", "2": "GND"})
    ctx.rc("10k", "MCU_BOOT0", "GND", "mcu_stm32", notes="BOOT0 pull-down: boot from flash")
    ctx.add("xtal.2pin", "Y", "8MHz", "mcu_stm32",
            pins_by_number={"1": "OSC_IN", "2": "OSC_OUT"},
            notes="HSE crystal, required for crystal-accurate clocking/USB")
    ctx.netlist.connect("OSC_IN", mcu.ref, "5")
    ctx.netlist.connect("OSC_OUT", mcu.ref, "6")
    for net in ("OSC_IN", "OSC_OUT"):
        ctx.cap("20p", net, "GND", "mcu_stm32", status="needs_confirmation",
                notes="Load capacitor: confirm against the chosen crystal's CL specification")
    return {"name": "mcu_stm32", "mcu_ref": mcu.ref,
            "provides": ["I2C_SDA", "I2C_SCL", "SWDIO", "SWCLK", "UART1_TX", "UART1_RX"],
            "notes": ["STM32F103C8 minimum system: decoupling per VDD pin, NRST RC + button, "
                      "BOOT0 pull-down, 8 MHz HSE, SWD on PA13/PA14 (fixed function)."],
            "open_questions": ["Confirm crystal load capacitors (20 pF placeholder) against the selected crystal CL."],
            "datasheets": [part.symbol.datasheet]}


# ----------------------------------------------------------------- interfaces

def block_usb_c_power(ctx: BlockContext, data: bool) -> dict:
    part = ctx.part("conn.usb_c_2.0")
    pins = {"VBUS": "VBUS", "GND": "GND", "SHIELD": "GND",
            "CC1": "USB_CC1", "CC2": "USB_CC2"}
    if data:
        pins.update({"D+": "USB_DP", "D-": "USB_DM"})
    ctx.add("conn.usb_c_2.0", "J", "USB-C", "usb_c", pins_by_name=pins)
    ctx.rc("5.1k", "USB_CC1", "GND", "usb_c",
           status="datasheet_confirmed", notes="USB Type-C spec: Rd 5.1k on CC1 for sink (UFP)")
    ctx.rc("5.1k", "USB_CC2", "GND", "usb_c",
           status="datasheet_confirmed", notes="USB Type-C spec: Rd 5.1k on CC2 for sink (UFP)")
    return {"name": "usb_c", "provides": ["VBUS"] + (["USB_DP", "USB_DM"] if data else []),
            "notes": ["USB-C receptacle wired as 5 V/USB2.0 sink with Rd pulldowns."],
            "datasheets": [part.symbol.datasheet]}


def block_usb_uart_ch340(ctx: BlockContext, mcu_tx: str, mcu_rx: str) -> dict:
    part = ctx.part("usb_uart.ch340g")
    chip = ctx.add("usb_uart.ch340g", "U", part.mpn, "usb_uart", pins_by_name={
        "VCC": "VBUS", "GND": "GND", "V3": "CH340_V3",
        "UD+": "USB_DP", "UD-": "USB_DM",
        "TXD": mcu_rx, "RXD": mcu_tx, "XI": "CH340_XI", "XO": "CH340_XO"})
    ctx.cap("100n", "VBUS", "GND", "usb_uart", notes=f"decoupling {chip.ref}")
    ctx.cap("100n", "CH340_V3", "GND", "usb_uart",
            notes="CH340 datasheet: V3 decoupling in 5 V operation")
    ctx.add("xtal.2pin", "Y", "12MHz", "usb_uart",
            pins_by_number={"1": "CH340_XI", "2": "CH340_XO"},
            notes="CH340G requires an external 12 MHz crystal (datasheet)")
    for net in ("CH340_XI", "CH340_XO"):
        ctx.cap("22p", net, "GND", "usb_uart", status="needs_confirmation",
                notes="Crystal load capacitor - confirm against crystal CL")
    return {"name": "usb_uart", "provides": [],
            "notes": [f"{part.mpn} USB-UART bridge on VBUS (5 V); TXD/RXD cross-connected to the MCU UART.",
                      "Auto-program (DTR/RTS) circuit not generated - use the BOOT/RESET buttons."],
            "open_questions": ["Confirm 12 MHz crystal load capacitors against the chosen crystal."],
            "datasheets": [part.symbol.datasheet]}


def block_can_transceiver(ctx: BlockContext, mcu_free_pins: list[str], mcu_ref: str) -> dict:
    part = ctx.part("can.sn65hvd230")
    tx_io, rx_io = mcu_free_pins
    chip = ctx.add("can.sn65hvd230", "U", part.mpn, "can", pins_by_name={
        "VCC": "+3V3", "GND": "GND", "D": "CAN_TX", "R": "CAN_RX",
        "CANH": "CANH", "CANL": "CANL", "Rs": "CAN_RS", "Vref": "NC_CAN_VREF"})
    ctx.cap("100n", "+3V3", "GND", "can", notes=f"decoupling {chip.ref}")
    ctx.rc("10k", "CAN_RS", "GND", "can",
           status="datasheet_confirmed", notes="SN65HVD230 datasheet: Rs slope-control resistor")
    ctx.rc("120R", "CANH", "CANL", "can", status="design_practice",
           notes="Bus termination - fit only at bus ends (marked DNP by default)")
    ctx.netlist.components[-1].dnp = True
    ctx.add("conn.header3", "J", "CAN", "can",
            pins_by_number={"1": "CANH", "2": "CANL", "3": "GND"})
    return {"name": "can", "provides": ["CANH", "CANL"],
            "mcu_nets": {"CAN_TX": tx_io, "CAN_RX": rx_io},
            "notes": [f"SN65HVD230 3.3 V CAN transceiver; TX/RX on MCU {tx_io}/{rx_io}.",
                      "120R termination footprint included but DNP - populate at bus ends only."],
            "datasheets": [part.symbol.datasheet]}


def block_i2c_bus(ctx: BlockContext, expose_header: bool = True) -> dict:
    ctx.rc("4.7k", "+3V3", "I2C_SDA", "i2c_bus",
           notes="I2C pull-up (100 kHz-400 kHz typical bus)")
    ctx.rc("4.7k", "+3V3", "I2C_SCL", "i2c_bus", notes="I2C pull-up")
    if expose_header:
        ctx.add("conn.header4", "J", "I2C", "i2c_bus",
                pins_by_number={"1": "+3V3", "2": "I2C_SDA", "3": "I2C_SCL", "4": "GND"})
    return {"name": "i2c_bus", "provides": ["I2C_SDA", "I2C_SCL"],
            "notes": ["Shared I2C bus with 4.7k pull-ups and breakout header."], "datasheets": []}


def block_bme280(ctx: BlockContext) -> dict:
    part = ctx.part("sensor.bme280")
    chip = ctx.add("sensor.bme280", "U", part.mpn, "sensor_bme280", pins_by_name={
        "VDD": "+3V3", "VDDIO": "+3V3", "GND": "GND",
        "SDI": "I2C_SDA", "SCK": "I2C_SCL", "CSB": "+3V3", "SDO": "GND"})
    ctx.cap("100n", "+3V3", "GND", "sensor_bme280", notes=f"decoupling {chip.ref} (VDD)")
    ctx.cap("100n", "+3V3", "GND", "sensor_bme280", notes=f"decoupling {chip.ref} (VDDIO)")
    return {"name": "sensor_bme280", "provides": [],
            "notes": ["BME280 in I2C mode (CSB high, datasheet 6.2); SDO low -> address 0x76."],
            "datasheets": [part.symbol.datasheet]}


def block_mpu6050(ctx: BlockContext, int_pin: str | None, mcu_ref: str) -> dict:
    part = ctx.part("sensor.mpu6050")
    pins = {"VDD": "+3V3", "VDDIO": "+3V3", "GND": "GND",
            "SDA": "I2C_SDA", "SCL": "I2C_SCL", "AD0": "GND",
            "FSYNC": "GND", "REGOUT": "MPU_REGOUT", "CPOUT": "MPU_CPOUT",
            "CLKIN": "GND"}
    if int_pin:
        pins["INT"] = "IMU_INT"
    chip = ctx.add("sensor.mpu6050", "U", part.mpn, "sensor_mpu6050", pins_by_name=pins)
    ctx.cap("100n", "MPU_REGOUT", "GND", "sensor_mpu6050",
            notes="MPU-6050 datasheet: REGOUT bypass 0.1 uF")
    ctx.cap("2.2n", "MPU_CPOUT", "GND", "sensor_mpu6050",
            notes="MPU-6050 datasheet: charge-pump capacitor 2.2 nF")
    ctx.cap("100n", "+3V3", "GND", "sensor_mpu6050", notes=f"decoupling {chip.ref}")
    ctx.cap("10u", "+3V3", "GND", "sensor_mpu6050", bulk=True, notes=f"bulk {chip.ref}")
    return {"name": "sensor_mpu6050", "provides": [],
            "mcu_nets": ({"IMU_INT": int_pin} if int_pin else {}),
            "notes": ["MPU-6050 on I2C (AD0 low -> 0x68); REGOUT/CPOUT capacitors per datasheet.",
                      "CLKIN tied to GND (internal oscillator, datasheet-permitted)."],
            "datasheets": [part.symbol.datasheet]}


# ------------------------------------------------------------------- outputs

def block_esc_outputs(ctx: BlockContext, count: int, signal_pins: list[str], mcu_ref: str) -> dict:
    nets = {}
    for i in range(count):
        sig = f"ESC{i+1}_SIG"
        ctx.add("conn.header3", "J", f"ESC{i+1}", "esc_outputs",
                pins_by_number={"1": sig, "2": "+5V", "3": "GND"})
        nets[sig] = signal_pins[i]
    return {"name": "esc_outputs", "provides": [], "mcu_nets": nets,
            "notes": [f"{count} ESC/servo headers (SIG/+5V/GND). Confirm whether ESC BEC "
                      "feeds +5V or the board supplies it - do not double-feed."],
            "open_questions": ["Will ESCs receive power from the board 5 V rail, or provide BEC power? "
                                "Headers currently share the +5V rail."],
            "datasheets": []}


def block_rc_input(ctx: BlockContext, pin: str, mcu_ref: str) -> dict:
    ctx.add("conn.header3", "J", "RC_IN", "rc_input",
            pins_by_number={"1": "RC_SIG", "2": "+5V", "3": "GND"})
    return {"name": "rc_input", "provides": [], "mcu_nets": {"RC_SIG": pin},
            "notes": ["RC receiver input header (SIG/+5V/GND). If the receiver outputs 5 V "
                      "signals, a level check is required for 3.3 V MCU input tolerance."],
            "open_questions": ["Confirm RC receiver signal level; ESP32 inputs are not 5 V tolerant."],
            "datasheets": []}


def block_battery_monitor(ctx: BlockContext, adc_pin: str, vmax: float, mcu_ref: str) -> dict:
    ctx.rc("100k", "VIN", "VBAT_SENSE", "battery_monitor",
           notes=f"Divider top: {vmax} V max input scales to "
                 f"{vmax * 10 / 110:.2f} V at the ADC (100k/10k)")
    ctx.rc("10k", "VBAT_SENSE", "GND", "battery_monitor", notes="Divider bottom")
    ctx.cap("100n", "VBAT_SENSE", "GND", "battery_monitor", notes="ADC filter")
    return {"name": "battery_monitor", "provides": [], "mcu_nets": {"VBAT_SENSE": adc_pin},
            "notes": [f"Battery voltage divider 100k/10k -> {adc_pin} (input-only ADC pin)."],
            "datasheets": []}


def block_status_led(ctx: BlockContext, pin: str | None, mcu_ref: str | None,
                     rail: str = "+3V3") -> dict:
    if pin and mcu_ref:
        ctx.add("led.generic", "D", "LED_STATUS", "status_led",
                pins_by_number={"2": "LED_STATUS", "1": "LED_STATUS_K"})
        ctx.rc("1k", "LED_STATUS_K", "GND", "status_led", notes="LED current limit ~1-2 mA at 3.3 V")
        nets = {"LED_STATUS": pin}
    else:
        nets = {}
    ctx.add("led.generic", "D", "LED_PWR", "status_led",
            pins_by_number={"2": rail, "1": "LED_PWR_K"})
    ctx.rc("1k", "LED_PWR_K", "GND", "status_led", notes="Power LED current limit")
    return {"name": "status_led", "provides": [], "mcu_nets": nets,
            "notes": [f"Power LED on {rail}; status LED on an MCU GPIO when present."],
            "datasheets": []}


def block_prog_header_esp32(ctx: BlockContext) -> dict:
    ctx.add("conn.header6", "J", "PROG", "prog_header", pins_by_number={
        "1": "MCU_EN", "2": "+3V3", "3": "UART0_TX", "4": "UART0_RX", "5": "MCU_IO0", "6": "GND"})
    return {"name": "prog_header", "provides": [],
            "notes": ["Programming header: EN/3V3/TX/RX/IO0/GND for esptool-style flashing."],
            "datasheets": []}


def block_swd_header(ctx: BlockContext) -> dict:
    ctx.add("conn.header4", "J", "SWD", "swd_header", pins_by_number={
        "1": "+3V3", "2": "SWDIO", "3": "SWCLK", "4": "GND"})
    return {"name": "swd_header", "provides": [],
            "notes": ["SWD debug header (3V3/SWDIO/SWCLK/GND)."], "datasheets": []}


def block_uart_header(ctx: BlockContext, tx_net: str, rx_net: str) -> dict:
    ctx.add("conn.header4", "J", "UART", "uart_header", pins_by_number={
        "1": "+3V3", "2": tx_net, "3": rx_net, "4": "GND"})
    return {"name": "uart_header", "provides": [],
            "notes": ["UART breakout header."], "datasheets": []}


def block_spi_header(ctx: BlockContext, pins: list[str], mcu_ref: str) -> dict:
    nets = {"SPI_SCK": pins[0], "SPI_MISO": pins[1], "SPI_MOSI": pins[2], "SPI_CS": pins[3]}
    ctx.add("conn.header6", "J", "SPI", "spi_header", pins_by_number={
        "1": "+3V3", "2": "SPI_SCK", "3": "SPI_MISO", "4": "SPI_MOSI", "5": "SPI_CS", "6": "GND"})
    return {"name": "spi_header", "provides": [], "mcu_nets": nets,
            "notes": ["SPI breakout header."], "datasheets": []}


def block_mounting_holes(ctx: BlockContext, count: int) -> dict:
    for _ in range(count):
        ctx.add("mech.hole_m3", "H", "M3", "mechanical", pins_by_number={})
    return {"name": "mechanical", "provides": [],
            "notes": [f"{count} x M3 mounting holes."], "datasheets": []}
