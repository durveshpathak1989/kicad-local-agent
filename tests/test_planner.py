import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from kicad_agent.planner import plan
from kicad_agent.spec import apply_defaults, interpret_prompt


def make(prompt):
    spec = interpret_prompt(prompt)
    apply_defaults(spec)
    return spec, plan(spec)


class PlannerTests(unittest.TestCase):
    def test_flight_controller_composition(self):
        spec, result = make("ESP32 flight controller, IMU, barometer, four ESC outputs, RC input, "
                            "USB-C usb-to-uart, battery monitoring, 2S lipo, 3.3V and 5V rails")
        names = {b["name"] for b in result.blocks}
        for expected in ("power_input", "usb_c", "mcu_esp32", "sensor_mpu6050", "sensor_bme280",
                         "esc_outputs", "battery_monitor", "usb_uart", "prog_header"):
            self.assertIn(expected, names)
        self.assertEqual(result.netlist.lint(), [])
        self.assertEqual([f for f in result.warnings if "exceeds" in f], [])

    def test_rail_autoprovision_for_actuators(self):
        spec, result = make("ESP32 board with four ESC outputs, 2S lipo battery")
        provides = set()
        for block in result.blocks:
            provides.update(block.get("provides", []))
        self.assertIn("+5V", provides)

    def test_no_invented_mcu_pins(self):
        spec, result = make("STM32 CAN sensor board with BME280 and SWD, 12V input")
        mcu = next(c for c in result.netlist.components if c.part.part_id == "mcu.stm32f103c8")
        valid = {p.number for p in mcu.part.symbol.pins}
        self.assertTrue(set(mcu.pin_nets).issubset(valid))

    def test_net_classes_generated(self):
        spec, result = make("ESP32 usb-to-uart board over USB-C")
        self.assertIn("USB_DIFF", result.netlist.net_classes)
        self.assertIn("USB_DP", result.netlist.net_classes["USB_DIFF"]["nets"])


if __name__ == "__main__":
    unittest.main()
