"""OBD-II services (SAE J1979) over any :class:`~ironmark.elm.Transport`.

Every method here is read-only except :meth:`Obd.clear_codes`.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from ironmark.elm import Transport
from ironmark.pids import PIDS
from ironmark.protocol import decode_dtc, is_engine, parse_response

#: Adapter setup: echo off, linefeeds off, spaces on, headers on, adaptive timing, auto protocol.
INIT_COMMANDS: tuple[str, ...] = ("ATE0", "ATL0", "ATS1", "ATH1", "ATAT1", "ATSP0")

STORED, PENDING, PERMANENT = 0x03, 0x07, 0x0A

_SPARK_MONITORS = (
    "Catalyst",
    "Heated catalyst",
    "Evaporative system",
    "Secondary air",
    "A/C refrigerant",
    "O2 sensor",
    "O2 sensor heater",
    "EGR / VVT",
)
_DIESEL_MONITORS = (
    "NMHC catalyst",
    "NOx / SCR",
    None,
    "Boost pressure",
    None,
    "Exhaust gas sensor",
    "Particulate filter",
    "EGR / VVT",
)


class VehicleNotRespondingError(RuntimeError):
    """The adapter is fine but no ECU answered (ignition off, or a non-CAN car)."""


@dataclass(frozen=True)
class Monitor:
    """One readiness monitor: an emissions self-test the ECU runs while driving."""

    name: str
    complete: bool


@dataclass(frozen=True)
class EcuStatus:
    header: str
    mil_on: bool
    stored_count: int
    monitors: tuple[Monitor, ...] = ()


@dataclass
class FreezeFrame:
    """Engine conditions saved at the moment a code was set."""

    trigger: str | None
    values: dict[int, float] = field(default_factory=dict)


def _monitors(b: int, c: int, d: int) -> tuple[Monitor, ...]:
    found = [
        Monitor(name, complete=not b & incomplete_bit)
        for name, available_bit, incomplete_bit in (
            ("Misfire", 0x01, 0x10),
            ("Fuel system", 0x02, 0x20),
            ("Comprehensive components", 0x04, 0x40),
        )
        if b & available_bit
    ]
    names = _DIESEL_MONITORS if b & 0x08 else _SPARK_MONITORS
    for bit, name in enumerate(names):
        if name and c & (1 << bit):
            found.append(Monitor(name, complete=not d & (1 << bit)))
    return tuple(found)


class Obd:
    """High-level OBD-II reads for one vehicle."""

    def __init__(self, transport: Transport) -> None:
        self.transport = transport

    def _query(self, command: str, timeout: float = 5.0) -> dict[str, list[int]]:
        return parse_response(self.transport.command(command, timeout=timeout))

    def initialize(self) -> str:
        """Reset the adapter, find the vehicle's protocol, and return its description."""
        self.transport.command("ATZ", timeout=3.0)
        for command in INIT_COMMANDS:
            self.transport.command(command)
        reply = self.transport.command("0100", timeout=15.0)
        if not parse_response(reply):
            raise VehicleNotRespondingError(" ".join(reply) or "no reply")
        return " ".join(self.transport.command("ATDP")).removeprefix("AUTO, ")

    def battery_voltage(self) -> float | None:
        """Voltage at the OBD port, measured by the adapter itself (works with ignition off)."""
        match = re.search(r"(\d+(?:\.\d+)?)\s*V", " ".join(self.transport.command("ATRV")))
        return float(match.group(1)) if match else None

    def vin(self) -> str | None:
        for payload in self._query("0902").values():
            if payload[:2] == [0x49, 0x02]:
                text = bytes(b for b in payload[3:] if 32 < b < 127).decode("ascii")
                return text[-17:] or None
        return None

    def status(self) -> list[EcuStatus]:
        """Check-engine light, stored-code count and readiness monitors per ECU."""
        result = []
        for header, p in self._query("0101").items():
            if p[:2] != [0x41, 0x01] or len(p) < 6:
                continue
            a, b, c, d = p[2:6]
            monitors = _monitors(b, c, d) if is_engine(header) else ()
            result.append(EcuStatus(header, bool(a & 0x80), a & 0x7F, monitors))
        return sorted(result, key=lambda s: not is_engine(s.header))

    def dtcs(self, mode: int) -> dict[str, list[str]]:
        """Trouble codes per ECU for ``STORED``, ``PENDING`` or ``PERMANENT``."""
        found: dict[str, list[str]] = {}
        for header, p in self._query(f"{mode:02X}", timeout=8.0).items():
            if not p or p[0] != 0x40 + mode:
                continue
            body = p[2:]  # on CAN the byte after the service id is the code count
            codes = [decode_dtc(body[i], body[i + 1]) for i in range(0, len(body) - 1, 2)]
            found[header] = [c for c in codes if c != "P0000"]
        return found

    def supported_pids(self) -> set[int]:
        """Mode 01 PIDs the engine ECU supports, from its 0x00/0x20/0x40 bitmaps."""
        supported: set[int] = set()
        for base in (0x00, 0x20, 0x40, 0x60):
            for header, p in self._query(f"01{base:02X}").items():
                if not is_engine(header) or p[:2] != [0x41, base] or len(p) < 6:
                    continue
                bits = int.from_bytes(bytes(p[2:6]), "big")
                supported.update(base + i + 1 for i in range(32) if bits & (1 << (31 - i)))
            if base + 0x20 not in supported:
                break
        return supported

    def read_pid(self, pid: int, *, mode: int = 1, frame: int | None = None) -> float | None:
        """Read one PID from live data (mode 01) or a freeze frame (mode 02)."""
        command = f"{mode:02X}{pid:02X}" + ("" if frame is None else f"{frame:02X}")
        for header, p in self._query(command).items():
            if not is_engine(header) or p[:2] != [0x40 + mode, pid]:
                continue
            return PIDS[pid](p[3:] if frame is not None else p[2:])
        return None

    def read_many(self, pids: Iterable[int]) -> dict[int, float]:
        values = {}
        for pid in pids:
            value = self.read_pid(pid)
            if value is not None:
                values[pid] = value
        return values

    def freeze_frame(self, supported: set[int], pids: Iterable[int]) -> FreezeFrame:
        trigger = None
        for header, p in self._query("020200").items():
            if is_engine(header) and p[:3] == [0x42, 0x02, 0x00] and len(p) >= 5:
                code = decode_dtc(p[3], p[4])
                trigger = None if code == "P0000" else code
        frame = FreezeFrame(trigger)
        if trigger:
            for pid in pids:
                if pid in supported:
                    value = self.read_pid(pid, mode=2, frame=0)
                    if value is not None:
                        frame.values[pid] = value
        return frame

    def clear_codes(self) -> bool:
        """Mode 04: clear codes, freeze frames and readiness monitors. Irreversible."""
        replies = self._query("04", timeout=8.0)
        return any(p[:1] == [0x44] for p in replies.values())
