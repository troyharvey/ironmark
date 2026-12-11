from types import SimpleNamespace
from typing import Any

import pytest
import serial

from ironmark import elm
from ironmark.elm import AdapterError, Elm327, candidate_ports, open_adapter


class FakeSerial:
    """Answers each written command from a table, the way an ELM327 replies over serial."""

    def __init__(self, answers: dict[str, str]) -> None:
        self.answers = answers
        self.written: list[str] = []
        self._out = b""
        self.closed = False

    def reset_input_buffer(self) -> None:
        self._out = b""

    def write(self, data: bytes) -> None:
        text = data.decode().strip()
        self.written.append(text)
        self._out = (text + "\r" + self.answers.get(text, "?") + "\r\r>").encode()

    def read(self, size: int) -> bytes:
        chunk, self._out = self._out[:size], self._out[size:]
        return chunk

    def close(self) -> None:
        self.closed = True


def make(answers: dict[str, str]) -> tuple[Elm327, FakeSerial]:
    port = FakeSerial(answers)
    return Elm327("/dev/fake", 115200, serial_factory=lambda *a, **k: port), port


def test_command_strips_echo_and_prompt() -> None:
    adapter, port = make({"0105": "18 DA F1 10 03 41 05 7B"})
    assert adapter.command("0105") == ["18 DA F1 10 03 41 05 7B"]
    assert port.written == ["0105"]


def test_trace_sees_every_exchange() -> None:
    seen: list[tuple[str, list[str]]] = []
    port = FakeSerial({"ATRV": "12.1V"})
    adapter = Elm327("/dev/fake", 115200, trace=lambda c, r: seen.append((c, r)),
                     serial_factory=lambda *a, **k: port)  # fmt: skip
    adapter.command("ATRV")
    assert seen == [("ATRV", ["12.1V"])]


def test_context_manager_closes_port() -> None:
    adapter, port = make({})
    with adapter:
        pass
    assert port.closed


def test_candidate_ports_skips_bluetooth_and_prefers_usb(monkeypatch: pytest.MonkeyPatch) -> None:
    devices = ["/dev/cu.Bluetooth-Incoming-Port", "/dev/cu.wchusb", "/dev/cu.usbserial-D3C1"]
    monkeypatch.setattr(
        elm.list_ports, "comports", lambda: [SimpleNamespace(device=d) for d in devices]
    )
    assert candidate_ports() == ["/dev/cu.usbserial-D3C1", "/dev/cu.wchusb"]


def test_open_adapter_finds_elm(monkeypatch: pytest.MonkeyPatch) -> None:
    port = FakeSerial({"ATI": "ELM327 v2.3"})

    def factory(device: str, baud: int, trace: Any = None) -> Elm327:
        return Elm327(device, baud, trace=trace, serial_factory=lambda *a, **k: port)

    monkeypatch.setattr(elm, "Elm327", factory)
    adapter, ident = open_adapter("/dev/fake")
    assert ident == "ELM327 v2.3"
    assert adapter.baud == elm.BAUD_RATES[0]


def test_open_adapter_reports_unopenable_port(monkeypatch: pytest.MonkeyPatch) -> None:
    def factory(*args: Any, **kwargs: Any) -> Elm327:
        raise serial.SerialException("could not open port")

    monkeypatch.setattr(elm, "Elm327", factory)
    with pytest.raises(AdapterError, match="could not open port"):
        open_adapter("/dev/missing")


def test_open_adapter_rejects_non_elm_device(monkeypatch: pytest.MonkeyPatch) -> None:
    port = FakeSerial({"ATI": "some modem"})
    monkeypatch.setattr(
        elm,
        "Elm327",
        lambda d, b, trace=None: Elm327(d, b, serial_factory=lambda *a, **k: port),
    )
    with pytest.raises(AdapterError, match="no ELM327 reply"):
        open_adapter("/dev/modem")
