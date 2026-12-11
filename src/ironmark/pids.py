"""Standard OBD-II parameter IDs (SAE J1979 mode 01/02) that matter for check-engine diagnosis."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

Decoder = Callable[[Sequence[int]], float]


@dataclass(frozen=True)
class Pid:
    """One OBD-II parameter: where to find it and how to turn its bytes into a value."""

    pid: int
    key: str  #: stable machine name, used as the CSV column
    name: str
    unit: str
    size: int  #: number of data bytes the decoder needs
    decode: Decoder

    def __call__(self, data: Sequence[int]) -> float | None:
        if len(data) < self.size:
            return None
        return float(self.decode(data[: self.size]))


def _u16(a: Sequence[int]) -> int:
    return a[0] * 256 + a[1]


def _pct(a: Sequence[int]) -> float:
    return a[0] * 100 / 255


def _trim(a: Sequence[int]) -> float:
    return a[0] / 1.28 - 100


def _temp(a: Sequence[int]) -> float:
    return a[0] - 40


def _o2_volts(a: Sequence[int]) -> float:
    return a[0] / 200


def _lambda(a: Sequence[int]) -> float:
    return _u16(a) * 2 / 65536


def _cat_temp(a: Sequence[int]) -> float:
    return _u16(a) / 10 - 40


_ALL = (
    Pid(0x04, "load_pct", "Engine load", "%", 1, _pct),
    Pid(0x05, "coolant_c", "Coolant temp", "°C", 1, _temp),
    Pid(0x06, "stft_b1_pct", "Short-term fuel trim, bank 1", "%", 1, _trim),
    Pid(0x07, "ltft_b1_pct", "Long-term fuel trim, bank 1", "%", 1, _trim),
    Pid(0x08, "stft_b2_pct", "Short-term fuel trim, bank 2", "%", 1, _trim),
    Pid(0x09, "ltft_b2_pct", "Long-term fuel trim, bank 2", "%", 1, _trim),
    Pid(0x0B, "map_kpa", "Intake manifold pressure", "kPa", 1, lambda a: a[0]),
    Pid(0x0C, "rpm", "Engine speed", "rpm", 2, lambda a: _u16(a) / 4),
    Pid(0x0D, "speed_kmh", "Vehicle speed", "km/h", 1, lambda a: a[0]),
    Pid(0x0E, "timing_deg", "Timing advance", "°", 1, lambda a: a[0] / 2 - 64),
    Pid(0x0F, "iat_c", "Intake air temp", "°C", 1, _temp),
    Pid(0x10, "maf_gs", "Mass air flow", "g/s", 2, lambda a: _u16(a) / 100),
    Pid(0x11, "throttle_pct", "Throttle position", "%", 1, _pct),
    Pid(0x14, "o2_b1s1_v", "O2 bank 1 sensor 1", "V", 2, _o2_volts),
    Pid(0x15, "o2_b1s2_v", "O2 bank 1 sensor 2 (rear)", "V", 2, _o2_volts),
    Pid(0x18, "o2_b2s1_v", "O2 bank 2 sensor 1", "V", 2, _o2_volts),
    Pid(0x19, "o2_b2s2_v", "O2 bank 2 sensor 2 (rear)", "V", 2, _o2_volts),
    Pid(0x1F, "runtime_s", "Run time since start", "s", 2, _u16),
    Pid(0x21, "dist_mil_km", "Distance with light on", "km", 2, _u16),
    Pid(0x2F, "fuel_pct", "Fuel level", "%", 1, _pct),
    Pid(0x30, "warmups", "Warm-ups since codes cleared", "", 1, lambda a: a[0]),
    Pid(0x31, "dist_cleared_km", "Distance since codes cleared", "km", 2, _u16),
    Pid(0x33, "baro_kpa", "Barometric pressure", "kPa", 1, lambda a: a[0]),
    Pid(0x34, "lambda_b1s1", "Lambda bank 1 sensor 1 (wideband)", "λ", 4, _lambda),
    Pid(0x38, "lambda_b2s1", "Lambda bank 2 sensor 1 (wideband)", "λ", 4, _lambda),
    Pid(0x3C, "cat_temp_b1s1_c", "Catalyst temp, bank 1", "°C", 2, _cat_temp),
    Pid(0x3D, "cat_temp_b2s1_c", "Catalyst temp, bank 2", "°C", 2, _cat_temp),
    Pid(0x42, "module_v", "Control module voltage", "V", 2, lambda a: _u16(a) / 1000),
    Pid(0x44, "cmd_lambda", "Commanded lambda", "λ", 2, _lambda),
    Pid(0x46, "ambient_c", "Ambient air temp", "°C", 1, _temp),
)

#: Every known PID by number.
PIDS: dict[int, Pid] = {p.pid: p for p in _ALL}

#: Logged on a drive: front and rear O2 per bank are what diagnose catalyst codes.
LIVE: tuple[int, ...] = (
    0x0D, 0x0C, 0x05, 0x04, 0x06, 0x07, 0x08, 0x09,
    0x34, 0x14, 0x15, 0x38, 0x18, 0x19, 0x3C, 0x3D, 0x42,
)  # fmt: skip

#: Read from the freeze frame stored with the code.
FREEZE: tuple[int, ...] = (0x0D, 0x0C, 0x05, 0x04, 0x11, 0x0B, 0x10, 0x0F, 0x06, 0x07, 0x08, 0x09)

#: Shown as "current readings" after a scan.
SNAPSHOT: tuple[int, ...] = (
    0x21, 0x31, 0x30, 0x1F, 0x05, 0x0F, 0x46, 0x42, 0x33, 0x2F, 0x06, 0x07, 0x08, 0x09,
)  # fmt: skip
