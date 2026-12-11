"""Vehicle information (OBD-II mode 09): VIN, software IDs, ECU names, in-use ratios.

On CAN each reply is ``49 <infotype> <count>`` followed by the data items.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

VIN, CALIBRATION_IDS, CVNS, IN_USE_SPARK, ECU_NAME, IN_USE_DIESEL = (
    0x02,
    0x04,
    0x06,
    0x08,
    0x0A,
    0x0B,
)

#: Counter pairs (completions, conditions met) in a spark-ignition in-use reply, after the
#: two general counters (OBD monitoring conditions, ignition cycles).
_SPARK_RATIOS = (
    "Catalyst, bank 1",
    "Catalyst, bank 2",
    "O2 sensor, bank 1",
    "O2 sensor, bank 2",
    "EGR / VVT",
    "Secondary air",
    "Evap system",
    "Rear O2 sensor, bank 1",
    "Rear O2 sensor, bank 2",
)
_DIESEL_RATIOS = (
    "NMHC catalyst",
    "NOx catalyst",
    "NOx adsorber",
    "Particulate filter",
    "Exhaust gas sensor",
    "EGR / VVT",
    "Boost pressure",
    "Fuel system",
)


def _ascii(data: Sequence[int]) -> str:
    return bytes(b for b in data if 32 <= b < 127).decode("ascii").strip()


def _items(payload: Sequence[int], infotype: int) -> list[int] | None:
    """The data after ``49 <infotype> <count>``, or ``None`` for another reply."""
    if len(payload) < 3 or payload[0] != 0x49 or payload[1] != infotype:
        return None
    return list(payload[3:])


def decode_vin(payload: Sequence[int]) -> str | None:
    data = _items(payload, VIN)
    if data is None:
        return None
    return _ascii(data)[-17:] or None


def decode_calibration_ids(payload: Sequence[int]) -> list[str]:
    """Software calibration IDs: which software version each part of the ECU runs."""
    data = _items(payload, CALIBRATION_IDS) or []
    ids = [_ascii(data[i : i + 16]) for i in range(0, len(data) - 15, 16)]
    return [i for i in ids if i]


def decode_cvns(payload: Sequence[int]) -> list[str]:
    """Calibration verification numbers: checksums of the installed software."""
    data = _items(payload, CVNS) or []
    return [bytes(data[i : i + 4]).hex().upper() for i in range(0, len(data) - 3, 4)]


def decode_ecu_name(payload: Sequence[int]) -> str | None:
    data = _items(payload, ECU_NAME)
    if data is None:
        return None
    # 20 bytes: a 4-character acronym, a separator, then a description.
    text = bytes(b if 32 <= b < 127 else 0x20 for b in data[:20]).decode("ascii")
    acronym, rest = text[:4].strip(), text[5:].strip()
    return f"{acronym} ({rest})" if acronym and rest else (acronym or rest or None)


@dataclass(frozen=True)
class InUseRatio:
    """How often a monitor actually ran (completions) versus could have (conditions)."""

    monitor: str
    completions: int
    conditions: int

    @property
    def ratio(self) -> float | None:
        return self.completions / self.conditions if self.conditions else None

    def as_dict(self) -> dict[str, Any]:
        ratio = self.ratio
        return {
            "monitor": self.monitor,
            "completions": self.completions,
            "conditions": self.conditions,
            "ratio": None if ratio is None else round(ratio, 4),
        }


@dataclass(frozen=True)
class InUsePerformance:
    obd_conditions: int  #: drives that met the general monitoring conditions
    ignition_cycles: int
    ratios: tuple[InUseRatio, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "obd_conditions": self.obd_conditions,
            "ignition_cycles": self.ignition_cycles,
            "ratios": [r.as_dict() for r in self.ratios],
        }


def decode_in_use(payload: Sequence[int]) -> InUsePerformance | None:
    """In-use performance tracking (infotype 0x08 spark, 0x0B diesel)."""
    for infotype, names in ((IN_USE_SPARK, _SPARK_RATIOS), (IN_USE_DIESEL, _DIESEL_RATIOS)):
        data = _items(payload, infotype)
        if data is None:
            continue
        counters = [data[i] << 8 | data[i + 1] for i in range(0, len(data) - 1, 2)]
        if len(counters) < 2:
            return None
        pairs = counters[2:]
        ratios = tuple(
            InUseRatio(name, pairs[2 * i], pairs[2 * i + 1])
            for i, name in enumerate(names)
            if 2 * i + 1 < len(pairs)
        )
        return InUsePerformance(counters[0], counters[1], ratios)
    return None
