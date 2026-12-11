from pathlib import Path

import pytest
from conftest import FakeTransport, ecm

from ironmark.logger import log_drive
from ironmark.obd import (
    PENDING,
    PERMANENT,
    STORED,
    Obd,
    VehicleNotRespondingError,
    WriteRefusedError,
)


def test_initialize_reports_protocol(car: FakeTransport) -> None:
    assert Obd(car).initialize() == "ISO 15765-4 (CAN 29/500)"
    assert car.sent[:2] == ["ATZ", "ATE0"]
    assert "ATH1" in car.sent


def test_initialize_without_ignition_raises(fake: FakeTransport) -> None:
    fake.replies["0100"] = ["SEARCHING...", "UNABLE TO CONNECT"]
    with pytest.raises(VehicleNotRespondingError, match="UNABLE TO CONNECT"):
        Obd(fake).initialize()


def test_battery_voltage(car: FakeTransport) -> None:
    assert Obd(car).battery_voltage() == 12.1


def test_vin_from_multi_frame_reply(car: FakeTransport) -> None:
    assert Obd(car).vin() == "YV1AB12C3D4567890"


def test_status_and_readiness(car: FakeTransport) -> None:
    (engine,) = Obd(car).status()
    assert engine.header == "18DAF110"
    assert not engine.mil_on
    assert engine.stored_count == 1
    monitors = {m.name: m.complete for m in engine.monitors}
    assert monitors["Catalyst"] is True
    assert monitors["O2 sensor"] is False
    assert "Secondary air" not in monitors  # not supported on this engine


def test_dtcs(car: FakeTransport) -> None:
    obd = Obd(car)
    assert obd.dtcs(STORED) == {"18DAF110": ["P0420"]}
    assert obd.dtcs(PENDING) == {"18DAF110": []}
    assert obd.dtcs(PERMANENT) == {"18DAF110": []}


def test_supported_pids(car: FakeTransport) -> None:
    supported = Obd(car).supported_pids()
    assert {0x01, 0x05, 0x0C, 0x0D, 0x15, 0x19, 0x34, 0x38, 0x42} <= supported
    assert 0x14 not in supported


def test_freeze_frame(car: FakeTransport) -> None:
    frame = Obd(car).freeze_frame((0x0D, 0x0C, 0x05))
    assert frame.trigger == "P0420"
    assert frame.values == {0x0D: 43.0, 0x0C: 1511.5}


def test_read_pid_ignores_other_ecus(fake: FakeTransport) -> None:
    fake.replies["010C"] = ["18 DA F1 18 04 41 0C FF FF"]  # transmission, not engine
    assert Obd(fake).read_pid(0x0C) is None


def test_clear_codes(car: FakeTransport) -> None:
    assert Obd(car).clear_codes() is True


def test_log_drive_writes_csv(car: FakeTransport, tmp_path: Path) -> None:
    ticks = iter(range(100))
    path = tmp_path / "drive.csv"
    rows = log_drive(Obd(car), {0x0C, 0x05}, 3, path, clock=lambda: float(next(ticks)))
    lines = path.read_text().splitlines()
    assert lines[0] == "t_s,rpm,coolant_c"
    assert lines[1].endswith("650.000,83.000")
    assert rows == len(lines) - 1 >= 1


def test_read_returns_all_fields(fake: FakeTransport) -> None:
    fake.replies["0134"] = [ecm("06 41 34 80 00 80 80")]
    reading = Obd(fake).read("lambda_b1s1")
    assert reading is not None
    assert reading.values == {"lambda_b1s1": 1.0, "lambda_b1s1_ma": pytest.approx(0.5)}


def test_supported_by_ecu_and_read_all(car: FakeTransport) -> None:
    car.replies["0100"] = [ecm("06 41 00 BF FF A8 93"), "18 DA F1 18 06 41 00 18 00 00 00"]
    car.replies["010C"] = [ecm("04 41 0C 0A 28"), "18 DA F1 18 04 41 0C 0A 30"]
    obd = Obd(car)
    supported = obd.supported_by_ecu()
    assert supported["18DAF118"] == {0x04, 0x05}
    readings = obd.read_all({"18DAF110": {0x0C}, "18DAF118": {0x05}})
    assert readings["18DAF110"][0x0C].value == 650
    assert readings["18DAF118"] == {}  # TCM answered 0C, but didn't claim to support it


def test_freeze_frame_reads_what_the_ecu_saved(car: FakeTransport) -> None:
    car.replies["020000"] = [ecm("07 42 00 00 00 0C 00 00")]  # PIDs 0D and 0E
    frame = Obd(car).freeze_frame()
    assert frame.trigger == "P0420"
    assert set(frame.readings) == {0x0D}  # 0E answered NO DATA


def test_freeze_frame_falls_back_to_common_pids(car: FakeTransport) -> None:
    frame = Obd(car).freeze_frame()
    assert frame.values == {0x0D: 43.0, 0x0C: 1511.5}


def test_monitors_this_drive(car: FakeTransport) -> None:
    monitors = {m.name: m.complete for m in Obd(car).monitors_this_drive()}
    assert monitors["Catalyst"] is True
    assert monitors["O2 sensor"] is False


def test_test_results(car: FakeTransport) -> None:
    results = Obd(car).test_results()["18DAF110"]
    assert [(r.mid, r.tid) for r in results] == [(0x01, 0x05), (0x21, 0x80)]
    catalyst = results[1]
    assert catalyst.monitor == "Catalyst, bank 1"
    assert catalyst.bound == "min"
    assert catalyst.limit_used == pytest.approx(0.75)


def test_vehicle_info(car: FakeTransport) -> None:
    info = Obd(car).vehicle_info()["18DAF110"]
    assert info.vin == "YV1AB12C3D4567890"
    assert info.calibration_ids == ["07970000AA"]
    assert info.cvns == ["1A2B3C4D"]
    assert info.ecu_name == "ECM (EngineControl)"
    assert info.in_use is not None
    assert info.in_use.ratios[0].ratio == 0.75


def test_clear_codes_refused_while_moving(car: FakeTransport) -> None:
    car.replies["010D"] = [ecm("03 41 0D 2B")]
    with pytest.raises(WriteRefusedError):
        Obd(car).clear_codes()
    assert "04" not in car.sent


def test_read_pid_rejects_other_frames(car: FakeTransport) -> None:
    with pytest.raises(ValueError, match="frame 0"):
        Obd(car).read_pid(0x0C, mode=2, frame=1)


def test_context_manager_closes(car: FakeTransport) -> None:
    closed = []
    car.close = lambda: closed.append(True)  # type: ignore[method-assign]
    with Obd(car):
        pass
    assert closed == [True]
