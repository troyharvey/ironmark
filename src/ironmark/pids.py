"""Every standard OBD-II parameter (SAE J1979 mode 01, also used by mode 02 freeze frames).

A :class:`Pid` knows how many data bytes it needs and turns them into one or more
named :class:`Field` values. Enumerated parameters (fuel system status, fuel type,
OBD standard) also get a readable ``describe`` text. Bitmap PIDs (0x00, 0x20, ...)
and the readiness-monitor PIDs (0x01, 0x41) are handled by :mod:`ironmark.obd`.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

Decoder = Callable[[Sequence[int]], "float | None"]
Describer = Callable[[Sequence[int]], "str | None"]


@dataclass(frozen=True)
class Field:
    """One named value inside a PID's reply."""

    key: str  #: stable machine name (CSV column, JSON key)
    name: str
    unit: str
    decode: Decoder


@dataclass(frozen=True)
class Pid:
    """One OBD-II parameter: how many bytes it needs and how to decode them."""

    pid: int
    size: int  #: data bytes required for the first field
    fields: tuple[Field, ...]
    describe: Describer | None = None  #: readable text for enumerated values

    @property
    def key(self) -> str:
        return self.fields[0].key

    @property
    def name(self) -> str:
        return self.fields[0].name

    @property
    def unit(self) -> str:
        return self.fields[0].unit

    def __call__(self, data: Sequence[int]) -> float | None:
        """The first (main) value, or ``None`` if the reply is too short."""
        if len(data) < self.size:
            return None
        value = self.fields[0].decode(data)
        return None if value is None else float(value)

    def read(self, data: Sequence[int]) -> Reading | None:
        """Every field this reply carries, or ``None`` if it is too short."""
        if len(data) < self.size:
            return None
        values = {}
        for f in self.fields:
            value = f.decode(data)
            if value is not None:
                values[f.key] = float(value)
        text = self.describe(data) if self.describe else None
        return Reading(self, values, text, tuple(data))


@dataclass(frozen=True)
class Reading:
    """A decoded reply to one PID."""

    pid: Pid
    values: dict[str, float]
    text: str | None = None
    raw: tuple[int, ...] = ()

    @property
    def value(self) -> float | None:
        return self.values.get(self.pid.key)

    def rows(self) -> list[tuple[str, str]]:
        """``(label, formatted value)`` pairs for display."""
        if self.text is not None:
            return [(self.pid.name, self.text)]
        return [
            (f.name, format_value(self.values[f.key], f.unit))
            for f in self.pid.fields
            if f.key in self.values
        ]

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"pid": f"0x{self.pid.pid:02X}", "name": self.pid.name}
        out["values"] = {
            f.key: {"value": round(self.values[f.key], 6), "unit": f.unit}
            for f in self.pid.fields
            if f.key in self.values
        }
        if self.text is not None:
            out["text"] = self.text
        return out


def format_value(value: float, unit: str) -> str:
    if unit == "λ":
        text = f"{value:.3f}"
    elif value == int(value) or abs(value) >= 100:
        text = f"{value:.0f}"
    else:
        text = f"{value:.2f}"
    return f"{text} {unit}".rstrip()


# --- decoder building blocks -------------------------------------------------------------


def _unsigned(i: int, n: int, scale: float, offset: float) -> Decoder:
    def decode(d: Sequence[int]) -> float | None:
        if len(d) < i + n:
            return None
        return int.from_bytes(bytes(d[i : i + n]), "big") * scale + offset

    return decode


def u8(i: int = 0, scale: float = 1.0, offset: float = 0.0) -> Decoder:
    return _unsigned(i, 1, scale, offset)


def u16(i: int = 0, scale: float = 1.0, offset: float = 0.0) -> Decoder:
    return _unsigned(i, 2, scale, offset)


def u32(i: int = 0, scale: float = 1.0, offset: float = 0.0) -> Decoder:
    return _unsigned(i, 4, scale, offset)


def s16(i: int = 0, scale: float = 1.0) -> Decoder:
    def decode(d: Sequence[int]) -> float | None:
        if len(d) < i + 2:
            return None
        return int.from_bytes(bytes(d[i : i + 2]), "big", signed=True) * scale

    return decode


PCT = 100 / 255
TRIM = 100 / 128
LAMBDA = 2 / 65536


def _o2_trim(d: Sequence[int]) -> float | None:
    if len(d) < 2 or d[1] == 0xFF:  # 0xFF: sensor not used for trim
        return None
    return d[1] * TRIM - 100


# --- enumerations ------------------------------------------------------------------------

FUEL_SYSTEM = {
    0x01: "open loop, engine not yet warm",
    0x02: "closed loop",
    0x04: "open loop, load or deceleration",
    0x08: "open loop, system fault",
    0x10: "closed loop, sensor fault",
}

SECONDARY_AIR = {
    0x01: "upstream",
    0x02: "downstream of converter",
    0x04: "from outside air or off",
    0x08: "pump on for diagnosis",
}

OBD_STANDARD = {
    1: "OBD-II (CARB)",
    2: "OBD (EPA)",
    3: "OBD and OBD-II",
    4: "OBD-I",
    5: "Not OBD compliant",
    6: "EOBD (Europe)",
    7: "EOBD and OBD-II",
    8: "EOBD and OBD",
    9: "EOBD, OBD and OBD-II",
    10: "JOBD (Japan)",
    11: "JOBD and OBD-II",
    12: "JOBD and EOBD",
    13: "JOBD, EOBD and OBD-II",
    17: "Engine Manufacturer Diagnostics (EMD)",
    18: "EMD+",
    19: "Heavy-duty OBD (child/partial)",
    20: "Heavy-duty OBD",
    21: "World-wide harmonized OBD",
    23: "Heavy-duty EOBD stage I without NOx control",
    24: "Heavy-duty EOBD stage I with NOx control",
    25: "Heavy-duty EOBD stage II without NOx control",
    26: "Heavy-duty EOBD stage II with NOx control",
    28: "Brazil OBD phase 1",
    29: "Brazil OBD phase 2",
    30: "Korean OBD",
    31: "India OBD I",
    32: "India OBD II",
    33: "Heavy-duty EOBD stage VI",
}

FUEL_TYPE = {
    0: "Not available",
    1: "Gasoline",
    2: "Methanol",
    3: "Ethanol",
    4: "Diesel",
    5: "LPG",
    6: "CNG",
    7: "Propane",
    8: "Electric",
    9: "Bifuel, gasoline",
    10: "Bifuel, methanol",
    11: "Bifuel, ethanol",
    12: "Bifuel, LPG",
    13: "Bifuel, CNG",
    14: "Bifuel, propane",
    15: "Bifuel, electricity",
    16: "Bifuel, electric and combustion",
    17: "Hybrid, gasoline",
    18: "Hybrid, ethanol",
    19: "Hybrid, diesel",
    20: "Hybrid, electric",
    21: "Hybrid, electric and combustion",
    22: "Hybrid, regenerative",
    23: "Bifuel, diesel",
}

#: Oxygen sensor positions in PID 0x13 order (two banks of up to four sensors).
SENSORS = ("b1s1", "b1s2", "b1s3", "b1s4", "b2s1", "b2s2", "b2s3", "b2s4")


def _position(code: str) -> str:
    return f"bank {code[1]} sensor {code[3]}"


def _fuel_system(d: Sequence[int]) -> str:
    parts = [f"bank 1: {FUEL_SYSTEM.get(d[0], 'not reported')}"]
    if len(d) > 1 and d[1]:
        parts.append(f"bank 2: {FUEL_SYSTEM.get(d[1], f'0x{d[1]:02X}')}")
    return "; ".join(parts)


def _lookup(table: dict[int, str]) -> Describer:
    return lambda d: table.get(d[0], f"unknown (0x{d[0]:02X})")


def _sensors_present(names: Sequence[str]) -> Describer:
    def describe(d: Sequence[int]) -> str:
        found = [names[i].upper() for i in range(8) if d[0] & (1 << i)]
        return ", ".join(found) or "none"

    return describe


_SENSORS_4_BANKS = ("b1s1", "b1s2", "b2s1", "b2s2", "b3s1", "b3s2", "b4s1", "b4s2")


# --- the table ---------------------------------------------------------------------------


def _p(
    pid: int,
    size: int,
    key: str,
    name: str,
    unit: str,
    decode: Decoder,
    *extra: Field,
    describe: Describer | None = None,
) -> Pid:
    return Pid(pid, size, (Field(key, name, unit, decode), *extra), describe)


def _table() -> list[Pid]:
    t = [
        _p(0x03, 1, "fuel_system", "Fuel system status", "", u8(), describe=_fuel_system),
        _p(0x04, 1, "load_pct", "Engine load", "%", u8(scale=PCT)),
        _p(0x05, 1, "coolant_c", "Coolant temp", "°C", u8(offset=-40)),
        _p(0x06, 1, "stft_b1_pct", "Short-term fuel trim, bank 1", "%", u8(0, TRIM, -100)),
        _p(0x07, 1, "ltft_b1_pct", "Long-term fuel trim, bank 1", "%", u8(0, TRIM, -100)),
        _p(0x08, 1, "stft_b2_pct", "Short-term fuel trim, bank 2", "%", u8(0, TRIM, -100)),
        _p(0x09, 1, "ltft_b2_pct", "Long-term fuel trim, bank 2", "%", u8(0, TRIM, -100)),
        _p(0x0A, 1, "fuel_pressure_kpa", "Fuel pressure (gauge)", "kPa", u8(scale=3)),
        _p(0x0B, 1, "map_kpa", "Intake manifold pressure", "kPa", u8()),
        _p(0x0C, 2, "rpm", "Engine speed", "rpm", u16(scale=0.25)),
        _p(0x0D, 1, "speed_kmh", "Vehicle speed", "km/h", u8()),
        _p(0x0E, 1, "timing_deg", "Timing advance", "°", u8(0, 0.5, -64)),
        _p(0x0F, 1, "iat_c", "Intake air temp", "°C", u8(offset=-40)),
        _p(0x10, 2, "maf_gs", "Mass air flow", "g/s", u16(scale=0.01)),
        _p(0x11, 1, "throttle_pct", "Throttle position", "%", u8(scale=PCT)),
        _p(
            0x12,
            1,
            "secondary_air",
            "Secondary air status",
            "",
            u8(),
            describe=_lookup(SECONDARY_AIR),
        ),
        _p(
            0x13,
            1,
            "o2_present",
            "O2 sensors present",
            "",
            u8(),
            describe=_sensors_present(SENSORS),
        ),
    ]
    for i, pos in enumerate(SENSORS):
        label = _position(pos)
        rear = " (rear)" if pos.endswith("s2") else ""
        t.append(
            _p(
                0x14 + i,
                1,
                f"o2_{pos}_v",
                f"O2 {label}{rear}",
                "V",
                u8(scale=1 / 200),
                Field(f"o2_{pos}_trim_pct", f"O2 {label} fuel trim", "%", _o2_trim),
            )
        )
    t += [
        _p(0x1C, 1, "obd_standard", "OBD standard", "", u8(), describe=_lookup(OBD_STANDARD)),
        _p(
            0x1D,
            1,
            "o2_present_4banks",
            "O2 sensors present (4 banks)",
            "",
            u8(),
            describe=_sensors_present(_SENSORS_4_BANKS),
        ),
        _p(
            0x1E,
            1,
            "pto_active",
            "Power take-off",
            "",
            lambda d: d[0] & 1,
            describe=lambda d: "active" if d[0] & 1 else "off",
        ),
        _p(0x1F, 2, "runtime_s", "Run time since start", "s", u16()),
        _p(0x21, 2, "dist_mil_km", "Distance with light on", "km", u16()),
        _p(0x22, 2, "fuel_rail_kpa", "Fuel rail pressure (vs. manifold)", "kPa", u16(0, 0.079)),
        _p(0x23, 2, "fuel_rail_gauge_kpa", "Fuel rail pressure (gauge)", "kPa", u16(0, 10)),
    ]
    for i, pos in enumerate(SENSORS):
        label = _position(pos)
        t.append(
            _p(
                0x24 + i,
                4,
                f"wb_lambda_{pos}",
                f"Lambda {label} (wideband)",
                "λ",
                u16(0, LAMBDA),
                Field(f"wb_volts_{pos}", f"Lambda sensor {label} voltage", "V", u16(2, 8 / 65536)),
            )
        )
    t += [
        _p(0x2C, 1, "egr_cmd_pct", "Commanded EGR", "%", u8(scale=PCT)),
        _p(0x2D, 1, "egr_error_pct", "EGR error", "%", u8(0, TRIM, -100)),
        _p(0x2E, 1, "evap_purge_pct", "Commanded evaporative purge", "%", u8(scale=PCT)),
        _p(0x2F, 1, "fuel_pct", "Fuel level", "%", u8(scale=PCT)),
        _p(0x30, 1, "warmups", "Warm-ups since codes cleared", "", u8()),
        _p(0x31, 2, "dist_cleared_km", "Distance since codes cleared", "km", u16()),
        _p(0x32, 2, "evap_pa", "Evap system vapor pressure", "Pa", s16(0, 0.25)),
        _p(0x33, 1, "baro_kpa", "Barometric pressure", "kPa", u8()),
    ]
    for i, pos in enumerate(SENSORS):
        label = _position(pos)
        t.append(
            _p(
                0x34 + i,
                4,
                f"lambda_{pos}",
                f"Lambda {label} (wideband)",
                "λ",
                u16(0, LAMBDA),
                Field(
                    f"lambda_{pos}_ma",
                    f"Lambda sensor {label} current",
                    "mA",
                    u16(2, 1 / 256, -128),
                ),
            )
        )
    for i, pos in enumerate(("b1s1", "b2s1", "b1s2", "b2s2")):
        t.append(
            _p(
                0x3C + i,
                2,
                f"cat_temp_{pos}_c",
                f"Catalyst temp, {_position(pos)}",
                "°C",
                u16(0, 0.1, -40),
            )
        )
    t += [
        _p(0x42, 2, "module_v", "Control module voltage", "V", u16(scale=0.001)),
        _p(0x43, 2, "abs_load_pct", "Absolute load", "%", u16(scale=PCT)),
        _p(0x44, 2, "cmd_lambda", "Commanded lambda", "λ", u16(scale=LAMBDA)),
        _p(0x45, 1, "rel_throttle_pct", "Relative throttle position", "%", u8(scale=PCT)),
        _p(0x46, 1, "ambient_c", "Ambient air temp", "°C", u8(offset=-40)),
        _p(0x47, 1, "throttle_b_pct", "Absolute throttle position B", "%", u8(scale=PCT)),
        _p(0x48, 1, "throttle_c_pct", "Absolute throttle position C", "%", u8(scale=PCT)),
        _p(0x49, 1, "pedal_d_pct", "Accelerator pedal position D", "%", u8(scale=PCT)),
        _p(0x4A, 1, "pedal_e_pct", "Accelerator pedal position E", "%", u8(scale=PCT)),
        _p(0x4B, 1, "pedal_f_pct", "Accelerator pedal position F", "%", u8(scale=PCT)),
        _p(0x4C, 1, "throttle_cmd_pct", "Commanded throttle actuator", "%", u8(scale=PCT)),
        _p(0x4D, 2, "time_mil_min", "Time run with light on", "min", u16()),
        _p(0x4E, 2, "time_cleared_min", "Time since codes cleared", "min", u16()),
        _p(
            0x4F,
            4,
            "max_lambda",
            "Maximum lambda (scaling)",
            "λ",
            u8(),
            Field("max_o2_v", "Maximum O2 sensor voltage (scaling)", "V", u8(1)),
            Field("max_o2_ma", "Maximum O2 sensor current (scaling)", "mA", u8(2)),
            Field("max_map_kpa", "Maximum manifold pressure (scaling)", "kPa", u8(3, 10)),
        ),
        _p(0x50, 1, "max_maf_gs", "Maximum mass air flow (scaling)", "g/s", u8(scale=10)),
        _p(0x51, 1, "fuel_type", "Fuel type", "", u8(), describe=_lookup(FUEL_TYPE)),
        _p(0x52, 1, "ethanol_pct", "Ethanol fuel", "%", u8(scale=PCT)),
        _p(0x53, 2, "evap_abs_kpa", "Absolute evap system vapor pressure", "kPa", u16(0, 1 / 200)),
        _p(
            0x54,
            2,
            "evap_pa_wide",
            "Evap system vapor pressure (wide range)",
            "Pa",
            u16(0, 1, -32767),
        ),
        _p(
            0x55,
            1,
            "stft_o2s2_b1_pct",
            "Short-term secondary O2 trim, bank 1",
            "%",
            u8(0, TRIM, -100),
            Field(
                "stft_o2s2_b3_pct", "Short-term secondary O2 trim, bank 3", "%", u8(1, TRIM, -100)
            ),
        ),
        _p(
            0x56,
            1,
            "ltft_o2s2_b1_pct",
            "Long-term secondary O2 trim, bank 1",
            "%",
            u8(0, TRIM, -100),
            Field(
                "ltft_o2s2_b3_pct", "Long-term secondary O2 trim, bank 3", "%", u8(1, TRIM, -100)
            ),
        ),
        _p(
            0x57,
            1,
            "stft_o2s2_b2_pct",
            "Short-term secondary O2 trim, bank 2",
            "%",
            u8(0, TRIM, -100),
            Field(
                "stft_o2s2_b4_pct", "Short-term secondary O2 trim, bank 4", "%", u8(1, TRIM, -100)
            ),
        ),
        _p(
            0x58,
            1,
            "ltft_o2s2_b2_pct",
            "Long-term secondary O2 trim, bank 2",
            "%",
            u8(0, TRIM, -100),
            Field(
                "ltft_o2s2_b4_pct", "Long-term secondary O2 trim, bank 4", "%", u8(1, TRIM, -100)
            ),
        ),
        _p(0x59, 2, "fuel_rail_abs_kpa", "Fuel rail absolute pressure", "kPa", u16(0, 10)),
        _p(0x5A, 1, "rel_pedal_pct", "Relative accelerator pedal position", "%", u8(scale=PCT)),
        _p(0x5B, 1, "hybrid_battery_pct", "Hybrid battery remaining", "%", u8(scale=PCT)),
        _p(0x5C, 1, "oil_c", "Engine oil temp", "°C", u8(offset=-40)),
        _p(0x5D, 2, "injection_timing_deg", "Fuel injection timing", "°", u16(0, 1 / 128, -210)),
        _p(0x5E, 2, "fuel_rate_lh", "Engine fuel rate", "L/h", u16(0, 0.05)),
        _p(0x61, 1, "torque_demand_pct", "Driver's demanded torque", "%", u8(offset=-125)),
        _p(0x62, 1, "torque_actual_pct", "Actual engine torque", "%", u8(offset=-125)),
        _p(0x63, 2, "torque_ref_nm", "Engine reference torque", "Nm", u16()),
        _p(
            0x64,
            5,
            "torque_idle_pct",
            "Engine torque at idle",
            "%",
            u8(0, 1, -125),
            *(
                Field(f"torque_point{n}_pct", f"Engine torque, point {n}", "%", u8(n, 1, -125))
                for n in range(1, 5)
            ),
        ),
        _p(
            0x66,
            3,
            "maf_a_gs",
            "Mass air flow sensor A",
            "g/s",
            u16(1, 1 / 32),
            Field("maf_b_gs", "Mass air flow sensor B", "g/s", u16(3, 1 / 32)),
        ),
        _p(
            0x67,
            2,
            "coolant_1_c",
            "Coolant temp, sensor 1",
            "°C",
            u8(1, 1, -40),
            Field("coolant_2_c", "Coolant temp, sensor 2", "°C", u8(2, 1, -40)),
        ),
        _p(
            0x68,
            2,
            "iat_1_c",
            "Intake air temp, sensor 1",
            "°C",
            u8(1, 1, -40),
            Field("iat_2_c", "Intake air temp, sensor 2", "°C", u8(2, 1, -40)),
        ),
        _p(0x8E, 1, "friction_torque_pct", "Engine friction torque", "%", u8(offset=-125)),
        _p(
            0xA4,
            4,
            "gear",
            "Transmission gear",
            "",
            lambda d: d[1] >> 4,
            Field("gear_ratio", "Transmission gear ratio", "", u16(2, 0.001)),
        ),
        _p(0xA6, 4, "odometer_km", "Odometer", "km", u32(scale=0.1)),
    ]
    return t


#: Every known PID by number.
PIDS: dict[int, Pid] = {p.pid: p for p in _table()}

#: PIDs by their stable key, for looking up ``"rpm"`` or ``"coolant_c"``.
BY_KEY: dict[str, Pid] = {p.key: p for p in PIDS.values()}

#: Bitmap PIDs that list which other PIDs an ECU supports.
BITMAPS: tuple[int, ...] = tuple(range(0x00, 0x100, 0x20))


def lookup(name: str | int) -> Pid:
    """Find a PID by number (``12``, ``"0x0C"``, ``"0C"``) or key (``"rpm"``)."""
    if isinstance(name, int):
        return PIDS[name]
    text = name.strip().lower()
    if text in BY_KEY:
        return BY_KEY[text]
    try:
        return PIDS[int(text, 16)]
    except (ValueError, KeyError):
        raise KeyError(f"unknown PID {name!r}") from None


#: Logged on a drive: front and rear O2 per bank are what diagnose catalyst codes.
LIVE: tuple[int, ...] = (
    0x0D, 0x0C, 0x05, 0x04, 0x06, 0x07, 0x08, 0x09,
    0x34, 0x14, 0x15, 0x38, 0x18, 0x19, 0x3C, 0x3D, 0x42,
)  # fmt: skip

#: Read from the freeze frame when the ECU doesn't list its own freeze-frame PIDs.
FREEZE: tuple[int, ...] = (0x0D, 0x0C, 0x05, 0x04, 0x11, 0x0B, 0x10, 0x0F, 0x06, 0x07, 0x08, 0x09)

#: Shown as "current readings" after a scan.
SNAPSHOT: tuple[int, ...] = (
    0x21, 0x31, 0x30, 0x1F, 0x05, 0x0F, 0x46, 0x42, 0x33, 0x2F, 0x06, 0x07, 0x08, 0x09,
)  # fmt: skip
