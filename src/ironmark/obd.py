"""OBD-II services (SAE J1979) over any :class:`~ironmark.elm.Transport`.

Every method here is read-only except :meth:`Obd.clear_codes`, which refuses to run
while the car is moving.

    >>> from ironmark import connect
    >>> with connect() as car:          # finds the adapter and the car's protocol
    ...     car.read("rpm").value
    ...     car.dtcs(STORED)
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from types import TracebackType
from typing import Any

from ironmark.elm import Trace, Transport
from ironmark.monitor_tests import TestResult, decode_results
from ironmark.pids import BITMAPS, FREEZE, PIDS, Reading, lookup
from ironmark.protocol import decode_dtc, is_engine, parse_response
from ironmark.vehicle_info import (
    CALIBRATION_IDS,
    CVNS,
    ECU_NAME,
    IN_USE_DIESEL,
    IN_USE_SPARK,
    VIN,
    InUsePerformance,
    decode_calibration_ids,
    decode_cvns,
    decode_ecu_name,
    decode_in_use,
    decode_vin,
)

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


class WriteRefusedError(RuntimeError):
    """A command that changes the car's state was refused (for example, while moving)."""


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
    readings: dict[int, Reading] = field(default_factory=dict)

    @property
    def values(self) -> dict[int, float]:
        """The main value of each reading, by PID."""
        return {pid: r.value for pid, r in self.readings.items() if r.value is not None}


@dataclass
class VehicleInfo:
    """Mode 09 information one ECU reported about itself."""

    header: str
    vin: str | None = None
    ecu_name: str | None = None
    calibration_ids: list[str] = field(default_factory=list)
    cvns: list[str] = field(default_factory=list)
    in_use: InUsePerformance | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "vin": self.vin,
            "ecu_name": self.ecu_name,
            "calibration_ids": self.calibration_ids,
            "cvns": self.cvns,
            "in_use": self.in_use.as_dict() if self.in_use else None,
        }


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
        self.adapter: str | None = None  #: adapter identification, set by :func:`connect`
        self.protocol: str | None = None  #: set by :meth:`initialize`

    # --- plumbing ------------------------------------------------------------------------

    def query(self, command: str, timeout: float = 5.0) -> dict[str, list[int]]:
        """Send any hex request and return the reassembled payload per replying ECU."""
        return parse_response(self.transport.command(command, timeout=timeout))

    def close(self) -> None:
        close = getattr(self.transport, "close", None)
        if close:
            close()

    def __enter__(self) -> Obd:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def initialize(self) -> str:
        """Reset the adapter, find the vehicle's protocol, and return its description."""
        self.transport.command("ATZ", timeout=3.0)
        for command in INIT_COMMANDS:
            self.transport.command(command)
        reply = self.transport.command("0100", timeout=15.0)
        if not parse_response(reply):
            raise VehicleNotRespondingError(" ".join(reply) or "no reply")
        self.protocol = " ".join(self.transport.command("ATDP")).removeprefix("AUTO, ")
        return self.protocol

    def _supported(self, service: int, suffix: str = "") -> dict[str, set[int]]:
        """Read a service's "supported" bitmaps (PID/MID/infotype 00, 20, 40...) per ECU."""
        found: dict[str, set[int]] = {}
        skip = len(suffix) // 2  # mode 02 replies repeat the frame number
        for base in BITMAPS:
            if base and not any(base in ids for ids in found.values()):
                break
            for header, p in self.query(f"{service:02X}{base:02X}{suffix}").items():
                data = p[2 + skip :]
                if p[:2] != [0x40 + service, base] or len(data) < 4:
                    continue
                bits = int.from_bytes(bytes(data[:4]), "big")
                ids = found.setdefault(header, set())
                ids.update(base + i + 1 for i in range(32) if bits & (1 << (31 - i)))
        return found

    @staticmethod
    def _engine(by_ecu: dict[str, set[int]]) -> set[int]:
        return next((ids for header, ids in by_ecu.items() if is_engine(header)), set())

    # --- adapter -------------------------------------------------------------------------

    def battery_voltage(self) -> float | None:
        """Voltage at the OBD port, measured by the adapter itself (works with ignition off)."""
        match = re.search(r"(\d+(?:\.\d+)?)\s*V", " ".join(self.transport.command("ATRV")))
        return float(match.group(1)) if match else None

    # --- modes 01 and 02: live data and freeze frames ------------------------------------

    def supported_by_ecu(self) -> dict[str, set[int]]:
        """Mode 01 PIDs each ECU supports, by reply header."""
        return self._supported(0x01)

    def supported_pids(self) -> set[int]:
        """Mode 01 PIDs the engine ECU supports."""
        return self._engine(self.supported_by_ecu())

    def read(self, pid: int | str, *, mode: int = 1) -> Reading | None:
        """Read one PID (number or key such as ``"rpm"``) from the engine ECU, all fields."""
        spec = lookup(pid)
        command = f"{mode:02X}{spec.pid:02X}" + ("00" if mode == 2 else "")
        for header, p in self.query(command).items():
            if not is_engine(header) or p[:2] != [0x40 + mode, spec.pid]:
                continue
            return spec.read(p[3:] if mode == 2 else p[2:])
        return None

    def read_pid(self, pid: int, *, mode: int = 1, frame: int | None = None) -> float | None:
        """Read the main value of one PID from live data (mode 01) or a freeze frame."""
        if frame not in (None, 0):
            raise ValueError("only freeze frame 0 is defined on CAN")
        reading = self.read(pid, mode=2 if frame == 0 else mode)
        return None if reading is None else reading.value

    def read_many(self, pids: Iterable[int]) -> dict[int, float]:
        values = {}
        for pid in pids:
            value = self.read_pid(pid)
            if value is not None:
                values[pid] = value
        return values

    def read_all(
        self, supported: dict[str, set[int]] | None = None
    ) -> dict[str, dict[int, Reading]]:
        """Read every supported PID from every ECU. One request answers all ECUs at once."""
        supported = self.supported_by_ecu() if supported is None else supported
        result: dict[str, dict[int, Reading]] = {header: {} for header in supported}
        for pid in sorted(set().union(*supported.values()) & PIDS.keys()):
            for header, p in self.query(f"01{pid:02X}").items():
                if pid not in supported.get(header, ()) or p[:2] != [0x41, pid]:
                    continue
                if (reading := PIDS[pid].read(p[2:])) is not None:
                    result[header][pid] = reading
        return result

    def freeze_frame(self, pids: Iterable[int] | None = None) -> FreezeFrame:
        """The engine's freeze frame: what it was doing when the first code was stored.

        Reads every PID the ECU says it saved, or ``pids`` if given.
        """
        trigger = None
        for header, p in self.query("020200").items():
            if is_engine(header) and p[:3] == [0x42, 0x02, 0x00] and len(p) >= 5:
                code = decode_dtc(p[3], p[4])
                trigger = None if code == "P0000" else code
        frame = FreezeFrame(trigger)
        if not trigger:
            return frame
        if pids is None:
            saved = self._engine(self._supported(0x02, "00")) - {0x02}
            pids = sorted(saved) if saved else [p for p in FREEZE if p in self.supported_pids()]
        for pid in pids:
            if pid in PIDS and (reading := self.read(pid, mode=2)) is not None:
                frame.readings[pid] = reading
        return frame

    # --- status, readiness and trouble codes ---------------------------------------------

    def vin(self) -> str | None:
        for payload in self.query("0902").values():
            if (vin := decode_vin(payload)) is not None:
                return vin
        return None

    def status(self) -> list[EcuStatus]:
        """Check-engine light, stored-code count and readiness monitors per ECU."""
        result = []
        for header, p in self.query("0101").items():
            if p[:2] != [0x41, 0x01] or len(p) < 6:
                continue
            a, b, c, d = p[2:6]
            monitors = _monitors(b, c, d) if is_engine(header) else ()
            result.append(EcuStatus(header, bool(a & 0x80), a & 0x7F, monitors))
        return sorted(result, key=lambda s: not is_engine(s.header))

    def monitors_this_drive(self) -> tuple[Monitor, ...]:
        """Monitors enabled since the engine started, and whether each has finished yet."""
        for header, p in self.query("0141").items():
            if is_engine(header) and p[:2] == [0x41, 0x41] and len(p) >= 6:
                return _monitors(p[3], p[4], p[5])
        return ()

    def dtcs(self, mode: int) -> dict[str, list[str]]:
        """Trouble codes per ECU for ``STORED``, ``PENDING`` or ``PERMANENT``."""
        found: dict[str, list[str]] = {}
        for header, p in self.query(f"{mode:02X}", timeout=8.0).items():
            if not p or p[0] != 0x40 + mode:
                continue
            body = p[2:]  # on CAN the byte after the service id is the code count
            codes = [decode_dtc(body[i], body[i + 1]) for i in range(0, len(body) - 1, 2)]
            found[header] = [c for c in codes if c != "P0000"]
        return found

    # --- mode 06: on-board monitor test results ------------------------------------------

    def test_results(self) -> dict[str, list[TestResult]]:
        """Every on-board monitor test result, per ECU (see :mod:`ironmark.monitor_tests`)."""
        supported = self._supported(0x06)
        results: dict[str, list[TestResult]] = {}
        for mid in sorted(set().union(*supported.values()) - set(BITMAPS)):
            for header, p in self.query(f"06{mid:02X}").items():
                if mid in supported.get(header, ()):
                    found = [r for r in decode_results(p) if r.mid == mid]
                    results.setdefault(header, []).extend(found)
        return results

    # --- mode 09: vehicle information ----------------------------------------------------

    def vehicle_info(self) -> dict[str, VehicleInfo]:
        """VIN, ECU names, software calibration IDs and in-use ratios, per ECU."""
        supported = self._supported(0x09)
        wanted = set().union(*supported.values()) if supported else {VIN}
        info: dict[str, VehicleInfo] = {}
        for infotype in sorted(
            wanted & {VIN, CALIBRATION_IDS, CVNS, IN_USE_SPARK, ECU_NAME, IN_USE_DIESEL}
        ):
            for header, p in self.query(f"09{infotype:02X}").items():
                entry = info.setdefault(header, VehicleInfo(header))
                if infotype == VIN:
                    entry.vin = decode_vin(p)
                elif infotype == CALIBRATION_IDS:
                    entry.calibration_ids = decode_calibration_ids(p)
                elif infotype == CVNS:
                    entry.cvns = decode_cvns(p)
                elif infotype == ECU_NAME:
                    entry.ecu_name = decode_ecu_name(p)
                elif (in_use := decode_in_use(p)) is not None:
                    entry.in_use = in_use
        return dict(sorted(info.items(), key=lambda kv: not is_engine(kv[0])))

    # --- writes --------------------------------------------------------------------------

    def is_moving(self) -> bool:
        speed = self.read_pid(0x0D)
        return speed is not None and speed > 0

    def clear_codes(self) -> bool:
        """Mode 04: clear codes, freeze frames and readiness monitors. Irreversible.

        Refuses while the car reports any speed.
        """
        if self.is_moving():
            raise WriteRefusedError("The car is moving. Stop before clearing codes.")
        replies = self.query("04", timeout=8.0)
        return any(p[:1] == [0x44] for p in replies.values())


def connect(port: str | None = None, *, trace: Trace | None = None) -> Obd:
    """Find the adapter, connect to the car, and return a ready :class:`Obd`.

    Use it as a context manager so the serial port is closed afterwards.
    """
    from ironmark.elm import open_adapter

    elm, ident = open_adapter(port, trace=trace)
    obd = Obd(elm)
    obd.adapter = ident
    try:
        obd.initialize()
    except BaseException:
        elm.close()
        raise
    return obd
