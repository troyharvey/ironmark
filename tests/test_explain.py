import pytest

from ironmark.explain import explain


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ([0x41, 0x0C, 0x0A, 0x28], ["Engine speed: 650 rpm"]),
        ([0x41, 0x00, 0x80, 0x00, 0x00, 0x01], ["PID 00: supports 01, 20"]),
        ([0x41, 0x03, 0x02, 0x00], ["Fuel system status: bank 1: closed loop"]),
        ([0x41, 0x51, 0x01], ["Fuel type: Gasoline"]),
        ([0x41, 0xFE, 0x01], ["PID FE: 01"]),
        ([0x42, 0x0D, 0x00, 0x2B], ["Vehicle speed: 43 km/h"]),
        ([0x42, 0x02, 0x00, 0x04, 0x20], ["freeze frame was stored for P0420"]),
        ([0x43, 0x01, 0x04, 0x20], ["P0420  Catalyst efficiency below threshold (bank 1)"]),
        ([0x47, 0x00], ["no codes"]),
        ([0x44], ["trouble codes cleared"]),
        ([0x46, 0x00, 0xC0, 0x00, 0x00, 0x00], ["MID 00: supports 01, 02"]),
        ([0x49, 0x0A, 0x01, *b"ECM\0-EngineControl\0\0"], ["ECU name ECM (EngineControl)"]),
        ([0x49, 0x06, 0x01, 0x1A, 0x2B, 0x3C, 0x4D], ["calibration verification number 1A2B3C4D"]),
        ([0x7F, 0x22, 0x31], ["refused UDS read data by identifier: request out of range"]),
        ([0x7F, 0x10, 0x99], ["refused UDS diagnostic session control: code 0x99"]),
        ([0x62, 0xF1, 0x90, 0x41], ["positive reply to UDS read data by identifier: F1 90 41"]),
        ([0x01, 0x0C], ["request echo or unknown reply: 01 0C"]),
        ([], ["empty reply"]),
    ],
)
def test_explain(payload: list[int], expected: list[str]) -> None:
    assert explain(payload) == expected


def test_explain_mode_06_record() -> None:
    (line,) = explain([0x46, 0x01, 0x05, 0x10, 0x00, 0x50, 0x00, 0x00, 0x00, 0xC8])
    assert line == (
        "O2 sensor, bank 1 sensor 1 / Rich-to-lean switch time: 80 ms (limits 0 ms to 200 ms) pass"
    )


def test_explain_in_use() -> None:
    lines = explain([0x49, 0x08, 0x04, 0, 16, 0, 32, 0, 12, 0, 16])
    assert lines == [
        "monitoring conditions met 16, ignition cycles 32",
        "Catalyst, bank 1: 12/16",
    ]
