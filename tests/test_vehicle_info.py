from ironmark.vehicle_info import (
    decode_calibration_ids,
    decode_cvns,
    decode_ecu_name,
    decode_in_use,
    decode_vin,
)


def test_vin() -> None:
    payload = [0x49, 0x02, 0x01, *b"YV1AB12C3D4567890"]
    assert decode_vin(payload) == "YV1AB12C3D4567890"
    assert decode_vin([0x49, 0x04, 0x01]) is None


def test_calibration_ids_and_cvns() -> None:
    cal = [*b"30656789AA", 0, 0, 0, 0, 0, 0]
    assert decode_calibration_ids([0x49, 0x04, 0x02, *cal, *b"30656790BB\0\0\0\0\0\0"]) == [
        "30656789AA",
        "30656790BB",
    ]
    assert decode_cvns([0x49, 0x06, 0x01, 0x1A, 0x2B, 0x3C, 0x4D]) == ["1A2B3C4D"]


def test_ecu_name() -> None:
    payload = [0x49, 0x0A, 0x01, *b"ECM\0-EngineControl\0\0"]
    assert decode_ecu_name(payload) == "ECM (EngineControl)"


def test_in_use_spark() -> None:
    counters = [16, 32, 12, 16, 0, 0, 9, 16]
    data = [b for c in counters for b in (c >> 8, c & 0xFF)]
    result = decode_in_use([0x49, 0x08, len(counters), *data])
    assert result is not None
    assert (result.obd_conditions, result.ignition_cycles) == (16, 32)
    cat1, cat2, o2 = result.ratios
    assert (cat1.monitor, cat1.completions, cat1.conditions, cat1.ratio) == (
        "Catalyst, bank 1",
        12,
        16,
        0.75,
    )
    assert cat2.ratio is None
    assert o2.monitor == "O2 sensor, bank 1"
    assert result.as_dict()["ratios"][0]["ratio"] == 0.75


def test_in_use_diesel_and_garbage() -> None:
    result = decode_in_use([0x49, 0x0B, 0x04, 0, 5, 0, 7, 0, 1, 0, 2])
    assert result is not None
    assert result.ratios[0].monitor == "NMHC catalyst"
    assert decode_in_use([0x49, 0x08, 0x01, 0x00]) is None
    assert decode_in_use([0x41, 0x0C]) is None
