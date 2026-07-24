import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from kicad_agent.spec import (apply_defaults, blank_spec, clarification_questions,
                              interpret_prompt, validate_spec)


class SpecTests(unittest.TestCase):
    def test_flight_controller_prompt(self):
        spec = interpret_prompt("ESP32 flight controller with IMU, barometer, four ESC outputs, "
                                "RC input, USB-C, battery monitoring, 2S lipo")
        self.assertEqual(spec["preferences"]["mcu"], "mcu.esp32_wroom32")
        self.assertIn("sensor.mpu6050", spec["sensors"])
        self.assertIn("sensor.bme280", spec["sensors"])
        self.assertEqual(spec["actuators"][0], {"kind": "esc_outputs", "count": 4})
        self.assertAlmostEqual(spec["input_supply"]["vmax"], 8.4)
        self.assertEqual(validate_spec(spec), [])

    def test_buck_prompt_extracts_voltages(self):
        spec = interpret_prompt("buck converter from 24V to 5V at 3A")
        self.assertEqual(spec["input_supply"]["vmin"], 24.0)
        self.assertEqual(spec["rails"][0], {"voltage": 5.0, "max_current_a": 3.0})

    def test_validation_rejects_bad_board(self):
        spec = blank_spec()
        spec["board"]["width_mm"] = 5
        self.assertTrue(any("width_mm" in e for e in validate_spec(spec)))

    def test_defaults_are_documented_as_assumptions(self):
        spec = blank_spec()
        questions = clarification_questions(spec)
        self.assertTrue(questions)
        apply_defaults(spec)
        self.assertTrue(spec["input_supply"])
        self.assertTrue(any("Default applied" in a for a in spec["assumptions"]))


if __name__ == "__main__":
    unittest.main()
