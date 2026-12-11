import pytest

from ironmark.protocol import decode_dtc, ecu_name, is_engine, parse_response


def test_single_frame_11_bit() -> None:
    lines = ["SEARCHING...", "7E8 06 41 00 BE 3F A8 13", "7E9 06 41 00 98 18 80 01"]
    assert parse_response(lines) == {
        "7E8": [0x41, 0x00, 0xBE, 0x3F, 0xA8, 0x13],
        "7E9": [0x41, 0x00, 0x98, 0x18, 0x80, 0x01],
    }


def test_single_frame_29_bit() -> None:
    assert parse_response(["18 DA F1 10 03 43 01 33"]) == {"18DAF110": [0x43, 0x01, 0x33]}


def test_multi_frame_reassembly() -> None:
    lines = ["7E8 10 0A 43 04 01 71 03 00", "7E8 21 01 72 04 20 00 00"]
    assert parse_response(lines) == {
        "7E8": [0x43, 0x04, 0x01, 0x71, 0x03, 0x00, 0x01, 0x72, 0x04, 0x20]
    }


def test_incomplete_multi_frame_is_dropped() -> None:
    assert parse_response(["7E8 10 14 49 02 01 59 56 31"]) == {}


@pytest.mark.parametrize(
    "lines",
    [["NO DATA"], ["UNABLE TO CONNECT"], ["OK"], ["?"], ["CAN ERROR"], ["garbage here"], []],
)
def test_chatter_and_errors_are_ignored(lines: list[str]) -> None:
    assert parse_response(lines) == {}


@pytest.mark.parametrize(
    ("first", "second", "code"),
    [
        (0x04, 0x20, "P0420"),
        (0x01, 0x71, "P0171"),
        (0x03, 0x00, "P0300"),
        (0x21, 0x87, "P2187"),
        (0x41, 0x23, "C0123"),
        (0x9A, 0xBC, "B1ABC"),
        (0xC0, 0x01, "U0001"),
    ],
)
def test_decode_dtc(first: int, second: int, code: str) -> None:
    assert decode_dtc(first, second) == code


@pytest.mark.parametrize(
    ("header", "name"),
    [
        ("7E8", "Engine (ECM)"),
        ("7e9", "Transmission (TCM)"),
        ("7EA", "ECU #3"),
        ("18DAF110", "Engine (ECM)"),
        ("18DAF118", "Transmission (TCM)"),
        ("18DAF11A", "ECU 0x1A"),
        ("123", "ECU 123"),
    ],
)
def test_ecu_name(header: str, name: str) -> None:
    assert ecu_name(header) == name


def test_is_engine() -> None:
    assert is_engine("7E8")
    assert is_engine("18daf110")
    assert not is_engine("7E9")
