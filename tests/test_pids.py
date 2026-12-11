import pytest

from ironmark.codes import describe
from ironmark.pids import FREEZE, LIVE, PIDS, SNAPSHOT


@pytest.mark.parametrize(
    ("pid", "data", "expected"),
    [
        (0x0C, [0x1A, 0xF8], 1726.0),  # rpm
        (0x05, [0x7B], 83.0),  # coolant °C
        (0x06, [0x80], 0.0),  # fuel trim, centre
        (0x07, [0x84], 3.125),  # fuel trim, slightly rich correction
        (0x0D, [0x2B], 43.0),  # km/h
        (0x15, [0x8C, 0xFF], 0.7),  # rear O2 volts
        (0x34, [0x80, 0x00, 0x80, 0x00], 1.0),  # wideband lambda
        (0x42, [0x39, 0x1C], 14.62),  # module volts
        (0x3C, [0x1C, 0x52], 685.0),  # catalyst °C
    ],
)
def test_decoders(pid: int, data: list[int], expected: float) -> None:
    assert PIDS[pid](data) == pytest.approx(expected)


def test_short_payload_returns_none() -> None:
    assert PIDS[0x0C]([0x1A]) is None


def test_pid_tables_reference_known_pids() -> None:
    for group in (LIVE, FREEZE, SNAPSHOT):
        assert set(group) <= set(PIDS)


def test_keys_are_unique() -> None:
    keys = [p.key for p in PIDS.values()]
    assert len(keys) == len(set(keys))


def test_describe() -> None:
    assert describe("p0420") == "Catalyst efficiency below threshold (bank 1)"
    assert describe("P0303") == "Cylinder 3 misfire"
    assert describe("P1234") is None
