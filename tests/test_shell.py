from collections.abc import Iterator
from io import StringIO

import pytest
from conftest import FakeTransport, ecm
from rich.console import Console

from ironmark.obd import Obd
from ironmark.shell import Shell, is_write


def make(car: FakeTransport, answers: list[str] | None = None) -> tuple[Shell, StringIO]:
    out = StringIO()
    replies: Iterator[str] = iter(answers or [])

    def read_line(prompt: str) -> str:
        try:
            return next(replies)
        except StopIteration:
            raise EOFError from None

    shell = Shell(Obd(car), Console(file=out, width=120, highlight=False), read_line=read_line)
    return shell, out


def test_hex_request_is_decoded(car: FakeTransport) -> None:
    shell, out = make(car)
    assert shell.handle("01 0c")
    text = out.getvalue()
    assert "Engine (ECM) 18DAF110  41 0C 0A 28" in text
    assert "Engine speed: 650 rpm" in text


def test_raw_mode_and_no_reply(car: FakeTransport) -> None:
    shell, out = make(car)
    shell.handle("raw on")
    shell.handle("01 0C")
    shell.handle("01 FF")
    text = out.getvalue()
    assert "18 DA F1 10 04 41 0C 0A 28" in text
    assert "NO DATA" in text


def test_negative_response(car: FakeTransport) -> None:
    car.replies["22F190"] = [ecm("03 7F 22 31")]
    shell, out = make(car)
    shell.handle("22 F1 90")
    assert "request out of range" in out.getvalue()


def test_write_asks_first(car: FakeTransport) -> None:
    shell, out = make(car, ["no"])
    shell.handle("04")
    assert "04" not in car.sent
    assert "Not sent" in out.getvalue()

    shell, out = make(car, ["yes"])
    shell.handle("04")
    assert "04" in car.sent
    assert "trouble codes cleared" in out.getvalue()


def test_write_refused_while_moving(car: FakeTransport) -> None:
    car.replies["010D"] = [ecm("03 41 0D 2B")]
    shell, out = make(car, ["yes"])
    shell.handle("14 FF FF FF")
    assert "14FFFFFF" not in car.sent
    assert "Refused" in out.getvalue()


@pytest.mark.parametrize(
    ("request_hex", "writes"),
    [
        ("010C", False),
        ("1001", False),
        ("1003", True),
        ("3E00", False),
        ("2EF190", True),
        ("04", True),
        ("", False),
    ],
)
def test_is_write(request_hex: str, writes: bool) -> None:
    assert is_write(bytes.fromhex(request_hex)) is writes


def test_adapter_commands(car: FakeTransport) -> None:
    car.replies["ATRV"] = ["12.4V"]
    shell, out = make(car)
    shell.handle("at rv")
    shell.handle("AT PP 0C SV 23")
    text = out.getvalue()
    assert "12.4V" in text
    assert "Not sent" in text
    assert "ATPP0CSV23" not in car.sent


def test_read_and_errors(car: FakeTransport) -> None:
    shell, out = make(car)
    shell.handle("read rpm nonsense 0x46")
    shell.handle("read")
    shell.handle("010")
    shell.handle("hello there")
    shell.handle("# a comment")
    shell.handle("help")
    shell.handle("raw off")
    text = out.getvalue()
    assert "Engine speed: 650 rpm" in text
    assert "unknown PID 'nonsense'" in text
    assert "0x46: no reply" in text
    assert "usage: read" in text
    assert "Odd number" in text
    assert "Not a command" in text
    assert "Requests" in text
    assert "raw replies off" in text


def test_run_until_quit(car: FakeTransport) -> None:
    shell, _ = make(car, ["01 0C", "quit", "01 0D"])
    assert shell.run() == 0
    assert "010D" not in car.sent


def test_run_until_eof(car: FakeTransport) -> None:
    shell, _ = make(car, ["01 0C"])
    assert shell.run() == 0
    assert "010C" in car.sent
