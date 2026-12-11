"""Talking to an ELM327-compatible adapter (vLinker FS, OBDLink, generic clones) over USB serial."""

from __future__ import annotations

import time
from collections.abc import Callable
from types import TracebackType
from typing import Any, Protocol

import serial
from serial.tools import list_ports

#: Baud rates tried in order when auto-detecting. vLinker FS USB ships at 115200.
BAUD_RATES: tuple[int, ...] = (115200, 38400, 500000, 230400, 9600)

Trace = Callable[[str, list[str]], None]


class AdapterError(RuntimeError):
    """No ELM327 adapter could be found or opened."""


class Transport(Protocol):
    """Anything that can send an AT/OBD command and return the reply lines."""

    def command(self, text: str, timeout: float = 5.0) -> list[str]: ...


class Elm327:
    """A serial connection to an ELM327 adapter."""

    def __init__(
        self,
        port: str,
        baud: int,
        *,
        trace: Trace | None = None,
        serial_factory: Callable[..., Any] = serial.Serial,
    ) -> None:
        self.port = port
        self.baud = baud
        self._trace = trace
        self._serial = serial_factory(port, baud, timeout=0.2)

    def command(self, text: str, timeout: float = 5.0) -> list[str]:
        """Send ``text`` and collect reply lines until the ``>`` prompt or ``timeout``."""
        self._serial.reset_input_buffer()
        self._serial.write((text + "\r").encode("ascii"))
        buffer = b""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            chunk = self._serial.read(256)
            if chunk:
                buffer += chunk
                if b">" in buffer:
                    break
        decoded = buffer.decode("ascii", errors="replace").replace(">", "")
        lines = [ln.strip() for ln in decoded.replace("\r", "\n").split("\n")]
        lines = [ln for ln in lines if ln and ln != text]
        if self._trace:
            self._trace(text, lines)
        return lines

    def close(self) -> None:
        self._serial.close()

    def __enter__(self) -> Elm327:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()


_SKIP = ("bluetooth", "debug-console", "wlan", "airpods")
_PREFERRED = ("usbserial", "ttyusb", "com", "usbmodem", "ttyacm")


def candidate_ports() -> list[str]:
    """Serial ports that might be an OBD adapter, most likely first."""
    devices = [p.device for p in list_ports.comports()]
    devices = [d for d in devices if not any(s in d.lower() for s in _SKIP)]
    return sorted(devices, key=lambda d: (not any(p in d.lower() for p in _PREFERRED), d))


def _looks_like_elm(ident: list[str]) -> bool:
    text = " ".join(ident).upper()
    return any(marker in text for marker in ("ELM", "STN", "VLINKER", "OBDLINK"))


def open_adapter(port: str | None = None, *, trace: Trace | None = None) -> tuple[Elm327, str]:
    """Find and open an adapter, trying each candidate port at each known baud rate.

    Returns the open adapter and its identification string (``ATI``).
    """
    ports = [port] if port else candidate_ports()
    if not ports:
        raise AdapterError("No USB serial adapter found. Is it plugged in?")
    tried: list[str] = []
    for device in ports:
        for baud in BAUD_RATES:
            try:
                elm = Elm327(device, baud, trace=trace)
            except serial.SerialException as exc:
                tried.append(f"{device}: {exc}")
                break
            elm.command("", timeout=0.5)
            ident = elm.command("ATI", timeout=1.0)
            if _looks_like_elm(ident):
                return elm, " ".join(ident)
            elm.close()
        else:
            tried.append(f"{device}: no ELM327 reply at any baud rate")
    raise AdapterError("No ELM327 adapter answered.\n  " + "\n  ".join(tried))
