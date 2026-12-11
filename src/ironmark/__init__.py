"""ironmark: OBD-II diagnostics for Volvos (and other cars) over an ELM327 USB adapter.

>>> from ironmark import connect, STORED
>>> with connect() as car:
...     print(car.read("coolant_c").value, car.dtcs(STORED))
"""

from importlib.metadata import PackageNotFoundError, version

from ironmark.elm import AdapterError, Elm327, open_adapter
from ironmark.monitor_tests import TestResult
from ironmark.obd import (
    PENDING,
    PERMANENT,
    STORED,
    Obd,
    VehicleNotRespondingError,
    WriteRefusedError,
    connect,
)
from ironmark.pids import PIDS, Pid, Reading, lookup

try:
    __version__ = version("ironmark")
except PackageNotFoundError:  # running from a source checkout without install
    __version__ = "0.0.0"

__all__ = [
    "PENDING",
    "PERMANENT",
    "PIDS",
    "STORED",
    "AdapterError",
    "Elm327",
    "Obd",
    "Pid",
    "Reading",
    "TestResult",
    "VehicleNotRespondingError",
    "WriteRefusedError",
    "__version__",
    "connect",
    "lookup",
    "open_adapter",
]
