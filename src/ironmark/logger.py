"""Log live sensor data to CSV while driving."""

from __future__ import annotations

import csv
import time
from collections.abc import Callable
from pathlib import Path

import serial

from ironmark.obd import Obd
from ironmark.pids import LIVE, PIDS

RowCallback = Callable[[float, dict[str, float | None]], None]


def default_log_path() -> Path:
    return Path(time.strftime("drive-%Y%m%d-%H%M%S.csv"))


def log_drive(
    obd: Obd,
    supported: set[int],
    seconds: float,
    path: Path,
    *,
    on_row: RowCallback | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> int:
    """Poll every supported live PID until ``seconds`` elapse or Ctrl-C; return rows written.

    Each row is flushed as it is written, so an interrupted drive keeps its data.
    """
    pids = [p for p in LIVE if p in supported]
    keys = [PIDS[p].key for p in pids]
    rows = 0
    with path.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["t_s", *keys])
        start = clock()
        try:
            while (elapsed := clock() - start) < seconds:
                values: dict[str, float | None] = {}
                for pid, key in zip(pids, keys, strict=True):
                    try:
                        values[key] = obd.read_pid(pid)
                    except serial.SerialException:
                        values[key] = None  # USB hiccup or ignition cycled: keep logging
                writer.writerow(
                    [f"{elapsed:.1f}", *("" if v is None else f"{v:.3f}" for v in values.values())]
                )
                handle.flush()
                rows += 1
                if on_row:
                    on_row(elapsed, values)
        except KeyboardInterrupt:
            pass
    return rows
