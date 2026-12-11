from pathlib import Path

import pytest
from conftest import FakeTransport

from ironmark.logger import log_drive
from ironmark.obd import PENDING, PERMANENT, STORED, Obd, VehicleNotRespondingError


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
    frame = Obd(car).freeze_frame({0x0C, 0x0D}, (0x0D, 0x0C, 0x05))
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
