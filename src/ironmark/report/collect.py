"""Read everything the report shows from the car into one JSON-ready snapshot.

This is the only part of the report that talks to the car. The snapshot format is
documented in ``docs/design/report-ui.md`` (section 10) and versioned by ``SCHEMA``.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import datetime
from typing import Any

from ironmark import __version__
from ironmark.codes import describe
from ironmark.elm import Transport
from ironmark.obd import PENDING, PERMANENT, STORED, Obd
from ironmark.pids import PIDS
from ironmark.protocol import ecu_name, is_engine

SCHEMA = "ironmark.snapshot/1"

#: Engine PIDs sampled repeatedly to give the sensors section its sparklines.
SAMPLED: tuple[int, ...] = (
    0x0C, 0x0D, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0F, 0x10, 0x11,
    0x14, 0x15, 0x18, 0x19, 0x34, 0x38, 0x3C, 0x3D, 0x42, 0x44, 0x5C,
)  # fmt: skip

Snapshot = dict[str, Any]
Progress = Callable[[str], None]


class Recorder:
    """Wraps a transport and keeps every request and reply for the raw-data section."""

    def __init__(self, inner: Transport, limit: int = 2000) -> None:
        self.inner = inner
        self.log: list[dict[str, Any]] = []
        self.recording = True
        self.limit = limit

    def command(self, text: str, timeout: float = 5.0) -> list[str]:
        lines = self.inner.command(text, timeout=timeout)
        if self.recording and len(self.log) < self.limit:
            self.log.append({"request": text, "reply": lines})
        return lines


def collect(
    obd: Obd,
    *,
    sample_seconds: float = 30.0,
    progress: Progress | None = None,
    clock: Callable[[], float] = time.monotonic,
    now: Callable[[], datetime] = lambda: datetime.now().astimezone(),
) -> Snapshot:
    """Read the car and return a snapshot. Initializes the connection itself."""
    say = progress or (lambda _msg: None)
    recorder = Recorder(obd.transport)
    obd.transport = recorder
    try:
        say("Identifying the adapter and the car")
        battery = obd.battery_voltage()
        protocol = obd.initialize()
        say("Reading module information")
        modules = obd.vehicle_info()
        vin = next((m.vin for m in modules.values() if m.vin), None) or obd.vin()

        say("Reading sensors")
        supported = obd.supported_by_ecu()
        readings = obd.read_all(supported)
        say("Reading status, trouble codes and the freeze frame")
        statuses = obd.status()
        this_drive = obd.monitors_this_drive()
        codes = [
            {"kind": kind, "ecu": header, "code": code, "description": describe(code) or ""}
            for mode, kind in ((STORED, "stored"), (PENDING, "pending"), (PERMANENT, "permanent"))
            for header, found in obd.dtcs(mode).items()
            for code in found
        ]
        frame = obd.freeze_frame()
        say("Reading self-test results")
        tests = obd.test_results()

        recorder.recording = False  # sampling repeats the same requests; don't log them all
        engine = next((h for h in supported if is_engine(h)), None)
        samples: dict[str, dict[str, list[float | None]]] = {}
        if engine is not None:
            pids = [p for p in SAMPLED if p in supported[engine]]
            say(f"Sampling {len(pids)} sensors for {sample_seconds:g} seconds")
            samples[engine] = _sample(obd, pids, sample_seconds, clock)
    finally:
        obd.transport = recorder.inner

    rpm = readings.get(engine or "", {}).get(0x0C)
    return {
        "schema": SCHEMA,
        "taken_at": now().isoformat(timespec="seconds"),
        "ironmark": __version__,
        "adapter": {
            "ident": obd.adapter,
            "port": getattr(recorder.inner, "port", None),
            "protocol": protocol,
            "battery_v": battery,
            "engine_running": bool(rpm and rpm.value),
        },
        "vehicle": {"vin": vin, "name": None},
        "supported": {h: sorted(ids) for h, ids in supported.items()},
        "status": [
            {
                "ecu": s.header,
                "name": ecu_name(s.header),
                "mil_on": s.mil_on,
                "stored_count": s.stored_count,
                "since_cleared": [{"name": m.name, "complete": m.complete} for m in s.monitors],
                "this_drive": (
                    [{"name": m.name, "complete": m.complete} for m in this_drive]
                    if is_engine(s.header)
                    else []
                ),
            }
            for s in statuses
        ],
        "codes": codes,
        "freeze_frame": {
            "trigger": frame.trigger,
            "readings": [r.as_dict() for r in frame.readings.values()],
        },
        "readings": {h: [r.as_dict() for r in by_pid.values()] for h, by_pid in readings.items()},
        "samples": samples,
        "tests": {h: [t.as_dict() for t in results] for h, results in tests.items()},
        "modules": {h: {"name": ecu_name(h), **m.as_dict()} for h, m in modules.items()},
        "raw": recorder.log,
    }


def _sample(
    obd: Obd, pids: list[int], seconds: float, clock: Callable[[], float]
) -> dict[str, list[float | None]]:
    """Poll ``pids`` until ``seconds`` pass (at least one round): ``{"t_s": [...], key: [...]}``."""
    keys = [f.key for p in pids for f in PIDS[p].fields]
    series: dict[str, list[float | None]] = {"t_s": [], **{k: [] for k in keys}}
    start = clock()
    elapsed = 0.0
    while True:
        series["t_s"].append(round(elapsed, 2))
        values: dict[str, float] = {}
        for pid in pids:
            reading = obd.read(pid)
            if reading is not None:
                values.update(reading.values)
        for k in keys:
            series[k].append(values.get(k))
        elapsed = clock() - start
        if elapsed >= seconds:
            break
    return {k: v for k, v in series.items() if any(x is not None for x in v)}
