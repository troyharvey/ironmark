import pytest

from ironmark.monitor_tests import TestResult, decode_results, describe_test, monitor_name


def test_decode_two_records_in_one_reply() -> None:
    payload = [0x46, 0x01, 0x05, 0x10, 0x00, 0x50, 0x00, 0x00, 0x00, 0xC8]
    payload += [0x01, 0x06, 0x10, 0x00, 0x64, 0x00, 0x00, 0x00, 0xC8]
    first, second = decode_results(payload)
    assert first.monitor == "O2 sensor, bank 1 sensor 1"
    assert first.test == "Rich-to-lean switch time"
    assert (first.value, first.minimum, first.maximum, first.unit) == (80, 0, 200, "ms")
    assert first.passed
    assert second.tid == 0x06


def test_signed_units() -> None:
    # UASID 0x96: signed 0.1 °C. 0xFF9C = -100 -> -10.0 °C
    (r,) = decode_results([0x46, 0x41, 0x81, 0x96, 0xFF, 0x9C, 0xFC, 0x18, 0x03, 0xE8])
    assert r.value == pytest.approx(-10.0)
    assert r.minimum == pytest.approx(-100.0)
    assert r.maximum == pytest.approx(100.0)
    assert r.bound == "range"


def test_not_a_mode_06_reply() -> None:
    assert decode_results([0x41, 0x0C, 0x00, 0x00]) == []


def test_names() -> None:
    assert monitor_name(0x22) == "Catalyst, bank 2"
    assert monitor_name(0xA4) == "Misfire, cylinder 3"
    assert monitor_name(0xEE) == "Monitor 0xEE"
    assert describe_test(0x0C) == "Misfire count, last or current drive"
    assert describe_test(0x91) == "Manufacturer test 0x91"


def _result(value: float, low: float, high: float, raw_min: int, raw_max: int) -> TestResult:
    return TestResult(0x21, 0x80, 0x01, value, low, high, "", raw_min, raw_max)


@pytest.mark.parametrize(
    ("result", "bound", "used"),
    [
        (_result(80, 0, 200, 0, 200), "max", 0.4),
        (_result(400, 300, 65535, 300, 0xFFFF), "min", 0.75),
        (_result(150, 100, 200, 100, 200), "range", 0.0),
        (_result(190, 100, 200, 100, 200), "range", 0.8),
        (_result(250, 0, 200, 0, 200), "max", 1.0),  # failed
        (_result(5, 0, 65535, 0, 0xFFFF), "none", None),
    ],
)
def test_limit_used(result: TestResult, bound: str, used: float | None) -> None:
    assert result.bound == bound
    assert result.limit_used == (None if used is None else pytest.approx(used))


def test_as_dict() -> None:
    d = _result(80, 0, 200, 0, 200).as_dict()
    assert d["monitor"] == "Catalyst, bank 1"
    assert d["passed"] is True
    assert d["limit_used"] == 0.4
