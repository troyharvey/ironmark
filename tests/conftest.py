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
        }
    )
