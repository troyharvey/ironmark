from __future__ import annotations

from pathlib import Path

import pytest

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


class FakeTransport:
    """Replays canned ELM327 replies; unknown commands answer NO DATA like a real adapter."""

    def __init__(self, replies: dict[str, list[str]] | None = None) -> None:
        self.replies = {"ATZ": ["ELM327 v2.3"], "ATDP": ["AUTO, ISO 15765-4 (CAN 29/500)"]}
        self.replies.update(replies or {})
        self.sent: list[str] = []

    # Enough of the Elm327 surface for the CLI to use a fake as an adapter.
    port = "/dev/cu.usbserial-FAKE"
    baud = 115200

    def close(self) -> None:
        pass

    def __enter__(self) -> FakeTransport:
        return self

    def __exit__(self, *exc: object) -> None:
        pass

    def command(self, text: str, timeout: float = 5.0) -> list[str]:
        self.sent.append(text)
        if text.startswith("AT") and text not in self.replies:
            return ["OK"]
        return self.replies.get(text, ["NO DATA"])


def ecm(*data: str) -> str:
    """A 29-bit CAN reply line from the engine ECU (as most Volvos send)."""
    return "18 DA F1 10 " + " ".join(data)


@pytest.fixture
def fake() -> FakeTransport:
    return FakeTransport()


@pytest.fixture
def example_csv() -> Path:
    return EXAMPLES / "drive-p0420.csv"


@pytest.fixture
def car() -> FakeTransport:
    """A car resembling the one in examples/: 29-bit CAN, one stored P0420, light off."""
    return FakeTransport(
        {
            "0100": ["SEARCHING...", ecm("06 41 00 BF FF A8 93")],
            "0120": [ecm("06 41 20 80 07 B1 19")],
            "0140": [ecm("06 41 40 FE D0 0F 00")],
            "ATRV": ["12.1V"],
            "0902": [
                ecm("10 14 49 02 01 59 56 31"),
                ecm("21 41 42 31 32 43 33 44"),
                ecm("22 34 35 36 37 38 39 30"),
            ],
            "0101": [ecm("06 41 01 01 07 E5 20")],
            "03": [ecm("04 43 01 04 20")],
            "07": [ecm("02 47 00")],
            "0A": [ecm("02 4A 00")],
            "020200": [ecm("05 42 02 00 04 20")],
            "020D00": [ecm("04 42 0D 00 2B")],
            "020C00": [ecm("05 42 0C 00 17 9E")],
            "010C": [ecm("04 41 0C 0A 28")],
            "0105": [ecm("03 41 05 7B")],
            "04": [ecm("01 44")],
            "0141": [ecm("06 41 41 00 07 E5 20")],
            # Mode 06: MID 01 (O2 bank 1 sensor 1) and MID 21 (catalyst bank 1).
            "0600": [ecm("06 46 00 80 00 00 01")],
            "0620": [ecm("06 46 20 80 00 00 00")],
            "0601": [ecm("10 0A 46 01 05 10 00 50"), ecm("21 00 00 00 C8")],
            "0621": [ecm("10 0A 46 21 80 24 01 90"), ecm("21 01 2C FF FF")],
            # Mode 09: infotypes 02, 04, 06, 08 and 0A.
            "0900": [ecm("06 49 00 55 40 00 00")],
            "0904": [
                ecm("10 13 49 04 01 30 37 39"),
                ecm("21 37 30 30 30 30 41 41"),
                ecm("22 00 00 00 00 00 00"),
            ],
            "0906": [ecm("07 49 06 01 1A 2B 3C 4D")],
            "0908": [ecm("10 0B 49 08 04 00 10 00"), ecm("21 20 00 0C 00 10")],
            "090A": [
                ecm("10 17 49 0A 01 45 43 4D"),
                ecm("21 00 2D 45 6E 67 69 6E"),
                ecm("22 65 43 6F 6E 74 72 6F"),
                ecm("23 6C 00 00"),
            ],
        }
    )


@pytest.fixture(autouse=True)
def wide_console(monkeypatch: pytest.MonkeyPatch) -> None:
    """Render CLI output wide so table cells never wrap, whatever the test terminal is."""
    from ironmark import cli

    for console in (cli.console, cli.err_console):
        monkeypatch.setattr(console, "width", 200)
