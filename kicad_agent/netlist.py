"""Netlist intermediate representation shared by schematic and PCB writers."""

from __future__ import annotations

from dataclasses import dataclass, field

from .parts import ResolvedPart


@dataclass
class ComponentInstance:
    ref: str
    part: ResolvedPart
    value: str
    block: str
    pin_nets: dict = field(default_factory=dict)   # pin number -> net name
    value_status: str = "datasheet_confirmed"       # or needs_confirmation
    dnp: bool = False
    notes: str = ""

    @property
    def lib_id(self) -> str:
        return self.part.lib_id


@dataclass
class Netlist:
    components: list = field(default_factory=list)
    nets: dict = field(default_factory=dict)        # net name -> [(ref, pin)]
    power_nets: set = field(default_factory=set)
    net_classes: dict = field(default_factory=dict) # class name -> {nets, width, clearance, via}
    notes: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    blocks: list = field(default_factory=list)

    def add(self, comp: ComponentInstance) -> ComponentInstance:
        self.components.append(comp)
        for pin, net in comp.pin_nets.items():
            self.connect(net, comp.ref, str(pin))
        return comp

    def connect(self, net: str, ref: str, pin: str) -> None:
        self.nets.setdefault(net, [])
        if (ref, pin) not in self.nets[net]:
            self.nets[net].append((ref, pin))
        comp = self.by_ref(ref)
        if comp is not None:
            comp.pin_nets[str(pin)] = net

    def by_ref(self, ref: str):
        for comp in self.components:
            if comp.ref == ref:
                return comp
        return None

    def lint(self) -> list[dict]:
        findings = []
        for net, pins in self.nets.items():
            if len(pins) < 2 and net not in ("NC",) and not net.startswith("unconnected"):
                findings.append({"severity": "warning", "check": "single_pin_net",
                                 "message": f"net {net} has only one connection: {pins}"})
        for comp in self.components:
            symbol_pins = {p.number for p in comp.part.symbol.pins}
            for pin in comp.pin_nets:
                if pin not in symbol_pins:
                    findings.append({"severity": "error", "check": "unknown_pin",
                                     "message": f"{comp.ref} ({comp.lib_id}) has no pin {pin}"})
        return findings


class RefAllocator:
    def __init__(self):
        self.counters: dict[str, int] = {}

    def next(self, prefix: str) -> str:
        self.counters[prefix] = self.counters.get(prefix, 0) + 1
        return f"{prefix}{self.counters[prefix]}"
