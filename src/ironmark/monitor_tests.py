"""On-board monitor test results (OBD-II mode 06, CAN format).

Each emissions monitor (catalyst, O2 sensors, EGR, evap, misfire...) runs one or more
tests while you drive and stores the measured value with the limits it must stay
within. Reading them shows *how close* a part is to failing, long before a code sets.

A CAN mode 06 reply is ``46`` followed by 9-byte records::

    MID  TID  UASID  value(2)  min(2)  max(2)

MID names the monitor, TID the test within it, and UASID (unit and scaling ID,
SAE J1979 appendix E) how to turn the raw 16-bit numbers into real units.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any


def _banked(base: int, what: str, banks: int = 4) -> dict[int, str]:
    return {base + i: f"{what}, bank {i + 1}" for i in range(banks)}


def _o2(base: int, what: str) -> dict[int, str]:
    return {base + i: f"{what}, bank {i // 4 + 1} sensor {i % 4 + 1}" for i in range(16)}


#: Monitor IDs (MID).
MONITORS: dict[int, str] = {
    **_o2(0x01, "O2 sensor"),
    **_banked(0x21, "Catalyst"),
    **_banked(0x31, "EGR"),
    **_banked(0x35, "Variable valve timing"),
    0x39: "Evap system, cap off / 0.150 in leak",
    0x3A: "Evap system, 0.090 in leak",
    0x3B: "Evap system, 0.040 in leak",
    0x3C: "Evap system, 0.020 in leak",
    0x3D: "Evap purge flow",
    **_o2(0x41, "O2 sensor heater"),
    **_banked(0x61, "Heated catalyst"),
    **{0x71 + i: f"Secondary air {i + 1}" for i in range(4)},
    **_banked(0x81, "Fuel system"),
    **_banked(0x85, "Boost pressure control", 2),
    **_banked(0x90, "NOx adsorber", 2),
    **_banked(0x98, "NOx catalyst", 2),
    0xA1: "Misfire, general",
    **{0xA2 + i: f"Misfire, cylinder {i + 1}" for i in range(12)},
    **_banked(0xB0, "Particulate filter", 2),
}

#: Standardized test IDs. 0x80 and above are manufacturer-defined.
TESTS: dict[int, str] = {
    0x01: "Rich-to-lean threshold voltage",
    0x02: "Lean-to-rich threshold voltage",
    0x03: "Low voltage for switch-time calculation",
    0x04: "High voltage for switch-time calculation",
    0x05: "Rich-to-lean switch time",
    0x06: "Lean-to-rich switch time",
    0x07: "Minimum sensor voltage",
    0x08: "Maximum sensor voltage",
    0x09: "Time between transitions",
    0x0A: "Sensor period",
    0x0B: "Misfire count, average of last 10 drives",
    0x0C: "Misfire count, last or current drive",
}

#: Unit and scaling IDs: (scale, offset, unit). IDs 0x80+ are signed.
UNITS: dict[int, tuple[float, float, str]] = {
    0x01: (1, 0, ""),
    0x02: (0.1, 0, ""),
    0x03: (0.01, 0, ""),
    0x04: (0.001, 0, ""),
    0x05: (0.0000305, 0, ""),
    0x06: (0.000305, 0, ""),
    0x07: (0.25, 0, "rpm"),
    0x08: (0.01, 0, "km/h"),
    0x09: (1, 0, "km/h"),
    0x0A: (0.122, 0, "mV"),
    0x0B: (0.001, 0, "V"),
    0x0C: (0.01, 0, "V"),
    0x0D: (0.00390625, 0, "mA"),
    0x0E: (0.001, 0, "A"),
    0x0F: (0.01, 0, "A"),
    0x10: (1, 0, "ms"),
    0x11: (100, 0, "ms"),
    0x12: (1, 0, "s"),
    0x13: (1, 0, "mΩ"),
    0x14: (1, 0, "Ω"),
    0x15: (1, 0, "kΩ"),
    0x16: (0.1, -40, "°C"),
    0x17: (0.01, 0, "kPa"),
    0x18: (0.0117, 0, "kPa"),
    0x19: (0.079, 0, "kPa"),
    0x1A: (1, 0, "kPa"),
    0x1B: (10, 0, "kPa"),
    0x1C: (0.01, 0, "°"),
    0x1D: (0.5, 0, "°"),
    0x1E: (0.0000305, 0, "λ"),
    0x1F: (0.05, 0, "A/F"),
    0x20: (0.0039062, 0, "ratio"),
    0x21: (1, 0, "mHz"),
    0x22: (1, 0, "Hz"),
    0x23: (1, 0, "kHz"),
    0x24: (1, 0, "counts"),
    0x25: (1, 0, "km"),
    0x26: (0.1, 0, "mV/ms"),
    0x27: (0.01, 0, "g/s"),
    0x28: (1, 0, "g/s"),
    0x29: (0.25, 0, "Pa/s"),
    0x2A: (0.001, 0, "kg/h"),
    0x2B: (1, 0, "switches"),
    0x2C: (0.01, 0, "g/cyl"),
    0x2D: (0.01, 0, "mg/stroke"),
    0x2E: (1, 0, "true/false"),
    0x2F: (0.01, 0, "%"),
    0x30: (0.001526, 0, "%"),
    0x31: (0.001, 0, "L"),
    0x32: (0.0000305, 0, "in"),
    0x33: (0.00024414, 0, "ratio"),
    0x34: (1, 0, "min"),
    0x35: (10, 0, "ms"),
    0x36: (0.01, 0, "g"),
    0x37: (0.1, 0, "g"),
    0x38: (1, 0, "g"),
    0x39: (0.01, -327.68, "%"),
    0x3A: (0.001, 0, "g"),
    0x3B: (0.0001, 0, "g"),
    0x3C: (0.1, 0, "µs"),
    0x3D: (0.01, 0, "mA"),
    0x3E: (0.00006103516, 0, "mm²"),
    0x3F: (0.01, 0, "L"),
    0x40: (1, 0, "ppm"),
    0x41: (0.01, 0, "µA"),
    0x81: (1, 0, ""),
    0x82: (0.1, 0, ""),
    0x83: (0.01, 0, ""),
    0x84: (0.001, 0, ""),
    0x85: (0.0000305, 0, ""),
    0x86: (0.000305, 0, ""),
    0x8A: (0.122, 0, "mV"),
    0x8B: (0.001, 0, "V"),
    0x8C: (0.01, 0, "V"),
    0x8D: (0.00390625, 0, "mA"),
    0x8E: (0.001, 0, "A"),
    0x90: (1, 0, "ms"),
    0x96: (0.1, 0, "°C"),
    0x99: (0.1, 0, "kPa"),
    0x9C: (0.01, 0, "°"),
    0x9D: (0.5, 0, "°"),
    0xA8: (1, 0, "g/s"),
    0xA9: (0.25, 0, "Pa/s"),
    0xAD: (0.01, 0, "mg/stroke"),
    0xAE: (0.1, 0, "mg/stroke"),
    0xAF: (0.01, 0, "%"),
    0xB0: (0.003052, 0, "%"),
    0xB1: (2, 0, "mV/s"),
    0xFC: (0.01, 0, "kPa"),
    0xFD: (0.001, 0, "kPa"),
    0xFE: (0.25, 0, "Pa"),
}


def monitor_name(mid: int) -> str:
    return MONITORS.get(mid, f"Monitor 0x{mid:02X}")


def describe_test(tid: int) -> str:
    if tid in TESTS:
        return TESTS[tid]
    return f"Manufacturer test 0x{tid:02X}"


@dataclass(frozen=True)
class TestResult:
    """One monitor test: the measured value and the limits it must stay within."""

    __test__ = False  # not a pytest test class

    mid: int
    tid: int
    uasid: int
    value: float
    minimum: float
    maximum: float
    unit: str
    raw_min: int = 0
    raw_max: int = 0xFFFF

    @property
    def monitor(self) -> str:
        return monitor_name(self.mid)

    @property
    def test(self) -> str:
        return describe_test(self.tid)

    @property
    def passed(self) -> bool:
        return self.minimum <= self.value <= self.maximum

    @property
    def bound(self) -> str:
        """Which limits are real: ``"max"``, ``"min"``, ``"range"``, or ``"none"``.

        Most tests have one real limit and leave the other at the end of the scale.
        """
        floor = self.raw_min in (0, 0x8000)
        ceiling = self.raw_max in (0xFFFF, 0x7FFF)
        if floor and ceiling:
            return "none"
        return "max" if floor else "min" if ceiling else "range"

    @property
    def limit_used(self) -> float | None:
        """How close the value is to failing: 0 is far away, 1 is at (or past) the limit."""
        if not self.passed:
            return 1.0
        if self.bound == "max":
            span = self.maximum - self.minimum
            return (self.value - self.minimum) / span if span > 0 else None
        if self.bound == "min":
            if self.minimum <= 0 or self.value <= 0:
                return None
            return self.minimum / self.value
        half = (self.maximum - self.minimum) / 2
        if self.bound == "none" or half <= 0:
            return None
        return 1 - min(self.value - self.minimum, self.maximum - self.value) / half

    def as_dict(self) -> dict[str, Any]:
        return {
            "mid": f"0x{self.mid:02X}",
            "monitor": self.monitor,
            "tid": f"0x{self.tid:02X}",
            "test": self.test,
            "value": round(self.value, 6),
            "min": round(self.minimum, 6),
            "max": round(self.maximum, 6),
            "unit": self.unit,
            "passed": self.passed,
            "limit_used": None if self.limit_used is None else round(self.limit_used, 4),
            "uasid": self.uasid,
            "raw_min": self.raw_min,
            "raw_max": self.raw_max,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> TestResult:
        """Rebuild a result from :meth:`as_dict` output (for example, a saved snapshot)."""
        return cls(
            int(d["mid"], 16),
            int(d["tid"], 16),
            int(d.get("uasid", 0)),
            float(d["value"]),
            float(d["min"]),
            float(d["max"]),
            str(d.get("unit", "")),
            int(d.get("raw_min", 0)),
            int(d.get("raw_max", 0xFFFF)),
        )


def _scaled(raw: int, uasid: int) -> tuple[float, str]:
    if uasid >= 0x80 and raw >= 0x8000:
        raw -= 0x10000
    scale, offset, unit = UNITS.get(uasid, (1, 0, ""))
    return raw * scale + offset, unit


def decode_results(payload: Sequence[int]) -> list[TestResult]:
    """Decode a CAN mode 06 reply (starting at the ``0x46`` service byte)."""
    if not payload or payload[0] != 0x46:
        return []
    results = []
    body = payload[1:]
    for i in range(0, len(body) - 8, 9):
        mid, tid, uasid = body[i], body[i + 1], body[i + 2]
        if tid == 0x00:  # a "supported MIDs" bitmap, not a test
            continue
        numbers = [body[i + 3 + 2 * k] << 8 | body[i + 4 + 2 * k] for k in range(3)]
        value, unit = _scaled(numbers[0], uasid)
        low, _ = _scaled(numbers[1], uasid)
        high, _ = _scaled(numbers[2], uasid)
        results.append(TestResult(mid, tid, uasid, value, low, high, unit, numbers[1], numbers[2]))
    return results
