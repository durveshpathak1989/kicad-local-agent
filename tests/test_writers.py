import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from kicad_agent.parts import PartsResolver
from kicad_agent.pcbwriter import FootprintStore, footprint_bbox, write_pcb, write_project_file
from kicad_agent.planner import plan
from kicad_agent.schwriter import write_schematic
from kicad_agent.sexpr import find_all, find_one, loads
from kicad_agent.spec import apply_defaults, interpret_prompt


def generate(prompt):
    spec = interpret_prompt(prompt)
    apply_defaults(spec)
    result = plan(spec)
    tmp = Path(tempfile.mkdtemp())
    sch = write_schematic(tmp / "T.kicad_sch", "T", result.netlist, result.blocks)
    pcb = write_pcb(tmp / "T.kicad_pcb", "T", result.netlist, result.blocks,
                    spec["board"], PartsResolver())
    write_project_file(tmp / "T.kicad_pro", "T", result.netlist)
    return spec, result, tmp, sch, pcb


class WriterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec, cls.result, cls.tmp, cls.sch, cls.pcb = generate(
            "ESP32 sensor board with BME280, IMU, USB-C usb-to-uart and CAN")

    def test_schematic_parses_and_is_complete(self):
        node = loads((self.tmp / "T.kicad_sch").read_text())
        self.assertEqual(node[0], "kicad_sch")
        instances = [s for s in find_all(node, "symbol") if find_one(s, "lib_id")]
        self.assertGreaterEqual(len(instances), len(self.result.netlist.components))
        labels = {str(l[1]).strip('"') for l in find_all(node, "label")}
        self.assertIn("I2C_SDA", labels)
        self.assertTrue(find_all(node, "no_connect"))
        libsyms = find_one(node, "lib_symbols")
        self.assertGreater(len(find_all(libsyms, "symbol")), 10)

    def test_pcb_parses_pads_netted_outline_zone(self):
        node = loads((self.tmp / "T.kicad_pcb").read_text())
        self.assertEqual(node[0], "kicad_pcb")
        fps = find_all(node, "footprint")
        self.assertEqual(len(fps), len(self.result.netlist.components))
        netted = set()
        for fp in fps:
            for pad in find_all(fp, "pad"):
                net = find_one(pad, "net")
                if net:
                    netted.add(str(net[2]).strip('"').lstrip("/"))
        expected = {n for n, pins in self.result.netlist.nets.items() if len(pins) >= 2}
        self.assertTrue(expected.issubset(netted), expected - netted)
        self.assertTrue(find_all(node, "gr_rect"))
        zones = find_all(node, "zone")
        self.assertTrue(any(str(find_one(z, "net_name")[1]).strip('"') == "GND" for z in zones))

    def test_no_courtyard_bbox_overlaps(self):
        store = FootprintStore(PartsResolver())
        boxes = []
        for comp in self.result.netlist.components:
            x0, y0, x1, y1 = footprint_bbox(store.get(comp.part.footprint))
            px, py = self.pcb["placements"][comp.ref]
            boxes.append((comp.ref, px + x0, py + y0, px + x1, py + y1))
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                a, b = boxes[i], boxes[j]
                overlap = a[1] < b[3] and b[1] < a[3] and a[2] < b[4] and b[2] < a[4]
                self.assertFalse(overlap, f"{a[0]} overlaps {b[0]}")

    def test_net_classes_written_to_project(self):
        import json
        project = json.loads((self.tmp / "T.kicad_pro").read_text())
        names = {c["name"] for c in project["net_settings"]["classes"]}
        self.assertIn("Power", names)


if __name__ == "__main__":
    unittest.main()
